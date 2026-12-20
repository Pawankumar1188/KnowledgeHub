"""Retrieval-only evaluation of the local knowledge base against tests/fixtures/knowledge_base_gold.json.

Reads the active Chroma collection (never writes to it) and calls only the embedding model, so no
Groq requests are made. Compares the previous retrieval settings with the current ones and records,
per case, whether the expected evidence reached the model context and the nearest cosine distance,
which helps choose RAG_COSINE_DISTANCE_CUTOFF.

    python evaluate_knowledge_base.py
"""
import json
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

import chromadb

from app.embeddings import get_embedding_model
from app.paths import CHROMA_DIR, PROJECT_DIR
from app.retrieval import retrieve
from app.retrieval_config import RetrievalConfig, get_retrieval_config
from app.settings import COLLECTION_NAME

FIXTURE = PROJECT_DIR / "tests" / "fixtures" / "knowledge_base_gold.json"
REPORT = PROJECT_DIR / "reports" / "knowledge_base_retrieval.json"

# The settings the API used before this change: code defaults of 5/5, no follow-up, no exact search.
PREVIOUS = RetrievalConfig(candidate_count=5, final_context_count=5, max_multihop_iterations=0,
                           exact_id_search=False)


def _norm(text):
    return " ".join(str(text).casefold().split())


def _run(cases, model, collection, config):
    rows = []
    for case in cases:
        result = retrieve(case["question"], model, collection, config)
        contexts = result["contexts"]
        answerable = case["expected_file"] is not None
        hit = answerable and any(
            c["metadata"].get("filename") == case["expected_file"] and
            _norm(case["expected_text"]) in _norm(c["text"]) for c in contexts)
        rows.append({
            "id": case["id"], "kind": case["kind"], "answerable": answerable, "hit": hit,
            "no_context": not contexts,
            "nearest_distance": round(min(c["distance"] for c in contexts), 4) if contexts else None,
            "strategy": result["diagnostics"]["strategy"],
            "selected_files": sorted({c["metadata"].get("filename") for c in contexts}),
        })
    answerable = [r for r in rows if r["answerable"]]
    unanswerable = [r for r in rows if not r["answerable"]]

    def distances(items):
        values = [r["nearest_distance"] for r in items if r["nearest_distance"] is not None]
        return {"min": min(values), "mean": round(mean(values), 4), "max": max(values)} if values else None

    return {
        "config": {"candidate_count": config.candidate_count, "context_count": config.final_context_count,
                   "followup_hops": config.max_multihop_iterations, "exact_id_search": config.exact_id_search},
        "evidence_hit_rate": round(sum(r["hit"] for r in answerable) / len(answerable), 3),
        "hits": f"{sum(r['hit'] for r in answerable)}/{len(answerable)}",
        "unanswerable_with_no_context": f"{sum(r['no_context'] for r in unanswerable)}/{len(unanswerable)}",
        "nearest_distance_answerable": distances(answerable),
        "nearest_distance_unanswerable": distances(unanswerable),
        "cases": rows,
    }


def main():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    collection = chromadb.PersistentClient(path=str(CHROMA_DIR)).get_collection(COLLECTION_NAME)
    model = get_embedding_model()
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "evaluation": "retrieval-only, local knowledge base, no generation",
        "fixture": str(FIXTURE.relative_to(PROJECT_DIR)), "fixture_version": fixture["version"],
        "collection": COLLECTION_NAME, "collection_chunks": collection.count(),
        "previous": _run(fixture["cases"], model, collection, PREVIOUS),
        "current": _run(fixture["cases"], model, collection, get_retrieval_config()),
    }
    REPORT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for name in ("previous", "current"):
        r = report[name]
        print(f"{name:9} evidence hits {r['hits']} ({r['evidence_hit_rate']}) | "
              f"unanswerable with no context {r['unanswerable_with_no_context']}")
    print(f"Report: {REPORT.relative_to(PROJECT_DIR)}")


if __name__ == "__main__":
    main()
