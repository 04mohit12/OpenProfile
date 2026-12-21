// CSV export: one row per column with the key metrics, for a spreadsheet or
// another tool. Built from the profile on screen after the values policy has
// been applied (profile-store.js save), so "Counts only" holds no values.
//
// OpenProfileCsv.HEADERS -> the header row
// OpenProfileCsv.rows(profile) -> [[header...], [cell...] per column]
// OpenProfileCsv.text(profile) -> UTF-8 text with a BOM, RFC 4180 quoting, CRLF line ends
(function (root) {
  "use strict";

  const HEADERS = [
    "Column", "Type", "Filled %", "Nulls", "Blanks", "Distinct", "Min length", "Avg length", "Max length",
    "Main pattern", "Main pattern %", "Validity %", "Issues", "Top issue",
  ];
  const SEVERITY_LABELS = { problem: "Problem", warning: "Warning" };

  function issues() {
    if (typeof module !== "undefined" && module.exports) return require("./profile-issues.js");
    return root.OpenProfileIssues;
  }

  function xlsx() {
    if (typeof module !== "undefined" && module.exports) return require("./xlsx-writer.js");
    return root.OpenProfileXlsx;
  }

  const has = (value) => value !== null && value !== undefined && value !== "";
  const number = (value) => (has(value) && Number.isFinite(Number(value)) ? Number(value) : "");

  function rows(profile) {
    const columns = Array.isArray(profile && profile.columns) ? profile.columns : [];
    const byColumn = new Map();
    for (const issue of issues().topIssues(profile || {})) {
      if (issue.column === null || issue.column === undefined) continue;
      if (!byColumn.has(issue.column)) byColumn.set(issue.column, []);
      byColumn.get(issue.column).push(issue);   // already ranked: the first is the top issue
    }
    const out = [HEADERS.slice()];
    for (const c of columns) {
      const name = String(c.name ?? c.column_name ?? "");
      const found = byColumn.get(name) || [];
      const top = found[0];
      const pattern = Array.isArray(c.top_patterns) && c.top_patterns.length ? c.top_patterns[0] : null;
      out.push([
        name,
        c.inferred_type || c.data_type || "",
        number(c.completeness_percentage),
        number(c.null_count),
        number(c.blank_count),
        number(c.distinct_count),
        number(c.min_length),
        number(c.avg_length),
        number(c.max_length),
        pattern ? String(pattern.pattern) : "",
        pattern ? number(pattern.percentage) : "",
        number(c.validity_percentage),
        found.length,
        top ? `${SEVERITY_LABELS[top.severity] || top.severity}: ${top.what}` : "",
      ]);
    }
    return out;
  }

  // One field: numbers as they are; text guarded against formulas, then quoted
  // when it holds a comma, a quote or a line break (RFC 4180).
  function field(value) {
    if (typeof value === "number") return Number.isFinite(value) ? String(value) : "";
    if (value === null || value === undefined) return "";
    let text = String(value);
    if (xlsx().startsLikeFormula(text)) text = "'" + text;
    return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  }

  function text(profile) {
    return "\ufeff" + rows(profile).map((row) => row.map(field).join(",") + "\r\n").join("");
  }

  const api = { HEADERS, rows, field, text };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfileCsv = api;
})(typeof window !== "undefined" ? window : this);
