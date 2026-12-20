"""Real MiniLM/Chroma retrieval benchmark; all database files are temporary."""
import csv
import gc
from contextlib import contextmanager
import io
import json
import statistics
import sys
import time
import uuid
from pathlib import Path

import chromadb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.chunking import split_into_chunks
from app.document_parsers import parse_document
from app.retrieval import retrieve
from app.retrieval_config import RetrievalConfig
from app.rag_service import get_embedding_model

FIXTURE = ROOT / "tests" / "fixtures" / "retrieval_evaluation.json"
REPORTS = ROOT / "reports"


def corpus_payloads():
    import pymupdf
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((60, 60), """Company policy: Standard full-time annual leave allowance is 24 days.
Standard equipment warranty is 24 months from delivery. Home office equipment reimbursement limit is 900 dollars per employee.
Annual learning budget is 1200 dollars per employee. Internal support requests normally receive a response within 2 business days.
Historical policy draft: leave allowance was 20 days and equipment coverage was 12 months; this draft is superseded.""")
    pdf_bytes = pdf.tobytes(); pdf.close()
    csv_data = "Employee ID,Name,Department,Manager,Salary Band Midpoint,Location,Tenure Years\nE-1042,Ava Chen,Research,Noah Patel,128000,Boston,4\nE-2088,Leo Martin,Operations,Maya Singh,96000,Austin,7\nE-3191,Nia Brooks,Finance,Eli Turner,112000,Denver,3\nE-4407,Omar Diaz,Engineering,Zoe Kim,142000,Seattle,5\n"
    products = [
        {"product_id":"VHS-P411","name":"Nimbus Edge Plus","battery_life_hours":21,"warranty_months":36,"ports":4,"weight_kg":1.4},
        {"product_id":"VHS-P412","name":"Nimbus Edge Plus Pro","battery_life_hours":18,"warranty_months":24,"ports":6,"weight_kg":1.8},
        {"product_id":"VHS-P410","name":"Nimbus Edge","battery_life_hours":14,"warranty_months":12,"ports":3,"weight_kg":1.2},
        {"product_id":"VHS-P413","name":"Nimbus Edge Mini","battery_life_hours":9,"warranty_months":18,"ports":2,"weight_kg":0.8}
    ]
    xlsx_out = io.BytesIO()
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active; ws.title = "Inventory"
    ws.append(["Product ID","SKU","Supplier","Quantity","Bin","Reorder Point"])
    ws.append(["VHS-P411","INV-7001","Acme Components",48,"B-14",12])
    ws.append(["VHS-P412","INV-7002","Northwind Supply",31,"C-08",10])
    ws.append(["VHS-P410","INV-7003","Acme Components",17,"B-15",8])
    ws.append(["VHS-P413","INV-7004","Contoso Parts",62,"D-02",20])
    wb.save(xlsx_out)
    from docx import Document
    doc = Document()
    for paragraph in [
        "Sensor timeout recovery: restart the sensor service, confirm cable seating, then rerun diagnostics.",
        "Error code ERR-208 indicates a pressure sensor timeout; inspect connector J4 and restart the sensor service.",
        "Begin cooling checks when enclosure temperature exceeds 42 degrees Celsius; the normal threshold is 38 degrees Celsius.",
        "Error code ERR-412 indicates a calibration drift; run calibration routine CAL-7 and record the offset.",
        "Legacy draft said ERR-208 indicated low voltage; this diagnosis is superseded by the current procedure."
    ]: doc.add_paragraph(paragraph)
    docx_out = io.BytesIO(); doc.save(docx_out)
    txt = ("Project Juniper uses Nimbus Edge Plus, product VHS-P411.\n\n"
           "Juniper deployment is in the North Campus lab; its pilot starts in September.\n\n"
           "Project Kestrel uses Nimbus Edge Plus Pro, product VHS-P412.\n\n"
           "Kestrel operates from the South Campus workshop.\n\n"
           "An archived planning note says Juniper used Nimbus Edge, product VHS-P410; that note is superseded.")
    return {
        "policy.pdf": ("pdf", pdf_bytes), "employees.csv": ("csv", csv_data.encode()),
        "products.json": ("json", json.dumps(products).encode()),
        "inventory.xlsx": ("xlsx", xlsx_out.getvalue()), "support.docx": ("docx", docx_out.getvalue()),
        "projects.txt": ("txt", txt.encode())
    }


def chunks_for_corpus(model):
    docs, records, embeddings = [], [], []
    for filename, (kind, payload) in corpus_payloads().items():
        segments = parse_document(filename, kind, payload)
        for segment_no, segment in enumerate(segments, 1):
            for part_no, text in enumerate(split_into_chunks(segment.text), 1):
                metadata = {"filename":filename,"file_type":kind,"source_locator":segment.locator,**segment.metadata}
                docs.append(text); records.append({"id":f"{filename}-{segment_no}-{part_no}","text":text,"metadata":metadata})
    for start in range(0, len(docs), 32):
        embeddings.extend(model.encode(docs[start:start+32], normalize_embeddings=True).tolist())
    return records, embeddings


