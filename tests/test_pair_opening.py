"""Sample Pair Manager: the step before a file is reviewed (section 4 of docs/design-pair-review.md).

The page suggests what each column holds, and the reviewer corrects it and says what the pairs are
about. No rule runs before that. The two clients, their columns and all values are made up.
"""
from __future__ import annotations

import csv
import io
import json

import pytest

from test_pair_fields import USUAL
from test_pair_review import needs_node, page

pytestmark = needs_node

# ---------------------------------------------------------------- the suggested types

SUGGESTED = {
    "full_name": ["FULL_NM", "CUST_FULL_NM", "NAME", "CARD_HOLDER_NAME", "CUSTOMER_NAME"],
    "first_name": ["FIRST_NM", "FNAME", "XYZNAME|theFirst"], "middle_name": ["MIDDLE_NM", "MNAME"], "last_name": ["LAST_NM", "LNAME", "SURNAME"],
    "org_name": ["ORG_NAME", "Company Name", "VENDOR_NAME", "SUPPLIER NAME", "EMPLOYER", "LEGAL_NAME", "TRADE_NAME", "LAST_EMPLOYER_NAME"],
    "pan": ["PAN", "PAN_NO", "PAN NUMBER", "PANNO", "PAN_CARD_NO"], "aadhaar": ["AADHAAR_CARD_NO", "UID"], "voter": ["EPIC_NO"], "licence": ["DL_NO"],
    "dob": ["DOB", "BIRTH_DT", "BORN_ON"], "gender": ["SEX", "Gender"],
    "phone": ["CONTACT_NO", "MOBILE_NO", "TEL", "CONTACT NUMBER", "VENDOR_CONTACT_NO"], "email": ["MAIL", "E-MAIL", "EMAIL_ID", "MAIL_ID", "EMAIL_ADDRESS"],
    "address": ["ADDR", "ADDRESS", "ADDRESS_LINE_1", "ADDR2", "STREET", "MAILING_ADDRESS", "POSTAL_ADDRESS", "HOME_MAILING_ADDRESS"],
    "city": ["CITY", "TOWN"], "state": ["STATE"], "postal": ["PIN", "PIN_CODE", "PINCODE", "ZIP", "POSTCODE"],
    "gstin": ["GSTIN", "GST_NO"], "inc_date": ["INC_DATE", "DATE_OF_INCORPORATION", "INCORPORATION DATE"],
    "customer_no": ["CUSTOMER_ID", "CUST_NO", "CLIENT CODE"], "employee_no": ["EMP_NO", "EMPLOYEE_ID", "STAFF_CODE"], "vendor_no": ["VENDOR_NO", "SUPPLIER_CODE"],
    "account_no": ["ACCOUNT_NO", "ACCT_NUM", "ACC_NO"], "card_no": ["CARD_NO", "CREDIT_CARD_NUMBER"], "collateral_no": ["COLLATERAL_ID"],
    "other": ["ETHNICITY", "CAPACITY", "STATEMENT_DATE", "BRANCH_NAME", "BANK_NAME", "COUNTRY_NAME", "BIRTH_PLACE", "PLACE_OF_BIRTH", "ADDRESS_TYPE", "XYZADDRESS|country",
              "ACCOUNT_TYPE", "CARD_EXPIRY", "RATION_CARD_NO", "COMPANY_SIZE", "TAX_REF", "SX", "CONTACT_NOTE", "PINNED", "INCOME", "REMARK"],
}


def test_a_type_is_suggested_for_the_usual_column_names():
    names = [name for group in SUGGESTED.values() for name in group]
    got = dict(zip(names, page(f"return {json.dumps(names)}.map(fieldTypes.suggestType);")))
    assert got == {name: kind for kind, group in SUGGESTED.items() for name in group}


def test_a_column_about_somebody_else_is_marked():
    names = ["FATHER_NAME", "EMERGENCY_CONTACT_NO", "GUARANTOR_PAN", "CONTACT_NO", "NAME"]
    assert page(f"return rules.fieldsOf({json.dumps(names)}).map((f) => f.relative);") == [True, True, True, False, False]


# ---------------------------------------------------------------- the rules

