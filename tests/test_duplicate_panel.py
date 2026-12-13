"""The "Possible duplicate records" panel (design section 7, build steps 8-10).

The panel module (frontend/static/duplicate-panel.js) and its wiring in
app.js run in Node with the fake DOM of tests/js/saved_profile_harness.js.
The result used is findDuplicates() on the synthetic curated file
(tests/fixtures/duplicates_curated.csv), saved as
tests/fixtures/duplicates_curated_result.json. Synthetic data only.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
PANEL = STATIC / "duplicate-panel.js"
APP = STATIC / "app.js"
INDEX = STATIC / "index.html"
CSS = STATIC / "styles.css"
HARNESS = ROOT / "tests" / "js" / "saved_profile_harness.js"
RESULT = ROOT / "tests" / "fixtures" / "duplicates_curated_result.json"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

HEADLINE = ("6 groups look like one doctor under different finalmdmids (13 rows); "
            "3 finalmdmids may join different doctors")
SAVED_NOTE = "Saved profiles keep only these counts. Profile the file again to see the groups."
CSV_ONLY = "Duplicate check works on CSV files. Save the sheet as CSV to use it."

# Collects every text under a node of the fake DOM.
WALK = """
const walk = (n, o = []) => {
  if (!n) return o;
  if (n.ownText) o.push(n.ownText);
  if (n.nodeType === 3 && n.textContent) o.push(n.textContent);
  for (const c of n.children || []) walk(c, o);
  return o;
};
const texts = (id) => walk(document.getElementById(id));
// The harness timers do not keep Node running, so wait on pending promises instead.
const settle = async () => { for (let i = 0; i < 200; i++) await Promise.resolve(); };
const find = (n, test) => {
  if (!n) return null;
  if (test(n)) return n;
  for (const c of n.children || []) { const f = find(c, test); if (f) return f; }
  return null;
};
const findAll = (n, test, o = []) => {
  if (!n) return o;
  if (test(n)) o.push(n);
  for (const c of n.children || []) findAll(c, test, o);
  return o;
};
// Runs the listeners the page added (the fake DOM stores them, it never fires them).
const fire = (n, event) => ((n && n._on && n._on[event]) || []).forEach((fn) => fn({ target: n, preventDefault() {} }));
const byText = (root, t) => find(root, (n) => n.tagName === "BUTTON" && n.textContent === t);
const startsWith = (root, t) => find(root, (n) => n.tagName === "BUTTON" && n.textContent.startsWith(t));
"""

# A large synthetic result: the curated groups copied to `groups` groups with new row numbers,
# plus long over-merge, over-50, large-group and left-out lists. Synthetic values only.
BIG = """
const big = (R, groups) => {
  const out = JSON.parse(JSON.stringify(R));
  const values = Object.values(R.details);
  let next = 100000;
  const copyRow = (rid) => { const id = next++; out.details[id] = values[id % values.length]; return id; };
  out.groups = [];
  for (let i = 0; i < groups; i++) {
    const g = R.groups[i % R.groups.length];
    const map = new Map(g.rows.map((r) => [r, copyRow(r)]));
    out.groups.push({ ...g, rows: g.rows.map((r) => map.get(r)),
      links: g.links.map((l) => ({ ...l, a: map.get(l.a) ?? l.a, b: map.get(l.b) ?? l.b })) });
  }
  const count = (f) => out.groups.filter(f).length;
  const rows = (f) => out.groups.filter(f).reduce((s, g) => s + g.rows.length, 0);
  Object.assign(out.summary, { groups, rows: rows(() => true), strong: count((g) => g.grade === "strong"),
    possible: count((g) => g.grade === "possible"), different: count((g) => g.status === "different"),
    different_rows: rows((g) => g.status === "different"), merged: count((g) => g.status === "merged"),
    merged_rows: rows((g) => g.status === "merged") });
  const om = out.overmerge;
  om.flagged = Array.from({ length: 2000 }, (_, i) => ({ ...R.overmerge.flagged[i % R.overmerge.flagged.length], id: `SYNTH-OM-${i}` }));
  om.over_limit = Array.from({ length: 500 }, (_, i) => ({ id: `SYNTH-OVER-${i}`, rows: 500 - i }));
  om.summary.flagged = 2000; om.summary.over_limit = 500;
  out.large = Array.from({ length: 300 }, () => ({ rows: Array.from({ length: 25 }, () => copyRow(0)) }));
  out.left_out.over_cap = Array.from({ length: 300 }, (_, i) => ({ kind: "mobile", value: `SYNTH-${i}`, rows: 15 }));
  return out;
};
"""


def result():
    return json.loads(RESULT.read_text(encoding="utf-8"))


def page(script, **data):
    """Runs script (the body of an async function) in the page; data as globals."""
    prefix = "".join(f"const {k} = {json.dumps(v)};\n" for k, v in data.items())
    out = subprocess.run(
        [NODE, str(HARNESS), str(STATIC)], input=json.dumps({"script": prefix + WALK + script}),
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert out.returncode == 0, out.stderr
    data = json.loads(out.stdout)
    assert data["errors"] == [], data["errors"]
    return data["value"]


def _text(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


# A small browser profile of the curated file's columns, as renderResults gets it.
def browser_profile(**extra):
    names = ["finalmdmid", "doctor_name", "mobile", "email", "pan", "pincode", "speciality", "city", "state",
             "address"]
    columns = [{"name": n, "inferred_type": "Text", "data_type": "String", "total_rows": 57, "null_count": 0,
                "null_percentage": 0.0, "blank_count": 0, "blank_percentage": 0.0, "filled_count": 57,
                "completeness_percentage": 100.0, "distinct_count": 40, "distinct_percentage": 70.0}
               for n in names]
    return {"total_rows": 57, "total_columns": len(names), "columns": columns, "profiled_in_browser": True,
            "delimiter": "Comma (,)", "delimiter_character": ",", **extra}


# --------------------------------------------------------------- the page

def test_scripts_load_before_app_js():
    html = _text(INDEX)
    order = [m.group(1) for m in re.finditer(r'<script[^>]*src="/static/([^"]+)"[^>]*\bdefer\b', html)]
    assert "duplicate-rules.js" in order and "duplicate-panel.js" in order
    assert order.index("duplicate-rules.js") < order.index("duplicate-panel.js") < order.index("app.js")


def test_panel_markup_follows_the_relationships_panel():
    html = _text(INDEX)
    rel, dup, grid = html.index('id="relPanel"'), html.index('id="dupPanel"'), html.index('class="content-grid"')
    assert rel < dup < grid
    section = re.search(r'<section[^>]*id="dupPanel"[^>]*>(.*?)</section>', html, re.S)
    assert section and "hidden" in section.group(0).split(">")[0]
    for part in ['id="dupNote"', 'id="dupHeadline"', 'id="dupDetails"', "POSSIBLE DUPLICATE RECORDS"]:
        assert part in section.group(1), part


def test_panel_js_is_ascii_without_ellipsis():
    text = PANEL.read_text(encoding="utf-8")
    assert all(ord(ch) < 128 for ch in text)
    assert "\\u2026" not in text and "text-overflow" not in text


def test_app_js_never_starts_the_check_on_its_own():
    app = _text(APP)
    # findDuplicates is called only inside runDuplicateCheck, which only the button calls.
    calls = [m.start() for m in re.finditer(r"\bfindDuplicates\(", app)]
    assert len(calls) == 1
    run = app.index("async function runDuplicateCheck(")
    end = app.index("\n}\n", run)
    assert run < calls[0] < end
    callers = [m.start() for m in re.finditer(r"\brunDuplicateCheck\(", app)]
    # The definition, plus the handler given to the panel ("Find duplicates" / "Find duplicates again").
    assert len(callers) == 2
    render = app.index("function renderResults(")
    render_end = app.index("\n}\n", render)
    assert "runDuplicateCheck" not in app[render:render_end]


# --------------------------------------------------------------- helpers

@needs_node
def test_counts_only_keeps_the_curated_totals_and_no_values():
    value = page("return OpenProfileDuplicatePanel.countsOnly(R);", R=result())
    assert value["id_column"] == "finalmdmid"
    assert (value["groups"], value["grouped_rows"], value["strong"], value["possible"]) == (9, 19, 6, 3)
    assert (value["different"], value["different_rows"], value["merged"], value["merged_rows"]) == (6, 13, 3, 6)
    # PAN conflicts count distinct PANs and their rows, not pairs.
    assert (value["pan_conflict_pans"], value["pan_conflict_rows"], value["shared_contact"], value["weak"]) == (1, 2, 2, 1)
    assert "pan_conflict" not in value
    assert value["overmerge"] == {"checked": 6, "flagged": 3, "strong": 3, "possible": 0, "rows": 7,
                                  "over_limit": 0, "not_confirmed": 1}
    assert value["rows"] == 57
    assert set(value["columns_used"]) >= {"doctor_name", "mobile", "email", "pan", "pincode"}
    # Nothing from the rows: no name, mobile, PAN or ID value.
    text = json.dumps(value)
    for rid, row in result()["details"].items():
        for column, cell in row.items():
            if cell and len(str(cell)) > 3 and column not in ("state", "city", "speciality"):
                assert str(cell) not in text, column


@needs_node
def test_headline_tiles_and_export_line():
    value = page("""
      const P = OpenProfileDuplicatePanel, c = P.countsOnly(R);
      const noId = { ...c, id_column: null, overmerge: null };
      const one = { ...c, different: 1, different_rows: 2, overmerge: { ...c.overmerge, flagged: 1 } };
      return { head: P.headline(c), line: P.exportLine(c), tiles: P.tiles(c), noId: P.headline(noId),
               none: P.headline({ ...noId, groups: 0 }), one: P.headline(one), noIdLine: P.exportLine(noId) };
    """, R=result())
    assert value["head"] == HEADLINE
    assert value["line"] == "Duplicates: 6 groups under different finalmdmids, 13 rows; 3 possible over-merges"
    assert value["noId"] == "9 groups of rows may be the same doctor (19 rows)"
    assert value["none"] == "No rows look like the same doctor"
    assert value["one"] == ("1 group looks like one doctor under different finalmdmids (2 rows); "
                            "1 finalmdmid may join different doctors")
    assert value["noIdLine"] == "Duplicates: 9 groups, 19 rows"
    tiles = {t["value"]: t for t in value["tiles"]}
    assert tiles["6 groups"]["finding"] and tiles["6 groups"]["label"] == "under different finalmdmids (13 rows)"
    assert tiles["3 finalmdmids"]["label"] == "possible over-merges (7 rows)"
    assert not tiles["3 groups"]["finding"]
    assert tiles["1 PAN"]["label"] == "on different names (2 rows, not grouped)"


@needs_node
def test_failure_messages_keep_the_profile():
    value = page("""
      const P = OpenProfileDuplicatePanel;
      return [P.failureMessage(new Error("Out of memory: cannot allocate")), P.failureMessage("bad column")];
    """)
    assert value[0].startswith("The browser ran out of memory during the duplicate check.")
    assert "The profile above is unchanged." in value[0]
    assert value[1] == "The duplicate check failed: bad column. The profile above is unchanged."


@needs_node
def test_parse_sample_reads_quotes_newlines_and_drops_a_cut_record():
    value = page("""
      const P = OpenProfileDuplicatePanel;
      return [P.parseSample(T, ","), P.sampleColumns("a;b\\n1;2\\n", ";", ["A", "B"]),
              P.parseSample("a|b\\n1|2", "|")];
    """, T='\ufeffid,name,note\r\n1,"Rao, K","said ""hi"""\r\n2,"two\nlines",x\r\n3,"cut')
    assert value[0]["header"] == ["id", "name", "note"]
    assert value[0]["rows"] == [["1", "Rao, K", 'said "hi"'], ["2", "two\nlines", "x"]]
    assert value[1] == [{"name": "A", "values": ["1"]}, {"name": "B", "values": ["2"]}]
    assert value[2]["rows"] == [["1", "2"]]


