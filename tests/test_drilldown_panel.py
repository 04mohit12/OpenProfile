"""The drill-down panel: the values behind a count in the inspector (design-drilldown.md, build step 6).

The panel module (frontend/static/drilldown-panel.js) and its wiring in app.js run
in Node with the fake DOM of tests/js/saved_profile_harness.js. The drill-down
engine is replaced by a stub returning a synthetic result, so no file is read.
Synthetic values only.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
PANEL = STATIC / "drilldown-panel.js"
APP = STATIC / "app.js"
INDEX = STATIC / "index.html"
CSS = STATIC / "styles.css"
HARNESS = ROOT / "tests" / "js" / "saved_profile_harness.js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

WALK = """
const walk = (n, o = []) => {
  if (!n) return o;
  if (n.ownText) o.push(n.ownText);
  if (n.nodeType === 3 && n.textContent) o.push(n.textContent);
  for (const c of n.children || []) walk(c, o);
  return o;
};
const texts = (id) => walk(document.getElementById(id));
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
const fire = (n, event) => ((n && n._on && n._on[event]) || []).forEach((fn) => fn({ target: n, preventDefault() {} }));
const byText = (root, t) => find(root, (n) => n.tagName === "BUTTON" && n.textContent === t);
// The count buttons in one inspector list, by the label of their row.
const countIn = (listId, label) => {
  const rows = findAll(document.getElementById(listId), (n) => (n.classList && n.classList.contains("check-row")) ||
    (n.classList && n.classList.contains("top-value-row")));
  for (const row of rows) {
    if (row.children[0] && row.children[0].textContent === label) {
      return find(row, (n) => n.tagName === "BUTTON" && n.classList.contains("dd-count"));
    }
  }
  return null;
};
const panelTexts = () => texts("ddPanel");
"""


def column(**extra):
    """A synthetic text column as the profile has it."""
    base = {
        "name": "doctor_name", "inferred_type": "Text", "data_type": "String", "total_rows": 10,
        "null_count": 0, "blank_count": 0, "filled_count": 10, "completeness_percentage": 100.0,
        "distinct_count": 8, "text_checked_count": 10, "leading_trailing_space_count": 3,
        "double_space_count": 0, "non_ascii_count": 0, "placeholder_count": 2,
        "placeholder_values": [{"value": "NA", "count": 2}], "special_character_count": 1,
        "contains_digit_count": 0, "uppercase_count": 4, "lowercase_count": 1, "mixed_case_count": 5,
        "line_break_count": 0, "non_breaking_space_count": 0, "zero_width_count": 0,
        "character_class_counts": {"numeric": 0, "alphabetic": 9, "alphanumeric": 0, "other": 1},
        "top_patterns": [{"pattern": "Aaaa", "count": 6, "percentage": 60.0}],
        "distinct_pattern_count": 3,
        "main_pattern": {"pattern": "Aaaa", "percentage": 60.0, "other_count": 4, "other_patterns": 2},
        "length_distribution": [{"length": 4, "count": 6, "percentage": 60.0}], "distinct_length_count": 3,
    }
    base.update(extra)
    return base


def profile(**extra):
    cols = [column(), column(name="city", leading_trailing_space_count=1)]
    return {"total_rows": 10, "total_columns": 2, "columns": cols, "profiled_in_browser": True,
            "delimiter": "Comma (,)", "delimiter_character": ",", **extra}


def result(name="doctor_name", rows=10, **items):
    """A drill-down result as drillColumn returns it."""
    base = {
        "leading_trailing_space": {"count": 3, "distinct": 2, "values": [
            {"value": " Ravi", "count": 2}, {"value": "Asha  ", "count": 1}]},
        "placeholder": {"count": 2, "distinct": 1, "values": [{"value": "NA", "count": 2, "placeholder": True}]},
        "special_character": {"count": 1, "distinct": 1, "values": [{"value": "Dr. K", "count": 1}]},
        "case:upper": {"count": 4, "distinct": 2, "values": [{"value": "RAVI", "count": 3}, {"value": "NA", "count": 1}]},
        "pattern:Aaaa": {"count": 6, "distinct": 3, "values": [{"value": "Ravi", "count": 4}, {"value": "Asha", "count": 2}]},
        "not_main_pattern": {"count": 4, "distinct": 3, "values": [
            {"value": "RAVI", "count": 2, "pattern": "AAAA"}, {"value": "x" * 200, "count": 1, "truncated": True}]},
        "length:4": {"count": 6, "distinct": 2, "values": [{"value": "Ravi", "count": 4}]},
    }
    base.update(items)
    return {"column": name, "rows": rows, "limit": 20, "seconds": 0.1, "items": base}


def page(script, **data):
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


# A browser profile on screen with a stub engine; `calls` counts drillColumn calls.
BROWSER = """
  let calls = [], cancelled = 0;
  loadDrillEngine = async () => ({
    drillColumn: async (file, delimiter, raw, onStatus) => { calls.push([file.name, delimiter, raw.name]);
      onStatus("Reading the file"); return R; },
    cancel: async () => { cancelled += 1; } });
  state.fileType = "csv";
  state.file = { name: "doctors.csv", size: 2048 };
  rememberDuplicateSource(state.file, ",");
  renderResults(P, "doctors.csv");
  showColumnDetails(state.columns[0]);
