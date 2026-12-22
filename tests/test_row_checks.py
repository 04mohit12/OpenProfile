"""Checks that compare two columns row by row (backend/app/core/row_checks.py):
dates in the wrong order, and codes with an unusual name. Each has clean twins
that must not be flagged, and a Node cross-check of its decisions.
"""
from datetime import date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from backend.app.core import row_checks
from backend.app.core.drilldown import rows_for
from backend.app.core.profiler import profile_dataframe
from tests.test_profile_rules import needs_node, run_js


def profile(**columns):
    df = pl.DataFrame(columns, schema={name: pl.String for name in columns})
    return df, profile_dataframe(df)


def shown_rows(df, result, column, item, partner):
    by_name = {c["name"]: c for c in result["columns"]}
    found = rows_for(df, by_name[column], {"item": item}, partner=by_name[partner])
    assert found["columns"][:2] == [column, partner]
    return [row["row"] for row in found["rows"]]


# --------------------------------------------------- dates in the wrong order

def days(start, offsets, fmt="%Y-%m-%d"):
    return [(start + timedelta(days=d)).strftime(fmt) for d in offsets]


ORDERS = days(date(2024, 1, 1), range(200))


def deliveries(wrong=(), by=-10, fmt="%Y-%m-%d"):
    return days(date(2024, 1, 1), [i + (by if i in wrong else i % 6) for i in range(200)], fmt)


def test_a_date_before_the_date_it_follows():
    df, result = profile(delivery_date=deliveries(wrong=(20, 60, 150)), order_date=ORDERS)
    assert result["row_checks"]["date_order"] == [
        {"earlier": "order_date", "later": "delivery_date", "rows": 3, "checked_rows": 200}]
    assert shown_rows(df, result, "delivery_date", "before:order_date", "order_date") == [21, 61, 151]


def test_each_column_keeps_its_own_date_format():
    df, result = profile(order_date=ORDERS, delivery_date=deliveries(wrong=(20,), fmt="%d/%m/%Y"))
    assert [c["rows"] for c in result["row_checks"]["date_order"]] == [1]
    assert shown_rows(df, result, "delivery_date", "before:order_date", "order_date") == [21]


def test_two_columns_with_times_are_compared_with_the_time():
    start = [datetime(2024, 1, 1, 9) + timedelta(hours=7 * i) for i in range(200)]
    end = [s + timedelta(minutes=-5 if i == 33 else 40) for i, s in enumerate(start)]
    stamp = "%Y-%m-%d %H:%M:%S"
    df, result = profile(call_start=[s.strftime(stamp) for s in start], call_end=[e.strftime(stamp) for e in end])
    assert [c["rows"] for c in result["row_checks"]["date_order"]] == [1]
    assert shown_rows(df, result, "call_end", "before:call_start", "call_start") == [34]


def test_a_date_and_a_date_with_time_are_compared_by_day():
    logged = [d + " 08:30:00" for d in deliveries()]
    _, result = profile(logged_at=logged, order_date=ORDERS)
    assert result["row_checks"]["date_order"] == []


def test_a_rare_impossible_order_between_dates_far_apart():
    births = days(date(1970, 1, 1), [i * 40 for i in range(300)])
    joined = days(date(2015, 1, 1), [i * 9 for i in range(300)])
    joined[200] = "1971-05-05"
    _, result = profile(birth_date=births, joining_date=joined)
    assert result["row_checks"]["date_order"] == [
        {"earlier": "birth_date", "later": "joining_date", "rows": 1, "checked_rows": 300}]


@pytest.mark.parametrize("columns", [
    {"order_date": ORDERS, "delivery_date": deliveries()},                              # always in order
    {"planned_date": ORDERS, "actual_date": deliveries(wrong=(5, 6, 90))},              # early is fine
    {"due_date": ORDERS, "paid_date": deliveries(wrong=(5, 6, 90))},
    {"paid_date": deliveries(wrong=(5, 6, 90)), "expected_date": ORDERS},
    {"order_date": ORDERS, "delivery_date": ["1900-01-01"] * 4 + deliveries()[4:]},     # dummy dates
    {"order_date": ORDERS, "review_date": days(date(2024, 1, 1), [(i * 77) % 200 for i in range(200)])},
])
def test_dates_that_are_fine(columns):
    assert profile(**columns)[1]["row_checks"]["date_order"] == []


# ------------------------------------------------- a code with an unusual name

BRANCHES = {f"B{i:02d}": name for i, name in enumerate(
    ["Pune", "Agra", "Delhi", "Surat", "Kochi", "Mysuru", "Indore", "Nagpur", "Bhopal", "Jaipur"])}


def branch_file(wrong=(), rows=300):
    codes = [f"B{i % 10:02d}" for i in range(rows)]
    names = [BRANCHES[f"B{(i + (3 if i in wrong else 0)) % 10:02d}"] for i in range(rows)]
    return codes, names


