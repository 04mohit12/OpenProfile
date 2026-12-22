// Builds the Excel profiling sheet from a profile (main app or browser), in
// the layout of the team's profiling workbook: a title row, a header row, then
// one block of rows per column: a summary row, then one row per check.
//
// OpenProfileExport.sheet(profile, fileName, options) -> { name, rows, widths, freezeRows }
// OpenProfileExport.comment(column, totalRows) -> narrative text for Comments
// options.showSpaces(text) -> { text }: marks extra/hidden spaces (value-display.js)
(function (root) {
  "use strict";

  const HEADERS = [
    "Column Name", "Data Profiling", "Distinct Values", "Data Type", "Length",
    "Max_Length", "Min_Length", "Avg_Length", "Comments",
  ];
  const WIDTHS = [26, 34, 60, 14, 9, 13, 13, 13, 60];
  const NUMERIC_TYPES = new Set(["Integer", "Decimal"]);
  const DATE_TYPES = new Set(["Date", "Datetime"]);

  const has = (v) => v !== null && v !== undefined;
  const n = (v) => (has(v) ? Number(v).toLocaleString("en-IN", { maximumFractionDigits: 4 }) : "-");
  const pct = (part, total) => (total ? `${(Math.round(part / total * 10000) / 100).toLocaleString("en-IN")}%` : "0%");
  const plural = (count, one, many) => `${n(count)} ${Number(count) === 1 ? one : many}`;

  function valueLines(items, key, total, show) {
    return (items || []).map((item) =>
      `${show(String(item[key]))} : ${n(item.count)}${has(item.percentage) ? ` (${item.percentage}%)` : total ? ` (${pct(item.count, total)})` : ""}`
    ).join("\n");
  }

  function rules() {
    if (typeof module !== "undefined" && module.exports) return require("./lab/profile-rules.js");
    return root.OpenProfileRules;
  }

  // ---------------------------------------------------------------- comments
  // A few plain sentences: what the column holds and what needs attention.
  function comment(c, totalRows, policy) {
    const s = [];
    const missing = (c.null_count || 0) + (c.blank_count || 0);
    if (c.is_empty) return "Empty: no value in any row.";
    if (missing) {
      s.push(`${pct(missing, totalRows)} of rows have no value (${n(c.null_count)} missing, ${n(c.blank_count)} blank).`);
    }
    if (c.is_constant) s.push("Every filled row holds the same value.");
    if (c.is_candidate_key) s.push("Every value is unique: it can serve as a key.");
    else if (c.is_unique) s.push("Every value is unique.");

    if (DATE_TYPES.has(c.inferred_type) && c.date_format) {
      // A saved profile may withhold the range (identity columns such as a date of birth).
      s.push(has(c.date_min) && has(c.date_max)
        ? `Dates in ${c.date_format} from ${c.date_min} to ${c.date_max}.`
        : `Dates in ${c.date_format} (range withheld).`);
      if (c.century_assumed) s.push("Two-digit years: century assumed (00-49 as 2000s, 50-99 as 1900s).");
      if (c.date_format_ambiguous) s.push("Day and month cannot be told apart; read as day-first.");
      if (c.future_date_count) s.push(`${plural(c.future_date_count, "date is", "dates are")} in the future.`);
      if (c.dummy_date_count) s.push(`${plural(c.dummy_date_count, "dummy date", "dummy dates")} (before 1900, 1900-01-01 or 9999-12-31).`);
    }
    if ((c.date_format_mix || []).length) {
      const formats = c.date_format_mix.map((m) => `${m.format} ${n(m.count)}`).join(", ");
      s.push(c.date_format_mix.length > 1 ? `Dates are written in ${c.date_format_mix.length} formats (${formats}).` : `Mostly dates (${formats}).`);
      if (c.unparsed_date_count && rules().datesApply(c)) s.push(`${plural(c.unparsed_date_count, "value is", "values are")} not a date.`);
    }
    if (c.validation_type) {
      s.push(`${c.validity_percentage}% are valid ${c.validation_type === "Email" ? "email addresses" : "phone numbers"}` +
        (c.invalid_count ? ` (${n(c.invalid_count)} invalid).` : "."));
    }
    if ((has(c.numeric_min) || has(c.numeric_mean)) && rules().numbersApply(c)) {
      // A saved profile may withhold the range (counts only) but keep the mean.
      s.push(has(c.numeric_min)
        ? `Numbers from ${n(c.numeric_min)} to ${n(c.numeric_max)}, mean ${n(c.numeric_mean)}.`
        : `Numbers with mean ${n(c.numeric_mean)} (range withheld).`);
      if (c.numeric_outlier_count) s.push(`${plural(c.numeric_outlier_count, "outlier", "outliers")} by the IQR rule.`);
      if (c.numeric_invalid_count) s.push(`${plural(c.numeric_invalid_count, "value is", "values are")} not a number.`);
    }
    if (c.placeholder_count) {
      const examples = (c.placeholder_values || []).slice(0, 3).map((p) => p.value).join(", ");
      const what = plural(c.placeholder_count, "placeholder value", "placeholder values");
      const note = withheldNote(String(c.name ?? c.column_name ?? ""), "placeholder_values", policy);
      s.push(examples ? `${what} (${examples}) should be treated as missing.`
        : `${what} should be treated as missing${note ? `; values ${note}` : ""}.`);
    }
    if (c.leading_trailing_space_count) s.push(`${plural(c.leading_trailing_space_count, "value has", "values have")} leading or trailing spaces.`);
    if (c.double_space_count) s.push(`${plural(c.double_space_count, "value has", "values have")} repeated spaces inside.`);
    const hidden = [
      [c.line_break_count, "line breaks"], [c.non_breaking_space_count, "non-breaking spaces"],
      [c.zero_width_count, "zero-width characters"],
    ].filter(([count]) => count);
    if (hidden.length) {
      s.push(`Hidden characters that TRIM does not remove: ${hidden.map(([count, what]) => `${n(count)} with ${what}`).join(", ")}.`);
    }
    if (c.case_variant_count) s.push(`${plural(c.case_variant_count, "value differs", "values differ")} from another only by case.`);
    if (c.punctuation_variant_count) {
      const group = (c.punctuation_variant_groups || [])[0];
      s.push(`${plural(c.punctuation_variant_count, "value differs", "values differ")} only by punctuation or spaces` +
        (group ? ` (e.g. ${group.values.map((v) => v.value).join(" / ")}).` : "."));
    }
    // In a column of dates, "-" and "/" are separators, not data problems.
    if (c.flag_pair && c.flag_other_count) {
      const examples = (c.flag_other_values || []).slice(0, 3).map((v) => `${v.value} ${n(v.count)}`).join(", ");
      const note = withheldNote(String(c.name ?? c.column_name ?? ""), "flag_other_values", policy);
      s.push(`Flag column (${c.flag_pair}): ${plural(c.flag_other_count, "value is", "values are")} something else` +
        (examples ? ` (${examples}).` : note ? `; values ${note}.` : "."));
    }
    if (c.special_character_count && !(c.date_format_mix || []).length) s.push(`${plural(c.special_character_count, "value contains", "values contain")} special characters.`);
    const cases = [[c.uppercase_count, "upper"], [c.lowercase_count, "lower"], [c.mixed_case_count, "mixed"]].filter(([k]) => k);
    if (cases.length > 1) s.push(`Letter case is inconsistent: ${cases.map(([k, what]) => `${n(k)} ${what}`).join(", ")}.`);
    if (has(c.cleaned_max_length)) {
      s.push(`Text length after TRIM: ${c.cleaned_min_length} to ${c.cleaned_max_length} characters (average ${c.cleaned_avg_length}).`);
    }
    return s.join(" ") || "No issues found.";
  }

  // ---------------------------------------------------------------- checks
  // [label, result] rows for one column; only checks that apply to its type.
  function checks(c, totalRows, show, policy) {
    const rows = [];
    // A statistic the saved profile left out: say why instead of a bare "-".
    const stat = (field, empty) => (has(c[field]) ? n(c[field])
      : withheldNote(String(c.name ?? c.column_name ?? ""), field, policy) || empty);
    const add = (label, result) => { if (has(result) && result !== "") rows.push([label, result]); };

    add("Profile: null / distinct / duplicate / length", [
      `Nulls: ${n(c.null_count)} (${pct(c.null_count, totalRows)})`,
      `Blank (spaces only): ${n(c.blank_count)}`,
      `Distinct: ${n(c.distinct_count)} (${n(c.trimmed_distinct_count)} after trimming, ${n(c.case_insensitive_distinct_count)} ignoring case)`,
      `Repeated values: ${n(c.duplicate_value_count)}`,
      `Length as stored: ${n(c.min_length)} to ${n(c.max_length)}, average ${has(c.avg_length) ? c.avg_length : "-"}`,
    ].join("\n"));

    if (c.all_values_listed) add("Value distribution (Distinct Values column)", valueLines(c.top_values, "value", totalRows, show));
    else add(`Top ${(c.top_values || []).length} most repeated values`, valueLines(c.top_values, "value", totalRows, show));

    add("Duplicate values", [
      `Values repeated beyond their first occurrence: ${n(c.duplicate_value_count)}`,
      `All values unique: ${c.is_unique ? "Yes" : "No"}`,
      `Candidate key: ${c.is_candidate_key ? "Yes" : "No"}`,
    ].join("\n"));

    add("Length distribution (as stored)", valueLines(c.length_distribution, "length", 0, String));
    if (c.character_class_counts) {
      const k = c.character_class_counts;
      add("Value pattern (numeric / alpha / alphanumeric / special)",
        `Numeric: ${n(k.numeric)}\nAlphabetic: ${n(k.alphabetic)}\nAlphanumeric: ${n(k.alphanumeric)}\nOther (special characters): ${n(k.other)}` +
        ((c.top_patterns || []).length ? `\n\nTop patterns (A upper, a lower, 9 digit):\n${valueLines(c.top_patterns, "pattern", 0, show)}` : ""));
    }
    add("Leading / trailing spaces", n(c.leading_trailing_space_count));
    add("Blank-only (spaces) values", n(c.blank_count));

    if (has(c.uppercase_count) || has(c.double_space_count)) {
      add("Case / double space / digit check", [
        has(c.uppercase_count) ? `Upper case: ${n(c.uppercase_count)}, lower case: ${n(c.lowercase_count)}, mixed: ${n(c.mixed_case_count)}` : null,
        `Repeated spaces inside: ${n(c.double_space_count)}`,
        has(c.contains_digit_count) ? `Contains digits: ${n(c.contains_digit_count)}` : null,
      ].filter(Boolean).join("\n"));
    }
    if (has(c.special_character_count)) add("Special characters - count", n(c.special_character_count));
    add("Hidden characters (not removed by TRIM)",
      `Line breaks: ${n(c.line_break_count)}\nNon-breaking spaces: ${n(c.non_breaking_space_count)}\nZero-width characters: ${n(c.zero_width_count)}`);
    if (c.placeholder_count) {
      add("Placeholder values (NA, NULL, -, ...)", Array.isArray(c.placeholder_values)
        ? valueLines(c.placeholder_values, "value", 0, show)
        : withheldNote(String(c.name ?? c.column_name ?? ""), "placeholder_values", policy) || n(c.placeholder_count));
    }
    if (c.case_variant_count || c.punctuation_variant_count || c.whitespace_variant_count) {
      add("Variants (spaces / case / punctuation)", [
        `Differ only by spaces: ${n(c.whitespace_variant_count)}`,
        `Differ only by case: ${n(c.case_variant_count)}`,
        `Differ only by punctuation or spaces: ${n(c.punctuation_variant_count)}`,
        ...(c.punctuation_variant_groups || []).map((g) => `  ${g.values.map((v) => `${show(v.value)} (${n(v.count)})`).join(" / ")}`),
      ].join("\n"));
    }
    if (c.flag_pair) {
      add(`Values other than ${c.flag_pair.replace("/", " / ")}`,
        c.flag_other_count ? `${n(c.flag_other_count)}\n${valueLines(c.flag_other_values, "value", 0, show)}` : "None");
    }
    if (c.validation_type) {
      add(`${c.validation_type} format check`,
        `Valid: ${n(c.valid_count)} (${c.validity_percentage}%)\nInvalid: ${n(c.invalid_count)}`);
    }
    const numbersSaved = ["numeric_min", "numeric_mean", "numeric_stddev", "numeric_iqr"].some((f) => has(c[f]))
      || Boolean(withheldNote(String(c.name ?? ""), "numeric_mean", policy) && has(c.numeric_outlier_count));
    if (numbersSaved && rules().numbersApply(c) && (NUMERIC_TYPES.has(c.inferred_type) || has(c.numeric_invalid_count))) {
      add("Numeric statistics", [
        `Min: ${stat("numeric_min", "-")}, max: ${stat("numeric_max", "-")}`,
        `Mean: ${stat("numeric_mean", "-")}, median: ${stat("numeric_median", "-")}, standard deviation (sample): ${stat("numeric_stddev", "-")}`,
        `Q1: ${stat("numeric_q1", "-")}, Q3: ${stat("numeric_q3", "-")}, IQR: ${stat("numeric_iqr", "-")}`,
        `Outliers (IQR rule): ${n(c.numeric_outlier_count)}`,
        `Not a number: ${n(c.numeric_invalid_count)}`,
      ].join("\n"));
    }
    if (DATE_TYPES.has(c.inferred_type) && c.date_format) {
      add("Null count, min & max date",
        `Nulls: ${n(c.null_count)}\nEarliest: ${has(c.date_min) ? c.date_min : withheldNote(String(c.name ?? ""), "date_min", policy) || "withheld"}` +
        `\nLatest: ${has(c.date_max) ? c.date_max : withheldNote(String(c.name ?? ""), "date_max", policy) || "withheld"}\nFormat: ${c.date_format}` +
        (c.date_format_ambiguous ? "\nDay and month order unclear (read as day-first)" : "") +
        (c.century_assumed ? "\nTwo-digit years: century assumed (00-49 as 2000s, 50-99 as 1900s)" : ""));
      add("Future dates", n(c.future_date_count));
      add("Dummy dates (before 1900, 1900-01-01, 9999-12-31)", n(c.dummy_date_count));
      add("Year-wise distribution", Array.isArray(c.year_distribution)
        ? c.year_distribution.map((y) => `${y.year} : ${n(y.count)}`).join("\n")
        : withheldNote(String(c.name ?? ""), "year_distribution", policy) || "");
    }
    if ((c.date_format_mix || []).length) {
      add("Mixed date formats", `${valueLines(c.date_format_mix, "format", 0, String)}${has(c.unparsed_date_count) && rules().datesApply(c) ? `\nNot a date : ${n(c.unparsed_date_count)}` : ""}`);
    }
    return rows;
  }

  // ---------------------------------------------------------------- row key
  // One line about the key analysis: the key, or the closest column(s).
  function keySummary(k) {
    if (!k) return null;
    const join = (columns) => columns.join(" + ");
    if (k.keys && k.keys.length) {
      const [first, ...others] = k.keys;
      let text = `Key: ${join(first.columns)}`;
      if (!first.identifier_like) text += " (unique here; the names do not suggest an ID)";
      if (others.length) text += ` (also unique: ${others.map((key) => join(key.columns)).join(", ")})`;
      return text;
    }
    let text = "No key of up to 3 columns";
    if (!k.search_complete) text += " (the search was limited, so a key may still exist)";
    const near = k.near_key;
    if (near) {
      const what = near.columns.length === 1 ? ["value repeats", "values repeat"] : ["combination repeats", "combinations repeat"];
      text += `; closest: ${join(near.columns)} (${n(near.uniqueness_percentage)}% unique, ` +
        `${n(near.repeated_combination_count)} ${Number(near.repeated_combination_count) === 1 ? what[0] : what[1]})`;
    }
    return text;
  }

  // ---------------------------------------------------------- relationships

  // One line for the summary note, or null when nothing was found.
  // A list field of a saved profile, or [] when the file does not have it.
  function list(value) {
    return Array.isArray(value) ? value : [];
  }

  // Why a rule with exceptions (or a tendency) has no examples: the values
  // policy of a saved profile removed them (Counts only, or a withheld
  // identity column), or the file never had them.
  // Why a saved profile has no value for this column's statistic, or null when
  // the values policy did not remove it.
  function withheldNote(columnName, field, policy) {
    const removed = (policy && policy.removed_fields) || [];
    if (!removed.includes(field)) return null;
    if ((policy.withheld_columns || []).includes(columnName)) return "withheld (identity column)";
    if (policy.mode === "counts_only") return "withheld (counts only)";
    return null;
  }

  function missingExamplesNote(e, policy) {
    // An identity column is the reason in either mode, as in withheldNote.
    const withheld = (policy && policy.withheld_columns) || [];
    if (withheld.includes(e.determinant) || withheld.includes(e.dependent)) {
      return "Examples withheld (identity column)";
    }
    if (policy && policy.mode === "counts_only") return "Examples withheld (counts only)";
    return "Examples not saved in this file";
  }

  function relationshipSummary(rel) {
    if (!rel) return null;
    const parts = [];
    const copies = rel.copies || [];
    if (copies.length) parts.push(plural(copies.length, "copy column", "copy columns"));
    const same = list(rel.same_information);
    const rules = list(rel.rules);
    const exceptions = list(rel.exceptions);
    if (same.length) {
      parts.push(plural(same.length, "group of columns with the same information",
        "groups of columns with the same information"));
    }
    if (rules.length) parts.push(plural(rules.length, "rule", "rules"));
    const hidden = Number(rel.exceptions_hidden) || 0;
    if (exceptions.length) {
      parts.push(plural(exceptions.length + hidden, "rule with exceptions", "rules with exceptions") +
        (hidden ? ` (${n(exceptions.length)} listed)` : ""));
    }
    const tendencies = list(rel.tendencies);
    const tendenciesHidden = Number(rel.tendencies_hidden) || 0;
    if (tendencies.length) {
      parts.push(plural(tendencies.length + tendenciesHidden, "tendency", "tendencies") + " (mostly consistent)" +
        (tendenciesHidden ? ` (${n(tendencies.length)} listed)` : ""));
    }
    if (!parts.length) return null;
    let text = `Relationships: ${parts.join(", ")}`;
    if (!rel.search_complete) text += ` (first ${n(list(rel.columns_considered).length)} columns checked)`;
    return text;
  }

  // What a rule A -> B means, in plain words (panel and summary note).
  const RULE_EXPLANATION = "Every value of the first column always has the same value of the second.";

  // "Every zipcode has one state (12,830 zipcode values seen on 2+ rows; none
  // with two)", plus the coverage note. Panel tooltip and export row.
  function ruleText(r) {
    const seen = `${n(r.tested_values)} ${r.determinant} ${Number(r.tested_values) === 1 ? "value" : "values"}`;
    return `Every ${r.determinant} has one ${r.dependent} (${seen} seen on 2+ rows; none with two)${coverageNote(r)}`;
  }

  // Short tag on a rule chip: "12,830 values checked", "1 value checked".
  function ruleTag(r) {
    return plural(r.tested_values, "value", "values") + " checked" +
      (r.low_coverage ? ` \u00b7 ${r.dependent} on only ${r.coverage_percentage}% of rows` : "");
  }

  // [label, text] lines about one column: what it says the same as, what it
  // depends on, what it decides. Used by the export and the field inspector.
  // "; B is filled on only N% of the rows with A" for a low-coverage rule.
  function coverageNote(r) {
    return r.low_coverage
      ? `; ${r.dependent} is filled on only ${r.coverage_percentage}% of the rows with ${r.determinant}` : "";
  }

  // policy: the values_policy of a saved profile (says why examples are missing).
  function relationshipLines(rel, name, show = (text) => text, policy = null) {
    if (!rel) return [];
    const lines = [];
    const copies = list(rel.copies);
    const copy = copies.find((c) => c.column === name);
    if (copy) lines.push(["Copy of", `${copy.copy_of} (equal on all ${n(copy.rows)} rows where both are filled)`]);
    const copiedIn = copies.filter((c) => c.copy_of === name).map((c) => c.column);
    if (copiedIn.length) lines.push(["Copied in", copiedIn.join(", ")]);
    const group = list(rel.same_information).find((g) => list(g).includes(name));
    if (group) lines.push(["Same information as", group.filter((other) => other !== name).join(", ")]);
    const rules = list(rel.rules);
    const exceptions = list(rel.exceptions);
    for (const r of rules) {
      if (r.dependent === name) {
        lines.push([`Depends on ${r.determinant}`, ruleText(r)]);
      }
    }
    const exceptionLine = (e, label) => {
      const saved = list(e.examples);
      const examples = saved.length
        ? saved.map((x) => `${show(x.value)} : ` +
          list(x.dependents).map((d) => `${show(d.value)} \u00d7${n(d.rows)}`).join(", ")).join("\n")
        : missingExamplesNote(e, policy);
      lines.push([`${label} ${e.determinant}`,
        `${n(e.tested_values - e.inconsistent_values)} of ${n(e.tested_values)} ${e.determinant} values have one ${name} ` +
        `(${e.consistency_percentage}%)${coverageNote(e)}; ${n(e.inconsistent_values)} ${Number(e.inconsistent_values) === 1 ? "has" : "have"} more than one:\n` +
        examples]);
    };
    for (const e of exceptions) if (e.dependent === name) exceptionLine(e, "Depends on");
    // Tendencies: mostly consistent, too few rows per value to call a rule.
    const tendencies = list(rel.tendencies);
    for (const e of tendencies) if (e.dependent === name) exceptionLine(e, "Tends to depend on");
    const decides = [
      ...rules.filter((r) => r.determinant === name).map((r) => r.dependent),
      ...exceptions.filter((e) => e.determinant === name).map((e) => `${e.dependent} (with exceptions)`),
      ...tendencies.filter((e) => e.determinant === name).map((e) => `${e.dependent} (tendency)`),
    ];
    if (decides.length) lines.push(["Determines", decides.join(", ")]);
    const left = list(rel.placeholders_left_out).find((x) => x.column === name);
    if (left) lines.push(["Left out of relationships", `${plural(left.rows, "row", "rows")} with placeholder or dummy values`]);
    return lines;
  }

  // Panel groups for exceptions, in this order. The group of each exception
  // comes from the rules (OpenProfileRules.relationshipGroup, as profiler.py).
  const EXCEPTION_GROUPS = [
    ["duplicates", "Possible duplicates (one identity, several IDs)"],
    ["id", "ID / merge consistency"],
    ["identity", "Identity attributes"],
    ["geography", "Geography"],
    ["other", "Other"],
  ];

  function exceptionGroup(e, byName, relationshipGroup) {
    const a = byName.get(e.determinant) || { name: e.determinant };
    const b = byName.get(e.dependent) || { name: e.dependent };
    return relationshipGroup(a, b);
  }

  // One line for the duplicate check (counts only; duplicate-panel.js uses it too).
  function duplicateSummary(check) {
    if (!check || typeof check !== "object") return null;
    const count = (v) => Number(v || 0);
    const plural = (v, one, many) => `${n(count(v))} ${count(v) === 1 ? one : many}`;
    const id = check.id_column;
    const parts = id
      ? [`${plural(check.different, "group", "groups")} under different ${id}s, ${plural(check.different_rows, "row", "rows")}`]
      : [`${plural(check.groups, "group", "groups")}, ${plural(check.grouped_rows, "row", "rows")}`];
    if (check.overmerge) {
      parts.push(`${n(count(check.overmerge.flagged))} possible ${count(check.overmerge.flagged) === 1 ? "over-merge" : "over-merges"}`);
    }
    return `Duplicates: ${parts.join("; ")}`;
  }

  // ---------------------------------------------------------------- sheet
  function sheet(profile, fileName, options = {}) {
    const show = options.showSpaces ? (text) => options.showSpaces(text).text : (text) => text;
    const totalRows = Number(profile.total_rows) || 0;
    const columns = profile.columns || [];
    const stem = String(fileName || "Dataset").replace(/\.[^.]+$/, "");
    const summary = [
      `File: ${fileName}`,
      `Rows: ${n(profile.total_rows)}`,
      `Columns: ${n(profile.total_columns ?? columns.length)}`,
      has(profile.duplicate_row_count) ? `Duplicate rows: ${n(profile.duplicate_row_count)} (${profile.duplicate_row_percentage}%)` : null,
      keySummary(profile.key_analysis),
      relationshipSummary(profile.relationships),
      duplicateSummary(profile.duplicate_check),
      profile.relationships?.rules?.length ? `Rules (A -> B): ${RULE_EXPLANATION}` : null,
      profile.profiled_in_browser ? "Profiled in the browser (file not uploaded)" : null,
      options.generatedAt ? `Generated: ${options.generatedAt}` : null,
    ].filter(Boolean).join(" | ");

    const rows = [
      // B1 left empty so a long title can spill over it; the note goes in the wide column C.
      [{ value: `1. Data Profiling - ${stem}`, style: "title" }, null, { value: summary, style: "note" }],
      HEADERS.map((h) => ({ value: h, style: "header" })),
    ];
    for (const c of columns) {
      const name = String(c.name ?? c.column_name ?? "");
      rows.push([
        name,
        `Total Count - ${n(totalRows)}\nNull Count - ${n(c.null_count)}\nDistinct Count - ${n(c.distinct_count)}`,
        "",
        c.inferred_type || c.data_type || "",
        "",   // declared length: from the target data model, filled in by the analyst
        has(c.cleaned_max_length) ? c.cleaned_max_length : "",
        has(c.cleaned_min_length) ? c.cleaned_min_length : "",
        has(c.cleaned_avg_length) ? c.cleaned_avg_length : "",
        comment(c, totalRows, options.valuesPolicy),
      ]);
      for (const [label, result] of checks(c, totalRows, show, options.valuesPolicy)) rows.push([name, label, result]);
      for (const [label, result] of relationshipLines(profile.relationships, name, show, options.valuesPolicy)) {
        rows.push([name, label, result]);
      }
    }
    return { name: stem, rows, widths: WIDTHS, freezeRows: 2 };
  }

  const api = {
    sheet, comment, keySummary, relationshipSummary, duplicateSummary, relationshipLines, missingExamplesNote, withheldNote, list, coverageNote, ruleText, ruleTag, RULE_EXPLANATION, exceptionGroup, EXCEPTION_GROUPS, HEADERS,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfileExport = api;
})(typeof window !== "undefined" ? window : this);
