// Rules for "Possible duplicate records": the thresholds, the value cleaners,
// and (in later steps) grading, grouping and the over-merge check. Pure JS,
// tested in Node. The browser engine (browser-duplicates.js) does the heavy
// work in SQL and reads every number from DUPLICATE_THRESHOLDS below.
//
// OpenProfileDuplicates.thresholdRows() -> [{ rule, value }] for "How matches are graded"
// OpenProfileDuplicates.normName(text) -> cleaned, sorted name ("KUMAR RAJESH SHARMA")
// OpenProfileDuplicates.normMobile / normEmail / normPan / normPin / normSpec / normId
// OpenProfileDuplicates.gradePair(features) -> { base, grade }; pairReason(...) -> plain words
// OpenProfileDuplicates.buildGroups(edges, ids, options) -> { groups, large, summary, messages }
// OpenProfileDuplicates.checkOverMerges(sizes, pairs, column) -> { flagged, over_limit, summary, messages }
// OpenProfileDuplicates.detectColumns(columns) -> { roles, address_on, pin_india, ready, message }
// OpenProfileDuplicates.suggestId(columns, roles, keyColumn) -> { candidates, suggested, why }
(function (root) {
  "use strict";

  // Every threshold, in one table. Code reads the numbers only from here;
  // text() describes them for "How matches are graded".
  const DUPLICATE_THRESHOLDS = [
    { id: "name_similar", rule: "Similar name (Jaro-Winkler of the cleaned, sorted names)",
      min: 0.92, text: (t) => `${t.min} or more` },
    { id: "name_with_pan", rule: "Name similarity enough when the PAN is the same",
      min: 0.85, text: (t) => `${t.min} or more` },
    { id: "specialty", rule: "Specialties differ (both filled, neither inside the other)",
      below: 0.85, text: (t) => `below ${t.below}` },
    { id: "address_similar", rule: "Similar address (only when the address column is switched on)",
      min: 0.85, text: (t) => `${t.min} or more` },
    { id: "contact_cap", rule: "A mobile, email or PAN on more rows is not evidence",
      rows: 10, text: (t) => `${t.rows} rows` },
    { id: "name_block_cap", rule: "Name blocks (PIN + first letters) larger than this are skipped",
      rows: 100, text: (t) => `${t.rows} rows` },
    { id: "group_cap", rule: "Groups larger than this are split by strong links",
      rows: 20, text: (t) => `${t.rows} rows` },
    { id: "overmerge_rows", rule: "IDs compared pair by pair for over-merges",
      min: 2, max: 50, text: (t) => `${t.min} to ${t.max} rows` },
    { id: "weak_default", rule: "\"Same name and PIN only\" links grouped",
      on: false, text: (t) => (t.on ? "on" : "off") },
    { id: "shared_contact_default", rule: "\"Share a contact, but the names differ\" links grouped",
      on: false, text: (t) => (t.on ? "on" : "off") },
    { id: "id_filled", rule: "Column offered as the ID is at least this filled",
      min: 0.9, text: (t) => `${Math.round(t.min * 100)}%` },
    { id: "column_shape", rule: "Column used for a role when this share of its filled values has the right shape",
      min: 0.5, text: (t) => `${Math.round(t.min * 100)}%` },
    { id: "list_examples", rule: "Examples kept for a list not shown in full: pairs outside groups, groups already " +
        "under one ID, IDs with not enough data to confirm (all of them when switched on)",
      count: 50, text: (t) => `first ${t.count}` },
  ];

  // How a possible over-merge is listed and graded (checkOverMerges), in words,
  // for "How matches are graded".
  const OVERMERGE_GRADES = [
    { rule: "Over-merge listed when its unlinked parts show",
      value: "a different PAN, mobile, email or specialty, or no name word in common" },
    { rule: "Over-merge graded strong",
      value: "a different PAN, or no name word in common and a different mobile or email" },
    { rule: "Over-merge graded possible",
      value: "a different mobile, email or specialty with a name word in common; or no name word in common and no different contact" },
    { rule: "Not enough data to confirm (not an over-merge)",
      value: "a name word in common and nothing else to compare: counted, not listed" },
  ];

  function limit(id) {
    const entry = DUPLICATE_THRESHOLDS.find((t) => t.id === id);
    if (!entry) throw new Error(`Unknown duplicate threshold: ${id}`);
    return entry;
  }

  function thresholdRows() {
    return DUPLICATE_THRESHOLDS.map((t) => ({ rule: t.rule, value: t.text(t) }))
      .concat(OVERMERGE_GRADES.map((g) => ({ ...g })));
  }

  // ---------------------------------------------------------------- cleaners
  // The same steps are written in SQL in browser-duplicates.js; both are
  // tested on the same inputs.

  const TITLES = ["DR", "DOCTOR", "MR", "MRS", "MS", "MISS", "SMT", "SHRI", "SRI", "KUM", "PROF"];
  const EMPTY_IDS = ["", "NULL", "NA", "N/A", "0", "-"];
  const PLACEHOLDER_EMAIL_WORDS = ["dummy", "test", "noemail"];

  // Only these characters are stripped from the ends of a value, here and in
  // the SQL (JS trim() and DuckDB trim() strip different sets).
  const SPACE_CHARS = " \t\r\n\f\v\u00a0";

  const text = (v) => (v === null || v === undefined ? "" : String(v));
  function strip(v) {
    let start = 0, end = v.length;
    while (start < end && SPACE_CHARS.includes(v[start])) start += 1;
    while (end > start && SPACE_CHARS.includes(v[end - 1])) end -= 1;
    return v.slice(start, end);
  }
  // ASCII letters only, then upper case: upper-casing first would turn some
  // other letters into ASCII ones (dotless i into I), which SQL does not.
  const lettersOnly = (v) => v.replace(/[^A-Za-z]/g, " ").replace(/ +/g, " ").trim().toUpperCase();

  // Upper case; apostrophes removed; other non-letters become spaces;
  // titles dropped as whole words; words sorted.
  function nameWords(value) {
    const cleaned = lettersOnly(text(value).replace(/'/g, ""));
    return cleaned.split(" ").filter((w) => w !== "" && !TITLES.includes(w)).sort();
  }

  function normName(value) {
    return nameWords(value).join(" ");
  }

  // Ten digits starting 6-9, after removing +91/91 or a leading 0; never one repeated digit.
  function normMobile(value) {
    let digits = text(value).replace(/[^0-9]/g, "");
    if (digits.length === 12 && digits.startsWith("91")) digits = digits.slice(2);
    else if (digits.length === 11 && digits.startsWith("0")) digits = digits.slice(1);
    if (!/^[6-9][0-9]{9}$/.test(digits) || /^(.)\1{9}$/.test(digits)) return null;
    return digits;
  }

  function normEmail(value) {
    const email = strip(text(value)).toLowerCase();
    if (!/^[^@ ]+@[^@ ]+[.][^@ ]+$/.test(email)) return null;
    const placeholder = new RegExp(`(^|[^a-z])(${PLACEHOLDER_EMAIL_WORDS.join("|")})([^a-z]|$)`);
    return placeholder.test(email) ? null : email;
  }

  function normPan(value) {
    const pan = strip(text(value)).toUpperCase();
    return /^[A-Z]{5}[0-9]{4}[A-Z]$/.test(pan) ? pan : null;
  }

  function normPin(value) {
    const pin = strip(text(value));
    return /^[1-9][0-9]{5}$/.test(pin) ? pin : null;
  }

  // Like names: letters only, words sorted (no titles to drop).
  function normSpec(value) {
    const cleaned = lettersOnly(text(value));
    return cleaned === "" ? "" : cleaned.split(" ").sort().join(" ");
  }

  // Letters and digits in their order, upper case; null when nothing is left.
  function normAddress(value) {
    const cleaned = text(value).replace(/[^A-Za-z0-9]/g, " ").replace(/ +/g, " ").trim().toUpperCase();
    return cleaned === "" ? null : cleaned;
  }

  function normId(value) {
    const id = strip(text(value));
    return EMPTY_IDS.includes(id.toUpperCase()) ? null : id;
  }

  // ---------------------------------------------------------------- pair rules

  // "R K SHARMA" fits "RAJESH KUMAR SHARMA": one name has one-letter words,
  // the sorted first letters are equal, and the full words of one name are
  // all in the other. Arguments are word lists from nameWords().
  function initialsMatch(a, b) {
    if (!a.length || !b.length) return false;
    if (!a.concat(b).some((w) => w.length === 1)) return false;
    const firsts = (words) => words.map((w) => w[0]).sort().join("");
    if (firsts(a) !== firsts(b)) return false;
    const full = (words) => words.filter((w) => w.length > 1);
    return full(a).every((w) => b.includes(w)) || full(b).every((w) => a.includes(w));
  }

  // Specialties differ when both are filled, their score is below the
  // threshold, and neither one's words are all in the other's.
  function specialtyDiffers(a, b, score) {
    if (!a || !b) return false;
    if (score >= limit("specialty").below) return false;
    const wa = a.split(" "), wb = b.split(" ");
    return !(wa.every((w) => wb.includes(w)) || wb.every((w) => wa.includes(w)));
  }

  // One grade per pair; the first matching rule wins (design, section 4).
  // features: { jw, initials, same_pan, diff_pan, same_mob, same_email,
  //             same_pin, similar_address, diff_spec }
  function baseGrade(f) {
    const similar = f.jw >= limit("name_similar").min;
    const sameName = f.jw >= 1 || f.initials;
    const contact = f.same_mob || f.same_email;
    if (f.diff_pan) return "diff_pan";
    if (f.same_pan && !(f.jw >= limit("name_with_pan").min || f.initials)) return "pan_conflict";
    if (f.same_pan) return "strong";
    if (sameName && contact) return "strong";
    if (similar && f.same_mob && f.same_email) return "strong";
    if (similar && contact) return "possible";
    if (contact) return "shared_contact";
    if ((similar || f.initials) && f.same_pin && f.similar_address) return "possible";
    if (sameName && f.same_pin) return "weak";
    return "none";
  }

  // A different specialty lowers strong to possible, and possible or weak to
  // "not grouped" (spec_lowered). Other grades are not grouped anyway.
  function gradePair(f) {
    const base = baseGrade(f);
    let grade = base;
    if (f.diff_spec && base === "strong") grade = "possible";
    else if (f.diff_spec && (base === "possible" || base === "weak")) grade = "spec_lowered";
    return { base, grade };
  }

  // Features of a pair of cleaned rows, for gradePair() and checkOverMerges().
  // a, b: { words, spec, mobile, email, pan, pin, address, mobile_rows,
  //         email_rows, pan_rows }: cleaned values (null when empty or invalid)
  //         and the number of rows in the file holding each value.
  // scores: { jw, spec_jw, address_jw }: Jaro-Winkler from the engine.
  // same_* only say the values are equal; forGrading() and the over-merge
  // check decide whether a shared value counts (see sharedValueStatus()).
  function pairFeatures(a, b, scores, options = {}) {
    const both = (k) => a[k] !== null && a[k] !== undefined && b[k] !== null && b[k] !== undefined;
    const same = (k) => both(k) && a[k] === b[k];
    const differ = (k) => both(k) && a[k] !== b[k];
    const jw = Number(scores.jw) || 0;
    const wordsA = a.words || [], wordsB = b.words || [];
    const f = {
      jw,
      initials: initialsMatch(wordsA, wordsB),
      same_pan: same("pan"), diff_pan: differ("pan"),
      same_mob: same("mobile"), diff_mob: differ("mobile"),
      same_email: same("email"), diff_email: differ("email"),
      same_pin: same("pin"), diff_pin: differ("pin"),
      similar_address: Boolean(options.address_on) && both("address")
        && Number(scores.address_jw) >= limit("address_similar").min,
      diff_spec: specialtyDiffers(a.spec || "", b.spec || "", Number(scores.spec_jw) || 0),
      shared_word: wordsA.find((w) => w.length > 2 && wordsB.includes(w)) || null,
    };
    for (const { flag, kind } of SHARED_VALUES) {
      f[kind] = f[flag] ? a[kind] : null;
      f[`${kind}_rows`] = f[flag] ? a[`${kind}_rows`] : null;
    }
    return f;
  }

  // The features grading sees: a shared value counts only when it is usable.
  function forGrading(f) {
    const out = { ...f };
    for (const { flag, kind } of SHARED_VALUES) out[flag] = sharedOk(f, kind);
    return out;
  }

  // Grades that join groups: strong and possible, plus the switched-on tiers.
  function groupedGrades(options = {}) {
    const weak = options.weak !== undefined ? options.weak : limit("weak_default").on;
    const shared = options.shared !== undefined ? options.shared : limit("shared_contact_default").on;
    return ["strong", "possible"].concat(weak ? ["weak"] : [], shared ? ["shared_contact"] : []);
  }

  const score2 = (jw) => Number(jw).toFixed(2);

  // The name part of a reason. a and b are word lists (optional).
  function nameEvidence(f, a, b) {
    if (f.jw >= 1) return "same name";
    if (f.initials) {
      if (!a || !b) return "initials match";
      const shortFirst = a.some((w) => w.length === 1) ? [a, b] : [b, a];
      return `initials match (${shortFirst[0].join(" ")} fits ${shortFirst[1].join(" ")})`;
    }
    if (!a || !b) return `name similarity ${score2(f.jw)}`;
    const onlyA = a.filter((w) => !b.includes(w)), onlyB = b.filter((w) => !a.includes(w));
    return `name similarity ${score2(f.jw)} (${onlyA.join(" ")} / ${onlyB.join(" ")})`;
  }

  // The reason in plain words: evidence strongest first, then what the grade means.
  function pairReason(f, graded, a, b) {
    const { base, grade } = graded;
    if (base === "diff_pan") return "different PANs: not grouped";
    if (base === "pan_conflict") {
      return `same PAN on different names (name similarity ${score2(f.jw)}): one PAN is probably wrong`;
    }
    const parts = [];
    if (f.same_pan) parts.push("same PAN");
    if (f.jw > 0 || f.initials) parts.push(nameEvidence(f, a, b));
    if (f.same_mob) parts.push("same mobile");
    if (f.same_email) parts.push("same email");
    if (f.same_pin) parts.push("same PIN");
    if (f.similar_address) parts.push("similar address");
    const evidence = parts.join(", ");
    if (grade === "spec_lowered") return `${evidence}; different specialty: not grouped`;
    if (base === "strong" && grade === "possible") return `${evidence}; different specialty (lowered from strong)`;
    if (grade === "possible" && (f.same_mob || f.same_email)) {
      return `${evidence}: may be a typo, or two doctors sharing a clinic contact`;
    }
    if (grade === "shared_contact") return `${evidence}: may be family or colleagues sharing a contact`;
    if (grade === "weak") return `${evidence} only: not grouped unless switched on`;
    return evidence;
  }

  // ---------------------------------------------------------------- groups

  // Union-find over row numbers, with path compression.
  function unionFind() {
    const parent = new Map();
    const find = (x) => {
      if (!parent.has(x)) parent.set(x, x);
      let r = x;
      while (parent.get(r) !== r) r = parent.get(r);
      while (parent.get(x) !== r) { const next = parent.get(x); parent.set(x, r); x = next; }
      return r;
    };
    const join = (a, b) => { const ra = find(a), rb = find(b); if (ra !== rb) parent.set(ra, rb); };
    const parts = (members) => {
      const out = new Map();
      for (const x of members) { const r = find(x); if (!out.has(r)) out.set(r, []); out.get(r).push(x); }
      return [...out.values()];
    };
    return { find, join, parts, members: () => [...parent.keys()] };
  }

  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

  // Groups from graded links. edges: [[rowA, rowB, grade]]; ids: { row: cleaned ID or null }.
  // A group over group_cap rows is split by strong links only; parts still over
  // the cap are returned in `large` for a manual look; single rows are dropped.
  function buildGroups(edges, ids, options = {}) {
    const cap = limit("group_cap").rows;
    const joining = new Set(groupedGrades(options));
    const used = edges.filter((e) => joining.has(e[2]));
    const all = unionFind(), strong = unionFind();
    for (const [a, b, g] of used) {
      all.join(a, b);
      if (g === "strong") strong.join(a, b);
    }
    const summary = {
      groups: 0, rows: 0, strong: 0, possible: 0, different: 0, different_rows: 0, merged: 0, merged_rows: 0,
      split_groups: 0, split_rows: 0, split_dropped: 0, large_linked: 0, large_linked_rows: 0,
    };
    const kept = [], large = [];
    for (const members of all.parts(all.members())) {
      if (members.length <= cap) { kept.push(members); continue; }
      summary.split_groups += 1;
      summary.split_rows += members.length;
      for (const part of strong.parts(members)) {
        if (part.length > cap) {
          summary.large_linked += 1;
          summary.large_linked_rows += part.length;
          large.push({ rows: part.sort((x, y) => x - y) });
        } else if (part.length > 1) kept.push(part);
        else summary.split_dropped += 1;
      }
    }
    const idOf = (r) => (ids[r] === undefined ? null : ids[r]);
    const groups = kept.map((members) => {
      const rows = members.sort((x, y) => x - y);
      const grade = new Set(rows.map((r) => strong.find(r))).size === 1 ? "strong" : "possible";
      const distinct = new Set(rows.map(idOf));
      const status = distinct.size === 1 && !distinct.has(null) ? "merged" : "different";
      summary.groups += 1;
      summary.rows += rows.length;
      summary[grade] += 1;
      summary[status] += 1;
      summary[`${status}_rows`] += rows.length;
      // ids: how many distinct filled IDs the group's rows carry.
      return { rows, grade, status, ids: [...distinct].filter((x) => x !== null).length };
    });
    groups.sort((x, y) => (x.status === y.status ? 0 : x.status === "different" ? -1 : 1)
      || y.rows.length - x.rows.length || x.rows[0] - y.rows[0]);
    large.sort((x, y) => y.rows.length - x.rows.length || x.rows[0] - y.rows[0]);
    const messages = [];
    if (summary.split_groups) {
      messages.push(`${plural(summary.split_groups, "large group", "large groups")} split into parts of up to ${cap} ` +
        `(${summary.split_rows} rows)` +
        (summary.split_dropped ? `; ${plural(summary.split_dropped, "row", "rows")} left without a strong link` : "") +
        ". Parts are joined by strong links only; links between parts are listed in each part.");
    }
    if (summary.large_linked) {
      messages.push(`${plural(summary.large_linked, "linked group", "linked groups")} still over ${cap} rows ` +
        "after splitting: check by hand.");
    }
    return { groups, large, summary, messages };
  }

  // ---------------------------------------------------------------- over-merges

  const OVERMERGE_REASONS = [
    ["diff_pan", "different PAN"], ["diff_mob", "different mobile"],
    ["diff_email", "different email"], ["diff_spec", "different specialty"],
  ];

  const SHARED_VALUES = [
    { flag: "same_mob", kind: "mobile", clean: (v) => normMobile(v) },
    { flag: "same_email", kind: "email", clean: (v) => normEmail(v) },
    { flag: "same_pan", kind: "pan", clean: (v) => normPan(v) },
  ];

  // Whether a shared mobile, email or PAN counts as evidence: the pair carries
  // the value and the number of rows in the file holding it (as grouping does,
  // a placeholder or a value on more than contact_cap rows is not a person).
  // Returns null (not shared), "ok", "placeholder", "over_cap" or "unknown".
  function sharedValueStatus(f, kind) {
    const spec = SHARED_VALUES.find((s) => s.kind === kind);
    if (!f[spec.flag]) return null;
    const value = f[kind];
    if (value !== undefined && value !== null && spec.clean(value) === null) return "placeholder";
    const rows = f[`${kind}_rows`];
    if (typeof rows !== "number") return "unknown";
    return rows > limit("contact_cap").rows ? "over_cap" : "ok";
  }

  const sharedOk = (f, kind) => sharedValueStatus(f, kind) === "ok";

  // Rows under one ID are linked when the PANs are not different and the
  // names are similar, initials match, or a usable PAN, mobile or email is shared.
  function supportsSameRecord(f) {
    return !f.diff_pan && (f.jw >= limit("name_similar").min || f.initials
      || sharedOk(f, "pan") || sharedOk(f, "mobile") || sharedOk(f, "email"));
  }

  // Shared values between the parts that were not counted, in plain words.
  function ignoredShared(cross) {
    const notes = [], keys = new Set();
    for (const { kind } of SHARED_VALUES) {
      const statuses = cross.map((f) => [f, sharedValueStatus(f, kind)]).filter(([, s]) => s && s !== "ok");
      const over = statuses.filter(([, s]) => s === "over_cap");
      if (over.length) {
        notes.push(`${kind} on ${Math.max(...over.map(([f]) => f[`${kind}_rows`]))} rows: not counted`);
        keys.add("shared_over_cap");
      }
      if (statuses.some(([, s]) => s === "placeholder")) {
        notes.push(`placeholder ${kind}: not counted`);
        keys.add("shared_placeholder");
      }
      if (statuses.some(([, s]) => s === "unknown")) {
        notes.push(`${kind} with no row count: not counted`);
        keys.add("shared_unknown");
      }
    }
    return { notes, keys: [...keys] };
  }

  const contradicts = (f) => f.diff_pan || f.diff_mob || f.diff_email || f.diff_spec;
  // Strong: a different PAN, or no name word in common and a different contact.
  const strongDifference = (f) => f.diff_pan || (!f.shared_word && (f.diff_mob || f.diff_email));

  function overLimitMessage(n, column) {
    const max = limit("overmerge_rows").max;
    const noun = column ? (n === 1 ? column : `${column}s`) : (n === 1 ? "ID" : "IDs");
    return `${n} ${noun} ${n === 1 ? "has" : "have"} more than ${max} rows - not compared, check by hand`;
  }

  // sizes: [{ id, rows }] for every ID on 2 or more rows (empty IDs are skipped).
  // pairs: features of every pair of rows within the IDs in the overmerge_rows
  // range, with { id, a, b }. An ID whose rows fall into 2 or more unlinked
  // parts is flagged when the parts show a real difference (contradicts(), or
  // no name word in common); otherwise it is counted as "not enough data to
  // confirm", with the first list_examples kept. IDs over the range are listed,
  // not compared.
  // Groups to list: every group under different IDs, and only the first
  // list_examples groups already under one ID unless options.merged (then all).
  // The counts in buildGroups' summary always cover every group.
  function listedGroups(groups, options = {}) {
    if (options.merged) return groups;
    const examples = limit("list_examples").count;
    let merged = 0;
    return groups.filter((g) => g.status !== "merged" || (merged += 1) <= examples);
  }

  function checkOverMerges(sizes, pairs, column) {
    const range = limit("overmerge_rows");
    const inRange = new Set(), overLimit = [];
    for (const s of sizes) {
      if (s.id === null || s.id === undefined || s.rows < range.min) continue;
      if (s.rows > range.max) overLimit.push({ id: s.id, rows: s.rows });
      else inRange.add(s.id);
    }
    overLimit.sort((x, y) => y.rows - x.rows || String(x.id).localeCompare(String(y.id)));

    const byId = new Map();
    for (const f of pairs) {
      if (!inRange.has(f.id)) continue;
      if (!byId.has(f.id)) byId.set(f.id, []);
      byId.get(f.id).push(f);
    }
    const summary = { checked: inRange.size, flagged: 0, strong: 0, possible: 0, rows: 0, reasons: {},
      over_limit: overLimit.length, not_confirmed: 0, not_confirmed_rows: 0 };
    const flagged = [], notConfirmed = [];
    for (const [id, list] of byId) {
      const uf = unionFind();
      for (const f of list) { uf.find(f.a); uf.find(f.b); if (supportsSameRecord(f)) uf.join(f.a, f.b); }
      const members = uf.members().sort((x, y) => x - y);
      const parts = uf.parts(members).map((p) => p.sort((x, y) => x - y)).sort((x, y) => x[0] - y[0]);
      if (parts.length < 2) continue;
      const cross = list.filter((f) => uf.find(f.a) !== uf.find(f.b));
      const keys = OVERMERGE_REASONS.filter(([k]) => cross.some((f) => f[k])).map(([k]) => k);
      const word = (cross.find((f) => f.shared_word) || {}).shared_word || null;
      if (word) keys.push("shared_word");
      if (!cross.some(contradicts)) keys.push("nothing_to_compare");
      const said = OVERMERGE_REASONS.filter(([k]) => keys.includes(k)).map(([, s]) => s);
      let reason = said.length ? said.join(", ") : "nothing else to compare";
      if (word) reason += `; one name word in common (${word}): may be a name change`;
      const ignored = ignoredShared(cross);
      for (const note of ignored.notes) reason += `; ${note}`;
      keys.push(...ignored.keys);
      if (word && !cross.some(contradicts)) {
        summary.not_confirmed += 1;
        summary.not_confirmed_rows += members.length;
        notConfirmed.push({ id, rows: members, parts, reasons: keys, reason });
        continue;
      }
      const grade = cross.some(strongDifference) ? "strong" : "possible";
      flagged.push({ id, rows: members, parts, grade, reasons: keys, reason });
      summary.flagged += 1;
      summary[grade] += 1;
      summary.rows += members.length;
      for (const k of keys) summary.reasons[k] = (summary.reasons[k] || 0) + 1;
    }
    flagged.sort((x, y) => (x.grade === y.grade ? 0 : x.grade === "strong" ? -1 : 1)
      || String(x.id).localeCompare(String(y.id)));
    const messages = overLimit.length ? [overLimitMessage(overLimit.length, column)] : [];
    notConfirmed.sort((x, y) => String(x.id).localeCompare(String(y.id)));
    return { flagged, not_confirmed: notConfirmed.slice(0, limit("list_examples").count), over_limit: overLimit, summary, messages };
  }

  // ---------------------------------------------------------------- PAN conflicts

  // pairs: the "pan_conflict" pairs, each { a, b, pan }. One PAN on several
  // rows with different names is one conflict, however many pairs it makes.
  // Returns the rows of each PAN (larger first), never the PAN itself.
  function panConflicts(pairs) {
    const byPan = new Map();
    for (const p of pairs) {
      if (!byPan.has(p.pan)) byPan.set(p.pan, { rows: new Set(), pairs: 0 });
      const g = byPan.get(p.pan);
      g.rows.add(p.a);
      g.rows.add(p.b);
      g.pairs += 1;
    }
    const groups = [...byPan.values()].map((g) => ({ rows: [...g.rows].sort((x, y) => x - y), pairs: g.pairs }))
      .sort((x, y) => y.rows.length - x.rows.length || x.rows[0] - y.rows[0]);
    return { groups, pans: groups.length, rows: groups.reduce((s, g) => s + g.rows.length, 0), pairs: pairs.length };
  }

  // ---------------------------------------------------------------- pair lists

  // Pairs listed apart from the groups. A large file has millions of weak or
  // lowered pairs, so a tier that is not switched on keeps its counts and its
  // first pairs outside groups only (list_examples); a tier switched on keeps every pair.
  // Different-PAN pairs are all kept. together(p): both rows in one group.
  function pairLists(graded, together, options = {}) {
    const on = new Set(groupedGrades(options));
    const examples = limit("list_examples").count;
    const complete = { shared_contact: on.has("shared_contact"), weak: on.has("weak"), spec_lowered: false, diff_pan: true };
    const lists = {}, totals = {}, all = {}, outside = {};
    for (const key of Object.keys(complete)) { lists[key] = []; totals[key] = 0; all[key] = 0; outside[key] = 0; }
    for (const p of graded) {
      if (!(p.grade in complete)) continue;
      const grouped = together(p);
      all[p.grade] += 1;
      if (!grouped) outside[p.grade] += 1;
      if (complete[p.grade] || (!grouped && lists[p.grade].length < examples)) lists[p.grade].push({ ...p, grouped });
    }
    for (const key of Object.keys(complete)) totals[key] = complete[key] ? all[key] : outside[key];
    return {
      lists, totals,
      counts: {
        shared_contact: all.shared_contact, shared_contact_outside: outside.shared_contact,
        weak: all.weak, weak_outside: outside.weak,
        spec_lowered: all.spec_lowered, spec_lowered_outside: outside.spec_lowered,
        pan_veto: all.diff_pan,
      },
    };
  }

  // ---------------------------------------------------------------- columns

  // Column-name words, like Relationships: lower case, split at separators
  // and camelCase ("HCPName" -> hcp, name).
  function columnTokens(name) {
    return text(name).replace(/([a-z0-9])([A-Z])/g, "$1 $2").replace(/([A-Z])([A-Z][a-z])/g, "$1 $2")
      .toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  }

  const NUMBER_SUFFIXES = ["", "no", "num", "number", "nbr"];
  // Contact words also match inside a joined name ("altmob", "emailaddr").
  const JOINED_WORDS = ["mobile", "mob", "phone", "email", "mail"];

  function hasWord(name, words) {
    return columnTokens(name).some((t) => words.some((w) =>
      NUMBER_SUFFIXES.some((s) => t === w + s) || (JOINED_WORDS.includes(w) && (t.endsWith(w) || t.startsWith(w)))));
  }

  const filledValues = (values) => (values || []).filter((v) => text(v).trim() !== "");

  function hasShape(values, test) {
    const filled = filledValues(values);
    if (!filled.length) return false;
    return filled.filter((v) => test(text(v).trim())).length >= limit("column_shape").min * filled.length;
  }

  const INDIA_PIN = /^[1-9][0-9]{5}$/;
  const anything = () => true;

  // Roles in the order they are claimed; a column is used for one role only.
  const ROLES = [
    { role: "pan", words: ["pan", "pancard"], shape: (v) => normPan(v) !== null },
    { role: "email", words: ["email", "mail"], shape: (v) => /^[^@ ]+@[^@ ]+[.][^@ ]+$/.test(v) },
    { role: "mobile", words: ["mobile", "mob", "phone", "cell", "contact"], shape: (v) => normMobile(v) !== null },
    { role: "pin", words: ["pin", "pincode", "zip", "zipcode", "postal", "postcode"],
      shape: (v) => INDIA_PIN.test(v) || /^(?=.*[0-9])[A-Za-z0-9][A-Za-z0-9 -]{2,9}$/.test(v) },
    { role: "specialty", words: ["speciality", "specialty", "spec", "specialisation", "specialization"], shape: anything },
    { role: "state", words: ["state"], shape: anything },
    { role: "city", words: ["city", "town"], shape: anything },
    { role: "address", words: ["address", "addr", "address1", "addr1", "line1", "add1"], shape: anything },
  ];

  // A "name" column that is not a person's name.
  const NOT_PERSON_WORDS = ["file", "sheet", "user", "city", "state", "district", "country", "region", "zone",
    "area", "town", "village", "street", "building", "hospital", "clinic", "company", "firm", "branch", "father",
    "mother", "spouse", "husband", "institute", "college", "product", "brand", "bank", "org", "organisation",
    "organization", "account", "table", "column", "field", "group", "territory", "hq", "division", "chemist",
    "pharmacy", "store", "shop", "scheme", "plan", "campaign"];
  const NAME_PARTS = {
    first: { joined: ["firstname", "fname", "givenname"], with_name: ["first", "given"] },
    middle: { joined: ["middlename", "mname"], with_name: ["middle"] },
    last: { joined: ["lastname", "lname", "surname", "familyname"], with_name: ["last", "family", "sur"] },
  };

  function namePart(name) {
    const tokens = columnTokens(name);
    for (const [part, words] of Object.entries(NAME_PARTS)) {
      if (tokens.some((t) => words.joined.includes(t))) return part;
      if (tokens.includes("name") && tokens.some((t) => words.with_name.includes(t))) return part;
    }
    return null;
  }

  function isFullNameColumn(name) {
    if (namePart(name)) return false;
    const tokens = columnTokens(name);
    const nameToken = tokens.find((t) => t.endsWith("name"));
    if (!nameToken) return false;
    const joinedPrefix = nameToken.slice(0, nameToken.length - "name".length);
    return !tokens.concat(joinedPrefix).some((t) => NOT_PERSON_WORDS.includes(t));
  }

  const nameShape = (v) => /[A-Za-z]/.test(v) && !/[0-9]/.test(v);

  // columns: [{ name, values }] in file order, values a sample of the column.
  // Address is offered but used only when switched on.
  function detectColumns(columns) {
    const roles = { name: null, name_parts: null };
    const taken = new Set();
    for (const { role, words, shape } of ROLES) {
      const found = columns.find((c) => !taken.has(c.name) && hasWord(c.name, words) && hasShape(c.values, shape));
      roles[role] = found ? found.name : null;
      if (found) taken.add(found.name);
    }
    const free = columns.filter((c) => !taken.has(c.name) && hasShape(c.values, nameShape));
    const full = free.find((c) => isFullNameColumn(c.name));
    if (full) roles.name = full.name;
    else {
      const parts = {};
      for (const part of Object.keys(NAME_PARTS)) {
        const found = free.find((c) => namePart(c.name) === part);
        parts[part] = found ? found.name : null;
      }
      if (parts.first || parts.last) roles.name_parts = parts;
    }
    const ordered = ["name", "name_parts", "mobile", "email", "pan", "pin", "specialty", "city", "state", "address"];
    const out = Object.fromEntries(ordered.map((k) => [k, roles[k]]));
    const pinColumn = columns.find((c) => c.name === out.pin);
    const ready = Boolean((out.name || out.name_parts) && (out.mobile || out.email || out.pan || out.pin));
    return {
      roles: out,
      address_on: false,
      pin_india: Boolean(pinColumn && hasShape(pinColumn.values, (v) => INDIA_PIN.test(v))),
      ready,
      message: ready ? null : "Duplicate check needs a name column and at least one of mobile, email, PAN or PIN. "
        + "Pick them under Columns used.",
    };
  }

  // ---------------------------------------------------------------- the ID

  const ID_WORDS = ["id", "code", "no", "number"];
  // "mdm" alone is not a merge word: both IDs in an MDM extract usually have it.
  const MERGE_WORDS = ["surviving", "survivor", "golden", "merged", "winner", "parent", "master", "final", "gold"];

  function hasIdWord(name) {
    return columnTokens(name).some((t) => ID_WORDS.some((w) => t === w || (w.length > 2 && t.endsWith(w)))
      || t.endsWith("id"));
  }

  function mergeWord(name) {
    const tokens = columnTokens(name);
    return MERGE_WORDS.find((w) => tokens.some((t) => t.startsWith(w))) || null;
  }

  // columns: [{ name, filled }] with filled the share of non-empty rows.
  function suggestId(columns, roles, keyColumn) {
    // A column used for a role (mobile, PIN, a name part...) is never the ID.
    const used = new Set(Object.values(roles).flatMap((v) => (v && typeof v === "object" ? Object.values(v) : [v]))
      .filter(Boolean));
    const candidates = columns.filter((c) => (hasIdWord(c.name) || c.name === keyColumn)
      && c.filled >= limit("id_filled").min && !used.has(c.name)).map((c) => c.name);
    const merged = candidates.find((c) => mergeWord(c));
    if (merged) {
      return { candidates, suggested: merged, why: `${merged} looks like the merged ID (its name has "${mergeWord(merged)}")` };
    }
    if (keyColumn && candidates.includes(keyColumn)) {
      return { candidates, suggested: keyColumn, why: `${keyColumn} is the key found in the Keys panel` };
    }
    if (candidates.length) {
      return { candidates, suggested: candidates[0], why: `${candidates[0]} is the first ID-like column` };
    }
    return { candidates, suggested: null,
      why: "No ID column found: groups are listed without the merged / different split, and the over-merge check does not run." };
  }

  const api = {
    DUPLICATE_THRESHOLDS, TITLES, EMPTY_IDS, PLACEHOLDER_EMAIL_WORDS, SPACE_CHARS, limit, thresholdRows,
    nameWords, normName, normMobile, normEmail, normPan, normPin, normSpec, normAddress, normId,
    pairFeatures, forGrading,
    initialsMatch, specialtyDiffers, gradePair, groupedGrades, pairReason, unionFind, buildGroups,
    supportsSameRecord, sharedValueStatus, checkOverMerges, panConflicts, pairLists, listedGroups,
    columnTokens, detectColumns, suggestId, overLimitMessage,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfileDuplicates = api;
})(typeof window !== "undefined" ? window : globalThis);