def test_the_name_of_an_organization_is_no_part_of_a_persons_name():
    got = page("""const of = (...types) => types.map((type, i) => ({ name: "c" + i, type, relative: false }));
      const names = (fields, one, two) => rules.personNames(fields, [{ values: one }, { values: two }]).names;
      const joint = (fields, one, two) => rules.comparePair(fields, { members: [{ values: one }, { values: two }] }).some((r) => r.joint);
      return [names(of("org_name", "first_name"), ["OAK MILLS", "RAVI"], ["ELM MILLS", "RAVI"]), names(of("org_name"), ["OAK MILLS"], ["ELM MILLS"]),
        joint(of("full_name"), ["RAVI AND MEENA"], ["RAVI"]), joint(of("org_name"), ["RAVI AND MEENA"], ["RAVI"])];""")
    assert got == [["RAVI", "RAVI"], ["OAK MILLS", "ELM MILLS"], True, False]


ENTITIES = ["person", "organization", "vendor", "employee", "account", "card", "collateral", "other"]


def test_an_entity_without_a_preset_gets_the_general_rules():
    got = page(f"""const fields = rules.fieldsOf(["NAME", "PAN"]), pair = {{ members: [0, 1].map(() => ({{ values: ["RAVI NAIR", "ABCPK1234L"] }})) }};
      const results = rules.comparePair(fields, pair);
      return [Object.keys(fieldTypes.ENTITIES), {json.dumps(ENTITIES)}.map((e) => suggest.suggest(rules, fields, pair, results, [], e)), suggest.suggest(rules, fields, pair, results)];""")
    assert got[0] == ENTITIES
    assert got[1][0] == got[2] and got[2]["decision"] == "yes" and got[2]["rule"] == 9
    # The PAN of an account, a card or a collateral is the one of its owner.
    same = {"rule": "G1", "decision": "yes", "confidence": "medium", "reasons": ["General rule G1 Yes: same strong ID, and the names match", "same PAN", "same name"]}
    owner = {"rule": None, "decision": "maybe", "confidence": "low", "reasons": ["No rule applies: not enough information", "same PAN", "same name"]}
    assert got[1][1:] == [same] * 3 + [owner] * 3 + [same]


def test_only_a_person_can_be_a_joint_name():
    got = page("""const file = { attributes: [{ name: "NAME" }], pairs: [{ number: 1, score: 5, decision: null, members: [{ values: ["RAVI AND MEENA"] }, { values: ["RAVI"] }] }] };
      return [undefined, "person", "vendor", "account"].map((e) => { const s = review.createSession(file, rules, undefined, e), item = s.items[0]; s.mark([item], "no", 1); return [s.entity, item.joint, item.conflict, s.noteOf(item)]; });""")
    note = "Apply False Positive Filter in MDM"
    assert got == [["person", True, True, note], ["person", True, True, note], ["vendor", False, False, ""], ["account", False, False, ""]]


# ---------------------------------------------------------------- the profile

def test_a_profile_holds_the_entity():
    got = page("""const usual = profiles.defaultProfile(), of = (more) => { const { entity, ...rest } = JSON.parse(profiles.write(usual)); return JSON.stringify({ ...rest, ...more }); };
      const read = (text) => { try { return profiles.read(text).entity; } catch (e) { return `${e.name}: ${e.message}`; } };
      return [usual.entity, read(profiles.write({ ...usual, entity: "vendor" })), read(of({})), read(of({ entity: "salary" })), read(of({ entity: "constructor" })), read(of({ entity: ["person"] }))];""")
    assert got[:3] == ["person", "vendor", None]
    assert got[3:] == ["PairProfileError: entity must be one of person, organization, vendor, employee, account, card, collateral, other."] * 3


def test_a_column_the_profile_does_not_name_keeps_what_the_user_confirmed():
    got = page("""const p = { ...profiles.defaultProfile(), fields: { B: { type: "pan", relative: false } } }, now = [{ name: "NAME", type: "city", relative: true }, { name: "B", type: "phone", relative: false }];
      return [profiles.fieldsFor(p, ["NAME", "B"], now), profiles.fieldsFor(p, ["NAME", "B"])].map((l) => l.map((f) => [f.type, f.relative]));""")
    assert got == [[["city", True], ["pan", False]], [["full_name", False], ["pan", False]]]


# ---------------------------------------------------------------- the screen

