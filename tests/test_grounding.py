import json
import pytest
import requests

from app.claim_extraction import extract_claims
from app.grounding_service import verify_claim, enforce_policy, ABSTENTION, _resolve_target_ids, structured_question_answer, VerifierFailure, _structured_table_verdict


def sources(*texts):
    return [{"label":f"S{i}","full_text":t,"filename":f"file{i}.txt","document_id":f"D{i}",
             "chunk_id":f"C{i}","source_locator":f"Lines {i}-{i}"} for i,t in enumerate(texts,1)]


def table_source(text, label="S1", row=1, count=2, table=1):
    return {"label":label,"filename":"synthetic.pdf","document_id":"synthetic",
            "chunk_id":f"T{table}-R{row}","source_locator":f"Page 1, Table {table}, Row {row}",
            "record_type":"table_row","table_number":table,"row_number":row,
            "table_row_count":count,"full_text":text}


class Response:
    def __init__(self, body): self.body=body
    def raise_for_status(self): pass
    def json(self): return {"response":json.dumps(self.body)}


def verifier_for(verdict="supported", ids=("E1",)):
    def post(*_, **__): return Response({"verdict":verdict,"evidence_ids":list(ids)})
    return post


def test_extracts_two_claims_separately():
    claims=extract_claims("Employees receive 23 paid leave days and can work remotely three days per week [S1].")
    assert len(claims)==2 and all(c["citations"]==["S1"] for c in claims)

    compound=extract_claims("Research and Development uses the shared office [S1].")
    assert len(compound)==1
    assert compound[0]["claim"]=="Research and Development uses the shared office"


def test_warranty_alternative_splits_and_keeps_subject_context():
    claims=extract_claims("Nimbus Edge Plus warranty is 36 months or 30,000 km, whichever occurs first [S1].")
    assert len(claims)==2
    assert "warranty" in claims[1]["subject_context"].lower()
    assert all(c["citations"]==["S1"] for c in claims)


def test_question_entity_resolves_to_identifier_from_structured_record():
    rows=sources("$.products[0].product_id: VHS-P411 $.products[0].model: Nimbus Edge Plus $.products[0].warranty_months: 36")
    assert _resolve_target_ids("What is Nimbus Edge Plus warranty?",rows)==["VHS-P411"]
    project=sources("Project Juniper uses Nimbus Edge Plus, model VHS-P411.")
    assert _resolve_target_ids("Which product does Project Juniper use?",project)==["VHS-P411"]
    jsonpath=sources("$[0].product_id: VHS-P411 $[0].product_name: Nimbus Edge Plus $[0].warranty: 36 months")
    assert _resolve_target_ids("What is the warranty of Nimbus Edge Plus?",jsonpath)==["VHS-P411"]


def test_paraphrased_supported_claim_resolves_application_evidence_id():
    evidence=sources("Nimbus Edge Plus (VHS-P411) battery life is 21 hours.")
    result=verify_claim({"claim":"The VHS-P411 lasts for twenty-one hours.","citations":["S1"]},evidence,post=verifier_for())
    assert result["verdict"]=="supported" and result["evidence_ids"]==["E1"]
    assert result["evidence"][0]["excerpt"]==evidence[0]["full_text"]
    assert result["evidence"][0]["chunk_id"]=="C1"


def test_punctuation_wrapped_id_is_normalized_but_still_mapped():
    result=verify_claim({"claim":"The port is Bergen","citations":["S1"]},sources("Northstar port: Bergen"),
                       post=verifier_for("supported",("[e1].",)))
    assert result["evidence_ids"]==["E1"]


def test_unknown_evidence_id_retries_then_fails_closed():
    evidence=sources("Badge is C-284.")
    calls=[]
    def post(*_,**__): calls.append(1); return Response({"verdict":"supported","evidence_ids":["E99"]})
    with pytest.raises(VerifierFailure) as error:
        verify_claim({"claim":"Badge C-284","citations":["S1"]},evidence,post=post)
    assert error.value.category=="invalid_evidence_id"
    assert len(calls)==2


def test_unrelated_cited_source_id_cannot_be_used():
    evidence=sources("Name is Mira.","Department is Finance.")
    result=verify_claim({"claim":"Mira is in Cybersecurity.","citations":["S1"]},evidence,post=verifier_for("insufficient_evidence",()))
    assert result["verdict"]=="insufficient_evidence"
    assert "E2" not in result["evidence_ids"]