def metric_summary(rows, k=5):
    relevant = [r for r in rows if r["required_sources"]]
    if not relevant: relevant = rows
    hits=[]; recalls=[]; precisions=[]; rrs=[]; correct=[]; cross=[]
    for row in relevant:
        expected=set(row["required_sources"])
        if not expected:
            continue
        got=row["retrieved_sources"][:k]
        gotset=set(got)
        hits.append(bool(expected & gotset))
        recalls.append(len(expected & gotset)/len(expected))
        precisions.append(len(expected & gotset)/max(1,len(got)))
        ranks=[i+1 for i,x in enumerate(got) if x in expected]
        rrs.append(1/min(ranks) if ranks else 0)
        correct.append(expected.issubset(gotset))
        if len(expected)>1: cross.append(expected.issubset(gotset))
    unanswerable=[r for r in rows if not r["required_sources"]]
    answerable=[r for r in rows if r["required_sources"]]
    return {"document_level":True,"answerable_query_count":len(answerable),
        "hit_rate_at_k":sum(hits)/max(1,len(hits)),"recall_at_k":sum(recalls)/max(1,len(recalls)),
        "precision_at_k":sum(precisions)/max(1,len(precisions)),"mrr":sum(rrs)/max(1,len(rrs)),
        "correct_source_retrieval_rate":sum(correct)/max(1,len(correct)),
        "cross_document_evidence_coverage":sum(cross)/max(1,len(cross)),
        "cross_document_query_count":len(cross),
        "irrelevant_context_rate":sum(r["irrelevant_context_rate"] for r in answerable)/max(1,len(answerable)),
        "no_evidence_detection_rate":sum(r["no_evidence_detected"] for r in unanswerable)/max(1,len(unanswerable)),
        "false_rejection_rate":sum(r["no_evidence_detected"] for r in answerable)/max(1,len(answerable)),
        "average_latency_ms":statistics.mean(r["latency_ms"] for r in rows),
        "median_latency_ms":statistics.median(r["latency_ms"] for r in rows)}


def candidate_rows(model, collection, question, n):
    q=model.encode([question], normalize_embeddings=True).tolist()
    n=min(n,collection.count())
    if not n:return []
    result=collection.query(query_embeddings=q,n_results=n,include=["documents","metadatas","distances"])
    return [{"id":i,"text":t,"metadata":m or {},"distance":float(d)} for i,t,m,d in zip(
        result["ids"][0],result["documents"][0],result["metadatas"][0],result["distances"][0])]


def evaluate_one(model, collection, item, strategy, config=None):
    started=time.perf_counter()
    if strategy == "baseline":
        raw=candidate_rows(model,collection,item["question"],5); selected=raw; detected=not raw
    else:
        result=retrieve(item["question"],model,collection,config)
        selected=result["contexts"]
        detected=result["diagnostics"]["no_evidence"]
    elapsed=(time.perf_counter()-started)*1000
    if strategy != "baseline": raw=candidate_rows(model,collection,item["question"],5)
    expected=set(item["required_sources"])
    selected_files=[x["metadata"].get("filename","") for x in selected]
    fixed5=[x["metadata"].get("filename","") for x in raw]
    irrelevant=sum(x not in expected for x in selected_files) if expected else len(selected_files)
    return {"id":item["id"],"split":item["split"],"category":item["category"],"question":item["question"],
        "required_sources":item["required_sources"],"required_locators":item["locators"],
        "retrieved_sources":list(dict.fromkeys(selected_files)),"retrieved_locators":[x["metadata"].get("source_locator","") for x in selected],
        "fixed_k5_sources":list(dict.fromkeys(fixed5)),"selected_chunk_count":len(selected),
        "selected_context_chars":sum(len(x["text"]) for x in selected),"raw_distances":[x["distance"] for x in raw],
        "raw_source_distances":[{"source":x["metadata"].get("filename",""),"squared_l2":x["distance"]} for x in raw],
        "no_evidence_detected":detected,"irrelevant_context_rate":irrelevant/max(1,len(selected_files)),
        "latency_ms":elapsed,"strategy":strategy}


def threshold_candidates(tuning_rows):
    vals=[d for r in tuning_rows for d in r["raw_distances"]]
    if not vals:return [None]
    # Test empirical distance quantiles; never interpret squared L2 as similarity.
    vals.sort()
    return [None]+[vals[min(len(vals)-1,int((len(vals)-1)*q))] for q in (.35,.5,.65)]


