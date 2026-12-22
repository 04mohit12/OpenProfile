// Drill-down in the browser: the values behind each count of one column,
// computed only when the column is opened (design: docs/design-drilldown.md).
// The file is read once, for this one column, and never uploaded.
//
// Each item uses the profile's own SQL condition (profileSql, exported by
// browser-profiler.js), so its count equals the profile's count. The Python
// twin is backend/app/core/drilldown.py; tools/compare_drilldown.py checks
// that both give the same result on the same file.
//
// Result: { column, rows, limit, seconds, items: { id: { count, distinct,
// values: [{ value, count }] } } }. Values: count descending, then value;
// at most R.DRILL_VALUE_LIMIT, each cut at R.DRILL_VALUE_MAX_CHARS
// characters (marked truncated). Items with a count of 0 are left out.
//
// showRows lists the rows behind one item or one value (Show rows): an
// item's values are collected with the same conditions, then the file is
// read once more and stops after R.DRILL_ROWS_LIMIT rows. Python twin:
// rows_for in drilldown.py. Nothing is stored or saved as a file.
import { restartEngine, withCsv, openSession, profileSql as S } from "/static/browser-profiler.js";

const R = S.R;
const LIMIT = R.DRILL_VALUE_LIMIT;
const MAX_CHARS = R.DRILL_VALUE_MAX_CHARS;
const FILE_CHANGED = "The file has changed since it was profiled. Profile it again to see rows.";

const rowsOf = async (conn, sql) => (await conn.query(sql)).toArray().map((r) => r.toJSON());
const plain = (x) => (x && typeof x.toJSON === "function" ? x.toJSON() : x);
const sqlList = (items) => "[" + items.join(", ") + "]";

// Year of a day number (days since 1970), as R.civilFromDays: every value
// is positive after the shift, so // is exact.
const YEAR_MACROS = [
  "op_doe(z) AS z - (z // 146097) * 146097",
  "op_yoe(doe) AS (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365",
  "op_mp(doe, yoe) AS (5 * (doe - (365 * yoe + yoe // 4 - yoe // 100)) + 2) // 153",
  "op_year_z(z) AS (z // 146097) * 400 + op_yoe(op_doe(z))"
    + " + CASE WHEN op_mp(op_doe(z), op_yoe(op_doe(z))) >= 10 THEN 1 ELSE 0 END - " + R.SHIFT_YEARS,
  "op_year(day) AS op_year_z(day + 719468 + " + R.SHIFT_DAYS + ")",
];

// One value as shown: cut at MAX_CHARS code points (not UTF-16 units).
function shownValue(entry, withPattern) {
  const chars = Array.from(entry.value);
  const shown = { value: chars.slice(0, MAX_CHARS).join(""), count: Number(entry.count) };
  if (chars.length > MAX_CHARS) shown.truncated = true;
  if (withPattern) {
    shown.pattern = entry.mask;
    if (entry.ph) shown.placeholder = true;
  }
  return shown;
}

// In place of the items object: collects every value of the wanted items
// (a list) instead, for Show rows: trimmed values into table ht, values as
// stored into hs.
class Hits {
  constructor(want) { this.want = want; }
}

