

from fastapi.testclient import TestClient

from backend.app import main


main.app.dependency_overrides[main.get_authenticated_email] = (
    lambda: "testuser@example.com"
)

client = TestClient(main.app)



PIPE_FILE = (
    b"C001|Mohit|Chennai|Developer\n"
    b"C002|Rahul|Mumbai|Tester\n"
    b"C003|Pradeep|Delhi|Manager\n"
)


def upload_pipe_file(monkeypatch, tmp_path):
    """Upload a test file using isolated temporary storage."""

    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())

    response = client.post(
        "/api/v1/delimiters/detect",
        files={
            "file": (
                "Testing_Delimiter.txt",
                PIPE_FILE,
                "text/plain",
            )
        },
    )

    assert response.status_code == 200
    return response.json()


def test_health_endpoint():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"




def test_txt_upload_detects_pipe_and_preserves_filename(
    monkeypatch, tmp_path
):
    result = upload_pipe_file(monkeypatch, tmp_path)

    assert result["filename"] == "Testing_Delimiter.txt"
    assert result["delimiter"] == "|"
    assert result["name"] == "Pipe"
    assert result["source_id"]

    source_path = (
        tmp_path.resolve() / f"{result['source_id']}.txt"
    )
    metadata_path = (
        tmp_path.resolve() / f"{result['source_id']}.json"
    )

    assert source_path.is_file()
    assert metadata_path.is_file()


def test_txt_upload_detects_space_delimiter(monkeypatch, tmp_path):
    """Detect a space delimiter instead of treating the file as one column."""
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())

    space_file = (
        b"C001 Mohit Chennai Developer\n"
        b"C002 Rahul Mumbai Tester\n"
        b"C003 Pradeep Delhi Manager\n"
    )

    response = client.post(
        "/api/v1/delimiters/detect",
        files={
            "file": (
                "Testing_Space_Delimiter.txt",
                space_file,
                "text/plain",
            )
        },
    )

    assert response.status_code == 200

    result = response.json()
    assert result["filename"] == "Testing_Space_Delimiter.txt"
    assert result["delimiter"] == " "
    assert result["name"] == "Space"
    assert result["source_id"]




def test_wrong_delimiter_returns_warning_without_profiling(
    monkeypatch, tmp_path
):
    uploaded = upload_pipe_file(monkeypatch, tmp_path)

    response = client.post(
        "/api/v1/delimiters/confirm-and-profile",
        json={
            "source_id": uploaded["source_id"],
            "delimiter": ",",
        },
    )

    assert response.status_code == 200

    result = response.json()
    assert result["detected_delimiter"] == "|"
    assert result["selected_delimiter"] == ","
    assert result["requires_confirmation"] is True
    assert "warning" in result
    assert "profiling" not in result


def test_correct_delimiter_profiles_four_columns(
    monkeypatch, tmp_path
):
    uploaded = upload_pipe_file(monkeypatch, tmp_path)

    response = client.post(
        "/api/v1/delimiters/confirm-and-profile",
        json={
            "source_id": uploaded["source_id"],
            "delimiter": "|",
        },
    )

    assert response.status_code == 200

    result = response.json()
    assert result["filename"] == "Testing_Delimiter.txt"
    assert result["confirmed_delimiter"] == "|"
    assert result["profiling"]["total_rows"] == 2
    assert result["profiling"]["total_columns"] == 4


def test_explicit_confirmation_allows_delimiter_override(
    monkeypatch, tmp_path
):
    uploaded = upload_pipe_file(monkeypatch, tmp_path)

    response = client.post(
        "/api/v1/delimiters/confirm-and-profile",
        json={
            "source_id": uploaded["source_id"],
            "delimiter": ",",
            "confirm_mismatch": True,
        },
    )

    assert response.status_code == 200

    result = response.json()
    assert result["filename"] == "Testing_Delimiter.txt"
    assert result["confirmed_delimiter"] == ","
    assert result["profiling"]["total_columns"] == 1


