// In-browser profiling with DuckDB-WASM: the file is read by the browser and
// never uploaded. Same rules and same results as the main app's profiler
// (backend/app/core/profiler.py); tests/test_profile_rules.py keeps them in step.
//
// Needs /static/lab/profile-rules.js loaded first (window.OpenProfileRules).
// Used by /static/lab/duckdb.html and by the main app for files above the
// upload limit.

// ------------------------------------------------------------------
// Engine: pinned DuckDB-WASM release from the CDN. For offline testing,
// ?engine=/same/site/path serves the same files from this site instead.
// Only same-site paths are accepted, so a link cannot load foreign code.
// ------------------------------------------------------------------
const VERSION = "1.32.0";
const CDN = `https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@${VERSION}`;
const engineParam = new URLSearchParams(location.search).get("engine");
const LOCAL = engineParam && /^\/(?!\/)[\w\-./]+$/.test(engineParam) ? engineParam.replace(/\/$/, "") : null;
const MODULE_URL = LOCAL ? `${LOCAL}/duckdb-esm-bundle.js` : `${CDN}/+esm`;
const DIST = LOCAL ? `${LOCAL}/dist` : `${CDN}/dist`;

const SINGLE_COLUMN = "\u001f";   // a character that never appears in data

let duckdb, db, starting;

// Loads the engine once; later calls reuse it.
function startEngine() {
  starting ||= loadEngine().catch((error) => { starting = null; throw error; });
  return starting;
}

const engineReady = () => Boolean(db);

// Stops a running profile at once by shutting the engine down (DuckDB-WASM
// cannot interrupt a single long query otherwise). The next profile starts
// the engine again, from the browser cache.
let cancelled = false;
async function cancel() {
  if (!db) return;
  cancelled = true;
  const engine = db;
  db = null;
  starting = null;
  await engine.terminate().catch(() => {});
}

// Shuts the engine down and starts a new one, so the next run begins with an
// empty heap: the duplicate check runs after profiling in a fresh engine
// (terminating the worker gives its memory back at once).
async function restartEngine() {
  const old = db;
  db = null;
  starting = null;
  if (old) await old.terminate().catch(() => {});
  return startEngine();
}

async function loadEngine() {
  duckdb = await import(MODULE_URL);
  const bundle = await duckdb.selectBundle({
    mvp: { mainModule: `${DIST}/duckdb-mvp.wasm`, mainWorker: `${DIST}/duckdb-browser-mvp.worker.js` },
    eh: { mainModule: `${DIST}/duckdb-eh.wasm`, mainWorker: `${DIST}/duckdb-browser-eh.worker.js` },
  });
  // The multi-threaded build ("coi") is deliberately not offered: in testing
  // with DuckDB-WASM 1.32.0 it returned 0 rows for a 101-column file read from
  // disk, and was slower. A silently wrong profile is worse than a slow one.
  // Absolute URL so the worker resolves it from inside a blob.
  const workerSource = new URL(bundle.mainWorker, location.href).href;
  const workerUrl = URL.createObjectURL(
    new Blob([`importScripts(${JSON.stringify(workerSource)});`], { type: "text/javascript" })
  );
  db = new duckdb.AsyncDuckDB(new duckdb.VoidLogger(), new Worker(workerUrl));
  await db.instantiate(new URL(bundle.mainModule, location.href).href);
  URL.revokeObjectURL(workerUrl);
}

// ------------------------------------------------------------------
// Delimiter and header are decided here, never by DuckDB's auto-detection
// (it silently misread a malformed file and a space-delimited file).
// ------------------------------------------------------------------
function splitRecord(line, delimiter) {
  const fields = [];
  let field = "", quoted = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (quoted) {
      if (ch === '"' && line[i + 1] === '"') { field += '"'; i++; }
      else if (ch === '"') quoted = false;
      else field += ch;
    } else if (ch === '"' && field === "") quoted = true;
    else if (ch === delimiter) { fields.push(field); field = ""; }
    else field += ch;
  }
  fields.push(field);
  return fields;
}

// Records from the start of the file, keeping quoted line breaks inside a field.
function firstRecords(text, max = 30) {
  const records = [];
  let current = "", quoted = false;
  for (const ch of text) {
    if (ch === '"') quoted = !quoted;
    if (!quoted && (ch === "\n" || ch === "\r")) {
      if (current.trim() !== "") records.push(current);
      current = "";
      if (records.length >= max) break;
      continue;
    }
    current += ch;
  }
  if (current.trim() !== "" && records.length < max) records.push(current);
  return records;
}

const DELIMITER_CANDIDATES = [",", ";", "|", "\t", " "];

function detectDelimiter(records) {
  // Same preference order as the Python detector; space comes last
  // because ordinary text contains spaces.
  for (const delimiter of DELIMITER_CANDIDATES) {
    const widths = records.map((r) => splitRecord(r, delimiter).length);
    if (widths[0] > 1 && widths.every((w) => w === widths[0])) return delimiter;
  }
  // No delimiter gives every line the same width: the file has bad rows.
  // Pick the delimiter that splits the header and most lines, so the bad
  // rows are reported, instead of silently reading each line as one value.
  for (const delimiter of DELIMITER_CANDIDATES.slice(0, 4)) {
    const widths = records.map((r) => splitRecord(r, delimiter).length);
    const matching = widths.filter((w) => w === widths[0]).length;
    if (widths[0] > 1 && matching / widths.length >= 0.5) return delimiter;
  }
  return SINGLE_COLUMN;
}

function uniqueNames(names) {
  const seen = new Map();
  return names.map((raw, index) => {
    let name = raw.trim() || `column_${index + 1}`;
    const count = seen.get(name) || 0;
    seen.set(name, count + 1);
    if (count) name = `${name}_${count + 1}`;
    return name;
  });
}

const R = window.OpenProfileRules;
// Round half to even on the exact value, like Python's round(), so results match the main app.
const round2 = (value) => R.roundHalfEven(value, 2);
const round4 = (value) => R.roundHalfEven(value, 4);

// Text read back from DuckDB loses one leading U+FEFF (byte-order mark) on its
// way to JavaScript, so a value starting with one gets a second: exactly the
// original then arrives. Used for every value shown to the user.
const keepLeadingBom = (expr) =>
  `(CASE WHEN starts_with(${expr}, chr(65279)) THEN chr(65279) || ${expr} ELSE ${expr} END)`;

const sqlString = (text) => `'${text.replace(/'/g, "''")}'`;
const sqlIdent = (text) => `"${text.replace(/"/g, '""')}"`;
const delimiterLabel = (d) => ({ ",": "Comma", ";": "Semicolon", "|": "Pipe", "\t": "Tab", " ": "Space" }[d] || "None (single column)");

// ------------------------------------------------------------------
// Types, validation and number statistics: the same rules as the main app
// (backend/app/core/profiler.py), computed in SQL on each column's distinct
// trimmed values ("u": t = trimmed value, n = how many rows have it).
// ------------------------------------------------------------------
const hex4 = (ch) => ch.codePointAt(0).toString(16).padStart(4, "0");
// Whitespace as SQL text for trim(), and as a regex class (RE2 \x{....}).
const WS = R.WHITESPACE_CHARS.map((ch) => `chr(${ch.codePointAt(0)})`).join(" || ");
const WS_CLASS = R.WHITESPACE_CHARS.map((ch) => `\\x{${hex4(ch)}}`).join("");
const PHONE_STRIP = `[${WS_CLASS}().-]`;
const PHONE_SHAPE = "^\\+?[0-9]{7,15}$";
const EMAIL_SHAPE = "^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)+$";
const NUMBER_EXCLUDED_TYPES = new Set([
  "Code", "Identifier", "Postal Code", "Phone Number", "Date", "Datetime", "Boolean", "Empty",
]);
const yes = (expr) => `coalesce(${expr}, false)`;   // NULL never counts as "passes"

// SQL that is true when t is a real calendar date/time in temporalFormat.
// The year as SQL: four digits as written, or two digits by Oracle's RR rule.
function yearSql(parts, re, cast) {
  if (parts.year) return `${cast}(regexp_extract(t, ${re}, ${parts.year}) AS INTEGER)`;
  const yy = `${cast}(regexp_extract(t, ${re}, ${parts.year2}) AS INTEGER)`;
  return `(CASE WHEN ${yy} < ${R.TWO_DIGIT_YEAR_PIVOT} THEN 2000 + ${yy} ELSE 1900 + ${yy} END)`;
}

function temporalCheck(temporalFormat) {
  const { regex, parts } = R.formatShape(temporalFormat);
  const re = sqlString(regex);
  const part = (name, fallback = "0") =>
    name === "year" ? yearSql(parts, re, "TRY_CAST")
      : parts[name] ? `TRY_CAST(regexp_extract(t, ${re}, ${parts[name]}) AS INTEGER)` : fallback;
  const month = parts.monthName
    ? `list_position(${"[" + R.MONTH_NAMES.map(sqlString).join(", ") + "]"}, lower(regexp_extract(t, ${re}, ${parts.monthName})))`
    : part("month");
  return `CASE WHEN regexp_matches(t, ${re})
    THEN ${yes(`op_valid_moment(${part("year")}, ${month}, ${part("day")}, ${part("hour")}, ${part("minute")}, ${part("second")})`)}
    ELSE false END`;
}

async function defineMacros(conn) {
  // Proleptic Gregorian calendar (year 0 is a leap year), hours 0-23,
  // minutes 0-59, seconds 0-60 (a leap second is accepted, as in the main app).
  await conn.query(`CREATE OR REPLACE TEMP MACRO op_days_in_month(y, m) AS
    CASE WHEN m IN (4, 6, 9, 11) THEN 30
         WHEN m = 2 THEN CASE WHEN y % 4 = 0 AND (y % 100 <> 0 OR y % 400 = 0) THEN 29 ELSE 28 END
         ELSE 31 END`);
  // Days since 1970-01-01, same algorithm as R.daysFromCivil (all values positive).
  await conn.query(`CREATE OR REPLACE TEMP MACRO op_shifted_year(y, m) AS
    y - (CASE WHEN m <= 2 THEN 1 ELSE 0 END) + ${R.SHIFT_YEARS}`);
  await conn.query(`CREATE OR REPLACE TEMP MACRO op_days(y, m, d) AS
    (op_shifted_year(y, m) // 400) * 146097
    + (op_shifted_year(y, m) - (op_shifted_year(y, m) // 400) * 400) * 365
    + (op_shifted_year(y, m) - (op_shifted_year(y, m) // 400) * 400) // 4
    - (op_shifted_year(y, m) - (op_shifted_year(y, m) // 400) * 400) // 100
    + (153 * (m + CASE WHEN m > 2 THEN -3 ELSE 9 END) + 2) // 5 + d - 1
    - 719468 - ${R.SHIFT_DAYS}`);
  await conn.query(`CREATE OR REPLACE TEMP MACRO op_valid_moment(y, m, d, h, mi, s) AS
    m BETWEEN 1 AND 12 AND d BETWEEN 1 AND op_days_in_month(y, m)
    AND h BETWEEN 0 AND 23 AND mi BETWEEN 0 AND 59 AND s BETWEEN 0 AND 60`);
}

const INTEGER_CHECK = `regexp_matches(t, ${sqlString(R.INTEGER_SHAPE)})
  AND TRY_CAST(t AS HUGEINT) BETWEEN ${R.INT64_MIN} AND ${R.INT64_MAX}`;
const DECIMAL_VALUE = `CASE WHEN regexp_matches(t, ${sqlString(R.DECIMAL_SHAPE)}) THEN TRY_CAST(t AS DOUBLE) END`;

