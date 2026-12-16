# Design: parity with DataCleaner profiling

Status: approved 2026-12-16 (decisions at the end). No code. Phase 1 (drill-down) is designed in `design-drilldown.md`.

Goal: everything DataCleaner's profiling analyzers do, in both engines (server for Excel, browser for CSV/TXT including multi-pass), with identical results, and better where we can.

Source: DataCleaner 5.10.2 official docs, read 2026-12-16:
- Reference, chapter 5 "Analyzers": https://datacleaner.github.io/docs/5.10.2/html/ch05.html (ch05s01 to ch05s15)
- Component library (metrics and properties per component): https://datacleaner.github.io/docs/5.10.2/components/
- Reference data: https://datacleaner.github.io/docs/5.10.2/html/ch08.html, ch09.html, ch10.html, ch11s03.html

Status key: **have** = we compute it today in both engines; **partial** = we have something close but not the same metric or option; **missing**.

## How new work fits the engines

Three ways to compute something. Each analyzer below says which one it uses.

- **A. In the profile (per column).** Added to the per-column step: Polars in `profiler.py`, DuckDB SQL in `browser-profiler.js`, shared rules in `lab/profile-rules.js`. In multi-pass it runs inside the existing column-group steps (`R.planColumnGroups`), so no extra file read. Costs time and memory on every profile, so each batch is measured against a budget (as phase 1 step 1: at most +10% time, +100 MB peak).
- **B. On demand, from one column's distinct values.** Like the drill-down "All values" list: re-read one column, count distinct values (as stored and trimmed), then compute from that table weighted by count. Exact for anything that depends on the value only (patterns with options, matchers, dictionaries). Multi-pass: one narrow read of that column (about 10 s per read at 800 MB); distinct tables too large for memory are split by hash (`R.aggregatePlan`).
- **C. On demand, several columns.** Like "Find duplicates": the user picks columns and starts it; the file is read again for those columns only. Multi-pass: one narrow read, rows aligned by `POSITIONAL JOIN` as today. Excel: the sheet is re-sent on an explicit click (same rule as drill-down Show rows) because the workbook is deleted after profiling.

Every new metric: a rule in `profile-rules.js` (if it has logic), the same in Python, a Node cross-check, a row in `tools/compare_engines.py`, a check with `--multipass`, and a try on a realistic synthetic file.

## Matrix

### 1. Value distribution (ch05s12, value_distribution)

| Item | Status | Notes / how |
|---|---|---|
| Total count | have | Row count. |
| Null count | have | Plus blanks, placeholders, which DataCleaner does not separate. |
| Distinct count | have | Plus trimmed, case-insensitive and punctuation-variant distinct counts. |
| Unique count (values seen once) | partial | Not reported as a number. A: count of `g` rows with count 1, free in the existing count table. Phase 1 shows singletons in the value list. |
| Value count per value | partial | Top 10 today (`TOP_VALUE_LIMIT`). Phase 1: top 20 in the profile (A), full list on demand (B). |
| Top n most frequent | partial | Phase 1 (full list: top N). |
| Bottom n most frequent | missing | Phase 1 (full list: sort ascending, bottom N). |
| Record unique values (option) | n/a | We always count; whether values are shown follows the values policy (withheld fields, identity columns, counts-only saved profiles). |
| Record drill-down information (option) | missing | Phase 1. DataCleaner keeps row references in memory; we re-read the file on click, so profiling memory does not grow. |
| Group column (option) | missing | Phase 1 "All values: group by" (C, two columns). |

### 2. Pattern finder (ch05s07, pattern_finder)

Our masks map each character: digit to 9, upper to A, lower to a, other letters to A, marks dropped, everything else kept. DataCleaner builds tokens (text, number, delimiter, mixed) and can let token lengths expand.

