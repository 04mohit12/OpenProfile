"""Compare the browser drill-down with the Python one, item by item.

For each CSV: the browser profiles the file (frontend/static/browser-profiler.js,
optionally multi-pass) and drills into every column from its own column
profile (browser-drilldown.js), as the page does. Python profiles the same file
(profile_csv) and runs backend/app/core/drilldown.py on every column. Both use
the same fixed "today", so future dates agree. Timings ("seconds") are not
compared.

Show rows is compared too: for every item, null and blank, both engines list
the rows (browser showRows, Python rows_for); for the first two listed values
of each item, with a limit of 3 rows, so "more" and the first rows in file
order are checked; for two items together (a combined count); and for the
checks on two columns (row_checks: before:<column>, odd_for:<column>).
--pairs checks only those last ones, which is quick; a file without such a
finding is then a failure, not a pass. tests/fixtures/pairs_curated.csv has one
of each. Each Show rows reads the file again with a fresh engine,
so the curated file takes about 7 minutes (hence --timeout 1200).

All values is compared with a Polars oracle written here (Excel has no All
values, so the app has no Python version): for every column, pages as stored
and trimmed, searched, fewest first, only values seen once and the second
page, and the first values grouped by another column. On a changed file the
browser must refuse All values.

Mismatches are reported by column, item kind and field only. --show-values
prints the item ids and values too: synthetic files only, never real data.

Usage (from the repo root, venv active):
    python tools/compare_drilldown.py tests\\fixtures\\drilldown_curated.csv
    python tools/compare_drilldown.py --addresses
    python tools/compare_drilldown.py FILE.csv --multipass
    python tools/compare_drilldown.py --changed
    python tools/compare_drilldown.py --many
    python tools/compare_drilldown.py tests\\fixtures\\pairs_curated.csv --pairs

--addresses also checks a generated file with line breaks inside quoted
addresses (tools/make_drilldown_fixture.py), with CRLF and with LF line
endings; it is written to a temporary folder and deleted afterwards.
--changed profiles a small generated file and drills a changed copy of it
with the old profile (as after an Excel re-upload or an edited CSV),
including a numeric column with no valid numbers left; there the browser
must refuse Show rows ("The file has changed...").
--many checks a generated file with more matching rows than the row limit.
Exit code: 0 all equal, 1 mismatches or nothing to check, 2 a run failed. Needs Chrome or Edge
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
const pairsOnly = __PAIRS_ONLY__;
const R = window.OpenProfileRules;
function rowTargets(drilled) {
  const targets = [{ item: "null" }, { item: "blank" }];
  const ids = Object.keys(drilled.items).sort();
  if (ids.length > 1) targets.push({ items: ids.slice(0, 2) });
  for (const [id, entry] of Object.entries(drilled.items)) {
    targets.push({ item: id });
    const basis = R.drillValueBasis(id);
    entry.values.filter((v) => !v.truncated).slice(0, 2)
      .forEach((v) => targets.push({ value: v.value, basis, limit: 3 }));
  }
  return targets;
}
function pairTargets(profile, name) {
  const { date_order: dates, one_value_per: names } = profile.row_checks;
  return [...dates.filter((d) => d.later === name).map((d) => ({ item: R.BEFORE + d.earlier })),
    ...names.filter((d) => d.name === name).map((d) => ({ item: R.ODD_FOR + d.code }))];
}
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
  for (const column of pairsOnly ? [] : profile.columns) {
    drills[column.name] = await drill.drillColumn(target, "auto", column, () => {}, { today: "__TODAY__" });
  }
  // Show rows for every item, null and blank, and a few values (see rowTargets in Python).
  const rows = [];
  for (const column of profile.columns) {
    const targets = changedText === null
      ? [...(pairsOnly ? [] : rowTargets(drills[column.name])), ...pairTargets(profile, column.name)]
      : [{ item: "null" }, { value: "Pune", basis: "trimmed" }];
    for (const t of targets) {
      const options = { totalRows: profile.total_rows, today: "__TODAY__" };
      if (t.limit) options.limit = t.limit;
      const other = R.partnerColumn(t.item);
      if (other !== null) options.partner = profile.columns.find((c) => c.name === other);
      try {
        const got = await drill.showRows(target, "auto", column, t, () => {}, options);
        delete got.seconds;
        rows.push([column.name, t, got]);
      } catch (error) {
        rows.push([column.name, t, { error: String(error.message || error) }]);
      }
    }
  }
  // All values: one session per column, closed after (see VALUE_QUERIES).
  const values = [];
  for (const column of pairsOnly ? [] : profile.columns) {
    let handle;
    try {
      handle = await drill.openValues(target, "auto", column, () => {}, { totalRows: profile.total_rows });
    } catch (error) {
      values.push([column.name, { open: true }, { error: String(error.message || error) }]);
      continue;
    }
    try {
      for (const q of __QUERIES__) values.push([column.name, q, await handle.page(q)]);
      const other = (profile.columns.find((c) => c.name !== column.name) || column).name;
      for (const basis of ["stored", "trimmed"]) {
        const keys = (await handle.page({ basis })).values.slice(0, 3).map((v) => v.key);
        values.push([column.name, { groups: basis, other, keys }, await handle.groups(keys, basis, other)]);
      }
      values.push([column.name, { alive: true }, handle.alive()]);
    } finally {
      await handle.close();
    }
    values.push([column.name, { closed: true }, handle.alive()]);
  }
  await post({ ok: true, result: { profile, drills, rows, values } });
} catch (error) {
  await post({ ok: false, error: String((error && error.stack) || error) });
}
</script></body></html>
""".replace("__TODAY__", TODAY)

