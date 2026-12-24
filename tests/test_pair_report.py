"""Sample Pair Manager, step 7: the review report, and opening one beside its file (section 8 of docs/design-pair-review.md)."""
from __future__ import annotations

import csv
import io
import json

import pytest

from test_pair_review import COUPLES_SHOWN, MDM_NOTE, needs_node, page
from test_pair_suggest import A_REVIEWED, SCREEN
from test_pair_table import B

HEADERS = ["Pair number", "Score", "Suggestion", "Confidence", "Reasons", "Final decision", "Decided by", "Rule", "Reviewer", "Time", "Note", "Rule layer", "Suggestion rule", "How decided"]

# One pair of each origin: 41 by a person, one accepted suggestion, one table mark, and the rule on the screen.
MIXED = SCREEN + """
const goTo = (n) => { type(field("Pair number"), String(n)); fire(one(css("pr-goto")), "submit"); document.active = null; };
const openTab = (name) => { if (tabNow() !== name) tab(name); };
const report = (kind, name) => { openTab("Suggestions"); click(button("Review report")); if (name) type(field("Reviewer name for the report"), name); click(button("Export " + kind, dialogBox())); return downloads[downloads.length - 1]; };
const beside = async (name, data) => { openTab("Suggestions"); const input = one(all((n) => n.reviewKey === "report-open")); input.files = [fileOf(name, data)];
  fire(input, "change"); await until(() => !css("pr-report-busy").length); };
const again = async () => { click(button("Close file")); const ask = all((n) => n.tagName === "BUTTON", dialogBox()).filter((n) => /Close without/.test(n.textContent)); if (ask.length && dialogBox().open) click(ask[0]); await app.openFile(await file.getFile(), file); };
const text8 = (s) => new TextEncoder().encode(s);
const note = () => (css("pr-report-note")[0] || { textContent: "" }).textContent;
const by = (n) => { openTab("Review"); goTo(n); return (css("pr-by")[0] || { textContent: "" }).textContent; };
"""


def rows_of(text):
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def run(script, pair_file=B):
    return page(MIXED + script, pair_file)


@needs_node
def test_the_report_has_the_columns_of_the_design_and_every_pair():
    name, text = run("""return report("CSV", "MA");""")
    rows = rows_of(text)
    assert name == "pairs_review_report.csv" or name.endswith("_review_report.csv")
    assert list(rows[0]) == HEADERS and [r["Pair number"] for r in rows] == [str(n) for n in range(1, 121)]
    assert {r["Reviewer"] for r in rows} == {""}, "the reviewer typed here did not make the decisions already in the file"
    assert {r["Decided by"] for r in rows[:40]} == {"Already in the file"} and {r["Time"] for r in rows[:40]} == {"Not known"}
    assert {(r["Final decision"], r["Decided by"], r["Time"]) for r in rows[40:]} == {("Undecided", "", "")}
    assert {r["Suggestion"] for r in rows} == {"Yes", "No", "Maybe"} and {r["Confidence"] for r in rows} == {"High", "Medium"}
    assert all(r["Reasons"].startswith((f"SOP {r['Suggestion']}: ", "Not in the SOP, so Maybe: ")) for r in rows), "the SOP rule comes first"


@needs_node
def test_each_value_of_decided_by():
    text = run("""goTo(41); press("y");
tab("Suggestions"); const number = css("pr-link")[0].textContent.match(/\\d+/)[0]; click(button("Accept suggestion for pair " + number));
tab("Rules"); const uses = one(css("pr-preview")).textContent; click(apply());
return [report("CSV", "MA")[1], number];""")
    rows = {r["Pair number"]: r for r in rows_of(text[0])}
    assert rows["41"]["Decided by"] == "Person" and rows["41"]["Final decision"] == "Yes" and rows["41"]["Time"].startswith("2025-12-23 ")
    assert rows[text[1]]["Decided by"] == "Accepted suggestion" and rows[text[1]]["Rule"] == ""
    assert rows[text[1]]["Final decision"] == rows[text[1]]["Suggestion"]
    ruled = [r for r in rows.values() if r["Rule"]]
    assert all((r["Reviewer"] == "MA") == (r["Decided by"] not in ("", "Already in the file")) for r in rows.values())
    assert ruled and {r["Decided by"] for r in ruled} <= {"Bulk rule", "Bulk rule with score"}
    assert {r["Decided by"] == "Bulk rule with score" for r in ruled} == {"score" in ruled[0]["Rule"].lower()}


