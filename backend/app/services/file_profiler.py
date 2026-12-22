import csv
from datetime import date, datetime
from pathlib import Path

import polars as pl
import pandas as pd

from backend.app.core.profiler import profile_dataframe




# Unit separator: used to read a one-column file as one field per line.
SINGLE_COLUMN_SEPARATOR = "\x1f"


def profile_csv(file_path: str) -> dict:
    """Detect the delimiter, validate CSV rows, and profile the CSV."""
    from backend.app.services.delimiter_detector import (
        detect_delimiter_from_file,
    )

    detection = detect_delimiter_from_file(
        file_path,
        sample_bytes=64 * 1024,
        max_rows=20,
    )

    delimiter = detection.get("delimiter")

    # A one-column file has no delimiter. Parse it with a character that
    # never appears in text, so each line (quotes allowed) is one value.
    single_column = not delimiter and detection.get("single_column")

    if single_column:
        delimiter = SINGLE_COLUMN_SEPARATOR

    if not delimiter:
        raise ValueError(
            "Unable to detect the CSV delimiter. "
            "Please check the file format."
        )

    # Validate that every non-empty CSV record has the same field count.
    try:
        with open(
            file_path,
            "r",
            encoding="utf-8-sig",
            newline="",
        ) as csv_file:
            reader = csv.reader(
                csv_file,
                delimiter=delimiter,
                strict=True,
            )

            expected_width = None
            inconsistent_rows = []

            for record_number, row in enumerate(reader, start=1):
                if not row:
                    continue

                if expected_width is None:
                    expected_width = len(row)
                elif len(row) != expected_width:
                    inconsistent_rows.append(
                        f"record {record_number}: "
                        f"expected {expected_width} fields, "
                        f"got {len(row)}"
                    )

                if len(inconsistent_rows) >= 5:
                    break

            if expected_width is None:
                raise ValueError("The CSV file is empty.")

            if inconsistent_rows:
                raise ValueError(
                    "The file contains inconsistent row widths. "
                    + "; ".join(inconsistent_rows)
                    + ". No profile was generated. "
                    "Please correct the file or review its structure."
                )

    except csv.Error as exc:
        raise ValueError(
            f"Invalid CSV structure: {exc}"
        ) from exc

    # Profile only after validation succeeds.
    df = pl.read_csv(
        file_path,
        separator=delimiter,
        infer_schema=False,
        try_parse_dates=False,
    )

    result = profile_dataframe(df)

    if single_column:
        result["delimiter"] = "Single column (no delimiter detected)"
        result["delimiter_character"] = None
        return result

    delimiter_label = {
        ",": "Comma (,)",
        ";": "Semicolon (;)",
        "|": "Pipe (|)",
        "\t": "Tab",
        " ": "Space",
    }.get(delimiter, repr(delimiter))

    result["delimiter"] = delimiter_label
    result["delimiter_character"] = delimiter

    return result





def excel_column_to_text(values: list) -> list[str | None]:
    """Convert one Excel column's cell values to text, as Excel shows them.

    - Empty cells become None (null).
    - A column whose date cells all fall at midnight is a date column:
      2020-02-01. If any cell has a time, every cell keeps its time.
    - Whole numbers stored as decimals (2.0, common in .xls) become "2".
    """

    datetimes = [v for v in values if isinstance(v, datetime) and not pd.isna(v)]
    date_only = all(
        (v.hour, v.minute, v.second, v.microsecond) == (0, 0, 0, 0)
        for v in datetimes
    )

    text: list[str | None] = []

    for value in values:
        if value is None or (not isinstance(value, str) and pd.isna(value)):
            text.append(None)
        elif isinstance(value, datetime):
            text.append(
                value.date().isoformat()
                if date_only
                else value.isoformat(sep=" ", timespec="seconds")
            )
        elif isinstance(value, date):
            text.append(value.isoformat())
        elif isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
            text.append(str(int(value)))
        else:
            text.append(str(value))

    return text


def profile_excel(
    file_path: str,
    sheet_name: str | None = None,
) -> dict:
    """Profile an Excel worksheet while preserving mixed values."""
    return profile_dataframe(read_excel_sheet(file_path, sheet_name))


def drilldown_excel(file_path: str, sheet_name: str, column: str) -> dict:
    """Drill-down of one worksheet column: the column is profiled on its own
    (every column field is column-local, so it equals the whole-sheet
    profile) and its items computed with the same rules as the browser."""
    from backend.app.core.drilldown import drilldown_column

    df = read_excel_sheet(file_path, sheet_name)
    if column not in df.columns:
        raise ValueError(f"Column '{column}' was not found in worksheet '{sheet_name}'.")
    series = df[column]
    column_profile = profile_dataframe(series.to_frame())["columns"][0]
    return drilldown_column(series, column_profile)


def rows_excel(file_path: str, sheet_name: str, column: str, target: dict) -> dict:
    """Show rows for one worksheet column: the column's profile on its own
    (as drilldown_excel), then the rows behind the item or value."""
    from backend.app.core.drilldown import rows_for
    from backend.app.core.row_checks import partner_column

    df = read_excel_sheet(file_path, sheet_name)
    if column not in df.columns:
        raise ValueError(f"Column '{column}' was not found in worksheet '{sheet_name}'.")
    column_profile = profile_dataframe(df[column].to_frame())["columns"][0]
    # A check on two columns also needs the other column's profile.
    other = partner_column(target.get("item")) if target.get("value") is None else None
    partner = profile_dataframe(df[other].to_frame())["columns"][0] if other in df.columns else None
    return rows_for(df, column_profile, target, partner=partner)


def read_excel_sheet(file_path: str, sheet_name: str | None = None) -> pl.DataFrame:
    """One worksheet as text columns, as Excel shows the values."""

    path = Path(file_path)
    extension = path.suffix.lower()

    if extension not in {".xlsx", ".xls"}:
        raise ValueError("Only .xlsx and .xls files are supported.")

    engine = "openpyxl" if extension == ".xlsx" else "xlrd"
    excel_file = pd.ExcelFile(file_path, engine=engine)

    try:
        available_sheets = excel_file.sheet_names

        if not available_sheets:
            raise ValueError("The Excel workbook contains no worksheets.")

        if sheet_name is None:
            sheet_name = available_sheets[0]

        if sheet_name not in available_sheets:
            raise ValueError(
                f"Worksheet '{sheet_name}' was not found. "
                f"Available worksheets: {available_sheets}"
            )

        # Empty cells become nulls, as empty CSV fields do. Text such as
        # "NULL" or "N/A" stays text and is reported as a placeholder.
        pandas_df = pd.read_excel(
            excel_file,
            sheet_name=sheet_name,
            dtype=object,
            keep_default_na=False,
            na_values=[""],
        )

        # Build Polars columns directly to preserve strings and blanks.
        columns = {
            str(name): pl.Series(
                str(name),
                excel_column_to_text(pandas_df[name].tolist()),
                dtype=pl.String,
            )
            for name in pandas_df.columns
        }

        return pl.DataFrame(columns)

    finally:
        excel_file.close()
