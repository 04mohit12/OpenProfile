"""Score the column and row checks on files whose planted errors are known.

    python tools/make_check_data.py --out DIR --seed 1
    python tools/score_checks.py DIR [DIR ...]
    python tools/score_checks.py --count FILE.csv

For each check: planted errors found and missed, and columns (or pairs of
columns) flagged where nothing was planted. The domains in BLIND are never
used to choose a rule: only their totals are printed, unless --all-names.

--count is for a real file: it lists what the checks flag as column names and
row counts. No value, example or format of the file is printed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.core.profiler import profile_dataframe  # noqa: E402
from backend.app.services.file_profiler import profile_csv  # noqa: E402

CHECKS = ("negative", "shape", "date_order", "code_name", "dummy_number")
BLIND = ("garage", "rentals", "bank", "stock", "telecom")


def flagged(profile: dict) -> dict[tuple, int]:
    """(check, column, other column or None) -> rows, as Top issues shows them."""
    found: dict[tuple, int] = {}
    for column in profile["columns"]:
        name = column["name"]
        if column["negative_unusual"]:
            found["negative", name, None] = column["negative_count"]
        if column["unusual_format_count"]:
            found["shape", name, None] = column["unusual_format_count"]
        if column["repeated_digit_count"]:
            found["dummy_number", name, None] = column["repeated_digit_count"]
    for pair in profile["row_checks"]["date_order"]:
        found["date_order", pair["later"], pair["earlier"]] = pair["rows"]
    for pair in profile["row_checks"]["one_value_per"]:
        found["code_name", pair["name"], pair["code"]] = pair["rows"]
    return found


def score(path: Path, truth: dict) -> list[tuple]:
    """(check, result, column, other, rows flagged, rows planted or why clean)."""
    found = flagged(profile_dataframe(pl.read_csv(path, infer_schema=False)))
    key = lambda e: (e["check"], e["column"], e.get("other") or None)  # noqa: E731
    planted: dict[tuple, int] = {}
    for entry in truth["planted"]:
        planted[key(entry)] = planted.get(key(entry), 0) + entry["rows"]
    fair = {key(entry) for entry in truth.get("also_fair", [])}
    clean = {key(entry): entry.get("why", "") for entry in truth["clean"]}
    out = [(k[0], "found" if k in found else "missed", k[1], k[2], found.get(k), rows) for k, rows in planted.items()]
    out += [(k[0], "also fair" if k in fair else "false alarm", k[1], k[2], rows, clean.get(k, "not declared"))
            for k, rows in found.items() if k not in planted]
    return out


def count(path: Path) -> int:
    """Print what is flagged in one file: check, column names, rows. No values."""
    try:
        profile = profile_csv(path)
    except Exception as error:  # its text could hold a value of the file
        print(f"The file could not be profiled ({type(error).__name__}).")
        return 1
    found = sorted(flagged(profile).items(), key=lambda item: (CHECKS.index(item[0][0]), -item[1]))
    print(f"{profile['total_rows']} rows, {len(profile['columns'])} columns, {len(found)} findings")
    for (check, column, other), rows in found:
        print(f"{check:13} {rows:>9}  {column}{' | ' + other if other else ''}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("folders", nargs="*", type=Path)
    parser.add_argument("--all-names", action="store_true", help="also name the results of the blind domains")
    parser.add_argument("--count", type=Path, metavar="FILE", help="one CSV file: column names and row counts only")
    args = parser.parse_args(argv)
    if args.count:
        return count(args.count)
    if not args.folders:
        parser.error("give a folder, or --count FILE")
    totals: dict[tuple, int] = {}
    for folder in args.folders:
        files = json.loads((folder / "truth.json").read_text(encoding="utf-8"))["files"]
        for filename, truth in files.items():
            blind = Path(filename).stem in BLIND
            for check, result, column, other, rows, note in score(folder / filename, truth):
                group = "blind" if blind else "other"
                totals[group, check, result] = totals.get((group, check, result), 0) + 1
                if result == "found" and rows != note:
                    totals[group, check, "other row count"] = totals.get((group, check, "other row count"), 0) + 1
                if (not blind or args.all_names) and (result in ("missed", "false alarm") or rows != note and result == "found"):
                    print(f"{result:12} {check:13} {folder.name}/{filename}: {column}"
                          f"{' | ' + other if other else ''}  rows {rows}  ({note})")
    heads = ("found", "missed", "false alarm", "also fair", "other row count")
    for group in ("other", "blind"):
        print(f"\n{'Blind domains' if group == 'blind' else 'Other domains':14}" + "".join(f"{h:>17}" for h in heads))
        for check in CHECKS:
            print(f"{check:14}" + "".join(f"{totals.get((group, check, h), 0):17}" for h in heads))
    return 0


if __name__ == "__main__":
    sys.exit(main())