@pytest.mark.parametrize("claim,passage,verdict",[
    ("Battery life is 21 hours","Nimbus Edge Plus battery life is 21 hours","supported"),
    ("Battery life is 18 hours","Nimbus Edge Plus battery life is 21 hours","contradicted"),
    ("Nimbus Edge battery life is 21 hours","Nimbus Edge Plus battery life is 21 hours","contradicted"),
    ("The policy allows remote work","The policy does not allow remote work","contradicted"),
    ("Device lasts 21 hours currently","The 18-hour specification is outdated; current battery life is 21 hours","supported"),
])
def test_verifier_semantic_cases(claim,passage,verdict):
    ids=("E1",) if verdict=="supported" else ()
    result=verify_claim({"claim":claim,"citations":["S1"]},sources(passage),post=verifier_for(verdict,ids))
    assert result["verdict"]==verdict


def test_wrong_entity_or_number_cannot_be_accepted_by_policy():
    evidence=sources("VHS-P411 Nimbus Edge Plus battery life is 21 hours.")
    def reject(claim, src):
        return verify_claim(claim,src,post=verifier_for("contradicted",()))
    final,status,*_=enforce_policy("VHS-P410 battery life is 18 hours [S1].",evidence,reject)
    assert final==ABSTENTION and status=="unsupported"


def test_structured_near_match_product_name_is_rejected_deterministically():
    passage="$[2].product_id: VHS-P412 $.product_name: Nimbus Edge Plus Pro $.warranty: 24 months"
    result=verify_claim({"claim":"Nimbus Edge Plus warranty is 24 months","citations":["S1"]},sources(passage),
                       post=lambda *a,**k:pytest.fail("wrong product identity must fail before LLM verdict"))
    assert result["verdict"]=="insufficient_evidence"


def test_same_entity_structured_numeric_conflict_is_rejected_deterministically():
    passage="product_id: VHS-P411 product_name: Nimbus Edge Plus battery_life: 21 hours"
    result=verify_claim({"claim":"Nimbus Edge Plus (VHS-P411) battery life is 18 hours","citations":["S1"]},sources(passage),
                       post=lambda *a,**k:pytest.fail("direct attribute conflict must fail before LLM verdict"))
    assert result["verdict"]=="contradicted"


def test_target_entity_scope_rejects_scooter_mileage_and_preserves_duration():
    catalog=sources("$.products[1].product_id: VHS-P411 $.products[1].model: Nimbus Edge Plus $.products[1].warranty_months: 36")[0]
    catalog["label"]="S1"
    scooter=sources("VoltEdge VE2 scooter coverage: traction battery 3 years or 30,000 km, whichever occurs first.")[0]
    scooter["label"]="S2"
    base={"citations":["S1","S2"],"target_ids":["VHS-P411"]}
    good=verify_claim({**base,"claim":"36 months","subject_context":"Nimbus Edge Plus warranty is"},[catalog,scooter],post=verifier_for())
    extra=verify_claim({**base,"claim":"30,000 km whichever occurs first","subject_context":"Nimbus Edge Plus warranty is"},[catalog,scooter],post=lambda *a,**k:pytest.fail("out-of-scope mileage is insufficient without verifier call"))
    assert good["verdict"]=="supported"
    assert extra["verdict"]=="insufficient_evidence"


def test_warranty_sentence_preserves_duration_and_removes_scooter_limit():
    catalog=sources("$.products[1].product_id: VHS-P411 $.products[1].model: Nimbus Edge Plus $.products[1].warranty_months: 36")[0]
    scooter=sources("VoltEdge VE2 warranty: traction battery 3 years or 30,000 km, whichever occurs first.")[0]
    catalog["label"],scooter["label"]="S1","S2"
    answer="Nimbus Edge Plus (VHS-P411) warranty is 36 months or 30,000 km, whichever occurs first [S1][S2]."
    final,status,verified,rejected,details=enforce_policy(answer,[catalog,scooter],question="What is the warranty of Nimbus Edge Plus (VHS-P411)?")
    assert status=="partially_supported"
    assert "36 months" in final and "30,000 km" not in final
    assert len(verified)==1 and len(rejected)==1
    assert [d["verdict"] for d in details]==["supported","insufficient_evidence"]


