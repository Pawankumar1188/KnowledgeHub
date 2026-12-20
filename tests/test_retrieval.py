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
    assert config.max_multihop_iterations == 0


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
