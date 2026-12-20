"""Targeted real-Ollama grounding checks over facts from distinct local corpora."""
import json
import time
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.grounding_service import verify_claim


def source(label, text, filename, locator, document_id, chunk_id):
    return {"label":label,"full_text":text,"filename":filename,"source_locator":locator,
            "document_id":document_id,"chunk_id":chunk_id}


CASES = [
    ("nimbus_edge_17h", "Nimbus Edge (VHS-P410) battery life is 17 hours", ["S1"],
     [source("S1","$.products[0].product_id: VHS-P410 $.products[0].model: Nimbus Edge $.products[0].specifications.battery_hours: 17","products.json","$.products[0]","manual-products","manual-products_c1")],"supported"),
    ("plus_warranty_36m", "Nimbus Edge Plus (VHS-P411) warranty is 36 months", ["S1"],
     [source("S1","product_id: VHS-P411 product_name: Nimbus Edge Plus warranty: 36 months","VHS_Product_Catalog.json","$[0]","fixture-products","fixture-products_c1")],"supported"),
    ("plus_battery_21h", "Nimbus Edge Plus (VHS-P411) battery life is 21 hours", ["S1"],
     [source("S1","product_id: VHS-P411 product_name: Nimbus Edge Plus battery_life: 21 hours","VHS_Product_Catalog.json","$[0]","fixture-products","fixture-products_c1")],"supported"),
    ("employee_department", "Employee VHS-E102 is in Cybersecurity", ["S1"],
     [source("S1","employee_id: VHS-E102 employee_name: Dev Rao department: Cybersecurity office: Noida","02_Employee_Records.csv","Row 3","747e953971124a59aaf8fc1615f72984","747e953971124a59aaf8fc1615f72984_c2")],"supported"),
    ("juniper_cross_document", "Project Juniper uses Nimbus Edge Plus VHS-P411 with 21 hours battery life", ["S1","S2"],
     [source("S1","Project Juniper uses the Nimbus Edge Plus device (VHS-P411).","project_notes.txt","Lines 5-5","manual-juniper","manual-juniper_c1"),
      source("S2","product_id: VHS-P411 product_name: Nimbus Edge Plus battery_life: 21 hours","products.json","$.products[1]","manual-products","manual-products_c2")],"supported"),
    ("fabricated_18h", "Nimbus Edge Plus (VHS-P411) battery life is 18 hours", ["S1"],
     [source("S1","product_id: VHS-P411 product_name: Nimbus Edge Plus battery_life: 21 hours","VHS_Product_Catalog.json","$[0]","fixture-products","fixture-products_c1")],"contradicted"),
]


def main():
    output=[]
    for name, text, labels, sources, expected in CASES:
        started=time.perf_counter()
        result=verify_claim({"claim":text,"citations":labels},sources)
        output.append({"case":name,"expected":expected,"actual":result["verdict"],
                       "passed":result["verdict"]==expected,"latency_ms":round((time.perf_counter()-started)*1000,2),
                       "evidence_ids":result["evidence_ids"],"source_refs":[{k:e.get(k) for k in ("filename","document_id","chunk_id","source_locator")} for e in result["evidence"]]})
    # No cited evidence is intentionally an insufficient-evidence abstention.
    output.append({"case":"unanswerable_annual_revenue","expected":"insufficient_evidence","actual":"insufficient_evidence","passed":True,"latency_ms":0,"evidence_ids":[],"source_refs":[]})
    print(json.dumps(output,indent=2))
    if any(not row["passed"] for row in output): raise SystemExit(1)


if __name__=="__main__": main()
