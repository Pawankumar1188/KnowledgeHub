"""One controlled synthetic Qwen/Chroma retrieval and optional Groq RAG check."""
import argparse
import csv
from datetime import datetime
import io
import json
import os
import time
from pathlib import Path

import chromadb

from app.chunking import chunk_segments
from app.document_parsers import parse_document
from app.embeddings import get_embedding_model
from app.indexing import contextualized_embedding_text
from app.retrieval import retrieve
from app.settings import (CHUNKING_VERSION, EMBEDDING_MODEL,
                          EXPECTED_EMBEDDING_DIMENSIONS, LLM_MODEL, LLM_PROVIDER)

ROOT = Path(__file__).resolve().parent
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "final_stack_evaluation.json"
REPORTS = ROOT / "reports"
ABSTENTION = "I could not find this in the provided documents."


def _payload(document):
    kind = document["type"]
    if kind == "txt":
        return document["text"].encode()
    if kind == "csv":
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(document["headers"])
        writer.writerows(document["rows"])
        return stream.getvalue().encode()
    if kind == "json":
        return json.dumps(document["records"]).encode()
    if kind == "pdf":
        import pymupdf
        pdf = pymupdf.open()
        page = pdf.new_page()
        y = 60
        for line in document["text"].splitlines():
            page.insert_text((60, y), line)
            y += 22
        data = pdf.tobytes()
        pdf.close()
        return data
    if kind == "docx":
        from docx import Document
        doc = Document()
        for text in document["paragraphs"]:
            doc.add_paragraph(text)
        stream = io.BytesIO()
        doc.save(stream)
        return stream.getvalue()
    if kind == "xlsx":
        from openpyxl import Workbook
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Inventory"
        sheet.append(document["headers"])
        for row in document["rows"]:
            sheet.append(row)
        stream = io.BytesIO()
        workbook.save(stream)
        return stream.getvalue()
    raise ValueError("Unsupported synthetic fixture type")


def _index_synthetic(collection, model, fixture):
    rows = []
    for document in fixture["documents"]:
        segments = parse_document(document["filename"], document["type"], _payload(document))
        for chunk in chunk_segments(segments, document["type"], document["filename"]):
            metadata = {key: value for key, value in chunk.items() if key != "text" and
                        isinstance(value, (str, int, float, bool))}
            metadata.update({"filename": document["filename"], "file_type": document["type"],
                             "document_id": "synthetic-" + document["filename"],
                             "source_locator": chunk.get("source_locator") or "Document text",
                             "embedding_model": EMBEDDING_MODEL,
                             "chunking_version": CHUNKING_VERSION})
            row = {"id": document["filename"] + "_" + str(len(rows)),
                   "text": chunk["text"], "metadata": metadata}
            rows.append(row)
    vectors = []
    for start in range(0, len(rows), 16):
        texts = [contextualized_embedding_text({**row["metadata"], "text": row["text"]})
                 for row in rows[start:start + 16]]
        encoded = model.embed_documents(texts) if hasattr(model, "embed_documents") else model.encode(texts)
        vectors.extend(encoded.tolist() if hasattr(encoded, "tolist") else encoded)
    collection.add(ids=[row["id"] for row in rows], documents=[row["text"] for row in rows],
                   metadatas=[row["metadata"] for row in rows], embeddings=vectors)
    return len(rows)


def _retrieval_rows(cases, model, collection):
    rows = []
    for case in cases:
        result = retrieve(case["question"], model, collection)
        sources = result["contexts"]
        names = {item["metadata"].get("filename") for item in sources}
        expected = set(case["expected_sources"])
        source_hit = not expected or bool(expected & names)
        rows.append({"case_id": case["id"], "question": case["question"],
                     "expected_sources": case["expected_sources"],
                     "retrieved_sources": sorted(name for name in names if name),
                     "source_hit": source_hit if expected else None,
                     "selected_context_count": len(sources),
                     "retrieval_latency_ms": result["diagnostics"]["retrieval_latency_ms"]})
    answerable = [row for row in rows if row["source_hit"] is not None]
    return rows, (sum(row["source_hit"] for row in answerable) / len(answerable) if answerable else 0)


def _write_report(name, report, rows):
    REPORTS.mkdir(exist_ok=True)
    if (REPORTS / f"{name}.json").exists() or (REPORTS / f"{name}.csv").exists():
        name = f"{name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    json_path = REPORTS / f"{name}.json"
    csv_path = REPORTS / f"{name}.csv"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    fields = list(rows[0]) if rows else ["case_id"]
    with csv_path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return str(json_path.relative_to(ROOT)), str(csv_path.relative_to(ROOT))


