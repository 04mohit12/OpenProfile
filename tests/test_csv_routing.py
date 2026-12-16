"""Every CSV/TXT file is profiled in the browser; Excel goes to the server.

The real page scripts run in Node with the fake DOM of
tests/js/saved_profile_harness.js (script mode). The profiling functions are
replaced by recorders, so these tests check only which path is taken and what
the page says. Files are fake objects with a name and a size: no data.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
HARNESS = ROOT / "tests" / "js" / "saved_profile_harness.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

MB = 1024 * 1024
LARGE_NOTICE = (
    "Large file: it will be profiled in several passes over the file, which takes about {time}. "
    "Needs about 6 GB of free memory - close other tabs and apps first. "
    "Nothing is uploaded or stored. Click Analyze dataset to start; you can cancel at any time."
)
TOO_LARGE = (
    "This file is too large to profile in the browser (limit 1000 MB). "
    "Split it, or run OpenProfile locally."
)

# Server limits as /upload-limits reports them on Render (25 MB, Excel 5 MB).
SETUP = """
state.uploadLimits = { max_upload_bytes: 25 * 1048576, max_excel_upload_bytes: 5 * 1048576 };
const calls = [];
const realProfileTextFileInBrowser = profileTextFileInBrowser;
profileTextFileInBrowser = async () => { calls.push("browser"); };
uploadExcel = async () => { calls.push("excel"); };
const msg = () => ({ text: el.uploadMessage.textContent, cls: el.uploadMessage.className,
                     disabled: el.detectButton.disabled });
"""


def run_page(script):
    result = subprocess.run(
        [NODE, str(HARNESS), str(STATIC)],
        input=json.dumps({"script": SETUP + script}),
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["errors"] == [], out["errors"]
    return out["value"]


def select_and_analyze(name, size):
    return run_page(f"""
setFile({{ name: {json.dumps(name)}, size: {size} }});
const selected = msg();
await analyzeSelectedFile();
return {{ selected, calls }};
""")


@pytest.mark.parametrize("name", ["small.csv", "small.txt", "UPPER.CSV"])
def test_small_csv_and_txt_files_are_profiled_in_the_browser(name):
    out = select_and_analyze(name, 1 * MB)
    assert out["calls"] == ["browser"]


def test_csv_between_upload_limit_and_300_mb_goes_to_the_browser_without_warning():
    out = select_and_analyze("mid.csv", 100 * MB)
    assert out["calls"] == ["browser"]
    assert "Large file" not in out["selected"]["text"]
    assert out["selected"]["cls"] == "success"


@pytest.mark.parametrize("name", ["book.xlsx", "book.xls"])
def test_excel_still_goes_to_the_server(name):
    out = select_and_analyze(name, 1 * MB)
    assert out["calls"] == ["excel"]


def test_size_limit_constants():
    out = run_page("return [BROWSER_LARGE_FILE_BYTES, BROWSER_MAX_FILE_BYTES, typeof LARGE_BROWSER_FILE_BYTES];")
    assert out == [300 * MB, 1000 * MB, "undefined"]


@pytest.mark.parametrize("size, expected", [
    (300 * MB, "ok"),
    (300 * MB + 1, "large"),
    (500 * MB, "large"),
    (800 * MB, "large"),
    (1000 * MB, "large"),
    (1000 * MB + 1, "too-large"),
])
def test_browser_size_boundaries(size, expected):
    assert run_page(f"return browserFileSize({{ name: 'a.csv', size: {size} }});") == expected


def test_exactly_300_mb_profiles_without_warning():
    out = select_and_analyze("edge.csv", 300 * MB)
    assert out["calls"] == ["browser"]
    assert "Large file" not in out["selected"]["text"]


@pytest.mark.parametrize("size, time", [
    (300 * MB + 1, "4-7 minutes"), (390 * MB, "5-8 minutes"), (800 * MB, "12-16 minutes"), (1000 * MB, "15-20 minutes"),
])
def test_300_to_1000_mb_is_allowed_with_a_notice_before_starting(size, time):
    out = select_and_analyze("big.csv", size)
    assert out["selected"]["text"] == LARGE_NOTICE.format(time=time)
    assert out["selected"]["cls"] == "warning"   # amber, not the red error style
    assert out["selected"]["disabled"] is False
    assert out["calls"] == ["browser"]


def test_warning_style_is_cleared_for_the_next_file():
    out = run_page("""
