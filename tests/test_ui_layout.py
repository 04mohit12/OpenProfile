"""Static checks for the resizable layout: divider, column resizers, no truncation."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "frontend" / "static"
INDEX = STATIC / "index.html"
APP = STATIC / "app.js"
CSS = STATIC / "styles.css"
NODE = shutil.which("node")


def _text(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _css_no_comments():
    return re.sub(r"/\*.*?\*/", "", _text(CSS), flags=re.S)


def _rule(selector):
    match = re.search(r"(?:^|\n)" + re.escape(selector) + r" \{([^}]*)\}", _css_no_comments())
    assert match, selector
    return match.group(1)


def _js_function(name):
    match = re.search(r"function " + name + r"\([^)]*\) \{\n.*?\n\}\n", _text(APP), re.S)
    assert match, name
    return match.group(0)


def test_divider_sits_between_explorer_and_inspector():
    html = _text(INDEX)
    explorer = html.index('id="explorerSection"')
    divider = html.index('id="paneDivider"')
    inspector = html.index('id="columnDetailsPanel"')
    assert explorer < divider < inspector
    tag = re.search(r'<div class="pane-divider"[^>]*>', html).group(0)
    for attr in ['role="separator"', 'tabindex="0"', 'aria-orientation="vertical"',
                 'aria-valuenow=', 'aria-valuemin="260"', 'aria-valuemax="720"',
                 'aria-controls="columnDetailsPanel"', 'aria-label=']:
        assert attr in tag, attr


def test_divider_responds_to_keys_and_pointer():
    body = _js_function("setupPaneDivider")
    for key in ["ArrowLeft", "ArrowRight", "Home", "End"]:
        assert f'"{key}"' in body, key
    assert "pointerdown" in body and "setPointerCapture" in body
    assert 'setAttribute("aria-valuenow"' in _js_function("setInspectorWidth")


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_inspector_width_is_clamped():
    script = _js_function("clampInspectorWidth") + (
        "process.stdout.write([[100, 1400], [500, 1400], [900, 1400], [500, 700], [500, 500]]"
        ".map(([px, a]) => clampInspectorWidth(px, a)).join(','));"
    )
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True).stdout
    # min 260, max 720, and the explorer keeps at least 360.
    assert out == "260,500,720,340,260"


def test_every_local_storage_call_is_inside_try():
    js = _text(APP)
    spans = [m.span() for m in re.finditer(r"try \{.*?\} catch", js, re.S)]
    calls = [m.start() for m in re.finditer(r"localStorage\.\w+\(", js)]
    assert any("openprofile-inspector-width" in js[a:b] or "INSPECTOR_WIDTH_KEY" in js[a:b] for a, b in spans)
    for pos in calls:
        assert any(a < pos < b for a, b in spans), js[pos - 80:pos + 40]


def test_inspector_width_drives_the_grid():
    assert "var(--inspector-w, 340px)" in _rule(".content-grid")
    assert 'grid.style.setProperty("--inspector-w"' in _js_function("setInspectorWidth")


def test_expand_button_toggles_full_width():
    html = _text(INDEX)
    tag = re.search(r'<button[^>]*id="expandInspector"[^>]*>Expand</button>', html)
    assert tag and 'aria-pressed="false"' in tag.group(0)
    body = _js_function("setInspectorExpanded")
    assert 'classList.toggle("inspector-expanded", expanded)' in body
    assert 'setAttribute("aria-pressed", String(expanded))' in body
    assert "grid-template-columns: minmax(0, 1fr);" in _rule(".content-grid.inspector-expanded")
    assert "display: none;" in _rule(
        ".content-grid.inspector-expanded .explorer-panel, .content-grid.inspector-expanded .pane-divider")
    # Full width: cards wrap and stretch, so the last row has no empty cells.
    assert "flex-wrap: wrap;" in _rule(".content-grid.inspector-expanded .detail-grid")
    assert "flex: 1 1 160px;" in _rule(".content-grid.inspector-expanded .detail-card")


def test_divider_and_expand_hidden_when_stacked():
    css = _css_no_comments()
    stacked = css[css.index("@media (max-width: 980px)"):css.index("@media (max-width: 600px)")]
    assert re.search(r"\.pane-divider, #expandInspector \{ display: none; \}", stacked)


def test_table_columns_resize_by_dragging_header_edges():
    body = _js_function("makeColumnsResizable")
    assert '"col-resizer"' in body and "pointerdown" in body
    js = _text(APP)
    # The explorer table and both relationship example tables get handles.
    assert 'makeColumnsResizable($("columnsTable").closest("table"));' in js
    assert js.count("makeColumnsResizable(table);") == 2
    assert "cursor: col-resize;" in _rule(".col-resizer")


def test_no_ellipsis_truncation_in_the_ui():
    css = _css_no_comments()
    assert "text-overflow" not in css
    assert "line-clamp" not in css
    for path in [APP, INDEX]:
        text = _text(path)
        assert "…" not in text and "\\u2026" not in text, path.name
    for selector in [".column-name", ".check-detail", ".top-value-row span:first-child"]:
        assert "overflow-wrap: anywhere;" in _rule(selector), selector


def test_relationship_examples_scroll_horizontally():
    rule = _rule(".key-repeats")
    assert "display: block;" in rule and "overflow-x: auto;" in rule and "max-width: 100%;" in rule
    assert "white-space: nowrap;" in _rule(".key-repeats th, .key-repeats td")
    # Grid tracks must not grow to the table's width, or the page scrolls instead.
    assert "grid-template-columns: minmax(0, 1fr);" in _rule(".key-details, .rel-group")


def test_app_js_gains_no_non_ascii_characters():
    # Six theme/icon glyphs were already there before the redesign.
    assert sum(1 for ch in APP.read_text(encoding="utf-8") if ord(ch) > 127) == 6


# --- Heading, upload icon, table overflow, wordmark ---------------------------

@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_heading_names_the_module_and_hides_the_upload_hint_once_loaded():
    script = (
        "let state = { profile: null, profileFileName: 'customers.csv' };\n"
        + _js_function("profileHeading") + _js_function("pageCopy")
        + "const empty = pageCopy('profiling'); state.profile = {};\n"
        "process.stdout.write(JSON.stringify([empty, pageCopy('profiling'), pageCopy('pair-review')]));"
    )
    import json
    empty, profiling, pairs = json.loads(
        subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True).stdout)
    assert empty[1] == "Data profile" and empty[2].startswith("Upload a dataset to explore")
    assert profiling == ["Profiling", "Data profile", ""]
    assert pairs[:2] == ["Sample Pair Manager", "Sample Pair Manager"] and pairs[2]


def test_empty_subtitle_is_hidden_and_results_refresh_the_heading():
    body = _js_function("applyPageCopy")
    assert '$("pageSubtitle").hidden = !page[2]' in body
    assert "applyPageCopy(view)" in _js_function("navigateTo")
    assert "applyPageCopy(" in _js_function("renderResults")


def _nav_items():
    nav = re.search(r'<nav class="side-nav".*?</nav>', _text(INDEX), re.S).group(0)
    return re.findall(r"<button.*?</button>", nav, re.S)


def test_the_pair_module_is_called_sample_pair_manager_everywhere():
    # Its first name, "Pair review", must not be left on a screen, in a message or in the docs.
    root = INDEX.parents[2]
    old = re.compile(r"pair\s+review", re.I)
    files = [p for p in (root / "frontend/static").rglob("*") if p.suffix in {".html", ".js", ".css"}]
    files += list((root / "docs").rglob("*.md")) + list((root / "docs").rglob("*.html"))
    assert len(files) > 15
    assert [p.name for p in files if old.search(p.read_text(encoding="utf-8"))] == []
    assert 'title="Sample Pair Manager"' in _nav_items()[1]      # the tooltip on a narrow screen


def test_sidebar_has_only_profiling_and_the_pair_module():
    items = [(re.search(r'data-view="([^"]+)"', b).group(1),
              re.sub(r"<svg.*?</svg>|<[^>]+>|[^\x00-\x7f]", "", b, flags=re.S).strip()) for b in _nav_items()]
    assert items == [("profiling", "Profiling"), ("pair-review", "Sample Pair Manager")]
    first, second = _nav_items()
    assert 'aria-current="page"' in first and "aria-current" not in second


def test_the_page_name_has_the_header_to_itself_on_a_phone():
    # "Sample Pair Manager" took three lines beside "Workspace /" at 375 px.
    phone = _css_no_comments().split("@media (max-width: 480px)")[1].split("@media")[0]
    assert ".breadcrumb span { display: none; }" in phone


def test_every_sidebar_item_can_be_reached_on_a_narrow_screen():
    # Only the icon shows there, so the item needs a tooltip, and none may be hidden.
    narrow = _css_no_comments().split("@media (max-width: 980px)")[1].split("@media")[0]
    assert ".nav-item:not(.active)" not in narrow
    for button in _nav_items():
        assert re.search(r'title="[^"]+"', button)


def test_pair_review_nav_icon_is_an_inline_svg():
    button = _nav_items()[1]
    icon = re.search(r'<span class="nav-icon"[^>]*>(.*?)</span>', button, re.S).group(1)
    assert icon.strip().startswith("<svg") and 'aria-hidden="true"' in icon
    assert "stroke: currentColor" in _rule(".nav-icon svg")


def test_last_column_resizer_stays_inside_the_table():
    # A handle hanging 3px past the last header made the table scroll when it fit.
    assert "right: 0" in _rule("th:last-child > .col-resizer")
    assert "overflow-x: auto" in _rule(".table-wrap")


def test_logo_is_a_plain_wordmark():
    html = _text(INDEX)
    css = _css_no_comments()
    assert "brand-mark" not in html and "brand-mark" not in css and "--brand-dot" not in css
    assert '<span class="brand-wordmark">OpenProfile</span>' in html
    assert '<h1 class="brand-wordmark">OpenProfile</h1>' in html


def test_pair_review_panel_has_the_same_inner_space_as_the_upload_panel():
    assert 'class="panel pair-panel hidden" id="pairReviewView"' in _text(INDEX)
    rules = [line for line in _text(CSS).splitlines() if ".pair-panel" in line]
    assert len(rules) == 2                                  # desktop, and the narrow layout
    assert all(".upload-panel" in line and "padding" in line for line in rules)
