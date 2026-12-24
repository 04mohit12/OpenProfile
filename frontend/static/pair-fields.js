// Sample Pair Manager: what each column of a pair file holds.
// The rules read the type of a field, never its column name. Names are used here only, to suggest a type.
// See docs/design-pair-review.md, section 4.
(function (root) {
  "use strict";

  /*
   * role: how the values are compared (pair-rules.js). part: which part of a person's name, 0 is the first one.
   * A type with the role "other" is compared as plain text.
   */
  const FIELD_TYPES = {
    full_name: { label: "Full name", role: "name", part: 0 },
    first_name: { label: "First name", role: "name", part: 0 },
    middle_name: { label: "Middle name", role: "name", part: 1 },
    last_name: { label: "Last name", role: "name", part: 2 },
    org_name: { label: "Organization name", role: "name", part: 0 },
    pan: { label: "PAN", role: "pan" },
    aadhaar: { label: "Aadhaar", role: "aadhaar" },
    passport: { label: "Passport", role: "passport" },
    licence: { label: "Driving licence", role: "licence" },
    voter: { label: "Voter ID", role: "voter" },
    kyc: { label: "ID of any kind", role: "kyc" },
    dob: { label: "Birth date", role: "dob" },
    gender: { label: "Gender", role: "gender" },
    phone: { label: "Mobile", role: "phone" },
    email: { label: "Email", role: "email" },
    address: { label: "Address line", role: "address" },
    city: { label: "City", role: "place" },
    district: { label: "District", role: "place" },
    state: { label: "State", role: "place" },
    postal: { label: "Postal code", role: "postal" },
    gstin: { label: "GSTIN", role: "other" },
    inc_date: { label: "Incorporation date", role: "other" },
    customer_no: { label: "Customer number", role: "other" },
    employee_no: { label: "Employee number", role: "other" },
    vendor_no: { label: "Vendor number", role: "other" },
    account_no: { label: "Account number", role: "other" },
    card_no: { label: "Card number", role: "other" },
    collateral_no: { label: "Collateral number", role: "other" },
    other: { label: "Other text", role: "other" },
    unused: { label: "Not used", role: "unused" }
  };

  // What the pairs of a file are about. rules: there are suggestion rules for it (pair-suggest.js).
  const ENTITIES = {
    person: { label: "Person", rules: true },
    organization: { label: "Organization" },
    vendor: { label: "Vendor" },
    employee: { label: "Employee" },
    account: { label: "Account" },
    card: { label: "Credit card" },
    collateral: { label: "Collateral" },
    other: { label: "Something else" }
  };

  // Suggested types, from a column name such as SEGMENT|field in upper case. The first match counts.
  // The reviewer sees every suggestion and can correct it before a rule runs.
  const word = (text) => `(^|[^A-Z])(${text})([^A-Z]|$)`, numberOf = (text) => new RegExp(`(^|[^A-Z])(${text})[^A-Z|]*(NO|NUM|NUMBER|ID|CODE)([^A-Z]|$)`);
  const TYPE_WORDS = [
    // Any text counts as a driving licence, so the other fields beside the number must not be read as one.
    ["other", /(DRIVING|LICEN[CS]E|(^|[^A-Z])DL).*\|.*(ISSU|EXP|TYPE|DATE|VALID|STATUS|COUNTRY|CLASS|CATEG|AUTHORITY)/],
    ["other", /ETHNICITY|CAPACITY|STATEMENT|BIRTH.*(PLACE|COUNTRY)|PLACE.*BIRTH|(BRANCH|BANK|COUNTRY|PRODUCT|SCHEME|FILE|USER|LOGIN|SYSTEM)[^A-Z]*(NAME|NM)([^A-Z]|$)/],
    ["other", /ADDR[^|]*(TYPE|STATUS|DATE|COUNTRY|PROOF)/],
    ["city", new RegExp(`CITY|${word("TOWN")}`)], ["state", /STATE/], ["district", /DISTRICT/],
    ["org_name", /(^|[^A-Z])(ORG|ORGANI[SZ]ATION|COMPANY|EMPLOYER|FIRM|BUSINESS|LEGAL|TRADE|VENDOR|SUPPLIER)([^A-Z]*|[^A-Z].*[^A-Z])((NAME|NM)([^A-Z]|$)|$)/],
    ["last_name", new RegExp(`NAME.*(LAST|SUR|FAMILY)|(LAST|SUR|FAMILY).*(NAME|NM)|${word("LNAME")}`)],
    ["middle_name", new RegExp(`NAME.*MIDDLE|MIDDLE.*(NAME|NM)|${word("MNAME")}`)],
    ["first_name", /NAME.*FIRST|FIRST.*(NAME|NM)|(^|[^A-Z])FNAME/], ["full_name", new RegExp(`NAME|${word("NM")}`)],
    ["gstin", /(^|[^A-Z])GST(IN|NO|NUM)?([^A-Z]|$)/],
    ["pan", /(^|[^A-Z])PAN([^A-Z]|NO|NUM|$)/], ["passport", /PASSPORT/],
    ["aadhaar", /AA?DHAA?R|(^|[^A-Z])UID(AI)?([^A-Z]|NO|NUM|$)/], ["licence", /DRIVING|LICEN[CS]E|(^|[^A-Z])DL([^A-Z]|NO|NUM|$)/],
    ["voter", /VOTER|(^|[^A-Z])EPIC/],
    ["dob", new RegExp(`DOB|BIRTH|${word("BORN")}`)], ["inc_date", /INCORP|(^|[^A-Z])INC[^A-Z]*(DATE|DT)([^A-Z]|$)/], ["gender", /GENDER|SEX/],
    ["phone", new RegExp(`PHONE|MOBILE|PHNUMBER|CONTACT[^A-Z]*(NO|NUM|NUMBER)([^A-Z]|$)|${word("TEL|CELL|MOB")}`)], ["email", new RegExp(`E.?MAIL(?!ING)|${word("MAIL|MAILID")}`)],
    ["postal", new RegExp(`POSTAL(?!.?ADDR)|POST.?CODE|ZIP|PIN.?CODE|${word("PIN")}`)],
    ["address", /ADDRESS\d|ADDRLINE|ADDR(ESS)?[^A-Z|]*(LINE[^A-Z|]*)?$|(^|[^A-Z])STREET[^A-Z|]*$/],
    ["kyc", /KYC/],                      // an ID of any kind: the shape of the number says which
    ["customer_no", numberOf("CUST|CUSTOMER|CLIENT")], ["employee_no", numberOf("EMP|EMPLOYEE|STAFF")], ["vendor_no", numberOf("VENDOR|SUPPLIER")],
    ["account_no", numberOf("ACC|ACCT|ACCOUNT")], ["card_no", /(^|(CREDIT|DEBIT)[^A-Z|]*)CARD[^A-Z|]*(NO|NUM|NUMBER)([^A-Z]|$)/], ["collateral_no", numberOf("COLLATERAL")]
  ];
  // Columns about another person: they say nothing about the member.
  const RELATIVE_WORDS = /FATHER|MOTHER|SPOUSE|HUSBAND|WIFE|NOMINEE|GUARDIAN|EMERGENCY|GUARANTOR/;

  function suggestType(name) {
    const text = String(name).toUpperCase(), find = (part) => (TYPE_WORDS.find((row) => row[1].test(part)) || ["other"])[0];
    const type = find(text), place = find(text.slice(text.lastIndexOf("|") + 1)), places = ["city", "state", "district"];
    return places.includes(type) && places.includes(place) ? place : type;           // CITYINFO|state is a state
  }
  const has = (table, key) => typeof key === "string" && Object.prototype.hasOwnProperty.call(table, key);
  const isType = (type) => has(FIELD_TYPES, type), isEntity = (entity) => has(ENTITIES, entity);
  const hasRules = (entity) => isEntity(entity) && Boolean(ENTITIES[entity].rules);

  // A field: { name, type, relative }. relative: it is about another person, such as the father or a nominee.
  const fieldsOf = (names) => names.map((name) => ({ name, type: suggestType(name), relative: RELATIVE_WORDS.test(String(name).toUpperCase()) }));
  const roleOf = (field) => (isType(field.type) ? FIELD_TYPES[field.type].role : "other");
  const partOf = (field) => (isType(field.type) && FIELD_TYPES[field.type].part) || 0;

  const api = { FIELD_TYPES, ENTITIES, TYPE_WORDS, RELATIVE_WORDS, suggestType, isType, isEntity, hasRules, fieldsOf, roleOf, partOf };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfilePairFields = api;
})(typeof self !== "undefined" ? self : this);
