"""Sample Pair Manager, step 1: read an MDM pair file and save decisions into it.

Rule under test: only Same? cells can change. xlrd is the second reader, so the
result is not judged by the code that wrote it. All files are synthetic:
tests/fixtures/pair_review_*.xls come from tools/make_pair_file.py, the special
layouts from tests/xls_builder.py.
"""
from __future__ import annotations

import json
import shutil
import struct
import subprocess
from pathlib import Path

import pytest
import xlrd

import xls_builder as build
from xls_builder import BLANK, Formula, Inline, Rich

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "frontend" / "static" / "pair-file.js"
TOOL = ROOT / "tools" / "pair_file.js"
FIXTURES = ROOT / "tests" / "fixtures"
UNDECIDED = FIXTURES / "pair_review_batch_a.xls"
REVIEWED = FIXTURES / "pair_review_batch_a_reviewed.xls"
OTHER_COLUMNS = FIXTURES / "pair_review_batch_b.xls"
ALL_FIXTURES = [UNDECIDED, REVIEWED, OTHER_COLUMNS]
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

FIXED = ["Same?", "Pair number", "Score", "Original score", "memrecno", "Source", "Has more data?"]
CODES = {"yes": "Yes", "no": "No", "maybe": "Maybe", None: None}
TURNS = ["yes", "no", "maybe", None]
SCORES = [["Do NOT modify"], ["Total members", 4321], ["Score", "Frequency"], [9.5, 120], [10, 77]]


# ---------------------------------------------------------------- helpers


def node(body: str, *args) -> dict:
    """Runs `body` with P = the module and args = the arguments; gives back what it returns."""
    script = """
const fs = require("fs");
const P = require(process.argv[1]);
const args = JSON.parse(process.argv[2]);
const read = (f) => new Uint8Array(fs.readFileSync(f));
let out;
try { out = (() => { BODY })(); }
catch (e) { if (!(e instanceof P.PairFileError)) throw e; out = { code: e.code, message: e.message }; }
process.stdout.write(JSON.stringify(out));
""".replace("BODY", body)
    done = subprocess.run([NODE, "-e", script, str(MODULE), json.dumps(args)], capture_output=True, timeout=120)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")[-1500:]
    return json.loads(done.stdout.decode("utf-8"))


def open_file(path, **options) -> dict:
    return node("return P.open(read(args[0]), args[1]);", str(path), options)


def save(path, decisions: dict, out, **options) -> dict:
    """Saves into `out`. The original on disk must not change."""
    before = Path(path).read_bytes()
    result = node("""
const before = read(args[0]), copy = before.slice();
const saved = P.save(before, new Map(args[1]), args[3]);
fs.writeFileSync(args[2], saved.bytes);
return { cells: saved.cells, inputKept: Buffer.compare(Buffer.from(before), Buffer.from(copy)) === 0,
         differences: P.differences(before, saved.bytes) };
""", str(path), [[k, v] for k, v in decisions.items()], str(out), options)
    assert Path(path).read_bytes() == before
    return result


def cells(data: bytes) -> dict:
    """Every cell of every sheet as xlrd reads it: type, value, style."""
    book = xlrd.open_workbook(file_contents=data, formatting_info=True)
    return {(sheet.name, r, c): (sheet.cell_type(r, c), sheet.cell_value(r, c), sheet.cell_xf_index(r, c))
            for sheet in book.sheets() for r in range(sheet.nrows) for c in range(sheet.row_len(r))
            if sheet.cell_type(r, c) != xlrd.XL_CELL_EMPTY}


def split(data: bytes) -> tuple[dict, dict]:
    """(the Same? cells below the header, all other cells)."""
    every = cells(data)
    same = {k[1]: v for k, v in every.items() if k[0] == "Sample Pairs" and k[2] == 0 and k[1] > 0}
    return same, {k: v for k, v in every.items() if not (k[0] == "Sample Pairs" and k[2] == 0 and k[1] > 0)}


def texts(same: dict) -> dict:
    return {row: value if kind == xlrd.XL_CELL_TEXT else None for row, (kind, value, _) in same.items()}


def pair_rows(count=6, same=(BLANK, BLANK), name=lambda r: f"NAME {r}", extra=()) -> list[list]:
    rows = [FIXED + ["PERNAME|onmFirst", "DOB|dateVal"]]
    for i in range(count):
        for member in range(2):
            row = 2 * i + member
            rows.append([same[member], i + 1, 9.5 + i, 9.5, 5000 + row, "CRM", BLANK, name(row), BLANK])
    return rows + list(extra)


def write(path: Path, rows, counts=SCORES, **options) -> Path:
    path.write_bytes(build.xls([("Sample Pairs", rows), ("Score Counts", counts)], **options))
    return path