// Mirrors infer_string_type(): the first rule that fits wins. Rules run one
// at a time, and an "every value" rule stops at the first value that fails,
// so a text column with many distinct values is rejected as a number quickly.
async function inferType(conn, name) {
  const q = async (sql) => (await conn.query(sql)).toArray()[0].toJSON();
  const every = async (condition) =>
    Number((await q(`SELECT count(*) AS n FROM (SELECT 1 FROM u WHERE NOT ${yes(condition)} LIMIT 1)`)).n) === 0;
  const some = async (condition) =>
    Number((await q(`SELECT count(*) AS n FROM (SELECT 1 FROM u WHERE ${yes(condition)} LIMIT 1)`)).n) === 1;

  const totals = await q("SELECT count(*) AS k, coalesce(sum(n), 0) AS rows FROM u");
  if (!Number(totals.k)) return { type: "Empty" };
  const rows = Number(totals.rows);

  if (R.hasHint(name, R.POSTAL_HINTS) && await every("regexp_matches(t, '^[0-9]{3,12}$')")) return { type: "Postal Code" };
  if (R.isPhoneName(name)) {
    const phone = await q(`SELECT coalesce(sum(n), 0) AS valid FROM u WHERE
      regexp_matches(regexp_replace(t, ${sqlString(PHONE_STRIP)}, '', 'g'), ${sqlString(PHONE_SHAPE)})`);
    if (Number(phone.valid) / rows >= R.HALF_SHARE) return { type: "Phone Number" };
  }
  if (R.isIdentifierName(name)) return { type: "Identifier" };
  if (await every("lower(t) IN ('true', 'false', 'yes', 'no')")) return { type: "Boolean" };
  if (R.isDateName(name) && await every("regexp_matches(t, '^[0-9]{8}$')")
      && await every(temporalCheck(R.COMPACT_DATE_FORMAT))) {
    return { type: "Date", format: R.COMPACT_DATE_FORMAT };
  }
  if (R.isIdNumberName(name)) {
    const { digits } = await q("SELECT coalesce(sum(n) FILTER (WHERE regexp_matches(t, '[0-9]')), 0) AS digits FROM u");
    if (Number(digits) / rows >= R.HALF_SHARE) return (await temporalType(every)) || { type: "Identifier" };
  }
  const digitsOnly = await every("regexp_matches(t, '^-?[0-9]+$')");
  if (digitsOnly && await some("regexp_matches(t, '^-?0[0-9]')")) return { type: "Code" };
  if (await every(INTEGER_CHECK)) return { type: "Integer" };
  if (await every(`isfinite(${DECIMAL_VALUE})`)) return { type: "Decimal" };
  return (await temporalType(every)) || { type: "String" };
}

// The first date or date-time format that every value fits, or null.
async function temporalType(every) {
  if (!await every("regexp_matches(t, '^[0-9]')")) return null;   // every date/time format starts with a digit
  for (const [kind, formats] of [["Date", R.DATE_FORMATS], ["Datetime", R.DATETIME_FORMATS]]) {
    for (const temporalFormat of formats) {
      if (await every(temporalCheck(temporalFormat))) return { type: kind, format: temporalFormat };
    }
  }
  return null;
}

// Mirrors calculate_date_statistics(): format, range, future and dummy dates,
// ambiguous day/month. Each value becomes microseconds since 1970 (a leap
// second rolls into the next minute, fractions beyond microseconds are
// dropped, as the main app's parser does); min/max are formatted from those.
const EMPTY_DATES = {
  date_format: null, date_format_ambiguous: null, date_min: null, date_max: null,
  future_date_count: null, dummy_date_count: null, date_format_mix: [], unparsed_date_count: null,
  century_assumed: null, year_distribution: [],
};

// Mirrors calculate_date_format_mix(): in a text column that is mostly dates,
// each distinct value takes the first format it fits (type-detection order,
// day-first before month-first); counts are weighted by rows. The other values
// are counted only when the column is clearly dates. Placeholders are left out.
async function dateFormatMix(conn, name) {
  const [gate] = (await conn.query(`SELECT coalesce(sum(n), 0) AS total,
      coalesce(sum(n) FILTER (WHERE regexp_matches(t, '^[0-9]')), 0) AS digit_first
      FROM u WHERE NOT ${isPlaceholderWord("t")}`)).toArray().map((r) => r.toJSON());
  const total = Number(gate.total);
  if (!total || Number(gate.digit_first) / total < R.HALF_SHARE) return EMPTY_DATES;
  const candidates = [
    ...(R.isDateName(name) ? [R.COMPACT_DATE_FORMAT] : []), ...R.DATE_FORMATS, ...R.DATETIME_FORMATS,
  ];
  const whens = candidates.map((fm, i) => {
    const check = fm === R.COMPACT_DATE_FORMAT
      ? `regexp_matches(t, '^[0-9]{8}$') AND ${yes(temporalCheck(fm))}` : yes(temporalCheck(fm));
    return `WHEN ${check} THEN ${i}`;
  }).join("\n      ");
  const rows = (await conn.query(`SELECT f, sum(n) AS n FROM
      (SELECT n, CASE ${whens} ELSE -1 END AS f
        FROM u WHERE NOT ${isPlaceholderWord("t")}) GROUP BY f`)).toArray().map((r) => r.toJSON());
  const unparsed = Number(rows.find((r) => Number(r.f) === -1)?.n ?? 0);
  const share = (total - unparsed) / total;
  if (share < R.HALF_SHARE) return EMPTY_DATES;
  const mix = rows.filter((r) => Number(r.f) >= 0)
    .map((r) => ({ format: R.describeDateFormat(candidates[Number(r.f)]), count: Number(r.n) }))
    .sort((a, b) => b.count - a.count || (a.format < b.format ? -1 : a.format > b.format ? 1 : 0));
  return { ...EMPTY_DATES, date_format_mix: mix, unparsed_date_count: share >= R.dateMinShare(name) ? unparsed : null };
}

// SQL over t for a value in temporalFormat: its days since 1970, seconds
// into the day (60 for a leap second) and microseconds. Needs defineMacros().
function temporalPartsSql(temporalFormat) {
  const { regex, parts } = R.formatShape(temporalFormat);
  const re = sqlString(regex);
  const part = (name) => name === "year" ? `(${yearSql(parts, re, "CAST")})::BIGINT`
    : parts[name] ? `CAST(regexp_extract(t, ${re}, ${parts[name]}) AS BIGINT)` : "0";
  const month = parts.monthName
    ? `list_position(${"[" + R.MONTH_NAMES.map(sqlString).join(", ") + "]"}, lower(regexp_extract(t, ${re}, ${parts.monthName})))::BIGINT`
    : part("month");
  const micros = parts.fraction
    ? `CASE WHEN regexp_extract(t, ${re}, ${parts.fraction}) = '' THEN 0
        ELSE CAST(rpad(substr(regexp_extract(t, ${re}, ${parts.fraction}), 2, 6), 6, '0') AS BIGINT) END`
    : "0";
  return {
    days: `op_days(${part("year")}, ${month}, ${part("day")})`,
    secs: `${part("hour")} * 3600 + ${part("minute")} * 60 + ${part("second")}`,
    micros,
  };
}

// Dummy dates: before 1900-01-01, or exactly 1900-01-01 or 9999-12-31 (days since 1970).
const DUMMY_DAYS = [R.daysFromCivil(1900, 1, 1), R.daysFromCivil(9999, 12, 31)];
const localToday = () => {
  const now = new Date();
  return R.daysFromCivil(now.getFullYear(), now.getMonth() + 1, now.getDate());
};

async function dateStatistics(conn, inferred, name) {
  if (inferred.type === "String") return dateFormatMix(conn, name);
  if (!["Date", "Datetime"].includes(inferred.type) || !inferred.format) return EMPTY_DATES;
  const sql = temporalPartsSql(inferred.format);
  const today = localToday();
  const dummyDays = DUMMY_DAYS;
  // dk: per distinct value, its day (after any leap-second roll-over) and moment.
  await conn.query(`CREATE OR REPLACE TEMP TABLE dk AS
    WITH p AS (SELECT n, ${sql.days} AS days,
                      ${sql.secs} AS secs,
                      ${sql.micros} AS micros FROM u)
    SELECT n, days + secs // 86400 AS day, (days * 86400 + secs) * 1000000 + micros AS moment FROM p`);
  const row = (await conn.query(`SELECT min(moment) AS mn, max(moment) AS mx,
      coalesce(sum(n) FILTER (WHERE day > ${today}), 0) AS future,
      coalesce(sum(n) FILTER (WHERE day < ${dummyDays[0]} OR day IN (${dummyDays.join(", ")})), 0) AS dummy
    FROM dk`)).toArray()[0].toJSON();
  // Mirrors year_distribution: rows per calendar year of the parsed date.
  const perYear = new Map();
  for (const r of (await conn.query("SELECT day, sum(n) AS n FROM dk GROUP BY day")).toArray()) {
    const { day, n } = r.toJSON();
    const year = R.civilFromDays(Number(day))[0];
    perYear.set(year, (perYear.get(year) || 0) + Number(n));
  }
  // Whole seconds, rounded down (moments before 1970 are negative).
  const seconds = (moment) => {
    const big = BigInt(moment), million = 1000000n;
    return Number((big - (((big % million) + million) % million)) / million);
  };
  const alternative = R.AMBIGUOUS_DATE_ALTERNATIVES[inferred.format];
  const ambiguous = alternative ? await everyValue(conn, temporalCheck(alternative)) : false;
  const withTime = inferred.type === "Datetime";
  return {
    ...EMPTY_DATES,
    date_format: R.describeDateFormat(inferred.format),
    year_distribution: [...perYear].sort((a, b) => a[0] - b[0]).map(([year, count]) => ({ year, count })),
    century_assumed: inferred.format.includes("%y"),   // two-digit year, RR rule
    date_format_ambiguous: ambiguous,
    date_min: R.formatMoment(seconds(row.mn), withTime),
    date_max: R.formatMoment(seconds(row.mx), withTime),
    future_date_count: Number(row.future),
    dummy_date_count: Number(row.dummy),
  };
}

// True when the condition holds for every value in u (stops at the first failure).
async function everyValue(conn, condition) {
  const r = (await conn.query(`SELECT count(*) AS n FROM (SELECT 1 FROM u WHERE NOT ${yes(condition)} LIMIT 1)`)).toArray()[0].toJSON();
  return Number(r.n) === 0;
}

const EMPTY_VALIDATION = { validation_type: null, valid_count: null, invalid_count: null, validity_percentage: null };

// Mirrors validate_column(): email / phone format checks for recognised names.
async function validateColumn(conn, name) {
  let kind, check;
  if (R.hasHint(name, R.EMAIL_HINTS)) { kind = "Email"; check = `regexp_matches(t, ${sqlString(EMAIL_SHAPE)})`; }
  else if (R.isPhoneName(name)) {
    kind = "Phone Number";
    check = `regexp_matches(regexp_replace(t, ${sqlString(PHONE_STRIP)}, '', 'g'), ${sqlString(PHONE_SHAPE)})`;
  } else return EMPTY_VALIDATION;
  // The name alone is not enough (MobileValidated holds Yes/No): validate only
  // when at least half the values look right (an "@", or at least 7 digits).
  // In an identifier (mobile_device_id) digits are not enough: half must be phone numbers.
  const looksRight = kind === "Email" ? "contains(t, '@')" : R.isIdentifierName(name) ? check
    : "length(regexp_replace(t, '[^0-9]', '', 'g')) >= 7";
  const r = (await conn.query(`SELECT coalesce(sum(n), 0) AS checked,
      coalesce(sum(n) FILTER (WHERE ${check}), 0) AS valid,
      coalesce(sum(n) FILTER (WHERE ${looksRight}), 0) AS looks_right FROM u`)).toArray()[0].toJSON();
  const checked = Number(r.checked), valid = Number(r.valid);
  if (!checked || Number(r.looks_right) / checked < R.HALF_SHARE) return EMPTY_VALIDATION;
  return {
    validation_type: kind,
    valid_count: valid,
    invalid_count: checked - valid,
    validity_percentage: checked ? round2(valid / checked * 100) : 0.0,
  };
}

const EMPTY_NUMBERS = {
  numeric_min: null, numeric_max: null, numeric_mean: null, numeric_median: null, numeric_stddev: null,
  numeric_invalid_count: null, numeric_q1: null, numeric_q3: null, numeric_iqr: null, numeric_outlier_count: null,
  negative_count: null, negative_unusual: null,
};

