# Design: drill-down from every count to its values and rows

**Status:** design approved 2026-12-16 with the decisions at the end. Step 1 (spike and measure) missed the targets for collecting values during profiling (section 1.3), so values are **computed on click** (decision 7). Steps 2-7 of section 7 are built (2026-12-17, not pushed).
Mock-up: `docs/mockups/drilldown.html` (synthetic data generated in the page, no real file). Serve the repo folder, or open the file in a browser that loads `../../frontend/static/styles.css`.

## Goal
Match DataCleaner's profiling depth, starting with drill-down: every count in the field inspector opens the values behind it, and from there the full rows.
- **Step 1 (on click, per column):** when a column's drill-down is opened, one scan of that column gives, for each count, the distinct values behind it with their counts: the top 20 values, plus how many distinct values there are.
- **Step 2 (on demand, "Show rows"):** the file is read again in the browser and up to 1,000 full rows matching that count are listed.
- **New check:** "Values not matching the main format", per column (a PIN column that is 99% `999999` lists `MMM33444`).
- **New view:** the full value list of a column, with search, sort, top and bottom N, singletons and group by another column.

Nothing changes in what the profile counts today, nor in its time or memory. Drill-down only lists what is behind counts that already exist, plus one new count derived from fields the profile already has (section 2).

## Principles
1. **Computed on click, one column at a time.** Profiling is unchanged. Opening a column's drill-down reads that one column from the file again (browser) or from the re-sent workbook (Excel, Python), builds its distinct values with counts (`g` as stored, `u` trimmed, as the profiler does) and computes every item in one scan. Progress and Cancel are shown; the result is cached per column until another profile is opened.
2. **Bounded.** At most 20 values per item, and long values cut at 200 characters (`DRILL_VALUE_MAX_CHARS`, flagged `truncated: true`; the count stays exact). The memory cost does not grow with the file.
3. **Same definition as the count.** Each item uses exactly the condition of the count it explains, so its `count` field equals the count already shown. The scan takes the profile's decisions for the column (inferred type, validation type, date format, which checks were skipped) from the column profile and recomputes exact values such as quartiles from the data. Tests check count = count for every item; in the app a difference means the file changed since profiling, and the panel says so instead of showing values.
4. **Rows are never kept.** Rows are read from the file when asked for, shown on screen and dropped when the panel closes.

## 1. Drill-down items

### 1.1 Which counts open values
Values are trimmed (`u`) unless the count is about the value as stored (`g`): lengths, surrounding spaces, non-breaking and zero-width spaces, line breaks and non-ASCII use the stored value, as the counts do today.

