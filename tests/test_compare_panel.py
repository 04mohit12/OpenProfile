"""Changes panel, metric deltas and the explorer "Change" column.

The panel helpers live in profile-compare.js (Node tests); the page wiring is
checked statically, like test_ui_layout.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
COMPARE = STATIC / "profile-compare.js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def _text(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _js_function(name):
    match = re.search(r"function " + name + r"\([^)]*\) \{\n.*?\n\}\n", _text(STATIC / "app.js"), re.S)
    assert match, name
    return match.group(0)


def run(expression, payload=None):
    script = (
        "const C = require(process.argv[1]);"
        "const p = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        f"process.stdout.write(JSON.stringify({expression}));"
    )
    result = subprocess.run(
        [NODE, "-e", script, str(COMPARE)],
        input=json.dumps(payload or {}), capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(result.stdout)


def column(name, **extra):
    base = {"name": name, "inferred_type": "Text", "total_rows": 1000, "null_count": 0, "blank_count": 0,
            "completeness_percentage": 100.0, "distinct_count": 50, "is_unique": False}
    base.update(extra)
    return base


def profile(columns, rows=1000):
    return {"total_rows": rows, "total_columns": len(columns), "duplicate_row_count": 0,
            "duplicate_row_percentage": 0.0, "columns": columns}


BASE = profile([column("mdm_id", inferred_type="Identifier", distinct_count=1000, is_unique=True),
                column("email"), column("city")])
CURR = profile([column("mdm_id", inferred_type="Identifier", distinct_count=1000, is_unique=True),
                column("email", completeness_percentage=90.0, null_count=100),
                column("city", completeness_percentage=98.5, null_count=15)])


# ---------------------------------------------------------------- helpers

@needs_node
@pytest.mark.parametrize("before, after, expected", [
    (1000, 1100, "+100 (+10%)"),
    (2000, 1990, "-10 (-0.5%)"),
    (1200000, 1212430, "+12,430 (+1.04%)"),
    (5, 5, "no change"),
    (None, 5, ""),
    (0, 5, "+5"),
])
def test_delta_text(before, after, expected):
    assert run("C.deltaText(p.before, p.after)", {"before": before, "after": after}) == expected


@needs_node
@pytest.mark.parametrize("before, after, expected", [
    (90.0, 85.5, "-4.5 pp"),
    (85.5, 90.0, "+4.5 pp"),
    (90.0, 90.0, "no change"),
    (None, 90.0, ""),
])
def test_points_delta_text(before, after, expected):
    assert run("C.pointsDeltaText(p.before, p.after)", {"before": before, "after": after}) == expected


@needs_node
def test_sections_follow_the_area_order_and_skip_empty_areas():
    sections = run("C.sections(C.compare(p.b, p.c), 'all')", {"b": BASE, "c": CURR})
    assert [s["area"] for s in sections] == ["completeness"]
    assert sections[0]["title"] == "Completeness"
    assert [c["column"] for c in sections[0]["changes"]] == ["email", "city"]


@needs_node
def test_significant_filter_keeps_only_significant_changes():
    sections = run("C.sections(C.compare(p.b, p.c), 'significant')", {"b": BASE, "c": CURR})
    assert [[c["column"] for c in s["changes"]] for s in sections] == [["email"]]


@needs_node
def test_column_chip_shows_the_highest_level_and_the_checks():
    chips = run("['mdm_id', 'email', 'city'].map((n) => C.columnChip(C.compare(p.b, p.c), n))",
                {"b": BASE, "c": CURR})
    assert chips[0] is None
    assert chips[1]["level"] == "significant" and chips[1]["text"] == "Significant"
    assert "Completeness dropped" in chips[1]["title"]
    assert chips[2] == {"level": "notable", "text": "Notable", "title": "Completeness dropped: 100% to 98.5% (-1.5 pp)"}


@needs_node
def test_column_chip_ignores_info_only_changes():
    base = profile([column("a"), column("b")])
    curr = profile([column("b"), column("a")])
    assert run("C.columnChip(C.compare(p.b, p.c), 'a')", {"b": base, "c": curr}) is None


@needs_node
def test_change_line_text():
    line = run("C.changeLine(C.compare(p.b, p.c).changes[0])", {"b": BASE, "c": CURR})
    assert line == "email - Completeness dropped: 100% to 90% (-10 pp)"


# ---------------------------------------------------------------- page

def test_page_loads_the_comparison_before_the_app():
    html = _text(STATIC / "index.html")
    assert html.index('src="/static/profile-store.js"') < html.index('src="/static/profile-compare.js"') \
        < html.index('src="/static/app.js"')


def test_changes_panel_sits_under_the_metrics_and_above_the_row_key():
    html = _text(STATIC / "index.html")
    assert html.index('class="metrics-grid"') < html.index('id="changesPanel"') < html.index('id="keyPanel"')


def test_changes_panel_content():
    html = _text(STATIC / "index.html")
    panel = html[html.index('id="changesPanel"'):html.index('id="keyPanel"')]
    assert "changes since baseline" in panel.lower()
    for needle in ["Compares profiles, not individual records.", 'id="changesVerdict"',
                   'id="changesStrip"', 'id="changesWarning"', 'id="changesBody"', 'name="changesFilter"',
                   'value="significant"', 'value="all"', "How changes are rated", 'id="changesRated"',
                   'id="clearComparisonButton"']:
        assert needle in panel, needle


def test_compare_button_opens_a_saved_profile_picker():
    html = _text(STATIC / "index.html")
    actions = html[html.index('class="dataset-actions"'):html.index('id="savePanel"')]
    assert 'id="compareButton"' in actions and 'id="compareInput"' in actions
    assert re.search(r'id="compareInput"[^>]*accept="\.json', actions)


def test_explorer_has_a_change_column():
    html = _text(STATIC / "index.html")
    head = re.search(r"<thead>(.*?)</thead>", html[html.index('id="explorerSection"'):], re.S).group(1)
    assert head.count("<th") == 7 and "<th>Change</th>" in head
    assert 'colspan="7"' in html and 'colspan="6"' not in html
    table = _js_function("renderColumnTable")
    assert "cell.colSpan = 7" in table
    assert "OpenProfileCompare.columnChip(" in table


def test_thresholds_come_from_the_one_table():
    panel = _js_function("renderComparison")
    assert "OpenProfileCompare.thresholdRows()" in panel
    assert "OpenProfileCompare.sections(" in panel
    assert not re.search(r"\d+ pp", panel)


def test_metric_cards_show_deltas():
    html = _text(STATIC / "index.html")
    for name in ["totalRowsDelta", "totalColumnsDelta", "overallCompletenessDelta", "columnsWithNullsDelta"]:
        assert f'id="{name}"' in html, name
    panel = _js_function("renderComparison")
    assert "OpenProfileCompare.deltaText(" in panel and "OpenProfileCompare.pointsDeltaText(" in panel


def test_a_new_profile_or_reset_clears_the_comparison():
    assert "clearComparison(" in _js_function("renderResults")
    assert "clearComparison(" in _js_function("resetWorkspace")
    clear = _js_function("clearComparison")
    assert "state.comparison = null" in clear and "changesPanel" in clear


def test_compare_uses_the_saved_file_as_baseline():
    body = _js_function("compareWithSaved")
    assert "OpenProfileStore.load(" in body
    assert re.search(r"OpenProfileCompare\.compare\(\s*baseline,", body)
    app = _text(STATIC / "app.js")
    assert '$("compareInput").addEventListener("change", compareWithSaved)' in app
    assert '$("clearComparisonButton").addEventListener("click"' in app


def test_panel_styles_use_tokens_only():
    css = _text(STATIC / "styles.css")
    rules = re.findall(r"\n(\.(?:changes|change-)[^{]*)\{([^}]*)\}", css)
    assert rules, "no changes-panel rules"
    for selector, body in rules:
        assert not re.search(r"#[0-9a-fA-F]{3,6}\b|rgb", body), selector


def test_comparison_script_stays_ascii():
    text = COMPARE.read_text(encoding="utf-8")
    assert all(ord(ch) < 128 for ch in text)
