"""Write the curated synthetic drill-down file, tests/fixtures/drilldown_curated.csv.

Every value is made up. Each column is built to exercise drill-down items
with counts that are easy to check by hand; rows are shuffled with a fixed
seed so the file is the same on every run.

    python tools/make_drilldown_fixture.py
    python tools/make_drilldown_fixture.py --addresses PATH   (quoted line breaks)
"""
from __future__ import annotations

import csv
import io
import random
import sys
from pathlib import Path

ROWS = 240
SEED = 20261216
OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "drilldown_curated.csv"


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
    OUT.write_bytes(render().encode("utf-8"))
    print(f"wrote {OUT} ({ROWS} rows)", file=sys.stderr)


if __name__ == "__main__":
    main()
