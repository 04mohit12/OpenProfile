# Profiling engine

## Two engines, one result
- **Main app:** files up to `MAX_UPLOAD_MB` are uploaded and profiled by `backend/app/core/profiler.py`. On Render the limit is 25 MB, and Excel has its own limit of 10 MB (`MAX_EXCEL_UPLOAD_MB`).
- **Browser:** larger CSV/TXT files are profiled inside the browser with DuckDB-WASM (`frontend/static/browser-profiler.js`) and never uploaded. The 372 MB, 6-lakh-row test file takes about 17–20 s on the live site.
- **Both engines give identical results on every field.** Shared rules and search logic live in `frontend/static/lab/profile-rules.js` and are cross-checked against Python in Node (see `testing.md`).
- **Only known difference:** the last binary digit of the mean or stddev for numbers near 2^63.
- **Engine checks:** both engines are compared field by field with sandbox harnesses, which are **not in the repo**. Files used: the test pack, fuzz files, synthetic key and relationship files, a 600k×101 wide file and the real file.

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
  - rules with up to 5% exceptions, with examples;
  - reported only with real evidence: an evidence test against chance agreement, plus at least 5 values of A seen on 2+ rows (2 for same-information groups).

## UI
- Metric cards; the Total rows card shows duplicate rows.
- Row key and Column relationships panels.
- Column explorer and field inspector, with a comment and relationship lines for each column.
- Browser profiling progress and a Cancel button.

## Excel export
One sheet in the user's workbook layout:
- headers and column widths;
- a summary note in C1, with the Key and Relationships lines;
- a block per column, including its relationship rows.