// Groups the rows of `from` by every item id the CASE expressions give
// (NULL = not in that item). valueCol is the value listed; n its rows.
async function family(conn, from, valueCol, whens, items, withPattern = false) {
  if (!whens.length) return;
  if (items instanceof Hits) {
    await conn.query(`INSERT INTO ${valueCol === "val" ? "hs" : "ht"} SELECT DISTINCT v FROM
      (SELECT unnest(items) AS item, v FROM
        (SELECT ${valueCol} AS v, list_filter(${sqlList(whens)}, x -> x IS NOT NULL) AS items FROM ${from}))
      WHERE item IN (${items.want.map(S.sqlString).join(", ")})`);
    return;
  }
  const extra = withPattern ? `, 'mask': ${S.keepLeadingBom("mask")}, 'ph': ph` : "";
  const rows = await rowsOf(conn, `SELECT item, sum(n) AS cnt, count(*) AS dist,
      min_by({'value': ${S.keepLeadingBom("v")}, 'count': n${extra}}, {'a': -n, 'b': v}, ${LIMIT}) AS top
    FROM (SELECT unnest(items) AS item, * EXCLUDE (items) FROM
      (SELECT *, ${valueCol} AS v, list_filter(${sqlList(whens)}, x -> x IS NOT NULL) AS items FROM ${from}))
    GROUP BY item`);
  for (const r of rows) {
    items[r.item] = {
      count: Number(r.cnt),
      distinct: Number(r.dist),
      values: Array.from(r.top).map(plain)
        .map((e) => shownValue(e, withPattern && r.item === "not_main_pattern")),
    };
  }
}

// Exact quartiles of the numbers in u (the profile stores them rounded):
// linear interpolation between positions floor and ceil of q * (N - 1).
async function exactQuartiles(conn) {
  await conn.query(`CREATE OR REPLACE TEMP TABLE nums AS
    SELECT d, sum(n) AS n FROM (SELECT ${S.DECIMAL_VALUE} AS d, n FROM u) WHERE isfinite(d) GROUP BY d`);
  const [base] = await rowsOf(conn, "SELECT coalesce(sum(n), 0) AS valid FROM nums");
  const valid = Number(base.valid);
  if (!valid) return null;
  const positions = new Set();
  for (const q of [0.25, 0.75]) {
    positions.add(Math.floor((valid - 1) * q));
    positions.add(Math.ceil((valid - 1) * q));
  }
  const list = [...positions];
  const picks = list.map((pos, i) => `min(d) FILTER (WHERE upto > ${pos}) AS v${i}`).join(", ");
  const [row] = await rowsOf(conn, `SELECT ${picks} FROM
    (SELECT d, sum(n) OVER (ORDER BY d ROWS UNBOUNDED PRECEDING) AS upto FROM nums)`);
  const at = new Map(list.map((pos, i) => [pos, Number(row[`v${i}`])]));
  const quantile = (q) => {
    const index = (valid - 1) * q, lower = Math.floor(index), upper = Math.ceil(index);
    return at.get(lower) + (at.get(upper) - at.get(lower)) * (index - lower);
  };
  return { q1: quantile(0.25), q3: quantile(0.75) };
}