@needs_node
def test_a_score_rule_is_named_as_one():
    got = run("""const session = review.createSession(reader.open(first), rules);
const named = (rule) => { const s = review.createSession(reader.open(first), rules); s.applyRule(rule, 1); return [...new Set(s.items.filter((i) => i.from === "rule").map((i) => reports.sourceOf(i)))]; };
return [named({ value: "no", conditions: [{ column: "score", test: "max", value: 9 }] }), named(scoreless())];
function scoreless() { return rules.starterRules(session.fields).find((r) => !rules.usesScore(r)) || { value: "yes", conditions: [] }; }""")
    assert got[0] == ["Bulk rule with score"] and got[1] in (["Bulk rule"], [])


@needs_node
def test_the_report_holds_no_customer_value():
    got = run("""const made = report("CSV")[1], data = report("Excel")[1];
const all1 = (made + Buffer.from(data).toString("latin1")).toUpperCase();
const words = new Set(reader.open(first).pairs.flatMap((p) => p.members.flatMap((m) => [...m.values, m.source])).filter((v) => String(v || "").length > 5).map((v) => String(v).toUpperCase()));
return [words.size > 50, [...words].filter((w) => all1.includes(w))];""")
    assert got == [True, []]


# ---------------------------------------------------------------- the note for the MDM team

NOTED = COUPLES_SHOWN + """const last = () => downloads[downloads.length - 1];
const openTab = (name) => click(one(all((n) => n.reviewKey === "tab:" + name)));
const candidates = (kind) => { openTab("suggestions"); click(one(all((n) => n.reviewKey === "joint-export"))); click(button("Export " + kind, dialogBox())); return last(); };
const back = () => { openTab("review"); click(one(all((n) => n.reviewKey === "previous"))); };       // on the tab bar the arrow keys change the tab
const report = () => { openTab("suggestions"); click(button("Review report")); click(button("Export CSV", dialogBox())); return last()[1]; };
"""


@needs_node
def test_the_note_column_of_the_report():
    got = page(NOTED + """const out = [report()]; openTab("review"); press("n"); out.push(report()); back(); click(noteButton()); out.push(report()); return out;""")
    notes = [[r["Note"] for r in rows_of(text)] for text in got]
    assert notes == [["", "", "", MDM_NOTE], [MDM_NOTE, "", "", MDM_NOTE], ["", "", "", MDM_NOTE]]
    assert rows_of(got[0])[0]["Reasons"].endswith(MDM_NOTE), "before the decision the suggestion names the filter"


@needs_node
def test_the_export_for_the_mdm_team_holds_numbers_and_the_note_only():
    got = page(NOTED + """const first = candidates("CSV"); openTab("review"); press("n"); const same = candidates("CSV")[1] === first[1];
        back(); click(noteButton()); const removed = candidates("CSV")[1]; return [first, same, removed];""")
    (name, text), same, removed = got
    assert name.endswith("_false_positive_candidates.csv") and same
    # Pair 3 is decided Yes, so it is not for the filter.
    assert [list(r.values()) for r in rows_of(text)] == [["1", "501", "502", MDM_NOTE], ["4", "507", "508", MDM_NOTE]]
    assert list(rows_of(text)[0]) == ["Pair number", "memrecno 1", "memrecno 2", "Note"]
    assert "NAIR" not in text and "RAVI" not in text and [r["Pair number"] for r in rows_of(removed)] == ["4"]


@needs_node
def test_the_candidates_as_excel_and_a_file_without_any():
    import base64
    import openpyxl
    got = page(NOTED + """const [name, data] = candidates("Excel"); return [name, Buffer.from(data).toString("base64")];""")
    sheet = openpyxl.load_workbook(io.BytesIO(base64.b64decode(got[1]))).worksheets[0]
    assert got[0].endswith("_false_positive_candidates.xlsx")
    assert [[c.value for c in row][3] for row in sheet.iter_rows()] == ["Note", MDM_NOTE, MDM_NOTE] and sheet.max_column == 4
    assert page(COUPLES_SHOWN.replace("open: couples", "open: () => ({ ...couples(), pairs: couples().pairs.slice(1, 2) })")
                + """click(button("Suggestions")); return one(all((n) => n.reviewKey === "joint-export")).disabled;""") is True


@needs_node
def test_the_excel_report_opens_in_openpyxl_and_is_not_the_mdm_file():
    import openpyxl
    got = run("""const [name, data] = report("Excel", "=1+1"); return [name, Buffer.from(data).toString("base64"), file.writes, saveState()];""")
    import base64
    book = openpyxl.load_workbook(io.BytesIO(base64.b64decode(got[1])))
    sheet = book.worksheets[0]
    assert got[0].endswith("_review_report.xlsx") and got[2:] == [0, "No unsaved changes"]
    assert [c.value for c in sheet[1]] == HEADERS and sheet.max_row == 121 and sheet.cell(2, 1).value in (1, "1")
    assert sheet.cell(2, 9).data_type != "f"


