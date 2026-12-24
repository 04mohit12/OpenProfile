"""Excel export (frontend/static/profile-export.js + xlsx-writer.js).

The export runs in the browser; these tests run the same files with Node.js
on a profile from the real profiler, then open the .xlsx with openpyxl.
Skipped if Node.js is not installed (except the page-wiring test).
"""
import io
import json
import random
import shutil
import subprocess
import zipfile
import zlib
from pathlib import Path

import openpyxl
import polars as pl
import pytest

from backend.app.core.profiler import profile_dataframe

STATIC = Path(__file__).resolve().parents[1] / "frontend" / "static"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

HEADERS = ["Column Name", "Data Profiling", "Distinct Values", "Data Type", "Length",
           "Max_Length", "Min_Length", "Avg_Length", "Comments"]


def run_node(body, payload):
    script = (
        "const X = require(process.argv[1]), E = require(process.argv[2]), D = require(process.argv[3]);"
        "const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        f"const out = (() => {{ {body} }})();"
        "process.stdout.write(Buffer.from(out).toString('base64'));"
    )
    result = subprocess.run(
        [NODE, "-e", script, str(STATIC / "xlsx-writer.js"), str(STATIC / "profile-export.js"),
         str(STATIC / "value-display.js")],
        input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", check=True,
    )
    import base64
    return base64.b64decode(result.stdout)


@needs_node
def test_compressed_workbook_has_the_same_parts_deflated_and_much_smaller():
    script = (
        "const X = require(process.argv[1]);"
        "const sheets = [{ name: 'S', widths: [12, 30, 8], rows: Array.from({ length: 3000 },"
        "  (_, i) => ['row ' + i, 'the same long text on every row of this sheet', i]) }];"
        "X.writeCompressed(sheets).then((z) => process.stdout.write(JSON.stringify({"
        "  z: Buffer.from(z).toString('base64'), s: Buffer.from(X.write(sheets)).toString('base64') })));"
    )
    out = subprocess.run([NODE, "-e", script, str(STATIC / "xlsx-writer.js")], capture_output=True, text=True,
                         encoding="utf-8", check=True)
    import base64
    data = json.loads(out.stdout)
    deflated, stored = base64.b64decode(data["z"]), base64.b64decode(data["s"])
    z, s = zipfile.ZipFile(io.BytesIO(deflated)), zipfile.ZipFile(io.BytesIO(stored))
    assert z.testzip() is None
    assert z.namelist() == s.namelist()
    assert all(info.compress_type == zipfile.ZIP_DEFLATED for info in z.infolist())
    assert all(z.read(name) == s.read(name) for name in s.namelist())
    assert len(deflated) * 5 < len(stored)
    ws = openpyxl.load_workbook(io.BytesIO(deflated)).active
    assert (ws["A3000"].value, ws["C3000"].value) == ("row 2999", 2999)


def export(profile, file_name="sample.csv"):
    data = run_node(
        "return X.write([E.sheet(input.profile, input.name, { showSpaces: D.showSpaces, generatedAt: '2026-12-08 10:00' })]);",
        {"profile": profile, "name": file_name},
    )
    assert zipfile.ZipFile(io.BytesIO(data)).testzip() is None
    return openpyxl.load_workbook(io.BytesIO(data)).active


SAMPLE = pl.DataFrame({
    "customer_id": ["C1", "C2", "C3", "C4", "C5", "C6"],
    "title": ["DR.", "DR", "Mr", "NA", None, "AKASH  KUMAR"],
    "joined": ["15-AUG-22", "01-JAN-85", "01-JAN-45", "31-DEC-49", "01-JAN-50", None],
    "qty": ["1", "2", "3", "400", "5", "6"],
})


def blocks(ws):
    """{column name: [rows]} for every block below the two header rows."""
    out = {}
    for row in ws.iter_rows(min_row=3, values_only=True):
        out.setdefault(row[0], []).append(row)
    return out