// Items over the trimmed non-blank values (um: t, n, mask, ascii, ph).
async function trimmedItems(conn, column, items) {
  const whens = [];
  const masks = (column.top_patterns || []).map((p) => S.sqlString(p.pattern));
  if (masks.length) whens.push(`CASE WHEN list_contains(${sqlList(masks)}, mask) THEN 'pattern:' || mask END`);
  if (column.main_pattern) {
    whens.push(`CASE WHEN mask <> ${S.sqlString(column.main_pattern.pattern)} THEN 'not_main_pattern' END`);
  }
  if (column.character_class_counts) {
    whens.push(`CASE WHEN ascii AND regexp_matches(mask, '^9+$') THEN 'class:numeric'
      WHEN regexp_matches(mask, '^[Aa ]*$') THEN 'class:alphabetic'
      WHEN regexp_matches(mask, '^[Aa9 ]*$') AND regexp_matches(mask, '[Aa]') AND contains(mask, '9')
        THEN 'class:alphanumeric'
      ELSE 'class:other' END`);
  }
  if (column.unusual_format_count) {
    whens.push(`CASE WHEN ${S.otherFormatSql("mask", column.unusual_format_usual, column.unusual_format_digits)}
      AND NOT ${S.isStandInSql("t")} THEN 'unusual_format' END`);
  }
  if (column.repeated_digit_count) {
    whens.push(`CASE WHEN ${S.repeatedDigitSql("t", column.repeated_digit_min)} THEN 'repeated_digit' END`);
  }
  if (column.negative_count) whens.push(`CASE WHEN isfinite(${S.DECIMAL_VALUE}) AND ${S.DECIMAL_VALUE} < 0 THEN 'negative' END`);
  if (column.placeholder_count) whens.push("CASE WHEN ph THEN 'placeholder' END");
  if (column.double_space_count) whens.push(`CASE WHEN regexp_matches(t, '[${S.WS_CLASS}]{2,}') THEN 'double_space' END`);
  if (column.special_character_count) {
    whens.push(`CASE WHEN regexp_matches(t, '[^\\p{L}\\p{M}\\p{N}${S.WS_CLASS}]') THEN 'special_character' END`);
  }
  if (column.contains_digit_count) whens.push("CASE WHEN regexp_matches(t, '[0-9]') THEN 'contains_digit' END");
  if (column.uppercase_count !== null && column.uppercase_count !== undefined) {
    whens.push(`CASE WHEN up AND NOT low THEN 'case:upper' WHEN low AND NOT up THEN 'case:lower'
      WHEN up AND low THEN 'case:mixed' END`);
  }
  if (column.invalid_count) {
    const valid = column.validation_type === "Email"
      ? `regexp_matches(t, ${S.sqlString(S.EMAIL_SHAPE)})`
      : `regexp_matches(regexp_replace(t, ${S.sqlString(S.PHONE_STRIP)}, '', 'g'), ${S.sqlString(S.PHONE_SHAPE)})`;
    whens.push(`CASE WHEN NOT coalesce(${valid}, false) THEN 'invalid' END`);
  }
  if (column.numeric_invalid_count !== null && column.numeric_invalid_count !== undefined) {
    const q = await exactQuartiles(conn);
    const notNumber = `NOT ph AND NOT coalesce(isfinite(${S.DECIMAL_VALUE}), false)`;
    if (q) {
      const iqr = q.q3 - q.q1;
      whens.push(`CASE WHEN ${notNumber} THEN 'numeric_invalid'
        WHEN ${S.DECIMAL_VALUE} < ${q.q1 - 1.5 * iqr} THEN 'outlier_low'
        WHEN ${S.DECIMAL_VALUE} > ${q.q3 + 1.5 * iqr} THEN 'outlier_high' END`);
    } else {
      // The file changed since it was profiled: no number is left, so there
      // are no quartiles and no outliers (Python: the same).
      whens.push(`CASE WHEN ${notNumber} THEN 'numeric_invalid' END`);
    }
  }
  if (column.flag_pair) {
    const pair = column.flag_pair.split("/").map(S.sqlString).join(", ");
    whens.push(`CASE WHEN upper(t) NOT IN (${pair}) THEN 'flag_other' END`);
  }
  await family(conn, `(SELECT t, n, mask, ascii, ph, regexp_matches(t, '\\p{Lu}') AS up,
      regexp_matches(t, '\\p{Ll}') AS low FROM um)`, "t", whens, items, true);
}

// Items of a date column: future, dummy, per year. The format is detected
// again as the profile detects it and must be the one the profile shows.
async function dateItems(conn, column, today, items) {
  if (!["Date", "Datetime"].includes(column.inferred_type) || !column.date_format) return;
  const inferred = await S.inferType(conn, column.name);
  if (!inferred.format || R.describeDateFormat(inferred.format) !== column.date_format) return;
  const sql = S.temporalPartsSql(inferred.format);
  await conn.query(`CREATE OR REPLACE TEMP TABLE dk AS
    WITH p AS (SELECT t, n, ${sql.days} AS days, ${sql.secs} AS secs FROM u)
    SELECT t, n, days + secs // 86400 AS day FROM p`);
  for (const macro of YEAR_MACROS) await conn.query(`CREATE OR REPLACE TEMP MACRO ${macro}`);
  const [first, last] = S.DUMMY_DAYS;
  await family(conn, "dk", "t", [
    `CASE WHEN day > ${today} THEN 'future_date' END`,
    `CASE WHEN day < ${first} OR day IN (${first}, ${last}) THEN 'dummy_date' END`,
    "'year:' || op_year(day)",
  ], items);
}

