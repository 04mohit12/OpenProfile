"""Checks for values that break what the rest of their column says
(backend/app/core/checks.py): unusual negative numbers, values written in
another format, and dummy numbers. Each check has a clean twin that looks
similar and must not be flagged, and a Node cross-check of its rules.
"""
import polars as pl
import pytest

from backend.app.core import checks
from backend.app.core.drilldown import drilldown_column, rows_for
from backend.app.core.profiler import profile_dataframe
from tests.test_profile_rules import needs_node, run_js


def profile(name, values):
    df = pl.DataFrame({name: values}, schema={name: pl.String})
    return df, profile_dataframe(df)["columns"][0]


def item_count(df, column, item):
    entry = drilldown_column(df[column["name"]], column)["items"].get(item)
    return entry["count"] if entry else 0


QUANTITIES = [str(5 + i % 40) for i in range(200)]


# ------------------------------------------------------------ negative numbers

@pytest.mark.parametrize("name, values, count, unusual", [
    ("quantity", QUANTITIES + ["-12", "-7", "-30"], 3, True),
    ("premium", QUANTITIES + ["-1"] * 4, 4, True),              # -1 used for "not known"
    ("quantity", QUANTITIES, 0, False),
    ("closing_balance", QUANTITIES + ["-12", "-7", "-30"], 3, False),   # a balance can be negative
    ("reading", [str(i / 10) for i in range(-6, 200)], 6, False),   # the numbers run through zero
    ("quantity", QUANTITIES + ["-1", "-2"], 2, True),           # nothing near zero but the negatives
    ("reading", [str(i - 60) for i in range(200)], 60, False),  # negatives are common
    ("reading", [str(-i - 1) for i in range(200)], 200, False),
    ("renewals", ["0"] * 150 + ["1", "2", "3"] * 20 + ["-1", "-2"], 2, True),    # mostly zero
    ("renewals", ["0"] * 150 + ["1", "2"] * 4 + ["-1", "-2"], 2, False),         # as many just above zero
    ("renewals", ["0"] * 150 + ["-1", "-2"], 2, False),                          # nothing above zero
    ("STAND_CHG", QUANTITIES + ["-12", "-7", "-30"], 3, True),                   # a charge, not a change
])
def test_unusual_negative_numbers(name, values, count, unusual):
    df, column = profile(name, values)
    assert (column["negative_count"], column["negative_unusual"]) == (count, unusual)
    assert item_count(df, column, "negative") == count


def test_negative_count_is_empty_for_text():
    _, column = profile("city", ["Pune", "Delhi", "Agra"] * 10)
    assert column["negative_count"] is None and column["negative_unusual"] is None


# ------------------------------------------------------------ another format

CODES = [f"AB{i:04d}" for i in range(200)]


@pytest.mark.parametrize("name, values, count, digits", [
    ("policy_ref", CODES + ["AB-0001", "0002AB"], 2, True),
    ("policy_ref", CODES + ["AB012"], 1, True),                       # a digit lost: codes start with zeros
    ("policy_ref", CODES + ["NA", "UNKNOWN", "00000"], 0, None),      # placeholders are counted elsewhere
    ("pincode", [str(411001 + i) for i in range(200)] + ["41100"], 1, True),
    ("pin_code", [str(560000 + i) for i in range(100)] + ["41100", "MMM33444"], 2, True),   # not typed Postal Code
    ("invoice_no", [f"INV-{i}" for i in range(100, 1010)], 0, None),  # a counter that grew by a digit
    ("invoice_no", [f"INV-{i}" for i in range(100, 1010)] + ["INV 77", "77"], 2, False),
    ("policy_ref", CODES, 0, None),
    ("policy_ref", CODES[:150] + [f"{i}-XY" for i in range(50)], None, None),   # two formats in use
    ("amount", [str(i) + ".50" for i in range(200)] + ["7"], None, None),
    ("city", ["Pune", "Delhi", "Agra"] * 40, None, None),
])
def test_values_in_another_format(name, values, count, digits):
    df, column = profile(name, values)
    assert (column["unusual_format_count"], column["unusual_format_digits"]) == (count, digits)
    assert item_count(df, column, "unusual_format") == (count or 0)


def test_the_usual_format_is_reported():
    _, column = profile("policy_ref", CODES + ["AB-0001"])
    assert column["unusual_format_usual"] == "AA9999"


# ------------------------------------------------------------ dummy numbers

PHONES = [str(9800000000 + 7919 * i) for i in range(200)]


