"""Nothing in the repo may show how a client's files look: no column names of a real export, no
file name of a real extract, and no description of what real data holds or how large it is.

The words are put together here, so that this file does not hold them either."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FOLDERS = [ROOT / name for name in ("backend", "docs", "frontend", "tests", "tools", ".claude/skills")]
SKIP = {"__pycache__", "node_modules", ".pytest_cache"}


def files():
    found = [p for p in ROOT.iterdir() if p.is_file() and p.suffix == ".md"]
    for folder in FOLDERS:
        found += [p for p in folder.rglob("*") if p.is_file() and not SKIP & set(p.parts)]
    return found


def where(pattern, paths, flags=0):
    """The files with a match, never the text that matched."""
    search = re.compile(pattern.encode(), flags)
    return sorted(p.relative_to(ROOT).as_posix() for p in paths if search.search(p.read_bytes()))


REAL_COLUMNS = {
    "name, address, phone, email and KYC groups": "PER" + "(NAME|ADDRESS|PHONE|EMAIL|KYC)",
    "name parts": "onm" + "(First|Middle|Last)",
    "numbers and values": r"\b(id" + "(Number|Issuer|Type)|date" + "Val|attr" + "Val|ph" + "Number|email" + r"Addr)\b",
    "places and relatives": "CITY" + r"DATA|\bbirth" + r"Dt\b",
    "names in the profiler tests": "Vacci" + "_|curent" + "rec|vc" + "(mob|email)|Bpm" + "flag|medical" + "Reg|MDMRUN"
                                   + "DATE|Econ" + "sent|hcp" + r"id\b|Validated-" + "HCP|SRI" + "999|Affiliation" + "Code",
}


@pytest.mark.parametrize("group", REAL_COLUMNS)
def test_no_file_holds_a_real_looking_column_name(group):
    """The workbooks count too: their header row is stored as plain text."""
    assert where(REAL_COLUMNS[group], files()) == []


def test_no_file_names_a_real_extract():
    assert where("MDM_" + "STG|FULL" + r"EXTRACT", files()) == []


def test_the_docs_do_not_describe_real_data():
    docs = [ROOT / "CLAUDE.md", ROOT / "README.md", *(ROOT / "docs").glob("*.md")]
    size = r"\breal\s+(\d[\d,.]*[- ]?(lakh|MB|GB|rows)|MDM\s+extract)"
    kind = r"profiling\s+workbook|bank\s+workbook|the\s+MDM\s+extract|doctors'\s+names|lakh\s+(doctor\s+master|file\b)|lakh\s+panel"
    assert where(f"{size}|{kind}", docs, re.I) == []


def test_a_different_employee_number_is_in_no_rule():
    """The same number is a matching identifier; a different one is ignored."""
    text = (ROOT / "docs/pair-review-rules.md").read_text(encoding="utf-8")
    rows = [line for line in text.splitlines() if re.match(r"\| E\d+ \|", line)]
    assert len(rows) >= 6 and not [row for row in rows if re.search("different employee|Open:", row, re.I)]
    assert "a different employee number is ignored" in text.lower()