NORTH = ["CUST_FULL_NM", "TAX_REF", "BORN_ON", "SX", "CONTACT_NO", "TOWN", "PIN"]
BLUE = ["SUPPLIER_NAME", "GST_REF", "VENDOR_CODE", "MAIL", "PIN_CODE"]
TWO_CLIENTS = """
const made = (columns, rows) => ({ attributes: columns.map((name) => ({ name })), scoreCounts: null, pairs: rows.map(([one, two, decision], i) => (
  { number: String(i + 1), score: 9 + i, original: 9 + i, decision: decision || null, problem: null, members: [one, two].map((values, m) => ({ memrecno: 10 * i + m, source: "SRC", more: null, values })) })) });
const north = () => made(%s, [
  [["RAVI NAIR", "ABCPK1234L", "1980-01-02", "M", "9812345670", "PUNE", "411001"], ["RAVI NAIR", "ABCPK1234L", "1980-01-02", "M", "9812345671", "PUNE", "411001"]],
  [["ANIL RAO", "ABCPR1234L", "1980-01-02", "M", "9812345672", "PUNE", "411001"], ["ANIL RAO", "ABCPR9876L", "1991-07-02", "M", "9812345673", "PUNE", "411001"], "maybe"]]);
const blue = () => made(%s, [
  [["OAK MILLS", "R1", "V7", "desk@oak.invalid", "411001"], ["OAK MILLS", "R1", "V8", "desk@oak.invalid", "411001"]],
  [["RAVI AND MEENA", "R2", "V9", "a@elm.invalid", "411002"], ["RAVI", "R3", "V5", "b@elm.invalid", "411003"]]]);
let source = north, compares = 0;
const counting = { ...rules, comparePair: (...given) => { compares += 1; return rules.comparePair(...given); } };
const app = mount({ fieldsFirst: true, rules: counting, reader: { ...reader, open: (data) => (data.length === 3 ? reader.open(data) : source()) } });
const at = (key) => one(all((n) => n.reviewKey === key)), has = (key) => all((n) => n.reviewKey === key).length > 0;
const pick = (key, value) => { const n = at(key); n.value = value; fire(n, "change"); };
const tick = (key, on) => { const n = at(key); n.checked = on; fire(n, "change"); };
const types = () => all((n) => String(n.reviewKey).startsWith("field-type:")).map((n) => one(all((o) => o.tagName === "OPTION" && o.selected, n)).value);
const entity = () => one(all((o) => o.tagName === "OPTION" && o.selected, at("fields-entity"))).value;
const states = () => css("pr-field-state").map((n) => n.textContent);
const go = () => click(at("fields-continue"));
const openTab = (name) => click(at("tab:" + name));
const text = () => root.textContent;
const load = async (key, profile, name) => { const input = at(key); input.files = [fileOf(name || "p.json", new TextEncoder().encode(typeof profile === "string" ? profile : JSON.stringify(profile)))];
  fire(input, "change"); await until(() => !css("pr-profile-busy").length); };
const PROFILE = { format: profiles.FORMAT, version: profiles.VERSION, name: "Northwind", fields: { TAX_REF: { type: "pan" }, SX: { type: "gender" } } };
const suggestions = () => { openTab("suggestions"); pick("suggest-from", "low"); return css("pr-suggestion-row").map((n) => n.textContent); };
""" % (json.dumps(NORTH), json.dumps(BLUE))
OPENED = TWO_CLIENTS + "await app.openFile(fileOf()); "


def test_no_rule_runs_before_the_reviewer_continues():
    got = page(OPENED + """const first = [compares, types(), entity(), states(), css("pr-card").length, has("tab:review"), text()];
      go(); return [first, compares > 0, title(), has("fields-continue"), has("tab:review")];""")
    compares, types, entity, states, cards, tabs, text = got[0]
    assert [compares, cards, tabs] == [0, 0, False] and entity == "person"
    assert types == ["full_name", "other", "dob", "other", "phone", "city", "postal"]
    unknown = "Not recognized: compared as plain text"
    assert states == [unknown if t == "other" else "Suggested from the name" for t in types]
    assert "2 pairs, 7 columns" in text and "2 columns were not recognized" in text and all(name in text for name in NORTH)
    assert got[1:] == [True, "Pair 1", False, True]


def test_no_value_of_the_file_is_on_the_fields_screen():
    got = page(OPENED + "return [text(), JSON.stringify(stored)];")
    assert not any(value in got[0] + got[1] for value in ["RAVI", "ABCPK1234L", "1980", "98123", "PUNE", "411001"])
    assert "TAX_REF" not in got[1]


