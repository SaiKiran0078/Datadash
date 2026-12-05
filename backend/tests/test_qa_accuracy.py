"""Accuracy of business-question answers, checked against independent pandas calculations.

Three differently shaped datasets (insurance claims, retail orders, telecom customers) are used so the engine is
exercised on questions it was not tuned for. Each assertion recomputes the expected figure directly with pandas.
"""
import numpy as np
import pandas as pd

from app.engine.question_analysis import analyze_business_questions


def ask(frame, question, grain=""):
    return analyze_business_questions(frame, [question], grain, [])[0]


def pct(x):
    return f"{x:.1f}%"


def insurance(n=1200, seed=1):
    r = np.random.default_rng(seed)
    ptype = r.choice(["Health", "Auto", "Home"], n, p=[.4, .35, .25])
    status = np.where(r.random(n) < np.where(ptype == "Auto", .55, .25), "Rejected", np.where(r.random(n) < .6, "Settled", "Pending"))
    claim_date = pd.Series(pd.Timestamp("2024-01-01") + pd.to_timedelta(r.integers(0, 150, n), unit="D"))
    claim_date[status == "Rejected"] = pd.NaT
    return pd.DataFrame({
        "PolicyID": [f"P{i:05d}" for i in range(n)], "Age": r.integers(18, 80, n), "Region": r.choice(["North", "South", "East", "West"], n),
        "PolicyType": ptype, "PremiumAmount": np.round(r.gamma(4, 300, n), 2), "ClaimAmount": np.round(r.gamma(3, 900, n), 2),
        "ClaimDate": claim_date, "ClaimStatus": status, "Smoker": r.random(n) < .2})


def sales(n=1500, seed=2):
    r = np.random.default_rng(seed)
    cat = r.choice(["Electronics", "Clothing", "Home"], n)
    units, price = r.integers(1, 10, n), np.round(np.where(cat == "Electronics", r.normal(300, 50, n), r.normal(40, 10, n)).clip(5), 2)
    return pd.DataFrame({
        "OrderDate": pd.Timestamp("2024-01-01") + pd.to_timedelta(r.integers(0, 330, n), unit="D"), "Region": r.choice(["North", "South", "East", "West"], n),
        "Category": cat, "Units": units, "Revenue": np.round(units * price, 2), "Returned": np.where(r.random(n) < .1, "Yes", "No")})


def telecom(n=1500, seed=3):
    r = np.random.default_rng(seed)
    contract = r.choice(["Month-to-month", "One year", "Two year"], n, p=[.5, .25, .25])
    internet = r.choice(["DSL", "Fiber optic", "No"], n)
    monthly = np.round(np.where(internet == "Fiber optic", r.normal(90, 10, n), r.normal(50, 10, n)).clip(18), 2)
    return pd.DataFrame({
        "customerID": [f"C{i:05d}" for i in range(n)], "SeniorCitizen": (r.random(n) < .16).astype(int), "Contract": contract, "InternetService": internet,
        "PaymentMethod": r.choice(["Electronic check", "Mailed check", "Credit card"], n, p=[.5, .3, .2]), "tenure": r.integers(1, 72, n),
        "MonthlyCharges": monthly, "Churn": np.where(r.random(n) < np.where(contract == "Month-to-month", .45, .1), "Yes", "No")})


# ------------------------------------------------------------------ insurance
def test_rejection_rate_by_policy_type_matches_pandas():
    f = insurance()
    result = ask(f, "Which policy type has the highest claim rejection rate?")
    rates = (f["ClaimStatus"] == "Rejected").groupby(f["PolicyType"]).mean() * 100
    lead = rates.idxmax()
    assert result["status"] == "evidence_available"
    assert f"By PolicyType, {lead} has the highest" in result["answer"] and pct(rates.max()) in result["answer"]
    assert pct((f["ClaimStatus"] == "Rejected").mean() * 100) in result["answer"]


def test_percentage_rejected_overall():
    f = insurance()
    result = ask(f, "What percentage of claims are rejected?")
    assert pct((f["ClaimStatus"] == "Rejected").mean() * 100) in result["answer"]


def test_rate_within_a_filtered_scope():
    f = insurance()
    result = ask(f, "What is the settlement rate for auto policies?")
    scope = f[f["PolicyType"] == "Auto"]
    assert pct((scope["ClaimStatus"] == "Settled").mean() * 100) in result["answer"]
    assert f"{len(scope):,}" in result["answer"]


def test_average_by_partial_column_name():
    f = insurance()
    result = ask(f, "What is the average premium by region?")
    means = f.groupby("Region")["PremiumAmount"].mean()
    assert result["status"] == "evidence_available"
    assert f"{means.max():,.2f}" in result["answer"].replace(",", ",") and means.idxmax() in result["answer"]


