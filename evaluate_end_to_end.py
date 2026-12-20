"""Small end-to-end evaluation: eight questions through the full pipeline and the configured provider.

Built for the Groq free tier:
  * the eight questions use roughly 20-40 provider requests;
  * requests keep the app's own spacing (GROQ_MIN_REQUEST_INTERVAL_SECONDS) plus a pause between
    questions;
  * a hard cap (--max-calls) stops the run before it can use more requests than allowed;
  * the run stops at the first rate-limit error and keeps every finished question;
  * the report is saved after every question.

Reads the active Chroma collection only (never writes to it). Do not run it on a demo day: if the
provider's daily limit is used up, the app returns 503 until the limit resets.

    python evaluate_end_to_end.py --dry-run     # check the harness, no provider calls
    python evaluate_end_to_end.py               # real run
    python evaluate_end_to_end.py --limit 4     # first four questions only
"""
import argparse
import json
import os
import time
from datetime import datetime, timezone
from statistics import mean

from app import grounding_service, llm_service, rag_service
from app.grounding_service import ABSTENTION
from app.paths import PROJECT_DIR
from app.retrieval_config import get_retrieval_config
from app.settings import CHUNKING_VERSION, COLLECTION_NAME, EMBEDDING_MODEL

FIXTURE = PROJECT_DIR / "tests" / "fixtures" / "end_to_end_gold.json"
REPORT = PROJECT_DIR / "reports" / "end_to_end_evaluation.json"


class CallBudgetReached(RuntimeError):
    category = "evaluation_call_budget_reached"


class ProviderMeter:
    """Wraps the provider call used by generation and verification: counts, caps and spots 429s."""

    def __init__(self, generate, max_calls):
        self.generate, self.max_calls = generate, max_calls
        self.calls = self.rate_limited = 0

    def __call__(self, *args, **kwargs):
        if self.calls >= self.max_calls:
            raise CallBudgetReached("Evaluation call budget reached.")
        self.calls += 1
        try:
            return self.generate(*args, **kwargs)
        except RuntimeError as error:
            if getattr(error, "category", None) == "provider_rate_limited":
                self.rate_limited += 1
            raise


def _dry_run_generate(system, prompt, response_schema=None, timeout=120):
    """Stand-in provider for --dry-run: abstains, and the verifier finds no evidence."""
    if response_schema:
        return json.dumps({"verdict": "insufficient_evidence", "evidence_ids": []})
    return ABSTENTION


# Models sometimes write non-breaking hyphens (LB\u2011C102) or narrow spaces; compare them as plain text.
_PLAIN = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2019": "'", "*": ""})


def _norm(text):
    return " ".join(str(text).translate(_PLAIN).casefold().split())


def _attach_full_text(answer):
    """The API response omits each source's full text; read it back from the index by chunk ID."""
    sources = answer.get("retrieved_sources") or []
    ids = [s["chunk_id"] for s in sources if s.get("chunk_id")]
    if not ids:
        return
    stored = rag_service.get_collection().get(ids=ids, include=["documents"])
    texts = dict(zip(stored["ids"], stored["documents"]))
    for source in sources:
        source["full_text"] = texts.get(source.get("chunk_id"), source.get("snippet", ""))


def _score(case, answer):
    text = answer.get("answer", "")
    abstained = _norm(text) == _norm(ABSTENTION)
    if case["expected_file"] is None:
        correct = abstained
    else:
        correct = not abstained and all(any(_norm(v) in _norm(text) for v in fact)
                                        for fact in case["expected_facts"])
    sources = {s.get("label"): s for s in answer.get("retrieved_sources", [])}
    cited = [sources[label] for label in answer.get("citations_used", []) if label in sources]
    cites_expected = case["expected_file"] is None or any(
        s.get("filename") == case["expected_file"] for s in cited)
    evidence_retrieved = case["expected_file"] is None or any(
        s.get("filename") == case["expected_file"] and
        all(any(_norm(v) in _norm(s.get("full_text", "")) for v in fact) for fact in case["expected_facts"])
        for s in sources.values())
    return {"correct": correct, "abstained": abstained,
            "false_abstention": case["expected_file"] is not None and abstained,
            "cites_expected_document": cites_expected,
            "expected_evidence_retrieved": evidence_retrieved}


