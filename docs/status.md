# Status

**As of 2026-12-24.**

## Latest
- **Pushed:** everything up to `fce8213` (checked against `origin/feature/advanced-profiling` on 2026-12-22).
- **Not pushed:** `909744c` and everything after it.
- **Placeholders are missing values:** NA, N/A, -, null, 0000-00-00 no longer count against the 80% rule, nor as "not a number" or "not a date". A fee column with 25% NA keeps its statistics.
- **Show rows for findings on two columns** is checked in a real browser with `tests/fixtures/pairs_curated.csv`.
- **Checks only on columns whose type fits them:** a mixed `mrn` no longer gets "not a number"; same rule for dates, flags, phones, outliers and special characters (`docs/profiling-engine.md`, "When a check applies").
- **Tests:** 1803 passed, 24 skipped.

## On `feature/pair-review`: Sample Pair Manager
Design and decisions: `docs/design-pair-review.md`. Not merged into `feature/advanced-profiling`; pushed by the user only.
- **Built:** steps 1-7 (read and save the `.xls`, comparison, Review, Table, thresholds, suggestions, report). The file writer only ever changes Same? cells.
- **Rules from the MDM reviewer (2026-12-23):**
  - `da84d7a` Aadhaar (Verhoeff check, masked), driving licence and voter ID are identifiers; gender is only a conflict.
  - `030a84c` Placeholders in every field, as named lists; grey "Not evidence", never a match.
  - `70d2c8d` Compatible name, one matching identifier and the address: Yes, High.
  - `8ba0140` Joint and spouse names: No, High, note "Apply False Positive Filter in MDM", with a filter, an export and the Note column.
  - Colours and "How pairs are compared" match these rules.
  - Second round: a marker in a name is enough for joint, except MEENA W/O RAVI beside MEENA (one person, unless the genders differ); without one, another given name and different genders. Same PAN stays No, High. Any driving licence value counts. ABCDE1234F and 9876543210 are placeholders. A review report also brings removed notes back.
- **Selectable rules for any client (2026-12-24), steps 1-6 of 11:** the rules read column types only; client words and placeholder values are a profile to save and load (never committed); every rule has an ID and a switch; pairs decided by hand and in bulk are counted apart; a file opens on its column types and entity. Batch A/B suggestions did not change in steps 2 to 6. The proposed rules: `docs/pair-review-rules.md`.
- **Not started, waits for approval:** steps 7-11 (optional cleaning rules, general rules G1-G11, presets for the other entities, rules made by the user). Birth dates with a typing error (P12) are being checked.
- **Tests:** 3408 passed, 24 skipped.
- **Open:** import of a saved file into MDM is not proven; test on a second Render service; step 8 waits for that test.
- **Checked on Render (sign-in):** bad email, rate limit, wrong code, real sign-in and sign-out all work.

## Done on 2026-12-08
- Python 3.11.9 pinned on Render; login tests no longer touch Neon; unused mail imports removed.
- Every requirement pinned; psycopg held at 3.3.9 for the office laptop.
- Row key analysis and panel; the cache fix (`no-cache`).
- Joined ID-number names (`memidnum` etc.) recognised as IDs; faster cross-check tests.
- Column relationships in both engines, with the panel, inspector lines and export rows. Main app vs browser: 0 mismatches in 31,526 checks.

## Done on 2026-12-09
- `CLAUDE.md`, `docs/` and the `openprofile-release` skill added.
- `settings.json` blocks reads of `.env`.
- The untracked test folder was moved outside the repo.

## Done on 2026-12-10
- `4e46eac` Single-column CSV files profile as one column on `/profile/csv` (fixes "Unable to detect the CSV delimiter" for `10_single_column.csv` and `completeness_test.csv`).
- `abdff0e` `tools/compare_engines.py`: main app vs browser engine, field by field.
- `89d9f0e` `/profile/csv` profiling runs in a worker thread, so one large profile no longer blocks other requests.
- `b54fd13` The browser engine reads CSV like the main app: a quoted `""` is blank, not NULL; empty lines before the header are skipped.
- `7db68c8` `compare_engines` masks mismatch paths by default.
- **compare_engines:** all equal on the 13 files of the synthetic test pack (both engines refuse `09_inconsistent_rows`), and on the real 6-lakh file: 0 of 10,890 fields differ (600,000 rows x 101 columns; run without values).
- MDM relationships audit (15-lakh doctor master), four commits:
  - `f9d9cd9` Identifier names: joined names ending in `mdmid`, and `eid` as its own word.
  - `7de0f81` Rule coverage (`coverage_percentage`, `low_coverage` below 50%).
  - `4c08d68` Exceptions between two ID columns listed first; up to 20 listed, `exceptions_hidden` counts the rest.
  - `8eae08f` Copy columns (`copies`) listed apart and left out of the rules.
  - **compare_engines** on the 15-lakh file: 0 of 4,515 fields differ (1,500,470 rows x 26 columns; run without values).
