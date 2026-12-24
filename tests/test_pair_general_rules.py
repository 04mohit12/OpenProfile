"""Sample Pair Manager: the general rules G1 to G11 and the layers.

They stay on under every preset and decide only the pairs the preset leaves undecided. Without a preset they decide
every pair. All values are made up.
"""
from __future__ import annotations

import csv
import io
import json

import pytest

from test_pair_opening import TWO_CLIENTS
from test_pair_proposed_rules import ON, TOOLS
from test_pair_review import needs_node, page
from test_pair_rule_list import LIST, MIXES
from test_pair_suggest import (SAME_AADHAAR, SAME_DOB, SAME_LICENCE, SAME_PAN, SAME_PHONE, TWO_AADHAARS, TWO_DOBS, TWO_GENDERS, TWO_LICENCES,
                               TWO_PANS, TWO_PASSPORTS)
from test_pair_table import B

pytestmark = needs_node

IDS = [f"G{n}" for n in range(1, 12)]
RESULT = ["yes", "maybe", "no", "maybe", "maybe", "yes", "maybe", "maybe", "no", "no", "no"]
LINE = "General rules - not yet confirmed against the SOP"
NONE = [None, "maybe", "low"]
ORG = ["OAK MILLS", "OAK MILLS"]
TWO_ORGS = ["OAK MILLS", "ELM TRADERS"]
GSTIN = ["27ABCPK1234L1Z5", "27ABCPK1234L1Z5"]
NO = ["K-501", "K-501"]
TWO_NOS = ["K-501", "K-777"]
ZIP = ["411001", "411001"]
ASK = ON + """
const ask = (given, entity, off, on) => withOn(given, on || [], off || [], entity);
const short = (s) => [s.rule, s.decision, s.confidence];
const turned = (given) => Object.fromEntries(Object.entries(given).map(([type, [a, b]]) => [type, [b, a]]));
"""


# ---------------------------------------------------------------- the list and the layers

def test_the_eleven_general_rules():
    got = page("return suggest.GENERAL.map(({ id, result, text }) => [id, result, text]);")
    assert sorted((r[0] for r in got), key=lambda i: int(i[1:])) == IDS
    assert [dict((r[0], r[1]) for r in got)[i] for i in IDS] == RESULT
    assert len({r[2] for r in got}) == 11 and all(10 < len(r[2]) < 170 and r[2].isascii() for r in got)


def test_every_suggestion_has_a_layer():
    got = page("return ['SOP 8', 'P4', 'S1', 'G3', ''].map(suggest.layerOf);")
    assert got == ["Person preset"] * 3 + ["General rules", "No rule"]


def test_the_general_rules_stand_under_every_preset():
    got = page("return Object.keys(fieldTypes.ENTITIES).map((e) => suggest.orderOf(e).map((r) => r.id));")
    general = got[1]
    assert sorted(general) == sorted(IDS) and all(order == general for order in got[1:])
    assert got[0][-11:] == general and not set(got[0][:-11]) & set(IDS)


def test_a_person_never_reaches_them():
    """SOP 14 gives every pair that is left Maybe, so the general rules never decide a pair of persons."""
    got = page(MIXES + f"""return [mixes.filter((m) => /^G/.test(suggest.suggest(rules, m.fields, m.pair, m.results, [], "person", {json.dumps(["P4", "P6", "P11"])}).rule)).length,
      mixes.filter((m) => JSON.stringify(ask(m)) !== JSON.stringify(ask(m, ["G1", "G3", "G6"]))).length, mixes.length];""")
    assert got == [0, 0, 3002]


# ---------------------------------------------------------------- what each rule does

