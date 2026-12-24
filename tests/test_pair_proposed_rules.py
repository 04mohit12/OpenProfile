"""Sample Pair Manager: the proposed rules (rules marked Confirm or Log in docs/pair-review-rules.md).

Each one is a switch that starts off. With all of them off, the suggestions are those of the SOP.
All values are made up.
"""
from __future__ import annotations

import csv
import io
import json

import pytest

from test_pair_fields import BLUEPEAK, JUDGE, NORTHWIND
from test_pair_review import needs_node, page
from test_pair_rule_list import BLANK, LIST, MIXES
from test_pair_suggest import (FAMILY, HUF, JOINT, MDM_NOTE, NAME, SAME_AADHAAR, SAME_DOB, SAME_LICENCE, SAME_PAN, SAME_PHONE, SAME_VOTER, TWO_AADHAARS,
                               TWO_DOBS, TWO_GENDERS, TWO_LICENCES, TWO_PANS, TWO_PASSPORTS, UNFIT)
from test_pair_table import B

pytestmark = needs_node

IDS = ["C6", "C9", "C12", "S1", "P4", "P5", "P6", "P8", "P11"]
ALL = [*IDS, "O5"]                                            # O5 is for entities without a preset
RESULT = {"S1": "maybe", "P4": "yes", "P5": "maybe", "P6": "yes", "P8": "maybe", "P11": "maybe"}
SAME_CUST = ["CIF-1001", "CIF-1001"]
WORDS = """
const more = (phrases, wrong) => { const w = profiles.defaultProfile().words; w.names.phrases = phrases; w.wrongEntity = wrong; rules.useWords(w); };
"""
ON = JUDGE + WORDS + """
const fieldsFor = (types) => types.map((type, i) => ({ name: "column " + i, type, relative: false }));
const pairOf = (fields, given) => ({ members: [0, 1].map((m) => ({ values: fields.map((f) => (given[f.type] ? given[f.type][m] : "")) })) });
const withOn = (given, on, off, entity) => { const fields = fieldsFor(Object.keys(given)), pair = pairOf(fields, given); rules.useCleaning(on);
  return suggest.suggest(rules, fields, pair, rules.comparePair(fields, pair), off || [], entity || "person", on); };
const states = (role, type, pairs) => pairs.map((values) => { const fields = [{ name: "a", type, relative: false }]; return rules.comparePair(fields, { members: values.map((v) => ({ values: [v] })) })[0].state; });
"""


# ---------------------------------------------------------------- the list

def test_every_proposed_rule_has_an_id_and_a_plain_text():
    got = page("return suggest.PROPOSED.map(({ id, result, text }) => [id, result || null, text]);")
    assert [r[0] for r in got] == ALL
    assert {r[0]: r[1] for r in got if r[1]} == RESULT
    assert "turns some No answers into Maybe" in dict((r[0], r[2]) for r in got)["S1"]
    assert len({r[2] for r in got}) == len(ALL) and all(10 < len(r[2]) < 170 and r[2].isascii() for r in got)


def test_the_rules_of_the_sop_are_still_the_sixteen():
    got = page("return [suggest.RULES.length, suggest.RULES.every((r) => r.id.startsWith('SOP ')), suggest.ruleText('P4').length > 10, suggest.canSwitch('P4'), ['P4', 'C9', 'SOP 8', 'P12', 'toString'].map(suggest.isProposed)];")
    assert got == [16, True, True, False, [True, True, False, False, False]]


def test_the_default_profile_turns_no_proposed_rule_on():
    got = page("const p = profiles.defaultProfile(); return [p.rules, p.words.names.phrases, p.words.wrongEntity];")
    assert got == [{"off": []}, [], []]


# ---------------------------------------------------------------- what each rule does. Every case: off, then on.

