// Rules shared by the in-browser profiler (lab/duckdb.html).
//
// Each rule mirrors backend/app/core/profiler.py so the browser gives the
// same answers as the main app. tests/test_profile_rules.py runs these
// functions with Node and compares them with the Python originals.
(function (root) {
  "use strict";

  // Characters Rust's trim() removes (Unicode White_Space), which is what the
  // main app's Polars strip_chars() uses. Python's str.strip() differs slightly.
  const WHITESPACE_CHARS = [
    "\t", "\n", "\u000b", "\f", "\r", " ", "\u0085", "\u00a0", "\u1680",
    "\u2000", "\u2001", "\u2002", "\u2003", "\u2004", "\u2005", "\u2006",
    "\u2007", "\u2008", "\u2009", "\u200a", "\u2028", "\u2029", "\u202f",
    "\u205f", "\u3000",
  ];

  // ---------------------------------------------------------------- names
  const CAMEL_BOUNDARY = /(?<=[a-z0-9])(?=[A-Z])/g;
  const NAME_SEPARATORS = /[^A-Za-z0-9]+/;
  const IDENTIFIER_NAME_HINTS = [
    "identifier", "uuid", "customerid", "accountid", "recordid", "employeeid", "productid",
  ];
  // Words that, written together with "id" (batchid, orderid), name an identifier.
  const JOINED_ID_PREFIXES = new Set([
    "batch", "order", "txn", "transaction", "session", "request", "client",
    "vendor", "item", "party", "cif", "member", "branch", "scheme", "loan",
    "card", "ref", "doc", "file", "job", "run", "event", "msg", "message",
    "row", "tenant", "org", "dept", "emp", "cust", "acct", "acc", "prod",
    "src", "source", "entity", "person", "contact", "address", "case",
    "ticket", "invoice", "payment", "policy", "claim", "lot", "store", "site",
    "device", "asset", "project", "task", "team", "role", "group", "user",
    "patient", "hcp", "student", "supplier", "partner", "lead", "campaign",
    "sku", "plan", "contract", "mdm", "golden", "master", "parent", "child",
    "mem",
  ]);
  const RECORD_NUMBER_SUFFIXES = ["recno", "recid"];
  const ID_NUMBER_SUFFIXES = ["idnumber", "idnum", "idnbr", "idno"];
  const CODE_NAME_WORDS = new Set(["code", "no", "num", "number", "nbr"]);
  const DATE_NAME_TOKENS = new Set(["date", "dt", "dob"]);
  const POSTAL_HINTS = ["zipcode", "postalcode", "postcode", "pincode"];
  const PHONE_HINTS = ["phone", "mobile", "phonenumber", "telephone", "contactnumber"];
  const EMAIL_HINTS = ["email", "emailaddress"];

  // Text meaning "no real value" (compared trimmed, upper-cased). "0" is a real number.
  const PLACEHOLDER_VALUES = [
    "NA", "N/A", "N.A.", "N.A", "#N/A", "NULL", "NONE", "NIL", "NAN",
    "-", "--", ".", "?", "XXX", "XXXX", "TBD", "TBA", "UNKNOWN",
    "NOT AVAILABLE", "NOT APPLICABLE", "DUMMY",
    // An empty date as some databases write it: no such day exists.
    "0000-00-00", "00-00-0000", "0000/00/00", "00/00/0000", "0000-00-00 00:00:00",
  ];
  // Character checks (case, digits, special characters) only for text-like types.
  const CHARACTER_CHECK_TYPES = ["String", "Identifier", "Postal Code", "Phone Number", "Code"];

  // Empty lines (LF or CRLF) before the header, which the main app (Polars)
  // skips. A line of spaces is not empty: Polars reads it as the header.
  function leadingEmptyLines(text) {
    const match = /^(?:\r?\n)*/.exec(String(text));
    return (match[0].match(/\n/g) || []).length;
  }

  function nameTokens(columnName) {
    const spaced = String(columnName).replace(CAMEL_BOUNDARY, " ");
    return spaced.toLowerCase().split(NAME_SEPARATORS).filter(Boolean);
  }

  function isIdentifierName(columnName) {
    const tokens = nameTokens(columnName);
    if (!tokens.length) return false;
    const last = tokens[tokens.length - 1];
    if (last === "id") return true;
    if (last.endsWith("id") && JOINED_ID_PREFIXES.has(last.slice(0, -2))) return true;
    // MDM enterprise IDs: "finalmdmid", "srcmdmid", or "eid" as its own word.
    if (last.endsWith("mdmid") || last === "eid") return true;
    const compact = tokens.join("");
    if (RECORD_NUMBER_SUFFIXES.some((suffix) => compact.endsWith(suffix))) return true;
    for (const suffix of ID_NUMBER_SUFFIXES) {
      if (compact.endsWith(suffix)) {
        const prefix = compact.slice(0, -suffix.length);
        if (!prefix || JOINED_ID_PREFIXES.has(prefix)) return true;
      }
    }
    return IDENTIFIER_NAME_HINTS.some((hint) => compact.includes(hint));
  }

  // Two-value flag columns (compared trimmed, upper-cased), in order of preference.
  const FLAG_PAIRS = [["Y", "N"], ["YES", "NO"], ["TRUE", "FALSE"], ["T", "F"], ["1", "0"]];
  const FLAG_NAME_LAST_WORDS = new Set(["ind", "indicator", "yn"]);
  const FLAG_NAME_FIRST_WORDS = new Set(["is", "has"]);
  const FLAG_VALUE_SHARE = 0.9;
  const FLAG_MAX_DISTINCT = 10;
  const FLAG_OTHER_VALUE_LIMIT = 10;

  // Autoflag, KYCFlag, nri_ind, MinorIndicator, consent_yn, is_active, has_kyc.
  function isFlagName(columnName) {
    const tokens = nameTokens(columnName);
    if (!tokens.length) return false;
    const last = tokens[tokens.length - 1];
    return last.endsWith("flag") || FLAG_NAME_LAST_WORDS.has(last)
      || (tokens.length > 1 && FLAG_NAME_FIRST_WORDS.has(tokens[0]));
  }

  // Names whose last word says the values are codes or numbers (no number statistics).
  function isCodeName(columnName) {
    const tokens = nameTokens(columnName);
    if (!tokens.length) return false;
    const last = tokens[tokens.length - 1];
    return CODE_NAME_WORDS.has(last) || last.endsWith("code");
  }

  // Mirrors is_id_number_name() and its lists in profiler.py: registration,
  // licence and other personal ID numbers, matched on whole words. Typing and
  // the values policy of saved profiles (profile-store.js) share the list.
  // Words that are the number by themselves: mrn, patient_mrn, mrn_no, mcino,
  // driving_licence, passport. Not when another word follows (mrn_flag,
  // licence_expiry, passport_expiry: facts about the number, not the number).
  const ID_NUMBER_WORDS = ["mrn", "mci", "nmc", "passport", "epic", "licence", "license",
    "aadhaar", "aadhar", "adhaar", "adhar"];
  // Words that need a number word after them: reg_no, regno, registration_number,
  // dl_no, voter_id; so region, reg_date and registration_date do not match.
  const ID_QUALIFIED_WORDS = ["reg", "regn", "registration", "dl", "lic", "voter"];
  const ID_NUMBER_WORD_SUFFIXES = ["no", "num", "number", "nbr", "id"];
  const ID_FLAG_PREFIXES = ["has", "is"];

  function isIdNumberName(columnName) {
    const tokens = nameTokens(columnName);
    if (!tokens.length || ID_FLAG_PREFIXES.includes(tokens[0])) return false;   // has_mrn, is_licence: yes/no flags
    const joined = (t, words) => words.some((w) => ID_NUMBER_WORD_SUFFIXES.some((s) => t === w + s));
    return tokens.some((t, i) => {
      if (joined(t, ID_NUMBER_WORDS) || joined(t, ID_QUALIFIED_WORDS)) return true;
      const next = tokens[i + 1];
      const numberFollows = ID_NUMBER_WORD_SUFFIXES.includes(next);
      if (ID_QUALIFIED_WORDS.includes(t)) return numberFollows;
      return ID_NUMBER_WORDS.includes(t) && (next === undefined || numberFollows);
    });
  }

  // Mirrors profiler.py: the share of numbers that makes a text column a
  // number column (placeholders left out), and the share that only says what
  // its values look like.
  const CLEAR_MAJORITY_SHARE = 0.8;
  const HALF_SHARE = 0.5;

  // The share of a column's real values (placeholders left out) that are not
  // among the `other` ones. In a profile saved before placeholders were left
  // out, `other` holds them too; the share is then right as well.
  function shareWithout(column, other) {
    const filled = Number(column.text_checked_count) || 0;
    const real = filled - (Number(column.placeholder_count) || 0);
    return real > 0 ? (filled - (Number(other) || 0)) / real : 1;
  }

  // False when a column's number statistics should not be shown because the
  // column is not clearly numbers. New profiles have none for such a column;
  // one saved earlier may hold them for registration numbers.
  function numbersApply(column) {
    if (/^(Integer|Decimal|U?Int|Float)/.test(String(column.inferred_type))) return true;
    if (isIdNumberName(String(column.name ?? column.column_name ?? ""))) return false;
    return shareWithout(column, column.numeric_invalid_count) >= CLEAR_MAJORITY_SHARE;
  }

  function isDateName(columnName) {
    const tokens = nameTokens(columnName);
    return tokens.length > 0 && (
      tokens.some((token) => DATE_NAME_TOKENS.has(token)) || tokens.join("").endsWith("date")
    );
  }

  // Mirrors date_min_share() in profiler.py: the share of dates from
  // which a text column's other values are "not a date".
  function dateMinShare(columnName) {
    return isDateName(columnName) ? HALF_SHARE : CLEAR_MAJORITY_SHARE;
  }

  // As numbersApply(), for "not a date".
  function datesApply(column) {
    return shareWithout(column, column.unparsed_date_count) >= dateMinShare(String(column.name ?? column.column_name ?? ""));
  }

  // Mirrors is_phone_name(): not a date about a phone (phone_verified_date:
  // 2024-01-05 would read as 8 digits).
  function isPhoneName(columnName) {
    return hasHint(columnName, PHONE_HINTS) && !isDateName(columnName);
  }

  // Same as Python's name.lower().replace("_", "").replace(" ", "").replace("-", "").
  function compactName(columnName) {
    return String(columnName).toLowerCase().split("_").join("").split(" ").join("").split("-").join("");
  }

  const hasHint = (columnName, hints) => {
    const name = compactName(columnName);
    return hints.some((hint) => name.includes(hint));
  };

  // ---------------------------------------------------------------- dates
  const DATE_FORMATS = [
    "%Y-%m-%d", "%d-%m-%Y", "%m-%d-%Y", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d", "%d.%m.%Y", "%d-%b-%Y",
    "%d-%b-%y", "%d-%m-%y", "%d/%m/%y", "%m/%d/%y",
  ];
  const DATETIME_FORMATS = [
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S%.f", "%Y-%m-%dT%H:%M:%S%.f",
    "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%m/%d/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M", "%m/%d/%Y %H:%M", "%d-%b-%Y %H:%M:%S",
    "%d-%b-%y %H:%M:%S", "%d/%m/%y %H:%M", "%m/%d/%y %H:%M",
  ];
  const COMPACT_DATE_FORMAT = "%Y%m%d";
  // When every value also reads the other way round, day and month cannot be told apart.
  const AMBIGUOUS_DATE_ALTERNATIVES = {
    "%d-%m-%Y": "%m-%d-%Y",
    "%d/%m/%Y": "%m/%d/%Y",
    "%d.%m.%Y": "%m.%d.%Y",
    "%d-%m-%Y %H:%M:%S": "%m-%d-%Y %H:%M:%S",
    "%d/%m/%Y %H:%M:%S": "%m/%d/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M": "%m/%d/%Y %H:%M",
    "%d-%m-%y": "%m-%d-%y",
    "%d/%m/%y": "%m/%d/%y",
    "%d/%m/%y %H:%M": "%m/%d/%y %H:%M",
  };
  // Oracle's RR rule for two-digit years: below the pivot -> 2000s, else 1900s.
  const TWO_DIGIT_YEAR_PIVOT = 50;

  // Days since 1970-01-01 in the proleptic Gregorian calendar (year 0 exists),
  // and back. Integer-only (H. Hinnant's algorithm), shifted by 10000 years so
  // every intermediate value is positive.
  const SHIFT_YEARS = 10000, SHIFT_DAYS = 25 * 146097;
  function daysFromCivil(y, m, d) {
    const yy = y - (m <= 2 ? 1 : 0) + SHIFT_YEARS;
    const era = Math.floor(yy / 400), yoe = yy - era * 400;
    const doy = Math.floor((153 * (m + (m > 2 ? -3 : 9)) + 2) / 5) + d - 1;
    const doe = yoe * 365 + Math.floor(yoe / 4) - Math.floor(yoe / 100) + doy;
    return era * 146097 + doe - 719468 - SHIFT_DAYS;
  }
  function civilFromDays(days) {
    const z = days + 719468 + SHIFT_DAYS;
    const era = Math.floor(z / 146097), doe = z - era * 146097;
    const yoe = Math.floor((doe - Math.floor(doe / 1460) + Math.floor(doe / 36524) - Math.floor(doe / 146096)) / 365);
    const doy = doe - (365 * yoe + Math.floor(yoe / 4) - Math.floor(yoe / 100));
    const mp = Math.floor((5 * doy + 2) / 153);
    const d = doy - Math.floor((153 * mp + 2) / 5) + 1;
    const m = mp + (mp < 10 ? 3 : -9);
    return [era * 400 + yoe + (m <= 2 ? 1 : 0) - SHIFT_YEARS, m, d];
  }
  const pad = (n, width) => String(n).padStart(width, "0");
  // A moment as whole seconds since 1970 -> "YYYY-MM-DD" or "YYYY-MM-DD HH:MM:SS".
  function formatMoment(totalSeconds, withTime) {
    const days = Math.floor(totalSeconds / 86400), secs = totalSeconds - days * 86400;
    const [y, m, d] = civilFromDays(days);
    const date = `${pad(y, 4)}-${pad(m, 2)}-${pad(d, 2)}`;
    if (!withTime) return date;
    return `${date} ${pad(Math.floor(secs / 3600), 2)}:${pad(Math.floor(secs / 60) % 60, 2)}:${pad(secs % 60, 2)}`;
  }

  // What each token must look like (same shapes as the Python app), with a
  // capture group so the parts can be checked against the calendar.
  const TOKEN_SHAPES = [
    ["%.f", "(\\.[0-9]+)?", "fraction"],
    ["%Y", "([0-9]{4})", "year"],
    ["%y", "([0-9]{2})", "year2"],
    ["%m", "([0-9]{1,2})", "month"],
    ["%d", "([0-9]{1,2})", "day"],
    ["%b", "([A-Za-z]{3})", "monthName"],
    ["%H", "([0-9]{1,2})", "hour"],
    ["%M", "([0-9]{2})", "minute"],
    ["%S", "([0-9]{2})", "second"],
  ];

  // Returns the anchored regex and, for each captured part, its group number.
  function formatShape(temporalFormat) {
    let pattern = "", index = 0, group = 0;
    const parts = {};
    while (index < temporalFormat.length) {
      const token = TOKEN_SHAPES.find(([t]) => temporalFormat.startsWith(t, index));
      if (token) {
        const [text, shape, part] = token;
        group += 1;
        if (part) parts[part] = group;
        pattern += shape;
        index += text.length;
      } else {
        const ch = temporalFormat[index];
        pattern += /[.\\^$|?*+()[\]{}]/.test(ch) ? `\\${ch}` : ch;
        index += 1;
      }
    }
    return { regex: `^${pattern}$`, parts };
  }

  const MONTH_NAMES = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

  // Readable mask, e.g. %d/%m/%Y -> DD/MM/YYYY.
  const FORMAT_LABELS = [
    ["%.f", ".FFF"], ["%Y", "YYYY"], ["%y", "YY"], ["%m", "MM"], ["%d", "DD"], ["%b", "MON"],
    ["%H", "HH"], ["%M", "MI"], ["%S", "SS"],
  ];
  function describeDateFormat(dateFormat) {
    let label = dateFormat;
    for (const [token, text] of FORMAT_LABELS) label = label.split(token).join(text);
    return label;
  }

  // ---------------------------------------------------------------- numbers
  // Text the main app (Polars) reads as a whole number / as a decimal.
  const INTEGER_SHAPE = "^[+-]?[0-9]+$";
  const DECIMAL_SHAPE = "^[+-]?([0-9]+(\\.[0-9]*)?|\\.[0-9]+)([eE][+-]?[0-9]+)?$";
  const INT64_MIN = -(2n ** 63n);
  const INT64_MAX = 2n ** 63n - 1n;

  // Round half to even on the exact binary value, exactly like Python's
  // round(x, digits). Plain JavaScript arithmetic (x * 100) is off for some values.
  function roundHalfEven(value, digits) {
    if (!Number.isFinite(value)) return value;
    if (value === 0) return value;
    const view = new DataView(new ArrayBuffer(8));
    view.setFloat64(0, value);
    const bits = view.getBigUint64(0);
    const negative = bits >> 63n === 1n;
    const exponentBits = Number((bits >> 52n) & 0x7ffn);
    let mantissa = bits & ((1n << 52n) - 1n);
    let exponent;
    if (exponentBits === 0) exponent = -1074;
    else { mantissa |= 1n << 52n; exponent = exponentBits - 1075; }

    // |value| = mantissa * 2^exponent; scaled = |value| * 10^digits as a fraction.
    let numerator = mantissa * 10n ** BigInt(Math.max(digits, 0));
    let denominator = 10n ** BigInt(Math.max(-digits, 0));
    if (exponent >= 0) numerator <<= BigInt(exponent);
    else denominator <<= BigInt(-exponent);

    let quotient = numerator / denominator;
    const twiceRemainder = (numerator % denominator) * 2n;
    if (twiceRemainder > denominator || (twiceRemainder === denominator && quotient % 2n === 1n)) quotient += 1n;

    const text = (quotient * 1n).toString();
    const result = digits > 0
      ? Number(`${text}e-${digits}`)
      : Number(`${text}e${-digits}`);
    return negative ? -result : result;
  }

  // ------------------------------------------------------------------
  // Key analysis (same rules and search order as profiler.py).
  // ------------------------------------------------------------------
  const KEY_MAX_SIZE = 3;
  const KEY_RESULT_LIMIT = 5;
  const KEY_SAMPLE_ROWS = 10000;
  const KEY_SECOND_SAMPLE_ROWS = 100000;
  const KEY_TRIPLE_COLUMN_LIMIT = 30;
  const KEY_MAX_FULL_CHECKS = 200;
  const KEY_NEAR_PERCENTAGE = 90.0;
  const KEY_NEAR_PAIR_CHECKS = 3;
  const KEY_NEAR_EXAMPLES = 5;
  const KEY_TEXT_MAX_AVG_LENGTH = 40;
  const KEY_EXCLUDED_TYPES = ["Decimal", "Boolean", "Empty"];

  function isKeyCandidate(column) {
    const inferred = column.inferred_type;
    if (column.null_count || column.blank_count || column.distinct_count < 2) return false;
    if (KEY_EXCLUDED_TYPES.includes(inferred) || inferred.startsWith("Float") || inferred.startsWith("Decimal")) return false;
    if (inferred === "String" && column.avg_length !== null && column.avg_length > KEY_TEXT_MAX_AVG_LENGTH) return false;
    return true;
  }

  function isIdentifierLike(column) {
    return column.inferred_type === "Identifier" || column.inferred_type === "Code"
      || isIdentifierName(column.name) || isCodeName(column.name);
  }

  // A word matches as itself or with a number suffix ("panno", "phoneno");
  // contact words also at the end of a word ("altmob"). "panel" is not "pan".
  function hasRelationshipWord(columnName, words) {
    return nameTokens(columnName).some((t) => words.some((w) =>
      REL_NUMBER_SUFFIXES.some((suffix) => t === w + suffix) || (REL_WORD_ENDINGS.includes(w) && t.endsWith(w))));
  }

  function isIdentityColumn(column) {
    return column.validation_type === "Email" || column.validation_type === "Phone Number"
      || column.inferred_type === "Phone Number" || hasRelationshipWord(column.name, REL_IDENTITY_WORDS);
  }

  function isGeographyColumn(column) {
    return column.inferred_type === "Postal Code" || hasRelationshipWord(column.name, REL_GEOGRAPHY_WORDS);
  }

  function relationshipGroup(a, b) {
    if (isIdentityColumn(a) && isIdentifierLike(b)) return "duplicates";
    if (isIdentifierLike(a) && isIdentifierLike(b)) return "id";
    if (isIdentityColumn(b)) return "identity";
    if (isGeographyColumn(b)) return "geography";
    return "other";
  }

  function isLocationEntity(column) {
    return nameTokens(column.name).some((t) => REL_LOCATION_WORDS.some((w) =>
      REL_LOCATION_SUFFIXES.some((suffix) => t === w + suffix)));
  }

  function isTendency(a, b) {
    return (isIdentifierLike(a) || isIdentityColumn(a)) && !isLocationEntity(a)
      && relationshipGroup(a, b) === "geography";
  }

  function combinations(items, size) {
    const out = [];
    const walk = (start, picked) => {
      if (picked.length === size) { out.push(picked); return; }
      for (let i = start; i < items.length; i += 1) walk(i + 1, [...picked, items[i]]);
    };
    walk(0, []);
    return out;
  }

  // Lexicographic comparison of two number lists (Python list ordering).
  function compareLists(a, b) {
    for (let i = 0; i < Math.min(a.length, b.length); i += 1) if (a[i] !== b[i]) return a[i] - b[i];
    return a.length - b.length;
  }

  /*
   * columns: profiled columns in file order; total: distinct rows;
   * sampleRows: min(total, KEY_SAMPLE_ROWS); cardinality: {name: distinct trimmed values};
   * secondSampleRows: min(total, KEY_SECOND_SAMPLE_ROWS);
   * distinctIn(scope, names): distinct combinations of names, scope "sample", "sample2" or "all";
   * prefetch(scope, list): optional, lets the caller count many candidates at once;
   * limits: optional {tripleColumnLimit, maxFullChecks} (tests only).
   * Returns the analysis without the near-key examples, plus nearCandidate.
   */
  async function findKeys({ columns, total, sampleRows, secondSampleRows = Math.min(total, KEY_SECOND_SAMPLE_ROWS), cardinality, distinctIn, prefetch = async () => {}, limits = {} }) {
    const tripleColumnLimit = limits.tripleColumnLimit ?? KEY_TRIPLE_COLUMN_LIMIT;
    const maxFullChecks = limits.maxFullChecks ?? KEY_MAX_FULL_CHECKS;
    const byName = new Map(columns.map((column) => [column.name, column]));
    const position = new Map(columns.map((column, index) => [column.name, index]));
    const eligible = columns.filter(isKeyCandidate).map((column) => column.name);
    let fullChecks = 0;
    let searchComplete = true;

    const bound = (names) => names.reduce((product, name) => product * BigInt(cardinality[name]), 1n);
    const positions = (names) => names.map((name) => position.get(name));
    const rankOf = (names) => [-names.filter((name) => isIdentifierLike(byName.get(name))).length, ...positions(names)];
    const byRank = (a, b) => compareLists(rankOf(a), rankOf(b));

    async function isKey(names) {
      if (bound(names) < BigInt(total)) return false;
      if ((await distinctIn("sample", names)) < sampleRows) return false;
      if (secondSampleRows > sampleRows && (await distinctIn("sample2", names)) < secondSampleRows) return false;
      if (fullChecks >= maxFullChecks) { searchComplete = false; return false; }
      fullChecks += 1;
      return (await distinctIn("all", names)) === total;
    }

    async function firstKeys(candidates) {
      const ordered = [...candidates].sort(byRank);
      await prefetch("sample", ordered.filter((names) => bound(names) >= BigInt(total)));
      const found = [];
      for (const names of ordered) {
        if (await isKey(names)) {
          found.push(names);
          if (found.length === KEY_RESULT_LIMIT) break;
        }
      }
      return found;
    }

    let keys = await firstKeys(eligible.map((name) => [name]));
    const pairSamples = [];
    if (!keys.length) {
      const pairs = combinations(eligible, 2);
      keys = await firstKeys(pairs);
      if (!keys.length) {
        // Same test as Python: bound >= total * 90 / 100 (exact, in tenths of a row).
        const near = pairs.filter((pair) => bound(pair) * 100n >= BigInt(total) * BigInt(KEY_NEAR_PERCENTAGE));
        await prefetch("sample", near);
        for (const pair of near) pairSamples.push([await distinctIn("sample", pair), pair]);
      }
    }
    if (!keys.length) {
      let tripleColumns = eligible;
      if (eligible.length > tripleColumnLimit) {
        searchComplete = false;
        const busiest = [...eligible].sort((a, b) => (cardinality[b] - cardinality[a]) || (position.get(a) - position.get(b)));
        const chosen = new Set(busiest.slice(0, tripleColumnLimit));
        tripleColumns = eligible.filter((name) => chosen.has(name));
      }
      keys = await firstKeys(combinations(tripleColumns, 3));
    }

    let nearCandidate = null;
    if (!keys.length) {
      const candidates = eligible.map((name) => [cardinality[name], [name]]);
      const bestPairs = [...pairSamples]
        .sort((a, b) => (b[0] - a[0]) || compareLists(positions(a[1]), positions(b[1])))
        .slice(0, KEY_NEAR_PAIR_CHECKS);
      for (const [, pair] of bestPairs) candidates.push([await distinctIn("all", pair), pair]);
      if (candidates.length) {
        candidates.sort((a, b) => (b[0] - a[0]) || (a[1].length - b[1].length) || compareLists(positions(a[1]), positions(b[1])));
        const [distinctCount, names] = candidates[0];
        const percentage = roundHalfEven(distinctCount / total * 100, 2);
        if (percentage >= KEY_NEAR_PERCENTAGE) nearCandidate = { columns: names, distinct_combinations: distinctCount, uniqueness_percentage: percentage };
      }
    }

    return {
      eligible_columns: eligible,
      key_size: keys.length ? keys[0].length : null,
      keys: keys.slice(0, KEY_RESULT_LIMIT).map((names) => ({
        columns: names,
        identifier_like: names.some((name) => isIdentifierLike(byName.get(name))),
      })),
      search_complete: searchComplete,
      nearCandidate,
    };
  }

  // ------------------------------------------------------------------
  // Column relationships (same rules and order as profiler.py).
  // ------------------------------------------------------------------
  const REL_MAX_COLUMNS = 60;
  const REL_SAMPLE_ROWS = 10000;
  const REL_SECOND_SAMPLE_ROWS = 100000;
  const REL_EXCEPTION_PERCENTAGE = 5;
  const REL_EVIDENCE_FACTOR = 10;
  const REL_MIN_TESTED_VALUES = 5;
  const REL_MIN_GROUP_TESTED_VALUES = 2;
  const REL_RULE_LIMIT = 20;
  const REL_EXCEPTION_LIMIT = 20;
  // Relationship groups (as profiler.py), checked in this order: an identity
  // column A with an ID-like B (possible duplicates), both ID-like, then what
  // B holds. An exception from an ID-like or identity A to a geography B is a
  // tendency: a doctor's state can change.
  const REL_GROUPS = ["duplicates", "id", "identity", "geography", "other"];
  const REL_IDENTITY_WORDS = ["pan", "email", "mail", "mobile", "mob", "phone", "aadhaar", "aadhar"];
  const REL_GEOGRAPHY_WORDS = ["state", "city", "zip", "zipcode", "pin", "pincode", "postal", "postcode",
    "district", "country", "town", "region", "geography", "zone"];
  const REL_NUMBER_SUFFIXES = ["", "no", "num", "number", "nbr"];
  const REL_WORD_ENDINGS = ["mobile", "mob", "phone", "email", "mail"];
  // Fixed-location entities: their ID to geography is never a tendency (a
  // branch does not move). A name word is one of these, alone or joined
  // with an ID suffix ("branchid", "storeno"); "consolidated" is not "sol".
  const REL_LOCATION_WORDS = ["branch", "outlet", "sol", "store", "shop", "site", "plant", "office", "warehouse",
    "depot", "hospital", "clinic", "pharmacy", "location", "premise"];
  const REL_LOCATION_SUFFIXES = ["", "id", "code", "no", "num", "number", "nbr"];
  const REL_EXAMPLE_LIMIT = 5;
  const REL_DETERMINANT_MAX_AVG_LENGTH = 40;
  const REL_LOW_COVERAGE_PERCENTAGE = 50;
  const REL_COPY_MIN_ROWS = 5;
  const REL_COPY_MIN_VALUES = 2;
  // Missing in relationship and copy checks (as profiler.py): placeholders, a
  // dummy word between non-letters, one digit repeated 5 or more times.
  // Explicit letter classes, no case-insensitive flag, so DuckDB matches alike.
  const REL_DUMMY_WORDS = ["dummy", "test", "noemail"];
  const REL_REPEATED_DIGIT_MIN = 5;
  const REL_DUMMY_PATTERN = "(^|[^A-Za-z])(" + REL_DUMMY_WORDS.map((word) => [...word]
    .map((ch) => `[${ch.toUpperCase()}${ch}]`).join("")).join("|") + ")([^A-Za-z]|$)";
  const REL_REPEATED_DIGIT_PATTERN = "^(" + [..."0123456789"]
    .map((digit) => `${digit}{${REL_REPEATED_DIGIT_MIN},}`).join("|") + ")$";
  const dummyRegex = new RegExp(REL_DUMMY_PATTERN);
  const repeatedDigitRegex = new RegExp(REL_REPEATED_DIGIT_PATTERN);

  // text: a trimmed, non-blank value.
  function isRelationshipPlaceholder(text) {
    const value = String(text);
    return PLACEHOLDER_VALUES.includes(value.toUpperCase()) || dummyRegex.test(value) || repeatedDigitRegex.test(value);
  }

  // Same families as profiler.copy_type_family.
  function copyTypeFamily(inferred) {
    if (inferred === "Integer" || inferred.startsWith("Float") || inferred.startsWith("Decimal")) return "number";
    if (inferred === "Date" || inferred === "Datetime") return "date";
    if (inferred === "Boolean") return "boolean";
    return "text";
  }

  function copyTypesCompatible(a, b) {
    const fa = copyTypeFamily(a), fb = copyTypeFamily(b);
    return fa === fb || fa === "text" || fb === "text";
  }

  // Same as profiler.find_copies: pairs are [earlier, later] column names.
  async function findCopies(pairs, stages, copyCounts, order) {
    const survived = new Map();
    const key = (a, b) => `${a}\u0000${b}`;
    for (let stage = 0; stage < stages && pairs.length; stage += 1) {
      const counts = await copyCounts(stage, pairs);
      const last = stage === stages - 1;
      const kept = [];
      for (const [i, pair] of pairs.entries()) {
        const { m, r, k } = counts[i];
        if (m) continue;
        if (!last) kept.push(pair);
        else if (r >= REL_COPY_MIN_ROWS && k >= REL_COPY_MIN_VALUES) survived.set(key(...pair), r);
      }
      pairs = kept;
    }
    const copies = [];
    const copied = new Set();
    for (const [j, b] of order.entries()) {
      for (const a of order.slice(0, j)) {
        if (!copied.has(a) && survived.has(key(a, b))) {
          copies.push({ column: b, copy_of: a, rows: survived.get(key(a, b)) });
          copied.add(b);
          break;
        }
      }
    }
    return copies;
  }

  function canBeDependent(column) {
    return column.inferred_type !== "Empty" && (column.trimmed_distinct_count || 0) >= 2;
  }

  function canBeDeterminant(column, rowCount) {
    if (!canBeDependent(column)) return false;
    const inferred = column.inferred_type;
    if (KEY_EXCLUDED_TYPES.includes(inferred) || inferred.startsWith("Float") || inferred.startsWith("Decimal")) return false;
    if (inferred === "String" && column.avg_length !== null && column.avg_length > REL_DETERMINANT_MAX_AVG_LENGTH) return false;
    const filled = rowCount - column.null_count - column.blank_count;
    return column.trimmed_distinct_count * 2 <= filled;
  }

  // Same test as profiler.has_evidence, in exact whole numbers (BigInt).
  function hasEvidence(rows, aSquares, abSquares, bSquares) {
    const n = BigInt(rows);
    const pairs2 = BigInt(aSquares) - n;
    if (pairs2 <= 0n) return false;
    let disagreeing2 = BigInt(aSquares) - BigInt(abSquares);
    if (disagreeing2 < 2n) disagreeing2 = 2n;
    return pairs2 * (n * n - BigInt(bSquares)) >= BigInt(REL_EVIDENCE_FACTOR) * disagreeing2 * n * n;
  }

  /*
   * columns: profiled columns in file order; rowCount: rows in the file;
   * rowsChecked: distinct rows (all counting below is on distinct rows, in
   *   file order, values trimmed, blanks missing);
   * stages: 1 to 3 (first REL_SAMPLE_ROWS, first REL_SECOND_SAMPLE_ROWS, all);
   * stageCounts(stage, a, candidates): for each candidate b on that stage's
   *   rows: values of a with more than one b (v), with at least one b (d),
   *   on two or more rows with b (t), rows with both filled (r), and rows
   *   with a filled (f);
   * copyCounts(stage, pairs): for each [a, b] on that stage's rows, by
   *   trimmed text: rows with both filled and different (m), rows with both
   *   filled (r), distinct values there (k);
   * squares(a, b): {a, ab, b} sums of squared row counts per a value, per
   *   (a, b) pair and per b value, on all rows with both filled;
   * examples(a, b): the example list for a rule with exceptions;
   * placeholderRows(names): for each column, distinct rows whose value is a
   *   placeholder or dummy (isRelationshipPlaceholder), left out of all the
   *   counts above.
   */
  async function findRelationships({ columns, rowCount, rowsChecked, stages, stageCounts, copyCounts, squares, examples,
    placeholderRows, limits = {} }) {
    const maxColumns = limits.maxColumns ?? REL_MAX_COLUMNS;
    const byName = new Map(columns.map((c) => [c.name, c]));
    const position = new Map(columns.map((c, i) => [c.name, i]));
    const dependentsAll = columns.filter(canBeDependent).map((c) => c.name);
    const considered = dependentsAll.slice(0, maxColumns);
    const copyPairs = [];
    for (const [j, b] of considered.entries()) {
      for (const a of considered.slice(0, j)) {
        if (copyTypesCompatible(byName.get(a).inferred_type, byName.get(b).inferred_type)) copyPairs.push([a, b]);
      }
    }
    const leftOut = considered.length ? await placeholderRows(considered) : [];
    const copies = await findCopies(copyPairs, stages, copyCounts, considered);
    const copied = new Set(copies.map((c) => c.column));
    const searched = considered.filter((n) => !copied.has(n));
    const determinants = searched.filter((n) => canBeDeterminant(byName.get(n), rowCount));
    const found = new Map();
    const pairKey = (a, b) => `${a}\u0000${b}`;
    for (const a of determinants) {
      const limit = byName.get(a).trimmed_distinct_count * REL_EXCEPTION_PERCENTAGE;
      let candidates = searched.filter((b) => b !== a);
      for (let stage = 0; stage < stages && candidates.length; stage += 1) {
        const counts = await stageCounts(stage, a, candidates);
        const last = stage === stages - 1;
        const kept = [];
        for (const [i, b] of candidates.entries()) {
          const { v, d, t, r, f } = counts[i];
          if (v * 100 > limit) continue;
          if (!last) { kept.push(b); continue; }
          if (v * 100 > t * REL_EXCEPTION_PERCENTAGE) continue;
          if (t < REL_MIN_GROUP_TESTED_VALUES) continue;
          const sq = await squares(a, b);
          if (!hasEvidence(r, sq.a, sq.ab, sq.b)) continue;
          found.set(pairKey(a, b), { determinant: a, dependent: b, values: d, tested_values: t, rows: r, inconsistent_values: v,
            coverage_percentage: roundHalfEven(r / f * 100, 2), low_coverage: r * 100 < f * REL_LOW_COVERAGE_PERCENTAGE });
        }
        candidates = kept;
      }
    }

    // Same-information groups: A -> B and B -> A, both with no exception.
    const parent = new Map();
    const root = (name) => { while ((parent.get(name) ?? name) !== name) name = parent.get(name); return name; };
    for (const f of found.values()) {
      const reverse = found.get(pairKey(f.dependent, f.determinant));
      if (f.inconsistent_values === 0 && reverse && reverse.inconsistent_values === 0) {
        const ra = root(f.determinant), rb = root(f.dependent);
        if (ra !== rb) {
          const [first, second] = [ra, rb].sort((x, y) => position.get(x) - position.get(y));
          parent.set(second, first);
          if (!parent.has(first)) parent.set(first, first);
        }
      }
    }
    const members = new Map();
    for (const name of parent.keys()) {
      const head = root(name);
      if (!members.has(head)) members.set(head, new Set([head]));
      members.get(head).add(name);
    }
    const groups = [...members.values()]
      .map((set) => [...set].sort((x, y) => position.get(x) - position.get(y)))
      .filter((group) => group.length > 1)
      .sort((x, y) => position.get(x[0]) - position.get(y[0]));
    const representative = new Map();
    for (const group of groups) for (const name of group) representative.set(name, group[0]);
    const isHead = (name) => (representative.get(name) ?? name) === name;
    const kept = [...found.values()].filter((f) => isHead(f.determinant) && isHead(f.dependent)
      && f.tested_values >= REL_MIN_TESTED_VALUES);

    const rules = kept.filter((f) => f.inconsistent_values === 0);
    const exceptions = kept.filter((f) => f.inconsistent_values > 0);
    const named = (r) => (isIdentifierLike(byName.get(r.determinant)) ? 0 : 1);
    const byPositions = (x, y) => (position.get(x.determinant) - position.get(y.determinant))
      || (position.get(x.dependent) - position.get(y.dependent));
    rules.sort((x, y) => (named(x) - named(y)) || (y.rows - x.rows) || byPositions(x, y));
    // Exceptions between two identifier-like columns first (as profiler.py).
    const bothIds = (e) => (isIdentifierLike(byName.get(e.determinant)) && isIdentifierLike(byName.get(e.dependent)) ? 0 : 1);
    exceptions.sort((x, y) => (bothIds(x) - bothIds(y))
      || (x.inconsistent_values * y.tested_values - y.inconsistent_values * x.tested_values)
      || (y.rows - x.rows) || byPositions(x, y));
    const fields = (f) => ({ determinant: f.determinant, dependent: f.dependent, values: f.values,
      tested_values: f.tested_values, rows: f.rows, coverage_percentage: f.coverage_percentage, low_coverage: f.low_coverage });
    const tendency = (e) => isTendency(byName.get(e.determinant), byName.get(e.dependent));
    const tendencies = exceptions.filter(tendency);
    const strict = exceptions.filter((e) => !tendency(e));
    const withExamples = async (list) => {
      const out = [];
      for (const e of list.slice(0, REL_EXCEPTION_LIMIT)) {
        out.push({
          ...fields(e),
          inconsistent_values: e.inconsistent_values,
          consistency_percentage: roundHalfEven((e.tested_values - e.inconsistent_values) / e.tested_values * 100, 2),
          examples: await examples(e.determinant, e.dependent),
        });
      }
      return out;
    };
    const outExceptions = await withExamples(strict);
    const outTendencies = await withExamples(tendencies);
    return {
      rows_checked: rowsChecked,
      columns_considered: considered,
      search_complete: dependentsAll.length <= maxColumns,
      copies,
      placeholders_left_out: considered.map((column, i) => ({ column, rows: leftOut[i] })).filter((x) => x.rows),
      same_information: groups,
      rules: rules.slice(0, REL_RULE_LIMIT).map(fields),
      exceptions: outExceptions,
      exceptions_hidden: Math.max(0, strict.length - REL_EXCEPTION_LIMIT),
      tendencies: outTendencies,
      tendencies_hidden: Math.max(0, tendencies.length - REL_EXCEPTION_LIMIT),
    };
  }

  // ------------------------------------------------------------------
  // Large files in the browser (multi-pass). The counts never depend on the
  // plan; the plan keeps each query inside a memory budget (bytes).
  // ------------------------------------------------------------------

  // Consecutive column groups, each costing at most `budget` (a column over
  // budget goes alone). `costs`: each column's estimated bytes.
  function planColumnGroups(costs, budget) {
    const groups = [];
    let group = [], total = 0;
    costs.forEach((cost, i) => {
      if (group.length && total + cost > budget) { groups.push(group); group = []; total = 0; }
      group.push(i);
      total += cost;
    });
    if (group.length) groups.push(group);
    return groups;
  }

  // `count` distinct counts over `rows` rows, each value costing about
  // `bytesPerEntry`: `per` counts per query, and when even one does not
  // fit, each split into `parts` hash partitions whose counts add up.
  function aggregatePlan(rows, count, bytesPerEntry, budget) {
    if (!Number.isFinite(budget)) return { per: Math.max(1, count), parts: 1 };
    const need = rows * bytesPerEntry;
    const per = Math.max(1, Math.min(count, need ? Math.floor(budget / need) : count));
    return { per, parts: per === 1 && need > budget ? Math.ceil(need / budget) : 1 };
  }

  // ---------------------------------------------------------------- main format
  // Mirrors main_pattern(): the most common mask is the main format when it
  // covers at least MAIN_PATTERN_SHARE percent of the non-blank values, but
  // not all of them. Derived from fields the profile already has.
  const MAIN_PATTERN_SHARE = 80;

  function mainPattern(topPatterns, total, distinctPatternCount) {
    if (!topPatterns || !topPatterns.length || !total) return null;
    const top = topPatterns[0];
    const count = Number(top.count);
    if (count >= total || count * 100 < MAIN_PATTERN_SHARE * total) return null;
    return {
      pattern: top.pattern,
      percentage: top.percentage,
      other_count: total - count,
      other_patterns: distinctPatternCount - 1,
    };
  }

  // ---------------------------------------------------------------- value checks
  // Mirrors backend/app/core/checks.py, where each rule is explained.
  const NEGATIVE_MIN_ROWS = 20;
  const NEGATIVE_MAX_PERCENTAGE = 10;
  const NEGATIVE_NEAR_PERCENTAGE = 10;
  const NEGATIVE_SMOOTH_PERCENTAGE = 25;
  const NEGATIVE_CODES = [-1, -9, -99, -999, -9999, -99999, -999999];
  const NEGATIVE_CODE_MIN_ROWS = 3;
  const NEGATIVE_CODE_PERCENTAGE = 90;
  const NEGATIVE_USUAL_WORDS = [
    "balance", "bal", "change", "adjustment", "adjust", "adj", "net", "profit", "loss", "pnl", "pl",
    "margin", "variance", "var", "difference", "diff", "delta", "deviation", "growth", "return", "returns",
    "temperature", "temp", "latitude", "lat", "longitude", "lon", "lng", "long", "elevation", "altitude",
    "offset", "score", "movement", "drift", "correction", "gain", "surplus", "deficit", "position",
    "cashflow", "flow", "credit", "debit", "refund", "reversal", "discount", "rebate", "trend", "index",
  ];
  const FORMAT_MIN_ROWS = 20;
  const FORMAT_MAX_PERCENTAGE = 5;
  const FORMAT_LONG_DIGITS = 8;
  const FORMAT_ZERO_LED_PERCENTAGE = 5;
  const FORMAT_ZERO_LED_PATTERN = "(^|[^0-9])0[0-9]";
  const FORMAT_POSTAL_WORDS = ["zip", "zipcode", "pin", "pincode", "postal", "postalcode", "postcode"];
  const FORMAT_EXCLUDED_TYPES = ["Date", "Datetime", "Boolean", "Empty"];
  const DUMMY_SHORT_MIN_ROWS = 3;
  const DUMMY_SHORT_FACTOR = 3;
  const DUMMY_LONG_DIGITS = 8;
  const DUMMY_SHORT_DIGITS = 5;
  const repeatedDigit = (digit, times) => `${digit}([ ().-]*${digit}){${times}}`;
  const DUMMY_LONG_PATTERN = "^(\\+[0-9]{1,3})?[ ().-]*(" + [..."0123456789"].map((d) => repeatedDigit(d,
    `${(d === "0" ? DUMMY_SHORT_DIGITS : DUMMY_LONG_DIGITS) - 1},`)).join("|")
    + "|(0[ ().-]*)?" + [..."12345678"].join("[ ().-]*") + "([ ().-]*9([ ().-]*0)?)?" + ")[ ().-]*$";
  const DUMMY_SHORT_PATTERN = "^[ ().-]*(" + [..."123456789"].map((d) => repeatedDigit(d,
    `${DUMMY_SHORT_DIGITS - 1},${DUMMY_LONG_DIGITS - 2}`)).join("|") + ")[ ().-]*$";

  function negativesAreUsual(columnName) {
    return nameTokens(columnName).some((token) => NEGATIVE_USUAL_WORDS.includes(token));
  }

  function negativeUnusual(columnName, valid, negative, justBelow, justAbove, codeRows, median) {
    if (!negative || valid < NEGATIVE_MIN_ROWS || median < 0 || (median === 0 && !justAbove)) return false;
    if (negative * 100 > valid * NEGATIVE_MAX_PERCENTAGE || negativesAreUsual(columnName)) return false;
    const isCode = codeRows >= NEGATIVE_CODE_MIN_ROWS && codeRows * 100 >= negative * NEGATIVE_CODE_PERCENTAGE;
    const smooth = justAbove > 0 && justBelow * 100 >= justAbove * NEGATIVE_SMOOTH_PERCENTAGE;
    return isCode || !smooth;
  }

  const collapseDigits = (mask) => mask.replace(/9+/g, "9");

  function usualFormat(column) {
    if (FORMAT_EXCLUDED_TYPES.includes(column.inferred_type) || column.validation_type
      || (column.numeric_invalid_count !== null && column.numeric_invalid_count !== undefined)
      || (column.date_format_mix || []).length) return null;
    const shares = new Map();
    for (const { pattern, count } of column.top_patterns || []) {
      const key = collapseDigits(pattern);
      shares.set(key, (shares.get(key) || 0) + Number(count));
    }
    for (const { pattern } of column.top_patterns || []) {
      const key = collapseDigits(pattern);
      if (shares.get(key) * 100 >= MAIN_PATTERN_SHARE * column.text_checked_count) return key.includes("9") ? pattern : null;
    }
    return null;
  }

  function isPostalColumn(column) {
    return column.inferred_type === "Postal Code"
      || nameTokens(column.name).some((token) => FORMAT_POSTAL_WORDS.includes(token));
  }

  function unusualFormat(usual, postal, usualRows, zeroLed, other, otherShape) {
    const total = usualRows + other;
    if (total < FORMAT_MIN_ROWS) return [0, null];
    const digits = postal || (usual.match(/9/g) || []).length >= FORMAT_LONG_DIGITS
      || zeroLed * 100 >= usualRows * FORMAT_ZERO_LED_PERCENTAGE;
    if (digits && other > 0 && other * 100 <= total * FORMAT_MAX_PERCENTAGE) return [other, true];
    if (otherShape > 0 && otherShape * 100 <= total * FORMAT_MAX_PERCENTAGE) return [otherShape, false];
    return [0, null];
  }

  function repeatedDigits(long, short, shortValues, distinct, total) {
    if (shortValues && short >= DUMMY_SHORT_MIN_ROWS * shortValues
      && short * distinct >= DUMMY_SHORT_FACTOR * total * shortValues) return [long + short, DUMMY_SHORT_DIGITS];
    return [long, DUMMY_LONG_DIGITS];
  }

  function canHaveDummyNumbers(column) {
    return (column.numeric_invalid_count === null || column.numeric_invalid_count === undefined)
      && !FORMAT_EXCLUDED_TYPES.includes(column.inferred_type)
      && (isIdentifierLike(column) || isIdentityColumn(column)
        || ["Phone Number", "Postal Code"].includes(column.inferred_type));
  }

  // ---------------------------------------------------------------- row checks
  // Mirrors backend/app/core/row_checks.py (the reasons for each rule are
  // there): dates in the wrong order, and codes with an unusual name.
  const ORDER_MAX_COLUMNS = 12;
  const ORDER_MIN_ROWS = 20;
  const ORDER_MAX_PERCENTAGE = 8;
  const ORDER_CHANCE_FACTOR = 4;
  const ORDER_RARE_PER_1000 = 5;
  const ORDER_OVERLAP_MIN_ROWS = 3;
  const ORDER_OVERLAP_FEW_PERCENTAGE = 15;
  const ORDER_OVERLAP_PERCENTAGE = 5;
  const ORDER_OVERLAP_FACTOR = 4;
  const ORDER_PLAN_WORDS = ["planned", "plan", "expected", "exp", "due", "estimated", "est", "eta", "target", "scheduled",
    "schedule", "promised", "promise", "forecast", "committed", "requested", "required"];
  const ORDER_OUTCOME_WORDS = ["actual", "delivered", "delivery", "paid", "payment", "received", "receipt", "completed",
    "completion", "closed", "closing", "finished", "end", "returned", "shipped", "settled", "resolved"];
  const ODD_MIN_ROWS = 30;
  const ODD_MAX_CODES = 2000;
  const ODD_MIN_CODE_ROWS = 5;
  const ODD_USUAL_PERCENTAGE = 80;
  const ODD_MAX_PERCENTAGE = 5;
  const ODD_EVIDENCE_FACTOR = 10;
  const ODD_SAMPLE_SLACK = 2;
  const ROW_CHECK_LIMIT = 20;
  const BEFORE = "before:";     // Show rows items: before:<earlier column>
  const ODD_FOR = "odd_for:";   // odd_for:<code column>

  // The other column named by a Show rows item, or null.
  function partnerColumn(item) {
    const kind = [BEFORE, ODD_FOR].find((k) => item && item.startsWith(k));
    return kind ? item.slice(kind.length) : null;
  }

  function mayComeEarly(earlier, later) {
    const first = nameTokens(earlier), second = nameTokens(later);
    const has = (tokens, words) => tokens.some((token) => words.includes(token));
    if (has(first, ORDER_PLAN_WORDS)) return !has(second, ORDER_PLAN_WORDS);
    return has(second, ORDER_PLAN_WORDS) && has(first, ORDER_OUTCOME_WORDS);
  }

  // Maps day -> rows; a BigInt (it can pass 2^53).
  function chanceReversed(earlier, later) {
    const byDay = (map) => [...map].sort((x, y) => x[0] - y[0]);
    const days = byDay(later);
    let pairs = 0n, before = 0, at = 0;
    for (const [day, rows] of byDay(earlier)) {
      while (at < days.length && days[at][0] < day) { before += days[at][1]; at += 1; }
      pairs += BigInt(rows) * BigInt(before);
    }
    return pairs;
  }

  function dateOrderUnusual(rows, reverse, chance, earlierRows, laterRows) {
    if (rows < ORDER_MIN_ROWS || !reverse || reverse * 100 > rows * ORDER_MAX_PERCENTAGE) return false;
    return reverse * 1000 <= rows * ORDER_RARE_PER_1000
      || chance * BigInt(rows) >= BigInt(ORDER_CHANCE_FACTOR) * BigInt(reverse) * BigInt(earlierRows) * BigInt(laterRows);
  }

  const datesOverlap = (justBefore, justAfter) => justBefore * 100 > justAfter
    * (justBefore >= ORDER_OVERLAP_MIN_ROWS ? ORDER_OVERLAP_PERCENTAGE : ORDER_OVERLAP_FEW_PERCENTAGE)
    && justBefore < justAfter * ORDER_OVERLAP_FACTOR;

  const PAIR_KIND_WORDS = ["code", "cd", "id", "no", "num", "number", "key", "ref", "name", "nm", "desc", "description",
    "type", "of", "the"];
  function sameThing(code, name) {
    const words = nameTokens(name);
    return nameTokens(code).some((word) => words.includes(word) && !PAIR_KIND_WORDS.includes(word));
  }

  const PAIR_NAME_WORDS = ["name", "nm", "desc", "description"];
  function checksItsCode(code, name) {
    const isName = (column) => nameTokens(column).some((word) => PAIR_NAME_WORDS.includes(word));
    return isName(code) && !isName(name) && sameThing(code, name);
  }

  const oddUnusual = (c) => c.rows >= ODD_MIN_ROWS && c.odd > 0
    && c.other * 100 <= c.rows * ODD_MAX_PERCENTAGE
    && c.other * ODD_EVIDENCE_FACTOR <= c.rows - c.top;

  const oddPossible = (c) => c.rows >= ODD_MIN_ROWS
    && c.other * 100 <= c.rows * ODD_MAX_PERCENTAGE * ODD_SAMPLE_SLACK
    && c.other * ODD_EVIDENCE_FACTOR <= (c.rows - c.top) * ODD_SAMPLE_SLACK;

  const canBePaired = (column, rowCount) => canBeDeterminant(column, rowCount)
    && !["Date", "Datetime"].includes(column.inferred_type);

  function canBeCode(column, rowCount) {
    const filled = rowCount - column.null_count - column.blank_count;
    const values = column.trimmed_distinct_count || 0;
    return canBePaired(column, rowCount) && values <= ODD_MAX_CODES && values * ODD_MIN_CODE_ROWS <= filled;
  }

  const mayBeName = (code, name, rowCount) =>
    (name.trimmed_distinct_count - code.trimmed_distinct_count) * 100 <= rowCount * ODD_MAX_PERCENTAGE
    && !isTendency(code, name) && !isTendency(name, code);

  // a, b: small whole numbers standing for the values, null when missing.
  function pairCounts(a, b, weights = null) {
    let width = 0;
    for (const y of b) if (y !== null && y >= width) width = y + 1;
    const pairs = new Map(), names = new Map(), codes = new Map();
    let rows = 0, other = 0, odd = 0, top = 0;
    for (let i = 0; i < a.length; i += 1) {
      const x = a[i], y = b[i];
      if (x === null || y === null) continue;
      const w = weights ? weights[i] : 1;
      const key = x * width + y;
      const n = (pairs.get(key) || 0) + w, m = (names.get(y) || 0) + w;
      pairs.set(key, n);
      names.set(y, m);
      const code = codes.get(x);
      if (!code) codes.set(x, { total: w, usual: n });
      else { code.total += w; if (n > code.usual) code.usual = n; }
      if (m > top) top = m;
      rows += w;
    }
    for (const { total, usual } of codes.values()) {
      other += total - usual;
      if (total >= ODD_MIN_CODE_ROWS && usual * 100 >= total * ODD_USUAL_PERCENTAGE) odd += total - usual;
    }
    return { rows, other, odd, top };
  }

  // columns: the profiled columns; dated: names of the date columns compared;
  // pairRows(): per pair [first, second] the rows with both, with the second
  // earlier and with the first earlier; perDay(name): Map day -> rows.
  // aroundZero(earlier, later): [rows just before, rows just after] (datesOverlap).
  async function findDateOrder(dated, pairRows, perDay, aroundZero) {
    const pairs = [];
    dated.forEach((second, j) => dated.slice(0, j).forEach((first) => pairs.push([first, second])));
    const counts = pairs.length ? await pairRows(pairs) : [];
    const days = new Map(), found = [];
    for (const [i, [first, second]] of pairs.entries()) {
      const { rows, less, more } = counts[i];
      const [earlier, later, reverse] = less >= more ? [first, second, more] : [second, first, less];
      if (!reverse || reverse * 100 > rows * ORDER_MAX_PERCENTAGE || mayComeEarly(earlier, later)) continue;
      for (const name of [earlier, later]) if (!days.has(name)) days.set(name, await perDay(name));
      const x = days.get(earlier), y = days.get(later);
      const total = (map) => [...map.values()].reduce((sum, n) => sum + n, 0);
      if (dateOrderUnusual(rows, reverse, chanceReversed(x, y), total(x), total(y))
        && !datesOverlap(...await aroundZero(earlier, later))) {
        found.push({ earlier, later, rows: reverse, checked_rows: rows });
      }
    }
    return found.slice(0, ROW_CHECK_LIMIT);
  }

  // searched: columns searched for relationships (no copies). sample(names):
  // { values: Map name -> numbers of the first distinct rows, weights,
  // everything }; allRows(code, name): the pair's counts on every row.
  async function findOddNames({ columns, searched, rowCount, sample, allRows }) {
    const byName = new Map(columns.map((c) => [c.name, c]));
    const paired = searched.filter((n) => canBePaired(byName.get(n), rowCount));
    const rank = (n) => (isIdentifierLike(byName.get(n)) ? 0 : 1);
    const codes = paired.filter((n) => canBeCode(byName.get(n), rowCount)).sort((x, y) => rank(x) - rank(y));
    if (!codes.length || paired.length < 2) return [];
    const { values, weights, everything } = await sample(paired);
    const found = [], named = new Set();
    // the code and the name of the same thing first
    for (const same of [true, false]) {
      const pairs = codes.flatMap((c) => paired.filter((n) => n !== c && sameThing(c, n) === same).map((n) => [c, n]));
      for (const [code, name] of pairs) {
        if (named.has(code) || named.has(name) || checksItsCode(code, name) || !mayBeName(byName.get(code), byName.get(name), rowCount)) continue;
        let counts = pairCounts(values.get(code), values.get(name), weights);
        if (!everything) {
          if (!oddPossible(counts)) continue;
          counts = await allRows(code, name);
        }
        if (oddUnusual(counts)) {
          found.push({ code, name, rows: counts.odd, checked_rows: counts.rows });
          named.add(name);
        }
      }
    }
    return found.slice(0, ROW_CHECK_LIMIT);
  }

  // ---------------------------------------------------------------- drill-down
  // Mirrors backend/app/core/drilldown.py: at most DRILL_VALUE_LIMIT values per
  // item, each cut at DRILL_VALUE_MAX_CHARS characters (code points); Show
  // rows lists at most DRILL_ROWS_LIMIT rows (Python: ROWS_LIMIT).
  const DRILL_VALUE_LIMIT = 20;
  const DRILL_VALUE_MAX_CHARS = 200;
  const DRILL_ROWS_LIMIT = 1000;
  // Items whose listed values are as stored (the rest: trimmed); Show rows
  // for one of their values matches the value as stored (Python: STORED_ITEMS).
  const DRILL_STORED_ITEMS = ["length:", "leading_trailing_space", "non_ascii", "line_break",
    "non_breaking_space", "zero_width"];
  // All values: pages of DRILL_VALUES_PAGE; above DRILL_VALUES_MAX matching
  // values the list is not shown (a search narrows it); grouped by another
  // column, the top DRILL_GROUP_TOP values of that column per value.
  const DRILL_VALUES_PAGE = 100;
  const DRILL_VALUES_MAX = 2000000;
  const DRILL_GROUP_TOP = 5;
  function drillValueBasis(item) {
    return DRILL_STORED_ITEMS.some((p) => String(item).startsWith(p)) ? "stored" : "trimmed";
  }

  const api = {
    DRILL_VALUE_LIMIT, DRILL_VALUE_MAX_CHARS, DRILL_ROWS_LIMIT, DRILL_STORED_ITEMS, drillValueBasis,
    DRILL_VALUES_PAGE, DRILL_VALUES_MAX, DRILL_GROUP_TOP,
    WHITESPACE_CHARS, MAIN_PATTERN_SHARE, mainPattern, leadingEmptyLines, isIdentifierName, isCodeName, isDateName, isFlagName,
    isIdNumberName, CLEAR_MAJORITY_SHARE, HALF_SHARE, numbersApply, datesApply, dateMinShare, isPhoneName,
    FLAG_PAIRS, FLAG_VALUE_SHARE, FLAG_MAX_DISTINCT, FLAG_OTHER_VALUE_LIMIT, compactName, hasHint,
    POSTAL_HINTS, PHONE_HINTS, EMAIL_HINTS, PLACEHOLDER_VALUES, CHARACTER_CHECK_TYPES,
    DATE_FORMATS, DATETIME_FORMATS, COMPACT_DATE_FORMAT, formatShape, MONTH_NAMES, describeDateFormat,
    AMBIGUOUS_DATE_ALTERNATIVES, TWO_DIGIT_YEAR_PIVOT, daysFromCivil, civilFromDays, formatMoment, SHIFT_YEARS, SHIFT_DAYS,
    INTEGER_SHAPE, DECIMAL_SHAPE, INT64_MIN, INT64_MAX, roundHalfEven,
    KEY_MAX_SIZE, KEY_RESULT_LIMIT, KEY_SAMPLE_ROWS, KEY_SECOND_SAMPLE_ROWS, KEY_TRIPLE_COLUMN_LIMIT, KEY_MAX_FULL_CHECKS,
    KEY_NEAR_PERCENTAGE, KEY_NEAR_PAIR_CHECKS, KEY_NEAR_EXAMPLES, KEY_TEXT_MAX_AVG_LENGTH, KEY_EXCLUDED_TYPES,
    isKeyCandidate, isIdentifierLike, findKeys,
    REL_MAX_COLUMNS, REL_SAMPLE_ROWS, REL_SECOND_SAMPLE_ROWS, REL_EXCEPTION_PERCENTAGE, REL_RULE_LIMIT,
    REL_EXCEPTION_LIMIT, REL_GROUPS, REL_IDENTITY_WORDS, REL_GEOGRAPHY_WORDS, REL_NUMBER_SUFFIXES, REL_WORD_ENDINGS,
    REL_LOCATION_WORDS, REL_LOCATION_SUFFIXES, relationshipGroup, isTendency, REL_EXAMPLE_LIMIT, REL_DETERMINANT_MAX_AVG_LENGTH, REL_EVIDENCE_FACTOR, REL_MIN_TESTED_VALUES,
    REL_MIN_GROUP_TESTED_VALUES, REL_LOW_COVERAGE_PERCENTAGE, REL_COPY_MIN_ROWS, REL_COPY_MIN_VALUES,
    REL_DUMMY_WORDS, REL_REPEATED_DIGIT_MIN, REL_DUMMY_PATTERN, REL_REPEATED_DIGIT_PATTERN, isRelationshipPlaceholder,
    copyTypeFamily, copyTypesCompatible,
    canBeDependent, canBeDeterminant, hasEvidence, findRelationships, nameTokens, isIdentityColumn,
    planColumnGroups, aggregatePlan,
    NEGATIVE_MIN_ROWS, NEGATIVE_MAX_PERCENTAGE, NEGATIVE_NEAR_PERCENTAGE, NEGATIVE_SMOOTH_PERCENTAGE, NEGATIVE_CODES, NEGATIVE_CODE_MIN_ROWS,
    NEGATIVE_CODE_PERCENTAGE, NEGATIVE_USUAL_WORDS, negativesAreUsual, negativeUnusual,
    FORMAT_MIN_ROWS, FORMAT_MAX_PERCENTAGE, FORMAT_LONG_DIGITS, FORMAT_ZERO_LED_PERCENTAGE, FORMAT_ZERO_LED_PATTERN,
    FORMAT_POSTAL_WORDS, FORMAT_EXCLUDED_TYPES, isPostalColumn, collapseDigits, usualFormat, unusualFormat,
    DUMMY_SHORT_MIN_ROWS, DUMMY_SHORT_FACTOR, DUMMY_LONG_DIGITS, DUMMY_SHORT_DIGITS, DUMMY_LONG_PATTERN,
    DUMMY_SHORT_PATTERN, repeatedDigits, canHaveDummyNumbers,
    ORDER_MAX_COLUMNS, ORDER_MIN_ROWS, ORDER_MAX_PERCENTAGE, ORDER_CHANCE_FACTOR, ORDER_RARE_PER_1000, ORDER_PLAN_WORDS,
    ORDER_OUTCOME_WORDS, ODD_MIN_ROWS, ODD_MAX_CODES, ODD_MIN_CODE_ROWS, ODD_USUAL_PERCENTAGE, ODD_MAX_PERCENTAGE,
    ODD_EVIDENCE_FACTOR, ODD_SAMPLE_SLACK, ROW_CHECK_LIMIT, BEFORE, ODD_FOR, partnerColumn, mayComeEarly, chanceReversed,
    ORDER_OVERLAP_PERCENTAGE, ORDER_OVERLAP_FACTOR, ORDER_OVERLAP_MIN_ROWS, ORDER_OVERLAP_FEW_PERCENTAGE, PAIR_KIND_WORDS, PAIR_NAME_WORDS, datesOverlap, sameThing, checksItsCode,
    dateOrderUnusual, oddUnusual, oddPossible, pairCounts, findDateOrder, findOddNames,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfileRules = api;
})(typeof window !== "undefined" ? window : this);
