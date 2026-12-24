// Sample Pair Manager: the review report, and reading one beside its pair file.
// See docs/design-pair-review.md, section 8. Reports hold no names, IDs or contact details.
(function (root) {
  "use strict";

  const HEADERS = ["Pair number", "Score", "Suggestion", "Confidence", "Reasons", "Final decision", "Decided by", "Rule", "Reviewer", "Time", "Note", "Rule layer", "Suggestion rule", "How decided"];
  const CANDIDATE_HEADERS = ["Pair number", "memrecno 1", "memrecno 2", "Note"];
  const WORD = { yes: "Yes", no: "No", maybe: "Maybe" }, NOT_KNOWN = "Not known", BY_HAND = "By hand", IN_BULK = "In bulk";
  // "Decided by" in a report -> what a pair is marked with.
  const SOURCES = {
    "Person": { from: "person", byScore: false },
    "Accepted suggestion": { from: "suggestion", byScore: false },
    "Bulk rule": { from: "rule", byScore: false },
    "Bulk rule with score": { from: "rule", byScore: true }
  };
  const IN_FILE = "Already in the file";
  const LIMITS = { file: 20e6, part: 100e6 };     // bytes

  function sourceOf(item) {
    if (!item.decision) return "";
    const found = Object.keys(SOURCES).find((name) => SOURCES[name].from === item.from && SOURCES[name].byScore === Boolean(item.byScore));
    return found || IN_FILE;
  }
  function stamp(time) {
    const when = new Date(time), two = (n) => String(n).padStart(2, "0");
    return `${when.getFullYear()}-${two(when.getMonth() + 1)}-${two(when.getDate())} ${two(when.getHours())}:${two(when.getMinutes())}`;
  }

  const header = (names) => names.map((value) => ({ value, style: "header" }));
  // tools: {suggestion(item), levelWord, ruleText(rule), noteOf(item), ruleId(rule), layerOf(id)}
  function rows(items, tools, reviewer) {
    return [header(HEADERS), ...items.map((item) => {
      const s = tools.suggestion(item), here = Boolean(item.decision) && item.from !== "file" && !item.fromReport;
      return [item.pair.number, item.score === null ? "" : item.score, WORD[s.decision], tools.levelWord[s.confidence], s.reasons.join("; "),
        WORD[item.decision] || "Undecided", sourceOf(item), item.from !== "rule" ? "" : item.rule ? tools.ruleText(item.rule) : NOT_KNOWN,
        here ? reviewer : "", !item.decision ? "" : item.time ? stamp(item.time) : NOT_KNOWN, tools.noteOf(item),
        tools.layerOf(tools.ruleId(s.rule)), tools.ruleId(s.rule), !item.decision ? "" : item.bulk === null ? NOT_KNOWN : item.bulk ? IN_BULK : BY_HAND];
    })];
  }

  // For the MDM team: joint and spouse names. Not the pairs a reviewer decided otherwise, or took the note from.
  const candidates = (items) => items.filter((item) => item.joint && !item.noteOff && (!item.decision || item.decision === "no"));
  function candidateRows(items, note) {
    return [header(CANDIDATE_HEADERS), ...candidates(items).map(({ pair }) => [pair.number, ...pair.members.map((m) => (m.memrecno == null ? "" : m.memrecno)), note])];
  }

  // ---- reading a report. Used are "Pair number", "Decided by" and "How decided", and for a removed note
  // "Reasons", "Final decision" and "Note". A decision or a text is never taken from it.

  function csvRows(text, separator) {
    const out = [];
    let row = [], cell = "", quoted = false;
    for (let i = 0; i < text.length; i += 1) {
      const c = text[i];
      if (quoted) {
        if (c !== '"') cell += c;
        else if (text[i + 1] === '"') { cell += c; i += 1; } else quoted = false;
      } else if (c === '"' && cell === "") quoted = true;
      else if (c === separator) { row.push(cell); cell = ""; }
      else if (c === "\n") { row.push(cell.replace(/\r$/, "")); out.push(row); row = []; cell = ""; }
      else cell += c;
    }
    if (cell || row.length) { row.push(cell); out.push(row); }
    return out;
  }

  // The parts of a zip that `wanted` accepts, as text. Handles what this app and Excel write: stored and deflated.
  async function unzip(bytes, wanted) {
    const at = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), text = new TextDecoder();
    let end = bytes.length - 22;
    while (end >= 0 && at.getUint32(end, true) !== 0x06054b50) end -= 1;
    if (end < 0) throw new Error("not a zip file");
    const parts = new Map();
    for (let n = at.getUint16(end + 10, true), p = at.getUint32(end + 16, true); n > 0; n -= 1) {
      if (at.getUint32(p, true) !== 0x02014b50) throw new Error("damaged zip file");
      const method = at.getUint16(p + 10, true), size = at.getUint32(p + 20, true), nameSize = at.getUint16(p + 28, true), local = at.getUint32(p + 42, true);
      const name = text.decode(bytes.subarray(p + 46, p + 46 + nameSize));
      if (wanted(name)) {
        const start = local + 30 + at.getUint16(local + 26, true) + at.getUint16(local + 28, true), data = bytes.subarray(start, start + size);
        if (method !== 0 && method !== 8) throw new Error("unknown compression");
        parts.set(name, text.decode(method ? await inflate(data) : data));
      }
      p += 46 + nameSize + at.getUint16(p + 30, true) + at.getUint16(p + 32, true);
    }
    return parts;
  }
  async function inflate(data) {
    const reader = new Blob([data]).stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader(), pieces = [];
    let size = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.length;
      if (size > LIMITS.part) { await reader.cancel(); throw new Error("too large"); }
      pieces.push(value);
    }
    return new Uint8Array(await new Blob(pieces).arrayBuffer());
  }

  const ENTITY = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" };
  const plain = (xml) => xml.replace(/&(?:#x([0-9a-f]+)|#(\d+)|(\w+));/gi, (all, hex, dec, name) =>
    (name ? ENTITY[name] || all : String.fromCodePoint(Math.min(0x10ffff, hex ? parseInt(hex, 16) : Number(dec)))));
  const textOf = (xml) => [...xml.matchAll(/<t(?:\s[^>]*)?>([^<]*)<\/t>/g)].map((m) => plain(m[1])).join("");
  const columnOf = (ref) => [...ref.replace(/[^A-Z]/g, "")].reduce((n, letter) => n * 26 + letter.charCodeAt(0) - 64, 0) - 1;

  async function xlsxSheets(bytes) {
    const parts = await unzip(bytes, (name) => /^xl\/(sharedStrings|worksheets\/[^/]+)\.xml$/.test(name));
    const shared = (parts.get("xl/sharedStrings.xml") || "").split("</si>").map(textOf);
    return [...parts.keys()].filter((name) => name.includes("worksheets/")).sort().map((name) =>
      parts.get(name).split("</row>").map((xml) => {
        const row = [];
        for (const [, attributes, , body] of xml.matchAll(/<c(\s[^>]*?)?(\/>|>([\s\S]*?)<\/c>)/g)) {
          const ref = /\sr="([A-Z]+)\d+"/.exec(attributes || ""), type = /\st="(\w+)"/.exec(attributes || "");
          const value = /<v(?:\s[^>]*)?>([^<]*)<\/v>/.exec(body || "");
          row[ref ? Math.min(columnOf(ref[1]), 16383) : row.length] = type && type[1] === "inlineStr" ? textOf(body)
            : !value ? "" : type && type[1] === "s" ? shared[Number(value[1])] : plain(value[1]);
        }
        return row;
      }));
  }

  const same = (a, b) => String(a === undefined ? "" : a).trim().toLowerCase() === b.toLowerCase();
  // Returns Map(pair number -> {by: the text of "Decided by", bulk, reasons}), or null when the table is not a review report.
  // reasons: only for a No with an empty "Note"; a joint name among them lost its note.
  function entriesOf(table) {
    const top = table.findIndex((row) => row.some((c) => same(c, "Pair number")) && row.some((c) => same(c, "Decided by")));
    if (top < 0) return null;
    const [number, reasons, final, by, note, how] = ["Pair number", "Reasons", "Final decision", "Decided by", "Note", "How decided"].map((name) => table[top].findIndex((c) => same(c, name)));
    const cell = (row, at) => String(row[at] === undefined ? "" : row[at]).trim();
    const entries = new Map();
    for (const row of table.slice(top + 1)) {
      const pair = cell(row, number), label = cell(row, by), before = entries.get(pair);
      if (!pair || !label) continue;              // an undecided pair has no "Decided by"
      const without = [reasons, final, note].every((at) => at >= 0) && same(cell(row, final), WORD.no) && !cell(row, note) ? cell(row, reasons) : "";
      // An older report has no "How decided". Of its labels only a bulk rule says it.
      const way = cell(row, how), source = sourceNamed(label), bulk = how < 0 ? (source && source.from === "rule") || null : same(way, IN_BULK) ? true : same(way, BY_HAND) ? false : null;
      // A pair listed twice with two answers has no known origin, and keeps its note.
      entries.set(pair, { by: before && !same(before.by, label) ? "?" : label, bulk: before && before.bulk !== bulk ? null : bulk, reasons: before && !before.reasons ? "" : without });
    }
    return entries;
  }
  async function read(name, bytes) {
    if (bytes.length > LIMITS.file) return null;
    try {
      let tables = [];
      if (/\.xlsx$/i.test(name)) tables = await xlsxSheets(bytes);
      else if (/\.csv$/i.test(name)) {
        const text = new TextDecoder().decode(bytes).replace(/^\ufeff/, "");
        tables = [",", ";", "\t"].map((separator) => csvRows(text, separator));
      }
      return tables.map(entriesOf).find(Boolean) || null;
    } catch (error) {
      return null;                                // damaged, or not what its name says
    }
  }
  const sourceNamed = (label) => SOURCES[Object.keys(SOURCES).find((name) => same(label, name))] || null;

  // ---- the box on the Suggestions tab and the export dialog

  // kit: what pair-review.js lends to its tabs.
  function createScreen(kit) {
    const { h, button, count, plural } = kit;
    let note, used, busy, reviewer = "";

    function reset() { note = ""; used = 0; busy = false; }
    reset();

    function exportAs(type) {
      const tools = { suggestion: kit.suggestion, levelWord: kit.levelWord, ruleText: kit.ruleText, noteOf: kit.session().noteOf, ruleId: kit.ruleId, layerOf: kit.layerOf };
      kit.saveReport(`${kit.reportBase()}_review_report.${type}`,
        [{ name: "Review report", rows: rows(kit.session().items, tools, reviewer.trim()), widths: [12, 10, 12, 12, 60, 15, 22, 40, 16, 18, 36, 16, 16, 14], freezeRows: 1 }]);
    }
    function dialog() {
      kit.ask("Review report", [
        h("p", {}, "A separate Excel or CSV file. It holds pair numbers, scores, suggestions and decisions, and no names, IDs or contact details."),
        h("p", {}, "The .xls cannot say who decided a pair. Keep it with the .xls and open both to bring that back."),
        h("label", { class: "pr-reviewer" }, "Reviewer name for the report", h("input", { type: "text", key: "reviewer", maxlength: 60, value: reviewer,
          "aria-label": "Reviewer name for the report", autocomplete: "off", on: { input: (event) => { reviewer = event.target.value; } } }),
          h("small", {}, "Optional. Written beside the decisions made since the file was opened."))
      ], [["Cancel"], ["Export CSV", () => exportAs("csv")], ["Export Excel", () => exportAs("xlsx"), true]]);
    }

    function exportCandidates(type) {
      kit.saveReport(`${kit.reportBase()}_false_positive_candidates.${type}`,
        [{ name: "False positive candidates", rows: candidateRows(kit.session().items, kit.rules.JOINT_NAMES.note), widths: [12, 16, 16, 36], freezeRows: 1 }]);
    }
    function candidatesDialog() {
      kit.ask("False positive candidates", [
        h("p", {}, `${plural(candidates(kit.session().items).length, "pair")} for the MDM team: joint or spouse names that are undecided or No. Pairs marked Yes or Maybe, or without the note, are left out.`),
        h("p", {}, "The file holds pair numbers, memrecno and the note, and no names.")
      ], [["Cancel"], ["Export CSV", () => exportCandidates("csv")], ["Export Excel", () => exportCandidates("xlsx"), true]]);
    }

    async function open(file) {
      if (!file || busy) return;
      const session = kit.session();
      busy = true;
      kit.draw();
      let entries = null;
      try {
        if (file.size === undefined || file.size <= LIMITS.file) entries = await read(file.name, new Uint8Array(await file.arrayBuffer()));
      } catch (error) {
        // The file could not be read, for example because it was moved.
      }
      if (kit.session() !== session) return;      // the pair file was closed meanwhile
      busy = false;
      if (!entries) note = `${file.name} is not a review report. Nothing changed.`;
      else {
        session.unlabel();
        const marked = session.relabel((item) => {
          const entry = entries.get(item.number), source = entry && sourceNamed(entry.by);
          // The report itself must call the pair a joint name. Else it never had a note to remove.
          return entry ? { source: source && { ...source, bulk: entry.bulk }, noteOff: entry.reasons.includes(kit.rules.JOINT_NAMES.note) } : null;
        });
        used = marked.used;
        const rest = entries.size - used;
        note = `${file.name}: ${count(used)} ${used === 1 ? "entry" : "entries"} used, ${count(rest)} not used.`
          + (rest ? " An entry is not used when the pair has no decision now, was decided here since the file was opened, or its origin is not known." : "")
          + (marked.notes ? ` The note for MDM is off on ${plural(marked.notes, "pair")}, as in the report.` : "")
          + " No decision changed.";
      }
      kit.say(note);
      kit.draw();
    }
    function forget() {
      kit.session().unlabel();
      reset();
      kit.draw();
    }

    const howText = ({ hand, bulk, unknown }) => `Decided by hand: ${count(hand)}. In bulk: ${count(bulk)}. Not known: ${count(unknown)}.`;
    const box = () => h("section", { class: "pr-rule-box" }, h("h2", {}, "Review report"),
      h("p", {}, "Pair numbers, suggestions, decisions, who decided, and whether by hand or in bulk, as a separate file. The .xls never gets extra columns."),
      h("p", { class: "pr-how" }, howText(kit.session().ways())),
      h("div", { class: "pr-rule-actions" }, button("report-export", "Review report", dialog),
        button("joint-export", "False positive candidates", candidatesDialog, { disabled: !candidates(kit.session().items).length })),
      h("p", {}, "Opened a file that was reviewed before? Open its review report beside it, to see who decided what and which notes for MDM were removed. It changes no decision. Use the report of this file: the app cannot tell when it belongs to another one."),
      h("label", { class: "pr-report-file" }, "Open a review report (.xlsx or .csv)",
        h("input", { type: "file", accept: ".xlsx,.csv", key: "report-open", disabled: busy, on: { change: (event) => open(event.target.files[0]) } })),
      busy && h("p", { class: "pr-report-busy" }, "Reading the report"),
      note && h("p", { class: "pr-report-note" }, note),
      // Undo can bring back a decision of the file with its label, also when no entry was used at first.
      (used > 0 || kit.session().items.some((item) => item.fromReport || item.noteBy === "report")) && h("div", { class: "pr-rule-actions" }, button("report-forget", "Remove these labels", forget)));

    return { box, dialog, reset };
  }

  const api = { HEADERS, sourceOf, stamp, rows, read, createScreen };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfilePairReport = api;
})(typeof self !== "undefined" ? self : this);
