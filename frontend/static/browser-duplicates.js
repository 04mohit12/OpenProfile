// Duplicate candidates in the browser: the file is read by the browser and
// never uploaded (design: docs/design-duplicate-candidates.md).
//
// The SQL here cleans the values, builds the blocks within their caps and
// scores names; grading, groups and over-merges are the rules in
// /static/duplicate-rules.js (window.OpenProfileDuplicates), loaded first.
// The SQL cleaners mirror the JS ones; tools/check_duplicates.py runs both on
// the same edge inputs and the whole check on a curated synthetic file.
// Every threshold comes from D.limit(): no number is written here.
import { restartEngine, withCsv } from "/static/browser-profiler.js";

const D = window.OpenProfileDuplicates;

const sqlString = (v) => "'" + String(v).replace(/'/g, "''") + "'";
const sqlIdent = (v) => '"' + String(v).replace(/"/g, '""') + '"';
const sqlList = (values) => values.map(sqlString).join(", ");
const rowsOf = async (conn, sql) => (await conn.query(sql)).toArray().map((r) => r.toJSON());
const count = (v) => (v === null || v === undefined ? null : Number(v));

// Values that link rows directly, with their blocking-key letter.
const CONTACTS = [
  { kind: "mobile", key: "M" },
  { kind: "email", key: "E" },
  { kind: "pan", key: "P" },
];

// ------------------------------------------------------------------
// Cleaners in SQL: one temp macro per JS cleaner in duplicate-rules.js
// ------------------------------------------------------------------
function sqlCleaners() {
  return [
    // strip(): only D.SPACE_CHARS (DuckDB's trim() alone strips spaces only).
    `op_strip(x) AS trim(coalesce(x, ''), ${sqlString(D.SPACE_CHARS)})`,
    // lettersOnly(): ASCII letters, other characters to one space, upper case.
    "op_letters(x) AS upper(trim(regexp_replace(regexp_replace(x, '[^A-Za-z]', ' ', 'g'), ' +', ' ', 'g'), ' '))",
    // nameWords(): apostrophes removed, titles dropped, words sorted.
    "op_words(x) AS list_sort(list_filter(string_split(op_letters(replace(coalesce(x, ''), '''', '')), ' '), "
      + `w -> w <> '' AND w NOT IN (${sqlList(D.TITLES)})))`,
    // normMobile(): +91/91 or a leading 0 removed; 6-9 then nine digits; not one digit repeated.
    "op_mobile_digits(d) AS CASE WHEN length(d) = 12 AND starts_with(d, '91') THEN substr(d, 3) "
      + "WHEN length(d) = 11 AND starts_with(d, '0') THEN substr(d, 2) ELSE d END",
    "op_mobile_valid(m) AS CASE WHEN regexp_full_match(m, '[6-9][0-9]{9}') AND replace(m, left(m, 1), '') <> '' THEN m END",
    "op_mobile(x) AS op_mobile_valid(op_mobile_digits(regexp_replace(coalesce(x, ''), '[^0-9]', '', 'g')))",
    // normEmail(): lower case, the shape, no placeholder words.
    "op_email_valid(e) AS CASE WHEN regexp_full_match(e, '[^@ ]+@[^@ ]+[.][^@ ]+') "
      + `AND NOT regexp_matches(e, '(^|[^a-z])(${D.PLACEHOLDER_EMAIL_WORDS.join("|")})([^a-z]|$)') THEN e END`,
    "op_email(x) AS op_email_valid(lower(op_strip(x)))",
    "op_pan_valid(p) AS CASE WHEN regexp_full_match(p, '[A-Z]{5}[0-9]{4}[A-Z]') THEN p END",
    "op_pan(x) AS op_pan_valid(upper(op_strip(x)))",
    "op_pin_valid(p) AS CASE WHEN regexp_full_match(p, '[1-9][0-9]{5}') THEN p END",
    "op_pin(x) AS op_pin_valid(op_strip(x))",
    // normSpec(): letters only, words sorted; '' when empty.
    "op_spec_sorted(l) AS CASE WHEN l = '' THEN '' ELSE array_to_string(list_sort(string_split(l, ' ')), ' ') END",
    "op_spec(x) AS op_spec_sorted(op_letters(coalesce(x, '')))",
    // normAddress(): letters and digits in their order; NULL when empty.
    "op_address(x) AS nullif(upper(trim(regexp_replace(regexp_replace(coalesce(x, ''), '[^A-Za-z0-9]', ' ', 'g'), "
      + "' +', ' ', 'g'), ' ')), '')",
    // normId(): empty markers are no ID.
    `op_id_valid(i) AS CASE WHEN upper(i) IN (${sqlList(D.EMPTY_IDS)}) THEN NULL ELSE i END`,
    "op_id(x) AS op_id_valid(op_strip(x))",
  ];
}

async function createCleaners(conn) {
  for (const macro of sqlCleaners()) await conn.query(`CREATE OR REPLACE TEMP MACRO ${macro}`);
}

// ------------------------------------------------------------------
// Reading: only the chosen columns, as raw (rid = data row number)
// ------------------------------------------------------------------

// settings: { roles (from D.detectColumns, maybe edited), id, id2, address_on }.
// Returns [[alias, column]] for every column read.
function chosenColumns(settings) {
  const { roles } = settings;
  const out = [];
  const add = (alias, column) => { if (column) out.push([alias, column]); };
  add("id", settings.id);
  add("id2", settings.id2);
  if (roles.name) add("name", roles.name);
  else if (roles.name_parts) {
    for (const part of ["first", "middle", "last"]) add(`name_${part}`, roles.name_parts[part]);
  }
  for (const role of ["mobile", "email", "pan", "pin", "specialty", "city"]) add(role, roles[role]);
  if (settings.address_on) add("address", roles.address);
  return out;
}

async function readRaw(conn, columns, readCsv, chosen) {
  for (const [, column] of chosen) {
    if (!columns.includes(column)) throw new Error(`Column not found: ${column}`);
  }
  const select = chosen.map(([alias, column]) => `${sqlIdent(column)} AS ${alias}`).join(", ");
  const sql = (strict) => `CREATE OR REPLACE TEMP TABLE raw AS
    SELECT CAST(row_number() OVER () AS INTEGER) AS rid${select ? ", " + select : ""} FROM ${readCsv(columns, strict)}`;
  try {
    await conn.query(sql(true));
  } catch (error) {
    // As profile() does: a file strict mode refuses is read in relaxed mode.
    await conn.query(sql(false));
  }
}

// The cleaned table c: one row per raw row, NULL for an empty or invalid value.
async function cleanRaw(conn, chosen, settings) {
  const has = (alias) => chosen.some(([a]) => a === alias);
  const col = (alias) => (has(alias) ? alias : "NULL");
  const parts = ["first", "middle", "last"].filter((p) => has(`name_${p}`)).map((p) => `name_${p}`);
  const nameRaw = has("name") ? "name" : parts.length ? `concat_ws(' ', ${parts.join(", ")})` : "NULL";
  // Name blocks use the PIN; without a PIN column, the city.
  const place = has("pin") ? "op_pin(pin)" : has("city") ? "nullif(op_letters(coalesce(city, '')), '')" : "NULL";
  await createCleaners(conn);
  await conn.query(`CREATE OR REPLACE TEMP TABLE c AS
    SELECT *, coalesce(array_to_string(words, ' '), '') AS nm,
      len(list_filter(words, w -> length(w) = 1)) > 0 AS has_initial,
      CASE WHEN place IS NOT NULL AND len(words) > 0
        THEN 'N' || place || ':' || array_to_string(list_transform(words, w -> left(w, 1)), '') END AS name_key
    FROM (SELECT rid, ${nameRaw} AS name_raw, ${place} AS place,
      op_id(${col("id")}) AS id,
      op_words(${nameRaw}) AS words,
      op_mobile(${col("mobile")}) AS mobile,
      op_email(${col("email")}) AS email,
      op_pan(${col("pan")}) AS pan,
      op_pin(${col("pin")}) AS pin,
      op_spec(${col("specialty")}) AS spec,
      ${settings.address_on && has("address") ? "op_address(address)" : "NULL"} AS address
    FROM raw)`);
  // Rows holding each value: a value on more than contact_cap rows is not evidence.
  const rowCounts = CONTACTS.map(({ kind }) => `CASE WHEN ${kind} IS NOT NULL
      THEN CAST(count(*) OVER (PARTITION BY ${kind}) AS INTEGER) END AS ${kind}_rows`);
  await conn.query(`CREATE OR REPLACE TEMP TABLE c AS SELECT *, ${rowCounts.join(", ")} FROM c`);
}

// Name, specialty and address scores of the pair (x, y), rounded to 3 decimals.
// An empty name scores 0: two nameless rows are not "the same name".
function scores(addressOn) {
  const address = addressOn
    ? "round(CASE WHEN x.address IS NULL OR y.address IS NULL THEN 0 ELSE jaro_winkler_similarity(x.address, y.address) END, 3)"
    : "0";
  return `round(CASE WHEN x.nm = '' OR y.nm = '' THEN 0 ELSE jaro_winkler_similarity(x.nm, y.nm) END, 3) AS jw,
      round(CASE WHEN x.spec = '' OR y.spec = '' THEN 0 ELSE jaro_winkler_similarity(x.spec, y.spec) END, 3) AS spec_jw,
      ${address} AS address_jw`;
}

// ------------------------------------------------------------------
// Blocks and candidate pairs
// ------------------------------------------------------------------
async function candidatePairs(conn, settings) {
  const contactCap = D.limit("contact_cap").rows;
  const nameCap = D.limit("name_block_cap").rows;
  const keys = CONTACTS.map(({ kind, key }) => `SELECT rid, '${key}' || ${kind} AS key FROM c
      WHERE ${kind} IS NOT NULL AND ${kind}_rows <= ${contactCap}`);
  keys.push(`SELECT rid, name_key FROM c WHERE name_key IN
      (SELECT name_key FROM c WHERE name_key IS NOT NULL GROUP BY name_key HAVING count(*) <= ${nameCap})`);
  await conn.query(`CREATE OR REPLACE TEMP TABLE k AS ${keys.join("\n    UNION ALL ")}`);
  await conn.query(`CREATE OR REPLACE TEMP TABLE p AS
    SELECT DISTINCT a.rid AS a, b.rid AS b FROM k a JOIN k b ON a.key = b.key AND a.rid < b.rid`);
  await conn.query("DROP TABLE k");
  // Only pairs that can get a grade go on: a shared contact, a one-letter
  // word (initials), or a similar name. The rest grade "none".
  await conn.query(`CREATE OR REPLACE TEMP TABLE s AS SELECT * EXCLUDE (maybe) FROM (
      SELECT p.a, p.b, coalesce(x.mobile = y.mobile OR x.email = y.email OR x.pan = y.pan, false)
          OR x.has_initial OR y.has_initial AS maybe,
        ${scores(settings.address_on)}
      FROM p JOIN c x ON x.rid = p.a JOIN c y ON y.rid = p.b)
    WHERE maybe OR jw >= ${D.limit("name_similar").min}`);
  const [{ n }] = await rowsOf(conn, "SELECT CAST(count(*) AS INTEGER) AS n FROM p");
  await conn.query("DROP TABLE p");
  return Number(n);
}

// Pairs of rows under one ID, for IDs within overmerge_rows; sizes of every ID on 2+ rows.
async function overMergePairs(conn, settings) {
  const range = D.limit("overmerge_rows");
  const sizes = (await rowsOf(conn, `SELECT id, CAST(count(*) AS INTEGER) AS rows FROM c
      WHERE id IS NOT NULL GROUP BY id HAVING count(*) >= ${range.min}`)).map((r) => ({ id: r.id, rows: Number(r.rows) }));
  await conn.query(`CREATE OR REPLACE TEMP TABLE op AS
    SELECT x.id, x.rid AS a, y.rid AS b, ${scores(settings.address_on)}
    FROM c x JOIN c y ON x.id = y.id AND x.rid < y.rid
    WHERE x.id IN (SELECT id FROM c WHERE id IS NOT NULL GROUP BY id HAVING count(*) BETWEEN ${range.min} AND ${range.max})`);
  return sizes;
}

// Cleaned rows for the rules, keyed by rid.
async function cleanedRows(conn, fromTables) {
  const wanted = fromTables.map((t) => `SELECT a AS rid FROM ${t} UNION SELECT b FROM ${t}`).join(" UNION ");
  const out = new Map();
  for (const r of await rowsOf(conn, `SELECT rid, id, nm, spec, mobile, email, pan, pin, address,
      mobile_rows, email_rows, pan_rows FROM c WHERE rid IN (${wanted})`)) {
    out.set(Number(r.rid), {
      id: r.id, words: r.nm ? r.nm.split(" ") : [], spec: r.spec || "",
      mobile: r.mobile, email: r.email, pan: r.pan, pin: r.pin, address: r.address,
      mobile_rows: count(r.mobile_rows), email_rows: count(r.email_rows), pan_rows: count(r.pan_rows),
    });
  }
  return out;
}

// Values not used as evidence: over the cap (value and row count, on screen
// only), and filled values the cleaners reject (a count per kind).
async function leftOut(conn, chosen) {
  const cap = D.limit("contact_cap").rows;
  const has = (alias) => chosen.some(([a]) => a === alias);
  const overCap = [];
  const invalid = {};
  for (const { kind } of CONTACTS) {
    if (!has(kind)) continue;
    for (const r of await rowsOf(conn, `SELECT ${kind} AS value, max(${kind}_rows) AS rows FROM c
        WHERE ${kind}_rows > ${cap} GROUP BY ${kind} ORDER BY rows DESC, value`)) {
      overCap.push({ kind, value: r.value, rows: Number(r.rows) });
    }
  }
  for (const kind of ["mobile", "email", "pan", "pin"]) {
    if (!has(kind)) continue;
    const [{ n }] = await rowsOf(conn, `SELECT CAST(count(*) AS INTEGER) AS n FROM raw JOIN c USING (rid)
        WHERE op_strip(raw.${kind}) <> '' AND c.${kind} IS NULL`);
    invalid[kind] = Number(n);
  }
  const [blocks] = await rowsOf(conn, `SELECT CAST(count(*) AS INTEGER) AS blocks, CAST(coalesce(sum(n), 0) AS INTEGER) AS rows
      FROM (SELECT count(*) AS n FROM c WHERE name_key IS NOT NULL GROUP BY name_key
        HAVING count(*) > ${D.limit("name_block_cap").rows})`);
  return {
    over_cap: overCap,
    invalid,
    name_blocks_over_cap: Number(blocks.blocks),
    name_block_rows_over_cap: Number(blocks.rows),
  };
}

// The raw values of the rows shown, keyed by rid, under the file's column names.
async function shownRows(conn, chosen, rids) {
  const out = {};
  if (!rids.length) return out;
  await conn.query("CREATE OR REPLACE TEMP TABLE shown (rid INTEGER)");
  const chunk = 5000;
  for (let i = 0; i < rids.length; i += chunk) {
    await conn.query(`INSERT INTO shown VALUES ${rids.slice(i, i + chunk).map((r) => `(${Number(r)})`).join(", ")}`);
  }
  for (const r of await rowsOf(conn, "SELECT raw.* FROM raw JOIN shown USING (rid) ORDER BY rid")) {
    const row = {};
    for (const [alias, column] of chosen) row[column] = r[alias] === undefined ? null : r[alias];
    out[Number(r.rid)] = row;
  }
  return out;
}

// ------------------------------------------------------------------
// The rules: grades, groups, over-merges, lists
// ------------------------------------------------------------------
function gradeAll(pairs, rows, settings) {
  const graded = [];
  for (const p of pairs) {
    const a = rows.get(Number(p.a)), b = rows.get(Number(p.b));
    const f = D.pairFeatures(a, b, p, { address_on: settings.address_on });
    const g = D.forGrading(f);
    const grade = D.gradePair(g);
    if (grade.base === "none") continue;
    graded.push({
      a: Number(p.a), b: Number(p.b), jw: f.jw, initials: f.initials, base: grade.base, grade: grade.grade,
      reason: D.pairReason(g, grade, a.words, b.words),
      evidence: { pan: g.same_pan, mobile: g.same_mob, email: g.same_email },
      // The PAN, only to count the PANs in conflict (D.panConflicts keeps rows only).
      ...(grade.grade === "pan_conflict" ? { pan: a.pan } : {}),
    });
  }
  return graded;
}

function groupIndex(built) {
  const inGroup = new Map();
  built.groups.forEach((g, i) => g.rows.forEach((r) => inGroup.set(r, i)));
  return inGroup;
}

function summarise(graded, built, options) {
  const inGroup = groupIndex(built);
  const together = (p) => inGroup.has(p.a) && inGroup.get(p.a) === inGroup.get(p.b);
  const joining = new Set(D.groupedGrades(options));
  // Pairs listed apart from the groups: counts, and examples or every pair (D.pairLists).
  const { lists, totals, counts: listCounts } = D.pairLists(graded, together, options);
  const panPairs = [];
  const links = {};
  for (const p of graded) {
    if (p.grade === "pan_conflict") panPairs.push(p);
    if (joining.has(p.grade) && together(p)) {
      for (const [kind, yes] of Object.entries(p.evidence)) {
        if (!yes) continue;
        links[kind] ||= {};
        links[kind][p.grade] = (links[kind][p.grade] || 0) + 1;
      }
    }
  }
  const lowered = graded.filter((p) => p.base !== p.grade);
  const pans = D.panConflicts(panPairs);
  return {
    lists,
    list_totals: totals,
    pan_conflicts: pans.groups,
    counts: {
      pan_conflict_pans: pans.pans,
      pan_conflict_rows: pans.rows,
      pan_conflict_pairs: pans.pairs,
      ...listCounts,
      lowered_by_specialty: lowered.length,
      lowered_still_grouped: lowered.filter((p) => together(p)).length,
    },
    links,
  };
}

function groupLinks(graded, built) {
  const inGroup = groupIndex(built);
  const linksOf = built.groups.map(() => []);
  for (const p of graded) {
    if (inGroup.has(p.a) && inGroup.get(p.a) === inGroup.get(p.b)) {
      linksOf[inGroup.get(p.a)].push({ a: p.a, b: p.b, grade: p.grade, reason: p.reason,
        jw: p.jw, initials: p.initials, evidence: p.evidence });
    }
  }
  return built.groups.map((g, i) => ({ ...g, links: linksOf[i] }));
}

// ------------------------------------------------------------------
// Public
// ------------------------------------------------------------------

// Runs the duplicate check on a CSV file in a fresh engine.
// settings: { roles, id, id2, address_on, weak, shared, merged }; onStatus(text) for progress.
async function findDuplicates(file, delimiter, settings, onStatus = () => {}) {
  const started = performance.now();
  onStatus("Starting a fresh engine");
  await restartEngine();
  return withCsv(file, delimiter, async ({ conn, columns, readCsv }) => {
    const chosen = chosenColumns(settings);
    onStatus("Reading the columns used");
    await readRaw(conn, columns, readCsv, chosen);
    onStatus("Cleaning names and contacts");
    await cleanRaw(conn, chosen, settings);
    const [{ n: total }] = await rowsOf(conn, "SELECT CAST(count(*) AS INTEGER) AS n FROM raw");

    onStatus("Comparing rows that share a contact or a name block");
    const candidates = await candidatePairs(conn, settings);
    const tables = ["s"];
    let sizes = [];
    if (settings.id) {
      onStatus("Comparing rows under one ID");
      sizes = await overMergePairs(conn, settings);
      tables.push("op");
    }
    const rows = await cleanedRows(conn, tables);
    const pairs = await rowsOf(conn, "SELECT a, b, jw, spec_jw, address_jw FROM s");

    onStatus("Grading and grouping");
    const options = { weak: settings.weak, shared: settings.shared, merged: settings.merged };
    const graded = gradeAll(pairs, rows, settings);
    const ids = {};
    if (settings.id) for (const [rid, r] of rows) ids[rid] = r.id;
    const built = D.buildGroups(graded.map((p) => [p.a, p.b, p.grade]), ids, options);
    const { lists, list_totals: listTotals, pan_conflicts: panConflicts, counts, links } = summarise(graded, built, options);
    // Groups already under one ID: counted in full, listed as examples unless asked.
    const listed = { ...built, groups: D.listedGroups(built.groups, options) };

    let overmerge = null;
    if (settings.id) {
      const idPairs = (await rowsOf(conn, "SELECT id, a, b, jw, spec_jw, address_jw FROM op")).map((p) => ({
        ...D.pairFeatures(rows.get(Number(p.a)), rows.get(Number(p.b)), p, { address_on: settings.address_on }),
        id: p.id, a: Number(p.a), b: Number(p.b),
      }));
      overmerge = D.checkOverMerges(sizes, idPairs, settings.id);
    }

    onStatus("Fetching the rows to show");
    const left = await leftOut(conn, chosen);
    const shown = new Set();
    for (const g of listed.groups) g.rows.forEach((r) => shown.add(r));
    for (const g of built.large) g.rows.forEach((r) => shown.add(r));
    for (const list of Object.values(lists)) list.forEach((p) => { shown.add(p.a); shown.add(p.b); });
    for (const g of panConflicts) g.rows.forEach((r) => shown.add(r));
    if (overmerge) for (const f of overmerge.flagged.concat(overmerge.not_confirmed)) f.rows.forEach((r) => shown.add(r));
    const details = await shownRows(conn, chosen, [...shown].sort((x, y) => x - y));

    return {
      settings: {
        roles: settings.roles, id: settings.id || null, id2: settings.id2 || null,
        address_on: Boolean(settings.address_on), weak: Boolean(settings.weak), shared: Boolean(settings.shared),
        merged: Boolean(settings.merged),
      },
      rows: Number(total),
      candidate_pairs: candidates,
      graded_pairs: graded.length,
      summary: built.summary,
      messages: built.messages,
      groups: groupLinks(graded, listed),
      large: built.large,
      lists,
      list_totals: listTotals,
      pan_conflicts: panConflicts,
      counts,
      links,
      left_out: left,
      overmerge,
      details,
      thresholds: D.thresholdRows(),
      seconds: Number(((performance.now() - started) / 1000).toFixed(2)),
    };
  });
}

// The SQL cleaners on every row of a small file, with the raw values, so
// tools/check_duplicates.py can compare them with the JS cleaners.
async function cleanFile(file, delimiter, settings) {
  await restartEngine();
  return withCsv(file, delimiter, async ({ conn, columns, readCsv }) => {
    const chosen = chosenColumns(settings);
    await readRaw(conn, columns, readCsv, chosen);
    await cleanRaw(conn, chosen, settings);
    return (await rowsOf(conn, `SELECT raw.*, c.name_raw, c.nm, c.mobile AS c_mobile, c.email AS c_email,
        c.pan AS c_pan, c.pin AS c_pin, c.spec AS c_spec, c.address AS c_address, c.id AS c_id
      FROM raw JOIN c USING (rid) ORDER BY rid`)).map((r) => ({ ...r, rid: Number(r.rid) }));
  });
}

export { findDuplicates, cleanFile };