@needs_node
def test_title_summary_and_headers():
    ws = export(profile_dataframe(SAMPLE))

    assert ws.title == "sample"
    assert ws["A1"].value == "1. Data Profiling - sample"
    # B1 stays empty so the title can spill across A1:B1; the note goes in wide C1.
    assert ws["B1"].value is None
    assert "Rows: 6" in ws["C1"].value and "Columns: 4" in ws["C1"].value
    assert "Duplicate rows: 0" in ws["C1"].value
    assert [c.value for c in ws[2]] == HEADERS
    assert ws.freeze_panes == "A3"
    # Wide enough that bold "Max_Length" / "Min_Length" / "Avg_Length" do not break mid-word.
    assert all(ws.column_dimensions[col].width >= 13 for col in "FGH")


@needs_node
def test_every_column_gets_a_block_with_a_summary_row_first():
    ws = export(profile_dataframe(SAMPLE))
    found = blocks(ws)

    assert list(found) == ["customer_id", "title", "joined", "qty"]
    summary = found["title"][0]
    assert summary[1] == "Total Count - 6\nNull Count - 1\nDistinct Count - 5"
    assert summary[3] == "String"
    assert summary[4] is None                       # declared length: left for the analyst
    assert all(row[0] == "title" for row in found["title"])


@needs_node
def test_cleaned_lengths_are_numbers_for_text_and_empty_for_dates_and_numbers():
    ws = export(profile_dataframe(SAMPLE))
    found = blocks(ws)

    title_row = next(r for r in ws.iter_rows(min_row=3) if r[0].value == "title")
    assert [c.data_type for c in title_row[5:8]] == ["n", "n", "n"]
    assert (found["title"][0][5], found["title"][0][6]) == (11, 2)   # "AKASH  KUMAR" -> 11 after TRIM
    assert found["joined"][0][5:8] == (None, None, None)
    assert found["qty"][0][5:8] == (None, None, None)


@needs_node
def test_check_rows_follow_the_column_type():
    labels = {name: [r[1] for r in rows[1:]] for name, rows in blocks(export(profile_dataframe(SAMPLE))).items()}

    assert "Value distribution (Distinct Values column)" in labels["title"]
    assert "Placeholder values (NA, NULL, -, ...)" in labels["title"]
    assert "Variants (spaces / case / punctuation)" in labels["title"]
    assert "Future dates" in labels["joined"] and "Null count, min & max date" in labels["joined"]
    assert "Numeric statistics" in labels["qty"]
    assert "Future dates" not in labels["qty"] and "Numeric statistics" not in labels["joined"]


@needs_node
def test_comments_are_a_narrative_of_what_needs_attention():
    found = blocks(export(profile_dataframe(SAMPLE)))

    title_comment = found["title"][0][8]
    assert "placeholder value (NA) should be treated as missing" in title_comment
    assert "only by punctuation or spaces (e.g. DR / DR.)" in title_comment   # ties: alphabetical
    joined_comment = found["joined"][0][8]
    assert "century assumed" in joined_comment and "2 dates are in the future" in joined_comment   # 2045 and 2049
    assert "can serve as a key" in found["customer_id"][0][8]


@needs_node
def test_values_with_extra_spaces_are_shown_visibly():
    found = blocks(export(profile_dataframe(SAMPLE)))
    distribution = next(r[2] for r in found["title"] if r[1] == "Value distribution (Distinct Values column)")

    assert "AKASH··KUMAR : 1" in distribution


@needs_node
def test_awkward_text_produces_a_valid_file():
    df = pl.DataFrame({"note": ["ctrl\x01x", "_x0041_", "﻿BOM", "a" * 40000, "<&>\"'", "tab\tline\nbreak"]})
    ws = export(profile_dataframe(df), "we:ird/name*?.csv")

    assert ws.title == "we ird name"
    assert ws.max_row > 3