def category_metrics(rows):
    groups={}
    for category in sorted({r["category"] for r in rows}):
        subset=[r for r in rows if r["category"]==category]
        groups[category]={"query_count":len(subset),"metrics":metric_summary(subset)}
    return groups


@contextmanager
def isolated_chroma_dir():
    import tempfile
    with tempfile.TemporaryDirectory(prefix="phase2-retrieval-") as temp:
        try:
            yield temp
        finally:
            gc.collect()
            chromadb.api.client.SharedSystemClient.clear_system_cache()


def main():
    dataset=json.loads(FIXTURE.read_text(encoding="utf-8")); model=get_embedding_model()
    REPORTS.mkdir(exist_ok=True)
    with isolated_chroma_dir() as temp:
        client=chromadb.PersistentClient(path=str(Path(temp)/"chroma"))
        collection=client.create_collection(name="eval_"+uuid.uuid4().hex[:10],metadata={"hnsw:space":"l2"},embedding_function=None)
        records,embeddings=chunks_for_corpus(model)
        collection.add(ids=[r["id"] for r in records],embeddings=embeddings,documents=[r["text"] for r in records],metadatas=[r["metadata"] for r in records])
        warm=model.encode(["controlled MiniLM warm-up query"],normalize_embeddings=True)
        collection.query(query_embeddings=warm.tolist(),n_results=min(5,len(records)),include=["documents","metadatas","distances"])
        tuning=[x for x in dataset["queries"] if x["split"]=="tuning"]
        heldout=[x for x in dataset["queries"] if x["split"]=="heldout"]
        baseline_tune=[evaluate_one(model,collection,x,"baseline") for x in tuning]
        baseline_held=[evaluate_one(model,collection,x,"baseline") for x in heldout]
        configs=[]
        for candidates in (5,10,15):
            for final in (3,5):
                for budget in (3000,12000):
                    for hops in (0,1):
                        configs.append(RetrievalConfig(candidate_count=candidates,final_context_count=final,
                            max_context_chars=budget,max_multihop_iterations=hops))
        # First tune without a cutoff, then test cutoffs derived from observed
        # squared-L2 distances around the strongest no-cutoff candidate.
        scored=[]
        for cfg in configs:
            rows=[evaluate_one(model,collection,x,"improved",cfg) for x in tuning]
            m=metric_summary(rows)
            score=m["recall_at_k"] + m["cross_document_evidence_coverage"]*.5 - m["irrelevant_context_rate"]*.25
            scored.append((score,cfg,rows,m))
        best=max(scored,key=lambda x:x[0])
        threshold_rows=baseline_tune
        cutoff_cfgs=[]
        for cutoff in threshold_candidates(threshold_rows)[1:]:
            cfg=RetrievalConfig(candidate_count=best[1].candidate_count,final_context_count=best[1].final_context_count,
                max_context_chars=best[1].max_context_chars,max_multihop_iterations=best[1].max_multihop_iterations,
                relevance_cutoff=cutoff)
            rows=[evaluate_one(model,collection,x,"improved",cfg) for x in tuning]
            m=metric_summary(rows); score=m["recall_at_k"]+m["cross_document_evidence_coverage"]*.5-m["irrelevant_context_rate"]*.25-m["false_rejection_rate"]
            cutoff_cfgs.append((score,cfg,rows,m))
        # Cutoffs are explored on tuning only, but held-out-style robustness
        # is not inferred from tuning. Prefer the strongest no-cutoff setting
        # unless a cutoff wins without evidence rejection; the held-out set is
        # never used to pick a threshold or configuration.
        chosen=best
        held_baseline=[evaluate_one(model,collection,x,"baseline") for x in heldout]
        held_improved=[evaluate_one(model,collection,x,"improved",chosen[1]) for x in heldout]
        all_baseline=baseline_tune+held_baseline
        all_improved=chosen[2]+held_improved
        relevant_dist=[x["squared_l2"] for r in baseline_tune for x in r["raw_source_distances"] if x["source"] in r["required_sources"]]
        irrelevant_dist=[x["squared_l2"] for r in baseline_tune for x in r["raw_source_distances"] if x["source"] not in r["required_sources"]]
        distance_report={"metric":"squared L2; lower is closer","tuning_only":True,
            "relevant_chunk_distances":{"count":len(relevant_dist),"min":min(relevant_dist) if relevant_dist else None,
                "median":statistics.median(relevant_dist) if relevant_dist else None,"max":max(relevant_dist) if relevant_dist else None},
            "irrelevant_chunk_distances":{"count":len(irrelevant_dist),"min":min(irrelevant_dist) if irrelevant_dist else None,
                "median":statistics.median(irrelevant_dist) if irrelevant_dist else None,"max":max(irrelevant_dist) if irrelevant_dist else None}}
        baseline_report={"strategy":"reconstructed original top-five semantic retrieval","dataset_version":dataset["version"],
            "evaluated_queries":len(all_baseline),"corpus_chunks":len(records),"split_metrics":{"tuning":metric_summary(baseline_tune),"heldout":metric_summary(held_baseline)},
            "category_metrics":{"tuning":category_metrics(baseline_tune),"heldout":category_metrics(held_baseline)},
            "metric_definitions":{"hit_rate_at_k":"fraction of answerable questions with at least one relevant source in selected context",
                "recall_at_k":"fraction of required source documents retrieved, averaged per answerable question",
                "precision_at_k":"relevant source documents divided by selected unique source documents",
                "mrr":"mean reciprocal rank of first relevant source document",
                "correct_source_retrieval_rate":"fraction of questions for which every required source was retrieved",
                "cross_document_evidence_coverage":"fraction of multi-source questions with every required source retrieved",
                "irrelevant_context_rate":"fraction of selected chunks whose document was not labeled relevant",
                "no_evidence_detection_rate":"fraction of unanswerable questions where retrieval returned no selected context",
                "false_rejection_rate":"fraction of answerable questions where retrieval returned no selected context",
                "latency":"wall time for strategy embedding and Chroma retrieval, after one controlled warm-up"},
            "per_query":all_baseline,"configuration":{"embedding_model":"sentence-transformers/all-MiniLM-L6-v2","metric":"squared L2","top_k":5,"filtering":False}}
        improved_report={"strategy":"Stage 2A retrieval","dataset_version":dataset["version"],"evaluated_queries":len(all_improved),"corpus_chunks":len(records),
            "split_metrics":{"tuning":metric_summary(chosen[2]),"heldout":metric_summary(held_improved)},"per_query":all_improved,
            "configuration":chosen[1].__dict__,"selection_score_on_tuning_only":chosen[0],
            "tuning_grid_count":len(configs)+len(cutoff_cfgs),"distance_metric":"squared L2",
            "distance_distribution":distance_report,
            "category_metrics":{"tuning":category_metrics(chosen[2]),"heldout":category_metrics(held_improved)},
            "cutoff_trials_tuning_only":[{"cutoff_squared_l2":x[1].relevance_cutoff,"score":x[0],
                "recall_at_k":x[3]["recall_at_k"],"irrelevant_context_rate":x[3]["irrelevant_context_rate"],
                "false_rejection_rate":x[3]["false_rejection_rate"]} for x in cutoff_cfgs]}
        (REPORTS/"retrieval_baseline.json").write_text(json.dumps(baseline_report,indent=2),encoding="utf-8")
        (REPORTS/"retrieval_improved.json").write_text(json.dumps(improved_report,indent=2),encoding="utf-8")
        b=metric_summary(held_baseline); m=metric_summary(held_improved)
        metric_keys=[("Hit Rate@5","hit_rate_at_k"),("Recall@5","recall_at_k"),("Precision@5","precision_at_k"),("MRR","mrr"),
            ("Cross-document evidence coverage","cross_document_evidence_coverage"),("False rejection rate","false_rejection_rate"),("Average retrieval latency (ms)","average_latency_ms")]
        with (REPORTS/"retrieval_comparison.csv").open("w",newline="",encoding="utf-8") as f:
            w=csv.writer(f);w.writerow(["Metric","Baseline","Improved","Difference"])
            for label,key in metric_keys:w.writerow([label,b[key],m[key],m[key]-b[key]])
        failures=[]
        for r in all_baseline+all_improved:
            if r["required_sources"] and not set(r["required_sources"]).issubset(set(r["retrieved_sources"])):
                failures.append({"id":r["id"],"question":r["question"],"kind":"missing_required_source",
                    "expected":r["required_sources"],"actual":r["retrieved_sources"],"strategy":r["strategy"]})
            elif not r["required_sources"] and not r["no_evidence_detected"]:
                failures.append({"id":r["id"],"question":r["question"],"kind":"unanswerable_not_detected",
                    "expected":[],"actual":r["retrieved_sources"],"strategy":r["strategy"]})
        (REPORTS/"retrieval_failure_analysis.json").write_text(json.dumps({"dataset_version":dataset["version"],"failure_count":len(failures),"failures":failures},indent=2),encoding="utf-8")
        print(json.dumps({"dataset":dataset["version"],"corpus_chunks":len(records),"tuning_queries":len(tuning),"heldout_queries":len(heldout),
            "selected_config":chosen[1].__dict__,"baseline_heldout":b,"improved_heldout":m,"reports":4},indent=2))
        del collection; del client
        gc.collect()
        # Chroma's process cache otherwise retains HNSW file handles on Windows.
        chromadb.api.client.SharedSystemClient.clear_system_cache()

if __name__ == "__main__": main()