// Items over the values as stored (g: val, n), as the profile counts them.
async function storedItems(conn, column, items) {
  const whens = [];
  const lengths = (column.length_distribution || []).map((l) => Number(l.length));
  if (lengths.length) {
    whens.push(`CASE WHEN tr <> '' AND list_contains(${sqlList(lengths)}, length(val))
      THEN 'length:' || length(val) END`);
  }
  if (column.leading_trailing_space_count) whens.push("CASE WHEN tr <> '' AND val <> tr THEN 'leading_trailing_space' END");
  if (column.non_ascii_count) whens.push("CASE WHEN tr <> '' AND strlen(val) <> length(val) THEN 'non_ascii' END");
  if (column.line_break_count) {
    whens.push("CASE WHEN regexp_matches(val, '[\\n\\r\\x{2028}\\x{2029}]') THEN 'line_break' END");
  }
  if (column.non_breaking_space_count) {
    whens.push("CASE WHEN regexp_matches(val, '[\\x{00a0}\\x{2007}\\x{202f}]') THEN 'non_breaking_space' END");
  }
  if (column.zero_width_count) {
    whens.push("CASE WHEN regexp_matches(val, '[\\x{200b}\\x{200c}\\x{200d}\\x{2060}\\x{feff}]') THEN 'zero_width' END");
  }
  await family(conn, `(SELECT val, n, trim(val, ${S.WS}) AS tr FROM g WHERE val IS NOT NULL)`, "val", whens, items);
}

// Strict mode as the profile reads; a file that mixes line endings is read
// again without it, as the profile does. Returns the mode that worked.
async function readStrictFirst(conn, run) {
  try {
    await run(true);
    return true;
  } catch (error) {
    if (!/strict_mode|invalid state/i.test(String(error.message || error))) throw error;
    await run(false);
    return false;
  }
}

// The column's distinct values as stored (table g: val, n) and their totals.
async function groupColumn(conn, column, columns, readCsv) {
  const c = S.sqlIdent(column.name);
  const strict = await readStrictFirst(conn, (mode) => conn.query(`CREATE OR REPLACE TEMP TABLE g AS
      SELECT ${c} AS val, count(*) AS n FROM ${readCsv(columns, mode)} GROUP BY ${c}`));
  const [totals] = await rowsOf(conn, `SELECT coalesce(sum(n), 0) AS rows,
    coalesce(sum(n) FILTER (WHERE val IS NOT NULL), 0) AS filled FROM g`);
  return { strict, rows: Number(totals.rows), filled: Number(totals.filled) };
}

// Every item of the column, from g (items: an object, or Hits).
async function fillItems(conn, column, today, items) {
  await S.defineMacros(conn);
  await conn.query(`CREATE OR REPLACE TEMP TABLE ut AS
    SELECT t, sum(n) AS n FROM (SELECT trim(val, ${S.WS}) AS t, n FROM g WHERE val IS NOT NULL)
    WHERE t <> '' GROUP BY t`);
  await conn.query("CREATE OR REPLACE TEMP VIEW u AS SELECT t, n FROM ut");
  const placeholders = sqlList(S.PLACEHOLDER_VALUES.map(S.sqlString));
  await conn.query(`CREATE OR REPLACE TEMP TABLE um AS
    SELECT t, n, ${S.MASK_SQL} AS mask, strlen(t) = length(t) AS ascii,
      list_contains(${placeholders}, upper(t)) AS ph FROM u`);
  const [kept] = await rowsOf(conn, "SELECT count(*) AS k FROM ut");
  if (Number(kept.k)) {
    await trimmedItems(conn, column, items);
    await dateItems(conn, column, today, items);
  }
  await storedItems(conn, column, items);
  await conn.query("DROP VIEW IF EXISTS u");
}