@needs_node
def test_the_dialog_says_what_the_report_holds():
    got = run("""tab("Suggestions"); click(button("Review report")); const said = dialogBox().textContent; click(button("Cancel", dialogBox())); return [said, downloads.length];""")
    assert "no names, IDs or contact details" in got[0] and "Keep it with the .xls" in got[0] and got[1] == 0


# ---------------------------------------------------------------- a report beside the file

ROUND = """goTo(41); press("y"); goTo(42); press("n");
tab("Suggestions"); click(acceptAll()); click(button("Accept", dialogBox()));
tab("Table"); const accepted = (change(labelled("Decided by"), "suggestion"), counts());
const saveNow = async () => saved(); const made = report("KIND"); await saveNow(); await again();
"""


@needs_node
@pytest.mark.parametrize("kind", ["CSV", "Excel"])
def test_a_report_brings_the_origins_back_and_changes_no_decision(kind):
    got = run(ROUND.replace("KIND", kind) + """const before = JSON.stringify(decisionsIn(file.data)), was = by(41), shown = (openTab("Review"), counts());
await beside(made[0], typeof made[1] === "string" ? text8(made[1]) : made[1]); const said = note();
return [was, by(41), by(42), said, saveState(), shown === counts(), before === JSON.stringify(decisionsIn(file.data)), by(1)];""")
    assert got[0] == "Already in the file" and got[1] == "A person" and got[2] == "A person"
    assert "entries used" in got[3] and "40 not used" in got[3] and got[4] == "No unsaved changes" and got[5:7] == [True, True]
    assert got[7] == "Already in the file"


REPORT = "Decided by,Final decision,Pair number\r\n"


def beside(lines, script, header=REPORT, name="r.csv"):
    text = header + "\r\n".join(lines) + "\r\n"
    return run(f"await beside({json.dumps(name)}, text8({json.dumps(text)}));" + script)


@needs_node
def test_the_decisions_of_a_report_are_not_read():
    got = beside(["Person,No,1", "Accepted suggestion,No,2", "Bulk rule,Yes,3", "Bulk rule with score,Yes,4", "Already in the file,Yes,5",
                  "Person,Yes,100", "Person,Yes,999", "Somebody,Yes,6"],
                 """const at = counts(); const labels = [1, 2, 3, 4, 5, 6, 100].map(by); return [note1, labels, at, saveState(), JSON.stringify(decisionsIn(first)) === JSON.stringify(decisionsIn(file.data))];"""
                 .replace("note1", "said").replace("const at", "const said = note(); const at", 1))
    assert "4 entries used, 4 not used" in got[0]
    assert got[1] == ["A person", "Accepted suggestion", "A rule", "A rule", "Already in the file", "Already in the file", ""]
    assert "40 of 120" in got[2] and got[3] == "No unsaved changes" and got[4] is True


# Every pair is No in the file. Joint names: 1, 3 and 4.
ALL_NO = NOTED.replace("open: couples", 'open: () => ({ ...couples(), pairs: couples().pairs.map((p) => ({ ...p, decision: "no" })) })') + """
const beside = async (name, data) => { openTab("suggestions"); const input = one(all((n) => n.reviewKey === "report-open")); input.files = [fileOf(name, data)];
  fire(input, "change"); await until(() => !css("pr-report-busy").length); return css("pr-report-note")[0].textContent; };
const text8 = (s) => new TextEncoder().encode(s), asBytes = (d) => (typeof d === "string" ? text8(d) : d);
const next = () => { openTab("review"); click(one(all((n) => n.reviewKey === "next"))); };
const again = async () => { click(button("Close file")); const ask = all((n) => n.tagName === "BUTTON", dialogBox()).filter((n) => /Close without/.test(n.textContent)); if (ask.length && dialogBox().open) click(ask[0]); await app.openFile(fileOf()); };
const notes = () => { const lines = report().split(/\\r?\\n/); return [1, 2, 3, 4].map((n) => (/,"?Apply False Positive Filter in MDM"?,Person preset,SOP \\d+,[^,]*$/.test(lines[n]) ? "note" : "")); };
"""
REPORT_WITH_NOTES = "Pair number,Reasons,Final decision,Decided by,Note\r\n"