@needs_node
def test_duplicates_sheet_lists_rows_and_counts_ids_over_the_limit():
    data = result()
    data["overmerge"]["over_limit"] = [{"id": "SYNTH-OVER-1", "rows": 61}]
    data["overmerge"]["summary"]["over_limit"] = 1
    value = page("""
      const sheets = OpenProfileDuplicatePanel.duplicateSheets(R, "duplicates_curated.csv", "2026-12-12 10:00",
        { includeMerged: true });
      return sheets.map((s) => ({ name: s.name, rows: s.rows.length,
        cells: s.rows.flat().map((c) => (c && typeof c === "object" ? String(c.value) : String(c))) }));
    """, R=data)
    assert [s["name"] for s in value] == ["Summary", "Groups", "Over-merges", "PAN conflicts"]
    assert value[1]["rows"] == 1 + 19
    assert value[2]["rows"] == 1 + 7
    assert value[3]["rows"] == 1 + 2
    summary = value[0]["cells"]
    assert HEADLINE in summary and "How matches are graded" in summary
    assert "finalmdmids over 50 rows (not compared)" in summary
    assert "Same PAN on different names (PANs, not grouped)" in summary
    assert "Rows with those PANs" in summary
    assert all("SYNTH-OVER-1" not in c for s in value for c in s["cells"])