| Inspector line | Item id | Condition (same as the count) | Basis |
|---|---|---|---|
| Formats: each mask (top 10) | `pattern:<mask>` | mask = that mask | trimmed |
| **Not matching the main format** (new, section 2) | `not_main_pattern` | mask differs from the main mask | trimmed |
| Lengths: each length (top 10) | `length:<n>` | stored length = n | stored |
| Digits only / Letters only / Letters and digits / Other characters | `class:numeric`, `class:alphabetic`, `class:alphanumeric`, `class:other` | the class rules of `calculate_patterns` | trimmed |
| Placeholder values | `placeholder` | upper-cased value in `PLACEHOLDER_VALUES` | trimmed |
| Leading or trailing spaces | `leading_trailing_space` | stored value differs from trimmed | stored |
| Repeated spaces inside | `double_space` | two or more spaces inside | trimmed |
| Special characters | `special_character` | a character other than letter, mark, digit, space | trimmed |
| Non-ASCII characters | `non_ascii` | a character above `\x7F` | stored |
| Line breaks / Non-breaking spaces / Zero-width characters | `line_break`, `non_breaking_space`, `zero_width` | the patterns of `calculate_cleaned_lengths` | stored |
| Letter case: upper / lower / mixed | `case:upper`, `case:lower`, `case:mixed` | as `calculate_text_quality` | trimmed |
| Contains digits | `contains_digit` | `[0-9]` | trimmed |
| Uniqueness: whitespace variants | `whitespace_variants` | stored values that trim to the same value (groups) | stored |
| Uniqueness: case variants | `case_variants` | trimmed values equal ignoring case (groups) | trimmed |
| Uniqueness: punctuation variants | `punctuation_variants` | existing groups, raised from 5 x 5 to 20 groups x 5 values | trimmed |
| Invalid values (email, phone) | `invalid` | not matching the `validate_column` pattern | trimmed |
| Invalid numeric values | `numeric_invalid` | does not parse as a finite number | trimmed |
| Numeric outliers | `outlier_low`, `outlier_high` | below Q1 - 1.5 IQR / above Q3 + 1.5 IQR | trimmed |
| Future dates / Dummy dates | `future_date`, `dummy_date` | as `calculate_date_statistics` (today = the profile's date) | trimmed |
| Date format mix: each format, Not a date | `date_format:<format>`, `unparsed_date` | as `calculate_date_format_mix` | trimmed |
| Values other than Y / N (flags) | `flag_other` | existing list, raised from 10 to 20 values | trimmed |
| Year distribution: each year | `year:<yyyy>` | parsed year = yyyy | trimmed |

Not drillable: null and blank counts (no value to show; "Show rows" still works for them, item ids `null` and `blank`), distinct and duplicate counts (that is the full value list, section 3), and statistics that are one number (mean, median...).

**Order of values:** count descending, then value ascending (byte order of UTF-8). This is the order `top_values` already uses in both engines. Outliers: the same order, which puts the most common outliers first; the most extreme values are in the full value list sorted by value.

### 1.2 Result format
The profile gets one new column field, `main_pattern` (section 2), derived from fields it already computes. Drill-down values are never part of the profile: the scan returns them for one column, the page keeps them in memory only.

```json
{
  "column": "pin_code",
  "rows": 200000,
  "limit": 20,
  "seconds": 1.4,
  "items": {
    "pattern:AAA99999": { "count": 473, "distinct": 1, "values": [{ "value": "MMM33444", "count": 473 }] },
    "not_main_pattern": { "count": 1919, "distinct": 4, "values": [ ... ] },
    "case_variants": { "count": 812, "distinct": 37, "groups": [{ "count": 120, "values": [ ... up to 5 ] }] }
  }
}
```
- `count` = rows behind the item; `distinct` = distinct values behind it (so the panel can say "top 20 of 1,234").
- Items with a count of 0 are left out. `rows` is the column's row count read in the scan (must equal the profile's `total_rows`).
- Main pattern summary (section 2) is a column field in the profile: `main_pattern: { "pattern": "999999", "percentage": 99.04, "other_count": 1919, "other_patterns": 4 }` (or `null`). The number of distinct values not matching comes from the drill-down item `not_main_pattern`, as it is not derivable from the profile.

### 1.3 Memory and time
**Step 1 measured 2026-12-16** (synthetic files, multi-pass, Edge headless; time is the whole profile, peak is the browser renderer or the Python process):

| Engine, file | Profile | Values collected during profiling | Extra |
|---|---|---|---|
| Browser, 300 MB | 260 s, 2.60 GB | 262 s, 2.40 GB (drill step 38 s) | +15% time (drill step) |
| Browser, 800 MB | 561 s, 3.20 GB | 658 s, 3.27 GB (drill step 99 s) | +18% time (drill step), +70 MB |
| Python, 300 MB | 145 s, 3.06 GB | +54 s | +37% time |
| Python, 800 MB | 386 s, 6.68 GB | +148 s, 7.14 GB | +38% time, +460 MB |

Every item count equalled the profile count; the drill-down JSON was 190-194 KB per file. Both engines missed the targets (+10% time, +100 MB), so values are not collected during profiling: **compute on click** (decision 7).

- **Default profiling:** unchanged; `main_pattern` is computed from `top_patterns` and totals already in hand (no query). **Measured 2026-12-17** on the 300 MB synthetic file (1,000,000 rows x 29 columns, 301,041,526 bytes, so one pass as in the app), before = `abb9be6`, after = `7212107`, two runs each:

| Engine | Before | After |
|---|---|---|
| Browser (Edge headless) | 237.5 s, 259.0 s; peak 4.76 GB | 205.8 s, 235.7 s; peak 4.76 GB |
| Python (`profile_dataframe`) | 128.3 s, 146.9 s; peak 2.93, 2.82 GB | 134.8 s, 147.9 s; peak 2.95, 2.89 GB |

Run-to-run spread (up to 14%) is larger than any difference; Python peak +20-70 MB, under the 100 MB target. **One drill-down click** (browser, `full_name`, 17 items): 23.4 s, no new peak (4.76 GB is the profile's own).
- **On click (browser):** a fresh DuckDB engine (as "Find duplicates") reads only the opened column: one read of the file (about 10 s per GB) plus one grouped query per item family over that column's `g`/`u` (from the spike: 0.2-0.5 s per column on 300 MB). Memory: one column's distinct values, bounded top-20 aggregates (`min_by({value, count}, {-n, value}, 20)`).
- **On click (Excel, Python):** the workbook is sent again, the sheet is read, the column profiled and drilled, and the workbook deleted: the time and memory of profiling the sheet.
- **Size bound:** about 45 items x 20 values x 200 characters = at most about 225 KB per opened column; it is independent of the number of rows.
- **Show rows:** measured on 800 MB: a full scan with no match 10.6 s, a common or rare match 0.2 s, peak 0.95 GB (streams and stops at the limit).

### 1.4 Show rows (browser, CSV/TXT)
- **Where:** a "Show rows" button on every drill-down item, and on every value in its list ("rows with this value").
- **How:** the page still holds the picked `File` (`state.file`). A fresh DuckDB engine (as "Find duplicates" does) reads it again with the profile's delimiter, every column as text:
  `SELECT r.i + 1 AS row, data.* FROM range(<total rows>) r POSITIONAL JOIN read_csv(...) data WHERE <item condition on the column> LIMIT 1000`.
  The condition is the item's SQL, the same text the profiler used (the item conditions of `browser-drilldown.js`, section 5), so the rows found match the count.
- **Stops early:** with `LIMIT 1000` DuckDB stops reading once 1,000 rows are found. Rare items read the whole file: about 10 s per GB (measured for multi-pass re-reads), with progress, elapsed time and Cancel. To verify in step 1: that the `POSITIONAL JOIN` with `range` streams and stops at the limit; otherwise row numbers come from `rh` as in multi-pass.
- **Memory:** 1,000 rows, plus DuckDB's read buffers. No table of the file is built.
- **Shown:** row number (data rows from 1, header not counted), the drilled column first and highlighted, then the other columns in file order; hidden spaces shown with `value-display.js`. "1,000 of 1,919 rows" when there are more.
- **File changed (as built):** the row total read must equal the profile's, and every row numbered by position must exist; otherwise "The file has changed since it was profiled. Profile it again to see rows." (Size and last-modified time are not compared.)
- **Built (2026-12-17):** `showRows` in `browser-drilldown.js` (one item, several items together, or one value with its basis); Python twin `rows_for`; panel Rows buttons on items, values, nulls and blanks, with progress, Cancel and a way back. No download.
- **Saved profile open:** no file is attached, so "Show rows" says "Rows need the file. Profile it again to see them."

### 1.5 Values and rows for Excel
The workbook is deleted on the server right after profiling, so drill-down values are computed from the workbook sent again:
- **Values:** "Send the workbook again to see values" in the panel, on an explicit click each time, sends it with the sheet and column to `POST /api/v1/excel/drilldown`. The server reads that sheet, profiles that one column (the same result as in the whole-sheet profile: every column field is column-local) and drills it with the same rules as the browser. Same sign-in, size limit (`MAX_EXCEL_UPLOAD_MB`) and worker thread as `/excel/profile`; the workbook is deleted in `finally`, success or error. The panel note says "For sensitive data, save as CSV instead."

Show rows (built 2026-12-17, `/api/v1/excel/rows`, several items allowed):
- **Re-send the workbook.** The page still holds the picked file. "Show rows" sends it again with the sheet, column and item to a new route `POST /api/v1/excel/rows`, in one request. The server reads that sheet, applies the same Python condition, returns at most 1,000 rows as text, and deletes the workbook in `finally`, success or error, as `/excel/profile` does. Same sign-in, size limit (`MAX_EXCEL_UPLOAD_MB`) and worker thread.
- **Only on an explicit click** (decision 1). Nothing is sent until the user clicks "Send and show rows" in the panel, every time. The panel says: "Rows of an Excel file are read on the server: the workbook (3.2 MB) is sent again and deleted right after. For sensitive data, save as CSV instead."
- After a page reload the file is gone: "Pick the workbook again to see rows", checked against the profiled name, size and sheet.
- **Memory:** the same as profiling that sheet (4 MB workbook about 310 MB peak), under the 512 MB of Render.
- Not chosen: keeping a row index or a copy on the server (against the deletion rule); reading `.xlsx` in the browser (a new library).

## 2. Values not matching the main format
- **Main format:** the most common mask (`top_patterns[0]`) when it covers at least 80% of the non-blank values and less than 100%. The 80% is a named constant (decision 3), `MAIN_PATTERN_SHARE = 80`, in `profile-rules.js` and Python (a test checks they are equal). It is listed with the other thresholds (pattern, top-value and variant limits, the outlier rule, placeholder list, dummy dates) in a "Rules and limits" table in `profiling-engine.md`, and the inspector's Patterns caption says "Main format: one pattern covers 80% or more".
- **Count:** non-blank values whose mask differs: rows, distinct values and distinct masks. The inspector shows it at the top of Patterns: "Not matching 999999 (main format, 99.0%): 1,919 rows, 4 values" and the drill-down item `not_main_pattern` lists them, each with its own mask.
- **Placeholders** (`N/A`, `NA`, `-`) are counted in this item, so it stays one simple condition, and tagged "placeholder" in the list (decision 4).
- **Columns where no single mask reaches 80%** (names, addresses, free text) get no main format, so no noise. A generalised mask (runs collapsed: `Aa+ Aa+` for names) is a later idea, not in this step.
- **Dates and numbers:** dates use the detected date format (that is already "Not a date" in the date mix); integers and decimals still get masks, so a fee column of 99.5% `999` lists `free` and `99999`.
- **Comment and export:** the column comment gets "1,919 values (1.0%) do not match the main format 999999"; the export gets one row per column with a main format (count only, section 4).

## 3. Full value list per column
Every value of a column cannot be kept in the profile (a 6-lakh-row ID column has 6 lakh values), so the list is read on demand, like Show rows.
Built 2026-12-17 (`openValues` in `browser-drilldown.js`, panel kind `values`):
- **Open:** the inspector's Distinct count (a button like the other counts).
- **How (CSV/TXT):** a fresh engine opens the file on a connection kept open (`openSession` in `browser-profiler.js`) and builds a table of that column's distinct values with counts (the profiler's `groupColumn`), plus a trimmed table. Only pages of 100 values come to the page. The table is dropped when the panel closes or another count opens; Show rows and Cancel restart the engine, and the next query reads the file again. The row total must equal the profile's, else "The file has changed since it was profiled. Profile it again to see values."
- **Controls:**
  - search (contains; case ignored for A-Z only, so both engines agree), on the value as listed (as stored or trimmed);
  - most rows first / fewest rows first (ties by value, byte order);
  - only values seen once, with their count ("Only values seen once (48,210)");
  - "as stored" / "trimmed": as stored shows the space variants apart;
  - group by another column: for each listed value, the top 5 values of that column with counts and "+12 more"; a null shows as "(null)";
  - pages: Previous 100 / Next 100.