@needs_node
@pytest.mark.parametrize("kind", ["CSV", "Excel"])
def test_a_report_brings_a_removed_note_back_as_removed(kind):
    got = page(ALL_NO + """const out = [await notes()]; openTab("review"); click(noteButton()); out.push(await notes());
        openTab("suggestions"); click(button("Review report")); click(button("Export KIND", dialogBox())); const made = last();
        await again(); out.push(await notes()); out.push(await beside(made[0], asBytes(made[1]))); out.push(await notes());
        openTab("review"); out.push(noteLine(), candidates("CSV")[1].split("\\n").length);
        openTab("suggestions"); click(button("Remove these labels")); out.push(await notes()); return out;""".replace("KIND", kind))
    every, less = ["note", "", "note", "note"], ["", "", "note", "note"]
    assert got[0] == every and got[1] == less and got[2] == every, "a new file starts with every note"
    assert "1 entry used, 3 not used" in got[3] and "The note for MDM is off on 1 pair, as in the report." in got[3] and "No decision changed." in got[3]
    assert got[4] == less and "was removed" in got[5] and got[7] == every


@needs_node
@pytest.mark.parametrize("row,removed", [
    ('1,"SOP No: joint or spouse name; %s",No,Person,' % MDM_NOTE, True),
    ('1,"SOP No: joint or spouse name; %s",No,Already in the file,' % MDM_NOTE, True),
    ('1,"SOP No: joint or spouse name; %s",No,Person,%s' % (MDM_NOTE, MDM_NOTE), False),
    ('1,"SOP No: joint or spouse name; %s",Maybe,Person,' % MDM_NOTE, False),         # only a No has a note
    ("1,SOP Maybe: partial match without a PAN or passport,No,Person,", False),        # no candidate when the report was made
    ('2,"SOP No: joint or spouse name; %s",No,Person,' % MDM_NOTE, False),             # pair 2 is not a joint name
])
def test_a_note_is_off_only_where_the_reviewer_removed_it(row, removed):
    got = page(ALL_NO + f"""await beside("r.csv", text8({json.dumps(REPORT_WITH_NOTES + row)})); return await notes();""")
    assert got == ["" if removed else "note", "", "note", "note"]


@needs_node
def test_a_report_without_the_note_column_leaves_the_notes():
    old = "Pair number,Reasons,Final decision,Decided by\r\n" + f'1,"x; {MDM_NOTE}",No,Person\r\n'
    assert page(ALL_NO + f"""await beside("r.csv", text8({json.dumps(old)})); return await notes();""") == ["note", "", "note", "note"]


@needs_node
def test_a_note_of_a_decision_made_here_is_not_touched_and_one_added_again_stays():
    row = f'1,"x; {MDM_NOTE}",No,Person,'
    got = page(ALL_NO + f"""const data = text8({json.dumps(REPORT_WITH_NOTES + row)}); openTab("review"); press("y"); back(); press("n");
        const said = await beside("r.csv", data), out = [said, await notes()];                  // decided here
        openTab("review"); back(); press("z", {{ ctrlKey: true }}); press("z", {{ ctrlKey: true }}); out.push(await notes());        // Undo: the No of the file, as the report says
        openTab("review"); click(noteButton()); out.push(await notes()); openTab("suggestions"); click(button("Remove these labels")); out.push(await notes()); return out;""")
    every, less = ["note", "", "note", "note"], ["", "", "note", "note"]
    assert "0 entries used, 1 not used" in got[0] and got[1:] == [every, less, every, every]


@needs_node
def test_a_decision_made_here_keeps_its_origin_and_undo_brings_the_label():
    got = run("""goTo(1); press("m"); await beside("r.csv", text8("Pair number,Decided by\\r\\n1,Accepted suggestion\\r\\n2,Accepted suggestion\\r\\n"));
const out = [note(), by(1)]; press("z", { ctrlKey: true }); out.push(by(1), by(2)); return out;""")
    assert "1 entry used, 1 not used" in got[0]
    assert got[1].startswith("A person, ") and got[2:] == ["Accepted suggestion", "Accepted suggestion"]


@needs_node
def test_score_rules_from_a_report_are_left_out_of_the_thresholds():
    lines = [f"Bulk rule with score,Yes,{n}" for n in range(1, 11)] + [f"Accepted suggestion,Yes,{n}" for n in range(11, 16)]
    got = beside(lines, """tab("Thresholds"); const side = css("pr-threshold-side")[0].textContent;
const box = one(all((n) => n.reviewKey === "threshold-include")); box.checked = true; fire(box, "change"); return [side, css("pr-threshold-side")[0].textContent];""")
    assert "Based on 30 reviewed pairs: 25 already in the file, 0 by a person, 5 from accepted suggestions, 0 by bulk rules." in got[0]
    assert "Include 10 pairs decided by rules that use the score" in got[0]
    assert "Based on 40 reviewed pairs" in got[1] and "10 by bulk rules" in got[1]