const dayOf = (options) => (options.today
  ? R.daysFromCivil(...options.today.split("-").map(Number))
  : S.localToday());

const DROPPED = ["g", "ut", "um", "nums", "dk", "ht", "hs", "ow"];
const notInFile = () => new Error("This column is not in the file: open the file that was profiled.");

// file and delimiter as profiled; column = the column's profile entry.
// options.today ("YYYY-MM-DD") fixes the day future dates are counted from.
// onStatus(text) receives progress; cancel() (browser-profiler.js) stops it.
async function drillColumn(file, delimiter, column, onStatus = () => {}, options = {}) {
  const started = performance.now();
  const today = dayOf(options);
  onStatus("Starting the engine...");
  await restartEngine();
  return withCsv(file, delimiter, async ({ conn, columns, readCsv }) => {
    if (!columns.includes(column.name)) throw notInFile();
    onStatus("Reading the column...");
    const totals = await groupColumn(conn, column, columns, readCsv);
    onStatus("Finding the values...");
    const items = {};
    if (totals.filled) await fillItems(conn, column, today, items);
    for (const table of DROPPED) await conn.query(`DROP TABLE IF EXISTS ${table}`);
    return {
      column: column.name,
      rows: Number(totals.rows),
      limit: LIMIT,
      seconds: (performance.now() - started) / 1000,
      items,
    };
  });
}