def test_invalid_source_id_is_rejected():
    response = client.post(
        "/api/v1/delimiters/confirm-and-profile",
        json={
            "source_id": "not-a-valid-uuid",
            "delimiter": "|",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid source_id."


def test_missing_source_file_returns_404(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())

    response = client.post(
        "/api/v1/delimiters/confirm-and-profile",
        json={
            "source_id": "6905e50a-670c-415e-887f-2ce605ce0477",
            "delimiter": "|",
        },
    )

    assert response.status_code == 404


def test_txt_upload_with_ordinary_text_reports_no_delimiter(
    monkeypatch, tmp_path
):
    """Ordinary text should not be reported as a delimited table."""
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())

    ordinary_text = (
        b"In Progress\n"
        b"Not Started\n"
        b"Completed\n"
    )

    response = client.post(
        "/api/v1/delimiters/detect",
        files={
            "file": (
                "Ordinary_Text.txt",
                ordinary_text,
                "text/plain",
            )
        },
    )

    assert response.status_code == 200

    result = response.json()
    assert result["filename"] == "Ordinary_Text.txt"
    assert result["delimiter"] is None
    assert result["name"] == "Unknown"
    assert result["source_id"]


def test_confirm_space_delimiter_preserves_ordinary_text_as_one_column(
    monkeypatch, tmp_path
):
    """Ordinary text with spaces should remain one column after confirmation."""
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())

    ordinary_text = (
        b"In Progress\n"
        b"Not Started\n"
        b"Completed\n"
    )

    response = client.post(
        "/api/v1/delimiters/detect",
        files={
            "file": (
                "Ordinary_Text.txt",
                ordinary_text,
                "text/plain",
            )
        },
    )

    assert response.status_code == 200
    uploaded = response.json()

    profile_response = client.post(
        "/api/v1/delimiters/confirm-and-profile",
        json={
            "source_id": uploaded["source_id"],
            "delimiter": " ",
        },
    )

    assert profile_response.status_code == 200

    result = profile_response.json()
    assert result["profiling"]["total_rows"] == 3
    assert result["profiling"]["total_columns"] == 1
    assert result["confirmed_delimiter"] is None


# ------------------------------------------------------------
# Upload size limit
# ------------------------------------------------------------

SMALL_LIMIT = 1024  # 1 KB keeps these tests fast.