// Mirrors calculate_numeric_statistics(), from (value, count) groups.
// Quantiles use linear interpolation between the values at positions
// floor and ceil of q * (N - 1), as Polars does. half_numbers is not part of
// the profile: at least half the values are numbers, so signs and decimal
// points are not special characters. Placeholders are left out: they are
// missing values, not text among the numbers.
async function numericStatistics(conn, inferredType, name) {
  if (NUMBER_EXCLUDED_TYPES.has(inferredType) || R.isCodeName(name)) return { ...EMPTY_NUMBERS, half_numbers: false };
  await conn.query(`CREATE OR REPLACE TEMP TABLE nums AS
    SELECT d, sum(n) AS n FROM (SELECT ${DECIMAL_VALUE} AS d, n FROM u) WHERE isfinite(d) GROUP BY d`);
  const usable = Number((await conn.query(`SELECT coalesce(sum(n), 0) AS n FROM u
      WHERE NOT ${isPlaceholderWord("t")}`)).toArray()[0].toJSON().n);
  const base = (await conn.query(`SELECT coalesce(sum(n), 0) AS valid, min(d) AS mn, max(d) AS mx,
      fsum(d * n) / sum(n) AS mean FROM nums`)).toArray()[0].toJSON();
  const valid = Number(base.valid);
  const share = usable ? valid / usable : 0;
  if (share < R.CLEAR_MAJORITY_SHARE) return { ...EMPTY_NUMBERS, half_numbers: share >= R.HALF_SHARE };

  const mean = Number(base.mean);
  // Value at each 0-based position of the sorted list, in one pass:
  // the smallest value whose running count passes the position.
  const valueAt = async (positions) => {
    const picks = positions.map((pos, i) => `min(d) FILTER (WHERE upto > ${pos}) AS v${i}`).join(", ");
    const row = (await conn.query(`SELECT ${picks} FROM
      (SELECT d, sum(n) OVER (ORDER BY d ROWS UNBOUNDED PRECEDING) AS upto FROM nums)`)).toArray()[0].toJSON();
    return new Map(positions.map((pos, i) => [pos, Number(row[`v${i}`])]));
  };
  const quantile = (q, values) => {
    const index = (valid - 1) * q, lower = Math.floor(index), upper = Math.ceil(index);
    const lo = values.get(lower), hi = values.get(upper);
    return lo + (hi - lo) * (index - lower);
  };
  const positions = new Set();
  for (const q of [0.25, 0.5, 0.75]) {
    positions.add(Math.floor((valid - 1) * q)); positions.add(Math.ceil((valid - 1) * q));
  }
  const values = await valueAt([...positions]);
  const q1 = quantile(0.25, values), q3 = quantile(0.75, values);
  const midA = values.get(Math.floor((valid - 1) / 2)), midB = values.get(Math.ceil((valid - 1) / 2));
  const median = valid % 2 ? midA : (midA + midB) / 2;
  const iqr = q3 - q1, lowerBound = q1 - 1.5 * iqr, upperBound = q3 + 1.5 * iqr;
  const spread = (await conn.query(`SELECT fsum(n * (d - ${mean}) * (d - ${mean})) AS ss,
      coalesce(sum(n) FILTER (WHERE d < ${lowerBound} OR d > ${upperBound}), 0) AS outliers FROM nums`)).toArray()[0].toJSON();

  return {
    numeric_min: Number(base.mn),
    numeric_max: Number(base.mx),
    numeric_mean: round4(mean),
    numeric_median: round4(median),
    numeric_stddev: valid > 1 ? round4(Math.sqrt(Number(spread.ss) / (valid - 1))) : 0.0,
    half_numbers: true,
    numeric_invalid_count: usable - valid,
    numeric_q1: round4(q1),
    numeric_q3: round4(q3),
    numeric_iqr: round4(iqr),
    numeric_outlier_count: Number(spread.outliers),
    ...(await negativeNumbers(conn, name, valid, Number(base.mn), median)),
  };
}

// Mirrors the negative numbers part of checks.column_checks().
async function negativeNumbers(conn, name, valid, smallest, median) {
  if (smallest >= 0) return { negative_count: 0, negative_unusual: false };
  const near = median ? `abs(d) * 100 <= ${R.NEGATIVE_NEAR_PERCENTAGE * median}` : "true";
  const row = (await conn.query(`SELECT sum(n) FILTER (WHERE d < 0) AS negative,
      coalesce(sum(n) FILTER (WHERE d < 0 AND ${near}), 0) AS below,
      coalesce(sum(n) FILTER (WHERE d > 0 AND ${near}), 0) AS above,
      coalesce(max(n) FILTER (WHERE d IN (${R.NEGATIVE_CODES.join(", ")})), 0) AS code
    FROM nums`)).toArray()[0].toJSON();
  const negative = Number(row.negative);
  return {
    negative_count: negative,
    negative_unusual: R.negativeUnusual(name, valid, negative, Number(row.below), Number(row.above), Number(row.code), median),
  };
}

// Mirrors calculate_patterns(): character classes, format masks and lengths.
// Masks: digits -> 9, combining marks dropped, upper-case -> A, lower-case -> a,
// letters without case (Devanagari, Tamil...) -> A. Classes and masks use the
// trimmed values (u); lengths use the values as stored (g), like the main app.
const TOP_PATTERN_LIMIT = 10;
const EMPTY_PATTERNS = {
  character_class_counts: null, length_distribution: [], distinct_length_count: 0,
  top_patterns: [], distinct_pattern_count: 0, main_pattern: null,
};
const MASK_SQL = `regexp_replace(regexp_replace(regexp_replace(regexp_replace(regexp_replace(
  t, '\\p{N}', '9', 'g'), '\\p{M}', '', 'g'), '\\p{Lu}', 'A', 'g'), '\\p{Ll}', 'a', 'g'), '[^\\P{L}Aa]', 'A', 'g')`;

// Character classes are decided from the mask, so they are checked once per
// distinct mask instead of once per value. Exact because a mask has 9 only
// where the value has a digit (\p{N}), A/a only where it has a letter, keeps
// spaces and other characters as they are, and drops combining marks:
//   numeric      = ASCII digits only   -> mask is all 9 and the value is ASCII
//   alphabetic   = letters/marks/space -> mask has only A, a, space (or nothing left)
//   alphanumeric = letters/marks/digits/space with a letter and a digit
//                -> mask has only A, a, 9, space, with an A/a and a 9
async function calculatePatterns(conn) {
  const rowsOf = async (sql) => (await conn.query(sql)).toArray().map((r) => r.toJSON());
  await conn.query(`CREATE OR REPLACE TEMP TABLE pm AS
    SELECT mask, ascii, sum(n) AS n FROM
      (SELECT ${MASK_SQL} AS mask, strlen(t) = length(t) AS ascii, n FROM u)
    GROUP BY ALL`);
  const [totals] = await rowsOf(`SELECT coalesce(sum(n), 0) AS total,
      coalesce(sum(n) FILTER (WHERE ascii AND regexp_matches(mask, '^9+$')), 0) AS numeric,
      coalesce(sum(n) FILTER (WHERE regexp_matches(mask, '^[Aa ]*$')), 0) AS alphabetic,
      coalesce(sum(n) FILTER (WHERE regexp_matches(mask, '^[Aa9 ]*$')
        AND regexp_matches(mask, '[Aa]') AND contains(mask, '9')), 0) AS alphanumeric
    FROM pm`);
  const total = Number(totals.total);
  if (!total) return EMPTY_PATTERNS;
  const ranked = (rows, key) => rows.map((r) => ({
    [key]: key === "length" ? Number(r.k) : r.k,
    count: Number(r.n),
    percentage: round2(Number(r.n) / total * 100),
  }));
  // Only the top rows come back, with the number of distinct keys alongside.
  const top = (grouped, text) => rowsOf(`SELECT ${text ? keepLeadingBom("k") : "k"} AS k, n, count(*) OVER () AS distinct_keys
    FROM (${grouped}) ORDER BY n DESC, k LIMIT ${TOP_PATTERN_LIMIT}`);
  const patterns = await top("SELECT mask AS k, sum(n) AS n FROM pm GROUP BY k", true);
  const lengths = await top(`SELECT length(val) AS k, sum(n) AS n FROM g
    WHERE val IS NOT NULL AND trim(val, ${WS}) <> '' GROUP BY k`);
  const numeric = Number(totals.numeric), alphabetic = Number(totals.alphabetic), alphanumeric = Number(totals.alphanumeric);
  const topPatterns = ranked(patterns, "pattern");
  const distinctPatterns = Number(patterns[0]?.distinct_keys ?? 0);
  return {
    character_class_counts: { numeric, alphabetic, alphanumeric, other: total - numeric - alphabetic - alphanumeric },
    length_distribution: ranked(lengths, "length"),
    distinct_length_count: Number(lengths[0]?.distinct_keys ?? 0),
    top_patterns: topPatterns,
    distinct_pattern_count: distinctPatterns,
    main_pattern: R.mainPattern(topPatterns, total, distinctPatterns),
  };
}

// Mirrors calculate_text_quality() and calculate_distinct_variants().
const PLACEHOLDER_VALUES = R.PLACEHOLDER_VALUES;
// Columns with at most this many distinct values list every value; others their top 10.
const LOW_CARDINALITY_LIMIT = 20;
const TOP_VALUE_LIMIT = 10;
const CHARACTER_CHECK_TYPES = new Set(R.CHARACTER_CHECK_TYPES);

// Mirrors the punctuation part of calculate_distinct_variants(): values that
// match once case, punctuation, symbols and spaces are ignored (DR. / DR).
// Skipped when every mask (from calculatePatterns) is only letters and
// digits: then nothing can differ by punctuation.
const PUNCTUATION_VARIANT_GROUP_LIMIT = 5;
const PUNCTUATION_VARIANT_VALUE_LIMIT = 5;
async function punctuationVariants(conn, check) {
  const none = { punctuation_variant_count: 0, punctuation_variant_groups: [] };
  if (!check) return none;
  const rowsOf = async (sql) => (await conn.query(sql)).toArray().map((r) => r.toJSON());
  const [gate] = await rowsOf("SELECT count(*) AS n FROM pm WHERE NOT regexp_matches(mask, '^[Aa9]*$')");
  if (!Number(gate.n)) return none;
  await conn.query(`CREATE OR REPLACE TEMP TABLE pv AS
    SELECT * FROM (SELECT t, n, lower(t) AS lowered, regexp_replace(lower(t), '[^\\p{L}\\p{M}\\p{N}]', '', 'g') AS k FROM u)
    WHERE k <> ''`);
  const [c] = await rowsOf("SELECT count(DISTINCT lowered) - count(DISTINCT k) AS variants FROM pv");
  const count = Number(c.variants);
  if (!count) return none;
  const groups = await rowsOf(`SELECT k, sum(n) AS total FROM pv GROUP BY k HAVING count(DISTINCT lowered) > 1
    ORDER BY total DESC, k LIMIT ${PUNCTUATION_VARIANT_GROUP_LIMIT}`);
  const members = await rowsOf(`SELECT k, ${keepLeadingBom("t")} AS t, n FROM (
      SELECT k, t, n, row_number() OVER (PARTITION BY k ORDER BY n DESC, t) AS rank FROM pv
      WHERE k IN (${groups.map((g) => sqlString(g.k)).join(", ")}))
    WHERE rank <= ${PUNCTUATION_VARIANT_VALUE_LIMIT} ORDER BY rank`);
  return {
    punctuation_variant_count: count,
    punctuation_variant_groups: groups.map((g) => ({
      count: Number(g.total),
      values: members.filter((m) => m.k === g.k).map((m) => ({ value: m.t, count: Number(m.n) })),
    })),
  };
}