- Relationships panel, round 2 (15-lakh file):
  - `a9fadde` One line per exception; examples open on click.
  - `bdfceef` Placeholders and dummy values (`dummy`, `test`, `noemail`, repeated digits) count as missing; rows left out listed per column.
  - `0fb9536` Exceptions grouped in the panel.
  - `96b0820` Tendencies: ID or identity column to geography, in a collapsed section (no thresholds); new first group "Possible duplicates (one identity, several IDs)".
  - **15-lakh panel:** 2 copies, 1 same-information group, 5 rules, 13 exceptions (possible duplicates 3, ID / merge 5, identity 4, geography 1), 6 tendencies (all `-> state`).
  - Fixed-location entities (branch, sol, store...) to geography stay exceptions, not tendencies.
  - **compare_engines** on the 15-lakh file after the location rule: 0 of 4,532 fields differ (run without values); the panel is unchanged. Tests: 725 passed, 20 skipped.

## Done on 2026-12-11: save and compare profiles
Design: `docs/design-compare-profiles.md` (approved with changes). No engine logic changed.
- `eaeedbe` Save profile / Open saved profile: format `openprofile.profile` v1 (v0 upgraded, newer refused). "Include values" or "Counts only", with a personal-data warning; identity and name-like columns never keep values (`values_policy`).
- `21e3510` `profile-compare.js`: the one comparison (Node tests), all thresholds in `COMPARE_THRESHOLDS`.
- `75a3906` Changes since baseline panel, metric deltas, explorer Change chip.
- `a8b7676` Inspector "Since baseline"; fix: "values withheld" only for fields the policy removed.
- `d9c4024` Excel "Changes" sheet.
- Checked on synthetic doctor-master November (2,000 rows) vs December (2,100 rows): 3 significant, 4 notable changes. Not yet tried on two real extracts (needs the paths; names and counts only).

## Done on 2026-12-11: fixes, privacy, sign-in
- **Save and compare fixes:**
  - `ec04bf1` Changes rows aligned, clearer wording, segmented filter.
  - `26a778d`, `c8e522a`, `24851d7` A saved profile without values (relationships without examples, every withheld field) opens, inspects and exports without errors.
  - `3ee382d`, `01f6594` Picking a CSV or Excel file in "Open saved profile" gives a clear message; the `.json` check ignores case.
- **Counts-only policy** (`docs/` states exactly what each mode keeps, `90030e3`):
  - `133c340` No single record value is kept in any column.
  - `d127e42` Registration and licence numbers are withheld.
  - `1753195` Withheld columns keep no placeholder values.
  - `b267980` Aggregates of columns with fewer than 5 values are removed.
  - `bbf5222` ID-number columns withhold examples in rules too.
- **Saved-profile badge:** `86f94fd` The top of the page says when a saved profile is open.
- **Line endings:** `49f0adf` `.gitattributes` normalises text files and keeps binaries as they are.
- **Sign-in redesign** (approved mock-up, 13 states):
  - `fddbe8e` A list of validation errors from the server shows "Enter a full email address, like name@company.com." instead of "[object Object]".
  - `b0935db` New page in `signin.js`: email step, then a 6-digit code step with masked address, resend countdown, pasted codes with spaces or dashes accepted, wrong code selected for retyping, errors under their field. Constants and the "8 hours" text are tested against `auth_service.py`; contrast, focus rings, labels and 360px width tested in light and dark.
- **Login rate-limit fix:** `cbfa8b3` Unapproved emails go through the same cooldown and hourly limits and get the same replies (status codes and messages), so a reply never shows whether an email is approved. No code is made or sent for them; TTL, cooldown and limits unchanged.
- **Known gaps (login):** if Resend is down, approved emails get a 503 while unapproved ones get 200; approved requests take longer because an email is sent.

