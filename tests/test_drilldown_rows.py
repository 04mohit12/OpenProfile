"""Show rows: the rows behind a drill-down item or one value.

backend/app/core/drilldown.py rows_for (the Excel route /api/v1/excel/rows;
the browser twin is showRows in browser-drilldown.js, checked against it by
tools/compare_drilldown.py). Up to ROWS_LIMIT rows in file order, numbered
from 1 (header not counted), the drilled column first. Synthetic data only.
"""
from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest

from backend.app.core.drilldown import (
    DRILL_VALUE_MAX_CHARS,
    ROWS_LIMIT,
    drilldown_column,
    rows_for,
    value_basis,
)
from backend.app.core.profiler import profile_dataframe
from backend.app.services.file_profiler import profile_csv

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


def test_several_items_give_their_rows_together_once():
    """A combined count (outliers low and high) lists the rows of every item,
    in file order, each row once."""
    together = _rows({"items": ["case:lower", "case:upper", "leading_trailing_space"]})
    assert _numbers(together) == [1, 3, 6, 7]
    assert _numbers(_rows({"items": ["case:lower"]})) == _numbers(_rows({"item": "case:lower"}))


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
        blank = rows_for(df, columns[name], {"item": "blank"}, today=TODAY, limit=10**6)
        assert len(blank["rows"]) == (columns[name]["blank_count"] or 0), name
    assert checked > 80


def test_value_basis_follows_the_item():
    assert value_basis("length:5") == value_basis("leading_trailing_space") == "stored"
    assert value_basis("zero_width") == value_basis("non_ascii") == "stored"
    assert value_basis("case:upper") == value_basis("pattern:Aaaa") == value_basis("outlier_low") == "trimmed"


def test_every_listed_value_gives_as_many_rows_as_its_count():
    df = pl.read_csv(CURATED, infer_schema=False)
    columns = {c["name"]: c for c in profile_dataframe(df)["columns"]}
    for name in df.columns:
        drill = drilldown_column(df[name], columns[name], today=TODAY)
        for item, entry in drill["items"].items():
            basis = value_basis(item)
            for value in entry["values"]:
                if value.get("truncated"):
                    continue
                result = rows_for(df, columns[name], {"value": value["value"], "basis": basis},
                                  today=TODAY, limit=10**6)
                assert len(result["rows"]) == value["count"], (name, item, basis)


# tests/fixtures/pairs_curated.csv: one finding of each check on two columns.
# tools/compare_drilldown.py runs the browser's Show rows on the same file.
@pytest.fixture(scope="module")
def pairs():
    path = ROOT / "tests" / "fixtures" / "pairs_curated.csv"
    return pl.read_csv(path, infer_schema=False), profile_csv(str(path))


def _pair_rows(pairs, column, item, partner):
    df, profile = pairs
    columns = {c["name"]: c for c in profile["columns"]}
    return rows_for(df, columns[column], {"item": item}, today=TODAY, partner=columns[partner])


def test_the_pairs_fixture_has_one_finding_of_each_kind(pairs):
    assert pairs[1]["row_checks"] == {
        "date_order": [{"earlier": "order_date", "later": "delivery_date", "rows": 3, "checked_rows": 234}],
        "one_value_per": [{"code": "branch_code", "name": "branch_name", "rows": 4, "checked_rows": 237}],
    }


def test_rows_of_a_date_before_the_one_it_follows(pairs):
    result = _pair_rows(pairs, "delivery_date", "before:order_date", "order_date")
    assert result["columns"][:2] == ["delivery_date", "order_date"]
    assert [(r["row"], r["values"][:2]) for r in result["rows"]] == [
        (21, ["12/01/2024", "2024-01-22"]),
        (61, ["21/02/2024", "2024-03-02"]),
        (151, ["21/05/2024", "2024-05-31"]),
    ]


def test_rows_of_a_code_with_an_unusual_name(pairs):
    """A name in spaces is the same name, and NA is a missing one, not another."""
    result = _pair_rows(pairs, "branch_name", "odd_for:branch_code", "branch_code")
    assert result["columns"][:2] == ["branch_name", "branch_code"]
    assert [(r["row"], r["values"][:2]) for r in result["rows"]] == [
        (8, ["Pune West", "B03"]),
        (101, [" Agra ", "B06"]),
        (216, ["Pune West", "B01"]),
        (217, ["Mysuru", "B02"]),
    ]


def test_placeholders_of_the_pairs_fixture(pairs):
    columns = {c["name"]: c for c in pairs[1]["columns"]}
    fee, seen = columns["consult_fee"], columns["seen_on"]
    assert (fee["placeholder_count"], fee["numeric_invalid_count"], fee["numeric_mean"]) == (60, 0, 223.8889)
    assert (seen["placeholder_count"], seen["unparsed_date_count"]) == (48, 2)      # 0000-00-00; call again


def _compare_drilldown():
    spec = importlib.util.spec_from_file_location("compare_drilldown", ROOT / "tools" / "compare_drilldown.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_comparison_covers_both_checks_and_never_passes_on_nothing(monkeypatch, capsys):
    tool = _compare_drilldown()
    fixtures = ROOT / "tests" / "fixtures"
    assert tool.pair_count(tool.python_rows(fixtures / "pairs_curated.csv", {}, True)) == "1 before, 1 odd_for"

    # A file with no such finding: the browser and Python agree on nothing.
    monkeypatch.setattr(tool.CE, "find_browser", lambda *_: "browser")
    monkeypatch.setattr(tool.CE, "browser_profile", lambda *_, **__: {"drills": {}, "rows": [], "values": []})
    args = SimpleNamespace(pairs=True, browser=None, engine=None, timeout=1, multipass=None,
                           show_values=False, limit=40)
    assert tool.run(CURATED, args, "curated") == 1
    assert "NOTHING CHECKED" in capsys.readouterr().out
