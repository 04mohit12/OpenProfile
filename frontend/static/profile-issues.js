// Top issues for the Overview tab: every data problem the profile found, one
// line each, ranked by issue type first (ISSUE_RANKING) and then by the rows
// affected. Works on a profile from either engine and on a saved profile.
//
// OpenProfileIssues.topIssues(profile) -> [{ type, severity, label, column, what, rows, tab }]
//   and item, for an issue whose rows or values can be opened (drill-down item)
// OpenProfileIssues.columnChecks(column, rowChecks) -> the flagged checks of one column,
//   the same wording and counts in Top issues and in the column inspector
// OpenProfileIssues.ISSUE_RANKING -> the order, shown under "How issues are ranked"
(function (root) {
  "use strict";

  // The ranking rules. Earlier types always rank above later ones; within a
  // type, more rows affected ranks higher. Missing values in free-text columns
  // come last and are a warning, so an empty "remarks" column is never the top issue.
  const ISSUE_RANKING = [
    { type: "invalid", label: "Invalid values", severity: "problem",
      explanation: "Values that break the column's own format: invalid email or phone numbers, text in a number column, values that are not a date, or a flag column with a third value." },
    { type: "key_format", label: "Key and format problems", severity: "problem",
      explanation: "No column or combination identifies each row, whole rows repeated, values written differently from the rest of the column, or dates written in more than one format or with day and month that cannot be told apart." },
    { type: "rule_exception", label: "Rule exceptions", severity: "problem",
      explanation: "A rule that almost always holds (for example, a pincode gives one city) is broken by a few values or rows, or a date before the date it should follow." },
    { type: "placeholder", label: "Placeholders", severity: "problem",
      explanation: "Stand-in values such as NA, 'dummy' or a dummy number (0000000000, 1234567890) that should be treated as missing." },
    { type: "missing_id", label: "Missing values in ID, code or contact columns", severity: "problem",
      explanation: "Empty values in columns that identify a record or a person: IDs, codes, email, phone, PAN and similar." },
    { type: "other", label: "Other warnings", severity: "warning",
      explanation: "Extra or hidden spaces, values that differ only by case or punctuation, outliers, negative values where the rest of the column has none, future or dummy dates, special characters." },
    { type: "missing_text", label: "Missing values in other columns", severity: "warning",
      explanation: "Empty values in free-text and other columns, such as remarks. Often expected, so they come last." },
  ];
  const RANK = new Map(ISSUE_RANKING.map((r, i) => [r.type, i]));

  const rules = () => root.OpenProfileRules || (typeof globalThis !== "undefined" ? globalThis.OpenProfileRules : undefined);

  function columnsOf(data) {
    for (const candidate of [data && data.column_profiles, data && data.columns]) {
      if (Array.isArray(candidate)) return candidate;
      if (candidate && typeof candidate === "object") {
        return Object.entries(candidate).map(([name, stats]) => Object.assign({ column_name: name }, stats));
      }
    }
    return [];
  }

  function nameOf(c) {
    return String(c.column_name ?? c.name ?? "");
  }

  function count(value) {
    const number = Number(value);
    return Number.isFinite(number) && number > 0 ? number : 0;
  }

  function plural(number, one, many) {
    return `${Number(number).toLocaleString("en-US")} ${number === 1 ? one : many}`;
  }

  function isIdCodeOrContact(c) {
    const r = rules();
    if (!r) return false;
    const column = { name: nameOf(c), inferred_type: c.inferred_type, validation_type: c.validation_type };
    return r.isIdentifierLike(column) || r.isIdentityColumn(column);
  }

  // The checks that flagged something in this column. item: the drill-down item;
  // ofRows: rows of two columns side by side (Show rows), not values of this one.
  function columnChecks(c, rowChecks) {
    const column = nameOf(c);
    const found = [];
    const list = (name) => (rowChecks && Array.isArray(rowChecks[name]) ? rowChecks[name] : []);
    if (count(c.unusual_format_count)) {
      const rows = count(c.unusual_format_count);
      found.push({ type: "key_format", label: "Unusual format", item: "unusual_format", rows,
        what: `${plural(rows, "value is", "values are")} not written like the rest (usual format ` +
          `${c.unusual_format_usual}${c.unusual_format_digits ? "" : ", any number of digits"})` });
    }
    for (const check of list("one_value_per")) {
      if (check.name !== column || !count(check.rows)) continue;
      found.push({ type: "rule_exception", label: `Not the usual value for ${check.code}`, item: `odd_for:${check.code}`,
        rows: count(check.rows), ofRows: true,
        what: `In ${plural(count(check.rows), "row", "rows")} it is not the usual ${column} for the ${check.code}` });
    }
    for (const check of list("date_order")) {
      if (check.later !== column || !count(check.rows)) continue;
      found.push({ type: "rule_exception", label: `Before ${check.earlier}`, item: `before:${check.earlier}`,
        rows: count(check.rows), ofRows: true,
        what: `In ${plural(count(check.rows), "row", "rows")} it is before ${check.earlier}` });
    }
    if (count(c.repeated_digit_count)) {
      const rows = count(c.repeated_digit_count);
      found.push({ type: "placeholder", label: "Dummy numbers", item: "repeated_digit", rows,
        what: `${plural(rows, "value looks", "values look")} like dummy numbers: one digit repeated (such as ${
          "9".repeat(count(c.repeated_digit_min) || 7)}) or counted up (1234567890)` });
    }
    if (c.negative_unusual && count(c.negative_count)) {
      const rows = count(c.negative_count);
      found.push({ type: "other", label: "Unexpected negative values", item: "negative", rows,
        what: `${plural(rows, "value is", "values are")} negative; the rest of the column is not` });
    }
    return found;
  }

  function columnIssues(c, rowChecks, add) {
    const column = nameOf(c);
    const issue = (type, what, rows) => add({ type, column, what, rows, tab: "columns" });

    for (const check of columnChecks(c, rowChecks)) {
      add(Object.assign({ type: check.type, column, what: check.what, rows: check.rows, tab: "columns", item: check.item },
        check.ofRows ? { unit: "row" } : {}));
    }
    if (count(c.invalid_count)) {
      const kind = c.validation_type === "Email" ? ["invalid email address", "invalid email addresses"]
        : ["invalid phone number", "invalid phone numbers"];
      issue("invalid", plural(count(c.invalid_count), kind[0], kind[1]), count(c.invalid_count));
    }
    if (count(c.numeric_invalid_count) && rules().numbersApply(c)) {
      issue("invalid", `${plural(count(c.numeric_invalid_count), "value is", "values are")} not a number`, count(c.numeric_invalid_count));
    }
    if (count(c.unparsed_date_count) && rules().datesApply(c)) {
      issue("invalid", `${plural(count(c.unparsed_date_count), "value is", "values are")} not a date`, count(c.unparsed_date_count));
    }
    if (c.flag_pair && count(c.flag_other_count)) {
      issue("invalid", `Flag column (${c.flag_pair}): ${plural(count(c.flag_other_count), "value is", "values are")} something else`, count(c.flag_other_count));
    }

    const mix = Array.isArray(c.date_format_mix) ? c.date_format_mix : [];
    if (mix.length > 1) {
      const counts = mix.map((m) => count(m.count));
      const minority = counts.reduce((a, b) => a + b, 0) - Math.max(...counts);
      issue("key_format", `Dates are written in ${mix.length} formats`, minority || null);
    }
    if (c.date_format_ambiguous) issue("key_format", "Day and month cannot be told apart; read as day-first", null);

    if (count(c.placeholder_count)) {
      const examples = (c.placeholder_values || []).slice(0, 3).map((p) => p.value).join(", ");
      issue("placeholder", plural(count(c.placeholder_count), "placeholder value", "placeholder values") +
        (examples ? ` (${examples})` : ""), count(c.placeholder_count));
    }

    const missing = count(c.null_count) + count(c.blank_count);
    if (missing) {
      const what = c.is_empty ? "Empty: no value in any row" : `${plural(missing, "row has", "rows have")} no value`;
      issue(isIdCodeOrContact(c) ? "missing_id" : "missing_text", what, missing);
    }

    // A rare 1 in a 1/0 flag is a normal value, not an outlier.
    const outliers = rules().numbersApply(c) && c.flag_pair !== "1/0" ? c.numeric_outlier_count : 0;
    const warnings = [
      [c.leading_trailing_space_count, "value has", "values have", "leading or trailing spaces"],
      [c.double_space_count, "value has", "values have", "repeated spaces inside"],
      [c.line_break_count, "value has", "values have", "line breaks"],
      [c.non_breaking_space_count, "value has", "values have", "non-breaking spaces"],
      [c.zero_width_count, "value has", "values have", "zero-width characters"],
      [c.case_variant_count, "value differs", "values differ", "from another only by case"],
      [c.punctuation_variant_count, "value differs", "values differ", "only by punctuation or spaces"],
      [outliers, "outlier", "outliers", "by the IQR rule"],
      [c.future_date_count, "date is", "dates are", "in the future"],
      [c.dummy_date_count, "dummy date", "dummy dates", "(before 1900, 1900-01-01 or 9999-12-31)"],
    ];
    // Separators are part of an identifier (TN/12345); an odd one is found by its format.
    if (!mix.length && c.inferred_type !== "Identifier") warnings.push([c.special_character_count, "value contains", "values contain", "special characters"]);
    for (const [value, one, many, rest] of warnings) {
      if (count(value)) issue("other", `${plural(count(value), one, many)} ${rest}`, count(value));
    }
  }

  function profileIssues(data, add) {
    const keys = data.key_analysis;
    if (keys && !(keys.keys && keys.keys.length)) {
      const near = keys.near_key;
      add({
        type: "key_format", column: null, tab: "overview",
        what: "No column or combination of up to 3 columns identifies each row" +
          (near ? `; closest: ${near.columns.join(" + ")}` +
            (Number.isFinite(near.uniqueness_percentage) ? ` (${near.uniqueness_percentage}% unique)` : "") : ""),
        rows: near ? count(near.repeated_combination_count) || null : null,
      });
    }
    if (count(data.duplicate_row_count)) {
      add({
        type: "key_format", column: null, tab: "duplicates",
        what: `${plural(count(data.duplicate_row_count), "duplicate row", "duplicate rows")} (whole row repeated)`,
        rows: count(data.duplicate_row_count),
      });
    }
    // A pair whose odd rows are known is listed once, by those rows (columnChecks).
    const byRows = new Set(((data.row_checks && data.row_checks.one_value_per) || [])
      .map((check) => JSON.stringify([check.code, check.name])));
    const rel = data.relationships;
    for (const e of (rel && Array.isArray(rel.exceptions) ? rel.exceptions : [])) {
      if (byRows.has(JSON.stringify([e.determinant, e.dependent]))) continue;
      add({
        type: "rule_exception", column: String(e.dependent), tab: "relationships",
        what: `${e.determinant} gives one ${e.dependent} except for ${plural(count(e.inconsistent_values), "value", "values")}`,
        rows: count(e.inconsistent_values) || null,
      });
    }
  }

  function topIssues(data) {
    if (!data || typeof data !== "object") return [];
    const found = [];
    const add = (item) => {
      const rule = ISSUE_RANKING[RANK.get(item.type)];
      found.push(Object.assign({ severity: rule.severity, label: rule.label }, item));
    };
    profileIssues(data, add);
    columnsOf(data).forEach((c) => columnIssues(c, data.row_checks, add));
    // Stable sort: type, then rows affected (unknown last), then the order found.
    return found
      .map((item, index) => ({ item, index }))
      .sort((a, b) => RANK.get(a.item.type) - RANK.get(b.item.type)
        || (b.item.rows ?? -1) - (a.item.rows ?? -1)
        || a.index - b.index)
      .map(({ item }) => item);
  }

  const api = { ISSUE_RANKING, topIssues, columnChecks };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfileIssues = api;
})(typeof window !== "undefined" ? window : this);