VALUE_LIMIT = 3
FILE_CHANGED = "The file has changed since it was profiled. Profile it again to see rows."
VALUES_CHANGED = "The file has changed since it was profiled. Profile it again to see values."
VALUE_QUERIES = [
    {},
    {"basis": "trimmed"},
    {"sort": "fewest"},
    {"once": True},
    {"basis": "trimmed", "search": "A"},
    {"basis": "stored", "search": "e", "sort": "fewest"},
    {"search": "no such value here"},
    {"offset": 100},
]
DRILL_PAGE = DRILL_PAGE.replace("__QUERIES__", json.dumps(VALUE_QUERIES))


def drill_page(changed_text: str | None = None, pairs_only: bool = False) -> str:
    """The harness page; changed_text, if given, is the file drilled after
    profiling csv_path (embedded in the page, so the server is unchanged)."""
    literal = "null" if changed_text is None else json.dumps(changed_text).replace("</", "<\\/")
    return DRILL_PAGE.replace("__PAIRS_ONLY__", json.dumps(pairs_only)).replace("__CHANGED__", literal)


def row_targets(drilled: dict) -> list[dict]:
    """As rowTargets in the page."""
    from backend.app.core.drilldown import value_basis

    targets: list[dict] = [{"item": "null"}, {"item": "blank"}]
    ids = sorted(drilled["items"])
    if len(ids) > 1:
        targets.append({"items": ids[:2]})
    for item, entry in drilled["items"].items():
        targets.append({"item": item})
        basis = value_basis(item)
        listed = [v for v in entry["values"] if not v.get("truncated")][:2]
        targets += [{"value": v["value"], "basis": basis, "limit": VALUE_LIMIT} for v in listed]
    return targets


def pair_targets(profile: dict, name: str) -> list[dict]:
    """As pairTargets in the page."""
    checks = profile["row_checks"]
    return ([{"item": "before:" + d["earlier"]} for d in checks["date_order"] if d["later"] == name]
            + [{"item": "odd_for:" + d["code"]} for d in checks["one_value_per"] if d["name"] == name])


def pair_count(rows: dict) -> str:
    """The checks on two columns among the targets, such as "1 before, 1 odd_for"."""
    kinds = [kind(json.loads(key)[1].get("item", "value:")) for key in rows]
    return ", ".join(f"{kinds.count(k)} {k}" for k in ("before", "odd_for") if k in kinds) or "none"


def target_key(column: str, target: dict) -> str:
    return json.dumps([column, target], sort_keys=True)


def python_rows(csv_path: Path, drills: dict, pairs_only: bool = False) -> dict:
    import polars as pl

    from backend.app.core.drilldown import ROWS_LIMIT, rows_for
    from backend.app.core.row_checks import partner_column
    from backend.app.services.file_profiler import profile_csv

    profile = profile_csv(str(csv_path))
    df = pl.read_csv(csv_path, separator=profile["delimiter_character"], infer_schema=False,
                     try_parse_dates=False)
    today = date.fromisoformat(TODAY)
    columns = {c["name"]: c for c in profile["columns"]}
    result = {}
    for name in df.columns:
        for target in ([] if pairs_only else row_targets(drills[name])) + pair_targets(profile, name):
            got = rows_for(df, columns[name], target, today=today, limit=target.get("limit", ROWS_LIMIT),
                           partner=columns.get(partner_column(target.get("item"))))
            result[target_key(name, target)] = json.loads(json.dumps(got))
    return result


