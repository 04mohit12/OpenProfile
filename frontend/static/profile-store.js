// Saved profiles: the file format, the values policy and loading.
// Used by the main app and the browser engine alike: both give the same profile.
//
// OpenProfileStore.save(profile, { mode, label, source, savedAt }) -> saved object
// OpenProfileStore.serialize(saved) -> JSON text
// OpenProfileStore.load(textOrObject) -> saved object at FORMAT_VERSION (throws with a clear message)
// OpenProfileStore.fileName(displayName) -> "<stem>_profile.json"
(function (root) {
  "use strict";

  const FORMAT = "openprofile.profile";
  // Shown when the file picked in "Open saved profile" is not JSON (a CSV or an Excel file).
  const NOT_A_SAVED_PROFILE = "This is not a saved OpenProfile profile (.json). " +
    "To profile a CSV or Excel file, use 'browse files' above.";
  const FORMAT_VERSION = 1;
  const MODES = ["include_values", "counts_only"];

  // Top-level fields of a profile that are saved. Anything else (timings,
  // rejected rows with their raw text) is left out.
  const PROFILE_FIELDS = [
    "total_rows", "total_columns", "distinct_row_count", "duplicate_row_count", "duplicate_row_percentage",
    "key_analysis", "relationships", "columns", "delimiter", "delimiter_character", "profiled_in_browser",
    "duplicate_check", "row_checks",
  ];

  // The duplicate check keeps only counts and column names (never a value,
  // row number or ID), in both modes: duplicate-panel.js countsOnly().
  const DUPLICATE_COUNT_FIELDS = [
    "rows", "seconds", "groups", "grouped_rows", "strong", "possible", "different", "different_rows", "merged",
    "merged_rows", "split_groups", "split_rows", "large_linked", "pan_conflict_pans", "pan_conflict_rows",
    "shared_contact", "weak",
  ];
  const OVERMERGE_COUNT_FIELDS = ["checked", "flagged", "strong", "possible", "rows", "over_limit", "not_confirmed"];

  function duplicateCounts(check) {
    if (!check || typeof check !== "object") return undefined;
    const numbers = (object, fields) => {
      const out = {};
      for (const field of fields) if (Number.isFinite(Number(object[field]))) out[field] = Number(object[field]);
      return out;
    };
    const kept = {
      id_column: typeof check.id_column === "string" ? check.id_column : null,
      columns_used: Array.isArray(check.columns_used) ? check.columns_used.filter((c) => typeof c === "string") : [],
      ...numbers(check, DUPLICATE_COUNT_FIELDS),
    };
    kept.overmerge = check.overmerge && typeof check.overmerge === "object"
      ? numbers(check.overmerge, OVERMERGE_COUNT_FIELDS) : null;
    return kept;
  }

  // Lists of values: removed from every column with "Counts only".
  const VALUE_LIST_FIELDS = ["top_values", "placeholder_values", "punctuation_variant_groups", "flag_other_values"];
  // Statistics that are one record's value (the smallest, the middle one, the
  // latest date): also removed from every column with "Counts only". Aggregates
  // (mean, standard deviation, IQR, outlier and other counts) stay.
  const SINGLE_VALUE_FIELDS = [
    "numeric_min", "numeric_max", "numeric_median", "numeric_q1", "numeric_q3", "date_min", "date_max",
  ];
  // With "Counts only", aggregates of fewer than this many values are removed too:
  // the mean of one or two numbers, or the year of one or two dates, is a record's value.
  const MIN_AGGREGATE_VALUES = 5;
  const NUMERIC_AGGREGATE_FIELDS = ["numeric_mean", "numeric_stddev", "numeric_iqr"];

  const num = (value) => (value === null || value === undefined || value === "" ? null : Number(value));

  // Rows holding a value: filled_count, or total rows minus missing and blank.
  function filledCount(column) {
    const filled = num(column.filled_count);
    if (filled !== null && Number.isFinite(filled)) return filled;
    const total = num(column.total_rows);
    if (total === null || !Number.isFinite(total)) return null;
    return total - (num(column.null_count) || 0) - (num(column.blank_count) || 0);
  }

  // Aggregates that a tiny column would turn into one record's value.
  function tinyAggregateFields(column) {
    const fields = [];
    const filled = filledCount(column);
    if (filled !== null && filled - (num(column.numeric_invalid_count) || 0) < MIN_AGGREGATE_VALUES) {
      fields.push(...NUMERIC_AGGREGATE_FIELDS);
    }
    if (Array.isArray(column.year_distribution) && column.year_distribution.length) {
      const dated = column.year_distribution.reduce((sum, y) => sum + (num(y.count) || 0), 0);
      if (dated < MIN_AGGREGATE_VALUES) fields.push("year_distribution");
    }
    return fields;
  }
  // Removed from identity and name-like columns even with "Include values".
  // placeholder_values go too (a placeholder list may hold dummy values); the count stays.
  // Format masks (top_patterns) stay: letters and digits are replaced by A, a and 9.
  const WITHHELD_FIELDS = [
    "top_values", "placeholder_values", "punctuation_variant_groups", "flag_other_values",
    "date_min", "date_max",
    "numeric_min", "numeric_max", "numeric_mean", "numeric_median", "numeric_q1", "numeric_q3",
  ];
  const POLICY_RULE = "Identity columns (PAN, email, mobile, phone, Aadhaar; registration, licence, MRN, " +
    "passport and voter ID numbers) and name-like columns never keep " +
    "values, examples or min/max; code columns keep their values unless they are identity columns. " +
    "Counts only also removes every value list, example, min, max, median, quartile and date range from every column, " +
    "and the mean, standard deviation, IQR and year distribution of columns with fewer than 5 values.";

  const NAME_WORDS = ["fname", "lname", "mname", "surname"];

  // Registration, licence and other personal ID numbers, matched on whole name
  // tokens (values policy only; relationship grouping is unchanged).
  // Words that are the number by themselves: mrn, patient_mrn, mrn_no, mcino,
  // driving_licence, passport. Not when another word follows (mrn_flag,
  // licence_expiry, passport_expiry: facts about the number, not the number).
  const ID_NUMBER_WORDS = ["mrn", "mci", "nmc", "passport", "epic", "licence", "license",
    "aadhaar", "aadhar", "adhaar", "adhar"];
  // Words that need a number word after them: reg_no, regno, registration_number,
  // dl_no, voter_id; so region, reg_date and registration_date do not match.
  const ID_QUALIFIED_WORDS = ["reg", "regn", "registration", "dl", "lic", "voter"];
  const ID_NUMBER_SUFFIXES = ["no", "num", "number", "nbr", "id"];
  const ID_FLAG_PREFIXES = ["has", "is"];

  function isIdNumberColumn(column) {
    const tokens = rules().nameTokens(column.name);
    if (ID_FLAG_PREFIXES.includes(tokens[0])) return false;   // has_mrn, is_licence: yes/no flags
    const joined = (t, words) => words.some((w) => ID_NUMBER_SUFFIXES.some((s) => t === w + s));
    return tokens.some((t, i) => {
      if (joined(t, ID_NUMBER_WORDS) || joined(t, ID_QUALIFIED_WORDS)) return true;
      const next = tokens[i + 1];
      const numberFollows = ID_NUMBER_SUFFIXES.includes(next);
      if (ID_QUALIFIED_WORDS.includes(t)) return numberFollows;
      return ID_NUMBER_WORDS.includes(t) && (next === undefined || numberFollows);
    });
  }

  function rules() {
    if (typeof module !== "undefined" && module.exports) return require("./lab/profile-rules.js");
    return root.OpenProfileRules;
  }

  // doctor_name, FirstName, fullname, docname, surname, fname.
  function isNameLikeColumn(column) {
    return rules().nameTokens(column.name).some((t) => t === "name" || t.endsWith("name") || NAME_WORDS.includes(t));
  }

  function isCodeColumn(column) {
    return column.inferred_type === "Code" || rules().isCodeName(column.name);
  }

  // Columns whose values are never saved: identity columns and registration,
  // licence and other ID numbers always; name-like columns unless they hold codes.
  function isWithheldColumn(column) {
    if (rules().isIdentityColumn(column) || isIdNumberColumn(column)) return true;
    return isNameLikeColumn(column) && !isCodeColumn(column);
  }

  function omit(object, fields) {
    for (const field of fields) delete object[field];
  }

  // options.basePolicy: the values_policy of an opened saved profile. Saving or
  // exporting it again never loosens that policy: Counts only stays Counts only,
  // and its withheld columns and removed fields stay withheld and removed.
  function save(profile, options = {}) {
    if (!MODES.includes(options.mode)) throw new Error('Choose "Include values" or "Counts only" to save a profile.');
    const base = options.basePolicy || {};
    const mode = base.mode === "counts_only" ? "counts_only" : options.mode;
    const source = JSON.parse(JSON.stringify(profile || {}));
    const kept = {};
    for (const field of PROFILE_FIELDS) if (source[field] !== undefined) kept[field] = source[field];
    if (kept.duplicate_check !== undefined) kept.duplicate_check = duplicateCounts(kept.duplicate_check);

    const columns = Array.isArray(kept.columns) ? kept.columns : [];
    const baseWithheld = new Set(Array.isArray(base.withheld_columns) ? base.withheld_columns : []);
    const withheld = new Set(columns.filter((c) => isWithheldColumn(c) || baseWithheld.has(c.name)).map((c) => c.name));
    const removed = new Set(Array.isArray(base.removed_fields) ? base.removed_fields : []);
    const drop = (object, fields) => {
      for (const field of fields) {
        if (object && object[field] !== undefined) {
          delete object[field];
          removed.add(field);
        }
      }
    };
    for (const column of columns) {
      if (withheld.has(column.name)) drop(column, WITHHELD_FIELDS);
      if (mode === "counts_only") {
        drop(column, [...VALUE_LIST_FIELDS, ...SINGLE_VALUE_FIELDS, ...tinyAggregateFields(column)]);
      }
    }
    const near = kept.key_analysis && kept.key_analysis.near_key;
    if (near && (mode === "counts_only" || (near.columns || []).some((name) => withheld.has(name)))) {
      drop(near, ["repeated_combinations"]);
    }
    const rel = kept.relationships || {};
    // Engines put examples on exceptions and tendencies only; rules are checked too, in case.
    for (const list of [rel.rules, rel.exceptions, rel.tendencies]) {
      for (const item of list || []) {
        if (mode === "counts_only" || withheld.has(item.determinant) || withheld.has(item.dependent)) {
          drop(item, ["examples"]);
        }
      }
    }

    return {
      format: FORMAT,
      format_version: FORMAT_VERSION,
      saved_at: options.savedAt || new Date().toISOString(),
      label: options.label || "",
      source: options.source || {},
      values_policy: {
        mode,
        withheld_columns: columns.filter((c) => withheld.has(c.name)).map((c) => c.name),
        removed_fields: [...removed].sort(),
        rule: POLICY_RULE,
      },
      profile: kept,
    };
  }

  function serialize(saved) {
    return JSON.stringify(saved, null, 1);
  }

  function looksLikeProfile(object) {
    return object && typeof object === "object" && !Array.isArray(object)
      && Array.isArray(object.columns) && typeof object.total_rows === "number";
  }

  // Each step turns version n into version n + 1. Version 0 is a bare
  // profile object (the engine's result written out as it is).
  const UPGRADES = {
    0: (profile) => ({
      format: FORMAT,
      format_version: 1,
      saved_at: null,
      label: "",
      source: { engine: profile.profiled_in_browser ? "browser" : "server" },
      values_policy: { mode: "unknown", withheld_columns: [], removed_fields: [], rule: "" },
      profile,
    }),
  };

  function load(input) {
    let data = input;
    if (typeof input === "string") {
      try {
        data = JSON.parse(input.replace(/^\uFEFF/, ""));
      } catch (error) {
        throw new Error(NOT_A_SAVED_PROFILE);
      }
    }
    let version;
    if (data && typeof data === "object" && !Array.isArray(data) && data.format === FORMAT) {
      version = data.format_version;
      if (!Number.isInteger(version) || version < 1) {
        throw new Error(`This profile has an unknown format version (${JSON.stringify(version)}).`);
      }
      if (version > FORMAT_VERSION) {
        throw new Error(`This profile was saved by a newer OpenProfile (format version ${version}; ` +
          `this page reads up to ${FORMAT_VERSION}). Reload the page to get the latest version.`);
      }
    } else if (looksLikeProfile(data)) {
      version = 0;
    } else {
      throw new Error("This file is not an OpenProfile profile.");
    }
    while (version < FORMAT_VERSION) {
      data = UPGRADES[version](data);
      version = data.format_version;
    }
    if (!looksLikeProfile(data.profile)) throw new Error("This file has no profile in it (no columns or row count).");
    return data;
  }

  // <source>_profile_<YYYY-MM-DD>.<ext>; the date is today's local date unless given.
  function localDate(now = new Date()) {
    const pad = (n) => String(n).padStart(2, "0");
    return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  }

  function fileName(displayName, extension = "json", date = localDate()) {
    const stem = String(displayName || "Dataset")
      .replace(/\.(csv|txt|tsv|xlsx|xls)(?= - |$)/i, "")
      .replace(/ - /g, " ")
      .replace(/[^A-Za-z0-9_-]+/g, "_")
      .replace(/^_+|_+$/g, "");
    return `${stem || "Dataset"}_profile_${date}.${extension}`;
  }

  const api = {
    FORMAT, FORMAT_VERSION, MODES, PROFILE_FIELDS, VALUE_LIST_FIELDS, SINGLE_VALUE_FIELDS, MIN_AGGREGATE_VALUES, WITHHELD_FIELDS, POLICY_RULE, UPGRADES,
    DUPLICATE_COUNT_FIELDS, OVERMERGE_COUNT_FIELDS, duplicateCounts,
    isNameLikeColumn, isIdNumberColumn, isWithheldColumn, save, serialize, load, fileName, localDate, NOT_A_SAVED_PROFILE,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfileStore = api;
})(typeof window !== "undefined" ? window : this);