- **Each value** has a Rows button (section 1.4) and "Back to all values" returns to the same page.
- **Not built (ideas):** sort by value or length; top/bottom N other than pages; one value's full list of the other column; opening from the Top values section or the Duplicate card.
- **Cross-check:** Excel has no All values, so there is no Python version in the app; `tools/compare_drilldown.py` checks the browser against a Polars oracle on every column (8 queries, grouping, alive/closed).
- **Memory:** about 60-100 bytes per distinct value in DuckDB (1M distinct values: about 100 MB), measured when built, on the 1 GB synthetic file. Above 2 million distinct values, the list says "Too many values to list in the browser; search narrows it", and only searches run.
- **Excel (decision 2):** CSV only in v1. For an Excel profile the drill-down values (section 1.5) still work, and "All values" says "Save the sheet as CSV to see all values." No `/excel/values` route.

## 4. Privacy
- **On screen only:** drill-down values, rows and the full value list are shown in the page and kept in memory only while the profile is open. Nothing goes to browser storage (the existing test is extended), nothing goes to the server for CSV/TXT.
- **Identity columns on screen:** shown like top values today (it is the user's own file on their own screen).
- **Saved profiles** keep no drill-down values: values are never in the profile. A saved profile shows the counts as today, and the panel says "Open the file again to see values." `main_pattern` (a mask and counts) is kept like `top_patterns`, in both modes. Rows and full value lists are never saved.
- **Excel export:** the profile sheet stays as it is, plus the new "Not matching main format" count row. No drill-down values in the export in v1. A "Drill-down" sheet comes later (decision 6) and will follow the values policy (never for withheld columns, none in counts-only mode). Rows are never exported, and there is no "Download these rows" button in v1 (decision 5).
- **Excel values and rows (section 1.5):** the workbook goes to the server again only on an explicit click, and is deleted after each request; nothing is logged except the counts.

## 5. Engine parity
- **Browser:** `frontend/static/browser-drilldown.js` (new, loaded on click like `browser-duplicates.js`) exports `drillColumn(file, delimiter, column, columnProfile, onStatus)`. It uses the profiler's SQL helpers (masks, whitespace, date checks), exported from `browser-profiler.js` without changing the profile code path. One pass and multi-pass profiles drill the same way (the scan reads one column).
- **Python:** `backend/app/core/drilldown.py`, `drilldown_column(series, column_profile)`, used by the Excel route only. Polars conditions with the same meaning as the SQL, the same order (count descending, then value), truncation at 200 code points.
- **Constants:** `DRILL_VALUE_LIMIT` 20 and `DRILL_VALUE_MAX_CHARS` 200 in `lab/profile-rules.js` and `drilldown.py`; `MAIN_PATTERN_SHARE` 80 in `lab/profile-rules.js` and `profiler.py`. A Node test checks they are equal.
- **Cross-checks:**
  - `tools/compare_engines.py` compares every profile field, so `main_pattern` is compared automatically, with and without `--multipass`.
  - `tools/compare_drilldown.py` (new): profiles a CSV in the browser, drills every column there (`drillColumn`) and in Python (`drilldown_column` on the same file read as text), and compares the results field by field. Expected: ALL EQUAL on the curated drill-down file, the test pack and the large synthetic files. A pytest runs it when a browser is installed.
  - Count check: for every column and item, the item count equals the profile count it explains (Python test on the curated file; the browser through the cross-check).
  - Ties: values of equal count are ordered by value (code points).
- **Synthetic test file:** `tests/fixtures/drilldown_curated.csv` (a few hundred rows written by a script with a fixed seed), with exact expected values per item in the test, not computed.

## 6. Later items (design notes only)
- **Expected-values lists:** per column, a list of allowed values typed or pasted by the user (or "the values of column X"). Counts: rows outside the list, with drill-down. The list is input to both engines (a `rules` object passed to `profile`), stored in the saved profile, compared by `profile-compare.js`. Part of "Configurable rules" (Next 3).
- **Regex rules:** a user pattern per column. DuckDB uses RE2 and Polars the Rust regex engine: only the common subset is allowed (no look-around, no back-references), checked by a shared validator; both engines are cross-checked on the pattern before it runs. Drill-down item `rule:<name>`.
- **Reference lists, merged with Indian ID validation:** one "Format checks" section that replaces the email/phone-only validation:
  - PAN: `AAAAA9999A`, fourth letter a holder type (P, C, H, F, A, T, B, L, J, G);
  - Aadhaar: 12 digits, not starting 0 or 1, Verhoeff check digit;
  - IFSC: `AAAA0` plus 6 letters or digits;
  - PIN: 6 digits, first digit 1-9;
  - GSTIN: state code, PAN, entity digit, `Z`, check character;
  - mobile: 10 digits starting 6-9 after `+91`/`0` is removed;
  - reference lists: state names and codes, plus user-uploaded lists (one column of a CSV).
  Check digits are hard to write in SQL: they run on distinct values in JS (browser) and Python, in batches, cross-checked. Each check has a drill-down item `format:<check>`.
- **Script breakdown:** per column, values by Unicode script (Latin, Devanagari, Tamil, Telugu, Bengali...) and values mixing scripts. `\p{Devanagari}` works in RE2 and Rust regex alike. Drill-down item `script:<name>` and `script:mixed`.
- **Record-level completeness:** per row, how many columns are filled; the distribution; rows with all filled, rows with any missing; for a chosen set of columns "all filled" / "any filled". One extra streaming pass in multi-pass (a sum per row, no table). Show rows: rows with the most missing.
- **Weekday and date gaps:** for date columns, rows per weekday and per month; gaps (months, or days for daily data) with no rows between the first and last date; the largest gap. Aggregates only, kept under counts-only when the column has at least 5 dated rows (same rule as the year distribution).
- **Referential integrity across two files:** pick a second CSV in the browser, choose column A in file 1 and B in file 2: values of A missing from B (orphans), values of B never used, both with counts, top 20 and Show rows. Browser only for v1, like duplicates (no Python side, so nothing to keep in step).

## 7. Build plan (small, test-first commits)
Each step: the failing test first, then the code, then the full suite; `compare_engines` (both modes) before each engine commit. Report to the user every 2-3 commits.
1. **Spike and measure:** done 2026-12-16 (section 1.3). Collecting during profiling missed the targets: compute on click.
2. **Main format count:** `main_pattern` in both engines from existing fields, `MAIN_PATTERN_SHARE` on both sides, Node constant check.
3. **Python drill-down:** `drilldown_column` for pattern, main format, length, class, text-quality, hidden-character, validation, numeric, date and flag items; curated fixture with exact expected values; count-equals-count test.
4. **Excel route:** `/excel/drilldown`, explicit upload, workbook deleted in `finally` (tests: gone on success and on error; sign-in required; size limit).
5. **Browser drill-down:** `browser-drilldown.js` `drillColumn`, the same items; `tools/compare_drilldown.py` ALL EQUAL against Python on the curated file and the test pack.
6. **Inspector panel (done 2026-12-17):** counts become buttons; panel with progress, Cancel, "top 20 of N", hidden spaces shown; cached per column; saved profile: "Open the file again to see values"; Excel: explicit "Send the workbook again" with the save-as-CSV note. Values never reach browser storage (test).
7. **Measure (done 2026-12-17, section 1.3):** the 300 MB synthetic profile before and after (time and peak unchanged), and a drill-down click on it.
8. **Show rows and All values (done 2026-12-17):** Show rows for CSV/TXT and Excel; the full value list with search, order, once-only, stored/trimmed and group by another column (section 3).
9. **Later steps:** variant groups (whitespace, case, punctuation), main format line in the comment and export.

## Decisions (2026-12-16)
1. Show rows for Excel: re-send the workbook, only on an explicit click, with "For sensitive data, save as CSV instead."
2. Full value list: CSV only in v1. Excel shows "Save the sheet as CSV to see all values."
3. Main format share: 80%, as the named constant `MAIN_PATTERN_SHARE`, listed with the other thresholds.
4. Placeholders in "not matching the main format": counted and tagged.
5. No row download in v1.
6. Drill-down sheet in the Excel export: later, following the values policy.
7. Compute on click (2026-12-16, after step 1): profiling time and memory stay unchanged; values are computed when a column's drill-down is opened, one scan per column with progress and Cancel, cached for the session. Counts derivable from the profile (main format) stay in it. Saved profiles show counts and "Open the file again to see values". Excel: the workbook is sent again on an explicit click; Python drills only on that path and must equal the browser on the same file.
