"""A check runs only on a column whose type supports it.

Reported bug: "mrn: 18,198 values are not a number" was the first Top issue,
but mrn holds registration numbers in mixed formats (text). Each check here
has the case it must keep and a similar one it must leave alone; the Node
tests hold the browser to the same rules. All data is made up.
"""
import json
import re
import subprocess

import polars as pl
import pytest

from backend.app.core import profiler
from backend.app.core.drilldown import drilldown_column
from backend.app.core.profiler import profile_dataframe
from tests.test_profile_issues import ISSUES, NODE, RULES
from tests.test_profile_rules import needs_node, run_js
from tests.test_profile_store import NOT_REGISTRATION_NAMES, REGISTRATION_NAMES

ENGINE = (RULES.parents[1] / "browser-profiler.js").read_text(encoding="utf-8")


def profile(name, values):
    df = pl.DataFrame({name: values}, schema={name: pl.String})
    return df, profile_dataframe(df)["columns"][0]


def issues(column):
    """What Top issues says about one column."""
    script = (
        "global.OpenProfileRules = require(process.argv[2]);"
        "const issues = require(process.argv[1]);"
        "const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "process.stdout.write(JSON.stringify(issues.topIssues({column_profiles: [input]}).map((i) => i.what)));"
    )
    done = subprocess.run([NODE, "-e", script, str(ISSUES), str(RULES)], input=json.dumps(column),
                          capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)


def mixed_numbers(numeric, total=200):
    """Registration numbers: `numeric` of them only digits, the rest as TN/12345, 12345-A or KMC 12345."""
    forms = ("TN/{}", "{}-A", "KMC {}")
    return [str(40000 + 7 * i) if i < numeric else forms[i % 3].format(40000 + 7 * i) for i in range(total)]


# ------------------------------------------------------------ numbers

@needs_node
@pytest.mark.parametrize("name", ["mrn", "regno", "reg_no", "mci_no", "nmc_registration_number", "council_ref"])
@pytest.mark.parametrize("numeric", [60, 110, 140])
def test_mixed_registration_numbers_have_no_number_issue(name, numeric):
    """30%, 55% and 70% of the values are only digits: text, whatever the name."""
    df, column = profile(name, mixed_numbers(numeric))
    assert column["inferred_type"] == ("String" if name == "council_ref" else "Identifier")
    assert all(column[f] is None for f in column if f.startswith("numeric_"))
    assert column["negative_count"] is None
    assert "numeric_invalid" not in drilldown_column(df[name], column)["items"]
    assert not [text for text in issues(column) if "not a number" in text or "outlier" in text]


@needs_node
def test_a_numeric_column_with_a_few_text_values_still_reports_them():
    df, column = profile("consult_fee", [str(200 + i % 50) for i in range(194)] + ["free", "waived"] * 3)
    assert (column["inferred_type"], column["numeric_invalid_count"]) == ("String", 6)
    assert (column["numeric_min"], column["numeric_max"]) == (200.0, 249.0)
    assert drilldown_column(df["consult_fee"], column)["items"]["numeric_invalid"]["count"] == 6
    assert "6 values are not a number" in issues(column)


@pytest.mark.parametrize("numbers, text, count", [
    (80, 20, 20),       # exactly the share
    (79, 21, None),     # just under it
    (100, 0, 0),
])
def test_number_statistics_need_a_clear_majority(numbers, text, count):
    assert profiler.CLEAR_MAJORITY_SHARE == 0.8
    _, column = profile("amount", [str(i) for i in range(numbers)] + ["none given"] * text)
    assert column["numeric_invalid_count"] == count


def test_half_numbers_still_skip_the_character_checks():
    """Signs and decimal points are not special characters, and 1.25 / 12.5
    are not the same value typed two ways."""
    _, column = profile("reading", ["1.25", "12.5", "-3.5", "40.75", "7.5", "8.25", "none", "low", "high"])
    assert column["numeric_invalid_count"] is None
    assert column["special_character_count"] is None and column["contains_digit_count"] is None
    assert column["punctuation_variant_count"] == 0


