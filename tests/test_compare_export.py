"""Excel export: the "Changes" sheet written from a comparison."""

import base64
import io
import json
import re
import shutil
import subprocess
from pathlib import Path

import openpyxl
import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

HEADERS = ["Level", "Area", "Column", "Check", "Baseline", "Current", "Change", "Note"]


def column(name, **extra):
    base = {"name": name, "inferred_type": "Text", "total_rows": 1000, "null_count": 0, "blank_count": 0,
            "completeness_percentage": 100.0, "distinct_count": 50, "is_unique": False}
    base.update(extra)
    return base


def profile(columns, rows=1000):
    return {"total_rows": rows, "total_columns": len(columns), "duplicate_row_count": 0,
            "duplicate_row_percentage": 0.0, "columns": columns}


def BASE():
    return profile([column("mdm_id", is_unique=True, distinct_count=1000),
                    column("email", validation_type="email", validity_percentage=99.0,
                           top_values=[{"value": "a@x.example", "count": 2, "percentage": 0.2}]),
                    column("city")])


def CURR():
    return profile([column("mdm_id", is_unique=True, distinct_count=1100),
                    column("email", validation_type="email", validity_percentage=90.0,
                           completeness_percentage=99.0, null_count=11,
                           top_values=[{"value": "b@x.example", "count": 2, "percentage": 0.2}]),
                    column("city"), column("pin_code")], rows=1100)


def run(body, payload):
    script = (
        "const X = require(process.argv[1]), C = require(process.argv[2]), S = require(process.argv[3]);"
        "const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        f"const out = (() => {{ {body} }})();"
        "process.stdout.write(typeof out === 'string' ? out : Buffer.from(out).toString('base64'));"
    )
    return subprocess.run(
        [NODE, "-e", script, str(STATIC / "xlsx-writer.js"), str(STATIC / "profile-compare.js"),
         str(STATIC / "profile-store.js")],
        input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", check=True,
    ).stdout


def changes_ws(base=None, curr=None):
    data = base64.b64decode(run(
        "const saved = S.save(input.b, { mode: 'include_values', label: 'Doctor master - November' });"
        "const result = C.compare(saved, { label: 'doctor_master_dec.csv', profile: input.c });"
        "return X.write([C.changesSheet(result, { generatedAt: '2026-12-11 10:00' })]);",
        {"b": base or BASE(), "c": curr or CURR()},
    ))
    return openpyxl.load_workbook(io.BytesIO(data))


@needs_node
def test_sheet_name_title_summary_and_headers():
    wb = changes_ws()
    ws = wb.active
    assert ws.title == "Changes"
    assert ws["A1"].value == "2. Changes - doctor_master_dec.csv vs Doctor master - November"
    summary = ws["C1"].value
    assert "significant" in summary and "Compares profiles, not individual records." in summary
    assert "Generated: 2026-12-11 10:00" in summary
    assert [c.value for c in ws[2]] == HEADERS
    assert ws.freeze_panes == "A3"


@needs_node
def test_rows_follow_the_panel_order_then_not_compared():
    ws = changes_ws().active
    rows = [r for r in ws.iter_rows(min_row=3, values_only=True)]
    levels = [r[0] for r in rows]
    # Changes first, in area order; the not-compared rows last.
    first_nc = levels.index("Not compared")
    assert all(level == "Not compared" for level in levels[first_nc:])
    assert set(levels[:first_nc]) <= {"Significant", "Notable", "Info"}
    areas = [r[1] for r in rows[:first_nc]]
    order = ["Structure", "Identity and volume", "Completeness", "Validity", "Values", "Relationships"]
    assert [order.index(a) for a in areas] == sorted(order.index(a) for a in areas)
    assert rows[0][:4] == ("Notable", "Structure", "pin_code", "Column added")
    assert next(r for r in rows if r[3] == "Filled share dropped")[2] == "email"
    assert next(r for r in rows if r[3] == "Row count changed")[2] == "(file)"
    validity = next(r for r in rows if r[3] == "Validity dropped")
    assert validity == ("Significant", "Validity", "email", "Validity dropped", "99%", "90%", "-9 pp", "Validation rule: email")


@needs_node
def test_not_compared_rows_give_the_reason_and_no_values():
    wb = changes_ws()
    ws = wb.active
    nc = [r for r in ws.iter_rows(min_row=3, values_only=True) if r[0] == "Not compared"]
    assert ("Not compared", "Values", "email", "Top values", None, None, None,
            "values withheld in the baseline (identity or name-like column)") in nc
    dump = json.dumps([[c for c in r] for r in ws.iter_rows(values_only=True)])
    assert "a@x.example" not in dump and "b@x.example" not in dump


@needs_node
def test_no_changes_still_writes_a_sheet_that_says_so():
    ws = changes_ws(BASE(), BASE()).active
    assert "No significant or notable changes" in ws["C1"].value
    assert [c.value for c in ws[2]] == HEADERS


@needs_node
def test_profile_and_changes_sheets_in_one_workbook():
    data = base64.b64decode(run(
        "const result = C.compare(input.b, input.c);"
        "const main = { name: 'doctor_master_dec', rows: [['x']], widths: [10], freezeRows: 0 };"
        "return X.write([main, C.changesSheet(result, {})]);",
        {"b": BASE(), "c": CURR()},
    ))
    wb = openpyxl.load_workbook(io.BytesIO(data))
    assert wb.sheetnames == ["doctor_master_dec", "Changes"]


# ---------------------------------------------------------------- page

def test_export_adds_the_changes_sheet_only_when_comparing():
    app = (STATIC / "app.js").read_text(encoding="utf-8").replace("\r\n", "\n")
    body = re.search(r"function excelSheets\(saved\) \{\n.*?\n\}\n", app, re.S).group(0)
    # The Changes sheet is compared again against the policy-applied profile, so it keeps no removed value.
    assert "OpenProfileCompare.changesSheet(OpenProfileCompare.compare(state.comparison.baseline, saved)" in body
    assert re.search(r"state\.comparison\s*\?", body) or "if (state.comparison)" in body
    assert "OpenProfileXlsx.write(excelSheets(saved))" in app


@needs_node
def test_relationship_rows_use_the_panel_wording():
    base = profile([column("state_code"), column("state")])
    base["relationships"] = {"rules": [], "exceptions": [], "copies": [],
                             "same_information": [["state_code", "state"]]}
    curr = json.loads(json.dumps(base))
    curr["relationships"]["same_information"] = []
    curr["relationships"]["rules"] = [{"determinant": "state", "dependent": "state_code",
                                       "coverage_percentage": 100.0}]
    ws = changes_ws(base, curr).active
    rows = {r[3]: r for r in ws.iter_rows(min_row=3, values_only=True)}
    assert rows["No longer the same information: state, state_code"][:3] == ("Notable", "Relationships", None)
    assert rows["New rule: state \u2192 state_code"][:3] == ("Info", "Relationships", None)
