# Status

**As of 2026-12-11.**

## Latest
- **Save and compare profiles: built, not yet pushed:** `eaeedbe`, `21e3510`, `75a3906`, `a8b7676`, `d9c4024` and the docs commit for this update. Tests: 940 passed, 20 skipped.
- **Pushed:** `4e46eac`, `abdff0e`, `89d9f0e`, `b54fd13`.
- **Not yet pushed:** `7db68c8` (compare_engines masking) and the docs commit for this update.
- **Row key:** checked on the live site with the 6-lakh file ("Key: id (also unique: memrecno, memidnum, Vacci_Opti_id)").
- **Column relationships:** checked on the live site with the 6-lakh file: "5 groups of columns with the same information, 6 rules".
- **Tests:** 640 passed, 20 skipped.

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
- MDM relationships audit (15-lakh doctor master), four commits, not yet pushed:
  - `f9d9cd9` Identifier names: joined names ending in `mdmid`, and `eid` as its own word.
  - `7de0f81` Rule coverage (`coverage_percentage`, `low_coverage` below 50%).
  - `4c08d68` Exceptions between two ID columns listed first; up to 20 listed, `exceptions_hidden` counts the rest.
  - `8eae08f` Copy columns (`copies`) listed apart and left out of the rules.
  - **compare_engines** on the 15-lakh file: 0 of 4,515 fields differ (1,500,470 rows x 26 columns; run without values).
- Relationships panel, round 2 (15-lakh file), not yet pushed:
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

## Next (suggested order)
1. **Compare on two real extracts** (when paths are given; masked, names and counts only).
2. **Excel files above 10 MB in the browser.**
3. **Configurable rules** (allowed code sets, declared lengths, PAN/IFSC/PIN/Aadhaar).
4. **Later:**
   - two-column determinants (A + B -> C);
   - remove repeated exception rules;
   - storage policy for uploads;
   - verify a Resend domain;
   - split `main.py` into routers;
   - the dark-theme "+ New dataset" contrast check;
   - UI cleanup (single-step delimiter flow, duplicate navigation);
   - CSV/JSON export.

## Other open items
- **Excel upload can block the server:** the Excel upload route still opens the workbook (`pd.ExcelFile`) on the main event-loop thread, so a large workbook blocks other requests. Same fix as `89d9f0e` (`run_in_threadpool`), with a test.
- **Home laptop:** `git pull`, then `pip install -r requirements.txt`, then run the tests; update its `.env` with the rotated secrets if it's still used.
