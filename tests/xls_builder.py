"""Builds small BIFF8 .xls files byte by byte, for the Sample Pair Manager tests.

xlwt covers the normal case (tests/fixtures/pair_review_*.xls). This builder
covers layouts that need exact control: a text split over records, other
scripts, runs of blank cells, missing cells, a workbook under 4 KB, and files
over 7 MB. It also writes the stored positions (INDEX, DBCELL, EXTSST), and
check_positions() verifies them. It is separate from the app's own code, so a
mistake there is not repeated here. All values are made up.
"""
from __future__ import annotations

import io
import struct

FREE, END, FAT, DIFAT = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD, 0xFFFFFFFC
LIMIT = 8224                      # most data bytes in one record
BLANK = object()                  # a styled empty cell; None means no cell at all


class Inline(str):
    """Text stored in the cell itself, not in the shared text table."""


class Rich(str):
    """Text in the shared table with formatting inside it (here: one bold run)."""


class Formula(str):
    """A formula cell with this text as its result."""


def rec(kind: int, data: bytes = b"") -> bytes:
    assert len(data) <= LIMIT
    return struct.pack("<HH", kind, len(data)) + data


def encode(text: str) -> tuple[int, bytes]:
    try:
        return 0, text.encode("latin-1")
    except UnicodeEncodeError:
        return 1, text.encode("utf-16-le")