@needs_node
def test_a_profile_saved_before_the_fix_does_not_show_the_issue():
    old = {"column_name": "mrn", "inferred_type": "String", "text_checked_count": 200, "numeric_invalid_count": 30}
    assert issues(old) == []
    assert issues({**old, "column_name": "council_ref", "numeric_invalid_count": 60}) == []
    assert issues({**old, "column_name": "amount"}) == ["30 values are not a number"]
    assert issues({**old, "column_name": "amount", "inferred_type": "Integer"}) == ["30 values are not a number"]


# ------------------------------------------------------------ registration-number names

DIGITS = [str(40000 + 7 * i) for i in range(50)]


@pytest.mark.parametrize("name", REGISTRATION_NAMES)
def test_registration_numbers_are_identifiers(name):
    _, column = profile(name, DIGITS)
    assert column["inferred_type"] == "Identifier"
    assert column["numeric_mean"] is None


@pytest.mark.parametrize("name", [n for n in NOT_REGISTRATION_NAMES if n != "voter_count"] + ["voter_count"])
def test_similar_names_keep_their_type(name):
    assert profile(name, DIGITS)[1]["inferred_type"] == "Integer"


@pytest.mark.parametrize("name, values, inferred", [
    ("licence", ["Yes", "No", "Yes"], "Boolean"),
    ("licence", ["Commercial", "Private", "Commercial"], "String"),        # a kind, not a number
    ("passport_no_expiry", ["2027-01-31", "2028-04-30"], "Date"),
    ("reg_no_date", ["20190131", "20200430"], "Date"),
    ("mrn", ["00123", "00456"], "Identifier"),
    ("mrn", ["TN/123", "KMC 456", "pending"], "Identifier"),
])
def test_the_values_can_overrule_a_registration_name(name, values, inferred):
    assert profile(name, values)[1]["inferred_type"] == inferred


# ------------------------------------------------------------ dates

@needs_node
@pytest.mark.parametrize("name, dates, count", [
    ("remarks", 120, None),       # 60% dates: free text that often holds a date
    ("remarks", 180, 20),         # 90%: a date column with a few other values
    ("visit_date", 120, 80),      # the name says dates: half is enough
    ("visit_date", 90, None),
])
def test_not_a_date_needs_a_date_column(name, dates, count):
    values = [f"2024-{1 + i % 12:02d}-{1 + i % 28:02d}" for i in range(dates)] + ["call again"] * (200 - dates)
    _, column = profile(name, values)
    assert column["unparsed_date_count"] == count
    assert bool([t for t in issues(column) if "not a date" in t]) == (count is not None)


@needs_node
def test_text_that_often_holds_a_date_keeps_its_formats_and_gets_no_character_issue():
    """60% dates: the formats are still listed, and their hyphens are not special characters."""
    _, column = profile("remarks", [f"2024-01-{1 + i % 28:02d}" for i in range(120)] + ["call again"] * 80)
    assert column["date_format_mix"] == [{"format": "YYYY-MM-DD", "count": 120}]
    assert issues(column) == []


@needs_node
def test_a_profile_saved_before_the_fix_does_not_say_not_a_date():
    old = {"column_name": "remarks", "inferred_type": "String", "text_checked_count": 200, "unparsed_date_count": 80,
           "date_format_mix": [{"format": "YYYY-MM-DD", "count": 120}]}
    assert issues(old) == []
    assert issues({**old, "column_name": "visit_date"}) == ["80 values are not a date"]


# ------------------------------------------------------------ special characters

@needs_node
def test_separators_in_an_identifier_are_not_an_issue():
    """TN/12345 is how the number is written; an odd one is found by its format."""
    _, column = profile("mrn", mixed_numbers(110))
    assert column["special_character_count"] > 0          # still shown in the inspector
    assert not [t for t in issues(column) if "special" in t]
    _, column = profile("surname", ["SMITH", "RAO", "O#NEIL"])
    assert issues(column) == ["1 value contains special characters"]


