"""Accuracy tests for the dataset-agnostic Q&A calculator. Expected values are computed by hand."""
import pandas as pd

from app.engine.qa_calc import answer_question
from app.engine.question_analysis import analyze_business_questions


def shipments():
    # Deliberately not churn/customer-shaped: warehouse shipments.
    return pd.DataFrame({
        "ShipmentId": range(1, 9),
        "Warehouse": ["Pune", "Pune", "Delhi", "Delhi", "Delhi", "Goa", "Goa", "Goa"],
        "Carrier": ["FastCo", "Slow", "FastCo", "FastCo", "Slow", "Slow", "Slow", "FastCo"],
        "weight_kg": [10, 20, 30, 40, 50, 5, 15, 25],
        "Cost": [100, 200, 300, 400, 500, 50, 150, 250],
        "shipped_on": pd.to_datetime(["2025-01-05", "2025-01-20", "2025-02-03", "2025-02-18",
                                      "2025-03-02", "2025-03-15", "2025-03-20", "2025-03-28"]),
    })


def test_average_of_measure():
    r = answer_question(shipments(), "What is the average weight_kg?")
    assert "24.38" in r["answer"]  # 195 / 8
    assert r["sample_size"] == 8 and r["calculation"].startswith("mean of weight_kg")


def test_total_by_dimension_ranks_groups_and_shows_contribution():
    r = answer_question(shipments(), "Which Warehouse has the highest total Cost?")
    assert "Delhi" in r["answer"] and "1,200" in r["answer"]  # 300+400+500
    assert any("61.5%" in e for e in r["evidence"])  # 1200 / 1950


def test_highest_ranks_groups_instead_of_taking_row_max():
    r = answer_question(shipments(), "Which Warehouse has the highest Cost?")
    assert "sum of Cost" in r["calculation"] and "1,200" in r["answer"]


def test_top_n_by_measure_returns_sorted_groups():
    r = answer_question(shipments(), "Top 2 Warehouse by Cost")
    rows = r["visuals"][1]["rows"]
    assert [x["Warehouse"] for x in rows][:3] == ["Delhi", "Goa", "Pune"]  # 1200, 450, 300


def test_lowest_average_by_group():
    r = answer_question(shipments(), "Which Warehouse has the lowest average Cost?")
    assert "Goa" in r["answer"] and "150" in r["answer"]  # 450 / 3; Pune = 150 too -> tie resolved by sort order
    assert "mean of Cost grouped by Warehouse" in r["calculation"]


def test_value_filter_is_applied_and_reported():
    r = answer_question(shipments(), "How many records have Carrier Slow?")
    assert "4 of 8" in r["answer"] and "Carrier = Slow" in r["answer"]


def test_filtered_average_is_not_framed_as_ranking():
    r = answer_question(shipments(), "What is the average Cost for Carrier Slow?")
    assert "225" in r["answer"] and "highest" not in r["answer"]  # (200+500+50+150)/4


def test_numeric_condition_count():
    r = answer_question(shipments(), "How many shipments have weight_kg greater than 20?")
    assert "4 of 8" in r["answer"] and "weight_kg > 20" in r["answer"]


def test_correlation_reports_r_n_and_causation_caveat():
    r = answer_question(shipments(), "Is there a correlation between weight_kg and Cost?")
    assert "r = 1.00" in r["answer"] and "n = 8" in r["answer"]
    assert any("causation" in x for x in r["limitations"])


def test_trend_percentage_change_is_exact():
    r = answer_question(shipments(), "How did Cost change over time?")
    assert "300 in 2025-01 to 950 in 2025-03" in r["answer"] and "+216.7%" in r["answer"]


def test_frequency_and_distinct():
    assert "FastCo with 4 records" in answer_question(shipments(), "Which Carrier is most common?")["answer"]
    assert "3 distinct" in answer_question(shipments(), "How many unique Warehouse are there?")["answer"]


def test_distribution_statistics():
    r = answer_question(shipments(), "What is the distribution of weight_kg?")
    assert "median 22.5" in r["answer"] and "mean 24.38" in r["answer"]


def test_dataset_description():
    r = answer_question(shipments(), "What does this dataset contain?")
    assert "8 rows and 6 columns" in r["answer"]


def test_missing_values_excluded_and_disclosed():
    f = shipments()
    f.loc[0, "Cost"] = None
    r = answer_question(f, "What is the total Cost?")
    assert "1,850" in r["answer"] and any("missing" in x for x in r["limitations"])  # 1950 - 100


def test_unrelated_question_returns_none_instead_of_guessing():
    assert answer_question(shipments(), "Why is the sky blue?") is None


def test_no_numeric_or_date_columns_still_works():
    f = pd.DataFrame({"Color": ["red", "red", "blue"], "Shape": ["sq", "ci", "sq"]})
    assert "red with 2 records" in answer_question(f, "Which Color is most common?")["answer"]
    assert answer_question(f, "How did Color change over time?") is None


def test_integrates_with_report_pipeline_and_keeps_question_id():
    out = analyze_business_questions(shipments(), ["Which Warehouse has the highest total Cost?"])[0]
    assert out["status"] == "evidence_available" and out["id"] == "question-1" and "Delhi" in out["answer"]


def test_change_question_without_date_column_is_not_answered_with_a_static_aggregate():
    f = pd.DataFrame({"ClaimAmount": [10, 20, 5, 8]})
    assert answer_question(f, "how much claimamount has fell?") is None
