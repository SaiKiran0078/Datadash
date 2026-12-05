import pandas as pd

from app.engine.question_analysis import analyze_business_questions


def telco_frame():
    return pd.DataFrame({
        "customerID": ["a", "b", "c", "d", "e", "f", "g"],
        "Contract": ["Month-to-month", "Month-to-month", "Month-to-month", "One year", "One year", "Two year", "Two year"],
        "Churn": ["Yes", "Yes", "No", "Yes", "No", "No", "No"],
        "tenure": [1, 3, 10, 24, 30, 50, 60],
        "MonthlyCharges": [80, 90, 70, 60, 55, 50, 40],
    })


def test_contract_question_calculates_distinct_segment_rates():
    result = analyze_business_questions(telco_frame(), ["Which contract types have the highest churn rates?"])[0]
    assert result["status"] == "evidence_available"
    assert "Month-to-month" in result["answer"]
    assert "66.7%" in result["answer"]
    assert "Two year" in result["answer"]
    assert result["visuals"][0]["type"] == "table"
    assert result["visuals"][0]["columns"][0] == "Contract"
    assert len(result["visuals"][0]["rows"]) == 3


def test_monthly_charge_question_compares_outcome_groups_not_contract_rates():
    result = analyze_business_questions(telco_frame(), ["Are monthly charges different between churned and retained customers?"])[0]
    assert result["status"] == "evidence_available"
    assert "MonthlyCharges" in result["answer"]
    assert "mean" in " ".join(result["evidence"]).lower()
    assert "Month-to-month" not in result["answer"]


def test_unanswerable_question_does_not_reuse_unrelated_insight():
    result = analyze_business_questions(telco_frame(), ["What caused the churn?"])[0]
    assert result["status"] == "insufficient_evidence"
    assert "cause" in result["answer"].lower() and "no causal claim" in result["answer"].lower()


def test_no_outcome_field_returns_clear_limitation():
    frame = pd.DataFrame({"Region": ["East", "West"], "Revenue": [10, 20]})
    result = analyze_business_questions(frame, ["Which region has the highest churn?"])[0]
    assert result["status"] == "insufficient_evidence"


def test_contract_question_supports_pandas_string_dtype_columns():
    frame = telco_frame()
    frame["Contract"] = frame["Contract"].astype("string")
    frame["Churn"] = frame["Churn"].astype("string")
    result = analyze_business_questions(frame, ["Which contract types have the highest churn rates?"])[0]
    assert result["status"] == "evidence_available"
    assert "Month-to-month" in result["answer"]
    assert "66.7%" in result["answer"]
    assert result["visuals"][0]["columns"][0] == "Contract"


def test_unit_of_analysis_uses_analyst_definition_and_validates_repeated_keys():
    frame = pd.DataFrame({"PolicyNumber": ["P1", "P2", "P2", "P3"], "ClaimAmount": [10, 20, 30, 40]})
    result = analyze_business_questions(
        frame,
        ["What does one row represent, and what is the correct unit of analysis?"],
        "one row represents the policy number",
    )[0]
    assert result["status"] == "evidence_available"
    assert "policy number" in result["answer"].lower()
    assert "4 rows" in result["answer"]
    assert "3 distinct" in result["answer"]
    assert "1 more rows" in result["answer"]
    assert "one row per policy number" in result["answer"]
    assert any("repeated identifiers" in item for item in result["limitations"])


def test_period_decline_question_uses_matching_precomputed_insight_and_caveat():
    frame = pd.DataFrame({"ClaimAmount": [10, 20, 5, 8]})
    findings = [{
        "type": "period_change",
        "measure": "ClaimAmount",
        "title": "Total ClaimAmount fell 64.5% (partial period)",
        "evidence": "2024-07: 490,998.49 versus 1,381,200.04 in 2024-06 (-64.5%). Record volume changed from 822 to 314 (-61.8%).",
        "impact": "The latest period is partial; compare period completeness before interpreting the movement.",
        "action": "Compare a full-period equivalent and review record volume.",
    }]
    result = analyze_business_questions(frame, ["how much claimamount has fell?"], existing_findings=findings)[0]
    assert result["status"] == "evidence_available"
    assert "64.5%" in result["answer"]
    assert "490,998.49" in result["answer"]
    assert "partial" in result["answer"].lower()
    assert "full-period equivalent" in result["recommendation"]


def test_period_finding_is_not_reused_for_unrelated_measure_question():
    frame = pd.DataFrame({"ClaimAmount": [10, 20, 5, 8]})
    findings = [{"type": "period_change", "measure": "PremiumAmount", "title": "PremiumAmount fell 20%", "evidence": "Unrelated premium evidence."}]
    result = analyze_business_questions(frame, ["how much claimamount has fell?"], existing_findings=findings)[0]
    assert result["status"] == "insufficient_evidence"
    assert "Unrelated premium evidence" not in result["answer"]


def test_category_count_question_counts_named_status_value():
    frame = pd.DataFrame({
        "ClaimStatus": ["Rejected", "Rejected", "Settled", "Pending", None],
        "ClaimAmount": [100, 200, 300, 400, 500],
    })
    result = analyze_business_questions(frame, ["how many claimstatus has rejected ?"])[0]
    assert result["status"] == "evidence_available"
    assert result["answer"] == "2 records have ClaimStatus = Rejected out of 4 records with a recorded ClaimStatus (50.0%)."
    assert any("Matching records: 2" in item for item in result["evidence"])
    assert any("Missing ClaimStatus values excluded" in item for item in result["limitations"])
    assert result["visuals"][0]["type"] == "table"


def test_category_count_question_does_not_answer_with_another_category():
    frame = pd.DataFrame({"ClaimStatus": ["Rejected", "Settled", "Pending"]})
    result = analyze_business_questions(frame, ["how many claimstatus has rejected?"])[0]
    assert result["status"] == "evidence_available"
    assert "1 records have ClaimStatus = Rejected" in result["answer"]
    assert "Settled" not in result["answer"]


def test_category_count_question_supports_high_cardinality_text_fields():
    categories = [f"Code-{i:02d}" for i in range(35)]
    frame = pd.DataFrame({"StatusCode": categories + ["Code-34", "Code-34", None]})
    result = analyze_business_questions(frame, ["how many Code-34 in StatusCode?"])[0]
    assert result["status"] == "evidence_available"
    assert "3 records have StatusCode = Code-34" in result["answer"]
    assert "Code-34" in result["evidence"][0]


def test_category_count_question_matches_multiword_categories_without_case_sensitivity():
    frame = pd.DataFrame({"Delivery Status": ["In Transit", "in transit", "Delivered", "In Transit", None]})
    result = analyze_business_questions(frame, ["how many IN TRANSIT in Delivery Status?"])[0]
    assert result["status"] == "evidence_available"
    assert "2 records have Delivery Status = In Transit" in result["answer"]
    assert "50.0%" in result["answer"]
