# Profiling engine

## Two engines, one result
- **Browser (every CSV/TXT):** the page profiles all CSV and TXT files inside the browser with DuckDB-WASM (`frontend/static/browser-profiler.js`); they are never uploaded. The user can pick the delimiter (auto, comma, semicolon, pipe, tab, space); a one-column result says how to fix the delimiter. The 372 MB, 6-lakh-row test file takes about 17-20 s on the live site.
  - **Size limits** (`app.js`): up to 300 MB (`BROWSER_LARGE_FILE_BYTES`) the file is read into memory once; 300-1000 MB is profiled in several passes (below; the 300 MB start was measured on 2026-12-20 on synthetic files, single vs multi-pass: 100 MB 87 s vs 111 s, 150 MB 141 s vs 145 s, 300 MB median of 3 runs 207 s vs 191 s, peak memory 2.2 GB vs 1.4 GB, so multi-pass only pays from about 300 MB); above 1000 MB (`BROWSER_MAX_FILE_BYTES`) blocked. Before a large file starts, the page shows the expected time as a range (`BROWSER_SECONDS_PER_MB` = 1 s/MB, shown as 0.9x-1.2x, e.g. "about 12-16 minutes" for 800 MB) and "Needs about 6 GB of free memory - close other tabs and apps first."; while it runs, "Step k of N", elapsed time and Cancel. An out-of-memory error says to close other tabs and apps, split the file or run OpenProfile locally.
  - **Measured 2026-12-11** (one pass, headless Edge, synthetic 26-column file): 300 MB passed (125 s, 2.6 GB), 375 MB passed (324 s, 3.2 GB), 450 MB and above ran out of DuckDB-WASM memory (about 3.1 GiB, whatever the RAM; it cannot spill to disk). A 1 MB file takes about 7 s in the browser (engine loading) against 0.9 s on the server.
  - **Multi-pass (files over 300 MB, `profileFile(file, delimiter, onStatus, { multipass: true })`):** only one 64-bit hash per row (`rh`) stays in memory. The file is read again for each step: (1) read and hash rows, (2) rows whose hash repeats are re-read as text to find exact repeated rows (`dr`), (3..) the columns a group at a time (`R.planColumnGroups`, 700 MB per group), then key and relationship checks. Row numbers come from a `POSITIONAL JOIN` of `rh`/`rk` with the rows read again; rows are kept by a true/false column beside the row numbers (`rk.d`, `rk.k`), never by `IN (SELECT ...)`, which made DuckDB hash the whole file (4.07 GB instead of 1.16 GB for that step at 800 MB). Distinct counts too large for memory are split by hash (`R.aggregatePlan`). Results are the same as one pass on every field. Nothing is written to browser storage (no OPFS, IndexedDB, localStorage): the database is in memory and its tables are dropped at the end (tests check both).
  - **Measured 2026-12-16** (multi-pass, headless Edge on a 16 GB laptop, synthetic files; peak = renderer private memory):

    | File | Rows x columns | Time | Peak |
    |---|---|---|---|
    | 300 MB | 1.0M x 29 | 210 s | 2.57 GB |
    | 800 MB | 2.84M x 26 | 532 s | 3.19 GB |
    | 800 MB | 1.09M x 100 | 552 s | 4.41 GB |
    | 1 GB | 3.55M x 26 | 640 s | 3.93 GB |
    | 1 GB | 1.36M x 100 | 648 s | 4.86 GB |
    | 1.2 GB (margin check, above the limit) | 4.26M x 26 / 1.64M x 100 | 866 s / 919 s | 6.14 / 5.23 GB |

    About 0.65 s/MB here; the page shows 1 s/MB because real files with many distinct values are slower. The column steps take most of the time; the extra file reads take about 10 s each. The highest peak is in the relationship step (the `rc` hash table).