@pytest.mark.parametrize("given, rule, off, on", [
    # P4: same customer number, the names match
    ({"first_name": NAME, "customer_no": SAME_CUST}, "P4", [14, "maybe", "medium"], ["P4", "yes", "medium"]),
    ({"first_name": NAME, "customer_no": ["CIF-1001", "CIF-2002"]}, "P4", [14, "maybe", "medium"], [14, "maybe", "medium"]),
    ({"first_name": NAME, "customer_no": ["0000", "0000"]}, "P4", [14, "maybe", "medium"], [14, "maybe", "medium"]),              # a placeholder
    ({"first_name": NAME, "customer_no": ["N/A", "N/A"]}, "P4", [14, "maybe", "medium"], [14, "maybe", "medium"]),
    ({"first_name": NAME, "customer_no": SAME_CUST, "pan": TWO_PANS}, "P4", [2, "no", "high"], [2, "no", "high"]),
    ({"first_name": NAME, "customer_no": SAME_CUST, "aadhaar": TWO_AADHAARS}, "P4", [14, "maybe", "low"], [14, "maybe", "low"]),
    ({"first_name": NAME, "customer_no": SAME_CUST, "licence": TWO_LICENCES}, "P4", [14, "maybe", "low"], ["P4", "yes", "medium"]),
    ({"first_name": NAME, "customer_no": SAME_CUST, "dob": TWO_DOBS}, "P4", [4, "no", "high"], [4, "no", "high"]),
    ({"first_name": NAME, "customer_no": SAME_CUST, "gender": TWO_GENDERS}, "P4", [14, "maybe", "medium"], [14, "maybe", "medium"]),
    ({"first_name": UNFIT, "customer_no": SAME_CUST}, "P4", [14, "maybe", "low"], [14, "maybe", "low"]),
    ({"first_name": JOINT, "customer_no": SAME_CUST}, "P4", [16, "no", "high"], [16, "no", "high"]),
    ({"first_name": HUF, "customer_no": SAME_CUST}, "P4", [1, "no", "medium"], [1, "no", "medium"]),
    ({"first_name": NAME, "customer_no": SAME_CUST, "pan": SAME_PAN}, "P4", [9, "yes", "high"], [9, "yes", "high"]),
    # P5: same customer number, clearly different names
    ({"first_name": FAMILY, "customer_no": SAME_CUST}, "P5", [6, "no", "medium"], ["P5", "maybe", "medium"]),
    ({"first_name": FAMILY, "customer_no": ["1", "2"]}, "P5", [6, "no", "medium"], [6, "no", "medium"]),
    ({"first_name": FAMILY, "customer_no": SAME_CUST, "dob": TWO_DOBS}, "P5", [4, "no", "high"], [4, "no", "high"]),
    ({"first_name": FAMILY, "customer_no": SAME_CUST, "pan": TWO_PANS}, "P5", [2, "no", "high"], [2, "no", "high"]),
    # P6: same licence, voter ID or Aadhaar, the names match
    ({"first_name": NAME, "licence": SAME_LICENCE}, "P6", [14, "maybe", "medium"], ["P6", "yes", "medium"]),
    ({"first_name": NAME, "voter": SAME_VOTER}, "P6", [14, "maybe", "medium"], ["P6", "yes", "medium"]),
    ({"first_name": NAME, "kyc": SAME_AADHAAR}, "P6", [14, "maybe", "medium"], ["P6", "yes", "medium"]),
    ({"first_name": NAME, "voter": SAME_VOTER, "aadhaar": TWO_AADHAARS}, "P6", [14, "maybe", "low"], [14, "maybe", "low"]),
    ({"first_name": NAME, "voter": SAME_VOTER, "gender": TWO_GENDERS}, "P6", [8, "maybe", "low"], [8, "maybe", "low"]),
    ({"first_name": UNFIT, "voter": SAME_VOTER}, "P6", [10, "maybe", "low"], [10, "maybe", "low"]),
    # P8: different passports are Maybe, not No
    ({"first_name": NAME, "passport": TWO_PASSPORTS}, "P8", [7, "no", "medium"], ["P8", "maybe", "medium"]),
    ({"first_name": FAMILY, "passport": TWO_PASSPORTS}, "P8", [6, "no", "high"], [6, "no", "high"]),
    ({"first_name": NAME, "passport": TWO_PASSPORTS, "pan": SAME_PAN}, "P8", [9, "yes", "high"], [9, "yes", "high"]),
    # P11: name and birth date only
    ({"first_name": NAME, "dob": SAME_DOB}, "P11", [11, "yes", "medium"], ["P11", "maybe", "medium"]),
    ({"first_name": NAME, "dob": SAME_DOB, "phone": SAME_PHONE}, "P11", [11, "yes", "high"], [11, "yes", "high"]),
    ({"first_name": NAME, "dob": SAME_DOB, "city": ["PUNE", "PUNE"]}, "P11", [11, "yes", "medium"], [11, "yes", "medium"]),
    ({"first_name": NAME, "dob": SAME_DOB, "customer_no": SAME_CUST}, "P11", [11, "yes", "medium"], [11, "yes", "medium"]),
])
def test_a_proposed_rule_decides_only_when_it_is_on(given, rule, off, on):
    got = page(ON + f"return [withOn({json.dumps(given)}, []), withOn({json.dumps(given)}, [{json.dumps(rule)}])].map((s) => [s.rule, s.decision, s.confidence]);")
    assert got == [off, on]


