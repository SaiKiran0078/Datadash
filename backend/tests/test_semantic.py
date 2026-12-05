import pandas as pd

from app.engine.semantic import analyze_semantics
from app.engine.profile import profile_frame


def test_credit_risk_domain_and_binary_default_not_a_measure():
    frame = pd.DataFrame({
        "LoanID": ["L1", "L2", "L3", "L4"],
        "LoanAmount": [1000, 2000, 1500, 3000],
        "CreditScore": [650, 700, 620, 720],
        "Default": [0, 1, 0, 1],
    })
    schema = [
        {"name": "LoanID", "kind": "categorical"},
        {"name": "LoanAmount", "kind": "numeric"},
        {"name": "CreditScore", "kind": "numeric"},
        {"name": "Default", "kind": "numeric"},
    ]
    result = analyze_semantics(frame, schema)
    assert result["primary_domain"] == "credit_risk"
    assert "LoanID" not in [m["column"] for m in result["measure_candidates"]]
    assert "Default" not in [m["column"] for m in result["measure_candidates"]]
    assert any("binary" in warning.lower() for warning in result["interpretation_warnings"])


def test_churn_and_insurance_domain_hypotheses():
    churn = pd.DataFrame({"Churn": ["Yes", "No"], "tenure": [2, 24], "MonthlyCharges": [80, 60]})
    cs = [{"name":"Churn","kind":"boolean"},{"name":"tenure","kind":"numeric"},{"name":"MonthlyCharges","kind":"numeric"}]
    assert analyze_semantics(churn, cs)["primary_domain"] == "customer_churn"

    insurance = pd.DataFrame({"PremiumAmount":[100,200], "ClaimAmount":[0,50], "ClaimStatus":["Rejected","Settled"]})
    ins = [{"name":"PremiumAmount","kind":"numeric"},{"name":"ClaimAmount","kind":"numeric"},{"name":"ClaimStatus","kind":"categorical"}]
    assert analyze_semantics(insurance, ins)["primary_domain"] == "insurance"


def test_unknown_dataset_falls_back_to_general_without_inventing_domain():
    frame = pd.DataFrame({"x_value":[2,3,4], "group_code":["a","b","a"]})
    schema = [{"name":"x_value","kind":"numeric"},{"name":"group_code","kind":"categorical"}]
    result = analyze_semantics(frame, schema)
    assert result["primary_domain"] == "general"
    assert "hypotheses" in result["disclaimer"] or "hypotheses" in result["disclaimer"]


def test_binary_numeric_flag_is_not_marked_as_statistical_outlier():
    frame = pd.DataFrame({"Default": pd.Series([0,1,0,1], dtype="Int64")})
    profile = profile_frame(frame, [{"name":"Default","kind":"numeric"}])
    col = profile["column_profiles"][0]
    assert col["binary_flag"] is True
    assert "outliers" not in col