| Item | Status | Notes / how |
|---|---|---|
| Match count per pattern | partial | Top 10 patterns (`TOP_PATTERN_LIMIT`). Phase 1: drill into a pattern (its values, its rows) and "not matching the main format". Full pattern list: B. |
| Pattern count | have | `distinct_pattern_count`. |
| Discriminate text case | partial | Always on (A vs a). Option off = fold case: B. |
| Discriminate negative numbers | partial | Always on (the minus sign is kept). Option off: B. |
| Discriminate decimals | partial | Always on (the dot is kept). Option off: B. |
| Enable mixed tokens (`?`) | missing | B: token mode where a run mixing letters and digits becomes `?`. |
| Ignore repeated spaces | missing | B: collapse runs of spaces before masking. |
| Upper / lower case patterns expand in size | partial | Ours is fixed width (both "expand" off). B: token mode, where a run of the same class is one token whose length may vary (DataCleaner default: lower expands, upper does not). |
| Predefined token name + regexes | missing | B: user-named regexes replaced before masking (e.g. TITLE = Mr/Mrs/Dr). Regex dialect risk, see "Parity risks". |
| Decimal separator, thousands separator, minus sign | missing | B: settings used by token mode, so "1,00,000.50" and "100000.50" can be one number token. Indian grouping must be allowed. |
| Group column | missing | C: patterns per value of a second column. |

Better: the profile flags a main format (`MAIN_PATTERN_SHARE` = 80) and lists values not matching it, with placeholders counted and tagged (phase 1). Options run on demand, so the default profile stays fast.

### 3. String analyzer (ch05s10, string_analyzer)

| Metric | Status | Notes / how |
|---|---|---|
| Row count, Null count, Blank count | have | |
| Min / Max / Avg chars | have | As stored and cleaned (Excel TRIM). |
| Total char count | missing | A: sum of lengths (we already compute lengths). |
| Min / Max / Avg white spaces | partial | We count values with surrounding, repeated, non-breaking and zero-width spaces. A: per-value count of spaces, then min/max/avg. |
| Word count, Min / Max words | missing | A: split on whitespace runs. Words must be defined the same in both engines (a shared rule, cross-checked). |
| Uppercase chars, Lowercase chars | partial | We count values that are all upper / all lower / mixed. A: character counts with `\p{Lu}` / `\p{Ll}`. |
| Uppercase chars (excl. first letters) | missing | A: upper letters not at the start of a word. |
| Entirely uppercase / lowercase count | have | `uppercase_count`, `lowercase_count`. |
| Digit chars | partial | We count values containing a digit (`contains_digit_count`). A: character count with `\p{N}` (the same class the masks use). |
| Diacritic chars | missing | A: letters carrying a combining mark after decomposition (NFD). Needs the same normalisation in DuckDB, Polars and JS; the spike checks this, else count `\p{M}` in NFD form. |
| Non-letter chars | missing | A: characters that are not `\p{L}`, spaces excluded or included as DataCleaner does (to confirm on a test file, since the docs do not say). |

Better: hidden whitespace (non-breaking, zero-width, line breaks), placeholders, special and non-ASCII characters, case variants and punctuation variants are already reported, and drill-down will show the values behind each count.

### 4. Character set distribution (ch05s03, character_set_distribution)

| Item | Status | Notes / how |
|---|---|---|
| Values per script (Latin, Cyrillic, Han, Devanagari, ...) | partial | We count non-ASCII values only. A: for a fixed list of scripts, the number of values containing a character of that script (`\p{Latin}`, `\p{Devanagari}`, ...; RE2 in DuckDB and the Rust regex in Polars both support script classes). Scripts with zero values are not listed. |

Better: Indian scripts (Devanagari, Tamil, Telugu, Bengali, Gujarati, Kannada, Malayalam, Gurmukhi, Oriya) named, and mixed-script values (e.g. Latin plus Devanagari in one name) counted and drillable.

### 5. Number analyzer (ch05s06, number_analyzer)

We profile numbers when at least half the filled values parse and the name is not code-like. DataCleaner needs the user to convert the column to a number first.

