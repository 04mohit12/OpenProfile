# Design: drill-down from every count to its values and rows

**Status:** design approved 2026-12-16 with the decisions at the end. Nothing built yet. Step 1 (spike and measure) is next, after the parity matrix (`docs/design-datacleaner-parity.md`) is reviewed.
Mock-up: `docs/mockups/drilldown.html` (synthetic data generated in the page, no real file). Serve the repo folder, or open the file in a browser that loads `../../frontend/static/styles.css`.

## Goal
Match DataCleaner's profiling depth, starting with drill-down: every count in the field inspector opens the values behind it, and from there the full rows.
- **Step 1 (during profiling):** for each count, the distinct values behind it, with their counts: the top 20 values, plus how many distinct values there are.
- **Step 2 (on demand, "Show rows"):** the file is read again in the browser and up to 1,000 full rows matching that count are listed.
- **New check:** "Values not matching the main format", per column (a PIN column that is 99% `999999` lists `MMM33444`).
- **New view:** the full value list of a column, with search, sort, top and bottom N, singletons and group by another column.

Nothing changes in what the profile counts today. Drill-down only lists what is behind counts that already exist, plus one new count (section 2).

## Principles
1. **Collected while the column is in memory.** Both engines already hold each column as distinct values with counts while profiling it (browser: `g` as stored and `u` trimmed; Python: `value_counts`). Examples come from these tables, so multi-pass needs no extra read of the file: examples are column-local, like every other column field.
2. **Bounded.** At most 20 values per item, and long values cut at 200 characters (`DRILL_VALUE_MAX_CHARS`, flagged `truncated: true`; the count stays exact). The memory cost does not grow with the file.
3. **Same definition as the count.** Each item uses exactly the condition of the count it explains, so its `count` field equals the count already shown (a test checks this for every item).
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

### 1.2 Profile format
A new field on each column, so the existing fields stay as they are:

```json
"drilldown": {
  "limit": 20,
  "items": {
    "pattern:AAA99999": { "count": 473, "distinct": 1, "values": [{ "value": "MMM33444", "count": 473 }] },
    "not_main_pattern": { "count": 1919, "distinct": 4, "values": [ ... ] },
    "case_variants": { "count": 812, "distinct": 37, "groups": [{ "count": 120, "values": [ ... up to 5 ] }] }
  }
}
```
- `count` = rows behind the item; `distinct` = distinct values behind it (so the panel can say "top 20 of 1,234").
- Items with a count of 0 are left out. An item that the engine did not measure (older profile, withheld) is absent, and the panel says why (section 4).
- Main pattern summary (section 2) is a column field: `main_pattern: { "pattern": "999999", "percentage": 99.04, "other_count": 1919, "other_distinct": 4, "other_patterns": 4 }`.

### 1.3 Memory and time
**Measured 2026-12-16 (Python prototype, synthetic doctor master, 200,000 rows x 14 columns, 29 MB):**

| | |
|---|---|
| Profile JSON without drill-down | 45 KB |
| Drill-down JSON | 80 KB in all; 5.7 KB per column on average; at most 20.5 KB (address: 24 items) |
| Python time | profile 21.5 s; examples +5.3 s (+25%) with one filter per item, unoptimised |

- **Size bound:** about 45 items x 20 values x 200 characters = at most about 225 KB of JSON per column; 100 columns at most 22 MB, in practice 0.6-2 MB (the measured average). In the browser, JS objects take about 2-3 times the JSON size. It is independent of the number of rows.
- **Browser engine:** one grouped query per item family over `u` or `g` (patterns, lengths, classes, text checks), using a bounded top-20 aggregate (`min_by(t, (-n, t), 20)`: memory is items x 20 values, never a sort of the whole table). `u` and `g` already exist for each column, also in multi-pass, so no extra file read and no extra peak table.
- **Target, measured in step 1 before anything else is built:** at most +10% time and +100 MB peak, on the 300 MB, 800 MB and 1 GB synthetic files of 2026-12-16, one pass and multi-pass. If `min_by(..., n)` with a struct key is not in DuckDB-WASM 1.32.0, the fallback is `row_number() OVER (PARTITION BY item ORDER BY n DESC, t)` on the rows that match an item, measured the same way.
- **Python:** the same single grouped pass (`sort` then `group_by(...).head(20)`), target +10%.

