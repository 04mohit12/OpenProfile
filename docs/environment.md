# Environment

## Laptops
| | Path |
|---|---|
| Home | `D:\Profiling_Tool\OpenProfile` |
| Office | `C:\Users\Mohit\OpenProfile` |

- **Shell:** Windows PowerShell 5.1.
- **Activate the venv first:** `.\.venv\Scripts\Activate.ps1`.
- **After pulling a change to `requirements.txt`:** `python -m pip install -r requirements.txt`.
- **Run locally:** `python -m uvicorn backend.app.main:app --reload`, then open http://127.0.0.1:8000.

## `.env`
- Each laptop has its own `.env`. It is gitignored and **read only at startup**: restart uvicorn after editing it.
- **Settings**, documented in `.env.example`: `DATABASE_URL`, `SESSION_SECRET`, `ALLOWED_EMAILS`, `RESEND_API_KEY`, `COOKIE_SECURE`, `STORAGE_PATH`, `MAX_UPLOAD_MB`, `MAX_EXCEL_UPLOAD_MB`, `UPLOAD_RETENTION_MINUTES`.
- **Never** paste secret values into chat, screenshots or files.

## Office laptop limits
- **Port 5432 is blocked,** so local login fails at the office; the app says so clearly. Use the live site there.
- **The security policy (Windows Application Control) blocks unsigned DLLs,** e.g. psycopg-binary 3.3.10. Before pinning a new binary package, check that it imports there, e.g.:
  `python -c "import psycopg; print(psycopg.__version__, psycopg.pq.__impl__)"` must print `<version> binary`.
- **Git:** `credential.username=04mohit12` is set locally, because a second GitHub login on the machine has no push access.

## Render (hosting)
- **Service:** "OpenProfile", free plan. It auto-deploys on push to `feature/advanced-profiling`, and sleeps when idle (the first request can take about 50 s).
- **Python:** pinned to 3.11.9 with the `PYTHON_VERSION` environment variable.
- **Build and start commands** (from the infrastructure notes):
  - build: `pip install -r requirements.txt`;
  - start: `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`.
- **Disk:** temporary. Uploads can vanish on redeploy, restart or sleep.
- **Environment variables:** set in Render's Environment page. Never reveal their values.

## Home laptop
- Pending: `git pull`, then `python -m pip install -r requirements.txt`, then run the tests.
- Update its `.env` with the rotated secrets if it is still used.
