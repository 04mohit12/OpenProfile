// Sample Pair Manager: the client profile. It holds the types of the columns of one client and the word lists the rules use.
// A profile is saved to a file and loaded from one, and never stored in the browser. It holds no values of a pair file.
// See docs/design-pair-review.md, section 4.
(function (root) {
  "use strict";
  const types = typeof module !== "undefined" && module.exports ? require("./pair-fields.js") : root.OpenProfilePairFields;

  const FORMAT = "openprofile-pair-profile", VERSION = 1;
  const LIMITS = { file: 1024 * 1024, list: 5000, columns: 1000, text: 80, column: 200, note: 200 };

  /*
   * The word lists of the default profile. pair-rules.js works with these until another profile is loaded.
   * All words are in upper case.
   */
  const WORDS = {
    // Values that look filled in but say nothing. Two equal placeholders are still not evidence.
    placeholders: {
      name: ["NA", "UNKNOWN", "TEST"],                                      // when every word is one of these
      dob: ["1900-01-01", "1901-01-01", "1970-01-01", "9999-12-31"],        // however the date is written
      postal: ["000000", "999999", "111111"],
      gender: ["0", "U", "UNKNOWN", "NA"],
      phone: ["0000000000", "9999999999", "1234567890", "0123456789", "123456789", "9876543210"],
      aadhaar: ["123456789012"],
      pan: ["ABCDE1234F"],                                                  // the example on every form
      passport: [],
      licence: [],
      voter: [],
      email: ["ABC@ABC.COM"],
      any: ["NA", "N/A", "NULL", "NONE", "UNKNOWN", "-", "."]
    },
    // An email is a placeholder by the part before the @, or by its domain.
    placeholderEmails: { names: ["NA", "TEST", "NOEMAIL"], domains: ["EXAMPLE.COM", "EXAMPLE.ORG", "EXAMPLE.NET", "EXAMPLE.IN"] },
    names: {
      titles: ["MR", "MRS", "MS", "SMT", "SHRI", "SH", "KUMARI", "DR"],     // left out; KUMARI only at the front of a name
      tags: ["STAFF", "STF", "HUF", "CODE"],                                // left out and noted
      numbered: ["CODE"],                                                   // the tags that also take the number after them
      phrases: [],                                                          // left out as whole phrases, when rule C6 is on
      relations: ["S/O", "D/O", "W/O", "H/O", "C/O"],                       // left out together with all the text after them
      variants: [                                                           // each row is one name
        ["MOHD", "MD", "MOHAMMAD", "MOHAMMED", "MUHAMMAD"],
        ["GH", "GHULAM"],
        ["SK", "SHAIKH", "SHEIKH"],
        ["BHAT", "BHATT", "BUTT"],
        ["KR", "KUMAR"]
      ],
      optional: ["DEVI", "KUMARI"]                                          // may be missing on one side, unless it is the first word
    },
    // Joint and spouse names: one name that may hold a second person. MDM matches such pairs by mistake.
    joint: {
      titles: ["MRS", "MR", "SMT"],                                         // between two names
      relations: ["W/O", "H/O"],                                            // the text after them is the husband or the wife
      joiners: ["AND", "&"],                                                // between two names
      alone: ["JT"],                                                        // joint, anywhere in a name
      // Without such a word, a second given name must follow a surname: RAVI SHARMA MEENA. These are the surnames known
      // for that; a word that stands twice in the name is one too. The words in others can be either, so they are neither.
      surnames: [
        "AGARWAL", "AGGARWAL", "AHMED", "ANSARI", "ARORA", "BANERJEE", "BHAT", "BHATIA", "BHATT", "BOSE", "BUTT", "CHATTERJEE", "CHAUDHARY", "CHAUHAN",
        "CHOPRA", "CHOUDHARY", "CHOWDHURY", "DAR", "DAS", "DESAI", "DESHMUKH", "DESHPANDE", "DEY", "DUBEY", "FERNANDES", "GANDHI", "GARG", "GHOSH",
        "GOEL", "GOYAL", "GUPTA", "IYENGAR", "IYER", "JADHAV", "JAIN", "JHA", "JOSHI", "KAPOOR", "KAUL", "KHAN", "KHANNA", "KULKARNI", "LONE",
        "MALHOTRA", "MALIK", "MEHTA", "MENON", "MISHRA", "MUKHERJEE", "NAIDU", "NAIR", "PANDEY", "PATEL", "PATIL", "PAWAR", "PILLAI", "QURESHI",
        "RAO", "RATHORE", "REDDY", "SAXENA", "SEN", "SETHI", "SHAH", "SHAIKH", "SHARMA", "SHINDE", "SHUKLA", "SIDDIQUI", "SINHA", "SRIVASTAVA",
        "TIWARI", "TRIVEDI", "TRIPATHI", "VARMA", "VERMA", "WANI", "YADAV"
      ],
      others: ["BAI", "BANO", "BEGUM", "BEN", "BHAI", "BIBI", "CHAND", "DEVI", "KAUR", "KHATUN", "KR", "KUMAR", "KUMARI", "LAL", "NATH", "PRASAD", "RAM", "SINGH"],
      note: "Apply False Positive Filter in MDM"                            // for the review report and the export
    },
    // Words or phrases that say a record of a person is something else, such as an internal account. For rule S1.
    wrongEntity: [],
    // Words that say nothing about which company it is. Rule G10 leaves them out before it asks whether two companies share a word.
    companyNoise: ["PVT", "PRIVATE", "LTD", "LIMITED", "LLP", "CO", "COMPANY", "CORP", "CORPORATION", "INC", "INDIA", "ENTERPRISE", "ENTERPRISES", "M/S", "&", "AND", "THE"],
    // Real names that look alike. Two words in one row are different names, whatever their similarity.
    differentNames: [
      ["RAMESH", "RAJESH", "RAKESH", "MAHESH", "NARESH", "SURESH", "DINESH", "MUKESH", "RITESH", "HITESH"],
      ["SUNIL", "SUSHIL"],
      ["ANITA", "ANIKA", "ANKITA"],
      ["SUDESH", "SURESH"],
      ["VINOD", "VIJAY"],
      ["PRIYA", "PRIYANKA"]
    ],
    // Real names of 2 or 3 letters (and short surnames, which can stand first). They are never read as initials,
    // and they count as a full first name. Every other word of 2 or 3 letters could be initials: RK.
    shortNames: [
      "OM", "JAI", "RAM", "RAJ", "ANU", "SAI", "DEV",
      "ADI", "ALI", "AVI", "BAL", "EVA", "GUL", "HEM", "IRA", "JAY", "JOY", "LAL", "PAL", "RIA", "ROY", "RUP", "SAM", "TEJ", "UMA", "VED", "VIR", "ZIA",
      "DAS", "DEY", "JHA", "RAO", "SEN"
    ]
  };

  // ---------------------------------------------------------------- reading

  const copy = (value) => JSON.parse(JSON.stringify(value));
  const defaultProfile = () => ({ name: "Default", entity: "person", fields: {}, words: copy(WORDS), rules: { off: [] } });

  // For the person who opens the file: the text says what is wrong and where.
  const problem = (text) => Object.assign(new Error(text), { name: "PairProfileError" });
  const isObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
  const has = (object, key) => Object.prototype.hasOwnProperty.call(object, key);
  const clean = (text) => text.trim().replace(/\s+/g, " ").toUpperCase();
  const digits = (text) => text.replace(/\D/g, "").slice(-10);
  const plainId = (text) => text.replace(/[^A-Z0-9]/g, "");

  function known(object, keys, where) {
    if (!isObject(object)) throw problem(`${where} must be a group of settings.`);
    const other = Object.keys(object).find((key) => !keys.includes(key));
    if (other !== undefined) throw problem(`${where} has a setting that is not known: ${other.slice(0, LIMITS.text)}.`);
  }

  // What one entry of a list may be: how it is read, a test for it, and that in words.
  const WORD = [clean, /^[\p{L}\p{M}\p{N}]+$/u, "one word"];
  const ID = [(text) => plainId(clean(text)), /^[A-Z0-9]+$/, "a number"];
  const PHRASE = [clean, /[\p{L}\p{N}]/u, "a word or phrase"], RULE = /^[A-Z]{1,6} ?\d{1,3}$/;
  const ENTRY = {
    "names.phrases": PHRASE, "wrongEntity": PHRASE, "companyNoise": [clean, /^&$|[\p{L}\p{N}]/u, "a word or phrase, or &"],
    "placeholders.dob": [clean, /^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/, "a date such as 1900-01-31"],
    "placeholders.postal": [clean, /./, "a value"],
    "placeholders.gender": [clean, /./, "a value"],
    "placeholders.phone": [digits, /./, "a number"],
    "placeholders.aadhaar": ID, "placeholders.pan": ID, "placeholders.passport": ID, "placeholders.licence": ID, "placeholders.voter": ID,
    "placeholders.email": [clean, /^[^@\s]+@[^@\s]+$/, "an email address"],
    "placeholders.any": [clean, /./, "a value"],
    "placeholderEmails.names": [clean, /^[^@\s]+$/, "the part before the @"],
    "placeholderEmails.domains": [clean, /^[^@\s.]+(\.[^@\s.]+)+$/, "a domain such as EXAMPLE.COM"],
    "names.relations": [(text) => clean(text).replace(/\s/g, ""), /^\p{L}+(\/\p{L}+)+$/u, "letters with a slash, such as S/O"],
    "joint.relations": [(text) => clean(text).replace(/\s/g, ""), /^\p{L}+(\/\p{L}+)+$/u, "letters with a slash, such as W/O"],
    "joint.joiners": [clean, /^([\p{L}\p{M}\p{N}]+|&)$/u, "one word, or &"],
    "rules.off": [clean, RULE, "the ID of a rule, such as SOP 8"], "rules.on": [clean, RULE, "the ID of a rule, such as P4"]
  };

  function readList(list, where) {
    const [tidy, test, words] = ENTRY[where] || WORD;
    if (!Array.isArray(list) || list.length > LIMITS.list) throw problem(`${where} must be a list with at most ${LIMITS.list} entries.`);
    return [...new Set(list.map((entry, i) => {
      const text = typeof entry === "string" && entry.length <= LIMITS.text ? tidy(entry) : "";
      if (!test.test(text)) throw problem(`${where}: entry ${i + 1} must be ${words}.`);
      return text;
    }))];
  }
  // Rows of words, such as the spellings of one name.
  function readRows(rows, where) {
    if (!Array.isArray(rows) || rows.length > LIMITS.list) throw problem(`${where} must be a list with at most ${LIMITS.list} rows.`);
    return rows.map((row, i) => {
      const words = readList(row, `${where} row ${i + 1}`);
      if (words.length < 2) throw problem(`${where}: row ${i + 1} must have two words or more.`);
      return words;
    });
  }

  // A list that the file leaves out keeps its default.
  function readWords(given, usual, where) {
    known(given, Object.keys(usual), where || "words");
    return Object.fromEntries(Object.entries(usual).map(([key, value]) => {
      const name = where ? `${where}.${key}` : key;
      if (!has(given, key)) return [key, copy(value)];
      if (isObject(value)) return [key, readWords(given[key], value, name)];
      if (typeof value === "string") return [key, readText(given[key], name, LIMITS.note)];
      return [key, Array.isArray(value[0]) ? readRows(given[key], name) : readList(given[key], name)];
    }));
  }
  function readText(text, where, most) {
    const tidy = typeof text === "string" ? text.replace(/[\s\p{Cc}]+/gu, " ").trim() : "";
    if (!tidy || tidy.length > most) throw problem(`${where} must be a text of at most ${most} characters.`);
    return tidy;
  }
  function readFields(given) {
    if (!isObject(given) || Object.keys(given).length > LIMITS.columns) throw problem(`fields must name at most ${LIMITS.columns} columns.`);
    return Object.fromEntries(Object.entries(given).map(([column, field], i) => {
      const where = `fields, column ${i + 1}`;
      if (!column.trim() || column.length > LIMITS.column) throw problem(`${where}: the name must have at most ${LIMITS.column} characters.`);
      known(field, ["type", "relative"], where);
      if (!types.isType(field.type)) throw problem(`${where}: this field type is not known.`);
      if (has(field, "relative") && typeof field.relative !== "boolean") throw problem(`${where}: relative must be true or false.`);
      return [column, { type: field.type, relative: field.relative === true }];
    }));
  }

  // The rules that are turned off, and the proposed rules that are turned on. pair-suggest.js knows which rules there are.
  const rulesOf = (off, on) => (on.length ? { off, on } : { off });
  function readRules(given) {
    known(given, ["off", "on"], "rules");
    return rulesOf(...["off", "on"].map((key) => (has(given, key) ? readList(given[key], `rules.${key}`) : [])));
  }
  // The profile in the text of a file. Throws PairProfileError; its message is for the user and holds no entry of the file.
  function read(text) {
    let given;
    try {
      given = JSON.parse(String(text).replace(/^\ufeff/, ""));
    } catch (error) {
      throw problem("It does not hold a client profile.");
    }
    if (!isObject(given) || given.format !== FORMAT) throw problem("It does not hold a client profile.");
    if (given.version !== VERSION) throw problem("It was saved by another version of this app.");
    known(given, ["format", "version", "name", "entity", "fields", "words", "rules"], "The profile");
    if (has(given, "entity") && !types.isEntity(given.entity)) throw problem(`entity must be one of ${Object.keys(types.ENTITIES).join(", ")}.`);
    const words = readWords(has(given, "words") ? given.words : {}, WORDS);
    const alone = words.names.numbered.find((word) => !words.names.tags.includes(word));
    if (alone !== undefined) throw problem("names.numbered: each word must be in names.tags too.");
    // entity: null when the file does not say what its pairs are about.
    return {
      name: readText(given.name, "name", LIMITS.text), entity: has(given, "entity") ? given.entity : null,
      fields: readFields(has(given, "fields") ? given.fields : {}), words, rules: readRules(has(given, "rules") ? given.rules : {})
    };
  }

  // ---------------------------------------------------------------- saving and using

  const write = (profile) => `${JSON.stringify({ format: FORMAT, version: VERSION, name: profile.name, entity: profile.entity || undefined, fields: profile.fields, words: profile.words, rules: profile.rules }, null, 2)}\n`;
  const fileName = (name) => `${name.toLowerCase().replace(/[^\p{L}\p{M}\p{N}]+/gu, "-").replace(/^-|-$/g, "") || "client"}.pair-profile.json`;

  // The columns of a file: the type the profile gives, or else what they hold now, or else the type their name suggests.
  const fieldsFor = (profile, columns, now) => types.fieldsOf(columns).map((field, i) =>
    (has(profile.fields, field.name) ? { name: field.name, ...profile.fields[field.name] } : now ? now[i] : field));
  // The profile with the types of these columns added.
  const withFields = (profile, fields) => ({
    ...profile, fields: Object.fromEntries(Object.entries(profile.fields).concat(fields.map(({ name, type, relative }) => [name, { type, relative }])))
  });

  const api = { FORMAT, VERSION, LIMITS, defaultProfile, read, readName: (text) => readText(text, "The name", LIMITS.text), write, fileName, fieldsFor, withFields, rulesOf };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfilePairProfile = api;
})(typeof self !== "undefined" ? self : this);