def test_dates_that_only_overlap_are_fine():
    # one follows the other by -2 to 45 days: 2 days before is as common as 2 days after
    first = [i * 3 for i in range(480)]
    _, result = profile(sample_date=days(date(2020, 1, 1), first),
                        service_date=days(date(2020, 1, 1), [d + i % 48 - 2 for i, d in enumerate(first)]))
    assert result["row_checks"]["date_order"] == []


def test_two_rows_among_as_many_shortly_after_are_fine():
    gaps = [-2, -1, 1, 2, 2] + [30] * 95
    _, result = profile(expiry_date=days(date(2020, 1, 1), [i * 11 + g for i, g in enumerate(gaps)]),
                        return_date=days(date(2020, 1, 1), [i * 11 for i in range(100)]))
    assert result["row_checks"]["date_order"] == []


def test_a_wrong_order_that_the_usual_gap_never_comes_near():
    # a policy lasts a year; five end a day before they start
    first = [i * 3 for i in range(480)]
    df, result = profile(start_date=days(date(2020, 1, 1), first),
                         end_date=days(date(2020, 1, 1), [d + (-1 if i % 96 == 7 else 365) for i, d in enumerate(first)]))
    assert result["row_checks"]["date_order"] == [
        {"earlier": "start_date", "later": "end_date", "rows": 5, "checked_rows": 480}]
    assert shown_rows(df, result, "end_date", "before:start_date", "start_date")[:2] == [8, 104]


def test_a_code_with_an_unusual_name():
    codes, names = branch_file(wrong=(7, 100, 215, 216))
    df, result = profile(branch_code=codes, branch_name=names)
    assert result["row_checks"]["one_value_per"] == [
        {"code": "branch_code", "name": "branch_name", "rows": 4, "checked_rows": 300}]
    assert shown_rows(df, result, "branch_name", "odd_for:branch_code", "branch_code") == [8, 101, 216, 217]


def test_repeated_rows_all_count():
    # 300 rows, 14 distinct ones: Show rows lists every row, so the count does too
    codes, names = branch_file(wrong=(7, 17, 27, 100))
    df, result = profile(branch_name=names, branch_code=codes)
    assert result["distinct_row_count"] == 12
    assert [c["rows"] for c in result["row_checks"]["one_value_per"]] == [4]
    assert shown_rows(df, result, "branch_name", "odd_for:branch_code", "branch_code") == [8, 18, 28, 101]


def test_the_wrong_name_is_reported_once():
    # state follows from the name too, but the wrong name is not a second problem
    codes, names = branch_file(wrong=(7, 100))
    states = [f"State {int(c[1:]) // 2}" for c in codes]
    _, result = profile(state=states, branch_name=names, branch_code=codes)
    assert [(c["code"], c["name"]) for c in result["row_checks"]["one_value_per"]] == [("branch_code", "branch_name")]


def test_the_code_of_the_same_thing_is_named_first():
    # the town also gives the region, but region_cd is the code of region_nm
    codes = [f"R{i % 6}" for i in range(300)]
    towns = [f"Town {i % 12}" for i in range(300)]
    regions = [f"Region {(i + (1 if i in (7, 100) else 0)) % 6}" for i in range(300)]
    _, result = profile(town=towns, region_nm=regions, region_cd=codes)
    assert result["row_checks"]["one_value_per"] == [
        {"code": "region_cd", "name": "region_nm", "rows": 2, "checked_rows": 300}]


def test_spaces_and_missing_names_are_not_unusual():
    codes, names = branch_file()
    names[3], names[14], names[25], names[36] = " Surat", "", "N/A", "UNKNOWN"
    assert profile(branch_code=codes, branch_name=names)[1]["row_checks"]["one_value_per"] == []


@pytest.mark.parametrize("columns", [
    {"branch_code": branch_file()[0], "branch_name": branch_file()[1]},                  # always the same
    {"branch_code": branch_file()[0], "size": ["S", "M", "L"] * 100},                    # not connected
    {"branch_code": branch_file()[0], "currency": ["INR"] * 296 + ["USD"] * 4},          # nearly all the same
    {"product_code": branch_file()[0],                                                   # a price can change
     "unit_price": [f"{10 + i % 10 + (0.5 if i > 290 else 0.25)}" for i in range(300)]},
    {"customer_id": [f"C{i % 10:04d}" for i in range(300)], "city": branch_file(wrong=(7, 100))[1]},   # moved
])
def test_codes_that_are_fine(columns):
    assert profile(**columns)[1]["row_checks"]["one_value_per"] == []


def test_a_small_file_has_no_row_checks():
    _, result = profile(a=["1"], b=["2"])
    assert result["row_checks"] == {"date_order": [], "one_value_per": []}


# --------------------------------------------------- the browser's same rules

