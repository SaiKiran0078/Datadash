from types import SimpleNamespace

import pandas as pd

from app.api.routes.dashboards import (
    _export_business_kpis,
    _export_rendered_map,
    _export_widget_entries,
)


def test_insurance_export_kpis_prioritize_premium_and_claim_over_age():
    frame = pd.DataFrame({
        "Age": [30, 50],
        "PremiumAmount": [100.0, 200.0],
        "ClaimAmount": [10.0, 20.0],
        "CoverageAmount": [1000.0, 3000.0],
    })
    kpis = _export_business_kpis(frame)
    assert [item[1] for item in kpis] == ["PremiumAmount", "ClaimAmount", "CoverageAmount"]
    assert kpis[0][2] == "sum"
    assert kpis[2][2] == "mean"


def test_insurance_exports_remove_age_trend_and_add_financial_trends():
    frame = pd.DataFrame({
        "PolicyStartDate": ["2024-01-01", "2024-01-20", "2024-02-02"],
        "PremiumAmount": [100, 200, 300],
        "ClaimAmount": [10, 20, 30],
        "Age": [30, 50, 40],
    })
    dashboard = SimpleNamespace(widgets=[
        {"id": "age", "title": "Average Age over time", "page": "Trends",
         "spec": {"type": "line", "x": "PolicyStartDate", "y": "Age"}},
    ])
    widgets = _export_widget_entries(dashboard, frame)
    assert all("age" not in str(w.get("title", "")).lower() for w in widgets)
    assert {w["spec"]["y"] for w in widgets if w["page"] == "Trends"} == {"PremiumAmount", "ClaimAmount"}
    rendered = _export_rendered_map([], widgets, frame)
    assert rendered["dd_export_premiumamount_trend"]["data"]["labels"] == ["2024-01", "2024-02"]
    assert rendered["dd_export_premiumamount_trend"]["data"]["datasets"][0]["data"] == [300.0, 300.0]


def test_non_insurance_exports_keep_original_widgets():
    frame = pd.DataFrame({"Age": [30, 40], "Revenue": [10, 20]})
    original = [{"id": "age", "title": "Average Age over time", "page": "Trends",
                 "spec": {"x": "Date", "y": "Age"}}]
    dashboard = SimpleNamespace(widgets=original)
    assert _export_widget_entries(dashboard, frame) == original


def test_excel_export_contains_financial_trend_chart_and_business_first_kpis():
    from io import BytesIO
    from zipfile import ZipFile
    from openpyxl import load_workbook
    from app.api.routes.dashboards import _make_excel_workbook

    frame = pd.DataFrame({
        "Age": [30, 50, 40],
        "PolicyStartDate": ["2024-01-01", "2024-01-20", "2024-02-02"],
        "PremiumAmount": [100.0, 200.0, 300.0],
        "ClaimAmount": [10.0, 20.0, 30.0],
        "CoverageAmount": [1000.0, 2000.0, 3000.0],
    })
    schema = [{"name": c, "kind": "datetime" if "Date" in c else "numeric"} for c in frame.columns]
    dashboard = SimpleNamespace(widgets=[])
    dataset = SimpleNamespace(name="Insurance", schema_json=schema)
    payload = _make_excel_workbook(dashboard, dataset, frame, [])
    workbook = load_workbook(BytesIO(payload))
    assert "Financial Trends" in workbook.sheetnames
    assert len(workbook["Financial Trends"]._charts) == 1
    summary = dict(workbook["KPI Summary"].iter_rows(min_row=2, values_only=True))
    assert summary["Total Premium"] == 600.0
    assert summary["Total Claims"] == 60.0
    assert "Age — Sum" not in summary