### 1.4 Show rows (browser, CSV/TXT)
- **Where:** a "Show rows" button on every drill-down item, and on every value in its list ("rows with this value").
- **How:** the page still holds the picked `File` (`state.file`). A fresh DuckDB engine (as "Find duplicates" does) reads it again with the profile's delimiter, every column as text:
  `SELECT r.i + 1 AS row, data.* FROM range(<total rows>) r POSITIONAL JOIN read_csv(...) data WHERE <item condition on the column> LIMIT 1000`.
  The condition is the item's SQL, the same text the profiler used (one function per item in `drill-rules.js`, section 5), so the rows found match the count.
- **Stops early:** with `LIMIT 1000` DuckDB stops reading once 1,000 rows are found. Rare items read the whole file: about 10 s per GB (measured for multi-pass re-reads), with progress, elapsed time and Cancel. To verify in step 1: that the `POSITIONAL JOIN` with `range` streams and stops at the limit; otherwise row numbers come from `rh` as in multi-pass.
- **Memory:** 1,000 rows, plus DuckDB's read buffers. No table of the file is built.
- **Shown:** row number (data rows from 1, header not counted), the drilled column first and highlighted, then the other columns in file order; hidden spaces shown with `value-display.js`. "1,000 of 1,919 rows" when there are more.
- **File changed:** before reading, the page compares the file's size and last-modified time with those at profiling. If they differ: "The file has changed since it was profiled. Profile it again to see rows." The row total read must also equal the profile's, else the same message.
- **Saved profile open:** no file is attached, so "Show rows" says "Rows need the file. Profile it again to see them."

### 1.5 Show rows for Excel
The workbook is deleted on the server right after profiling, so there is nothing to read rows from. Proposed:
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
- **Open:** "All values" in the inspector's Top values section, and the Distinct and Duplicate cards.
- **How (CSV/TXT):** a fresh engine reads only that column (and the group-by column) from the file into a table of distinct values with counts, the same `g`/`u` as the profiler. Only pages of 100 values come to the page; the table stays in DuckDB until the panel closes, then is dropped.
- **Controls:**
  - search (contains, case ignored, on the trimmed value);
  - sort by count (high to low, low to high), value (A-Z, Z-A), length;
  - top N and bottom N (20, 100, 1,000);
  - singletons: values that appear once, with their count ("48,210 values appear once") and the list;
  - "as stored" / "trimmed": as stored shows the space variants apart;
  - group by another column: pick a column, then for each value the other column's values and counts (top 5 per value, "+12 more"), or pick one value to see the other column's full list. Every combination is one row of a `GROUP BY a, b`, so memory is distinct pairs.
- **Each value** has "Show rows" (section 1.4).
- **Memory:** about 60-100 bytes per distinct value in DuckDB (1M distinct values: about 100 MB), measured in step 7 on the 1 GB synthetic file. Above 2 million distinct values, the list says "Too many values to list in the browser; search narrows it", and only searches run.
- **Excel (decision 2):** CSV only in v1. For an Excel profile the drill-down examples still show, and "All values" says "Save the sheet as CSV to see all values." No `/excel/values` route.

