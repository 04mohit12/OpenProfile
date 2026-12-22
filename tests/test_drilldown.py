"""Drill-down (backend/app/core/drilldown.py): the values behind each count.

Runs on the curated synthetic file tests/fixtures/drilldown_curated.csv
(written by tools/make_drilldown_fixture.py). Expected values are written
out by hand, not computed. Synthetic data only.
"""
from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from backend.app.core.drilldown import (
    DRILL_VALUE_LIMIT,
    DRILL_VALUE_MAX_CHARS,
    drilldown_column,
    expected_item_counts,
)
from backend.app.core.profiler import profile_dataframe

ROOT = Path(__file__).resolve().parents[1]
CURATED = ROOT / "tests" / "fixtures" / "drilldown_curated.csv"
TODAY = date(2026, 12, 16)


def _frame() -> pl.DataFrame:
    return pl.read_csv(CURATED, infer_schema=False)


@pytest.fixture(scope="module")
def curated():
    df = _frame()
    profile = profile_dataframe(df)
    columns = {c["name"]: c for c in profile["columns"]}
    drills = {name: drilldown_column(df[name], columns[name], today=TODAY) for name in df.columns}
    return columns, drills


def _vals(*pairs):
    return [{"value": v, "count": n} for v, n in pairs]


def _item(count, distinct, *pairs):
    return {"count": count, "distinct": distinct, "values": _vals(*pairs)}