CONSTANTS = ["ORDER_MAX_COLUMNS", "ORDER_MIN_ROWS", "ORDER_MAX_PERCENTAGE", "ORDER_CHANCE_FACTOR", "ORDER_RARE_PER_1000",
             "ORDER_PLAN_WORDS", "ORDER_OUTCOME_WORDS", "ODD_MIN_ROWS", "ODD_MAX_CODES", "ODD_MIN_CODE_ROWS",
             "ODD_USUAL_PERCENTAGE", "ODD_MAX_PERCENTAGE", "ODD_EVIDENCE_FACTOR", "ODD_SAMPLE_SLACK",
             "ROW_CHECK_LIMIT", "ORDER_OVERLAP_PERCENTAGE", "ORDER_OVERLAP_FACTOR", "PAIR_KIND_WORDS",
             "PAIR_NAME_WORDS", "ORDER_OVERLAP_MIN_ROWS", "ORDER_OVERLAP_FEW_PERCENTAGE"]


@needs_node
def test_constants_match_the_browser():
    got = run_js("return input.map((name) => rules[name]);", CONSTANTS)
    want = [getattr(row_checks, name) for name in CONSTANTS]
    assert got == [list(v) if isinstance(v, tuple) else v for v in want]


@needs_node
def test_date_decisions_match_the_browser():
    pairs = [(a, b) for a in ("order_date", "planned_date", "DueDate", "paid_date", "expected_delivery")
             for b in ("delivery_date", "actual_date", "due_date", "paid_on", "review_date")]
    assert run_js("return input.map(([a, b]) => rules.mayComeEarly(a, b));", pairs) == [
        row_checks.may_come_early(a, b) for a, b in pairs]
    earlier, later = {5: 3, 9: 4, 40: 1}, {4: 2, 9: 5, 60: 7}
    assert row_checks.chance_reversed(earlier, later) == 3 * 2 + 4 * 2 + 1 * 7
    assert run_js("return Number(rules.chanceReversed(new Map(input[0]), new Map(input[1])));",
                  [list(earlier.items()), list(later.items())]) == 21
    grid = [(rows, reverse, chance, na, nb) for rows in (10, 200, 3_000_000_000) for reverse in (0, 1, 3, 20, 21)
            for na in (200, 3_000_000_000) for nb in (200,) for chance in (0, na * nb // 50, na * nb // 2)]
    got = run_js("return input.map(([a, b, c, d, e]) => rules.dateOrderUnusual(a, b, BigInt(c), d, e));", grid)
    assert got == [row_checks.date_order_unusual(*case) for case in grid]
    assert True in got and False in got
    near = [(below, above) for below in (0, 1, 2, 3, 5, 20, 80, 81) for above in (0, 1, 5, 7, 20, 100, 400, 401)]
    got = run_js("return input.map(([a, b]) => rules.datesOverlap(a, b));", near)
    assert got == [row_checks.dates_overlap(*case) for case in near]
    assert True in got and False in got


@needs_node
def test_code_decisions_match_the_browser():
    a = [1, 1, 1, 1, 1, 1, 2, 2, 2, None, 3, 3, 3, 3, 3]
    b = [5, 5, 5, 5, 5, 6, 7, 7, 8, 9, 4, None, 4, 4, 4]
    want = {"rows": 13, "other": 2, "odd": 1, "top": 5}
    assert row_checks.pair_counts(pl.Series(a), pl.Series(b)) == want
    assert run_js("return rules.pairCounts(input[0], input[1]);", [a, b]) == want
    weights = [2] * 15   # every row stands for two rows of the file
    want = {"rows": 26, "other": 4, "odd": 2, "top": 10}
    assert row_checks.pair_counts(pl.Series(a), pl.Series(b), np.array(weights)) == want
    assert run_js("return rules.pairCounts(input[0], input[1], input[2]);", [a, b, weights]) == want
    grid = [{"rows": rows, "other": other, "odd": odd, "top": top} for rows in (20, 30, 1000) for other in (0, 1, 50, 51)
            for odd in (0, 1) for top in (10, 500, 990, 991)]
    got = run_js("return input.map((c) => [rules.oddUnusual(c), rules.oddPossible(c)]);", grid)
    assert got == [[row_checks.odd_unusual(c), row_checks.odd_possible(c)] for c in grid]
    assert [True, True] in got and [False, True] in got
    names = [("region_cd", "region_nm"), ("RegionCode", "region name"), ("town_code", "region_code"), ("code", "name")]
    got = run_js("return input.map(([a, b]) => rules.sameThing(a, b));", names)
    assert got == [row_checks.same_thing(*pair) for pair in names] == [True, True, False, False]
    names += [(b, a) for a, b in names]
    got = run_js("return input.map(([a, b]) => rules.checksItsCode(a, b));", names)
    assert got == [row_checks.checks_its_code(*pair) for pair in names]
    assert got == [False] * 4 + [True, True, False, False]