@needs_node
def test_zip_checksums_match_zlib():
    rng = random.Random(3)
    samples = [bytes(rng.randrange(256) for _ in range(rng.randrange(0, 5000))) for _ in range(20)]
    got = json.loads(run_node(
        "return Buffer.from(JSON.stringify(input.map((b) => X.crc32(Buffer.from(b, 'base64')))));",
        [__import__("base64").b64encode(s).decode() for s in samples],
    ))
    assert got == [zlib.crc32(s) for s in samples]


def test_main_page_loads_the_export_scripts_and_has_the_button():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    app = html.index('<script src="/static/app.js" defer></script>')
    assert html.index('<script src="/static/xlsx-writer.js" defer></script>') < app
    assert html.index('<script src="/static/profile-export.js" defer></script>') < app
    assert 'id="exportXlsxItem"' in html   # the Excel item of the Export menu (tests/test_export_menu.py)
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "OpenProfileXlsx.write(excelSheets(saved))" in js


@needs_node
def test_comments_do_not_call_date_separators_special_characters():
    df = pl.DataFrame({"CreatedDate": ["2015-06-30", "6/23/2015", "12-05-2019", "2015-06-23"]})
    comment = blocks(export(profile_dataframe(df)))["CreatedDate"][0][8]

    assert "Dates are written in 3 formats" in comment
    assert "special characters" not in comment


@needs_node
def test_export_has_year_and_flag_rows():
    df = pl.DataFrame({
        "joined": ["2021-01-05", "2019-03-01", "2021-07-09"],
        "Autoflag": ["N", "O", "Y"],
    })
    found = blocks(export(profile_dataframe(df)))

    years = next(r[2] for r in found["joined"] if r[1] == "Year-wise distribution")
    assert years == "2019 : 1\n2021 : 2"
    flag = next(r[2] for r in found["Autoflag"] if r[1] == "Values other than Y / N")
    assert flag.startswith("1\nO : 1")
    assert "Flag column (Y/N): 1 value is something else (O 1)." in found["Autoflag"][0][8]


def test_inspector_shows_the_same_comment_as_the_export():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<p class="detail-comment hidden" id="detailComment"' in html
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert ("OpenProfileExport.comment(column.raw, Number(state.profile?.total_rows) || 0, "
            "state.savedProfile?.values_policy)") in js


# --------------------------------------------------
# Row key (key analysis) in the summary note and the overview panel
# --------------------------------------------------

def key_summary(analysis):
    data = run_node("return E.keySummary(input.analysis) ?? '<none>';", {"analysis": analysis})
    return data.decode("utf-8")


@needs_node
def test_summary_note_names_the_key():
    df = pl.DataFrame({
        "source_system": ["A", "A", "B", "B", "A"],
        "local_id": ["1", "2", "1", "2", "1"],
    })
    note = export(profile_dataframe(df))["C1"].value
    assert "Key: source_system + local_id" in note
    assert "Duplicate rows: 1" in note


@needs_node
def test_summary_note_gives_the_closest_column_when_there_is_no_key():
    ids = [str(i) for i in range(20)]
    df = pl.DataFrame({"customer_id": ids[:19] + ["5"], "amount": [f"{i}.5" for i in range(20)]})
    note = export(profile_dataframe(df))["C1"].value
    assert "No key of up to 3 columns; closest: customer_id (95% unique, 1 value repeats)" in note


@needs_node
def test_key_summary_wording():
    base = {"rows_checked": 10, "duplicate_rows_excluded": 0, "eligible_columns": ["a", "b"],
            "search_complete": True, "near_key": None}
    assert key_summary(None) == "<none>"
    assert key_summary({**base, "key_size": 1, "keys": [
        {"columns": ["member_id"], "identifier_like": True},
        {"columns": ["city"], "identifier_like": False}]}) == "Key: member_id (also unique: city)"
    assert key_summary({**base, "key_size": 2, "keys": [{"columns": ["colour", "shape"], "identifier_like": False}]}) \
        == "Key: colour + shape (unique here; the names do not suggest an ID)"
    assert key_summary({**base, "key_size": None, "keys": []}) == "No key of up to 3 columns"
    assert key_summary({**base, "key_size": None, "keys": [], "search_complete": False}) \
        == "No key of up to 3 columns (the search was limited, so a key may still exist)"
    assert key_summary({**base, "key_size": None, "keys": [], "near_key": {
        "columns": ["a", "b"], "distinct_combinations": 9, "uniqueness_percentage": 90.0,
        "repeated_combination_count": 1, "repeated_combinations": [{"values": ["1", "x"], "rows": 2}]}}) \
        == "No key of up to 3 columns; closest: a + b (90% unique, 1 combination repeats)"