// raw: counts over the stored (untrimmed) non-blank values, taken from the
// first statistics pass so the values are not trimmed a second time.
async function textQuality(conn, raw, inferredType, validationType, halfNumbers) {
  const rowsOf = async (sql) => (await conn.query(sql)).toArray().map((r) => r.toJSON());
  const placeholderList = `[${PLACEHOLDER_VALUES.map(sqlString).join(", ")}]`;
  const [q] = await rowsOf(`SELECT count(*) AS trimmed_distinct,
      count(DISTINCT lower(t)) AS case_insensitive_distinct,
      coalesce(sum(n), 0) AS checked,
      coalesce(sum(n) FILTER (WHERE regexp_matches(t, '[${WS_CLASS}]{2,}')), 0) AS double_space,
      coalesce(sum(n) FILTER (WHERE list_contains(${placeholderList}, upper(t))), 0) AS placeholders
    FROM u`);
  const checked = Number(q.checked);
  const trimmedDistinct = Number(q.trimmed_distinct), caseInsensitive = Number(q.case_insensitive_distinct);
  const variants = {
    trimmed_distinct_count: trimmedDistinct,
    case_insensitive_distinct_count: caseInsensitive,
    whitespace_variant_count: Number(raw.raw_distinct) - trimmedDistinct,
    case_variant_count: trimmedDistinct - caseInsensitive,
    ...(await punctuationVariants(conn, CHARACTER_CHECK_TYPES.has(inferredType) && !halfNumbers)),
  };
  const result = {
    text_checked_count: 0, leading_trailing_space_count: 0, double_space_count: 0, non_ascii_count: 0,
    placeholder_count: 0, placeholder_values: [], special_character_count: null, contains_digit_count: null,
    uppercase_count: null, lowercase_count: null, mixed_case_count: null,
  };
  if (!checked) return { ...result, ...variants };

  const placeholders = Number(q.placeholders);
  Object.assign(result, {
    text_checked_count: checked,
    leading_trailing_space_count: Number(raw.lead_trail),
    double_space_count: Number(q.double_space),
    non_ascii_count: Number(raw.non_ascii),
    placeholder_count: placeholders,
    placeholder_values: placeholders ? (await rowsOf(`SELECT ${keepLeadingBom("t")} AS value, n AS count FROM u
      WHERE list_contains(${placeholderList}, upper(t)) ORDER BY n DESC, t`)).map((r) => ({ value: r.value, count: Number(r.count) })) : [],
  });

  if (CHARACTER_CHECK_TYPES.has(inferredType) && !halfNumbers) {
    const [c] = await rowsOf(`SELECT
        coalesce(sum(n) FILTER (WHERE regexp_matches(t, '[^\\p{L}\\p{M}\\p{N}${WS_CLASS}]')), 0) AS special,
        coalesce(sum(n) FILTER (WHERE regexp_matches(t, '[0-9]')), 0) AS digit,
        coalesce(sum(n) FILTER (WHERE up AND NOT low), 0) AS upper_only,
        coalesce(sum(n) FILTER (WHERE low AND NOT up), 0) AS lower_only,
        coalesce(sum(n) FILTER (WHERE up AND low), 0) AS mixed
      FROM (SELECT t, n, regexp_matches(t, '\\p{Lu}') AS up, regexp_matches(t, '\\p{Ll}') AS low FROM u)`);
    Object.assign(result, {
      special_character_count: validationType ? null : Number(c.special),
      contains_digit_count: Number(c.digit),
      uppercase_count: Number(c.upper_only),
      lowercase_count: Number(c.lower_only),
      mixed_case_count: Number(c.mixed),
    });
  }
  return { ...result, ...variants };
}

// Mirrors calculate_flag_check(): for flag columns (name or values), the pair
// covering most rows and the values outside it.
const EMPTY_FLAG = { flag_pair: null, flag_other_count: null, flag_other_values: [] };
async function flagCheck(conn, name) {
  const pairs = R.FLAG_PAIRS;
  const [c] = (await conn.query(`SELECT coalesce(sum(n), 0) AS total, count(DISTINCT upper(t)) AS forms,
      ${pairs.map((p, i) => `coalesce(sum(n) FILTER (WHERE upper(t) IN (${p.map(sqlString).join(", ")})), 0) AS p${i}`).join(", ")}
    FROM u`)).toArray().map((x) => x.toJSON());
  const total = Number(c.total);
  if (!total) return EMPTY_FLAG;
  let best = 0;
  pairs.forEach((_, i) => { if (Number(c[`p${i}`]) > Number(c[`p${best}`])) best = i; });
  const covered = Number(c[`p${best}`]);
  if (!covered) return EMPTY_FLAG;
  const pair = pairs[best];
  // A column of only "1" is a constant code: digits need both 1 and 0.
  const bothDigits = !/^[0-9]$/.test(pair[0]) || Number((await conn.query(`SELECT count(DISTINCT upper(t)) AS k FROM u
      WHERE upper(t) IN (${pair.map(sqlString).join(", ")})`)).toArray()[0].toJSON().k) === 2;
  let byValues = covered / total >= R.FLAG_VALUE_SHARE && Number(c.forms) <= R.FLAG_MAX_DISTINCT && bothDigits;
  // 0, 1, 2, 3 is a count (children), not a flag with odd values.
  if (byValues && /^[0-9]$/.test(pair[0]) && covered < total) {
    byValues = Number((await conn.query(`SELECT count(*) AS k FROM u WHERE upper(t) NOT IN (${pair.map(sqlString).join(", ")})
      AND regexp_matches(t, '^[+-]?[0-9]+([.][0-9]+)?$')`)).toArray()[0].toJSON().k) === 0;
  }
  // A flag-like name still needs half its values to be the pair: risk_flag
  // may hold High / Medium / Low.
  const byName = R.isFlagName(name) && covered / total >= R.HALF_SHARE;
  if (!(byName || byValues)) return EMPTY_FLAG;
  const pairSql = pairs[best].map(sqlString).join(", ");
  const others = (await conn.query(`SELECT ${keepLeadingBom("t")} AS value, n AS count FROM u
      WHERE upper(t) NOT IN (${pairSql}) ORDER BY n DESC, t LIMIT ${R.FLAG_OTHER_VALUE_LIMIT}`)).toArray().map((x) => x.toJSON());
  return {
    flag_pair: pairs[best].join("/"),
    flag_other_count: total - covered,
    flag_other_values: others.map((o) => ({ value: o.value, count: Number(o.count) })),
  };
}

// Mirrors calculate_cleaned_lengths(): lengths after Excel's TRIM (ordinary
// spaces only), for text-stored columns; hidden characters counted for all.
// The average is rounded half away from zero like Excel's ROUND, exactly.
const NON_TEXT_TYPES = new Set(["Date", "Datetime", "Integer", "Decimal"]);
function roundHalfAwayFromZero(numerator, denominator, digits = 2) {
  const scale = 10n ** BigInt(digits);
  const n = BigInt(numerator), d = BigInt(denominator);
  return Number((n * scale * 2n + d) / (2n * d)) / Number(scale);
}
async function cleanedLengths(conn, inferredType) {
  const [r] = (await conn.query(`SELECT
      coalesce(sum(n) FILTER (WHERE regexp_matches(val, '[\\n\\r\\x{2028}\\x{2029}]')), 0) AS line_breaks,
      coalesce(sum(n) FILTER (WHERE regexp_matches(val, '[\\x{00a0}\\x{2007}\\x{202f}]')), 0) AS non_breaking,
      coalesce(sum(n) FILTER (WHERE regexp_matches(val, '[\\x{200b}\\x{200c}\\x{200d}\\x{2060}\\x{feff}]')), 0) AS zero_width
    FROM g WHERE val IS NOT NULL`)).toArray().map((x) => x.toJSON());
  const result = {
    cleaned_min_length: null, cleaned_max_length: null, cleaned_avg_length: null,
    line_break_count: Number(r.line_breaks),
    non_breaking_space_count: Number(r.non_breaking),
    zero_width_count: Number(r.zero_width),
  };
  if (NON_TEXT_TYPES.has(inferredType)) return result;
  const [c] = (await conn.query(`SELECT min(len) AS mn, max(len) AS mx,
      coalesce(sum(len * n), 0) AS total, coalesce(sum(n), 0) AS values_counted FROM (
        SELECT length(regexp_replace(trim(val, ' '), ' {2,}', ' ', 'g')) AS len, n FROM g WHERE val IS NOT NULL)
    WHERE len > 0`)).toArray().map((x) => x.toJSON());
  if (Number(c.values_counted)) {
    Object.assign(result, {
      cleaned_min_length: Number(c.mn),
      cleaned_max_length: Number(c.mx),
      cleaned_avg_length: roundHalfAwayFromZero(c.total, c.values_counted),
    });
  }
  return result;
}

// Mirrors the per-column summary in profile_dataframe(): percentages of rows,
// uniqueness and candidate keys.
function summaryFields(rows, nulls, blanks, distinct, nonBlankDistinct, info) {
  const pct = (part) => (rows ? round2(part / rows * 100) : 0.0);
  const filled = rows - nulls, usable = filled - blanks;
  // Every row has a value and no value repeats, even after trimming spaces.
  const isUnique = rows > 0 && nulls === 0 && blanks === 0 && info.trimmed_distinct_count === rows;
  return {
    data_type: "String",   // every column is read as text, as the main app reads CSV files
    total_rows: rows,
    null_percentage: pct(nulls),
    filled_count: filled,
    blank_percentage: pct(blanks),
    completeness_percentage: pct(usable),
    distinct_percentage: pct(nonBlankDistinct),
    duplicate_value_count: filled - distinct,
    is_constant: distinct === 1,
    is_empty: usable === 0,
    is_unique: isUnique,
    // Only identifier-like columns: in a small file a city can be unique by chance.
    is_candidate_key: isUnique && info.inferred_type === "Identifier",
    all_values_listed: 0 < distinct && distinct <= LOW_CARDINALITY_LIMIT,
  };
}

// ------------------------------------------------------------------
// Profiling
// ------------------------------------------------------------------
// onStatus(text, progress) receives progress for the page to show;
// progress is { step, done, total } (step: "read", "columns" or "rows").
// ------------------------------------------------------------------
// Large files (profile with options.multipass): the whole file is never held
// in memory. DuckDB reads it again from disk for each pass:
//   1. one 64-bit hash per row (rh), in file order;
//   2. the rows that share a hash, as text, to find the distinct rows (dr);
//   3. the columns, a group at a time, each group profiled as in one pass;
// then key and relationship checks read the rows again where they need them.
// Row numbers come from a POSITIONAL JOIN of rh with the rows read again.
// Distinct counts too big for memory are split by hash (countDistinct).
// The results are the same as a single pass. Nothing is written to browser
// storage: the database is in memory and its tables are dropped at the end.
// ------------------------------------------------------------------
const MULTIPASS_BUDGET = { groupBytes: 700e6, aggBytes: 600e6, bytesPerEntry: 48 };
const SINGLE_PASS_BUDGET = { groupBytes: Infinity, aggBytes: Infinity, bytesPerEntry: 48 };
const ROW = sqlIdent("__openprofile_row__");   // file row number in rowSources()
const PLAN_SAMPLE_RECORDS = 2000;
const COPY_BATCH = 150;   // column pairs compared per pass over the rows

// Rows numbered by position in the file, as `data`: all() every row,
// distinct(upTo) the first row of each distinct row (dr), only up to row
// upTo when given.
// Multi-pass: the rows read again are kept by a true/false column read with
// the row numbers (rk.k), never by "IN (SELECT ...)": DuckDB would build a
// hash table of the whole file for that (4 GB instead of 1.2 GB at 800 MB).
function rowSources(multipass, src) {
  const numbered = (upTo, distinct) => {
    const limit = upTo === null ? "" : ` LIMIT ${upTo + 1}`;
    const rows = distinct ? `SELECT r, k FROM rk${limit}` : `SELECT rowid AS r FROM rh${limit}`;
    return `(SELECT f.r AS ${ROW}, data.* FROM (${rows}) f
      POSITIONAL JOIN (SELECT * FROM ${src}${limit}) data${distinct ? " WHERE f.k" : ""})`;
  };
  if (multipass) {
    return {
      all: () => `${numbered(null, false)} data`,
      distinct: (upTo = null) => `${numbered(upTo, true)} data`,
    };
  }
  const table = `(SELECT rowid AS ${ROW}, * FROM data)`;
  return {
    all: () => `${table} data`,
    distinct: (upTo = null) => `(SELECT * FROM ${table}
      WHERE ${ROW} IN (SELECT first_row FROM dr)${upTo === null ? "" : ` AND ${ROW} <= ${upTo}`}) data`,
  };
}

// count(DISTINCT value) for each item ({ value, when }) over `from`, which
// has about `rows` rows. Exact: within the memory budget a query counts
// fewer items, or is split into hash partitions whose counts add up.
async function countDistinct(conn, from, items, rows, budget, maxPerQuery = Infinity) {
  const plan = R.aggregatePlan(rows, items.length, budget.bytesPerEntry, budget.aggBytes);
  const per = Math.max(1, Math.min(plan.per, maxPerQuery));
  const counts = [];
  for (let start = 0; start < items.length; start += per) {
    const batch = items.slice(start, start + per);
    const sums = batch.map(() => 0);
    for (let p = 0; p < plan.parts; p++) {
      const filter = ({ value, when }) => {
        const conditions = [when, plan.parts > 1 ? `hash(${value}) % ${plan.parts} = ${p}` : null].filter(Boolean);
        return conditions.length ? ` FILTER (WHERE ${conditions.join(" AND ")})` : "";
      };
      const row = (await conn.query(`SELECT ${batch.map((item, i) => `count(DISTINCT ${item.value})${filter(item)} AS c${i}`).join(", ")}
        FROM ${from}`)).toArray()[0].toJSON();
      batch.forEach((_, i) => { sums[i] += Number(row[`c${i}`]); });
    }
    counts.push(...sums);
  }
  return counts;
}

