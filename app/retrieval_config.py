"""Validated, environment-overridable retrieval settings."""
from dataclasses import dataclass
import os

from app.settings import CHUNKING_VERSION


@dataclass(frozen=True)
class RetrievalConfig:
    candidate_count: int = 10
    final_context_count: int = 6
    relevance_cutoff: float | None = None  # cosine distance for active collection
    max_context_chars: int = 14000
    hybrid_enabled: bool = False
    max_multihop_iterations: int = 2
    exact_id_search: bool = True
    version: str = CHUNKING_VERSION

    def __post_init__(self):
        if self.candidate_count < 1 or self.final_context_count < 1:
            raise ValueError("retrieval counts must be positive")
        if self.relevance_cutoff is not None and self.relevance_cutoff < 0:
            raise ValueError("relevance_cutoff must be non-negative squared L2")
        if self.max_context_chars < 1 or self.max_multihop_iterations < 0:
            raise ValueError("context budget must be positive and iterations non-negative")


def get_retrieval_config():
    def optional_float(name):
        value = os.getenv(name)
        return float(value) if value else None
    cutoff = optional_float("RAG_COSINE_DISTANCE_CUTOFF")
    if cutoff is None:
        cutoff = optional_float("RAG_L2_CUTOFF")  # legacy setting name
    return RetrievalConfig(
        candidate_count=int(os.getenv("RAG_CANDIDATE_COUNT", "10")),
        final_context_count=int(os.getenv("RAG_CONTEXT_COUNT", "6")),
        relevance_cutoff=cutoff,
        max_context_chars=int(os.getenv("RAG_MAX_CONTEXT_CHARS", "14000")),
        hybrid_enabled=os.getenv("RAG_HYBRID", "false").lower() == "true",
        max_multihop_iterations=int(os.getenv("RAG_MAX_HOPS", "2")),
        exact_id_search=os.getenv("RAG_EXACT_ID_SEARCH", "true").lower() == "true",
    )
