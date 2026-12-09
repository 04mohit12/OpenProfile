# Status

**As of 2026-12-09.**

## Latest
- **Latest commit:** `a9577c8` "Add CLAUDE.md, project docs, and release skill for Claude Code" (2026-12-09), not yet pushed. Previous commit `818a2ad` is on origin.
- **Row key:** checked on the live site with the 6-lakh file ("Key: id (also unique: memrecno, Vacci_Opti_id, memidnum)").
- **Column relationships:** pushed but **not yet checked on the live site**.
- **Tests:** 573 passed, 20 skipped.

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

## Next (suggested order)
1. **Live check of `818a2ad`.** The 6-lakh file should show "5 groups of columns with the same information, 6 rules". Then check a column's relationship lines in the inspector.
2. **Compare two profiles:** drift between extracts.
3. **Excel files above 10 MB in the browser.**
4. **Later:**
   - two-column determinants (A + B → C);
   - configurable rules (allowed code sets, declared lengths, PAN/IFSC/PIN/Aadhaar);
   - storage policy for uploads;
   - verify a Resend domain;
   - split `main.py` into routers;
   - the dark-theme "+ New dataset" contrast check;
   - UI cleanup (single-step delimiter flow, duplicate navigation).

## Other open items
- **Home laptop:** `git pull`, then `pip install -r requirements.txt`, then run the tests; update its `.env` with the rotated secrets if it's still used.
- **Pre-existing bug:** `10_single_column.csv` and `completeness_test.csv` (from the test pack) fail on the direct `/profile/csv` route with "Unable to detect the CSV delimiter".