def check_saved(source: Path, out: Path, decisions: dict, result: dict, rows="both") -> None:
    """The saved file has exactly these decisions, and nothing else is different."""
    old_same, old = split(source.read_bytes())
    new_same, new = split(out.read_bytes())
    assert new == old
    assert list(new) == list(old)                             # order too
    assert result["differences"] == [] and result["inputKept"]
    book = xlrd.open_workbook(file_contents=source.read_bytes())
    sheet = book.sheet_by_name("Sample Pairs")
    seen, expected = {}, texts(old_same)
    for row in range(1, sheet.nrows):
        value = sheet.cell_value(row, 1)
        number = str(int(value)) if isinstance(value, float) else str(value)
        first = number not in seen
        seen[number] = True
        if number in decisions:
            expected[row] = CODES[decisions[number]] if first or rows == "both" else None
    got = texts(new_same)
    assert {r: v for r, v in got.items() if v} == {r: v for r, v in expected.items() if v}
    assert all(new_same[r][2] == old_same[r][2] for r in old_same)   # each cell keeps its style
    build.check_positions(out.read_bytes())
    (stated, used), (stated2, used2) = build.text_uses(source.read_bytes()), build.text_uses(out.read_bytes())
    assert stated2 - stated == used2 - used


def all_turns(count: int, shift=0) -> dict:
    return {str(i + 1): TURNS[(i + shift) % 4] for i in range(count)}


# ---------------------------------------------------------------- reading


@needs_node
def test_defaults_are_the_confirmed_codes_on_both_rows():
    got = node("return { codes: P.SAME_CODES, rows: P.WRITE_ROWS, fixed: P.FIXED_COLUMNS };")
    assert got == {"codes": {"yes": "Yes", "no": "No", "maybe": "Maybe"}, "rows": "both", "fixed": FIXED}


@needs_node
@pytest.mark.parametrize("path", ALL_FIXTURES, ids=lambda p: p.stem)
def test_open_reads_what_a_second_reader_reads(path):
    got = open_file(path)
    book = xlrd.open_workbook(path)
    sheet, counts = book.sheet_by_name("Sample Pairs"), book.sheet_by_name("Score Counts")
    header = sheet.row_values(0)
    assert header[:7] == FIXED
    assert [a["name"] for a in got["attributes"]] == header[7:]        # this batch's own columns
    assert len(got["pairs"]) == 120 == (sheet.nrows - 1) // 2
    assert [p["number"] for p in got["pairs"]] == [str(int(sheet.cell_value(r, 1))) for r in range(1, sheet.nrows, 2)]
    blank = lambda value: "" if value is None else value
    for pair in got["pairs"]:
        assert pair["score"] == sheet.cell_value(pair["members"][0]["row"], 2)
        assert pair["original"] == sheet.cell_value(pair["members"][0]["row"], 3)
        assert pair["problem"] is None
        for member in pair["members"]:
            row = member["row"]
            assert [blank(v) for v in member["values"]] == sheet.row_values(row)[7:]
            assert [blank(member[k]) for k in ("memrecno", "source", "more")] == sheet.row_values(row)[4:7]
            assert (CODES[pair["decision"]] or "") == sheet.cell_value(row, 0)
    assert got["scoreCounts"]["totalMembers"] == counts.cell_value(1, 1)
    assert [[s["score"], s["frequency"]] for s in got["scoreCounts"]["scores"]] == [
        counts.row_values(r)[:2] for r in range(3, counts.nrows)]


@needs_node
def test_fixtures_cover_undecided_decided_and_partly_decided():
    decided = [sum(1 for p in open_file(path)["pairs"] if p["decision"]) for path in ALL_FIXTURES]
    assert decided == [0, 120, 40]


@needs_node
@pytest.mark.parametrize("text, decision", [
    ("Yes", "yes"), ("yes", "yes"), ("  YES ", "yes"), ("No", "no"), ("NO  ", "no"), ("maybe", "maybe"),
    (" Maybe", "maybe"), ("   ", None),
])
def test_codes_are_read_without_case_or_outer_spaces(tmp_path, text, decision):
    pair = open_file(write(tmp_path / "a.xls", pair_rows(1, same=(text, text))))["pairs"][0]
    assert (pair["decision"], pair["problem"]) == (decision, None)


@needs_node
@pytest.mark.parametrize("same, decision, problem", [
    (("Yes", "yes "), "yes", None),
    (("Yes", BLANK), "yes", None),                            # written on the first row only
    (("Yes", None), "yes", None),                             # the second row has no cell at all
    (("Yes", "No"), None, "rows-differ"),
    ((BLANK, "Yes"), None, "second-row-only"),
    (("Y", "Y"), None, "other-text"),
    (("Yes", "Perhaps"), None, "other-text"),
    ((1, 1), None, "other-text"),
    ((True, True), None, "other-text"),
    ((Formula("Yes"), Formula("Yes")), None, "other-text"),
])
def test_rows_that_give_no_clear_answer_count_as_undecided(tmp_path, same, decision, problem):
    pair = open_file(write(tmp_path / "a.xls", pair_rows(1, same=same)))["pairs"][0]
    assert (pair["decision"], pair["problem"]) == (decision, problem)


