"""The main app profiles CSV/TXT files above the upload limit in the browser.

The profiling itself is checked against the Python profiler outside this
suite (it needs a real browser); these tests cover the wiring the main app
depends on.
"""
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import main

STATIC = Path(__file__).resolve().parents[1] / "frontend" / "static"
client = TestClient(main.app)


def test_browser_profiler_is_served_as_javascript():
    # A module script is refused by the browser unless served as JavaScript.
    for path in ("/static/browser-profiler.js", "/static/lab/profile-rules.js"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert "javascript" in response.headers["content-type"], path


def test_main_page_loads_the_rules_before_the_app():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    rules = html.index('<script src="/static/lab/profile-rules.js" defer></script>')
    app = html.index('<script src="/static/app.js" defer></script>')
    assert rules < app


def test_only_csv_and_txt_above_the_limit_go_to_the_browser():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    start = js.index("function textFileOverLimit(")
    body = js[start:js.index("\n}\n", start)]
    assert '(fileType === "csv" || fileType === "txt")' in body
    assert "max_upload_bytes" in body and "max_excel_upload_bytes" not in body
    assert 'await import("/static/browser-profiler.js")' in js


def test_browser_path_refuses_files_with_bad_rows_like_the_server():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    start = js.index("async function profileTextFileInBrowser(")
    body = js[start:js.index("\n}\n", start)]
    assert "if (result.rejected_rows)" in body
    assert body.index("if (result.rejected_rows)") < body.index("renderResults(")
