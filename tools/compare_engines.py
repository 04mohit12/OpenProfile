"""Compare the main app's profile with the browser engine's, field by field.

Runs profile_csv() (backend) and the real frontend/static/browser-profiler.js
(DuckDB-WASM) in headless Chrome or Edge on the same CSV, then compares every
field of both results.

Mismatches are reported by path only, and paths are masked: they show only
field names the profiler writes and the file's own column names, anything
else becomes ***. --show-values prints full paths and values; it is for
synthetic files only: never use it on real data.

Usage (from the repo root, venv active):
    python tools/compare_engines.py path\\to\\file.csv [more.csv ...]
    python tools/compare_engines.py --show-values tests_data\\synthetic.csv

Needs Chrome or Edge installed and, by default, network access to the
DuckDB-WASM CDN. --engine /static/some/path serves the engine from this site
instead (see browser-profiler.js). --multipass profiles in the browser the
way large files are (several passes over the file), with budgets small enough
that every column is a pass and distinct counts are split; --multipass '{}'
uses the real budgets. Exit code: 0 all equal, 1 mismatches, 2 a run failed.

Not part of the test suite: it needs a browser and takes seconds per file.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlparse

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "frontend" / "static"

sys.path.insert(0, str(REPO))

# Fields only one engine reports: timings and the browser's parser notes.
# "delimiter" is display text that each side words differently (the page
# relabels the browser's from delimiter_character, which is compared).
BROWSER_ONLY = {
    "delimiter",
    "engine",
    "seconds_read",
    "seconds_stats",
    "seconds_top",
    "seconds_types",
    "seconds_total",
    "seconds_keys",
    "seconds_relationships",
    "rejected_rows",
    "extra_field_rows",
    "relaxed_parsing",
    "rejected_examples",
}

BROWSER_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

# Budgets (bytes) small enough that each column is its own pass and distinct
# counts on a few thousand rows are split by hash, so every multi-pass branch runs.
SMALL_MULTIPASS_BUDGET = '{"groupBytes": 1, "aggBytes": 250000}'

HARNESS_PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>OpenProfile engine harness</title>
<script src="/static/lab/profile-rules.js"></script></head>
<body><script type="module">
const post = (body) => fetch("/result", { method: "POST", body: JSON.stringify(body) });
try {
  const params = new URLSearchParams(location.search);
  const name = params.get("name");
  const blob = await (await fetch("/data")).blob();
  const file = new File([blob], name);
  const engine = await import("/static/browser-profiler.js");
  await engine.startEngine();
  const multipass = params.get("multipass");
  const options = multipass ? { multipass: JSON.parse(multipass) } : {};
  let partial = null;
  let partials = 0;
  options.onPartial = (early) => { partial = early; partials += 1; };
  const result = await engine.profileFile(file, "auto", () => {}, options);
  await post({ ok: true, result, partial, partials });
} catch (error) {
  await post({ ok: false, error: String((error && error.stack) || error) });
}
</script></body></html>
"""


# ------------------------------------------------------------------
# Main app
# ------------------------------------------------------------------

def main_app_profile(csv_path: Path) -> dict:
    from fastapi.encoders import jsonable_encoder

    from backend.app.services.file_profiler import profile_csv

    # The same JSON the /profile/csv route sends.
    return json.loads(json.dumps(jsonable_encoder(profile_csv(str(csv_path)))))


# ------------------------------------------------------------------
# Browser engine
# ------------------------------------------------------------------

def find_browser(explicit: str | None) -> str:
    if explicit:
        return explicit

    for candidate in BROWSER_CANDIDATES:
        if Path(candidate).exists():
            return candidate

    for name in ("chrome", "google-chrome", "chromium", "msedge"):
        found = shutil.which(name)
        if found:
            return found

    raise SystemExit("Chrome or Edge not found. Pass --browser PATH.")


def make_handler(csv_path: Path, outcome: dict, done: threading.Event, page: str = HARNESS_PAGE):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_body(self, body: bytes, content_type: str):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path

            if path == "/harness.html":
                self.send_body(page.encode("utf-8"), "text/html; charset=utf-8")
                return

            if path == "/data":
                self.send_body(csv_path.read_bytes(), "application/octet-stream")
                return

            if path.startswith("/static/"):
                target = (STATIC / path[len("/static/"):]).resolve()

                if target.is_file() and STATIC.resolve() in target.parents:
                    content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                    if target.suffix in {".js", ".mjs"}:
                        content_type = "text/javascript; charset=utf-8"
                    self.send_body(target.read_bytes(), content_type)
                    return

            self.send_error(404)

        def do_POST(self):
            if urlparse(self.path).path != "/result":
                self.send_error(404)
                return

            length = int(self.headers.get("Content-Length") or 0)
            outcome.update(json.loads(self.rfile.read(length).decode("utf-8")))
            self.send_body(b"ok", "text/plain")
            done.set()

    return Handler


