"""POST /api/v1/excel/drilldown: one column's drill-down from a re-sent workbook.

The page sends the workbook again on an explicit click, with the sheet and
column. The server profiles that column, drills it, and deletes the workbook
whether it succeeded or not. Synthetic data only (the curated drill-down file).
"""
from __future__ import annotations

import io
from datetime import date
from pathlib import Path

import openpyxl
import polars as pl
import pytest
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.core.drilldown import drilldown_column
from backend.app.core.profiler import profile_dataframe

main.app.dependency_overrides[main.get_authenticated_email] = lambda: "testuser@example.com"
client = TestClient(main.app)

CURATED = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "drilldown_curated.csv"
URL = "/api/v1/excel/drilldown"


def curated_workbook() -> bytes:
    """The curated file as an .xlsx: a cover sheet, then every value as text."""
    df = pl.read_csv(CURATED, infer_schema=False)
    workbook = openpyxl.Workbook()
    workbook.active.title = "Cover"
    workbook.active.append(["synthetic"])
    sheet = workbook.create_sheet("Data")
    sheet.append(df.columns)
    for row in df.iter_rows():
        sheet.append(list(row))
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@pytest.fixture(scope="module")
def workbook():
    return curated_workbook()


@pytest.fixture
def storage(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())
    return tmp_path


def send(workbook_bytes, sheet="Data", column="pin_code", name="book.xlsx"):
    return client.post(
        URL,
        files={"file": (name, workbook_bytes, "application/octet-stream")},
        data={"sheet_name": sheet, "column": column},
    )


@pytest.mark.parametrize("column", ["pin_code", "email", "amount", "kyc_flag", "full_name"])
def test_same_items_as_the_csv_and_the_workbook_is_deleted(storage, workbook, column):
    response = send(workbook, column=column)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["filename"], body["sheet_name"], body["column"]) == ("book.xlsx", "Data", column)
    drill = body["drilldown"]
    assert drill["rows"] == 240 and drill["seconds"] >= 0

    df = pl.read_csv(CURATED, infer_schema=False)
    profile = profile_dataframe(df)["columns"][df.columns.index(column)]
    expected = drilldown_column(df[column], profile, today=date.today())
    assert drill["items"] == expected["items"]
    assert list(storage.iterdir()) == []


def test_date_column_matches_the_csv(storage, workbook):
    # openpyxl writes the text as text; the dates stay as written.
    response = send(workbook, column="dob")
    assert response.status_code == 200, response.text
    items = response.json()["drilldown"]["items"]
    assert items["dummy_date"]["count"] == 12
    assert items["year:1985"]["values"] == [{"value": "1985-03-12", "count": 100}]
    assert list(storage.iterdir()) == []


def test_unknown_column_is_refused_and_the_workbook_is_deleted(storage, workbook):
    response = send(workbook, column="no_such_column")
    assert response.status_code == 400
    assert "column" in response.json()["detail"].lower()
    assert list(storage.iterdir()) == []


def test_unknown_sheet_is_refused_and_the_workbook_is_deleted(storage, workbook):
    response = send(workbook, sheet="Nope")
    assert response.status_code == 400
    assert list(storage.iterdir()) == []


def test_failure_deletes_the_workbook(storage, workbook, monkeypatch):
    def broken(*args, **kwargs):
        raise ValueError("synthetic failure")

    monkeypatch.setattr(main, "drilldown_excel", broken)
    response = send(workbook)
    assert response.status_code == 400
    assert "synthetic failure" in response.json()["detail"]
    assert list(storage.iterdir()) == []


def test_not_a_workbook_is_refused(storage):
    response = send(b"a,b\n1,2\n", name="data.csv")
    assert response.status_code == 400
    assert list(storage.iterdir()) == []


def test_over_the_excel_limit_is_refused_and_removed(storage, monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 10_000)
    monkeypatch.setattr(main, "MAX_EXCEL_UPLOAD_BYTES", 1024)
    response = send(b"x" * 2048)
    assert response.status_code == 413
    assert "CSV" in response.json()["detail"]
    assert list(storage.iterdir()) == []


def test_sign_in_is_required(storage, workbook, monkeypatch):
    monkeypatch.delitem(main.app.dependency_overrides, main.get_authenticated_email)
    response = send(workbook)
    assert response.status_code == 401
    assert list(storage.iterdir()) == []
