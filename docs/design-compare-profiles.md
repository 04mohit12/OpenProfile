# Design: save and compare profiles

**Status:** draft for approval, 2026-12-11. Nothing built yet.

## Goal
Save a profile, load it later, and see what changed between two extracts of the same data (for example the November and December MDM doctor master): structure, volume, keys, completeness, validity, values and relationships, most important first.

## Where it runs
- **Saving:** the browser builds the JSON from the profile it already shows and downloads it. Nothing is stored on the server (there is no storage policy yet, and Render's disk is not kept).
- **Comparing:** in the browser, in one shared module `frontend/static/profile-compare.js`, used for both main-app and browser-profiled results, because both engines produce the same profile. Node tests drive it, like `profile-export.js`.
- **Engines:** no change in v1. Everything needed is already in the profile. Exact "new value" checks use `all_values_listed` (columns with up to 20 distinct values, `LOW_CARDINALITY_LIMIT`); for other columns only the top 10 values are known, so the comparison says "top values changed", never "new values".

## 1. JSON format (version 1)
File name: `<file stem>_profile.json`.

```json
{
  "format": "openprofile.profile",
  "format_version": 1,
  "saved_at": "2026-11-10T09:15:00+05:30",
  "label": "Doctor master - November",
  "source": {
    "file_name": "doctor_master_2026-11.csv",
    "file_type": "csv",
    "delimiter": "Comma (,)",
    "engine": "server"
  },
  "values_policy": {
    "mode": "include_values",
    "withheld_columns": ["doctor_name", "email", "mobile", "pan_no"],
    "removed_fields": ["date_max", "date_min", "numeric_max", "numeric_min", "top_values"],
    "rule": "Identity columns (PAN, email, mobile, phone, Aadhaar; registration, licence, MRN, passport and voter ID numbers) and name-like columns never keep values, ..."
  },
  "profile": { "...": "the engine's profile, minus timings, rejected-row text and withheld fields" }
}
```

- `profile` is the engine's result (same for both engines), without timings and rejected-row text. Re-opening it renders the normal panels.
- **Values policy** (approved 2026-12-11). Save profile asks "Include values" or "Counts only" (default), with the warning that values may contain personal data.
  - **Withheld columns (both modes):**
    - Identity columns: the relationships identity group (Email/Phone validation or type, or a name word pan, email, mail, mobile, mob, phone, aadhaar, aadhar).
    - Registration, licence and other ID numbers (values policy only, `isIdNumberColumn` in `profile-store.js`; relationship grouping is unchanged). Matched on whole name tokens:
      - mrn, mci, nmc, passport, epic, licence, license, aadhaar, aadhar, adhaar, adhar: the last token, followed by no/num/number/nbr/id, or joined with one (`patient_mrn`, `mrn_no`, `mcino`, `driving_licence`, `passport_no`).
      - reg, regn, registration, dl, lic, voter: only followed by or joined with no/num/number/nbr/id (`reg_no`, `regno`, `registration_number`, `dl_no`, `DLNo`, `voter_id`).
      - Not matched: `region`, `regular`, `reg_date`, `registration_date`, `registered_on`, `mrn_flag`, `mrn_count`, `licence_expiry`, `passport_expiry`, and any name starting with has/is (`has_mrn`).
    - Name-like columns: a name word equal to or ending in "name", or fname, lname, mname, surname. Code columns keep their values (`name_code`), but identity and ID numbers win (`pan_no`, `mci_reg_no` are withheld).
  - **What each mode keeps:**

    | Field | Withheld column (both modes) | Other column, Include values | Other column, Counts only |
    |---|---|---|---|
    | Counts and percentages (nulls, blanks, distinct, duplicates, validity, future/dummy dates, outlier and invalid counts) | kept | kept | kept |
    | Format masks (`top_patterns`), length distribution and min/max/avg length, date format | kept | kept | kept |
    | Year distribution | kept | kept | removed when the column has fewer than 5 dated rows |
    | Placeholder values (fixed list NA, NULL, ...); the placeholder count always stays | removed | kept | removed |
    | Top values, punctuation variant groups, flag other values | removed | kept | removed |
    | Numeric mean, standard deviation, IQR | mean removed; stddev and IQR kept | kept | removed when the column has fewer than 5 numeric values (filled rows minus non-numbers); kept otherwise |
    | Numeric min, max, median, Q1, Q3; date min/max | removed | kept | removed |
    | Key repeated combinations | removed if a near-key column is withheld | kept | removed |
    | Relationship examples | removed if the determinant or dependent is withheld | kept | removed |

    Counts only keeps no single record's value in any column: min, max, median, quartiles and the date range are each one record's value, so only aggregates stay.
  - Removed fields are deleted. The inspector and the Excel export say "withheld (counts only)" or "withheld (identity column)"; the comparison lists their checks under "Not compared" (for example "Numeric range" and "Latest date" against a counts-only baseline). `values_policy` records the mode, withheld columns and removed fields.
- **Loading rules:**
  - `format` must be `openprofile.profile`, otherwise "This is not an OpenProfile profile".
  - `format_version` higher than the app knows: refused with "Saved by a newer OpenProfile; reload the page".
  - Older versions are upgraded step by step (`UPGRADES[n]` turns version n into n + 1). Version 0 is a bare profile object (the engine's JSON written out as it is); it loads with `values_policy.mode` "unknown". A frozen v1 file (`tests/fixtures/saved_profile_v1.json`) must keep loading.
  - A profile field missing from an older save (for example `relationships.copies` before 2026-12-10) is "not measured", never zero. The comparison lists such checks under "Not compared".
- **Size:** about 3 to 6 KB per column (the 101-column file: roughly 0.5 MB).

## 2. What the comparison shows, in order (MDM)
Baseline = the saved, older profile (A). Current = the profile on screen, or a second saved file (B). Columns are matched by exact name; a name that only differs in case or surrounding spaces is matched and flagged "renamed (case/spaces)". No fuzzy rename matching in v1.

1. **Verdict line:** "9 significant, 10 notable changes; 15 of 25 matched columns unchanged". If fewer than half the columns match: "These may be different files (4 of 26 columns match)".
2. **Structure:** columns removed, added, renamed (case/spaces), moved; inferred type changed (for example `Code -> Integer`: leading zeros lost).
3. **Identity and volume:** row count; duplicate rows; row key (key lost, key changed, near-key uniqueness); ID columns that stopped being unique.
4. **Completeness:** per column, filled share (completeness %) in percentage points; columns that became empty.
5. **Validity:** email/phone/PAN etc. validity %; placeholders and dummy values; future and dummy dates; date format mix; Y/N flags with new other values.
6. **Values:** new and disappeared values (fully listed columns only); top-value share shifts; distinct count; new patterns; max cleaned length; numeric range; date range (for example `last_updated` max did not move).
7. **Relationships:** rule broken (now an exception), rule no longer reported, new exception, consistency drop, copy no longer a copy, same-information group split. A relationship missing in B without an exception is "no longer reported" (info), not "broken": it may just lack evidence (the noise lesson from the first relationships version).
8. **Not compared:** checks missing in one profile (older save, values left out, search incomplete).
9. **Unchanged columns:** collapsed.

Within a section: significant first, then notable, then file column order.

## 3. Thresholds
Three levels: **Significant** (red), **Notable** (amber), **Info** (grey). All in one constants block `COMPARE_THRESHOLDS`, shown in a "How changes are rated" note. Percentages below are percentage points (pp) of rows unless marked relative.

| Check | Significant | Notable |
|---|---|---|
| Column removed | always | - |
| Column added, renamed (case/spaces), moved | - | always (moved: info) |
| Inferred type changed | always (Empty to a type: notable) | - |
| Row count | decrease >= 5% or increase >= 20% (relative) | change >= 1% |
| Duplicate rows | 0 to any, or +0.5 pp | any increase |
| Row key | key lost or changed; near-key uniqueness -1 pp | key gains an extra column alternative |
| ID column no longer unique | always | - |
| Completeness | drop >= 5 pp, or column became empty | drop >= 1 pp; rise >= 5 pp |
| Validity % | drop >= 2 pp | drop >= 0.5 pp |
| Placeholders / dummy values | +1 pp | any new placeholder value |
| Future dates | 0 to any | increase |
| Dummy dates, date format mix | +1 pp | new format |
| New value (fully listed column) | share >= 1% | any |
| Value disappeared (fully listed) | it had >= 1% | any |
| Top value share | - | shift >= 10 pp |
| Distinct count (non-ID) | - | change >= 20% relative |
| New pattern | share >= 5% | share >= 1% |
| Max cleaned length | - | increase |
| Numeric min/max | - | outside the baseline range |
| Date max | - | moved backwards, or did not move while rows changed |
| Rule broken | both columns ID-like or identity (groups `id`, `duplicates`) | other groups |
| Exception: consistency drop | >= 5 pp | >= 1 pp; new exception |
| Copy broken, group split | - | always |
| Rule no longer reported, new rule | - | info |

**Noise guard:** a change counts only when at least 5 rows are affected (as the relationship evidence minimum), so tiny files don't light up. Thresholds are fixed in v1; making them editable belongs with "Configurable rules" (Next item 3).

## 4. Panel and Excel export
**Panel (see mock-up):**
- Results heading: new buttons **Save profile** and **Compare...** next to Export to Excel. Compare opens a file picker for a saved profile; it becomes the baseline and the profile on screen is current.
- Upload page: **Open saved profile** (shows it like a new profile, no file needed) and, from there, Compare as above, so two saved profiles can be compared without re-profiling.
- A **Changes since baseline** panel under the metric cards (above Row key): verdict line, baseline/current strip, filter (Significant / All), then the sections in the order above; one line per change, details on click, as in the relationships panel.
- Metric cards show a small delta under the value (`+12,430 (+0.8%)`).
- Column explorer: a "Change" column with a significant/notable chip; field inspector: "Since baseline" lines for the selected column.
- **Clear comparison** removes it; a new profile clears it.

**Excel export:** sheet 1 is unchanged. When a comparison is loaded, a second sheet **Changes** is added:
- row 1: title "2. Changes - <current stem> vs <baseline stem>", summary note in C1 (files, saved dates, rows, verdict, threshold note);
- header: `Level | Area | Column | Check | Baseline | Current | Change | Note`;
- one row per change, same order as the panel, frozen header, then "Not compared" rows;
- no values for a column whose values either side withheld.

## 5. Build plan (after approval, test-first, small commits)
1. Save/load format v1 (`profile-store.js`): round trip, refuse newer version, refuse non-profile JSON, missing fields stay missing, values policy (withheld identity and name-like columns, counts only); Save profile panel and Open saved profile.
2. Compare core: structure, volume, key (Node tests on synthetic profiles).
3. Column checks: completeness, type, validity, values, patterns, lengths, numbers, dates.
4. Relationship checks.
5. Changes panel, metric deltas, explorer chip, inspector lines (`test_ui_layout`).
6. Excel **Changes** sheet (`test_excel_export`, read back with openpyxl).
7. Try it on two realistic synthetic extracts and on the real file against a modified copy of its own profile (counts and column names only), then docs.

No engine logic changes are planned; if one turns out to be needed (for example a full distinct-value fingerprint for "new values" in large columns), it goes into both engines with a Node cross-check and its own design note.

## 6. As built (2026-12-11)
- Approved with changes: the save choice "Include values" / "Counts only" with a personal-data warning; identity and name-like columns never keep values (`values_policy` in the file); code columns keep theirs.
- One comparison in JS, `frontend/static/profile-compare.js`, used by the panel, explorer, inspector and Excel export. No Python copy.
- All thresholds in `COMPARE_THRESHOLDS`; "How changes are rated" is built from it (`thresholdRows()`).
- The panel says "Compares profiles, not individual records."; so does the Changes sheet summary.
- "Values withheld in the baseline" applies only to the fields in `values_policy.removed_fields` (all missing fields if a file has no such list).
- Tests: `test_profile_store.py`, `test_profile_compare.py`, `test_compare_panel.py`, `test_compare_inspector.py`, `test_compare_export.py`.