SHEET_CELLS = """
const P = OpenProfileDuplicatePanel;
const cells = (sheets) => sheets.map((s) => s.rows.map((r) => r.map((c) => (c && typeof c === "object" ? c.value : c))));
"""


def summary_of(sheet):
    return {r[0]: r[1] for r in sheet if len(r) > 1}


@needs_node
def test_sheet_leaves_out_groups_already_under_one_id_unless_asked():
    value = page(SHEET_CELLS + """
      return { def: cells(P.duplicateSheets(R, "d.csv")), all: cells(P.duplicateSheets(R, "d.csv", null, { includeMerged: true })),
               rowsDef: P.sheetRowCount(R), rowsAll: P.sheetRowCount(R, { includeMerged: true }), cap: P.SHEET_LIMIT };
    """, R=result())
    assert value["cap"] == 20000
    groups = value["def"][1]
    assert len(groups) == 1 + 13
    assert {r[2] for r in groups[1:]} == {"different finalmdmids"}
    assert len(value["all"][1]) == 1 + 19
    assert summary_of(value["def"][0])["Groups listed on the Groups sheet"] == \
        "6 of 9 (groups already under one finalmdmid left out)"
    assert summary_of(value["all"][0])["Groups listed on the Groups sheet"] == "9 of 9"
    assert summary_of(value["def"][0])["PANs listed on the PAN conflicts sheet"] == "1 of 1"
    assert value["rowsDef"] < value["rowsAll"]


