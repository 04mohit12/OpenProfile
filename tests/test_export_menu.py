"""The Export menu: one button with Excel (.xlsx), CSV (.csv) and JSON (.json).

All three formats use the same values choice (Include values / Counts only),
identity columns never keep values, and an opened saved profile exports the
same three formats without loosening its own policy. The page runs in the
Node harness (tests/js/saved_profile_harness.js). Synthetic data only.
"""
import json
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
HARNESS = ROOT / "tests" / "js" / "saved_profile_harness.js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def _text(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def run_page(script):
    done = subprocess.run([NODE, str(HARNESS), str(STATIC)], input=json.dumps({"script": script}),
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["errors"] == [], out["errors"]
    return out["value"]


PROFILE = {
    "engine": "duckdb-wasm test", "delimiter_character": ",", "total_rows": 100, "total_columns": 3,
    "distinct_row_count": 100, "duplicate_row_count": 0, "duplicate_row_percentage": 0.0,
    "profiled_in_browser": True,
    "columns": [
        {"name": "city", "inferred_type": "Text", "data_type": "String", "total_rows": 100, "null_count": 0,
         "blank_count": 0, "filled_count": 100, "completeness_percentage": 100.0, "distinct_count": 4,
         "min_length": 4, "avg_length": 6.0, "max_length": 9,
         "top_values": [{"value": "SYNTH-CITY-ALPHA", "count": 40, "percentage": 40.0}],
         "top_patterns": [{"pattern": "Aaaa", "count": 80, "percentage": 80.0}]},
        {"name": "email", "inferred_type": "Email", "data_type": "String", "total_rows": 100, "null_count": 0,
         "blank_count": 0, "filled_count": 100, "completeness_percentage": 100.0, "distinct_count": 100,
         "validation_type": "Email", "validity_percentage": 100.0, "invalid_count": 0, "valid_count": 100,
         "top_values": [{"value": "SYNTH-MAIL@example.test", "count": 1, "percentage": 1.0}],
         "top_patterns": [{"pattern": "a@a.a", "count": 100, "percentage": 100.0}]},
        {"name": "=risky code", "inferred_type": "Text", "data_type": "String", "total_rows": 100, "null_count": 0,
         "blank_count": 0, "filled_count": 100, "completeness_percentage": 100.0, "distinct_count": 2},
    ],
}

SETUP = f"""
bindExportMenu();
globalThis.__profile = {json.dumps(PROFILE)};
const show = (name) => {{ state.savedProfile = null; state.savedProfileFile = null; renderResults(JSON.parse(JSON.stringify(__profile)), name); }};
const text = (d) => d.parts.map((p) => typeof p === "string" ? p : "[binary]").join("");
const last = () => __downloads[__downloads.length - 1];
const sheetCells = () => __sheets[__sheets.length - 1].flatMap((s) => s.rows.flat())
  .filter((c) => c !== null && c !== undefined).map((c) => typeof c === "object" ? String(c.value) : String(c));
"""

TODAY = date.today().isoformat()


# ------------------------------------------------------------------ markup

def test_one_export_menu_replaces_the_two_buttons():
    html = _text(STATIC / "index.html")
    actions = html[html.index('class="dataset-actions"'):html.index('id="exportPanel"')]
    assert 'id="exportExcelButton"' not in html and 'id="saveProfileButton"' not in html
    assert "Export to Excel" not in html and ">Save profile<" not in html
    button = re.search(r'<button[^>]*id="exportButton"[^>]*>', actions).group(0)
    for attr in ['aria-haspopup="menu"', 'aria-expanded="false"', 'aria-controls="exportMenu"']:
        assert attr in button
    menu = re.search(r'<div[^>]*id="exportMenu"[^>]*>(.*?)</div>', actions, re.S)
    assert 'role="menu"' in menu.group(0) and "hidden" in menu.group(0)
    items = re.findall(r'<button[^>]*role="menuitem"[^>]*data-format="(\w+)"[^>]*>([^<]*)</button>', menu.group(1))
    assert items == [("xlsx", "Excel (.xlsx)"), ("csv", "CSV (.csv)"), ("json", "JSON (.json)")]
    assert html.index('src="/static/profile-issues.js"') < html.index('src="/static/profile-csv.js"') \
        < html.index('src="/static/app.js"')


def test_the_export_panel_has_the_values_choice_and_warning():
    html = _text(STATIC / "index.html")
    panel = html[html.index('id="exportPanel"'):html.index("</form>", html.index('id="exportPanel"'))]
    for needle in ['name="exportMode"', 'id="exportModeInclude"', 'value="include_values"',
                   'id="exportModeCounts"', 'value="counts_only" checked', "may contain personal data",
                   'id="exportLabelField"', 'id="exportLabelInput"', 'id="exportConfirm"', 'id="exportCancel"',
                   'id="exportMessage"']:
        assert needle in panel, needle


def test_partial_note_mentions_export():
    html = _text(STATIC / "index.html")
    note = re.search(r'id="partialNote"[^>]*>([^<]*)<', html).group(1)
    assert "Export" in note and "Save," not in note


# ------------------------------------------------------------------ the three formats

@needs_node
def test_csv_export_from_a_fresh_profile():
    out = run_page(SETUP + """
show("synthetic customers.csv");
const result = exportProfile("csv", "counts_only");
const d = last();
return { result: result.fileName, name: d.name, type: d.type, text: text(d), message: el.resultsMessage.textContent };
""")
    assert out["name"] == out["result"] == f"synthetic_customers_profile_{TODAY}.csv"
    assert out["type"].startswith("text/csv")
    assert out["text"].startswith("\ufeffColumn,Type,Filled %")
    assert "\r\n'=risky code," in out["text"]
    assert "SYNTH-" not in out["text"]
    assert out["name"] in out["message"]


@needs_node
def test_all_three_formats_withhold_identity_values_even_with_include_values():
    out = run_page(SETUP + """
show("synthetic customers.csv");
const names = [];
for (const format of ["xlsx", "csv", "json"]) names.push(exportProfile(format, "include_values").fileName);
const json = JSON.parse(text(__downloads.find((d) => d.name.endsWith(".json"))));
return { names, cells: sheetCells(), csv: text(__downloads.find((d) => d.name.endsWith(".csv"))), json };
""")
    assert out["names"] == [f"synthetic_customers_profile_{TODAY}.{ext}" for ext in ("xlsx", "csv", "json")]
    assert out["json"]["values_policy"]["mode"] == "include_values"
    assert out["json"]["values_policy"]["withheld_columns"] == ["email"]
    joined = " ".join(out["cells"])
    assert "SYNTH-CITY-ALPHA" in joined and "SYNTH-MAIL" not in joined
    assert "SYNTH-MAIL" not in json.dumps(out["json"])
    assert "SYNTH-CITY-ALPHA" in json.dumps(out["json"])


@needs_node
def test_counts_only_excel_holds_no_values():
    out = run_page(SETUP + """
show("synthetic customers.csv");
exportProfile("xlsx", "counts_only");
return sheetCells();
""")
    assert not any("SYNTH-" in c for c in out)


@needs_node
def test_an_opened_counts_only_profile_exports_all_three_and_stays_counts_only():
    out = run_page(SETUP + """
const saved = OpenProfileStore.save(__profile, { mode: "counts_only", label: "November",
  savedAt: "2026-11-10T09:15:00+05:30", source: { file_name: "doctor_master_2026-11.csv" } });
await openSavedProfile({ target: { files: [{ name: "old.json", text: async () => OpenProfileStore.serialize(saved) }], value: "" } });
const visible = !$("exportButton").classList.contains("hidden");
openExportPanel("json");
const lock = { includeDisabled: $("exportModeInclude").disabled, countsChecked: $("exportModeCounts").checked,
  labelShown: !$("exportLabelField").classList.contains("hidden") };
const names = ["xlsx", "csv", "json"].map((f) => exportProfile(f, "include_values").fileName);
const json = JSON.parse(text(__downloads.find((d) => d.name.endsWith(".json"))));
return { visible, lock, names, json };
""")
    assert out["visible"]
    assert out["lock"] == {"includeDisabled": True, "countsChecked": True, "labelShown": True}
    assert out["names"] == [f"doctor_master_2026-11_profile_{TODAY}.{e}" for e in ("xlsx", "csv", "json")]
    assert out["json"]["values_policy"]["mode"] == "counts_only"
    assert out["json"]["saved_at"] == "2026-11-10T09:15:00+05:30"
    assert out["json"]["label"] == "November"


@needs_node
def test_label_and_choice_only_from_the_panel_and_excel_hides_the_label():
    out = run_page(SETUP + """
show("synthetic customers.csv");
openExportPanel("xlsx");
const excel = { label: !$("exportLabelField").classList.contains("hidden"), title: $("exportHeadline").textContent,
  includeDisabled: $("exportModeInclude").disabled };
openExportPanel("json");
$("exportLabelInput").value = "  December run ";
$("exportModeInclude").checked = true; $("exportModeCounts").checked = false;
confirmExport({ preventDefault() {} });
const json = JSON.parse(text(last()));
return { excel, label: json.label, mode: json.values_policy.mode,
  panelHidden: $("exportPanel").classList.contains("hidden") };
""")
    assert out["excel"] == {"label": False, "title": "Export to Excel (.xlsx)", "includeDisabled": False}
    assert out["label"] == "December run" and out["mode"] == "include_values"
    assert out["panelHidden"]


@needs_node
def test_changes_sheet_follows_the_values_policy():
    out = run_page(SETUP + """
show("synthetic customers.csv");
const base = JSON.parse(JSON.stringify(__profile));
base.columns[0].top_values = [{ value: "SYNTH-OLD-CITY", count: 40, percentage: 40 }];
const baseline = OpenProfileStore.save(base, { mode: "include_values" });
state.comparison = { fileName: "base.json", baseline, result: OpenProfileCompare.compare(baseline, state.profile) };
exportProfile("xlsx", "counts_only");
const counts = __sheets[__sheets.length - 1].map((s) => s.name);
const changes = __sheets[__sheets.length - 1][1].rows.flat().map((c) => c && typeof c === "object" ? String(c.value) : String(c));
return { counts, changes };
""")
    assert len(out["counts"]) == 2
    assert not any("SYNTH-" in c for c in out["changes"])


# ------------------------------------------------------------------ menu behaviour

@needs_node
def test_menu_works_by_keyboard():
    out = run_page(SETUP + """
show("synthetic customers.csv");
const key = (node, k) => { const e = { key: k, preventDefault() { e.prevented = true; }, stopPropagation() {} };
  (node._on.keydown || []).forEach((fn) => fn(e)); return e; };
const items = ["exportXlsxItem", "exportCsvItem", "exportJsonItem"].map((id) => $(id));
const at = () => items.indexOf(document.activeElement);
const steps = {};
key($("exportButton"), "ArrowDown");
steps.open = { open: !$("exportMenu").classList.contains("hidden"), expanded: $("exportButton")["aria-expanded"], at: at() };
key($("exportMenu"), "ArrowDown"); steps.down = at();
key($("exportMenu"), "End"); steps.end = at();
key($("exportMenu"), "ArrowDown"); steps.wrap = at();
key($("exportMenu"), "ArrowUp"); steps.up = at();
key($("exportMenu"), "Home"); steps.home = at();
key($("exportMenu"), "Escape");
steps.escape = { open: !$("exportMenu").classList.contains("hidden"), focus: document.activeElement === $("exportButton") };
key($("exportButton"), "ArrowUp"); steps.upOpens = at();
key($("exportMenu"), "Tab"); steps.tabCloses = $("exportMenu").classList.contains("hidden");
$("exportButton")._on.click.forEach((fn) => fn({}));
(items[1]._on.click || []).forEach((fn) => fn({ currentTarget: items[1] }));
steps.chosen = { menuHidden: $("exportMenu").classList.contains("hidden"),
  panelOpen: !$("exportPanel").classList.contains("hidden"), title: $("exportHeadline").textContent };
return steps;
""")
    assert out["open"] == {"open": True, "expanded": "true", "at": 0}
    assert (out["down"], out["end"], out["wrap"], out["up"], out["home"]) == (1, 2, 0, 2, 0)
    assert out["escape"] == {"open": False, "focus": True}
    assert out["upOpens"] == 2
    assert out["tabCloses"]
    assert out["chosen"] == {"menuHidden": True, "panelOpen": True, "title": "Export to CSV (.csv)"}


@needs_node
def test_export_is_off_while_results_are_partial():
    out = run_page(SETUP + """
show("synthetic customers.csv");
setPartialResults(true);
const during = { disabled: $("exportButton").disabled, menuHidden: $("exportMenu").classList.contains("hidden") };
setPartialResults(false);
return { during, after: $("exportButton").disabled };
""")
    assert out == {"during": {"disabled": True, "menuHidden": True}, "after": False}


def test_export_uses_no_browser_storage():
    app = _text(STATIC / "app.js")
    for name in ("exportProfile", "openExportPanel", "confirmExport", "toggleExportMenu"):
        body = re.search(r"function " + name + r"\(.*?\n\}\n", app, re.S)
        assert body, name
        assert "localStorage" not in body.group(0) and "sessionStorage" not in body.group(0)
    assert "localStorage" not in _text(STATIC / "profile-csv.js")


def test_export_menu_styles_cover_dark_mode_and_small_screens():
    css = _text(STATIC / "styles.css")
    assert ".export-menu" in css and '.export-menu [role="menuitem"]' in css
    rule = re.search(r"\.export-menu \{([^}]*)\}", css).group(1)
    assert "var(--" in rule   # theme colours, so dark mode follows