## 4. Privacy
- **On screen only:** drill-down values, rows and the full value list are shown in the page and kept in memory only while the profile is open. Nothing goes to browser storage (the existing test is extended), nothing goes to the server for CSV/TXT.
- **Identity columns on screen:** shown like top values today (it is the user's own file on their own screen).
- **Saved profiles** follow the existing values policy:

  | Field | Withheld column (identity, ID number, name-like), both modes | Other column, Include values | Other column, Counts only |
  |---|---|---|---|
  | `drilldown` item counts and distinct counts | kept | kept | kept |
  | `drilldown` values and groups | removed | kept | removed |
  | `main_pattern` (a mask and counts) | kept | kept | kept |

  `drilldown` values join `WITHHELD_FIELDS` and the counts-only removals in `profile-store.js`; the panel then says "Values withheld (identity column)" or "(counts only)", the same wording as now. Rows and full value lists are never saved.
- **Excel export:** the profile sheet stays as it is, plus the new "Not matching main format" count row. No drill-down values in the export in v1. A "Drill-down" sheet comes later (decision 6) and will follow the values policy (never for withheld columns, none in counts-only mode). Rows are never exported, and there is no "Download these rows" button in v1 (decision 5).
- **Excel rows (section 1.5):** the workbook goes to the server again only on an explicit click, and is deleted after each request; nothing is logged except the counts.

## 5. Engine parity
- **One definition per item.** `frontend/static/lab/drill-rules.js` (new, shared like `profile-rules.js`) holds the list of items, their SQL conditions for DuckDB, and the constants (`DRILL_VALUE_LIMIT` 20, `DRILL_GROUP_LIMIT` 20, `DRILL_GROUP_VALUE_LIMIT` 5, `DRILL_VALUE_MAX_CHARS` 200, `MAIN_PATTERN_SHARE` 80). Python has the same list (`DRILL_ITEMS` in `profiler.py`) with Polars conditions. A Node test checks that both lists and the constants are equal.
- **Python:** in `profile_dataframe`, each column's `value_counts` (stored and trimmed) gets the item columns (mask, length, flags) once, then `sort(["n", "value"], descending=[True, False])` and `group_by(item).head(20)`, the same order as the browser. Truncation cuts at 200 characters (code points in both: Polars `str.slice`, DuckDB `substring`).
- **Browser one pass and multi-pass:** the same code, run per column on `u`/`g` while the column is loaded; multi-pass changes nothing.
- **Cross-checks:**
  - `tools/compare_engines.py` already compares every field, so `drilldown` and `main_pattern` are compared automatically, with and without `--multipass`. Expected: ALL EQUAL on the test pack, the curated drill-down file and the large synthetic files.
  - Node cross-check: each item condition run in DuckDB (as SQL text, checked against a JS reference) and in Python on random tables of tricky values (spaces, NBSP, zero-width, Devanagari, Tamil, emoji, `inf`, `nan`, `-0`, dates around today and 1900) must select the same values. One Node call per set, as the key and relationship checks do.
  - Count check: for every column and item, `drilldown.items[x].count` equals the inspector count it explains (Python and browser).
  - Ties: a fixture with many values of equal count checks the order (count, then value bytes).
  - Show rows: on the curated file, the rows found for each item equal the rows Python finds with the same condition (row numbers), and the item count equals the profile count when fewer than 1,000.
- **Synthetic test file:** `tests/fixtures/drilldown_curated.csv` (about 2,000 rows, fixed seed), with exact expected examples per item written in the test, not computed.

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
Each step: the failing test first, then the code, then the full suite; `compare_engines` (with and without `--multipass`) on the test pack and the curated file before each engine commit.
1. **Spike and measure (no app change):** browser top-20 query on `u` (`min_by` with a struct key, or the window fallback) and the `range POSITIONAL JOIN` row read; time and peak on 300 MB / 800 MB / 1 GB synthetic files, one pass and multi-pass. Stop and report if over +10% time or +100 MB.
2. **Shared rules:** `drill-rules.js` and `DRILL_ITEMS` in Python with the constants; Node test that both lists and constants match.
3. **Python examples:** `drilldown` for pattern, length, class and main format items; curated fixture with exact expected values; count-equals-count test.
4. **Browser examples, same items:** cross-check and `compare_engines` ALL EQUAL (both modes).
5. **Text quality and variants items** (Python then browser, as 3-4).
6. **Validation, numeric, date and flag items** (Python then browser).
7. **Main format count:** `main_pattern`, column comment line, export row (both engines, cross-check).
8. **Inspector drill-down panel:** counts become buttons, panel with values, "top 20 of N", hidden spaces shown; tests in `test_browser_profiling` style plus a page check at 1280 px and 375 px, light and dark.
9. **Show rows (CSV/TXT):** fresh engine, early stop, Cancel, file-changed check; row-equality test against Python on the curated file.
10. **Saved profiles and export:** values policy for `drilldown`, frozen v1 file still loads (no `drilldown`: "not measured"), export gets the main-format count row only.
11. **Full value list:** search, sort, top/bottom N, singletons, as stored / trimmed; memory measured on 1 GB synthetic.
12. **Group by another column** in the value list.
13. **Excel rows** (`/excel/rows` on an explicit click, deleted in `finally`, test that the file is gone on success and error); Excel "All values" shows the save-as-CSV message.
14. **Try on a realistic file** (synthetic large files; on a real file only when the user names it and runs it: column names and counts only), then update `profiling-engine.md` and `status.md`.

## Decisions (2026-12-16)
1. Show rows for Excel: re-send the workbook, only on an explicit click, with "For sensitive data, save as CSV instead."
2. Full value list: CSV only in v1. Excel shows "Save the sheet as CSV to see all values."
3. Main format share: 80%, as the named constant `MAIN_PATTERN_SHARE`, listed with the other thresholds.
4. Placeholders in "not matching the main format": counted and tagged.
5. No row download in v1.
6. Drill-down sheet in the Excel export: later, following the values policy.
