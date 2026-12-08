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
  ];
  const DATETIME_FORMATS = [
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S%.f", "%Y-%m-%dT%H:%M:%S%.f",
    "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%m/%d/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M", "%d-%b-%Y %H:%M:%S",
  ];
  const COMPACT_DATE_FORMAT = "%Y%m%d";

  // What each token must look like (same shapes as the Python app), with a
  // capture group so the parts can be checked against the calendar.
  const TOKEN_SHAPES = [
    ["%.f", "(\\.[0-9]+)?", null],
    ["%Y", "([0-9]{4})", "year"],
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
    ["%.f", ".FFF"], ["%Y", "YYYY"], ["%m", "MM"], ["%d", "DD"], ["%b", "MON"],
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
    WHITESPACE_CHARS, isIdentifierName, isCodeName, isDateName, compactName, hasHint,
    POSTAL_HINTS, PHONE_HINTS, EMAIL_HINTS, PLACEHOLDER_VALUES, CHARACTER_CHECK_TYPES,
    DATE_FORMATS, DATETIME_FORMATS, COMPACT_DATE_FORMAT, formatShape, MONTH_NAMES, describeDateFormat,
    INTEGER_SHAPE, DECIMAL_SHAPE, INT64_MIN, INT64_MAX, roundHalfEven,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfileRules = api;
})(typeof window !== "undefined" ? window : this);
