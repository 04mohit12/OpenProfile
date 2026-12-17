// The drill-down panel: the values behind one count in the inspector.
//
// Pure rendering; app.js decides which view to show and runs the scan.
// Values live only in the page while it is open: nothing here touches
// browser storage. ASCII-only source: marks are written as \u escapes.
(function (root) {
  "use strict";

  const LEGEND = "Spaces you could not see are shown as \u00b7 (space), \u237d (other space), \u21b5 (line break).";
  const EXCEL_NOTE = "For sensitive data, save as CSV instead.";

  function fmt(n) {
    return Number(n || 0).toLocaleString("en-US");
  }

  function sizeText(bytes) {
    const n = Number(bytes) || 0;
    if (n >= 1024 * 1024 * 1024) return `${(n / (1024 * 1024 * 1024)).toFixed(1)} GB`;
    if (n >= 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
    if (n >= 1024) return `${Math.round(n / 1024)} KB`;
    return `${n} bytes`;
  }

  function share(count, total) {
    if (!total) return "";
    const pct = (count / total) * 100;
    return `${pct >= 10 || pct === 0 ? pct.toFixed(0) : pct.toFixed(1)}%`;
  }

  // One or more items of a result as one list (outliers: low and high together).
  // Returns null when the result has none of them (the count is 0).
  function combine(result, ids) {
    const items = (result && result.items) || {};
    const found = ids.map((id) => items[id]).filter(Boolean);
    const out = { count: 0, distinct: 0, values: [] };
    found.forEach((item) => {
      out.count += Number(item.count) || 0;
      out.distinct += Number(item.distinct) || 0;
      out.values = out.values.concat(item.values || []);
    });
    out.values.sort((a, b) => b.count - a.count);
    const limit = Number(result && result.limit) || out.values.length;
    out.values = out.values.slice(0, limit);
    return out;
  }

  function node(doc, tag, className, text) {
    const n = doc.createElement(tag);
    if (className) n.className = className;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }

  function button(doc, text, kind, onClick) {
    const b = node(doc, "button", `button button-small ${kind}`, text);
    b.type = "button";
    if (onClick) b.addEventListener("click", onClick);
    return b;
  }

  function head(doc, host, label, onClose) {
    const h = node(doc, "div", "dd-head");
    h.append(node(doc, "h5", "dd-title", label));
    if (onClose) h.append(button(doc, "Close", "button-secondary dd-close", onClose));
    host.append(h);
  }

  // The values table: value (hidden spaces shown), rows and share of the count.
  function table(doc, values, total) {
    const show = root.OpenProfileDisplay ? root.OpenProfileDisplay.showSpaces : (v) => ({ text: String(v), flagged: false });
    let flagged = false;
    const wrap = node(doc, "div", "dd-scroll");
    const t = node(doc, "table", "dd-table");
    const thead = node(doc, "thead");
    const hr = node(doc, "tr");
    hr.append(node(doc, "th", "", "Value"), node(doc, "th", "num", "Rows"));
    thead.append(hr);
    const body = node(doc, "tbody");
    values.forEach((item) => {
      const tr = node(doc, "tr");
      const shown = show(item.value);
      if (shown.flagged) flagged = true;
      const val = node(doc, "td", "val");
      val.append(node(doc, "span", "", shown.text));
      if (shown.flagged) val.title = shown.note;
      if (item.placeholder) val.append(node(doc, "span", "dd-tag", "placeholder"));
      if (item.pattern) val.append(node(doc, "small", "dd-pattern", item.pattern));
      if (item.truncated) val.append(node(doc, "small", "dd-cut", "cut at 200 characters"));
      const num = node(doc, "td", "num", `${fmt(item.count)} \u00b7 ${share(item.count, total)}`);
      tr.append(val, num);
      body.append(tr);
    });
    t.append(thead, body);
    wrap.append(t);
    return { wrap, flagged };
  }

  // view: { kind, label, and fields per kind } - see each case. actions: { close, cancel, send }.
  function render(doc, host, view, actions = {}) {
    host.replaceChildren();
    host.classList.remove("hidden");
    const close = actions.close || null;
    head(doc, host, view.label, view.kind === "running" ? null : close);
    const parts = {};

    if (view.kind === "running") {
      host.append(node(doc, "p", "dd-sub",
        "Reading the file again for the values behind this count. Nothing is stored."));
      const progress = node(doc, "progress", "dd-progress");
      host.append(progress);
      parts.status = node(doc, "p", "dd-status", view.status || "Loading the engine");
      host.append(parts.status);
      const acts = node(doc, "div", "dd-actions");
      acts.append(button(doc, "Cancel", "button-secondary", actions.cancel));
      host.append(acts);
      return parts;
    }

    if (view.kind === "saved") {
      host.append(node(doc, "div", "dd-withheld",
        "Counts only: this saved profile keeps no values. Open the file again to see values behind this count."));
      return parts;
    }

    if (view.kind === "excel") {
      host.append(node(doc, "p", "dd-sub",
        "The workbook was deleted from the server after profiling. The page still holds the file you picked."));
      host.append(node(doc, "div", "dd-withheld",
        `Show values sends ${view.filename} (${sizeText(view.size)}) to the server again. It is read, ` +
        `the values are sent back, and the file is deleted straight away. ${EXCEL_NOTE}`));
      const acts = node(doc, "div", "dd-actions");
      acts.append(button(doc, "Send and show values", "button-primary", actions.send),
        button(doc, "Cancel", "button-secondary", close));
      host.append(acts);
      return parts;
    }

    if (view.kind === "excel-missing") {
      host.append(node(doc, "div", "dd-withheld",
        `The page no longer holds the workbook. Pick the workbook again and profile it to see values. ${EXCEL_NOTE}`));
      return parts;
    }

    if (view.kind === "no-file") {
      host.append(node(doc, "div", "dd-withheld", "Open the file again to see values behind this count."));
      return parts;
    }

    if (view.kind === "busy") {
      host.append(node(doc, "div", "dd-withheld", view.message ||
        "The duplicate check is running. Wait for it to finish, or cancel it, then try again."));
      return parts;
    }

    if (view.kind === "cancelled") {
      host.append(node(doc, "p", "dd-sub", "Cancelled. Nothing was kept."));
      return parts;
    }

    if (view.kind === "error") {
      host.append(node(doc, "p", "dd-sub warn-text", `Could not read the values: ${view.message}`));
      return parts;
    }

    // kind "result": { item: {count, distinct, values}, expected, rows, profileRows, seconds }
    const item = view.item || { count: 0, distinct: 0, values: [] };
    const changed = (view.rows !== undefined && view.profileRows !== undefined && view.rows !== view.profileRows) ||
      (view.expected !== null && view.expected !== undefined && item.count !== view.expected);
    if (changed) {
      const note = node(doc, "div", "dd-withheld");
      note.className = "dd-withheld dd-changed";
      const counts = view.expected !== null && view.expected !== undefined && item.count !== view.expected
        ? `; this count was ${fmt(view.expected)}, now ${fmt(item.count)}` : "";
      note.append(node(doc, "strong", "", `${view.filename || "The file"} has changed since it was profiled`),
        ` (${fmt(view.rows)} rows now, ${fmt(view.profileRows)} when profiled${counts}). Profile it again to be sure.`);
      host.append(note);
    }
    host.append(node(doc, "p", "dd-sub",
      `${fmt(item.count)} row${item.count === 1 ? "" : "s"}, ${fmt(item.distinct)} distinct value${item.distinct === 1 ? "" : "s"}`));
    if (!item.values.length) return parts;
    host.append(node(doc, "p", "dd-caption", item.distinct > item.values.length
      ? `Top ${fmt(item.values.length)} of ${fmt(item.distinct)} values (most rows first)`
      : `All ${fmt(item.distinct)} values`));
    const built = table(doc, item.values, item.count);
    host.append(built.wrap);
    if (built.flagged) host.append(node(doc, "p", "dd-legend", LEGEND));
    return parts;
  }

  const api = { render, combine, sizeText, LEGEND, EXCEL_NOTE };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  } else {
    root.OpenProfileDrillPanel = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
