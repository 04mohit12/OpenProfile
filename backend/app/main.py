
from pathlib import Path
import json
import logging
import os
import tempfile
import time
import uuid

import polars as pl
import psycopg
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field
from fastapi import Request, Response
from fastapi.responses import JSONResponse

from backend.app.services import auth_service

from backend.app.services.delimiter_detector import (
    detect_delimiter_from_file,
)
from backend.app.services.file_profiler import drilldown_excel, profile_csv, profile_excel, rows_excel
from backend.app.core.profiler import profile_dataframe
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").strip().lower() == "true"

# --------------------------------------------------
# Application configuration
# --------------------------------------------------

app = FastAPI(
    title="OpenProfile API",
    description="Open-source data profiling and data quality platform",
    version="0.1.0",
)

# Project and frontend paths.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = PROJECT_ROOT / "frontend"
STATIC_DIR = FRONTEND_DIR / "static"

# Configurable backend storage directory.
STORAGE_DIR = Path(
    os.environ.get("STORAGE_PATH", "data/sources")
).resolve()

# Largest accepted upload. Profiling needs roughly 8x the file size in
# memory, so keep this well below the host's RAM (512 MB on Render free).
DEFAULT_MAX_UPLOAD_MB = 25
UPLOAD_CHUNK_BYTES = 1024 * 1024


def read_max_upload_bytes() -> int:
    """Read MAX_UPLOAD_MB from the environment, falling back to the default."""
    try:
        megabytes = int(os.getenv("MAX_UPLOAD_MB", ""))
    except ValueError:
        megabytes = DEFAULT_MAX_UPLOAD_MB

    if megabytes <= 0:
        megabytes = DEFAULT_MAX_UPLOAD_MB

    return megabytes * 1024 * 1024


MAX_UPLOAD_BYTES = read_max_upload_bytes()

# Excel needs far more memory than CSV for the same data (measured: about
# 140 MB plus 20x the .xlsx size), so it has its own, smaller limit.
# Measured: a 4 MB .xlsx peaked at about 310 MB and an 8 MB one at about
# 440 MB, against 512 MB on Render's free tier.
DEFAULT_MAX_EXCEL_UPLOAD_MB = 5


def read_max_excel_upload_bytes() -> int:
    """Read MAX_EXCEL_UPLOAD_MB, falling back to the default."""
    try:
        megabytes = int(os.getenv("MAX_EXCEL_UPLOAD_MB", ""))
    except ValueError:
        megabytes = DEFAULT_MAX_EXCEL_UPLOAD_MB

    if megabytes <= 0:
        megabytes = DEFAULT_MAX_EXCEL_UPLOAD_MB

    return megabytes * 1024 * 1024


MAX_EXCEL_UPLOAD_BYTES = read_max_excel_upload_bytes()


def excel_upload_limit() -> int:
    """The Excel limit, never above the general upload limit."""
    return min(MAX_EXCEL_UPLOAD_BYTES, MAX_UPLOAD_BYTES)

# Stored uploads older than this are deleted on the next upload.
DEFAULT_UPLOAD_RETENTION_MINUTES = 60


def read_upload_retention_seconds() -> int:
    """Read UPLOAD_RETENTION_MINUTES, falling back to the default."""
    try:
        minutes = int(os.getenv("UPLOAD_RETENTION_MINUTES", ""))
    except ValueError:
        minutes = DEFAULT_UPLOAD_RETENTION_MINUTES

    if minutes <= 0:
        minutes = DEFAULT_UPLOAD_RETENTION_MINUTES

    return minutes * 60


UPLOAD_RETENTION_SECONDS = read_upload_retention_seconds()


def is_upload_file(path: Path) -> bool:
    """True for files the app stores: <uuid>.<ext>."""
    try:
        uuid.UUID(path.stem)
    except ValueError:
        return False
    return path.is_file()


def delete_stored_source(source_id: str) -> None:
    """Delete an uploaded source and its metadata."""
    for path in STORAGE_DIR.glob(f"{source_id}.*"):
        try:
            if is_upload_file(path):
                path.unlink(missing_ok=True)
        except OSError:
            # e.g. still locked on Windows; the age-based cleanup removes it later.
            continue