def test_a_proposed_yes_is_held_back_by_a_rule_that_is_off():
    given = {"first_name": NAME, "customer_no": SAME_CUST, "pan": TWO_PANS}
    got = page(ON + f"const s = withOn({json.dumps(given)}, ['P4'], ['SOP 2']); return [s.rule, s.decision, s.reasons[0]];")
    assert got == [14, "maybe", "Not in the SOP, so Maybe: rule SOP 2 is off, and a rule that is off never makes a pair Yes"]


def test_a_proposed_rule_names_itself_and_no_value():
    given = {"first_name": NAME, "customer_no": SAME_CUST}
    got = page(ON + f"return withOn({json.dumps(given)}, ['P4']).reasons;")
    assert got == ["Proposed rule P4 Yes: same customer number, and the names match", "same customer number", "same name"]


def test_a_joint_name_keeps_its_note_with_every_proposed_rule_on():
    given = {"first_name": JOINT, "customer_no": SAME_CUST, "voter": SAME_VOTER}
    got = page(ON + f"const s = withOn({json.dumps(given)}, {json.dumps(IDS)}); return [s.decision, s.confidence, s.reasons.pop()];")
    assert got == ["no", "high", MDM_NOTE]


# ---------------------------------------------------------------- S1: a person record that is no person

@pytest.mark.parametrize("names, expected", [
    (["ACME TRADERS", "ACME TRADERS"], ["S1", "maybe", "medium"]), (["RAVI SHAH", "Suspense  Account RAVI SHAH"], ["S1", "maybe", "medium"]),
    (["TRADERSON SHAH", "TRADERSON SHAH"], [14, "maybe", "medium"]),                                            # whole words only
    (["ACCOUNT SUSPENSE", "ACCOUNT SUSPENSE"], [14, "maybe", "medium"]),
])
def test_words_of_the_profile_mark_a_wrong_entity(names, expected):
    got = page(ON + f"more([], ['TRADERS', 'SUSPENSE ACCOUNT']); const s = withOn({json.dumps({'first_name': names})}, ['S1']); return [[s.rule, s.decision, s.confidence], s.reasons.join('; ')];")
    assert got[0] == expected and ("wrong entity" in got[1]) == (expected[0] == "S1")


def test_a_wrong_entity_never_hides_different_pans():
    got = page(ON + f"more([], ['TRADERS']); const of = (pan) => withOn({{ first_name: ['ACME TRADERS', 'ACME TRADERS'], pan }}, ['S1']).rule; return [of({json.dumps(TWO_PANS)}), of({json.dumps(SAME_PAN)})];")
    assert got == [2, "S1"]


# ---------------------------------------------------------------- C6, C9, C12: cleaning

def test_noise_phrases_are_left_out_as_whole_phrases():
    names = [["RAVI SHAH MINOR ACCOUNT", "RAVI SHAH"], ["RAVI SHAH (minor  account)", "RAVI SHAH"], ["RAVI MINOR SHAH", "RAVI SHAH"], ["MINOR ACCOUNTANT SHAH", "MINOR SHAH"], ["MINOR ACCOUNT", "MINOR ACCOUNT"]]
    got = page(ON + f"""more(['MINOR ACCOUNT', 'ACCOUNT'], []); const say = () => {json.dumps(names)}.map(([x, y]) => {{ const r = rules.compareValues("name", x, y); return [r.state, rules.nameParts(x).words.join(" ")]; }});
      const off = say(); rules.useCleaning(["C6"]); const on = say(); rules.useCleaning([]); return [off, on, JSON.stringify(say()) === JSON.stringify(off)];""")
    assert [w for _, w in got[0]] == ["RAVI SHAH MINOR ACCOUNT", "RAVI SHAH MINOR ACCOUNT", "RAVI MINOR SHAH", "MINOR ACCOUNTANT SHAH", "MINOR ACCOUNT"]
    assert [w for _, w in got[1]] == ["RAVI SHAH", "RAVI SHAH", "RAVI MINOR SHAH", "MINOR ACCOUNTANT SHAH", ""]
    assert got[1][0][0] == "exact" and got[1][4][0] == "none" and got[2] is True