// Column groups for a multi-pass profile, sized from the first records: a
// column costs about 16 bytes a row, plus its text when longer than 12
// characters (DuckDB keeps shorter strings inline). One group otherwise.
async function columnGroups(file, delimiter, columns, budget) {
  if (!Number.isFinite(budget.groupBytes)) return [columns.map((_, i) => i)];
  const head = (await file.slice(0, 64 * 1024).text()).replace(/^\ufeff/, "");
  const records = firstRecords(head, PLAN_SAMPLE_RECORDS).slice(1);
  const lengths = columns.map(() => 0);
  let chars = 0;
  for (const record of records) {
    chars += record.length + 1;
    splitRecord(record, delimiter).forEach((value, i) => { if (i < lengths.length) lengths[i] += value.length; });
  }
  const sampled = Math.max(1, records.length);
  const rows = chars ? file.size / (chars / sampled) : 0;
  const costs = lengths.map((sum) => rows * (16 + (sum / sampled > 12 ? sum / sampled : 0)));
  return R.planColumnGroups(costs, budget.groupBytes);
}

// A column's values as relationships compare them: trimmed only where the
// column has surrounding spaces or blanks (slow here).
const relationshipValue = (column) => (column.leading_trailing_space_count || column.blank_count
  ? `trim(data.${sqlIdent(column.name)}, ${WS})` : `data.${sqlIdent(column.name)}`);
const PLACEHOLDER_LIST = `[${PLACEHOLDER_VALUES.map(sqlString).join(", ")}]`;
const isPlaceholderWord = (x) => `list_contains(${PLACEHOLDER_LIST}, upper(${x}))`;
const isPlaceholderSql = (x) => `(${isPlaceholderWord(x)}
    OR regexp_matches(${x}, ${sqlString(R.REL_DUMMY_PATTERN)}) OR regexp_matches(${x}, ${sqlString(R.REL_REPEATED_DIGIT_PATTERN)}))`;

// Placeholders and dummy values (R.isRelationshipPlaceholder) count as
// missing in relationships. ph: the c-th considered column's distinct
// placeholder values with their distinct rows, found by testing distinct
// values only, while the column is loaded (data).
async function placeholderValues(conn, c, column) {
  // u holds the same values (distinct, trimmed, not blank) for all rows:
  // with no placeholder among them there is nothing to scan for.
  const any = (await conn.query(`SELECT 1 FROM u WHERE ${isPlaceholderSql("t")} LIMIT 1`)).toArray();
  if (!any.length) return;
  await conn.query(`INSERT INTO ph SELECT ${c}, x, n FROM (
      SELECT x, count(*) AS n FROM (SELECT ${relationshipValue(column)} AS x FROM data WHERE data.rowid IN (SELECT first_row FROM dr))
      WHERE x IS NOT NULL AND x <> '' GROUP BY x)
    WHERE ${isPlaceholderSql("x")}`);
}

// Placeholders and dummy numbers: missing values, not another format (checks.is_stand_in_expr).
const isStandInSql = (x) => `(${isPlaceholderSql(x)} OR regexp_matches(${x}, ${sqlString(R.DUMMY_LONG_PATTERN)}))`;
// The value tests shared by the counts below and the drill-down.
const otherFormatSql = (mask, usual, digits) => (digits ? `${mask} <> ${sqlString(usual)}`
  : `regexp_replace(${mask}, '9+', '9', 'g') <> ${sqlString(R.collapseDigits(usual))}`);
const repeatedDigitSql = (x, digits) => (digits === R.DUMMY_SHORT_DIGITS
  ? `(regexp_matches(${x}, ${sqlString(R.DUMMY_LONG_PATTERN)}) OR regexp_matches(${x}, ${sqlString(R.DUMMY_SHORT_PATTERN)}))`
  : `regexp_matches(${x}, ${sqlString(R.DUMMY_LONG_PATTERN)})`);

// Mirrors checks.column_checks() except negative numbers (numericStatistics).
// column: the profiled column; reads u.
async function columnChecks(conn, column) {
  const result = { unusual_format_count: null, unusual_format_usual: null, unusual_format_digits: null,
    repeated_digit_count: 0, repeated_digit_min: null };
  if (!column.text_checked_count) return result;
  const one = async (sql) => (await conn.query(sql)).toArray()[0].toJSON();

  const usual = R.usualFormat(column);
  if (usual !== null) {
    let rows = 0, digits = null;
    if (column.distinct_pattern_count > 1) {
      const c = await one(`SELECT
          coalesce(sum(n) FILTER (WHERE mask = ${sqlString(usual)}), 0) AS usual,
          coalesce(sum(n) FILTER (WHERE mask = ${sqlString(usual)}
            AND regexp_matches(t, ${sqlString(R.FORMAT_ZERO_LED_PATTERN)})), 0) AS zero_led,
          coalesce(sum(n) FILTER (WHERE mask <> ${sqlString(usual)} AND NOT ${isStandInSql("t")}), 0) AS other,
          coalesce(sum(n) FILTER (WHERE ${otherFormatSql("mask", usual, false)} AND NOT ${isStandInSql("t")}), 0) AS shape
        FROM (SELECT t, n, ${MASK_SQL} AS mask FROM u)`);
      [rows, digits] = R.unusualFormat(usual, R.isPostalColumn(column), Number(c.usual), Number(c.zero_led),
        Number(c.other), Number(c.shape));
    }
    Object.assign(result, { unusual_format_count: rows, unusual_format_usual: rows ? usual : null, unusual_format_digits: digits });
  }

  if (R.canHaveDummyNumbers(column)) {
    const c = await one(`SELECT coalesce(sum(n) FILTER (WHERE long), 0) AS long,
        coalesce(sum(n) FILTER (WHERE short), 0) AS short, count(*) FILTER (WHERE short) AS short_values
      FROM (SELECT n, regexp_matches(t, ${sqlString(R.DUMMY_LONG_PATTERN)}) AS long,
        regexp_matches(t, ${sqlString(R.DUMMY_SHORT_PATTERN)}) AS short FROM u)`);
    const [rows, digits] = R.repeatedDigits(Number(c.long), Number(c.short), Number(c.short_values),
      column.trimmed_distinct_count, column.text_checked_count);
    Object.assign(result, { repeated_digit_count: rows, repeated_digit_min: digits });
  }
  return result;
}

// ------------------------------------------------------------------
// Key analysis: the smallest column sets that identify every row, with the
// same rules and search order as the main app (R.findKeys). Exact duplicate
// rows are set aside first; values are compared after trimming.
// ------------------------------------------------------------------
const KEY_BATCH = 50;   // candidates counted per query

async function keyAnalysis(conn, profiled, totalRows, distinctRows, rows, budget) {
  if (!totalRows || !profiled.length || distinctRows < 2) return null;
  const eligible = profiled.filter(R.isKeyCandidate).map((column) => column.name);
  const sampleRows = Math.min(distinctRows, R.KEY_SAMPLE_ROWS);
  const secondSampleRows = Math.min(distinctRows, R.KEY_SECOND_SAMPLE_ROWS);
  // A key column has no missing values, so its distinct trimmed values
  // (already counted per column) are its distinct values on distinct rows.
  const cardinality = {};
  for (const column of profiled) if (eligible.includes(column.name)) cardinality[column.name] = column.trimmed_distinct_count;

  // Single columns are answered from those counts. For two or three columns,
  // each trimmed value is replaced by its 64-bit hash (kc, built on first use)
  // and combinations of hashes are counted. That is exact: a column is used
  // as hashes only if its hashes are as many as its distinct values (no two
  // values share a hash); otherwise its trimmed text is used. Repeated rows
  // do not change how many distinct combinations there are, so kc covers
  // every row; ks and ks2 hold the first distinct rows for the quick checks.
  const trimmed = (name) => `trim(${sqlIdent(name)}, ${WS})`;
  const index = new Map(eligible.map((name, i) => [name, i]));
  let codesReady = false;
  async function ensureCodes() {
    if (codesReady) return;
    // Trimming every row is slow here; columns with no surrounding spaces
    // (counted per column above) are used as they are.
    const spaced = new Set(profiled.filter((column) => column.leading_trailing_space_count).map((column) => column.name));
    const value = (name) => (spaced.has(name) ? trimmed(name) : sqlIdent(name));
    const columnsAs = (textFor) => eligible.map((name, i) =>
      `, ${textFor.has(i) ? value(name) : `hash(${value(name)})`} AS k${i}`).join("");
    await conn.query(`CREATE OR REPLACE TEMP TABLE kc AS SELECT data.${ROW} AS r${columnsAs(new Set())} FROM ${rows.all()}`);
    const hashed = await countDistinct(conn, "kc", eligible.map((_, i) => ({ value: `k${i}` })), totalRows, budget);
    const textFor = new Set(eligible.map((name, i) => i).filter((i) => hashed[i] !== cardinality[eligible[i]]));
    if (textFor.size) {
      await conn.query(`CREATE OR REPLACE TEMP TABLE kc AS SELECT data.${ROW} AS r${columnsAs(textFor)} FROM ${rows.all()}`);
    }
    await conn.query(`CREATE OR REPLACE TEMP TABLE ks AS
      SELECT * FROM kc WHERE r IN (SELECT first_row FROM dr ORDER BY first_row LIMIT ${sampleRows})`);
    if (secondSampleRows > sampleRows) {
      await conn.query(`CREATE OR REPLACE TEMP TABLE ks2 AS
        SELECT * FROM kc WHERE r IN (SELECT first_row FROM dr ORDER BY first_row LIMIT ${secondSampleRows})`);
    }
    codesReady = true;
  }
  const combined = (names) => `(${names.map((name) => `k${index.get(name)}`).join(", ")})`;
  const cache = new Map();
  const cacheKey = (scope, names) => `${scope}|${names.join("\u001f")}`;

  async function prefetch(scope, list) {
    const todo = list.filter((names) => names.length > 1 && !cache.has(cacheKey(scope, names)));
    if (!todo.length) return;
    await ensureCodes();
    const table = { sample: "ks", sample2: "ks2", all: "kc" }[scope];
    const tableRows = { sample: sampleRows, sample2: secondSampleRows, all: totalRows }[scope];
    const counts = await countDistinct(conn, table, todo.map((names) => ({ value: combined(names) })), tableRows, budget, KEY_BATCH);
    todo.forEach((names, i) => cache.set(cacheKey(scope, names), counts[i]));
  }
  async function distinctIn(scope, names) {
    if (names.length === 1) {
      // A single column reaches the sample check only when every value
      // differs (count = rows), so the first rows differ too.
      return scope === "all" ? cardinality[names[0]]
        : Math.min(cardinality[names[0]], scope === "sample" ? sampleRows : secondSampleRows);
    }
    if (!cache.has(cacheKey(scope, names))) await prefetch(scope, [names]);
    return cache.get(cacheKey(scope, names));
  }

  const found = await R.findKeys({
    columns: profiled, total: distinctRows, sampleRows, secondSampleRows, cardinality, distinctIn, prefetch,
  });
  let nearKey = null;
  if (found.nearCandidate) {
    const cols = found.nearCandidate.columns.map((name, i) => [trimmed(name), `x${i}`]);
    // Counted on distinct rows only (repeated rows are reported separately).
    const repeated = (await conn.query(`
      SELECT ${cols.map(([, alias]) => `${keepLeadingBom(alias)} AS shown_${alias}`).join(", ")}, n, groups FROM (
        SELECT ${cols.map(([expr, alias]) => `${expr} AS ${alias}`).join(", ")}, count(*) AS n, count(*) OVER () AS groups
        FROM ${rows.distinct()}
        GROUP BY ALL HAVING count(*) > 1
        ORDER BY n DESC, ${cols.map(([, alias]) => alias).join(", ")} LIMIT ${R.KEY_NEAR_EXAMPLES})
      ORDER BY n DESC, ${cols.map(([, alias]) => alias).join(", ")}`)).toArray().map((r) => r.toJSON());
    nearKey = {
      ...found.nearCandidate,
      repeated_combination_count: repeated.length ? Number(repeated[0].groups) : 0,
      repeated_combinations: repeated.map((r) => ({ values: cols.map(([, alias]) => String(r[`shown_${alias}`])), rows: Number(r.n) })),
    };
  }
  return {
    rows_checked: distinctRows,
    duplicate_rows_excluded: totalRows - distinctRows,
    eligible_columns: found.eligible_columns,
    key_size: found.key_size,
    keys: found.keys,
    search_complete: found.search_complete,
    near_key: nearKey,
  };
}

// ------------------------------------------------------------------
// Column relationships (A -> B), with the same rules and order as the main
// app (R.findRelationships). Counted on distinct rows (dr), in file order.
// ------------------------------------------------------------------
const REL_BATCH = 30;   // dependents counted per query
const PLACEHOLDER_LIST_MAX = 1000;   // placeholders written into a query as a list

