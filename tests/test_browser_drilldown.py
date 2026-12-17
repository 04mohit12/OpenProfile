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
    assert 'import { restartEngine, withCsv, openSession, profileSql as S } from "/static/browser-profiler.js";' in js
    run = js.split("async function drillColumn(", 1)[1]
    assert run.index("await restartEngine();") < run.index("withCsv(")


def test_profiler_exports_the_rules_the_drilldown_uses():
    js = PROFILER.read_text(encoding="utf-8")
    exported = js.split("const profileSql = Object.freeze({", 1)[1].split("});", 1)[0]
    for name in ["sqlString", "keepLeadingBom", "WS", "WS_CLASS", "PHONE_STRIP", "PHONE_SHAPE",
                 "EMAIL_SHAPE", "DECIMAL_VALUE", "MASK_SQL", "PLACEHOLDER_VALUES", "DUMMY_DAYS",
                 "localToday", "defineMacros", "inferType", "temporalPartsSql"]:
        assert name in exported, name
    assert "withCsv, openSession, profileSql };" in js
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


# ---- Show rows (showRows): the rows behind an item or one value.

def rows_source():
    js = source()
    assert "async function showRows(" in js
    return js.split("async function showRows(", 1)[1].split("// ---- All values", 1)[0]


def test_show_rows_is_exported_and_uses_the_shared_limit():
    js = source()
    assert "export { drillColumn, showRows, openValues };" in js
    body = rows_source()
    assert "R.DRILL_ROWS_LIMIT" in js
    assert "= 1000" not in body and "LIMIT 100" not in body and "1001" not in body


def test_rows_stream_with_row_numbers_and_stop_early():
    """One pass over the file, numbered by a POSITIONAL JOIN with range(N),
    stopping after limit + 1 rows: no window over the whole file, no ORDER
    BY (that would read every row), no IN over a whole-file hash."""
    body = rows_source()
    assert "range(${totalRows})" in body
    assert "POSITIONAL JOIN" in body
    assert "LIMIT ${limit + 1}" in body
    assert "ORDER BY" not in body and "OVER (" not in body


def test_item_rows_use_the_drill_conditions():
    """An item's rows come from the same conditions as its count: the item's
    values are collected by family() (trimmed and as stored), as Python."""
    js = source()
    assert "class Hits" in js
    family = js.split("async function family(", 1)[1].split("\n}\n", 1)[0]
    assert "instanceof Hits" in family
    assert "fillItems(conn, column, dayOf(options), hits)" in rows_source()
    # Several items (a combined count) are collected in one pass.
    assert "new Hits(wanted)" in rows_source()
    assert "IN (${items.want.map(S.sqlString).join(\", \")})" in family


def test_a_changed_file_is_refused():
    body = rows_source()
    assert "FILE_CHANGED" in body
    js = source()
    assert '"The file has changed since it was profiled. Profile it again to see rows."' in js
    # Rows read past the profile's count, or a profile count past the file.
    assert "f.r IS NULL OR data.p IS NULL" in body


def test_cells_are_cut_by_code_points_and_keep_a_leading_bom():
    body = rows_source()
    assert "S.keepLeadingBom(" in body
    assert "Array.from(" in body and "cut" in body


def test_rows_are_not_stored_or_downloaded():
    js = source()
    for word in ["localStorage", "sessionStorage", "indexedDB", "download", "createObjectURL", "Blob("]:
        assert word not in js, word


# --------------------------------------------------------------- All values

def values_source():
    js = source()
    return js[js.index("// ---- All values"):js.index("// ---- End of all values")]


def test_all_values_is_exported_and_keeps_its_table_on_an_open_connection():
    js = source()
    assert "export { drillColumn, showRows, openValues };" in js
    body = values_source()
    assert "await restartEngine();" in body and "openSession(" in body
    assert body.index("await restartEngine();") < body.index("openSession(")
    # The distinct values stay in temp tables of the session until close().
    assert "CREATE OR REPLACE TEMP TABLE avt" in body
    assert "close: () => session.close()" in body
    assert "alive: () => session.alive()" in body


def test_profiler_opens_a_session_that_knows_when_it_is_gone():
    js = PROFILER.read_text(encoding="utf-8")
    assert "async function openSession(" in js
    session = js[js.index("async function openSession("):]
    session = session[:session.index("\n}\n")]
    assert "db === engine" in session and "opens === mine" in session
    assert "openSession," in js[js.rindex("export {"):]


def test_all_values_uses_the_shared_limits_and_ascii_case():
    body = values_source()
    for name in ("R.DRILL_VALUES_PAGE", "R.DRILL_VALUES_MAX", "R.DRILL_GROUP_TOP"):
        assert name in body, name
    assert "LIMIT 100" not in body and "2000000" not in body
    # Case is ignored for A-Z only, the same in Python (tools/compare_drilldown.py).
    assert "translate(" in body and "ABCDEFGHIJKLMNOPQRSTUVWXYZ" in body
    # Ties by value, byte order, as Polars sorts.
    assert "n DESC, val ASC" in body and "n ASC, val ASC" in body


def test_all_values_refuses_a_changed_file():
    body = values_source()
    assert "totals.rows !== totalRows" in body and "VALUES_CHANGED" in body
    assert 'const VALUES_CHANGED = "The file has changed since it was profiled. Profile it again to see values.";' in source()


def test_all_values_is_not_stored_or_downloaded():
    body = values_source()
    for word in ("localStorage", "sessionStorage", "indexedDB", "download", "createObjectURL", "Blob("):
        assert word not in body, word
