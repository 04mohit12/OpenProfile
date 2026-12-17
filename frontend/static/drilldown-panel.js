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

  function rowsLimit() {
    return (root.OpenProfileRules && root.OpenProfileRules.DRILL_ROWS_LIMIT) || 1000;
  }

  // The values table: value (hidden spaces shown), rows and share of the count;
  // with onRows, a Rows button per value (not for a value cut at 200 characters).
  function table(doc, values, total, onRows) {
    const show = root.OpenProfileDisplay ? root.OpenProfileDisplay.showSpaces : (v) => ({ text: String(v), flagged: false });
    let flagged = false;
    const wrap = node(doc, "div", "dd-scroll");
    const t = node(doc, "table", "dd-table");
    const thead = node(doc, "thead");
    const hr = node(doc, "tr");
    hr.append(node(doc, "th", "", "Value"), node(doc, "th", "num", "Rows"));
    if (onRows) hr.append(node(doc, "th", "", ""));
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
      if (onRows) {
        const act = node(doc, "td", "dd-act");
        if (!item.truncated) {
          const b = button(doc, "Rows", "button-secondary dd-rows", () => onRows(item));
          b.setAttribute("aria-label", `Show the rows with ${shown.text}`);
          act.append(b);
        }
        tr.append(act);
      }
      body.append(tr);
    });
    t.append(thead, body);
    wrap.append(t);
    return { wrap, flagged };
  }

  // The rows table: row number, then the drilled column (highlighted), then
  // the other columns. Cells are shown, never saved.
  function rowsTable(doc, result) {
    const show = root.OpenProfileDisplay ? root.OpenProfileDisplay.showSpaces : (v) => ({ text: String(v), flagged: false });
    let flagged = false;
    const wrap = node(doc, "div", "dd-scroll");
    const t = node(doc, "table", "dd-table dd-rows-table");
    const thead = node(doc, "thead");
    const hr = node(doc, "tr");
    hr.append(node(doc, "th", "num", "Row"));
    result.columns.forEach((name, i) => hr.append(node(doc, "th", i === 0 ? "dd-drilled" : "", name)));
    thead.append(hr);
    const body = node(doc, "tbody");
    result.rows.forEach((row) => {
      const tr = node(doc, "tr");
      tr.append(node(doc, "td", "num", fmt(row.row)));
      const cut = row.cut || [];
      row.values.forEach((value, i) => {
        const td = node(doc, "td", i === 0 ? "val dd-drilled" : "val");
        if (value === null || value === undefined) {
          td.append(node(doc, "span", "dd-none", "(null)"));
        } else {
          const shown = show(value);
          if (shown.flagged) { flagged = true; td.title = shown.note; }
          td.append(node(doc, "span", "", shown.text));
        }
        if (cut.includes(i)) td.append(node(doc, "small", "dd-cut", "cut at 200 characters"));
        tr.append(td);
      });
      body.append(tr);
    });
    t.append(thead, body);
    wrap.append(t);
    return { wrap, flagged };
  }

  // view: { kind, label, and fields per kind } - see each case.
  // actions: { close, cancel, send, rows, back }; actions.back.label
  // names the back button (default "Back to values").
  function backButton(doc, back) {
    return button(doc, back.label || "Back to values", "button-secondary", back);
  }
  function render(doc, host, view, actions = {}) {
    host.replaceChildren();
    host.classList.remove("hidden");
    const close = actions.close || null;
    head(doc, host, view.label, view.kind === "running" ? null : close);
    const parts = {};

    if (view.kind === "running") {
      let reading = "the values behind this count";
      if (view.rows) reading = "the rows behind this count";
      host.append(node(doc, "p", "dd-sub", `Reading the file again for ${reading}. Nothing is stored.`));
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
      if (view.rows) {
        host.append(node(doc, "div", "dd-withheld", "Rows need the file. Profile it again to see them."));
        return parts;
      }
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

    if (view.kind === "excel-rows") {
      host.append(node(doc, "div", "dd-withheld",
        `Rows of an Excel file are read on the server: the workbook ${view.filename} (${sizeText(view.size)}) ` +
        `is sent again and deleted right after. Up to ${fmt(rowsLimit())} rows are sent back. ${EXCEL_NOTE}`));
      const acts = node(doc, "div", "dd-actions");
      acts.append(button(doc, "Send and show rows", "button-primary", actions.send),
        button(doc, "Cancel", "button-secondary", actions.back || close));
      host.append(acts);
      return parts;
    }

    if (view.kind === "excel-missing") {
      if (view.rows) {
        host.append(node(doc, "div", "dd-withheld", `The page no longer holds the workbook. Pick the workbook again to see rows. ${EXCEL_NOTE}`));
        return parts;
      }
      host.append(node(doc, "div", "dd-withheld",
        `The page no longer holds the workbook. Pick the workbook again and profile it to see values. ${EXCEL_NOTE}`));
      return parts;
    }

    if (view.kind === "no-file") {
      host.append(node(doc, "div", "dd-withheld", view.rows
        ? "Open the file again to see rows behind this count."
        : "Open the file again to see values behind this count."));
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
      host.append(node(doc, "p", "dd-sub warn-text", `Could not read the ${view.rows ? "rows" : "values"}: ${view.message}`));
      if (actions.back) {
        const acts = node(doc, "div", "dd-actions");
        acts.append(backButton(doc, actions.back));
        host.append(acts);
      }
      return parts;
    }

    // kind "rows": { result: {columns, rows, limit, more}, total (rows behind the count, if known) }
    if (view.kind === "rows") {
      const result = view.result;
      const shownRows = result.rows.length;
      const total = Number.isFinite(view.total) ? view.total : null;
      let caption;
      if (result.more) {
        caption = total !== null && total > shownRows
          ? `${fmt(shownRows)} of ${fmt(total)} rows (the first ${fmt(shownRows)} in the file)`
          : `The first ${fmt(shownRows)} rows in the file`;
      } else {
        caption = shownRows ? `All ${fmt(shownRows)} row${shownRows === 1 ? "" : "s"}` : "No rows match now.";
      }
      host.append(node(doc, "p", "dd-sub", `${caption}. Shown here only: nothing is stored or saved.`));
      if (total !== null && !result.more && shownRows !== total) {
        host.append(node(doc, "div", "dd-withheld dd-changed",
          `The count was ${fmt(total)} when profiled. The file may have changed: profile it again to be sure.`));
      }
      if (shownRows) {
        const built = rowsTable(doc, result);
        host.append(built.wrap);
        if (built.flagged) host.append(node(doc, "p", "dd-legend", LEGEND));
      }
      if (actions.back) {
        const acts = node(doc, "div", "dd-actions");
        acts.append(backButton(doc, actions.back));
        host.append(acts);
      }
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
    if (actions.rows && item.count > 0) {
      const acts = node(doc, "div", "dd-actions");
      acts.append(button(doc, item.count <= rowsLimit() ? `Show rows for all ${fmt(item.count)}`
        : `Show the first ${fmt(rowsLimit())} rows`, "button-secondary", () => actions.rows(null)));
      host.append(acts);
    }
    if (!item.values.length) return parts;
    host.append(node(doc, "p", "dd-caption", item.distinct > item.values.length
      ? `Top ${fmt(item.values.length)} of ${fmt(item.distinct)} values (most rows first)`
      : `All ${fmt(item.distinct)} values`));
    const built = table(doc, item.values, item.count, actions.rows || null);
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