def test_a_corrected_type_decides_what_the_rules_see():
    got = page(OPENED + """go(); const before = suggestions(); click(button("Close file")); await app.openFile(fileOf());
      pick("field-type:1", "pan"); pick("field-type:3", "gender"); const seen = [states()[1], states()[3], types()[1]]; go();
      return [before, seen, suggestions()];""")
    assert len(got[0]) == 1 and "same PAN" not in got[0][0] and "same gender" not in got[0][0]
    assert got[1] == ["Changed by you", "Changed by you", "pan"]
    assert len(got[2]) == 1 and "Yes" in got[2][0] and "SOP 15" in got[2][0] and "same PAN" in got[2][0]


def test_a_column_about_another_person_and_one_that_is_not_used_are_no_evidence():
    got = page(OPENED + """pick("field-type:1", "pan"); tick("field-relative:1", true); pick("field-type:2", "unused"); const seen = states()[1]; go();
      openTab("rules"); click(at("fields-open")); return [seen, types()[2], at("field-relative:1").checked, at("field-relative:0").checked, suggestions()];""")
    assert got[:4] == ["Changed by you", "unused", True, False]
    assert "same PAN" not in got[4][0] and "birth date" not in got[4][0]


def test_an_entity_without_a_preset_is_said_before_and_after():
    got = page(TWO_CLIENTS + """source = blue; await app.openFile(fileOf()); const first = types(); pick("fields-entity", "vendor"); const said = text(); go();
      const row = suggestions(), told = text(); openTab("rules"); const list = one(css("pr-sop")); const boxes = all((n) => n.type === "checkbox", list).length;
      openTab("review"); return [first, said, row, told, list.textContent, boxes, text()];""")
    none = "General rules - not yet confirmed against the SOP"
    assert got[0] == ["org_name", "gstin", "vendor_no", "email", "postal"]
    assert none in got[1] and none in got[3] and none in got[4] and got[5] == 11
    assert len(got[2]) == 2 and "General rulesG7" in got[2][0] and "No rule" in got[2][1] and all("Maybe" in row and "SOP" not in row for row in got[2])
    assert "joint" not in got[6].lower().replace("joint names", "")


def test_the_report_of_an_entity_without_a_preset_names_the_general_rule():
    got = page(TWO_CLIENTS + """source = blue; await app.openFile(fileOf()); pick("fields-entity", "vendor"); go(); press("y");
      openTab("suggestions"); click(button("Review report")); click(button("Export CSV", dialogBox())); return downloads[0][1];""")
    rows = list(csv.DictReader(io.StringIO(got.lstrip("\ufeff"))))
    assert [(r["Suggestion"], r["Confidence"], r["Suggestion rule"], r["Reasons"], r["Final decision"], r["How decided"]) for r in rows] == [
        ("Maybe", "Medium", "G7", "General rule G7 Maybe: the names and a contact or the address are the same, with no date or ID to compare; same email; same postal code; same name", "Yes", "By hand"),
        ("Maybe", "Low", "", "No rule applies: not enough information", "Undecided", "")]


def test_columns_can_be_corrected_later_without_changing_a_decision():
    got = page(OPENED + """go(); press("y"); const saved = saveState(), before = suggestions().length;
      openTab("rules"); click(at("fields-open")); const inTab = at("tab:rules").getAttribute("aria-selected"), n = compares; pick("field-type:1", "pan"); click(button("Cancel")); const same = compares === n;
      click(at("fields-open")); const back = types()[1]; pick("field-type:1", "pan"); go();
      const after = [at("tab:rules").getAttribute("aria-selected"), has("fields-continue"), compares > n, saveState() === saved, text().includes("No decision was changed")];
      return [inTab, same, back, after, before];""")
    assert got[0] == "true" and got[1] is True and got[2] == "other"
    assert got[3] == ["true", False, True, True, True]


def test_letter_keys_decide_nothing_on_the_fields_screen():
    got = page(OPENED + """press("y"); go(); const saved = saveState(); openTab("rules"); click(at("fields-open")); press("y"); press("n"); return [saved, saveState()];""")
    assert got[0] == got[1]