@needs_node
def test_accuracy_leaves_out_what_the_report_marks():
    got = beside([f"Accepted suggestion,Yes,{n}" for n in range(1, 11)] + [f"Bulk rule,Yes,{n}" for n in range(11, 16)] + [f"Person,Yes,{n}" for n in range(16, 21)],
                 """tab("Accuracy"); const on = css("pr-accuracy")[0].textContent; const box = one(all((n) => n.reviewKey === "accuracy-file")); box.checked = false; fire(box, "change");
return [on, css("pr-accuracy")[0].textContent];""")
    assert "Compared with 25 decisions" in got[0] and "Compared with 5 decisions" in got[1]
    assert "10 accepted suggestions" in got[0] and "5 bulk-rule decisions" in got[0]


@needs_node
def test_the_labels_of_a_report_can_be_removed():
    got = beside(["Accepted suggestion,Yes,1"], """const on = by(1); tab("Suggestions"); click(button("Remove these labels")); return [on, note(), by(1), counts()];""")
    assert got[0] == "Accepted suggestion" and got[1] == "" and got[2] == "Already in the file" and "40 of 120" in got[3]


@needs_node
@pytest.mark.parametrize("name,data", [("r.csv", "Pair,Who\r\n1,Person\r\n"), ("r.csv", ""), ("r.xlsx", "not a zip"), ("r.txt", "Pair number,Decided by\r\n1,Person\r\n")])
def test_a_file_that_is_not_a_review_report_is_refused(name, data):
    got = run(f"""await beside({json.dumps(name)}, text8({json.dumps(data)})); return [note(), by(1)];""")
    assert "not a review report" in got[0] and got[1] == "Already in the file"


@needs_node
def test_a_new_file_forgets_the_report():
    got = beside(["Accepted suggestion,Yes,1"], """await again(); openTab("Suggestions"); return [note(), by(1)];""")
    assert got == ["", "Already in the file"]


@needs_node
def test_a_report_saved_again_by_a_spreadsheet_program_is_read():
    """Compressed, with shared strings, numbers as numbers and rich text: as Excel writes it."""
    import base64
    import zipfile
    shared = ["Pair number", "Decided by", "Accepted suggestion", "Bulk rule &amp; x"]
    strings = "".join(f"<si><t>{s}</t></si>" for s in shared) + "<si><r><t>Per</t></r><r><rPr><b/></rPr><t>son</t></r></si>"
    sheet = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><cols><col min="1" max="2" width="9"/></cols><sheetData>'
             '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row>'
             '<row r="2"><c r="A2"><v>1</v></c><c r="B2" s="1"/><c r="C2" t="s"><v>2</v></c></row>'
             '<row r="3"><c r="A3" t="str"><f>1+1</f><v>2</v></c><c r="C3" t="s"><v>4</v></c></row>'
             '<row r="4"><c r="A4"><v>3</v></c><c r="C4" t="s"><v>3</v></c></row></sheetData></worksheet>')
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
        z.writestr("xl/sharedStrings.xml", f"<sst>{strings}</sst>")
    got = run(f"""await beside("r.xlsx", Buffer.from("{base64.b64encode(out.getvalue()).decode()}", "base64")); return [note(), by(1), by(2), by(3)];""")
    assert "2 entries used, 1 not used" in got[0]
    assert got[1:] == ["Accepted suggestion", "A person", "Already in the file"]


@needs_node
def test_a_csv_with_semicolons_and_quotes_is_read():
    got = run("""await beside("R.CSV", text8('\\ufeff"Reasons; all";"Pair number";"Decided by"\\n"a ""b""\\nc";"1";"accepted suggestion "\\n')); return [note(), by(1)];""")
    assert "1 entry used, 0 not used" in got[0] and got[1] == "Accepted suggestion"


@needs_node
def test_accuracy_on_the_reviewed_file_can_be_exported_as_counts_only():
    got = page(MIXED + """tab("Accuracy"); click(button("Accuracy report (CSV)")); return downloads[0];""", A_REVIEWED)
    assert got[0].endswith("_accuracy.csv")
    rows = list(csv.reader(io.StringIO(got[1].lstrip("\ufeff"))))
    assert ["Agree", "114"] in [r[:2] for r in rows] and ["Suggested Yes", "48", "0", "0"] in [r[:4] for r in rows]