@pytest.mark.parametrize("entity, given, expected", [
    # G1: same strong ID, the name agrees or there is no name column
    ("vendor", {"org_name": ORG, "gstin": GSTIN}, ["G1", "yes", "medium"]),
    ("vendor", {"org_name": ORG, "vendor_no": NO}, ["G1", "yes", "medium"]),
    ("vendor", {"gstin": GSTIN}, ["G1", "yes", "medium"]),
    ("organization", {"org_name": ORG, "pan": SAME_PAN}, ["G1", "yes", "medium"]),
    ("employee", {"full_name": ["RAVI NAIR", "NAIR RAVI"], "employee_no": NO}, ["G1", "yes", "medium"]),
    ("employee", {"full_name": ["RAVI NAIR", "RAVI NAIR"], "aadhaar": SAME_AADHAAR}, ["G1", "yes", "medium"]),
    ("account", {"account_no": NO}, ["G1", "yes", "medium"]),
    ("card", {"card_no": NO}, ["G1", "yes", "medium"]),
    ("collateral", {"collateral_no": NO}, ["G1", "yes", "medium"]),
    ("other", {"customer_no": NO}, ["G1", "yes", "medium"]),
    ("vendor", {"org_name": ORG, "vendor_no": ["0000", "0000"]}, ["G8", "maybe", "medium"]),                   # a placeholder is blank
    ("vendor", {"org_name": ["OAK MILLS", ""], "vendor_no": NO}, NONE),                                        # there is a name column, but it is blank
    ("employee", {"full_name": ["RAVI NAIR", "RAVI NAIR"], "employee_no": NO, "dob": TWO_DOBS}, NONE),         # the evidence disagrees
    ("employee", {"full_name": ["RAVI NAIR", "RAVI NAIR"], "employee_no": NO, "gender": TWO_GENDERS}, NONE),
    # G2: same strong ID, the names differ
    ("vendor", {"org_name": TWO_ORGS, "gstin": GSTIN}, ["G2", "maybe", "medium"]),
    ("employee", {"full_name": ["RAVI NAIR", "ANIL RAO"], "employee_no": NO}, ["G2", "maybe", "medium"]),
    # G3: different strong IDs. Customer, employee and vendor numbers are left out
    ("organization", {"org_name": ORG, "pan": TWO_PANS}, ["G3", "no", "medium"]),
    ("vendor", {"org_name": ORG, "gstin": ["27ABCPK1234L1Z5", "27ABCPR9876L1Z5"]}, ["G3", "no", "medium"]),
    ("vendor", {"org_name": ORG, "gstin": ["27ABCPK1234L1Z5", "29ABCPK1234L1Z5"]}, NONE),                      # two states, one PAN inside
    ("vendor", {"org_name": ORG, "gstin": ["27ABCPK1234L1Z5", "APPLIED FOR"]}, ["G8", "maybe", "medium"]),      # no GSTIN on one side
    ("account", {"account_no": TWO_NOS, "customer_no": NO}, ["G3", "no", "medium"]),
    ("card", {"card_no": TWO_NOS}, ["G3", "no", "medium"]),
    ("collateral", {"collateral_no": TWO_NOS}, ["G3", "no", "medium"]),
    ("account", {"account_no": ["MH-12 77", "MH1277"]}, NONE),                                                 # written differently is not different
    ("other", {"org_name": ORG, "customer_no": TWO_NOS}, ["G8", "maybe", "medium"]),
    ("employee", {"full_name": ORG, "employee_no": TWO_NOS}, ["G8", "maybe", "medium"]),
    ("vendor", {"org_name": ORG, "vendor_no": TWO_NOS, "gstin": GSTIN}, ["G1", "yes", "medium"]),
    # G4: one strong ID agrees, another differs. A passport, licence or voter ID does not count
    ("vendor", {"org_name": ORG, "gstin": GSTIN, "pan": TWO_PANS}, ["G4", "maybe", "medium"]),
    ("employee", {"full_name": ORG, "employee_no": NO, "aadhaar": TWO_AADHAARS}, ["G4", "maybe", "medium"]),
    ("account", {"account_no": NO, "pan": TWO_PANS}, ["G4", "maybe", "medium"]),
    ("employee", {"full_name": ORG, "pan": SAME_PAN, "passport": TWO_PASSPORTS}, ["G1", "yes", "medium"]),
    ("employee", {"full_name": ORG, "employee_no": NO, "licence": TWO_LICENCES}, ["G1", "yes", "medium"]),
    # G5: only a weak ID differs
    ("employee", {"full_name": ORG, "passport": TWO_PASSPORTS}, ["G5", "maybe", "medium"]),
    ("employee", {"full_name": ORG, "licence": TWO_LICENCES, "dob": SAME_DOB, "phone": SAME_PHONE}, ["G5", "maybe", "medium"]),
    # G6: name and date, and contact or address
    ("employee", {"full_name": ORG, "dob": SAME_DOB, "phone": SAME_PHONE}, ["G6", "yes", "medium"]),
    ("vendor", {"org_name": ORG, "inc_date": ["2001-04-01", "01/04/2001"], "postal": ZIP}, ["G6", "yes", "medium"]),
    ("employee", {"full_name": ORG, "dob": SAME_DOB, "phone": SAME_PHONE, "gender": TWO_GENDERS}, NONE),
    ("employee", {"full_name": ORG, "dob": SAME_DOB}, NONE),
    # G6 for an account, card or collateral: only the owner is the same, so Maybe, Low. Its own number decides
    ("account", {"full_name": ORG, "dob": SAME_DOB, "phone": SAME_PHONE}, ["G6", "maybe", "low"]),
    ("card", {"full_name": ORG, "dob": SAME_DOB, "postal": ZIP, "card_no": ["K-501", ""]}, ["G6", "maybe", "low"]),
    ("collateral", {"org_name": ORG, "inc_date": SAME_DOB, "phone": SAME_PHONE}, ["G6", "maybe", "low"]),
    ("account", {"full_name": ORG, "dob": SAME_DOB, "phone": SAME_PHONE, "customer_no": NO, "pan": SAME_PAN}, ["G6", "maybe", "low"]),
    ("account", {"full_name": ORG, "dob": SAME_DOB, "phone": SAME_PHONE, "account_no": NO}, ["G1", "yes", "medium"]),
    ("account", {"full_name": ORG, "dob": SAME_DOB, "phone": SAME_PHONE, "account_no": TWO_NOS}, ["G3", "no", "medium"]),
    ("card", {"full_name": ORG, "dob": SAME_DOB, "phone": SAME_PHONE, "card_no": TWO_NOS, "customer_no": NO}, ["G3", "no", "medium"]),
    ("collateral", {"full_name": ORG, "dob": SAME_DOB, "phone": SAME_PHONE, "collateral_no": TWO_NOS}, ["G3", "no", "medium"]),
    ("account", {"full_name": ORG, "phone": SAME_PHONE}, ["G7", "maybe", "low"]),                             # less of the owner is the same
    ("card", {"full_name": ORG}, ["G8", "maybe", "low"]),
    # G7: name and contact or address, no date and no ID to compare
    ("vendor", {"org_name": ORG, "phone": SAME_PHONE}, ["G7", "maybe", "medium"]),
    ("vendor", {"org_name": ORG, "postal": ZIP, "inc_date": ["2001-04-01", ""]}, ["G7", "maybe", "medium"]),
    # G8: only the name
    ("vendor", {"org_name": ORG}, ["G8", "maybe", "medium"]),
    ("vendor", {"org_name": ORG, "phone": ["9812345670", ""]}, ["G8", "maybe", "medium"]),
    # G9: name agrees, dates differ, no ID agrees
    ("employee", {"full_name": ORG, "dob": TWO_DOBS, "phone": SAME_PHONE}, ["G9", "no", "medium"]),
    ("vendor", {"org_name": ORG, "inc_date": ["2001-04-01", "2015-09-30"]}, ["G9", "no", "medium"]),
    ("employee", {"full_name": ORG, "dob": TWO_DOBS, "licence": SAME_LICENCE}, NONE),
    # G10: only contact or address, the names differ
    ("vendor", {"org_name": TWO_ORGS, "phone": SAME_PHONE}, ["G10", "no", "medium"]),
    ("vendor", {"org_name": TWO_ORGS, "postal": ZIP}, ["G10", "no", "medium"]),
    ("employee", {"full_name": ["RAVI NAIR", "ANIL RAO"], "phone": SAME_PHONE, "dob": SAME_DOB}, NONE),
    ("vendor", {"org_name": ["OAK MILLS", "OAK TRADERS"], "phone": SAME_PHONE}, NONE),                          # they share a word
    ("vendor", {"org_name": ["M/S OAK MILLS PVT. LTD.", "ELM TRADERS PRIVATE LTD"], "phone": SAME_PHONE}, ["G10", "no", "medium"]),   # only noise words are shared
    ("vendor", {"org_name": ["OAK & CO", "ELM & CO"], "phone": SAME_PHONE}, ["G10", "no", "medium"]),
    ("vendor", {"org_name": ["OAK ENTERPRISES INDIA LIMITED", "ELM ENTERPRISES"], "postal": ZIP}, ["G10", "no", "medium"]),
    ("vendor", {"org_name": ["M/S OAK MILLS PVT LTD", "OAK TRADERS LTD"], "phone": SAME_PHONE}, NONE),          # OAK is shared
    ("vendor", {"org_name": ["OAK MILLS", "ELM INDIAN TRADERS"], "phone": SAME_PHONE}, ["G10", "no", "medium"]),  # whole words only
    ("vendor", {"org_name": ["INDIA PVT LTD", "ELM TRADERS"], "phone": SAME_PHONE}, NONE),                      # no word is left on one side
    ("employee", {"full_name": ["RAVI NAIR", "RAVI RAO"], "phone": SAME_PHONE}, NONE),                         # the same first name
    # G11: only the ID of the owner
    ("account", {"customer_no": NO}, ["G11", "no", "medium"]),
    ("card", {"account_no": NO, "card_no": ["K-1", ""]}, ["G11", "no", "medium"]),
    ("collateral", {"pan": SAME_PAN}, ["G11", "no", "medium"]),
    ("account", {"full_name": ORG, "customer_no": NO}, NONE),                                                  # the name agrees as well
    # nothing applies
    ("vendor", {"org_name": TWO_ORGS}, NONE), ("other", {"other": NO}, NONE), ("vendor", {"org_name": ["", ""]}, NONE),
])
def test_a_general_rule(entity, given, expected):
    got = page(ASK + f"const g = {json.dumps(given)}; return [ask(g, '{entity}'), ask(turned(g), '{entity}')].map(short);")
    assert got == [expected, expected]