@needs_node
def test_header_and_sheet_names_are_matched_without_case_or_outer_spaces(tmp_path):
    rows = pair_rows(2)
    rows[0][:3] = [" same? ", "PAIR NUMBER", "score "]
    path = tmp_path / "a.xls"
    path.write_bytes(build.xls([("sample pairs", rows), ("SCORE COUNTS", SCORES)]))
    assert len(open_file(path)["pairs"]) == 2


@needs_node
def test_pair_rows_need_not_be_next_to_each_other_and_empty_rows_are_skipped(tmp_path):
    rows = pair_rows(3)
    mixed = [rows[0], rows[1], rows[3], [], rows[2], rows[4], [BLANK] * 9, rows[5], rows[6]]
    source = write(tmp_path / "a.xls", mixed)
    assert [[m["row"] for m in p["members"]] for p in open_file(source)["pairs"]] == [[1, 4], [2, 5], [7, 8]]
    result = save(source, {"1": "yes", "2": "no"}, tmp_path / "b.xls")
    check_saved(source, tmp_path / "b.xls", {"1": "yes", "2": "no"}, result)


@needs_node
def test_customer_values_cannot_be_changed_in_the_opened_data():
    got = node("""
"use strict";
const file = P.open(read(args[0])), member = file.pairs[0].members[0], before = JSON.stringify(file.pairs);
const tries = [() => { member.values[0] = "X"; }, () => { member.memrecno = 1; }, () => { member.values.push("X"); },
               () => { file.pairs[0].score = 1; }];
const stopped = tries.map((t) => { try { t(); } catch (e) { return e.name; } return "no error"; });
return { stopped, same: JSON.stringify(file.pairs) === before };
""", str(UNDECIDED))
    assert got == {"stopped": ["TypeError"] * 4, "same": True}


@needs_node
def test_a_score_counts_sheet_in_another_layout_does_not_stop_the_review(tmp_path):
    source = write(tmp_path / "a.xls", pair_rows(2), counts=[["Something else"], [1, 2, 3]])
    assert open_file(source)["scoreCounts"] is None
    result = save(source, {"1": "yes"}, tmp_path / "b.xls")
    check_saved(source, tmp_path / "b.xls", {"1": "yes"}, result)


# ---------------------------------------------------------------- saving


@needs_node
@pytest.mark.parametrize("path", ALL_FIXTURES, ids=lambda p: p.stem)
def test_open_and_save_without_decisions_gives_the_same_bytes(tmp_path, path):
    result = save(path, {}, tmp_path / "out.xls")
    assert result["cells"] == 0
    assert (tmp_path / "out.xls").read_bytes() == path.read_bytes()


@needs_node
def test_saving_the_decisions_a_file_already_has_gives_the_same_bytes(tmp_path):
    decided = {p["number"]: p["decision"] for p in open_file(REVIEWED)["pairs"]}
    assert save(REVIEWED, decided, tmp_path / "out.xls")["cells"] == 0
    assert (tmp_path / "out.xls").read_bytes() == REVIEWED.read_bytes()


@needs_node
@pytest.mark.parametrize("rows", ["both", "first"])
@pytest.mark.parametrize("path", ALL_FIXTURES, ids=lambda p: p.stem)
def test_only_same_cells_change(tmp_path, path, rows):
    decisions = all_turns(120)
    result = save(path, decisions, tmp_path / "out.xls", writeRows=rows)
    assert result["cells"] > 0
    check_saved(path, tmp_path / "out.xls", decisions, result, rows)
    again = {p["number"]: p["decision"] for p in open_file(tmp_path / "out.xls")["pairs"]}
    assert again == decisions


@needs_node
def test_one_decision_changes_two_cells_and_the_others_stay(tmp_path):
    result = save(OTHER_COLUMNS, {"77": "maybe"}, tmp_path / "out.xls")
    assert result["cells"] == 2
    check_saved(OTHER_COLUMNS, tmp_path / "out.xls", {"77": "maybe"}, result)


@needs_node
def test_setting_everything_back_to_undecided_leaves_no_code(tmp_path):
    undecided = {str(i + 1): None for i in range(120)}
    result = save(REVIEWED, undecided, tmp_path / "out.xls")
    assert result["cells"] == 240
    check_saved(REVIEWED, tmp_path / "out.xls", undecided, result)
    assert {kind for kind, _, _ in split((tmp_path / "out.xls").read_bytes())[0].values()} == {xlrd.XL_CELL_BLANK}


@needs_node
def test_many_saves_in_a_row_do_not_add_up_to_other_changes(tmp_path):
    source = UNDECIDED
    for turn in range(4):
        out = tmp_path / f"{turn}.xls"
        result = save(source, all_turns(120, turn), out)
        check_saved(source, out, all_turns(120, turn), result)
        source = out
    assert split(source.read_bytes())[1] == split(UNDECIDED.read_bytes())[1]
    assert len(source.read_bytes()) == len((tmp_path / "0.xls").read_bytes())   # the codes are stored once


