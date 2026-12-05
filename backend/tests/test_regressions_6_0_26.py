"""Regression tests for the 6.0.26 audit fixes."""
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from app.api.routes.datasets import _clean_frame, _fit_name
from app.core.ratelimit import RateLimiter
from app.engine.errors import DataError
from app.engine.formula import evaluate_formula
from app.engine.inference import analyze_frame, to_numeric_text
from app.engine.pipeline import ingest
from app.engine.profile import profile_frame
from app.engine.query import apply_filters
from app.services.dataset_store import DatasetStore


def kinds(ing):
    return {c["name"]: c["kind"] for c in ing.schema}


# ---------------------------------------------------------------- ingestion
def test_decimal_comma_numbers_are_not_inflated():
    ing = ingest("eu.csv", "item;price\nA;1,5\nB;2,25\nC;10,75\nD;3,10\n".encode())
    assert ing.frame["price"].tolist() == [1.5, 2.25, 10.75, 3.1]


def test_european_thousands_and_decimal_comma():
    out = to_numeric_text(pd.Series(["1.234,50", "2.000,25", "10,75"]))
    assert out.tolist() == [1234.5, 2000.25, 10.75]


def test_us_thousands_separators_still_work():
    assert to_numeric_text(pd.Series(["1,234", "$5,678.90", "(1,200)", "12%"])).tolist() == [1234.0, 5678.9, -1200.0, 12.0]


def test_trailing_delimiter_on_rows_does_not_shift_columns():
    ing = ingest("t.csv", b"a,b\n1,2,\n3,4,\n5,6,\n")
    assert ing.frame["a"].tolist() == [1.0, 3.0, 5.0]
    assert ing.frame["b"].tolist() == [2.0, 4.0, 6.0]


def test_infinite_and_overflow_values_do_not_crash_upload():
    rows = "\n".join(str(i) for i in range(1, 30))
    for token in ("inf", "Infinity", "-inf", "1e999"):
        ingest("t.csv", f"v,w\n{rows.splitlines()[0]},1\n{token},2\n".encode() + "\n".join(f"{i},{i}" for i in range(2, 30)).encode())
    assert np.isnan(to_numeric_text(pd.Series(["inf", "1e999"])).iloc[0])


def test_huge_constant_numbers_do_not_crash_profile():
    ing = ingest("t.csv", b"v\n1e19\n1e19\n1e19\n")
    assert ing.profile["rows"] == 3


def test_long_digit_strings_stay_text():
    ing = ingest("t.csv", b"acct,amt\n4111111111111111,5\n4111111111111112,6\n4111111111111113,7\n")
    assert kinds(ing)["acct"] != "numeric"
    assert ing.frame["acct"].tolist()[0] == "4111111111111111"


def test_dash_and_question_mark_are_missing_values():
    body = "k,v\n" + "\n".join(f"a,{i * 1.5}" for i in range(1, 21)) + "\na,-\na,--\na,?\n"
    ing = ingest("t.csv", body.encode())
    assert kinds(ing)["v"] == "numeric"


def test_ragged_csv_error_names_the_line():
    with pytest.raises(DataError, match="line 3"):
        ingest("t.csv", b"a,b,c\n1,2,3\n4,5,6,7\n")


def test_blank_header_gets_a_readable_name():
    ing = ingest("t.csv", b"a,,b\n1,2,3\n4,5,6\n")
    assert [c["name"] for c in ing.schema] == ["a", "column_2", "b"]


def test_day_first_header_conflict_is_reported():
    ing = ingest("t.csv", b"order_date (dd/mm/yyyy),amount\n01/02/2024,10\n15/03/2024,20\n03/25/2024,30\n04/30/2024,40\n")
    assert any(d["column"].startswith("order_date") for d in ing.profile["ingestion_diagnostics"])