// Returns { relationships, rowChecks }.
async function relationships(conn, profiled, totalRows, distinctRows, rows, budget) {
  if (totalRows < 2 || profiled.length < 2 || distinctRows < 2) {
    return { relationships: null, rowChecks: { date_order: [], one_value_per: [] } };
  }
  const considered = profiled.filter(R.canBeDependent).map((c) => c.name).slice(0, R.REL_MAX_COLUMNS);
  const index = new Map(considered.map((name, i) => [name, i]));
  const byName = new Map(profiled.map((c) => [c.name, c]));
  // A blank value counts as missing; so do placeholders (ph, found while
  // the columns were profiled: placeholderValues).
  const trimmedOf = (name) => relationshipValue(byName.get(name));
  const placeholderStats = new Map((await conn.query("SELECT c, count(*) AS k, sum(n) AS n FROM ph GROUP BY c"))
    .toArray().map((r) => r.toJSON()).map((r) => [Number(r.c), { k: Number(r.k), n: Number(r.n) }]));
  // A column's placeholders as a list literal (much faster than a subquery
  // per row); a column with very many keeps the subquery.
  const placeholderLists = new Map((await conn.query(
    `SELECT c, list(x ORDER BY x) AS xs FROM ph GROUP BY c HAVING count(*) <= ${PLACEHOLDER_LIST_MAX}`))
    .toArray().map((r) => r.toJSON())
    .map((r) => [Number(r.c), `[${Array.from(r.xs, (v) => sqlString(String(v))).join(", ")}]::VARCHAR[]`]));
  const textOf = (name) => {
    const x = trimmedOf(name);
    const i = index.get(name);
    const left = !placeholderStats.has(i) ? ""
      : placeholderLists.has(i) ? ` OR list_contains(${placeholderLists.get(i)}, ${x})`
      : ` OR ${x} IN (SELECT x FROM ph WHERE c = ${i})`;
    return `CASE WHEN ${x} = ''${left} THEN NULL ELSE ${x} END`;
  };
  // rc: one row per distinct row (r = its first row), each value as a 64-bit
  // hash; a column whose hashes are fewer than its values (two values share
  // a hash) keeps its text instead, so every count is exact.
  // A missing value stays NULL (DuckDB's hash(NULL) is a number, which would
  // count as one more value and send the column to text for nothing).
  // For the row checks: w, the rows of the file this row stands for, and
  // d0, d1, ...: the date columns (rowCheckDates).
  const dated = await rowCheckDates(conn, profiled);
  const weight = totalRows === distinctRows ? "1::BIGINT" : "coalesce(rw.n, 1)::BIGINT";
  const dates = dated.map((c, i) => `, op_row_date_${i}(${trimmedOf(c.name)}) AS d${i}`).join("");
  const repeated = totalRows === distinctRows ? ""
    : ` LEFT JOIN (SELECT first_row, n FROM dr WHERE n > 1) rw ON rw.first_row = data.${ROW}`;
  const hashOrNull = (x) => `CASE WHEN (${x}) IS NULL THEN NULL ELSE hash(${x}) END`;
  const build = async (textFor) => conn.query(`CREATE OR REPLACE TEMP TABLE rc AS
    SELECT data.${ROW} AS r${considered.map((name, i) => `, ${textFor.has(i) ? textOf(name) : hashOrNull(textOf(name))} AS h${i}`).join("")}${dates}, ${weight} AS w
    FROM ${rows.distinct()}${repeated}`);
  await build(new Set());
  const hashed = await countDistinct(conn, "rc", considered.map((_, i) => ({ value: `h${i}` })), distinctRows, budget);
  const textFor = new Set(considered.map((_, i) => i)
    .filter((i) => hashed[i]
      !== byName.get(considered[i]).trimmed_distinct_count - (placeholderStats.get(i)?.k ?? 0)));
  if (textFor.size) await build(textFor);

  // Stages: the first REL_SAMPLE_ROWS distinct rows, the first
  // REL_SECOND_SAMPLE_ROWS, then all of them (only as many as needed).
  const cutoffs = [];
  for (const size of [R.REL_SAMPLE_ROWS, R.REL_SECOND_SAMPLE_ROWS]) {
    if (distinctRows > size) {
      cutoffs.push(Number((await conn.query(`SELECT first_row FROM dr ORDER BY first_row LIMIT 1 OFFSET ${size - 1}`))
        .toArray()[0].toJSON().first_row));
    }
  }
  const stages = Math.min(3, cutoffs.length + 1);
  const limitFor = (stage) => (stage === stages - 1 ? null : cutoffs[stage]);
  const stageRows = (stage) => (limitFor(stage) === null ? distinctRows : [R.REL_SAMPLE_ROWS, R.REL_SECOND_SAMPLE_ROWS][stage]);

  async function stageCounts(stage, a, candidates) {
    const out = [];
    const ha = `h${index.get(a)}`;
    const where = limitFor(stage) === null ? "" : ` AND r <= ${limitFor(stage)}`;
    // Within the memory budget: fewer dependents per query, or A's values
    // split by hash (each A value falls in one part, so the counts add up).
    const plan = R.aggregatePlan(stageRows(stage), candidates.length, budget.bytesPerEntry, budget.aggBytes);
    const per = Math.max(1, Math.min(plan.per, REL_BATCH));
    for (let start = 0; start < candidates.length; start += per) {
      const batch = candidates.slice(start, start + per).map((b) => `h${index.get(b)}`);
      const sums = batch.map(() => ({ v: 0, d: 0, t: 0, r: 0, f: 0 }));
      for (let p = 0; p < plan.parts; p++) {
        const part = plan.parts > 1 ? ` AND hash(${ha}) % ${plan.parts} = ${p}` : "";
        const row = (await conn.query(`SELECT ${batch.map((_, i) => `count(*) FILTER (WHERE k${i} > 1) AS v${i},
            count(*) FILTER (WHERE k${i} >= 1) AS d${i}, count(*) FILTER (WHERE n${i} >= 2) AS t${i},
            coalesce(sum(n${i}), 0) AS r${i}`).join(", ")}, coalesce(sum(g), 0) AS f
          FROM (SELECT ${batch.map((hb, i) => `count(DISTINCT ${hb}) AS k${i}, count(${hb}) AS n${i}`).join(", ")}, count(*) AS g
                FROM rc WHERE ${ha} IS NOT NULL${where}${part} GROUP BY ${ha})`)).toArray()[0].toJSON();
        batch.forEach((_, i) => {
          const s = sums[i];
          s.v += Number(row[`v${i}`]); s.d += Number(row[`d${i}`]); s.t += Number(row[`t${i}`]);
          s.r += Number(row[`r${i}`]); s.f += Number(row.f);
        });
      }
      out.push(...sums);
    }
    return out;
  }

  // Copies are compared by trimmed text (not hashes), so equal means equal:
  // m (rows where they differ) and r (rows with both) in one pass over the
  // rows. k (distinct A values where B is present) is counted on rc: A's
  // hashes are one per value and missing values are NULL there too.
  async function copyCounts(stage, pairs) {
    const upTo = limitFor(stage);
    const out = pairs.map(() => ({ m: 0, r: 0, k: 0 }));
    for (let start = 0; start < pairs.length; start += COPY_BATCH) {
      const batch = pairs.slice(start, start + COPY_BATCH);
      const row = (await conn.query(`SELECT ${batch.map((_, i) => `count(*) FILTER (WHERE x${i} <> y${i}) AS m${i},
          count(*) FILTER (WHERE x${i} IS NOT NULL AND y${i} IS NOT NULL) AS r${i}`).join(", ")}
        FROM (SELECT ${batch.map(([a, b], i) => `${textOf(a)} AS x${i}, ${textOf(b)} AS y${i}`).join(", ")}
              FROM ${rows.distinct(upTo)})`)).toArray()[0].toJSON();
      batch.forEach((_, i) => { out[start + i].m = Number(row[`m${i}`]); out[start + i].r = Number(row[`r${i}`]); });
    }
    const counts = await countDistinct(conn, `rc${upTo === null ? "" : ` WHERE r <= ${upTo}`}`,
      pairs.map(([a, b]) => ({ value: `h${index.get(a)}`, when: `h${index.get(b)} IS NOT NULL` })),
      stageRows(stage), budget, REL_BATCH);
    counts.forEach((k, i) => { out[i].k = k; });
    return out;
  }

  async function squares(a, b) {
    const [ha, hb] = [`h${index.get(a)}`, `h${index.get(b)}`];
    const sum = (keys) => `(SELECT coalesce(sum(c * c), 0) FROM (SELECT count(*) AS c FROM rc
      WHERE ${ha} IS NOT NULL AND ${hb} IS NOT NULL GROUP BY ${keys}))`;
    const row = (await conn.query(`SELECT ${sum(ha)} AS a, ${sum(`${ha}, ${hb}`)} AS ab, ${sum(hb)} AS b`))
      .toArray()[0].toJSON();
    return { a: Number(row.a), ab: Number(row.ab), b: Number(row.b) };
  }

  async function examples(a, b) {
    // Trim first, then group (so " A " and "A" are one value, as in the counts).
    await conn.query(`CREATE OR REPLACE TEMP TABLE exy AS SELECT x, y, count(*) AS n FROM (
        SELECT ${textOf(a)} AS x, ${textOf(b)} AS y FROM ${rows.distinct()})
      WHERE x IS NOT NULL AND y IS NOT NULL GROUP BY x, y`);
    const pairs = "SELECT x, y, n FROM exy";
    const top = (await conn.query(`WITH p AS (${pairs})
      SELECT ${keepLeadingBom("x")} AS shown, x, sum(n) AS total FROM p GROUP BY x HAVING count(*) > 1
      ORDER BY total DESC, x LIMIT ${R.REL_EXAMPLE_LIMIT}`)).toArray().map((r) => r.toJSON());
    const out = [];
    for (const t of top) {
      const deps = (await conn.query(`WITH p AS (${pairs})
        SELECT ${keepLeadingBom("y")} AS shown, n FROM p WHERE x = ${sqlString(t.x)}
        ORDER BY n DESC, y LIMIT ${R.REL_EXAMPLE_LIMIT}`)).toArray().map((r) => r.toJSON());
      out.push({ value: String(t.shown), rows: Number(t.total),
        dependents: deps.map((d) => ({ value: String(d.shown), rows: Number(d.n) })) });
    }
    return out;
  }

  const found = await R.findRelationships({
    columns: profiled, rowCount: totalRows, rowsChecked: distinctRows, stages, stageCounts, copyCounts, squares, examples,
    placeholderRows: async (names) => names.map((name) => placeholderStats.get(index.get(name))?.n ?? 0),
  });

  // Row checks (row_checks.py), on rc: every count is in rows of the file.
  const number = (row) => Object.fromEntries(Object.entries(row).map(([key, value]) => [key, Number(value ?? 0)]));
  const one = async (sql) => number((await conn.query(sql)).toArray()[0].toJSON());
  const at = new Map(dated.map((c, i) => [c.name, i]));
  const withTime = (name) => byName.get(name).inferred_type === "Datetime";
  const dayOf = (name) => (withTime(name) ? dayOfMoment(`d${at.get(name)}`) : `d${at.get(name)}`);
  const pairRows = async (pairs) => {
    const both = pairs.map(([a, b]) => (withTime(a) && withTime(b)
      ? [`d${at.get(a)}`, `d${at.get(b)}`] : [dayOf(a), dayOf(b)]));
    const row = await one(`SELECT ${both.map(([a, b], i) => `
      (sum(w) FILTER (WHERE ${a} IS NOT NULL AND ${b} IS NOT NULL))::BIGINT AS rows${i},
      (sum(w) FILTER (WHERE ${a} < ${b}))::BIGINT AS less${i},
      (sum(w) FILTER (WHERE ${b} < ${a}))::BIGINT AS more${i}`).join(", ")} FROM rc`);
    return pairs.map((_, i) => ({ rows: row[`rows${i}`], less: row[`less${i}`], more: row[`more${i}`] }));
  };
  const perDay = async (name) => new Map((await conn.query(`SELECT ${dayOf(name)} AS day, sum(w)::BIGINT AS n
    FROM rc WHERE d${at.get(name)} IS NOT NULL GROUP BY 1`)).toArray()
    .map((r) => r.toJSON()).map((r) => [Number(r.day), Number(r.n)]));
  // Mirrors gaps_around_zero(): gaps in days, or microseconds with times.
  const aroundZero = async (earlier, later) => {
    const [a, b] = withTime(earlier) && withTime(later) ? [`d${at.get(earlier)}`, `d${at.get(later)}`] : [dayOf(earlier), dayOf(later)];
    const row = await one(`WITH g AS (SELECT ${b} - ${a} AS gap, sum(w) AS n FROM rc
        WHERE ${a} IS NOT NULL AND ${b} IS NOT NULL GROUP BY 1),
      m AS (SELECT min(-gap) AS middle FROM (SELECT gap, sum(n) OVER (ORDER BY gap DESC) AS upto, sum(n) OVER () AS total
        FROM g WHERE gap < 0) WHERE upto * 2 >= total)
      SELECT coalesce(sum(n) FILTER (WHERE gap < 0 AND -gap <= middle), 0)::BIGINT AS before,
        coalesce(sum(n) FILTER (WHERE gap > 0 AND gap <= middle), 0)::BIGINT AS after FROM g, m`);
    return [Number(row.before), Number(row.after)];
  };
  // The first distinct rows, each value as a small number per column.
  const sample = async (names) => {
    const table = await conn.query(`SELECT w, ${names.map((name) => `h${index.get(name)}`).join(", ")}
      FROM rc${cutoffs.length ? ` WHERE r <= ${cutoffs[0]}` : ""}`);
    const values = new Map(names.map((name, c) => {
      const vector = table.getChildAt(c + 1), numbers = new Map(), out = new Array(table.numRows);
      for (let i = 0; i < out.length; i += 1) {
        const value = vector.get(i);
        if (value === null) { out[i] = null; continue; }
        let number = numbers.get(value);
        if (number === undefined) numbers.set(value, number = numbers.size);
        out[i] = number;
      }
      return [name, out];
    }));
    return { values, weights: Array.from(table.getChildAt(0), Number), everything: !cutoffs.length };
  };
  const allRows = (code, name) => one(`WITH p AS (SELECT h${index.get(code)} AS a, h${index.get(name)} AS b, sum(w) AS n
      FROM rc WHERE h${index.get(code)} IS NOT NULL AND h${index.get(name)} IS NOT NULL GROUP BY ALL),
    c AS (SELECT sum(n) AS total, max(n) AS usual FROM p GROUP BY a)
    SELECT sum(total)::BIGINT AS rows, sum(total - usual)::BIGINT AS other,
      (sum(total - usual) FILTER (WHERE ${clearUsualSql("total", "usual")}))::BIGINT AS odd,
      (SELECT max(m) FROM (SELECT sum(n) AS m FROM p GROUP BY b))::BIGINT AS top FROM c`);
  const copied = new Set(found.copies.map((c) => c.column));
  const rowChecks = {
    date_order: await R.findDateOrder(dated.map((c) => c.name), pairRows, perDay, aroundZero),
    one_value_per: await R.findOddNames({ columns: profiled, searched: considered.filter((n) => !copied.has(n)),
      rowCount: totalRows, sample, allRows }),
  };
  return { relationships: found, rowChecks };
}