def test_overview_has_a_key_panel_filled_from_the_profile():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="keyPanel"' in html and 'id="keyHeadline"' in html and 'id="keyDetails"' in html
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "renderKeyAnalysis(data?.key_analysis);" in js
    assert "OpenProfileExport.keySummary(" in js


# --------------------------------------------------
# Column relationships in the export and on the page
# --------------------------------------------------

def branch_profile(wrong_region=False):
    codes = [f"{i:03d}" for i in range(40) for _ in range(3)]
    data = {
        "branch_code": codes,
        "branch_name": [f"Branch {c}" for c in codes],
        "region": [f"R{int(c) % 6}" for c in codes],
        "txn_no": [str(i) for i in range(len(codes))],
    }
    if wrong_region:
        data["region"][1] = "r0"
    return profile_dataframe(pl.DataFrame(data))


def check_rows(ws, column, label):
    return [row[2].value for row in ws.iter_rows(min_row=3) if row[0].value == column and row[1].value == label]


def relationship_summary(rel):
    return run_node("return E.relationshipSummary(input.rel) ?? '<none>';", {"rel": rel}).decode("utf-8")


RULE_EXPLANATION = "Every value of the first column always has the same value of the second."


def rule_text(rule):
    return run_node("return E.ruleText(input.rule);", {"rule": rule}).decode("utf-8")


@needs_node
def test_rule_text_in_plain_words():
    rule = {"determinant": "zipcode", "dependent": "state", "values": 13000, "tested_values": 12830, "rows": 90000,
            "coverage_percentage": 99.1, "low_coverage": False}
    assert rule_text(rule) == "Every zipcode has one state (12,830 zipcode values seen on 2+ rows; none with two)"
    assert rule_text({**rule, "tested_values": 1}) \
        == "Every zipcode has one state (1 zipcode value seen on 2+ rows; none with two)"
    assert rule_text({**rule, "low_coverage": True, "coverage_percentage": 10.0}) == (
        "Every zipcode has one state (12,830 zipcode values seen on 2+ rows; none with two); "
        "state is filled on only 10% of the rows with zipcode")


def rule_tag(rule):
    return run_node("return E.ruleTag(input.rule);", {"rule": rule}).decode("utf-8")


@needs_node
def test_rule_chip_tag_counts_values():
    rule = {"determinant": "zipcode", "dependent": "state", "tested_values": 12830,
            "coverage_percentage": 99.1, "low_coverage": False}
    assert rule_tag(rule) == "12,830 values checked"
    assert rule_tag({**rule, "tested_values": 1}) == "1 value checked"
    assert rule_tag({**rule, "tested_values": 1, "low_coverage": True, "coverage_percentage": 8.0}) \
        == "1 value checked \u00b7 state on only 8% of rows"


def test_the_panel_uses_the_rule_tag():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "OpenProfileExport.ruleTag(r)" in js and "values checked" not in js


@needs_node
def test_summary_note_explains_rules_only_when_there_are_rules():
    assert run_node("return E.RULE_EXPLANATION;", {}).decode("utf-8") == RULE_EXPLANATION
    note = export(branch_profile())["C1"].value
    assert f"Rules (A -> B): {RULE_EXPLANATION}" in note
    assert note.index("Relationships:") < note.index("Rules (A -> B):")
    assert "Rules (A -> B)" not in export(branch_profile(wrong_region=True))["C1"].value   # no exact rule


