"""Write the curated synthetic drill-down files in tests/fixtures.

drilldown_curated.csv: each column is built to exercise drill-down items with
counts that are easy to check by hand; rows are shuffled with a fixed seed.
pairs_curated.csv: findings on two columns (a date before the one it follows,
a code with an unusual name) in known rows, and columns with placeholders.
Every value is made up, and the files are the same on every run.

    python tools/make_drilldown_fixture.py
    python tools/make_drilldown_fixture.py --addresses PATH   (quoted line breaks)
"""
from __future__ import annotations

import csv
import io
import random
import sys
from datetime import date, timedelta
from pathlib import Path

ROWS = 240
SEED = 20261216
FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
OUT = FIXTURES / "drilldown_curated.csv"
PAIRS_OUT = FIXTURES / "pairs_curated.csv"

# Rows of pairs_curated.csv (1 = first row after the header) with a finding.
EARLY_DELIVERIES = (21, 61, 151)
ODD_BRANCHES = {8: "Pune West", 101: "Agra", 216: "Pune West", 217: "Mysuru"}
BRANCHES = ("Chennai", "Pune", "Delhi", "Kochi", "Jaipur", "Surat")


def repeat(*pairs: tuple[str | None, int]) -> list[str | None]:
    values: list[str | None] = []
    for value, times in pairs:
        values += [value] * times
    return values


def columns() -> dict[str, list[str | None]]:
    """Each column holds exactly ROWS values (None = empty field)."""
    years = [(str(100 + i), 10) for i in range(20)]
    return {
        "pin_code": repeat(
            ("110001", 150), ("560034", 60), (" 400001", 5), ("MMM33444", 6),
            ("N/A", 4), ("11000", 3), ("   ", 6), (None, 6),
        ),
        "email": repeat(
            ("asha@example.com", 100), ("ravi@example.in", 80), ("bad.email", 10),
            ("x@y", 5), ("  kiran@example.com  ", 5), (None, 40),
        ),
        "amount": repeat(
            *years, ("5000", 3), ("-900", 2), ("abc", 4), ("inf", 1), (None, 30),
        ),
        "kyc_flag": repeat(
            ("Y", 120), ("N", 100), ("y", 5), ("Maybe", 6), ("X", 4), (None, 5),
        ),
        "dob": repeat(
            ("1985-03-12", 100), ("1990-07-01", 80), ("1900-01-01", 10),
            ("1850-05-05", 2), ("2099-01-01", 5), (None, 43),
        ),
        "full_name": repeat(
            ("Asha Rao", 50), ("RAVI KUMAR", 40), ("kiran  das", 20),
            ("Zoë Fernandes", 10), ("Meera Iyer", 5), ("Line Break", 3),
            ("Zero​Width", 2), ("O'Brien", 5), ("Agent 007", 5),
            (" Padded ", 5), ("TBD", 5), (None, 90),
        ),
    }


def render() -> str:
    data = columns()
    for name, values in data.items():
        assert len(values) == ROWS, (name, len(values))
    order = list(range(ROWS))
    random.Random(SEED).shuffle(order)
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(list(data))
    for i in order:
        writer.writerow(["" if data[name][i] is None else data[name][i] for name in data])
    return out.getvalue()


def pairs_csv() -> str:
    """Rows in file order, so that the findings are in the rows named above."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(["visit_id", "order_date", "delivery_date", "branch_code", "branch_name", "consult_fee", "seen_on"])
    for row in range(1, ROWS + 1):
        ordered = date(2024, 1, 1) + timedelta(days=row)
        delivered = ordered + timedelta(days=-10 if row in EARLY_DELIVERIES else row % 6)
        branch = row % len(BRANCHES)
        name = ODD_BRANCHES.get(row, BRANCHES[branch])
        if row % 80 == 0:
            name = "NA"                    # a missing name, not another one
        elif row % 50 == 1:
            name = f" {name} "             # the same name with spaces (row 101: the odd one)
        writer.writerow([
            f"V{row:04d}", ordered.isoformat(),
            "" if row % 40 == 0 else delivered.strftime("%d/%m/%Y"),      # another format, and 6 empty
            f"B{branch + 1:02d}", name,
            "NA" if row % 4 == 0 else 200 + row % 50,                     # 60 of 240 are NA
            "0000-00-00" if row % 5 == 0 else "call again" if row in (3, 7) else ordered.isoformat(),
        ])
    return out.getvalue()


# Addresses with line breaks inside quoted values: LF, CRLF and a quote.
# Not stored in the repo (Git would change the line endings inside the
# quotes): tests and tools/compare_drilldown.py write it at run time.
ADDRESS_ROWS = 30
ADDRESSES = [
    "12 Park Street",
    "Flat 4\nRiver View\nMG Road",
    "Door 7\r\nAnna Nagar",
    'Block "C", Sector 5\nNoida',
]


def address_csv(line_ending: str = "\r\n") -> bytes:
    """id, address, city; records end with line_ending. The first 20 lines
    end inside a quoted address."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator=line_ending)
    writer.writerow(["id", "address", "city"])
    for i in range(ADDRESS_ROWS):
        writer.writerow([f"C{i:03d}", ADDRESSES[i % 4], ["Chennai", "Pune", "Delhi"][i % 3]])
    return out.getvalue().encode("utf-8")


def main() -> None:
    # --addresses PATH: write the address file there instead (outside the repo).
    if sys.argv[1:2] == ["--addresses"] and len(sys.argv) == 3:
        Path(sys.argv[2]).write_bytes(address_csv())
        print(f"wrote {sys.argv[2]} ({ADDRESS_ROWS} rows)", file=sys.stderr)
        return
    for path, text in ((OUT, render()), (PAIRS_OUT, pairs_csv())):
        path.write_bytes(text.encode("utf-8"))
        print(f"wrote {path} ({ROWS} rows)", file=sys.stderr)


if __name__ == "__main__":
    main()