STATES = ["27ABCPK1234L1Z5", "29ABCPK1234L1Z5"]             # two GSTINs, one PAN inside


@pytest.mark.parametrize("entity, given, off, on", [
    ("vendor", {"org_name": ORG, "gstin": STATES}, NONE, ["G1", "yes", "medium"]),
    ("organization", {"gstin": STATES}, NONE, ["G1", "yes", "medium"]),
    ("vendor", {"org_name": TWO_ORGS, "gstin": STATES}, NONE, ["G2", "maybe", "medium"]),
    ("vendor", {"org_name": ORG, "gstin": STATES, "pan": TWO_PANS}, ["G3", "no", "medium"], ["G4", "maybe", "medium"]),
    ("vendor", {"org_name": ORG, "gstin": STATES, "pan": SAME_PAN}, ["G1", "yes", "medium"], ["G1", "yes", "medium"]),
    ("vendor", {"org_name": ORG, "gstin": ["27ABCPK1234L1Z5", "27ABCPR9876L1Z5"]}, ["G3", "no", "medium"], ["G3", "no", "medium"]),      # two PANs inside
    ("vendor", {"org_name": ORG, "gstin": ["27ABCPK1234L1Z5", "29ABCPK1234L"]}, ["G8", "maybe", "medium"], ["G8", "maybe", "medium"]),   # not a full GSTIN
    ("vendor", {"org_name": ORG, "gstin": GSTIN}, ["G1", "yes", "medium"], ["G1", "yes", "medium"]),
    ("account", {"gstin": STATES}, NONE, ["G11", "no", "medium"]),                                               # the PAN is of the owner
])
def test_one_pan_in_two_gstins(entity, given, off, on):
    got = page(ASK + f"const g = {json.dumps(given)}; return [ask(g, '{entity}'), ask(g, '{entity}', [], ['O5']), ask(turned(g), '{entity}', [], ['O5'])].map(short);")
    assert got == [off, on, on]


