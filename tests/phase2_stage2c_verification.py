"""Stage 2C live regression and 120-chunk retrieval challenge (isolated Chroma)."""
import csv
import gc
import io
import json
import os
import re
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import chromadb
import requests

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app.chunking import split_into_chunks
from app.document_parsers import parse_document
from app.rag_service import get_embedding_model
from app.retrieval import retrieve
from app.retrieval_config import RetrievalConfig
from app import rag_service

FIXTURE=ROOT/"tests"/"fixtures"/"stage2c_manual_regressions.json"
REPORT_DIR=Path(os.getenv("STAGE2C_REPORT_DIR",str(ROOT/"reports")))
OUT=REPORT_DIR/"stage2c_regression.json"
CHALLENGE_OUT=REPORT_DIR/"retrieval_challenge_stage2c.json"
ENV_DEFAULTS={"RAG_CANDIDATE_COUNT":"5","RAG_CONTEXT_COUNT":"5","RAG_MAX_CONTEXT_CHARS":"3000","RAG_MAX_HOPS":"0","RAG_HYBRID":"false"}


@contextmanager
def isolated_store():
    with tempfile.TemporaryDirectory(prefix="stage2c-manual-") as temp:
        try:
            yield temp
        finally:
            gc.collect()
            for system in list(chromadb.api.client.SharedSystemClient._identifier_to_system.values()):
                system.stop()
            chromadb.api.client.SharedSystemClient.clear_system_cache()


def payload_for(doc):
    kind=doc["type"]
    if kind=="json": return json.dumps(doc["records"]).encode()
    if kind=="txt": return doc["text"].encode()
    if kind=="csv":
        out=io.StringIO(); writer=csv.writer(out); writer.writerow(doc["headers"]); writer.writerows(doc["rows"]); return out.getvalue().encode()
    if kind=="pdf":
        import pymupdf
        pdf=pymupdf.open(); pdf.new_page().insert_text((60,60),doc["text"]); data=pdf.tobytes(); pdf.close(); return data
    if kind=="docx":
        from docx import Document
        d=Document()
        for paragraph in doc["paragraphs"]: d.add_paragraph(paragraph)
        out=io.BytesIO(); d.save(out); return out.getvalue()
    raise ValueError(kind)


def make_rows(model,docs):
    rows=[]
    for doc in docs:
        ext=doc["type"]; filename=doc["filename"]
        for si,seg in enumerate(parse_document(filename,ext,payload_for(doc)),1):
            for ci,text in enumerate(split_into_chunks(seg.text),1):
                rows.append({"id":f"{filename}-{si}-{ci}","text":text,
                    "metadata":{"filename":filename,"file_type":ext,"source_locator":seg.locator,**seg.metadata}})
    embeddings=[]
    for start in range(0,len(rows),32): embeddings.extend(model.encode([x["text"] for x in rows[start:start+32]],normalize_embeddings=True).tolist())
    return rows,embeddings


def raw_top(collection,model,question,k=5):
    q=model.encode([question],normalize_embeddings=True).tolist()
    result=collection.query(query_embeddings=q,n_results=min(k,collection.count()),include=["documents","metadatas","distances"])
    return [{"text":t,"metadata":m or {},"distance":float(d)} for t,m,d in zip(result["documents"][0],result["metadatas"][0],result["distances"][0])]


def normalized(text): return re.sub(r"\s+"," ",text).strip().lower()