def test_wrong_generated_citation_recovers_only_from_matching_retrieved_row():
    catalog=sources("$[0].product_id: VHS-P411 $[0].product_name: Nimbus Edge Plus $[0].warranty: 36 months")[0]
    catalog["label"]="S1"
    scooter=sources("VoltEdge VE2 coverage is 3 years or 30,000 km.")[0]
    scooter["label"]="S2"
    answer,status,verified,_,_=enforce_policy("Nimbus Edge Plus warranty is 36 months [S2].",[catalog,scooter],question="What is Nimbus Edge Plus warranty?")
    assert status=="supported_by_verifier" and "36 months" in answer
    assert verified[0]["sources"]==["S1"]


def test_stage2c_mixed_context_preserves_matching_product_warranty():
    passages=[
        "$[2].product_id: VHS-P412 $[2].product_name: Nimbus Edge Plus Pro $[2].warranty: 24 months",
        "An archived draft listed Nimbus Edge Plus battery hours; this draft is superseded by the current catalog.",
        "$[1].product_id: VHS-P410 $[1].product_name: Nimbus Edge $[1].warranty: 24 months",
        "$[0].product_id: VHS-P411 $[0].product_name: Nimbus Edge Plus $[0].warranty: 36 months",
        "A different mobility vehicle has a 3-year traction battery warranty and a 30,000 km limit.",
    ]
    evidence=sources(*passages)
    answer,status,verified,rejected,details=enforce_policy(
        "Nimbus Edge Plus warranty is 36 months or 30,000 km, whichever occurs first [S1].",
        evidence,question="What is the warranty of Nimbus Edge Plus?")
    assert status=="partially_supported" and "36 months" in answer and "30,000 km" not in answer, details
    assert [d["verdict"] for d in details]==["supported","insufficient_evidence"]


def test_structured_fallback_answers_from_exact_matching_row_only():
    rows=sources("$[2].product_id: VHS-P412 $[2].product_name: Nimbus Edge Plus Pro $[2].warranty: 24 months",
                 "$[0].product_id: VHS-P411 $[0].product_name: Nimbus Edge Plus $[0].warranty: 36 months")
    result=structured_question_answer("What is the warranty of Nimbus Edge Plus?",rows)
    assert result[0]=="The warranty is 36 months [S2]."
    assert result[1]["method"]=="deterministic_structured_field"


def test_structured_fallback_abstains_if_matching_record_was_not_retrieved():
    rows=sources("$[2].product_id: VHS-P412 $[2].product_name: Nimbus Edge Plus Pro $[2].warranty: 24 months")
    assert structured_question_answer("What is the warranty of Nimbus Edge Plus?",rows) is None


def test_correct_claim_with_only_unrelated_citation_is_rejected():
    scooter=sources("VoltEdge VE2 scooter coverage: traction battery 3 years or 30,000 km, whichever occurs first.")
    claim={"claim":"Nimbus Edge Plus warranty is 36 months","citations":["S1"],"target_ids":["VHS-P411"]}
    result=verify_claim(claim,scooter,post=lambda *a,**k:pytest.fail("unrelated source excluded"))
    assert result["verdict"]=="insufficient_evidence"


def test_partial_support_and_cross_document_evidence():
    evidence=sources("Juniper uses product VHS-P411.","VHS-P411 battery life is 21 hours.")
    def mixed(claim, src):
        return {"claim":claim["claim"],"sources":claim["citations"],"verdict":"supported" if "21 hours" in claim["claim"] else "insufficient_evidence","evidence_ids":["E1"] if "21 hours" in claim["claim"] else [],"evidence":[]}
    answer,status,verified,rejected,_=enforce_policy("VHS-P411 has 21 hours of battery life [S1][S2]. Warranty is 36 months [S1].",evidence,mixed)
    assert status=="partially_supported" and "21 hours" in answer and "36 months" not in answer
    assert len(verified)==len(rejected)==1


def test_malformed_output_and_timeout_are_not_success():
    evidence=sources("The device lasts 21 hours.")
    with pytest.raises(ValueError):
        verify_claim({"claim":"21 hours","citations":["S1"]},evidence,post=lambda *a,**k:Response({"verdict":"supported","evidence_ids":["paraphrased quote"]}))
    def timeout(*a,**k): raise requests.Timeout("slow Ollama")
    with pytest.raises(requests.Timeout): verify_claim({"claim":"21 hours","citations":["S1"]},evidence,post=timeout)


def test_missing_citation_abstains():
    answer,status,*_=enforce_policy("Device lasts 21 hours.",sources("The device lasts 21 hours."))
    assert answer==ABSTENTION and status=="unsupported"