@pytest.mark.parametrize("name, values, count, digits", [
    ("mobile", PHONES + ["9999999999", "0000000000"], 2, 8),
    ("mobile", PHONES + ["99999 99999", "+91-9999999999", "(999) 999-9999"], 3, 8),
    ("member_id", [str(10000 + i * 7) for i in range(200)] + ["99999"] * 4, 4, 5),
    ("customer_id", [str(i) for i in range(11000, 11400)], 0, 8),           # 11111 is just the next number
    ("branch_code", [str(10000 + i % 9) for i in range(190)] + ["22222"] * 20, 0, 8),   # a real, busy code
    ("branch_code", [str(10000 + i) for i in range(190)] + ["00000"], 1, 8),
    ("mobile", PHONES, 0, 8),
    ("mobile", PHONES + ["1234567890", "+91 12345 67890", "9812345678"], 2, 8),   # counted up
    ("amount", [str(100 + i) for i in range(200)] + ["99999999"], 0, None),  # a number, not a code
])
def test_dummy_numbers(name, values, count, digits):
    df, column = profile(name, values)
    assert (column["repeated_digit_count"], column["repeated_digit_min"]) == (count, digits)
    assert item_count(df, column, "repeated_digit") == count


# ------------------------------------------------------------ rows behind them

def test_show_rows_lists_the_flagged_rows():
    df, column = profile("policy_ref", CODES + ["AB-0001", " 0002AB "])
    found = rows_for(df, column, {"item": "unusual_format"})
    assert [r["row"] for r in found["rows"]] == [201, 202]


def test_an_already_typed_column_has_no_checks():
    column = profile_dataframe(pl.DataFrame({"quantity": [1, 2, -3]}))["columns"][0]
    assert column["negative_count"] is None and column["repeated_digit_count"] == 0


# ------------------------------------------------------------ the same rules in the browser

@needs_node
def test_constants_match_the_browser():
    names = sorted(k for k in vars(checks) if k.startswith(("NEGATIVE_", "FORMAT_", "DUMMY_")))
    assert len(names) >= 10
    theirs = run_js("return Object.fromEntries(input.map((k) => [k, rules[k]]));", names)
    ours = {k: list(v) if isinstance(v, (tuple, frozenset)) else v for k, v in vars(checks).items() if k in names}
    assert theirs == ours


@needs_node
def test_name_rules_match_the_browser():
    from tests.test_profile_rules import COLUMN_NAMES
    names = COLUMN_NAMES + ["closing_balance", "Net Amount", "pnl", "temp_c", "quantity", "discount", "PriceChange"]
    theirs = run_js("return input.map((n) => rules.negativesAreUsual(n));", names)
    assert theirs == [checks.negatives_are_usual(n) for n in names]
    assert checks.negatives_are_usual("closing_balance") and not checks.negatives_are_usual("quantity")


@needs_node
def test_decisions_match_the_browser():
    import itertools
    negatives = [list(c) for c in itertools.product(
        ["quantity", "balance"], [20, 200], [0, 1, 3, 20, 21], [0, 1, 2], [0, 4, 5], [0, 3], [-5.0, 0.0, 12.5])]
    theirs = run_js("return input.map((a) => rules.negativeUnusual(...a));", negatives)
    assert theirs == [checks.negative_unusual(*a) for a in negatives]
    formats = [list(c) for c in itertools.product(
        ["AA9999", "99999999", "999"], [False, True], [0, 90, 100], [0, 9], [0, 4, 6], [0, 2, 4])]
    theirs = run_js("return input.map((a) => rules.unusualFormat(...a));", formats)
    assert theirs == [checks.unusual_format(*a) for a in formats]
    dummies = [list(c) for c in itertools.product([0, 1], [0, 3, 8, 40], [0, 1, 2], [10, 100], [100, 200])]
    theirs = run_js("return input.map((a) => rules.repeatedDigits(...a));", dummies)
    assert theirs == [checks.repeated_digits(*a) for a in dummies]


@needs_node
def test_dummy_number_patterns_match_the_browser():
    texts = ["9999999999", "0000", "00000", "11111", "1111111", "11111111", "+91 9999999999", "+919999999999",
             "999-999-9999", "(000) 000-0000", "12222222222", "A99999", "9999999998", "", " ", "0-0-0-0-0",
             "1234567", "12345678", "123456789", "1234567890", "12345678901", "+44 1234 567890", "0123456789"]
    theirs = run_js("return input.map((t) => [new RegExp(rules.DUMMY_LONG_PATTERN).test(t),"
                    " new RegExp(rules.DUMMY_SHORT_PATTERN).test(t)]);", texts)
    s = pl.Series(texts, dtype=pl.String)
    ours = [list(p) for p in zip(s.str.contains(checks.DUMMY_LONG_PATTERN), s.str.contains(checks.DUMMY_SHORT_PATTERN))]
    assert theirs == ours
