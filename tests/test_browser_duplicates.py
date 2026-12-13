"""Wiring of the browser duplicate check (frontend/static/browser-duplicates.js).

The SQL itself runs only in a browser: tools/check_duplicates.py runs it
headless on a curated synthetic file and on edge inputs for the cleaners.
These tests cover what the page and the rules depend on.
"""
import re
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import main

STATIC = Path(__file__).resolve().parents[1] / "frontend" / "static"
SOURCE = STATIC / "browser-duplicates.js"
client = TestClient(main.app)


def source():
    return SOURCE.read_text(encoding="utf-8")


def test_duplicate_module_is_served_as_javascript():
    response = client.get("/static/browser-duplicates.js")
    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]


def test_duplicate_module_is_ascii_only():
    SOURCE.read_bytes().decode("ascii")


def test_duplicates_run_in_a_fresh_engine_on_the_profiler_reader():
    js = source()
    assert 'import { restartEngine, withCsv } from "/static/browser-profiler.js";' in js
    run = js.split("async function findDuplicates(", 1)[1]
    assert run.index("await restartEngine();") < run.index("withCsv(")


def test_no_threshold_number_in_the_sql_module():
    # Thresholds reach the SQL only from DUPLICATE_THRESHOLDS.
    js = source()
    for literal in ["0.92", "0.85", "0.9", "0.5"]:
        assert not re.search(rf"(?<![0-9.]){re.escape(literal)}(?![0-9])", js), literal
    for entry in ["contact_cap", "name_block_cap", "name_similar", "overmerge_rows"]:
        assert f'D.limit("{entry}")' in js, entry


def test_sql_cleaners_use_the_rules_word_lists():
    js = source()
    for name in ["D.SPACE_CHARS", "D.TITLES", "D.EMPTY_IDS", "D.PLACEHOLDER_EMAIL_WORDS"]:
        assert name in js, name


def test_grading_and_grouping_come_from_the_rules_module():
    js = source()
    for call in ["D.pairFeatures(", "D.forGrading(", "D.gradePair(", "D.pairReason(",
                 "D.buildGroups(", "D.checkOverMerges("]:
        assert call in js, call


def test_groups_already_under_one_id_are_listed_as_examples_unless_asked():
    src = source()
    assert "merged: settings.merged" in src
    assert "D.listedGroups(built.groups, options)" in src
    assert "groups: groupLinks(graded, listed)" in src
    assert "for (const g of listed.groups) g.rows.forEach" in src
    assert "merged: Boolean(settings.merged)" in src


def test_a_missing_name_never_scores_as_the_same_name():
    # jaro_winkler_similarity('', '') must not make two nameless rows "the same name".
    js = source()
    assert "CASE WHEN x.nm = '' OR y.nm = '' THEN 0 ELSE jaro_winkler_similarity(x.nm, y.nm) END" in js
