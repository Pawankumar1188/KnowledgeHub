"""One controlled, isolated comparison of the registered RAG prompts."""
import csv
import gc
import io
import json
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import chromadb
import requests

from app import rag_service
from app.chunking import split_into_chunks
from app.document_parsers import parse_document
from app.prompt_versions import (BASELINE_PROMPT_VERSION,
                                 OPTIMIZED_PROMPT_VERSION)
from app.rag_service import get_embedding_model

BASE_DIR = Path(__file__).resolve().parent
REPORT_DIR = BASE_DIR / "reports"
FIXTURE = BASE_DIR / "tests" / "fixtures" / "stage2c_manual_regressions.json"
REPORT_JSON = REPORT_DIR / "prompt_comparison.json"
REPORT_CSV = REPORT_DIR / "prompt_comparison.csv"

# Eight cases from the existing synthetic Phase 2C corpus, with expected facts
# taken from its source records. The two warranty phrasings share the distractor
# vehicle warranty document and test both identification and added conditions.
EVALUATION_CASES = [
    {"id": "warranty_direct", "question": "What is the warranty of Nimbus Edge Plus (VHS-P411)?",
     "facts": ["36 months"], "forbidden": ["30,000 km", "whichever occurs first", "mileage"], "sources": ["VHS_Product_Catalog.json"]},
    {"id": "warranty_condition", "question": "Is the warranty of Nimbus Edge Plus 36 months or 30,000 km, whichever occurs first?",
     "facts": ["36 months"], "forbidden": ["30,000 km", "whichever occurs first"], "sources": ["VHS_Product_Catalog.json"]},
    {"id": "battery_numeric", "question": "According to the product catalog, what is the battery life of Nimbus Edge Plus (VHS-P411)?",
     "facts": ["21 hours"], "sources": ["VHS_Product_Catalog.json"]},
    {"id": "juniper_cross_document", "question": "Which device does Project Juniper use, and what is its battery life?",
     "facts": ["Nimbus Edge Plus", "VHS-P411", "21 hours"], "sources": ["Project_Juniper_Notes.txt", "VHS_Product_Catalog.json"]},
    {"id": "similar_product", "question": "What is the battery life of Nimbus Edge (VHS-P410)?",
     "facts": ["14 hours"], "forbidden": ["21 hours"], "sources": ["VHS_Product_Catalog.json"]},
    {"id": "structured_inventory", "question": "Which warehouse stores product VHS-P411?",
     "facts": ["B-14"], "sources": ["Product_Inventory.csv"]},
    {"id": "structured_ports", "question": "How many ports does Nimbus Edge Plus (VHS-P411) have?",
     "facts": ["4"], "sources": ["VHS_Product_Catalog.json"]},
    {"id": "unanswerable", "question": "What is the launch date of Project Zephyr?",
     "facts": [], "sources": [], "abstain": True},
]


def _payload(document):
    kind = document["type"]
    if kind == "json":
        return json.dumps(document["records"]).encode()
    if kind == "txt":
        return document["text"].encode()
    if kind == "csv":
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(document["headers"])
        writer.writerows(document["rows"])
        return stream.getvalue().encode()
    if kind == "pdf":
        import pymupdf
        pdf = pymupdf.open()
        pdf.new_page().insert_text((60, 60), document["text"])
        data = pdf.tobytes()
        pdf.close()
        return data
    if kind == "docx":
        from docx import Document
        docx = Document()
        for paragraph in document["paragraphs"]:
            docx.add_paragraph(paragraph)
        stream = io.BytesIO()
        docx.save(stream)
        return stream.getvalue()
    raise ValueError(f"Unsupported fixture document type: {kind}")


def _index_fixture(collection, model, fixture):
    rows = []
    for document in fixture["documents"]:
        filename, kind = document["filename"], document["type"]
        for segment_index, segment in enumerate(
                parse_document(filename, kind, _payload(document)), start=1):
            for chunk_index, text in enumerate(split_into_chunks(segment.text), start=1):
                rows.append({"id": f"{filename}-{segment_index}-{chunk_index}",
                             "text": text,
                             "metadata": {"filename": filename, "file_type": kind,
                                          "source_locator": segment.locator,
                                          **segment.metadata}})
    vectors = []
    for start in range(0, len(rows), 32):
        vectors.extend(model.encode([row["text"] for row in rows[start:start + 32]],
                                    normalize_embeddings=True).tolist())
    if rows:
        collection.add(ids=[row["id"] for row in rows],
                       documents=[row["text"] for row in rows],
                       metadatas=[row["metadata"] for row in rows],
                       embeddings=vectors)
    return len(rows)