NUMBERS = [["MH-12 77", "MH1277"], ["mh 1277", "MH-1277"], ["12-34", "12-35"], ["-", "- -"], ["N/A", "N/A"], ["Not Available", "NA"]]


@pytest.mark.parametrize("kind", ["customer_no", "employee_no", "vendor_no", "account_no", "card_no", "collateral_no", "gstin"])
def test_numbers_are_compared_without_spaces_and_hyphens(kind):
    got = page(ON + f"const say = () => states('other', '{kind}', {json.dumps(NUMBERS)}); const off = say(); rules.useCleaning(['C9']); return [off, say()];")
    assert got[0][:4] == ["different", "different", "different", "none"]
    assert got[1] == ["similar", "similar", "different", "none", "none", got[0][5]]


def test_other_columns_and_the_real_ids_are_read_as_before():
    got = page(ON + """const say = () => [states("other", "other", [["A-1", "A1"]]), states("licence", "licence", [["MH-12 2011 0012345", "mh1220110012345"]]), states("city", "city", [["NEW-TOWN", "NEW TOWN"]])];
      const off = say(); rules.useCleaning(["C9", "C6", "C12"]); return [off, say()];""")
    assert got[0] == got[1] and got[0][0] == ["different"] and got[0][1] == ["exact"]


def test_gender_o_counts_as_not_known():
    got = page(ON + """const say = () => states("gender", "gender", [["O", "M"], ["Other", "F"], ["M", "F"], ["O", "O"]]); const off = say(); rules.useCleaning(["C12"]); return [off, say()];""")
    assert got == [["conflict", "conflict", "conflict", "none"], ["none", "none", "conflict", "none"]]


# ---------------------------------------------------------------- in the rules file, but done without a switch

def test_more_noise_words_need_no_switch():
    """C5: the tags of the client profile take any word."""
    got = page(ON + "const w = profiles.defaultProfile().words; w.names.tags.push('MINOR'); rules.useWords(w); return [rules.nameParts('RAVI SHAH MINOR').words, withOn({ first_name: ['RAVI SHAH MINOR', 'RAVI SHAH'], pan: ['ABCPK1234L', 'ABCPK1234L'] }, []).rule];")
    assert got == [["RAVI", "SHAH"], 9]


def test_two_equal_addresses_count_once():
    """C11: home and mailing address are one piece of evidence."""
    got = page(ON + """const single = [{ name: "n", type: "first_name" }, { name: "p", type: "phone" }, { name: "h", type: "address" }], two = [...single, { name: "m", type: "address" }];
      const ask = (fields) => { const values = ["RAVI SHAH", "9812345670", "12 LAKE ROAD PUNE", "12 LAKE ROAD PUNE"].slice(0, fields.length), pair = { members: [{ values }, { values }] }; return suggest.suggest(rules, fields, pair, rules.comparePair(fields, pair)); };
      return [ask(single), ask(two)];""")
    assert got[0] == got[1] and got[0]["rule"] == 15


def test_one_number_under_two_kinds_of_id_is_no_match():
    """P7: the same characters in a passport and a voter column are not compared."""
    got = page(ON + """const fields = [{ name: "a", type: "first_name" }, { name: "b", type: "kyc" }], pair = { members: ["K1234567", "ABX1234567"].map((id) => ({ values: ["RAVI SHAH", id] })) };
      const r = rules.comparePair(fields, pair); return [r[1].state, r[1].note, suggest.suggest(rules, fields, pair, r).rule];""")
    assert got == ["none", "different kinds of ID", 14]


# ---------------------------------------------------------------- nothing changes while they are off

def test_with_all_of_them_off_no_random_pair_changes():
    got = page(MIXES + """const bad = mixes.filter((m) => JSON.stringify(ask(m)) !== JSON.stringify(suggest.suggest(rules, m.fields, m.pair, m.results, [], "person", [])));
      return [mixes.length, bad.length, mixes.filter((m) => !/^SOP /.test(suggest.ruleId(ask(m).rule))).length];""")
    assert got == [3002, 0, 0]


