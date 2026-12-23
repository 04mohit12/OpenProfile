/*
 * Sample Pair Manager: reads an MDM pair file (.xls, BIFF8) and saves decisions into it.
 *
 * Saving edits the original bytes. Only the Same? cells change, plus the few
 * internal records that must follow (text table, stored positions). No new
 * workbook is built. Every save is read back and compared before it is returned.
 *
 * The writer takes decisions by pair number and nothing else, so there is no
 * way to change a customer value through it.
 *
 * Runs in the browser and in Node. No storage, no network.
 */
(function (root) {
  "use strict";

  // Written exactly like this. Reading ignores case and spaces around the text.
  const SAME_CODES = { yes: "Yes", no: "No", maybe: "Maybe" };   // blank = undecided
  const WRITE_ROWS = "both";                                     // or "first"

  const PAIR_SHEET = "Sample Pairs";
  const COUNT_SHEET = "Score Counts";
  const FIXED_COLUMNS = ["Same?", "Pair number", "Score", "Original score", "memrecno", "Source", "Has more data?"];
  const SAME = 0, NUMBER = 1, SCORE = 2, ORIGINAL = 3, MEMRECNO = 4, SOURCE = 5, MORE = 6;
  const LISTED = 10;                                             // pair numbers named in a message

  class PairFileError extends Error {
    constructor(code, message) {
      super(message);
      this.name = "PairFileError";
      this.code = code;
    }
  }
  const refuse = (code, message) => { throw new PairFileError(code, message); };
  const damaged = () => refuse("damaged", "This .xls file is damaged or incomplete. Nothing was changed.");
  const unsupported = (what) => refuse("unsupported",
    `This file has ${what}, which Sample Pair Manager cannot save safely. Nothing was changed.`);

  // ---------------------------------------------------------------- bytes

  const u16 = (b, i) => b[i] | (b[i + 1] << 8);
  const u32 = (b, i) => (b[i] | (b[i + 1] << 8) | (b[i + 2] << 16) | (b[i + 3] << 24)) >>> 0;
  const p16 = (b, i, v) => { b[i] = v & 255; b[i + 1] = (v >>> 8) & 255; };
  const p32 = (b, i, v) => { p16(b, i, v & 65535); p16(b, i + 2, v >>> 16); };
  const f64 = (b, i) => new DataView(b.buffer, b.byteOffset + i, 8).getFloat64(0, true);

  function join(parts) {
    const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
    let at = 0;
    for (const part of parts) { out.set(part, at); at += part.length; }
    return out;
  }

  function sameBytes(a, b) {
    if (a.length !== b.length) return false;
    for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
    return true;
  }

  // ---------------------------------------------------------------- container (CFB)

  const FREE = 0xFFFFFFFF, END = 0xFFFFFFFE, FAT_SECTOR = 0xFFFFFFFD, DIFAT_SECTOR = 0xFFFFFFFC;
  const LAST_SECTOR = 0xFFFFFFFA;
  const HEADER_FATS = 109;

  function openContainer(file) {
    if (file.length < 1536) damaged();
    const size = 1 << u16(file, 30), miniSize = 1 << u16(file, 32);
    if ((size !== 512 && size !== 4096) || miniSize !== 64) damaged();
    const per = size / 4;
    const sectors = Math.ceil(file.length / size) - 1;
    const offset = (s) => (s < sectors ? (s + 1) * size : damaged());

    const fatIds = [], difatIds = [];
    for (let i = 0; i < HEADER_FATS; i++) {
      const id = u32(file, 76 + 4 * i);
      if (id < LAST_SECTOR) fatIds.push(id);
    }
    for (let d = u32(file, 68); d < LAST_SECTOR; d = u32(file, offset(d) + size - 4)) {
      if (difatIds.length > sectors) damaged();
      difatIds.push(d);
      for (let i = 0; i < per - 1; i++) {
        const id = u32(file, offset(d) + 4 * i);
        if (id < LAST_SECTOR) fatIds.push(id);
      }
    }
    const table = (ids) => {
      const out = new Uint32Array(ids.length * per);
      ids.forEach((id, k) => { for (let i = 0; i < per; i++) out[k * per + i] = u32(file, offset(id) + 4 * i); });
      return out;
    };
    const follow = (next, start) => {
      const out = [];
      for (let s = start; s < LAST_SECTOR; s = next[s]) {
        if (s >= next.length || out.length > next.length) damaged();
        out.push(s);
      }
      return out;
    };
    const readSector = (s) => {
      const part = file.subarray(offset(s), offset(s) + size);
      return part.length === size ? part : join([part, new Uint8Array(size - part.length)]);
    };

    const fat = table(fatIds);
    const chain = (start) => follow(fat, start);
    const entries = [];
    for (const s of chain(u32(file, 48))) {
      for (let i = 0; i < size / 128; i++) {
        const at = offset(s) + 128 * i;
        if (at + 128 > file.length) damaged();
        let name = "";
        for (let k = 0; k < Math.min(u16(file, at + 64), 64) - 2; k += 2) name += String.fromCharCode(u16(file, at + k));
        entries.push({ at, name, type: file[at + 66], start: u32(file, at + 116), size: u32(file, at + 120) });
      }
    }
    if (!entries.length || entries[0].type !== 5) damaged();

    const miniIds = chain(u32(file, 60));
    const miniFat = table(miniIds);
    const cutoff = u32(file, 56);
    let miniStream = null;
    const read = (entry) => {
      const mini = entry.size < cutoff;
      const ids = entry.size === 0 ? [] : mini ? follow(miniFat, entry.start) : chain(entry.start);
      if (mini && ids.length && !miniStream) miniStream = join(chain(entries[0].start).map(readSector));
      const data = join(ids.map((s) => {
        if (!mini) return readSector(s);
        if ((s + 1) * miniSize > miniStream.length) damaged();
        return miniStream.subarray(s * miniSize, (s + 1) * miniSize);
      }));
      if (data.length < entry.size) damaged();
      return { mini, ids, data: data.subarray(0, entry.size) };
    };
    return { file, size, per, cutoff, fatIds, difatIds, miniIds, entries, read };
  }

  // Puts new content into one stream. All other streams keep their bytes.
  function replaceStream(box, entry, old, content) {
    const { size, per } = box;
    // A shorter stream would leave the size smaller than its sectors, which some
    // readers refuse; and a stream under the cutoff would have to move. Zeros after
    // the last record are normal in .xls files.
    const length = Math.max(content.length, entry.size, box.cutoff);
    const need = Math.ceil(length / size);
    const extra = need - (old.mini ? 0 : old.ids.length);
    const room = extra > 0 ? extra + 4 + 2 * Math.ceil(extra / (per - 1)) : 0;
    const start = Math.ceil(box.file.length / size) * size;
    const out = new Uint8Array(start + room * size);
    out.set(box.file);
    let used = start;

    const offset = (s) => (s + 1) * size;
    const fatIds = box.fatIds.slice(), difatIds = box.difatIds.slice();
    const grow = () => {
      if (used + size > out.length) throw new Error("not enough room reserved");
      used += size;
      return used / size - 2;
    };
    const fill = (s) => { for (let i = 0; i < per; i++) p32(out, offset(s) + 4 * i, FREE); };
    const setFat = (s, value) => {
      while (Math.floor(s / per) >= fatIds.length) addFat();
      p32(out, offset(fatIds[Math.floor(s / per)]) + 4 * (s % per), value);
    };
    function addFat() {
      const id = grow(), n = fatIds.length;
      fill(id);
      fatIds.push(id);
      p32(out, 44, fatIds.length);
      let added = null;
      if (n < HEADER_FATS) p32(out, 76 + 4 * n, id);
      else {
        const k = Math.floor((n - HEADER_FATS) / (per - 1));
        if (k === difatIds.length) {
          added = grow();
          fill(added);
          p32(out, offset(added) + size - 4, END);
          p32(out, k ? offset(difatIds[k - 1]) + size - 4 : 68, added);
          difatIds.push(added);
          p32(out, 72, difatIds.length);
        }
        p32(out, offset(difatIds[k]) + 4 * ((n - HEADER_FATS) % (per - 1)), id);
      }
      setFat(id, FAT_SECTOR);
      if (added !== null) setFat(added, DIFAT_SECTOR);
    }

    const ids = old.mini ? [] : old.ids.slice();
    if (old.mini) {
      // The workbook was in the small-stream area: free that, use normal sectors.
      for (const s of old.ids) p32(out, offset(box.miniIds[Math.floor(s / per)]) + 4 * (s % per), FREE);
    }
    while (ids.length < need) {
      const id = grow();
      setFat(id, END);
      if (ids.length) setFat(ids[ids.length - 1], id);
      else p32(out, entry.at + 116, id);
      ids.push(id);
    }
    const padded = new Uint8Array(ids.length * size);
    padded.set(content);
    ids.forEach((s, i) => out.set(padded.subarray(i * size, (i + 1) * size), offset(s)));
    p32(out, entry.at + 120, length);
    return out.subarray(0, used);
  }

  // ---------------------------------------------------------------- records (BIFF8)

  const T = {
    FORMULA: 0x06, EOF: 0x0A, FILEPASS: 0x2F, CONTINUE: 0x3C, COLINFO: 0x7D, BOUNDSHEET: 0x85,
    MULRK: 0xBD, MULBLANK: 0xBE, RSTRING: 0xD6, DBCELL: 0xD7, SST: 0xFC, LABELSST: 0xFD, EXTSST: 0xFF,
    BLANK: 0x201, NUMBER: 0x203, LABEL: 0x204, BOOLERR: 0x205, STRING: 0x207, ROW: 0x208,
    INDEX: 0x20B, RK: 0x27E, BOF: 0x809
  };
  const CELLS = new Set([T.FORMULA, T.MULRK, T.MULBLANK, T.RSTRING, T.LABELSST, T.BLANK, T.NUMBER, T.LABEL, T.BOOLERR, T.RK]);
  const MAX_RECORD = 8224;

  function record(type, data) {
    const out = new Uint8Array(4 + data.length);
    p16(out, 0, type);
    p16(out, 2, data.length);
    out.set(data, 4);
    return out;
  }

  function readRecords(stream) {
    const list = [];
    let at = 0;
    while (at + 4 <= stream.length) {
      const type = u16(stream, at), length = u16(stream, at + 2);
      if (type === 0 && length === 0) break;                     // zeros after the last record
      if (at + 4 + length > stream.length) damaged();
      list.push({ type, at, data: stream.subarray(at + 4, at + 4 + length) });
      at += 4 + length;
    }
    return { list, end: at };
  }

  function text(data, at, count, wide) {
    if (at + count * (wide ? 2 : 1) > data.length) damaged();
    let out = "";
    for (let i = 0; i < count; i++) out += String.fromCharCode(wide ? u16(data, at + 2 * i) : data[at + i]);
    return out;
  }

  // The shared text table. A text may run on into CONTINUE records.
  function readTexts(list) {
    const first = list.findIndex((r) => r.type === T.SST);
    if (first < 0) return null;
    const parts = [list[first].data];
    let last = first;
    while (list[last + 1] && list[last + 1].type === T.CONTINUE) parts.push(list[++last].data);
    if (parts[0].length < 8) damaged();
    const count = u32(parts[0], 4);
    const texts = [], plain = [];
    let part = 0, at = 8;
    const byte = () => {
      while (at >= parts[part].length) {
        at -= parts[part].length;
        if (++part >= parts.length) damaged();
      }
      return parts[part][at++];
    };
    const word = () => byte() | (byte() << 8);
    for (let s = 0; s < count; s++) {
      const length = word();
      let flags = byte();
      const runs = flags & 8 ? word() : 0;
      const phonetic = flags & 4 ? (word() | (word() << 16)) >>> 0 : 0;
      let value = "";
      for (let c = 0; c < length; c++) {
        if (at >= parts[part].length) {
          if (++part >= parts.length) damaged();
          at = 0;
          flags = parts[part][at++];                             // the width can change here
        }
        value += String.fromCharCode(flags & 1 ? word() : byte());
      }
      for (let left = 4 * runs + phonetic; left > 0;) {
        if (at >= parts[part].length) {
          if (++part >= parts.length) damaged();
          at = 0;
        }
        const step = Math.min(left, parts[part].length - at);
        at += step;
        left -= step;
      }
      texts.push(value);
      plain.push(!runs && !phonetic);
    }
    const complete = part === parts.length - 1 && at === parts[part].length;
    return { first, last, texts, plain, complete };
  }

  const shortReal = (b, i) => {
    const raw = u32(b, i);
    let value;
    if (raw & 2) value = (raw | 0) >> 2;
    else {
      const wide = new Uint8Array(8);
      p32(wide, 4, (raw & 0xFFFFFFFC) >>> 0);
      value = f64(wide, 0);
    }
    return raw & 1 ? value / 100 : value;
  };

  // All cells of one sheet in file order. `kind`: text, number, bool, error, blank, formula.
  function readCells(book, sheet) {
    const { list } = book;
    const cells = [];
    const need = (r, n) => { if (r.data.length < n) damaged(); };
    for (let i = sheet.from; i < sheet.to; i++) {
      const r = list[i], d = r.data;
      if (!CELLS.has(r.type)) continue;
      need(r, 6);
      const row = u16(d, 0), col = u16(d, 2);
      const add = (c, xf, kind, value) => cells.push({ row, col: c, xf, kind, value, record: i, type: r.type });
      const xf = u16(d, 4);
      if (r.type === T.LABELSST) {
        need(r, 10);
        const id = u32(d, 6);
        if (!book.texts || id >= book.texts.texts.length) damaged();
        add(col, xf, "text", book.texts.texts[id]);
      } else if (r.type === T.LABEL || r.type === T.RSTRING) {
        need(r, 9);
        add(col, xf, "text", text(d, 9, u16(d, 6), d[8] & 1));
      } else if (r.type === T.NUMBER) { need(r, 14); add(col, xf, "number", f64(d, 6)); }
      else if (r.type === T.RK) { need(r, 10); add(col, xf, "number", shortReal(d, 6)); }
      else if (r.type === T.BLANK) add(col, xf, "blank", null);
      else if (r.type === T.BOOLERR) { need(r, 8); add(col, xf, d[7] ? "error" : "bool", d[7] ? d[6] : !!d[6]); }
      else if (r.type === T.MULBLANK) for (let k = 4, c = col; k < d.length - 2; k += 2, c++) add(c, u16(d, k), "blank", null);
      else if (r.type === T.MULRK) for (let k = 4, c = col; k < d.length - 2; k += 6, c++) add(c, u16(d, k), "number", shortReal(d, k + 2));
      else {
        need(r, 14);
        let value = f64(d, 6);
        if (u16(d, 12) === 0xFFFF) {
          value = d[6] === 1 ? !!d[8] : d[6] === 2 ? d[8] : "";
          if (d[6] === 0) {
            const next = list.slice(i + 1, i + 4).find((x) => x.type === T.STRING);
            if (next && next.data.length >= 3) {
              const wide = next.data[2] & 1;
              value = text(next.data, 3, Math.min(u16(next.data, 0), Math.floor((next.data.length - 3) / (wide ? 2 : 1))), wide);
            }
          }
        }
        add(col, xf, "formula", value);
      }
    }
    return cells;
  }

  // ---------------------------------------------------------------- workbook

  function openBook(input) {
    const file = input instanceof Uint8Array ? input : new Uint8Array(input);
    if (!(file.length > 8 && u32(file, 0) === 0xE011CFD0 && u32(file, 4) === 0xE11AB1A1)) {
      if (file[0] === 0x50 && file[1] === 0x4B) {
        refuse("not-xls", "This is an .xlsx file. MDM uses the older .xls format: open the file that MDM exported.");
      }
      refuse("not-xls", "This is not an Excel .xls file. Open the file that MDM exported.");
    }
    const box = openContainer(file);
    const named = (name) => box.entries.find((e) => e.type === 2 && e.name.toLowerCase() === name);
    if (named("encryptedpackage")) {
      refuse("password", "This file has a password. Save a copy without a password, then open that.");
    }
    const entry = named("workbook");
    if (!entry) {
      refuse("not-xls", named("book")
        ? "This is an Excel 5.0/95 file. Sample Pair Manager needs the Excel 97-2003 .xls format."
        : "This is not an Excel workbook. Open the .xls file that MDM exported.");
    }
    if (named("book")) unsupported("a second copy of the workbook in Excel 5.0/95 format");
    const stream = box.read(entry);
    const { list, end } = readRecords(stream.data);
    if (!list.length || list[0].type !== T.BOF || list[0].data.length < 4) damaged();
    if (u16(list[0].data, 0) !== 0x0600) {
      refuse("not-xls", "This is an older Excel file. Sample Pair Manager needs the Excel 97-2003 .xls format.");
    }
    if (list.some((r) => r.type === T.FILEPASS)) {
      refuse("password", "This file has a password. Save a copy without a password, then open that.");
    }
    const book = { box, entry, stream, list, end, texts: readTexts(list), sheets: [] };
    const at = new Map(list.map((r, i) => [r.at, i]));
    for (const r of list) {
      if (r.type !== T.BOUNDSHEET) continue;
      if (r.data.length < 8) damaged();
      const from = at.get(u32(r.data, 0));
      if (from === undefined || list[from].type !== T.BOF) damaged();
      let to = from, depth = 0;
      do {
        if (to >= list.length) damaged();
        if (list[to].type === T.BOF) depth++;
        if (list[to].type === T.EOF) depth--;
        to++;
      } while (depth);
      const sheet = { name: text(r.data, 8, r.data[6], r.data[7] & 1), kind: r.data[5], from, to };
      sheet.cells = sheet.kind === 0 ? readCells(book, sheet) : [];
      book.sheets.push(sheet);
    }
    return book;
  }

  // ---------------------------------------------------------------- the pair file

  const clean = (value) => String(value === null || value === undefined ? "" : value).trim();
  const folded = (value) => clean(value).toLowerCase();
  const some = (numbers) => numbers.slice(0, LISTED).join(", ")
    + (numbers.length > LISTED ? ` and ${numbers.length - LISTED} more` : "");

  function settings(options) {
    const codes = (options && options.codes) || SAME_CODES;
    const writeRows = (options && options.writeRows) || WRITE_ROWS;
    if (writeRows !== "both" && writeRows !== "first") throw new Error('writeRows must be "both" or "first"');
    const byText = new Map();
    for (const [decision, code] of Object.entries(codes)) {
      if (!folded(code) || code !== clean(code) || code.length > 255 || byText.has(folded(code))) {
        throw new Error("Each Same? code must be different, not blank, and without outer spaces");
      }
      byText.set(folded(code), decision);
    }
    return { codes, writeRows, byText };
  }

  function readSame(cell, byText) {
    if (!cell || cell.kind === "blank" || (cell.kind === "text" && !clean(cell.value))) return { blank: true };
    if (cell.kind === "text" && byText.has(folded(cell.value))) return { decision: byText.get(folded(cell.value)) };
    return { other: true };
  }

  // Undecided unless the two rows give one clear answer. Nothing is corrected here.
  function decisionOf(first, second) {
    if (first.other || second.other) return { decision: null, problem: "other-text" };
    if (first.blank && second.blank) return { decision: null, problem: null };
    if (first.blank) return { decision: null, problem: "second-row-only" };
    if (second.blank || first.decision === second.decision) return { decision: first.decision, problem: null };
    return { decision: null, problem: "rows-differ" };
  }

  function findSheet(book, name) {
    const found = book.sheets.find((s) => s.kind === 0 && folded(s.name) === folded(name));
    return found || refuse("layout", `The sheet "${name}" is missing. Is this an MDM pair file?`);
  }

  function readCounts(sheet) {
    const cells = new Map(sheet.cells.map((c) => [`${c.row},${c.col}`, c]));
    const head = sheet.cells.find((c) => {
      const next = cells.get(`${c.row},${c.col + 1}`);
      return folded(c.value) === "score" && next && folded(next.value) === "frequency";
    });
    if (!head) return null;
    const scores = [];
    for (let row = head.row + 1; ; row++) {
      const score = cells.get(`${row},${head.col}`), frequency = cells.get(`${row},${head.col + 1}`);
      if (!score || !frequency || score.kind !== "number" || frequency.kind !== "number") break;
      scores.push({ score: score.value, frequency: frequency.value });
    }
    const total = sheet.cells.find((c) => c.row < head.row && c.kind === "number");
    return { totalMembers: total ? total.value : null, scores };
  }

  function readPairs(book, options) {
    const { byText } = settings(options);
    const sheet = findSheet(book, PAIR_SHEET), counts = findSheet(book, COUNT_SHEET);
    const rows = new Map();
    for (const cell of sheet.cells) {
      if (!rows.has(cell.row)) rows.set(cell.row, new Map());
      if (rows.get(cell.row).has(cell.col)) damaged();
      rows.get(cell.row).set(cell.col, cell);
    }
    const header = rows.get(0) || new Map();
    const wrong = FIXED_COLUMNS.filter((name, c) => folded((header.get(c) || {}).value) !== folded(name));
    if (wrong.length) {
      refuse("layout", `"${PAIR_SHEET}" must start with these columns: ${FIXED_COLUMNS.join(", ")}. `
        + `Missing or in another place: ${wrong.join(", ")}.`);
    }
    const attributes = [...header.values()].sort((a, b) => a.col - b.col)
      .filter((c) => c.col >= FIXED_COLUMNS.length && clean(c.value))
      .map((c) => Object.freeze({ name: clean(c.value), column: c.col }));

    const groups = new Map();
    for (const row of [...rows.keys()].sort((a, b) => a - b)) {
      const cells = rows.get(row);
      if (row === 0 || ![...cells.values()].some((c) => clean(c.value))) continue;
      const number = clean((cells.get(NUMBER) || {}).value);
      if (!number) refuse("layout", `Row ${row + 1} of "${PAIR_SHEET}" has no pair number.`);
      if (!groups.has(number)) groups.set(number, []);
      groups.get(number).push({ row, cells });
    }
    if (!groups.size) refuse("layout", `"${PAIR_SHEET}" has no pairs.`);
    const odd = [...groups].filter(([, members]) => members.length !== 2).map(([number]) => number);
    if (odd.length) refuse("layout", `Every pair needs exactly two rows. Check pair number ${some(odd)}.`);

    const pairs = [...groups].map(([number, members]) => {
      const value = (m, c) => (m.cells.has(c) ? m.cells.get(c).value : null);
      const same = decisionOf(...members.map((m) => readSame(m.cells.get(SAME), byText)));
      return Object.freeze({
        number,
        score: value(members[0], SCORE),
        original: value(members[0], ORIGINAL),
        decision: same.decision,
        problem: same.problem,
        members: Object.freeze(members.map((m) => Object.freeze({
          row: m.row,
          memrecno: value(m, MEMRECNO),
          source: value(m, SOURCE),
          more: value(m, MORE),
          values: Object.freeze(attributes.map((a) => value(m, a.column)))
        })))
      });
    });
    return { sheet, rows, attributes, pairs, counts: readCounts(counts) };
  }

  function open(input, options) {
    const { attributes, pairs, counts } = readPairs(openBook(input), options);
    return { attributes, pairs, scoreCounts: counts };
  }

  // ---------------------------------------------------------------- saving

  // changes: Map(row -> text, or null for blank). Column Same? only.
  function patch(book, sheet, changes) {
    const { list, texts } = book;
    const replaced = new Map(), before = new Map();
    let uses = 0;

    // Text table: reuse a plain entry, or add one at the end.
    const ids = new Map(), added = [];
    if (texts) {
      if (!texts.complete) unsupported("an unusual text table");
      for (const value of changes.values()) {
        if (value === null || ids.has(value)) continue;
        let id = texts.texts.findIndex((t, i) => t === value && texts.plain[i]);
        if (id < 0) { id = texts.texts.length + added.length; added.push(value); }
        ids.set(value, id);
      }
    }
    const unicode = (value) => {
      const wide = /[^\x00-\xff]/.test(value);
      const out = new Uint8Array(3 + value.length * (wide ? 2 : 1));
      p16(out, 0, value.length);
      out[2] = wide ? 1 : 0;
      for (let i = 0; i < value.length; i++) {
        if (wide) p16(out, 3 + 2 * i, value.charCodeAt(i));
        else out[3 + i] = value.charCodeAt(i);
      }
      return out;
    };
    const sameCell = (row, xf, value) => {
      const head = new Uint8Array(6);
      p16(head, 0, row);
      p16(head, 2, SAME);
      p16(head, 4, xf);
      if (value === null) return record(T.BLANK, head);
      if (!texts) return record(T.LABEL, join([head, unicode(value)]));
      const id = new Uint8Array(4);
      p32(id, 0, ids.get(value));
      return record(T.LABELSST, join([head, id]));
    };

    const firstCell = new Map(), rowRecord = new Map(), columnStyles = [];
    for (const cell of sheet.cells) {
      const now = firstCell.get(cell.row);
      if (!now || (cell.col === SAME && now.col !== SAME)) firstCell.set(cell.row, cell);
    }
    for (let i = sheet.from; i < sheet.to; i++) {
      const d = list[i].data;
      if (list[i].type === T.ROW && d.length >= 16) rowRecord.set(u16(d, 0), i);
      if (list[i].type === T.COLINFO && d.length >= 8 && u16(d, 0) <= SAME && u16(d, 2) >= SAME) columnStyles.push(u16(d, 6));
    }

    for (const [row, value] of changes) {
      const cell = firstCell.get(row), r = list[cell.record];
      if (cell.col !== SAME) {                                   // no Same? cell yet: add one before the row's first cell
        const line = rowRecord.get(row);
        let xf = columnStyles.length ? columnStyles[0] : 15;
        if (line !== undefined) {
          const d = list[line].data.slice();
          if (u16(d, 12) & 0x80) xf = u16(d, 14) & 0xFFF;
          p16(d, 2, SAME);
          replaced.set(line, record(T.ROW, d));
        }
        before.set(cell.record, sameCell(row, xf, value));
        uses++;
        continue;
      }
      // A run of cells in one record cannot start here: the next cell is the pair number.
      // Numbers are the exception, as Same? and the pair number can then share a record.
      if (r.type === T.FORMULA || r.type === T.MULRK || r.type === T.MULBLANK) {
        unsupported(`a formula or number in Same? on row ${row + 1}`);
      }
      replaced.set(cell.record, sameCell(row, cell.xf, value));
      if (r.type === T.LABELSST) uses--;
      if (value !== null) uses++;
    }

    const newTexts = [];                                         // where each added text lands in the table
    if (texts) {
      const head = list[texts.first].data.slice();
      p32(head, 0, Math.max(0, u32(head, 0) + uses));
      p32(head, 4, texts.texts.length + added.length);
      let tail = texts.last === texts.first ? head : list[texts.last].data;
      let type = texts.last === texts.first ? T.SST : T.CONTINUE;
      const done = [];
      let length = 0;
      added.forEach((value, k) => {
        const item = unicode(value);
        if (tail.length + item.length > MAX_RECORD) {
          done.push(record(type, tail));
          length += 4 + tail.length;
          tail = new Uint8Array(0);
          type = T.CONTINUE;
        }
        newTexts.push({ id: texts.texts.length + k, from: length, inside: 4 + tail.length });
        tail = join([tail, item]);
      });
      done.push(record(type, tail));
      if (texts.last !== texts.first) replaced.set(texts.first, record(T.SST, head));
      replaced.set(texts.last, join(done));
    }
    const quick = list.findIndex((r) => r.type === T.EXTSST);    // quick index into the text table
    let newEntries = [];
    if (quick >= 0 && list[quick].data.length >= 2) {
      const d = list[quick].data, per = u16(d, 0);
      let next = (d.length - 2) / 8;
      if (per) newEntries = newTexts.filter((t) => t.id === next * per && ++next);
      if (d.length + 8 * newEntries.length > MAX_RECORD) unsupported("a very large text index");
      replaced.set(quick, record(T.EXTSST, join([d, new Uint8Array(8 * newEntries.length)])));
    }

    // Lay the records out again, then correct every stored position.
    const place = [], items = [];
    let at = 0;
    list.forEach((r, i) => {
      place.push(at);
      if (before.has(i)) { items.push(before.get(i)); at += before.get(i).length; }
      const item = replaced.get(i) || record(r.type, r.data);
      items.push(item);
      at += item.length;
    });
    const content = join(items);
    const moved = (old) => {
      if (old >= book.end) return old + content.length - book.end;
      let low = 0, high = list.length - 1;
      while (low < high) {
        const middle = (low + high + 1) >> 1;
        if (list[middle].at <= old) low = middle; else high = middle - 1;
      }
      return place[low] + (old - list[low].at);
    };
    const fix = (offset) => { const old = u32(content, offset); if (old) p32(content, offset, moved(old)); };
    list.forEach((r, i) => {
      const data = place[i] + 4, d = r.data;
      if (r.type === T.BOUNDSHEET) fix(data);
      else if (r.type === T.INDEX) for (let k = 12; k + 4 <= d.length; k += 4) fix(data + k);
      else if (r.type === T.DBCELL && d.length >= 4) {
        const oldRow = r.at - u32(d, 0);
        if (oldRow < 0 || oldRow + 4 > book.end) return;
        const newRow = moved(oldRow);
        p32(content, data, place[i] - newRow);
        const step = 4 + u16(book.stream.data, oldRow + 2);      // offsets count from after the first ROW record
        let old = oldRow + step, now = newRow + step;
        for (let k = 4; k + 2 <= d.length; k += 2) {
          old += u16(d, k);
          const next = moved(old);
          if (next - now > 65535) unsupported("very long rows");
          p16(content, data + k, next - now);
          now = next;
        }
      } else if (i === quick && d.length >= 2) {                 // texts already there do not move
        newEntries.forEach((t, n) => {
          const k = data + d.length + 8 * n;
          p32(content, k, place[texts.last] + t.from + t.inside);
          p16(content, k + 4, t.inside);
        });
      }
    });
    return replaceStream(book.box, book.entry, book.stream, content);
  }

  // ---------------------------------------------------------------- checking a saved file

  const columnName = (c) => (c > 25 ? String.fromCharCode(64 + Math.floor(c / 26)) : "") + String.fromCharCode(65 + (c % 26));
  const isPairSheet = (sheet) => folded(sheet.name) === folded(PAIR_SHEET);
  const isSame = (sheet, cell) => isPairSheet(sheet) && cell.col === SAME && cell.row > 0;
  const FOLLOWS = new Set([T.BOUNDSHEET, T.INDEX, T.DBCELL, T.EXTSST]);

  // Everything that differs outside the Same? cells: places only, never values.
  function compareBooks(a, b) {
    const found = [];
    const streams = (book) => book.box.entries.filter((e) => e.type === 2 && e !== book.entry);
    const [others, others2] = [streams(a), streams(b)];
    if (others.length !== others2.length || others.some((e, i) => e.name !== others2[i].name
      || !sameBytes(a.box.read(e).data, b.box.read(others2[i]).data))) found.push("the file properties");
    if (a.sheets.map((s) => s.name).join("\n") !== b.sheets.map((s) => s.name).join("\n")) return [...found, "the list of sheets"];

    a.sheets.forEach((sheet, n) => {
      const other = b.sheets[n];
      const kept = (s) => s.cells.filter((c) => !isSame(s, c));
      const one = kept(sheet), two = kept(other);
      for (let i = 0; i < Math.max(one.length, two.length); i++) {
        const x = one[i], y = two[i];
        if (x && y && x.row === y.row && x.col === y.col && x.xf === y.xf && x.kind === y.kind
          && Object.is(x.value, y.value)) continue;
        const c = x || y;
        found.push(`"${sheet.name}" ${columnName(c.col)}${c.row + 1}`);
        if (!x || !y || x.row !== y.row || x.col !== y.col) break;   // the rest would only be shifted
      }
    });

    // Records that are not cells (widths, frozen header, styles) must be the same bytes.
    const plain = (book) => {
      const { list, texts } = book, out = [];
      const sheetOf = new Array(list.length).fill(null);
      book.sheets.forEach((s) => sheetOf.fill(s, s.from, s.to));
      list.forEach((r, i) => {
        if (r.type === T.BOUNDSHEET) out.push([r.type, r.data.subarray(4)]);   // after the position
        if (FOLLOWS.has(r.type) || (texts && i >= texts.first && i <= texts.last)) return;
        const pairs = sheetOf[i] && isPairSheet(sheetOf[i]);
        if (pairs && CELLS.has(r.type) && u16(r.data, 2) === SAME && u16(r.data, 0) > 0) return;
        if (pairs && r.type === T.ROW && u16(r.data, 0) > 0) {
          const d = r.data.slice();
          p16(d, 2, 0);
          out.push([r.type, d]);
        } else out.push([r.type, r.data]);
      });
      return out;
    };
    // Texts may be added at the end of the shared table; the old ones stay as they are.
    const table = ({ list, texts }) => (texts
      ? join(list.slice(texts.first, texts.last + 1).map((r, i) => (i ? r.data : r.data.subarray(8)))) : new Uint8Array(0));
    const texts = table(a), texts2 = table(b);
    if (!sameBytes(texts, texts2.subarray(0, texts.length))) found.push("the stored texts");
    const one = plain(a), two = plain(b);
    if (one.length !== two.length || one.some(([type, d], i) => type !== two[i][0] || !sameBytes(d, two[i][1]))) {
      if (!found.length) found.push("the layout or styles");
    }
    return found;
  }

  function differences(before, after) {
    return compareBooks(openBook(before), openBook(after));
  }

  // Do both files hold the same sheets and the same filled cells, Same? included? Styles and other
  // bytes do not count: Excel writes the user name into a file just by opening it.
  function sameValues(before, after) {
    const filled = (sheet) => new Map(sheet.cells.filter((c) => c.kind !== "blank").map((c) => [`${c.row},${c.col}`, c]));
    const a = openBook(before).sheets, b = openBook(after).sheets;
    return a.length === b.length && a.every((sheet, i) => {
      const one = filled(sheet), two = filled(b[i]);
      return sheet.name === b[i].name && one.size === two.size && [...one].every(([place, cell]) => {
        const other = two.get(place);
        return other && other.kind === cell.kind && Object.is(other.value, cell.value);
      });
    });
  }

  // decisions: Map(pair number -> "yes" | "no" | "maybe" | null for undecided).
  // Pairs that are not in the map keep their cells exactly as they are.
  function save(input, decisions, options) {
    const file = input instanceof Uint8Array ? input : new Uint8Array(input);
    const { codes, writeRows } = settings(options);
    const book = openBook(file);
    const { sheet, rows, pairs } = readPairs(book, options);
    const byNumber = new Map(pairs.map((p) => [p.number, p]));
    const changes = new Map();
    for (const [number, decision] of decisions) {
      const pair = byNumber.get(clean(number));
      if (!pair) refuse("decision", `Pair number ${clean(number)} is not in this file.`);
      if (decision !== null && !Object.prototype.hasOwnProperty.call(codes, decision)) {
        refuse("decision", `The decision for pair number ${pair.number} must be ${Object.keys(codes).join(", ")} or undecided.`);
      }
      const code = decision === null ? null : codes[decision];
      pair.members.forEach((member, k) => {
        const value = k === 0 || writeRows === "both" ? code : null;
        const cell = rows.get(member.row).get(SAME);
        const now = !cell || cell.kind === "blank" ? null : cell.kind === "text" ? cell.value : undefined;
        if (now !== value) changes.set(member.row, value);
        else changes.delete(member.row);
      });
    }
    if (!changes.size) return { bytes: file.slice(), cells: 0 };

    const bytes = patch(book, sheet, changes);
    const saved = openBook(bytes);
    const found = compareBooks(book, saved);
    const column = (b) => new Map(findSheet(b, PAIR_SHEET).cells.filter((c) => c.col === SAME).map((c) => [c.row, c]));
    const old = column(book), now = column(saved);
    for (const row of new Set([...old.keys(), ...now.keys(), ...changes.keys()])) {
      const x = old.get(row), y = now.get(row);
      const right = changes.has(row)
        ? y && y.kind === (changes.get(row) === null ? "blank" : "text") && y.value === changes.get(row) && (!x || x.xf === y.xf)
        : x && y && x.kind === y.kind && x.xf === y.xf && Object.is(x.value, y.value);
      if (!right) found.push(`"${PAIR_SHEET}" ${columnName(SAME)}${row + 1}`);
    }
    if (found.length) {
      refuse("check-failed", `The check before saving found a change it did not expect: ${some(found)}. Nothing was saved.`);
    }
    return { bytes, cells: changes.size };
  }

  const api = { SAME_CODES, WRITE_ROWS, FIXED_COLUMNS, PairFileError, open, save, differences, sameValues };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfilePairFile = api;
})(typeof self !== "undefined" ? self : this);