def test_table_score_is_bound_to_the_named_person_and_comparison_evidence():
    morgan=table_source("Employee ID: X-301\nName: Morgan Vale\nOverall: 75.60",row=2)
    taylor=table_source("Employee ID: X-302\nName: Taylor Quinn\nOverall: 91.15",label="S2",row=3)
    wrong="Morgan Vale achieved the highest overall score with a score of 91.15 [S1]."
    final,status,verified,rejected,_=enforce_policy(wrong,[morgan,taylor],question="Who achieved the highest overall score?")
    assert final==ABSTENTION and status=="unsupported"
    assert rejected[0]["verdict"]=="contradicted"

    comparison=table_source("Taylor Quinn. Highest overall score in the cohort: 91.15.",
                            label="S3",row=1,count=1,table=2)
    correct="Taylor Quinn achieved the highest overall score with a score of 91.15 [S2][S3]."
    final,status,verified,_,_=enforce_policy(correct,[morgan,taylor,comparison],
                                              question="Who achieved the highest overall score?")
    assert status=="supported_by_verifier" and "Taylor Quinn" in final
    assert verified[0]["verdict"]=="supported"


def test_event_date_and_time_must_match_the_activity_row():
    rehearsal=table_source("Date / time: 12 Sep 2026, 3:00 PM\nActivity: Atlas rehearsal")
    wrong="The Atlas rehearsal is scheduled for 13 September 2026, 9:00 AM [S1]."
    final,status,_,rejected,_=enforce_policy(wrong,[rehearsal],question="When is the Atlas rehearsal?")
    assert final==ABSTENTION and status=="unsupported"
    assert rejected[0]["verdict"]=="contradicted"

    feedback=table_source("Date / time: 13 Sep 2026, 9:00 AM\nActivity: Atlas review meeting")
    final,status,_,rejected,_=enforce_policy(wrong,[feedback],question="When is the Atlas rehearsal?")
    assert final==ABSTENTION and status=="unsupported"
    assert rejected[0]["verdict"]=="insufficient_evidence"

    answer="The Atlas rehearsal is scheduled for 12 September 2026, 3:00 PM [S1]."
    final,status,verified,_,_=enforce_policy(answer,[rehearsal],question="When is the Atlas rehearsal?")
    assert status=="supported_by_verifier" and verified[0]["verdict"]=="supported"


def test_when_question_about_policy_deadline_reaches_semantic_verifier():
    row=table_source("Employee question: When are claims due?\nGrounded answer: Within 12 days after closing")
    claim={"claim":"Claims are due within 12 days after closing","citations":["S1"],
           "question":"When are claims due?"}
    assert _structured_table_verdict(claim,[row]) is None
    result=verify_claim(claim,[row],post=verifier_for("supported",("E1",)))
    assert result["verdict"]=="supported"
    assert result["sources"]==["S1"]


def test_negative_status_is_supported_only_by_the_matching_record():
    row=table_source("Name: Morgan Vale\nDecision: NOT APPROVED\nReason: Required review was incomplete")
    question="Was Morgan Vale approved for the pilot?"
    answer="Morgan Vale was not approved for the pilot [S1]."
    final,status,verified,_,_=enforce_policy(answer,[row],question=question)
    assert status=="supported_by_verifier" and "not approved" in final.casefold()
    assert verified[0]["verdict"]=="supported"

    wrong="Morgan Vale was approved for the pilot [S1]."
    final,status,_,rejected,_=enforce_policy(wrong,[row],question=question)
    assert final==ABSTENTION and status=="unsupported"
    assert rejected[0]["verdict"]=="contradicted"


def test_malformed_verifier_response_is_categorized_after_one_retry():
    evidence=sources("Northstar port: Bergen")
    calls=[]
    def malformed(*_,**__):
        calls.append(1)
        return type("Response",(),{"raise_for_status":lambda self:None,
                                     "json":lambda self:{"not_response":"bad"}})()
    with pytest.raises(VerifierFailure) as error:
        verify_claim({"claim":"The port is Bergen","citations":["S1"]},evidence,post=malformed)
    assert error.value.category=="malformed_response"
    assert len(calls)==2


def test_unanswerable_table_question_has_no_structured_fallback():
    rows=[table_source("Name: Employee A\nOverall: 75.60")]
    assert structured_question_answer("What is Employee A's home address?",rows) is None