@needs_node
def test_groups_already_under_one_id_beyond_the_examples_are_counted_and_a_switch_lists_them():
    data = result()
    data["summary"]["merged"] += 77
    data["summary"]["groups"] += 77
    value = page(SHEET_CELLS + """
      const runs = [];
      const parts = { panel: document.getElementById("dupPanel"), note: document.getElementById("dupNote"),
        headline: document.getElementById("dupHeadline"), details: document.getElementById("dupDetails") };
      const info = { columns: ["finalmdmid"], detected: { roles: R.settings.roles }, idChoice: { suggested: "finalmdmid", why: "" } };
      P.renderResult(document, parts, R, info, { run(next) { runs.push(next); }, download() {} });
      const d = parts.details;
      const note = () => walk(d).filter((t) => t.includes("more groups already under one"));
      const out = { different: note() };
      fire(startsWith(d, "Already merged ("), "click");
      out.merged = note();
      const label = find(d, (n) => n.tagName === "LABEL" && n.textContent === "Show all groups already under one ID");
      const tick = label.children[0];
      out.checked = tick.checked;
      tick.checked = true;
      fire(byText(d, "Find duplicates again"), "click");
      out.runs = runs.map((r) => r.merged);
      out.def = cells(P.duplicateSheets(R, "d.csv"));
      out.all = cells(P.duplicateSheets(R, "d.csv", null, { includeMerged: true }));
      return out;
    """, R=data)
    assert value["different"] == []
    assert value["merged"] == ["77 more groups already under one finalmdmid are counted but not listed. To list them all, "
                               "tick \"Show all groups already under one ID\" under Columns used and find duplicates again."]
    assert value["checked"] is False
    assert value["runs"] == [True]
    assert summary_of(value["def"][0])["Groups listed on the Groups sheet"] == \
        "6 of 86 (groups already under one finalmdmid left out)"
    assert summary_of(value["all"][0])["Groups listed on the Groups sheet"] == \
        "9 of 86 (only the first 50 groups already under one finalmdmid; tick \"Show all groups already " \
        "under one ID\" under Columns used to list them all)"


@needs_node
def test_sheet_caps_groups_over_merges_and_pans_different_and_strong_first():
    data = result()
    base = data["groups"]
    data["groups"] = [dict(base[k % len(base)], id=k) for k in range(30)]   # 11 different strong, 10 possible, 9 merged
    data["pan_conflicts"] = [{"rows": [41, 42, 43], "pairs": 3}, {"rows": [41, 42], "pairs": 1}, {"rows": [43, 44], "pairs": 1}]
    flagged = data["overmerge"]["flagged"]
    data["overmerge"]["flagged"] = [dict(flagged[0], id="F9999", grade="possible")] + flagged   # a possible one first
    value = page(SHEET_CELLS + """
      const sheets = P.duplicateSheets(R, "d.csv", null, { includeMerged: true, cap: 15 });
      return { sheets: cells(P.duplicateSheets(R, "d.csv", null, { includeMerged: true, cap: 15 })),
               two: cells(P.duplicateSheets(R, "d.csv", null, { cap: 2 })) };
    """, R=data)
    groups = value["sheets"][1][1:]
    listed = {}
    for r in groups:
        listed.setdefault(r[0], (r[2], r[1]))
    assert len(listed) == 15
    assert list(listed.values()) == [("different finalmdmids", "strong")] * 11 + [("different finalmdmids", "possible")] * 4
    assert list(listed) == list(range(1, 16))
    assert summary_of(value["sheets"][0])["Groups listed on the Groups sheet"] == \
        "15 of 30 (first 15: different finalmdmids first, strong first)"
    two = value["two"]
    assert summary_of(two[0])["Groups listed on the Groups sheet"] == \
        "2 of 30 (groups already under one finalmdmid left out; first 2: different finalmdmids first, strong first)"
    assert {r[1] for r in two[2][1:]} == {"strong"}
    assert len({r[0] for r in two[2][1:]}) == 2
    assert summary_of(two[0])["Over-merges listed on the Over-merges sheet"] == "2 of 4 (first 2: strong first)"
    assert [r[0] for r in two[3][1:]] == [1, 1, 1, 2, 2]
    assert summary_of(two[0])["PANs listed on the PAN conflicts sheet"] == "2 of 3 (first 2: most rows first)"