// Show rows: the rows behind one target of one column, as rows_for in
// drilldown.py. target: { item } (a drill-down item, "null" or "blank"),
// { items: [ids] } (several items together, each row once) or
// { value, basis: "trimmed" | "stored" }. options.totalRows: the profile's
// row count (required: rows are numbered by it, and a file with another
// count is refused); options.limit (default R.DRILL_ROWS_LIMIT); today.
// Result: { column, columns (drilled first), rows: [{ row, values, cut? }],
// limit, more, seconds }.
// A check on two columns ("before:<column>", "odd_for:<column>",
// row_checks.py) also needs that column's profile (options.partner), which
// is shown second.
async function showRows(file, delimiter, column, target, onStatus = () => {}, options = {}) {
  const started = performance.now();
  const limit = options.limit === undefined ? R.DRILL_ROWS_LIMIT : options.limit;
  const totalRows = Number(options.totalRows);
  if (!Number.isInteger(totalRows) || totalRows < 0) throw new Error("Rows need the profile's row count.");
  const { item, value } = target || {};
  const wanted = (target && target.items) || (item ? [item] : []);
  if (value !== undefined && value !== null && !["trimmed", "stored"].includes(target.basis)) {
    throw new Error("basis must be 'trimmed' or 'stored'.");
  }
  if ((value === undefined || value === null) && !wanted.length) throw new Error("Give an item or a value.");
  const other = value === undefined || value === null ? R.partnerColumn(item) : null;
  const partner = other === null ? null : options.partner;
  if (other !== null && (!partner || partner.name !== other)) throw new Error(`Column '${other}' was not found.`);
  const dates = partner !== null && item.startsWith(R.BEFORE);
  if (dates && !(S.isDated(column) && S.isDated(partner))) throw new Error("Both columns must be dates.");
  onStatus("Starting the engine...");
  await restartEngine();
  return withCsv(file, delimiter, async ({ conn, columns, readCsv }) => {
    if (!columns.includes(column.name) || (partner && !columns.includes(partner.name))) throw notInFile();
    const at = columns.indexOf(column.name);
    const beside = partner ? columns.indexOf(partner.name) : -1;
    const order = [at, ...(partner ? [beside] : []), ...columns.map((_, i) => i).filter((i) => i !== at && i !== beside)];
    const x = `c${at}`;
    const trimmed = `trim(${x}, ${S.WS})`;
    let condition = null;
    let strict = null;
    if (partner) {
      onStatus("Finding the values...");
      const second = `trim(c${beside}, ${S.WS})`;
      if (dates) {
        await S.defineMacros(conn);
        await S.defineRowDate(conn, "op_row_earlier", partner);
        await S.defineRowDate(conn, "op_row_later", column);
        const withTime = [partner, column].map((c) => c.inferred_type === "Datetime");
        const [earlier, later] = [`op_row_earlier(${second})`, `op_row_later(${trimmed})`].map((date, i) =>
          (withTime[i] && !withTime[1 - i] ? S.dayOfMoment(date) : date));
        condition = `coalesce(${later} < ${earlier}, false)`;
      } else {
        // ow: the pairs that are not the code's usual one.
        const text = (name) => `trim(${S.sqlIdent(name)}, ${S.WS})`;
        const kept = (x) => `${x} <> '' AND NOT ${S.isPlaceholderSql(x)}`;
        strict = await readStrictFirst(conn, (mode) => conn.query(`CREATE OR REPLACE TEMP TABLE ow AS
          WITH p AS (SELECT ${text(partner.name)} AS a, ${text(column.name)} AS b, count(*) AS n
              FROM ${readCsv(columns, mode)} GROUP BY ALL),
            k AS (SELECT * FROM p WHERE ${kept("a")} AND ${kept("b")}),
            c AS (SELECT a, sum(n) AS total, max(n) AS usual FROM k GROUP BY a)
          SELECT k.a, k.b FROM k JOIN c ON c.a = k.a WHERE k.n < c.usual AND ${S.clearUsualSql("total", "usual")}`));
        condition = `(${second}, ${trimmed}) IN (SELECT (a, b) FROM ow)`;
      }
    } else if (value !== undefined && value !== null) {
      condition = target.basis === "trimmed" ? `${trimmed} = ${S.sqlString(value)}` : `${x} = ${S.sqlString(value)}`;
    } else if (item === "null") {
      condition = `${x} IS NULL`;
    } else if (item === "blank") {
      condition = `${x} IS NOT NULL AND ${trimmed} = ''`;
    } else {
      onStatus("Finding the values...");
      const totals = await groupColumn(conn, column, columns, readCsv);
      if (totals.rows !== totalRows) throw new Error(FILE_CHANGED);
      strict = totals.strict;
      await conn.query("CREATE OR REPLACE TEMP TABLE ht (v VARCHAR)");
      await conn.query("CREATE OR REPLACE TEMP TABLE hs (v VARCHAR)");
      const hits = new Hits(wanted);
      if (totals.filled) await fillItems(conn, column, dayOf(options), hits);
      const [found] = await rowsOf(conn, "SELECT (SELECT count(*) FROM ht) + (SELECT count(*) FROM hs) AS n");
      if (Number(found.n)) {
        condition = `(${trimmed} <> '' AND ${trimmed} IN (SELECT v FROM ht)) OR ${x} IN (SELECT v FROM hs)`;
      }
    }
    let records = [];
    if (condition) {
      onStatus("Reading the rows...");
      // The rows numbered by position: range(totalRows) beside the file, row
      // by row. A row number without a row, or a row without a number, means
      // the file has another row count than the profile.
      const named = columns.map((name, i) => `${S.sqlIdent(name)} AS c${i}`).join(", ");
      const shown = order.map((i) => `${S.keepLeadingBom(`c${i}`)} AS c${i}`).join(", ");
      const query = (mode) => `SELECT f.r + 1 AS row, f.r IS NULL OR data.p IS NULL AS changed, ${shown}
        FROM (SELECT range AS r FROM range(${totalRows})) f
        POSITIONAL JOIN (SELECT true AS p, ${named} FROM ${readCsv(columns, mode)}) data
        WHERE (${condition}) OR f.r IS NULL OR data.p IS NULL LIMIT ${limit + 1}`;
      if (strict === null) {
        strict = await readStrictFirst(conn, async (mode) => { records = await rowsOf(conn, query(mode)); })
          .catch((error) => {
            // A value that is no longer a date cannot be read as one.
            throw dates && /conversion error/i.test(String(error.message || error)) ? new Error(FILE_CHANGED) : error;
          });
      } else {
        records = await rowsOf(conn, query(strict));
      }
    }
    for (const table of DROPPED) await conn.query(`DROP TABLE IF EXISTS ${table}`);
    if (records.some((r) => r.changed)) throw new Error(FILE_CHANGED);
    const rows = records.slice(0, limit).map((r) => {
      const values = [], cut = [];
      order.forEach((i, index) => {
        let cell = r[`c${i}`];
        if (cell !== null && cell !== undefined) {
          const chars = Array.from(cell);
          if (chars.length > MAX_CHARS) {
            cell = chars.slice(0, MAX_CHARS).join("");
            cut.push(index);
          }
        }
        values.push(cell === undefined ? null : cell);
      });
      const row = { row: Number(r.row), values };
      if (cut.length) row.cut = cut;
      return row;
    });
    return {
      column: column.name,
      columns: order.map((i) => columns[i]),
      rows,
      limit,
      more: records.length > limit,
      seconds: (performance.now() - started) / 1000,
    };
  });
}

