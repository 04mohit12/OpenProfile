# Testing

## Run
```powershell
cd C:\Users\Mohit\OpenProfile
.\.venv\Scripts\Activate.ps1
python -m pytest -q tests
```
- **Expected (2026-12-10):** `640 passed, 20 skipped`, about 40–85 s on the office laptop.
- **The 20 skipped** are the PostgreSQL versions of the login tests. They run only when `TEST_DATABASE_URL` points at a throwaway database.
- **One harmless warning:** `StarletteDeprecationWarning` (httpx with the test client). Clearing it needs a new dependency (`httpx2`) and a compatibility check first.
- **[GUESS]** Node.js must be on PATH for the cross-check tests. Those tests ran on the office laptop, so it is there, but the version isn't recorded.

## CI (GitHub Actions)
- `.github/workflows/tests.yml` runs `python -m pytest -q tests` on every push and pull request to `feature/advanced-profiling` and `feature/pair-review`.
- Ubuntu, Python 3.11.9 (as on Render), Node 20, `pip install -r requirements.txt` as pinned. The repo is checked out with CRLF, like the Windows copy.
- The PostgreSQL login tests run there against a throwaway `postgres:16` service container. `TEST_DATABASE_URL` is set only inside the workflow, to that container. No secrets are used.
- Use it when psycopg can't load locally (the office laptop's Application Control blocks the psycopg DLL). Results: the repo's **Actions** tab on GitHub, or `gh run list` / `gh run view --log-failed`.
- **Node scripts used by tests:** never call `process.exit` straight after writing. On Linux the write goes on after the call returns, so output over 64 KB is cut off, in CI only. Exit in the write's callback. `test_node_output` checks this; `tests/js/linux_pipe.js` gives Windows the Linux behaviour.
- `tests/test_ci_workflow.py` keeps the workflow on Render's Python, the pinned requirements and the throwaway database.

## Test files (`tests/`)
- `test_profiler`: Python profiling engine.
- `test_accuracy`: compares against exact answers from Python's csv module, through the real upload path.
- `test_profile_rules`: the browser rules and search must equal Python's, checked via Node.
- `test_browser_profiling`: browser engine wiring, cache headers, the reload guard.
- `test_excel_export`: the export (run through Node, read back with openpyxl) and the page wiring.
- `test_value_display`: how hidden spaces and characters are shown.
- `test_auth_api`, `test_auth_service`: login.
- `test_main_api`: routes.
- `test_value_checks`, `test_row_checks`: the unusual-value and row checks, Python and browser rules on the same inputs.
- `test_profile_issues`, `test_drilldown_panel`: Top issues and the clicks behind them.
- `test_check_scoring`: the synthetic file generator and the scorer below.
- `test_compare_engines`: masking in `tools/compare_engines.py` (its browser part is not run here).
- `test_pair_file`: Sample Pair Manager reads an MDM `.xls` and changes only Same? cells. `xlrd` is the second reader; `xls_builder.py` makes the special layouts.
- `test_pair_saving`: saving to the opened file, downloaded copies, permission, a changed or locked file, automatic saves and the reminder, with a file on disk acted out in Node.
- `test_pair_table`: the table with multi-select, bulk rules with their preview, and Undo for both.
- `test_pair_thresholds`: suggested lines and what-if areas with hand-worked counts, score rules left out and included, the chart, and the threshold report.
- `test_pair_suggest`: each suggestion rule, Yes only in the five ways of the SOP (also over 86,400 made-up pairs in 16 parts of a few seconds each, one in 13 of them with the members swapped as well), the definite match with an address, joint and spouse names, which names are compatible (also initials written together, such as RK, which never give No by themselves), different first names (No, but Maybe with the same real birth date and mobile), the SOP rule in each reason, accept one and all with Undo, the strip on the Review tab, and the accuracy counts.
- `test_pair_fields`: the type suggested for each column name, and rules that read types only: the same pairs under other column names get the same suggestions.
- `test_no_client_data`: no file holds a column name that looks like a client's, a real extract's file name or a description of real data. The words are put together in the test, so it does not hold them itself.
- `test_pair_profile`: the client profile is saved, read back and refused when wrong; loading one changes suggestions, never a decision or the file.
- `test_pair_rule_list`: every rule has an ID, a description and a switch, rules with missing columns say why, and pairs decided by hand and in bulk are counted apart.
- `test_pair_proposed_rules`: each proposed rule off and then on, the guards that no proposed rule passes, no random pair changes while all are off, and the switches in the profile, on the screen and in the report.
- `test_pair_opening`: column types and entity are asked before any rule runs, with made-up files of two clients with different column names, one of them vendors, which have no preset.
- `test_pair_general_rules`: the general rules G1 to G11 one by one for entities without a preset, both ways round; an account, card or collateral matched on its owner only; company noise words; one PAN in two GSTINs with O5 off and on; that no preset or cleaning rule turns them off, that a person never reaches them, and the layer in the list, the strip and the report.
- `test_pair_report`: the review report in both formats with its Note column, the export of false positive candidates, no customer values in either, and a report opened beside its file (relabels, brings removed notes back, never changes a decision).
- `test_node_output`: results and errors of more than 1 MB arrive whole from each Node harness.
- `test_requirements`: every requirement pinned with `==`.
- `test_env_example`: `.env.example` lists exactly the settings the app reads, with no real secret values.
- Others.