def run_answer_case(case,model,collection,hop_limit=0):
    config=RetrievalConfig(candidate_count=5,final_context_count=10 if hop_limit else 5,max_context_chars=3000,max_multihop_iterations=hop_limit)
    raw=raw_top(collection,model,case["question"],5)
    started=time.perf_counter()
    retrieval=retrieve(case["question"],model,collection,config)
    retrieval_ms=(time.perf_counter()-started)*1000
    prior=rag_service.get_collection
    prior_post=requests.post
    trace={}
    rag_service.get_collection=lambda:collection
    def traced_post(url,*args,**kwargs):
        response=prior_post(url,*args,**kwargs)
        if "system" in kwargs.get("json",{}): trace["original_generated_answer"]=response.json().get("response","")
        return response
    requests.post=traced_post
    old_hops=os.environ.get("RAG_MAX_HOPS"); old_context=os.environ.get("RAG_CONTEXT_COUNT")
    os.environ["RAG_MAX_HOPS"]=str(hop_limit)
    os.environ["RAG_CONTEXT_COUNT"]="10" if hop_limit else "5"
    try: answer=rag_service.answer_question(case["question"])
    finally:
        rag_service.get_collection=prior
        requests.post=prior_post
        if old_hops is None: os.environ.pop("RAG_MAX_HOPS",None)
        else: os.environ["RAG_MAX_HOPS"]=old_hops
        if old_context is None: os.environ.pop("RAG_CONTEXT_COUNT",None)
        else: os.environ["RAG_CONTEXT_COUNT"]=old_context
    expected=case.get("expected_sources",[case.get("expected_source")] if case.get("expected_source") else [])
    expected_locators=case.get("expected_locators",{})
    selected=[x["metadata"].get("filename","") for x in retrieval["contexts"]]
    raw_sources=[x["metadata"].get("filename","") for x in raw]
    selected_pairs={(x["metadata"].get("filename",""),x["metadata"].get("source_locator","")) for x in retrieval["contexts"]}
    raw_pairs={(x["metadata"].get("filename",""),x["metadata"].get("source_locator","")) for x in raw}
    answer_norm=normalized(answer["answer"])
    expected_facts=case.get("expected_facts",[case.get("expected_fact")] if case.get("expected_fact") else [])
    facts_ok=all(normalized(f) in answer_norm for f in expected_facts)
    forbidden=[f for f in case.get("forbidden_patterns",[]) if normalized(f) in answer_norm]
    abstained=answer_norm==normalized(case.get("expected_abstention","")) if case.get("expected_abstention") else False
    correct=abstained if case.get("expected_abstention") else facts_ok and not forbidden
    expected_pairs={(name,expected_locators[name]) for name in expected if name in expected_locators}
    retrieved_expected=set(expected).issubset(set(selected)) and expected_pairs.issubset(selected_pairs)
    raw_expected=set(expected).issubset(set(raw_sources)) and expected_pairs.issubset(raw_pairs)
    sources={s["label"]:s["filename"] for s in answer["retrieved_sources"]}
    cited_docs={sources[label] for label in answer["citations_used"] if label in sources}
    citation_support=bool(expected) and set(expected).issubset(cited_docs)
    grounding_status=answer.get("grounding_status")
    grounding_ok=(not expected and abstained) or grounding_status=="supported_by_verifier"
    classification=[]
    if expected and not raw_expected: classification.append("retrieval_failure")
    elif expected and not retrieved_expected: classification.append("context_selection_failure")
    if len(expected)>1 and not retrieved_expected: classification.append("cross_document_evidence_failure")
    if not correct: classification.append("llm_generation_failure")
    if expected and (not citation_support or answer["citation_status"]!="valid" or not grounding_ok):
        classification.append("citation_grounding_failure")
    if not expected and not abstained: classification.append("insufficient_evidence_abstention_failure")
    return {"id":case["id"],"question":case["question"],"expected_sources":expected,"expected_locators":expected_locators,
        "expected_facts":expected_facts,"raw_candidates":[{"filename":x["metadata"].get("filename"),"locator":x["metadata"].get("source_locator"),"distance":x["distance"],"text":x["text"]} for x in raw],
        "selected_context":[{"filename":x["metadata"].get("filename"),"locator":x["metadata"].get("source_locator"),"text":x["text"]} for x in retrieval["contexts"]],
        "answer":answer["answer"],"citation_status":answer["citation_status"],"citations_used":answer["citations_used"],
        "original_generated_answer":trace.get("original_generated_answer"),
        "grounding_status":grounding_status,"verification_latency_ms":answer.get("verification_latency_ms"),
        "grounding_details":answer.get("grounding_details"),"claims_verified":answer.get("claims_verified"),"claims_rejected":answer.get("claims_rejected"),
        "citation_label_sources":sources,"expected_sources_selected":retrieved_expected,"expected_sources_in_top5":raw_expected,
        "facts_correct":correct,"citation_support_by_source":citation_support,"forbidden_claims":forbidden,
        "selected_irrelevant_source_count":len(set(selected)-set(expected)),
        "retrieval_diagnostics":retrieval["diagnostics"],"retrieval_latency_ms":round(retrieval_ms,2),
        "classification":classification,"passed":correct and (not expected or citation_support) and grounding_ok}