@needs_node
def test_unclear_rows_stay_as_they_are_until_that_pair_is_decided(tmp_path):
    rows = pair_rows(3)
    rows[1][0], rows[2][0], rows[4][0] = "Yes", "No", " yes "
    source = write(tmp_path / "a.xls", rows)
    first = save(source, {"3": "no"}, tmp_path / "b.xls")
    check_saved(source, tmp_path / "b.xls", {"3": "no"}, first)
    assert texts(split((tmp_path / "b.xls").read_bytes())[0]) == {
        1: "Yes", 2: "No", 3: None, 4: " yes ", 5: "No", 6: "No"}
    save(tmp_path / "b.xls", {"1": "maybe", "2": "yes"}, tmp_path / "c.xls")
    assert texts(split((tmp_path / "c.xls").read_bytes())[0]) == {
        1: "Maybe", 2: "Maybe", 3: "Yes", 4: "Yes", 5: "No", 6: "No"}


@needs_node
def test_the_codes_can_be_configured(tmp_path):
    codes = {"yes": "Match", "no": "\u0928\u0939\u0940\u0902", "maybe": "?"}
    source = write(tmp_path / "a.xls", pair_rows(3))
    result = save(source, {"1": "yes", "2": "no", "3": "maybe"}, tmp_path / "b.xls", codes=codes)
    assert result["differences"] == []
    same, others = split((tmp_path / "b.xls").read_bytes())
    assert list(texts(same).values()) == ["Match", "Match", codes["no"], codes["no"], "?", "?"]
    assert others == split(source.read_bytes())[1]
    assert [p["decision"] for p in open_file(tmp_path / "b.xls", codes=codes)["pairs"]] == ["yes", "no", "maybe"]


@needs_node
@pytest.mark.parametrize("decisions", [{"999": "yes"}, {"1": "Yes"}, {"1": "delete"}, {"1": ""}, {"PERNAME|onmFirst": "yes"}])
def test_an_unknown_pair_or_decision_is_refused(tmp_path, decisions):
    got = node("return P.save(read(args[0]), new Map(args[1]));", str(UNDECIDED), [list(i) for i in decisions.items()])
    assert got["code"] == "decision"


# ---------------------------------------------------------------- layouts


def same_missing():
    rows = pair_rows(5, same=(None, None))
    rows[3][0] = BLANK
    return rows


def only_inline():
    return [[Inline(v) if type(v) is str else v for v in row] for row in pair_rows(5)]