@needs_node
def test_download_box_offers_groups_already_under_one_id_off_by_default():
    value = page("""
      const P = OpenProfileDuplicatePanel, calls = [];
      const parts = { panel: document.getElementById("dupPanel"), note: document.getElementById("dupNote"),
        headline: document.getElementById("dupHeadline"), details: document.getElementById("dupDetails") };
      const info = { columns: ["finalmdmid"], detected: { roles: R.settings.roles }, idChoice: { suggested: "finalmdmid", why: "" } };
      P.renderResult(document, parts, R, info, { run() {}, download(options) { calls.push(options); } });
      const box = find(parts.details, (n) => n.classList && n.classList.contains("dup-confirm"));
      const tick = find(box, (n) => n.tagName === "INPUT" && n.type === "checkbox");
      const warn = () => find(box, (n) => n.classList && n.classList.contains("warn")).textContent;
      const out = { label: walk(box).filter((t) => t.startsWith("Include")), checked: tick.checked, warn: warn() };
      fire(byText(box, "Download"), "click");
      tick.checked = true; fire(tick, "change");
      out.warnAll = warn();
      fire(byText(box, "Download"), "click");
      out.calls = calls;
      out.rows = [P.sheetRowCount(R), P.sheetRowCount(R, { includeMerged: true })];
      return out;
    """, R=result())
    assert value["label"] == ["Include groups already under one finalmdmid"]
    assert value["checked"] is False
    assert value["warn"].startswith(f"The sheet lists {value['rows'][0]} rows")
    assert value["warnAll"].startswith(f"The sheet lists {value['rows'][1]} rows")
    assert value["calls"] == [{"includeMerged": False}, {"includeMerged": True}]


@needs_node
def test_example_lists_say_how_many_more_are_counted_and_full_lists_page():
    data = result()
    pair = data["lists"]["weak"][0]
    data["lists"]["weak"] = [dict(pair, grouped=False)] * 50
    data["lists"]["shared_contact"] = [dict(data["lists"]["shared_contact"][0], grouped=False)] * 120
    data["list_totals"] = {"weak": 400, "shared_contact": 120, "spec_lowered": 1, "diff_pan": 2}
    value = page("""
      const P = OpenProfileDuplicatePanel;
      const parts = { panel: document.getElementById("dupPanel"), note: document.getElementById("dupNote"),
        headline: document.getElementById("dupHeadline"), details: document.getElementById("dupDetails") };
      const info = { columns: ["finalmdmid"], detected: { roles: R.settings.roles }, idChoice: { suggested: "finalmdmid", why: "" } };
      P.renderResult(document, parts, R, info, { run() {}, download() {} });
      const d = parts.details;
      const lists = findAll(d, (n) => n.tagName === "DETAILS" && n.classList && n.classList.contains("rel-tendencies"));
      const block = (start) => lists.find((n) => n.children[0].textContent.startsWith(start));
      const weak = block("Same name and PIN only"), shared = block("Share a contact");
      return { weakTitle: weak.children[0].textContent, weakTexts: walk(weak),
               weakLines: findAll(weak, (n) => n.tagName === "B").length,
               sharedTitle: shared.children[0].textContent, sharedButtons: findAll(shared, (n) => n.tagName === "BUTTON").map((b) => b.textContent) };
    """, R=data)
    assert value["weakTitle"] == "Same name and PIN only, nothing else to confirm (400 pairs)"
    assert value["weakLines"] == 50
    assert ("350 more are counted but not listed. To list them all, switch on this grouping under Columns used "
            "and find duplicates again.") in value["weakTexts"]
    assert not any("in the duplicates sheet" in t for t in value["weakTexts"])
    assert value["sharedTitle"] == "Share a contact, but the names differ: may be family or colleagues (120 pairs)"
    assert "Show 50 more pairs (50 of 120 shown)" in value["sharedButtons"]


@needs_node
def test_one_pan_on_three_rows_is_one_conflict_in_tiles_list_and_sheet():
    data = result()
    rids = sorted(int(r) for r in data["details"])[:3]
    data["pan_conflicts"] = [{"rows": rids, "pairs": 3}]
    data["counts"].update({"pan_conflict_pans": 1, "pan_conflict_rows": 3, "pan_conflict_pairs": 3})
    value = page("""
      const P = OpenProfileDuplicatePanel;
      const parts = { panel: document.getElementById("dupPanel"), note: document.getElementById("dupNote"),
        headline: document.getElementById("dupHeadline"), details: document.getElementById("dupDetails") };
      const info = { columns: ["finalmdmid"], detected: { roles: R.settings.roles }, idChoice: { suggested: "finalmdmid", why: "" } };
      P.renderResult(document, parts, R, info, { run() {}, download() {} });
      const sheet = P.duplicateSheets(R, "d.csv").find((s) => s.name === "PAN conflicts");
      return { tiles: P.tiles(P.countsOnly(R)), texts: walk(parts.details), rows: sheet.rows.length,
               header: sheet.rows[0].map((c) => c.value), first: sheet.rows.slice(1).map((r) => r[0]),
               sheetRows: P.sheetRowCount({ ...R, groups: [], overmerge: null }) };
    """, R=data)
    tiles = {t["value"]: t["label"] for t in value["tiles"]}
    assert tiles["1 PAN"] == "on different names (3 rows, not grouped)"
    title = "Same PAN on different names: one of the PANs is probably wrong (1 PAN, 3 rows, not grouped)"
    assert title in value["texts"]
    assert any(t.startswith(f", rows {rids[0]}, {rids[1]} and {rids[2]}") for t in value["texts"])
    assert value["header"][0] == "PAN" and value["rows"] == 1 + 3 and value["first"] == [1, 1, 1]
    assert value["sheetRows"] == 3


