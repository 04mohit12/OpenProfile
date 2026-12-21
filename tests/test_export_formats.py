"""Export formats: the CSV summary (frontend/static/profile-csv.js), the
formula-injection guard in CSV and Excel (xlsx-writer.js), and the shared
file names and values policy (profile-store.js).

Each test runs the browser modules with Node.js on small made-up profiles.
"""
import json
import re
import shutil
import subprocess
import io
import zipfile
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "frontend" / "static"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

CSV_HEADERS = [
    "Column", "Type", "Filled %", "Nulls", "Blanks", "Distinct", "Min length", "Avg length", "Max length",
    "Main pattern", "Main pattern %", "Validity %", "Issues", "Top issue",
]


def run_js(body, payload=None):
    """Runs body with S (store), C (csv), X (xlsx) and input in one Node process."""
    script = (
        "const dir = process.argv[1];"
        "global.OpenProfileRules = require(dir + '/lab/profile-rules.js');"
        "const S = require(dir + '/profile-store.js');"
        "const C = require(dir + '/profile-csv.js');"
        "const X = require(dir + '/xlsx-writer.js');"
        "const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "const out = (function () {" + body + "})();"
        "process.stdout.write(JSON.stringify(out === undefined ? null : out));"
    )
    done = subprocess.run(
        [NODE, "-e", script, str(STATIC)],
        input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(done.stdout)


def column(name, **extra):
    base = {
        "name": name, "inferred_type": "Text", "data_type": "String", "total_rows": 100,
        "null_count": 0, "blank_count": 0, "filled_count": 100, "completeness_percentage": 100.0,
        "distinct_count": 50, "min_length": 3, "avg_length": 5.5, "max_length": 9,
        "top_patterns": [{"pattern": "Aaaa", "count": 80, "percentage": 80.0}],
        "top_values": [{"value": "ALPHA-VALUE", "count": 3, "percentage": 3.0}],
        "validation_type": None, "validity_percentage": None,
    }
    base.update(extra)
    return base


def profile(columns):
    return {"total_rows": 100, "total_columns": len(columns), "columns": columns,
            "duplicate_row_count": 0, "duplicate_row_percentage": 0.0}


def csv_text(data):
    return run_js("return C.text(input);", data)


def parse_csv(text):
    """A strict RFC 4180 reader: CRLF records, quoted fields with "" escapes."""
    assert text.startswith("\ufeff")
    body = text[1:]
    rows, row, field, i, quoted = [], [], "", 0, False
    while i < len(body):
        ch = body[i]
        if quoted:
            if ch == '"' and body[i + 1:i + 2] == '"':
                field += '"'
                i += 2
                continue
            if ch == '"':
                quoted = False
            else:
                field += ch
        elif ch == '"' and field == "":
            quoted = True
        elif ch == ",":
            row.append(field)
            field = ""
        elif ch == "\r":
            assert body[i + 1] == "\n", "a record ends with CRLF"
            row.append(field)
            rows.append(row)
            row, field = [], ""
            i += 1
        else:
            assert ch not in '"\n', f"bare {ch!r} outside quotes at {i}"
            field += ch
        i += 1
    assert not quoted and row == [] and field == "", "the file ends with CRLF"
    return rows


# ------------------------------------------------------------------ CSV summary

def test_csv_has_one_row_per_column_with_the_key_metrics():
    data = profile([
        column("doctor_code", inferred_type="Code", distinct_count=98, null_count=2, blank_count=1,
               completeness_percentage=97.0, min_length=6, avg_length=6.25, max_length=7,
               top_patterns=[{"pattern": "AA9999", "count": 90, "percentage": 92.78}]),
        column("email", inferred_type="Email", validation_type="Email", validity_percentage=88.5,
               invalid_count=11, valid_count=85, top_patterns=[]),
    ])
    rows = parse_csv(csv_text(data))
    assert rows[0] == CSV_HEADERS
    assert len(rows) == 3
    assert rows[1][:12] == ["doctor_code", "Code", "97", "2", "1", "98", "6", "6.25", "7", "AA9999", "92.78", ""]
    assert rows[2][:12] == ["email", "Email", "100", "0", "0", "50", "3", "5.5", "9", "", "", "88.5"]


def test_csv_issue_count_and_top_issue_follow_the_ranking():
    data = profile([
        # Missing values (rank 5) and invalid emails (rank 1): invalid is the top issue.
        column("email", inferred_type="Email", validation_type="Email", validity_percentage=80,
               invalid_count=12, null_count=30, completeness_percentage=70),
        # An empty remarks column: one warning.
        column("remarks", null_count=100, is_empty=True, completeness_percentage=0),
        column("clean_col"),
    ])
    rows = parse_csv(csv_text(data))
    by_name = {r[0]: r for r in rows[1:]}
    assert by_name["email"][12:] == ["2", "Problem: 12 invalid email addresses"]
    assert by_name["remarks"][12:] == ["1", "Warning: Empty: no value in any row"]
    assert by_name["clean_col"][12:] == ["0", ""]


def test_csv_is_utf8_with_bom_crlf_and_rfc4180_quoting():
    names = ['city, state', 'say "hi"', "line\nbreak", "\u0921\u0949\u0915\u094d\u091f\u0930 \u0915\u093e \u0928\u093e\u092e",
             "\u0bae\u0bb0\u0bc1\u0ba4\u0bcd\u0ba4\u0bc1\u0bb5\u0bb0\u0bcd"]
    text = csv_text(profile([column(n) for n in names]))
    assert text.startswith("\ufeffColumn,Type,")
    assert text.endswith("\r\n")
    assert "\n" not in text.replace("\r\n", "").replace("line\nbreak", "")
    assert '"city, state"' in text and '"say ""hi"""' in text and '"line\nbreak"' in text
    assert [r[0] for r in parse_csv(text)[1:]] == names


def test_csv_guards_cells_that_start_like_a_formula():
    names = ["=HYPERLINK(\"http://x\",\"y\")", "+91 phone", "-amount", "@SUM(A1)", "\tlead_tab", "\rlead_cr",
             "plain", "mid=dle"]
    rows = parse_csv(csv_text(profile([column(n, top_patterns=[{"pattern": "-99", "count": 90, "percentage": 90}])
                                       for n in names])))
    got = [r[0] for r in rows[1:]]
    assert got == ["'" + n for n in names[:6]] + ["plain", "mid=dle"]
    assert {r[9] for r in rows[1:]} == {"'-99"}   # the pattern column is guarded too


def test_counts_only_csv_holds_no_values():
    data = profile([
        column("city", placeholder_count=4,
               placeholder_values=[{"value": "PLACEHOLDER-CITY", "count": 4}],
               top_values=[{"value": "SECRET-CITY", "count": 9, "percentage": 9}]),
        column("email", inferred_type="Email", validation_type="Email", validity_percentage=99,
               placeholder_count=2, placeholder_values=[{"value": "PLACEHOLDER-MAIL@x.com", "count": 2}]),
    ])
    out = run_js(
        "const counts = C.text(S.save(input, { mode: 'counts_only' }).profile);"
        "const values = C.text(S.save(input, { mode: 'include_values' }).profile);"
        "return { counts, values };", data)
    for value in ("PLACEHOLDER-CITY", "SECRET-CITY", "PLACEHOLDER-MAIL"):
        assert value not in out["counts"]
    # With values, a plain column's placeholder examples appear; an identity column's never do.
    assert "PLACEHOLDER-CITY" in out["values"]
    assert "PLACEHOLDER-MAIL" not in out["values"]


# ------------------------------------------------------------------ Excel guard

def xlsx_cells(sheet_rows):
    data = bytes(run_js("return Array.from(X.write([{ name: 'S', rows: input }]));", sheet_rows))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read("xl/worksheets/sheet1.xml").decode(), z.read("xl/styles.xml").decode()


def test_excel_marks_formula_like_text_as_quoted_text():
    sheet, styles = xlsx_cells([["=1+1", "+3.2 pp", "-", "@x", "\tx", "plain", 5, -3,
                                 {"value": "=bad", "style": "header"}]])
    cells = dict(re.findall(r'<c r="([A-Z]+)1"([^>]*)>', sheet))
    xfs = re.findall(r"<xf [^>]*?/?>", styles.split("<cellXfs")[1].split("</cellXfs>")[0])
    count = int(re.search(r'<cellXfs count="(\d+)"', styles).group(1))
    assert count == len(xfs)

    def quoted(ref):
        style = int(re.search(r's="(\d+)"', cells[ref]).group(1))
        return 'quotePrefix="1"' in xfs[style]

    assert [quoted(r) for r in "ABCDE"] == [True] * 5
    assert not quoted("F") and not quoted("G") and not quoted("H")
    assert quoted("I")
    assert "=1+1" in sheet and "'=1+1" not in sheet   # the text itself is unchanged
    assert 't="inlineStr"' in cells["A"] and "<f>" not in sheet


def test_excel_quoted_styles_keep_the_look_of_their_base_style():
    _, styles = xlsx_cells([["x"]])
    xfs = re.findall(r"<xf [^>]*>(?:<alignment[^>]*/></xf>)?", styles.split("<cellXfs")[1])
    half = len(xfs) // 2
    for base, quoted in zip(xfs[:half], xfs[half:]):
        assert quoted.replace(' quotePrefix="1"', "") == base


# ------------------------------------------------------------------ file names and policy

def test_file_names_carry_the_source_the_date_and_the_format():
    out = run_js(
        "return [S.fileName('doctor_master_2026-11.csv', 'csv', '2026-12-21'),"
        " S.fileName('Book1.xlsx - Sheet 1', 'xlsx', '2026-12-21'),"
        " S.fileName('doctor_master_2026-11.csv', 'json', '2026-12-21'),"
        " S.fileName('', 'csv', '2026-12-21'),"
        " /^x_profile_\\d{4}-\\d{2}-\\d{2}\\.json$/.test(S.fileName('x.csv'))];")
    assert out == ["doctor_master_2026-11_profile_2026-12-21.csv", "Book1_Sheet_1_profile_2026-12-21.xlsx",
                   "doctor_master_2026-11_profile_2026-12-21.json", "Dataset_profile_2026-12-21.csv", True]


def test_saving_again_never_loosens_the_earlier_policy():
    data = profile([column("city"), column("email", inferred_type="Email", validation_type="Email")])
    out = run_js(
        "const first = S.save(input, { mode: 'counts_only' });"
        "const again = S.save(first.profile, { mode: 'include_values', basePolicy: first.values_policy });"
        "const plain = S.save(input, { mode: 'include_values' });"
        "const keep = S.save(plain.profile, { mode: 'counts_only', basePolicy: plain.values_policy });"
        "return { first: first.values_policy, again: again.values_policy, keep: keep.values_policy };", data)
    assert out["again"]["mode"] == "counts_only"
    assert out["again"]["withheld_columns"] == out["first"]["withheld_columns"] == ["email"]
    assert set(out["first"]["removed_fields"]) <= set(out["again"]["removed_fields"])
    assert out["keep"]["mode"] == "counts_only"
    assert set(out["keep"]["removed_fields"]) >= {"top_values"}