def remove_expired_uploads() -> None:
    """Delete stored uploads older than UPLOAD_RETENTION_SECONDS."""
    if not STORAGE_DIR.is_dir():
        return

    cutoff = time.time() - UPLOAD_RETENTION_SECONDS

    for path in STORAGE_DIR.iterdir():
        try:
            if is_upload_file(path) and path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
        except OSError:
            # Another request may have removed it already.
            continue


# --------------------------------------------------
# Frontend routes
# --------------------------------------------------

# "no-cache": the browser must ask before reusing a saved copy. An unchanged
# file is answered with 304 Not Modified, so nothing is sent again, but after
# a deploy every file is the new one (never an old file next to a new one).
NO_CACHE = {"Cache-Control": "no-cache"}


class RevalidatedStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers.update(NO_CACHE)
        return response


app.mount(
    "/static",
    RevalidatedStaticFiles(directory=STATIC_DIR),
    name="static",
)


@app.get("/", include_in_schema=False)
def home():
    """Serve the OpenProfile dashboard."""
    return FileResponse(STATIC_DIR / "index.html", headers=NO_CACHE)


# --------------------------------------------------
# Request models
# --------------------------------------------------

class OTPRequest(BaseModel):
    email: EmailStr


class OTPVerifyRequest(BaseModel):
    email: EmailStr
    otp: str = Field(pattern=r"^\d{6}$")

class ExcelProfileRequest(BaseModel):
    source_id: str
    sheet_name: str | None = None

class ConfirmDelimiterRequest(BaseModel):
    source_id: str
    delimiter: str
    confirm_mismatch: bool = False

def get_authenticated_email(request: Request) -> str:
    """Require a valid OpenProfile session for protected routes."""
    token = request.cookies.get("openprofile_session")

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Please log in to use OpenProfile.",
        )

    email = auth_service.get_session_email(token)

    if not email:
        raise HTTPException(
            status_code=401,
            detail="Your session is invalid or expired. Please log in again.",
        )

    return email


# --------------------------------------------------
# Authentication routes
# --------------------------------------------------

logger = logging.getLogger("openprofile.auth")

# Shown when the login database cannot be reached. The real error (with
# host names) goes to the server log only.
DATABASE_UNREACHABLE_DETAIL = (
    "Can't reach the login database. Your network may be blocking "
    "database connections (port 5432): try another network, or the hosted app."
)


def database_unreachable(exc: Exception) -> HTTPException:
    logger.error("Login database unreachable: %s", exc)
    return HTTPException(status_code=503, detail=DATABASE_UNREACHABLE_DETAIL)

@app.post("/api/v1/auth/request-otp")
def request_login_otp(
    payload: OTPRequest,
    request: Request,
):
    """Request a login OTP for an approved email address."""
    client_ip = (
        request.client.host if request.client else "unknown"
    )

    try:
        auth_service.request_otp(payload.email, client_ip)
    except psycopg.Error as exc:
        raise database_unreachable(exc) from None
    except ValueError as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc),
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        ) from exc

    # Use a generic response to avoid revealing allowlist membership.
    return {
        "message": (
            "If this email address is approved, "
            "a verification code will be sent."
        )
    }


@app.post("/api/v1/auth/verify-otp")
def verify_login_otp(
    payload: OTPVerifyRequest,
    response: Response,
):
    """Verify the OTP and issue an authenticated session."""

    try:
        is_valid = auth_service.verify_otp(
            payload.email,
            payload.otp,
        )
    except psycopg.Error as exc:
        raise database_unreachable(exc) from None
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Authentication service is temporarily unavailable.",
        ) from None

    if not is_valid:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired verification code.",
        )


    try:
        token = auth_service.create_session(payload.email)
    except psycopg.Error as exc:
        raise database_unreachable(exc) from None
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Unable to create a login session.",
        ) from exc

    response.set_cookie(
        key="openprofile_session",
        value=token,
        httponly=True,
        secure=COOKIE_SECURE,  # Local development only; enable HTTPS in production.
        samesite="lax",
        max_age=auth_service.SESSION_TTL_SECONDS,
        path="/",
    )

    return {"message": "Login successful."}


