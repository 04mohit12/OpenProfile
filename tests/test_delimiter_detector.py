from pathlib import Path

from backend.app.services.delimiter_detector import (
    detect_delimiter_from_file,
)
from backend.app.services.delimiter_detector import detect_delimiter


def test_detect_pipe_delimiter():
    text = (
        "C001|Mohit|Chennai|Developer\n"
        "C002|Rahul|Mumbai|Tester\n"
        "C003|Pradeep|Delhi|Manager\n"
    )

    result = detect_delimiter(text)

    assert result["delimiter"] == "|"
    assert result["name"] == "Pipe"


def test_detect_comma_delimiter():
    text = (
        "id,name,city\n"
        "1,Mohit,Chennai\n"
        "2,Rahul,Mumbai\n"
    )

    result = detect_delimiter(text)

    assert result["delimiter"] == ","
    assert result["name"] == "Comma"


def test_detect_semicolon_delimiter():
    text = (
        "id;name;city\n"
        "1;Mohit;Chennai\n"
        "2;Rahul;Mumbai\n"
    )

    result = detect_delimiter(text)

    assert result["delimiter"] == ";"
    assert result["name"] == "Semicolon"


def test_detect_tab_delimiter():
    text = (
        "id\tname\tcity\n"
        "1\tMohit\tChennai\n"
        "2\tRahul\tMumbai\n"
    )

    result = detect_delimiter(text)

    assert result["delimiter"] == "\t"
    assert result["name"] == "Tab"


def test_detect_space_delimiter():
    text = (
        "id name city\n"
        "1 Mohit Chennai\n"
        "2 Rahul Mumbai\n"
    )

    result = detect_delimiter(text)

    assert result["delimiter"] == " "
    assert result["name"] == "Space"


def test_empty_input_does_not_guess_delimiter():
    result = detect_delimiter("")

    assert result["delimiter"] is None
    assert result["name"] == "Unknown"


def test_detect_delimiter_from_file(tmp_path: Path):
    file_path = tmp_path / "customers.txt"
    file_path.write_text(
        "C001|Mohit|Chennai\n"
        "C002|Rahul|Mumbai\n"
        "C003|Pradeep|Delhi\n",
        encoding="utf-8",
    )

    result = detect_delimiter_from_file(str(file_path))

    assert result["delimiter"] == "|"
    assert result["name"] == "Pipe"


def test_empty_file_returns_unknown(tmp_path: Path):
    file_path = tmp_path / "empty.txt"
    file_path.write_text("", encoding="utf-8")

    result = detect_delimiter_from_file(str(file_path))

    assert result["delimiter"] is None
    assert result["name"] == "Unknown"


def test_file_sample_size_is_bounded(tmp_path: Path):
    file_path = tmp_path / "large.txt"
    file_path.write_text(
        "id|name|city\n"
        + ("1|Mohit|Chennai\n" * 10000),
        encoding="utf-8",
    )

    result = detect_delimiter_from_file(
        str(file_path),
        sample_bytes=64,
    )

    assert result["delimiter"] == "|"
    assert result["sample_rows"] <= 20


def test_ordinary_text_with_spaces_does_not_detect_delimiter():
    """Ordinary text values should not be mistaken for space-delimited rows."""
    text = (
        "In Progress\n"
        "Not Started\n"
        "Completed\n"
    )

    result = detect_delimiter(text)

    assert result["delimiter"] is None
    assert result["name"] == "Unknown"
    assert result["needs_confirmation"] is True

def test_detection_returns_preview_lines_not_only_a_count():
    text = "name score\nAlice 10\nBob 20\nCara 30\nDan 40\nEve 50\nFay 60"

    result = detect_delimiter(text)

    assert result["sample_rows"] == 7
    assert result["preview_rows"] == [
        "name score",
        "Alice 10",
        "Bob 20",
        "Cara 30",
        "Dan 40",
    ]


def test_empty_text_has_empty_preview():
    assert detect_delimiter("")["preview_rows"] == []


def test_single_column_text_is_reported_as_single_column():
    """A one-column file has no delimiter, but it is still a valid table."""
    result = detect_delimiter("status\nNew\nIn Progress\nClosed\nNew\n")

    assert result["delimiter"] is None
    assert result["single_column"] is True


def test_single_column_with_quoted_comma_is_single_column():
    result = detect_delimiter('city\n"Chennai, TN"\nDelhi\n')

    assert result["delimiter"] is None
    assert result["single_column"] is True


def test_rows_split_by_some_delimiter_are_not_single_column():
    """One row with a comma and others without is malformed, not one column."""
    result = detect_delimiter("a\nb,c\nd\n")

    assert result["delimiter"] is None
    assert result["single_column"] is False


def test_detected_delimiter_is_not_single_column():
    assert detect_delimiter("id,name\n1,A\n2,B\n")["single_column"] is False


def test_line_breaks_inside_quoted_values_do_not_hide_the_delimiter():
    # 20 physical lines end inside a quoted address: the sample must end
    # at a record boundary, not in the middle of a quoted value.
    address = '"Flat 4\nRiver View\nMG Road"'
    rows = ["id,address,city"] + [f"C{i:03d},{address},Pune" for i in range(12)]
    text = "\r\n".join(rows) + "\r\n"
    assert text.splitlines()[19] == 'C006,"Flat 4'  # 20th line ends inside quotes

    result = detect_delimiter(text)

    assert result["delimiter"] == ","
    assert result["sample_rows"] == 13


def test_empty_text_is_not_single_column():
    assert detect_delimiter("")["single_column"] is False