def test_the_reason_for_one_pan_in_two_gstins():
    same_state = ["27ABCPK1234L1Z5", "27ABCPK1234L2Z3"]
    got = page(ASK + f"""return {json.dumps([{"gstin": STATES}, {"gstin": STATES, "pan": SAME_PAN}, {"gstin": same_state}, {"gstin": GSTIN}])}.map((g) => ask(g, "vendor", [], ["O5"]).reasons.slice(1));""")
    assert got == [["same PAN, different state registration"]] * 2 + [["same PAN, another registration in the same state"], ["same GSTIN"]]


def test_the_noise_words_of_a_company_are_in_the_profile():
    """They are left out for G10 only: whether two names match is decided as before."""
    got = page(ASK + f"""const words = profiles.defaultProfile().words, before = words.companyNoise, g = {json.dumps({"org_name": ["OAK MILLS", "ELM MILLS"], "phone": SAME_PHONE})};
      const first = short(ask(g, "vendor")); rules.useWords({{ ...words, companyNoise: ["mills"].map((w) => w.toUpperCase()) }}); const second = short(ask(g, "vendor"));
      rules.useWords({{ ...words, companyNoise: [] }}); const none = short(ask({json.dumps({"org_name": ["OAK LTD", "ELM LTD"], "phone": SAME_PHONE})}, "vendor")); rules.useWords(words);
      return [before, first, second, none, short(ask({json.dumps({"org_name": ["OAK MILLS PVT LTD", "OAK MILLS"]})}, "vendor"))];""")
    assert {"PVT", "LTD", "LIMITED", "PRIVATE", "INDIA", "CO", "M/S", "&", "ENTERPRISES"} <= set(got[0]) and len(set(got[0])) == len(got[0])
    assert got[1:] == [NONE, ["G10", "no", "medium"], NONE, ["G8", "maybe", "medium"]]


