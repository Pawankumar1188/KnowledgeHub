
import re
import logging
from time import perf_counter
from functools import lru_cache

import chromadb
import requests
from app.retrieval import retrieve
from app.citation_validation import validate_citations, CITATION
from app.grounding_service import enforce_policy, structured_question_answer
from app.prompt_versions import DEFAULT_PROMPT_VERSION, get_prompt
from app.embeddings import get_embedding_model
from app.llm_service import generate_text
from app.settings import CHUNKING_VERSION, COLLECTION_NAME, DB_DIR, EMBEDDING_MODEL, LLM_MODEL

logger = logging.getLogger(__name__)


PROMPT_VERSION = DEFAULT_PROMPT_VERSION


def format_source_locator(metadata):
    """Return a readable source location with legacy PDF fallback."""
    return metadata.get("source_locator") or (
        f"Page {metadata['page_number']}" if metadata.get("page_number") else ""
    )


@lru_cache(maxsize=1)
def get_client():
    """Return the process-wide client for the configured Chroma store.

    Sharing one client avoids opening the same persistent HNSW store through
    independent clients during API indexing and retrieval.
    """
    return chromadb.PersistentClient(path=str(DB_DIR))


@lru_cache(maxsize=1)
def get_collection():

    client = get_client()

    try:
        metadata = None
        if COLLECTION_NAME != "company_knowledge":
            metadata = {"hnsw:space": "cosine", "embedding_model": EMBEDDING_MODEL,
                        "chunking_version": CHUNKING_VERSION}
        return client.get_or_create_collection(name=COLLECTION_NAME,
                                               metadata=metadata,
                                               embedding_function=None)
    except Exception as error:
        raise RuntimeError(
            "Knowledge base unavailable. Index documents first."
        ) from error


def _generate_text(payload, timeout=180):
    """Compatibility adapter around the configured generation provider."""
    started = perf_counter()
    try:
        answer = generate_text(payload.get("system", ""), payload.get("prompt", ""),
                               response_schema=payload.get("format"), timeout=timeout)
        if not isinstance(answer, str) or not answer.strip():
            raise RuntimeError("The configured generation provider is unavailable or returned an invalid response.")
        return answer.strip()
    except RuntimeError as error:
        if not hasattr(error, "generation_latency_ms"):
            error.generation_latency_ms = round((perf_counter() - started) * 1000, 2)
        raise


