"""The main app profiles every CSV/TXT file in the browser.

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


def test_only_csv_and_txt_go_to_the_browser():
    # Routing and size limits are run in Node in test_csv_routing.py.
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    start = js.index("function isTextType(")
    body = js[start:js.index("\n}\n", start)]
    assert 'return fileType === "csv" || fileType === "txt";' in body
    assert 'return import("/static/browser-profiler.js");' in js


def test_browser_path_refuses_files_with_bad_rows_like_the_server():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    start = js.index("async function profileTextFileInBrowser(")
    body = js[start:js.index("\n}\n", start)]
    assert "if (result.rejected_rows)" in body
    assert body.index("if (result.rejected_rows)") < body.index("renderResults(pageProfile(result)")
    # Early results (onPartial) are refused the same way before they show.
    early = body.index("const onPartial")
    assert body.index("if (early.rejected_rows", early) < body.index("renderResults(", early)


def test_upload_card_has_progress_and_cancel_hidden_by_default():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<button class="button button-secondary hidden" id="cancelBrowserButton" type="button">Cancel</button>' in html
    assert 'id="browserProgress"' in html and 'class="browser-progress hidden"' in html


def test_engine_can_be_cancelled_and_reports_progress_per_column():
    engine = (STATIC / "browser-profiler.js").read_text(encoding="utf-8")
    assert "export { VERSION, startEngine, restartEngine, engineReady, cancel, profile as profileFile, withCsv, openSession, profileSql };" in engine
    # Progress after every column, with counts the page can show as a bar.
    assert '{ step: "columns", done: i + 1, total: columns.length }' in engine
    # After a cancel the stopped engine is not used again for clean-up.
    assert "if (!cancelled) await closeCsv({ engine, conn });" in engine


def test_very_large_files_get_a_memory_warning_and_a_clear_error():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "const BROWSER_LARGE_FILE_BYTES = 300 * 1024 * 1024;" in js
    assert "const BROWSER_MAX_FILE_BYTES = 1000 * 1024 * 1024;" in js
    assert "The browser ran out of memory for this file" in js
    # The app does not wait for a cancelled run: it races the run against Cancel.
    assert "Promise.race([" in js


def test_values_starting_with_a_byte_order_mark_keep_it():
    # Text from DuckDB-WASM loses one leading U+FEFF on its way to JavaScript;
    # every value shown to the user goes through keepLeadingBom.
    engine = (STATIC / "browser-profiler.js").read_text(encoding="utf-8")
    assert "const keepLeadingBom = (expr) =>" in engine
    for shown in (
        """{'value': ${keepLeadingBom("val")}, 'count': n}""",            # top values
        """${text ? keepLeadingBom("k") : "k"} AS k""",                     # patterns
        """${keepLeadingBom("t")} AS t, n FROM (""",                        # punctuation groups
        """SELECT ${keepLeadingBom("t")} AS value, n AS count""",           # placeholders
        """${keepLeadingBom("csv_line")} AS csv_line FROM reject_errors""",  # rejected lines
    ):
        assert shown in engine, shown


def test_page_and_static_files_are_checked_for_updates_on_every_load():
    # Without this, a browser can keep an old profile-rules.js after a
    # deploy and run it with a new browser-profiler.js ("undefined is not a
    # function"). no-cache still lets it reuse a file that has not changed
    # (it asks first and gets 304 Not Modified).
    for path in ("/", "/static/app.js", "/static/lab/profile-rules.js", "/static/browser-profiler.js",
                 "/static/styles.css"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.headers.get("cache-control") == "no-cache", path


def test_unchanged_static_file_is_not_sent_again():
    first = client.get("/static/app.js")
    again = client.get("/static/app.js", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304
    assert again.headers.get("cache-control") == "no-cache"


def test_browser_profiler_says_reload_when_the_rules_are_out_of_date():
    source = (STATIC / "browser-profiler.js").read_text(encoding="utf-8")
    assert 'typeof R?.findKeys !== "function"' in source
    assert "reload the page (Ctrl+F5)" in source


def test_browser_reads_csv_like_the_main_app():
    # A quoted empty "" is a blank value, not NULL, and empty lines before the
    # header are skipped (counted by profile-rules.js leadingEmptyLines).
    engine = (STATIC / "browser-profiler.js").read_text(encoding="utf-8")
    assert "allow_quoted_nulls = false" in engine
    assert "skip = ${skipLines}" in engine
    assert "const skipLines = R.leadingEmptyLines(head);" in engine
    assert 'typeof R?.leadingEmptyLines !== "function"' in engine   # stale cached rules


def test_engine_can_be_restarted_to_give_memory_back():
    # The duplicate check runs after profiling in a fresh engine: shutting the
    # worker down gives its heap back (design-duplicate-candidates.md, mode B).
    engine = (STATIC / "browser-profiler.js").read_text(encoding="utf-8")
    body = engine.split("async function restartEngine() {", 1)[1].split("\n}", 1)[0]
    # The old engine is dropped first, so nothing uses it while it shuts down.
    assert body.index("db = null;") < body.index("await old.terminate()")
    assert "starting = null;" in body
    # A missing engine is fine, and a failed shutdown does not stop the restart.
    assert "if (old) await old.terminate().catch(() => {});" in body
    assert body.rstrip().endswith("return startEngine();")
    # A restart is not a cancel: a profile that follows is not treated as stopped.
    assert "cancelled" not in body


def test_duplicate_check_reads_the_file_as_profiling_does():
    # One opener for both: the same delimiter, header and read_csv() options.
    engine = (STATIC / "browser-profiler.js").read_text(encoding="utf-8")
    assert engine.count("read_csv('input.csv',") == 1
    assert engine.count("registerFileHandle(") == 1
    assert "const { engine, conn, delimiter, columns, readCsv } = await openCsv(file, chosenDelimiter);" in engine
    body = engine.split("async function withCsv(file, chosenDelimiter, work) {", 1)[1].split("\n}", 1)[0]
    assert "cancelled = false;" in body
    assert 'if (cancelled) throw new Error("Cancelled.");' in body
    assert "if (opened && !cancelled) await closeCsv(opened);" in body


def test_relationship_hashes_keep_missing_values_missing():
    # DuckDB's hash(NULL) is a number, not NULL. A column with missing values
    # then has one hash more than it has values, looks like a hash collision,
    # and the whole relationship table is built again with text (exact, but
    # slow and memory-hungry). Missing values must stay NULL as hashes.
    engine = (STATIC / "browser-profiler.js").read_text(encoding="utf-8")
    assert "const hashOrNull = (x) => `CASE WHEN (${x}) IS NULL THEN NULL ELSE hash(${x}) END`;" in engine
    assert "hashOrNull(textOf(name))" in engine
    assert "hash(${textOf(name)})" not in engine


def test_large_files_are_profiled_in_passes():
    # options.multipass: the file is read again for each pass instead of held
    # in memory; rows are numbered by a POSITIONAL JOIN with the row hashes,
    # and queries are sized by the planners in profile-rules.js (tested with
    # Node in test_profile_rules.py). tools/compare_engines.py --multipass
    # checks the whole result equals the main app.
    engine = (STATIC / "browser-profiler.js").read_text(encoding="utf-8")
    assert 'async function profile(file, chosenDelimiter = "auto", onStatus = () => {}, options = {})' in engine
    assert "return await profileOnce(file, chosenDelimiter, onStatus, options);" in engine
    assert "CREATE OR REPLACE TABLE rh AS SELECT hash(${all}) AS h" in engine
    assert "POSITIONAL JOIN" in engine
    assert "R.planColumnGroups(costs, budget.groupBytes)" in engine
    assert "R.aggregatePlan(" in engine
    # every pass of a large file reports which pass it is
    assert "onStatus(text, multipass ? { ...progress, pass, passes } : progress)" in engine
    # the large-file path keeps nothing in browser storage
    for storage in ("opfs", "navigator.storage", "indexedDB", "localStorage", "sessionStorage"):
        assert storage.lower() not in engine.lower()
    # the tables made for passes are dropped at the end
    assert '["data", "rh", "rk", "g", "ut", "nums", "pm", "pv", "dk", "dr", "kc", "ks", "ks2", "rc", "ph", "exy"]' in engine


def test_rows_read_again_are_kept_by_a_flag_not_an_in_filter():
    # Measured on a synthetic 800 MB file: filtering the rows read again with
    # "IN (SELECT ...)" made DuckDB build a hash table of the whole file
    # (peak 4.07 GB); a true/false column next to the row numbers is read
    # with them and keeps the peak at 1.16 GB. Results are the same.
    engine = (STATIC / "browser-profiler.js").read_text(encoding="utf-8")
    assert "h IN (SELECT h FROM dh WHERE n > 1) AS d FROM rh ORDER BY r" in engine
    assert "POSITIONAL JOIN ${src} data WHERE f.d" in engine
    assert "rowid IN (SELECT first_row FROM dr) AS k FROM rh ORDER BY r" in engine
    assert 'POSITIONAL JOIN (SELECT * FROM ${src}${limit}) data${distinct ? " WHERE f.k" : ""}' in engine
    assert "WHERE f.h IN (SELECT h FROM dh" not in engine

def test_placeholder_scan_is_skipped_when_no_value_is_a_placeholder():
    # Measured on synthetic 50 and 300 MB files: the placeholder scan read
    # every row of every column (20 to 30% of the profile time) even when the
    # column had no placeholder at all. u holds the column's distinct trimmed
    # non-blank values, the same values the scan tests, so testing them first
    # is exact. tools/compare_engines.py checks the result is unchanged.
    engine = (STATIC / "browser-profiler.js").read_text(encoding="utf-8")
    start = engine.index("async function placeholderValues(conn, c, column) {")
    body = engine[start:engine.index("\n}\n", start)]
    check = body.index('FROM u WHERE ${isPlaceholderSql("t")} LIMIT 1')
    assert check < body.index("INSERT INTO ph")
    assert "if (!any.length) return;" in body


def test_relationship_placeholders_are_a_list_not_a_subquery():
    # "x IN (SELECT x FROM ph WHERE c = i)" was evaluated per row of the
    # relationship tables; a list literal of the column's placeholders
    # gives the same answer faster. A column with very many placeholders
    # keeps the subquery so the query text stays small.
    engine = (STATIC / "browser-profiler.js").read_text(encoding="utf-8")
    assert "const PLACEHOLDER_LIST_MAX = 1000;" in engine
    assert "list_contains(${placeholderLists.get(i)}, ${x})" in engine
    assert "SELECT c, list(x ORDER BY x) AS xs FROM ph GROUP BY c HAVING count(*) <= ${PLACEHOLDER_LIST_MAX}" in engine
