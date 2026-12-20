"""Progressive results: the columns show while keys and relationships are checked.

The browser engine calls options.onPartial once, after the column loop and
before the key and relationship checks, with the result known by then. The
page shows those columns at once, keeps Save, Compare and Export off, and the
final result replaces them. tools/compare_engines.py checks on real runs that
the early columns equal the final ones. Synthetic data only.
"""
import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
ENGINE = STATIC / "browser-profiler.js"
INDEX = STATIC / "index.html"
CSS = STATIC / "styles.css"
HARNESS = ROOT / "tests" / "js" / "saved_profile_harness.js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

TOOL = ROOT / "tools" / "compare_engines.py"
spec = importlib.util.spec_from_file_location("compare_engines_progressive", TOOL)
compare_engines = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare_engines)


def _text(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


# ---- Engine ----

def test_engine_reports_partial_result_after_columns_and_before_keys():
    js = _text(ENGINE)
    start = js.index("async function profileOnce(")
    body = js[start:js.index("\nconst profileSql", start)]
    call = body.index("options.onPartial(")
    assert body.rindex('report(`Profiling columns') < call < body.index("await keyAnalysis(conn")
    partial = body[call:body.index(");", call)]
    assert "partial: true" in partial
    assert "key_analysis: null" in partial and "relationships: null" in partial


def test_engine_partial_columns_are_a_copy():
    # The key and relationship checks must not change what the page already shows.
    js = _text(ENGINE)
    assert "structuredClone(profiledColumns)" in js


# ---- compare_engines checks the early result on every real run ----

def test_compare_engines_harness_collects_the_partial_result():
    page = compare_engines.HARNESS_PAGE
    assert "onPartial" in page and "partials" in page


FINAL = {"total_rows": 3, "total_columns": 1, "duplicate_row_count": 0, "rejected_rows": 0,
         "key_analysis": {"keys": []}, "relationships": {"rules": []},
         "columns": [{"name": "a", "null_count": 0}]}


def early(**change):
    partial = {k: v for k, v in FINAL.items() if k not in ("key_analysis", "relationships")}
    partial.update(partial=True, key_analysis=None, relationships=None)
    partial.update(change)
    return partial


def test_partial_equal_to_final_passes():
    assert compare_engines.partial_problems({"partials": 1, "partial": early()}, FINAL) == []


@pytest.mark.parametrize("outcome", [
    {"partials": 0, "partial": None},
    {"partials": 2, "partial": early()},
    {"partials": 1, "partial": early(columns=[{"name": "a", "null_count": 1}])},
    {"partials": 1, "partial": early(total_rows=4)},
    {"partials": 1, "partial": early(partial=False)},
])
def test_partial_that_differs_or_is_missing_is_a_problem(outcome):
    assert compare_engines.partial_problems(outcome, FINAL)


def test_other_harness_pages_without_partials_are_not_checked():
    assert compare_engines.partial_problems({}, FINAL) == []


# ---- Page ----

def test_page_has_the_partial_note_and_pending_tab_texts():
    html = _text(INDEX)
    assert re.search(r'id="partialNote"[^>]*role="status"', html)
    assert 'class="partial-note hidden"' in html
    assert html.count('class="tab-pending"') == 2
    css = _text(CSS)
    assert ".is-partial .tab-empty" in css and ".is-partial .tab-pending" in css
    assert ".button-secondary:disabled" in css   # Save, Compare and Export look off


def run_page(script):
    done = subprocess.run([NODE, str(HARNESS), str(STATIC)], input=json.dumps({"script": script}),
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["errors"] == [], out["errors"]
    return out["value"]


RESULT = {
    "engine": "duckdb-wasm test", "delimiter_character": ",", "total_rows": 1000, "total_columns": 2,
    "distinct_row_count": 1000, "duplicate_row_count": 0, "duplicate_row_percentage": 0.0,
    "rejected_rows": 0, "extra_field_rows": 0, "rejected_examples": [],
    "columns": [
        {"name": "customer_id", "inferred_type": "Identifier", "null_count": 0, "blank_count": 0,
         "completeness_percentage": 100.0},
        {"name": "email", "inferred_type": "Email", "validation_type": "Email", "null_count": 0,
         "blank_count": 0, "invalid_count": 3, "validity_percentage": 99.7, "completeness_percentage": 100.0},
    ],
}
FINAL_PAGE = {**RESULT,
              "key_analysis": {"keys": [{"columns": ["customer_id"], "identifier_like": True}],
                               "search_complete": True, "rows_checked": 1000, "eligible_columns": ["customer_id"]},
              "relationships": {"rules": [], "exceptions": [], "search_complete": True}}
PARTIAL_PAGE = {**RESULT, "partial": True, "key_analysis": None, "relationships": None}


def profile(partial=PARTIAL_PAGE, final=FINAL_PAGE, before_final="", after_partial="return FINAL;"):
    return run_page(f"""
globalThis.performance = {{ now: () => 0 }};
globalThis.setInterval = () => 0;
globalThis.clearInterval = () => {{}};
const PARTIAL = {json.dumps(partial)};
const FINAL = {json.dumps(final)};
const snap = () => ({{
  columns: state.columns.length,
  partial: Boolean(state.profile && state.profile.partial),
  profile: Boolean(state.profile),
  results: !el.resultsPanel.classList.contains("hidden"),
  note: !$("partialNote").classList.contains("hidden"),
  isPartial: el.resultsPanel.classList.contains("is-partial"),
  disabled: ["saveProfileButton", "compareButton", "exportExcelButton"].map((id) => $(id).disabled),
  complete: !$("profileCompleteTag").classList.contains("hidden"),
  keys: !$("keyPanel").classList.contains("hidden"),
  dup: !$("dupPanel").classList.contains("hidden"),
  tab: state.tab,
  busy: state.browserProfiling,
  upload: el.uploadMessage.textContent,
}});
const seen = {{}};
loadBrowserEngine = async () => ({{
  startEngine: async () => {{}},
  cancel: async () => {{}},
  profileFile: async (file, delimiter, onStatus, options) => {{
    seen.options = Object.keys(options || {{}}).sort();
    if (PARTIAL) options.onPartial(PARTIAL);
    seen.during = snap();
    {before_final}
    {after_partial}
  }},
}});
state.file = {{ name: "synthetic.csv", size: 1000 }};
state.fileType = "csv";
await profileTextFileInBrowser();
for (let i = 0; i < 20; i++) await Promise.resolve();   // let the duplicate panel settle
seen.after = snap();
return seen;
""")


@needs_node
def test_columns_show_before_keys_and_relationships():
    out = profile()
    assert out["options"] == ["onPartial"]
    during = out["during"]
    assert during["results"] and during["columns"] == 2 and during["partial"] and during["busy"]
    assert during["note"] and during["isPartial"]
    assert during["disabled"] == [True, True, True]   # Save, Compare, Export wait
    assert not during["complete"] and not during["keys"] and not during["dup"]
    after = out["after"]
    assert after["columns"] == 2 and not after["partial"] and not after["busy"]
    assert not after["note"] and not after["isPartial"]
    assert after["disabled"] == [False, False, False]
    assert after["complete"] and after["keys"]
    assert after["tab"] == "overview"
    assert "Profiled in this browser" in after["upload"]


@needs_node
def test_final_result_keeps_the_tab_the_user_opened():
    out = profile(before_final='showTab("columns");')
    assert out["after"]["tab"] == "columns" and not out["after"]["partial"]


@needs_node
def test_without_a_partial_the_final_result_opens_the_overview():
    out = profile(partial=None, before_final='state.tab = "columns";')
    assert out["after"]["tab"] == "overview" and out["after"]["results"]


@needs_node
def test_partial_with_rejected_rows_is_not_shown():
    rejected = {"rejected_rows": 2, "rejected_examples": [{"line": 3, "error": "TOO_MANY_COLUMNS", "text": ""}]}
    out = profile(partial={**PARTIAL_PAGE, **rejected}, final={**FINAL_PAGE, **rejected})
    # (the fake page starts with the results panel showing: check the profile)
    assert not out["during"]["profile"] and out["during"]["columns"] == 0
    assert not out["after"]["profile"] and out["after"]["columns"] == 0
    assert "wrong number of fields" in out["after"]["upload"]


@needs_node
def test_a_failure_after_the_partial_removes_the_early_results():
    out = profile(after_partial='throw new Error("Out of memory");')
    assert out["during"]["results"]
    after = out["after"]
    assert not after["results"] and not after["profile"] and after["columns"] == 0
    assert not after["note"] and not after["isPartial"] and after["disabled"] == [False, False, False]


@needs_node
def test_cancel_after_the_partial_removes_the_early_results():
    out = profile(after_partial='await el.cancelBrowserButton._on.click[0](); return new Promise(() => {});')
    after = out["after"]
    assert "Cancelled" in after["upload"]
    assert not after["results"] and not after["profile"] and not after["isPartial"]


@needs_node
def test_new_dataset_during_the_checks_drops_the_final_result():
    out = profile(before_final="resetWorkspace();")
    after = out["after"]
    assert not after["results"] and not after["profile"] and not after["isPartial"]
