"""A check runs only on a column whose type supports it.

Reported bug: "mrn: 18,198 values are not a number" was the first Top issue,
but mrn holds registration numbers in mixed formats (text). Each check here
has the case it must keep and a similar one it must leave alone; the Node
tests hold the browser to the same rules. All data is made up.
"""
import json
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


# ------------------------------------------------------------ same rules in the browser

NAMES = REGISTRATION_NAMES + NOT_REGISTRATION_NAMES + ["", "is_mrn"]


@needs_node
def test_name_rules_match_the_browser():
    assert run_js("return input.map(rules.isIdNumberName);", NAMES) == [profiler.is_id_number_name(n) for n in NAMES]


@needs_node
def test_shares_match_the_browser():
    names = ["CLEAR_MAJORITY_SHARE", "HALF_SHARE", "FLAG_VALUE_SHARE"]
    assert run_js("return input.map((n) => rules[n]);", names) == [getattr(profiler, n) for n in names]


def test_the_browser_engine_uses_the_shared_rules():
    """The shared rules, not a copy, decide."""
    for rule in ("R.CLEAR_MAJORITY_SHARE", "R.HALF_SHARE", "R.isIdNumberName(name)"):
        assert rule in ENGINE