def test_upload_exactly_at_limit_is_accepted(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", SMALL_LIMIT)

    content = b"a|b\n" * (SMALL_LIMIT // 4)
    assert len(content) == SMALL_LIMIT

    response = client.post(
        "/api/v1/delimiters/detect",
        files={"file": ("at_limit.txt", content, "text/plain")},
    )

    assert response.status_code == 200


def test_text_upload_over_limit_is_rejected_and_removed(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", SMALL_LIMIT)

    response = client.post(
        "/api/v1/delimiters/detect",
        files={"file": ("too_big.txt", b"a|b\n" * 300, "text/plain")},
    )

    assert response.status_code == 413
    assert "limit" in response.json()["detail"]
    # Neither the partial upload nor its metadata is left on disk.
    assert list(tmp_path.iterdir()) == []


def test_excel_upload_over_limit_is_rejected_and_removed(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", SMALL_LIMIT)

    response = client.post(
        "/api/v1/excel/upload",
        files={"file": ("too_big.xlsx", b"x" * 2048, "application/octet-stream")},
    )

    assert response.status_code == 413
    assert list(tmp_path.iterdir()) == []


def test_csv_profile_upload_over_limit_is_rejected(monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", SMALL_LIMIT)

    response = client.post(
        "/api/v1/profile/csv",
        files={"file": ("too_big.csv", b"a,b\n" * 600, "text/csv")},
    )

    assert response.status_code == 413


def test_upload_limit_is_read_from_environment(monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "5")
    assert main.read_max_upload_bytes() == 5 * 1024 * 1024


def test_invalid_upload_limit_falls_back_to_default(monkeypatch):
    for value in ("abc", "0", "-3", ""):
        monkeypatch.setenv("MAX_UPLOAD_MB", value)
        assert main.read_max_upload_bytes() == main.DEFAULT_MAX_UPLOAD_MB * 1024 * 1024


# ------------------------------------------------------------
# Stored uploads are removed when no longer needed
# ------------------------------------------------------------

def stored_files(tmp_path):
    return sorted(p.name for p in tmp_path.iterdir())


def test_text_source_is_deleted_after_successful_profile(monkeypatch, tmp_path):
    uploaded = upload_pipe_file(monkeypatch, tmp_path)
    assert len(stored_files(tmp_path)) == 2   # the file and its metadata

    response = client.post(
        "/api/v1/delimiters/confirm-and-profile",
        json={"source_id": uploaded["source_id"], "delimiter": "|"},
    )

    assert response.status_code == 200
    assert stored_files(tmp_path) == []


def test_text_source_is_kept_while_confirmation_is_pending(monkeypatch, tmp_path):
    uploaded = upload_pipe_file(monkeypatch, tmp_path)

    response = client.post(
        "/api/v1/delimiters/confirm-and-profile",
        json={"source_id": uploaded["source_id"], "delimiter": ","},
    )

    assert response.json()["requires_confirmation"] is True
    assert len(stored_files(tmp_path)) == 2


def test_text_source_is_kept_after_failed_profile(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())
    detected = client.post(
        "/api/v1/delimiters/detect",
        files={"file": ("bad.csv", b"id,name\n1,Ada\n2\n", "text/csv")},
    )

    response = client.post(
        "/api/v1/delimiters/confirm-and-profile",
        json={"source_id": detected.json()["source_id"], "delimiter": ","},
    )

    assert response.status_code == 400
    # Kept, so the user can try another delimiter without uploading again.
    assert len(stored_files(tmp_path)) == 2


def two_sheet_workbook():
    import io
    import openpyxl

    workbook = openpyxl.Workbook()
    workbook.active.title = "First"
    workbook.active.append(["a"]); workbook.active.append([1])
    second = workbook.create_sheet("Second")
    second.append(["b"]); second.append([2])
    buffer = io.BytesIO(); workbook.save(buffer)
    return buffer.getvalue()


def upload_two_sheet_workbook(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())
    response = client.post(
        "/api/v1/excel/upload",
        files={"file": ("book.xlsx", two_sheet_workbook(), "application/octet-stream")},
    )
    assert response.status_code == 200, response.text
    assert len(stored_files(tmp_path)) == 2   # the workbook and its metadata
    return response.json()


def test_excel_source_is_deleted_right_after_profiling(monkeypatch, tmp_path):
    uploaded = upload_two_sheet_workbook(monkeypatch, tmp_path)

    response = client.post(
        "/api/v1/excel/profile",
        json={"source_id": uploaded["source_id"], "sheet_name": "First"},
    )
    assert response.status_code == 200, response.text
    assert stored_files(tmp_path) == []

    # Another sheet needs a new upload.
    again = client.post(
        "/api/v1/excel/profile",
        json={"source_id": uploaded["source_id"], "sheet_name": "Second"},
    )
    assert again.status_code == 404
    assert "upload it again" in again.json()["detail"]


def test_excel_source_is_deleted_when_profiling_fails(monkeypatch, tmp_path):
    uploaded = upload_two_sheet_workbook(monkeypatch, tmp_path)

    def broken(*args, **kwargs):
        raise ValueError("synthetic failure")

    monkeypatch.setattr(main, "profile_excel", broken)
    response = client.post(
        "/api/v1/excel/profile",
        json={"source_id": uploaded["source_id"], "sheet_name": "First"},
    )
    assert response.status_code == 400
    assert stored_files(tmp_path) == []


def test_excel_source_is_deleted_when_the_sheet_is_missing(monkeypatch, tmp_path):
    uploaded = upload_two_sheet_workbook(monkeypatch, tmp_path)

    response = client.post(
        "/api/v1/excel/profile",
        json={"source_id": uploaded["source_id"], "sheet_name": "Nope"},
    )
    assert response.status_code == 400
    assert stored_files(tmp_path) == []


def test_excel_upload_reads_sheet_names_without_blocking_the_server(monkeypatch, tmp_path):
    """While the workbook is read, other requests are still answered."""
    import asyncio
    import threading

    import httpx
    import pandas as pd

    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())
    entered, release = threading.Event(), threading.Event()
    timed_out = []
    real_excel_file = pd.ExcelFile

    def slow_excel_file(*args, **kwargs):
        entered.set()
        # Waits for the test to answer /health; if the server is blocked, it never can.
        timed_out.append(not release.wait(3))
        return real_excel_file(*args, **kwargs)

    monkeypatch.setattr(pd, "ExcelFile", slow_excel_file)

    async def scenario():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            upload = asyncio.create_task(http.post(
                "/api/v1/excel/upload",
                files={"file": ("book.xlsx", two_sheet_workbook(), "application/octet-stream")},
            ))
            while not entered.is_set():
                await asyncio.sleep(0.01)
            health = await http.get("/health")
            release.set()
            return health.status_code, (await upload).status_code

    assert asyncio.run(scenario()) == (200, 200)
    assert timed_out == [False]


def test_old_uploads_are_removed_on_next_upload(monkeypatch, tmp_path):
    import os
    import time
    import uuid

    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())
    monkeypatch.setattr(main, "UPLOAD_RETENTION_SECONDS", 3600)

    old_id, recent_id = str(uuid.uuid4()), str(uuid.uuid4())
    two_hours_ago = time.time() - 7200
    for name in (f"{old_id}.csv", f"{old_id}.json", "notes.txt"):
        (tmp_path / name).write_text("x")
        os.utime(tmp_path / name, (two_hours_ago, two_hours_ago))
    for name in (f"{recent_id}.csv", f"{recent_id}.json"):
        (tmp_path / name).write_text("x")

    upload_pipe_file(monkeypatch, tmp_path)
    names = stored_files(tmp_path)

    assert f"{old_id}.csv" not in names and f"{old_id}.json" not in names
    assert f"{recent_id}.csv" in names and f"{recent_id}.json" in names
    # Files the app did not create are never touched.
    assert "notes.txt" in names


def test_upload_retention_is_read_from_environment(monkeypatch):
    monkeypatch.setenv("UPLOAD_RETENTION_MINUTES", "5")
    assert main.read_upload_retention_seconds() == 300

    for value in ("abc", "0", "-1", ""):
        monkeypatch.setenv("UPLOAD_RETENTION_MINUTES", value)
        assert main.read_upload_retention_seconds() == main.DEFAULT_UPLOAD_RETENTION_MINUTES * 60


# ------------------------------------------------------------
# Excel has its own, smaller upload limit
# ------------------------------------------------------------

def test_excel_upload_over_excel_limit_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 10_000)
    monkeypatch.setattr(main, "MAX_EXCEL_UPLOAD_BYTES", 1024)

    response = client.post(
        "/api/v1/excel/upload",
        files={"file": ("big.xlsx", b"x" * 2048, "application/octet-stream")},
    )

    assert response.status_code == 413
    detail = response.json()["detail"]
    assert "workbook is too large" in detail and "CSV" in detail
    assert list(tmp_path.iterdir()) == []


def test_csv_upload_is_not_affected_by_excel_limit(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path.resolve())
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 10_000)
    monkeypatch.setattr(main, "MAX_EXCEL_UPLOAD_BYTES", 1024)

    response = client.post(
        "/api/v1/delimiters/detect",
        files={"file": ("data.csv", b"a,b\n" * 512, "text/csv")},
    )

    assert response.status_code == 200


def test_excel_limit_never_exceeds_general_limit(monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 1024)
    monkeypatch.setattr(main, "MAX_EXCEL_UPLOAD_BYTES", 10_000)

    assert main.excel_upload_limit() == 1024


def test_excel_default_limit_is_5_mb():
    # Measured: a 4 MB .xlsx peaked at about 310 MB and 8 MB at about 440 MB;
    # Render's free tier has 512 MB.
    assert main.DEFAULT_MAX_EXCEL_UPLOAD_MB == 5


def test_excel_limit_is_read_from_environment(monkeypatch):
    monkeypatch.setenv("MAX_EXCEL_UPLOAD_MB", "3")
    assert main.read_max_excel_upload_bytes() == 3 * 1024 * 1024

    for value in ("abc", "0", "-2", ""):
        monkeypatch.setenv("MAX_EXCEL_UPLOAD_MB", value)
        assert main.read_max_excel_upload_bytes() == main.DEFAULT_MAX_EXCEL_UPLOAD_MB * 1024 * 1024


# ------------------------------------------------------------
# The browser reads the limits to check sizes before uploading
# ------------------------------------------------------------

def test_upload_limits_route_returns_configured_limits(monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 25 * 1024 * 1024)
    monkeypatch.setattr(main, "MAX_EXCEL_UPLOAD_BYTES", 10 * 1024 * 1024)

    response = client.get("/api/v1/upload-limits")

    assert response.status_code == 200
    assert response.json() == {
        "max_upload_bytes": 25 * 1024 * 1024,
        "max_excel_upload_bytes": 10 * 1024 * 1024,
    }


def test_upload_limits_route_caps_excel_at_general_limit(monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 5 * 1024 * 1024)
    monkeypatch.setattr(main, "MAX_EXCEL_UPLOAD_BYTES", 10 * 1024 * 1024)

    response = client.get("/api/v1/upload-limits")

    assert response.json()["max_excel_upload_bytes"] == 5 * 1024 * 1024


# ------------------------------------------------------------
# Single-column CSV on the direct /profile/csv route
# ------------------------------------------------------------

def test_single_column_csv_profiles_as_one_column():
    response = client.post(
        "/api/v1/profile/csv",
        files={"file": (
            "single.csv",
            b"status\nNew\nIn Progress\nClosed\nNew\n",
            "text/csv",
        )},
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["total_columns"] == 1
    assert result["total_rows"] == 4
    assert [c["name"] for c in result["columns"]] == ["status"]
    assert result["delimiter_character"] is None


def test_single_column_csv_with_leading_blank_line_and_quoted_blanks():
    response = client.post(
        "/api/v1/profile/csv",
        files={"file": (
            "completeness.csv",
            b'\r\ncity\r\nChennai\r\n""\r\n"   "\r\n',
            "text/csv",
        )},
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["total_columns"] == 1
    assert [c["name"] for c in result["columns"]] == ["city"]
    assert result["total_rows"] == 3


def test_malformed_one_field_csv_is_still_refused():
    response = client.post(
        "/api/v1/profile/csv",
        files={"file": ("bad.csv", b"a\nb,c\nd\n", "text/csv")},
    )

    assert response.status_code == 400


# ------------------------------------------------------------
# Profiling must not block the server for other users
# ------------------------------------------------------------

def test_csv_profiling_runs_off_the_event_loop(monkeypatch):
    """profile_csv is slow and synchronous: it must run in a worker thread."""
    import asyncio

    seen = {}

    def fake_profile_csv(path):
        try:
            asyncio.get_running_loop()
            seen["on_event_loop"] = True
        except RuntimeError:
            seen["on_event_loop"] = False
        return {"total_rows": 0}

    monkeypatch.setattr(main, "profile_csv", fake_profile_csv)

    response = client.post(
        "/api/v1/profile/csv",
        files={"file": ("a.csv", b"a,b\n1,2\n", "text/csv")},
    )

    assert response.status_code == 200
    assert seen == {"on_event_loop": False}
