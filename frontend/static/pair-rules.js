/*
 * Sample Pair Manager: compares the two members of a pair, value by value.
 *
 * Results: exact, similar, conflict, different, none (= not evidence).
 * The rules are section 4 of docs/design-pair-review.md. All word lists and
 * placeholder values are the constants below; edit them here only.
 *
 * Swapping the two members gives the same result. Values are only read.
 * Runs in the browser and in Node. No storage, no network.
 */
(function (root) {
  "use strict";

  // Values that look filled in but say nothing. Two equal placeholders are still not evidence.
  // These lists can be edited: the help dialog shows them as they are here.
  const PLACEHOLDERS = {
    name: ["NA", "UNKNOWN", "TEST"],                                       // when every word is one of these
    dob: ["1900-01-01", "1901-01-01", "1970-01-01", "9999-12-31"],         // however the date is written
    postal: ["000000", "999999", "111111"],
    gender: ["0", "U", "UNKNOWN", "NA"],
    phone: ["0000000000", "9999999999", "1234567890", "0123456789", "123456789"],
    aadhaar: ["123456789012"],
    email: ["ABC@ABC.COM"],
    any: ["NA", "N/A", "NULL", "NONE", "UNKNOWN", "-", "."]
  };
  // An email is a placeholder by the part before the @, or by its domain.
  const PLACEHOLDER_EMAILS = { names: ["NA", "TEST", "NOEMAIL"], domains: ["EXAMPLE.COM", "EXAMPLE.ORG", "EXAMPLE.NET", "EXAMPLE.IN"] };
  // Placeholders with too many forms to list. Tested on the number without spaces and signs.
  const PLACEHOLDER_SHAPES = [
    { role: "phone", text: "one digit repeated", test: /^(\d)\1{9}$/ },
    { role: "phone", text: "fewer than 10 digits", test: /^\d{1,9}$/ },
    { role: "aadhaar", text: "one digit repeated", test: /^(\d)\1{11}$/ },
    { role: "pan", text: "all letters the same", test: /^([A-Z])\1{4}[0-9]{4}\1$/ },
    { role: "pan", text: "digits 0000", test: /^[A-Z]{5}0000[A-Z]$/ },
    { role: "passport", text: "only zeros", test: /^[A-Z]0{7}$/ },
    { role: "licence", text: "only zeros", test: /^[A-Z]{2}0{13}$/ },
    { role: "voter", text: "only zeros", test: /^[A-Z]{3}0{7}$/ }
  ];

  // The name word lists. Add a word or a row; nothing else has to change.
  const NAME_RULES = {
    titles: ["MR", "MRS", "MS", "SMT", "SHRI", "SH", "KUMARI", "DR"],   // left out; KUMARI only at the front of a name
    tags: ["STAFF", "STF", "HUF", "CODE"],                              // left out and noted; CODE also takes the number after it
    relations: ["S/O", "D/O", "W/O", "C/O"],                            // left out together with all the text after them
    variants: [                                                         // each row is one name
      ["MOHD", "MD", "MOHAMMAD", "MOHAMMED", "MUHAMMAD"],
      ["GH", "GHULAM"],
      ["SK", "SHAIKH", "SHEIKH"],
      ["BHAT", "BHATT", "BUTT"],
      ["KR", "KUMAR"]
    ],
    optional: ["DEVI", "KUMARI"]                                        // may be missing on one side, unless it is the first word
  };

  // What a column holds, from its SEGMENT|field name. The first match counts.
  const ROLE_WORDS = [
    ["place", /CITY|DISTRICT|STATE/], ["name", /NAME/], ["pan", /\bPAN\b|PANNO/], ["passport", /PASSPORT/],
    ["aadhaar", /AA?DHAA?R|(^|[^A-Z])UID(AI)?([^A-Z]|NO|NUM|$)/], ["licence", /DRIVING|LICEN[CS]E|(^|[^A-Z])DL([^A-Z]|NO|NUM|$)/],
    ["voter", /VOTER|(^|[^A-Z])EPIC/],
    ["dob", /DOB|BIRTH/], ["gender", /GENDER|SEX/], ["phone", /PHONE|MOBILE|PHNUMBER/], ["email", /EMAIL/],
    ["postal", /POSTAL|ZIP|PINCODE/], ["address", /ADDRESS\d|ADDRLINE/],
    ["kyc", /KYC/]                       // an ID of any kind: the shape of the number says which
  ];
  const VALID = {
    pan: /^[A-Z]{5}[0-9]{4}[A-Z]$/, passport: /^[A-Z][0-9]{7}$/, phone: /^[6-9][0-9]{9}$/,
    aadhaar: /^[2-9][0-9]{11}$/,         // and the check digit, see isAadhaar
    licence: /^[A-Z]{2}[0-9]{13}$/, voter: /^[A-Z]{3}[0-9]{7}$/,
    email: /^[^@\s]+@[^@\s]+\.[^@\s]+$/
  };
  // The numbers given to one person. Two different valid ones are a conflict.
  const ID_WORD = { pan: "PAN", aadhaar: "Aadhaar", passport: "passport", licence: "driving licence", voter: "voter ID" };
  // Two name words are similar from this Jaro-Winkler similarity on. Words under minLetters must be equal
  // or listed as variants, because one letter weighs too much in them: RAJ and RAJA reach 0.94.
  const SIMILAR_WORDS = { atLeast: 0.90, minLetters: 5 };
  // Real names that look alike. Two words in one row are different names, whatever their similarity. Add rows or words here.
  const KNOWN_DIFFERENT_NAMES = [
    ["RAMESH", "RAJESH", "RAKESH", "MAHESH", "NARESH", "SURESH", "DINESH", "MUKESH", "RITESH", "HITESH"],
    ["SUNIL", "SUSHIL"],
    ["ANITA", "ANIKA", "ANKITA"],
    ["SUDESH", "SURESH"],
    ["VINOD", "VIJAY"],
    ["PRIYA", "PRIYANKA"]
  ];
  // Real names of 2 or 3 letters (and short surnames, which can stand first). They are never read as initials,
  // and they count as a full first name. Every other word of 2 or 3 letters could be initials: RK. Add names here.
  const SHORT_REAL_NAMES = [
    "OM", "JAI", "RAM", "RAJ", "ANU", "SAI", "DEV",
    "ADI", "ALI", "AVI", "BAL", "EVA", "GUL", "HEM", "IRA", "JAY", "JOY", "LAL", "PAL", "RIA", "ROY", "RUP", "SAM", "TEJ", "UMA", "VED", "VIR", "ZIA",
    "DAS", "DEY", "JHA", "RAO", "SEN"
  ];
  const SAME_SOUND = [[/X/g, "KSH"]]; // read alike before measuring: LAXMI and LAKSHMI
  const ADDRESS_MIN_SHARED = 0.6;     // part of the words that must be the same
  const MARK_MIN_SHARED = 0.5;        // mark characters only when at least half of them agree
  const NOT_WORD = /[^\p{L}\p{M}\p{N}]+/u;

  function roleOf(column) {
    const found = ROLE_WORDS.find((r) => r[1].test(String(column).toUpperCase()));
    return found ? found[0] : "other";
  }

  const clean = (v) => String(v == null ? "" : v).trim().replace(/\s+/g, " ").toUpperCase();
  const wordsOf = (text) => text.split(NOT_WORD).filter(Boolean);
  const lastTen = (text) => text.replace(/\D/g, "").slice(-10);

  const idText = (text) => text.replace(/[^A-Z0-9]/g, "");

  // The last digit of an Aadhaar number checks the others (Verhoeff): one wrong digit, or two digits swapped, is found.
  const TIMES = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6], [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1], [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4], [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]
  ];
  const TURN = [1, 5, 7, 6, 2, 8, 3, 0, 9, 4];
  function isAadhaar(number) {
    const turned = (digit, times) => { let d = digit; for (let i = 0; i < times; i++) d = TURN[d]; return d; };
    return VALID.aadhaar.test(number) && [...number].reverse().reduce((check, digit, at) => TIMES[check][turned(+digit, at % 8)], 0) === 0;
  }
  const isValidId = (role, number) => (role === "aadhaar" ? isAadhaar(number) : VALID[role].test(number));

  // What a KYC column holds, from the shape of one value, or "".
  const kindOfId = (value) => Object.keys(ID_WORD).find((role) => (role === "aadhaar" ? /^[0-9]{12}$/ : VALID[role]).test(idText(clean(value)))) || "";

  // An Aadhaar number is shown with its last four digits only. The length stays the same.
  function masked(role, value) {
    const text = String(value == null ? "" : value);
    if (role !== "aadhaar" && !(role === "kyc" && kindOfId(text) === "aadhaar")) return text;
    let left = text.replace(/[^0-9]/g, "").length;
    return text.replace(/[0-9]/g, (digit) => (left-- > 4 ? "X" : digit));
  }

  // YYYY-MM-DD, or null when it is not a real date. Day comes before month in 12/04/1988.
  function isoDate(text) {
    const t = text.replace(/[ T]\d{1,2}:\d{2}.*$/, "");
    let m = /^(\d{4})([-\/.]?)(\d{2})\2(\d{2})$/.exec(t), y, mo, d;
    if (m) [y, mo, d] = [m[1], m[3], m[4]];
    else if ((m = /^(\d{1,2})[-\/.](\d{1,2})[-\/.](\d{4})$/.exec(t))) [y, mo, d] = [m[3], m[2].padStart(2, "0"), m[1].padStart(2, "0")];
    else return null;
    const days = [31, +y % 4 === 0 && (+y % 100 !== 0 || +y % 400 === 0) ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][+mo - 1];
    return days && +d >= 1 && +d <= days ? [y, mo, d].join("-") : null;
  }

  function isPlaceholder(role, text) {
    let v = text;
    if (role === "phone") v = lastTen(text);
    else if (role === "dob") v = isoDate(text) || text;
    else if (role === "postal" && /^\d+$/.test(text)) v = text.padStart(6, "0");      // 000000 kept as the number 0
    else if (ID_WORD[role]) v = idText(text);
    else if (role === "email") {
      const [name, domain] = text.split("@");
      if (domain && (PLACEHOLDER_EMAILS.names.includes(name) || PLACEHOLDER_EMAILS.domains.some((d) => domain === d || domain.endsWith("." + d)))) return true;
    } else if (role === "name") {
      const words = wordsOf(text);
      if (words.length && words.every((w) => PLACEHOLDERS.name.includes(w))) return true;
    }
    return (PLACEHOLDERS[role] || []).includes(v) || PLACEHOLDERS.any.includes(text) ||
      PLACEHOLDER_SHAPES.some((shape) => shape.role === role && shape.test.test(v));
  }

  // ---------------------------------------------------------------- names

  // The words of a name that count, and what was left out.
  function nameParts(value) {
    let text = clean(value), cut = -1, relation = "";
    for (const r of NAME_RULES.relations) {                                          // also S / O and S/O.
      const at = text.search(new RegExp("(?<![\\p{L}\\p{N}])" + r.split("/").join("\\s*/\\s*"), "u"));
      if (at >= 0 && (cut < 0 || at < cut)) { cut = at; relation = r; }
    }
    if (cut >= 0) text = text.slice(0, cut);
    const all = wordsOf(text), words = [], tags = [];
    for (let i = 0; i < all.length; i++) {
      let w = all[i];
      if (NAME_RULES.tags.includes(w)) {
        if (w === "CODE" && /^\d+$/.test(all[i + 1] || "")) w += " " + all[++i];
        tags.push(w);
        continue;
      }
      // A word in both lists (KUMARI) is a title only in front of the name.
      const keep = NAME_RULES.optional.includes(w) && (words.length > 0 || i === all.length - 1);
      if (keep || !NAME_RULES.titles.includes(w)) words.push(w);
    }
    if (relation) tags.push(relation + " part");
    return { words, tags };
  }

  // Jaro-Winkler: 1 is the same word, 0 has nothing in common. Equal first letters (up to 4) count extra.
  function wordSimilarity(x, y) {
    const [a, b] = [x, y].map((w) => SAME_SOUND.reduce((t, [from, to]) => t.replace(from, to), w))
      .sort((p, q) => p.length - q.length || (p < q ? -1 : 1));                       // the same result both ways
    const reach = Math.max(0, Math.floor(b.length / 2) - 1), taken = [], one = [], two = [];
    for (let i = 0; i < a.length; i++)
      for (let j = Math.max(0, i - reach); j <= Math.min(b.length - 1, i + reach); j++)
        if (!taken[j] && a[i] === b[j]) { taken[j] = true; one.push(a[i]); break; }
    if (!one.length) return 0;
    for (let j = 0; j < b.length; j++) if (taken[j]) two.push(b[j]);
    const n = one.length, swaps = one.filter((c, i) => c !== two[i]).length / 2;
    const jaro = (n / a.length + n / b.length + (n - swaps) / n) / 3;
    let start = 0;
    while (start < 4 && start < a.length && a[start] === b[start]) start++;
    return jaro + start * 0.1 * (1 - jaro);
  }
  const inOneRow = (rows, a, b) => a !== b && rows.some((row) => row.includes(a) && row.includes(b));
  const similarWords = (a, b) => Math.min(a.length, b.length) >= SIMILAR_WORDS.minLetters &&
    !inOneRow(KNOWN_DIFFERENT_NAMES, a, b) && wordSimilarity(a, b) >= SIMILAR_WORDS.atLeast;

  const optionalWord = (w) => NAME_RULES.optional.includes(w);
  // In DEVI PRASAD, DEVI is the first name and counts.
  const isOptional = (w, position) => position > 0 && optionalWord(w);

  const WORD_KINDS = [                                                                // strongest first
    ["same", (a, b) => a === b],
    ["variant", (a, b) => inOneRow(NAME_RULES.variants, a, b)],
    ["spelling", (a, b) => !optionalWord(a) && !optionalWord(b) && similarWords(a, b)],
    ["initial", (a, b) => a.length !== b.length && (a.length === 1 || b.length === 1) && a[0] === b[0]]
  ];
  const wordFits = (a, b) => WORD_KINDS.some((k) => k[1](a, b));

  // Pairs up the words: [word 1, word 2, kind]. A word without a partner has "" on the other side.
  // The most similar words are paired first, then those nearest to the front. Ties are settled without looking at the side.
  function alignNames(a, b) {
    const got = a.map(() => null), free = b.map(() => true);
    for (const [kind, fits] of WORD_KINDS) {
      const pairs = [];
      a.forEach((w, i) => b.forEach((v, j) => { if (!got[i] && free[j] && fits(w, v)) pairs.push([i, j, kind === "spelling" ? wordSimilarity(w, v) : 0]); }));
      pairs.sort((p, q) => q[2] - p[2] || (p[0] + p[1]) - (q[0] + q[1]) || Math.abs(p[0] - p[1]) - Math.abs(q[0] - q[1]) || p[0] - q[0]);
      for (const [i, j] of pairs) if (!got[i] && free[j]) { got[i] = [a[i], b[j], kind]; free[j] = false; }
    }
    if (!got[0] && free[0]) { got[0] = [a[0], b[0], "different"]; free[0] = false; }
    const alone = (w, i) => (isOptional(w, i) ? "optional" : "only");
    return got.map((g, i) => g || [a[i], "", alone(a[i], i)])
      .concat(b.map((w, j) => (free[j] ? ["", w, alone(w, j)] : null)).filter(Boolean));
  }

  const coreWords = (words) => words.filter((w, i) => !isOptional(w, i));
  // Whether two lists of words are compatible, and how, or null. The rule is above compatibleNames.
  function wordsCompatible(x, y) {
    const [a, b] = [x, y].map(coreWords).sort((p, q) => p.length - q.length);
    if (a.length < 2) return null;
    const kindOf = (p, q) => (WORD_KINDS.find((k) => k[0] !== "spelling" && k[1](p, q)) || [""])[0];
    const last = [a[a.length - 1], b[b.length - 1]];
    if (last.some((w) => w.length < 2) || !kindOf(...last)) return null;
    let at = 0, initials = false;
    for (let i = 0; i < a.length - 1; i++, at++) {
      while (i > 0 && at < b.length - 1 && !kindOf(a[i], b[at])) at++;
      const kind = at < b.length - 1 ? kindOf(a[i], b[at]) : "";
      if (!kind) return null;
      if (kind === "initial") initials = true;
    }
    return { initials, absent: a.length < b.length };
  }

  // Initials written together: RK in RK SHARMA is read as R K beside RAVI KUMAR SHARMA.
  const couldBeInitials = (w) => /^[A-Z]{2,3}$/.test(w) && !SHORT_REAL_NAMES.includes(w);
  const isVariant = (w) => NAME_RULES.variants.some((row) => row.includes(w));
  // The words with such initials split, or null. Every letter must fit a given name of the other member, in order.
  function splitInitials(words, other) {
    const given = coreWords(other).slice(0, -1), surname = words.lastIndexOf(coreWords(words).pop());
    if (given.some((w) => couldBeInitials(w) && !isVariant(w))) return null;          // RK and RS KUMAR: R is not RS
    const whole = (w) => given.some((g) => g === w || inOneRow(NAME_RULES.variants, g, w));
    const split = words.flatMap((w, i) => (i < surname && couldBeInitials(w) && !whole(w) ? w.split("") : [w]));
    const fits = split.length > words.length && coreWords(split).length <= given.length + 1 && wordsCompatible(split, other);
    return fits ? split : null;
  }
  // Only the name with fewer words can be split, so never both.
  function readInitials(a, b) {
    const one = splitInitials(a, b), two = one ? null : splitInitials(b, a);
    return { a: one || a, b: two || b, joined: Boolean(one || two) };
  }

  // Compatible names: the same surname, and the given names in the same order, where one side may hold an initial
  // or leave a middle name out. Says how ("initials", "middle name absent"), or "" when they are not compatible.
  // The first names must belong together, and a surname of one letter is not enough. Optional words do not count.
  function compatibleNames(x, y) {
    const { a, b, joined } = readInitials(nameParts(x).words, nameParts(y).words), how = wordsCompatible(a, b);
    return how ? [(how.initials || joined) && "initials", how.absent && "middle name absent"].filter(Boolean).join(", ") : "";
  }

  function compareNames(x, y) {
    const a = nameParts(x), b = nameParts(y), same = x === y;
    const tags = [...new Set(a.tags.concat(b.tags))];
    const huf = a.tags.includes("HUF") !== b.tags.includes("HUF");
    const left = tags.length && !same ? tags.join(", ") + " left out" : "";
    if (!a.words.length || !b.words.length) return { state: "none", note: "no name words", huf };

    if (a.words.join(" ") === b.words.join(" ")) return { state: left ? "similar" : "exact", note: left, huf, fits: true, align: alignNames(a.words, b.words), tags };

    const read = readInitials(a.words, b.words);
    const align = alignNames(read.a, read.b).map((w) => (read.joined && w[2] === "same" && w[0].length === 1 ? [w[0], w[1], "initial"] : w));
    const has = (kind) => align.some((w) => w[2] === kind);
    const shorter = Math.min(coreWords(read.a).length, coreWords(read.b).length);
    const hits = align.filter((w) => !["only", "optional", "different"].includes(w[2])).length;
    const nothingLeft = !has("only") && (has("same") || has("variant"));              // ANITA DEVI and ANITA
    const enough = hits >= 2 && hits >= shorter && (shorter > 1 || !has("only"));
    if (!has("different") && (enough || nothingLeft)) {
      const optional = align.filter((w) => w[2] === "optional").map((w) => w[0] || w[1]);
      const notes = [has("variant") && "spelling variant", has("initial") && "initials match", has("spelling") && "similar spelling",
        has("only") && "one name is shorter", optional.length && optional.join(", ") + " optional"].filter(Boolean);
      return { state: "similar", note: [notes.slice(0, 2).join(", ") || "word order differs", left].filter(Boolean).join("; "), huf, fits: true, align, tags };
    }
    const [p, q] = [a.words[0], b.words[0]];
    const firstDiffers = ![p, q].some(couldBeInitials) && !wordFits(p, q) && !b.words.includes(p) && !a.words.includes(q);
    return { state: "different", note: firstDiffers ? "different first name" : "different name", huf, firstDiffers, align, tags };
  }

  // ---------------------------------------------------------------- any value

  function sharedWords(a, b) {
    const left = b.slice();
    return a.filter((w) => { const at = left.indexOf(w); if (at >= 0) left.splice(at, 1); return at >= 0; }).length;
  }

  function judge(role, a, b) {
    const is = (state, note) => ({ state, note: note || "" });
    if (!a && !b) return is("none", "both blank");
    if (!a || !b) return is("none", "only member " + (a ? 1 : 2) + " has it");
    const pa = isPlaceholder(role, a), pb = isPlaceholder(role, b);
    if (pa || pb) return is("none", pa && pb ? "placeholder" : "placeholder in member " + (pa ? 1 : 2));
    if (role === "name") return compareNames(a, b);
    if (role === "kyc") return is("none", kindOfId(a) && kindOfId(b) ? "different kinds of ID" : "not a known ID number");
    if (ID_WORD[role]) {
      const x = idText(a), y = idText(b);
      if (!isValidId(role, x) || !isValidId(role, y)) return is("none", "not a valid " + ID_WORD[role]);
      return x === y ? is("exact") : is("conflict", "both valid");
    }
    if (role === "phone") {
      const x = lastTen(a), y = lastTen(b);
      if (!VALID.phone.test(x) || !VALID.phone.test(y)) return is("none", "not a valid mobile");
      if (x !== y) return is("different");
      return a === b ? is("exact") : is("similar", "same last 10 digits");
    }
    if (role === "dob") {
      const x = isoDate(a), y = isoDate(b);
      if (!x || !y) return is("none", "not a valid date");
      if (x === y) return a === b ? is("exact") : is("similar", "same date, written differently");
      const [p, q] = [x.split("-"), y.split("-")];
      return p[0] === q[0] && p[1] === q[2] && p[2] === q[1] ? is("similar", "day and month swapped") : is("conflict", "both valid");
    }
    // Half of all people share a gender: only a difference says something.
    if (role === "gender") return a === b ? is("none", "the same, but not an identifier") : is("conflict");
    if (role === "email" && !(VALID.email.test(a) && VALID.email.test(b))) return is("none", "not a valid email");
    if (a === b) return is("exact");
    if (role === "address") {
      const x = wordsOf(a), y = wordsOf(b), n = sharedWords(x, y);
      if (n && n / Math.max(x.length, y.length) >= ADDRESS_MIN_SHARED) return is("similar", n + " words shared");
    }
    return is("different");
  }

  // { state, note } and, for names, huf (on one side only), fits, firstDiffers, align and tags.
  function compareValues(role, x, y) {
    return Object.assign({ huf: false, fits: false, firstDiffers: false }, judge(role, clean(x), clean(y)));
  }

  // One result for each attribute column. `columns` are the names, `pair` comes from the reader.
  // The role of a KYC column is the kind of ID, when both values are of one kind.
  function comparePair(columns, pair) {
    const [one, two] = pair.members;
    return columns.map((column, i) => {
      const named = roleOf(column), kinds = named === "kyc" ? [kindOfId(one.values[i]), kindOfId(two.values[i])] : [];
      const role = kinds[0] && kinds[0] === kinds[1] ? kinds[0] : named;
      return Object.assign({ column, role }, compareValues(role, one.values[i], two.values[i]));
    });
  }

  // ---------------------------------------------------------------- difference marks

  const upper = (text) => text.split("").map((c) => c.toUpperCase());

  // Longest common run of characters, in order. Gives the characters to keep unmarked on each side.
  function commonCharacters(a, b) {
    const A = upper(a), B = upper(b), n = A.length, m = B.length;
    const best = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--)
      best[i][j] = A[i] === B[j] ? best[i + 1][j + 1] + 1 : Math.max(best[i + 1][j], best[i][j + 1]);
    const one = [], two = [];
    for (let i = 0, j = 0; i < n && j < m;) {
      if (A[i] === B[j]) { one[i++] = true; two[j++] = true; }
      else if (best[i + 1][j] >= best[i][j + 1]) i++;
      else j++;
    }
    return { one, two, shared: 2 * best[0][0] / (n + m || 1) };
  }

  // IDs, dates and phones: position by position, counted from the end.
  function samePlaces(a, b) {
    const A = upper(a), B = upper(b), off = B.length - A.length, one = [], two = [];
    let hits = 0;
    A.forEach((c, i) => { if (c === B[i + off]) { one[i] = two[i + off] = true; hits++; } });
    return { one, two, shared: hits / Math.max(A.length, B.length, 1) };
  }

  // [[text, marked], ...]; joined together it is always the value itself.
  function parts(text, keep) {
    const out = [];
    for (let i = 0; i < text.length; i++) {
      const marked = !keep[i], last = out[out.length - 1];
      if (last && last[1] === marked) last[0] += text[i];
      else out.push([text[i], marked]);
    }
    return out;
  }
  const plain = (text) => (text ? [[text, false]] : []);

  function nameMarks(align, text, side) {
    const left = align.filter((g) => g[side]);
    return text.split(/([^\p{L}\p{M}\p{N}]+)/u).filter(Boolean).flatMap((word) => {
      const at = left.findIndex((g) => g[side] === word.toUpperCase());
      if (at < 0) return plain(word);                                                 // spaces, titles, tags
      const g = left.splice(at, 1)[0], other = g[1 - side], kind = g[2];
      if (kind === "only" || kind === "different") return [[word, true]];
      if (kind === "initial") return word.length === 1 ? plain(word) : [[word[0], false], [word.slice(1), true]];
      if (kind === "variant" || kind === "spelling") {
        const c = commonCharacters(word, other);
        return c.shared < MARK_MIN_SHARED ? [[word, true]] : parts(word, c.one);
      }
      return plain(word);                                                             // same, optional
    });
  }

  // The parts to mark in both values, for the result of compareValues.
  function differenceMarks(result, role, x, y) {
    const a = String(x == null ? "" : x), b = String(y == null ? "" : y);
    if (result.state === "exact" || result.state === "none") return [plain(a), plain(b)];
    if (role === "name" && result.align) return [nameMarks(result.align, a, 0), nameMarks(result.align, b, 1)];
    const c = ID_WORD[role] || role === "dob" || role === "phone" ? samePlaces(a, b) : commonCharacters(a, b);
    return c.shared < MARK_MIN_SHARED ? [plain(a), plain(b)] : [parts(a, c.one), parts(b, c.two)];
  }

  const holdsPlaceholder = (role, value) => isPlaceholder(role, clean(value));

  // The same parts, with every Aadhaar number masked.
  function maskedMarks(marks, role, value) {
    const text = masked(role, value);
    let at = 0;
    return marks.map(([part, marked]) => [text.slice(at, at += part.length), marked]);
  }

  // ---------------------------------------------------------------- bulk rules

  /*
   * A rule: { conditions, value }. value is yes, no or maybe; all conditions must hold.
   * A condition: { column, test } for the result of a column, by its place in the file,
   * or { column: "score", test, value } for a score limit.
   */
  const RULE_TESTS = {
    same: ["is the same or similar", ["exact", "similar"]],
    exact: ["is exactly the same", ["exact"]],
    similar: ["is similar", ["similar"]],
    conflict: ["is a conflict", ["conflict"]],
    different: ["is different or a conflict", ["different", "conflict"]],
    none: ["is not evidence", ["none"]]
  };
  const SCORE_TESTS = {
    min: ["at least", (score, limit) => score >= limit],
    max: ["at most", (score, limit) => score <= limit]
  };
  const MAX_CONDITIONS = 4;
  // Offered on the Rules screen, where their columns are in the file. "name" stands for every name column.
  const STARTER_RULES = [
    ["Different valid PANs", "no", [["pan", "conflict"]]],
    ["Same PAN and same name", "yes", [["pan", "exact"], ["name", "same"]]],
    ["Different birth dates, no PAN to compare", "no", [["dob", "conflict"], ["pan", "none"]]],
    ["High score and same PAN", "yes", [["score", "min", 17], ["pan", "exact"]]]
  ];

  // item: { score: a number or null, results: from comparePair }.
  function conditionHolds({ column, test, value }, item) {
    if (column === "score") {
      return Boolean(SCORE_TESTS[test]) && Number.isFinite(value) && item.score !== null && SCORE_TESTS[test][1](item.score, value);
    }
    const result = item.results[column];
    return Boolean(result && RULE_TESTS[test]) && RULE_TESTS[test][1].includes(result.state);
  }
  const ruleMatches = (rule, item) => rule.conditions.length > 0 && rule.conditions.every((c) => conditionHolds(c, item));
  const usesScore = (rule) => rule.conditions.some((c) => c.column === "score");
  const ruleText = (rule, columns) => rule.conditions.map((c) =>
    (c.column === "score" ? `Score ${SCORE_TESTS[c.test][0]} ${c.value}` : `${columns[c.column]} ${RULE_TESTS[c.test][0]}`)).join(" and ");

  function starterRules(columns) {
    const roles = columns.map(roleOf), rules = [];
    for (const [name, value, wanted] of STARTER_RULES) {
      const conditions = wanted.map(([role, test, limit]) => {
        if (role === "score") return [{ column: "score", test, value: limit }];
        const found = roles.flatMap((r, column) => (r === role ? [{ column, test }] : []));
        return role === "name" ? found : found.slice(0, 1);
      });
      if (conditions.every((c) => c.length) && conditions.flat().length <= MAX_CONDITIONS) rules.push({ name, value, conditions: conditions.flat() });
    }
    return rules;
  }

  const api = {
    PLACEHOLDERS, PLACEHOLDER_EMAILS, PLACEHOLDER_SHAPES, holdsPlaceholder, NAME_RULES, SIMILAR_WORDS, KNOWN_DIFFERENT_NAMES, SHORT_REAL_NAMES, SAME_SOUND, ROLE_WORDS, VALID, ID_WORD, roleOf, isAadhaar, masked, maskedMarks, nameParts, wordSimilarity, compatibleNames, compareValues, comparePair, differenceMarks,
    RULE_TESTS, SCORE_TESTS, MAX_CONDITIONS, STARTER_RULES, ruleMatches, usesScore, ruleText, starterRules
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfilePairRules = api;
})(typeof self !== "undefined" ? self : this);