# --------------------------------------------------------------- the views

@needs_node
def test_result_view_shows_groups_lists_overmerges_and_grading():
    value = page("""
      const P = OpenProfileDuplicatePanel;
      const parts = { panel: document.getElementById("dupPanel"), note: document.getElementById("dupNote"),
        headline: document.getElementById("dupHeadline"), details: document.getElementById("dupDetails") };
      const info = { columns: ["finalmdmid", "doctor_name", "mobile"], detected: { roles: R.settings.roles },
        idChoice: { suggested: "finalmdmid", why: "" } };
      P.renderResult(document, parts, R, info, { run() {}, download() {} });
      return { texts: walk(parts.panel).concat(walk(parts.note), walk(parts.headline), walk(parts.details)),
               hidden: parts.panel.classList.contains("hidden"), issue: parts.headline.classList.contains("has-issue") };
    """, R=result())
    texts = value["texts"]
    joined = " | ".join(texts)
    assert not value["hidden"] and value["issue"]
    assert HEADLINE in texts
    assert "POSSIBLE OVER-MERGES" in texts
    assert "1 finalmdmid: not enough data to confirm (2 rows), not counted as over-merges" in texts
    assert "Over-merge graded possible" in texts
    assert "How matches are graded" in texts
    assert "Similar name (Jaro-Winkler of the cleaned, sorted names)" in texts
    assert "Download duplicates sheet" in texts and "Columns used" in texts
    assert "Different finalmdmids (6)" in texts and "Strong only" in texts
    assert "Values are shown only in this browser; the file was not uploaded." in joined
    assert "57 rows checked in 0.5 s" in joined
    assert "Same PAN on different names" in joined
    assert "appears on 12 rows (over 10)" in joined


@needs_node
def test_a_large_result_renders_a_page_at_a_time_and_filters_use_every_group():
    value = page(BIG + """
      const P = OpenProfileDuplicatePanel;
      const B = big(R, 35000);
      const parts = { panel: document.getElementById("dupPanel"), note: document.getElementById("dupNote"),
        headline: document.getElementById("dupHeadline"), details: document.getElementById("dupDetails") };
      const info = { columns: ["finalmdmid"], detected: { roles: B.settings.roles }, idChoice: { suggested: "finalmdmid", why: "" } };
      P.renderResult(document, parts, B, info, { run() {}, download() {} });
      const d = parts.details;
      const nodes = findAll(d, () => true).length;
      const groupList = () => find(d, (n) => n.classList && n.classList.contains("dup-groups")).children[0].children[0].children.length;
      const moreText = () => find(find(d, (n) => n.classList && n.classList.contains("dup-groups")), (n) => n.tagName === "BUTTON").textContent;
      const out = { nodes, first: groupList(), firstMore: moreText(), S: B.summary,
        strongDifferent: B.groups.filter((g) => g.status === "different" && g.grade === "strong").length };
      fire(startsWith(find(d, (n) => n.classList && n.classList.contains("dup-groups")), "Show 50 more groups"), "click");
      out.second = groupList();
      fire(startsWith(d, "All ("), "click");
      out.all = [groupList(), moreText()];
      fire(byText(d, "Strong only"), "click");
      out.strongAll = moreText();
      fire(startsWith(d, "Different finalmdmids"), "click");
      out.strongDifferentMore = moreText();
      out.labels = findAll(d, (n) => n.tagName === "BUTTON").map((b) => b.textContent);
      out.cluster = findAll(d, (n) => n.classList && n.classList.contains("dup-cluster")).length;
      out.leftOut = walk(d).filter((t) => t.startsWith(" appears on 15 rows")).length;
      out.overLimit = walk(d).filter((t) => t.startsWith("SYNTH-OVER-")).length;
      out.tableRows = findAll(d, (n) => n.tagName === "TR").length;
      return out;
    """, R=result())
    s = value["S"]
    # The first page only, and nothing near the 35,000 groups.
    assert value["first"] == 50 and value["second"] == 100
    assert value["nodes"] < 15000, value["nodes"]
    assert value["tableRows"] < 1000, value["tableRows"]
    # Filters and counts use the full result.
    assert f"Different finalmdmids ({s['different']:,})" in value["labels"]
    assert f"All ({s['groups']:,})" in value["labels"]
    assert value["firstMore"] == f"Show 50 more groups (50 of {s['different']:,} shown)"
    assert value["all"] == [50, f"Show 50 more groups (50 of {s['groups']:,} shown)"]
    assert value["strongAll"] == f"Show 50 more groups (50 of {s['strong']:,} shown)"
    assert value["strongDifferentMore"] == f"Show 50 more groups (50 of {value['strongDifferent']:,} shown)"
    # Long lists: 50 at a time too.
    assert value["leftOut"] == 50
    assert value["overLimit"] == 50
    assert "Show 50 more finalmdmids (50 of 500 shown)" in value["labels"]
    assert "Show 50 more large groups (50 of 300 shown)" in value["labels"]
    assert "Show 50 more values (50 of 300 shown)" in value["labels"]