## Done on 2026-12-11 (CSV in the browser, Excel limits)
- `ea44ebb` Every CSV/TXT is profiled in the browser and never uploaded: warning above 300 MB, blocked above 500 MB, the same next steps on out-of-memory.
- `561ded5` Delimiter choice in the browser path (auto plus the server options); a one-column result explains how to fix it.
- `32604ee` Excel: default limit 5 MB; sheet names read in a worker thread; the workbook is deleted right after profiling (success or error) and the page says another sheet needs a new upload.
- `1295bc9` Wording: sign-in panel, upload hint, results message, too-large workbook message.
- Measurements are in `profiling-engine.md`.
- `fbeb94c` The 300-500 MB "Large file" message uses the amber warning style (contrast tested, light and dark).
- Cleanup: the page's unused server delimiter flow (`detectTextDelimiter`, `profileTextWithDelimiter`, `applyDelimiter`, the "Confirm text delimiter" panel and its CSS) is removed. The backend routes (`/delimiters/*`, `/profile/csv`) stay, with their tests.

## Done on 2026-12-12: possible duplicate records (browser only)
Design: `docs/design-duplicate-candidates.md` (approved with additions); mock-up `docs/mockups/duplicate-candidates.html`. Synthetic test file `tests/fixtures/duplicates_curated.csv`.
- Rules and pipeline (steps 1-7): `bc6c88e`, `9ef8a5f`, `3aaed16`, `99201fa`, `e32665b`, `a676cb5`, `ca30fea`, `04e495a`, `c6d7116`, `ac7a3ca`, `8711f0b`. `duplicate-rules.js` holds every threshold; `browser-duplicates.js` runs the check on a fresh engine.
- `b2cc1fc` Panel (step 8): starts only from "Find duplicates" after a CSV/TXT is profiled in the browser; progress, elapsed time and Cancel; a failure or out-of-memory shows a message and the profile stays as it is. Results: count tiles, groups (strong / possible, filters), over-merges, PAN conflicts, lists of pairs not grouped, what was left out, "How matches are graded". Duplicates workbook download. Excel profiles show the CSV-only message.
- `1b1be56` Saved profiles keep only the counts (step 9): "Profile the file again to see the groups."
- Profile export: one "Duplicates:" line in the summary note (in `b2cc1fc`).
- **Checked:** curated synthetic totals in Node; the panel at 1280 px and 375 px, light and dark, on a preview page with the real scripts and styles (the app page itself needs sign-in, so the live check is on Render). Not yet run on a real file.