// The code's usual name is clear (row_checks.py): enough rows, most with it.
const clearUsualSql = (total, usual) => `${total} >= ${R.ODD_MIN_CODE_ROWS}
  AND ${usual} * 100 >= ${total} * ${R.ODD_USUAL_PERCENTAGE}`;

// The day of a moment (microseconds since 1970), rounded down before 1970 too.
const dayOfMoment = (x) => `((${x} + 69120000000000000) // 86400000000 - 800000)`;

const TEMPORAL_FORMATS = new Map([...R.DATE_FORMATS, ...R.DATETIME_FORMATS, R.COMPACT_DATE_FORMAT]
  .map((format) => [R.describeDateFormat(format), format]));
const isDated = (column) => ["Date", "Datetime"].includes(column.inferred_type) && TEMPORAL_FORMATS.has(column.date_format);

// A macro (name) for a trimmed value of a date column: its day since 1970,
// or its moment in microseconds for a Datetime; NULL when missing or dummy.
// Needs defineMacros().
async function defineRowDate(conn, name, column) {
  const sql = temporalPartsSql(TEMPORAL_FORMATS.get(column.date_format));
  const day = `(${sql.days} + (${sql.secs}) // 86400)`;
  const value = column.inferred_type === "Datetime" ? `((${sql.days} * 86400 + ${sql.secs}) * 1000000 + ${sql.micros})` : day;
  await conn.query(`CREATE OR REPLACE TEMP MACRO ${name}(t) AS CASE WHEN t IS NULL OR t = '' THEN NULL
    WHEN ${day} < ${DUMMY_DAYS[0]} OR ${day} IN (${DUMMY_DAYS.join(", ")}) THEN NULL ELSE ${value} END`);
}

// The date columns to compare, with a macro op_row_date_<i> for each.
async function rowCheckDates(conn, profiled) {
  const dated = profiled.filter(isDated).slice(0, R.ORDER_MAX_COLUMNS);
  if (dated.length < 2) return [];
  for (const [i, column] of dated.entries()) await defineRowDate(conn, `op_row_date_${i}`, column);
  return dated;
}

// options.multipass: profile a large file in several passes (see
// MULTIPASS_BUDGET); true, or an object that overrides the budget.
// options.onPartial(result): called once, after the columns and before the
// key and relationship checks, with the result known by then (partial: true).
async function profile(file, chosenDelimiter = "auto", onStatus = () => {}, options = {}) {
  // An old profile-rules.js kept by the browser after a deploy lacks newer rules.
  if (typeof R?.findKeys !== "function" || typeof R?.leadingEmptyLines !== "function") {
    throw new Error("OpenProfile was updated: please reload the page (Ctrl+F5) and try again.");
  }
  cancelled = false;
  try {
    return await profileOnce(file, chosenDelimiter, onStatus, options);
  } catch (error) {
    if (cancelled) throw new Error("Cancelled.");
    throw error;
  }
}

// Opens the file as profile() reads it: delimiter and header decided here,
// every column VARCHAR. readCsv(names, strict, extra) is the read_csv() call.
// The caller closes conn and drops input.csv (closeCsv).
let opens = 0;   // files opened so far: a session is gone once another opens
async function openCsv(file, chosenDelimiter) {
  opens += 1;
  const head = (await file.slice(0, 64 * 1024).text()).replace(/^\ufeff/, "");
  const records = firstRecords(head);
  if (!records.length) throw new Error("The file is empty.");

  const delimiter = chosenDelimiter === "auto" ? detectDelimiter(records)
    : chosenDelimiter === "none" ? SINGLE_COLUMN : chosenDelimiter;
  const columns = uniqueNames(splitRecord(records[0], delimiter));
  const skipLines = R.leadingEmptyLines(head);

  if (!db) throw new Error("The engine is not loaded.");
  const engine = db;   // kept even if cancel() clears db during the run
  await engine.dropFile("input.csv").catch(() => {});
  await engine.registerFileHandle("input.csv", file, duckdb.DuckDBDataProtocol.BROWSER_FILEREADER, true);
  const conn = await engine.connect();
  const columnSpec = (names) => "{" + names.map((c) => `${sqlString(c)}: 'VARCHAR'`).join(", ") + "}";
  const readCsv = (names, strict, extra = "") => `read_csv('input.csv',
      delim = ${sqlString(delimiter)}, header = true, auto_detect = false,
      skip = ${skipLines}, allow_quoted_nulls = false,
      quote = '"', escape = '"', columns = ${columnSpec(names)},
      strict_mode = ${strict}, store_rejects = true${extra})`;
  return { engine, conn, delimiter, columns, readCsv };
}

async function closeCsv({ engine, conn }) {
  await conn.close();
  await engine.dropFile("input.csv").catch(() => {});
}

// A file kept open for several queries (All values): { conn, columns,
// readCsv, alive(), close() }. Its temp tables live until close(). alive()
// turns false once the engine is restarted or cancelled, or another file is
// opened (which replaces input.csv): then open it again.
async function openSession(file, chosenDelimiter) {
  cancelled = false;
  const opened = await openCsv(file, chosenDelimiter);
  const engine = opened.engine;
  const mine = opens;
  let closed = false;
  const alive = () => !closed && db === engine && opens === mine;
  return {
    ...opened,
    alive,
    close: async () => {
      const open = alive();
      closed = true;
      if (open) await closeCsv(opened).catch(() => {});
    },
  };
}

// Runs work({ conn, columns, readCsv }) on the file opened as profile() opens
// it, then closes it. Used by the duplicate check (browser-duplicates.js);
// cancel() stops it as it stops a profile.
async function withCsv(file, chosenDelimiter, work) {
  cancelled = false;
  let opened = null;
  try {
    opened = await openCsv(file, chosenDelimiter);
    return await work(opened);
  } catch (error) {
    if (cancelled) throw new Error("Cancelled.");
    throw error;
  } finally {
    // After cancel() the engine is gone: there is nothing to clean up.
    if (opened && !cancelled) await closeCsv(opened);
  }
}

