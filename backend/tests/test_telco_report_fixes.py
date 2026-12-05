"""Regression tests for the Telco-churn report defects (6.0.28)."""
import numpy as np
import pandas as pd

from app.engine.query import build_chart
from app.engine.question_analysis import analyze_business_questions, dedupe_questions
from app.engine.recommend import is_binary_flag, recommend_charts


def churn_frame(n=600, seed=3):
    r = np.random.default_rng(seed)
    internet = r.choice(["DSL", "Fiber optic", "No"], n, p=[.35, .45, .20])
    contract = r.choice(["Month-to-month", "One year", "Two year"], n, p=[.55, .25, .20])
    p = .05 + .35 * (contract == "Month-to-month") + .15 * (internet == "Fiber optic")
    churn = np.where(r.random(n) < p, "Yes", "No")
    tenure = r.integers(1, 72, n)
    monthly = np.round(r.normal(65, 20, n).clip(18, 120), 2)
    return pd.DataFrame({"InternetService": internet, "Contract": contract, "Churn": churn, "tenure": tenure,
                         "MonthlyCharges": monthly, "TotalCharges": np.round(monthly * tenure, 2)})


def answer(frame, question):
    return analyze_business_questions(frame, [question])[0]


def test_bare_measure_question_gets_a_descriptive_summary_not_an_outcome_comparison():
    frame = churn_frame()
    result = answer(frame, "what is the totalcharges?")
    assert result["status"] == "evidence_available"
    assert "totals" in result["answer"] and f"{frame['TotalCharges'].sum():,.2f}" in result["answer"]
    assert "outcome" not in result["answer"].lower()


def test_duration_measure_is_averaged_not_summed():
    result = answer(churn_frame(), "what is the tenure?")
    assert result["status"] == "evidence_available"
    assert "averages" in result["answer"] and "totals" not in result["answer"]


def test_named_category_question_returns_that_categorys_outcome_rate():
    frame = churn_frame()
    result = answer(frame, "what is the Churn risk is elevated for Fiber optic?")
    assert result["status"] == "evidence_available"
    sub = frame[frame["InternetService"] == "Fiber optic"]
    expected = (sub["Churn"] == "Yes").mean() * 100
    assert f"{expected:.1f}%" in result["answer"]
    assert "InternetService = Fiber optic" in result["answer"]


def test_overall_outcome_rate_question_is_answered():
    frame = churn_frame()
    result = answer(frame, "what is the churn rate?")
    assert result["status"] == "evidence_available"
    assert f"{(frame['Churn'] == 'Yes').mean() * 100:.1f}%" in result["answer"]


def test_total_by_dimension_is_not_hijacked_by_the_outcome_segment_path():
    result = answer(churn_frame(), "total TotalCharges by Contract")
    assert "outcome rate" not in result["answer"]
    assert "totalcharges" in result["answer"].lower()


def test_segment_question_about_the_outcome_still_uses_rates():
    result = answer(churn_frame(), "which customer segment has the highest churn?")
    assert result["status"] == "evidence_available" and "highest observed outcome rate" in result["answer"]


def test_reworded_duplicate_questions_are_dropped():
    questions = ["what is the Churn risk is elevated for Fiber optic?", "Churn risk is elevated for Fiber optic", "Churn risk is elevated for fiber optic?!", "What is the churn rate?"]
    assert dedupe_questions(questions) == [questions[0], questions[3]]


def test_unit_of_analysis_answer_strips_a_leading_represents():
    frame = churn_frame().assign(customerID=lambda d: [f"C{i}" for i in range(len(d))])
    result = analyze_business_questions(frame, ["What does one row represent?"], "represents customerID")[0]
    assert "one customerID" in result["answer"] and "one represents" not in result["answer"]


def test_binary_flags_are_not_treated_as_measures_or_histograms():
    frame = churn_frame().assign(SeniorCitizen=lambda d: (d.index % 6 == 0).astype(int))
    schema = [{"name": c, "kind": "numeric" if c in {"tenure", "MonthlyCharges", "TotalCharges", "SeniorCitizen"} else "categorical"} for c in frame.columns]
    assert is_binary_flag(frame["SeniorCitizen"]) and not is_binary_flag(frame["tenure"])
    for suggestion in recommend_charts(frame, schema):
        spec = suggestion["spec"]
        assert spec.get("y") != "SeniorCitizen" and not (spec["type"] == "histogram" and spec.get("x") == "SeniorCitizen")


def test_scatter_reports_sampling_not_missing_values():
    n = 3000
    frame = pd.DataFrame({"a": np.arange(n, dtype=float), "b": np.arange(n, dtype=float) * 2 + 1})
    schema = [{"name": "a", "kind": "numeric"}, {"name": "b", "kind": "numeric"}]
    meta = build_chart(frame, schema, {"type": "scatter", "x": "a", "y": "b"})["meta"]
    assert meta["sampled"] and meta["rows_used"] == n and meta["rows_excluded_missing"] == 0 and meta["points_shown"] < n


def test_typed_question_noise_is_removed_before_matching_and_deduping():
    from app.engine.question_analysis import clean_question
    assert clean_question(". which customer segment has the highest churn?") == "which customer segment has the highest churn?"
    assert clean_question("Q2. what is the totalcharges?") == "what is the totalcharges?"
    assert clean_question("  - What is the churn rate?  ") == "What is the churn rate?"
    assert dedupe_questions([". what is the churn rate?", "What is the churn rate?"]) == ["what is the churn rate?"]