def _summary(rows):
    done = [r for r in rows if r["completed"]]
    answerable = [r for r in done if r["answerable"]]
    unanswerable = [r for r in done if not r["answerable"]]

    def share(items, key):
        return f"{sum(bool(r[key]) for r in items)}/{len(items)}" if items else None

    return {"completed_questions": len(done),
            "answer_correct": share(done, "correct"),
            "answerable_correct": share(answerable, "correct"),
            "unanswerable_correctly_refused": share(unanswerable, "correct"),
            "false_abstentions": sum(r["false_abstention"] for r in done),
            "answerable_citing_expected_document": share(answerable, "cites_expected_document"),
            "answerable_with_expected_evidence_retrieved": share(answerable, "expected_evidence_retrieved"),
            "answers_partially_supported": sum(r["grounding_status"] == "partially_supported" for r in done),
            "verifier_rejected_claims": sum(r["claims_rejected"] for r in done),
            "provider_calls": sum(r["provider_calls"] for r in rows),
            "mean_latency_s": round(mean(r["latency_s"] for r in done), 1) if done else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="use a stand-in provider; no requests")
    parser.add_argument("--limit", type=int, default=None, help="run only the first N questions")
    parser.add_argument("--max-calls", type=int, default=60, help="hard cap on provider requests (default 60)")
    parser.add_argument("--pause", type=float, default=10.0, help="seconds to wait between questions (default 10)")
    args = parser.parse_args()

    provider = os.getenv("LLM_PROVIDER", "groq").strip().lower()
    if not args.dry_run and provider == "groq" and not os.getenv("GROQ_API_KEY", "").strip():
        raise SystemExit("GROQ_API_KEY is not configured; nothing was run.")

    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    cases = fixture["cases"][:args.limit] if args.limit else fixture["cases"]
    meter = ProviderMeter(_dry_run_generate if args.dry_run else llm_service.generate_text, args.max_calls)
    originals = rag_service.generate_text, grounding_service.generate_text
    rag_service.generate_text = grounding_service.generate_text = meter

    config = get_retrieval_config()
    report = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "evaluation": "end-to-end (retrieval, generation, citation and claim verification)",
              "mode": "dry_run_stand_in_provider" if args.dry_run else "live_provider",
              "provider": "stand-in" if args.dry_run else provider,
              "generation_model": None if args.dry_run else (
                  os.getenv("GROQ_MODEL", llm_service.GROQ_MODEL) if provider == "groq" else os.getenv("OLLAMA_MODEL")),
              "embedding_model": EMBEDDING_MODEL, "collection": COLLECTION_NAME,
              "chunking_version": CHUNKING_VERSION,
              "retrieval": {"candidates": config.candidate_count, "contexts": config.final_context_count,
                            "followup_hops": config.max_multihop_iterations, "exact_id_search": config.exact_id_search},
              "fixture_version": fixture["version"], "requested_questions": len(cases),
              "max_calls": args.max_calls, "status": "running", "summary": None, "cases": []}

    def save():
        report["summary"] = _summary(report["cases"])
        REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    status = "completed"
    try:
        for number, case in enumerate(cases, 1):
            if number > 1 and args.pause and not args.dry_run:
                time.sleep(args.pause)
            calls_before, started, error = meter.calls, time.perf_counter(), None
            try:
                answer = rag_service.answer_question(case["question"])
                _attach_full_text(answer)
                error = answer.get("generation_error_category") or answer.get("verification_error_category")
            except Exception as exc:
                answer, error = {}, getattr(exc, "category", type(exc).__name__)
            completed = bool(answer) and error is None and answer.get("grounding_status") != "verification_failed"
            row = {"id": case["id"], "kind": case["kind"], "question": case["question"],
                   "answerable": case["expected_file"] is not None, "completed": completed,
                   "answer": answer.get("answer"), "grounding_status": answer.get("grounding_status"),
                   "citation_status": answer.get("citation_status"),
                   "claims_rejected": len(answer.get("claims_rejected") or []),
                   "cited_sources": [{"label": s.get("label"), "filename": s.get("filename"),
                                      "locator": s.get("source_locator"), "chunk_id": s.get("chunk_id")}
                                     for s in answer.get("retrieved_sources") or []
                                     if s.get("label") in (answer.get("citations_used") or [])],
                   "provider_calls": meter.calls - calls_before,
                   "latency_s": round(time.perf_counter() - started, 1), "error_category": error}
            row.update(_score(case, answer) if completed else
                       {"correct": None, "abstained": None, "false_abstention": False,
                        "cites_expected_document": None, "expected_evidence_retrieved": None})
            report["cases"].append(row)
            save()
            mark = "skip" if not completed else ("ok" if row["correct"] else "WRONG")
            print(f"[{number}/{len(cases)}] {mark:5} {case['id']:22} calls={row['provider_calls']:2} "
                  f"{row['latency_s']:5.1f}s {row['grounding_status'] or error}")
            if meter.rate_limited or error == "provider_rate_limited":
                status = "stopped_rate_limited"
                break
            if error == CallBudgetReached.category or meter.calls >= args.max_calls:
                status = "stopped_call_budget"
                break
    except KeyboardInterrupt:
        status = "stopped_by_user"
    finally:
        rag_service.generate_text, grounding_service.generate_text = originals
        report["status"] = status
        save()
    s = report["summary"]
    print(f"\nStatus: {status} | correct {s['answer_correct']} | false abstentions {s['false_abstentions']} | "
          f"provider calls {s['provider_calls']} | report {REPORT.relative_to(PROJECT_DIR)}")
    if status == "stopped_rate_limited":
        print("The provider's rate limit was reached. Finished questions are saved; wait for the limit to reset.")


if __name__ == "__main__":
    main()
