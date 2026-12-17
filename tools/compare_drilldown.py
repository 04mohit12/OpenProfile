"""Compare the browser drill-down with the Python one, item by item.

For each CSV: the browser profiles the file (frontend/static/browser-profiler.js,
optionally multi-pass) and drills into every column from its own column
profile (browser-drilldown.js), as the page does. Python profiles the same file
(profile_csv) and runs backend/app/core/drilldown.py on every column. Both use
the same fixed "today", so future dates agree. Timings ("seconds") are not
compared.

Mismatches are reported by column, item kind and field only. --show-values
prints the item ids and values too: synthetic files only, never real data.

Usage (from the repo root, venv active):
    python tools/compare_drilldown.py tests\\fixtures\\drilldown_curated.csv
    python tools/compare_drilldown.py --addresses
    python tools/compare_drilldown.py FILE.csv --multipass
    python tools/compare_drilldown.py --changed

--addresses also checks a generated file with line breaks inside quoted
addresses (tools/make_drilldown_fixture.py), with CRLF and with LF line
endings; it is written to a temporary folder and deleted afterwards.
--changed profiles a small generated file and drills a changed copy of it
with the old profile (as after an Excel re-upload or an edited CSV),
including a numeric column with no valid numbers left.
Exit code: 0 all equal, 1 mismatches, 2 a run failed. Needs Chrome or Edge
and the same network access as tools/compare_engines.py.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tools"))

import compare_engines as CE  # noqa: E402

TODAY = "2026-12-16"

DRILL_PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>OpenProfile drill-down harness</title>
<script src="/static/lab/profile-rules.js"></script></head>
<body><script type="module">
const changedText = __CHANGED__;
const post = (body) => fetch("/result", { method: "POST", body: JSON.stringify(body) });
try {
  const params = new URLSearchParams(location.search);
  const blob = await (await fetch("/data")).blob();
  const file = new File([blob], params.get("name"));
  const engine = await import("/static/browser-profiler.js");
  const drill = await import("/static/browser-drilldown.js");
  await engine.startEngine();
  const multipass = params.get("multipass");
  const options = multipass ? { multipass: JSON.parse(multipass) } : {};
  const profile = await engine.profileFile(file, "auto", () => {}, options);
  const target = changedText === null ? file : new File([changedText], params.get("name"));
  const drills = {};
  for (const column of profile.columns) {
    drills[column.name] = await drill.drillColumn(target, "auto", column, () => {}, { today: "__TODAY__" });
  }
  await post({ ok: true, result: { profile, drills } });
} catch (error) {
  await post({ ok: false, error: String((error && error.stack) || error) });
}
</script></body></html>
""".replace("__TODAY__", TODAY)


def drill_page(changed_text: str | None = None) -> str:
    """The harness page; changed_text, if given, is the file drilled after
    profiling csv_path (embedded in the page, so the server is unchanged)."""
    literal = "null" if changed_text is None else json.dumps(changed_text).replace("</", "<\\/")
    return DRILL_PAGE.replace("__CHANGED__", literal)


def python_drills(csv_path: Path, drill_path: Path | None = None) -> dict:
    import polars as pl

    from backend.app.core.drilldown import drilldown_column
    from backend.app.services.file_profiler import profile_csv

    profile = profile_csv(str(csv_path))
    df = pl.read_csv(drill_path or csv_path, separator=profile["delimiter_character"], infer_schema=False,
                     try_parse_dates=False)
    today = date.fromisoformat(TODAY)
    columns = {c["name"]: c for c in profile["columns"]}
    result = {name: drilldown_column(df[name], columns[name], today=today) for name in df.columns}
    return json.loads(json.dumps(result))


def kind(item_id: str) -> str:
    """The item id without its data part (pattern:Aa9 -> pattern)."""
    return item_id.split(":", 1)[0]


def compare(py: dict, br: dict, show_values: bool) -> list[str]:
    problems: list[str] = []
    for name in sorted(set(py) | set(br)):
        a, b = py.get(name), br.get(name)
        if a is None or b is None:
            problems.append(f"{name}: only in {'Python' if b is None else 'browser'}")
            continue
        for field in ("column", "rows", "limit"):
            if a[field] != b[field]:
                problems.append(f"{name}.{field}" + (f": {a[field]!r} != {b[field]!r}" if show_values else ""))
        for item in sorted(set(a["items"]) | set(b["items"])):
            label = f"{name}.{item if show_values else kind(item)}"
            x, y = a["items"].get(item), b["items"].get(item)
            if x is None or y is None:
                problems.append(f"{label}: only in {'Python' if y is None else 'browser'}")
                continue
            for field in ("count", "distinct"):
                if x[field] != y[field]:
                    problems.append(f"{label}.{field}: {x[field]} != {y[field]}")
            if x["values"] != y["values"]:
                detail = f": {x['values']!r}\n    != {y['values']!r}" if show_values else ""
                problems.append(f"{label}.values{detail}")
    return problems