@app.post("/api/v1/auth/logout")
def logout(
    request: Request,
    response: Response,
):
    """Revoke the current session and clear its cookie."""
    token = request.cookies.get("openprofile_session")

    if token:
        auth_service.revoke_session(token)

    response.delete_cookie(
        key="openprofile_session",
        path="/",
        httponly=True,
        secure=COOKIE_SECURE,  # Local development only.
        samesite="lax",
    )

    return {"message": "Logged out successfully."}


@app.get("/api/v1/auth/me")
def get_current_session(request: Request):
    """Return the current authenticated user's email."""
    email = get_authenticated_email(request)
    return {"email": email, "authenticated": True}

# --------------------------------------------------
# Helper functions
# --------------------------------------------------


def get_source_path(source_id: str) -> Path:
    """Resolve a stored TXT or CSV source safely."""

    try:
        safe_id = str(uuid.UUID(source_id))
    except (ValueError, AttributeError, TypeError) as exc:
        raise HTTPException(
            status_code=400,
            detail="Invalid source_id.",
        ) from exc

    metadata_path = STORAGE_DIR / f"{safe_id}.json"
    extension = ".txt"

    if metadata_path.is_file():
        try:
            metadata = json.loads(
                metadata_path.read_text(encoding="utf-8")
            )
            extension = metadata.get("extension", ".txt")
        except (OSError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=400,
                detail="Unable to read uploaded source metadata.",
            ) from exc

    if extension not in {".txt", ".csv"}:
        raise HTTPException(
            status_code=400,
            detail="Unsupported source file type.",
        )

    source_path = (STORAGE_DIR / f"{safe_id}{extension}").resolve()

    if source_path.parent != STORAGE_DIR.resolve():
        raise HTTPException(
            status_code=400,
            detail="Invalid source_id.",
        )

    if not source_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Uploaded source not found. Please upload the file again.",
        )

    return source_path



def get_original_filename(source_id: str, source_path: Path) -> str:
    """Return the original uploaded filename when metadata exists."""

    metadata_path = STORAGE_DIR / f"{source_id}.json"

    if not metadata_path.is_file():
        return source_path.name

    try:
        metadata = json.loads(
            metadata_path.read_text(encoding="utf-8")
        )
        filename = metadata.get("filename")

        if isinstance(filename, str) and filename:
            return Path(filename).name

    except (OSError, json.JSONDecodeError):
        pass

    return source_path.name


def megabytes_label(limit: int) -> int:
    return limit // (1024 * 1024) or 1


async def save_upload(
    file: UploadFile,
    destination,
    limit: int | None = None,
    too_large_detail: str | None = None,
) -> int:
    """Stream an upload to an open binary file, enforcing a size limit.

    Uses MAX_UPLOAD_BYTES unless another limit is given. Raises HTTP 413 as
    soon as the limit is passed. The caller removes the partly written file.
    """
    limit = MAX_UPLOAD_BYTES if limit is None else limit
    written = 0

    while chunk := await file.read(UPLOAD_CHUNK_BYTES):
        written += len(chunk)

        if written > limit:
            raise HTTPException(
                status_code=413,
                detail=too_large_detail or (
                    f"The file is larger than the {megabytes_label(limit)} MB "
                    "upload limit. Please upload a smaller file."
                ),
            )

        destination.write(chunk)

    return written


def profile_csv_dataframe(df: pl.DataFrame) -> dict:
    """Run the existing profiler on an already parsed DataFrame."""
    return profile_dataframe(df)


# --------------------------------------------------
# Health check
# --------------------------------------------------

@app.get("/api/v1/upload-limits")
def upload_limits():
    """Upload size limits, so the browser can refuse a file before sending it.

    Not secret, so no login is needed: the page can check sizes at once.
    """
    return {
        "max_upload_bytes": MAX_UPLOAD_BYTES,
        "max_excel_upload_bytes": excel_upload_limit(),
    }


@app.get("/health")
def health():
    return {
        "status": "ok",
        "application": "OpenProfile",
    }


# --------------------------------------------------
# CSV profiling endpoint
# --------------------------------------------------