def _cut(text: str) -> dict:
    from backend.app.core.drilldown import DRILL_VALUE_MAX_CHARS

    if len(text) > DRILL_VALUE_MAX_CHARS:
        return {"value": text[:DRILL_VALUE_MAX_CHARS], "truncated": True}
    return {"value": text}


def _ascii_lower(text: str) -> str:
    return "".join(ch.lower() if "A" <= ch <= "Z" else ch for ch in text)


def _keyed(series, basis: str) -> list:
    """The column's values, each None or its key as stored or trimmed."""
    keys = series.str.strip_chars() if basis == "trimmed" else series
    return keys.to_list()


def oracle_page(series, query: dict) -> dict:
    """All values, one page: what openValues(...).page(query) must return."""
    from collections import Counter

    rules = {"page": 100, "max": 2_000_000}
    basis = query.get("basis") or "stored"
    counts = Counter(k for k in _keyed(series, basis) if k is not None)
    search = str(query.get("search") or "")
    fewest = query.get("sort") == "fewest"
    offset = max(0, int(query.get("offset") or 0))
    found = [(v, n) for v, n in counts.items()
             if (not search or _ascii_lower(search) in _ascii_lower(v)) and (not query.get("once") or n == 1)]
    found.sort(key=lambda vn: (vn[1] if fewest else -vn[1], vn[0]))
    result = {
        "column": series.name, "basis": basis, "search": search, "sort": "fewest" if fewest else "most",
        "once": bool(query.get("once")), "offset": offset, "pageSize": rules["page"], "matching": len(found),
        "distinct": len(counts), "onceCount": sum(1 for n in counts.values() if n == 1),
        "nulls": series.null_count(), "tooMany": len(found) > rules["max"], "values": [],
    }
    if not result["tooMany"]:
        result["values"] = [{**_cut(v), "count": n, "key": v} for v, n in found[offset:offset + rules["page"]]]
    return result


def oracle_groups(series, other, keys: list, basis: str) -> list:
    """All values grouped by another column: openValues(...).groups(keys, basis, other)."""
    from collections import Counter

    per = {k: Counter() for k in keys}
    for k, o in zip(_keyed(series, basis), other.to_list()):
        if k is not None and k in per:
            per[k][o] += 1
    out = []
    for k in keys:
        ranked = sorted(per[k].items(), key=lambda on: (-on[1], on[0] is None, on[0] or ""))
        top = [{**({"value": None} if o is None else _cut(o)), "count": n} for o, n in ranked[:5]]
        out.append({"key": k, "top": top, "more": len(ranked) - len(top)})
    return out


def compare_values(csv_path: Path, br_list: list, show_values: bool, pairs_only: bool = False) -> tuple[list[str], int]:
    import polars as pl

    from backend.app.services.file_profiler import profile_csv

    profile = profile_csv(str(csv_path))
    df = pl.read_csv(csv_path, separator=profile["delimiter_character"], infer_schema=False,
                     try_parse_dates=False)
    problems: list[str] = []
    for name, query, got in br_list:
        label = f"{name}.values[{json.dumps(query) if show_values else ','.join(sorted(query))}]"
        if isinstance(got, dict) and "error" in got:
            problems.append(f"{label}: browser failed" + (f": {got['error']}" if show_values else ""))
            continue
        if "alive" in query or "closed" in query:
            if got is not ("alive" in query):
                problems.append(f"{label}: session alive={got}")
            continue
        if "groups" in query:
            want = oracle_groups(df[name], df[query["other"]], query["keys"], query["groups"])
        else:
            want = oracle_page(df[name], query)
        if want != got:
            if isinstance(want, dict):
                fields = [f for f in want if want.get(f) != got.get(f)]
                problems.append(f"{label}: {', '.join(fields)} differ" + (f": {want!r}\n    != {got!r}" if show_values else ""))
            else:
                problems.append(f"{label}: groups differ" + (f": {want!r}\n    != {got!r}" if show_values else ""))
    expected = 0 if pairs_only else len(df.columns) * (len(VALUE_QUERIES) + 4)
    if len(br_list) != expected:
        problems.append(f"values: {len(br_list)} results, expected {expected}")
    return problems, len(br_list)


