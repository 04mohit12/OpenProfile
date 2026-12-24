// Sample Pair Manager: suggestions by fixed rules, and how often they agree with people.
// See docs/design-pair-review.md, sections 5 and 7. Everything runs in the browser: no AI service, no network.
(function (root) {
  "use strict";

  const KINDS = ["yes", "no", "maybe"], WORD = { yes: "Yes", no: "No", maybe: "Maybe" };
  const LEVELS = ["high", "medium", "low"], LEVEL_WORD = { high: "High", medium: "Medium", low: "Low" };
  const ID_ROLES = ["pan", "aadhaar", "passport", "licence", "voter"];
  const IDS_WORD = { aadhaar: "Aadhaar numbers", passport: "passports", licence: "driving licences", voter: "voter IDs" };
  const SHOWN = 6, SHOW_MORE = 25;                // pairs listed per confidence

  const types = typeof module !== "undefined" && module.exports ? require("./pair-fields.js") : root.OpenProfilePairFields;

  // ---- the evidence of a pair

  // One word for all columns of a role: a match in any of them counts, then a conflict in any.
  function roleState(results, role, isMatch) {
    const list = results.filter((r) => r.role === role);
    if (list.some(isMatch)) return "match";
    return list.some((r) => r.state === "conflict") ? "conflict" : "none";
  }

  // The name columns are compared as one name. Without a first name on both sides nothing can be said about it.
  function readName(rules, fields, members) {
    const { picked, names: [one, two], complete } = rules.personNames(fields, members);
    const missing = { missing: true, huf: false, fits: false, firstDiffers: false, apart: false, sure: "", weak: "", compatible: "" };
    if (picked[0] === undefined) return missing;
    const found = rules.compareValues("name", one, two);
    if (found.state === "none" || !complete) return { ...missing, huf: found.huf };
    // A company has no first name. Its names are clearly different when they share no word.
    const company = fields[picked[0]].type === "org_name", apart = company ? !found.fits && rules.companiesApart(one, two) : found.firstDiffers;
    return { missing: false, huf: found.huf, fits: found.fits, firstDiffers: found.firstDiffers, apart, sure: found.fits ? sureness(found.align || []) : "",
      weak: found.fits ? weakness(rules, found.align || [], one, two) : "", compatible: found.fits ? rules.compatibleNames(one, two) : "" };
  }
  // "same" or "variant" when every word of the name is the same, or a listed variant. Tags and optional words do not count.
  // One word that is only similar, an initial or extra makes the name neither.
  function sureness(align) {
    const kinds = align.map((a) => a[2]);
    if (!kinds.every((kind) => ["same", "variant", "optional"].includes(kind))) return "";
    return kinds.includes("variant") ? "variant" : "same";
  }
  // A first name that is only similar, or only an initial, is weak evidence. A listed variant is not weak.
  function weakness(rules, align, one, two) {
    const [first, second] = [one, two].map((name) => rules.nameParts(name).words[0]);
    const kinds = [align.find((a) => a[0] === first), align.find((a) => a[1] === second)].map((a) => (a ? a[2] : "same"));
    return ["initial", "spelling"].find((kind) => kinds.includes(kind)) || "";
  }

  // The address lines, read as one text: "match", "similar", "differs" or "none".
  // Only a real address counts: at least three words, with the same house or plot numbers on both sides.
  function lineState(rules, members, all) {
    const [one, two] = members.map((member) => all.map((r, i) => (r.role === "address" && !r.relative && r.state !== "none" ? member.values[i] : ""))
      .join(" ").toUpperCase().split(/[^A-Z0-9]+/).filter(Boolean));
    const numbers = (words) => words.filter((w) => /\d/.test(w)).sort().join(" ");
    if (Math.min(one.length, two.length) < 3 || !numbers(one)) return "none";
    const { state } = rules.compareValues("address", one.join(" "), two.join(" "));
    return numbers(one) !== numbers(two) ? "differs" : state === "exact" ? "match" : state === "similar" ? "similar" : "differs";
  }

  // Columns about a relative say nothing about the person.
  function evidenceOf(rules, fields, pair, results) {
    const all = results || rules.comparePair(fields, pair), list = all.filter((r) => !r.relative);
    const matching = (r) => r.state === "exact" || r.state === "similar";
    // "match", "differs" or "none". Blanks and placeholders such as 000000 are "none".
    const placeState = (found) => (found.some((r) => r.state === "exact") ? "match" : found.some((r) => r.state === "different") ? "differs" : "none");
    return {
      ids: Object.fromEntries(ID_ROLES.map((role) => [role, roleState(list, role, matching)])),
      phone: roleState(list, "phone", matching), email: roleState(list, "email", matching),
      // Day and month swapped is neither a match nor a conflict.
      dob: roleState(list, "dob", (r) => r.state === "exact" || (r.state === "similar" && !/swapped/.test(r.note))),
      // The same gender is no evidence, so this is "conflict" or "none".
      gender: roleState(list, "gender", () => false), name: readName(rules, fields, pair.members), joint: all.some((r) => r.joint),
      city: placeState(list.filter((r) => r.type === "city")), region: placeState(list.filter((r) => r.type === "state")),
      line: lineState(rules, pair.members, all), postal: placeState(list.filter((r) => r.role === "postal"))
    };
  }

  // ---- the rules of section 5. The first one that applies decides, and nothing else reads their numbers.
  // Reasons are fixed words: they never hold a value of the file. The first one names the SOP rule.

  const SOP = {
    huf: "SOP No: HUF on one side only",
    joint: "SOP No: joint or spouse name",
    id: "SOP No: conflicting valid PAN or passport",
    dob: "SOP No: conflicting real birth dates",
    first: "SOP No: different first names",
    yesId: "SOP Yes: matching PAN or passport",
    yesDob: "SOP Yes: same or variant name, and same real birth date",
    yesAddress: "SOP Yes: same, variant or compatible name, a matching identifier, and the same address",
    yesMobile: "SOP Yes: same or variant name, same mobile or email, and same city or postal code",
    yesCompatible: "SOP Yes: real birth date + mobile/email/locality",
    dobOnly: "SOP Maybe: compatible name and real birth date, without the same mobile, email, city or postal code",
    noDob: "SOP Maybe: compatible name and mobile or email, without the same real birth date or address",
    noPlace: "SOP Maybe: name and mobile or email, without the same city or postal code",
    fuzzy: "SOP Maybe: similar first name with only a mobile or email",
    otherId: "SOP Maybe: matching Aadhaar, driving licence or voter ID, without the same address",
    partial: "SOP Maybe: partial match without a PAN or passport",
    mixed: "Not in the SOP, so Maybe: strong evidence disagrees"
  };

  // ---- what a rule needs from a file: one of its lists, and of that list everything.
  // A column about a relative does not count. A column with IDs of any kind counts for each ID.

  const ANY_ID = [...ID_ROLES, "kyc"], CONTACT = ["phone", "email"];
  // The IDs of the general rules. Two records of one customer, employee or vendor often have different numbers, so only the same one counts.
  const STRONG = { pan: "PAN", aadhaar: "Aadhaar", gstin: "GSTIN", customer_no: "customer number", employee_no: "employee number", vendor_no: "vendor number",
    account_no: "account number", card_no: "card number", collateral_no: "collateral number" };
  const WEAK = ["passport", "licence", "voter"], MAY_DIFFER = ["customer_no", "employee_no", "vendor_no"];
  const OWN = { account: "account_no", card: "card_no", collateral: "collateral_no" };
  const NEEDS = {
    name: ["name", (of) => of.name],
    pan: ["PAN", (of) => of.role("pan", "kyc")],
    passport: ["passport", (of) => of.role("passport", "kyc")],
    strong: ["PAN or passport", (of) => of.role("pan", "passport", "kyc")],
    id: ["ID", (of) => of.role(...ANY_ID)],
    dob: ["birth date", (of) => of.role("dob")],
    gender: ["gender", (of) => of.role("gender")],
    contact: ["mobile or email", (of) => of.role(...CONTACT)],
    place: ["postal code or city", (of) => of.role("postal") || of.type("city")],
    contactOrPlace: ["mobile, email, postal code or city", (of) => of.role(...CONTACT, "postal") || of.type("city")],
    address: ["address, postal code, or city and state", (of) => of.role("postal", "address") || (of.type("city") && of.type("state"))],
    evidence: ["ID, birth date, mobile or email", (of) => of.role(...ANY_ID, "dob", ...CONTACT)],
    customer: ["customer number", (of) => of.type("customer_no")],
    reissued: ["Aadhaar, driving licence or voter ID", (of) => of.role("aadhaar", "licence", "voter", "kyc")],
    number: ["number", (of) => ["customer_no", "employee_no", "vendor_no", "account_no", "card_no", "collateral_no", "gstin"].some(of.type)],
    gstin: ["GSTIN", (of) => of.type("gstin")],
    // For the general rules. An account, card or collateral is known by its own number; every other ID there is of the owner.
    ownId: [(of) => (OWN[of.entity] ? types.FIELD_TYPES[OWN[of.entity]].label.toLowerCase() : "strong ID"), (of) => (OWN[of.entity] ? of.type(OWN[of.entity]) : Object.keys(STRONG).some(of.type) || of.role("kyc"))],
    fixedId: ["PAN, Aadhaar, GSTIN, account, card or collateral number", (of) => Object.keys(STRONG).filter((type) => !MAY_DIFFER.includes(type)).some(of.type) || of.role("kyc")],
    weakId: ["passport, driving licence or voter ID", (of) => of.role(...WEAK, "kyc")],
    date: ["date", (of) => of.type("dob") || of.type("inc_date")],
    ownerId: ["owner ID", (of) => Object.keys(STRONG).some((type) => type !== OWN[of.entity] && of.type(type)) || of.role("kyc")]
  };
  // Why a rule cannot apply to a file with these columns and the words of the profile, or "" when it can.
  function missingFor(rule, fields, rules, entity = "person") {
    if (rule.ownerOnly && !OWN[entity]) return "only for accounts, cards and collateral";
    if (rule.words && !rule.words[1](rules).length) return `the client profile has no ${rule.words[0]}`;
    const used = fields.filter((f) => !f.relative && f.type !== "unused").map(({ type }) => ({ type, ...types.FIELD_TYPES[type] }));
    const of = { entity, name: used.some((f) => f.role === "name" && f.part === 0), role: (...roles) => used.some((f) => roles.includes(f.role)), type: (type) => used.some((f) => f.type === type) };
    const missing = rule.needs.map((list) => list.filter((need) => !NEEDS[need][1](of))).sort((a, b) => a.length - b.length)[0];
    return missing.length ? `this file has no ${missing.map((need) => NEEDS[need][0]).map((text) => (typeof text === "function" ? text(of) : text)).map((text) => `${text} column${text === "number" ? " such as a customer or account number" : ""}`).join(" and no ")}` : "";
  }

  // ---- the facts of a pair, as the rules use them

  // Whether one of these columns holds the same real number on both sides.
  const sameNumber = (rules, pair, results, type) => results.some((r, i) => r.type === type && !r.relative && ["exact", "similar"].includes(r.state)
    && pair.members.every((member) => rules.isRealNumber(member.values[i])));

  function factsOf(rules, fields, pair, given) {
    const results = given || rules.comparePair(fields, pair), found = evidenceOf(rules, fields, pair, results);
    const { ids, phone, email, dob, name, city, region, line, postal } = found, sameIds = ID_ROLES.filter((role) => ids[role] === "match");
    const id = sameIds.length ? rules.ID_WORD[sameIds[0]] : "";
    const otherIds = ID_ROLES.filter((role) => role !== "pan" && ids[role] === "conflict");     // different PANs are rule 2
    const elsewhere = [postal, city, region].includes("differs");
    return {
      ...found, id, otherIds, customer: sameNumber(rules, pair, results, "customer_no"),
      wrongEntity: () => rules.WRONG_ENTITY.length > 0 && rules.personNames(fields, pair.members).names.some((text) => rules.holdsPhrase(text, rules.WRONG_ENTITY)),
      note: rules.JOINT_NAMES.note,
      differ: otherIds.map((role) => `different valid ${IDS_WORD[role]}`),
      // A person has one Aadhaar for life. The others can be issued again, so another same ID outweighs them.
      idsDiffer: ids.aadhaar === "conflict" || (otherIds.length > 0 && !id),
      contact: phone === "match" ? "mobile" : email === "match" ? "email" : "",
      sameDob: dob === "match",
      // A different postal code is another locality, even in the same city.
      place: postal === "match" ? "postal code" : city === "match" && postal !== "differs" ? "city" : "",
      // The address, for the definite match: the same postal code, the same city and state, or the same address line.
      address: postal === "match" ? "postal code" : city === "match" && region === "match" ? "city and state"
        : !elsewhere && (line === "match" || (line === "similar" && city === "match")) ? "address" : "",
      names: name.sure === "same" ? "same name" : name.sure === "variant" ? "listed variant of the name"
        : name.compatible ? `name compatible (${name.compatible})` : name.weak === "spelling" ? "the first name is only similar" : name.weak === "initial" ? "the first name is only an initial"
          : "the full names are not the same",
      noFit: name.missing ? "a name is missing" : "the names do not match well enough",
      same: sameIds.map((role) => `same ${rules.ID_WORD[role]}`),
      contacts: [phone === "match" && "same mobile", email === "match" && "same email"],
      reissued: otherIds.length > 0 && `the ${otherIds.map((role) => IDS_WORD[role]).join(" and ")} differ, but they can be issued again with a new number`
    };
  }

  // ---- the rules, in their order. run gives the suggestion, or nothing when the rule does not apply.

  const say = (decision, confidence, ...reasons) => ({ decision, confidence, reasons: reasons.filter(Boolean) });
  const RULES = [
    { number: 1, result: "no", text: "HUF stands in the name on one side only: a family account, not the person.", needs: [["name"]],
      run: ({ name, ids }) => name.huf && say("no", ids.pan === "conflict" ? "high" : "medium", SOP.huf, "a family account, not the person", ids.pan === "conflict" && "different PANs") },
    // MDM matched one person with a couple. It has number 16, but comes before rule 2: no matching ID outweighs it.
    { number: 16, result: "no", text: "One name may hold a second person: a joint or spouse name.", needs: [["name"]],
      run({ joint, ids, id, contact, sameDob, gender, dob, differ, note }) {
        if (!joint) return null;
        // A joint record often carries the PAN of its primary holder, so the same PAN does not make them one person.
        const although = id || contact || (sameDob ? "birth date" : "");
        return say("no", "high", SOP.joint, "one name may hold a second person",
          ids.pan === "match" ? "same PAN - likely the primary holder's" : although && `although the ${although} is the same`, gender === "conflict" && "different gender",
          ids.pan === "conflict" && "different valid PANs", dob === "conflict" && "different birth dates", ...differ, note);
      } },
    { number: 2, result: "no", text: "Different valid PANs.", needs: [["pan"]],
      run({ ids, name, sameDob, contact, dob }) {
        if (ids.pan !== "conflict") return null;
        const agree = !name.fits ? "" : ids.aadhaar === "match" ? "name and Aadhaar" : sameDob && contact ? `name, birth date and ${contact}` : "";
        return say("no", agree ? "low" : "high", SOP.id, "different valid PANs", agree && `although the ${agree} agree`,
          dob === "conflict" && "different birth dates", name.firstDiffers && "different first names");
      } },
    { number: 3, result: "maybe", text: "Different real birth dates, but the same ID.", needs: [["dob", "id"]],
      run: ({ dob, id }) => dob === "conflict" && id && say("maybe", "low", SOP.mixed, `same ${id}, but different birth dates`) },
    { number: 4, result: "no", text: "Different real birth dates.", needs: [["dob"]],
      run({ dob, id, name, contact }) {
        if (dob !== "conflict" || id) return null;
        const agree = name.fits && contact;
        return say("no", agree ? "medium" : "high", SOP.dob, "different birth dates, both real", agree && `although the ${contact} is the same`,
          name.firstDiffers && "different first names");
      } },
    { number: 5, result: "maybe", text: "Different first names, but the same ID, or the same birth date and the same mobile or email.", needs: [["name", "id"], ["name", "dob", "contact"]],
      run({ name, id, sameDob, contact, otherIds, phone, email, gender }) {
        if (!name.firstDiffers) return null;
        if (id) return say("maybe", "low", SOP.mixed, `same ${id}, but different first names`);
        // The same real birth date and the same mobile or email, both: too much for No. Different valid IDs still give No.
        return sameDob && contact && !otherIds.length && say("maybe", "low", SOP.mixed,
          `same birth date${phone === "match" && email === "match" ? ", mobile and email" : ` and ${contact}`}, but different first names`, gender === "conflict" && "different gender");
      } },
    { number: 6, result: "no", text: "Different first names. The same mobile or email is then likely one family.", needs: [["name"]],
      run: ({ name, id, gender, otherIds, contact, differ }) => name.firstDiffers && !id && say("no", gender === "conflict" || otherIds.length ? "high" : "medium", SOP.first,
        contact && `same ${contact}: likely one family`, gender === "conflict" && "different gender", ...differ) },
    { number: 7, result: "no", text: "Different valid passports, without another same ID or the same birth date.", needs: [["passport"]],
      run: ({ ids, id, sameDob }) => ids.passport === "conflict" && !id && !sameDob && say("no", "medium", SOP.id, "different valid passports") },
    { number: 8, result: "maybe", text: "The names match and an ID, mobile, email or birth date is the same, but the gender differs.", needs: [["name", "gender", "evidence"]],
      run: ({ name, gender, id, contact, sameDob }) => name.fits && gender === "conflict" && (id || contact || sameDob)
        && say("maybe", "low", SOP.mixed, `same ${id || contact || "birth date"}, but different gender`) },
    // The definite match. It has number 15, but comes before rule 9. An address alone never gets here.
    { number: 15, result: "yes", text: "Same, variant or compatible name, the same address, and the same ID, birth date, mobile or email.", needs: [["name", "evidence", "address"]],
      run: ({ name, id, sameDob, contact, address, idsDiffer, same, contacts, names, postal, reissued }) => (name.sure || name.compatible) && (id || sameDob || contact) && address && !idsDiffer
        && say("yes", "high", SOP.yesAddress, ...same, ...contacts, sameDob && "same birth date", `same ${address}`, names,
          address !== "postal code" && postal === "differs" && "different postal codes", reissued) },
    { number: 9, result: "yes", text: "Same PAN or passport, and the names match.", needs: [["name", "strong"]],
      run: ({ ids, name, idsDiffer, same, contacts, sameDob, names, reissued }) => (ids.pan === "match" || ids.passport === "match") && name.fits && !idsDiffer
        && say("yes", "high", SOP.yesId, ...same, ...contacts, sameDob && "same birth date", names, reissued) },
    { number: 10, result: "maybe", text: "Same ID, but a name is missing or the names do not match well enough.", needs: [["id"]],
      run: ({ id, name, noFit }) => id && !name.fits && say("maybe", "low", SOP.mixed, `same ${id}, but ${noFit}`) },
    { number: 11, result: "yes", text: "Same or variant name, and the same real birth date.", needs: [["name", "dob"]],
      run: ({ name, sameDob, idsDiffer, contact, id, same, contacts, names }) => name.sure && sameDob && !idsDiffer
        && say("yes", contact || id ? "high" : "medium", SOP.yesDob, "same birth date", ...same, ...contacts, names) },
    { number: 12, result: "yes", text: "Same or variant name, the same mobile or email, and the same city or postal code.", needs: [["name", "contact", "place"]],
      run: ({ name, contact, place, idsDiffer, same, contacts, names }) => name.sure && contact && place && !idsDiffer
        && say("yes", "medium", SOP.yesMobile, ...same, ...contacts, `same ${place}`, names) },
    { number: 13, result: "yes", text: "Compatible name, the same real birth date, and the same mobile, email, city or postal code.", needs: [["name", "dob", "contactOrPlace"]],
      run: ({ name, sameDob, contact, place, idsDiffer, same, contacts, names }) => !name.sure && name.compatible && sameDob && (contact || place) && !idsDiffer
        && say("yes", "medium", SOP.yesCompatible, names, "same birth date", ...same, ...contacts, place && `same ${place}`) },
    { number: 14, result: "maybe", text: "Everything else: a partial match, or nothing to compare.", needs: [[]], always: true,
      run({ name, id, sameDob, contact, contacts, idsDiffer, address, place, postal, city, gender, differ, same, names, noFit }) {
        const compatible = !name.sure && name.compatible, matched = id || (sameDob ? "birth date" : contact), mixed = name.fits && idsDiffer && matched;
        const sop = mixed ? SOP.mixed : id && !address ? SOP.otherId : compatible && sameDob ? SOP.dobOnly : compatible && contact ? SOP.noDob : !name.fits || !contact || sameDob ? SOP.partial : name.weak ? SOP.fuzzy
          : !name.sure ? SOP.partial : SOP.noPlace;
        return say("maybe", name.fits && !name.weak && !idsDiffer ? "medium" : "low", sop,
          mixed && `same ${matched}, but ${differ.join(" and ")}`, ...(mixed ? [] : same),
          ...(id && !contact ? [names] : !contact ? ["no PAN, passport, mobile or email matches", name.fits ? names : noFit] : name.fits ? [...contacts, names] : [`same ${contact}, but ${noFit}`]),
          sameDob && !mixed && "same birth date", contact && !place && (postal === "differs" ? "different postal codes" : city === "differs" && "different cities"),
          gender === "conflict" && "different gender", ...(mixed ? [] : differ));
      } }
  ];
  // ---- the proposed rules: marked Confirm or Log in docs/pair-review-rules.md, so each one starts off.
  // before: the rule of the SOP it stands in front of. One without it cleans the values before they are compared (pair-rules.js).

  const proposed = (id, decision, text, ...reasons) => say(decision, "medium", `Proposed rule ${id} ${WORD[decision]}: ${text}`, ...reasons);
  const PROPOSED = [
    { id: "C6", text: "Leave the noise phrases of the client profile out of names, as whole phrases only.", needs: [["name"]], words: ["noise phrases", (rules) => rules.NAME_RULES.phrases] },
    { id: "C9", text: "Compare customer, employee, vendor, account, card, collateral and GSTIN numbers without spaces and hyphens. The other IDs always are.", needs: [["number"]] },
    { id: "C12", text: "Read the gender O (other) as not known, as it is used for records that are not one person.", needs: [["gender"]] },
    { id: "S1", before: 3, result: "maybe", text: "A name holds a word the client profile lists for a wrong entity, such as an internal account or a business. This turns some No answers into Maybe.", needs: [["name"]],
      words: ["words for a wrong entity", (rules) => rules.WRONG_ENTITY],
      run: ({ wrongEntity }) => wrongEntity() && proposed("S1", "maybe", "wrong entity", "a name says that the record is not a person") },
    { id: "P4", before: 10, result: "yes", text: "Same customer number, and the names match.", needs: [["name", "customer"]],
      run: ({ customer, name, ids, gender, same, contacts, sameDob, names, reissued }) => customer && name.fits && ids.aadhaar !== "conflict" && gender !== "conflict"
        && proposed("P4", "yes", "same customer number, and the names match", "same customer number", ...same, ...contacts, sameDob && "same birth date", names, reissued) },
    { id: "P5", before: 6, result: "maybe", text: "Same customer number, but the first names are clearly different.", needs: [["name", "customer"]],
      run: ({ customer, name, gender, differ }) => customer && name.firstDiffers
        && proposed("P5", "maybe", "same customer number, but different first names", gender === "conflict" && "different gender", ...differ) },
    { id: "P6", before: 10, result: "yes", text: "Same Aadhaar, driving licence or voter ID, and the names match. The SOP also wants the same address or birth date.", needs: [["name", "reissued"]],
      run: ({ id, name, idsDiffer, same, contacts, names, reissued }) => id && name.fits && !idsDiffer
        && proposed("P6", "yes", "same ID, and the names match", ...same, ...contacts, names, reissued) },
    { id: "P8", before: 7, result: "maybe", text: "Different valid passports are Maybe and not No, as in SOP 7: a passport can be issued again.", needs: [["passport"]],
      run: ({ ids, id, sameDob }) => ids.passport === "conflict" && !id && !sameDob && proposed("P8", "maybe", "different valid passports, which can be issued again") },
    { id: "P11", before: 11, result: "maybe", text: "Same or variant name and the same birth date, but nothing else is the same. SOP 11 says Yes.", needs: [["name", "dob"]],
      run: ({ name, sameDob, id, contact, place, address, customer, names }) => name.sure && sameDob && !id && !contact && !place && !address && !customer
        && proposed("P11", "maybe", "only the name and the birth date are the same", "same birth date", names) },
    // It changes how the general rules read a GSTIN, so it stands only where they decide.
    { id: "O5", general: true, text: "Two different GSTINs with the same PAN inside count as the same PAN: one company with several registrations.", needs: [["gstin"]] }
  ];
  for (const rule of PROPOSED) rule.number = rule.id;

  // ---- the general rules: for any entity, and under every preset. They decide only what the preset leaves undecided.

  const GSTIN = /^\d{2}([A-Z]{5}\d{4}[A-Z])[A-Z\d]Z[A-Z\d]$/;
  // How the two values of a strong or weak ID compare: "same", "differs", "unclear" (such as 12-34 and 1234), or "" when one says nothing.
  function idState(rules, kind, r, values) {
    const same = r.state === "exact" || r.state === "similar";
    if (!rules.NUMBERS.includes(kind)) return same ? "same" : r.state === "conflict" ? "differs" : "";
    if (!values.every(rules.isRealNumber)) return "";
    const [a, b] = values.map(rules.plainNumber);
    if (kind !== "gstin") return same ? "same" : a === b ? "unclear" : "differs";
    // One company has a GSTIN in each state, with its PAN inside.
    const pans = [a, b].map((text) => (GSTIN.exec(text) || [])[1]);
    return !pans[0] || !pans[1] ? "" : same ? "same" : pans[0] === pans[1] ? "unclear" : "differs";
  }
  // onePan: whether two GSTINs with one PAN inside count as that PAN (rule O5).
  function generalFacts(rules, fields, pair, results, entity, onePan) {
    const found = factsOf(rules, fields, pair, results), own = OWN[entity], ids = [], dates = [];
    let registration = "";
    results.forEach((r, i) => {
      if (r.relative) return;
      const kind = STRONG[r.type] ? r.type : r.role, values = pair.members.map((member) => member.values[i]);
      if (r.type === "dob" || r.type === "inc_date") {
        const date = r.type === "dob" ? r : rules.compareValues("dob", ...values);
        if (date.state !== "none") dates.push(/swapped/.test(date.note) ? "unclear" : date.state === "exact" || date.state === "similar" ? "same" : "differs");
      }
      if (!STRONG[kind] && !WEAK.includes(kind)) return;
      const state = idState(rules, kind, r, values);
      if (onePan && kind === "gstin" && state === "unclear") {
        const [a, b] = values.map((value) => rules.plainNumber(value).slice(0, 2));
        registration = a === b ? ", another registration in the same state" : ", different state registration";
        return ids.push({ kind: "pan", state: "same" });
      }
      if (state && !(state === "differs" && MAY_DIFFER.includes(kind))) ids.push({ kind, state });
    });
    const of = (state, test) => [...new Set(ids.filter((id) => id.state === state && test(id.kind)).map((id) => id.kind))];
    const strong = (kind) => Boolean(STRONG[kind]), word = (kind) => STRONG[kind] || rules.ID_WORD[kind];
    const same = of("same", (kind) => (own ? kind === own : strong(kind))), differ = of("differs", strong);
    const { name, address } = found, contacts = found.contacts.filter(Boolean);
    return {
      name, owned: Boolean(own), contact: contacts.length > 0 || Boolean(address), nameColumn: fields.some((f) => !f.relative && rules.roleOf(f) === "name"),
      strong: same.length > 0, differ: differ.length > 0, weakDiffers: of("differs", (kind) => !strong(kind)).length > 0,
      owner: Boolean(own) && of("same", (kind) => kind !== own).length > 0, anySame: ids.some((id) => id.state === "same"), noId: ids.length === 0,
      sameDate: dates.includes("same") && !dates.includes("differs"), datesDiffer: dates.includes("differs") && !dates.includes("same"), noDate: dates.length === 0,
      gender: found.gender === "conflict",
      why: [...of("same", () => true).map((kind) => `same ${word(kind)}${kind === "pan" ? registration : ""}`), ...of("differs", () => true).map((kind) => `different ${word(kind)}`), ...contacts, address && `same ${address}`,
        dates.includes("same") && "same date", dates.includes("differs") && "different dates", found.gender === "conflict" && "different gender", name.fits && found.names]
    };
  }
  const general = (id, decision, confidence, text, facts) => say(decision, confidence, `General rule ${id} ${WORD[decision]}: ${text}`, ...facts.why);
  // In the order they are asked: a conflict between IDs first, then the strong IDs, then the rest.
  const GENERAL = [
    { id: "G4", result: "maybe", text: "One strong ID is the same, and another one differs. A different passport, licence or voter ID does not count.", needs: [["ownId", "fixedId"]],
      reason: "one strong ID is the same, another one differs", when: (f) => f.strong && f.differ },
    { id: "G3", result: "no", text: "Different strong IDs of the same kind. Different customer, employee and vendor numbers do not count.", needs: [["fixedId"]],
      reason: "different strong IDs", when: (f) => f.differ },
    { id: "G2", result: "maybe", text: "Same strong ID, but the names do not match.", needs: [["ownId", "name"]],
      reason: "same strong ID, but the names do not match", when: (f) => f.strong && f.nameColumn && !f.name.fits && !f.name.missing },
    { id: "G1", result: "yes", text: "Same strong ID, and the names match or the file has no name column. Not when dates or genders differ.", needs: [["ownId"]],
      reason: (f) => (f.nameColumn ? "same strong ID, and the names match" : "same strong ID, and no name column"), when: (f) => f.strong && (f.name.fits || !f.nameColumn) && !f.datesDiffer && !f.gender },
    { id: "G11", result: "no", text: "Only an ID of the owner is the same, such as the customer number of an account.", needs: [["ownerId"]], ownerOnly: true,
      reason: "only an ID of the owner is the same", when: (f) => f.owner && !f.strong && !f.name.fits && !f.sameDate && !f.contact },
    { id: "G9", result: "no", text: "The names match, but the dates differ and no ID is the same.", needs: [["name", "date"]],
      reason: "the names match, but the dates differ and no ID is the same", when: (f) => f.name.fits && f.datesDiffer && !f.anySame },
    { id: "G10", result: "no", text: "Only a contact or the address is the same, and the names are clearly different: another first name, or two companies that share no word but noise words.", needs: [["name", "contact"], ["name", "address"]],
      reason: "only a contact or the address is the same, and the names are clearly different", when: (f) => f.contact && f.name.apart && !f.anySame && !f.sameDate },
    { id: "G5", result: "maybe", text: "Only a passport, driving licence or voter ID differs. It can be issued again, so this is not No.", needs: [["weakId"]],
      reason: "a passport, licence or voter ID differs, which can be issued again", when: (f) => f.weakDiffers && !f.anySame },
    { id: "G6", result: "yes", owned: "maybe", text: "The names and the date match, and a contact or the address is the same. Maybe for an account, card or collateral. Not when the genders differ.", needs: [["name", "date", "contact"], ["name", "date", "address"]],
      reason: "the names, the date and a contact or the address are the same", when: (f) => f.name.fits && f.sameDate && f.contact && !f.gender },
    { id: "G7", result: "maybe", text: "The names match and a contact or the address is the same, with no date and no ID to compare.", needs: [["name", "contact"], ["name", "address"]],
      reason: "the names and a contact or the address are the same, with no date or ID to compare", when: (f) => f.name.fits && f.contact && f.noDate && f.noId },
    { id: "G8", result: "maybe", text: "Only the names match, with no date and no ID to compare.", needs: [["name"]],
      reason: "only the names match, with no date or ID to compare", when: (f) => f.name.fits && !f.contact && f.noDate && f.noId }
  ];
  // Without its own number, a match of an account, card or collateral is one of the owner only. That is Maybe, Low.
  const OWNER_MATCH = ["G6", "G7", "G8"];
  for (const rule of GENERAL) {
    rule.number = rule.id;
    rule.run = (facts) => rule.when(facts) && general(rule.id, facts.owned ? rule.owned || rule.result : rule.result, facts.owned && OWNER_MATCH.includes(rule.id) ? "low" : "medium",
      typeof rule.reason === "function" ? rule.reason(facts) : rule.reason, facts);
  }
  const resultOf = (rule, entity) => (OWN[entity] && rule.owned) || rule.result;
  const GENERAL_NOTE = "General rules - not yet confirmed against the SOP";

  const ruleId = (rule) => (rule === null ? "" : typeof rule === "number" ? `SOP ${rule}` : rule);
  for (const rule of RULES) rule.id = ruleId(rule.number);
  const PERSON_ORDER = RULES.flatMap((rule) => [...PROPOSED.filter((other) => other.before === rule.number), rule]);
  // The preset of the entity, if it has one, and the general rules underneath.
  const orderOf = (entity) => [...(types.hasRules(entity) ? PERSON_ORDER : []), ...GENERAL];
  const isGeneral = (id) => GENERAL.some((rule) => rule.id === id);
  const ruleNamed = (id) => [...RULES, ...PROPOSED, ...GENERAL].find((rule) => rule.id === id);
  // The layer a suggestion comes from.
  const layerOf = (id) => (!id ? "No rule" : isGeneral(id) ? "General rules" : "Person preset");
  const isProposed = (id) => PROPOSED.some((rule) => rule.id === id);
  const ruleText = (id) => (ruleNamed(id) || { text: "" }).text;
  // Whether a profile can turn the rule off. A proposed rule is off already.
  const canSwitch = (id) => Boolean(ruleNamed(id)) && !ruleNamed(id).always && !isProposed(id);

  // off: the IDs of the rules that are turned off. Such a rule is skipped, and the next one that applies decides.
  // But when it said No or Maybe, its evidence is still there: a rule that is off never makes a pair Yes.
  // entity: what the pairs are about. Persons have a preset, the rules of the SOP. The general rules stand under it, and stay on
  // whatever is on above them. SOP 14 decides every pair of persons, so those never get that far.
  // on: the IDs of the proposed rules that are turned on.
  function suggest(rules, fields, pair, given, off = [], entity = "person", on = []) {
    const preset = types.hasRules(entity), results = given || rules.comparePair(fields, pair);
    const facts = preset ? factsOf(rules, fields, pair, results) : generalFacts(rules, fields, pair, results, entity, on.includes("O5"));
    const none = { rule: preset ? 14 : null }, start = preset ? "Not in the SOP" : "No rule for this";
    let held = null;
    for (const rule of preset ? PERSON_ORDER : GENERAL) {
      const found = (!rule.before || on.includes(rule.id)) && rule.run(facts);
      if (!found) continue;
      if (!rule.always && off.includes(rule.id)) {
        if (found.decision !== "yes") held = held || rule;
        continue;
      }
      if (held && found.decision === "yes") {
        return { ...none, ...say("maybe", "low", `${start}, so Maybe: rule ${held.id} is off, and a rule that is off never makes a pair Yes`, ...found.reasons.slice(1)) };
      }
      return { rule: rule.number, ...found };
    }
    return { rule: null, ...say("maybe", "low", `No rule applies: ${facts.datesDiffer || facts.gender ? "the evidence does not agree" : "not enough information"}`, ...facts.why) };
  }


  // list: [{suggested, confidence, decision}]. Counts only.
  function agreement(list) {
    const table = Object.fromEntries(KINDS.map((s) => [s, Object.fromEntries(KINDS.map((d) => [d, 0]))]));
    const byConfidence = Object.fromEntries(LEVELS.map((level) => [level, { pairs: 0, agree: 0 }]));
    let agree = 0;
    for (const { suggested, confidence, decision } of list) {
      const same = suggested === decision ? 1 : 0;
      table[suggested][decision] += 1;
      byConfidence[confidence].pairs += 1;
      byConfidence[confidence].agree += same;
      agree += same;
    }
    return { pairs: list.length, agree, table, byConfidence };
  }
  const share = (hits, all) => (all ? Math.floor((1000 * hits) / all) / 10 : 0);   // cut, never rounded up to 100

  // ---- the tabs and the strip on the Review tab

  // kit: what pair-review.js lends to its tabs.
  function createScreen(kit) {
    const { h, button, badge, count, plural, select } = kit;
    let known, strip, from, kind, shown, countFile;

    // The pairs were compared again: the suggestions are not what they were.
    function forget() { known = new WeakMap(); }
    function reset() { forget(); strip = false; countFile = true; restart(); }
    // Each visit of the tab starts at High only.
    function restart() { from = "high"; kind = "all"; shown = {}; }
    reset();

    // An accepted suggestion stays as it was given: rules that change later do not touch a decided pair.
    function of(item) {
      if (item.from === "suggestion" && item.given) return item.given;
      if (!known.has(item)) known.set(item, suggest(kit.rules, kit.session().fields, item.pair, item.results, kit.rulesOff(), kit.session().entity, kit.rulesOn()));
      return known.get(item);
    }
    const reasons = (s) => s.reasons.join("; ");
    const withoutPreset = () => !types.hasRules(kit.session().entity) && h("p", { class: "pr-no-rules" }, GENERAL_NOTE);
    const ruleTag = (s) => [h("span", { class: "pr-suggestion-layer" }, layerOf(ruleId(s.rule))),
      s.rule !== null && h("span", { class: "pr-suggestion-rule", title: ruleText(ruleId(s.rule)) }, ruleId(s.rule))];
    // One click accepts one pair: a double click, or a key held down, must not take the next one too.
    const acceptButton = (key, item, label, moveOn) => button(key, "Accept", undefined, { "aria-label": label, on: {
      click: (event) => { if (!(event.detail > 1)) kit.accept([item], moveOn); },
      keydown: (event) => { if (event.repeat) event.preventDefault(); }
    } });

    function open() {
      const place = (item) => KINDS.indexOf(of(item).decision);
      return kit.session().items.filter((item) => !item.decision && (kind === "all" || of(item).decision === kind))
        .sort((a, b) => place(a) - place(b) || a.index - b.index);
    }

    function askAll(items) {
      const n = (value) => items.filter((item) => of(item).decision === value).length;
      kit.ask(`Accept ${plural(items.length, "suggestion")}?`, [
        h("p", { class: "pr-legend" }, KINDS.map((value) => badge(value, `${WORD[value]} ${count(n(value))}`))),
        h("p", {}, "They are marked as accepted suggestions in the review report. Pairs that already have a decision are not changed. Undo takes them all back.")
      ], [["Cancel"], ["Accept", () => { restart(); kit.accept(items, false, true); }, true]]);
    }

    function group(level, list) {
      const items = list.filter((item) => of(item).confidence === level), n = shown[level] || SHOWN, rest = items.length - n;
      return h("section", { class: "pr-rule-box" },
        h("div", { class: "pr-suggestion-group" }, h("h2", {}, `${LEVEL_WORD[level]} confidence`), h("span", {}, plural(items.length, "undecided pair"))),
        items.length === 0 ? h("p", {}, "None left.") : h("ul", { class: "pr-rule-list" }, items.slice(0, n).map((item, i) => {
          const s = of(item);
          return h("li", { class: "pr-suggestion-row" },
            h("span", { class: "pr-suggestion-pair" }, "Pair ", kit.openPair(item, "suggestion"), h("small", {}, `Score ${kit.scoreText(item.score)}`)),
            badge(s.decision), ruleTag(s), h("span", { class: "pr-suggestion-why" }, reasons(s)),
            acceptButton(`accept:${level}:${i}`, item, `Accept suggestion for pair ${item.number}`, false));
        })),
        rest > 0 && h("p", {}, `and ${count(rest)} more. `, button(`suggest-more:${level}`, `Show ${Math.min(rest, SHOW_MORE)} more`,
          () => { shown[level] = n + SHOW_MORE; kit.draw(); }, { "aria-label": `Show more pairs of ${level} confidence` })));
    }

    function view() {
      const list = open(), chosen = list.filter((item) => LEVELS.indexOf(of(item).confidence) <= LEVELS.indexOf(from));
      const undecided = kit.session().counts().undecided;
      return h("div", { class: "pr-suggestions" },
        h("section", { class: "pr-rule-box", tabindex: "-1", key: "card" }, h("h2", {}, "Suggestions"),
          h("p", {}, "Fixed rules, worked out in this browser. No AI service is used. A suggestion becomes a decision only when you accept it."),
          withoutPreset(),
          undecided === 0 && h("p", {}, "Every pair has a decision."),
          h("div", { class: "pr-rule-actions" },
            select("suggest-from", "Confidence", [["high", "High only"], ["medium", "Medium and higher"], ["low", "All"]], from, (value) => { from = value; kit.draw(); }),
            select("suggest-kind", "Suggestion", [["all", "Yes, No and Maybe"], ...KINDS.map((k) => [k, `${WORD[k]} only`])], kind, (value) => { kind = value; shown = {}; kit.draw(); }),
            button("accept-all", chosen.length ? `Accept ${plural(chosen.length, "suggestion")}` : "Nothing to accept", () => askAll(chosen),
              { class: "button-primary", disabled: !chosen.length }), kit.dock)),
        undecided > 0 && LEVELS.map((level) => group(level, list)),
        kit.reportBox());
    }

    // On the Review tab, only when asked for: a suggestion on screen influences the reviewer.
    function stripOf(item) {
      if (!strip) return null;
      const s = of(item);
      return h("div", { class: "pr-suggestion" }, h("span", {}, "Suggestion"), badge(s.decision), h("b", {}, `${LEVEL_WORD[s.confidence]} confidence`), ruleTag(s),
        h("span", { class: "pr-suggestion-why" }, reasons(s)),
        item.decision ? h("span", {}, item.decision === s.decision ? "Same as the decision" : "The decision is different")
          : acceptButton("suggest-accept", item, undefined, true));
    }
    const stripToggle = () => kit.toggle("suggest-strip", "Suggestion", strip, () => { strip = !strip; kit.draw(); });

    // ---- the list of rules, on the Rules tab

    function ruleList() {
      const off = kit.rulesOff(), { fields, entity } = kit.session(), list = withoutPreset() ? GENERAL : RULES;
      const turn = (ids, text) => { kit.setRules(ids, kit.rulesOn()); forget(); kit.say(`${text} No decision was changed.`); kit.draw(); };
      const row = ({ id, text, always, ...rule }) => {
        const missing = missingFor(rule, fields, kit.rules, entity), on = !missing && !off.includes(id);
        return h("li", { class: on ? undefined : "pr-sop-off" },
          h("input", { type: "checkbox", key: `rule-on:${id}`, checked: on, disabled: Boolean(always || missing), "aria-label": `Rule ${id}: ${text}`, on: {
            change: (event) => (event.target.checked ? turn(off.filter((other) => other !== id), `Rule ${id} is on.`) : turn([...off, id], `Rule ${id} is off.`)) } }),
          h("b", {}, id), h("span", {}, text, missing ? h("small", {}, `Off: ${missing}`) : always && h("small", {}, "Always on")), badge(resultOf(rule, entity)));
      };
      return [h("section", { class: "pr-rule-box pr-sop" }, h("h2", {}, "Rules for suggestions"), withoutPreset(),
        h("p", {}, "The first rule that applies gives the suggestion. Turning a rule on or off never changes a decision. A pair that a rule kept from Yes stays Maybe when that rule is off."),
        off.length > 0 && h("div", { class: "pr-rule-actions" }, button("rules-all-on", "Turn all on", () => turn([], "All rules are on."))),
        h("ul", { class: "pr-rule-list pr-sop-list" }, list.map(row))),
      !withoutPreset() && h("section", { class: "pr-rule-box pr-general" }, h("h2", {}, "General rules"),
        h("p", {}, GENERAL_NOTE), h("p", {}, "They are always on underneath, for a pair that the rules above leave undecided. SOP 14 decides every pair of persons, so none is left for them here."))];
    }

    // The proposed rules. All start off. Those that decide pairs are for persons only.
    function proposedList() {
      const on = kit.rulesOn(), { fields, entity } = kit.session();
      const row = (rule) => {
        const { id, text, result } = rule, missing = missingFor(rule, fields, kit.rules), checked = !missing && on.includes(id);
        const turn = (event) => {
          kit.setRules(kit.rulesOff(), event.target.checked ? [...on, id] : on.filter((other) => other !== id));
          forget(); kit.say(`Rule ${id} is ${event.target.checked ? "on" : "off"}. No decision was changed.`); kit.draw();
        };
        return h("li", { class: checked ? undefined : "pr-sop-off" },
          h("input", { type: "checkbox", key: `rule-on:${id}`, checked, disabled: Boolean(missing), "aria-label": `Rule ${id}: ${text}`, on: { change: turn } }),
          h("b", {}, id), h("span", {}, text, missing && h("small", {}, `Off: ${missing}`)), result ? badge(result) : h("span", { class: "pr-rule-kind" }, rule.general ? "Comparison" : "Cleaning"));
      };
      return h("section", { class: "pr-rule-box pr-proposed" }, h("h2", {}, "Proposed rules"),
        h("p", {}, "These are not confirmed yet, so each one starts off. ", types.hasRules(entity) ? "One that is on is asked before the SOP rule it stands for. A joint or spouse name, HUF and different PANs always come first."
          : "They change how the values are read before the general rules use them, and turn no general rule off."),
        h("ul", { class: "pr-rule-list pr-sop-list" }, PROPOSED.filter((rule) => (types.hasRules(entity) ? !rule.general : !rule.before)).map(row)));
    }

    // ---- accuracy: only decisions people made. What the rules decided cannot test the rules.

    function measure() {
      const items = kit.session().items.filter((item) => item.decision), by = (source) => items.filter((item) => item.from === source);
      const used = [...by("person"), ...(countFile ? by("file") : [])];
      return {
        person: by("person").length, file: by("file").length, accepted: by("suggestion").length, ruled: by("rule").length,
        ...agreement(used.map((item) => ({ suggested: of(item).decision, confidence: of(item).confidence, decision: item.decision })))
      };
    }
    const table = (caption, head, rows) => h("div", { class: "pr-matrix-box" }, h("table", { class: "pr-matrix" }, h("caption", {}, caption),
      h("thead", {}, h("tr", {}, head.map((text) => h("th", { scope: "col" }, text)))),
      h("tbody", {}, rows.map(([name, ...cells]) => h("tr", {}, h("th", { scope: "row" }, name), cells.map((cell) =>
        h("td", { class: cell.agree && "pr-agree" }, cell.text === undefined ? cell : cell.text)))))));

    function accuracy() {
      const m = measure(), used = m.pairs;
      const out = [m.accepted && plural(m.accepted, "accepted suggestion"), m.ruled && plural(m.ruled, "bulk-rule decision")].filter(Boolean);
      const fromFile = m.file > 0 && [
        h("label", { class: "pr-check" }, h("input", { type: "checkbox", key: "accuracy-file", checked: countFile,
          on: { change: (event) => { countFile = event.target.checked; kit.draw(); } } }), h("span", {}, `Count the ${plural(m.file, "decision")} already in the file`)),
        h("p", {}, "The .xls does not say who made them. Use a file that was reviewed without suggestions or bulk rules, or open its review report on the Suggestions tab.")];
      const left = out.length > 0 && h("p", {}, `${out.join(" and ")} left out, because they were not decided independently.`);
      const title = [h("h2", {}, "Accuracy of the suggestions")];
      if (!used) {
        return h("div", { class: "pr-accuracy" }, h("section", { class: "pr-rule-box", tabindex: "-1", key: "card" }, title,
          h("p", {}, "Compares the suggestions with decisions made by people. Decide some pairs, or open a reviewed file."), left, fromFile));
      }
      return h("div", { class: "pr-accuracy" },
        h("section", { class: "pr-rule-box", tabindex: "-1", key: "card" }, title,
          h("p", {}, `Compared with ${plural(used, "decision")}: ${count(m.person)} by a person${countFile && m.file ? `, ${count(m.file)} already in the file` : ""}. Counts only: no names, IDs or pair numbers.`),
          h("p", { class: "pr-agreement" }, h("strong", { class: "pr-share" }, `${share(m.agree, used)}%`), ` ${count(m.agree)} of ${count(used)} agree`),
          left, fromFile),
        h("section", { class: "pr-rule-box" },
          table("Suggestion against decision", ["", ...KINDS.map((d) => `Decided ${WORD[d]}`)],
            KINDS.map((s) => [`Suggested ${WORD[s]}`, ...KINDS.map((d) => ({ text: count(m.table[s][d]), agree: s === d }))]))),
        h("section", { class: "pr-rule-box" },
          table("By confidence", ["Confidence", "Agree", "Pairs", "Share"], LEVELS.map((level) => {
            const { agree, pairs } = m.byConfidence[level];
            return [LEVEL_WORD[level], count(agree), count(pairs), pairs ? `${share(agree, pairs)}%` : "-"];
          })),
          h("div", { class: "pr-rule-actions" }, button("accuracy-xlsx", "Accuracy report (Excel)", () => exportAccuracy("xlsx")),
            button("accuracy-csv", "Accuracy report (CSV)", () => exportAccuracy("csv")), kit.dock)));
    }
    function exportAccuracy(type) {
      const m = measure(), header = (...names) => names.map((value) => ({ value, style: "header" }));
      kit.saveReport(`${kit.reportBase()}_accuracy.${type}`, [{ name: "Accuracy", widths: [40, 16, 16, 16], freezeRows: 0, rows: [
        [{ value: "Accuracy of the suggestions", style: "title" }],
        ["File", kit.fileName()], ["Made", kit.stamp(kit.now())], [],
        header("Decisions", "Value"), ["Compared", m.pairs], ["By a person", m.person],
        ["Already in the file", `${m.file}${m.file ? (countFile ? ", counted" : ", left out") : ""}`],
        ["Accepted suggestions, left out", m.accepted], ["By bulk rules, left out", m.ruled], [],
        header("Result", "Value"), ["Agree", m.agree], ["Agree %", share(m.agree, m.pairs)], [],
        header("Suggestion against decision", ...KINDS.map((d) => `Decided ${WORD[d]}`)),
        ...KINDS.map((s) => [`Suggested ${WORD[s]}`, ...KINDS.map((d) => m.table[s][d])]), [],
        header("Confidence", "Agree", "Pairs", "Agree %"),
        ...LEVELS.map((level) => { const { agree, pairs } = m.byConfidence[level]; return [LEVEL_WORD[level], agree, pairs, pairs ? share(agree, pairs) : ""]; })
      ] }]);
    }

    return { view, accuracy, ruleList, proposedList, strip: stripOf, stripToggle, of, forget, reset, restart };
  }

  const api = { suggest, agreement, LEVELS, LEVEL_WORD, RULES, PROPOSED, GENERAL, GENERAL_NOTE, layerOf, orderOf, resultOf, isProposed, ruleId, ruleText, canSwitch, missingFor, createScreen };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfilePairSuggest = api;
})(typeof self !== "undefined" ? self : this);