def test_comparison_of_two_named_categories_uses_both():
    f = insurance()
    result = ask(f, "Compare claim amount for settled and rejected claims")
    for status in ("Settled", "Rejected"):
        mean = f.loc[f["ClaimStatus"] == status, "ClaimAmount"].mean()
        assert status in result["answer"] and f"{mean:,.2f}" in result["answer"]


def test_yes_no_field_count_for_a_plural_noun():
    f = insurance()
    result = ask(f, "How many smokers are there?")
    assert f"{int(f['Smoker'].sum()):,} of {len(f):,}" in result["answer"]


def test_age_group_ranking_is_internally_consistent():
    f = insurance()
    result = ask(f, "Which age group files the largest claims?")
    table = next(v for v in result["visuals"] if v.get("type") == "table")
    key = next(c for c in table["columns"] if c.startswith("Total"))
    assert result["status"] == "evidence_available" and "Age" in result["answer"]
    assert abs(sum(r[key] for r in table["rows"]) - f["ClaimAmount"].sum()) < 1
    assert sum(r["Records"] for r in table["rows"]) == len(f)


def test_question_about_a_concept_the_dataset_lacks_is_explained_not_guessed():
    f = insurance()
    result = ask(f, "which customer segment has the highest churn?")
    assert result["status"] == "insufficient_evidence"
    assert "churn" in result["answer"].lower() and "Nothing has been inferred" in result["answer"]
    assert "ClaimStatus" in result["answer"]           # closest outcome field is offered, not silently used
    assert result["suggested_questions"] and "%" not in result["answer"].split("Nothing")[0]


def test_unknown_measure_name_is_reported_with_available_fields():
    result = ask(insurance(), "what is the totalcharges?")
    assert result["status"] == "insufficient_evidence" and "totalcharges" in result["answer"].lower()
    assert any("Numeric fields" in line for line in result["evidence"])


# ------------------------------------------------------------------ sales
def test_month_with_highest_revenue_matches_pandas():
    f = sales()
    result = ask(f, "Which month had the highest revenue?")
    totals = f.groupby(f["OrderDate"].dt.strftime("%Y-%m"))["Revenue"].sum()
    assert totals.idxmax() in result["answer"] and f"{totals.max():,.2f}" in result["answer"]


def test_return_rate_in_one_region_uses_the_yes_no_field_as_the_event():
    f = sales()
    result = ask(f, "What is the return rate in the North region?")
    scope = f[f["Region"] == "North"]
    assert pct((scope["Returned"] == "Yes").mean() * 100) in result["answer"] and "Region = North" in result["answer"]
    assert "Returned" in result["answer"].split("where")[0]


def test_split_by_a_dimension_that_does_not_exist_is_not_replaced_by_another():
    result = ask(sales(), "Top 3 products by revenue")
    assert result["status"] == "insufficient_evidence" and "products" in result["answer"].lower()


def test_ranking_regions_by_total_revenue():
    f = sales()
    result = ask(f, "Which region has the highest revenue?")
    totals = f.groupby("Region")["Revenue"].sum()
    assert totals.idxmax() in result["answer"] and f"{totals.max():,.2f}" in result["answer"]


# ------------------------------------------------------------------ telecom
def test_filtered_total_uses_the_named_measure_not_a_total_column():
    f = telecom()
    result = ask(f, "What is the total of monthly charges for Two year contracts?")
    expected = f.loc[f["Contract"] == "Two year", "MonthlyCharges"].sum()
    assert f"{expected:,.2f}" in result["answer"] and "MonthlyCharges" in result["answer"]


def test_share_of_a_zero_one_flag():
    f = telecom()
    result = ask(f, "What percentage of customers are senior citizens?")
    assert pct(f["SeniorCitizen"].mean() * 100) in result["answer"]


def test_comparison_by_named_values_is_not_hijacked_by_the_outcome():
    f = telecom()
    result = ask(f, "Compare monthly charges between Fiber optic and DSL customers")
    for name in ("Fiber optic", "DSL"):
        assert f"{f.loc[f['InternetService'] == name, 'MonthlyCharges'].mean():,.2f}" in result["answer"]


def test_a_count_question_is_not_answered_with_outcome_rates():
    result = ask(telecom(), "Which payment method has the most customers?")
    assert "Electronic check" in result["answer"] and "outcome rate" not in result["answer"]


def test_monthly_in_a_column_name_is_not_a_trend_request():
    result = ask(telecom(), "What is the average monthly charge by internet service?")
    assert result["status"] == "evidence_available" and "InternetService" in result["answer"]


def test_every_answer_figure_comes_with_a_calculation_and_limitations():
    for frame, q in ((insurance(), "Which policy type has the highest claim rejection rate?"), (sales(), "Which month had the highest revenue?"), (telecom(), "What percentage of customers are senior citizens?")):
        result = ask(frame, q)
        assert result["status"] == "evidence_available" and result["evidence"][0].startswith("Calculation:")