@app.post("/api/v1/profile/csv")
async def profile_uploaded_csv(
    file: UploadFile = File(...),
    email: str = Depends(get_authenticated_email),
):
    """Upload and profile a CSV file."""

    if not file.filename or Path(file.filename).suffix.lower() != ".csv":
        raise HTTPException(
            status_code=400,
            detail="Please upload a CSV file.",
        )

    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            suffix=".csv",
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
            await save_upload(file, temp_file)

        # Profiling is slow and synchronous: run it in a worker thread so
        # the server keeps answering other requests meanwhile.
        return await run_in_threadpool(profile_csv, str(temp_path))

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Unable to profile CSV: {exc}",
        ) from exc

    finally:
        await file.close()

        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


# --------------------------------------------------
# Excel upload and worksheet discovery
# --------------------------------------------------



def read_sheet_names(source_path: Path, extension: str) -> list:
    """Return the worksheet names of a stored workbook."""
    import pandas as pd

    engine = "openpyxl" if extension == ".xlsx" else "xlrd"

    with pd.ExcelFile(source_path, engine=engine) as workbook:
        return workbook.sheet_names


@app.post("/api/v1/excel/upload")
async def upload_excel(
    file: UploadFile = File(...),
    email: str = Depends(get_authenticated_email),
):
    """Upload an Excel workbook and return its worksheet names."""

    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="Please select an Excel file.",
        )

    extension = Path(file.filename).suffix.lower()

    if extension not in {".xlsx", ".xls"}:
        raise HTTPException(
            status_code=400,
            detail="Please upload an .xlsx or .xls file.",
        )

    source_id = str(uuid.uuid4())
    source_path = None
    metadata_path = STORAGE_DIR / f"{source_id}.json"

    try:
        STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        remove_expired_uploads()

        source_path = STORAGE_DIR / f"{source_id}{extension}"

        limit = excel_upload_limit()

        with source_path.open("wb") as destination:
            await save_upload(
                file,
                destination,
                limit=limit,
                too_large_detail=(
                    "This workbook is too large for the server "
                    f"(limit {megabytes_label(limit)} MB). "
                    "Save it as CSV to profile it in the browser."
                ),
            )

        # Reading a workbook takes seconds; run it off the event loop so
        # other requests are still answered meanwhile.
        sheet_names = await run_in_threadpool(
            read_sheet_names, source_path, extension
        )

        if not sheet_names:
            raise HTTPException(
                status_code=400,
                detail="The workbook contains no worksheets.",
            )

        metadata_path.write_text(
            json.dumps({
                "filename": Path(file.filename).name,
                "extension": extension,
            }),
            encoding="utf-8",
        )

        return {
            "source_id": source_id,
            "filename": Path(file.filename).name,
            "sheet_names": sheet_names,
            "default_sheet": sheet_names[0],
        }

    except HTTPException:
        if source_path is not None:
            source_path.unlink(missing_ok=True)
        metadata_path.unlink(missing_ok=True)
        raise

    except Exception as exc:
        if source_path is not None:
            source_path.unlink(missing_ok=True)
        metadata_path.unlink(missing_ok=True)

        raise HTTPException(
            status_code=400,
            detail=f"Unable to read Excel workbook: {exc}",
        ) from exc

    finally:
        await file.close()





@app.post("/api/v1/excel/profile")
def profile_excel_worksheet(
    request: ExcelProfileRequest,
    email: str = Depends(get_authenticated_email),
):
    """Profile the selected worksheet from an uploaded workbook.

    The workbook is deleted afterwards, whether profiling succeeded or not:
    profiling another sheet needs a new upload.
    """

    try:
        safe_id = str(uuid.UUID(request.source_id))
    except (ValueError, AttributeError, TypeError) as exc:
        raise HTTPException(
            status_code=400,
            detail="Invalid source_id.",
        ) from exc

    metadata_path = STORAGE_DIR / f"{safe_id}.json"

    if not metadata_path.is_file():
        raise HTTPException(
            status_code=404,
            detail=(
                "The workbook is no longer on the server (it is deleted after "
                "profiling). Please upload it again."
            ),
        )

    try:
        metadata = json.loads(
            metadata_path.read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=400,
            detail="Unable to read workbook metadata.",
        ) from exc

    extension = metadata.get("extension")

    if extension not in {".xlsx", ".xls"}:
        raise HTTPException(
            status_code=400,
            detail="The stored source is not an Excel workbook.",
        )

    source_path = (STORAGE_DIR / f"{safe_id}{extension}").resolve()

    if source_path.parent != STORAGE_DIR or not source_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Uploaded workbook not found. Please upload it again.",
        )

    try:
        import pandas as pd

        engine = "openpyxl" if extension == ".xlsx" else "xlrd"

        with pd.ExcelFile(source_path, engine=engine) as workbook:
            sheet_names = workbook.sheet_names

        sheet_name = request.sheet_name or (
            sheet_names[0] if sheet_names else None
        )

        if sheet_name not in sheet_names:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Worksheet not found. Available worksheets: "
                    f"{sheet_names}"
                ),
            )

        result = profile_excel(
            str(source_path),
            sheet_name=sheet_name,
        )

        return {
            "source_id": safe_id,
            "filename": metadata.get("filename", source_path.name),
            "sheet_name": sheet_name,
            "profiling": result,
        }

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Unable to profile Excel worksheet: {exc}",
        ) from exc

    finally:
        delete_stored_source(safe_id)


