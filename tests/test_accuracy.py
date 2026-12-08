"""Accuracy tests: OpenProfile results must match exact answers.

Exact answers are calculated independently with Python's csv module, row by
row, and compared with what the app returns through its real upload path
(upload -> delimiter detection -> confirm -> profile). Any future profiling
engine must pass these tests before it is used.
"""

import collections
import csv
import io

import pytest
from fastapi.testclient import TestClient

from backend.app import main


main.app.dependency_overrides[main.get_authenticated_email] = (
    lambda: "testuser@example.com"
)
client = TestClient(main.app)


# Synthetic rows covering the cases real extracts contain.
EDGE_ROWS = [
    ["cust_id", "name", "city", "amount", "join_date", "note", "pincode"],
    ["00123", "ARUN KUMAR", "Chennai", "120.50", "01/02/2020", "plain", "600001"],
    ["00124", "  devi  priya", "chennai", "-5.00", "25/12/2021", "has, comma", "600002"],
    ["00125", "Farah  Khan", " Chennai", "N/A", "2020-13-45", "line1\nline2", "060003"],
    ["00126", "", "DELHI", "", "", "", ""],
    ["00127", "   ", "Delhi", "1,234", "31/12/2999", 'He said "hi"', "110001"],
    ["00128", "चेन्नई", "चेन्नई", "99", "01/01/1900", "हिंदी नोट", "600001"],
    ["00129", "தமிழ்", "Pune", "0", "15/08/2022", "தமிழ் குறிப்பு", "411001"],
    ["00130", "José O'Neil", "Pune", "NULL", "15/08/2022", "  padded  ", "411001"],
    ["00130", "José O'Neil", "Pune", "NULL", "15/08/2022", "  padded  ", "411001"],
    ["", "N/A", "-", "inf", "", "\t", "XXXX"],
]

SIMPLE_ROWS = [
    ["id", "name", "city"],
    ["1", "Ada", "Chennai"],
    ["2", "", "Pune"],
    ["3", "Grace", "Pune"],
]


def to_csv_bytes(rows, delimiter=",", bom=True, line_end="\r\n"):
    buffer = io.StringIO()
    csv.writer(buffer, delimiter=delimiter, lineterminator=line_end).writerows(rows)
    data = buffer.getvalue().encode("utf-8")
    return (b"\xef\xbb\xbf" + data) if bom else data


def exact_answers(content: bytes, delimiter: str):
    """Per-column truth from the csv module. Empty field = null."""
    text = content.decode("utf-8-sig")
    rows = [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter) if r]
    header, data = rows[0], rows[1:]
    columns = {}

    for index, name in enumerate(header):
        values = [row[index] if index < len(row) else "" for row in data]
        filled = [v for v in values if v != ""]
        usable = [v for v in filled if v.strip() != ""]
        counts = collections.Counter(filled)

        columns[name] = {
            "null_count": len(values) - len(filled),
            "blank_count": len(filled) - len(usable),
            "distinct_count": len(counts),
            "min_length": min(map(len, filled), default=None),
            "max_length": max(map(len, filled), default=None),
            "leading_trailing_space_count": sum(v != v.strip() for v in usable),
            "top_count": max(counts.values(), default=0),
        }

    return len(data), columns


def exact_duplicate_rows(content: bytes, delimiter: str) -> int:
    """Rows that repeat an earlier row exactly (every field, as stored)."""
    text = content.decode("utf-8-sig")
    rows = [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter) if r]
    width = len(rows[0])
    data = [tuple(row + [""] * (width - len(row))) for row in rows[1:]]
    return len(data) - len(set(data))


def profile_through_app(monkeypatch, tmp_path, filename, content, delimiter):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())

    detected = client.post(
        "/api/v1/delimiters/detect",
        files={"file": (filename, content, "text/csv")},
    )
    assert detected.status_code == 200, detected.text

    profiled = client.post(
        "/api/v1/delimiters/confirm-and-profile",
        json={
            "source_id": detected.json()["source_id"],
            "delimiter": delimiter,
            "confirm_mismatch": True,
        },
    )
    assert profiled.status_code == 200, profiled.text
    return profiled.json()["profiling"]


def assert_matches_exact_answers(profile, content, delimiter):
    expected_rows, expected_columns = exact_answers(content, delimiter)

    assert profile["total_rows"] == expected_rows
    assert [c["name"] for c in profile["columns"]] == list(expected_columns)

    duplicates = exact_duplicate_rows(content, delimiter)
    assert profile["duplicate_row_count"] == duplicates
    assert profile["distinct_row_count"] == expected_rows - duplicates

    for column in profile["columns"]:
        truth = expected_columns[column["name"]]
        actual = {
            "null_count": column["null_count"],
            "blank_count": column["blank_count"],
            "distinct_count": column["distinct_count"],
            "min_length": column["min_length"],
            "max_length": column["max_length"],
            "leading_trailing_space_count": column["leading_trailing_space_count"],
            "top_count": column["top_values"][0]["count"] if column["top_values"] else 0,
        }
        assert actual == truth, f"column {column['name']!r}"


@pytest.mark.parametrize(
    "delimiter, bom, line_end",
    [
        (",", True, "\r\n"),    # BOM + Windows line endings
        (",", False, "\n"),     # no BOM + Unix line endings
        (";", False, "\n"),
        ("|", True, "\r\n"),
        ("\t", False, "\n"),
    ],
)
def test_edge_case_file_matches_exact_answers(monkeypatch, tmp_path, delimiter, bom, line_end):
    content = to_csv_bytes(EDGE_ROWS, delimiter, bom, line_end)
    profile = profile_through_app(monkeypatch, tmp_path, "edge.csv", content, delimiter)

    assert_matches_exact_answers(profile, content, delimiter)


