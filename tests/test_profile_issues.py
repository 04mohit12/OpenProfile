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


def test_module_is_ascii_only():
    issues_text = ISSUES.read_text(encoding="utf-8")
    assert issues_text.isascii()