def test_a_proposed_rule_never_overrules_a_no_that_the_owner_wants_kept():
    """Joint name, HUF, different PANs and different birth dates stay No, whatever is on."""
    got = page(MIXES + f"""const on = {json.dumps(IDS)}, bad = []; let yes = 0;
      for (const m of mixes) {{ m.fields.push({{ name: "c", type: "customer_no", relative: false }}); for (const x of m.pair.members) x.values.push("CIF-1");
        const results = rules.comparePair(m.fields, m.pair), was = suggest.suggest(rules, m.fields, m.pair, results), now = suggest.suggest(rules, m.fields, m.pair, results, [], "person", on);
        yes += now.decision === "yes" && was.decision !== "yes"; if ([1, 16, 2, 4].includes(was.rule) && JSON.stringify(was) !== JSON.stringify(now)) bad.push([was, now]); }}
      return [bad.slice(0, 2), yes > 50];""")
    assert got == [[], True]


# ---------------------------------------------------------------- what is missing

@pytest.mark.parametrize("types, rule, expected", [
    (["first_name"], "P4", "this file has no customer number column"), (["first_name", "customer_no"], "P4", ""),
    (["first_name", "passport"], "P6", "this file has no Aadhaar, driving licence or voter ID column"), (["first_name", "kyc"], "P6", ""),
    (["first_name"], "C9", "this file has no number column such as a customer or account number"), (["card_no"], "C9", ""),
    (["first_name"], "C12", "this file has no gender column"),
    (["org_name", "pan"], "O5", "this file has no GSTIN column"), (["gstin"], "O5", ""),
    (["first_name"], "C6", "the client profile has no noise phrases"), (["first_name"], "S1", "the client profile has no words for a wrong entity"),
])
def test_what_a_proposed_rule_misses(types, rule, expected):
    got = page(ON + f"return suggest.missingFor(suggest.PROPOSED.find((r) => r.id === '{rule}'), fieldsFor({json.dumps(types)}), rules);")
    assert got == expected


# ---------------------------------------------------------------- the profile

def test_the_switches_that_are_on_are_part_of_the_profile():
    given = {**BLANK, "rules": {"on": ["p4", "C9", "P4"]}, "words": {"names": {"phrases": ["minor  account"]}, "wrongEntity": ["Traders"]}}
    got = page(f"const p = profiles.read({json.dumps(json.dumps(given))}); return [p.rules, profiles.read(profiles.write(p)).rules, p.words.names.phrases, p.words.wrongEntity];")
    assert got == [{"off": [], "on": ["P4", "C9"]}] * 2 + [["MINOR ACCOUNT"], ["TRADERS"]]


@pytest.mark.parametrize("words, message", [
    ({"names": {"phrases": ["--"]}}, "names.phrases: entry 1 must be a word or phrase"), ({"wrongEntity": [5]}, "wrongEntity: entry 1 must be a word or phrase"),
])
def test_a_profile_with_a_wrong_phrase_is_refused(words, message):
    got = page(f"try {{ profiles.read({json.dumps(json.dumps({**BLANK, 'words': words}))}); return 'read'; }} catch (error) {{ return error.message; }}")
    assert message in got


# ---------------------------------------------------------------- the screen

TOOLS = """
const usedTypes = (types) => ({ attributes: types.map((t, i) => ({ name: "COL_" + i })), scoreCounts: null });
const PROFILE = (types, more) => ({ format: "openprofile-pair-profile", version: 1, name: "Northwind", fields: Object.fromEntries(types.map((type, i) => ["COL_" + i, { type }])), ...more });
const at = (key) => one(all((n) => n.reviewKey === key));
const rowsFor = (types, pairs) => ({ ...usedTypes(types), pairs: pairs.map(([a, b], i) => ({ number: String(i + 1), score: 5, original: 5, decision: null, problem: null, members: [a, b].map((values) => ({ memrecno: 1, source: "SRC", more: null, values })) })) });
const start = async (file, profile) => { const app = mount({ fieldsFirst: true, reader: { ...reader, open: () => file } }); await app.openFile(fileOf());
  const load = at("profile-open"); load.files = [fileOf("n.pair-profile.json", new TextEncoder().encode(JSON.stringify(profile)))]; fire(load, "change"); await until(() => !css("pr-profile-busy").length);
  const go = all((n) => n.reviewKey === "fields-continue"); if (go.length) click(go[0]); };
const show = (name) => click(at("tab:" + name.toLowerCase()));
const given = () => { show("Suggestions"); at("suggest-from").value = "low"; fire(at("suggest-from"), "change"); return css("pr-suggestion-row").map((n) => n.textContent); };
const flip = (id, on) => { show("Rules"); const b = at("rule-on:" + id); b.checked = on; fire(b, "change"); };
"""


