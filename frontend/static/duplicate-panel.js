// The "Possible duplicate records" panel: what it shows, built from the
// result of findDuplicates() (browser-duplicates.js), and the counts that a
// saved profile and the profile export keep. No values leave this browser:
// countsOnly() is all that is saved or exported with the profile.
//
// OpenProfileDuplicatePanel (window) / module.exports (Node tests).
// Needs window.OpenProfileDuplicates (duplicate-rules.js), loaded first.
(function (root) {
  "use strict";

  const D = root.OpenProfileDuplicates || (typeof require === "function" ? require("./duplicate-rules.js") : null);

  const CSV_ONLY = "Duplicate check works on CSV files. Save the sheet as CSV to use it.";
  const SAVED_NOTE = "Saved profiles keep only these counts. Profile the file again to see the groups.";
  const NOT_RUN_SAVED = "The duplicate check was not run before this profile was saved. " +
    "Profile the file again to run it.";
  const START_HEADLINE = "Look for rows that may be the same doctor under different IDs, " +
    "and IDs that may join different doctors";
  const PRIVACY_NOTE = "Values are shown only in this browser; the file was not uploaded. " +
    "A saved profile keeps the counts only.";
  const DOWNLOAD_WARNING = (rows) => `The sheet lists ${n(rows)} rows (groups, over-merges and PAN conflicts) ` +
    "with their names, mobiles, emails and PANs. Share it only with people allowed to see this data.";
  const PAGE = 50;          // groups and over-merges shown at a time
  const LIST_LIMIT = 50;    // pairs shown in each "not grouped" list
  const SHEET_LIMIT = 20000; // groups, over-merges and PANs listed on each sheet
  const SAMPLE_BYTES = 1024 * 1024;
  const SAMPLE_ROWS = 2000;

  const n = (value) => Number(value || 0).toLocaleString("en-IN");
  const plural = (count, one, many) => `${n(count)} ${count === 1 ? one : many}`;
  const idWord = (column, count) => (column ? (count === 1 ? column : `${column}s`) : (count === 1 ? "ID" : "IDs"));
  const text = (v) => (v === null || v === undefined ? "" : String(v));

  // ------------------------------------------------------------ the sample

  // Records of a CSV text (quotes and doubled quotes handled), at most maxRows
  // after the header. A record cut at the end of the text is dropped.
  function parseSample(source, delimiter, maxRows = SAMPLE_ROWS) {
    const data = String(source || "").replace(/^\ufeff/, "");
    const records = [];
    let field = "", record = [], quoted = false, i = 0;
    const sep = delimiter || "\n";
    while (i < data.length && records.length <= maxRows) {
      const ch = data[i];
      if (quoted) {
        if (ch === '"') {
          if (data[i + 1] === '"') { field += '"'; i += 2; continue; }
          quoted = false;
        } else field += ch;
        i += 1;
        continue;
      }
      if (ch === '"' && field === "") { quoted = true; i += 1; continue; }
      if (ch === sep && sep !== "\n") { record.push(field); field = ""; i += 1; continue; }
      if (ch === "\r" || ch === "\n") {
        record.push(field);
        records.push(record);
        field = ""; record = [];
        i += ch === "\r" && data[i + 1] === "\n" ? 2 : 1;
        continue;
      }
      field += ch;
      i += 1;
    }
    // The last record counts only when the text ended there.
    if (i >= data.length && !quoted && (field !== "" || record.length)) {
      record.push(field);
      records.push(record);
    }
    const nonEmpty = records.filter((r) => !(r.length === 1 && r[0] === ""));
    return { header: nonEmpty[0] || [], rows: nonEmpty.slice(1, maxRows + 1) };
  }

  // [{ name, values }] for detectColumns(). names: the profile's column names,
  // used by position when the sample has as many columns (the engine may rename
  // a repeated header); otherwise the sample's own header.
  function sampleColumns(source, delimiter, names) {
    const { header, rows } = parseSample(source, delimiter);
    const use = Array.isArray(names) && names.length === header.length ? names : header;
    return use.map((name, index) => ({ name, values: rows.map((r) => (r[index] === undefined ? "" : r[index])) }));
  }

  // ------------------------------------------------------------ the counts

  // What a saved profile and the profile export keep: numbers and column
  // names only, never a value, a row number or an ID.
  function countsOnly(result) {
    const s = result.summary || {};
    const c = result.counts || {};
    const om = result.overmerge;
    const roles = (result.settings && result.settings.roles) || {};
    const used = [];
    for (const v of Object.values(roles)) {
      if (v && typeof v === "object") Object.values(v).forEach((x) => x && used.push(String(x)));
      else if (v) used.push(String(v));
    }
    const num = (v) => Number(v || 0);
    return {
      id_column: (result.settings && result.settings.id) || null,
      columns_used: [...new Set(used)],
      rows: num(result.rows),
      seconds: num(result.seconds),
      groups: num(s.groups),
      grouped_rows: num(s.rows),
      strong: num(s.strong),
      possible: num(s.possible),
      different: num(s.different),
      different_rows: num(s.different_rows),
      merged: num(s.merged),
      merged_rows: num(s.merged_rows),
      split_groups: num(s.split_groups),
      split_rows: num(s.split_rows),
      large_linked: num(s.large_linked),
      pan_conflict_pans: num(c.pan_conflict_pans),
      pan_conflict_rows: num(c.pan_conflict_rows),
      shared_contact: num(c.shared_contact_outside),
      weak: num(c.weak_outside),
      overmerge: om ? {
        checked: num(om.summary.checked), flagged: num(om.summary.flagged), strong: num(om.summary.strong),
        possible: num(om.summary.possible), rows: num(om.summary.rows), over_limit: num(om.summary.over_limit),
        not_confirmed: num(om.summary.not_confirmed),
      } : null,
    };
  }

  // The panel headline, from the counts.
  function headline(counts) {
    const id = counts.id_column;
    if (!id) {
      return counts.groups
        ? `${plural(counts.groups, "group of rows", "groups of rows")} may be the same doctor (${plural(counts.grouped_rows, "row", "rows")})`
        : "No rows look like the same doctor";
    }
    const first = counts.different
      ? `${plural(counts.different, "group looks", "groups look")} like one doctor under different ${idWord(id, 2)} ` +
        `(${plural(counts.different_rows, "row", "rows")})`
      : `No rows look like one doctor under different ${idWord(id, 2)}`;
    const om = counts.overmerge;
    const second = om && om.flagged
      ? `; ${n(om.flagged)} ${idWord(id, om.flagged)} may join different doctors`
      : "";
    return first + second;
  }

  function hasFinding(counts) {
    if (!counts.id_column) return counts.groups > 0;
    return counts.different > 0 || Boolean(counts.overmerge && counts.overmerge.flagged);
  }

  // The count tiles: [{ value, label, finding }].
  function tiles(counts) {
    const id = counts.id_column;
    const out = [];
    if (id) {
      out.push({ value: plural(counts.different, "group", "groups"),
        label: `under different ${idWord(id, 2)} (${plural(counts.different_rows, "row", "rows")})`,
        finding: counts.different > 0 });
      if (counts.overmerge) {
        out.push({ value: `${n(counts.overmerge.flagged)} ${idWord(id, counts.overmerge.flagged)}`,
          label: `possible over-merges (${plural(counts.overmerge.rows, "row", "rows")})`,
          finding: counts.overmerge.flagged > 0 });
      }
      out.push({ value: plural(counts.merged, "group", "groups"),
        label: `already under one ${id} (${plural(counts.merged_rows, "row", "rows")})`, finding: false });
    } else {
      out.push({ value: plural(counts.groups, "group", "groups"),
        label: `may be one doctor (${plural(counts.grouped_rows, "row", "rows")})`, finding: counts.groups > 0 });
    }
    // Profiles saved before PAN conflicts were counted by PAN have no such count.
    if (counts.pan_conflict_pans !== undefined) {
      out.push({ value: plural(counts.pan_conflict_pans, "PAN", "PANs"),
        label: `on different names (${plural(counts.pan_conflict_rows, "row", "rows")}, not grouped)`, finding: false });
    }
    out.push({ value: plural(counts.shared_contact, "pair", "pairs"),
      label: "share a contact, names differ (not grouped)", finding: false });
    return out;
  }

  // One line for the profile export (counts only): profile-export.js duplicateSummary().
  function exportLine(counts) {
    const E = root.OpenProfileExport || (typeof require === "function" ? require("./profile-export.js") : null);
    return E.duplicateSummary(counts);
  }

  // The message when the check fails; the profile on the page is not touched.
  function failureMessage(error) {
    const message = text(error && error.message ? error.message : error);
    const outOfMemory = /out of memory|memory access out of bounds|allocation|Array buffer/i.test(message);
    return outOfMemory
      ? "The browser ran out of memory during the duplicate check. The profile above is unchanged. " +
        "Try again with fewer columns (leave the address out), or split the file."
      : `The duplicate check failed: ${message}. The profile above is unchanged.`;
  }

  // ------------------------------------------------------------ DOM helpers

  function make(doc, tag, props, ...children) {
    const node = doc.createElement(tag);
    for (const [key, value] of Object.entries(props || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key === "className") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key === "on") for (const [event, fn] of Object.entries(value)) node.addEventListener(event, fn);
      else if (key in node && typeof node[key] !== "function" && !key.startsWith("aria") && key !== "role") node[key] = value;
      else node.setAttribute(key, value === true ? "" : String(value));
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child);
    }
    return node;
  }

  function table(doc, label, headers, rows, numeric = []) {
    const t = make(doc, "table", { className: "key-repeats", "aria-label": label });
    const head = t.createTHead().insertRow();
    headers.forEach((h, i) => head.append(make(doc, "th", { className: numeric.includes(i) ? "num" : null, text: h })));
    const body = t.createTBody();
    for (const row of rows) {
      const tr = body.insertRow();
      row.forEach((cell, i) => {
        const td = tr.insertCell();
        const value = cell && typeof cell === "object" ? cell.text : cell;
        td.textContent = text(value);
        const cls = [numeric.includes(i) ? "num" : "", cell && typeof cell === "object" && cell.cls ? cell.cls : ""]
          .filter(Boolean).join(" ");
        if (cls) td.className = cls;
      });
    }
    return t;
  }

  // ------------------------------------------------------------ columns

  const ROLE_FIELDS = [
    ["name", "Name"], ["mobile", "Mobile"], ["email", "Email"], ["pan", "PAN"], ["pin", "PIN / zip code"],
    ["specialty", "Specialty (lowers the grade)"], ["city", "City (shown, and names a block without a PIN)"],
    ["state", "State (shown only)"], ["address", "Address (optional, slower)"],
  ];
  const NONE = "";

  // The columns shown for a row, in this order; each with the role it has.
  function shownColumns(settings) {
    const roles = settings.roles || {};
    const out = [];
    const add = (column, role) => { if (column && !out.some((c) => c.column === column)) out.push({ column, role }); };
    add(settings.id, "id");
    add(settings.id2, "id2");
    if (roles.name) add(roles.name, "name");
    else if (roles.name_parts) ["first", "middle", "last"].forEach((p) => add(roles.name_parts[p], "name"));
    for (const role of ["mobile", "email", "pan", "pin", "specialty", "city"]) add(roles[role], role);
    if (settings.address_on) add(roles.address, "address");
    return out;
  }

  const CLEANERS = {
    mobile: (v) => D.normMobile(v), email: (v) => D.normEmail(v), pan: (v) => D.normPan(v),
    pin: (v) => D.normPin(v), name: (v) => D.normName(v) || null, specialty: (v) => D.normSpec(v),
    id: (v) => D.normId(v), id2: (v) => D.normId(v), city: (v) => D.normSpec(v),
  };

  // Rows of a group as table rows; a value another row of the group shares is marked.
  function rowTable(doc, label, rids, details, settings, lead) {
    const cols = shownColumns(settings);
    const clean = (role, v) => (CLEANERS[role] ? CLEANERS[role](v) : null);
    const cleaned = rids.map((rid) => cols.map((c) => clean(c.role, (details[rid] || {})[c.column])));
    const headers = (lead ? [lead.header] : []).concat(["Row"], cols.map((c) => c.column));
    const rows = rids.map((rid, r) => (lead ? [lead.value(rid)] : []).concat([rid], cols.map((c, i) => {
      const value = text((details[rid] || {})[c.column]);
      const mine = cleaned[r][i];
      const shared = c.role !== "id" && c.role !== "id2" && mine !== null && mine !== undefined && mine !== ""
        && cleaned.some((other, j) => j !== r && other[i] === mine);
      return shared ? { text: value, cls: "match" } : value;
    })));
    return table(doc, label, headers, rows, [lead ? 1 : 0]);
  }

  const nameOf = (rid, details, settings) => {
    const roles = settings.roles || {};
    const row = details[rid] || {};
    if (roles.name) return text(row[roles.name]).trim();
    if (roles.name_parts) return ["first", "middle", "last"].map((p) => text(row[roles.name_parts[p]]).trim()).filter(Boolean).join(" ");
    return "";
  };

  // ------------------------------------------------------------ views

  function clear(parts) {
    parts.details.replaceChildren();
    parts.headline.classList.remove("has-issue");
    parts.panel.classList.remove("hidden");
  }

  // Excel profile: the check needs a CSV file.
  function renderExcel(doc, parts) {
    clear(parts);
    parts.note.textContent = "";
    parts.headline.textContent = "";
    parts.headline.classList.add("hidden");
    parts.details.append(make(doc, "div", { className: "rel-note", text: CSV_ONLY }));
  }

  // A saved profile: its counts only.
  function renderSaved(doc, parts, counts) {
    clear(parts);
    parts.headline.classList.remove("hidden");
    if (!counts) {
      parts.note.textContent = "from the saved profile";
      parts.headline.textContent = "Duplicate check not run";
      parts.details.append(make(doc, "p", { className: "dup-privacy", text: NOT_RUN_SAVED }));
      return;
    }
    parts.note.textContent = ["from the saved profile",
      counts.id_column ? `compared against ${counts.id_column}` : "no ID column"].join(" \u00b7 ");
    parts.headline.textContent = headline(counts);
    parts.headline.classList.toggle("has-issue", hasFinding(counts));
    parts.details.append(countTiles(doc, counts), make(doc, "p", { className: "dup-privacy", text: SAVED_NOTE }));
  }

  function countTiles(doc, counts) {
    return make(doc, "div", { className: "dup-counts" }, tiles(counts).map((t) =>
      make(doc, "div", { className: t.finding ? "dup-count is-finding" : "dup-count" },
        make(doc, "strong", { text: t.value }), make(doc, "span", { text: t.label }))));
  }

  // The "Columns used" form. info: { columns, detected, idChoice }; settings: the current choice.
  function columnsForm(doc, info, settings, onRun, runLabel) {
    const box = make(doc, "div", { className: "dup-columns-panel hidden", id: "dupColumnsPanel" });
    box.append(make(doc, "div", { className: "rel-section-title", text: "Columns used (detected; change and find again)" }));
    const grid = make(doc, "div", { className: "dup-columns" });
    const selects = {};
    const select = (key, label, current, extra = []) => {
      const s = make(doc, "select", { "data-role": key, "aria-label": label });
      const options = extra.concat(info.columns.map((c) => [c, c]), [[NONE, "(none)"]]);
      for (const [value, shown] of options) {
        const o = make(doc, "option", { value, text: shown });
        if (value === (current || NONE)) o.selected = true;
        s.append(o);
      }
      selects[key] = s;
      grid.append(make(doc, "label", {}, make(doc, "span", { text: label }), s));
    };
    const roles = settings.roles || {};
    const parts = info.detected.roles.name_parts;
    for (const [role, label] of ROLE_FIELDS) {
      if (role === "name") {
        const partsLabel = parts ? `(name parts: ${["first", "middle", "last"].map((p) => parts[p]).filter(Boolean).join(" + ")})` : null;
        select("name", label, roles.name || (roles.name_parts ? "__parts" : NONE), partsLabel ? [["__parts", partsLabel]] : []);
      } else select(role, label, role === "address" && !settings.address_on ? NONE : roles[role]);
    }
    select("id", "Compare against (ID)", settings.id);
    select("id2", "Second ID (shown only)", settings.id2);
    const check = (key, label, on) => {
      const input = make(doc, "input", { type: "checkbox", "data-role": key });
      input.checked = Boolean(on);
      selects[key] = input;
      grid.append(make(doc, "label", { className: "dup-check" }, input, make(doc, "span", { text: label })));
    };
    check("weak", "Group \"same name and PIN only\" pairs", settings.weak);
    check("shared", "Group pairs that share a contact but have different names", settings.shared);
    check("merged", MERGED_SWITCH, settings.merged);
    box.append(grid);
    const read = () => {
      const value = (key) => selects[key].value || null;
      const name = value("name");
      const next = {
        roles: {
          name: name && name !== "__parts" ? name : null,
          name_parts: name === "__parts" ? parts : null,
          mobile: value("mobile"), email: value("email"), pan: value("pan"), pin: value("pin"),
          specialty: value("specialty"), city: value("city"), state: value("state"), address: value("address"),
        },
        id: value("id"), id2: value("id2") === value("id") ? null : value("id2"),
        weak: selects.weak.checked, shared: selects.shared.checked, merged: selects.merged.checked,
      };
      next.address_on = Boolean(next.roles.address);
      return next;
    };
    box.append(make(doc, "div", {}, make(doc, "button", {
      className: "button button-primary button-small", type: "button", text: runLabel,
      on: { click: () => onRun(read()) },
    })));
    return box;
  }

  function columnsToggle(doc, box) {
    const button = make(doc, "button", {
      className: "button button-secondary button-small", type: "button", text: "Columns used",
      "aria-expanded": "false", "aria-controls": "dupColumnsPanel",
    });
    button.addEventListener("click", () => {
      const open = box.classList.toggle("hidden") === false;
      button.setAttribute("aria-expanded", String(open));
    });
    return button;
  }

  // Whether the settings can run: a name and at least one of mobile, email, PAN, PIN.
  function ready(settings) {
    const r = settings.roles || {};
    return Boolean((r.name || r.name_parts) && (r.mobile || r.email || r.pan || r.pin));
  }

  function detectedLine(doc, settings) {
    const r = settings.roles || {};
    const items = [];
    if (r.name) items.push(["name", r.name]);
    else if (r.name_parts) items.push(["name", ["first", "middle", "last"].map((p) => r.name_parts[p]).filter(Boolean).join(" + ")]);
    for (const role of ["mobile", "email", "pan", "pin", "specialty"]) if (r[role]) items.push([role === "pan" ? "PAN" : role === "pin" ? "PIN" : role, r[role]]);
    if (!items.length) return make(doc, "div", { text: "No name, mobile, email, PAN or PIN column was found." });
    const line = make(doc, "div", {}, "Using: ");
    items.forEach(([role, column], i) => {
      line.append(`${i ? ", " : ""}${role} `, make(doc, "b", { text: column }));
    });
    line.append(".");
    return line;
  }

  // Before running. info: { columns, detected, idChoice, fileSize, message }; handlers: { run }.
  function renderStart(doc, parts, info, settings, handlers, message) {
    clear(parts);
    parts.headline.classList.remove("hidden");
    parts.note.textContent = "not run yet";
    parts.headline.textContent = START_HEADLINE;
    const pick = make(doc, "div", { className: "dup-idpick" });
    const idSelect = make(doc, "select", { id: "dupIdPick" });
    for (const [value, shown] of info.columns.map((c) => [c, c === info.idChoice.suggested ? `${c} (suggested)` : c]).concat([[NONE, "(none)"]])) {
      const o = make(doc, "option", { value, text: shown });
      if (value === (settings.id || NONE)) o.selected = true;
      idSelect.append(o);
    }
    idSelect.addEventListener("change", () => { settings.id = idSelect.value || null; });
    pick.append(make(doc, "label", { htmlFor: "dupIdPick" }, make(doc, "b", { text: "Compare against" })), idSelect,
      make(doc, "span", { className: "hint", text: info.idChoice.why }));
    parts.details.append(pick, detectedLine(doc, settings));
    if (!ready(settings)) {
      parts.details.append(make(doc, "div", { className: "rel-note warn",
        text: info.detected.message || "Duplicate check needs a name column and at least one of mobile, email, PAN or PIN. Pick them under Columns used." }));
    }
    parts.details.append(make(doc, "div", { className: "rel-note",
      text: "Runs in this browser and is never started on its own. The profiling engine is closed first and the file " +
        "is read again, so the profile above stays as it is." +
        (info.fileSize > 100 * 1024 * 1024 ? " Large file: this can take a minute or more." : "") }));
    if (message) parts.details.append(make(doc, "div", { className: `inline-message ${message.type || ""}`.trim(), role: "status", text: message.text }));
    const form = columnsForm(doc, info, settings, (next) => handlers.run(next), "Find duplicates");
    const run = make(doc, "button", {
      className: "button button-primary button-small", type: "button", id: "dupFindButton", text: "Find duplicates",
      on: { click: () => handlers.run({ ...settings, id: idSelect.value || null }) },
    });
    run.disabled = !ready(settings);
    parts.details.append(make(doc, "div", { className: "dup-toolbar" }, run, columnsToggle(doc, form)), form);
    return run;
  }

  // While running: the status, elapsed time and Cancel.
  function renderRunning(doc, parts, onCancel) {
    clear(parts);
    parts.headline.classList.remove("hidden");
    parts.note.textContent = "running";
    parts.headline.textContent = "Finding duplicates...";
    const status = make(doc, "div", { className: "dup-status", role: "status", "aria-live": "polite", text: "Starting" });
    const progress = make(doc, "progress", { className: "dup-progress", "aria-label": "Duplicate check progress" });
    const cancel = make(doc, "button", { className: "button button-secondary button-small", type: "button",
      id: "dupCancelButton", text: "Cancel", on: { click: () => { cancel.disabled = true; onCancel(); } } });
    progress.max = 7;   // the seven steps findDuplicates() reports
    progress.value = 0;
    parts.details.append(status, progress, make(doc, "div", { className: "dup-toolbar" }, cancel));
    return { status, progress, cancel };
  }

  // ------------------------------------------------------------ the result

  const LIST_TITLES = {
    shared_contact: (k) => `Share a contact, but the names differ: may be family or colleagues (${plural(k, "pair", "pairs")})`,
    weak: (k) => `Same name and PIN only, nothing else to confirm (${plural(k, "pair", "pairs")})`,
    diff_pan: (k) => `Same name, but different PANs (${plural(k, "pair", "pairs")}, not grouped)`,
    spec_lowered: (k) => `Different specialty: lowered below "possible" (${plural(k, "pair", "pairs")}, not grouped)`,
  };

  const OVERMERGE_LABELS = {
    diff_pan: "Different PAN", diff_mob: "Different mobile", diff_email: "Different email",
    diff_spec: "Different specialty", shared_word: "Names share one word (may be a name change)",
    nothing_to_compare: "Nothing to compare but the names", shared_over_cap: "Shared value on too many rows (not counted)",
    shared_placeholder: "Shared placeholder value (not counted)", shared_unknown: "Shared value with no row count (not counted)",
  };

  const KIND_LABELS = { mobile: "mobile", email: "email", pan: "PAN" };

  function pairLine(doc, p, result) {
    const d = result.details, s = result.settings;
    const names = [nameOf(p.a, d, s), nameOf(p.b, d, s)].filter(Boolean).join(" / ");
    return make(doc, "div", {}, make(doc, "b", { text: names || `Rows ${p.a} and ${p.b}` }),
      `${names ? `, rows ${p.a} and ${p.b}` : ""} (${p.grouped ? "grouped" : "not grouped"}): ${p.reason}`);
  }

  // " a, b and c"
  const rowWords = (rows) => (rows.length < 2 ? String(rows[0]) : `${rows.slice(0, -1).join(", ")} and ${rows[rows.length - 1]}`);

  // One line per PAN on rows with different names, 50 at a time.
  function panBlock(doc, result) {
    const groups = result.pan_conflicts || [];
    if (!groups.length) return null;
    const d = result.details, s = result.settings;
    const line = (g) => {
      const names = [...new Set(g.rows.map((r) => nameOf(r, d, s)).filter(Boolean))].join(" / ");
      return make(doc, "div", {}, make(doc, "b", { text: names || "Rows" }),
        `${names ? ", rows" : ""} ${rowWords(g.rows)}: same PAN, different names`);
    };
    const rows = groups.reduce((sum, g) => sum + g.rows.length, 0);
    return make(doc, "details", { className: "rel-tendencies" },
      make(doc, "summary", { text: "Same PAN on different names: one of the PANs is probably wrong " +
        `(${plural(groups.length, "PAN", "PANs")}, ${plural(rows, "row", "rows")}, not grouped)` }),
      make(doc, "div", { className: "dup-left-out" }, paged(doc, groups, line, "PANs")));
  }

  // Tiers whose full list comes with their grouping switch.
  const LIST_SWITCHES = new Set(["weak", "shared_contact"]);
  const MERGED_SWITCH = "Show all groups already under one ID";

  // A list is complete (shown 50 at a time) or, for a tier not switched on,
  // the first examples plus how many more were counted (result.list_totals).
  function listBlock(doc, key, list, result, extra) {
    if (!list.length) return null;
    const totals = result.list_totals || {};
    const total = Math.max(totals[key] !== undefined ? totals[key] : list.length, list.length);
    const line = (p) => pairLine(doc, p, result);
    const box = make(doc, "div", { className: "dup-left-out" });
    if (total > list.length) {
      box.append(...list.slice(0, LIST_LIMIT).map(line));
      const how = LIST_SWITCHES.has(key) ? " To list them all, switch on this grouping under Columns used and find duplicates again." : "";
      box.append(make(doc, "div", { text: `${n(total - Math.min(list.length, LIST_LIMIT))} more are counted but not listed.${how}` }));
    } else box.append(paged(doc, list, line, "pairs"));
    if (extra) box.append(extra);
    return make(doc, "details", { className: "rel-tendencies" }, make(doc, "summary", { text: LIST_TITLES[key](total) }), box);
  }

  function leftOutBlock(doc, left) {
    if (!left) return null;
    const lines = [];
    const cap = D.limit("contact_cap").rows;
    const overCap = left.over_cap || [];
    const overCapLine = (v) => make(doc, "div", {}, `${KIND_LABELS[v.kind] || v.kind} `, make(doc, "b", { text: text(v.value) }),
      ` appears on ${n(v.rows)} rows (over ${cap}): not used as evidence. Probably a clinic or switchboard value.`);
    for (const [kind, count] of Object.entries(left.invalid || {})) {
      if (count) lines.push(make(doc, "div", { text: `${plural(count, `${KIND_LABELS[kind] || kind} value`, `${KIND_LABELS[kind] || kind} values`)} not in a valid shape or a placeholder: not used.` }));
    }
    if (left.name_blocks_over_cap) {
      lines.push(make(doc, "div", { text: `${plural(left.name_blocks_over_cap, "name block", "name blocks")} (PIN and first letters) over ` +
        `${D.limit("name_block_cap").rows} rows (${plural(left.name_block_rows_over_cap, "row", "rows")}): names in them are compared only through a shared contact.` }));
    }
    const items = overCap.length + lines.length;
    if (!items) return null;
    return make(doc, "details", { className: "rel-tendencies" },
      make(doc, "summary", { text: `Not used as evidence (${plural(items, "item", "items")})` }),
      make(doc, "div", { className: "dup-left-out" }, overCap.length ? paged(doc, overCap, overCapLine, "values") : null, lines));
  }

  function idTag(doc, group, result) {
    const s = result.settings;
    if (!s.id) return null;
    const ids = [...new Set(group.rows.map((r) => text((result.details[r] || {})[s.id]).trim()))];
    if (group.status === "merged") {
      const second = s.id2 ? [...new Set(group.rows.map((r) => text((result.details[r] || {})[s.id2]).trim()))] : [];
      return make(doc, "span", { className: "mdm-tag is-merged",
        text: `already under one ${s.id} (${ids[0]}${second.length > 1 ? `; ${s.id2}s ${second.join(", ")}` : ""})` });
    }
    return make(doc, "span", { className: "mdm-tag", text: `${ids.length} different ${idWord(s.id, ids.length)}` });
  }

  const GRADE_LABELS = { strong: "Strong", possible: "Possible", weak: "Name and PIN", shared_contact: "Shared contact",
    check: "Not enough data" };

  function groupNode(doc, group, result, open) {
    const why = group.links.find((l) => l.grade === "strong") || group.links[0];
    const node = make(doc, "details", { className: "dup-cluster" },
      make(doc, "summary", {},
        make(doc, "span", { className: `grade grade-${group.grade}`, text: GRADE_LABELS[group.grade] || group.grade }),
        make(doc, "b", { text: plural(group.rows.length, "row", "rows") }),
        idTag(doc, group, result),
        why ? make(doc, "span", { className: "dup-why", text: why.reason }) : null));
    let built = false;
    const build = () => {
      if (built) return;
      built = true;
      const links = make(doc, "ul", { className: "dup-links" }, group.links.map((l) =>
        make(doc, "li", {}, make(doc, "b", { text: `Rows ${l.a} and ${l.b} (${(GRADE_LABELS[l.grade] || l.grade).toLowerCase()}):` }), ` ${l.reason}`)));
      node.append(make(doc, "div", { className: "dup-body" },
        rowTable(doc, "Rows in this group", group.rows, result.details, result.settings), links));
    };
    node.addEventListener("toggle", () => { if (node.open) build(); });
    if (open) { node.open = true; build(); }
    return node;
  }

  function overmergeNode(doc, f, result, open) {
    const s = result.settings;
    const partOf = new Map();
    f.parts.forEach((p, i) => p.forEach((r) => partOf.set(r, i + 1)));
    const node = make(doc, "details", { className: "dup-cluster" },
      make(doc, "summary", {},
        make(doc, "span", { className: `grade grade-${f.grade}`, text: GRADE_LABELS[f.grade] }),
        make(doc, "b", { text: text(f.id) }),
        make(doc, "span", { className: "mdm-tag", text: `${plural(f.rows.length, "row", "rows")} in ${n(f.parts.length)} parts` }),
        make(doc, "span", { className: "dup-why", text: f.reason })));
    let built = false;
    const build = () => {
      if (built) return;
      built = true;
      const shown = { ...s, id: null };
      node.append(make(doc, "div", { className: "dup-body" }, rowTable(doc, `Rows under ${text(f.id)}`, f.rows, result.details, shown,
        { header: "Part", value: (rid) => partOf.get(rid) })));
    };
    node.addEventListener("toggle", () => { if (node.open) build(); });
    if (open) { node.open = true; build(); }
    return node;
  }

  // A list shown PAGE items at a time, with "Show more".
  function paged(doc, items, makeNode, label) {
    const list = make(doc, "div", { className: "dup-list" });
    let shown = 0;
    const more = make(doc, "button", { className: "button button-secondary button-small", type: "button" });
    const moreRow = make(doc, "div", { className: "dup-more" }, more);
    const step = () => {
      const next = items.slice(shown, shown + PAGE);
      next.forEach((item, i) => list.append(makeNode(item, shown + i < 3)));
      shown += next.length;
      more.textContent = `Show ${n(Math.min(PAGE, items.length - shown))} more ${label} (${n(shown)} of ${n(items.length)} shown)`;
      moreRow.classList.toggle("hidden", shown >= items.length);
    };
    more.addEventListener("click", step);
    step();
    return make(doc, "div", {}, list, moreRow);
  }

  function evidenceTable(doc, links) {
    const kinds = [["pan", "Same PAN"], ["mobile", "Same mobile"], ["email", "Same email"]];
    const grades = [...new Set(Object.values(links || {}).flatMap((g) => Object.keys(g)))];
    const order = ["strong", "possible", "weak", "shared_contact"].filter((g) => grades.includes(g) || g === "strong" || g === "possible");
    const rows = kinds.filter(([k]) => links && links[k]).map(([k, label]) => [label, ...order.map((g) => n((links[k] || {})[g]))]);
    if (!rows.length) return null;
    return table(doc, "Links by evidence", ["Evidence in the link"].concat(order.map((g) => GRADE_LABELS[g])), rows,
      order.map((_, i) => i + 1));
  }

  function filterBar(doc, labels, onPick) {
    const bar = make(doc, "div", { className: "dup-filter", role: "group", "aria-label": labels.title });
    const buttons = labels.items.map(([value, label], i) => make(doc, "button", {
      type: "button", "aria-pressed": i === 0 ? "true" : "false", text: label,
      on: { click: () => {
        buttons.forEach((b) => b.setAttribute("aria-pressed", String(b === buttons[i])));
        onPick(value);
      } },
    }));
    bar.append(...buttons);
    return bar;
  }

  function gradingTable(doc, rows) {
    return make(doc, "details", { className: "dup-cluster" },
      make(doc, "summary", {}, make(doc, "b", { text: "How matches are graded" }),
        make(doc, "span", { className: "dup-why", text: "the numbers used above, all from one settings object" })),
      make(doc, "div", { className: "dup-body" },
        table(doc, "How matches are graded", ["Rule", "Value"], rows.map((r) => [r.rule, r.value]))));
  }

  function overmergeBlock(doc, result) {
    const om = result.overmerge;
    const id = result.settings.id;
    if (!om) return null;
    const s = om.summary;
    const box = make(doc, "div", { className: "dup-sub", "aria-labelledby": "dupOmHeadline" },
      make(doc, "div", { className: "section-kicker", text: "POSSIBLE OVER-MERGES" }));
    const head = make(doc, "h3", { className: "key-headline", id: "dupOmHeadline" });
    head.textContent = s.flagged
      ? `${n(s.flagged)} ${idWord(id, s.flagged)} ${s.flagged === 1 ? "holds" : "hold"} rows with nothing linking them ` +
        `(${plural(s.rows, "row", "rows")}): ${n(s.strong)} strong, ${n(s.possible)} possible`
      : `No ${id} holds rows with nothing linking them`;
    head.classList.toggle("has-issue", s.flagged > 0);
    const range = D.limit("overmerge_rows");
    box.append(head, make(doc, "div", { className: "rel-note",
      text: `Checked: ${n(s.checked)} ${idWord(id, s.checked)} on ${range.min} to ${range.max} rows. Rows under one ${id} are ` +
        "linked when they share a PAN, mobile or email, or the names are similar or the initials match. " +
        `An ${id} whose rows fall into 2 or more unlinked parts is listed when the parts show a real difference: ` +
        "a different PAN, mobile, email or specialty, or no name word in common. \"Strong\" means a different PAN, " +
        "or no name word in common and a different mobile or email." }));
    const reasons = Object.entries(s.reasons || {}).sort((a, b) => b[1] - a[1]);
    if (reasons.length) {
      box.append(table(doc, "Over-merge reasons", ["Reason, between unlinked parts", idWord(id, 2)],
        reasons.map(([k, count]) => [OVERMERGE_LABELS[k] || k.replace(/_/g, " "), n(count)]), [1]));
    }
    if (om.over_limit.length) {
      box.append(make(doc, "details", { className: "dup-cluster" },
        make(doc, "summary", {}, make(doc, "span", { className: "grade grade-check", text: "Not compared" }),
          make(doc, "b", { className: "warn-text", text: D.overLimitMessage(om.over_limit.length, id) })),
        make(doc, "div", { className: "dup-body" },
          paged(doc, om.over_limit, (o) => make(doc, "div", { className: "dup-over-limit" },
            make(doc, "b", { text: text(o.id) }), `: ${plural(o.rows, "row", "rows")}`), idWord(id, 2)),
          make(doc, "p", { className: "dup-privacy",
            text: `These ${idWord(id, 2)} are shown only here. Saved profiles and exports keep only their number (${n(om.over_limit.length)}).` }))));
    }
    if (om.flagged.length) box.append(paged(doc, om.flagged, (f, open) => overmergeNode(doc, f, result, open), idWord(id, 2)));
    const unsure = om.not_confirmed || [];
    if (s.not_confirmed) {
      const more = s.not_confirmed - unsure.length;
      box.append(make(doc, "details", { className: "dup-cluster" },
        make(doc, "summary", {}, make(doc, "span", { className: "grade grade-check", text: GRADE_LABELS.check }),
          make(doc, "b", { text: `${n(s.not_confirmed)} ${idWord(id, s.not_confirmed)}: not enough data to confirm ` +
            `(${plural(s.not_confirmed_rows, "row", "rows")}), not counted as over-merges` })),
        make(doc, "div", { className: "dup-body" },
          make(doc, "p", { className: "rel-note", text: "Rows with nothing linking them, but the names share a word and " +
            "nothing else can be compared." + (more > 0 ? ` The first ${n(unsure.length)} are shown; ${n(more)} more are counted but not listed.` : "") }),
          paged(doc, unsure, (f, open) => overmergeNode(doc, { ...f, grade: "check" }, result, open), idWord(id, 2)))));
    }
    return box;
  }

  // The result. handlers: { run(settings), download() }; info and settings as in renderStart.
  function renderResult(doc, parts, result, info, handlers) {
    clear(parts);
    parts.headline.classList.remove("hidden");
    const counts = countsOnly(result);
    const s = result.settings;
    parts.note.textContent = `${n(result.rows)} rows checked in ${result.seconds} s \u00b7 ` +
      shownColumns(s).filter((c) => c.role !== "id" && c.role !== "id2").map((c) => c.column).join(", ");
    parts.headline.textContent = headline(counts);
    parts.headline.classList.toggle("has-issue", hasFinding(counts));
    const d = parts.details;

    if (s.id) {
      d.append(make(doc, "div", { className: "dup-idpick" }, make(doc, "b", { text: "Compared against" }), ` ${s.id}`,
        s.id2 ? ` (${s.id2} shown as a second column)` : "",
        make(doc, "span", { className: "hint", text: "Change it under Columns used." })));
    } else {
      d.append(make(doc, "div", { className: "rel-note", text: "No ID column: groups are listed without the merged / different split, and the over-merge check did not run." }));
    }
    d.append(countTiles(doc, counts));
    for (const message of result.messages || []) d.append(make(doc, "div", { className: "rel-note warn", text: message }));
    const evidence = evidenceTable(doc, result.links);
    if (evidence) d.append(evidence);

    // Toolbar: filters, Columns used, download.
    const form = columnsForm(doc, info, s, (next) => handlers.run(next), "Find duplicates again");
    const listBox = make(doc, "div", { className: "dup-groups" });
    const view = { status: s.id ? "different" : "all", strongOnly: false };
    // Groups already under one ID beyond the examples are counted, not listed.
    const mergedMore = s.id ? counts.merged - result.groups.filter((g) => g.status === "merged").length : 0;
    const showGroups = () => {
      const picked = result.groups.filter((g) => (view.status === "all" || g.status === view.status)
        && (!view.strongOnly || g.grade === "strong"));
      const more = mergedMore > 0 && view.status !== "different"
        ? make(doc, "div", { className: "rel-note", text: `${n(mergedMore)} more groups already under one ${s.id} are ` +
          `counted but not listed. To list them all, tick "${MERGED_SWITCH}" under Columns used and find duplicates again.` })
        : null;
      listBox.replaceChildren(...[picked.length
        ? paged(doc, picked, (g, open) => groupNode(doc, g, result, open), "groups")
        : make(doc, "div", { className: "rel-note", text: "No groups to show with these filters." }), more].filter(Boolean));
    };
    const toolbar = make(doc, "div", { className: "dup-toolbar" });
    if (s.id) {
      toolbar.append(filterBar(doc, { title: "Show", items: [
        ["different", `Different ${idWord(s.id, 2)} (${n(counts.different)})`],
        ["merged", `Already merged (${n(counts.merged)})`],
        ["all", `All (${n(counts.groups)})`],
      ] }, (value) => { view.status = value; showGroups(); }));
    }
    toolbar.append(filterBar(doc, { title: "Grade", items: [["all", "Strong and possible"], ["strong", "Strong only"]] },
      (value) => { view.strongOnly = value === "strong"; showGroups(); }));
    toolbar.append(make(doc, "span", { className: "spacer" }), columnsToggle(doc, form));
    const confirmBox = make(doc, "div", { className: "dup-confirm hidden", role: "dialog", "aria-label": "Download the duplicates sheet?" });
    const download = make(doc, "button", { className: "button button-secondary button-small", type: "button",
      text: "Download duplicates sheet", on: { click: () => confirmBox.classList.toggle("hidden") } });
    toolbar.append(download);
    // Groups already under one ID are left out of the sheet unless ticked here.
    const sheetOptions = { includeMerged: false };
    const warning = make(doc, "p", { className: "dup-privacy warn", text: DOWNLOAD_WARNING(sheetRowCount(result, sheetOptions)) });
    const merged = make(doc, "input", { type: "checkbox", on: { change: () => {
      sheetOptions.includeMerged = Boolean(merged.checked);
      warning.textContent = DOWNLOAD_WARNING(sheetRowCount(result, sheetOptions));
    } } });
    merged.checked = false;
    confirmBox.append(make(doc, "b", { text: "Download the duplicates sheet?" }), warning,
      s.id ? make(doc, "label", { className: "dup-check" }, merged, make(doc, "span", { text: `Include groups already under one ${s.id}` })) : null,
      make(doc, "div", { className: "dup-toolbar" },
        make(doc, "button", { className: "button button-primary button-small", type: "button", text: "Download",
          on: { click: () => { confirmBox.classList.add("hidden"); handlers.download({ ...sheetOptions }); } } }),
        make(doc, "button", { className: "button button-secondary button-small", type: "button", text: "Cancel",
          on: { click: () => confirmBox.classList.add("hidden") } })));
    d.append(toolbar, confirmBox, form, listBox);
    showGroups();

    // Large groups: 50 at a time; a group's rows are built when it is opened.
    const largeNode = (large) => {
      const node = make(doc, "details", { className: "dup-cluster" },
        make(doc, "summary", {}, make(doc, "span", { className: "grade grade-check", text: "Check by hand" }),
          make(doc, "b", { text: `${plural(large.rows.length, "row", "rows")} joined by strong links, over ${D.limit("group_cap").rows}` })));
      let built = false;
      node.addEventListener("toggle", () => {
        if (!node.open || built) return;
        built = true;
        node.append(make(doc, "div", { className: "dup-body" }, rowTable(doc, "Rows in this large group", large.rows, result.details, s)));
      });
      return node;
    };
    if ((result.large || []).length) d.append(paged(doc, result.large, largeNode, "large groups"));

    const lists = result.lists || {};
    const notGrouped = (key) => (lists[key] || []);
    d.append(...[
      listBlock(doc, "shared_contact", notGrouped("shared_contact"), result),
      panBlock(doc, result),
      listBlock(doc, "weak", notGrouped("weak"), result),
      listBlock(doc, "diff_pan", notGrouped("diff_pan"), result),
      listBlock(doc, "spec_lowered", notGrouped("spec_lowered").filter((p) => !p.grouped), result),
      leftOutBlock(doc, result.left_out),
    ].filter(Boolean));

    const om = overmergeBlock(doc, result);
    if (om) d.append(om);
    d.append(gradingTable(doc, result.thresholds || D.thresholdRows()),
      make(doc, "p", { className: "dup-privacy", text: PRIVACY_NOTE }));
  }

  // ------------------------------------------------------------ the sheet

  const panGroups = (result) => result.pan_conflicts || [];

  // What the sheet lists. Groups already under one ID are left out unless
  // options.includeMerged; each sheet keeps at most options.cap (SHEET_LIMIT)
  // groups, over-merges or PANs: different IDs first, then strong first;
  // PANs on the most rows first (their order already).
  function sheetPlan(result, options = {}) {
    const s = result.settings || {};
    const cap = options.cap || SHEET_LIMIT;
    const ranked = (items, rank) => items.map((item, i) => [item, i])
      .sort((x, y) => rank(x[0]) - rank(y[0]) || x[1] - y[1]).map((x) => x[0]);
    const all = result.groups || [];
    const sum = result.summary || {};
    const total = sum.groups !== undefined ? Math.max(sum.groups, all.length) : all.length;
    const mergedListed = all.filter((g) => g.status === "merged").length;
    const mergedOut = Boolean(s.id) && !options.includeMerged;
    const eligible = mergedOut ? all.filter((g) => g.status !== "merged") : all;
    const groups = ranked(eligible, (g) => (g.status === "merged" ? 2 : 0) + (g.grade === "strong" ? 0 : 1)).slice(0, cap);
    const flaggedAll = (result.overmerge && result.overmerge.flagged) || [];
    const flagged = ranked(flaggedAll, (f) => (f.grade === "strong" ? 0 : 1)).slice(0, cap);
    const pansAll = panGroups(result);
    return {
      cap, groups, flagged, pans: pansAll.slice(0, cap),
      totals: { groups: total, flagged: flaggedAll.length, pans: pansAll.length },
      mergedLeftOut: mergedOut && eligible.length < total,
      mergedExamples: Boolean(s.id) && !mergedOut && mergedListed < (sum.merged || 0),
      capped: { groups: eligible.length > cap, flagged: flaggedAll.length > cap, pans: pansAll.length > cap },
    };
  }

  function sheetRowCount(result, options) {
    const plan = sheetPlan(result, options);
    const rows = new Set();
    for (const g of plan.groups) g.rows.forEach((r) => rows.add(r));
    for (const f of plan.flagged) f.rows.forEach((r) => rows.add(r));
    for (const g of plan.pans) g.rows.forEach((r) => rows.add(r));
    return rows.size;
  }

  // The duplicates workbook: Summary, Groups, Over-merges, PAN conflicts.
  // IDs over the over-merge limit appear only as a count.
  function duplicateSheets(result, fileName, generatedAt, options) {
    const s = result.settings;
    const plan = sheetPlan(result, options);
    const listed = (shown, total, notes) => `${n(shown)} of ${n(total)}` +
      (notes.filter(Boolean).length ? ` (${notes.filter(Boolean).join("; ")})` : "");
    const first = (key, order) => (plan.capped[key] ? `first ${n(plan.cap)}: ${order}` : null);
    const counts = countsOnly(result);
    const cols = shownColumns(s);
    const header = (labels) => labels.map((h) => ({ value: h, style: "header" }));
    const values = (rid, list) => list.map((c) => text((result.details[rid] || {})[c.column]));

    const summary = [
      [{ value: `Possible duplicate records - ${fileName || "file"}`, style: "title" }],
      header(["Item", "Value"]),
      ["Rows checked", counts.rows],
      ["Compared against (ID)", s.id || "(none)"],
      ["Columns used", counts.columns_used.join(", ")],
      ["Headline", headline(counts)],
      ["Groups", counts.groups],
      ["Rows in groups", counts.grouped_rows],
    ];
    if (s.id) {
      summary.push([`Groups under different ${idWord(s.id, 2)}`, counts.different], ["Rows in them", counts.different_rows],
        [`Groups already under one ${s.id}`, counts.merged], ["Rows in them", counts.merged_rows]);
    }
    summary.push(["Groups listed on the Groups sheet", listed(plan.groups.length, plan.totals.groups, [
      plan.mergedLeftOut ? `groups already under one ${s.id} left out` : null,
      plan.mergedExamples ? `only the first ${n(D.limit("list_examples").count)} groups already under one ${s.id}; ` +
        `tick "${MERGED_SWITCH}" under Columns used to list them all` : null,
      first("groups", `${s.id ? `different ${idWord(s.id, 2)} first, ` : ""}strong first`)])]);
    summary.push(["Strong groups", counts.strong], ["Possible groups", counts.possible],
      ["Same PAN on different names (PANs, not grouped)", counts.pan_conflict_pans],
      ["Rows with those PANs", counts.pan_conflict_rows],
      ["PANs listed on the PAN conflicts sheet", listed(plan.pans.length, plan.totals.pans, [first("pans", "most rows first")])],
      ["Share a contact, names differ (pairs, not grouped)", counts.shared_contact]);
    if (counts.overmerge) {
      const o = counts.overmerge;
      summary.push([`${idWord(s.id, 2)} checked for over-merges`, o.checked], ["Possible over-merges", o.flagged],
        ["Rows in them", o.rows], ["Not enough data to confirm (not over-merges, not listed)", o.not_confirmed],
        [`${idWord(s.id, 2)} over ${D.limit("overmerge_rows").max} rows (not compared)`, o.over_limit],
        ["Over-merges listed on the Over-merges sheet", listed(plan.flagged.length, plan.totals.flagged, [first("flagged", "strong first")])]);
    }
    for (const m of result.messages || []) summary.push(["Note", m]);
    summary.push(["Run time (s)", counts.seconds]);
    if (generatedAt) summary.push(["Generated", generatedAt]);
    summary.push([""], [{ value: "How matches are graded", style: "header" }, { value: "Value", style: "header" }]);
    for (const r of result.thresholds || D.thresholdRows()) summary.push([r.rule, r.value]);

    const groups = [header(["Group", "Grade", "Status", "Row"].concat(cols.map((c) => c.column), ["Why"]))];
    plan.groups.forEach((g, i) => {
      const why = (g.links.find((l) => l.grade === "strong") || g.links[0] || {}).reason || "";
      for (const rid of g.rows) {
        groups.push([i + 1, g.grade, s.id ? (g.status === "merged" ? `already under one ${s.id}` : `different ${idWord(s.id, 2)}`) : "",
          rid].concat(values(rid, cols), [why]));
      }
    });

    const omCols = cols.filter((c) => c.role !== "id");
    const overmerges = [header([s.id || "ID", "Grade", "Part", "Row"].concat(omCols.map((c) => c.column), ["Reason"]))];
    for (const f of plan.flagged) {
      f.parts.forEach((part, p) => part.forEach((rid) => {
        overmerges.push([text(f.id), f.grade, p + 1, rid].concat(values(rid, omCols), [f.reason]));
      }));
    }

    const pans = [header(["PAN", "Row"].concat(cols.map((c) => c.column), ["Reason"]))];
    plan.pans.forEach((g, i) => {
      const why = `same PAN on ${g.rows.length} rows with different names: one PAN is probably wrong`;
      for (const rid of g.rows) pans.push([i + 1, rid].concat(values(rid, cols), [why]));
    });

    const widths = (count) => [10, 10, 14, 8].concat(Array(count).fill(18), [60]);
    return [
      { name: "Summary", rows: summary, widths: [60, 60], freezeRows: 2 },
      { name: "Groups", rows: groups, widths: widths(cols.length), freezeRows: 1 },
      { name: "Over-merges", rows: overmerges, widths: widths(omCols.length), freezeRows: 1 },
      { name: "PAN conflicts", rows: pans, widths: [8, 8].concat(Array(cols.length).fill(18), [60]), freezeRows: 1 },
    ];
  }

  const api = {
    CSV_ONLY, SAVED_NOTE, NOT_RUN_SAVED, START_HEADLINE, PRIVACY_NOTE, DOWNLOAD_WARNING, PAGE, SAMPLE_BYTES,
    parseSample, sampleColumns, countsOnly, headline, hasFinding, tiles, exportLine, failureMessage, ready,
    SHEET_LIMIT, shownColumns, sheetRowCount, duplicateSheets,
    renderExcel, renderSaved, renderStart, renderRunning, renderResult,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfileDuplicatePanel = api;
})(typeof window !== "undefined" ? window : this);