## Done on 2026-12-16: large CSV files in the browser (300 MB - 1 GB)
Design and measurements: in the side-session notes (`design-large-csv-browser.md`); summary in `profiling-engine.md`.
- `f49560b` Relationships: a missing value stays NULL as a hash (DuckDB's `hash(NULL)` is a number, which sent columns to text for nothing). Results identical; 300 MB peak 4.9 -> 4.7 GB.
- `2bbe53f` Multi-pass engine (`options.multipass`): only row hashes stay in memory; the file is read again per step. Node tests for the planners; `compare_engines --multipass`.
- `c95300d` Page: files over 300 MB use multi-pass; time range, "Needs about 6 GB of free memory", "Step k of N", Cancel; nothing in browser storage (test).
- `a22d57a` Rows read again kept by a flag, not `IN (SELECT ...)`: 800 MB peak 5.11 -> 3.19 GB (26 columns), 5.54 -> 4.41 GB (100 columns).
- `69a62f6` Limit 1000 MB: 1 GB passed (3.93 / 4.86 GB peak), and so did 1.2 GB.
- **Checked:** `compare_engines` all equal in both modes (curated file, synthetic 20k x 29, edge cases); multi-pass vs one pass on a 300 MB synthetic file: 0 of 3,706 fields differ. Tests: 1376 passed, 24 skipped.
- **Not yet checked:** a real large file in the browser (the user tests it); the office laptop's time per MB.

## Done on 2026-12-17: drill-down, values behind a count
- Design: `docs/design-drilldown.md` (compute on click; decisions at the end).
- `0fee704` Main format (`main_pattern`, 80%) in both engines.
- `2bac522` Python `drilldown_column`; `302cdbe` Excel route `/api/v1/excel/drilldown` (workbook sent again on click, deleted in `finally`).
- `7d385e3` Delimiter detection: quoted line breaks no longer hide the delimiter.
- `7f18ab6` Browser `drillColumn`; `e950fa0` `tools/compare_drilldown.py` (ALL EQUAL, one pass and multi-pass, CRLF/LF).
- `8e148f0` Inspector panel: counts are buttons; progress, Cancel, per-column cache; saved profile counts only; Excel only on an explicit click; nothing in browser storage. `7212107` contrast guard.
- **Measured:** default profiling time and peak unchanged on 300 MB (browser and Python); one drill click 23 s.
- **Checked:** panel in light, dark and 375 px on synthetic data.
- `6ffb5c3` Fix: Python drill-down on a numeric column with no valid number left (failing test first; case added to `compare_drilldown`).
- Show rows: `91647ec` Python `rows_for` and `/api/v1/excel/rows`; `b97f161` browser `showRows`, several items, shared basis rule; `98c2384` panel Rows buttons with progress, Cancel and a way back. No download.
- All values (CSV only): `a647678` browser `openValues` (search, most/fewest, once-only, stored/trimmed, group by another column, pages of 100) with a Polars oracle in `compare_drilldown`; `fd96269` panel from the Distinct count; Excel says "Save the sheet as CSV to see all values".
- **compare_drilldown:** ALL EQUAL on the curated file (97 items, rows for 183 targets, 72 All values queries), `--many`, `--changed`, and `--addresses --multipass` (CRLF and LF).
- **Not yet checked:** live on Render (the user tests it); Show rows and All values on a large real file.

## Done on 2026-12-20: speed and simpler UI
- Design and timings: `docs/design-speed-and-ui.md`, mock-up `docs/mockups/simple-layout.html` (`4b34a99`).
- `1f837c0` Browser profiler skips the placeholder scan when no value is one.
- `4583cc9` Multi-pass start stays at 300 MB: single vs multi-pass 100 MB 87 s vs 111 s, 150 MB 141 s vs 145 s, 300 MB (median of 3) 207 s vs 191 s.
- `8b17f86` Top issues ranked by issue type, then rows affected (`ISSUE_RANKING` in `profile-issues.js`); missing values in free-text columns are a Warning and come last.
- `f3d48d8` Results in tabs: Overview (with Top issues and "How issues are ranked"), Columns, Relationships, Duplicates, Compare (only with a baseline). At 375 px the inspector opens over the list.
- `596b75c` Progressive results: the columns show before the key and relationship checks finish; Save, Compare and Export wait for the final result.
- **compare_engines:** ALL EQUAL on the test pack and a 50 MB synthetic file, single and `--multipass`; the early result equals the final one on every file.
- **Checked:** tabs and the "still checking" state in light, dark and 375 px on synthetic data.
- **Not yet checked:** a real large file with the new layout (the user tests it); live on Render.

## Done on 2026-12-21: Export menu
- `076f9bd` CSV summary (`profile-csv.js`: one row per column, UTF-8 with BOM, RFC 4180, CRLF); formula guard in CSV (`'`) and Excel (`quotePrefix` style); dated file names `<source>_profile_<YYYY-MM-DD>.<ext>`; an opened profile's values choice can only get stricter.
- `8ac1055` One Export menu (Excel, CSV, JSON) replaces Export to Excel and Save profile; same values choice for all three; disabled while checking; saved profiles export all three.
- **Checked:** menu by keyboard, light, dark and 375 px on synthetic data.
- **Not yet checked:** opening the CSV in Excel on the office laptop (the user tests it); live on Render.

## Done on 2026-12-22: engine checks
- `39aca82` The in-browser AI assistant is postponed: too slow on typical laptops. Design and mock-up kept (`docs/design-ai-assistant.md`).
- `c18160b` Column checks: unusual formats, dummy numbers, unexpected negatives. `0235e1f` Row checks: dates in the wrong order, a code with an unusual name. `5af65df` Top issues and drill-down for each. Then a speed-up, and the generator and scorer.
- **Scores** on files the rules were not chosen on: `docs/testing.md`, "Scoring the checks".
- **Time added:** Python 6-9%, browser 1-8% of the default profile (measured inside the run, 100,000-row and small files).
- **compare_engines:** no difference in any new field, single and multi-pass. Two generated files differ in the 16th digit of a mean or standard deviation of 13-digit numbers; the version before this work does too (open item below).
- **Not yet checked:** a real file (the user runs `score_checks.py --count`); the clicks on the live page (tested in Node only).

## Next (suggested order)
0. **Duplicates:** live check on Render; masked validation on real files when named (step 12: counts only, no values).
1. **Compare on two real extracts** (when paths are given; masked, names and counts only).
2. **Excel files above 5 MB in the browser.**
3. **Configurable rules** (allowed code sets, declared lengths, PAN/IFSC/PIN/Aadhaar).
4. **Later:**
   - two-column determinants (A + B -> C);
   - remove repeated exception rules;
   - storage policy for uploads;
   - verify a Resend domain;
   - split `main.py` into routers;
   - the dark-theme "+ New dataset" contrast check;
   - UI cleanup (duplicate navigation).

## Other open items
- **Long numbers:** mean and standard deviation of 13-digit numbers can differ in the 16th digit between the engines.
- **Home laptop:** `git pull`, then `pip install -r requirements.txt`, then run the tests; update its `.env` with the rotated secrets if it's still used.