def test_the_panel_explains_rules():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "OpenProfileExport.RULE_EXPLANATION" in js and "OpenProfileExport.ruleText(r)" in js


@needs_node
def test_summary_note_counts_relationships():
    note = export(branch_profile(wrong_region=True))["C1"].value
    assert "Relationships: 1 group of columns with the same information, 1 rule with exceptions" in note


@needs_node
def test_relationship_summary_wording():
    base = {"rows_checked": 10, "columns_considered": ["a", "b"], "search_complete": True,
            "same_information": [], "rules": [], "exceptions": []}
    assert relationship_summary(None) == "<none>"
    assert relationship_summary(base) == "<none>"
    rule = {"determinant": "a", "dependent": "b", "values": 5, "tested_values": 5, "rows": 10}
    assert relationship_summary({**base, "rules": [rule, rule]}) == "Relationships: 2 rules"
    assert relationship_summary({**base, "same_information": [["a", "b"], ["c", "d"]], "rules": [rule],
                                 "search_complete": False, "columns_considered": [f"c{i}" for i in range(60)]}) \
        == "Relationships: 2 groups of columns with the same information, 1 rule (first 60 columns checked)"


@needs_node
def test_relationship_summary_counts_hidden_exceptions():
    exception = {"determinant": "a", "dependent": "b", "values": 5, "tested_values": 5, "rows": 10,
                 "inconsistent_values": 1, "consistency_percentage": 80.0, "examples": []}
    base = {"rows_checked": 10, "columns_considered": ["a", "b"], "search_complete": True,
            "same_information": [], "rules": [], "exceptions": [exception] * 2}
    assert relationship_summary({**base, "exceptions_hidden": 0}) == "Relationships: 2 rules with exceptions"
    assert relationship_summary({**base, "exceptions_hidden": 3}) \
        == "Relationships: 5 rules with exceptions (2 listed)"


@needs_node
def test_dependent_column_block_names_the_rule_and_its_exceptions():
    ws = export(branch_profile(wrong_region=True))
    assert check_rows(ws, "region", "Depends on branch_code") == [
        "39 of 40 branch_code values have one region (97.5%); 1 has more than one:\n"
        "000 : R0 ×2, r0 ×1"]
    assert check_rows(ws, "branch_name", "Same information as") == ["branch_code"]
    assert check_rows(ws, "branch_code", "Same information as") == ["branch_name"]
    assert check_rows(ws, "branch_code", "Determines") == ["region (with exceptions)"]


@needs_node
def test_exact_rule_rows():
    ws = export(branch_profile())
    assert check_rows(ws, "region", "Depends on branch_code") == [
        "Every branch_code has one region (40 branch_code values seen on 2+ rows; none with two)"]
    assert check_rows(ws, "branch_code", "Determines") == ["region"]


@needs_node
def test_a_rule_with_low_coverage_says_how_rarely_both_are_filled():
    codes = [f"{i:03d}" for i in range(30) for _ in range(20)]
    data = {"branch_code": codes,
            "district": [f"D{int(c) % 10}" if i % 20 < 2 else None for i, c in enumerate(codes)],
            "region": [f"R{int(c) % 6}" for c in codes],
            "txn_no": [str(i) for i in range(len(codes))]}
    ws = export(profile_dataframe(pl.DataFrame(data)))
    assert check_rows(ws, "district", "Depends on branch_code") == [
        "Every branch_code has one district (30 branch_code values seen on 2+ rows; none with two); "
        "district is filled on only 10% of the rows with branch_code"]
    assert check_rows(ws, "region", "Depends on branch_code") == [
        "Every branch_code has one region (30 branch_code values seen on 2+ rows; none with two)"]


def copy_profile():
    data = {"branch_code": [f"{i % 60:03d}" for i in range(600)],
            "mobile": [f"98{i:08d}" if i % 10 < 6 else None for i in range(600)]}
    data["altmob"] = [m if i % 10 == 0 else None for i, m in enumerate(data["mobile"])]
    return profile_dataframe(pl.DataFrame(data))


