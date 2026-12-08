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
  ]);
  const RECORD_NUMBER_SUFFIXES = ["recno", "recid"];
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
  ];
  // Character checks (case, digits, special characters) only for text-like types.
  const CHARACTER_CHECK_TYPES = ["String", "Identifier", "Postal Code", "Phone Number", "Code"];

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
    const compact = tokens.join("");
    if (RECORD_NUMBER_SUFFIXES.some((suffix) => compact.endsWith(suffix))) return true;
    return IDENTIFIER_NAME_HINTS.some((hint) => compact.includes(hint));
  }

  // Two-value flag columns (compared trimmed, upper-cased), in order of preference.
  const FLAG_PAIRS = [["Y", "N"], ["YES", "NO"], ["TRUE", "FALSE"], ["T", "F"], ["1", "0"]];
  const FLAG_NAME_LAST_WORDS = new Set(["ind", "indicator", "yn"]);
  const FLAG_NAME_FIRST_WORDS = new Set(["is", "has"]);
  const FLAG_VALUE_SHARE = 0.9;
  const FLAG_MAX_DISTINCT = 10;
  const FLAG_OTHER_VALUE_LIMIT = 10;

  // Bpmflag, KYCFlag, nri_ind, MinorIndicator, consent_yn, is_active, has_kyc.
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

  function isDateName(columnName) {
    const tokens = nameTokens(columnName);
    return tokens.length > 0 && (
      tokens.some((token) => DATE_NAME_TOKENS.has(token)) || tokens.join("").endsWith("date")
    );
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

  const api = {
    WHITESPACE_CHARS, isIdentifierName, isCodeName, isDateName, isFlagName,
    FLAG_PAIRS, FLAG_VALUE_SHARE, FLAG_MAX_DISTINCT, FLAG_OTHER_VALUE_LIMIT, compactName, hasHint,
    POSTAL_HINTS, PHONE_HINTS, EMAIL_HINTS, PLACEHOLDER_VALUES, CHARACTER_CHECK_TYPES,
    DATE_FORMATS, DATETIME_FORMATS, COMPACT_DATE_FORMAT, formatShape, MONTH_NAMES, describeDateFormat,
    AMBIGUOUS_DATE_ALTERNATIVES, TWO_DIGIT_YEAR_PIVOT, daysFromCivil, civilFromDays, formatMoment, SHIFT_YEARS, SHIFT_DAYS,
    INTEGER_SHAPE, DECIMAL_SHAPE, INT64_MIN, INT64_MAX, roundHalfEven,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfileRules = api;
})(typeof window !== "undefined" ? window : this);