def run(csv_path: Path, args, label: str, drill_path: Path | None = None) -> int:
    try:
        py = python_drills(csv_path, drill_path)
        browser = CE.find_browser(args.browser)
        page = drill_page(drill_path.read_bytes().decode("utf-8") if drill_path else None)
        result = CE.browser_profile(csv_path, browser, args.engine, args.timeout, args.multipass, page=page)
    except Exception as error:  # noqa: BLE001 - reported, exit code 2
        print(f"{label}: FAILED - {error}")
        return 2
    br = result["drills"]
    for drill in br.values():
        drill.pop("seconds", None)
    problems = compare(py, br, args.show_values)
    items = sum(len(d["items"]) for d in py.values())
    if problems:
        print(f"{label}: {len(problems)} mismatch(es) over {len(py)} columns, {items} items")
        for line in problems[: args.limit]:
            print("  " + line)
        return 1
    print(f"{label}: ALL EQUAL ({len(py)} columns, {items} items)")
    return 0


def address_files(folder: Path) -> list[Path]:
    spec = importlib.util.spec_from_file_location("make_fixture", REPO / "tools" / "make_drilldown_fixture.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    paths = []
    for name, ending in (("addresses_crlf.csv", "\r\n"), ("addresses_lf.csv", "\n")):
        path = folder / name
        path.write_bytes(module.address_csv(ending))
        paths.append(path)
    return paths


CHANGED_BEFORE = (
    "id,amount,city\r\n"
    + "".join(f"{i},{a},{c}\r\n" for i, (a, c) in enumerate(
        [("10", "Pune"), ("12", "Chennai"), ("15", "Pune"), ("1000", "Delhi"), ("11", "Chennai"),
         ("13", "Pune"), ("14", "Mumbai"), ("-500", "Delhi"), ("12", "Pune"), ("16", "Chennai")], 1))
)
CHANGED_AFTER = (
    "id,amount,city\r\n"
    + "".join(f"{i},{a},{c}\r\n" for i, (a, c) in enumerate(
        [("n/a", "Pune"), ("inf", " Chennai"), ("n/a", "PUNE"), ("", "Delhi"), ("abc", "Kolkata"),
         ("-inf", "Pune"), ("NaN", "Mumbai")], 1))
)


def changed_files(folder: Path) -> tuple[Path, Path]:
    before, after = folder / "changed.csv", folder / "changed_after.csv"
    before.write_bytes(CHANGED_BEFORE.encode("utf-8"))
    after.write_bytes(CHANGED_AFTER.encode("utf-8"))
    return before, after


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--addresses", action="store_true", help="also check the generated address files")
    parser.add_argument("--changed", action="store_true", help="also drill a changed copy with the old profile")
    parser.add_argument("--multipass", nargs="?", const=CE.SMALL_MULTIPASS_BUDGET, default=None)
    parser.add_argument("--show-values", action="store_true", help="synthetic files only")
    parser.add_argument("--browser")
    parser.add_argument("--engine")
    parser.add_argument("--timeout", type=float, default=180)
    parser.add_argument("--limit", type=int, default=40)
    args = parser.parse_args()
    if not args.files and not args.addresses and not args.changed:
        parser.error("give CSV files, --addresses or --changed")

    worst = 0
    for path in args.files:
        worst = max(worst, run(path, args, path.name))
    if args.addresses:
        with tempfile.TemporaryDirectory(prefix="openprofile-drill-") as folder:
            for path in address_files(Path(folder)):
                worst = max(worst, run(path, args, path.name))
    if args.changed:
        with tempfile.TemporaryDirectory(prefix="openprofile-drill-") as folder:
            before, after = changed_files(Path(folder))
            worst = max(worst, run(before, args, "changed (no number left)", drill_path=after))
    return worst


if __name__ == "__main__":
    sys.exit(main())