## Login tests
- They use an in-memory store and never touch Neon.
- Their PostgreSQL versions use their own schema (`openprofile_test`) and refuse to run if `TEST_DATABASE_URL` equals `DATABASE_URL`.

## Browser-vs-Python cross-checks
- The key and relationship searches are each checked against Python on random tables. Each set runs in **one** Node call, because starting Node per case is slow on Windows.
- There are also hand-built edge-case tables, plus checks that the constants are equal on both sides.
- To prove a cross-check works, break the JS rule on purpose and confirm the test fails, then restore it.

## Main app vs browser: `tools/compare_engines.py`
Runs `profile_csv()` and the real `browser-profiler.js` (DuckDB-WASM in headless Chrome or Edge) on the same CSV and compares every field. It is not part of the test suite: it needs a browser and network access to the DuckDB-WASM CDN (or `--engine /static/...`).
```powershell
cd C:\Users\Mohit\OpenProfile
.\.venv\Scripts\Activate.ps1
python tools\compare_engines.py "C:\Users\Mohit\Testing Profiling Tool\OpenProfile_CSV_Test_Pack\completeness_test.csv"
```
- **Several files:** pass several paths.
- **Expected:** `ALL EQUAL` for every file of the test pack (both engines refuse `09_inconsistent_rows`).
- **Exit code:** 0 all equal, 1 mismatches, 2 a run failed.
- **Masked by default:** each mismatch is listed by path only. A path shows only field names the profiler writes and the file's own column names; anything else is `***`. Errors show only the main app's error type and the browser's text before the first colon. This is the mode for real data: report the mismatch count, paths and column names.
- **`--show-values`:** prints full paths with both values. **Synthetic files only, never real data.**
- **`--multipass`** (put it after the files): the browser engine profiles in several passes with a tiny memory budget, as for files over 300 MB. Expected: `ALL EQUAL` as without it.
- **Other options:** `--limit N` (mismatches listed per file, default 50), `--timeout S` (default 600; about 1200 for a file of several lakh rows), `--browser path\to\chrome.exe`.
- **Before shipping a rule change:** run it on the test pack and on a realistic file.