LAYOUTS = {
    "rows and stored positions": (lambda: pair_rows(70), {}),
    "no row records, no stored positions": (lambda: pair_rows(70), {"row_records": False, "positions": False}),
    "blank cells stored as one run": (lambda: pair_rows(40, same=(BLANK, BLANK)), {"join_blanks": True}),
    "empty attributes stored as one run": (
        lambda: [r if i == 0 else [BLANK, i // 2 + i % 2, *([BLANK] * 7)] for i, r in enumerate(pair_rows(5))],
        {"join_blanks": True}),
    "no Same? cells at all": (same_missing, {}),
    "no Same? cells, no row records": (same_missing, {"row_records": False, "positions": False}),
    "text stored in the cells": (only_inline, {"inline_counts": True}),
    "under 4 KB": (lambda: pair_rows(2), {"pad_to": 0}),
    "names in other scripts": (lambda: pair_rows(40, name=lambda r: f"\u0930\u093e\u092e \u0b95\u0bc1\u0bae\u0bbe\u0bb0\u0bcd {r}"), {}),
    "long texts over several records": (lambda: pair_rows(60, name=lambda r: f"{r} " + "LONG NAME " * 30), {}),
    "long texts in other scripts": (lambda: pair_rows(60, name=lambda r: f"{r} " + "\u0930\u093e\u092e " * 60), {}),
}


@needs_node
@pytest.mark.parametrize("name", LAYOUTS)
def test_layouts_other_programs_write(tmp_path, name):
    make, options = LAYOUTS[name]
    options = dict(options)
    counts = [[Inline(v) if type(v) is str else v for v in r] for r in SCORES] if options.pop("inline_counts", 0) else SCORES
    source = write(tmp_path / "a.xls", make(), counts=counts, **options)
    if name == "under 4 KB":
        assert len(build.stream_of(source.read_bytes())) < 4096
    build.check_positions(source.read_bytes())                # the made file itself is right
    count = (len(make()) - 1) // 2
    assert save(source, {}, tmp_path / "none.xls")["cells"] == 0
    assert (tmp_path / "none.xls").read_bytes() == source.read_bytes()
    result = save(source, all_turns(count), tmp_path / "b.xls")
    check_saved(source, tmp_path / "b.xls", all_turns(count), result)
    result = save(tmp_path / "b.xls", all_turns(count, 1), tmp_path / "c.xls")
    check_saved(tmp_path / "b.xls", tmp_path / "c.xls", all_turns(count, 1), result)


@needs_node
def test_a_formatted_yes_elsewhere_is_not_reused_for_same(tmp_path):
    source = write(tmp_path / "a.xls", pair_rows(3), extra_texts=[Rich("Yes"), Rich("No"), "Maybe"])
    result = save(source, {"1": "yes", "2": "no", "3": "maybe"}, tmp_path / "b.xls")
    check_saved(source, tmp_path / "b.xls", {"1": "yes", "2": "no", "3": "maybe"}, result)
    book = xlrd.open_workbook(tmp_path / "b.xls", formatting_info=True)
    assert book.sheet_by_index(0).rich_text_runlist_map == {}
    assert build.check_positions((tmp_path / "b.xls").read_bytes())["texts"] > 0


@needs_node
@pytest.mark.parametrize("texts_before", range(24, 33))
def test_text_index_is_right_at_every_step(tmp_path, texts_before):
    """The quick index has one entry per 8 texts; the added codes can start a new one."""
    source = write(tmp_path / "a.xls", pair_rows(4), extra_texts=[f"T{i}" for i in range(texts_before)], bucket=8)
    before = build.check_positions(source.read_bytes())["texts"]
    result = save(source, all_turns(4), tmp_path / "b.xls")
    check_saved(source, tmp_path / "b.xls", all_turns(4), result)
    assert build.check_positions(tmp_path.joinpath("b.xls").read_bytes())["texts"] - before in (0, 1)


@needs_node
@pytest.mark.parametrize("left", [0, 1, 4, 5, 6, 7, 10, 11, 12, 19, 20])
def test_codes_that_do_not_fit_in_the_last_text_record(tmp_path, left):
    """`left` bytes are free in the text record; Yes needs 6, No 5, Maybe 8."""
    def table(size):
        return build.xls([("Sample Pairs", pair_rows(4)), ("Score Counts", SCORES)], extra_texts=["x" * size])

    def last_text_record(data):
        stream, at, size = build.stream_of(data), 0, None
        while at + 4 <= len(stream) and stream[at:at + 4] != b"\0\0\0\0":
            kind, length = struct.unpack_from("<HH", stream, at)
            size = length if kind in (0xFC, 0x3C) else size
            at += 4 + length
        return size

    size = 7000 + build.LIMIT - left - last_text_record(table(7000))
    source = tmp_path / "a.xls"
    source.write_bytes(table(size))
    assert last_text_record(source.read_bytes()) == build.LIMIT - left
    result = save(source, all_turns(4), tmp_path / "b.xls")
    check_saved(source, tmp_path / "b.xls", all_turns(4), result)


@needs_node
@pytest.mark.parametrize("tables", [1, 109, 110, 236])
def test_files_whose_sector_tables_are_full(tmp_path, tables):
    """One table lists 64 KB. The header holds 109 of them (about 7 MB), then further lists of 127 follow."""
    def make(big, filler):
        stream = build.workbook([("Sample Pairs", pair_rows(20)), ("Score Counts", SCORES)], extra_texts=["x" * filler])
        return build.container([("Workbook", stream), ("Other", b"\x07" * big)]), len(stream)

    _, length = make(5000, 3000)
    filler = 3000 + (-length % 512)                           # the workbook fills its last sector exactly
    sectors = lambda data: len(data) // 512 - 1
    big = 5000 if tables == 1 else 512 * 128 * tables - 200_000
    for _ in range(4):
        data, length = make(big, filler)
        big += 512 * (128 * tables - sectors(data))
    assert length % 512 == 0 and sectors(data) == 128 * tables
    source = tmp_path / "a.xls"
    source.write_bytes(data)
    assert struct.unpack_from("<I", data, 44)[0] == tables
    result = save(source, all_turns(20), tmp_path / "b.xls")
    check_saved(source, tmp_path / "b.xls", all_turns(20), result)
    after = (tmp_path / "b.xls").read_bytes()
    assert struct.unpack_from("<I", after, 44)[0] == tables + 1
    lists = -(-max(0, tables + 1 - 109) // 127)               # further lists: 0, 1, 1, 2
    assert struct.unpack_from("<I", after, 72)[0] == lists
    assert len(after) // 512 - 1 > 128 * tables


# ---------------------------------------------------------------- files that are refused


def change(rows, row, col, value):
    rows[row][col] = value
    return rows


def without_column(rows, col):
    return [row[:col] + row[col + 1:] for row in rows]


REFUSED = {
    "xlsx": (lambda: b"PK\x03\x04" + b"\0" * 2000, "not-xls", "MDM uses the older .xls format"),
    "HTML named .xls": (lambda: b"<html><table>" + b" " * 2000, "not-xls", "not an Excel .xls file"),
    "empty file": (lambda: b"", "not-xls", "not an Excel .xls file"),
    "Word file": (lambda: build.container([("WordDocument", b"x" * 5000)]), "not-xls", "not an Excel workbook"),
    "Excel 95": (lambda: build.container([("Book", b"x" * 5000)]), "not-xls", "Excel 97-2003"),
    "older workbook version": (lambda: build.xls([("Sample Pairs", pair_rows()), ("Score Counts", SCORES)], version=0x0500),
                               "not-xls", "Excel 97-2003"),
    "password": (lambda: build.xls([("Sample Pairs", pair_rows()), ("Score Counts", SCORES)], password=True),
                 "password", "without a password"),
    "encrypted package": (lambda: build.container([("EncryptedPackage", b"x" * 5000)]), "password", "without a password"),
    "two workbooks in one file": (
        lambda: build.xls([("Sample Pairs", pair_rows()), ("Score Counts", SCORES)], others=[("Book", b"x" * 5000)]),
        "unsupported", "second copy"),
    "no Sample Pairs": (lambda: build.xls([("Sheet1", pair_rows()), ("Score Counts", SCORES)]), "layout", '"Sample Pairs" is missing'),
    "no Score Counts": (lambda: build.xls([("Sample Pairs", pair_rows())]), "layout", '"Score Counts" is missing'),
    "column missing": (lambda: build.xls([("Sample Pairs", without_column(pair_rows(), 3)), ("Score Counts", SCORES)]),
                       "layout", "Missing or in another place: Original score, memrecno, Source, Has more data?"),
    "no header": (lambda: build.xls([("Sample Pairs", pair_rows()[1:]), ("Score Counts", SCORES)]), "layout", "Same?"),
    "no pairs": (lambda: build.xls([("Sample Pairs", pair_rows(0)), ("Score Counts", SCORES)]), "layout", "no pairs"),
    "one row in a pair": (lambda: build.xls([("Sample Pairs", pair_rows()[:-1]), ("Score Counts", SCORES)]),
                          "layout", "exactly two rows. Check pair number 6."),
    "three rows in a pair": (lambda: build.xls([("Sample Pairs", change(pair_rows(), 3, 1, 1)), ("Score Counts", SCORES)]),
                             "layout", "Check pair number 1, 2."),
    "many bad pairs": (lambda: build.xls([("Sample Pairs", [pair_rows()[0]] + pair_rows(30)[1::2]), ("Score Counts", SCORES)]),
                       "layout", "1, 2, 3, 4, 5, 6, 7, 8, 9, 10 and 20 more"),
    "row without a pair number": (lambda: build.xls([("Sample Pairs", change(pair_rows(), 4, 1, BLANK)), ("Score Counts", SCORES)]),
                                  "layout", "Row 5 of"),
    "cut off": (lambda: UNDECIDED.read_bytes()[:30000], "damaged", "damaged or incomplete"),
    "cut off early": (lambda: UNDECIDED.read_bytes()[:700], "damaged", "damaged or incomplete"),
}


@needs_node
@pytest.mark.parametrize("name", REFUSED)
def test_files_that_are_refused_with_a_plain_message(tmp_path, name):
    make, code, message = REFUSED[name]
    path = tmp_path / "a.xls"
    path.write_bytes(make())
    got = open_file(path)
    assert got.get("code") == code, got.get("message")
    assert message in got["message"]
    assert "NAME" not in got["message"]                       # no customer value in a message


@needs_node
def test_a_loop_in_the_sector_table_is_reported_not_followed(tmp_path):
    data = bytearray(UNDECIDED.read_bytes())
    table = 512 * (1 + struct.unpack_from("<I", data, 76)[0])
    for i in range(20):
        struct.pack_into("<I", data, table + 4 * i, 0)
    path = tmp_path / "a.xls"
    path.write_bytes(data)
    assert open_file(path)["code"] == "damaged"


@needs_node
def test_no_changed_byte_gives_a_crash_or_a_hang(tmp_path):
    """400 files with random damage: each opens, or is refused with a plain message."""
    path = write(tmp_path / "a.xls", pair_rows(8), join_blanks=True)
    got = node("""
let seed = 7;
const next = (n) => { seed = (seed * 1103515245 + 12345) % 2147483648; return Math.floor(seed / 2147483648 * n); };
const good = read(args[0]), other = [], start = Date.now();
let refused = 0;
for (let i = 0; i < 400; i++) {
  const bytes = good.slice();
  for (let k = 0; k < 1 + i % 8; k++) bytes[next(bytes.length)] = next(256);
  try { P.save(bytes, new Map([["1", "yes"]])); }
  catch (e) { if (e instanceof P.PairFileError) refused++; else other.push(e.message); }
}
return { refused, other, seconds: (Date.now() - start) / 1000 };
""", str(path))
    assert got["other"] == [] and got["refused"] > 0 and got["seconds"] < 60


@needs_node
def test_a_formula_in_same_is_kept_and_cannot_be_overwritten(tmp_path):
    rows = pair_rows(2)
    rows[1][0] = Formula("Yes")
    source = write(tmp_path / "a.xls", rows)
    result = save(source, {"2": "no"}, tmp_path / "b.xls")
    check_saved(source, tmp_path / "b.xls", {"2": "no"}, result)
    got = node('return P.save(read(args[0]), new Map([["1", "no"]]));', str(source))
    assert got["code"] == "unsupported" and "row 2" in got["message"]


# ---------------------------------------------------------------- the check before saving


@needs_node
def test_differences_finds_each_kind_of_other_change(tmp_path):
    base = pair_rows(4)
    make = lambda rows, counts=SCORES, **kw: build.xls([("Sample Pairs", rows), ("Score Counts", counts)], **kw)
    edit = lambda r, c, v: change([list(row) for row in base], r, c, v)
    changed = {
        "name": make(edit(3, 7, "OTHER")), "score": make(edit(3, 2, 1)), "number as text": make(edit(3, 1, "2")),
        "frequency": make(base, change([list(r) for r in SCORES], 3, 1, 121)),
        "style": make(base, style=lambda row, col: 17 if (row, col) == (3, 7) else 15 + (col == 0)),
        "properties": make(base, others=[("\x05SummaryInformation", b"other" * 30)]),
        "header": make(edit(0, 0, "Same")), "extra row": make(base + [base[-1]]),
        "same only": make(edit(3, 0, "Yes")),
    }
    (tmp_path / "base.xls").write_bytes(make(base))
    for name, data in changed.items():
        (tmp_path / f"{name}.xls").write_bytes(data)
    got = node("""
return Object.fromEntries(args[1].map((n) => [n, P.differences(read(args[0] + "/base.xls"), read(args[0] + "/" + n + ".xls"))]));
""", str(tmp_path), list(changed))
    assert '"Sample Pairs" H4' in got["name"]
    assert '"Sample Pairs" C4' in got["score"]
    assert '"Sample Pairs" B4' in got["number as text"]
    assert '"Score Counts" B4' in got["frequency"]
    assert got["style"] == ['"Sample Pairs" H4']
    assert got["properties"] == ["the file properties"]
    assert '"Sample Pairs" A1' in got["header"]
    assert '"Sample Pairs" B10' in got["extra row"]
    assert '"Sample Pairs" A4' not in got["same only"]
    assert "OTHER" not in json.dumps(got)                     # places only, never values


@needs_node
def test_same_values_sees_every_changed_cell_and_nothing_else(tmp_path):
    """Excel writes the user name into a file just by opening it. That must not count as a change."""
    base = pair_rows(4)
    make = lambda rows, counts=SCORES, **kw: build.xls([("Sample Pairs", rows), ("Score Counts", counts)], **kw)
    edit = lambda r, c, v: change([list(row) for row in base], r, c, v)
    files = {
        "itself": make(base),
        "style": make(base, style=lambda row, col: 17 if (row, col) == (3, 7) else 15 + (col == 0)),
        "properties": make(base, others=[("\x05SummaryInformation", b"other" * 30)]),
        "same": make(edit(3, 0, "Yes")), "name": make(edit(3, 7, "OTHER")), "number as text": make(edit(3, 1, "2")),
        "frequency": make(base, change([list(r) for r in SCORES], 3, 1, 121)), "extra row": make(base + [base[-1]]),
        "sheet name": build.xls([("Sample Pairs", base), ("Score Count", SCORES)]),
    }
    for name, data in files.items():
        (tmp_path / f"{name}.xls").write_bytes(data)
    got = node("""
const names = args[1], first = read(args[0] + "/itself.xls");
const out = Object.fromEntries(names.map((n) => [n, P.sameValues(first, read(args[0] + "/" + n + ".xls"))]));
const opened = read(args[2]), before = opened.slice();
const at = opened.findIndex((b, i) => b === 0x5C && opened[i + 1] === 0 && opened[i + 2] === 0x70 && opened[i + 3] === 0);
for (let i = 0; i < 16; i++) opened[at + 7 + i] ^= 1;
out["opened in Excel"] = at > 0 && P.sameValues(before, opened);
return out;
""", str(tmp_path), list(files), str(UNDECIDED))
    assert {name for name, same in got.items() if same} == {"itself", "style", "properties", "opened in Excel"}


@needs_node
def test_a_save_that_would_change_another_cell_is_stopped(tmp_path):
    """Breaks the writer on purpose: it numbers a text wrongly, so a check must stop the save."""
    source = MODULE.read_text(encoding="utf-8")
    right = "p32(id, 0, ids.get(value));"
    assert source.count(right) == 1
    broken = tmp_path / "broken.js"
    for wrong in ("p32(id, 0, 0);", "p32(id, 0, ids.get(value)); head[0] ^= 2;", "p32(id, 0, ids.get(value)); head[2] = 7;"):
        broken.write_text(source.replace(right, wrong), encoding="utf-8")
        got = node("""
const B = require(args[1]);
try { B.save(read(args[0]), new Map([["1", "yes"]])); } catch (e) { return { code: e.code, message: e.message }; }
return { code: "saved" };
""", str(UNDECIDED), str(broken))
        assert got["code"] == "check-failed", wrong


def test_module_is_ascii_and_uses_no_storage_or_network():
    source = MODULE.read_bytes()
    assert source.isascii()
    for word in (b"localStorage", b"sessionStorage", b"indexedDB", b"fetch(", b"XMLHttpRequest", b"sendBeacon", b"console."):
        assert word not in source


# ---------------------------------------------------------------- the command-line tool


def tool(*args) -> subprocess.CompletedProcess:
    return subprocess.run([NODE, str(TOOL), *map(str, args)], capture_output=True, text=True, encoding="utf-8", timeout=120)


def customer_values(path) -> set[str]:
    sheet = xlrd.open_workbook(path).sheet_by_name("Sample Pairs")
    return {str(sheet.cell_value(r, c)) for r in range(1, sheet.nrows) for c in range(7, sheet.ncols)
            if len(str(sheet.cell_value(r, c))) > 4}


@needs_node
def test_tool_check_prints_counts_and_no_values(tmp_path):
    path = shutil.copy(OTHER_COLUMNS, tmp_path / "batch.xls")
    done = tool("check", path)
    assert done.returncode == 0, done.stderr
    assert "Pairs: 120" in done.stdout and "undecided 80" in done.stdout
    assert "Save without decisions: identical, byte for byte" in done.stdout
    assert "Trial save in memory: 240 Same? cells changed, nothing else changed" in done.stdout
    assert not [v for v in customer_values(path) if v in done.stdout]
    assert [p.name for p in tmp_path.iterdir()] == ["batch.xls"]
    assert Path(path).read_bytes() == OTHER_COLUMNS.read_bytes()


@needs_node
def test_tool_set_saves_a_copy(tmp_path):
    copy = tmp_path / "copy.xls"
    done = tool("set", UNDECIDED, copy, "1=Yes", "2=no", "3=Maybe", "4=blank")
    assert done.returncode == 0, done.stderr
    assert "Same? cells changed: 6. Nothing else changed" in done.stdout
    assert "Yes 1, No 1, Maybe 1, undecided 117" in done.stdout
    same, others = split(copy.read_bytes())
    assert [texts(same)[r] for r in range(1, 9)] == ["Yes", "Yes", "No", "No", "Maybe", "Maybe", None, None]
    assert others == split(UNDECIDED.read_bytes())[1]


@needs_node
def test_tool_set_on_the_first_row_only_and_without_decisions(tmp_path):
    done = tool("set", UNDECIDED, tmp_path / "first.xls", "1=Yes", "--rows", "first")
    assert done.returncode == 0 and "Same? cells changed: 1." in done.stdout
    done = tool("set", UNDECIDED, tmp_path / "none.xls")
    assert done.returncode == 0 and "identical to the original, byte for byte" in done.stdout
    assert (tmp_path / "none.xls").read_bytes() == UNDECIDED.read_bytes()


@needs_node
@pytest.mark.parametrize("args, message", [
    (["set", "IN", "IN", "1=Yes"], "already exists"),
    (["set", "IN", "TAKEN", "1=Yes"], "already exists"),
    (["set", "IN", "NEW", "1=Sure"], "Not understood: 1=Sure"),
    (["set", "IN", "NEW", "1=Yes", "1=No"], "given twice"),
    (["set", "IN", "NEW", "500=Yes"], "Pair number 500 is not in this file"),
    (["set", "IN", "NEW", "1=Yes", "--rows", "second"], "--rows must be"),
    (["set", "IN", "NEWCSV", "1=Yes"], "ending in .xls"),
    (["check", "MISSING"], "File not found"),
    (["check"], "node tools/pair_file.js check"),
    ([], "node tools/pair_file.js check"),
])
def test_tool_stops_with_a_plain_message_and_writes_nothing(tmp_path, args, message):
    names = {"IN": "in.xls", "TAKEN": "taken.xls", "NEW": "new.xls", "NEWCSV": "new.csv", "MISSING": "missing.xls"}
    shutil.copy(UNDECIDED, tmp_path / "in.xls")
    (tmp_path / "taken.xls").write_bytes(b"keep me")
    done = tool(*[str(tmp_path / names[a]) if a in names else a for a in args])
    assert done.returncode == 1 and message in done.stderr and "    at " not in done.stderr
    assert sorted(p.name for p in tmp_path.iterdir()) == ["in.xls", "taken.xls"]
    assert (tmp_path / "in.xls").read_bytes() == UNDECIDED.read_bytes()
    assert (tmp_path / "taken.xls").read_bytes() == b"keep me"