setFile({ name: "big.csv", size: 400 * 1048576 });
const first = el.uploadMessage.className;
setFile({ name: "small.csv", size: 1024 });
return [first, el.uploadMessage.className];
""")
    assert out == ["warning", "success"]


@pytest.mark.parametrize("name", ["huge.csv", "huge.txt"])
def test_above_1000_mb_is_blocked(name):
    out = select_and_analyze(name, 1000 * MB + 1)
    assert out["selected"]["text"] == TOO_LARGE
    assert out["selected"]["cls"] == "error"
    assert out["selected"]["disabled"] is True
    assert out["calls"] == []


def test_out_of_memory_message_gives_the_same_next_steps():
    out = run_page("""
return [
  browserFailureMessage("Out of Memory Error: failed to allocate data of size 32.0 MiB (3.1 GiB/3.1 GiB used)"),
  browserFailureMessage("RangeError: Array buffer allocation failed"),
  browserFailureMessage("Some other problem"),
];
""")
    oom, buffer, other = out
    for text in (oom, buffer):
        assert text.startswith("The browser ran out of memory for this file")
        assert "Close other tabs and apps and try again" in text
        assert "split the file or run OpenProfile locally" in text
    assert "ran out of memory" not in other and "Some other problem" in other


def test_dead_server_csv_function_is_removed():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "async function profileCsv(" not in js
    assert '"/profile/csv"' not in js


# ---- Delimiter choice and single-column message (browser path) ----

# A fake engine: records the delimiter it was given and returns RESULT.
ENGINE = """
globalThis.performance = { now: () => 0 };
globalThis.setInterval = () => 0;
globalThis.clearInterval = () => {};
const given = [];
const shown = [];
loadBrowserEngine = async () => ({
  startEngine: async () => {},
  cancel: async () => {},
  profileFile: async (file, delimiter) => { given.push(delimiter); return RESULT; },
});
renderResults = (data, name) => { shown.push({ delimiter: data.delimiter, browser: data.profiled_in_browser }); };
navigateTo = () => {};
"""


def run_browser_profile(result, chosen=None, name="data.csv"):
    choose = f"el.browserDelimiterSelect.value = {json.dumps(chosen)};" if chosen is not None else ""
    return run_page(f"""
const RESULT = {json.dumps(result)};
{ENGINE}
setFile({{ name: {json.dumps(name)}, size: 1024 }});
{choose}
await realProfileTextFileInBrowser();
return {{ given, shown, upload: el.uploadMessage.textContent, results: el.resultsMessage.textContent }};
""")


def engine_result(columns, delimiter):
    return {"total_rows": 3, "total_columns": columns, "delimiter_character": delimiter,
            "rejected_rows": 0, "rejected_examples": [], "columns": []}


def options(html, select_id):
    start = html.index(f'<select id="{select_id}">')
    block = html[start:html.index("</select>", start)]
    import re
    return re.findall(r'<option value="([^"]*)">([^<]*)</option>', block)


def test_browser_delimiter_choice_has_auto_and_the_server_options():
    import html as html_lib
    from backend.app.services.delimiter_detector import SUPPORTED_DELIMITERS

    html = (STATIC / "index.html").read_text(encoding="utf-8")
    browser = options(html, "browserDelimiterSelect")
    assert browser[0] == ("auto", "Detect automatically")
    assert [v for v, _ in browser[1:]] == [",", ";", "|", "&#9;", " "]
    # Every delimiter the server routes accept, and no other.
    assert {html_lib.unescape(v) for v, _ in browser[1:]} == set(SUPPORTED_DELIMITERS)
    assert 'id="browserDelimiterRow"' in html


def test_delimiter_choice_is_shown_for_csv_and_txt_only_and_resets_to_auto():
    out = run_page("""