# ---------------------------------------------------------------- formulas, cleaning, filters
def test_division_by_zero_in_formula_is_missing_not_infinite():
    frame = pd.DataFrame({"a": [1.0, 2.0, 3.0, 4.0], "b": [1.0, 0.0, 2.0, 4.0]})
    assert pd.isna(evaluate_formula(frame, "a / b").iloc[1])
    cleaned, _ = _clean_frame(frame, [{"type": "calculated_column", "new_name": "r", "formula": "log(a - a)"}])
    typed, schema = analyze_frame(cleaned)
    profile_frame(typed, schema)    # used to raise "autodetected range is not finite"


def test_bad_cleaning_arguments_are_data_errors_not_crashes():
    frame = pd.DataFrame({"x": [1.0, 2.0, 3.0, 4.0, 5.0], "t": list("abcde")})
    with pytest.raises(DataError):
        _clean_frame(frame, [{"type": "remove_outliers", "column": "x", "factor": "abc"}])
    with pytest.raises(DataError):
        _clean_frame(frame, [{"type": "replace_value", "column": "t"}])


def test_datetime_filters_reject_lists_and_accept_timezones():
    frame = pd.DataFrame({"d": pd.to_datetime(["2023-01-01", "2023-06-01", "2023-12-01"])})
    schema = [{"name": "d", "kind": "datetime"}]
    with pytest.raises(DataError):
        apply_filters(frame, schema, [{"column": "d", "op": "eq", "value": ["2023-01-01"]}])
    kept = apply_filters(frame, schema, [{"column": "d", "op": "gte", "value": "2023-06-01T00:00:00Z"}])
    assert len(kept) == 2


def test_contains_filter_requires_a_value():
    frame = pd.DataFrame({"t": ["a", "b"]})
    with pytest.raises(DataError):
        apply_filters(frame, [{"name": "t", "kind": "text"}], [{"column": "t", "op": "contains", "value": ""}])


# ---------------------------------------------------------------- infrastructure
def test_generated_names_fit_their_columns():
    long = "x" * 150
    assert len(_fit_name(long, " — Analyst dashboard", 120)) <= 120
    assert _fit_name(long, " — Analyst dashboard", 120).endswith(" — Analyst dashboard")
    assert _fit_name("Sales", " — Analyst dashboard", 120) == "Sales — Analyst dashboard"


def test_rate_limiter_forgets_idle_clients():
    now = [0.0]
    limiter = RateLimiter(max_calls=2, window_seconds=10, clock=lambda: now[0])
    for i in range(499):
        limiter.allow(f"ip{i}")
    now[0] = 100.0
    limiter.allow("fresh")           # the 500th call triggers the sweep
    assert set(limiter._hits) == {"fresh"}


def test_store_cache_hit_does_not_reread_the_snapshot(tmp_path):
    ing = ingest("s.csv", b"a,b\n1,x\n2,y\n3,z\n")
    store = DatasetStore(tmp_path)
    ds = SimpleNamespace(stored_name=store.save(ing.frame), schema_json=ing.schema)
    first = store.load(ds)
    (tmp_path / ds.stored_name).unlink()     # a hit must be served without touching storage
    assert store.load(ds) is first


def test_postgres_scheme_is_normalised():
    from app.db.session import normalize_database_url
    assert normalize_database_url("postgres://u:p@h/db") == "postgresql://u:p@h/db"
    assert normalize_database_url("sqlite://") == "sqlite://"


def test_excel_export_has_no_empty_default_sheet():
    from app.api.routes.dashboards import _make_excel_workbook
    from openpyxl import load_workbook
    import io

    ing = ingest("s.csv", b"region,revenue\nN,10\nS,20\nN,30\nS,40\n")
    dataset = SimpleNamespace(name="t", schema_json=ing.schema)
    dashboard = SimpleNamespace(widgets=[], filters=[])
    book = load_workbook(io.BytesIO(_make_excel_workbook(dashboard, dataset, ing.frame, [])))
    assert "Sheet" not in book.sheetnames and book.sheetnames[0] == "Data"