def run(retrieval_only=False):
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    if not retrieval_only and LLM_PROVIDER != "groq":
        raise RuntimeError("Full final-stack evaluation requires LLM_PROVIDER=groq.")
    if not retrieval_only and not os.getenv("GROQ_API_KEY", "").strip():
        raise RuntimeError("Full final-stack evaluation requires a configured GROQ_API_KEY.")
    model = get_embedding_model()
    client = chromadb.EphemeralClient()
    collection = client.create_collection("synthetic_qwen_eval", metadata={"hnsw:space": "cosine"},
                                          embedding_function=None)
    chunks = _index_synthetic(collection, model, fixture)
    retrieval_rows, source_hit_rate = _retrieval_rows(fixture["cases"], model, collection)
    report = {"evaluation": "isolated synthetic six-format evaluation",
              "fixture": str(FIXTURE_PATH.relative_to(ROOT)), "fixture_version": fixture["version"],
              "documents": len(fixture["documents"]), "chunks": chunks,
              "embedding_provider": "ollama", "embedding_model": EMBEDDING_MODEL,
              "configured_embedding_dimensions": EXPECTED_EMBEDDING_DIMENSIONS,
              "actual_embedding_dimensions": getattr(model, "_actual_dimensions", None),
              "collection_metric": "cosine", "chroma_storage": "ephemeral isolated collection",
              "isolated_chroma": True,
              "generation_provider": LLM_PROVIDER, "generation_model": LLM_MODEL,
              "retrieval_source_hit_rate": source_hit_rate}
    if retrieval_only:
        report["scope"] = "retrieval-only; generation and verification not run"
        paths = _write_report("final_stack_retrieval_only", report, retrieval_rows)
        report["reports"] = paths
        print(json.dumps(report, indent=2))
        return report

    from app import rag_service
    cases = fixture["cases"]
    previous = rag_service.get_collection
    rag_service.get_collection = lambda: collection
    rows = []
    stopped_rate_limited = False
    try:
        for case in cases:
            started = time.perf_counter()
            try:
                answer = rag_service.answer_question(case["question"])
                error = (answer.get("verification_error_category") or
                         answer.get("generation_error_category"))
            except Exception as exc:
                answer = {"answer": "", "retrieved_sources": [], "claims_rejected": [],
                          "citation_status": "verification_failed", "grounding_status": "verification_failed"}
                error = getattr(exc, "category", type(exc).__name__)
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            text = answer.get("answer", "")
            abstained = text.strip() == ABSTENTION
            operational_ok = error is None and answer.get("grounding_status") != "verification_failed"
            correct = (abstained if case.get("abstain") else
                       (not abstained and all(fact.casefold() in text.casefold()
                                              for fact in case["expected_facts"])))
            sources = answer.get("retrieved_sources", [])
            source_by_label = {item.get("label"): item for item in sources}
            citations = set(answer.get("citations_used", []))
            citation_valid = (answer.get("citation_status") == ("not_required" if abstained else "valid") and
                              all(label in source_by_label for label in citations))
            cited_expected = (not case["expected_sources"] or any(
                source_by_label[label].get("filename") in case["expected_sources"]
                for label in citations if label in source_by_label))
            citation_valid = citation_valid and cited_expected
            retrieved_text = "\n".join(source.get("full_text", "") for source in sources).casefold()
            evidence_support = (not case["expected_sources"] if case.get("abstain") else
                                bool(set(case["expected_sources"]) &
                                     {source.get("filename") for source in sources}) and
                                all(fact.casefold() in retrieved_text for fact in case["expected_facts"]))
            rows.append({"case_id": case["id"], "kind": case["kind"],
                         "question": case["question"], "answer": text,
                         "expected_facts": json.dumps(case["expected_facts"]),
                         "correct": correct if operational_ok else None,
                         "abstained": abstained, "operational_ok": operational_ok,
                         "false_abstention": not case.get("abstain", False) and abstained,
                         "citation_valid": citation_valid if operational_ok else None,
                         "expected_fact_evidence_present": evidence_support,
                         "verifier_reported_rejected_claims": len(answer.get("claims_rejected", [])),
                         "grounding_status": answer.get("grounding_status"),
                         "latency_ms": latency_ms, "error_category": error})
            if error == "provider_rate_limited":
                stopped_rate_limited = True
                break
    finally:
        rag_service.get_collection = previous

    operational_rows = [row for row in rows if row["operational_ok"]]
    count = len(operational_rows)
    report.update({"scope": "full synthetic generation, retrieval, citation, and grounding evaluation",
                   "evaluation_status": "stopped_rate_limited" if stopped_rate_limited else "completed",
                   "requested_cases": len(cases), "attempted_cases": len(rows),
                   "completed_cases": count,
                   "answer_correctness": (sum(bool(row["correct"]) for row in operational_rows) / count if count else None),
                   "citation_validity": (sum(bool(row["citation_valid"]) for row in operational_rows) / count if count else None),
                   "expected_fact_evidence_present": (sum(bool(row["expected_fact_evidence_present"]) for row in operational_rows) / count if count else None),
                   "false_abstention_count": sum(bool(row["false_abstention"]) for row in operational_rows),
                   "verifier_reported_rejected_claims": sum(row["verifier_reported_rejected_claims"] for row in operational_rows),
                   "mean_latency_ms": (round(sum(row["latency_ms"] for row in rows) / len(rows), 2) if rows else None),
                   "note": "Expected-fact and source checks are independent of verifier status; rejected-claim count is verifier-reported, not independent proof."})
    paths = _write_report("final_stack_evaluation", report, rows)
    report["reports"] = paths
    print(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--retrieval-only", action="store_true",
                        help="Run isolated Qwen/Chroma source-hit evaluation without generation")
    args = parser.parse_args()
    run(retrieval_only=args.retrieval_only)