@app.post("/api/v1/excel/drilldown")
async def drilldown_excel_column(
    file: UploadFile = File(...),
    sheet_name: str = Form(...),
    column: str = Form(...),
    email: str = Depends(get_authenticated_email),
):
    """Values behind one column's counts, from a workbook sent again.

    The page sends the workbook only on an explicit click. It is deleted
    right afterwards, whether the drill-down succeeded or not.
    """

    if not file.filename or Path(file.filename).suffix.lower() not in {".xlsx", ".xls"}:
        await file.close()
        raise HTTPException(status_code=400, detail="Please send an .xlsx or .xls file.")

    extension = Path(file.filename).suffix.lower()
    source_id = str(uuid.uuid4())

    try:
        STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        source_path = STORAGE_DIR / f"{source_id}{extension}"
        limit = excel_upload_limit()

        with source_path.open("wb") as destination:
            await save_upload(
                file,
                destination,
                limit=limit,
                too_large_detail=(
                    "This workbook is too large for the server "
                    f"(limit {megabytes_label(limit)} MB). "
                    "Save it as CSV to see values in the browser."
                ),
            )

        started = time.perf_counter()
        result = await run_in_threadpool(
            drilldown_excel, str(source_path), sheet_name, column
        )
        result["seconds"] = round(time.perf_counter() - started, 2)

        return {
            "filename": Path(file.filename).name,
            "sheet_name": sheet_name,
            "column": column,
            "drilldown": result,
        }

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Unable to read values from the worksheet: {exc}",
        ) from exc

    finally:
        await file.close()
        delete_stored_source(source_id)


@app.post("/api/v1/excel/rows")
async def rows_excel_column(
    file: UploadFile = File(...),
    sheet_name: str = Form(...),
    column: str = Form(...),
    item: list[str] | None = Form(None),
    value: str | None = Form(None),
    basis: str | None = Form(None),
    email: str = Depends(get_authenticated_email),
):
    """Show rows: up to 1,000 rows behind one or more items (a combined
    count, sent once) or one value of one column,
    from a workbook sent again on an explicit click. The workbook is
    deleted right afterwards, whether it succeeded or not."""

    if not file.filename or Path(file.filename).suffix.lower() not in {".xlsx", ".xls"}:
        await file.close()
        raise HTTPException(status_code=400, detail="Please send an .xlsx or .xls file.")
    if value is not None:
        target = {"value": value, "basis": basis}
    elif item and len(item) == 1:
        target = {"item": item[0]}
    elif item:
        target = {"items": item}
    else:
        await file.close()
        raise HTTPException(status_code=400, detail="Give an item or a value.")

    extension = Path(file.filename).suffix.lower()
    source_id = str(uuid.uuid4())

    try:
        STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        source_path = STORAGE_DIR / f"{source_id}{extension}"
        limit = excel_upload_limit()

        with source_path.open("wb") as destination:
            await save_upload(
                file,
                destination,
                limit=limit,
                too_large_detail=(
                    "This workbook is too large for the server "
                    f"(limit {megabytes_label(limit)} MB). "
                    "Save it as CSV to see rows in the browser."
                ),
            )

        started = time.perf_counter()
        result = await run_in_threadpool(
            rows_excel, str(source_path), sheet_name, column, target
        )
        result["seconds"] = round(time.perf_counter() - started, 2)

        return {
            "filename": Path(file.filename).name,
            "sheet_name": sheet_name,
            "column": column,
            "rows": result,
        }

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Unable to read rows from the worksheet: {exc}",
        ) from exc

    finally:
        await file.close()
        delete_stored_source(source_id)


