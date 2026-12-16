"""What the page and the server tell users about where their file goes.

CSV/TXT are profiled in the browser and never uploaded (up to 1000 MB);
Excel workbooks are uploaded, profiled and deleted right afterwards.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import main

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
HARNESS = ROOT / "tests" / "js" / "saved_profile_harness.js"
NODE = shutil.which("node")
MB = 1024 * 1024

CSV_NOTE = "CSV and TXT files are profiled in this browser and never uploaded (up to 1000 MB)."
EXCEL_NOTE = (
    "Excel workbooks are uploaded to the server to be profiled and deleted right "
    "afterwards. For sensitive data, save the sheet as CSV first."
)


def excel_too_large(mb):
    return (f"This workbook is too large for the server (limit {mb} MB). "
            "Save it as CSV to profile it in the browser.")


def html():
    return (STATIC / "index.html").read_text(encoding="utf-8")


def app_js():
    return (STATIC / "app.js").read_text(encoding="utf-8")


def signin_notes():
    page = html()
    start = page.index("<h3>Good to know</h3>")
    return page[start:page.index("</ul>", start)]


def test_signin_panel_says_where_files_go():
    notes = signin_notes()
    assert CSV_NOTE in notes and EXCEL_NOTE in notes
    assert "above the upload limit" not in notes and "Smaller files" not in notes


def test_signin_limit_matches_the_browser_limit():
    assert "const BROWSER_MAX_FILE_BYTES = 1000 * 1024 * 1024;" in app_js()


def test_upload_hint_no_longer_mentions_a_local_api():
    match = re.search(r'id="uploadMessage"[^>]*>([^<]*)<', html())
    assert match and "local API" not in match.group(1)
    assert "browser" in match.group(1) and "Excel" in match.group(1)


def test_browser_results_message_no_longer_mentions_the_upload_limit():
    assert "file above the upload limit" not in app_js()


def test_server_rejects_a_large_workbook_with_the_new_message(monkeypatch, tmp_path):
    main.app.dependency_overrides[main.get_authenticated_email] = lambda: "testuser@example.com"
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 25 * MB)
    monkeypatch.setattr(main, "MAX_EXCEL_UPLOAD_BYTES", 5 * MB)

    response = TestClient(main.app).post(
        "/api/v1/excel/upload",
        files={"file": ("big.xlsx", b"x" * (5 * MB + 1), "application/octet-stream")},
    )

    assert response.status_code == 413
    assert response.json()["detail"] == excel_too_large(5)


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_page_rejects_a_large_workbook_with_the_new_message():
    script = """
state.uploadLimits = { max_upload_bytes: 25 * 1048576, max_excel_upload_bytes: 5 * 1048576 };
setFile({ name: "big.xlsx", size: 5 * 1048576 + 1 });
return { text: el.uploadMessage.textContent, disabled: el.detectButton.disabled };
"""
    result = subprocess.run(
        [NODE, str(HARNESS), str(STATIC)], input=json.dumps({"script": script}),
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["errors"] == []
    assert out["value"] == {"text": excel_too_large(5), "disabled": True}