def challenge_rows(regression_rows):
    target=[]
    for r in regression_rows:
        if r["metadata"]["filename"] in {"VHS_Product_Catalog.json","Project_Juniper_Notes.txt","Legacy_Vehicle_Warranty.pdf"}:
            target.append(r)
    # 19 distinct distractor records x 6 overlapping snippets = 114 distractor chunks.
    for di in range(19):
        for pi in range(6):
            product=410+(di%7)
            txt=(f"Archive reference A{di:02d}-{pi:02d}: Nimbus Edge model VHS-P{product} has battery runtime {8+(di+pi)%15} hours. "
                 f"Policy draft {di} describes warranty coverage of {12+(di*3+pi)%36} months and a {10000+(di+pi)*1000} km service interval. "
                 f"Employee E-{1000+di*10+pi} is assigned to region {['North','South','East','West'][(di+pi)%4]}; stock SKU INV-{7000+di*10+pi} is {5+di+pi} units. "
                 f"Project {['Juniper','Kestrel','Maple','Orion'][(di+pi)%4]} references product P-{product}; this archive is a distractor record.")
            target.append({"id":f"distractor-{di}-{pi}","text":txt,"metadata":{"filename":f"archive_{di:02d}.txt","file_type":"txt","source_locator":f"Lines {pi+1}-{pi+1}"}})
    target.extend([
        {"id":"challenge-employee","text":"Employee ID: E-1042\nDepartment: Research\nManager: Noah Patel\nLocation: Boston",
         "metadata":{"filename":"Challenge_Employees.csv","file_type":"csv","source_locator":"Row 2"}},
        {"id":"challenge-error","text":"Error code ERR-208 indicates a pressure sensor timeout. Inspect connector J4 and restart the sensor service.",
         "metadata":{"filename":"Challenge_Support.docx","file_type":"docx","source_locator":"Paragraph 1"}},
        {"id":"challenge-policy","text":"Company leave policy: standard full-time employees receive 24 annual leave days. Historical draft: 20 days.",
         "metadata":{"filename":"Challenge_Policy.pdf","file_type":"pdf","source_locator":"Page 1"}}
    ])
    return target


def retrieval_metrics(rows):
    ans=[x for x in rows if x["required_sources"]]
    noans=[x for x in rows if not x["required_sources"]]
    recalls=[]; hits=[]; precisions=[]; reciprocal=[]; cross=[]
    for r in ans:
        expected=set(r["required_sources"]); got=r["retrieved_sources"]
        overlap=expected & set(got); hits.append(bool(overlap)); recalls.append(len(overlap)/len(expected))
        precisions.append(len(overlap)/max(1,len(got)))
        ranks=[i+1 for i,s in enumerate(got) if s in expected]; reciprocal.append(1/min(ranks) if ranks else 0)
        if len(expected)>1: cross.append(expected.issubset(set(got)))
    return {"answerable_count":len(ans),"unanswerable_count":len(noans),"hit_rate_at_5":sum(hits)/max(1,len(hits)),
        "recall_at_5":sum(recalls)/max(1,len(recalls)),"precision_at_5":sum(precisions)/max(1,len(precisions)),
        "mrr":sum(reciprocal)/max(1,len(reciprocal)),"cross_document_evidence_coverage":sum(cross)/max(1,len(cross)),
        "no_evidence_detection_rate":sum(r["no_evidence"] for r in noans)/max(1,len(noans)),
        "irrelevant_context_rate":sum(r["irrelevant"] for r in ans)/max(1,len(ans))}