# --------------------------------------------------
# TXT upload and delimiter detection
# --------------------------------------------------



@app.post("/api/v1/delimiters/detect")
async def detect_uploaded_txt_delimiter(
    file: UploadFile = File(...),
    email: str = Depends(get_authenticated_email),
):
    """Store a TXT or CSV upload and detect its delimiter."""

    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="Please select a TXT or CSV file.",
        )

    extension = Path(file.filename).suffix.lower()

    if extension not in {".txt", ".csv"}:
        raise HTTPException(
            status_code=400,
            detail="Please upload a .txt or .csv file.",
        )

    source_id = str(uuid.uuid4())
    source_path = None
    metadata_path = STORAGE_DIR / f"{source_id}.json"

    try:
        STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        remove_expired_uploads()

        source_path = STORAGE_DIR / f"{source_id}{extension}"

        with source_path.open("wb") as destination:
            await save_upload(file, destination)

        result = detect_delimiter_from_file(
            str(source_path),
            sample_bytes=64 * 1024,
            max_rows=20,
        )

        metadata_path.write_text(
            json.dumps({
                "filename": Path(file.filename).name,
                "extension": extension,
            }),
            encoding="utf-8",
        )

        return {
            "source_id": source_id,
            "filename": Path(file.filename).name,
            **result,
        }

    except HTTPException:
        if source_path is not None:
            source_path.unlink(missing_ok=True)
        metadata_path.unlink(missing_ok=True)
        raise

    except (OSError, UnicodeError) as exc:
        if source_path is not None:
            source_path.unlink(missing_ok=True)
        metadata_path.unlink(missing_ok=True)

        raise HTTPException(
            status_code=400,
            detail="Unable to inspect the uploaded TXT or CSV file.",
        ) from exc

    finally:
        await file.close()



# --------------------------------------------------
# Confirm delimiter and generate profiling report
# --------------------------------------------------




