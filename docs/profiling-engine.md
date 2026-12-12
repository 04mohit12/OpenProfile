# Profiling engine

## Two engines, one result
- **Browser (every CSV/TXT):** the page profiles all CSV and TXT files inside the browser with DuckDB-WASM (`frontend/static/browser-profiler.js`); they are never uploaded. The user can pick the delimiter (auto, comma, semicolon, pipe, tab, space); a one-column result says how to fix the delimiter. The 372 MB, 6-lakh-row test file takes about 17-20 s on the live site.
  - **Size limits** (`app.js`): up to 300 MB (`BROWSER_LARGE_FILE_BYTES`) normally; 300-500 MB with a warning before starting; above 500 MB (`BROWSER_MAX_FILE_BYTES`) blocked. An out-of-memory error gives the same next steps (split the file or run OpenProfile locally).
  - **Measured 2026-12-11** (headless Edge, synthetic 26-column file): 300 MB passed (125 s, 2.6 GB), 375 MB passed (324 s, 3.2 GB), 450 MB and above ran out of DuckDB-WASM memory (about 3.1 GiB). The real 390 MB, 15-lakh-row file passed. A 1 MB file takes about 7 s in the browser (engine loading) against 0.9 s on the server.
- **Main app (Excel):** workbooks are uploaded and profiled by `backend/app/core/profiler.py`, limit 5 MB (`MAX_EXCEL_UPLOAD_MB`, never above `MAX_UPLOAD_MB`). Measured peaks: 4 MB .xlsx about 310 MB, 8 MB about 440 MB, 16 MB about 680 MB, against 512 MB on Render. The workbook is deleted right after one sheet is profiled, on success or error; another sheet needs a new upload.
- **Server CSV routes** (`/delimiters/*`, `/profile/csv`) are still in the backend and tested, but the page no longer uses them.
- **Both engines give identical results on every field.** Shared rules and search logic live in `frontend/static/lab/profile-rules.js` and are cross-checked against Python in Node (see `testing.md`).
- **Only known difference:** the last binary digit of the mean or stddev for numbers near 2^63.
- **Engine checks:** `tools/compare_engines.py` runs both engines on the same CSV and compares every field (see `testing.md`). On 2026-12-10 it was all equal on the synthetic test pack and on the real 6-lakh file (0 of 10,890 fields differ). Earlier checks used sandbox harnesses on fuzz files, synthetic key and relationship files and a 600k x 101 wide file.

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
  - `Code` for values with leading zeros;
  - dates in many formats; two-digit years use an RR pivot of 50 (flagged `century_assumed`); ambiguous day/month flagged.
- **Counts:** nulls, blanks, distinct, trimmed and case-insensitive distinct, punctuation variants.
- **Lengths:** as stored, plus cleaned min/max/avg following Excel TRIM rules. Line breaks, non-breaking spaces and zero-width spaces are reported separately.
- **Text quality:** placeholders, surrounding and repeated spaces, special and non-ASCII characters, letter case.
- **Patterns and masks, top values.**
- **Numbers:** statistics (skipped for code-like names).
- **Dates:** min/max, future and dummy dates, mixed formats, year-wise distribution.
- **Other checks:** Y/N-style flag checks, email and phone validation.

### Per file
- **Duplicate rows** (exact).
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
- Metric cards; the Total rows card shows duplicate rows.
- Row key and Column relationships panels. Relationship exceptions are one line each (examples on click), grouped as possible duplicates (one identity, several IDs), ID / merge consistency, identity attributes, geography and other; tendencies sit in a collapsed "Mostly consistent (tendencies)" section; columns with rows left out as placeholders are listed.
- Column explorer and field inspector, with a comment and relationship lines for each column.
- Browser profiling progress and a Cancel button.
- Possible duplicate records panel (CSV/TXT profiled in the browser only): never runs on its own; "Find duplicates" restarts the engine, reads the file again and leaves the profile unchanged. Rules and thresholds: `duplicate-rules.js` (`DUPLICATE_THRESHOLDS`); design: `docs/design-duplicate-candidates.md`. Saved profiles and the export keep counts only (`duplicate_check`).

## Excel export
One sheet in the user's workbook layout:
- headers and column widths;
- a summary note in C1, with the Key, Relationships and Duplicates lines;
- a block per column, including its relationship rows.