@needs_node
def test_saved_and_excel_views():
    value = page("""
      const P = OpenProfileDuplicatePanel, c = P.countsOnly(R);
      const parts = (p) => ({ panel: document.getElementById(p + "Panel"), note: document.getElementById(p + "Note"),
        headline: document.getElementById(p + "Headline"), details: document.getElementById(p + "Details") });
      const a = parts("a"), b = parts("b"), x = parts("x");
      P.renderSaved(document, a, c);
      P.renderSaved(document, b, null);
      P.renderExcel(document, x);
      const all = (p) => [p.note, p.headline, p.details].flatMap((n) => walk(n));
      return { saved: all(a), notRun: all(b), excel: all(x), buttons: [a, b, x].map((p) =>
        Boolean(find(p.details, (n) => n.tagName === "BUTTON"))) };
    """, R=result())
    assert SAVED_NOTE in value["saved"] and HEADLINE in value["saved"]
    assert "from the saved profile \u00b7 compared against finalmdmid" in value["saved"]
    assert any("not run before this profile was saved" in t for t in value["notRun"])
    assert value["excel"] == [CSV_ONLY]
    assert value["buttons"] == [False, False, False]


# --------------------------------------------------------------- app.js wiring

@needs_node
def test_a_browser_csv_profile_shows_the_button_and_does_not_run():
    value = page("""
      let runs = 0;
      loadDuplicateEngine = async () => { runs += 1; return { findDuplicates: async () => ({}), cancel: async () => {} }; };
      state.file = { name: "doctors.csv", size: 100, slice: () => ({ text: async () => "finalmdmid,doctor_name\\n" }) };
      state.fileType = "csv";
      rememberDuplicateSource(state.file, ",");
      renderResults(P, "doctors.csv");
      await settle();
      const button = find(document.getElementById("dupDetails"), (n) => n.id === "dupFindButton");
      return { runs, button: button ? button.textContent : null, texts: texts("dupHeadline").concat(texts("dupNote")),
               hidden: document.getElementById("dupPanel").classList.contains("hidden") };
    """, P=browser_profile())
    assert value["runs"] == 0
    assert value["button"] == "Find duplicates"
    assert not value["hidden"]
    assert "not run yet" in value["texts"]


@needs_node
def test_run_success_keeps_counts_in_the_profile():
    value = page("""
      let cancelled = 0, statuses = [];
      loadDuplicateEngine = async () => ({
        findDuplicates: async (file, delimiter, settings, onStatus) => { onStatus("Grading and grouping"); return R; },
        cancel: async () => { cancelled += 1; } });
      state.fileType = "csv";
      rememberDuplicateSource({ name: "doctors.csv", size: 100 }, ",");
      renderResults(P, "doctors.csv");
      const before = state.profile;
      await runDuplicateCheck(R.settings);
      return { same: before === state.profile, counts: state.profile.duplicate_check,
               columns: state.profile.columns.length, texts: texts("dupHeadline"), cancelled };
    """, P=browser_profile(), R=result())
    assert value["same"] and value["columns"] == 10
    assert value["counts"]["different"] == 6 and value["counts"]["overmerge"]["flagged"] == 3
    assert HEADLINE in value["texts"]
    assert value["cancelled"] == 0