@app.post("/api/v1/delimiters/confirm-and-profile")
def confirm_delimiter_and_profile(
    request: ConfirmDelimiterRequest,
    email: str = Depends(get_authenticated_email),
):
    """Validate a delimited file and generate its profiling report."""
    import csv

    source_path = get_source_path(request.source_id)

    if (
        not isinstance(request.delimiter, str)
        or len(request.delimiter) != 1
        or request.delimiter in {"\r", "\n", "\x00"}
    ):
        raise HTTPException(
            status_code=400,
            detail="Delimiter must be one valid character.",
        )

    delimiter_labels = {
        ",": "Comma (,)",
        ";": "Semicolon (;)",
        "|": "Pipe (|)",
        "\t": "Tab",
        " ": "Space",
    }

    selected_label = delimiter_labels.get(
        request.delimiter, repr(request.delimiter)
    )

    try:
        detected = detect_delimiter_from_file(
            str(source_path),
            sample_bytes=64 * 1024,
            max_rows=20,
        )

        detected_delimiter = detected.get("delimiter")
        detected_label = delimiter_labels.get(
            detected_delimiter,
            repr(detected_delimiter)
            if detected_delimiter is not None
            else None,
        )

        mismatch = (
            detected_delimiter is not None
            and request.delimiter != detected_delimiter
        )

        if mismatch and not request.confirm_mismatch:
            return {
                "source_id": request.source_id,
                "filename": get_original_filename(
                    request.source_id, source_path
                ),
                "detected_delimiter": detected_delimiter,
                "selected_delimiter": request.delimiter,
                "warning": (
                    "The selected delimiter differs from the detected "
                    "delimiter. Confirm before profiling."
                ),
                "requires_confirmation": True,
            }

        # Validate the file using the detected delimiter before allowing
        # a confirmed alternative delimiter to produce a one-column profile.
        if mismatch and request.confirm_mismatch:
            detected_widths = []

            try:
                with source_path.open(
                    "r", encoding="utf-8-sig", newline=""
                ) as csv_file:
                    reader = csv.reader(
                        csv_file,
                        delimiter=detected_delimiter,
                        strict=True,
                    )

                    for record_number, row in enumerate(reader, start=1):
                        if not row or all(
                            value.strip() == "" for value in row
                        ):
                            continue

                        detected_widths.append(
                            (record_number, len(row))
                        )

            except (csv.Error, UnicodeError):
                detected_widths = []

            if detected_widths:
                detected_expected = detected_widths[0][1]
                detected_inconsistent = [
                    (record_number, width)
                    for record_number, width in detected_widths[1:]
                    if width != detected_expected
                ]

                if detected_inconsistent:
                    examples = "; ".join(
                        f"record {record_number}: expected "
                        f"{detected_expected} fields, got {width}"
                        for record_number, width
                        in detected_inconsistent[:5]
                    )

                    raise HTTPException(
                        status_code=400,
                        detail=(
                            "The file contains inconsistent row widths "
                            f"when parsed using the detected delimiter "
                            f"({detected_label}). Examples: {examples}. "
                            "No profile was generated. Please correct "
                            "the file or review its structure."
                        ),
                    )

        # Preserve single-column files containing spaces when detection
        # found no delimiter, e.g. values such as "In Progress".
        single_column_mode = (
            detected_delimiter is None
            and request.delimiter == " "
        )

        parse_delimiter = (
            "\x1f" if single_column_mode else request.delimiter
        )

        widths = []

        try:
            with source_path.open(
                "r", encoding="utf-8-sig", newline=""
            ) as csv_file:
                reader = csv.reader(
                    csv_file,
                    delimiter=parse_delimiter,
                    strict=True,
                )

                for record_number, row in enumerate(reader, start=1):
                    if not row or all(
                        value.strip() == "" for value in row
                    ):
                        continue

                    widths.append((record_number, len(row)))

        except (csv.Error, UnicodeError) as exc:
            if mismatch:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"The selected delimiter ({selected_label}) "
                        f"could not parse this file consistently. "
                        f"The detected delimiter is {detected_label}. "
                        "Please select the detected delimiter or "
                        "review the file structure."
                    ),
                ) from exc

            raise HTTPException(
                status_code=400,
                detail=(
                    "Unable to parse the file as delimited text. "
                    "Check the quoting and delimiter. "
                    f"Parser detail: {exc}"
                ),
            ) from exc

        if not widths:
            raise HTTPException(
                status_code=400,
                detail="The uploaded file is empty.",
            )

        expected_width = widths[0][1]

        inconsistent_rows = [
            (record_number, width)
            for record_number, width in widths[1:]
            if width != expected_width
        ]

        if mismatch and inconsistent_rows:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"The selected delimiter ({selected_label}) "
                    f"produced inconsistent field counts. The detected "
                    f"delimiter is {detected_label}. Select it or review "
                    "the file structure. No profile was generated."
                ),
            )

        if inconsistent_rows:
            examples = "; ".join(
                f"record {record_number}: expected "
                f"{expected_width} fields, got {width}"
                for record_number, width in inconsistent_rows[:5]
            )

            raise HTTPException(
                status_code=400,
                detail=(
                    "The file contains inconsistent row widths. "
                    f"Examples: {examples}. No profile was generated. "
                    "Please correct the file or review its structure."
                ),
            )

        df = pl.read_csv(
            source_path,
            separator=parse_delimiter,
            has_header=not single_column_mode,
            infer_schema=False,
            try_parse_dates=False,
            encoding="utf8",
        )

        result = profile_csv_dataframe(df)

        result["delimiter"] = (
            "Single column (no delimiter detected)"
            if single_column_mode
            else selected_label
        )

        result["delimiter_character"] = (
            None if single_column_mode else request.delimiter
        )

        response = {
            "source_id": request.source_id,
            "filename": get_original_filename(
                request.source_id, source_path
            ),
            "confirmed_delimiter": (
                None if single_column_mode else request.delimiter
            ),
            "profiling": result,
        }

        # The profile is complete, so the uploaded data is no longer needed.
        # Release the parsed data first so no file handle keeps it open.
        del df
        delete_stored_source(str(uuid.UUID(request.source_id)))

        return response

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Unable to profile delimited file: {exc}",
        ) from exc
