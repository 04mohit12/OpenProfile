# OpenProfile

Open-source data profiling and data quality web app: FastAPI + Polars/Pandas backend, plain HTML/CSS/JS frontend, DuckDB-WASM browser engine for large CSVs. Deployed on Render from branch `feature/advanced-profiling`.

Read only the doc you need:

| Task | Read |
|---|---|
| What the app does, stack, repo layout | `docs/project-overview.md` |
| Changing profiling logic (types, keys, relationships, browser engine, export) | `docs/profiling-engine.md` |
| Running or writing tests, cross-checks | `docs/testing.md` |
| Laptops, venv, `.env`, office network limits, Render | `docs/environment.md` |
| Login, sessions, Neon, Resend | `docs/login.md` |
| How changes are made, packaged and verified | `docs/workflow.md` |
| Latest commit, what's done, what's next | `docs/status.md` |
| Applying a step package and committing it | skill `openprofile-release` |

## Always-on rules

**Secrets and data**
- Never ask for, print or repeat secrets (`.env` values, passwords, API keys, connection strings). Refer to settings by name only.
- Never commit, print values from, or build files from real data: the MDM extract (`MDM_STG_FULLEXTRACT_6L_test.csv`, personal data) and the bank profiling workbook. They are for verification only, and column names may be inspected. Use synthetic test files.
- On Render, never reveal environment variable values.

**Changes**
- Small, separate commits, each with tests.
- Bugs: write a failing test first, show that it fails, then fix.
- For every change, say which files change, why, how to test, and the expected result.
- With every change, list each test (name or input, and the expected result) plus any other verification run.
- Stage files explicitly. Never `git add .` or `git add -A` in the user's repo.
- Don't commit or push unless asked.

**Engines must agree**
- The main app (`backend/app/core/profiler.py`) and the browser (`frontend/static/browser-profiler.js` + `lab/profile-rules.js`) must give identical results on every field. A rule change goes into both, with a Node cross-check test.
- Try every new analysis on a realistic file before shipping (column names and counts only for real data). Tests alone missed noise in the first relationships version.

**Dependencies and safety**
- Don't upgrade dependencies without a compatibility check. Every requirement stays pinned with `==`.
- psycopg stays at 3.3.9: the office laptop blocks the 3.3.10 DLL.
- No local login bypasses, not even behind a flag.

**Files**
- Repo files are CRLF on Windows; never leave a lone CR (git then treats the file as binary).
- JS files stay ASCII-only: write a hyphen `-`, not a dash `–`. A test enforces this for `browser-profiler.js`.

**User setup**
- The user works in Windows PowerShell. Give PowerShell commands.
- Keep answers concise and practical.
- Update `docs/status.md` (and the relevant doc) at milestones only.
