// Rules for "Possible duplicate records": the thresholds, the value cleaners,
// and (in later steps) grading, grouping and the over-merge check. Pure JS,
// tested in Node. The browser engine (browser-duplicates.js) does the heavy
// work in SQL and reads every number from DUPLICATE_THRESHOLDS below.
//
// OpenProfileDuplicates.thresholdRows() -> [{ rule, value }] for "How matches are graded"
// OpenProfileDuplicates.normName(text) -> cleaned, sorted name ("KUMAR RAJESH SHARMA")
// OpenProfileDuplicates.normMobile / normEmail / normPan / normPin / normSpec / normId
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
  ];

  function limit(id) {
    const entry = DUPLICATE_THRESHOLDS.find((t) => t.id === id);
    if (!entry) throw new Error(`Unknown duplicate threshold: ${id}`);
    return entry;
  }

  function thresholdRows() {
    return DUPLICATE_THRESHOLDS.map((t) => ({ rule: t.rule, value: t.text(t) }));
  }

  // ---------------------------------------------------------------- cleaners
  // The same steps are written in SQL in browser-duplicates.js; both are
  // tested on the same inputs.

  const TITLES = ["DR", "DOCTOR", "MR", "MRS", "MS", "MISS", "SMT", "SHRI", "SRI", "KUM", "PROF"];
  const EMPTY_IDS = ["", "NULL", "NA", "N/A", "0", "-"];
  const PLACEHOLDER_EMAIL_WORDS = ["dummy", "test", "noemail"];

  const text = (v) => (v === null || v === undefined ? "" : String(v));
  const lettersOnly = (v) => v.replace(/[^A-Z]/g, " ").replace(/ +/g, " ").trim();

  // Upper case; apostrophes removed; other non-letters become spaces;
  // titles dropped as whole words; words sorted.
  function nameWords(value) {
    const cleaned = lettersOnly(text(value).toUpperCase().replace(/'/g, ""));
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
    const email = text(value).trim().toLowerCase();
    if (!/^[^@ ]+@[^@ ]+[.][^@ ]+$/.test(email)) return null;
    const placeholder = new RegExp(`(^|[^a-z])(${PLACEHOLDER_EMAIL_WORDS.join("|")})([^a-z]|$)`);
    return placeholder.test(email) ? null : email;
  }

  function normPan(value) {
    const pan = text(value).trim().toUpperCase();
    return /^[A-Z]{5}[0-9]{4}[A-Z]$/.test(pan) ? pan : null;
  }

  function normPin(value) {
    const pin = text(value).trim();
    return /^[1-9][0-9]{5}$/.test(pin) ? pin : null;
  }

  function normSpec(value) {
    return lettersOnly(text(value).toUpperCase());
  }

  function normId(value) {
    const id = text(value).trim();
    return EMPTY_IDS.includes(id.toUpperCase()) ? null : id;
  }

  const api = {
    DUPLICATE_THRESHOLDS, TITLES, EMPTY_IDS, PLACEHOLDER_EMAIL_WORDS, limit, thresholdRows,
    nameWords, normName, normMobile, normEmail, normPan, normPin, normSpec, normId,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfileDuplicates = api;
})(typeof window !== "undefined" ? window : globalThis);