def compare_rows(py: dict, br_list: list, show_values: bool) -> list[str]:
    problems: list[str] = []
    br = {target_key(name, target): got for name, target, got in br_list}
    for key in sorted(set(py) | set(br)):
        name, target = json.loads(key)
        what = target.get("item") if show_values else kind(target.get("item", "value:"))
        label = f"{name}.rows[{what}]"
        a, b = py.get(key), br.get(key)
        if a is None or b is None:
            problems.append(f"{label}: only in {'Python' if b is None else 'browser'}")
        elif "error" in b:
            problems.append(f"{label}: browser failed" + (f": {b['error']}" if show_values else ""))
        elif a != b:
            fields = [f for f in ("column", "columns", "limit", "more", "rows") if a.get(f) != b.get(f)]
            detail = f": {a!r}\n    != {b!r}" if show_values else ""
            problems.append(f"{label}: {', '.join(fields)} differ{detail}")
    return problems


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
        py = {} if args.pairs else python_drills(csv_path, drill_path)
        browser = CE.find_browser(args.browser)
        page = drill_page(drill_path.read_bytes().decode("utf-8") if drill_path else None, args.pairs)
        result = CE.browser_profile(csv_path, browser, args.engine, args.timeout, args.multipass, page=page)
    except Exception as error:  # noqa: BLE001 - reported, exit code 2
        print(f"{label}: FAILED - {error}")
        return 2
    br = result["drills"]
    for drill in br.values():
        drill.pop("seconds", None)
    problems = compare(py, br, args.show_values)
    if drill_path is None:
        py_rows = python_rows(csv_path, py, args.pairs)
        problems += compare_rows(py_rows, result["rows"], args.show_values)
        value_problems, value_checks = compare_values(csv_path, result["values"], args.show_values, args.pairs)
        problems += value_problems
        if args.pairs and not py_rows:
            print(f"{label}: NOTHING CHECKED - no finding on two columns in this file")
            return 1
        checked = f", rows for {len(py_rows)} targets (on two columns: {pair_count(py_rows)}), all values for {value_checks} queries"
    else:
        # The file changed: the browser refuses Show rows.
        refused = [got for _, _, got in result["rows"] if got.get("error") == FILE_CHANGED]
        if len(refused) != len(result["rows"]):
            problems.append(f"rows: {len(result['rows']) - len(refused)} target(s) not refused as a changed file")
        opened = [got for _, q, got in result["values"] if q.get("open")]
        if len(opened) != len(py) or any(got.get("error") != VALUES_CHANGED for got in opened):
            problems.append("values: All values not refused as a changed file")
        checked = f", Show rows refused for {len(refused)} targets, All values for {len(opened)} columns"
    items = sum(len(d["items"]) for d in py.values())
    if problems:
        print(f"{label}: {len(problems)} mismatch(es) over {len(py)} columns, {items} items{checked}")
        for line in problems[: args.limit]:
            print("  " + line)
        return 1
    print(f"{label}: ALL EQUAL ({len(py)} columns, {items} items{checked})")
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


def many_file(folder: Path) -> Path:
    """More matching rows than the row limit: code "x" on 1,250 of 3,000 rows,
    spread through the file, with a blank and a padded form among them."""
    lines = ["n,code,note"]
    for i in range(3000):
        code = "x" if i % 12 < 5 else f"c{i % 7}"
        if i == 2:
            code = " x"
        if i == 5:
            code = "  "
        lines.append(f"{i},{code},row {i}")
    path = folder / "many.csv"
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--addresses", action="store_true", help="also check the generated address files")
    parser.add_argument("--changed", action="store_true", help="also drill a changed copy with the old profile")
    parser.add_argument("--many", action="store_true", help="also check more matching rows than the row limit")
    parser.add_argument("--pairs", action="store_true", help="only Show rows of the checks on two columns")
    parser.add_argument("--multipass", nargs="?", const=CE.SMALL_MULTIPASS_BUDGET, default=None)
    parser.add_argument("--show-values", action="store_true", help="synthetic files only")
    parser.add_argument("--browser")
    parser.add_argument("--engine")
    parser.add_argument("--timeout", type=float, default=1200)
    parser.add_argument("--limit", type=int, default=40)
    args = parser.parse_args()
    if not args.files and not args.addresses and not args.changed and not args.many:
        parser.error("give CSV files, --addresses, --changed or --many")
    if args.pairs and args.changed:
        parser.error("--pairs does not go with --changed")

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
    if args.many:
        with tempfile.TemporaryDirectory(prefix="openprofile-drill-") as folder:
            worst = max(worst, run(many_file(Path(folder)), args, "many (over the row limit)"))
    return worst


if __name__ == "__main__":
    sys.exit(main())