def test_powerpoint_export_uses_business_kpis_not_total_age():
    from io import BytesIO
    from pptx import Presentation
    from app.api.routes.dashboards import _make_powerpoint_report

    frame = pd.DataFrame({
        "Age": [30, 50, 40],
        "PolicyStartDate": ["2024-01-01", "2024-01-20", "2024-02-02"],
        "PremiumAmount": [100.0, 200.0, 300.0],
        "ClaimAmount": [10.0, 20.0, 30.0],
    })
    schema = [{"name": c, "kind": "datetime" if "Date" in c else "numeric"} for c in frame.columns]
    dashboard = SimpleNamespace(name="Insurance report", widgets=[
        {"id": "age", "title": "Average Age over time", "page": "Trends",
         "spec": {"type": "line", "x": "PolicyStartDate", "y": "Age"}},
    ])
    dataset = SimpleNamespace(name="Insurance", schema_json=schema)
    payload = _make_powerpoint_report(dashboard, dataset, frame, [])
    prs = Presentation(BytesIO(payload))
    slide_text = "\\n".join(shape.text for slide in prs.slides for shape in slide.shapes if shape.has_text_frame)
    assert "Total Premium" in slide_text
    assert "Total Claims" in slide_text
    assert "Total Age" not in slide_text
    assert "Average Age over time" not in slide_text


def test_telco_exports_prioritise_churn_and_continuous_measures_not_binary_flags():
    from io import BytesIO
    from openpyxl import load_workbook
    from pptx import Presentation
    from app.api.routes.dashboards import _export_general_numeric_kpis, _export_outcome_kpis, _make_excel_workbook, _make_powerpoint_report

    frame = pd.DataFrame({
        "customerID": [f"C{i}" for i in range(6)],
        "SeniorCitizen": [0, 1, 0, 1, 0, 1],
        "tenure": [1, 12, 24, 36, 48, 60],
        "MonthlyCharges": [40, 50, 60, 70, 80, 90],
        "TotalCharges": [40, 600, 1440, 2520, 3840, None],
        "Churn": ["Yes", "No", "Yes", "No", "No", "No"],
    })
    schema = [
        {"name": "customerID", "kind": "id"},
        {"name": "SeniorCitizen", "kind": "numeric"},
        {"name": "tenure", "kind": "numeric"},
        {"name": "MonthlyCharges", "kind": "numeric"},
        {"name": "TotalCharges", "kind": "numeric"},
        {"name": "Churn", "kind": "categorical"},
    ]
    numeric = _export_general_numeric_kpis(frame, schema)
    assert all(column != "SeniorCitizen" for _label, column, _agg in numeric)
    assert all(column != "customerID" for _label, column, _agg in numeric)
    outcomes = _export_outcome_kpis(frame)
    assert outcomes[0][0] == "Churn rate"
    assert outcomes[0][2] == 33.33333333333333

    dataset = SimpleNamespace(name="Telco", schema_json=schema)
    dashboard = SimpleNamespace(name="Telco report", widgets=[])
    workbook = load_workbook(BytesIO(_make_excel_workbook(dashboard, dataset, frame, [])))
    assert "Data Quality" in workbook.sheetnames
    kpis = dict(workbook["KPI Summary"].iter_rows(min_row=2, values_only=True))
    assert "Churn rate" in kpis
    assert "SeniorCitizen — Sum" not in kpis
    quality = {row[0]: row for row in workbook["Data Quality"].iter_rows(min_row=2, values_only=True)}
    assert quality["TotalCharges"][4] == 1
    assert quality["SeniorCitizen"][7] == 0

    prs = Presentation(BytesIO(_make_powerpoint_report(dashboard, dataset, frame, [])))
    slide_text = "\n".join(shape.text for slide in prs.slides for shape in slide.shapes if shape.has_text_frame)
    assert "Churn rate" in slide_text
    assert "Total SeniorCitizen" not in slide_text
    assert "TotalCharges: 1" in slide_text


def test_export_data_quality_reports_original_missing_values_and_ignores_binary_outliers():
    from app.api.routes.dashboards import _export_data_quality_rows
    frame = pd.DataFrame({"SeniorCitizen": [0] * 19 + [1], "TotalCharges": [10.0] * 19 + [None]})
    schema = [{"name": "SeniorCitizen", "kind": "numeric"}, {"name": "TotalCharges", "kind": "numeric"}]
    rows = {item[0]: item for item in _export_data_quality_rows(frame, schema)}
    assert rows["SeniorCitizen"][7] == 0
    assert rows["TotalCharges"][4] == 1
    assert rows["TotalCharges"][5] == 5.0
