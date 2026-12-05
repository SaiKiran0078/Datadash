import pandas as pd

from app.api.routes.datasets import _pick_pivot_segments, _structural_missing_context
from app.engine.insights import _group_phrase


def test_structural_missingness_is_detected_when_every_missing_row_shares_a_rare_value():
    n = 200
    tenure = [0] * 4 + list(range(1, n - 3))
    total = [None] * 4 + [float(t * 10) for t in tenure[4:]]
    frame = pd.DataFrame({"tenure": tenure, "TotalCharges": total, "city": ["A", "B"] * (n // 2)})
    schema = [{"name": "tenure", "kind": "numeric"}, {"name": "TotalCharges", "kind": "numeric"}, {"name": "city", "kind": "categorical"}]
    context = _structural_missing_context(frame, frame["TotalCharges"].isna(), "TotalCharges", schema)
    assert context and context["column"] == "tenure" and context["value"] == "0" and context["records"] == 4


def test_random_missingness_has_no_structural_context():
    frame = pd.DataFrame({"x": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10], "y": [1.0, None, 3.0, None, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]})
    schema = [{"name": "x", "kind": "numeric"}, {"name": "y", "kind": "numeric"}]
    assert _structural_missing_context(frame, frame["y"].isna(), "y", schema) is None


def test_group_phrase_disambiguates_generic_labels():
    assert _group_phrase("Yes", "MultipleLines") == "MultipleLines = Yes"
    assert _group_phrase("Fiber optic", "InternetService") == "Fiber optic (InternetService)"
    assert _group_phrase("Senior citizen", "SeniorCitizen") == "Senior citizen"


def test_pivot_selection_prefers_headline_measures_and_distinct_dimensions():
    groups = lambda a, b: [{"value": "x", "count": 50, "sum": 1.0, "mean": a}, {"value": "y", "count": 50, "sum": 1.0, "mean": b}]
    segments = [
        {"category": "gender", "measure": "tenure", "groups": groups(32, 32.5)},
        {"category": "gender", "measure": "TotalCharges", "groups": groups(2300, 2310)},
        {"category": "Contract", "measure": "TotalCharges", "groups": groups(1500, 3500)},
    ]
    chosen = _pick_pivot_segments(segments)
    assert [(s["category"], s["measure"]) for s in chosen] == [("Contract", "TotalCharges"), ("gender", "TotalCharges")]
