"""POST /api/v1/excel/rows: Show rows for an Excel profile.

The page sends the workbook again only on an explicit click ("Send and show
rows"), with the sheet, column and item or value. The server lists at most
1,000 rows and deletes the workbook whether it succeeded or not. Synthetic
data only (the curated drill-down file).
"""
from __future__ import annotations

import io
from datetime import date

import polars as pl
import pytest
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.core.drilldown import rows_for
from backend.app.core.profiler import profile_dataframe
from tests.test_excel_drilldown import CURATED, curated_workbook

main.app.dependency_overrides[main.get_authenticated_email] = lambda: "testuser@example.com"
client = TestClient(main.app)
URL = "/api/v1/excel/rows"


@pytest.fixture(scope="module")
def workbook():
    return curated_workbook()


@pytest.fixture
def storage(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())
    return tmp_path


def send(workbook_bytes, name="book.xlsx", **fields):
    data = {"sheet_name": "Data", "column": "pin_code", **fields}
    return client.post(URL, files={"file": (name, workbook_bytes, "application/octet-stream")}, data=data)


def expected(column, target):
    df = pl.read_csv(CURATED, infer_schema=False)
    profile = profile_dataframe(df)["columns"][df.columns.index(column)]
    return rows_for(df, profile, target, today=date.today())


@pytest.mark.parametrize("column,item", [
    ("pin_code", "not_main_pattern"), ("email", "invalid"), ("amount", "outlier_high"),
    ("kyc_flag", "flag_other"), ("full_name", "null"), ("full_name", "case:upper"),
])
def test_item_rows_equal_the_csv_and_the_workbook_is_deleted(storage, workbook, column, item):
    response = send(workbook, column=column, item=item)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["filename"], body["sheet_name"], body["column"]) == ("book.xlsx", "Data", column)
    rows = body["rows"]
    assert rows["seconds"] >= 0
    rows.pop("seconds")
    assert rows == expected(column, {"item": item})
    assert rows["rows"], "the synthetic file has rows for every item tested"
    assert list(storage.iterdir()) == []


PAIRED = pl.DataFrame({
    "start_date": [f"2024-01-{d:02d}" for d in range(1, 29)] * 2,
    "end_date": [f"2024-02-{d:02d}" for d in range(1, 29)] + ["2023-12-31"] + [f"2024-02-{d:02d}" for d in range(2, 29)],
    "city_code": ["C1", "C2", "C3", "C4"] * 14,
    "city": ["Pune", "Delhi", "Mumbai", "Agra"] * 13 + ["Pune", "Delhi", "Mumbai", "Pune"],
})


@pytest.mark.parametrize("column,item,row,shown", [
    ("end_date", "before:start_date", 29, ["2023-12-31", "2024-01-01", "C1", "Pune"]),
    ("city", "odd_for:city_code", 56, ["Pune", "C4", "2024-01-28", "2024-02-28"]),
])
def test_rows_of_a_check_on_two_columns(storage, column, item, row, shown):
    book = io.BytesIO()
    PAIRED.to_pandas().to_excel(book, sheet_name="Data", index=False)
    response = send(book.getvalue(), column=column, item=item)
    assert response.status_code == 200, response.text
    assert response.json()["rows"]["rows"] == [{"row": row, "values": shown}]
    assert send(book.getvalue(), column=column, item="before:no_such_column").status_code == 400


def test_several_items_are_sent_once(storage, workbook):
    response = client.post(URL, files={"file": ("book.xlsx", workbook, "application/octet-stream")},
                           data={"sheet_name": "Data", "column": "amount", "item": ["outlier_low", "outlier_high"]})
    assert response.status_code == 200, response.text
    rows = response.json()["rows"]
    rows.pop("seconds")
    assert rows == expected("amount", {"items": ["outlier_low", "outlier_high"]})
    assert list(storage.iterdir()) == []


def test_value_rows_equal_the_csv(storage, workbook):
    response = send(workbook, column="email", value="asha@example.com", basis="trimmed")
    assert response.status_code == 200, response.text
    rows = response.json()["rows"]
    rows.pop("seconds")
    assert rows == expected("email", {"value": "asha@example.com", "basis": "trimmed"})
    assert rows["columns"][0] == "email" and len(rows["rows"]) > 1


def test_no_item_and_no_value_is_refused(storage, workbook):
    response = send(workbook)
    assert response.status_code == 400
    assert list(storage.iterdir()) == []


def test_unknown_column_is_refused_and_the_workbook_is_deleted(storage, workbook):
    response = send(workbook, column="no_such_column", item="null")
    assert response.status_code == 400
    assert list(storage.iterdir()) == []


def test_failure_deletes_the_workbook(storage, workbook, monkeypatch):
    def broken(*args, **kwargs):
        raise ValueError("synthetic failure")

    monkeypatch.setattr(main, "rows_excel", broken)
    response = send(workbook, item="null")
    assert response.status_code == 400
    assert "synthetic failure" in response.json()["detail"]
    assert list(storage.iterdir()) == []


def test_not_a_workbook_is_refused(storage):
    response = send(b"a,b\n1,2\n", name="data.csv", item="null")
    assert response.status_code == 400
    assert list(storage.iterdir()) == []


def test_over_the_excel_limit_is_refused_and_removed(storage, monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 10_000)
    monkeypatch.setattr(main, "MAX_EXCEL_UPLOAD_BYTES", 1024)
    response = send(b"x" * 2048, item="null")
    assert response.status_code == 413
    assert "CSV" in response.json()["detail"]
    assert list(storage.iterdir()) == []


def test_sign_in_is_required(storage, workbook, monkeypatch):
    monkeypatch.delitem(main.app.dependency_overrides, main.get_authenticated_email)
    response = send(workbook, item="null")
    assert response.status_code == 401
    assert list(storage.iterdir()) == []