"""


# --------------------------------------------------------------- the page

def test_scripts_load_before_app_js():
    html = _text(INDEX)
    order = [m.group(1) for m in re.finditer(r'<script[^>]*src="/static/([^"]+)"[^>]*\bdefer\b', html)]
    assert "drilldown-panel.js" in order
    assert order.index("value-display.js") < order.index("drilldown-panel.js") < order.index("app.js")


def test_panel_host_is_in_the_inspector():
    html = _text(INDEX)
    content = html[html.index('id="detailsContent"'):]
    host = re.search(r'<div[^>]*id="ddPanel"[^>]*>', content)
    assert host and "hidden" in host.group(0) and 'aria-live="polite"' in host.group(0)


def test_panel_js_is_ascii_without_ellipsis():
    text = PANEL.read_text(encoding="utf-8")
    assert all(ord(ch) < 128 for ch in text)
    assert "\\u2026" not in text and "text-overflow" not in text and "..." not in text


def test_panel_never_uses_browser_storage():
    for path in (PANEL, APP):
        text = _text(path)
        if path == APP:
            # app.js keeps saved profiles in localStorage; the drill-down code must not touch it.
            start = text.index("// ---- Drill-down")
            text = text[start:text.index("// ---- End of drill-down")]
        for word in ("localStorage", "sessionStorage", "indexedDB", "navigator.storage"):
            assert word not in text, (path.name, word)


# --------------------------------------------------------------- counts become buttons

@needs_node
def test_counts_open_the_panel_and_keep_their_text():
    value = page(BROWSER + """
      const tq = texts("textQualityList");
      const lead = countIn("textQualityList", "Leading or trailing spaces");
      const none = countIn("textQualityList", "Repeated spaces inside");
      const fmt = countIn("formatList", "Aaaa");
      const upper = find(document.getElementById("textQualityList"),
        (n) => n.tagName === "BUTTON" && n.dataset.ddItems === "case:upper");
      const notMain = find(document.getElementById("characterClassList"),
        (n) => n.tagName === "BUTTON" && n.dataset.ddItems === "not_main_pattern");
      return { tq, lead: lead && lead.textContent, leadItems: lead && lead.dataset.ddItems, none: Boolean(none),
               fmt: fmt && fmt.dataset.ddItems, upper: upper && upper.textContent,
               notMain: notMain && notMain.textContent, calls: calls.length,
               hidden: document.getElementById("ddPanel").classList.contains("hidden") };
    """, P=profile(), R=result())
    assert value["lead"].startswith("3")
    assert value["leadItems"] == "leading_trailing_space"
    assert value["none"] is False          # "None" is not a button
    assert value["fmt"] == "pattern:Aaaa"
    assert value["upper"].startswith("4 upper")
    assert value["notMain"].startswith("4")
    assert value["calls"] == 0             # nothing runs until a click
    assert value["hidden"] is True


@needs_node
def test_click_runs_once_and_shows_the_values():
    value = page(BROWSER + """
      const lead = countIn("textQualityList", "Leading or trailing spaces");
      await openDrill(lead);
      await settle();
      const first = panelTexts();
      const expanded = lead["aria-expanded"];
      await openDrill(countIn("textQualityList", "Placeholder values"));
      await settle();
      const second = panelTexts();
      return { calls, first, second, expanded,
               hidden: document.getElementById("ddPanel").classList.contains("hidden") };
    """, P=profile(), R=result())
    assert value["calls"] == [["doctors.csv", ",", "doctor_name"]]   # one scan, then the cache
    assert value["hidden"] is False
    assert value["expanded"] == "true"
    first = " ".join(value["first"])
    assert "Leading or trailing spaces" in first
    assert "3 rows, 2 distinct values" in first
    assert "All 2 values" in first
    assert "·Ravi" in first and "Asha··" in first     # hidden spaces shown
    assert "Spaces you could not see are shown as" in first
    second = " ".join(value["second"])
    assert "NA" in second and "placeholder" in second


@needs_node
def test_top_20_caption_patterns_and_cut_values():
    value = page(BROWSER + """
      await openDrill(find(document.getElementById("characterClassList"),
        (n) => n.tagName === "BUTTON" && n.dataset.ddItems === "not_main_pattern"));
      await settle();
      return panelTexts();
    """, P=profile(), R=result(not_main_pattern={"count": 4, "distinct": 30, "values": [
        {"value": "RAVI", "count": 2, "pattern": "AAAA"},
        {"value": "x" * 200, "count": 1, "truncated": True}]}))
    joined = " ".join(value)
    assert "Top 2 of 30 values (most rows first)" in joined
    assert "AAAA" in joined
    assert "cut at 200 characters" in joined
    assert "Not matching main format Aaaa" in joined


@needs_node
def test_new_profile_clears_the_cache():
    value = page(BROWSER + """
      await openDrill(countIn("textQualityList", "Leading or trailing spaces"));
      await settle();
      renderResults(P, "doctors.csv");
      showColumnDetails(state.columns[0]);
      const hidden = document.getElementById("ddPanel").classList.contains("hidden");
      await openDrill(countIn("textQualityList", "Leading or trailing spaces"));
      await settle();
      return { calls: calls.length, hidden };
    """, P=profile(), R=result())
    assert value["hidden"] is True
    assert value["calls"] == 2


@needs_node
def test_running_shows_progress_and_cancel_stops_the_engine():
    value = page("""
      let cancelled = 0;
      loadDrillEngine = async () => ({ drillColumn: (f, d, raw, onStatus) => { onStatus("Reading the file");
        return new Promise(() => {}); }, cancel: async () => { cancelled += 1; } });
      state.fileType = "csv";
      state.file = { name: "doctors.csv", size: 2048 };
      rememberDuplicateSource(state.file, ",");
      renderResults(P, "doctors.csv");
      showColumnDetails(state.columns[0]);
      const opening = openDrill(countIn("textQualityList", "Leading or trailing spaces"));
      await settle();
      const during = panelTexts();
      const progress = Boolean(find(document.getElementById("ddPanel"), (n) => n.tagName === "PROGRESS"));
      fire(byText(document.getElementById("ddPanel"), "Cancel"), "click");
      await settle();
      await opening;
      return { cancelled, during, progress, after: panelTexts(), running: Boolean(state.drillRun) };
    """, P=profile())
    assert value["progress"]
    assert any("Reading the file" in t for t in value["during"])
    assert value["cancelled"] == 1
    assert any("Cancelled" in t for t in value["after"])
    assert value["running"] is False


@needs_node
def test_failure_shows_a_message():
    value = page("""
      loadDrillEngine = async () => ({ drillColumn: async () => {
        throw new Error("This column is not in the file: open the file that was profiled."); },
        cancel: async () => {} });
      state.fileType = "csv";
      state.file = { name: "doctors.csv", size: 2048 };
      rememberDuplicateSource(state.file, ",");
      renderResults(P, "doctors.csv");
      showColumnDetails(state.columns[0]);
      await openDrill(countIn("textQualityList", "Leading or trailing spaces"));
      await settle();
      return panelTexts();
    """, P=profile())
    assert any("This column is not in the file" in t for t in value)


@needs_node
def test_changed_file_is_reported():
    value = page(BROWSER + """
      await openDrill(countIn("textQualityList", "Leading or trailing spaces"));
      await settle();
      return panelTexts();
    """, P=profile(), R=result(rows=12, leading_trailing_space={"count": 5, "distinct": 1,
                                                                 "values": [{"value": " Ravi", "count": 5}]}))
    joined = " ".join(value)
    assert "has changed since it was profiled" in joined
    assert "12 rows now, 10 when profiled" in joined


@needs_node
def test_busy_while_the_duplicate_check_runs():
    value = page(BROWSER + """
      state.dupRun = { cancel: async () => {} };
      await openDrill(countIn("textQualityList", "Leading or trailing spaces"));
      await settle();
      return { calls: calls.length, texts: panelTexts() };
    """, P=profile(), R=result())
    assert value["calls"] == 0
    assert any("duplicate check" in t for t in value["texts"])


@needs_node
def test_outlier_count_combines_low_and_high():
    numeric = column(name="amount", inferred_type="Integer", data_type="Int64", numeric_min=1, numeric_max=900,
                     numeric_outlier_count=3, numeric_invalid_count=1)
    value = page(BROWSER.replace("state.columns[0]", "state.columns[2]") + """
      const button = find(document.getElementById("numericOutlierCount"), (n) => n.tagName === "BUTTON");
      await openDrill(button);
      await settle();
      return { items: button.dataset.ddItems, text: document.getElementById("numericOutlierCount").textContent,
               panel: panelTexts() };
    """, P={**profile(), "columns": profile()["columns"] + [numeric], "total_columns": 3},
        R=result(name="amount", outlier_low={"count": 1, "distinct": 1, "values": [{"value": "1", "count": 1}]},
                 outlier_high={"count": 2, "distinct": 1, "values": [{"value": "900", "count": 2}]}))
    assert value["items"] == "outlier_low outlier_high"
    assert value["text"] == "3"
    joined = " ".join(value["panel"])
    assert "3 rows, 2 distinct values" in joined and "900" in joined


# --------------------------------------------------------------- saved profiles and Excel

@needs_node
def test_saved_profile_shows_counts_only():
    value = page(BROWSER + """
      state.savedProfile = { profile: state.profile, values_policy: "counts_only", source_file: "doctors.csv" };
      showColumnDetails(state.columns[0]);
      await openDrill(countIn("textQualityList", "Leading or trailing spaces"));
      await settle();
      return { calls: calls.length, texts: panelTexts() };
    """, P=profile(), R=result())
    assert value["calls"] == 0
    joined = " ".join(value["texts"])
    assert "Counts only: this saved profile keeps no values." in joined
    assert "Open the file again to see values" in joined


@needs_node
def test_excel_sends_the_workbook_only_on_click():
    value = page("""
      const posts = [];
      globalThis.FormData = class { constructor() { this.parts = []; } append(k, v) { this.parts.push([k, v && v.name ? v.name : v]); } };
      fetch = async (url, options) => { posts.push([url, options.body.parts]);
        return { ok: true, status: 200, text: async () => JSON.stringify({ filename: "doctors.xlsx", sheet_name: "Sheet1",
          column: "doctor_name", drilldown: R }) }; };
      state.fileType = "xlsx";
      state.file = { name: "doctors.xlsx", size: 3250586 };
      state.excelSheet = "Sheet1";
      renderResults({ ...P, profiled_in_browser: false }, "doctors.xlsx - Sheet1");
      showColumnDetails(state.columns[0]);
      await openDrill(countIn("textQualityList", "Leading or trailing spaces"));
      await settle();
      const before = { posts: posts.length, texts: panelTexts() };
      fire(byText(document.getElementById("ddPanel"), "Send and show values"), "click");
      await settle();
      const after = panelTexts();
      await openDrill(countIn("textQualityList", "Placeholder values"));
      await settle();
      return { before, posts, after, cached: panelTexts() };
    """, P=profile(), R=result())
    assert value["before"]["posts"] == 0
    joined = " ".join(value["before"]["texts"])
    assert "doctors.xlsx" in joined and "3.1 MB" in joined
    assert "deleted straight away" in joined
    assert "For sensitive data, save as CSV instead." in joined
    assert len(value["posts"]) == 1
    url, parts = value["posts"][0]
    assert url.endswith("/excel/drilldown")
    assert parts == [["file", "doctors.xlsx"], ["sheet_name", "Sheet1"], ["column", "doctor_name"]]
    assert "3 rows, 2 distinct values" in " ".join(value["after"])
    assert "NA" in " ".join(value["cached"])


@needs_node
def test_excel_without_the_file_asks_to_pick_it_again():
    value = page("""
      state.fileType = "xlsx";
      state.file = null;
      state.excelSheet = "Sheet1";
      renderResults({ ...P, profiled_in_browser: false }, "doctors.xlsx - Sheet1");
      showColumnDetails(state.columns[0]);
      await openDrill(countIn("textQualityList", "Leading or trailing spaces"));
      await settle();
      return panelTexts();
    """, P=profile())
    assert any("Pick the workbook again" in t for t in value)


# --------------------------------------------------------------- Show rows

def rows_result(n=3, more=False, cut=False):
    """Rows as showRows / rows_for return them: the drilled column first."""
    rows = [{"row": i + 1, "values": [" Ravi" if i % 2 else None, "Pune"]} for i in range(n)]
    if cut and rows:
        rows[0]["values"][0] = "x" * 200
        rows[0]["cut"] = [0]
    return {"column": "doctor_name", "columns": ["doctor_name", "city"], "rows": rows, "limit": 1000,
            "more": more, "seconds": 0.2}


# A browser profile on screen whose engine also has showRows; `rowCalls` keeps each call.
ROWS = BROWSER.replace("cancel: async () => { cancelled += 1; } });", """cancel: async () => { cancelled += 1; },
    showRows: async (file, delimiter, column, target, onStatus, options) => {
      rowCalls.push([file.name, delimiter, column.name, target, options.totalRows]);
      onStatus("Reading the file"); return ROWS_RESULT; } });""").replace(
    "let calls = [], cancelled = 0;", "let calls = [], cancelled = 0, rowCalls = [];")
WITH_MISSING = {"null_count": 2, "blank_count": 1, "filled_count": 8}


def missing_profile():
    p = profile()
    p["columns"][0].update(WITH_MISSING)
    return p


def test_rows_stub_replaces_the_engine():
    assert "showRows" in ROWS and "rowCalls = []" in ROWS


@needs_node
def test_null_and_blank_counts_show_their_rows():
    value = page(ROWS + """
      const nul = find(document.getElementById("detailNullCount"), (n) => n.tagName === "BUTTON");
      const blank = find(document.getElementById("detailBlankCount"), (n) => n.tagName === "BUTTON");
      await openDrill(nul);
      await settle();
      const panel = panelTexts();
      const head = findAll(document.getElementById("ddPanel"), (n) => n.tagName === "TH").map((n) => n.textContent);
      const drilled = findAll(document.getElementById("ddPanel"), (n) => n.classList && n.classList.contains("dd-drilled")).length;
      await openDrill(blank);
      await settle();
      return { nul: nul && nul.textContent, blank: blank && blank.dataset.ddItems, rowCalls, calls: calls.length,
               panel, head, drilled };
    """, P=missing_profile(), R=result(), ROWS_RESULT=rows_result(2))
    assert value["nul"] == "2"
    assert value["blank"] == "blank"
    assert value["calls"] == 0                       # no value scan for rows
    assert value["rowCalls"] == [["doctors.csv", ",", "doctor_name", {"item": "null"}, 10],
                                 ["doctors.csv", ",", "doctor_name", {"item": "blank"}, 10]]
    joined = " ".join(value["panel"])
    assert "Null values - doctor_name" in joined
    assert "All 2 rows" in joined
    assert "(null)" in joined and "\u00b7Ravi" in joined
    assert "nothing is stored or saved" in joined
    assert value["head"] == ["Row", "doctor_name", "city"]
    assert value["drilled"] >= 3                     # header and both cells of the drilled column


@needs_node
def test_values_view_shows_rows_for_the_count_and_for_each_value():
    value = page(ROWS + """
      await openDrill(countIn("textQualityList", "Leading or trailing spaces"));
      await settle();
      const panel = document.getElementById("ddPanel");
      const perValue = findAll(panel, (n) => n.tagName === "BUTTON" && n.textContent === "Rows");
      fire(byText(panel, "Show rows for all 3"), "click");
      await settle();
      const all = panelTexts();
      fire(byText(panel, "Back to values"), "click");
      await settle();
      const back = panelTexts();
      fire(findAll(panel, (n) => n.tagName === "BUTTON" && n.textContent === "Rows")[0], "click");
      await settle();
      await openDrill(find(document.getElementById("textQualityList"),
        (n) => n.tagName === "BUTTON" && n.dataset.ddItems === "case:upper"));
      await settle();
      fire(findAll(panel, (n) => n.tagName === "BUTTON" && n.textContent === "Rows")[0], "click");
      await settle();
      await openDrill(find(document.getElementById("characterClassList"),
        (n) => n.tagName === "BUTTON" && n.dataset.ddItems === "not_main_pattern"));
      await settle();
      const cutRows = findAll(panel, (n) => n.tagName === "BUTTON" && n.textContent === "Rows").length;
      return { perValue: perValue.length, all, back, rowCalls, calls: calls.length, cutRows };
    """, P=profile(), R=result(), ROWS_RESULT=rows_result(3))
    assert value["perValue"] == 2
    assert value["calls"] == 1
    assert [c[3] for c in value["rowCalls"]] == [
        {"item": "leading_trailing_space"},
        {"value": " Ravi", "basis": "stored"},        # listed as stored
        {"value": "RAVI", "basis": "trimmed"},        # listed trimmed
    ]
    assert "All 3 rows" in " ".join(value["all"])
    assert "3 rows, 2 distinct values" in " ".join(value["back"])
    assert value["cutRows"] == 1                     # a value cut at 200 characters has no Rows button


@needs_node
def test_combined_count_asks_for_both_items():
    numeric = column(name="amount", inferred_type="Integer", data_type="Int64", numeric_min=1, numeric_max=900,
                     numeric_outlier_count=3, numeric_invalid_count=1)
    value = page(ROWS.replace("state.columns[0]", "state.columns[2]") + """
      await openDrill(find(document.getElementById("numericOutlierCount"), (n) => n.tagName === "BUTTON"));
      await settle();
      fire(byText(document.getElementById("ddPanel"), "Show rows for all 3"), "click");
      await settle();
      return rowCalls.map((c) => c[3]);
    """, P={**profile(), "columns": profile()["columns"] + [numeric], "total_columns": 3},
        R=result(name="amount", outlier_low={"count": 1, "distinct": 1, "values": [{"value": "1", "count": 1}]},
                 outlier_high={"count": 2, "distinct": 1, "values": [{"value": "900", "count": 2}]}),
        ROWS_RESULT=rows_result(3))
    assert value == [{"items": ["outlier_low", "outlier_high"]}]


def checked_profile():
    """doctor_name with a check on its own values and one on two columns (the
    other column's name has a space)."""
    p = profile(row_checks={"date_order": [{"earlier": "start date", "later": "doctor_name", "rows": 2, "checked_rows": 10}],
                            "one_value_per": []})
    p["columns"][0].update({"unusual_format_count": 3, "unusual_format_usual": "AA99", "unusual_format_digits": True})
    p["columns"][1]["name"] = "start date"
    return p


CHECK_ITEMS = {"unusual_format": {"count": 3, "distinct": 2, "values": [{"value": "A999", "count": 2}]}}


@needs_node
def test_top_issue_opens_the_values_behind_it():
    value = page(ROWS + """
      const issue = state.issues.find((i) => i.item === "unusual_format");
      openIssue(issue);
      await settle();
      return { tab: state.tab, column: state.selectedColumnName, calls, rowCalls, panel: panelTexts(),
               inList: Boolean(find(document.getElementById("unusualList"), (n) => n.tagName === "BUTTON")) };
    """, P=checked_profile(), R=result(**CHECK_ITEMS), ROWS_RESULT=rows_result(2))
    assert value["tab"] == "columns" and value["column"] == "doctor_name"
    assert value["inList"] is True
    assert value["calls"] == [["doctors.csv", ",", "doctor_name"]] and value["rowCalls"] == []
    assert "Unusual format - doctor_name" in " ".join(value["panel"])
    assert "A999" in " ".join(value["panel"])


@needs_node
def test_top_issue_on_two_columns_opens_its_rows():
    value = page(ROWS.replace("options.totalRows]", "options.totalRows, options.partner && options.partner.name]") + """
      openIssue(state.issues.find((i) => i.item === "before:start date"));
      await settle();
      const unit = findAll(document.getElementById("issuesList"), (n) => n.className === "issue-rows").map((n) => n.textContent);
      return { calls, rowCalls, panel: panelTexts(), unit };
    """, P=checked_profile(), R=result(**CHECK_ITEMS), ROWS_RESULT=rows_result(2))
    assert value["calls"] == []
    assert value["rowCalls"] == [["doctors.csv", ",", "doctor_name", {"item": "before:start date"}, 10, "start date"]]
    assert "Before start date - doctor_name" in " ".join(value["panel"])
    assert "2 rows" in value["unit"]


@needs_node
def test_excel_rows_of_a_check_on_two_columns_wait_for_the_click():
    value = page(EXCEL + """
      openIssue(state.issues.find((i) => i.item === "before:start date"));
      await settle();
      const before = posts.length;
      fire(byText(document.getElementById("ddPanel"), "Send and show rows"), "click");
      await settle();
      return { before, posts };
    """, P=checked_profile(), R=result(), ROWS_RESULT=rows_result(2))
    assert value["before"] == 0
    assert value["posts"][0][1][2:] == [["column", "doctor_name"], ["item", "before:start date"]]


@needs_node
def test_column_without_flagged_checks_hides_the_section():
    value = page(ROWS + """
      const hidden = [document.getElementById("unusualSection").classList.contains("hidden")];
      showColumnDetails(state.columns[1]);
      hidden.push(document.getElementById("unusualSection").classList.contains("hidden"));
      return hidden;
    """, P=checked_profile(), R=result(), ROWS_RESULT=rows_result(2))
    assert value == [False, True]


@needs_node
def test_rows_caption_says_how_many_of_how_many():
    value = page(ROWS + """
      const nul = find(document.getElementById("detailNullCount"), (n) => n.tagName === "BUTTON");
      await openDrill(nul);
      await settle();
      return panelTexts();
    """, P={**missing_profile(), "total_rows": 5000,
            "columns": [{**missing_profile()["columns"][0], "null_count": 1919, "total_rows": 5000}]},
        R=result(), ROWS_RESULT=rows_result(1000, more=True, cut=True))
    joined = " ".join(value)
    assert "1,000 of 1,919 rows (the first 1,000 in the file)" in joined
    assert "cut at 200 characters" in joined


@needs_node
def test_rows_of_a_changed_file_are_refused():
    value = page(ROWS.replace("onStatus(\"Reading the file\"); return ROWS_RESULT;",
        "throw new Error(\"The file has changed since it was profiled. Profile it again to see rows.\");") + """
      await openDrill(find(document.getElementById("detailNullCount"), (n) => n.tagName === "BUTTON"));
      await settle();
      return panelTexts();
    """, P=missing_profile(), R=result(), ROWS_RESULT=rows_result())
    joined = " ".join(value)
    assert "Could not read the rows: The file has changed since it was profiled" in joined


@needs_node
def test_rows_show_progress_and_cancel():
    value = page(ROWS.replace("onStatus(\"Reading the file\"); return ROWS_RESULT;",
        "onStatus(\"Reading the file\"); return new Promise(() => {});") + """
      const opening = openDrill(find(document.getElementById("detailNullCount"), (n) => n.tagName === "BUTTON"));
      await settle();
      const during = panelTexts();
      const progress = Boolean(find(document.getElementById("ddPanel"), (n) => n.tagName === "PROGRESS"));
      fire(byText(document.getElementById("ddPanel"), "Cancel"), "click");
      await settle();
      await opening;
      return { cancelled, during, progress, after: panelTexts(), running: Boolean(state.drillRun) };
    """, P=missing_profile(), R=result(), ROWS_RESULT=rows_result())
    assert value["progress"]
    assert any("rows behind this count" in t for t in value["during"])
    assert value["cancelled"] == 1
    assert any("Cancelled" in t for t in value["after"])
    assert value["running"] is False


@needs_node
def test_saved_profile_rows_need_the_file():
    value = page(ROWS + """
      state.savedProfile = { profile: state.profile, values_policy: "counts_only", source_file: "doctors.csv" };
      showColumnDetails(state.columns[0]);
      await openDrill(find(document.getElementById("detailNullCount"), (n) => n.tagName === "BUTTON"));
      await settle();
      return { rowCalls: rowCalls.length, texts: panelTexts() };
    """, P=missing_profile(), R=result(), ROWS_RESULT=rows_result())
    assert value["rowCalls"] == 0
    assert "Rows need the file. Profile it again to see them." in " ".join(value["texts"])


EXCEL = """
  const posts = [];
  globalThis.FormData = class { constructor() { this.parts = []; } append(k, v) { this.parts.push([k, v && v.name ? v.name : v]); } };
  fetch = async (url, options) => { posts.push([url, options.body.parts]);
    const body = url.endsWith("/excel/rows")
      ? { filename: "doctors.xlsx", sheet_name: "Sheet1", column: "doctor_name", rows: ROWS_RESULT }
      : { filename: "doctors.xlsx", sheet_name: "Sheet1", column: "doctor_name", drilldown: R };
    return { ok: true, status: 200, text: async () => JSON.stringify(body) }; };
  state.fileType = "xlsx";
  state.file = { name: "doctors.xlsx", size: 3250586 };
  state.excelSheet = "Sheet1";
  renderResults({ ...P, profiled_in_browser: false }, "doctors.xlsx - Sheet1");
  showColumnDetails(state.columns[0]);
"""


@needs_node
def test_excel_rows_are_sent_only_on_click():
    value = page(EXCEL + """
      await openDrill(find(document.getElementById("detailNullCount"), (n) => n.tagName === "BUTTON"));
      await settle();
      const before = { posts: posts.length, texts: panelTexts() };
      fire(byText(document.getElementById("ddPanel"), "Send and show rows"), "click");
      await settle();
      const after = panelTexts();
      await openDrill(countIn("textQualityList", "Leading or trailing spaces"));
      await settle();
      fire(byText(document.getElementById("ddPanel"), "Send and show values"), "click");
      await settle();
      fire(findAll(document.getElementById("ddPanel"), (n) => n.tagName === "BUTTON" && n.textContent === "Rows")[0], "click");
      await settle();
      const asked = { posts: posts.length, texts: panelTexts() };
      fire(byText(document.getElementById("ddPanel"), "Send and show rows"), "click");
      await settle();
      return { before, after, asked, posts };
    """, P=missing_profile(), R=result(), ROWS_RESULT=rows_result(2))
    assert value["before"]["posts"] == 0
    joined = " ".join(value["before"]["texts"])
    assert "Rows of an Excel file are read on the server" in joined
    assert "doctors.xlsx (3.1 MB)" in joined and "deleted right after" in joined
    assert "For sensitive data, save as CSV instead." in joined
    assert "All 2 rows" in " ".join(value["after"])
    assert value["asked"]["posts"] == 2                # a value's rows also wait for the click
    posts = value["posts"]
    assert [p[0].rsplit("/", 1)[1] for p in posts] == ["rows", "drilldown", "rows"]
    assert posts[0][1] == [["file", "doctors.xlsx"], ["sheet_name", "Sheet1"], ["column", "doctor_name"],
                           ["item", "null"]]
    assert posts[2][1][3:] == [["value", " Ravi"], ["basis", "stored"]]


@needs_node
def test_excel_rows_without_the_file_ask_to_pick_it_again():
    value = page(EXCEL.replace('state.file = { name: "doctors.xlsx", size: 3250586 };', "state.file = null;") + """
      await openDrill(find(document.getElementById("detailNullCount"), (n) => n.tagName === "BUTTON"));
      await settle();
      return { posts: posts.length, texts: panelTexts() };
    """, P=missing_profile(), R=result(), ROWS_RESULT=rows_result())
    assert value["posts"] == 0
    assert "Pick the workbook again to see rows." in " ".join(value["texts"])


def test_rows_are_never_downloaded_or_stored():
    text = _text(APP)
    block = text[text.index("// ---- Drill-down"):text.index("// ---- End of drill-down")]
    for source in (block, _text(PANEL)):
        for word in ("download", "createObjectURL", "Blob(", "localStorage", "sessionStorage", "indexedDB"):
            assert word not in source, word


# --------------------------------------------------------------- All values

def values_page(matching=3, too_many=False):
    """One page as openValues(...).page returns it; synthetic values only."""
    values = [] if too_many else [
        {"value": " Ravi", "count": 2, "key": " Ravi"},
        {"value": "x" * 200, "truncated": True, "count": 1, "key": "x" * 250},
        {"value": "Asha", "count": 1, "key": "Asha"},
    ]
    return {"column": "doctor_name", "pageSize": 100, "matching": matching, "distinct": 8, "onceCount": 5,
            "nulls": 0, "tooMany": too_many, "values": values}


# A browser profile whose engine also has openValues; every call is kept.
VALUES = ROWS.replace("cancel: async () => { cancelled += 1; },", """cancel: async () => { cancelled += 1; alive = false; },
    openValues: async (file, delimiter, column, onStatus, options) => {
      valueCalls.push([file.name, delimiter, column.name, options.totalRows]);
      alive = true;
      onStatus("Listing the values");
      return {
        page: async (q) => { pageCalls.push(q); return { ...VP, ...q }; },
        groups: async (keys, basis, other) => { groupCalls.push([keys, basis, other]);
          return keys.map((key) => ({ key, top: [{ value: "Pune", count: 3 }, { value: null, count: 1 }], more: 2 })); },
        alive: () => alive,
        close: async () => { closes += 1; alive = false; },
      }; },""").replace(
    "let calls = [], cancelled = 0, rowCalls = [];",
    "let calls = [], cancelled = 0, rowCalls = [], valueCalls = [], pageCalls = [], groupCalls = [], closes = 0, alive = false;"
).replace("onStatus(\"Reading the file\"); return ROWS_RESULT; }", "alive = false; onStatus(\"Reading the file\"); return ROWS_RESULT; }")

OPEN_ALL = """
  const panel = () => document.getElementById("ddPanel");
  const control = (name) => find(panel(), (n) => n.name === name);
  const distinct = find(document.getElementById("detailDistinctCount"), (n) => n.tagName === "BUTTON");
  await openDrill(distinct);
  await settle();
"""
FIRST = {"basis": "stored", "search": "", "sort": "most", "once": False, "offset": 0}


def test_values_stub_replaces_the_engine():
    assert "openValues" in VALUES and "closes = 0" in VALUES and "alive = false; onStatus" in VALUES


@needs_node
def test_distinct_count_opens_all_values():
    value = page(VALUES + OPEN_ALL + """
      const head = findAll(panel(), (n) => n.tagName === "TH").map((n) => n.textContent);
      const rowsButtons = findAll(panel(), (n) => n.tagName === "BUTTON" && n.textContent === "Rows").length;
      return { text: distinct && distinct.textContent, values: distinct && distinct.dataset.ddValues,
               valueCalls, pageCalls, calls: calls.length, texts: panelTexts(), head, rowsButtons,
               controls: ["dd-search", "dd-sort", "dd-once", "dd-basis", "dd-group"].map((n) => Boolean(control(n))) };
    """, P=profile(), R=result(), ROWS_RESULT=rows_result(), VP=values_page())
    assert value["text"] == "8" and value["values"] == "1"
    assert value["calls"] == 0                                   # no item scan
    assert value["valueCalls"] == [["doctors.csv", ",", "doctor_name", 10]]
    assert value["pageCalls"] == [FIRST]
    joined = " ".join(value["texts"])
    assert "All values - doctor_name" in joined
    assert "Values 1-3 of 3" in joined
    assert "Shown here only: nothing is stored or saved." in joined
    assert "\u00b7Ravi" in joined and "cut at 200 characters" in joined
    assert "Only values seen once (5)" in joined
    assert value["head"][:2] == ["Value", "Rows"]
    assert value["rowsButtons"] == 3                             # a cut value has its full key for Rows
    assert value["controls"] == [True] * 5


@needs_node
def test_all_values_controls_ask_the_open_table_again():
    value = page(VALUES + OPEN_ALL + """
      control("dd-search").value = "Ra";
      fire(byText(panel(), "Search"), "click"); await settle();
      control("dd-sort").value = "fewest"; fire(control("dd-sort"), "change"); await settle();
      control("dd-once").checked = true; fire(control("dd-once"), "change"); await settle();
      control("dd-basis").value = "trimmed"; fire(control("dd-basis"), "change"); await settle();
      const search = control("dd-search").value;
      return { valueCalls: valueCalls.length, pageCalls, search, texts: panelTexts() };
    """, P=profile(), R=result(), ROWS_RESULT=rows_result(), VP=values_page())
    assert value["valueCalls"] == 1                              # one scan, then the open table
    assert value["pageCalls"][1:] == [
        {**FIRST, "search": "Ra"},
        {**FIRST, "search": "Ra", "sort": "fewest"},
        {**FIRST, "search": "Ra", "sort": "fewest", "once": True},
        {**FIRST, "search": "Ra", "sort": "fewest", "once": True, "basis": "trimmed"},
    ]
    assert value["search"] == "Ra"                               # the controls keep their state
    assert "trimmed" in " ".join(value["texts"])


@needs_node
def test_all_values_pages_of_100():
    value = page(VALUES + OPEN_ALL + """
      const first = { next: Boolean(byText(panel(), "Next 100")), prev: Boolean(byText(panel(), "Previous 100")) };
      fire(byText(panel(), "Next 100"), "click"); await settle();
      const second = panelTexts();
      fire(byText(panel(), "Previous 100"), "click"); await settle();
      return { first, second, offsets: pageCalls.map((q) => q.offset) };
    """, P=profile(), R=result(), ROWS_RESULT=rows_result(), VP=values_page(matching=250))
    assert value["first"] == {"next": True, "prev": False}
    assert value["offsets"] == [0, 100, 0]
    assert "Values 101-103 of 250" in " ".join(value["second"])


@needs_node
def test_too_many_values_ask_for_a_search():
    value = page(VALUES + OPEN_ALL + "return panelTexts();",
                 P=profile(), R=result(), ROWS_RESULT=rows_result(), VP=values_page(matching=2_500_000, too_many=True))
    assert "Too many values to list in the browser; search narrows it." in " ".join(value)


@needs_node
def test_all_values_group_by_another_column():
    value = page(VALUES + OPEN_ALL + """
      const options = findAll(control("dd-group"), (n) => n.tagName === "OPTION").map((n) => n.textContent);
      control("dd-group").value = "city"; fire(control("dd-group"), "change"); await settle();
      const head = findAll(panel(), (n) => n.tagName === "TH").map((n) => n.textContent);
      return { options, groupCalls, head, texts: panelTexts(), group: control("dd-group").value };
    """, P=profile(), R=result(), ROWS_RESULT=rows_result(), VP=values_page())
    assert value["options"] == ["No grouping", "city"]
    assert value["groupCalls"] == [[[" Ravi", "x" * 250, "Asha"], "stored", "city"]]
    assert "Top city values" in value["head"]
    joined = " ".join(value["texts"])
    assert "Pune 3" in joined and "(null) 1" in joined and "+2 more" in joined
    assert value["group"] == "city"


@needs_node
def test_all_values_rows_and_back():
    value = page(VALUES + OPEN_ALL + """
      control("dd-search").value = "a"; fire(byText(panel(), "Search"), "click"); await settle();
      const rows = findAll(panel(), (n) => n.tagName === "BUTTON" && n.textContent === "Rows");
      fire(rows[1], "click"); await settle();
      const shown = panelTexts();
      fire(byText(panel(), "Back to all values"), "click"); await settle();
      return { rowCalls, shown, valueCalls: valueCalls.length, last: pageCalls[pageCalls.length - 1], texts: panelTexts() };
    """, P=profile(), R=result(), ROWS_RESULT=rows_result(2), VP=values_page())
    assert value["rowCalls"] == [["doctors.csv", ",", "doctor_name", {"value": "x" * 250, "basis": "stored"}, 10]]
    assert "All 2 rows" in " ".join(value["shown"])
    assert value["valueCalls"] == 2                               # Show rows restarted the engine: opened again
    assert value["last"] == {**FIRST, "search": "a"}              # with the same query
    assert "Values 1-3 of 3" in " ".join(value["texts"])


@needs_node
def test_closing_all_values_drops_the_table():
    value = page(VALUES + OPEN_ALL + """
      fire(byText(panel(), "Close"), "click"); await settle();
      const afterClose = closes;
      await openDrill(distinct); await settle();
      await openDrill(countIn("textQualityList", "Leading or trailing spaces")); await settle();
      return { afterClose, closes, hidden: panel().classList.contains("hidden") };
    """, P=profile(), R=result(), ROWS_RESULT=rows_result(), VP=values_page())
    assert value["afterClose"] == 1
    assert value["closes"] == 2                                  # also when another count is opened


@needs_node
def test_all_values_of_an_excel_file_is_csv_only():
    value = page(EXCEL + """
      const distinct = find(document.getElementById("detailDistinctCount"), (n) => n.tagName === "BUTTON");
      await openDrill(distinct);
      await settle();
      return { posts: posts.length, texts: panelTexts(),
               send: findAll(document.getElementById("ddPanel"), (n) => n.tagName === "BUTTON").map((n) => n.textContent) };
    """, P=profile(), R=result(), ROWS_RESULT=rows_result())
    assert value["posts"] == 0
    assert "Save the sheet as CSV to see all values." in " ".join(value["texts"])
    assert value["send"] == ["Close"]


@needs_node
def test_saved_profile_all_values_need_the_file():
    value = page(VALUES + """
      state.savedProfile = { profile: state.profile, values_policy: "counts_only", source_file: "doctors.csv" };
      showColumnDetails(state.columns[0]);
    """ + OPEN_ALL + "return { valueCalls: valueCalls.length, texts: panelTexts() };",
                 P=profile(), R=result(), ROWS_RESULT=rows_result(), VP=values_page())
    assert value["valueCalls"] == 0
    assert "All values need the file. Profile it again to see them." in " ".join(value["texts"])


# --------------------------------------------------------------- styles

def _blocks(selector):
    css = re.sub(r"/\*.*?\*/", "", _text(CSS), flags=re.S)
    return [m.group(1) for m in re.finditer(r"(?:^|\n|,\s*)" + re.escape(selector) + r"\s*\{([^{}]*)\}", css)]


def _dd_rules():
    css = re.sub(r"/\*.*?\*/", "", _text(CSS), flags=re.S)
    return [(m.group(1).strip(), m.group(2)) for m in re.finditer(r"([^{}]*\.dd-[^{}]*)\{([^{}]*)\}", css)]


def test_dd_rules_exist():
    selectors = " ".join(s for s, _ in _dd_rules())
    for name in [".dd-count", ".dd-panel", ".dd-table", ".dd-withheld", ".dd-actions"]:
        assert name in selectors, name


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_count_button_is_readable_on_an_issue_row(theme):
    """A count button keeps --accent, also inside a .check-issue row (--warn-bg)."""
    from test_ui_contrast import AA_TEXT, contrast, tokens
    t = tokens(theme)
    assert contrast(t["--accent"], t["--warn-bg"]) >= AA_TEXT


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_dd_colours_meet_aa(theme):
    from test_ui_contrast import AA_TEXT, contrast, tokens
    t = tokens(theme)
    background_of = {".dd-panel": "--surface", ".dd-withheld": "--sunken"}
    checked = 0
    for selector, body in _dd_rules():
        colour = re.search(r"(?<![-\w])color\s*:\s*var\((--[\w-]+)\)", body)
        if not colour:
            continue
        background = re.search(r"background(?:-color)?\s*:\s*var\((--[\w-]+)\)", body)
        if background:
            bg = background.group(1)
        else:
            bg = next((v for k, v in background_of.items() if k in selector), "--surface")
        ratio = contrast(t[colour.group(1)], t[bg])
        assert ratio >= AA_TEXT, f"{theme}: {selector} {colour.group(1)} on {bg} = {ratio:.2f}"
        checked += 1
    assert checked >= 4


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_drilled_column_stays_readable(theme):
    """The highlighted column of Show rows: text and (null) on --accent-bg."""
    from test_ui_contrast import AA_TEXT, contrast, tokens
    t = tokens(theme)
    assert "var(--accent-bg)" in " ".join(_blocks(".dd-table td.dd-drilled"))
    for colour in ("--text", "--muted", "--text-2"):
        assert contrast(t[colour], t["--accent-bg"]) >= AA_TEXT, (theme, colour)


def test_dd_layout_fits_375px():
    css = re.sub(r"/\*.*?\*/", "", _text(CSS), flags=re.S)
    assert "min-width: 0" in " ".join(_blocks(".dd-panel"))
    assert "overflow-wrap: anywhere" in " ".join(_blocks(".dd-table td.val"))
    assert "overflow-x: auto" in " ".join(_blocks(".dd-scroll"))
    assert "flex-wrap: wrap" in " ".join(_blocks(".dd-actions"))
    # No fixed widths wider than a 375 px screen in the drill-down rules.
    for selector, body in _dd_rules():
        for px in re.findall(r"(?:min-)?width\s*:\s*(\d+)px", body):
            assert int(px) <= 320, (selector, px)
    assert "text-overflow" not in " ".join(b for _, b in _dd_rules())