def text_table(texts: list[str], uses: int) -> tuple[bytes, list[tuple[int, int]]]:
    """SST and CONTINUE records, and where each text starts."""
    records, places = [bytearray(struct.pack("<II", uses, len(texts)))], []
    done = 0
    for text in texts:
        wide, body = encode(text)
        rich = isinstance(text, Rich)
        if len(records[-1]) + 6 > LIMIT:                      # the text's header may not be split
            done += 4 + len(records[-1])
            records.append(bytearray())
        places.append((done + 4 + len(records[-1]), 4 + len(records[-1])))
        records[-1] += struct.pack("<HB", len(body) // (1 + wide), wide | 8 * rich) + b"\x01\x00" * rich
        while body:
            room = LIMIT - len(records[-1])
            room -= room % (1 + wide)
            records[-1] += body[:room]
            body = body[room:]
            if body:                                          # runs on, with its width repeated
                done += 4 + len(records[-1])
                records.append(bytearray([wide]))
        records[-1] += struct.pack("<HH", 0, 1) * rich
    out = b"".join(rec(0xFC if i == 0 else 0x3C, bytes(r)) for i, r in enumerate(records))
    return out, places


def cells_of(row: int, values: list, ids: dict[str, int], join_blanks: bool, style) -> list[bytes]:
    out, col = [], 0
    while col < len(values):
        value, head = values[col], struct.pack("<HHH", row, col, style(row, col))
        run = col
        while run < len(values) and values[run] is BLANK:
            run += 1
        if join_blanks and run - col > 1:
            out.append(rec(0xBE, struct.pack("<HH", row, col)
                           + b"".join(struct.pack("<H", style(row, c)) for c in range(col, run))
                           + struct.pack("<H", run - 1)))
            col = run
            continue
        if value is BLANK:
            out.append(rec(0x201, head))
        elif isinstance(value, bool):
            out.append(rec(0x205, head + bytes([value, 0])))
        elif isinstance(value, int) and abs(value) < 1 << 29:
            out.append(rec(0x27E, head + struct.pack("<i", value << 2 | 2)))
        elif isinstance(value, (int, float)):
            out.append(rec(0x203, head + struct.pack("<d", value)))
        elif isinstance(value, Formula):
            out.append(rec(0x06, head + b"\0\0\0\0\0\0\xff\xff" + struct.pack("<HI", 0, 0)
                           + struct.pack("<H", 3) + b"\x17\x00\x00"))
            wide, body = encode(value)
            out.append(rec(0x207, struct.pack("<HB", len(value), wide) + body))
        elif isinstance(value, Inline):
            wide, body = encode(value)
            out.append(rec(0x204, head + struct.pack("<HB", len(value), wide) + body))
        elif value is not None:
            out.append(rec(0xFD, head + struct.pack("<I", ids[value])))
        col += 1
    return out


def workbook(sheets: list[tuple[str, list[list]]], *, join_blanks=False, positions=True, row_records=True,
             bucket=8, extra_texts=(), password=False, version=0x0600, style=lambda row, col: 15 + (col == 0)) -> bytes:
    """The Workbook stream: globals, then one substream per (name, rows)."""
    texts, uses = {}, 0
    for text in extra_texts:
        texts.setdefault(text, len(texts))
    for _, rows in sheets:
        for value in (v for row in rows for v in row):
            if type(value) is str:
                texts.setdefault(value, len(texts))
                uses += 1

    bof = lambda kind: rec(0x809, struct.pack("<HHHHII", version, kind, 0x0DBB, 0x07CC, 0, 6))
    font = rec(0x31, struct.pack("<HHHHHBBBB", 200, 0, 0x7FFF, 400, 0, 0, 0, 0, 0) + b"\x05\x00Arial")
    xf = lambda flags: rec(0xE0, struct.pack("<HHHBBBBIIH", 0, 0, flags, 0x20, 0, 0, 0, 0, 0, 0x20C0))
    head = bof(5) + (rec(0x2F, b"\0" * 6) if password else b"") + rec(0x42, struct.pack("<H", 1200))
    head += rec(0x3D, struct.pack("<HHHHHHHHH", 0, 0, 12000, 9000, 0x38, 0, 0, 1, 600))
    head += font * 4 + xf(0xFFF5) * 15 + xf(1) * 3 + rec(0x293, b"\x00\x80\x00\xff")
    names = []
    for name, _ in sheets:
        wide, body = encode(name)
        names.append(struct.pack("<HBB", 0, len(name), wide) + body)
    sheet_list = sum(8 + len(n) for n in names)
    table, places = text_table(list(texts), uses) if texts else (b"", [])
    table_at = len(head) + sheet_list
    quick = b""
    if texts and positions:
        quick = rec(0xFF, struct.pack("<H", bucket) + b"".join(
            struct.pack("<IHH", table_at + at, inside, 0) for at, inside in places[::bucket]))
    start = table_at + len(table) + len(quick) + 4

    bodies, starts = [], []
    for _, rows in sheets:
        starts.append(start)
        blocks = [range(i, min(i + 32, len(rows))) for i in range(0, len(rows), 32)]
        width = max((len(r) for r in rows), default=0)
        opening = bof(0x10)
        index_size = 4 + 16 + 4 * len(blocks) if positions else 0
        after = rec(0x55, struct.pack("<H", 8)) + rec(0x200, struct.pack("<IIHHH", 0, len(rows), 0, width, 0))
        body, stops = bytearray(), []
        base = start + len(opening) + index_size + len(after)
        for block in blocks:
            begin = len(body)
            made = {r: cells_of(r, rows[r], texts, join_blanks, style) for r in block}
            if row_records:
                for r in block:
                    used = [c for c, v in enumerate(rows[r]) if v is not None]
                    first, last = (used[0], used[-1] + 1) if used else (0, 0)
                    body += rec(0x208, struct.pack("<HHHHHHI", r, first, last, 0xFF, 0, 0, 0x000F0100))
            offsets, here = [], begin + 20
            for r in block:
                offsets.append(len(body) - here if made[r] else 0)
                here = len(body) if made[r] else here
                body += b"".join(made[r])
            if positions:
                stops.append(base + len(body))
                body += rec(0xD7, struct.pack("<I", len(body) - begin) + struct.pack(f"<{len(offsets)}H", *offsets))
        index = rec(0x20B, struct.pack("<IIII", 0, 0, len(rows), start + len(opening) + index_size)
                    + struct.pack(f"<{len(stops)}I", *stops)) if positions else b""
        window = rec(0x23E, struct.pack("<HHHIHHI", 0x06B6, 0, 0, 0x40, 0, 0, 0))
        whole = opening + index + after + bytes(body) + window + rec(0x0A)
        bodies.append(whole)
        start += len(whole)
    boundsheets = b"".join(rec(0x85, struct.pack("<I", at) + n) for at, n in zip(starts, names))
    return head + boundsheets + table + quick + rec(0x0A) + b"".join(bodies)


def container(streams: list[tuple[str, bytes]]) -> bytes:
    """A compound file. Streams under 4,096 bytes go into the small-stream area."""
    pad = lambda data, size: data + b"\0" * (-len(data) % size)
    small = [(n, d) for n, d in streams if len(d) < 4096]
    mini, mini_fat, mini_start = b"", [], {}
    for name, data in small:
        first, count = len(mini) // 64, -(-len(data) // 64)
        mini_start[name] = first if count else END
        mini_fat += [first + i + 1 for i in range(count - 1)] + ([END] if count else [])
        mini += pad(data, 64)

    sectors, chains = [], []

    def put(data: bytes) -> int:
        first, count = len(sectors), -(-len(data) // 512)
        if not count:
            return END
        padded = pad(data, 512)
        sectors.extend(padded[i:i + 512] for i in range(0, len(padded), 512))
        chains.append(range(first, first + count))
        return first

    entry = lambda name, kind, left, right, child, at, size: (
        pad((name + "\0").encode("utf-16-le"), 64)
        + struct.pack("<HBBIII", 2 * len(name) + 2, kind, 1, left, right, child) + b"\0" * 36
        + struct.pack("<III", at, size, 0))
    start_of = {name: put(data) for name, data in streams if len(data) >= 4096}
    root_at = put(mini)
    mini_fat += [FREE] * (-len(mini_fat) % 128)
    mini_fat_at = put(struct.pack(f"<{len(mini_fat)}I", *mini_fat))
    order = sorted(streams, key=lambda s: (len(s[0]), s[0].upper()))
    directory = entry("Root Entry", 5, FREE, FREE, 1, root_at, len(mini))
    for i, (name, data) in enumerate(order, start=1):
        directory += entry(name, 2, FREE, i + 1 if i < len(order) else FREE, FREE,
                           start_of.get(name, mini_start.get(name)), len(data))
    while len(directory) % 512:
        directory += b"\0" * 64 + struct.pack("<HBBIII", 0, 0, 0, FREE, FREE, FREE) + b"\0" * 48
    directory_at = put(directory)

    used, fats, difats = len(sectors), 0, 0
    while True:                                               # the tables also list themselves
        want = -(-(used + fats + difats) // 128)
        more = -(-max(0, want - 109) // 127)
        if (want, more) == (fats, difats):
            break
        fats, difats = want, more
    fat = [FREE] * (128 * fats)
    for chain in chains:
        for s in chain:
            fat[s] = s + 1
        fat[chain[-1]] = END
    fat_ids = list(range(used, used + fats))
    difat_ids = list(range(used + fats, used + fats + difats))
    for s in fat_ids:
        fat[s] = FAT
    for s in difat_ids:
        fat[s] = DIFAT
    packed = struct.pack(f"<{len(fat)}I", *fat)
    sectors += [packed[i:i + 512] for i in range(0, len(packed), 512)]
    for k in range(difats):
        ids = fat_ids[109 + 127 * k:109 + 127 * (k + 1)]
        ids += [FREE] * (127 - len(ids)) + [difat_ids[k + 1] if k + 1 < difats else END]
        sectors.append(struct.pack("<128I", *ids))
    in_header = (fat_ids + [FREE] * 109)[:109]
    header = (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 16
              + struct.pack("<HHHHH6xIIIIIIIIII", 0x3E, 3, 0xFFFE, 9, 6, 0, fats, directory_at, 0, 4096,
                            mini_fat_at, len(mini_fat) // 128, difat_ids[0] if difats else END, difats, in_header[0])
              + struct.pack("<108I", *in_header[1:]))
    assert len(header) == 512
    return header + b"".join(sectors)


def xls(sheets, *, others=(("\x05SummaryInformation", b"made up properties" * 10),), pad_to=4096, **options) -> bytes:
    stream = workbook(sheets, **options)
    return container([("Workbook", stream + b"\0" * max(0, pad_to - len(stream))), *others])


# ---------------------------------------------------------------- checks


def stream_of(data: bytes) -> bytes:
    """The Workbook stream, found with xlrd's own container reader."""
    from xlrd.compdoc import CompDoc

    memory, base, length = CompDoc(data, logfile=io.StringIO()).locate_named_stream("Workbook")
    return bytes(memory[base:base + length])


def check_positions(data: bytes) -> dict[str, int]:
    """Every stored position must point at the right record. Returns how many were checked."""
    stream = stream_of(data)
    records, at = {}, 0
    while at + 4 <= len(stream):
        kind, size = struct.unpack_from("<HH", stream, at)
        if kind == size == 0:
            break
        assert size <= LIMIT and at + 4 + size <= len(stream)
        records[at] = (kind, stream[at + 4:at + 4 + size])
        at += 4 + size
    seen = {"sheets": 0, "blocks": 0, "rows": 0, "texts": 0}
    order = list(records)
    cell_kinds = {0x06, 0xBD, 0xBE, 0xD6, 0xFD, 0x201, 0x203, 0x204, 0x205, 0x27E}
    first_cell, first_column, sheet_blocks = {}, {}, set()
    for at in order:                                          # first cell record of each row, per sheet
        kind, body = records[at]
        if kind == 0x809:
            sheet = at
        if kind in cell_kinds:
            row, col = struct.unpack_from("<HH", body)
            first_cell.setdefault((sheet, row), at)
            first_column.setdefault((sheet, row), col)
    for at in order:
        kind, body = records[at]
        if kind == 0x809:
            sheet = at
        elif kind == 0x208:                                   # a row states its first column
            row, col = struct.unpack_from("<HH", body)
            assert col <= first_column.get((sheet, row), col)
        elif kind == 0x85:
            assert records[struct.unpack_from("<I", body)[0]][0] == 0x809
            seen["sheets"] += 1
        elif kind == 0x20B:
            for (stop,) in struct.iter_unpack("<I", body[16:]):
                assert records[stop][0] == 0xD7
                sheet_blocks.add(stop)
        elif kind == 0xD7:
            assert not sheet_blocks or at in sheet_blocks
            here = at - struct.unpack_from("<I", body)[0]
            assert records[here][0] == 0x208
            rows, walk = [], here
            while records[walk][0] == 0x208:
                rows.append(struct.unpack_from("<H", records[walk][1])[0])
                walk += 4 + len(records[walk][1])
            here += 4 + len(records[here][1])
            for row, (step,) in zip(rows, struct.iter_unpack("<H", body[4:])):
                here += step
                if (sheet, row) in first_cell:
                    assert here == first_cell[sheet, row], (row, here, first_cell[sheet, row])
                    seen["rows"] += 1
            seen["blocks"] += 1
        elif kind == 0xFF:
            tables = [a for a in order if records[a][0] in (0xFC, 0x3C)]
            per = struct.unpack_from("<H", body)[0]
            starts = _text_starts(records, tables)
            entries = list(struct.iter_unpack("<IHH", body[2:]))
            assert len(entries) == -(-len(starts) // per)
            for i, (where, inside, _) in enumerate(entries):
                assert (where, inside) == starts[i * per]
                seen["texts"] += 1
    return seen


def text_uses(data: bytes) -> tuple[int, int]:
    """(uses of shared texts the file states, cells that really use one)."""
    stream, at, stated, used = stream_of(data), 0, 0, 0
    while at + 4 <= len(stream) and stream[at:at + 4] != b"\0\0\0\0":
        kind, size = struct.unpack_from("<HH", stream, at)
        stated = struct.unpack_from("<I", stream, at + 4)[0] if kind == 0xFC else stated
        used += kind == 0xFD
        at += 4 + size
    return stated, used


def _text_starts(records, tables) -> list[tuple[int, int]]:
    """Where each text of the shared table starts: (in the stream, in its record)."""
    parts = [records[a][1] for a in tables]
    count, part, at, out = struct.unpack_from("<I", parts[0], 4)[0], 0, 8, []
    for _ in range(count):
        if at >= len(parts[part]):
            part, at = part + 1, 0
        out.append((tables[part] + 4 + at, 4 + at))
        length, flags = struct.unpack_from("<HB", parts[part], at)
        at += 3
        runs = struct.unpack_from("<H", parts[part], at)[0] if flags & 8 else 0
        at += 2 if flags & 8 else 0
        left = length
        while left:
            if at >= len(parts[part]):
                part, at = part + 1, 1
                flags = parts[part][0]
            step = min(left, (len(parts[part]) - at) // (1 + (flags & 1)))
            at += step * (1 + (flags & 1))
            left -= step
        at += 4 * runs
    return out
