// Minimal .xlsx writer: plain text and number cells, bold/wrapped styles,
// column widths and frozen header rows. No library: an .xlsx file is a ZIP of
// XML parts, written uncompressed ("stored") by write, or deflated by
// writeCompressed (the browser's CompressionStream) for large sheets.
//
// OpenProfileXlsx.write(sheets) -> Uint8Array
// OpenProfileXlsx.writeCompressed(sheets) -> Promise<Uint8Array>
//   sheets: [{ name, rows: [[cell, ...], ...], widths: [chars, ...], freezeRows }]
//   cell:   null | string | number | { value, style }   (style: "title", "header", "text", "number")
//
// Formula guard: text that starts with = + - @, a tab or a CR gets a style
// with quotePrefix, the same as typing ' before it in Excel. The cell shows
// the text unchanged and Excel keeps it as text, even after the cell is edited.
(function (root) {
  "use strict";

  const STYLE_IDS = { default: 0, title: 1, header: 2, text: 3, number: 4, note: 5 };
  const MAX_CELL_CHARS = 32767;   // Excel's limit per cell
  const FORMULA_START = /^[=+\-@\t\r]/;

  // True for text a spreadsheet could read as a formula (CSV and Excel exports).
  function startsLikeFormula(value) {
    return typeof value === "string" && FORMULA_START.test(value);
  }

  // ---------------------------------------------------------------- text
  // XML 1.0 cannot hold most control characters; Excel writes them as _xHHHH_.
  // A literal "_xHHHH_" in the data is protected the same way (as _x005F_).
  function excelText(value) {
    let text = String(value);
    if (text.length > MAX_CELL_CHARS) text = text.slice(0, MAX_CELL_CHARS - 1) + "\u2026";
    text = text.replace(/_x([0-9A-Fa-f]{4})_/g, "_x005F_x$1_");
    text = text.replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\ufffe\uffff]/g,
      (ch) => `_x${ch.charCodeAt(0).toString(16).toUpperCase().padStart(4, "0")}_`);
    // A lone half of a surrogate pair is not valid XML.
    text = text.replace(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g, "\ufffd");
    return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function columnLetter(index) {
    let letters = "";
    for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26)) {
      letters = String.fromCharCode(65 + ((n - 1) % 26)) + letters;
    }
    return letters;
  }

  // Sheet names: at most 31 characters, none of : \ / ? * [ ], unique.
  function sheetNames(names) {
    const used = new Set();
    return names.map((raw, i) => {
      let name = String(raw || `Sheet${i + 1}`).replace(/[:\\/?*[\]]/g, " ").trim().slice(0, 31) || `Sheet${i + 1}`;
      let candidate = name, k = 2;
      while (used.has(candidate.toLowerCase())) candidate = `${name.slice(0, 31 - String(k).length - 1)}~${k++}`;
      used.add(candidate.toLowerCase());
      return candidate;
    });
  }

  function cellXml(cell, ref) {
    if (cell === null || cell === undefined || cell === "") return "";
    const { value, style } = typeof cell === "object" ? cell : { value: cell, style: undefined };
    if (value === null || value === undefined || value === "") return "";
    if (typeof value === "number" && Number.isFinite(value)) {
      return `<c r="${ref}" s="${STYLE_IDS[style || "number"]}"><v>${value}</v></c>`;
    }
    const styleId = STYLE_IDS[style || "text"] + (startsLikeFormula(String(value)) ? QUOTED_OFFSET : 0);
    return `<c r="${ref}" t="inlineStr" s="${styleId}"><is><t xml:space="preserve">${excelText(value)}</t></is></c>`;
  }

  function sheetXml(sheet) {
    const rows = sheet.rows.map((row, r) => {
      const cells = row.map((cell, c) => cellXml(cell, `${columnLetter(c)}${r + 1}`)).join("");
      return `<row r="${r + 1}">${cells}</row>`;
    }).join("");
    const cols = (sheet.widths || []).map((w, i) =>
      `<col min="${i + 1}" max="${i + 1}" width="${w}" customWidth="1"/>`).join("");
    const freeze = sheet.freezeRows
      ? `<sheetViews><sheetView workbookViewId="0"><pane ySplit="${sheet.freezeRows}" topLeftCell="A${sheet.freezeRows + 1}" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>`
      : "";
    return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n` +
      `<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">${freeze}` +
      (cols ? `<cols>${cols}</cols>` : "") + `<sheetData>${rows}</sheetData></worksheet>`;
  }

  // Cell styles, in STYLE_IDS order. Each has a quoted twin (quotePrefix) at
  // the same index + QUOTED_OFFSET, for formula-like text.
  const BASE_XFS = [
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>',
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>',
    '<xf numFmtId="0" fontId="2" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>',
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>',
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="top"/></xf>',
    '<xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>',
  ];
  const QUOTED_OFFSET = BASE_XFS.length;
  const QUOTED_XFS = BASE_XFS.map((xf) => xf.replace(/ xfId="0"/, ' xfId="0" quotePrefix="1"'));
  const CELL_XFS = `<cellXfs count="${BASE_XFS.length * 2}">\n${BASE_XFS.concat(QUOTED_XFS).join("\n")}\n</cellXfs>`;

  const STYLES_XML = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="4"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="14"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font><font><i/><sz val="10"/><color rgb="FF555555"/><name val="Calibri"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFE8E6FB"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left style="thin"><color rgb="FFD0D3DE"/></left><right style="thin"><color rgb="FFD0D3DE"/></right><top style="thin"><color rgb="FFD0D3DE"/></top><bottom style="thin"><color rgb="FFD0D3DE"/></bottom><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