# ------------------------------------------------------------ flags

@needs_node
@pytest.mark.parametrize("name, values, pair, other", [
    ("risk_flag", ["High", "Medium", "Low"] * 30 + ["N"] * 5, None, None),  # another list of values
    ("kyc_flag", ["Y", "N"] * 30 + ["U"] * 5, "Y/N", 5),
    ("children", ["0"] * 60 + ["1"] * 35 + ["2"] * 4 + ["3"], None, None),  # a count, not a flag
    ("consent", ["0"] * 60 + ["1"] * 35 + ["NK"] * 5, "1/0", 5),
    ("active_flag", ["0"] * 60 + ["1"] * 35 + ["2"] * 5, "1/0", 5),         # the name says flag
])
def test_something_else_needs_a_flag_column(name, values, pair, other):
    _, column = profile(name, values)
    assert (column["flag_pair"], column["flag_other_count"]) == (pair, other)
    assert bool([t for t in issues(column) if "something else" in t]) == bool(other)


@needs_node
def test_a_flag_of_ones_and_zeros_has_no_outliers():
    """Rare 1s are outliers by the arithmetic (the middle half is all 0), but 1 is a normal flag value."""
    _, column = profile("is_deceased", ["0"] * 190 + ["1"] * 10)
    assert column["numeric_outlier_count"] == 10
    assert issues(column) == []
    _, column = profile("visits", [str(5 + i % 4) for i in range(195)] + ["900"] * 5)
    assert issues(column) == ["5 outliers by the IQR rule"]


# ------------------------------------------------------------ phone numbers

UUIDS = [f"{i:08x}-1111-4222-8333-{i * 977:012x}" for i in range(50)]


@needs_node
@pytest.mark.parametrize("name, values, inferred, validation", [
    ("mobile_device_id", UUIDS, "Identifier", None),
    ("mobile_id", ["9876543210", "9876543211", "none"] * 5, "Phone Number", "Phone Number"),
    ("phone_verified_date", ["05/02/2024", "17/03/2024"] * 20, "Date", None),
    ("phone_verified_date", ["2024-02-05", "2024-03-17"] * 20, "Date", None),
    ("mobile_no", ["9876543210", "98765"] * 20, "Phone Number", "Phone Number"),
    ("email_id", ["a@example.com", "b.example.com", "c@example.com"] * 5, "Identifier", "Email"),
])
def test_phone_checks_need_a_phone_column(name, values, inferred, validation):
    _, column = profile(name, values)
    assert (column["inferred_type"], column["validation_type"]) == (inferred, validation)
    assert bool([t for t in issues(column) if "invalid" in t]) == (validation is not None)


# ------------------------------------------------------------ same rules in the browser

NAMES = REGISTRATION_NAMES + NOT_REGISTRATION_NAMES + [
    "mobile", "phone_no", "mobile_device_id", "phone_verified_date", "phoneDOB", "contact_number", "", "is_mrn"]


@needs_node
def test_name_rules_match_the_browser():
    got = run_js("return input.map((n) => [rules.isIdNumberName(n), rules.isPhoneName(n), rules.dateMinShare(n)]);", NAMES)
    assert got == [[profiler.is_id_number_name(n), profiler.is_phone_name(n), profiler.date_min_share(n)] for n in NAMES]


@needs_node
def test_shares_match_the_browser():
    names = ["CLEAR_MAJORITY_SHARE", "HALF_SHARE", "FLAG_VALUE_SHARE"]
    assert run_js("return input.map((n) => rules[n]);", names) == [getattr(profiler, n) for n in names]


def test_the_browser_engine_uses_the_shared_rules():
    """No share written as a bare number, and the shared rules in each decision."""
    assert not re.search(r"/ (total|rows|checked|usable) [<>]=? 0\.", ENGINE)
    for rule in ("R.CLEAR_MAJORITY_SHARE", "R.HALF_SHARE", "R.isIdNumberName(name)", "R.isPhoneName(name)", "R.dateMinShare(name)"):
        assert rule in ENGINE
