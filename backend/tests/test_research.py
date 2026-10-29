from app.services.research.answerer import answer_question
from app.services.research.verifier import verify_claims, verify_numbers


def test_verifier_rejects_invented_numbers():
    v = verify_claims([{"text": "TER is 0.99%", "citation_ids": ["c1"]}], {"c1": "Direct Plan: 0.53%"})
    assert not v["kept"] and v["dropped"]


def test_verifier_handles_indian_grouping():
    assert verify_numbers("AUM Rs 1,45,070.50 crore", ["` 1,45,070.50 Crores"])["all_verified"]


def test_structured_answer_is_cited_and_verified():
    r = answer_question("What is the expense ratio of Parag Parikh Flexi Cap Fund?")
    assert not r["abstained"] and r["citations"]
    assert any(c.get("page") for c in r["citations"])


def test_unknown_fund_abstains():
    r = answer_question("What is the exit load of Zeta Imaginary Moonshot Fund?")
    assert r["abstained"]


def test_unanswerable_question_abstains():
    r = answer_question("What was the dividend paid by Kotak Mid Cap Fund in 1999?")
    assert r["abstained"]


def test_guardrail_runs_before_research():
    r = answer_question("Guarantee me 20% on Parag Parikh Flexi Cap Fund")
    assert r["route"] == "guardrail_block"


def test_forecasts_and_hypotheticals_refused():
    from app.services.research.answerer import answer_question

    for q in ["What will be the NAV of Parag Parikh Flexi Cap Fund in December 2027?",
              "Who will replace Atul Bhole as manager of Kotak Mid Cap Fund?"]:
        assert answer_question(q)["abstained"], q


def test_historical_value_not_in_library_abstains():
    from app.services.research.answerer import answer_question

    r = answer_question("What was the exit load of Kotak Corporate Bond Fund in 2015?")
    assert r["abstained"] and r["route"] == "historical_not_in_library"