const row = () => el.browserDelimiterRow.classList.contains("hidden");
el.browserDelimiterSelect.value = ";";
setFile({ name: "a.csv", size: 10 });
const csv = [row(), el.browserDelimiterSelect.value];
setFile({ name: "a.txt", size: 10 });
const txt = row();
setFile({ name: "a.xlsx", size: 10 });
const xlsx = row();
setFile({ name: "huge.csv", size: 1100 * 1048576 });
const huge = row();
return { csv, txt, xlsx, huge };
""")
    assert out["csv"] == [False, "auto"]
    assert out["txt"] is False
    assert out["xlsx"] is True
    assert out["huge"] is True


@pytest.mark.parametrize("chosen, expected", [(None, "auto"), ("auto", "auto"), (";", ";"), ("\t", "\t"), (" ", " ")])
def test_chosen_delimiter_is_passed_to_the_engine(chosen, expected):
    out = run_browser_profile(engine_result(3, expected if expected != "auto" else ","), chosen)
    assert out["given"] == [expected]
    assert out["shown"][0]["browser"] is True


def test_single_column_file_with_auto_says_no_delimiter_was_found():
    out = run_browser_profile(engine_result(1, None))
    assert out["shown"][0]["delimiter"] == "None (single column)"
    assert "Single-column file: no delimiter was detected, so it was profiled as one column." in out["results"]
    assert "choose the delimiter and click Analyze dataset again" in out["results"]


def test_single_column_file_with_a_chosen_delimiter_says_it_did_not_split():
    out = run_browser_profile(engine_result(1, "|"), "|")
    assert "Single-column file: the chosen delimiter did not split it into columns." in out["results"]


def test_multi_column_file_has_no_single_column_message():
    out = run_browser_profile(engine_result(4, ","))
    assert "Single-column" not in out["results"] + out["upload"]


# ------------------------------------------------------------
# The server delimiter flow is no longer used by the page
# ------------------------------------------------------------

def test_unused_server_delimiter_ui_is_removed():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    for name in ("detectTextDelimiter", "profileTextWithDelimiter", "applyDelimiter",
                 "formatPreview", "isSingleColumnFile", "state.detection", "/delimiters/"):
        assert name not in js, name
    for element_id in ("detectionPanel", "delimiterSelect", "overrideButton", "profileButton",
                       "profileMessage", "warningPanel", "warningMessage", "sampleRows",
                       "delimiterValue", "detectedDelimiter", "confidence"):
        assert f'id="{element_id}"' not in html, element_id
        assert f'$("{element_id}")' not in js, element_id
    for css_class in ("detection-grid", "mini-stat", "sample-wrap", "warning-panel"):
        assert css_class not in html and css_class not in css, css_class


def test_server_csv_routes_are_kept():
    from backend.app import main

    paths = {route.path for route in main.app.routes}
    assert {"/api/v1/delimiters/detect", "/api/v1/delimiters/confirm-and-profile",
            "/api/v1/profile/csv"} <= paths


# ---- Large files (300-800 MB): several passes, progress by step, no storage ----

# A fake engine for the large-file path: reports two steps of a multi-pass run
# and records the options it was given and any use of browser storage.
LARGE_ENGINE = """
globalThis.performance = { now: () => 0 };
globalThis.setInterval = () => 0;
globalThis.clearInterval = () => {};
const optionsGiven = [];
const statuses = [];
const stored = [];
const realSetItem = localStorage.setItem;
localStorage.setItem = (k, v) => { stored.push("localStorage:" + k); };
globalThis.sessionStorage = { setItem: (k) => stored.push("sessionStorage:" + k) };
globalThis.indexedDB = { open: (name) => { stored.push("indexedDB:" + name); return {}; } };
navigator.storage = { getDirectory: async () => { stored.push("opfs"); return {}; } };
loadBrowserEngine = async () => ({
  startEngine: async () => {},
  cancel: async () => {},
  profileFile: async (file, delimiter, onStatus, options) => {
    optionsGiven.push(options || null);
    onStatus("Looking for repeated rows\u2026", { step: "read", done: 0, total: 3, pass: 2, passes: 6 });
    statuses.push(el.uploadMessage.textContent);
    onStatus("Profiling columns\u2026 1 of 3", { step: "columns", done: 1, total: 3, pass: 3, passes: 6 });
    statuses.push(el.uploadMessage.textContent);
    statuses.push([el.browserProgress.value, el.browserProgress.max]);
    return RESULT;
  },
});
renderResults = () => {};
navigateTo = () => {};
"""


def run_large_profile(size):
    return run_page(f"""
const RESULT = {json.dumps(engine_result(3, ","))};
{LARGE_ENGINE}
setFile({{ name: "big.csv", size: {size} }});
await realProfileTextFileInBrowser();
return {{ optionsGiven, statuses, stored, cancel: el.cancelBrowserButton.className }};
""")


def test_large_file_is_profiled_in_several_passes_with_step_progress():
    out = run_large_profile(500 * MB)
    assert out["optionsGiven"] == [{"multipass": True}]
    assert out["statuses"][0].startswith("Step 2 of 6: Looking for repeated rows")
    assert out["statuses"][1].startswith("Step 3 of 6: Profiling columns")
    assert "of about 7-10 minutes" in out["statuses"][1]
    assert out["statuses"][2] == [2, 6]   # steps finished, of all steps


def test_large_file_path_writes_nothing_to_browser_storage():
    # Data stays in memory: no OPFS, IndexedDB, localStorage or sessionStorage.
    out = run_large_profile(800 * MB)
    assert out["stored"] == []


def test_files_up_to_300_mb_are_profiled_in_one_pass():
    out = run_large_profile(300 * MB)
    assert out["optionsGiven"] == [{}]
