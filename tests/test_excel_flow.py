"""Excel in the page: the workbook is deleted after one sheet is profiled.

The server deletes the workbook right after profiling (success or error), so
the page must say that another sheet needs a new upload, and must not offer
the sheet list again until the workbook is uploaded again. The real page
scripts run in Node with the fake DOM of tests/js/saved_profile_harness.js;
apiRequest is replaced by a stub, so nothing is uploaded.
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

AGAIN = "To profile another sheet, click Analyze dataset to upload the workbook again."

SETUP = """
state.uploadLimits = { max_upload_bytes: 25 * 1048576, max_excel_upload_bytes: 5 * 1048576 };
let profileFails = false;
const requests = [];
apiRequest = async (path, options) => {
  requests.push(path);
  if (path === "/excel/upload") {
    return { source_id: "id-1", filename: "book.xlsx", sheet_names: ["First", "Second"],
             default_sheet: "First" };
  }
  if (profileFails) throw new Error("synthetic failure");
  return { filename: "book.xlsx", sheet_name: "First", profiling: {} };
};
fileFormData = (file) => ({ file });
renderResults = () => {};
navigateTo = () => {};
const excel = () => ({ text: el.excelMessage.textContent, cls: el.excelMessage.className,
                       sourceId: state.excelSourceId, sheetDisabled: el.sheetSelect.disabled,
                       buttonDisabled: el.excelProfileButton.disabled });
setFile({ name: "book.xlsx", size: 1024 });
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


def test_upload_says_the_workbook_is_deleted_after_profiling():
    out = run_page("await uploadExcel(); return excel();")
    assert "deleted from the server right after profiling" in out["text"]
    assert out["sheetDisabled"] is False and out["buttonDisabled"] is False


@pytest.mark.parametrize("fails", [False, True])
def test_after_profiling_another_sheet_needs_a_new_upload(fails):
    out = run_page(f"""
await uploadExcel();
profileFails = {json.dumps(fails)};
await profileExcel();
return excel();
""")
    assert AGAIN in out["text"]
    assert out["sourceId"] is None
    assert out["sheetDisabled"] is True and out["buttonDisabled"] is True
    if fails:
        assert "synthetic failure" in out["text"] and out["cls"] == "error"


def test_uploading_again_offers_the_sheets_again():
    out = run_page("""
await uploadExcel();
await profileExcel();
await analyzeSelectedFile();
return { state: excel(), requests };
""")
    assert out["requests"] == ["/excel/upload", "/excel/profile", "/excel/upload"]
    assert out["state"]["sourceId"] == "id-1"
    assert out["state"]["sheetDisabled"] is False and out["state"]["buttonDisabled"] is False