@needs_node
def test_a_copy_column_names_its_original_and_the_summary_counts_copies():
    profile = copy_profile()
    assert profile["relationships"]["copies"] == [{"column": "altmob", "copy_of": "mobile", "rows": 60}]
    ws = export(profile)
    assert check_rows(ws, "altmob", "Copy of") == ["mobile (equal on all 60 rows where both are filled)"]
    assert check_rows(ws, "mobile", "Copied in") == ["altmob"]
    assert "Relationships: 1 copy column" in ws["C1"].value


@needs_node
def test_relationship_summary_counts_copies_and_reads_old_profiles():
    base = {"rows_checked": 10, "columns_considered": ["a", "b"], "search_complete": True,
            "same_information": [], "rules": [], "exceptions": []}
    copy = {"column": "b", "copy_of": "a", "rows": 7}
    assert relationship_summary({**base, "copies": [copy, copy]}) == "Relationships: 2 copy columns"
    assert relationship_summary(base) == "<none>"       # a profile saved before copies existed



@needs_node
def test_rows_left_out_of_relationships_are_listed_per_column():
    data = {"email": [f"doc{i // 5}@x.com" for i in range(1000)] + ["dummy@x.com"] * 40,
            "pan": [f"ABCDE{i // 5:04d}F" for i in range(1000)] + [f"QWERT{i:04d}Z" for i in range(40)]}
    data["pan"][0] = "NA"
    profile = profile_dataframe(pl.DataFrame(data))
    assert profile["relationships"]["placeholders_left_out"] == [{"column": "email", "rows": 40},
                                                                 {"column": "pan", "rows": 1}]
    ws = export(profile)
    assert check_rows(ws, "email", "Left out of relationships") == ["40 rows with placeholder or dummy values"]
    assert check_rows(ws, "pan", "Left out of relationships") == ["1 row with placeholder or dummy values"]


def test_the_panel_lists_rows_left_out_of_relationships():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "placeholders_left_out" in js


RULES_JS = STATIC / "lab" / "profile-rules.js"