## Drill-down, browser vs Python: `tools/compare_drilldown.py`
The browser profiles the file and drills into every column (`browser-drilldown.js`) from its own column profile, as the page does. Python runs `drilldown_column` on every column of `profile_csv`. Every item's count, distinct count and listed values are compared; timings are not. Both use the fixed day 2026-12-16 for future dates. Same needs as `compare_engines.py`.
```powershell
python tools\compare_drilldown.py tests\fixtures\drilldown_curated.csv --addresses
python tools\compare_drilldown.py tests\fixtures\drilldown_curated.csv --addresses --multipass
python tools\compare_drilldown.py tests\fixtures\pairs_curated.csv --pairs
```
- **Expected:** `ALL EQUAL` for each file, with and without `--multipass`.
- **`--pairs`:** only Show rows of the checks on two columns, in seconds. `pairs_curated.csv` has one of each: a delivery before its order (3 rows), a branch code with an unusual name (4 rows). Expected: `ALL EQUAL (... rows for 2 targets (on two columns: 1 before, 1 odd_for) ...)`. A file without such a finding prints `NOTHING CHECKED` and exits 1.
- **`--addresses`:** also checks a generated file with line breaks inside quoted addresses (CRLF and LF), written to a temporary folder and deleted.
- **Masked by default:** mismatches show the column, the item kind (`pattern`, `year`, ...) and the field. `--show-values` prints item ids and values: **synthetic files only.**
- **Proof it can fail:** with the browser's day set to 1950-01-01, `dob.future_date` differs (5 vs 185).

## Scoring the checks: `tools/make_check_data.py`, `tools/score_checks.py`
The generator writes 12 synthetic files from different fields (claims, library, hotel, bank, telecom...) with realistic noise, planted errors, and clean columns that must not be flagged. It knows nothing about the rules. Five files (`BLIND`) were never used to choose a rule; only their totals are printed.
```powershell
python tools\make_check_data.py --out $env:TEMP\checks --seed 5
python tools\score_checks.py $env:TEMP\checks
python tools\score_checks.py --count "C:\path\to\file.csv"
```
- **`--count`** is for a real file: check, column names and row counts only. No value, example or format is printed; an error shows only its type.
- **Scores, 2026-12-22,** seeds 5, 6 and 7 together (never used for tuning):

| Check | Blind: found / missed / false alarms | Other files: found / missed / false alarms |
|---|---|---|
| Unexpected negatives | 18 / 3 / 3 | 27 / 0 / 1 |
| Unusual format | 15 / 5 / 0 | 21 / 4 / 0 |
| Dates in the wrong order | 20 / 1 / 3 | 25 / 3 / 1 |
| Code with an unusual name | 21 / 8 / 2 | 24 / 6 / 3 |
| Dummy numbers | 8 / 4 / 3 | 14 / 1 / 0 |

- **Before tuning,** blind files, seeds 1 and 2: 9/3/2, 6/2/0, 6/2/23, 9/6/2, 2/3/2 (same order). The date rule gave far too many false alarms and was tightened on the other files only.
- **Also fair** (not counted as false alarms): one wrong date can break its order with several other dates, so it can show as several findings (blind 36, other 52).
- **Known limits:** codes with fewer than 5 rows each, names when more than 5% are wrong, whole-number columns whose name gives no hint of an ID, and files of a few hundred rows (a few more date false alarms).

## Pair files: `tools/pair_file.js`
Checks an MDM pair file, or saves decisions into a **copy**, with the app's own `pair-file.js`. It prints counts, column names, pair numbers and cell positions, never a value from the file, so you can run it on real files yourself. Nothing leaves the laptop.
```powershell
node tools\pair_file.js check "C:\path\to\batch.xls"
node tools\pair_file.js set "C:\path\to\batch.xls" "C:\path\to\batch_test.xls" 1=Yes 2=No 3=Maybe
```
- **`check` expected:** `Save without decisions: identical, byte for byte` and `Trial save in memory: ... nothing else changed`. It writes no file.
- **`set` expected:** `Nothing else changed (read back from disk and compared)`. An existing file is never overwritten. `4=blank` clears a pair; `--rows first` writes only the first row of each pair.
- **Synthetic files:** `tools/make_pair_file.py` made `tests/fixtures/pair_review_*.xls`. It needs `xlwt` 1.3.0, which is not in `requirements.txt`; the tests don't need it.

## Rules
- **Bugs:** write a failing test first and show it fails, then fix.
- **ASCII:** JS files stay ASCII-only; `test_browser_profiling` enforces this for `browser-profiler.js`.
- **Real data:** never use it as test data; build synthetic files.
