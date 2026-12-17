"""Show rows: the rows behind a drill-down item or one value.

backend/app/core/drilldown.py rows_for (the Excel route /api/v1/excel/rows;
the browser twin is showRows in browser-drilldown.js, checked against it by
tools/compare_drilldown.py). Up to ROWS_LIMIT rows in file order, numbered
from 1 (header not counted), the drilled column first. Synthetic data only.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl
import pytest

from backend.app.core.drilldown import (
    DRILL_VALUE_MAX_CHARS,
    ROWS_LIMIT,
    drilldown_column,
    rows_for,
)
from backend.app.core.profiler import profile_dataframe

ROOT = Path(__file__).resolve().parents[1]
CURATED = ROOT / "tests" / "fixtures" / "drilldown_curated.csv"
TODAY = date(2026, 12, 16)

NAMES = pl.DataFrame({
    "id": [str(i) for i in range(1, 9)],
    "name": [" Asha", "Ravi", "ravi", "", None, "Asha ", "RAVI", "Asha"],
    "city": ["Pune", "Delhi", "Pune", "Agra", "Agra", "Pune", "Goa", "Goa"],
})


def _rows(target, df=NAMES, column="name", **kwargs):
    profile = {c["name"]: c for c in profile_dataframe(df)["columns"]}
    return rows_for(df, profile[column], target, today=TODAY, **kwargs)


def _numbers(result):
    return [r["row"] for r in result["rows"]]


def test_rows_of_an_item_with_the_drilled_column_first():
    result = _rows({"item": "leading_trailing_space"})
    assert result["column"] == "name"
    assert result["columns"] == ["name", "id", "city"]
    assert result["limit"] == ROWS_LIMIT == 1000
    assert result["more"] is False
    assert result["rows"] == [
        {"row": 1, "values": [" Asha", "1", "Pune"]},
        {"row": 6, "values": ["Asha ", "6", "Pune"]},
    ]


def test_trimmed_items_match_every_stored_form():
    assert _numbers(_rows({"item": "case:mixed"})) == [1, 2, 6, 8]
    assert _numbers(_rows({"item": "case:lower"})) == [3]
    assert _numbers(_rows({"item": "case:upper"})) == [7]


def test_rows_with_one_value_trimmed_or_as_stored():
    assert _numbers(_rows({"value": "Asha", "basis": "trimmed"})) == [1, 6, 8]
    assert _numbers(_rows({"value": "Asha", "basis": "stored"})) == [8]
    assert _numbers(_rows({"value": " Asha", "basis": "stored"})) == [1]
    assert _numbers(_rows({"value": "Nobody", "basis": "trimmed"})) == []


def test_rows_with_no_value_and_with_a_blank_value():
    null = _rows({"item": "null"})
    assert null["rows"] == [{"row": 5, "values": [None, "5", "Agra"]}]
    assert _numbers(_rows({"item": "blank"})) == [4]


def test_an_item_the_column_does_not_have_gives_no_rows():
    result = _rows({"item": "future_date"})
    assert result["rows"] == [] and result["more"] is False


def test_unknown_target_is_refused():
    with pytest.raises(ValueError):
        _rows({"value": "Asha", "basis": "sideways"})
    with pytest.raises(ValueError):
        _rows({})


def test_at_most_the_limit_in_file_order_and_more_is_said():
    df = pl.DataFrame({"code": ["x"] * 1005 + ["y"], "n": [str(i) for i in range(1006)]})
    result = _rows({"value": "x", "basis": "trimmed"}, df=df, column="code")
    assert len(result["rows"]) == 1000 and result["more"] is True
    assert result["rows"][0] == {"row": 1, "values": ["x", "0"]}
    assert result["rows"][-1]["row"] == 1000
    exact = _rows({"value": "x", "basis": "trimmed"}, df=df, column="code", limit=1005)
    assert len(exact["rows"]) == 1005 and exact["more"] is False


def test_long_cells_are_cut_and_marked():
    long_text = "A" * (DRILL_VALUE_MAX_CHARS + 5)
    df = pl.DataFrame({"code": ["k", "j"], "note": [long_text, "short"]})
    result = _rows({"value": "k", "basis": "stored"}, df=df, column="code")
    assert result["rows"] == [{"row": 1, "values": ["k", "A" * DRILL_VALUE_MAX_CHARS], "cut": [1]}]


def test_every_item_gives_as_many_rows_as_its_count():
    df = pl.read_csv(CURATED, infer_schema=False)
    columns = {c["name"]: c for c in profile_dataframe(df)["columns"]}
    checked = 0
    for name in df.columns:
        drill = drilldown_column(df[name], columns[name], today=TODAY)
        for item, entry in drill["items"].items():
            result = rows_for(df, columns[name], {"item": item}, today=TODAY, limit=10**6)
            assert len(result["rows"]) == entry["count"], (name, item)
            checked += 1
        null = rows_for(df, columns[name], {"item": "null"}, today=TODAY, limit=10**6)
        assert len(null["rows"]) == columns[name]["null_count"], name
    assert checked > 80


def test_every_listed_value_gives_as_many_rows_as_its_count():
    df = pl.read_csv(CURATED, infer_schema=False)
    columns = {c["name"]: c for c in profile_dataframe(df)["columns"]}
    stored_items = ("length:", "leading_trailing_space", "non_ascii", "line_break",
                    "non_breaking_space", "zero_width")
    for name in df.columns:
        drill = drilldown_column(df[name], columns[name], today=TODAY)
        for item, entry in drill["items"].items():
            basis = "stored" if item.startswith(stored_items) else "trimmed"
            for value in entry["values"]:
                if value.get("truncated"):
                    continue
                result = rows_for(df, columns[name], {"value": value["value"], "basis": basis},
                                  today=TODAY, limit=10**6)
                assert len(result["rows"]) == value["count"], (name, item, basis)