def _fixture_script():
    spec = importlib.util.spec_from_file_location("make_fixture", ROOT / "tools" / "make_drilldown_fixture.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_fixture_is_what_the_script_writes():
    module = _fixture_script()
    written = CURATED.read_bytes().decode("utf-8").replace("\r\n", "\n")
    assert written == module.render().replace("\r\n", "\n")


def test_the_pairs_fixture_is_what_the_script_writes():
    written = (ROOT / "tests" / "fixtures" / "pairs_curated.csv").read_bytes().decode("utf-8")
    assert written.replace("\r\n", "\n") == _fixture_script().pairs_csv().replace("\r\n", "\n")


def test_result_header(curated):
    _, drills = curated
    result = drills["pin_code"]
    assert result["column"] == "pin_code"
    assert result["rows"] == 240
    assert result["limit"] == DRILL_VALUE_LIMIT == 20
    assert DRILL_VALUE_MAX_CHARS == 200


def test_pin_code_items_exactly(curated):
    _, drills = curated
    assert drills["pin_code"]["items"] == {
        "pattern:999999": _item(215, 3, ("110001", 150), ("560034", 60), ("400001", 5)),
        "pattern:AAA99999": _item(6, 1, ("MMM33444", 6)),
        "pattern:A/A": _item(4, 1, ("N/A", 4)),
        "pattern:99999": _item(3, 1, ("11000", 3)),
        "not_main_pattern": {"count": 13, "distinct": 3, "values": [
            {"value": "MMM33444", "count": 6, "pattern": "AAA99999"},
            {"value": "N/A", "count": 4, "pattern": "A/A", "placeholder": True},
            {"value": "11000", "count": 3, "pattern": "99999"},
        ]},
        # Lengths and surrounding spaces are about the value as stored.
        "length:6": _item(210, 2, ("110001", 150), ("560034", 60)),
        "length:8": _item(6, 1, ("MMM33444", 6)),
        "length:7": _item(5, 1, (" 400001", 5)),
        "length:3": _item(4, 1, ("N/A", 4)),
        "length:5": _item(3, 1, ("11000", 3)),
        "class:numeric": _item(218, 4, ("110001", 150), ("560034", 60), ("400001", 5), ("11000", 3)),
        "class:alphanumeric": _item(6, 1, ("MMM33444", 6)),
        "class:other": _item(4, 1, ("N/A", 4)),
        "placeholder": _item(4, 1, ("N/A", 4)),
        "leading_trailing_space": _item(5, 1, (" 400001", 5)),
        "special_character": _item(4, 1, ("N/A", 4)),
        "contains_digit": _item(224, 5, ("110001", 150), ("560034", 60), ("MMM33444", 6),
                                ("400001", 5), ("11000", 3)),
        "case:upper": _item(10, 2, ("MMM33444", 6), ("N/A", 4)),
        "unusual_format": _item(9, 2, ("MMM33444", 6), ("11000", 3)),   # N/A is a placeholder
    }


def test_email_invalid_values(curated):
    _, drills = curated
    items = drills["email"]["items"]
    assert items["invalid"] == _item(15, 2, ("bad.email", 10), ("x@y", 5))
    assert items["leading_trailing_space"] == _item(5, 1, ("  kiran@example.com  ", 5))
    # Special characters are not checked for a validated column.
    assert "special_character" not in items


def test_amount_numeric_items(curated):
    _, drills = curated
    items = drills["amount"]["items"]
    assert items["numeric_invalid"] == _item(5, 2, ("abc", 4), ("inf", 1))
    assert items["outlier_high"] == _item(3, 1, ("5000", 3))
    assert items["outlier_low"] == _item(2, 1, ("-900", 2))
    assert items["not_main_pattern"]["values"] == [
        {"value": "abc", "count": 4, "pattern": "aaa"},
        {"value": "5000", "count": 3, "pattern": "9999"},
        {"value": "-900", "count": 2, "pattern": "-999"},
        {"value": "inf", "count": 1, "pattern": "aaa"},
    ]
    # Character checks are skipped for a mostly numeric column.
    assert not {"contains_digit", "case:upper", "case:lower", "special_character"} & set(items)


def test_flag_other_values(curated):
    _, drills = curated
    assert drills["kyc_flag"]["items"]["flag_other"] == _item(10, 2, ("Maybe", 6), ("X", 4))


def test_date_items(curated):
    _, drills = curated
    items = drills["dob"]["items"]
    assert items["future_date"] == _item(5, 1, ("2099-01-01", 5))
    assert items["dummy_date"] == _item(12, 2, ("1900-01-01", 10), ("1850-05-05", 2))
    assert items["year:1985"] == _item(100, 1, ("1985-03-12", 100))
    assert items["year:1850"] == _item(2, 1, ("1850-05-05", 2))
    assert sorted(k for k in items if k.startswith("year:")) == [
        "year:1850", "year:1900", "year:1985", "year:1990", "year:2099"]


def test_text_quality_and_hidden_characters(curated):
    _, drills = curated
    items = drills["full_name"]["items"]
    assert items["double_space"] == _item(20, 1, ("kiran  das", 20))
    assert items["non_ascii"] == _item(20, 4, ("Zoë Fernandes", 10), ("Meera Iyer", 5),
                                       ("Line Break", 3), ("Zero​Width", 2))
    assert items["line_break"] == _item(3, 1, ("Line Break", 3))
    assert items["non_breaking_space"] == _item(5, 1, ("Meera Iyer", 5))
    assert items["zero_width"] == _item(2, 1, ("Zero​Width", 2))
    assert items["special_character"] == _item(7, 2, ("O'Brien", 5), ("Zero​Width", 2))
    assert items["placeholder"] == _item(5, 1, ("TBD", 5))
    assert items["leading_trailing_space"] == _item(5, 1, (" Padded ", 5))
    assert items["case:lower"] == _item(20, 1, ("kiran  das", 20))
    assert "not_main_pattern" not in items


def test_every_item_count_equals_the_profile_count(curated):
    columns, drills = curated
    checked = 0
    for name, column in columns.items():
        items = drills[name]["items"]
        expected = expected_item_counts(column)
        assert expected, name
        # Each entry: item ids whose counts add up to one profile count
        # (outliers below and above share one count in the profile).
        for item_ids, count in expected:
            assert sum(items.get(i, {}).get("count", 0) for i in item_ids) == count, (name, item_ids)
            checked += 1
        # Nothing reported that the profile does not count (items of count 0 are left out).
        known = {i for item_ids, count in expected if count for i in item_ids}
        assert set(items) <= known, (name, set(items) - known)
        assert {ids[0] for ids, count in expected if count and len(ids) == 1} <= set(items), name
        for item in items.values():
            assert item["count"] > 0 and item["distinct"] >= len(item["values"])
    assert checked > 80


def _drill(values, name="notes"):
    series = pl.Series(name, values, dtype=pl.String)
    column = profile_dataframe(series.to_frame())["columns"][0]
    return column, drilldown_column(series, column, today=TODAY)


def test_at_most_20_values_in_count_then_value_order():
    values = [f"bad{i:02d}" for i in range(25) for _ in range(2 if i % 2 else 1)]
    values += ["ok@example.com"] * 200
    column, result = _drill(values, "email")
    invalid = result["items"]["invalid"]
    assert invalid["count"] == column["invalid_count"] == 37
    assert invalid["distinct"] == 25
    assert len(invalid["values"]) == 20
    shown = [v["value"] for v in invalid["values"]]
    assert shown[:12] == [f"bad{i:02d}" for i in range(1, 25, 2)]
    assert shown[12:] == [f"bad{i:02d}" for i in range(0, 16, 2)]


def test_long_values_are_cut_at_200_characters():
    long_value = "x" * 150 + "é" * 100
    column, result = _drill([long_value] * 3 + ["short"] * 2)
    entry = result["items"]["non_ascii"]["values"][0]
    assert entry == {"value": long_value[:200], "count": 3, "truncated": True}
    assert len(entry["value"]) == 200
    assert result["items"]["non_ascii"]["count"] == column["non_ascii_count"] == 3


def test_line_feed_and_carriage_return_are_line_breaks():
    column, result = _drill(["a\nb", "c\r\nd", "plain", None, "  "])
    assert result["items"]["line_break"] == _item(2, 2, ("a\nb", 1), ("c\r\nd", 1))
    assert column["line_break_count"] == 2


def test_empty_and_null_columns_have_no_items():
    _, result = _drill([None, None, "   "])
    assert result["rows"] == 3
    assert result["items"] == {}


def test_non_text_column_has_no_items():
    series = pl.Series("n", [1, 2, 3])
    column = profile_dataframe(series.to_frame())["columns"][0]
    assert drilldown_column(series, column, today=TODAY)["items"] == {}


@pytest.mark.parametrize("line_ending", ["\r\n", "\n"], ids=["crlf", "lf"])
def test_line_break_inside_a_quoted_address(tmp_path, line_ending):
    """A quoted address over two or three lines is one value in one row.

    Written at test time: a stored fixture would have the line endings
    inside its quotes changed by Git. tools/compare_drilldown.py checks the
    browser on the same file.
    """
    from backend.app.services.file_profiler import profile_csv

    path = tmp_path / "addresses.csv"
    path.write_bytes(_fixture_script().address_csv(line_ending))

    profile = profile_csv(str(path))
    assert profile["total_rows"] == 30
    assert profile["delimiter_character"] == ","
    columns = {c["name"]: c for c in profile["columns"]}
    assert columns["address"]["line_break_count"] == 22
    assert columns["city"]["line_break_count"] == 0

    df = pl.read_csv(path, infer_schema=False)
    result = drilldown_column(df["address"], columns["address"], today=TODAY)
    assert result["items"]["line_break"] == _item(
        22, 3,
        ("Flat 4\nRiver View\nMG Road", 8),
        ('Block "C", Sector 5\nNoida', 7),
        ("Door 7\r\nAnna Nagar", 7),
    )


def test_numeric_column_with_no_valid_numbers_left():
    """Profiled as numbers, but the file changed (Excel sent again, CSV
    edited): no finite number is left, so there are no quartiles. Every
    value but a placeholder is numeric_invalid and nothing is an outlier, as
    in the browser.
    tools/compare_drilldown.py --changed checks the browser on the same case.
    """
    profiled = pl.DataFrame({"amount": ["10", "12", "15", "1000", "11"]})
    column = profile_dataframe(profiled)["columns"][0]
    assert column["numeric_invalid_count"] == 0
    assert column["numeric_outlier_count"] == 1

    changed = pl.Series("amount", ["n/a", "inf", " n/a", "  ", None])
    result = drilldown_column(changed, column, today=TODAY)
    assert result["items"]["numeric_invalid"] == _item(1, 1, ("inf", 1))      # n/a is a placeholder
    assert "outlier_low" not in result["items"]
    assert "outlier_high" not in result["items"]
