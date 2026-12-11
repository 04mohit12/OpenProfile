"""Field inspector: "Since baseline" lines for the selected column."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
COMPARE = STATIC / "profile-compare.js"
STORE = STATIC / "profile-store.js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def _text(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _js_function(name):
    match = re.search(r"function " + name + r"\([^)]*\) \{\n.*?\n\}\n", _text(STATIC / "app.js"), re.S)
    assert match, name
    return match.group(0)


def lines(baseline, current, name, save_mode=None):
    script = (
        "const C = require(process.argv[1]); const S = require(process.argv[2]);"
        "const p = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "const base = p.mode ? S.save(p.b, { mode: p.mode }) : p.b;"
        "process.stdout.write(JSON.stringify(C.columnLines(C.compare(base, p.c), p.name)));"
    )
    result = subprocess.run(
        [NODE, "-e", script, str(COMPARE), str(STORE)],
        input=json.dumps({"b": baseline, "c": current, "name": name, "mode": save_mode}),
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(result.stdout)


def column(name, **extra):
    base = {"name": name, "inferred_type": "Text", "total_rows": 1000, "null_count": 0, "blank_count": 0,
            "completeness_percentage": 100.0, "distinct_count": 50, "is_unique": False}
    base.update(extra)
    return base


def profile(columns, rows=1000):
    return {"total_rows": rows, "total_columns": len(columns), "duplicate_row_count": 0,
            "duplicate_row_percentage": 0.0, "columns": columns}


@needs_node
def test_lines_for_a_changed_column_most_severe_first():
    base = profile([column("email", validity_percentage=99.0, validation_type="email")])
    curr = profile([column("email", completeness_percentage=99.0, null_count=10,
                           validity_percentage=90.0, validation_type="email")])
    assert lines(base, curr, "email") == [
        {"level": "significant", "text": "Validity dropped: 99% \u2192 90% (-9 pp)"},
        {"level": "notable", "text": "Filled share dropped: 100% \u2192 99% (-1 pp)"},
    ]


@needs_node
def test_unchanged_column_has_no_lines():
    base = profile([column("city")])
    assert lines(base, base, "city") == []


@needs_node
def test_added_column_says_so():
    base = profile([column("city")])
    curr = profile([column("city"), column("pin_code")])
    assert lines(base, curr, "pin_code") == [{"level": "notable", "text": "Column added"}]


@needs_node
def test_relationship_changes_reach_both_columns():
    base = profile([column("state_code"), column("state")])
    base["relationships"] = {"rules": [], "exceptions": [], "copies": [],
                             "same_information": [["state_code", "state"]]}
    curr = json.loads(json.dumps(base))
    curr["relationships"]["same_information"] = []
    for name in ["state_code", "state"]:
        assert lines(base, curr, name) == [{"level": "notable", "text": "No longer the same information: state, state_code"}]


@needs_node
def test_not_compared_checks_are_listed_last():
    base = profile([column("email", top_values=[{"value": "a@x.example", "count": 1, "percentage": 0.1}],
                           completeness_percentage=99.0, null_count=10)])
    curr = profile([column("email", top_values=[{"value": "b@x.example", "count": 1, "percentage": 0.1}],
                           completeness_percentage=90.0, null_count=100)])
    result = lines(base, curr, "email", save_mode="include_values")
    assert result[0]["level"] == "significant"
    assert result[-1] == {"level": "not_compared",
                          "text": "Top values: values withheld in the baseline (identity or name-like column)"}
    assert "a@x.example" not in json.dumps(result)


@needs_node
def test_no_comparison_gives_no_lines():
    script = ("const C = require(process.argv[1]);"
              "process.stdout.write(JSON.stringify(C.columnLines(null, 'x')));")
    out = subprocess.run([NODE, "-e", script, str(COMPARE)], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == []


# ---------------------------------------------------------------- page

def test_since_baseline_section_on_the_page():
    html = _text(STATIC / "index.html")
    section = re.search(r'<section id="sinceBaselineSection"[^>]*>.*?</section>', html, re.S)
    assert section, "sinceBaselineSection"
    assert "hidden" in section.group(0).split(">")[0]
    assert "Since baseline" in section.group(0) and 'id="sinceBaselineList"' in section.group(0)
    # Shown near the top: before the completeness bar.
    assert html.index('id="sinceBaselineSection"') < html.index('id="detailCompletenessSection"')


def test_inspector_renders_the_lines():
    assert "renderSinceBaseline(column)" in _js_function("showColumnDetails")
    body = _js_function("renderSinceBaseline")
    assert "OpenProfileCompare.columnLines(" in body
    assert "sinceBaselineSection" in body
    assert 'sinceBaselineSection").classList.add("hidden")' in _js_function("clearColumnDetails")


def test_inspector_refreshes_when_the_comparison_changes():
    assert "refreshSelectedColumn()" in _js_function("compareWithSaved")
    app = _text(STATIC / "app.js")
    clear_handler = app[app.index('$("clearComparisonButton").addEventListener'):]
    assert "refreshSelectedColumn()" in clear_handler[:400]
    body = _js_function("refreshSelectedColumn")
    assert "state.selectedColumnName" in body and "showColumnDetails(" in body


@needs_node
def test_withheld_reason_only_for_fields_the_policy_removed():
    # Bug: a count field missing on both sides of a withheld column was
    # reported as "values withheld". Only removed value fields get that reason.
    base = profile([column("email", top_values=[{"value": "a@x.example", "count": 1, "percentage": 0.1}])])
    script = (
        "const C = require(process.argv[1]); const S = require(process.argv[2]);"
        "const p = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "const r = C.compare(S.save(p.b, { mode: 'include_values' }), p.b);"
        "process.stdout.write(JSON.stringify(r.not_compared.map((x) => x.check)));"
    )
    out = subprocess.run([NODE, "-e", script, str(COMPARE), str(STORE)], input=json.dumps({"b": base}),
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout
    assert json.loads(out) == ["Top values"]
