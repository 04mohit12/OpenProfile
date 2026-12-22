"""Top issues (frontend/static/profile-issues.js): ranked by issue type first,
then by rows affected. The order lives in one named constant, ISSUE_RANKING,
which the page shows under "How issues are ranked".

Each test runs the module with Node.js on a small made-up profile.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "frontend" / "static"
ISSUES = STATIC / "profile-issues.js"
RULES = STATIC / "lab" / "profile-rules.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def run_js(body, payload=None):
    script = (
        "global.OpenProfileRules = require(process.argv[2]);"
        "const issues = require(process.argv[1]);"
        "const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "const out = (function () {" + body + "})();"
        "process.stdout.write(JSON.stringify(out));"
    )
    done = subprocess.run(
        [NODE, "-e", script, str(ISSUES), str(RULES)],
        input=json.dumps(payload), capture_output=True, text=True, check=True,
    )
    return json.loads(done.stdout)


def col(name, **fields):
    base = {"column_name": name, "inferred_type": "String", "null_count": 0, "blank_count": 0}
    base.update(fields)
    return base


def profile(columns, **extra):
    data = {"total_rows": 1000, "column_profiles": columns}
    data.update(extra)
    return data


def ranked(data):
    return run_js("return issues.topIssues(input);", data)


def test_ranking_constant_names_the_order_the_user_asked_for():
    ranking = run_js("return issues.ISSUE_RANKING;")
    assert [r["type"] for r in ranking] == [
        "invalid", "key_format", "rule_exception", "placeholder",
        "missing_id", "other", "missing_text",
    ]
    for r in ranking:
        assert r["label"] and r["explanation"]
        assert r["severity"] in ("problem", "warning")
    severities = {r["type"]: r["severity"] for r in ranking}
    assert severities["missing_text"] == "warning"
    assert severities["invalid"] == "problem"
    assert severities["missing_id"] == "problem"


def test_empty_remarks_column_is_never_the_top_issue():
    data = profile([
        col("remarks", null_count=1000, is_empty=True),
        col("email", validation_type="Email", invalid_count=3, validity_percentage=99.7),
    ])
    out = ranked(data)
    assert out[0]["type"] == "invalid" and out[0]["column"] == "email"
    assert out[-1]["type"] == "missing_text" and out[-1]["column"] == "remarks"
    assert out[-1]["severity"] == "warning"


def test_type_order_wins_over_rows_affected():
    data = profile([
        col("notes", null_count=900),
        col("customer_id", null_count=5),
        col("status", placeholder_count=50, placeholder_values=[{"value": "NA", "count": 50}]),
        col("amount", inferred_type="Integer", numeric_invalid_count=2),
        col("city", leading_trailing_space_count=700),
    ])
    assert [i["type"] for i in ranked(data)] == [
        "invalid", "placeholder", "missing_id", "other", "missing_text",
    ]


def test_within_a_type_more_rows_come_first():
    data = profile([
        col("email", validation_type="Email", invalid_count=4),
        col("phone", validation_type="Phone Number", invalid_count=40),
        col("price", inferred_type="Integer", numeric_invalid_count=10),
    ])
    assert [i["column"] for i in ranked(data)] == ["phone", "price", "email"]


def test_missing_values_in_id_code_and_contact_columns_are_problems():
    data = profile([
        col("account_id", null_count=3),
        col("branch_code", blank_count=2),
        col("mobile", null_count=7),
        col("comments", null_count=7),
    ])
    out = ranked(data)
    by_column = {i["column"]: i for i in out}
    for name in ("account_id", "branch_code", "mobile"):
        assert by_column[name]["type"] == "missing_id"
        assert by_column[name]["severity"] == "problem"
    assert by_column["comments"]["type"] == "missing_text"
    assert by_column["comments"]["severity"] == "warning"
    assert by_column["branch_code"]["rows"] == 2


def test_key_and_format_problems():
    data = profile(
        [col("visit_date", inferred_type="Date", date_format_ambiguous=True,
             date_format_mix=[{"format": "DD/MM/YYYY", "count": 900}, {"format": "YYYY-MM-DD", "count": 100}])],
        key_analysis={"keys": [], "search_complete": True,
                      "near_key": {"columns": ["a", "b"], "uniqueness_percentage": 99.5,
                                   "repeated_combination_count": 5}},
        duplicate_row_count=12, duplicate_row_percentage=1.2,
    )
    out = ranked(data)
    assert {i["type"] for i in out} == {"key_format"}
    texts = " | ".join(i["what"] for i in out)
    assert "No column" in texts and "duplicate" in texts and "formats" in texts
    rows = [i["rows"] for i in out]
    assert rows == [100, 12, 5, None]   # most rows first, unknown last
    assert "told apart" in out[-1]["what"]


def test_near_key_without_a_percentage_says_no_number():
    # Older saved profiles have the closest columns but no uniqueness percentage.
    profile = {"total_rows": 10, "columns": [],
               "key_analysis": {"keys": [], "near_key": {"columns": ["state", "city"]}}}
    out = run_js("return issues.topIssues(input);", profile)
    assert out[0]["what"].endswith("closest: state + city")
    assert "undefined" not in out[0]["what"]


def test_a_found_key_is_not_an_issue():
    data = profile([col("id")], key_analysis={"keys": [{"columns": ["id"], "identifier_like": True}]})
    assert ranked(data) == []


def test_rule_exceptions_rank_after_key_problems():
    data = profile(
        [col("amount", inferred_type="Integer", numeric_outlier_count=900)],
        relationships={"rules": [], "exceptions": [
            {"determinant": "pincode", "dependent": "city", "tested_values": 200,
             "inconsistent_values": 3, "consistency_percentage": 98.5, "rows": 950},
        ]},
    )
    out = ranked(data)
    assert [i["type"] for i in out] == ["rule_exception", "other"]
    assert out[0]["column"] == "city" and "pincode" in out[0]["what"]


def test_no_issues_gives_an_empty_list_and_old_profiles_do_not_break():
    assert ranked(profile([col("name")])) == []
    assert ranked({}) == []
    assert ranked({"columns": {"x": {"null_count": 1}}, "total_rows": 2})[0]["column"] == "x"


def test_issue_lists_every_issue_with_tab_to_open():
    data = profile([col("email", validation_type="Email", invalid_count=1)])
    issue = ranked(data)[0]
    assert issue["tab"] == "columns"
    assert set(issue) >= {"type", "severity", "column", "what", "rows", "tab"}


CHECKED = profile(
    [col("amount", negative_count=4, negative_unusual=True),
     col("balance", negative_count=9, negative_unusual=False),
     col("policy_no", unusual_format_count=1, unusual_format_usual="AA999999", unusual_format_digits=True),
     col("branch", unusual_format_count=6, unusual_format_usual="AA99", unusual_format_digits=False),
     col("mobile", repeated_digit_count=5, repeated_digit_min=7),
     col("old_profile"), col("end_date"), col("city")],
    key_analysis={"keys": [["policy_no"]]},
    relationships={"rules": [], "exceptions": [
        {"determinant": "pincode", "dependent": "city", "inconsistent_values": 2},
        {"determinant": "branch", "dependent": "zone", "inconsistent_values": 3}]},
    row_checks={"date_order": [{"earlier": "start date", "later": "end_date", "rows": 7, "checked_rows": 900}],
                "one_value_per": [{"code": "pincode", "name": "city", "rows": 8, "checked_rows": 1000}]},
)


def test_checks_are_in_the_top_issues_with_the_rows_to_open():
    out = run_js("return issues.topIssues(input).map((i) => [i.type, i.column, i.rows, i.item || null, i.unit || null]);",
                 CHECKED)
    assert out == [
        ["key_format", "branch", 6, "unusual_format", None],
        ["key_format", "policy_no", 1, "unusual_format", None],
        ["rule_exception", "city", 8, "odd_for:pincode", "row"],
        ["rule_exception", "end_date", 7, "before:start date", "row"],
        ["rule_exception", "zone", 3, None, None],        # pincode -> city is listed once, by its rows
        ["placeholder", "mobile", 5, "repeated_digit", None],
        ["other", "amount", 4, "negative", None],          # balance: negatives are normal there
    ]


def test_checks_are_explained_in_plain_words():
    out = run_js("return issues.topIssues(input).filter((i) => i.item).map((i) => i.what);", CHECKED)
    assert out == [
        "6 values are not written like the rest (usual format AA99, any number of digits)",
        "1 value is not written like the rest (usual format AA999999)",
        "In 8 rows it is not the usual city for the pincode",
        "In 7 rows it is before start date",
        "5 values look like dummy numbers: one digit repeated (such as 9999999) or counted up (1234567890)",
        "4 values are negative; the rest of the column is not",
    ]


def test_column_checks_are_the_same_entries_for_the_inspector():
    out = run_js("return input.column_profiles"
                 ".map((c) => issues.columnChecks(c, input.row_checks).map((k) => [k.label, k.item, k.rows]));", CHECKED)
    assert out == [
        [["Unexpected negative values", "negative", 4]], [],
        [["Unusual format", "unusual_format", 1]], [["Unusual format", "unusual_format", 6]],
        [["Dummy numbers", "repeated_digit", 5]], [],
        [["Before start date", "before:start date", 7]],
        [["Not the usual value for pincode", "odd_for:pincode", 8]],
    ]


def test_ranking_text_explains_the_checks():
    out = run_js("return Object.fromEntries(issues.ISSUE_RANKING.map((r) => [r.type, r.explanation]));")
    assert "written differently from the rest of the column" in out["key_format"]
    assert "a date before the date it should follow" in out["rule_exception"]
    assert "dummy number" in out["placeholder"]
    assert "negative values where the rest of the column has none" in out["other"]


def test_module_is_ascii_only():
    issues_text = ISSUES.read_text(encoding="utf-8")
    assert issues_text.isascii()
