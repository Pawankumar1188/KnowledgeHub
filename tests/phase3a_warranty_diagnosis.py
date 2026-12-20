"""Trace warranty RAG stages on an isolated mixed product/mobility corpus."""
import json, os, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import chromadb, requests
from app import rag_service
from app.claim_extraction import extract_claims
from app.retrieval import retrieve as real_retrieve


def load_json_chunks(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    catalog=load_json_chunks(ROOT/"data/chunks/c410d9f95fce402da94686a46ad465d5.json")
    scooter=load_json_chunks(ROOT/"data/chunks/e1b1b7130a1049b8b9cb1565e062085d.json")
    rows=[catalog[1], next(x for x in scooter if "3 years or 30,000 km" in x["text"]),
          next(x for x in scooter if "diagnostic report" in x["text"])]
    for row in rows:
        row.setdefault("source_locator", f"Page {row['page_number']}" if row.get("page_number") else "")
    rows.append({"chunk_id":"unrelated-legacy-warranty","document_id":"legacy-vehicle","filename":"Legacy_Vehicle_Warranty.pdf",
                 "file_type":"pdf","source_locator":"Page 1","text":"Legacy vehicle coverage: 36 months or 30,000 km, whichever occurs first. This warranty applies only to the old road vehicle program."})
    report={"corpus":[{"filename":x["filename"],"chunk_id":x["chunk_id"],"locator":x["source_locator"],"text":x["text"]} for x in rows],"runs":[]}
    with tempfile.TemporaryDirectory(prefix="phase3a-warranty-isolated-",ignore_cleanup_errors=True) as tmp:
        client=chromadb.PersistentClient(path=str(Path(tmp)/"chroma"))
        collection=client.create_collection("warranty_mixed",metadata={"hnsw:space":"l2"},embedding_function=None)
        model=rag_service.get_embedding_model()
        vectors=model.encode([x["text"] for x in rows],normalize_embeddings=True).tolist()
        ids=[x["chunk_id"] for x in rows]
        metas=[{k:v for k,v in x.items() if k not in {"text","chunk_id"}}|{"chunk_id":x["chunk_id"]} for x in rows]
        collection.add(ids=ids,embeddings=vectors,documents=[x["text"] for x in rows],metadatas=metas)
        old_get,old_retrieve,old_post=rag_service.get_collection,rag_service.retrieve,requests.post
        old_env={k:os.environ.get(k) for k in ("RAG_CANDIDATE_COUNT","RAG_CONTEXT_COUNT","RAG_MAX_HOPS")}
        try:
            rag_service.get_collection=lambda:collection
            def trace_retrieve(question, model, collection):
                n=min(int(os.getenv("RAG_CANDIDATE_COUNT","5")),collection.count())
                raw=collection.query(query_embeddings=model.encode([question],normalize_embeddings=True).tolist(),n_results=n,
                                     include=["documents","metadatas","distances"])
                result=real_retrieve(question,model,collection)
                current["initial_candidates"]=[{"chunk_id":cid,"filename":meta.get("filename"),"locator":meta.get("source_locator"),"distance":dist,"text":text}
                    for cid,text,meta,dist in zip(raw["ids"][0],raw["documents"][0],raw["metadatas"][0],raw["distances"][0])]
                current["selected_context"]=[{"chunk_id":x["id"],"filename":x["metadata"].get("filename"),"locator":x["metadata"].get("source_locator"),"text":x["text"]} for x in result["contexts"]]
                current["retrieval_diagnostics"]=result["diagnostics"]
                return result
            rag_service.retrieve=trace_retrieve
            def traced_post(url,*args,**kwargs):
                response=old_post(url,*args,**kwargs)
                if "system" in kwargs.get("json",{}): current["original_generated_answer"]=response.json().get("response","")
                return response
            requests.post=traced_post
            questions=["What is the warranty of Nimbus Edge Plus (VHS-P411)?",
                       "Is the warranty of Nimbus Edge Plus 36 months or 30,000 km, whichever occurs first?"]
            for hops in (0,1):
                os.environ["RAG_CANDIDATE_COUNT"]="5"; os.environ["RAG_CONTEXT_COUNT"]="5"; os.environ["RAG_MAX_HOPS"]=str(hops)
                for question in questions:
                    current={"question":question,"max_multihop_iterations":hops}
                    result=rag_service.answer_question(question)
                    generated=current.get("original_generated_answer","")
                    current.update({"extracted_claims":extract_claims(generated),"final_answer":result["answer"],
                        "grounding_status":result["grounding_status"],"claims_verified":result["claims_verified"],
                        "claims_rejected":result["claims_rejected"],"grounding_details":result["grounding_details"],
                        "citations_used":result["citations_used"],"retrieved_sources":result["retrieved_sources"],
                        "verification_latency_ms":result["verification_latency_ms"]})
                    report["runs"].append(current)
            summary={"corpus":[{"filename":x["filename"],"chunk_id":x["chunk_id"],"locator":x["source_locator"]} for x in rows],
                     "runs":[{"question":r.get("question"),"max_multihop_iterations":r.get("max_multihop_iterations"),
                        "initial_candidates":[{k:x.get(k) for k in ("chunk_id","filename","locator","distance")} for x in r.get("initial_candidates",[])],
                        "selected_context":[{k:x.get(k) for k in ("chunk_id","filename","locator")} for x in r.get("selected_context",[])],
                        "retrieval_diagnostics":r.get("retrieval_diagnostics"),"original_generated_answer":r.get("original_generated_answer"),
                        "extracted_claims":[{k:c.get(k) for k in ("claim","citations","subject_context")} for c in r.get("extracted_claims",[])],
                        "retrieved_sources":[{k:s.get(k) for k in ("label","filename","document_id","chunk_id","source_locator")} for s in r.get("retrieved_sources",[])],
                        "grounding_details":[{k:d.get(k) for k in ("claim","sources","verdict","evidence_ids")} for d in r.get("grounding_details",[])],
                        "final_answer":r.get("final_answer"),"grounding_status":r.get("grounding_status"),
                        "citations_used":r.get("citations_used"),"verification_latency_ms":r.get("verification_latency_ms")}
                        for r in report["runs"]]}
            print(json.dumps(summary,indent=2))
        finally:
            requests.post=old_post; rag_service.get_collection=old_get; rag_service.retrieve=old_retrieve
            for key,value in old_env.items():
                if value is None: os.environ.pop(key,None)
                else: os.environ[key]=value
            del collection,client

if __name__=="__main__": main()