@pytest.mark.parametrize("given, expected", [(["m/s", "&", "Pvt  Ltd"], ["M/S", "&", "PVT LTD"]), (["--"], "companyNoise: entry 1 must be a word or phrase, or &")])
def test_a_profile_can_hold_other_noise_words(given, expected):
    profile = {"format": "openprofile-pair-profile", "version": 1, "name": "Northwind", "words": {"companyNoise": given}}
    got = page(f"try {{ const p = profiles.read({json.dumps(json.dumps(profile))}); return profiles.read(profiles.write(p)).words.companyNoise; }} catch (error) {{ return error.message; }}")
    assert got == expected if isinstance(expected, list) else expected in got


def test_the_reasons_name_the_rule_and_no_value():
    got = page(ASK + f"return [ask({json.dumps({'org_name': ORG, 'gstin': GSTIN})}, 'vendor').reasons, ask({json.dumps({'org_name': TWO_ORGS})}, 'vendor').reasons, ask({json.dumps({'org_name': ORG, 'pan': TWO_PANS})}, 'vendor').reasons];")
    assert got[0] == ["General rule G1 Yes: same strong ID, and the names match", "same GSTIN", "same name"]
    assert got[1][0] == "No rule applies: not enough information"
    assert got[2] == ["General rule G3 No: different strong IDs", "different PAN", "same name"]


def test_a_rule_about_another_person_is_no_evidence():
    got = page(ASK + "const fields = [{ name: 'a', type: 'pan', relative: true }, { name: 'b', type: 'org_name' }], pair = pairOf(fields, { pan: ['ABCPK1234L', 'ABCPK1234L'], org_name: ['OAK MILLS', 'OAK MILLS'] }); return suggest.suggest(rules, fields, pair, rules.comparePair(fields, pair), [], 'vendor').rule;")
    assert got == "G8"


# ---------------------------------------------------------------- on, off and underneath

def test_a_rule_that_is_off_gives_no_result_and_never_makes_a_yes():
    given = {"org_name": ORG, "gstin": GSTIN, "pan": TWO_PANS}
    got = page(ASK + f"const g = {json.dumps(given)}; return [ask(g, 'vendor', ['G4']), ask(g, 'vendor', ['G4', 'G3']), ask({json.dumps({'gstin': GSTIN})}, 'vendor', ['G1'])].map((s) => [...short(s), s.reasons[0]]);")
    assert got[0][:3] == ["G3", "no", "medium"]
    assert got[1] == [*NONE, "No rule for this, so Maybe: rule G4 is off, and a rule that is off never makes a pair Yes"]
    assert got[2][:3] == NONE


def test_a_preset_rule_that_is_on_never_turns_a_general_rule_off():
    """Every proposed rule on: each pair without a preset still gets the result of the same general rule."""
    got = page(MIXES + """const on = suggest.PROPOSED.map((r) => r.id), entities = Object.keys(fieldTypes.ENTITIES).slice(1); let same = 0, asked = 0; const used = new Set();
      for (const m of mixes.slice(0, 1200)) for (const e of entities) { const was = suggest.suggest(rules, m.fields, m.pair, m.results, [], e), now = suggest.suggest(rules, m.fields, m.pair, m.results, [], e, on);
        asked += 1; same += JSON.stringify(was) === JSON.stringify(now); used.add(String(was.rule)); }
      return [asked === same, [...used].filter((r) => r !== "null" && !/^G/.test(r)), used.size > 6];""")
    assert got == [True, [], True]