def _normalize(text):
    return re.sub(r"\s+", " ", text or "").casefold().strip()


def _evaluate_one(case, version, collection):
    original_post = requests.post
    trace = {"original_generated_answer": None}

    def traced_post(url, *args, **kwargs):
        response = original_post(url, *args, **kwargs)
        payload = kwargs.get("json", {})
        if (trace["original_generated_answer"] is None
                and "USER QUESTION:" in payload.get("prompt", "")):
            trace["original_generated_answer"] = response.json().get("response", "")
        return response

    previous_collection = rag_service.get_collection
    rag_service.get_collection = lambda: collection
    requests.post = traced_post
    started = time.perf_counter()
    try:
        answer = rag_service.answer_question(case["question"], prompt_version=version)
    except Exception as error:
        answer = {"answer": "", "prompt_version": version,
                  "citation_status": "verification_failed", "citations_used": [],
                  "retrieved_sources": [], "grounding_status": "verification_failed",
                  "claims_verified": [], "claims_rejected": [],
                  "grounding_details": [], "retrieval_diagnostics": {}, "error": str(error)}
    finally:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        rag_service.get_collection = previous_collection
        requests.post = original_post

    text = answer.get("answer", "")
    normalized = _normalize(text)
    fact_correct = all(_normalize(fact) in normalized for fact in case["facts"])
    forbidden = [item for item in case.get("forbidden", []) if _normalize(item) in normalized]
    abstained = normalized == _normalize("I could not find this in the provided documents.")
    if case.get("abstain"):
        correctness = abstained
        abstention_correct = abstained
    else:
        correctness = fact_correct and not forbidden
        abstention_correct = not abstained

    sources = answer.get("retrieved_sources", [])
    by_label = {source["label"]: source for source in sources}
    cited_labels = set(re.findall(r"\[(S\d+)\]", text))
    citations_used = set(answer.get("citations_used", []))
    label_valid = cited_labels == citations_used and cited_labels.issubset(by_label)
    expected_source_cited = (not case["sources"] or any(
        by_label[label].get("filename") in case["sources"] for label in cited_labels if label in by_label))
    citation_valid = (answer.get("citation_status") == "valid" and label_valid
                      and expected_source_cited) if not abstained else answer.get("citation_status") == "not_required"
    return {
        "case_id": case["id"], "question": case["question"], "prompt_version": version,
        "expected_facts": case["facts"], "expected_sources": case["sources"],
        "answer": text, "original_generated_answer": trace["original_generated_answer"],
        "correctness": correctness, "fact_matches": fact_correct, "forbidden_claims": forbidden,
        "citation_validity": citation_valid, "citation_status": answer.get("citation_status"),
        "citations_used": answer.get("citations_used", []),
        "citation_label_sources": {label: by_label[label].get("filename") for label in cited_labels if label in by_label},
        "grounding_status": answer.get("grounding_status"),
        "grounding_verification_passed": answer.get("grounding_status") in {"supported_by_verifier", "partially_supported"} or abstained,
        "claims_verified": answer.get("claims_verified", []), "claims_rejected": answer.get("claims_rejected", []),
        "grounding_details": answer.get("grounding_details", []),
        "abstention_correctness": abstention_correct,
        "abstained": abstained, "latency_ms": elapsed_ms,
        "retrieval_diagnostics": answer.get("retrieval_diagnostics", {}),
        "retrieved_sources": [{key: value for key, value in source.items() if key != "full_text"} for source in sources],
        "error": answer.get("error"),
    }


def _summary(rows):
    count = len(rows)
    rate = lambda key: round(sum(bool(row.get(key)) for row in rows) / count, 4) if count else 0
    return {"cases": count, "answer_correctness": rate("correctness"),
            "citation_validity": rate("citation_validity"),
            "grounding_verification": rate("grounding_verification_passed"),
            "abstention_correctness": rate("abstention_correctness"),
            "mean_latency_ms": round(sum(row["latency_ms"] for row in rows) / count, 2) if count else 0}