async function profileOnce(file, chosenDelimiter, onStatus, options) {
  const started = performance.now();
  const { engine, conn, delimiter, columns, readCsv } = await openCsv(file, chosenDelimiter);
  const multipass = Boolean(options.multipass);
  const budget = multipass ? { ...MULTIPASS_BUDGET, ...options.multipass } : SINGLE_PASS_BUDGET;

  try {
    const groups = await columnGroups(file, delimiter, columns, budget);
    // A multi-pass profile also reports step `pass` of `passes`: reading,
    // repeated rows, each column group, keys, relationships.
    const passes = 4 + groups.length;
    let pass = 1;
    const report = (text, progress) => onStatus(text, multipass ? { ...progress, pass, passes } : progress);
    report("Reading the file\u2026", { step: "read", done: 0, total: columns.length });
    await conn.query("DROP TABLE IF EXISTS data");

    // Like the main app: a quoted empty "" is a blank value, not NULL, and
    // empty lines before the header are skipped.
    // Strict mode rejects rows with the wrong number of fields (listed below).
    // It also refuses files that mix line endings; for those, read again
    // without it and separately count rows with too many fields, which the
    // relaxed parser would otherwise cut short without saying so.
    // A multi-pass profile keeps only a hash of each row (rh) for now.
    const all = columns.map(sqlIdent).join(", ");
    const load = (strict) => (multipass
      ? `CREATE OR REPLACE TABLE rh AS SELECT hash(${all}) AS h FROM ${readCsv(columns, strict)}`
      : `CREATE TABLE data AS SELECT * FROM ${readCsv(columns, strict)}`);
    let relaxed = false, extraFieldRows = 0;
    try {
      await conn.query(load(true));
    } catch (error) {
      if (!/strict_mode|invalid state/i.test(String(error.message || error))) throw error;
      relaxed = true;
      await conn.query(load(false));
      const sentinel = "__openprofile_extra_field__";
      extraFieldRows = Number((await conn.query(
        `SELECT count(*) AS n FROM ${readCsv([...columns, sentinel], false, ", null_padding = true")}
         WHERE ${sqlIdent(sentinel)} IS NOT NULL`)).toArray()[0].toJSON().n);
    }
    // Rejected rows, as the first read found them (later passes read again).
    const rejects = (await conn.query(
      `SELECT line, error_type, ${keepLeadingBom("csv_line")} AS csv_line FROM reject_errors ORDER BY line LIMIT 5`)).toArray().map((r) => r.toJSON());
    const rejectCount = Number((await conn.query("SELECT count(*) AS n FROM reject_errors")).toArray()[0].toJSON().n);
    const src = `(SELECT * FROM ${readCsv(columns, !relaxed)})`;
    const rows = rowSources(multipass, src);
    const totalRows = (await conn.query(`SELECT count(*) AS n FROM ${multipass ? "rh" : "data"}`)).toArray()[0].toJSON().n;
    const loaded = performance.now();

    // Whole rows repeated exactly (all columns; NULLs count as equal in DISTINCT).
    // dr: the first row of each distinct row.
    if (multipass) {
      // A row whose hash no other row has is distinct; rows that share a
      // hash are read again as text and grouped on every column.
      pass = 2;
      report("Looking for repeated rows\u2026", { step: "read", done: 0, total: columns.length });
      // Rows read again are kept by a flag beside the row numbers (d, in
      // file order), not by an IN filter: see rowSources.
      await conn.query("CREATE OR REPLACE TEMP TABLE dh AS SELECT h, min(rowid) AS first_row, count(*) AS n FROM rh GROUP BY h");
      await conn.query(`CREATE OR REPLACE TEMP TABLE rk AS
        SELECT rowid AS r, h IN (SELECT h FROM dh WHERE n > 1) AS d FROM rh ORDER BY r`);
      await conn.query(`CREATE OR REPLACE TEMP TABLE dv AS SELECT f.r AS ${ROW}, data.*
        FROM (SELECT r, d FROM rk) f POSITIONAL JOIN ${src} data WHERE f.d`);
      await conn.query(`CREATE OR REPLACE TEMP TABLE dr AS SELECT first_row, n FROM dh WHERE n = 1
        UNION ALL SELECT min(${ROW}), count(*) FROM dv GROUP BY ${all}`);
      await conn.query("DROP TABLE dh");
      await conn.query("DROP TABLE dv");
      // rk.k: the row is the first of its distinct row (rowSources.distinct).
      await conn.query(`CREATE OR REPLACE TEMP TABLE rk AS
        SELECT rowid AS r, rowid IN (SELECT first_row FROM dr) AS k FROM rh ORDER BY r`);
    } else {
      await conn.query(`CREATE OR REPLACE TEMP TABLE dr AS SELECT min(rowid) AS first_row, count(*) AS n FROM data GROUP BY ${all}`);
    }
    const distinctRows = Number((await conn.query("SELECT count(*) AS n FROM dr")).toArray()[0].toJSON().n);

    pass = 3;
    report("Profiling columns\u2026", { step: "columns", done: 0, total: columns.length });
    // Each column is grouped into (value, count) first, and every metric is
    // computed from the groups: the same results as row by row, but a column
    // with few distinct values needs only a few trims instead of one per row.
    // Whitespace = every Unicode space character, as the main app trims (WS above).
    await defineMacros(conn);
    const typeInfo = [];
    let typeSeconds = 0;
    const stats = { total_rows: totalRows };
    const topRows = [];
    const num = (v) => (v === null || v === undefined ? null : Number(v));
    const columnResult = (name, i) => ({
      name,
      ...typeInfo[i],
      ...summaryFields(num(stats.total_rows), num(stats[`n${i}`]), num(stats[`b${i}`]), num(stats[`d${i}`]),
        num(stats[`rd${i}`]), typeInfo[i]),
      null_count: num(stats[`n${i}`]),
      blank_count: num(stats[`b${i}`]),
      distinct_count: num(stats[`d${i}`]),
      min_length: num(stats[`mn${i}`]),
      max_length: num(stats[`mx${i}`]),
      avg_length: stats[`av${i}`] === null ? null : round2(Number(stats[`av${i}`])),
      leading_trailing_space_count: num(stats[`lt${i}`]),
      top_values: topRows.filter((r) => r.col === name)
        .slice(0, 0 < num(stats[`d${i}`]) && num(stats[`d${i}`]) <= LOW_CARDINALITY_LIMIT ? LOW_CARDINALITY_LIMIT : TOP_VALUE_LIMIT)
        .map((r) => ({
          value: r.val, count: num(r.n), percentage: round2(num(r.n) / num(stats.total_rows) * 100),
        })),
    });
    const profiledColumns = [];
    let dependents = 0;   // columns relationships will consider so far
    await conn.query("CREATE OR REPLACE TEMP TABLE ph (c INTEGER, x VARCHAR, n BIGINT)");
    const groupOf = new Map(groups.flatMap((group, g) => group.map((i) => [i, g])));

    for (const [i, name] of columns.entries()) {
      const group = groups[groupOf.get(i)];
      if (multipass && i === group[0]) {
        // This group's columns, read from the file into data.
        pass = 3 + groupOf.get(i);
        report("Profiling columns\u2026", { step: "columns", done: i, total: columns.length });
        await conn.query(`CREATE OR REPLACE TABLE data AS SELECT ${group.map((g) => sqlIdent(columns[g])).join(", ")} FROM ${src}`);
      }
      const c = sqlIdent(name);
      await conn.query(`CREATE OR REPLACE TEMP TABLE g AS SELECT ${c} AS val, count(*) AS n FROM data GROUP BY ${c}`);
      const row = (await conn.query(`
        WITH t AS (SELECT val, n, trim(val, ${WS}) AS trimmed FROM g)
        SELECT
          coalesce(sum(n) FILTER (WHERE val IS NULL), 0) AS nulls,
          coalesce(sum(n) FILTER (WHERE val IS NOT NULL AND trimmed = ''), 0) AS blanks,
          count(*) FILTER (WHERE val IS NOT NULL) AS distinct_values,
          min(length(val)) AS min_len,
          max(length(val)) AS max_len,
          sum(length(val) * n) FILTER (WHERE val IS NOT NULL) / sum(n) FILTER (WHERE val IS NOT NULL) AS avg_len,
          coalesce(sum(n) FILTER (WHERE trimmed <> '' AND val <> trimmed), 0) AS lead_trail,
          count(*) FILTER (WHERE trimmed <> '') AS raw_distinct,
          coalesce(sum(n) FILTER (WHERE trimmed <> '' AND strlen(val) <> length(val)), 0) AS non_ascii,
          list_slice(
            list({'value': ${keepLeadingBom("val")}, 'count': n} ORDER BY n DESC, val) FILTER (WHERE val IS NOT NULL), 1, ${LOW_CARDINALITY_LIMIT}
          ) AS top
        FROM t`)).toArray()[0].toJSON();

      Object.assign(stats, {
        [`n${i}`]: row.nulls, [`b${i}`]: row.blanks, [`d${i}`]: row.distinct_values,
        [`rd${i}`]: row.raw_distinct,
        [`mn${i}`]: row.min_len, [`mx${i}`]: row.max_len, [`av${i}`]: row.avg_len, [`lt${i}`]: row.lead_trail,
      });
      // Native DuckDB list (no JSON extension needed: it would be downloaded).
      for (const item of Array.from(row.top ?? [])) {
        const entry = item && typeof item.toJSON === "function" ? item.toJSON() : item;
        topRows.push({ col: name, val: entry.value, n: entry.count });
      }

      const typeStarted = performance.now();
      // u = distinct trimmed non-blank values. With no blanks and no
      // leading/trailing spaces (both counted above), trimming changes
      // nothing, so the groups are used as they are instead of copied.
      if (Number(row.blanks) === 0 && Number(row.lead_trail) === 0) {
        await conn.query("CREATE OR REPLACE TEMP VIEW u AS SELECT val AS t, n FROM g WHERE val IS NOT NULL");
      } else {
        await conn.query(`CREATE OR REPLACE TEMP TABLE ut AS
          SELECT t, sum(n) AS n FROM (SELECT trim(val, ${WS}) AS t, n FROM g WHERE val IS NOT NULL)
          WHERE t <> '' GROUP BY t`);
        await conn.query("CREATE OR REPLACE TEMP VIEW u AS SELECT t, n FROM ut");
      }
      const inferred = await inferType(conn, name);
      const validation = await validateColumn(conn, name);
      const { half_numbers: halfNumbers, ...numbers } = await numericStatistics(conn, inferred.type, name);
      typeInfo[i] = {
        inferred_type: inferred.type,
        ...validation,
        ...numbers,
        ...(await calculatePatterns(conn)),
        ...(await dateStatistics(conn, inferred, name)),
        ...(await cleanedLengths(conn, inferred.type)),
        ...(await flagCheck(conn, name)),
        ...(await textQuality(conn, row, inferred.type, validation.validation_type, halfNumbers)),
      };
      typeSeconds += (performance.now() - typeStarted) / 1000;
      Object.assign(typeInfo[i], await columnChecks(conn, columnResult(name, i)));
      profiledColumns[i] = columnResult(name, i);
      if (R.canBeDependent(profiledColumns[i]) && dependents < R.REL_MAX_COLUMNS) {
        await placeholderValues(conn, dependents++, profiledColumns[i]);
      }
      report(`Profiling columns\u2026 ${i + 1} of ${columns.length}`, { step: "columns", done: i + 1, total: columns.length });
      if (multipass && i === group[group.length - 1]) {
        await conn.query("DROP VIEW IF EXISTS u");
        for (const table of ["data", "g", "ut", "nums", "pm", "pv", "dk"]) await conn.query(`DROP TABLE IF EXISTS ${table}`);
      }
    }
    pass = passes - 1;
    // Early results for the page: everything but keys and relationships is
    // final here. A copy, so the checks below cannot change what is shown.
    if (typeof options.onPartial === "function") {
      const totalRows = Number(stats.total_rows);
      options.onPartial({
        engine: `duckdb-wasm ${VERSION}`,
        delimiter: delimiterLabel(delimiter),
        delimiter_character: delimiter === SINGLE_COLUMN ? null : delimiter,
        total_rows: num(stats.total_rows),
        total_columns: columns.length,
        distinct_row_count: totalRows ? distinctRows : 0,
        duplicate_row_count: totalRows - (totalRows ? distinctRows : 0),
        duplicate_row_percentage: totalRows ? round2((totalRows - distinctRows) / totalRows * 100) : 0.0,
        rejected_rows: rejectCount + extraFieldRows,
        extra_field_rows: extraFieldRows,
        relaxed_parsing: relaxed,
        rejected_examples: rejects.map((r) => ({ line: num(r.line), error: String(r.error_type), text: String(r.csv_line) })),
        partial: true,
        key_analysis: null,
        relationships: null,
        row_checks: null,
        columns: structuredClone(profiledColumns),
      });
    }
    report("Looking for key columns\u2026", { step: "rows", done: columns.length, total: columns.length });
    const statsDone = performance.now();
    const topDone = performance.now();

    const keysStarted = performance.now();
    const keyResult = await keyAnalysis(conn, profiledColumns, Number(stats.total_rows), distinctRows, rows, budget);
    const keysDone = performance.now();
    pass = passes;
    report("Looking for column relationships\u2026", { step: "rows", done: columns.length, total: columns.length });
    const { relationships: relationshipResult, rowChecks } = await relationships(conn, profiledColumns, Number(stats.total_rows), distinctRows, rows, budget);
    const relationshipsDone = performance.now();
    const result = {
      engine: `duckdb-wasm ${VERSION}`,
      delimiter: delimiterLabel(delimiter),
      delimiter_character: delimiter === SINGLE_COLUMN ? null : delimiter,
      total_rows: num(stats.total_rows),
      total_columns: columns.length,
      distinct_row_count: Number(stats.total_rows) ? distinctRows : 0,
      duplicate_row_count: Number(stats.total_rows) - (Number(stats.total_rows) ? distinctRows : 0),
      duplicate_row_percentage: Number(stats.total_rows)
        ? round2((Number(stats.total_rows) - distinctRows) / Number(stats.total_rows) * 100) : 0.0,
      seconds_read: (loaded - started) / 1000,
      seconds_stats: (statsDone - loaded) / 1000,
      seconds_top: (topDone - statsDone) / 1000,
      seconds_types: typeSeconds,
      seconds_total: (performance.now() - started) / 1000,
      rejected_rows: rejectCount + extraFieldRows,
      extra_field_rows: extraFieldRows,
      relaxed_parsing: relaxed,
      rejected_examples: rejects.map((r) => ({ line: num(r.line), error: String(r.error_type), text: String(r.csv_line) })),
      seconds_keys: (keysDone - keysStarted) / 1000,
      key_analysis: keyResult,
      seconds_relationships: (relationshipsDone - keysDone) / 1000,
      relationships: relationshipResult,
      row_checks: rowChecks,
      columns: profiledColumns,
    };
    await conn.query("DROP VIEW IF EXISTS u");
    for (const table of ["data", "rh", "rk", "g", "ut", "nums", "pm", "pv", "dk", "dr", "kc", "ks", "ks2", "rc", "ph", "exy"]) {
      await conn.query(`DROP TABLE IF EXISTS ${table}`);
    }
    return result;
  } finally {
    // After cancel() the engine is gone: there is nothing to clean up.
    if (!cancelled) await closeCsv({ engine, conn });
  }
}

// What the drill-down (browser-drilldown.js) needs to use the same rules as
// the profile: the same SQL conditions, type detection and date parsing.
const profileSql = Object.freeze({
  R, sqlString, sqlIdent, keepLeadingBom, WS, WS_CLASS, PHONE_STRIP, PHONE_SHAPE, EMAIL_SHAPE,
  otherFormatSql, isStandInSql, repeatedDigitSql, DECIMAL_VALUE, MASK_SQL, PLACEHOLDER_VALUES, DUMMY_DAYS, localToday,
  defineMacros, inferType, temporalPartsSql, isDated, defineRowDate, dayOfMoment, clearUsualSql, isPlaceholderSql,
});

export { VERSION, startEngine, restartEngine, engineReady, cancel, profile as profileFile, withCsv, openSession, profileSql };
