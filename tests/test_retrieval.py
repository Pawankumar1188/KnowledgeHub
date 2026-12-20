import pytest
from app.context_selection import select_context
from app.retrieval import retrieve
from app.retrieval_config import RetrievalConfig, get_retrieval_config


def test_invalid_config_and_budget():
    with pytest.raises(ValueError): RetrievalConfig(candidate_count=0)
    rows = [{"text":"a"*200,"distance":1}, {"text":"a"*200,"distance":1}]
    assert len(select_context(rows, 5, 220)) == 1


def test_selected_retrieval_defaults(monkeypatch):
    monkeypatch.setenv("RAG_CANDIDATE_COUNT", "10")
    monkeypatch.setenv("RAG_CONTEXT_COUNT", "6")
    monkeypatch.setenv("RAG_MAX_CONTEXT_CHARS", "14000")
    for name in ("RAG_L2_CUTOFF", "RAG_COSINE_DISTANCE_CUTOFF", "RAG_HYBRID", "RAG_MAX_HOPS"):
        monkeypatch.delenv(name, raising=False)
    config=get_retrieval_config()
    assert (config.candidate_count, config.final_context_count, config.max_context_chars) == (10, 6, 14000)
    assert config.relevance_cutoff is None and config.hybrid_enabled is False
    assert config.max_multihop_iterations == 2 and config.exact_id_search is True


def test_code_defaults_match_documented_defaults(monkeypatch):
    for name in ("RAG_CANDIDATE_COUNT", "RAG_CONTEXT_COUNT", "RAG_MAX_HOPS", "RAG_EXACT_ID_SEARCH"):
        monkeypatch.delenv(name, raising=False)
    config = get_retrieval_config()
    assert (config.candidate_count, config.final_context_count) == (10, 6)


def test_cutoff_uses_raw_cosine_distances():
    rows = [{"text":"near","distance":0.2}, {"text":"far","distance":1.2}]
    assert [x["text"] for x in select_context(rows, 5, 1000, cutoff=0.5)] == ["near"]


class FakeModel:
    def encode(self, texts, normalize_embeddings=True): return [[float(len(texts[0]))]]


class FakeCollection:
    def __init__(self, rows): self.rows = rows
    def count(self): return len(self.rows)
    def query(self, query_embeddings, n_results, include):
        rows = self.rows[:n_results]
        return {"ids":[[x[0] for x in rows]], "documents":[[x[1] for x in rows]],
                "metadatas":[[x[2] for x in rows]], "distances":[[x[3] for x in rows]]}


def test_empty_fewer_than_requested_and_bounded_followup():
    empty = retrieve("x", FakeModel(), FakeCollection([]), RetrievalConfig())
    assert empty["diagnostics"]["no_evidence"]
    coll = FakeCollection([("a", "Project Juniper uses VHS-P411", {"filename":"notes.txt"}, .1),
                           ("b", "VHS-P411 battery life 21 hours", {"filename":"catalog.json"}, .2)])
    result = retrieve("device battery life?", FakeModel(), coll,
                      RetrievalConfig(candidate_count=1, final_context_count=1, max_multihop_iterations=1))
    assert result["diagnostics"]["multihop_iterations"] <= 1
    assert len(result["contexts"]) == 1


class FilteringCollection(FakeCollection):
    """Fake store that also supports Chroma's where_document $contains filter."""
    def query(self, query_embeddings, n_results, include, where_document=None):
        rows = self.rows
        if where_document:
            rows = [r for r in rows if where_document["$contains"] in r[1]]
        rows = rows[:n_results]
        return {"ids":[[x[0] for x in rows]], "documents":[[x[1] for x in rows]],
                "metadatas":[[x[2] for x in rows]], "distances":[[x[3] for x in rows]]}


ROWS = [("a", "Project Juniper uses VHS-P411", {"filename":"notes.txt"}, .1),
        ("b", "Leave policy: 18 days", {"filename":"policy.pdf"}, .2),
        ("c", "employee_id: MS-E104\nassessment_score: 710", {"filename":"training.csv"}, .9)]


def test_exact_identifier_match_leads_context():
    result = retrieve("What did MS-E104 score?", FakeModel(), FilteringCollection(ROWS),
                      RetrievalConfig(candidate_count=2, final_context_count=2, max_multihop_iterations=0))
    assert result["contexts"][0]["id"] == "c"
    assert result["diagnostics"]["exact_id_matches"] == 1
    assert result["diagnostics"]["strategy"].startswith("exact_id")


def test_unknown_identifier_abstains_without_context():
    result = retrieve("What is the salary of MS-E999?", FakeModel(), FilteringCollection(ROWS), RetrievalConfig())
    assert result["contexts"] == [] and result["diagnostics"]["no_evidence"]
    assert result["diagnostics"]["missing_identifiers"] == ["MS-E999"]
    assert result["diagnostics"]["strategy"] == "exact_id_not_found"


def test_exact_search_can_be_disabled_and_ignores_ordinary_words():
    off = retrieve("What is the salary of MS-E999?", FakeModel(), FilteringCollection(ROWS),
                   RetrievalConfig(exact_id_search=False, max_multihop_iterations=0))
    assert off["contexts"]
    words = retrieve("What is the follow-up process for COVID-related leave?", FakeModel(),
                     FilteringCollection(ROWS), RetrievalConfig(max_multihop_iterations=0))
    assert words["contexts"] and words["diagnostics"]["missing_identifiers"] == []


def test_store_without_filter_support_falls_back_to_semantic():
    result = retrieve("What is MS-E999?", FakeModel(), FakeCollection(ROWS),
                      RetrievalConfig(max_multihop_iterations=0))
    assert result["contexts"] and result["diagnostics"]["strategy"] == "semantic"