- **Main app (Excel):** workbooks are uploaded and profiled by `backend/app/core/profiler.py`, limit 5 MB (`MAX_EXCEL_UPLOAD_MB`, never above `MAX_UPLOAD_MB`). Measured peaks: 4 MB .xlsx about 310 MB, 8 MB about 440 MB, 16 MB about 680 MB, against 512 MB on Render. The workbook is deleted right after one sheet is profiled, on success or error; another sheet needs a new upload.
- **Server CSV routes** (`/delimiters/*`, `/profile/csv`) are still in the backend and tested, but the page no longer uses them.
- **Both engines give identical results on every field.** Shared rules and search logic live in `frontend/static/lab/profile-rules.js` and are cross-checked against Python in Node (see `testing.md`).
- **Only known difference:** the last binary digit of the mean or stddev for numbers near 2^63.
- **Engine checks:** `tools/compare_engines.py` runs both engines (with `--multipass`, the browser profiles in several passes on a tiny memory budget, so every multi-pass path is used even on small files) on the same CSV and compares every field (see `testing.md`). On 2026-12-10 it was all equal on the synthetic test pack and on the real 6-lakh file (0 of 10,890 fields differ). Earlier checks used sandbox harnesses on fuzz files, synthetic key and relationship files and a 600k x 101 wide file.

## Reading CSV files (both engines)
- **Delimiter:** detected from the first lines (comma, semicolon, pipe, tab, then space).
- **Single column:** if no delimiter splits the lines and no candidate other than space splits any line into several fields, the file is one column. It is profiled as one column, with the delimiter shown as "Single column (no delimiter detected)". A file whose lines split unevenly is still refused.
- **Quoted empty `""`:** a blank value, not NULL, in both engines.
- **Empty lines before the header:** skipped in both engines (LF or CRLF). A line of spaces is not empty and is read as the header, as Polars does. In the browser, `leadingEmptyLines` in `profile-rules.js` counts them, cross-checked against Polars in Node.
- **Rows with the wrong number of fields:** the file is refused by both engines.

## Server threads
- **CSV:** `/profile/csv` runs `profile_csv` in a worker thread (`run_in_threadpool`), so one large profile does not block other requests.
- **Excel:** `/excel/upload` reads the sheet names in a worker thread (`run_in_threadpool`), so other requests are answered meanwhile. (Before: 6/11/26 s of blocking for 4/8/16 MB workbooks.)

## What a profile contains (both engines)

### Per column
- **Types:**
  - identifier and code rules, including joined names like `memidnum` and `cust_idno`;
  - registration, licence and ID-number names (`mrn`, `regno`, `mci_no`...; `is_id_number_name`, the list saved profiles also use) are `Identifier` when at least half the values hold a digit; Yes/No and dates keep their own type;
  - `Code` for values with leading zeros;
  - dates in many formats; two-digit years use an RR pivot of 50 (flagged `century_assumed`); ambiguous day/month flagged.
- **Counts:** nulls, blanks, distinct, trimmed and case-insensitive distinct, punctuation variants.
- **Lengths:** as stored, plus cleaned min/max/avg following Excel TRIM rules. Line breaks, non-breaking spaces and zero-width spaces are reported separately.
- **Text quality:** placeholders, surrounding and repeated spaces, special and non-ASCII characters, letter case.
- **Patterns and masks, top values.** `main_pattern`: the mask of at least 80% of values (`MAIN_PATTERN_SHARE`), with `other_count` values not matching it; computed from fields already in hand.
- **When a check applies to a text column** (same constants in both engines):
  - placeholders (NA, N/A, -, null, 0000-00-00...: `PLACEHOLDER_VALUES`) are missing values. The number and date shares below are of the other values, and a placeholder is reported once, never also as "not a number" or "not a date". The column's type stays String;
  - "not a number", outliers and number statistics: at least 80% of values are numbers (`CLEAR_MAJORITY_SHARE`), and the name is not an ID or code;
  - "not a date": at least 80% are dates, or half (`HALF_SHARE`) when the name says date. The format counts are listed from half;
  - flag: half the values are the pair when the name says flag, else 90%; 0, 1, 2, 3 is a count, not a flag;
  - phone: not for a date (`phone_verified_date`), nor for an ID unless half its values are phone numbers (`mobile_device_id`).
- **Numbers:** statistics (skipped for code-like names).
- **Dates:** min/max, future and dummy dates, mixed formats, year-wise distribution.
- **Other checks:** Y/N-style flag checks, email and phone validation.
- **Unusual values** (`checks.py`, mirrored in `profile-rules.js`; fixed rules on counts, no scores):
  - `negative_unusual`: a few negative numbers in a column that is otherwise never negative, or a repeated code like -1 or -999. Not for names where a minus is normal (balance, change, latitude...).
  - `unusual_format_count`, `unusual_format_usual`: at most 5% of values break the one format all the others share.
  - `repeated_digit_count`, `repeated_digit_min`: numbers like 9999999999 or 1234567890 in an ID, code or phone column.

