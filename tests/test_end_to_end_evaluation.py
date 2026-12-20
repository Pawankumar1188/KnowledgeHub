import pytest
from evaluate_end_to_end import CallBudgetReached, ProviderMeter, _score
from app.grounding_service import ABSTENTION

CASE = {"expected_file": "policy.pdf", "expected_facts": [["30 calendar days", "30 days"]]}
UNANSWERABLE = {"expected_file": None, "expected_facts": []}


def answer(text, cited_file="policy.pdf", evidence="Claims within 30 calendar days."):
    return {"answer": text, "citations_used": ["S1"],
            "retrieved_sources": [{"label": "S1", "filename": cited_file, "full_text": evidence}]}


def test_correct_answer_needs_every_fact_and_ignores_markdown():
    result = _score(CASE, answer("Submit within **30 calendar days** [S1]."))
    assert result["correct"] and result["cites_expected_document"] and result["expected_evidence_retrieved"]
    assert not _score(CASE, answer("Submit within a month [S1]."))["correct"]


def test_abstention_is_false_for_answerable_and_correct_for_unanswerable():
    assert _score(CASE, answer(ABSTENTION))["false_abstention"]
    assert _score(UNANSWERABLE, {"answer": ABSTENTION})["correct"]
    assert not _score(UNANSWERABLE, answer("The salary is 10 [S1]."))["correct"]


def test_meter_caps_calls_and_counts_rate_limits():
    meter = ProviderMeter(lambda *a, **k: "ok", max_calls=1)
    assert meter("s", "p") == "ok"
    with pytest.raises(CallBudgetReached):
        meter("s", "p")

    def limited(*a, **k):
        error = RuntimeError("limited"); error.category = "provider_rate_limited"; raise error
    meter = ProviderMeter(limited, max_calls=5)
    with pytest.raises(RuntimeError):
        meter("s", "p")
    assert meter.rate_limited == 1 and meter.calls == 1


def test_unicode_hyphens_and_alternative_wording_match():
    case = {"expected_file": "dossier.pdf", "expected_facts": [["648"], ["fail", "did not pass"]]}
    result = _score(case, answer("Candidate LB\u2011C102 scored 648 and did not pass [S1].",
                                 cited_file="dossier.pdf", evidence="LB-C102 score 648 FAIL"))
    assert result["correct"]
