"""Retrieval independent of answer generation."""
import re
from time import perf_counter
from app.context_selection import select_context
from app.retrieval_config import get_retrieval_config

# Record identifiers such as MS-E104, E-1042, VHS-P411 or ERR-999: uppercase prefix, a hyphen and a
# code containing at least one digit. Case-sensitive, so ordinary words like "follow-up" never match.
IDENTIFIER = re.compile(r"\b[A-Z]{1,8}-(?=[A-Z0-9]*\d)[A-Z0-9]{2,12}\b")
MAX_QUESTION_IDS = 3
FOLLOWUP_SLOT = 3  # follow-up evidence is placed after the three strongest first-pass chunks


def _rows(result):
    return [{"id": i, "text": text or "", "metadata": meta or {}, "distance": float(dist)}
            for i, text, meta, dist in zip(result["ids"][0], result["documents"][0],
                                           result["metadatas"][0], result["distances"][0])]


def _query(collection, embedding, count):
    n = min(count, collection.count())
    if not n:
        return []
    return _rows(collection.query(query_embeddings=embedding, n_results=n,
                                  include=["documents", "metadatas", "distances"]))


def _exact_query(collection, embedding, identifier, count):
    """Nearest chunks that literally contain the identifier, or None if the store cannot filter."""
    try:
        result = collection.query(query_embeddings=embedding, n_results=min(count, collection.count()),
                                  where_document={"$contains": identifier},
                                  include=["documents", "metadatas", "distances"])
    except Exception:
        return None
    return _rows(result)


def _embedding(model, text):
    if hasattr(model, "embed_query"):
        encoded = model.embed_query(text)
        return [encoded]
    encoded = model.encode([text], normalize_embeddings=True)
    return encoded.tolist() if hasattr(encoded, "tolist") else encoded


def _unique(rows, seen):
    fresh = [row for row in rows if row["id"] not in seen]
    seen.update(row["id"] for row in fresh)
    return fresh


def retrieve(question, model, collection, config=None):
    config = config or get_retrieval_config()
    start = perf_counter()

    def result(chosen, candidates, strategy, hops=0, exact_matches=0, missing_ids=()):
        return {"contexts": chosen, "diagnostics": {
            "strategy": strategy, "candidate_count": len(candidates),
            "selected_context_count": len(chosen),
            "filtered_chunk_count": max(0, len(candidates) - len(chosen)),
            "retrieval_latency_ms": round((perf_counter() - start) * 1000, 2),
            "multihop_iterations": hops, "exact_id_matches": exact_matches,
            "missing_identifiers": list(missing_ids),
            "config_version": config.version, "no_evidence": not chosen}}

    if not collection.count():
        return result([], [], "semantic")
    query_embedding = _embedding(model, question)
    seen = set()
    strategy = ["semantic"]

    # 1. Exact identifier search: embeddings are weak at codes like MS-E104, so chunks that literally
    #    contain an identifier named in the question are retrieved first.
    exact, missing, searched = [], [], 0
    question_ids = list(dict.fromkeys(IDENTIFIER.findall(question)))[:MAX_QUESTION_IDS]
    if config.exact_id_search:
        for identifier in question_ids:
            rows = _exact_query(collection, query_embedding, identifier, config.candidate_count)
            if rows is None:
                continue
            searched += 1
            if rows:
                exact.extend(_unique(rows, seen))
            else:
                missing.append(identifier)
        if exact:
            strategy.insert(0, "exact_id")
        # Every identifier was searched and none occurs in any document: there is no evidence, so
        # abstain here instead of handing loosely similar chunks to the model.
        if question_ids and searched == len(question_ids) and len(missing) == len(question_ids):
            return result([], [], "exact_id_not_found", missing_ids=missing)

    first_pass = _unique(_query(collection, query_embedding, config.candidate_count), seen)

    # 2. Bounded follow-up: identifiers found in the strongest evidence (for example the device a
    #    project uses) are searched once each, so a fact stored in a second document can be reached.
    followups, hops = [], 0
    if config.max_multihop_iterations:
        leading = (exact + first_pass)[:FOLLOWUP_SLOT]
        found = [x for c in leading for x in IDENTIFIER.findall(c["text"]) if x not in question_ids]
        for identifier in list(dict.fromkeys(found))[:config.max_multihop_iterations]:
            fresh = _unique(_query(collection, _embedding(model, identifier), config.candidate_count), seen)
            if fresh:
                followups.append(fresh[0])
                hops += 1
        if hops:
            strategy.append("identifier_followup")

    # Exact matches lead; the best follow-up chunks are placed right after the strongest first-pass
    # chunks so they fit inside the context limit instead of being appended past it.
    ordered = exact + first_pass[:FOLLOWUP_SLOT] + followups + first_pass[FOLLOWUP_SLOT:]
    chosen = select_context(ordered, config.final_context_count, config.max_context_chars,
                            config.relevance_cutoff)
    return result(chosen, ordered, "+".join(strategy), hops, len(exact), missing)