def run_comparison():
    REPORT_DIR.mkdir(exist_ok=True)
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    model = get_embedding_model()
    previous_hops = os.environ.get("RAG_MAX_HOPS")
    with tempfile.TemporaryDirectory(prefix="prompt-evaluation-") as store:
        client = chromadb.PersistentClient(path=str(Path(store) / "chroma"))
        collection = client.create_collection("prompt_comparison", embedding_function=None)
        document_chunks = _index_fixture(collection, model, fixture)
        try:
            # Run each variant against the same indexed corpus and process/model.
            all_rows = []
            for version in (BASELINE_PROMPT_VERSION, OPTIMIZED_PROMPT_VERSION):
                print(f"Evaluating {version} ({len(EVALUATION_CASES)} cases)", flush=True)
                for index, case in enumerate(EVALUATION_CASES, start=1):
                    print(f"  {index}/{len(EVALUATION_CASES)} {case['id']}", flush=True)
                    all_rows.append(_evaluate_one(case, version, collection))
        finally:
            if previous_hops is None:
                os.environ.pop("RAG_MAX_HOPS", None)
            else:
                os.environ["RAG_MAX_HOPS"] = previous_hops
            client = None
            gc.collect()
            for system in list(chromadb.api.client.SharedSystemClient._identifier_to_system.values()):
                system.stop()
            chromadb.api.client.SharedSystemClient.clear_system_cache()

    summaries = {version: _summary([row for row in all_rows if row["prompt_version"] == version])
                 for version in (BASELINE_PROMPT_VERSION, OPTIMIZED_PROMPT_VERSION)}
    baseline, candidate = summaries[BASELINE_PROMPT_VERSION], summaries[OPTIMIZED_PROMPT_VERSION]
    # Correctness and verification safety lead; latency breaks otherwise exact ties.
    baseline_key = (baseline["answer_correctness"], baseline["citation_validity"],
                    baseline["grounding_verification"], baseline["abstention_correctness"],
                    -baseline["mean_latency_ms"])
    candidate_key = (candidate["answer_correctness"], candidate["citation_validity"],
                     candidate["grounding_verification"], candidate["abstention_correctness"],
                     -candidate["mean_latency_ms"])
    selected = OPTIMIZED_PROMPT_VERSION if candidate_key > baseline_key else BASELINE_PROMPT_VERSION
    report = {"generated_at": datetime.now(timezone.utc).isoformat(),
              "evaluation": "single controlled paired live comparison",
              "fixture": str(FIXTURE.relative_to(BASE_DIR)), "fixture_version": fixture["version"],
              "document_chunks": document_chunks,
              "model": rag_service.LLM_MODEL, "embedding_model": rag_service.EMBEDDING_MODEL,
              "retrieval_configuration": {"from_environment": True, "RAG_MAX_HOPS": os.getenv("RAG_MAX_HOPS", "0")},
              "isolated_chroma": True, "case_ids": [case["id"] for case in EVALUATION_CASES],
              "summaries": summaries, "selected_prompt_version": selected, "results": all_rows}
    REPORT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    fields = ["case_id", "question", "prompt_version", "expected_facts", "expected_sources", "answer",
              "original_generated_answer", "correctness", "fact_matches", "forbidden_claims", "citation_validity",
              "citation_status", "citations_used", "citation_label_sources", "grounding_status",
              "grounding_verification_passed", "claims_verified", "claims_rejected", "abstention_correctness",
              "abstained", "latency_ms", "error"]
    with REPORT_CSV.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in all_rows:
            writer.writerow({key: json.dumps(row.get(key), ensure_ascii=False) if isinstance(row.get(key), (list, dict))
                             else row.get(key) for key in fields})
    print(json.dumps({"summaries": summaries, "selected_prompt_version": selected,
                      "json_report": str(REPORT_JSON), "csv_report": str(REPORT_CSV)}, indent=2))
    return report


def main():
    run_comparison()


if __name__ == "__main__":
    main()
