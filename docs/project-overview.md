# Project overview

## What it is
OpenProfile is an open-source, web-based data profiling and data quality app.
- **Input:** a CSV, TXT, XLSX or XLS file.
- **Output:** structure, per-column statistics, completeness, data types, quality issues, row keys and column relationships, plus an export of the profile (Excel in the user's workbook layout, a CSV summary, or a JSON saved profile).
- **Goal:** the best profiling tool available: accurate first, then professional, attractive and interactive. Built in small, tested steps.

## Where it lives
- **Owner:** Mohit (GitHub `04mohit12`).
- **Repo:** https://github.com/04mohit12/OpenProfile, branch `feature/advanced-profiling`.
- **Live:** https://openprofile.onrender.com (Render free tier, auto-deploys on push).
- **Local:** http://127.0.0.1:8000.

## Tech stack
- **Python** 3.11.9, pinned on Render with `PYTHON_VERSION`; the laptops use 3.11.
- **Backend:** FastAPI, uvicorn, Polars 2.0.0, Pandas 3.0.6, openpyxl, xlrd, psycopg[binary] 3.3.9.
  - Every requirement is pinned with `==`; `tests/test_requirements.py` enforces it.
- **Frontend:** plain HTML, CSS and JS (`index.html`, `app.js`, `styles.css`), plus:
  - `browser-profiler.js`: DuckDB-WASM 1.32.0, loaded from jsdelivr;
  - `lab/profile-rules.js`: rules and search logic shared with Python;
  - `value-display.js`, `xlsx-writer.js`, `profile-export.js`, `profile-csv.js`.
- **Neon PostgreSQL:** login data only (see `login.md`).
- **Resend:** sends the login codes.

## Repository layout (main files)
- `backend/app/main.py`:
  - routes and upload limits;
  - `Cache-Control: no-cache` on the page and `/static`;
  - a clear 503 when the login database can't be reached.
- `backend/app/core/profiler.py`: the profiling engine (Python), including `calculate_key_analysis` and `calculate_relationships`.
- `backend/app/services/`: `file_profiler`, `delimiter_detector`, `auth_service`, `auth_db`.
- `frontend/static/`: `index.html`, `app.js`, `styles.css`, `browser-profiler.js`, `lab/` (`profile-rules.js`, `duckdb.html`), `value-display.js`, `xlsx-writer.js`, `profile-export.js`, `profile-csv.js`.
- `tests/`: see `testing.md`.
- `tools/`: developer scripts, not part of the app or the test suite.
  - `compare_engines.py`: profiles a CSV with the main app and with the browser engine (headless Chrome or Edge) and compares every field. Mismatch paths are masked by default (see `testing.md`).

## Related docs
- `profiling-engine.md`: what a profile contains and how the two engines work.
- `status.md`: the latest commit and what's next.