| Metric | Status | Notes / how |
|---|---|---|
| Row count, Null count | have | Plus `numeric_invalid_count` (values that do not parse). |
| Highest / Lowest value | have | |
| Mean | have | |
| Median, 25th / 75th percentile | have | Linear interpolation, same in both engines. |
| Standard deviation | have | Sample. |
| Variance | missing | A: from the same moments as the standard deviation. |
| Sum | missing | A. |
| Sum of squares, Second moment | missing | A: sum of x^2; second central moment sum of (x - mean)^2. |
| Geometric mean | missing | A: exp(mean(ln x)); shown only when every value is above 0, else "n/a". |
| Skewness, Kurtosis | missing | A: bias-corrected sample skewness and excess kurtosis (as Excel SKEW/KURT, which DataCleaner's Apache Commons Math also uses; to confirm in the spike). Computed from the same power sums in both engines, one formula, rounded to 4 places. |
| Descriptive statistics (option, memory) | n/a | We always compute; DuckDB and Polars give quantiles without keeping all values in Java memory. Multi-pass already handles this per column group. |

Better: outliers by the 1.5 IQR rule (with drill-down to the outlier rows in phase 1), invalid values counted and listed, statistics skipped for codes so an ID column does not get a meaningless mean.

### 6. Date/time analyzer (ch05s05, date_time_analyzer)

DataCleaner needs typed dates and reports results as days since 1970-01-01. We parse many text formats and show real dates.

| Metric | Status | Notes / how |
|---|---|---|
| Row count, Null count | have | Plus `unparsed_date_count`. |
| Highest / Lowest date | have | |
| Mean, Median, 25th / 75th percentile | missing | A: on day numbers, shown as dates. |
| Skewness, Kurtosis | missing | A: same formula as numbers, on day numbers. |
| Descriptive statistics (option) | n/a | Always on, as for numbers. |
| Times of day | partial | We parse date-times; time-of-day statistics (earliest, latest, hour distribution) are not reported. Later, A. |

Better: future dates, dummy dates (`DUMMY_DATES`), mixed formats, two-digit years (RR pivot 50, flagged), ambiguous day/month flagged.

### 7. Weekday, Month, Year, Week number distribution (ch05s14 and component library)

| Item | Status | Notes / how |
|---|---|---|
| Year distribution | have | `year_distribution`. |
| Month distribution | missing | A: 12 counts. |
| Weekday distribution | missing | A: 7 counts, Monday first. |
| Week number distribution | missing | A: ISO week numbers by default. |
| Week options: first day of week, minimal days in first week | missing | Profile setting, default ISO (Monday, 4). Non-ISO settings need one week-number formula written in both engines (no reliance on DuckDB `week()` vs Polars `dt.week()`), cross-checked over many years. |

Better: weekend share and day-of-month spikes (e.g. everything on the 1st) as checks, drillable.

### 8. Date gap analyzer (ch05s04, date_gap_analyzer)

| Item | Status | Notes / how |
|---|---|---|
| Date gap count per group, total date gap count | missing | C: user picks FROM, TO and an optional group column; sort by group and FROM; a gap is a FROM later than the previous TO; overlaps counted apart. |
| Group column | missing | C. |
| Count intersecting from and to dates as overlaps | missing | Option. |
| Fault tolerant switch from/to dates | missing | Option: swap when FROM is after TO, and count those rows. |

Multi-pass: one narrow read of up to 3 columns; the sort needs memory for those columns only. Better: drill to the rows on each side of a gap or overlap.

### 9. Boolean analyzer (ch05s01, boolean_analyzer)

| Item | Status | Notes / how |
|---|---|---|
| True / False / Null count per column | partial | Y/N-style flag check (`flag_other_count`) and top values. A: map true-like and false-like words (Y/N, Yes/No, T/F, 1/0, True/False) with a shared list; report true, false, null, other. |
| Combination count, total combination count | missing | C: user picks flag columns; count each true/false/null combination. |

### 10. Completeness analyzer (ch05s02, completeness_analyzer)

| Item | Status | Notes / how |
|---|---|---|
| Per-column null / blank | have | Plus placeholders. |
| Row count, valid row count, invalid row count | missing | C: over the columns the user picks. |
| Conditions per column: not null; not blank or null; null required; blank or null required | missing | C: one condition per column. Option "placeholders count as missing" (default on): better than DataCleaner. |
| Evaluation mode: any field incomplete / all fields incomplete | missing | C. |
| Additional output values | n/a | Drill-down to incomplete rows covers it (Show rows, up to 1000). |

### 11. Fill pattern (component library: fill_pattern)

| Item | Status | Notes / how |
|---|---|---|
| Fill pattern per combination of columns | missing | C: for the picked columns, each row becomes a pattern like "filled, null, blank, filled"; count each pattern. |
| Inspection type per column: null/blank/filled; null/filled; distinct values | missing | Option per column. |
| Group column | missing | Option. |

Better: a "most common fill patterns" summary for the whole file (all columns) could be in the profile as A later, using one bit per column; measure first.

### 12. Unique key check (ch05s11, unique_key_check)

| Item | Status | Notes / how |
|---|---|---|
| Row count, Null count, Unique count, Non-unique count | have | Distinct counts and duplicate values per column; Unique count as in 1. |
| Buffer size (option) | n/a | DuckDB and Polars manage memory; multi-pass splits by hash. |

Better: `key_analysis` finds the smallest key of 1 to 3 columns with no column chosen, near-keys at 90% with the repeated combinations, exact duplicate rows, possible duplicate records.

### 13. Value matcher (ch05s13, value_matcher)

| Item | Status | Notes / how |
|---|---|---|
| Expected values list | missing | B: the user types or pastes a list for a column. |
| Case sensitive / White space sensitive matching | missing | B: options; the trimmed distinct table already exists. |
| Null count, Unexpected value count, Value count per value | missing | B, with drill-down to the unexpected values and their rows. |

Better: suggest the expected list from the profile (top values of a low-cardinality column) and show near matches (case, spaces, punctuation variants) of each unexpected value.

### 14. Reference data matcher (ch05s08, reference_data_matcher) and its reference data

| Item | Status | Notes / how |
|---|---|---|
| Columns x dictionaries matrix (true/false/null counts, combinations) | missing | B per column; C for combinations. |
| Dictionaries: value list | missing | Typed or pasted list. |
| Dictionaries: text file | missing | A local text file; in the browser it is read locally and never uploaded. |
| Dictionaries: datastore column | missing | A column of another CSV or sheet (as for referential integrity). |
| Synonym catalogs (master term + synonyms; text file or datastore; case sensitive option) | missing | B: count values that are a synonym, per master term; "would standardise to" view. Replacing values is cleaning, not profiling: report only. |
| Synonym lookup options: replace inlined synonyms, retain original value | later | Only for a later cleaning step. |
| String patterns: regex (match entire string option) | missing | B. Regex dialect risk, see below. |
| String patterns: simple patterns (pattern finder syntax, e.g. `aaaa@aaaa.aaa`) | missing | B: compare with our masks; no regex, so no dialect risk. |

Reference data is user data: kept only in the page (or in the saved profile as counts, never the lists, unless the user saves them on purpose; to decide later). Excel: lists are sent with the sheet on the explicit click.

### 15. Referential integrity (ch05s09, referential_integrity)

| Item | Status | Notes / how |
|---|---|---|
| Foreign key column checked against a column of another table / datastore | missing | Within one file we have relationships (A -> B rules), which is a different check. New: two files (two CSVs in the browser, both read locally; or two sheets) and a column of each; count and list foreign-key values with no match. Multi-pass: distinct values of the referenced column first (B), then a narrow read of the foreign key. |
| Ignore null values | missing | Option, default on; placeholders treated as null by an option. |
| Cache lookups | n/a | A hash join, no per-row lookups. |

Better: match counts after trimming and after case folding, so "near misses" are reported apart from true orphans.

### 16. Not profiling, not planned

- **Machine learning analyzers (ch05s15):** train classifiers; not profiling. Not planned.
- **Mark rows (component library):** counts rows that reach it through filters and transformers. It needs a rule pipeline. Later, with rules (phase 7).
- **Filters (Number range, Date range, String length range, Validate in dictionary, Validate with string pattern ANY/ALL, Date mask matcher):** transformations and filters, not analyzers. Their checks come as rules in phase 7 and reuse phase 5 matchers.

## Parity risks (both engines identical)

- **Floating point.** Sums and moments in a different order can differ in the last digit. One formula, the same accumulation (power sums), rounding to 4 places, and the Node and `compare_engines.py` checks. Known today: last digit of mean/stddev near 2^63.
- **Unicode classes.** DuckDB (RE2), Polars (Rust regex) and JS may use different Unicode versions. Each script and class is tested on a fixed synthetic set that includes new characters; anything that differs is mapped by a shared table instead of a regex class.
- **Normalisation (diacritics).** Must give the same decomposition in all three; checked in the spike before committing to it.
- **User regexes.** RE2, Rust regex and JS differ (look-around, backreferences). Accept only a common subset, refuse the rest with a message, and cross-check.
- **Week numbers.** One formula in both, not each library's own.
- **Ties.** Every ranked list uses count descending, then value ascending (as today).

## Phased plan

Each phase: design note or section first, then small test-first commits, both engines, multi-pass, `compare_engines.py` all equal, a realistic synthetic file, no push. Each phase that adds to the profile (A) gets its own budget check like phase 1 step 1.

| Phase | Content | Mode |
|---|---|---|
| 1 | Drill-down (`design-drilldown.md`, 14 steps): top 20 values, drill to rows, not matching the main format, full value list with search, sort, top/bottom N, singletons, group by. Closes most of 1 and part of 2. | A + B + C |
| 2 | Per-column metrics: unique count; string analyzer metrics (total chars, whitespace, words, character counts, diacritics); character sets; number (sum, variance, sum of squares, second moment, geometric mean, skewness, kurtosis); date (mean, median, quartiles, skewness, kurtosis); month, weekday and ISO week distributions; boolean true/false/null. | A |
| 3 | Pattern finder options: case, negatives, decimals, mixed tokens, repeated spaces, token mode (expand), predefined tokens, separators and minus sign, full pattern list, group column. | B (+ C for group) |
| 4 | Multi-column on demand: completeness (conditions, any/all), fill pattern, boolean combinations, date gap. | C |
| 5 | Matching: Indian ID checks (PAN, GSTIN, IFSC, PIN, mobile, Aadhaar Verhoeff), value matcher, dictionaries (list, file), string patterns (simple, regex subset), synonym catalogs, reference data matrix. | B / C |
| 6 | Second file: referential integrity, dictionaries and synonyms from another file or sheet. | B + C |
| 7 | Rules: ranges (number, date, length), validate in dictionary / pattern, mark rows; week options other than ISO; time-of-day statistics. | A / C |

Excel export and saved profiles: every phase adds its counts; values follow the values policy, as decided for phase 1 (drill-down sheet later).

## Decisions (review 2026-12-16)

Matrix and phases approved.

1. **Phase 2 budget.** Each metric is measured on its own. A metric within budget (at most +10% profiling time and +100 MB peak memory on the synthetic 300 MB and 800 MB multi-pass files, both engines) always runs. A metric over budget goes behind an "Extended statistics" setting, off by default.
2. **Definitions.** Where DataCleaner does not define a metric exactly, we use a standard documented definition (sample variance, ISO week, a stated percentile method: linear interpolation) and show the definition in the UI. DataCleaner quirks are not copied.
3. **Reference lists.** A saved profile stores only a list's name, size, hash and match counts, never its contents.
4. **Phase 5 includes the Indian ID checks** already on the roadmap: PAN, GSTIN (with check character), IFSC, PIN, mobile, Aadhaar (Verhoeff check digit). Each is a shared rule in `profile-rules.js` and Python, cross-checked in Node, with counts of valid / invalid and drill-down to invalid values.
