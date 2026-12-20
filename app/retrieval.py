"""Retrieval independent of answer generation."""
import re
from time import perf_counter
from app.context_selection import select_context
from app.retrieval_config import get_retrieval_config

IDENTIFIER = re.compile(r"\b[A-Z]{2,8}-[A-Z0-9]{2,12}\b", re.I)

def _query(collection, embedding, count):
    n = min(count, collection.count())
    if not n:
        return []
    result = collection.query(query_embeddings=embedding, n_results=n,
                              include=["documents", "metadatas", "distances"])
    return [{"id": i, "text": text or "", "metadata": meta or {}, "distance": float(dist)}
            for i, text, meta, dist in zip(result["ids"][0], result["documents"][0],
                                           result["metadatas"][0], result["distances"][0])]

def _embedding(model, text):
    if hasattr(model, "embed_query"):
        encoded = model.embed_query(text)
        return [encoded]
    encoded = model.encode([text], normalize_embeddings=True)
    return encoded.tolist() if hasattr(encoded, "tolist") else encoded

def retrieve(question, model, collection, config=None):
    config = config or get_retrieval_config()
    start = perf_counter()
    if not collection.count():
        return {"contexts": [], "diagnostics": {"strategy":"semantic", "candidate_count":0,
            "selected_context_count":0,"filtered_chunk_count":0,"retrieval_latency_ms":0,
            "multihop_iterations":0,"config_version":config.version,"no_evidence":True}}
    candidates = _query(collection, _embedding(model, question), config.candidate_count)
    hops = 0
    # Follow only identifiers literally present in first-pass evidence; never generate new entities.
    if config.max_multihop_iterations and candidates:
        ids = list(dict.fromkeys(x for c in candidates[:3] for x in IDENTIFIER.findall(c["text"])))
        seen = {c["id"] for c in candidates}
        for identifier in ids[:config.max_multihop_iterations]:
            extra = _query(collection, _embedding(model, identifier), config.candidate_count)
            new = [c for c in extra if c["id"] not in seen]
            if new:
                candidates.extend(new); seen.update(c["id"] for c in new); hops += 1
    chosen = select_context(candidates, config.final_context_count, config.max_context_chars, config.relevance_cutoff)
    elapsed = (perf_counter()-start)*1000
    return {"contexts": chosen, "diagnostics": {"strategy":"semantic+bounded_identifier_followup" if hops else "semantic",
        "candidate_count":len(candidates),"selected_context_count":len(chosen),
        "filtered_chunk_count":max(0,len(candidates)-len(chosen)),"retrieval_latency_ms":round(elapsed,2),
        "multihop_iterations":hops,"config_version":config.version,"no_evidence":not chosen}}