// ---- All values
// Every distinct value of one column, as stored or trimmed, kept in temp
// tables of an open session while the panel lists them (nothing is stored or
// saved as a file). tools/compare_drilldown.py checks every page against a
// Polars oracle. Case is ignored for A-Z only, the same there.
const VALUES_CHANGED = "The file has changed since it was profiled. Profile it again to see values.";
const UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const fold = (x) => `translate(${x}, '${UPPER}', '${UPPER.toLowerCase()}')`;
const foldText = (text) => String(text).replace(/[A-Z]/g, (ch) => ch.toLowerCase());

function cutValue(value) {
  const chars = Array.from(value);
  return chars.length > MAX_CHARS ? { value: chars.slice(0, MAX_CHARS).join(""), truncated: true } : { value };
}

// file, delimiter and column as for drillColumn; options.totalRows: the
// profile's row count (a file with another count is refused). Returns a
// handle: page(query), groups(values, basis, other), alive(), close().
async function openValues(file, delimiter, column, onStatus = () => {}, options = {}) {
  const totalRows = Number(options.totalRows);
  if (!Number.isInteger(totalRows) || totalRows < 0) throw new Error("All values need the profile's row count.");
  onStatus("Starting the engine...");
  await restartEngine();
  const session = await openSession(file, delimiter);
  const { conn, columns, readCsv } = session;
  let strict;
  let stats;
  try {
    if (!columns.includes(column.name)) throw notInFile();
    onStatus("Reading the column...");
    const totals = await groupColumn(conn, column, columns, readCsv);
    if (totals.rows !== totalRows) throw new Error(VALUES_CHANGED);
    strict = totals.strict;
    onStatus("Listing the values...");
    await conn.query(`CREATE OR REPLACE TEMP TABLE avt AS
      SELECT trim(val, ${S.WS}) AS val, sum(n)::BIGINT AS n FROM g WHERE val IS NOT NULL GROUP BY 1`);
    const [s] = await rowsOf(conn, `SELECT
      (SELECT count(*) FROM g WHERE val IS NOT NULL) AS ds, (SELECT count(*) FROM g WHERE val IS NOT NULL AND n = 1) AS os,
      (SELECT count(*) FROM avt) AS dt, (SELECT count(*) FROM avt WHERE n = 1) AS ot`);
    stats = {
      stored: { distinct: Number(s.ds), once: Number(s.os) },
      trimmed: { distinct: Number(s.dt), once: Number(s.ot) },
    };
  } catch (error) {
    await session.close();
    throw error;
  }
  const nulls = totalRows - 0;
  const [nullRow] = await rowsOf(conn, "SELECT coalesce(sum(n), 0) AS n FROM g WHERE val IS NULL");
  const nullCount = Number(nullRow.n);
  const tableOf = (basis) => {
    if (basis !== "stored" && basis !== "trimmed") throw new Error("basis must be 'trimmed' or 'stored'.");
    return basis === "trimmed" ? "avt" : "g";
  };

  // query: { basis, search, sort: "most" | "fewest", once, offset }.
  async function page(query = {}) {
    const basis = query.basis || "stored";
    const table = tableOf(basis);
    const where = ["val IS NOT NULL"];
    const search = query.search ? String(query.search) : "";
    if (search) where.push(`contains(${fold("val")}, ${S.sqlString(foldText(search))})`);
    if (query.once) where.push("n = 1");
    const order = query.sort === "fewest" ? "n ASC, val ASC" : "n DESC, val ASC";
    const offset = Math.max(0, Math.floor(Number(query.offset) || 0));
    const [m] = await rowsOf(conn, `SELECT count(*) AS k FROM ${table} WHERE ${where.join(" AND ")}`);
    const matching = Number(m.k);
    const result = {
      column: column.name, basis, search, sort: query.sort === "fewest" ? "fewest" : "most",
      once: Boolean(query.once), offset, pageSize: R.DRILL_VALUES_PAGE, matching,
      distinct: stats[basis].distinct, onceCount: stats[basis].once, nulls: nullCount,
      tooMany: matching > R.DRILL_VALUES_MAX, values: [],
    };
    if (result.tooMany) return result;
    const found = await rowsOf(conn, `SELECT ${S.keepLeadingBom("val")} AS val, n FROM ${table} WHERE ${where.join(" AND ")}
      ORDER BY ${order} LIMIT ${R.DRILL_VALUES_PAGE} OFFSET ${offset}`);
    result.values = found.map((r) => ({ ...cutValue(r.val), count: Number(r.n), key: r.val }));
    return result;
  }

  // For each value (its key), the top values of another column in its rows.
  async function groups(values, basis, other) {
    tableOf(basis);
    if (!columns.includes(other)) throw notInFile();
    if (!values.length) return [];
    const x = S.sqlIdent(column.name);
    const key = basis === "trimmed" ? `trim(${x}, ${S.WS})` : x;
    await conn.query("CREATE OR REPLACE TEMP TABLE pk (v VARCHAR)");
    await conn.query(`INSERT INTO pk SELECT unnest([${values.map(S.sqlString).join(", ")}]::VARCHAR[])`);
    const found = await rowsOf(conn, `SELECT ${S.keepLeadingBom("k")} AS k, o, n, rank_in, others FROM (
        SELECT k, o, n, row_number() OVER (PARTITION BY k ORDER BY n DESC, o ASC NULLS LAST) AS rank_in,
          count(*) OVER (PARTITION BY k) AS others
        FROM (SELECT ${key} AS k, ${S.keepLeadingBom(S.sqlIdent(other))} AS o, count(*)::BIGINT AS n
          FROM ${readCsv(columns, strict)} WHERE ${x} IS NOT NULL AND ${key} IN (SELECT v FROM pk) GROUP BY 1, 2))
      WHERE rank_in <= ${R.DRILL_GROUP_TOP} ORDER BY k, rank_in`);
    await conn.query("DROP TABLE IF EXISTS pk");
    const byKey = new Map(values.map((v) => [v, { top: [], more: 0 }]));
    found.forEach((r) => {
      const entry = byKey.get(r.k);
      if (!entry) return;
      entry.top.push({ ...(r.o === null || r.o === undefined ? { value: null } : cutValue(r.o)), count: Number(r.n) });
      entry.more = Number(r.others) - entry.top.length;
    });
    return values.map((v) => ({ key: v, ...byKey.get(v) }));
  }

  return { column: column.name, columns, page, groups, alive: () => session.alive(), close: () => session.close() };
}
// ---- End of all values

export { drillColumn, showRows, openValues };
