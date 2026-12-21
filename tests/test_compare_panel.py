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
    assert "Filled share dropped" in chips[1]["title"]
    assert chips[2] == {"level": "notable", "text": "Notable",
                        "title": "Filled share dropped: 100% \u2192 98.5% (-1.5 pp)"}


@needs_node
def test_column_chip_ignores_info_only_changes():
    base = profile([column("a"), column("b")])
    curr = profile([column("b"), column("a")])
    assert run("C.columnChip(C.compare(p.b, p.c), 'a')", {"b": base, "c": curr}) is None


# ---------------------------------------------------------------- row wording
# One row per change: level | column | what changed | baseline -> current, change.
# The panel, inspector, chip and Excel sheet all use C.changeRow.

ARROW = "\u2192"
DASH = "\u2014"


def rows_for(base, curr):
    return run("C.compare(p.b, p.c).changes.map(C.changeRow)", {"b": base, "c": curr})


def row(base, curr, text):
    found = [r for r in rows_for(base, curr) if r["text"] == text]
    assert found, (text, [r["text"] for r in rows_for(base, curr)])
    return found[0]


@needs_node
def test_row_for_a_column_change_does_not_repeat_the_column_name():
    r = row(BASE, CURR, "Filled share dropped")
    assert r == {"level": "significant", "area": "completeness", "column": "email",
                 "text": "Filled share dropped", "values": f"100% {ARROW} 90%", "change": "-10 pp"}


@needs_node
def test_file_level_rows_say_file():
    r = row(profile([column("a")]), profile([column("a")], rows=1100), "Row count changed")
    assert r["column"] == "(file)" and r["values"] == f"1,000 {ARROW} 1,100" and r["change"] == "+100 (+10%)"


@needs_node
def test_added_column_row_has_no_repeated_name():
    r = row(profile([column("a")]), profile([column("a"), column("pin_code")]), "Column added")
    assert r["column"] == "pin_code" and r["values"] == "" and r["change"] == ""


def related(base_rel, curr_rel):
    cols = [column("state_code"), column("state")]
    b, c = profile(cols), profile(cols)
    empty = {"rules": [], "exceptions": [], "copies": [], "same_information": []}
    b["relationships"] = {**empty, **base_rel}
    c["relationships"] = {**empty, **curr_rel}
    return b, c


@needs_node
def test_new_rule_wording():
    rule = {"determinant": "state", "dependent": "state_code", "coverage_percentage": 100.0}
    r = row(*related({}, {"rules": [rule]}), f"New rule: state {ARROW} state_code")
    assert r["level"] == "info" and r["column"] == "" and r["values"] == ""


@needs_node
def test_same_information_split_wording_lists_columns_in_order():
    r = row(*related({"same_information": [["state_code", "state"]]}, {}),
            "No longer the same information: state, state_code")
    assert r["level"] == "notable" and r["column"] == "" and r["values"] == ""


@needs_node
def test_missing_side_shows_a_dash():
    base = profile([column("code", all_values_listed=True,
                           top_values=[{"value": "A", "count": 1000, "percentage": 100.0}])])
    curr = profile([column("code", all_values_listed=True,
                           top_values=[{"value": "A", "count": 950, "percentage": 95.0},
                                       {"value": "ENT", "count": 50, "percentage": 5.0}])])
    r = row(base, curr, "New value")
    assert r["values"] == f"{DASH} {ARROW} ENT" and r["change"] == "50 rows (5%)"


@needs_node
def test_change_detail_reads_as_one_line():
    details = run("C.compare(p.b, p.c).changes.map(C.changeDetail)", {"b": BASE, "c": CURR})
    assert details[0] == f"Filled share dropped: 100% {ARROW} 90% (-10 pp)"


@needs_node
def test_rated_table_calls_completeness_filled_share():
    checks = [r["check"] for r in run("C.thresholdRows()")]
    assert "Filled share (completeness)" in checks and "Completeness" not in checks


# ---------------------------------------------------------------- page

def test_page_loads_the_comparison_before_the_app():
    html = _text(STATIC / "index.html")
    assert html.index('src="/static/profile-store.js"') < html.index('src="/static/profile-compare.js"') \
        < html.index('src="/static/app.js"')


def test_changes_panel_has_its_own_compare_tab():
    # Results are in tabs: the changes panel is the Compare tab, after the Overview.
    html = _text(STATIC / "index.html")
    assert html.index('id="view-overview"') < html.index('id="view-compare"') < html.index('id="changesPanel"')
    assert html.index('id="changesPanel"') < html.index('id="view-relationships"')


def test_changes_panel_content():
    html = _text(STATIC / "index.html")
    panel = html[html.index('id="changesPanel"'):html.index('id="view-relationships"')]
    assert "changes since baseline" in panel.lower()
    for needle in ["Compares profiles, not individual records.", 'id="changesVerdict"',
                   'id="changesStrip"', 'id="changesWarning"', 'id="changesBody"', 'name="changesFilter"',
                   'value="significant"', 'value="all"', "How changes are rated", 'id="changesRated"',
                   'id="clearComparisonButton"']:
        assert needle in panel, needle


def test_compare_button_opens_a_saved_profile_picker():
    html = _text(STATIC / "index.html")
    actions = html[html.index('class="dataset-actions"'):html.index('id="exportPanel"')]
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


def test_panel_rows_use_aligned_cells():
    body = _js_function("changeNode")
    assert "OpenProfileCompare.changeRow(change)" in body
    for cls in ["change-level", "change-col", "change-text", "change-values"]:
        assert cls in body, cls
    assert "changeLine" not in _text(STATIC / "app.js")
    css = _text(STATIC / "styles.css")
    rule = re.search(r"\.change-row \{[^}]*\}", css).group(0)
    assert "grid-template-columns" in rule
    assert re.search(r"\.change-col \{[^}]*var\(--font-mono\)", css)
    assert re.search(r"\.change-values \{[^}]*text-align: right", css)


def test_filter_is_a_segmented_toggle_with_counts():
    html = _text(STATIC / "index.html")
    fieldset = re.search(r'<fieldset class="changes-filter seg"[^>]*>.*?</fieldset>', html, re.S)
    assert fieldset, "segmented fieldset"
    block = fieldset.group(0)
    assert 'value="significant"' in block and 'value="all" checked' in block
    assert 'id="changesCountSignificant"' in block and 'id="changesCountAll"' in block
    body = _js_function("renderComparison")
    assert '$("changesCountSignificant")' in body and '$("changesCountAll")' in body
    css = _text(STATIC / "styles.css")
    assert re.search(r"\.seg input:checked \+ span \{[^}]*var\(--accent\)[^}]*var\(--on-accent\)", css)
    assert re.search(r"\.seg input:focus-visible \+ span \{", css)


def test_comparison_script_stays_ascii():
    text = COMPARE.read_text(encoding="utf-8")
    assert all(ord(ch) < 128 for ch in text)