def exception_groups(pairs, columns):
    """Group name for each (determinant, dependent), with the real ID check."""
    script = (
        "const E = require(process.argv[1]), R = require(process.argv[2]);"
        "const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "const byName = new Map(input.columns.map((c) => [c.name, c]));"
        "const out = input.pairs.map(([a, b]) => E.exceptionGroup({ determinant: a, dependent: b }, byName, R.relationshipGroup));"
        "process.stdout.write(JSON.stringify(out));"
    )
    result = subprocess.run([NODE, "-e", script, str(STATIC / "profile-export.js"), str(RULES_JS)],
                            input=json.dumps({"pairs": pairs, "columns": columns}),
                            capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(result.stdout)


def col(name, inferred="String", validation=None):
    return {"name": name, "inferred_type": inferred, "validation_type": validation}


@needs_node
def test_exceptions_are_grouped_by_what_the_columns_hold():
    columns = [col("memrecno", "Identifier"), col("srcrecno", "Identifier"), col("CityCode", "Code"),
               col("name"), col("panno"), col("email", validation="Email"), col("Mobile", validation="Phone Number"),
               col("altmob"), col("PhoneNo"), col("contact", "Phone Number"), col("aadhaar_no"),
               col("City"), col("State"), col("zipcode"), col("pin", "Postal Code"), col("Geography"), col("Zone"),
               col("district_name"), col("speciality"), col("Panel"), col("emailvalidated")]
    pairs = [["panno", "memrecno"], ["email", "CityCode"], ["altmob", "srcrecno"],     # identity -> ID
             ["memrecno", "srcrecno"], ["memrecno", "CityCode"],                       # both ID-like
             ["name", "panno"], ["name", "email"], ["name", "Mobile"], ["name", "altmob"],
             ["name", "PhoneNo"], ["name", "contact"], ["name", "aadhaar_no"],          # identity
             ["memrecno", "City"], ["name", "State"], ["name", "zipcode"], ["name", "pin"],
             ["name", "Geography"], ["name", "Zone"], ["name", "district_name"],        # geography
             ["name", "speciality"], ["name", "Panel"], ["CityCode", "name"]]          # other
    assert exception_groups(pairs, columns) == ["duplicates"] * 3 + ["id"] * 2 + ["identity"] * 7 + ["geography"] * 7 + ["other"] * 3


def test_the_panel_groups_exceptions():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "OpenProfileExport.exceptionGroup(" in js and "OpenProfileExport.EXCEPTION_GROUPS" in js
    assert "OpenProfileRules.relationshipGroup" in js


@needs_node
def test_possible_duplicates_is_the_first_group():
    script = ("const E = require(process.argv[1]);"
              "process.stdout.write(JSON.stringify(E.EXCEPTION_GROUPS));")
    result = subprocess.run([NODE, "-e", script, str(STATIC / "profile-export.js")],
                            capture_output=True, text=True, encoding="utf-8", check=True)
    assert json.loads(result.stdout) == [
        ["duplicates", "Possible duplicates (one identity, several IDs)"], ["id", "ID / merge consistency"],
        ["identity", "Identity attributes"], ["geography", "Geography"], ["other", "Other"]]


def tendency_profile():
    ids = [i for i in range(3000) for _ in range(2)]
    state = [f"S{i % 10}" for i in ids]
    for row, i in enumerate(ids):
        if i % 100 == 0 and row % 2 == 1:
            state[row] = f"S{(i + 1) % 10}"
    return profile_dataframe(pl.DataFrame({"doctor_id": [f"D{i:05d}" for i in ids], "state": state,
                                           "visit_no": [str(r) for r in range(len(ids))]}))


@needs_node
def test_a_tendency_is_counted_apart_and_marked_in_the_export():
    profile = tendency_profile()
    assert [(t["determinant"], t["dependent"]) for t in profile["relationships"]["tendencies"]] \
        == [("doctor_id", "state")]
    ws = export(profile)
    assert "1 tendency (mostly consistent)" in ws["C1"].value
    assert "rule with exceptions" not in ws["C1"].value
    [line] = check_rows(ws, "state", "Tends to depend on doctor_id")
    assert line.startswith("2,970 of 3,000 doctor_id values have one state (99%); 30 have more than one:\n")
    assert check_rows(ws, "doctor_id", "Determines") == ["state (tendency)"]


@needs_node
def test_relationship_summary_counts_hidden_tendencies():
    t = {"determinant": "a", "dependent": "b", "values": 5, "tested_values": 5, "rows": 10,
         "inconsistent_values": 1, "consistency_percentage": 80.0, "examples": []}
    base = {"rows_checked": 10, "columns_considered": ["a", "b"], "search_complete": True,
            "same_information": [], "rules": [], "exceptions": []}
    assert relationship_summary({**base, "tendencies": [t, t], "tendencies_hidden": 3}) \
        == "Relationships: 5 tendencies (mostly consistent) (2 listed)"


def test_the_panel_has_a_collapsed_tendencies_section():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "Mostly consistent (tendencies)" in js and "rel.tendencies" in js

def test_overview_has_a_relationships_panel_and_the_inspector_lists_them():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="relPanel"' in html and 'id="relHeadline"' in html and 'id="relDetails"' in html
    assert 'id="detailRelations"' in html
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "renderRelationships(data?.relationships);" in js
    assert "OpenProfileExport.relationshipSummary(" in js
    assert "OpenProfileExport.relationshipLines(" in js


def render_relationships_source():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    start = js.index("function renderRelationships(")
    return js[start:js.index("\nfunction ", start + 1)]


def test_each_exception_is_one_line_and_its_examples_open_on_click():
    source = render_relationships_source()
    # one <details> per exception, its heading in the <summary>; closed by default
    assert 'document.createElement("details")' in source
    assert 'document.createElement("summary")' in source
    assert ".open = true" not in source and "setAttribute(\"open\"" not in source
