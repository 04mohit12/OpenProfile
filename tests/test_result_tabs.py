"""Results in tabs: Overview, Columns, Relationships, Duplicates, Compare.

Static checks on index.html, plus the real page scripts run in Node with the
fake DOM of tests/js/saved_profile_harness.js. Synthetic data only.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
INDEX = STATIC / "index.html"
APP = STATIC / "app.js"
CSS = STATIC / "styles.css"
HARNESS = ROOT / "tests" / "js" / "saved_profile_harness.js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

TABS = ["overview", "columns", "relationships", "duplicates", "compare"]


def _text(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _view(name):
    """The HTML of one tab view, up to the next view or the results message."""
    html = _text(INDEX)
    start = html.index(f'id="view-{name}"')
    ends = [html.find(marker, start + 1) for marker in ('class="tab-view', 'id="resultsMessage"')]
    return html[start:min(e for e in ends if e > 0)]


def run_page(script):
    payload = {"script": script}
    done = subprocess.run([NODE, str(HARNESS), str(STATIC)], input=json.dumps(payload),
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["errors"] == [], out["errors"]
    return out["value"]


PROFILE = {
    "total_rows": 1000, "total_columns": 3, "profiled_in_browser": True,
    "columns": [
        {"name": "remarks", "inferred_type": "Text", "null_count": 1000, "blank_count": 0,
         "is_empty": True, "completeness_percentage": 0.0},
        {"name": "email", "inferred_type": "Email", "validation_type": "Email", "null_count": 0,
         "blank_count": 0, "invalid_count": 3, "validity_percentage": 99.7, "completeness_percentage": 100.0},
        {"name": "customer_id", "inferred_type": "Identifier", "null_count": 2, "blank_count": 0,
         "completeness_percentage": 99.8},
    ],
    "key_analysis": {"keys": [{"columns": ["customer_id"], "identifier_like": True}], "search_complete": True,
                     "rows_checked": 1000, "eligible_columns": ["customer_id"]},
    "relationships": {"rules": [], "exceptions": [], "search_complete": True},
}
SHOW = "renderResults(" + json.dumps(PROFILE) + ', "synthetic.csv");'
VISIBLE = ("const views = " + json.dumps(TABS) + ";"
           "const shown = () => views.filter((v) => !document.getElementById('view-' + v).classList.contains('hidden'));"
           "const selected = () => views.filter((v) => document.getElementById('tab-' + v).getAttribute('aria-selected') === 'true');")


def test_tabs_name_every_view_in_order():
    html = _text(INDEX)
    tabs = re.findall(r'<button class="result-tab[^"]*" id="tab-(\w+)"[^>]*role="tab"[^>]*aria-controls="view-(\w+)"', html)
    assert [t for t, _ in tabs] == TABS
    assert all(t == v for t, v in tabs)
    for name in TABS:
        assert f'id="view-{name}" role="tabpanel" aria-labelledby="tab-{name}"' in html
    assert 'role="tablist"' in html


def test_each_existing_panel_moves_into_its_tab():
    assert 'id="issuesPanel"' in _view("overview") and 'class="metrics-grid"' in _view("overview")
    assert 'id="keyPanel"' in _view("overview")
    assert 'id="explorerSection"' in _view("columns") and 'id="columnDetailsPanel"' in _view("columns")
    assert 'id="relPanel"' in _view("relationships")
    assert 'id="dupPanel"' in _view("duplicates")
    assert 'id="changesPanel"' in _view("compare")


def test_every_id_app_js_uses_is_in_the_page():
    html = _text(INDEX)
    page_ids = set(re.findall(r'\bid="([^"]+)"', html))
    used = set(re.findall(r'\$\("([A-Za-z][\w-]*)"\)', _text(APP)))
    used |= set(re.findall(r'getElementById\("([A-Za-z][\w-]*)"\)', _text(APP)))
    # app.js checks for this one before using it (an older page had it).
    optional = {"datasetDelimiter"}
    assert used - page_ids - optional == set()


def test_ranking_rules_are_shown_under_how_issues_are_ranked():
    html = _text(INDEX)
    assert "<summary>How issues are ranked</summary>" in html
    assert 'id="issuesRankedList"' in html
    assert "profile-issues.js" in html


@needs_node
def test_overview_shows_first_and_a_tab_click_switches_the_view():
    value = run_page(VISIBLE + SHOW + """
      const first = { shown: shown(), selected: selected() };
      showTab("columns");
      const columns = { shown: shown(), selected: selected() };
      return { first, columns };
    """)
    assert value["first"] == {"shown": ["overview"], "selected": ["overview"]}
    assert value["columns"] == {"shown": ["columns"], "selected": ["columns"]}


@needs_node
def test_compare_tab_appears_only_with_a_baseline():
    value = run_page(SHOW + """
      return document.getElementById("tab-compare").classList.contains("hidden");
    """)
    assert value is True


@needs_node
def test_top_issues_are_ranked_with_the_empty_remarks_column_last():
    value = run_page(SHOW + """
      const list = document.getElementById("issuesList");
      return {
        items: list.children.map((li) => li.textContent),
        headline: document.getElementById("issuesHeadline").textContent,
        panelHidden: document.getElementById("issuesPanel").classList.contains("hidden"),
        ranking: document.getElementById("issuesRankedList").children.map((li) => li.textContent),
        count: document.getElementById("tabCountOverview").textContent,
      };
    """)
    assert value["panelHidden"] is False
    assert "email" in value["items"][0] and "Problem" in value["items"][0]
    assert "customer_id" in value["items"][1] and "Problem" in value["items"][1]
    assert "remarks" in value["items"][-1] and "Warning" in value["items"][-1]
    assert value["headline"] == "2 problems, 1 warning"
    assert len(value["ranking"]) == 7
    assert value["ranking"][0].startswith("Invalid values")
    assert value["ranking"][-1].startswith("Missing values in other columns")
    assert value["count"] == "3"


@needs_node
def test_more_than_eight_issues_offer_show_all():
    profile = dict(PROFILE, columns=[
        {"name": f"c{i}", "inferred_type": "Text", "null_count": i + 1, "blank_count": 0} for i in range(11)])
    value = run_page("renderResults(" + json.dumps(profile) + ', "synthetic.csv");' + """
      const button = document.getElementById("issuesShowAll");
      const before = document.getElementById("issuesList").children.length;
      const hiddenBefore = button.classList.contains("hidden");
      showAllIssues();
      return { before, hiddenBefore, after: document.getElementById("issuesList").children.length,
               hiddenAfter: button.classList.contains("hidden") };
    """)
    assert value == {"before": 8, "hiddenBefore": False, "after": 11, "hiddenAfter": True}


@needs_node
def test_an_issue_column_opens_the_columns_tab_with_that_column():
    value = run_page(VISIBLE + SHOW + """
      openIssue({ column: "email", tab: "columns" });
      return { shown: shown(), selected: state.selectedColumnName };
    """)
    assert value["shown"] == ["columns"] and value["selected"] == "email"


@needs_node
def test_issue_without_a_column_opens_its_tab():
    value = run_page(VISIBLE + SHOW + """
      openIssue({ column: null, tab: "duplicates" });
      return shown();
    """)
    assert value == ["duplicates"]


@needs_node
def test_switching_to_pair_review_and_back_keeps_the_open_tab():
    value = run_page(VISIBLE + SHOW + """
      const modules = () => ["profilingView", "pairReviewView"].filter((id) => !$(id).classList.contains("hidden"));
      $("pairReviewView").classList.add("hidden");   // as in index.html
      showTab("columns");
      navigateTo("pair-review");
      const pairs = [modules(), $("pageTitle").textContent, $("headerUploadButton").hidden];
      navigateTo("profiling");
      return { pairs, back: [modules(), $("pageTitle").textContent, $("headerUploadButton").hidden, shown()] };
    """)
    assert value == {"pairs": [["pairReviewView"], "Sample Pair Manager", True],
                     "back": [["profilingView"], "Data profile", False, ["columns"]]}


@needs_node
def test_a_profile_that_finishes_during_pair_review_does_not_switch_the_view():
    # A large CSV can take minutes; the reviewer must not be pulled out of a pair.
    value = run_page(VISIBLE + SHOW + """
      navigateTo("pair-review");
      showOverview();
      return { hidden: $("profilingView").classList.contains("hidden"), title: $("pageTitle").textContent, tab: shown() };
    """)
    assert value == {"hidden": True, "title": "Sample Pair Manager", "tab": ["overview"]}


def test_each_module_has_its_own_view_and_the_profiling_parts_are_inside_it():
    html = _text(INDEX)
    start, pairs = html.index('id="profilingView"'), html.index('id="pairReviewView"')
    for part in ("uploadPanel", "excelPanel", "resultsPanel", "resultsMessage"):
        assert start < html.index(f'id="{part}"') < pairs, part
    assert re.search(r'<section class="[^"]*hidden[^"]*" id="pairReviewView"', html)


def test_narrow_screen_inspector_opens_over_the_list_with_a_way_back():
    html = _text(INDEX)
    css = _text(CSS)
    assert 'id="backToColumns"' in html and "All columns" in html
    narrow = css[css.rindex("@media (max-width: 600px)"):]
    assert ".content-grid.inspecting .explorer-panel { display: none; }" in narrow
    assert ".content-grid:not(.inspecting) .details-panel { display: none; }" in narrow
    app = _text(APP)
    assert 'classList.add("inspecting")' in app and 'classList.remove("inspecting")' in app


@needs_node
def test_new_dataset_brings_the_upload_hint_back():
    value = run_page(VISIBLE + SHOW + """
      renderResults(PROFILE_FOR_TEST, "a.csv");
      const loaded = $("pageSubtitle").textContent;
      resetWorkspace();
      return [loaded, $("pageSubtitle").textContent];
    """.replace("PROFILE_FOR_TEST", json.dumps(PROFILE)))
    assert value[0] == "" and value[1].startswith("Upload a dataset")
