"""Tests for frontend/static/value-display.js (how values with hidden whitespace are shown).

The JavaScript tests need Node.js; they are skipped if `node` is not installed.
The page-wiring tests always run.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "frontend" / "static"
HELPER = STATIC / "value-display.js"
NODE = shutil.which("node")


def show_spaces(values):
    script = (
        "const { showSpaces } = require(process.argv[1]);"
        "const values = JSON.parse(process.argv[2]);"
        "process.stdout.write(JSON.stringify(values.map(showSpaces)));"
    )
    result = subprocess.run(
        [NODE, "-e", script, str(HELPER), json.dumps(values)],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(result.stdout)


needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


@needs_node
def test_double_space_is_visible_and_differs_from_single_space():
    single, double = show_spaces(["AKASH KUMAR", "AKASH  KUMAR"])
    assert single == {"text": "AKASH KUMAR", "flagged": False, "note": ""}
    assert double["text"] == "AKASH··KUMAR"
    assert double["flagged"] is True
    assert single["text"] != double["text"]


@needs_node
def test_leading_and_trailing_spaces_are_marked():
    leading, trailing, both = show_spaces([" PATNA", "PATNA ", "  PATNA  "])
    assert leading["text"] == "·PATNA"
    assert trailing["text"] == "PATNA·"
    assert both["text"] == "··PATNA··"
    assert leading["flagged"] and trailing["flagged"] and both["flagged"]


@needs_node
def test_tab_line_break_and_non_breaking_space_are_marked():
    tab, newline, crlf, nbsp = show_spaces(["A\tB", "A\nB", "A\r\nB", "A B"])
    assert tab["text"] == "A⇥B"
    assert newline["text"] == "A↵B"
    assert crlf["text"] == "A↵↵B"
    assert nbsp["text"] == "A⍽B"
    assert all(item["flagged"] for item in (tab, newline, crlf, nbsp))


@needs_node
def test_whitespace_only_value_is_all_marks():
    (spaces,) = show_spaces(["   "])
    assert spaces == {
        "text": "···",
        "flagged": True,
        "note": "Contains extra spaces or hidden whitespace (shown as · ⇥ ↵ ⍽)",
    }


@needs_node
def test_normal_values_are_unchanged():
    values = ["", "MUZAFFARPUR", "DR.", "ÉCOLE PRIMÄR", "MD SPECIALTY- PAEDIATRICS", "2021-05-20 15:44:22.000"]
    results = show_spaces(values)
    assert [r["text"] for r in results] == values
    assert not any(r["flagged"] for r in results)


def test_main_app_loads_helper_before_app_js():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    helper = html.index('<script src="/static/value-display.js" defer></script>')
    app = html.index('<script src="/static/app.js" defer></script>')
    assert helper < app


def test_duckdb_page_loads_helper_and_uses_it():
    html = (STATIC / "lab" / "duckdb.html").read_text(encoding="utf-8")
    assert '<script src="/static/value-display.js"></script>' in html
    assert html.index("/static/value-display.js") < html.index('<script type="module">')
    assert "OpenProfileDisplay.showSpaces" in html


def test_main_app_uses_helper_for_top_values():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "OpenProfileDisplay.showSpaces" in js
