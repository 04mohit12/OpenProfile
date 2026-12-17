"""Wiring of the browser drill-down (frontend/static/browser-drilldown.js).

The SQL itself runs only in a browser: tools/compare_drilldown.py runs it
headless and compares every item with the Python drill-down
(backend/app/core/drilldown.py) on synthetic files. These tests cover what
the module depends on: the profile's own SQL conditions and limits.
"""
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import main

STATIC = Path(__file__).resolve().parents[1] / "frontend" / "static"
SOURCE = STATIC / "browser-drilldown.js"
PROFILER = STATIC / "browser-profiler.js"
client = TestClient(main.app)


def source():
    return SOURCE.read_text(encoding="utf-8")


def test_drilldown_module_is_served_as_javascript():
    response = client.get("/static/browser-drilldown.js")
    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]


def test_drilldown_module_is_ascii_only():
    SOURCE.read_bytes().decode("ascii")


def test_drilldown_runs_in_a_fresh_engine_on_the_profiler_reader():
    js = source()
    assert 'import { restartEngine, withCsv, profileSql as S } from "/static/browser-profiler.js";' in js
    run = js.split("async function drillColumn(", 1)[1]
    assert run.index("await restartEngine();") < run.index("withCsv(")


def test_profiler_exports_the_rules_the_drilldown_uses():
    js = PROFILER.read_text(encoding="utf-8")
    exported = js.split("const profileSql = Object.freeze({", 1)[1].split("});", 1)[0]
    for name in ["sqlString", "keepLeadingBom", "WS", "WS_CLASS", "PHONE_STRIP", "PHONE_SHAPE",
                 "EMAIL_SHAPE", "DECIMAL_VALUE", "MASK_SQL", "PLACEHOLDER_VALUES", "DUMMY_DAYS",
                 "localToday", "defineMacros", "inferType", "temporalPartsSql"]:
        assert name in exported, name
    assert "withCsv, profileSql };" in js
    # The profile's date statistics use the same date parsing.
    assert "const sql = temporalPartsSql(inferred.format);" in js


def test_limits_and_conditions_come_from_the_profile():
    js = source()
    assert "R.DRILL_VALUE_LIMIT" in js and "R.DRILL_VALUE_MAX_CHARS" in js
    for shared in ["S.MASK_SQL", "S.DECIMAL_VALUE", "S.EMAIL_SHAPE", "S.PHONE_STRIP", "S.PHONE_SHAPE",
                   "S.WS_CLASS", "S.PLACEHOLDER_VALUES", "S.DUMMY_DAYS", "S.inferType(", "S.temporalPartsSql("]:
        assert shared in js, shared
    # No limit written as a number.
    assert "= 20;" not in js and "= 200;" not in js and ", 20)" not in js


def test_values_are_cut_by_code_points_not_utf16_units():
    assert "Array.from(" in source()


def test_values_are_read_back_with_a_leading_bom_kept():
    js = source()
    assert "S.keepLeadingBom(\"v\")" in js
    assert "S.keepLeadingBom(\"mask\")" in js


def test_no_number_left_gives_numeric_invalid_without_outliers():
    """As Python: a numeric column whose file changed so that no number is
    left still lists its values as numeric_invalid (no quartiles)."""
    js = source()
    numeric = js.split("if (column.numeric_invalid_count !== null", 1)[1].split("if (column.flag_pair)", 1)[0]
    no_quartiles = numeric.split("} else {", 1)[1]
    assert "THEN 'numeric_invalid' END" in no_quartiles
    assert "'outlier_" not in no_quartiles