def test_the_next_file_with_these_columns_starts_from_the_confirmed_types():
    got = page(OPENED + """pick("field-type:1", "pan"); pick("fields-entity", "employee"); go(); click(button("Close file")); await app.openFile(fileOf()); const again = [types()[1], states()[1], entity()];
      go(); click(button("Close file")); source = blue; await app.openFile(fileOf()); go(); openTab("rules"); click(button("Save profile")); click(button("Save", dialogBox()));
      return [again, Object.keys(JSON.parse(Buffer.from(downloads[0][1]).toString("utf8")).fields), JSON.parse(Buffer.from(downloads[0][1]).toString("utf8")).entity];""")
    assert got[0] == ["pan", "As you confirmed it before", "employee"]
    assert got[1] == BLUE and got[2] == "employee"          # the columns of the other client are not in this profile


def test_a_profile_loaded_on_the_fields_screen_fills_in_the_types():
    got = page(OPENED + """pick("field-type:5", "district"); await load("profile-open", { ...PROFILE, entity: "account" }); const filled = [types(), states(), entity(), compares, text()]; 
      await load("profile-open", "{}", "notes.json"); const bad = [types()[1], text()]; go(); openTab("rules"); return [filled, bad, css("pr-profile")[0].textContent];""")
    types, states, entity, compares, text = got[0]
    assert types == ["full_name", "pan", "dob", "gender", "phone", "district", "postal"] and entity == "account" and compares == 0
    assert states[1] == states[3] == "From the client profile" and states[5] == "Changed by you" and "Northwind" in text
    assert got[1][0] == "pan" and "notes.json was not loaded" in got[1][1] and "Northwind" in got[2]


def test_a_profile_loaded_later_keeps_the_types_it_does_not_name():
    got = page(OPENED + """pick("field-type:5", "district"); pick("fields-entity", "other"); go(); openTab("rules"); await load("profile-open", PROFILE); click(at("fields-open")); const loaded = [types(), entity()];
      click(button("Cancel")); click(button("Use the default")); const usual = [text().includes("The default profile is in use, with the suggested column types. No decision was changed."), button("Use the default").disabled];
      click(at("fields-open")); return [loaded, usual, types(), entity()];""")
    assert got[0] == [["full_name", "pan", "dob", "gender", "phone", "district", "postal"], "other"]
    assert got[1] == [True, True]
    assert got[2] == ["full_name", "other", "dob", "other", "phone", "city", "postal"] and got[3] == "person"


def test_changed_types_alone_can_be_taken_back():
    got = page(OPENED + """const usual = () => { openTab("rules"); return button("Use the default").disabled; }; go(); const first = usual();
      click(at("fields-open")); pick("field-type:1", "pan"); go(); const second = usual(); click(button("Use the default")); return [first, second, usual()];""")
    assert got == [True, False, True]


def test_a_file_can_be_closed_before_it_is_reviewed():
    got = page(OPENED + """source = blue; await app.openFile(fileOf("second.xls")); const kept = types().length; click(button("Close file"));
      const closed = [css("dropzone").length, has("fields-continue"), compares, css("pr-open-message")[0].textContent];
      await app.openFile(fileOf("second.xls")); return [kept, closed, types().length, text().includes("second.xls")];""")
    assert got == [7, [1, False, 0, ""], 5, True]


def test_a_file_that_cannot_be_read_never_reaches_the_fields_screen():
    got = page(TWO_CLIENTS + """await app.openFile(fileOf("a.csv", new TextEncoder().encode("a,b"))); return [has("fields-continue"), css("pr-open-message")[0].textContent.length > 0, css("dropzone").length];""")
    assert got == [False, True, 1]


def test_a_profile_read_after_the_file_was_closed_is_dropped():
    got = page(OPENED + """let give; const input = at("profile-open"); input.files = [{ name: "a.json", size: 5, arrayBuffer: () => new Promise((done) => { give = done; }) }]; fire(input, "change");
      click(button("Close file")); await app.openFile(fileOf()); give(new TextEncoder().encode(JSON.stringify(PROFILE)).buffer); await pause(30); return [types()[1], css("pr-profile-busy").length, text().includes("Northwind")];""")
    assert got == ["other", 0, False]


def test_the_usual_columns_of_the_test_batches_need_no_correction():
    got = page(f"""return rules.fieldsOf({json.dumps(USUAL)}).map((f) => f.type);""")
    assert "other" not in got
