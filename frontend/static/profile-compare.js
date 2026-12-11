// Compares two profiles (a saved baseline and the current one) and rates each
// change as significant, notable or info. The one comparison used by the
// Changes panel, the explorer, the inspector and the Excel export.
// Compares profiles, not individual records.
//
// OpenProfileCompare.compare(baseline, current) -> result (see the end of compare())
// OpenProfileCompare.changesSheet(result, options) -> the Excel "Changes" sheet
// OpenProfileCompare.thresholdRows() -> [{ check, significant, notable }] for "How changes are rated"
(function (root) {
  "use strict";

  const LEVELS = ["significant", "notable", "info"];
  const AREAS = [
    ["structure", "Structure"],
    ["volume", "Identity and volume"],
    ["completeness", "Completeness"],
    ["validity", "Validity"],
    ["values", "Values"],
    ["relationships", "Relationships"],
  ];

  // Every threshold, in one table. pp = percentage points. Numbers are read
  // by the checks below; text() describes them for "How changes are rated".
  const COMPARE_THRESHOLDS = [
    { id: "column_removed", area: "structure", check: "Column removed", text: () => ["always", "-"] },
    { id: "column_added", area: "structure", check: "Column added", text: () => ["-", "always"] },
    { id: "column_renamed", area: "structure", check: "Column renamed (case or spaces)", text: () => ["-", "always"] },
    { id: "column_order", area: "structure", check: "Column order", text: () => ["-", "info only"] },
    { id: "type", area: "structure", check: "Inferred type",
      text: () => ["always, except from Empty to a type", "from Empty to a type"] },
    { id: "row_count", area: "volume", check: "Row count", decrease: 5, increase: 20, notable: 1,
      text: (t) => [`decrease of ${t.decrease}% or more, or increase of ${t.increase}% or more`,
        `change of ${t.notable}% or more`] },
    { id: "duplicate_rows", area: "volume", check: "Duplicate rows", significant: 0.5,
      text: (t) => [`from none to any, or rise of ${t.significant} pp or more`, "any rise"] },
    { id: "row_key", area: "volume", check: "Row key", text: () => ["lost or changed", "-"] },
    { id: "near_key", area: "volume", check: "Near-key uniqueness", significant: 1,
      text: (t) => [`drop of ${t.significant} pp or more`, "-"] },
    { id: "id_unique", area: "volume", check: "ID uniqueness", text: () => ["an ID column is no longer unique", "-"] },
    { id: "completeness", area: "completeness", check: "Filled share (completeness)", significant: 5, notable: 1, rise: 5,
      text: (t) => [`drop of ${t.significant} pp or more, or column became empty`,
        `drop of ${t.notable} pp or more; rise of ${t.rise} pp or more`] },
    { id: "validity", area: "validity", check: "Validity", significant: 2, notable: 0.5,
      text: (t) => [`drop of ${t.significant} pp or more`, `drop of ${t.notable} pp or more`] },
    { id: "placeholders", area: "validity", check: "Placeholders", significant: 1,
      text: (t) => [`rise of ${t.significant} pp or more`, "new placeholder value"] },
    { id: "future_dates", area: "validity", check: "Future dates", text: () => ["from none to any", "any rise"] },
    { id: "dummy_dates", area: "validity", check: "Dummy dates", significant: 1,
      text: (t) => [`rise of ${t.significant} pp or more`, "-"] },
    { id: "date_formats", area: "validity", check: "Date formats", text: () => ["-", "new format"] },
    { id: "flag_values", area: "validity", check: "Flag values", text: () => ["-", "new value besides the flag pair"] },
    { id: "new_value", area: "values", check: "New value (fully listed columns)", significant: 1,
      text: (t) => [`share of ${t.significant}% or more`, "any"] },
    { id: "lost_value", area: "values", check: "Value disappeared (fully listed columns)", significant: 1,
      text: (t) => [`had ${t.significant}% or more`, "any"] },
    { id: "top_value", area: "values", check: "Top value share", notable: 10,
      text: (t) => ["-", `shift of ${t.notable} pp or more`] },
    { id: "distinct", area: "values", check: "Distinct values (non-ID columns)", notable: 20,
      text: (t) => ["-", `change of ${t.notable}% or more`] },
    { id: "pattern", area: "values", check: "New pattern", significant: 5, notable: 1,
      text: (t) => [`${t.significant}% of rows or more`, `${t.notable}% of rows or more`] },
    { id: "max_length", area: "values", check: "Longest value", text: () => ["-", "longer than before"] },
    { id: "numeric_range", area: "values", check: "Numeric range",
      text: () => ["-", "minimum or maximum outside the baseline range"] },
    { id: "date_max", area: "values", check: "Latest date",
      text: () => ["-", "moved back, or did not move while the row count changed"] },
    { id: "rule", area: "relationships", check: "Rule broken",
      text: () => ["rules between ID columns, or an identity column and an ID", "other rules"] },
    { id: "exception", area: "relationships", check: "Exception consistency", significant: 5, notable: 1,
      text: (t) => [`drop of ${t.significant} pp or more`, `drop of ${t.notable} pp or more; new exception`] },
    { id: "copy", area: "relationships", check: "Copy broken, group split", text: () => ["-", "always"] },
    { id: "rule_reported", area: "relationships", check: "Rule no longer reported, new rule",
      text: () => ["-", "info only (rule lists are capped)"] },
    { id: "noise", area: "", check: "Noise guard", rows: 5,
      text: (t) => [`checks rated by a percentage need at least ${t.rows} rows affected`,
        `checks rated by a percentage need at least ${t.rows} rows affected`] },
  ];

  function limit(id) {
    return COMPARE_THRESHOLDS.find((t) => t.id === id);
  }

  function thresholdRows() {
    return COMPARE_THRESHOLDS.map((t) => {
      const [significant, notable] = t.text(t);
      return { area: t.area, check: t.check, significant, notable };
    });
  }

  function rules() {
    if (typeof module !== "undefined" && module.exports) return require("./lab/profile-rules.js");
    return root.OpenProfileRules;
  }

  // ---------------------------------------------------------------- formatting

  const ARROW = "\u2192";
  const DASH = "\u2014";

  const round2 = (x) => Math.round(x * 100) / 100;
  const atLeast = (x, t) => round2(x) >= t;

  function num(n) {
    if (typeof n !== "number" || !isFinite(n)) return String(n);
    const r = round2(n);
    const [whole, frac] = String(Math.abs(r)).split(".");
    return (r < 0 ? "-" : "") + whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + (frac ? "." + frac : "");
  }
  const pct = (n) => `${num(n)}%`;
  const signed = (n) => (round2(n) > 0 ? "+" : "") + num(n);
  const pp = (n) => `${signed(n)} pp`;

  // ---------------------------------------------------------------- inputs

  function unwrap(input) {
    const object = input || {};
    if (object.profile && Array.isArray(object.profile.columns)) {
      const policy = object.values_policy || {};
      return {
        profile: object.profile,
        label: object.label || (object.source && object.source.file_name) || "",
        saved_at: object.saved_at || null,
        policy: {
          mode: policy.mode || "include_values",
          withheld: new Set(policy.withheld_columns || []),
          // No list (hand-made or older file): treat every missing field as withheld.
          removed: Array.isArray(policy.removed_fields) ? new Set(policy.removed_fields) : null,
        },
      };
    }
    return {
      profile: object, label: "", saved_at: null,
      policy: { mode: "include_values", withheld: new Set(), removed: null },
    };
  }

  // Fields a "Counts only" save removes from every column (profile-store.js).
  const COUNTS_ONLY_FIELDS = ["top_values", "placeholder_values", "punctuation_variant_groups", "flag_other_values",
    "numeric_min", "numeric_max", "numeric_median", "numeric_q1", "numeric_q3", "date_min", "date_max"];

  const missing = (object, field) => !object || object[field] === undefined;
  const blank = (value) => value === undefined || value === null;

  function normalName(name) {
    return String(name).toLowerCase().replace(/\s+/g, "");
  }

  // ---------------------------------------------------------------- compare

  function compare(baselineInput, currentInput) {
    const base = unwrap(baselineInput);
    const curr = unwrap(currentInput);
    const B = base.profile;
    const C = curr.profile;
    const changes = [];
    const notCompared = [];
    const minRows = limit("noise").rows;

    const add = (area, level, column, check, baseline, current, change, note, columns) => {
      changes.push({
        area, level, column: column === undefined ? null : column, check,
        baseline: blank(baseline) ? "" : baseline, current: blank(current) ? "" : current,
        change: change || "", note: note || "",
        columns: columns || (column ? [column] : []),
      });
    };

    const reasonFor = (side, columnName, field) => {
      const info = side === "baseline" ? base : curr;
      const where = side === "baseline" ? "the baseline" : "the current profile";
      if (columnName && info.policy.withheld.has(columnName)
        && (!info.policy.removed || info.policy.removed.has(field))) {
        return `values withheld in ${where} (identity or name-like column)`;
      }
      if (info.policy.mode === "counts_only" && COUNTS_ONLY_FIELDS.includes(field)) {
        return `values not saved in ${where} (counts only)`;
      }
      return `not measured in ${where}`;
    };

    const skip = (area, column, check, reason) => notCompared.push({ area, column: column || null, check, reason });

    // Both sides have the field: true. One side is missing it (older save,
    // values withheld): listed under "Not compared", false.
    const both = (area, check, b, c, field, columnName) => {
      const mb = missing(b, field);
      const mc = missing(c, field);
      if (!mb && !mc) return true;
      if (mb && mc) {
        const policyReason = reasonFor("baseline", columnName, field);
        if (!policyReason.startsWith("not measured")) skip(area, columnName, check, policyReason);
        return false;
      }
      const present = mb ? c[field] : b[field];
      const isEmpty = blank(present) || (Array.isArray(present) && present.length === 0);
      if (!isEmpty) skip(area, columnName, check, reasonFor(mb ? "baseline" : "current", columnName, field));
      return false;
    };

    // ---------------------------------------------------------- columns
    const bCols = Array.isArray(B.columns) ? B.columns : [];
    const cCols = Array.isArray(C.columns) ? C.columns : [];
    const cByName = new Map(cCols.map((c) => [c.name, c]));
    const position = new Map(cCols.map((c, i) => [c.name, i]));
    const pairs = [];
    const usedCurrent = new Set();
    const unmatched = [];
    for (const b of bCols) {
      if (cByName.has(b.name)) {
        pairs.push([b, cByName.get(b.name)]);
        usedCurrent.add(b.name);
      } else {
        unmatched.push(b);
      }
    }
    const renamed = new Set();
    for (const b of unmatched) {
      const c = cCols.find((x) => !usedCurrent.has(x.name) && normalName(x.name) === normalName(b.name));
      if (c) {
        pairs.push([b, c]);
        usedCurrent.add(c.name);
        renamed.add(c.name);
        add("structure", "notable", c.name, "Column renamed (case or spaces)", b.name, c.name, "");
      } else {
        add("structure", "significant", b.name, "Column removed", "", "", "",
          "not in the current file");
      }
    }
    for (const c of cCols) {
      if (!usedCurrent.has(c.name)) add("structure", "notable", c.name, "Column added", "", "", "");
    }
    pairs.sort((x, y) => position.get(x[1].name) - position.get(y[1].name));
    const toCurrent = new Map(pairs.map(([b, c]) => [b.name, c.name]));

    // Column order: matched columns in a different relative order.
    const baseOrder = bCols.filter((b) => toCurrent.has(b.name)).map((b) => toCurrent.get(b.name));
    const currOrder = pairs.map(([, c]) => c.name);
    const moved = baseOrder.filter((name, i) => currOrder[i] !== name).length;
    if (moved) {
      add("structure", "info", null, "Column order changed", "", "", `${num(moved)} columns in a new position`);
    }

    // ---------------------------------------------------------- volume
    const rowsB = B.total_rows;
    const rowsC = C.total_rows;
    const rowsChanged = typeof rowsB === "number" && typeof rowsC === "number" && rowsB !== rowsC;
    if (typeof rowsB === "number" && typeof rowsC === "number" && rowsB > 0) {
      const t = limit("row_count");
      const change = (rowsC - rowsB) / rowsB * 100;
      let level = null;
      if (atLeast(-change, t.decrease) || atLeast(change, t.increase)) level = "significant";
      else if (atLeast(Math.abs(change), t.notable)) level = "notable";
      if (level) add("volume", level, null, "Row count changed", num(rowsB), num(rowsC),
        `${signed(rowsC - rowsB)} (${signed(change)}%)`);
    }

    if (both("volume", "Duplicate rows", B, C, "duplicate_row_count")) {
      const t = limit("duplicate_rows");
      const db = B.duplicate_row_count;
      const dc = C.duplicate_row_count;
      const rise = (C.duplicate_row_percentage || 0) - (B.duplicate_row_percentage || 0);
      let level = null;
      if (db === 0 && dc > 0) level = "significant";
      else if (dc - db >= minRows) level = atLeast(rise, t.significant) ? "significant" : "notable";
      if (level) add("volume", level, null, "Duplicate rows increased", num(db), num(dc),
        `${signed(dc - db)} (${pp(rise)})`);
    }

    const kb = B.key_analysis;
    const kc = C.key_analysis;
    if (both("volume", "Row key", B, C, "key_analysis") && kb && kc) {
      const keyName = (cols) => cols.join(" + ");
      const sameSet = (x, y) => x.length === y.length && x.every((name) => y.includes(name));
      const baseKey = (kb.keys || [])[0];
      if (baseKey) {
        const mapped = baseKey.columns.map((name) => toCurrent.get(name) || name);
        const currKeys = (kc.keys || []).map((k) => k.columns);
        if (!currKeys.some((cols) => sameSet(cols, mapped))) {
          const note = kc.search_complete === false ? "key search did not finish in the current profile" : "";
          if (currKeys.length) {
            add("volume", "significant", null, "Row key changed", keyName(baseKey.columns), keyName(currKeys[0]), "",
              note, mapped);
          } else {
            add("volume", "significant", null, "Row key lost", keyName(baseKey.columns), "none", "", note, mapped);
          }
        }
      }
      const nb = kb.near_key;
      const nc = kc.near_key;
      if (nb && nc && sameSetMapped(nb.columns, nc.columns, toCurrent)) {
        const drop = nb.uniqueness_percentage - nc.uniqueness_percentage;
        if (atLeast(drop, limit("near_key").significant)) {
          add("volume", "significant", null, "Near-key uniqueness dropped", pct(nb.uniqueness_percentage),
            pct(nc.uniqueness_percentage), pp(-drop), keyName(nc.columns), nc.columns);
        }
      }
    }

    // ---------------------------------------------------------- per column
    for (const [b, c] of pairs) {
      const name = c.name;
      const rows = typeof c.total_rows === "number" ? c.total_rows : rowsC;
      const enough = (points) => Math.round(Math.abs(points) * (rows || 0) / 100) >= minRows;

      // ID no longer unique
      if (b.is_unique === true && c.is_unique === false
        && (b.inferred_type === "Identifier" || b.is_candidate_key === true)) {
        add("volume", "significant", name, "ID no longer unique", "unique",
          blank(c.duplicate_value_count) ? "repeats" : `${num(c.duplicate_value_count)} repeated values`, "");
      }

      // Became empty, type
      const becameEmpty = c.is_empty === true && b.is_empty !== true;
      if (becameEmpty) {
        add("completeness", "significant", name, "Became empty", pct(b.completeness_percentage || 0), "0%", "");
      }
      if (both("structure", "Type changed", b, c, "inferred_type", name)
        && b.inferred_type !== c.inferred_type && !(becameEmpty || c.inferred_type === "Empty")) {
        add("structure", b.inferred_type === "Empty" ? "notable" : "significant", name, "Type changed",
          b.inferred_type, c.inferred_type, "");
      }

      // Completeness
      if (!becameEmpty && both("completeness", "Filled share", b, c, "completeness_percentage", name)) {
        const t = limit("completeness");
        const diff = c.completeness_percentage - b.completeness_percentage;
        if (enough(diff)) {
          if (atLeast(-diff, t.significant)) {
            add("completeness", "significant", name, "Filled share dropped", pct(b.completeness_percentage),
              pct(c.completeness_percentage), pp(diff));
          } else if (atLeast(-diff, t.notable)) {
            add("completeness", "notable", name, "Filled share dropped", pct(b.completeness_percentage),
              pct(c.completeness_percentage), pp(diff));
          } else if (atLeast(diff, t.rise)) {
            add("completeness", "notable", name, "Filled share rose", pct(b.completeness_percentage),
              pct(c.completeness_percentage), pp(diff));
          }
        }
      }

      // Validity
      if (!blank(b.validity_percentage) && !blank(c.validity_percentage) && b.validation_type === c.validation_type) {
        const t = limit("validity");
        const drop = b.validity_percentage - c.validity_percentage;
        if (enough(drop)) {
          const level = atLeast(drop, t.significant) ? "significant" : atLeast(drop, t.notable) ? "notable" : null;
          if (level) add("validity", level, name, "Validity dropped", pct(b.validity_percentage),
            pct(c.validity_percentage), pp(-drop),
            c.validation_type ? `Validation rule: ${c.validation_type}` : "");
        }
      }

      // Placeholders
      if (both("validity", "Placeholders", b, c, "placeholder_count", name) && rows) {
        const rise = (c.placeholder_count - b.placeholder_count) / rows * 100;
        if (enough(rise) && atLeast(rise, limit("placeholders").significant)) {
          add("validity", "significant", name, "Placeholders increased", num(b.placeholder_count),
            num(c.placeholder_count), pp(rise));
        }
      }
      if (both("validity", "New placeholder value", b, c, "placeholder_values", name)) {
        const known = new Set((b.placeholder_values || []).map((v) => v.value));
        for (const v of c.placeholder_values || []) {
          if (!known.has(v.value)) add("validity", "notable", name, "New placeholder value", "", v.value,
            `${num(v.count)} rows`);
        }
      }

      // Dates
      if (both("validity", "Future dates", b, c, "future_date_count", name)
        && !blank(b.future_date_count) && !blank(c.future_date_count)) {
        const fb = b.future_date_count;
        const fc = c.future_date_count;
        if (fb === 0 && fc > 0) {
          add("validity", "significant", name, "Future dates appeared", "0", num(fc), signed(fc));
        } else if (fc - fb >= minRows) {
          add("validity", "notable", name, "Future dates increased", num(fb), num(fc), signed(fc - fb));
        }
      }
      if (both("validity", "Dummy dates", b, c, "dummy_date_count", name)
        && !blank(b.dummy_date_count) && !blank(c.dummy_date_count) && rows) {
        const rise = (c.dummy_date_count - b.dummy_date_count) / rows * 100;
        if (enough(rise) && atLeast(rise, limit("dummy_dates").significant)) {
          add("validity", "significant", name, "Dummy dates increased", num(b.dummy_date_count),
            num(c.dummy_date_count), pp(rise));
        }
      }
      if (both("validity", "New date format", b, c, "date_format_mix", name)) {
        const known = new Set((b.date_format_mix || []).map((f) => f.format));
        if (known.size) {
          for (const f of c.date_format_mix || []) {
            if (!known.has(f.format)) add("validity", "notable", name, "New date format", "", f.format,
              `${num(f.count)} rows`);
          }
        }
      }
      if (both("validity", "New flag value", b, c, "flag_other_values", name)) {
        const known = new Set((b.flag_other_values || []).map((v) => v.value));
        for (const v of c.flag_other_values || []) {
          if (!known.has(v.value)) add("validity", "notable", name, "New flag value", "", v.value, `${num(v.count)} rows`);
        }
      }

      // Values
      if (both("values", "Top values", b, c, "top_values", name)) {
        const tb = b.top_values || [];
        const tc = c.top_values || [];
        if (b.all_values_listed === true && c.all_values_listed === true) {
          const inBase = new Set(tb.map((v) => v.value));
          const inCurr = new Set(tc.map((v) => v.value));
          for (const v of tc) {
            if (!inBase.has(v.value)) {
              add("values", atLeast(v.percentage, limit("new_value").significant) ? "significant" : "notable",
                name, "New value", "", v.value, `${num(v.count)} rows (${pct(v.percentage)})`);
            }
          }
          for (const v of tb) {
            if (!inCurr.has(v.value)) {
              add("values", atLeast(v.percentage, limit("lost_value").significant) ? "significant" : "notable",
                name, "Value disappeared", v.value, "", `had ${num(v.count)} rows (${pct(v.percentage)})`);
            }
          }
        }
        if (tb.length) {
          const top = tb[0];
          const found = tc.find((v) => v.value === top.value);
          let shareNow;
          let shown;
          if (found) {
            shareNow = found.percentage;
            shown = pct(found.percentage);
          } else if (c.all_values_listed === true || tc.length === 0) {
            shareNow = 0;
            shown = "0%";
          } else {
            shareNow = Math.min(...tc.map((v) => v.percentage));   // at most the smallest listed share
            shown = `under ${pct(shareNow)}`;
          }
          const shift = shareNow - top.percentage;
          if (atLeast(Math.abs(shift), limit("top_value").notable) && enough(shift)) {
            add("values", "notable", name, "Top value share changed", `${top.value}: ${pct(top.percentage)}`,
              `${top.value}: ${shown}`, found ? pp(shift) : `${pp(shift)} or more`);
          }
        }
      }

      const isId = b.inferred_type === "Identifier" || b.is_unique === true;
      if (!isId && both("values", "Distinct values", b, c, "distinct_count", name)
        && b.distinct_count > 0 && !blank(c.distinct_count)) {
        const diff = c.distinct_count - b.distinct_count;
        const change = diff / b.distinct_count * 100;
        if (Math.abs(diff) >= minRows && atLeast(Math.abs(change), limit("distinct").notable)) {
          add("values", "notable", name, "Distinct values changed", num(b.distinct_count), num(c.distinct_count),
            `${signed(diff)} (${signed(change)}%)`);
        }
      }

      if (both("values", "New pattern", b, c, "top_patterns", name)) {
        const t = limit("pattern");
        const known = new Set((b.top_patterns || []).map((p) => p.pattern));
        for (const p of c.top_patterns || []) {
          if (known.has(p.pattern) || p.count < minRows) continue;
          const level = atLeast(p.percentage, t.significant) ? "significant" : atLeast(p.percentage, t.notable) ? "notable" : null;
          if (level) add("values", level, name, "New pattern", "", p.pattern, `${num(p.count)} rows (${pct(p.percentage)})`);
        }
      }

      const lengthField = !blank(b.cleaned_max_length) && !blank(c.cleaned_max_length) ? "cleaned_max_length" : "max_length";
      if (!blank(b[lengthField]) && !blank(c[lengthField]) && c[lengthField] > b[lengthField]) {
        add("values", "notable", name, "Longer values", num(b[lengthField]), num(c[lengthField]),
          signed(c[lengthField] - b[lengthField]) + " characters");
      }

      if (both("values", "Numeric range", b, c, "numeric_min", name) && both("values", "Numeric range", b, c, "numeric_max", name)
        && !blank(b.numeric_min) && !blank(c.numeric_min) && !blank(b.numeric_max) && !blank(c.numeric_max)) {
        if (c.numeric_min < b.numeric_min || c.numeric_max > b.numeric_max) {
          add("values", "notable", name, "Outside baseline range", `${num(b.numeric_min)} to ${num(b.numeric_max)}`,
            `${num(c.numeric_min)} to ${num(c.numeric_max)}`, "");
        }
      }

      if (both("values", "Latest date", b, c, "date_max", name) && !blank(b.date_max) && !blank(c.date_max)) {
        if (String(c.date_max) < String(b.date_max)) {
          add("values", "notable", name, "Latest date moved back", b.date_max, c.date_max, "");
        } else if (String(c.date_max) === String(b.date_max) && rowsChanged) {
          add("values", "notable", name, "Latest date did not move", b.date_max, c.date_max, "",
            "the row count changed");
        }
      }
    }

    // ---------------------------------------------------------- relationships
    const rb = B.relationships;
    const rc = C.relationships;
    if (both("relationships", "Relationships", B, C, "relationships") && rb && rc) {
      const R = rules();
      const mapName = (name) => toCurrent.get(name) || name;
      const pairKey = (a, b) => `${a}\u0000${b}`;
      const label = (a, b) => `${a} ${ARROW} ${b}`;
      const index = (list) => new Map((list || []).map((r) => [pairKey(r.determinant, r.dependent), r]));
      const cRules = index(rc.rules);
      const cExceptions = index([...(rc.exceptions || []), ...(rc.tendencies || [])]);
      const bRules = new Map((rb.rules || []).map((r) => [pairKey(mapName(r.determinant), mapName(r.dependent)), r]));
      const bExceptions = new Map([...(rb.exceptions || []), ...(rb.tendencies || [])]
        .map((r) => [pairKey(mapName(r.determinant), mapName(r.dependent)), r]));
      const column = (name) => cByName.get(name) || { name };

      for (const [key, r] of bRules) {
        const [a, b] = key.split("\u0000");
        if (cRules.has(key)) continue;
        const now = cExceptions.get(key);
        if (now) {
          const group = R.relationshipGroup(column(a), column(b));
          add("relationships", group === "id" || group === "duplicates" ? "significant" : "notable", label(a, b),
            "Rule broken", "100%", pct(now.consistency_percentage), pp(now.consistency_percentage - 100),
            `${num(now.inconsistent_values)} values with more than one ${b}; group: ${group}`, [a, b]);
        } else {
          add("relationships", "info", label(a, b), "Rule no longer reported", "", "", "",
            rc.search_complete === false ? "search did not finish" : "not in the current list (lists are capped)", [a, b]);
        }
      }
      for (const [key, e] of bExceptions) {
        const now = cExceptions.get(key);
        if (!now) continue;
        const [a, b] = key.split("\u0000");
        const t = limit("exception");
        const drop = e.consistency_percentage - now.consistency_percentage;
        const level = atLeast(drop, t.significant) ? "significant" : atLeast(drop, t.notable) ? "notable" : null;
        if (level) add("relationships", level, label(a, b), "Consistency dropped", pct(e.consistency_percentage),
          pct(now.consistency_percentage), pp(-drop), "", [a, b]);
      }
      for (const [key, e] of cExceptions) {
        if (bRules.has(key) || bExceptions.has(key)) continue;
        const [a, b] = key.split("\u0000");
        add("relationships", "notable", label(a, b), "New exception", "", pct(e.consistency_percentage), "",
          `${num(e.inconsistent_values)} inconsistent values`, [a, b]);
      }
      for (const [key] of cRules) {
        if (bRules.has(key) || bExceptions.has(key)) continue;
        const [a, b] = key.split("\u0000");
        add("relationships", "info", label(a, b), "New rule", "", "", "", "", [a, b]);
      }
      const currCopies = new Set((rc.copies || []).map((x) => pairKey(x.column, x.copy_of)));
      for (const x of rb.copies || []) {
        const a = mapName(x.column);
        const b = mapName(x.copy_of);
        if (!cByName.has(a) || !cByName.has(b) || currCopies.has(pairKey(a, b))) continue;
        add("relationships", "notable", `${a} = ${b}`, "Copy broken", "", "", "", "", [a, b]);
      }
      const currGroups = (rc.same_information || []).map((g) => new Set(g));
      for (const group of rb.same_information || []) {
        const names = group.map(mapName);
        if (!names.every((n) => cByName.has(n))) continue;
        if (currGroups.some((g) => names.every((n) => g.has(n)))) continue;
        add("relationships", "notable", names.slice().sort().join(", "), "No longer the same information",
          "", "", "", "", names);
      }
    }

    // ---------------------------------------------------------- order and summary
    const areaOrder = new Map(AREAS.map(([id], i) => [id, i]));
    const columnOrder = (change) => {
      const first = change.columns[0];
      if (first === undefined) return -1;
      if (position.has(first)) return position.get(first);
      const i = bCols.findIndex((b) => b.name === first);
      return cCols.length + (i < 0 ? 0 : i);
    };
    const ordered = changes
      .map((change, i) => ({ change, i }))
      .sort((x, y) => areaOrder.get(x.change.area) - areaOrder.get(y.change.area)
        || LEVELS.indexOf(x.change.level) - LEVELS.indexOf(y.change.level)
        || columnOrder(x.change) - columnOrder(y.change)
        || x.i - y.i)
      .map((x) => x.change);

    const byColumn = {};
    for (const change of ordered) {
      for (const name of change.columns) {
        const entry = byColumn[name] || (byColumn[name] = { level: change.level, changes: [] });
        entry.changes.push(change);
        if (LEVELS.indexOf(change.level) < LEVELS.indexOf(entry.level)) entry.level = change.level;
      }
    }
    const unchanged = pairs.map(([, c]) => c.name)
      .filter((name) => !byColumn[name] || byColumn[name].changes.every((x) => x.level === "info"));

    const count = (level) => ordered.filter((x) => x.level === level).length;
    const significant = count("significant");
    const notable = count("notable");
    const matched = pairs.length;
    const differentFiles = matched * 2 < Math.max(bCols.length, cCols.length);
    const text = significant + notable === 0
      ? `No significant or notable changes; all ${num(matched)} matched columns unchanged.`
      : `${num(significant)} significant, ${num(notable)} notable change${notable === 1 ? "" : "s"}; ` +
        `${num(unchanged.length)} of ${num(matched)} matched columns unchanged.`;

    return {
      baseline: { label: base.label, saved_at: base.saved_at, rows: rowsB, columns: bCols.length, values_mode: base.policy.mode },
      current: { label: curr.label, saved_at: curr.saved_at, rows: rowsC, columns: cCols.length, values_mode: curr.policy.mode },
      verdict: {
        significant, notable, info: count("info"),
        matched_columns: matched, unchanged_columns: unchanged.length,
        different_files: differentFiles,
        warning: differentFiles ? "Fewer than half the columns match: these may be different files." : "",
        text,
      },
      changes: ordered,
      not_compared: notCompared,
      unchanged,
      by_column: byColumn,
    };
  }

  // ---------------------------------------------------------------- panel helpers

  // "+12,430 (+1.04%)" under a metric card; "" when either side is unknown.
  function deltaText(before, after) {
    if (typeof before !== "number" || typeof after !== "number") return "";
    if (before === after) return "no change";
    const diff = after - before;
    return before === 0 ? signed(diff) : `${signed(diff)} (${signed(diff / before * 100)}%)`;
  }

  // "-4.5 pp" for a percentage metric.
  function pointsDeltaText(before, after) {
    if (typeof before !== "number" || typeof after !== "number") return "";
    return round2(after) === round2(before) ? "no change" : pp(after - before);
  }

  // One row per change, the same in the panel, inspector, chip and Excel sheet:
  // level | column | what changed | baseline -> current, change. The column is
  // never repeated in the text; relationship rows name their columns in the
  // text instead, and file-level rows say "(file)".
  function changeRow(change) {
    const relationship = change.area === "relationships";
    const from = String(change.baseline);
    const to = String(change.current);
    return {
      level: change.level,
      area: change.area,
      column: relationship ? "" : change.column || "(file)",
      text: relationship && change.column ? `${change.check}: ${change.column}` : change.check,
      values: from || to ? `${from || DASH} ${ARROW} ${to || DASH}` : "",
      change: change.change,
    };
  }

  // "Filled share dropped: 100% -> 90% (-10 pp)", for the inspector and chip titles.
  function changeDetail(change) {
    const row = changeRow(change);
    let text = row.text;
    if (row.values) text += `: ${row.values}`;
    if (row.change) {
      if (!row.values) text += `: ${row.change}`;
      else text += row.change.includes("(") ? `, ${row.change}` : ` (${row.change})`;
    }
    return text;
  }

  // The panel's sections, in area order, without empty ones. filter: "significant" or "all".
  function sections(result, filter) {
    return AREAS.map(([area, title]) => ({
      area, title,
      changes: result.changes.filter((c) => c.area === area && (filter === "all" || c.level === "significant")),
    })).filter((section) => section.changes.length);
  }

  // Inspector lines for one column: most severe first, then checks not compared.
  function columnLines(result, name) {
    if (!result) return [];
    const entry = result.by_column[name];
    const changes = entry ? entry.changes.slice() : [];
    changes.sort((a, b) => LEVELS.indexOf(a.level) - LEVELS.indexOf(b.level));
    const lines = changes.map((c) => ({ level: c.level, text: changeDetail(c) }));
    for (const item of result.not_compared) {
      if (item.column === name) lines.push({ level: "not_compared", text: `${item.check}: ${item.reason}` });
    }
    return lines;
  }

  // The explorer's "Change" chip for one column: null when nothing significant or notable.
  function columnChip(result, name) {
    const entry = result && result.by_column[name];
    if (!entry) return null;
    const rated = entry.changes.filter((c) => c.level !== "info");
    if (!rated.length) return null;
    const level = rated.some((c) => c.level === "significant") ? "significant" : "notable";
    return {
      level,
      text: level === "significant" ? "Significant" : "Notable",
      title: rated.map(changeDetail).join("\n"),
    };
  }

  function sameSetMapped(baseColumns, currColumns, toCurrent) {
    const mapped = (baseColumns || []).map((name) => toCurrent.get(name) || name);
    const curr = currColumns || [];
    return mapped.length === curr.length && mapped.every((name) => curr.includes(name));
  }

  // The Excel "Changes" sheet: the panel's rows in the same order, then the
  // checks that could not be compared. Never holds values the baseline withheld.
  const SHEET_HEADERS = ["Level", "Area", "Column", "Check", "Baseline", "Current", "Change", "Note"];
  function changesSheet(result, options) {
    const opts = options || {};
    const areaTitle = Object.fromEntries(AREAS);
    const levelText = { significant: "Significant", notable: "Notable", info: "Info" };
    const side = (name, info) => `${name}: ${info.label || "(no label)"}` +
      (info.saved_at ? `, saved ${String(info.saved_at).slice(0, 10)}` : "") + `, ${num(info.rows)} rows`;
    const summary = [
      result.verdict.text,
      "Compares profiles, not individual records.",
      side("Baseline", result.baseline),
      side("Current", result.current),
      result.verdict.warning || null,
      opts.generatedAt ? `Generated: ${opts.generatedAt}` : null,
    ].filter(Boolean).join(" | ");
    const rows = [
      [{ value: `2. Changes - ${result.current.label} vs ${result.baseline.label}`, style: "title" }, null,
        { value: summary, style: "note" }],
      SHEET_HEADERS.map((h) => ({ value: h, style: "header" })),
    ];
    for (const { title, changes } of sections(result, "all")) {
      for (const c of changes) {
        const row = changeRow(c);
        rows.push([levelText[c.level], title, row.column || null, row.text,
          c.baseline, c.current, c.change, c.note]);
      }
    }
    for (const item of result.not_compared) {
      rows.push(["Not compared", areaTitle[item.area] || item.area, item.column || "", item.check,
        "", "", "", item.reason]);
    }
    return { name: "Changes", rows, widths: [14, 20, 28, 30, 16, 16, 16, 60], freezeRows: 2 };
  }

  const api = {
    COMPARE_THRESHOLDS, AREAS, LEVELS, thresholdRows, compare,
    deltaText, pointsDeltaText, changeRow, changeDetail, sections, columnChip, columnLines, changesSheet,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfileCompare = api;
})(typeof window !== "undefined" ? window : this);