def answer_question(question: str, prompt_version: str | None = None):

    selected_prompt_version, system_prompt = get_prompt(prompt_version)

    try:
        model = get_embedding_model()
        collection = get_collection()
        if collection.count() == 0:
            raise RuntimeError("Knowledge base is empty.")
        retrieval = retrieve(question, model, collection)
    except RuntimeError:
        raise
    except Exception as error:
        logger.warning("knowledge_retrieval_failed category=database_or_embedding_unavailable")
        raise RuntimeError("Knowledge base or retrieval service is temporarily unavailable.") from error
    contexts = retrieval["contexts"]
    diagnostics = retrieval["diagnostics"]
    if not contexts:
        return {"question": question,
                "answer": "I could not find this in the provided documents.",
                "prompt_version": selected_prompt_version, "citation_status": "not_required",
                "citations_used": [], "retrieved_sources": [], "retrieval_diagnostics": diagnostics,
                "grounding_status": "not_required", "claims_verified": [], "claims_rejected": [],
                "grounding_details": [], "verification_latency_ms": 0, "generation_latency_ms": 0,
                "verification_error_category": None}

    sources = []
    context_parts = []

    for i, item in enumerate(contexts, start=1):
        text, metadata, distance, chunk_id = item["text"], item["metadata"], item["distance"], item["id"]

        label = f"S{i}"

        locator = format_source_locator(metadata)
        # The section heading tells the model which part of a long document the excerpt is from.
        section = str(metadata.get("section") or "").strip()
        context_parts.append(
            f"[{label}]\n"
            f"Filename: {metadata['filename']}\n"
            f"Source: {locator}\n"
            + (f"Section: {section}\n" if section else "")
            + f"Content: {text}"
        )

        sources.append({
            "label": label,
            "filename": metadata["filename"],
            "document_id": metadata.get("document_id"),
            "page": metadata.get("page_number"),
            "source_locator": locator,
            "record_type": metadata.get("record_type"),
            "table_number": metadata.get("table_number"),
            "row_number": metadata.get("row_number"),
            "table_row_count": metadata.get("table_row_count"),
            "file_type": metadata.get("file_type", "pdf"),
            "chunk_id": chunk_id,
            "distance": round(float(distance), 4),
            "snippet": text[:350],
            "full_text": text
        })

    context = "\n\n".join(context_parts)

    user_prompt = f"""
RETRIEVED DOCUMENTS:

<documents>
{context}
</documents>

USER QUESTION:
{question}

Provide a concise, evidence-based answer with citations.
"""

    # STEP 4: Generate response. Record only elapsed time, never prompt content.
    generation_latency = 0.0
    generation_error_category = None
    generation_start = perf_counter()
    try:
        answer = _generate_text({
            "model": LLM_MODEL, "system": system_prompt, "prompt": user_prompt,
            "stream": False, "options": {"temperature": 0}})
    except RuntimeError:
        generation_latency = round((perf_counter() - generation_start) * 1000, 2)
        raise
    generation_latency = round((perf_counter() - generation_start) * 1000, 2)

    # STEP 5: Check citation labels
    citation_check = validate_citations(CITATION.findall(answer), sources)
    used_citations = citation_check["used"]

    # One bounded syntax repair: regenerate if claim-level citation syntax is missing
    # or references an unavailable label. The revised answer is fully reverified below.
    from app.claim_extraction import extract_claims
    parsed_claims = extract_claims(answer)
    labels = {source["label"] for source in sources}
    if parsed_claims and any(not claim["citations"] or any(label not in labels for label in claim["citations"])
                             for claim in parsed_claims):
        try:
            repair_start = perf_counter()
            candidate = _generate_text({
                "model": LLM_MODEL, "system": system_prompt + "\nEvery factual claim needs a valid [S#] citation in that same sentence.",
                "prompt": user_prompt + f"\n\nYour previous answer had missing or invalid citations. Correct it using only these labels: {', '.join(sorted(labels))}.",
                "stream": False, "options": {"temperature": 0}}, timeout=180)
            generation_latency += round((perf_counter() - repair_start) * 1000, 2)
            if candidate:
                answer = candidate
                citation_check = validate_citations(CITATION.findall(answer), sources)
                used_citations = citation_check["used"]
        except RuntimeError as error:
            generation_latency += getattr(error, "generation_latency_ms", 0)
            generation_error_category = getattr(error, "category", "provider_unavailable_or_invalid")
            logger.warning("bounded_repair_failed category=llm_unavailable_or_malformed")

    abstained = (
        answer.lower()
        == "i could not find this in the provided documents."
    )

    verification_start = perf_counter()
    verification_error_category = None
    try:
        final_answer, grounding_status, verified, rejected, details = enforce_policy(answer, sources, question=question)
        if grounding_status in {"unsupported","not_required"}:
            # One bounded evidence-aware regeneration can repair an answer that
            # cited only a distractor even though a relevant passage was retrieved.
            try:
                retry_start = perf_counter()
                retry_answer = _generate_text({
                    "model":LLM_MODEL,
                    "system":system_prompt + "\nAnswer only with claims explicitly linked to the entity asked about. Do not transfer terms from other products or vehicles. Cite each assertion with the source that supports that assertion.",
                    "prompt":user_prompt + "\n\nThe previous answer did not pass claim-level evidence checks. Reconsider the retrieved passages and return only claims directly supported for the requested entity. If evidence is insufficient, use the exact abstention response.",
                    "stream":False,"options":{"temperature":0}},timeout=180)
                generation_latency += round((perf_counter() - retry_start) * 1000, 2)
                if retry_answer:
                    retry_final,retry_status,retry_verified,retry_rejected,retry_details=enforce_policy(retry_answer,sources,question=question)
                    if retry_status in {"supported_by_verifier","partially_supported"}:
                        answer=retry_answer
                        final_answer,grounding_status,verified,rejected,details=(retry_final,retry_status,retry_verified,retry_rejected,retry_details)
                        citation_check=validate_citations(CITATION.findall(retry_answer),sources)
            except RuntimeError as error:
                generation_latency += getattr(error, "generation_latency_ms", 0)
                generation_error_category = getattr(error, "category", "provider_unavailable_or_invalid")
                logger.warning("bounded_regeneration_failed category=llm_unavailable_or_malformed")
        if grounding_status in {"unsupported","not_required","partially_supported"}:
            structured=structured_question_answer(question,sources)
            if structured:
                final_answer,detail=structured
                grounding_status="supported_by_verifier"
                verified=[detail]
                rejected=[]
                details=[detail]
                citation_check=validate_citations(CITATION.findall(final_answer),sources)
        verification_latency = round((perf_counter() - verification_start) * 1000, 2)
        citation_status = ("not_required" if final_answer.lower() == "i could not find this in the provided documents."
                            else ("valid" if not citation_check["unknown"] else "invalid"))
    except Exception as error:
        verification_error_category = getattr(error, "category", None)
        if verification_error_category is None:
            if isinstance(error, requests.Timeout):
                verification_error_category = "ollama_timeout"
            elif isinstance(error, requests.ConnectionError):
                verification_error_category = "ollama_connection_error"
            elif isinstance(error, requests.HTTPError):
                verification_error_category = "ollama_http_error"
            else:
                verification_error_category = "internal_verification_error"
        logger.error("claim_evidence_verification_failed category=%s", verification_error_category,
                     exc_info=True)
        final_answer, grounding_status = "Answer verification is unavailable. Please try again.", "verification_failed"
        verified, rejected, details = [], [], []
        verification_latency = round((perf_counter() - verification_start) * 1000, 2)
        citation_status = "verification_failed"

    final_citations = sorted({label for detail in verified for label in detail["sources"]})

    return {
        "question": question,
        "answer": final_answer,
        "prompt_version": selected_prompt_version,
        "citation_status": citation_status,
        "citations_used": final_citations,
        "retrieved_sources": [{k:v for k,v in s.items() if k != "full_text"} for s in sources],
        "grounding_status": grounding_status,
        "claims_verified": verified,
        "claims_rejected": rejected,
        "grounding_details": details,
        "verification_latency_ms": verification_latency,
        "generation_latency_ms": generation_latency,
        "generation_error_category": generation_error_category,
        "verification_error_category": verification_error_category,
        "retrieval_diagnostics": diagnostics
    }
