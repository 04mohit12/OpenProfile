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
LARGE_WARNING = (
    "Large file: it may run out of browser memory (about 400 MB is the usual limit, "
    "depending on the data). If it fails, split the file or run OpenProfile locally."
)
TOO_LARGE = (
    "This file is too large to profile in the browser (limit 500 MB). "
    "Split it, or run OpenProfile locally."
)

# Server limits as /upload-limits reports them on Render (25 MB, Excel 10 MB).
SETUP = """
state.uploadLimits = { max_upload_bytes: 25 * 1048576, max_excel_upload_bytes: 10 * 1048576 };
const calls = [];
profileTextFileInBrowser = async () => { calls.push("browser"); };
detectTextDelimiter = async () => { calls.push("server-csv"); };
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
    assert out == [300 * MB, 500 * MB, "undefined"]


@pytest.mark.parametrize("size, expected", [
    (300 * MB, "ok"),
    (300 * MB + 1, "large"),
    (500 * MB, "large"),
    (500 * MB + 1, "too-large"),
])
def test_browser_size_boundaries(size, expected):
    assert run_page(f"return browserFileSize({{ name: 'a.csv', size: {size} }});") == expected


def test_exactly_300_mb_profiles_without_warning():
    out = select_and_analyze("edge.csv", 300 * MB)
    assert out["calls"] == ["browser"]
    assert "Large file" not in out["selected"]["text"]


@pytest.mark.parametrize("size", [300 * MB + 1, 390 * MB, 500 * MB])
def test_300_to_500_mb_is_allowed_with_a_warning_before_starting(size):
    out = select_and_analyze("big.csv", size)
    assert LARGE_WARNING in out["selected"]["text"]
    assert out["selected"]["disabled"] is False
    assert out["calls"] == ["browser"]


@pytest.mark.parametrize("name", ["huge.csv", "huge.txt"])
def test_above_500_mb_is_blocked(name):
    out = select_and_analyze(name, 500 * MB + 1)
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
        assert "about 400 MB is the usual limit, depending on the data" in text
        assert "split the file or run OpenProfile locally" in text
    assert "ran out of memory" not in other and "Some other problem" in other


def test_dead_server_csv_function_is_removed():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "async function profileCsv(" not in js
    assert '"/profile/csv"' not in js