${CELL_XFS}
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>`;

  function workbookParts(sheets) {
    const names = sheetNames(sheets.map((s) => s.name));
    const parts = [
      ["[Content_Types].xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>${
        names.map((_, i) => `<Override PartName="/xl/worksheets/sheet${i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>`).join("")}</Types>`],
      ["_rels/.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
      ["xl/workbook.xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>${
        names.map((n, i) => `<sheet name="${excelText(n)}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`).join("")}</sheets></workbook>`],
      ["xl/_rels/workbook.xml.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">${
        names.map((_, i) => `<Relationship Id="rId${i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet${i + 1}.xml"/>`).join("")
      }<Relationship Id="rId${names.length + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>`],
      ["xl/styles.xml", STYLES_XML],
    ];
    sheets.forEach((sheet, i) => parts.push([`xl/worksheets/sheet${i + 1}.xml`, sheetXml(sheet)]));
    return parts;
  }

  // ---------------------------------------------------------------- zip
  const CRC_TABLE = (() => {
    const table = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      table[n] = c >>> 0;
    }
    return table;
  })();
  function crc32(bytes) {
    let crc = 0xffffffff;
    for (let i = 0; i < bytes.length; i++) crc = CRC_TABLE[(crc ^ bytes[i]) & 0xff] ^ (crc >>> 8);
    return (crc ^ 0xffffffff) >>> 0;
  }

  function encodeFiles(files) {
    const encoder = new TextEncoder();
    return files.map(([name, text]) => {
      const nameBytes = encoder.encode(name), raw = encoder.encode(text);
      return { nameBytes, raw, crc: crc32(raw) };
    });
  }

  // entries: { nameBytes, data (as written), size (before compression), crc, method (0 stored, 8 deflate) }
  function zipEntries(entries) {
    const localSize = entries.reduce((sum, e) => sum + 30 + e.nameBytes.length + e.data.length, 0);
    const centralSize = entries.reduce((sum, e) => sum + 46 + e.nameBytes.length, 0);
    const out = new Uint8Array(localSize + centralSize + 22);
    const view = new DataView(out.buffer);
    let p = 0;
    const offsets = [];
    const DOS_TIME = 0, DOS_DATE = (1 << 5) | 1;   // 1980-01-01, fixed so files are reproducible
    for (const e of entries) {
      offsets.push(p);
      view.setUint32(p, 0x04034b50, true); view.setUint16(p + 4, 20, true); view.setUint16(p + 6, 0, true);
      view.setUint16(p + 8, e.method, true); view.setUint16(p + 10, DOS_TIME, true); view.setUint16(p + 12, DOS_DATE, true);
      view.setUint32(p + 14, e.crc, true); view.setUint32(p + 18, e.data.length, true); view.setUint32(p + 22, e.size, true);
      view.setUint16(p + 26, e.nameBytes.length, true); view.setUint16(p + 28, 0, true);
      out.set(e.nameBytes, p + 30); out.set(e.data, p + 30 + e.nameBytes.length);
      p += 30 + e.nameBytes.length + e.data.length;
    }
    const centralStart = p;
    entries.forEach((e, i) => {
      view.setUint32(p, 0x02014b50, true); view.setUint16(p + 4, 20, true); view.setUint16(p + 6, 20, true);
      view.setUint16(p + 8, 0, true); view.setUint16(p + 10, e.method, true); view.setUint16(p + 12, DOS_TIME, true);
      view.setUint16(p + 14, DOS_DATE, true); view.setUint32(p + 16, e.crc, true);
      view.setUint32(p + 20, e.data.length, true); view.setUint32(p + 24, e.size, true);
      view.setUint16(p + 28, e.nameBytes.length, true); view.setUint16(p + 30, 0, true); view.setUint16(p + 32, 0, true);
      view.setUint16(p + 34, 0, true); view.setUint16(p + 36, 0, true); view.setUint32(p + 38, 0, true);
      view.setUint32(p + 42, offsets[i], true); out.set(e.nameBytes, p + 46);
      p += 46 + e.nameBytes.length;
    });
    view.setUint32(p, 0x06054b50, true); view.setUint16(p + 4, 0, true); view.setUint16(p + 6, 0, true);
    view.setUint16(p + 8, entries.length, true); view.setUint16(p + 10, entries.length, true);
    view.setUint32(p + 12, p - centralStart, true); view.setUint32(p + 16, centralStart, true); view.setUint16(p + 20, 0, true);
    return out;
  }

  function write(sheets) {
    return zipEntries(encodeFiles(workbookParts(sheets)).map((e) => ({ ...e, data: e.raw, size: e.raw.length, method: 0 })));
  }

  async function deflateRaw(bytes) {
    const stream = new Blob([bytes]).stream().pipeThrough(new CompressionStream("deflate-raw"));
    return new Uint8Array(await new Response(stream).arrayBuffer());
  }

  // Same workbook, each part deflated: a large sheet is about a tenth of the size.
  // Without CompressionStream the parts are stored, as by write.
  async function writeCompressed(sheets) {
    if (typeof CompressionStream === "undefined") return write(sheets);
    const entries = encodeFiles(workbookParts(sheets));
    for (const e of entries) Object.assign(e, { data: await deflateRaw(e.raw), size: e.raw.length, method: 8 });
    return zipEntries(entries);
  }

  const api = { write, writeCompressed, excelText, startsLikeFormula, columnLetter, sheetNames, crc32 };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfileXlsx = api;
})(typeof window !== "undefined" ? window : this);