def test_a_general_yes_has_no_conflict():
    """3002 made-up mixes: never a Yes with another PAN, Aadhaar, date or gender, or with names that do not match."""
    got = page(MIXES + """let yes = 0; const bad = []; for (const m of mixes) { const s = suggest.suggest(rules, m.fields, m.pair, m.results, [], "employee"); if (s.decision !== "yes") continue; yes += 1;
      if (s.reasons.some((r) => /^different (PAN|Aadhaar|dates|gender)/.test(r)) || m.results.some((r) => !r.relative && ["pan", "aadhaar", "dob", "gender"].includes(r.role) && r.state === "conflict")
        || !s.reasons.some((r) => /name/.test(r))) bad.push(s); } return [yes > 20, bad.slice(0, 2)];""")
    assert got == [True, []]


def test_swapping_the_records_changes_nothing():
    got = page(MIXES + """const bad = []; for (const m of mixes.slice(0, 1200)) for (const e of ["vendor", "account"]) { const pair = { members: [...m.pair.members].reverse() };
      const a = suggest.suggest(rules, m.fields, m.pair, m.results, [], e), b = suggest.suggest(rules, m.fields, pair, rules.comparePair(m.fields, pair), [], e); if (a.rule !== b.rule || a.decision !== b.decision) bad.push([a, b]); }
      return bad.slice(0, 2);""")
    assert got == []


@pytest.mark.parametrize("types, rule, entity, expected", [
    (["org_name"], "G1", "vendor", "this file has no strong ID column"), (["gstin"], "G1", "vendor", ""), (["customer_no"], "G1", "account", "this file has no account number column"),
    (["org_name", "vendor_no"], "G3", "vendor", "this file has no PAN, Aadhaar, GSTIN, account, card or collateral number column"), (["org_name"], "G5", "vendor", "this file has no passport, driving licence or voter ID column"),
    (["org_name", "inc_date", "phone"], "G6", "vendor", ""), (["org_name", "phone"], "G6", "vendor", "this file has no date column"),
    (["org_name", "gstin"], "G11", "vendor", "only for accounts, cards and collateral"), (["customer_no"], "G11", "account", ""),
])
def test_what_a_general_rule_misses(types, rule, entity, expected):
    got = page(ON + f"return suggest.missingFor(suggest.GENERAL.find((r) => r.id === '{rule}'), fieldsFor({json.dumps(types)}), rules, '{entity}');")
    assert got == expected


def test_the_badge_of_g6_depends_on_the_entity():
    got = page("return ['vendor', 'person', 'account', 'card', 'collateral'].map((e) => suggest.resultOf(suggest.GENERAL.find((r) => r.id === 'G6'), e));")
    assert got == ["yes", "yes", "maybe", "maybe", "maybe"]


def test_the_gstin_switch_stands_only_where_it_does_something():
    """It starts off, is offered without a preset only, and works on the open file."""
    types = ["org_name", "gstin"]
    rows = [[["OAK MILLS", STATES[0]], ["OAK MILLS", STATES[1]]]]
    got = page(TOOLS + f"""await start(rowsFor({json.dumps(types)}, {json.dumps(rows)}), {{ ...PROFILE({json.dumps(types)}), entity: "vendor" }});
      const before = given(); show("Rules"); const box = at("rule-on:O5"), first = [box.checked, box.disabled]; flip("O5", true); const said = message(), after = given(); flip("O5", false);
      return [before, first, said, after, JSON.stringify(given()) === JSON.stringify(before)];""")
    assert "No rule" in got[0][0] and got[1] == [False, False] and got[2] == "Rule O5 is on. No decision was changed."
    assert "G1" in got[3][0] and "same PAN, different state registration" in got[3][0] and got[4] is True


# ---------------------------------------------------------------- the screen and the report, with two clients

VENDORS = """source = blue; await app.openFile(fileOf()); const first = types(); pick("fields-entity", "vendor"); const said = text(); go(); """