def browser_profile(csv_path: Path, browser: str, engine: str | None, timeout: float,
                    multipass: str | None = None, page: str = HARNESS_PAGE) -> dict:
    outcome: dict = {}
    done = threading.Event()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(csv_path, outcome, done, page))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    url = f"http://127.0.0.1:{server.server_address[1]}/harness.html?name={quote(csv_path.name)}"
    if engine:
        url += f"&engine={quote(engine)}"
    if multipass:
        url += f"&multipass={quote(json.dumps(json.loads(multipass)))}"

    profile_dir = tempfile.mkdtemp(prefix="openprofile-harness-")
    process = subprocess.Popen(
        [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            f"--user-data-dir={profile_dir}",
            url,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        if not done.wait(timeout):
            raise RuntimeError(f"browser engine gave no result within {timeout:.0f} s")
    finally:
        process.kill()
        process.wait()
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile_dir, ignore_errors=True)

    if not outcome.get("ok"):
        raise RuntimeError(f"browser engine failed: {outcome.get('error')}")

    result = outcome["result"]

    # The early result the page shows first must equal the final one.
    problems = partial_problems(outcome, result)
    if problems:
        raise RuntimeError("browser engine early result differs: " + "; ".join(problems))

    # The page refuses a result with rows of the wrong width (app.js), as
    # the main app refuses the file.
    if result.get("rejected_rows"):
        raise RuntimeError(f"browser engine refused: {result['rejected_rows']} row(s) with the wrong number of fields")

    return result


def partial_problems(outcome: dict, result: dict) -> list[str]:
    """What is wrong with the early result (options.onPartial), if anything.

    It must come once, be marked partial, have no keys or relationships yet,
    and every other field must equal the final result. Pages that do not
    collect it (no "partials" key) are not checked.
    """

    if "partials" not in outcome:
        return []
    if outcome["partials"] != 1:
        return [f"onPartial called {outcome['partials']} times, not once"]
    partial = outcome.get("partial") or {}
    problems = []
    if partial.get("partial") is not True:
        problems.append("not marked partial")
    if any(partial.get(key) is not None for key in ("key_analysis", "relationships", "row_checks")):
        problems.append("has keys or relationships")
    for key, value in partial.items():
        if key in ("partial", "key_analysis", "relationships", "row_checks"):
            continue
        if key not in result:
            problems.append(f"{key} is not in the final result")
        elif value != result[key]:
            problems.append(f"{key} differs from the final result")
    return problems


# ------------------------------------------------------------------
# Comparison
# ------------------------------------------------------------------

def same_scalar(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    return a == b


def compare(main, browser, path: tuple, out: list, counter: list) -> None:
    """Append (path, main value, browser value) for every difference.

    A path is a tuple of parts: ("key", name), ("index", i), ("column", name)
    or ("note", text), so it can be shown masked (see format_path).
    """

    if isinstance(main, dict) and isinstance(browser, dict):
        for key in sorted(set(main) | set(browser), key=str):
            if not path and key in BROWSER_ONLY:
                continue
            child = path + (("key", key),)
            if key not in main:
                out.append((child, "<missing>", "<present>"))
            elif key not in browser:
                out.append((child, "<present>", "<missing>"))
            else:
                compare(main[key], browser[key], child, out, counter)
        return

    if isinstance(main, list) and isinstance(browser, list):
        # Column lists: match by column name, so one shift is one mismatch.
        if path == (("key", "columns"),):
            main_by = {c.get("name"): c for c in main}
            browser_by = {c.get("name"): c for c in browser}
            if [c.get("name") for c in main] != [c.get("name") for c in browser]:
                out.append(((("note", "columns (names or order)"),), "<main order>", "<browser order>"))
            for name in [n for n in main_by if n in browser_by]:
                compare(main_by[name], browser_by[name], (("column", name),), out, counter)
            return

        if len(main) != len(browser):
            out.append((path + (("note", " (length)"),), len(main), len(browser)))
        for i, (a, b) in enumerate(zip(main, browser)):
            compare(a, b, path + (("index", i),), out, counter)
        return

    counter[0] += 1
    if not same_scalar(main, browser):
        out.append((path, main, browser))


# ------------------------------------------------------------------
# Masking: the tool is run on real data, so by default a path shows only
# field names the profiler writes and the file's own column names.
# ------------------------------------------------------------------

MASK = "***"
PROFILER_SOURCES = [
    REPO / "backend" / "app" / "core" / "profiler.py",
    REPO / "backend" / "app" / "core" / "checks.py",
    REPO / "backend" / "app" / "core" / "row_checks.py",
    REPO / "backend" / "app" / "services" / "file_profiler.py",
]


def known_field_names() -> set:
    """Every name-like string literal in the profiler's source.

    Field names are written as literals ("null_count": ..., result["delimiter"],
    _ranked_counts(..., "length")). A key built from data (a value-keyed field)
    is never a literal, so it is not on this list and is masked.
    """
    names = set()
    for source in PROFILER_SOURCES:
        text = source.read_text(encoding="utf-8-sig")
        names.update(re.findall(r"""["']([A-Za-z_][A-Za-z0-9_]*)["']""", text))
    return names


def format_path(path: tuple, known: set | None, columns: set | None) -> str:
    """The path as text; with known/columns given, anything else is ***."""
    text = ""
    for kind, part in path:
        if kind == "index":
            text += f"[{part}]"
        elif kind == "note":
            text += part
        elif kind == "column":
            shown = part if known is None or part in columns else MASK
            text += f"columns[{shown}]"
        else:
            shown = part if known is None or part in known else MASK
            text += f".{shown}" if text else str(shown)
    return text


def report_lines(main_result: dict, browser_result: dict, show_values: bool, limit: int):
    """Mismatch lines, the number of differences and of fields checked.

    Column names shown are the main app's (read from the file's header), so a
    browser that misreads data as a header cannot put values into paths.
    """
    differences: list = []
    counter = [0]
    compare(main_result, browser_result, (), differences, counter)

    if show_values:
        known = columns = None
    else:
        known = known_field_names()
        columns = {c.get("name") for c in main_result.get("columns") or []}

    lines = []
    for path, a, b in differences[:limit]:
        shown = format_path(path, known, columns)
        lines.append(f"   - {shown}: main={a!r} browser={b!r}" if show_values else f"   - {shown}")
    if len(differences) > limit:
        lines.append(f"   ... and {len(differences) - limit} more")
    return lines, len(differences), counter[0]


def run_file(csv_path: Path, args) -> int:
    print(f"== {csv_path.name}")
    started = time.perf_counter()

    try:
        main_result = main_app_profile(csv_path)
    except Exception as exc:  # noqa: BLE001 - reported, not hidden
        main_result = {"__error__": type(exc).__name__}
        main_error = str(exc) if args.show_values else type(exc).__name__
        print(f"   main app: refused ({main_error})")

    main_seconds = time.perf_counter() - started

    try:
        browser_result = browser_profile(csv_path, args.browser_path, args.engine, args.timeout, args.multipass)
    except Exception as exc:  # noqa: BLE001
        browser_result = {"__error__": "refused"}
        message = str(exc) if args.show_values else str(exc).split(":")[0]
        print(f"   browser: refused or failed ({message})")

    browser_seconds = time.perf_counter() - started - main_seconds

    if "__error__" in main_result or "__error__" in browser_result:
        both_refused = "__error__" in main_result and "__error__" in browser_result
        print("   both engines refused the file" if both_refused else "   MISMATCH: only one engine profiled the file")
        return 0 if both_refused else 1

    lines, differences, checked = report_lines(main_result, browser_result, args.show_values, args.limit)
    print(
        f"   {main_result.get('total_rows')} rows x {main_result.get('total_columns')} columns; "
        f"main {main_seconds:.1f} s, browser {browser_seconds:.1f} s; "
        f"{checked} fields checked, {differences} mismatches"
    )
    for line in lines:
        print(line)
    return 1 if differences else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("files", nargs="+", type=Path, help="CSV files to profile with both engines")
    parser.add_argument("--browser", dest="browser_path", help="path to chrome.exe or msedge.exe")
    parser.add_argument("--engine", help="same-site DuckDB-WASM path instead of the CDN, e.g. /static/duckdb")
    parser.add_argument("--timeout", type=float, default=600, help="seconds to wait per file (default 600)")
    parser.add_argument("--limit", type=int, default=50, help="mismatches to list per file (default 50)")
    parser.add_argument(
        "--multipass",
        nargs="?",
        const=SMALL_MULTIPASS_BUDGET,
        help="profile in the browser in several passes, as large files are; optional JSON budget",
    )
    parser.add_argument(
        "--show-values",
        action="store_true",
        help="print values next to mismatches (synthetic files only, never real data)",
    )
    args = parser.parse_args()
    args.browser_path = find_browser(args.browser_path)

    worst = 0
    for csv_path in args.files:
        if not csv_path.is_file():
            print(f"== {csv_path}: not found")
            worst = 2
            continue
        worst = max(worst, run_file(csv_path.resolve(), args))

    print("ALL EQUAL" if worst == 0 else "DIFFERENCES FOUND" if worst == 1 else "SOME RUNS FAILED")
    return worst


if __name__ == "__main__":
    sys.exit(main())