def main():
    fixture=json.loads(FIXTURE.read_text(encoding="utf-8")); model=get_embedding_model()
    prior_env={k:os.environ.get(k) for k in list(ENV_DEFAULTS)+["RAG_L2_CUTOFF"]}
    os.environ.update(ENV_DEFAULTS); os.environ.pop("RAG_L2_CUTOFF",None)
    original_db=rag_service.DB_DIR; original_get=rag_service.get_collection
    reports={"version":fixture["version"],"cases":[]}
    try:
        with isolated_store() as temp:
            client=chromadb.PersistentClient(path=str(Path(temp)/"chroma"))
            manual=client.create_collection(name="manual_regression",metadata={"hnsw:space":"l2"},embedding_function=None)
            rows,embeds=make_rows(model,fixture["documents"])
            manual.add(ids=[x["id"] for x in rows],embeddings=embeds,documents=[x["text"] for x in rows],metadatas=[x["metadata"] for x in rows])
            reports["corpus"]={"documents":len(fixture["documents"]),"chunks":len(rows),"storage":"temporary isolated Chroma"}
            for case in fixture["cases"]: reports["cases"].append(run_answer_case(case,model,manual,0))
            cross=next(x for x in fixture["cases"] if x["id"]=="juniper_cross_document")
            reports["cross_document_default"] = next(x for x in reports["cases"] if x["id"]=="juniper_cross_document")
            reports["cross_document_multihop"] = run_answer_case(cross,model,manual,1)
            # Build separate 120+ chunk retrieval challenge collection. The
            # regression labels are carried into both strategies unchanged.
            crows=challenge_rows(rows)
            if not 100<=len(crows)<=200: raise AssertionError(f"challenge size out of range: {len(crows)}")
            challenge=client.create_collection(name="challenge_"+uuid.uuid4().hex[:8],metadata={"hnsw:space":"l2"},embedding_function=None)
            cemb=[]
            for start in range(0,len(crows),32): cemb.extend(model.encode([x["text"] for x in crows[start:start+32]],normalize_embeddings=True).tolist())
            challenge.add(ids=[x["id"] for x in crows],embeddings=cemb,documents=[x["text"] for x in crows],metadatas=[x["metadata"] for x in crows])
            eval_rows=[]
            challenge_cases=fixture["cases"]+[
                {"id":"challenge_employee_id","question":"Which department is employee E-1042 assigned to?","expected_source":"Challenge_Employees.csv"},
                {"id":"challenge_error_code","question":"What does error code ERR-208 indicate?","expected_source":"Challenge_Support.docx"},
                {"id":"challenge_policy_value","question":"How many annual leave days are in the current policy?","expected_source":"Challenge_Policy.pdf"}
            ]
            for case in challenge_cases:
                expected=case.get("expected_sources",[case.get("expected_source")] if case.get("expected_source") else [])
                q=case["question"]
                base=raw_top(challenge,model,q,5)
                improved=retrieve(q,model,challenge,RetrievalConfig(candidate_count=5,final_context_count=5,max_context_chars=3000,max_multihop_iterations=0))
                base_sources=list(dict.fromkeys(x["metadata"].get("filename","") for x in base))
                improved_sources=list(dict.fromkeys(x["metadata"].get("filename","") for x in improved["contexts"]))
                eval_rows.append({"id":case["id"],"question":q,"required_sources":expected,
                    "baseline_sources":base_sources,"improved_sources":improved_sources,
                    "baseline_latency_ms":None,"improved_latency_ms":improved["diagnostics"]["retrieval_latency_ms"],
                    "baseline_no_evidence":not base,"improved_no_evidence":improved["diagnostics"]["no_evidence"],
                    "baseline_irrelevant":sum(s not in expected for s in base_sources)/max(1,len(base_sources)),
                    "improved_irrelevant":sum(s not in expected for s in improved_sources)/max(1,len(improved_sources))})
            bmetrics=retrieval_metrics([{"required_sources":x["required_sources"],"retrieved_sources":x["baseline_sources"],"no_evidence":x["baseline_no_evidence"],"irrelevant":x["baseline_irrelevant"]} for x in eval_rows])
            imetrics=retrieval_metrics([{"required_sources":x["required_sources"],"retrieved_sources":x["improved_sources"],"no_evidence":x["improved_no_evidence"],"irrelevant":x["improved_irrelevant"]} for x in eval_rows])
            reports["challenge"]={"chunks":len(crows),"relevant_source_documents":6,"distractor_chunks":len(crows)-9,
                "method":"real MiniLM embeddings; real isolated Chroma; reconstructed top-five versus Stage 2A retrieval; same five cases",
                "baseline_metrics":bmetrics,"improved_metrics":imetrics,"per_query":eval_rows}
            OUT.parent.mkdir(exist_ok=True)
            OUT.write_text(json.dumps(reports,indent=2),encoding="utf-8")
            CHALLENGE_OUT.write_text(json.dumps(reports["challenge"],indent=2),encoding="utf-8")
            print(json.dumps({"manual_cases":[{"id":x["id"],"passed":x["passed"],"classification":x["classification"],"answer":x["answer"]} for x in reports["cases"]],
                "cross_document_default":{"sources":reports["cross_document_default"]["expected_sources_selected"],"iterations":reports["cross_document_default"]["retrieval_diagnostics"]["multihop_iterations"],"latency_ms":reports["cross_document_default"]["retrieval_latency_ms"],"passed":reports["cross_document_default"]["passed"]},
                "cross_document_multihop":{"sources":reports["cross_document_multihop"]["expected_sources_selected"],"iterations":reports["cross_document_multihop"]["retrieval_diagnostics"]["multihop_iterations"],"latency_ms":reports["cross_document_multihop"]["retrieval_latency_ms"],"passed":reports["cross_document_multihop"]["passed"]},
                "challenge_chunks":len(crows),"baseline":bmetrics,"improved":imetrics},indent=2))
            del challenge; del manual; del client
    finally:
        rag_service.DB_DIR=original_db
        rag_service.get_collection=original_get
        rag_service.get_collection.cache_clear(); rag_service.get_client.cache_clear()
        for key,value in prior_env.items():
            if value is None: os.environ.pop(key,None)
            else: os.environ[key]=value

if __name__=="__main__": main()