def test_a_file_without_a_preset_uses_the_general_rules_from_the_start():
    got = page(TWO_CLIENTS + VENDORS + """const row = suggestions(), told = text(); openTab("rules"); const list = one(css("pr-sop"));
      return [said, told, list.textContent, all((n) => n.type === "checkbox", list).map((n) => [n.reviewKey, n.checked, n.disabled]), row];""")
    assert all(LINE in part for part in got[:3])
    boxes = {key: (checked, disabled) for key, checked, disabled in got[3]}
    assert sorted(boxes) == sorted(f"rule-on:{i}" for i in IDS)
    off = {"rule-on:G5", "rule-on:G6", "rule-on:G9", "rule-on:G11"}                                     # no weak ID, no date, no parent ID
    assert {k for k, v in boxes.items() if v == (False, True)} == off and all(v == (True, False) for k, v in boxes.items() if k not in off)
    assert len(got[4]) == 2 and all("General rules" in row for row in got[4] if "G" in row)


def test_a_person_is_told_that_the_general_rules_are_underneath():
    got = page(LIST + """openTab("Rules"); return [all((n) => n.tagName === "INPUT", ruleList()).length, one(css("pr-general")).textContent, css("pr-suggestion-layer").length];""", B)
    assert got[0] == 16 and LINE in got[1] and "SOP 14" in got[1]


def test_the_layer_stands_beside_the_rule():
    got = page(LIST + """showAll(); const person = css("pr-suggestion-row").map((n) => n.textContent); return [person.length > 0, person.every((t) => t.includes("Person preset"))];""", B)
    assert got == [True, True]


def test_one_general_rule_can_be_switched_off_and_the_rest_stay():
    types = ["org_name", "gstin", "phone"]
    pairs = [[["OAK MILLS", GSTIN[0], SAME_PHONE[0]], ["OAK MILLS", GSTIN[0], SAME_PHONE[0]]], [["ELM WORKS", "", SAME_PHONE[0]], ["ELM WORKS", "", SAME_PHONE[0]]]]
    got = page(TOOLS + f"""await start(rowsFor({json.dumps(types)}, {json.dumps(pairs)}), {{ ...PROFILE({json.dumps(types)}), entity: "vendor" }});
      const before = given(); flip("G1", false); const said = message(), after = given(); flip("C9", true); const cleaned = given(); show("Rules"); const kept = [at("rule-on:G1").checked, at("rule-on:G7").checked];
      return [before, said, after, JSON.stringify(cleaned) === JSON.stringify(after), kept, all((n) => String(n.reviewKey).startsWith("rule-on:")).map((n) => n.reviewKey.slice(8)).filter((id) => !/^G/.test(id))];""")
    assert any("G1" in r and "Yes" in r for r in got[0]) and any("G7" in r for r in got[0])
    assert got[1] == "Rule G1 is off. No decision was changed."
    assert not any("G1" in r for r in got[2]) and any("G7" in r for r in got[2])
    assert got[3:] == [True, [False, True], ["C6", "C9", "C12", "O5"]]


@pytest.mark.parametrize("client", ["north", "blue"])
def test_the_report_names_the_layer(client):
    got = page(TWO_CLIENTS + f"""source = {client}; await app.openFile(fileOf()); if ("{client}" === "blue") pick("fields-entity", "vendor"); go();
      openTab("suggestions"); click(button("Review report")); click(button("Export CSV", dialogBox())); return downloads[0][1];""")
    rows = list(csv.DictReader(io.StringIO(got.lstrip("\ufeff"))))
    if client == "north":
        assert all(r["Rule layer"] == "Person preset" and r["Suggestion rule"].startswith("SOP ") for r in rows)
    else:
        assert [(r["Rule layer"], r["Suggestion rule"]) for r in rows][0][0] in ("General rules", "No rule")
        assert all((r["Rule layer"] == "General rules") == r["Suggestion rule"].startswith("G") for r in rows)


def test_the_general_rules_never_touch_a_decision_or_a_joint_mark():
    got = page(TWO_CLIENTS + VENDORS + """press("y"); const n = css("pr-progress-text")[0].textContent, saved = saveState(); openTab("rules"); const box = at("rule-on:G1"); box.checked = false; fire(box, "change");
      return [css("pr-progress-text")[0].textContent === n, saveState() === saved, text().toLowerCase().includes("false positive filter")];""")
    assert got == [True, True, False]