def test_the_rules_tab_lists_them_apart_and_all_are_off():
    got = page(LIST + """openTab("Rules"); const list = one(css("pr-proposed")), items = all((n) => n.tagName === "LI", list);
      return [items.map((n) => n.children[1].textContent), items.map((n) => all((x) => x.tagName === "INPUT", n)[0].checked), list.textContent, all((n) => n.tagName === "INPUT", ruleList()).length];""", B)
    assert got[0] == IDS and got[1] == [False] * len(IDS) and got[3] == 16
    assert "Proposed rules" in got[2] and "Off: this file has no customer number column" in got[2] and "Off: the client profile has no noise phrases" in got[2]


def test_a_switch_works_on_the_open_file_and_touches_no_decision():
    types = ["first_name", "customer_no"]
    rows = [[["RAVI SHAH", "CIF-1"], ["RAVI SHAH", "CIF-1"]], [["ANIL RAO", "CIF 2"], ["ANIL RAO", "CIF-2"]], [["OM NAIR", "CIF-3"], ["OM NAIR", "CIF-3"]]]
    got = page(TOOLS + f"""await start(rowsFor({json.dumps(types)}, {json.dumps(rows)}), PROFILE({json.dumps(types)})); show("Review"); press("n"); const before = given(), n = css("pr-progress-text")[0].textContent;
      flip("P4", true); const said = message(), on = given(); flip("C9", true); const clean = given(); flip("P4", false); flip("C9", false); const back = given(); show("Review");
      return [before.length, said, on, clean, JSON.stringify(back) === JSON.stringify(before), css("pr-progress-text")[0].textContent === n];""")
    assert got[0] == 2 and got[1] == "Rule P4 is on. No decision was changed."
    assert ["P4" in row for row in got[2]] == [True, False] or ["P4" in row for row in got[2]] == [False, True]
    assert all("P4" in row and "Yes" in row for row in got[3]) and got[4:] == [True, True]


@pytest.mark.parametrize("names", [NORTHWIND, BLUEPEAK])
def test_two_clients_with_other_column_names_get_the_same(names):
    types = ["first_name", "customer_no", "licence"]
    given = {"first_name": NAME, "customer_no": SAME_CUST, "licence": TWO_LICENCES}
    got = page(ON + f"""const fields = {json.dumps(names[:3])}.map((name, i) => ({{ name, type: {json.dumps(types)}[i], relative: false }})), pair = pairOf(fields, {json.dumps(given)});
      return suggest.suggest(rules, fields, pair, rules.comparePair(fields, pair), [], "person", ["P4"]);""")
    assert [got["rule"], got["decision"]] == ["P4", "yes"]


def test_the_switches_are_saved_loaded_and_reset():
    got = page(TOOLS + """const types = ["first_name", "customer_no"]; await start(rowsFor(types, [[["RAVI SHAH", "CIF 1"], ["RAVI SHAH", "CIF-1"]]]), PROFILE(types, { rules: { on: ["P4", "C9"] } }));
      const loaded = given(); show("Rules"); click(button("Save profile")); const told = dialogBox().textContent; click(button("Save", dialogBox())); const made = JSON.parse(downloads[downloads.length - 1][1]).rules;
      click(button("Use the default")); return [loaded, told, made, at("rule-on:P4").checked];""")
    assert "P4" in got[0][0] and got[2] == {"off": [], "on": ["P4", "C9"]} and got[3] is False
    assert "the rules that are turned on or off" in got[1]


@pytest.mark.parametrize("rule", ["P12", "SOP 8"])
def test_a_profile_that_turns_on_an_unknown_rule_is_refused(rule):
    got = page(LIST + f"""return await profileOpen({json.dumps({**BLANK, "rules": {"on": ["P4", rule]}})});""", B)
    assert f"It turns on {rule}, which this app does not have or cannot turn on. Nothing changed." in got and "In use: Default" in got


def test_the_report_names_the_proposed_rule():
    got = page(TOOLS + """const types = ["first_name", "customer_no"]; await start(rowsFor(types, [[["RAVI SHAH", "CIF-1"], ["RAVI SHAH", "CIF-1"]]]), PROFILE(types, { rules: { on: ["P4"] } }));
      show("Suggestions"); click(button("Review report")); click(button("Export CSV", dialogBox())); return downloads[downloads.length - 1][1];""")
    row = list(csv.DictReader(io.StringIO(got.lstrip("\ufeff"))))[0]
    assert [row["Suggestion"], row["Confidence"], row["Suggestion rule"]] == ["Yes", "Medium", "P4"]