### Per file
- **Duplicate rows** (exact).
- **`row_checks`** (`row_checks.py`, mirrored in `profile-rules.js`; every count is rows of the file):
  - `date_order`: two dates that are nearly always in one order, and the rows the other way round (at most 8%, and far fewer than two unconnected columns would give). Dates that only overlap, and pairs like planned/actual, are left alone.
  - `one_value_per`: a code whose rows nearly always have one name, and the rows with another name (at most 5%). Checked from code to name, not the other way.
- **`key_analysis`:**
  - the smallest set of 1–3 columns that identifies every row;
  - exact duplicate rows are set aside first, and values are trimmed;
  - if there's no key, the closest near-key (at least 90% unique) with its repeated combinations.
- **`relationships`** (checked on distinct rows):
  - same-information groups: columns that decide each other;
  - rules A → B: every value of A has one value of B;
  - rules with up to 5% exceptions, with examples; rules between two identifier-like columns first, then the least inconsistent; up to 20 listed (`REL_EXCEPTION_LIMIT`), `exceptions_hidden` counts the rest;
  - each rule and exception has `coverage_percentage` (rows with both filled, out of rows with A filled) and `low_coverage` (below 50%, `REL_LOW_COVERAGE_PERCENTAGE`);
  - `copies`: a later column equal to an earlier one wherever both are filled (trimmed text, case-sensitive, at least 5 rows and 2 values; only type-compatible pairs; staged like the rules). Copies are listed apart and left out of the rule search;
  - groups (`relationship_group` / `relationshipGroup`, checked in order): an identity column A (pan, email, mobile, phone, aadhaar by type or name) with an ID-like B is `duplicates` (one identity, several IDs); both ID-like is `id`; then B identity, B geography (state, city, zip, pin, district, zone... by name, or a postal-code type), else `other`;
  - tendencies (`tendencies`, `tendencies_hidden`): exceptions where A is ID-like or an identity column and the pair is in the geography group (a doctor's state can change), unless A names a fixed-location entity (`REL_LOCATION_WORDS`: branch, outlet, sol, store, shop, site, plant, office, warehouse, depot, hospital, clinic, pharmacy, location, premise; alone or joined with an ID suffix like `branchid`); listed apart as "mostly consistent", limited to 20 like the exceptions. No row or value thresholds;
  - placeholders (`PLACEHOLDER_VALUES`) and dummy values (`dummy`, `test`, `noemail` as a word; one digit repeated 5+ times) count as missing in the rule and copy checks; `placeholders_left_out` gives the distinct rows left out per column;
  - identifier names include joined names ending in `mdmid` and `eid` as its own word;
  - reported only with real evidence: an evidence test against chance agreement, plus at least 5 values of A seen on 2+ rows (2 for same-information groups).

## UI
- **Tabs** (`app.js` `RESULT_TABS`, `showTab`): Overview, Columns, Relationships, Duplicates, and Compare while a baseline is loaded.
- **Unusual values** section in the inspector: the checks above in plain words, each a button that opens its values or rows. Each is also a Top issue that opens the same place.
- **Top issues** on the Overview: `profile-issues.js` (`OpenProfileIssues.topIssues`), ranked by `ISSUE_RANKING` (invalid values, key and format problems, rule exceptions, placeholders, missing in ID/code/contact columns are Problems; other warnings and missing in free-text columns are Warnings, last), then rows affected. The rules are listed under "How issues are ranked". 8 shown, then "Show all".
- **Progressive results (CSV/TXT in the browser):** the engine calls `options.onPartial(result)` once, after the columns and before keys and relationships (`partial: true`, `key_analysis` and `relationships` null, columns copied). The page shows the columns with a "Still checking keys and relationships" note; Save, Compare and Export stay off; the final result replaces it and keeps the open tab. A file with bad rows never shows early; cancel, failure or New dataset removes the early results. `compare_engines.py` checks the early result equals the final one.
- Metric cards; the Total rows card shows duplicate rows.
- Row key and Column relationships panels. Relationship exceptions are one line each (examples on click), grouped as possible duplicates (one identity, several IDs), ID / merge consistency, identity attributes, geography and other; tendencies sit in a collapsed "Mostly consistent (tendencies)" section; columns with rows left out as placeholders are listed.
- Column explorer and field inspector, with a comment and relationship lines for each column.
- Browser profiling progress and a Cancel button.
- **Drill-down (values behind a count):** in the field inspector, counts above 0 are buttons (same text). A click opens a panel under the row with the top 20 values behind that count, how many distinct values there are, and hidden spaces shown as marks. Values are computed only on a click, one read of that column (CSV/TXT: `browser-drilldown.js` `drillColumn`, a fresh engine as for duplicates; Excel: `POST /api/v1/excel/drilldown` with the workbook sent again on an explicit click, then deleted; Python `backend/app/core/drilldown.py`). Progress and Cancel while it runs; the result is kept in page memory per column until the next profile, never in browser storage. A saved profile shows "Counts only". Item ids and the result format: `docs/design-drilldown.md`; browser vs Python: `tools/compare_drilldown.py`. Panel: `drilldown-panel.js` (`OpenProfileDrillPanel`), wiring in `app.js` between `// ---- Drill-down` and `// ---- End of drill-down`.
- **Show rows:** up to 1,000 rows behind an item, nulls, blanks or one value, in file order (CSV/TXT: `showRows`; Excel: `POST /api/v1/excel/rows` on an explicit click; Python `rows_for`). The stored/trimmed basis per item (`drillValueBasis`, `DRILL_STORED_ITEMS`) and `DRILL_ROWS_LIMIT` are in `profile-rules.js`, mirrored in `drilldown.py`. A changed row total is refused. No download.
- **All values (CSV/TXT only):** the Distinct count opens every distinct value in pages of 100 (`openValues`), with search, order, once-only, stored/trimmed and group by another column; limits `DRILL_VALUES_PAGE`, `DRILL_VALUES_MAX`, `DRILL_GROUP_TOP` in `profile-rules.js`. Checked against a Polars oracle in `tools/compare_drilldown.py`. Excel: "Save the sheet as CSV to see all values."
- Possible duplicate records panel (CSV/TXT profiled in the browser only): never runs on its own; "Find duplicates" restarts the engine, reads the file again and leaves the profile unchanged. Rules and thresholds: `duplicate-rules.js` (`DUPLICATE_THRESHOLDS`); design: `docs/design-duplicate-candidates.md`. Saved profiles and the export keep counts only (`duplicate_check`).

## Export menu
One "Export" menu (keyboard: arrows, Home/End, Escape, Tab) with three formats, all built in the browser from the
profile on screen, for CSV/TXT and Excel sources and for opened saved profiles. Disabled while early results are
still checking. No browser storage. File names: `<source>_profile_<YYYY-MM-DD>.<ext>` (local date).
- **Values choice:** every format goes through `OpenProfileStore.save` with "Include values" or "Counts only"
  (default). Identity and name-like columns never keep values. An opened Counts-only profile stays Counts only
  (`basePolicy`: the stricter choice wins, withheld columns and removed fields are kept).
- **Excel (.xlsx):** one sheet in the user's workbook layout:
  - headers and column widths;
  - a summary note in C1, with the Key, Relationships and Duplicates lines;
  - a block per column, including its relationship rows;
  - a Changes sheet when comparing, built again from the policy-applied profile.
- **CSV (.csv):** `profile-csv.js`, one row per column: Column, Type, Filled %, Nulls, Blanks, Distinct,
  Min/Avg/Max length, Main pattern and its %, Validity %, Issues (count of Top issues for the column) and Top issue
  ("Problem: ..." or "Warning: ..."). UTF-8 with BOM, RFC 4180 quoting, CRLF. Holds no values in any mode.
- **JSON (.json):** the saved-profile format (`openprofile.profile`), for Open saved profile and Compare.
- **Formula guard:** text starting with = + - @, tab or CR. CSV writes a leading `'`; Excel uses the
  `quotePrefix` cell style (what typing `'` does), so the cell shows the text unchanged and stays text.