def test_mixed_line_endings_match_exact_answers(monkeypatch, tmp_path):
    lines = to_csv_bytes(SIMPLE_ROWS, ",", bom=False, line_end="\n").split(b"\n")
    content = b"\n".join(lines[:-2]) + b"\r\n" + lines[-2] + b"\n"
    profile = profile_through_app(monkeypatch, tmp_path, "mixed.csv", content, ",")

    assert_matches_exact_answers(profile, content, ",")


def test_malformed_rows_are_refused_not_misread(monkeypatch, tmp_path):
    content = b"id,name,email\n1,Ada,ada@example.com\n2,Grace\n3,Kat,kat@example.com,EXTRA\n"
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())

    detected = client.post(
        "/api/v1/delimiters/detect",
        files={"file": ("bad.csv", content, "text/csv")},
    )
    profiled = client.post(
        "/api/v1/delimiters/confirm-and-profile",
        json={"source_id": detected.json()["source_id"], "delimiter": ","},
    )

    assert profiled.status_code == 400
    assert "inconsistent" in profiled.json()["detail"]


# ------------------------------------------------------------
# Excel: same meaning of null and blank as CSV
# ------------------------------------------------------------

def profile_excel_through_app(monkeypatch, tmp_path, workbook):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())
    buffer = io.BytesIO()
    workbook.save(buffer)

    uploaded = client.post(
        "/api/v1/excel/upload",
        files={"file": ("data.xlsx", buffer.getvalue(), "application/octet-stream")},
    )
    assert uploaded.status_code == 200, uploaded.text

    profiled = client.post(
        "/api/v1/excel/profile",
        json={"source_id": uploaded.json()["source_id"]},
    )
    assert profiled.status_code == 200, profiled.text
    return {c["name"]: c for c in profiled.json()["profiling"]["columns"]}, profiled.json()["profiling"]


def test_excel_empty_cells_are_nulls_like_csv(monkeypatch, tmp_path):
    import openpyxl

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["code", "name", "qty"])
    sheet.append(["00123", "Ada", 1])
    sheet.append([None, "   ", None])       # empty cells and a spaces-only cell
    sheet.append(["NULL", "N/A", 3])        # placeholder text is text, not a null
    sheet.append(["00126", None, 4])

    columns, profile = profile_excel_through_app(monkeypatch, tmp_path, workbook)

    assert profile["total_rows"] == 4
    assert (columns["code"]["null_count"], columns["code"]["blank_count"]) == (1, 0)
    assert (columns["name"]["null_count"], columns["name"]["blank_count"]) == (1, 1)
    assert (columns["qty"]["null_count"], columns["qty"]["blank_count"]) == (1, 0)
    assert columns["code"]["placeholder_count"] == 1
    assert columns["name"]["placeholder_count"] == 1


# ------------------------------------------------------------
# Excel: dates and numbers appear as Excel shows them
# ------------------------------------------------------------

def test_excel_date_cells_are_dates_without_time(monkeypatch, tmp_path):
    import datetime
    import openpyxl

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["joined", "logged_at", "mixed"])
    sheet.append([datetime.date(2020, 2, 1), datetime.datetime(2022, 8, 15, 10, 30), datetime.date(2021, 1, 1)])
    sheet.append([datetime.date(2021, 12, 25), datetime.datetime(2022, 8, 16, 9, 5, 7), datetime.datetime(2021, 1, 2, 18, 0)])
    # An empty date cell in a row that has other values. (A fully empty last
    # row is not stored in an .xlsx file at all, so it cannot be a null.)
    sheet.append([None, datetime.datetime(2022, 8, 17, 23, 59, 59), datetime.date(2021, 1, 3)])

    columns, _ = profile_excel_through_app(monkeypatch, tmp_path, workbook)

    joined = columns["joined"]
    assert {t["value"] for t in joined["top_values"]} == {"2020-02-01", "2021-12-25"}
    assert joined["inferred_type"] == "Date"
    assert (joined["date_min"], joined["date_max"]) == ("2020-02-01", "2021-12-25")
    assert joined["null_count"] == 1

    logged = columns["logged_at"]
    assert {t["value"] for t in logged["top_values"]} == {
        "2022-08-15 10:30:00", "2022-08-16 09:05:07", "2022-08-17 23:59:59",
    }
    assert logged["inferred_type"] == "Datetime"

    # One value has a time, so every value keeps one: a consistent format.
    mixed = columns["mixed"]
    assert {t["value"] for t in mixed["top_values"]} == {
        "2021-01-01 00:00:00", "2021-01-02 18:00:00", "2021-01-03 00:00:00",
    }


def test_excel_value_text_matches_what_excel_shows():
    import datetime
    from backend.app.services.file_profiler import excel_column_to_text

    assert excel_column_to_text([2.0, 1.5, 10, None, float("nan"), "  text ", True]) == [
        "2", "1.5", "10", None, None, "  text ", "True",
    ]
    assert excel_column_to_text([datetime.datetime(2020, 1, 5), datetime.date(2020, 1, 6)]) == [
        "2020-01-05", "2020-01-06",
    ]