@needs_node
@pytest.mark.parametrize("error,expected", [
    ("Out of memory", "The browser ran out of memory during the duplicate check."),
    ("Binder Error: column not found", "The duplicate check failed: Binder Error: column not found."),
])
def test_run_failure_shows_a_message_and_keeps_the_profile(error, expected):
    value = page("""
      loadDuplicateEngine = async () => ({ findDuplicates: async () => { throw new Error(E); }, cancel: async () => {} });
      state.fileType = "csv";
      rememberDuplicateSource({ name: "doctors.csv", size: 100, slice: () => ({ text: async () => "" }) }, ",");
      renderResults(P, "doctors.csv");
      const before = JSON.stringify(state.profile);
      await runDuplicateCheck({ roles: { name: "doctor_name", mobile: "mobile" }, id: "finalmdmid" });
      return { same: before === JSON.stringify(state.profile), texts: texts("dupDetails"),
               button: Boolean(find(document.getElementById("dupDetails"), (n) => n.id === "dupFindButton")),
               main: document.getElementById("totalRows").textContent };
    """, P=browser_profile(), E=error)
    assert value["same"]
    assert any(expected in t and "The profile above is unchanged." in t for t in value["texts"])
    assert value["button"]
    assert value["main"] == "57"


@needs_node
def test_cancel_stops_the_engine_and_returns_to_the_start():
    value = page("""
      let cancelled = 0;
      loadDuplicateEngine = async () => ({ findDuplicates: () => new Promise(() => {}),
        cancel: async () => { cancelled += 1; } });
      state.fileType = "csv";
      rememberDuplicateSource({ name: "doctors.csv", size: 100, slice: () => ({ text: async () => "" }) }, ",");
      renderResults(P, "doctors.csv");
      const running = runDuplicateCheck({ roles: { name: "doctor_name", mobile: "mobile" }, id: null });
      await settle();
      const during = texts("dupDetails");
      await cancelDuplicateRun();
      await running;
      return { cancelled, during, after: texts("dupDetails"), counts: state.profile.duplicate_check || null };
    """, P=browser_profile())
    assert value["cancelled"] == 1
    assert "Cancel" in value["during"]
    assert any("Cancelled" in t for t in value["after"])
    assert value["counts"] is None


@needs_node
def test_excel_profile_shows_the_csv_only_message():
    value = page("""
      state.fileType = "xlsx";
      renderResults({ ...P, profiled_in_browser: false }, "doctors.xlsx");
      return { texts: texts("dupDetails"), hidden: document.getElementById("dupPanel").classList.contains("hidden") };
    """, P=browser_profile())
    assert value["texts"] == [CSV_ONLY]
    assert not value["hidden"]


# --------------------------------------------------------------- the profile export

@needs_node
def test_profile_export_has_the_duplicates_line():
    value = page("""
      const c = OpenProfileDuplicatePanel.countsOnly(R);
      const sheet = OpenProfileExport.sheet({ ...P, duplicate_check: c }, "doctors.csv", { generatedAt: "x" });
      return sheet.rows.flat().map((v) => (v && typeof v === "object" ? String(v.value) : String(v)));
    """, P=browser_profile(), R=result())
    assert any("Duplicates: 6 groups under different finalmdmids, 13 rows; 3 possible over-merges" in c
               for c in value)


# --------------------------------------------------------------- styles

def _blocks(selector):
    css = re.sub(r"/\*.*?\*/", "", _text(CSS), flags=re.S)
    return [m.group(1) for m in re.finditer(r"(?:^|\n|,\s*)" + re.escape(selector) + r"\s*\{([^{}]*)\}", css)]


def _tokens(theme):
    from test_ui_contrast import tokens
    return tokens(theme)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("selector", [".dup-count.is-finding", ".grade-strong", ".grade-possible", ".grade-check",
                                      ".mdm-tag", ".mdm-tag.is-merged", ".key-repeats td.match",
                                      ".dup-filter button[aria-pressed=\"true\"]"])
def test_duplicate_badges_meet_aa(theme, selector):
    from test_ui_contrast import AA_TEXT, contrast
    body = " ".join(_blocks(selector))
    colour = re.search(r"(?<![-\w])color\s*:\s*var\((--[\w-]+)\)", body)
    background = re.search(r"background\s*:\s*var\((--[\w-]+)\)", body)
    assert colour and background, selector
    t = _tokens(theme)
    ratio = contrast(t[colour.group(1)], t[background.group(1)])
    assert ratio >= AA_TEXT, f"{theme}: {selector} {colour.group(1)} on {background.group(1)} = {ratio:.2f}"


def test_duplicate_layout_wraps_at_narrow_widths():
    counts = " ".join(_blocks(".dup-counts"))
    assert "grid-template-columns" in counts and "minmax(" in counts and "auto-fit" in counts
    for selector in [".dup-toolbar", ".dup-filter", ".dup-cluster > summary"]:
        assert "flex-wrap: wrap" in " ".join(_blocks(selector)), selector
    # Wide tables scroll inside the panel instead of widening the page.
    assert "overflow-x: auto" in " ".join(_blocks(".key-repeats"))
    assert "overflow-wrap: anywhere" in " ".join(_blocks(".dup-why"))
