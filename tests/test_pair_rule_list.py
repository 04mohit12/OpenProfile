"""Sample Pair Manager: the list of rules with switches, and pairs decided by hand or in bulk
(sections 5, 7 and 8 of docs/design-pair-review.md). All values are made up.
"""
from __future__ import annotations

import csv
import io
import json

import pytest

from test_pair_fields import BLUEPEAK, JUDGE, NORTHWIND, PAIRS, TYPES
from test_pair_report import HEADERS
from test_pair_review import SMALL, needs_node, page
from test_pair_suggest import (INITIAL, JOINT, NAME, SAME_AADHAAR, SAME_DOB, SAME_PAN, SAME_PHONE, SCREEN, SIMILAR, TWO_DOBS, TWO_GENDERS,
                               TWO_PANS)
from test_pair_table import B

ORDER = [1, 16, 2, 3, 4, 5, 6, 7, 8, 15, 9, 10, 11, 12, 13, 14]
RESULT = {1: "no", 2: "no", 3: "maybe", 4: "no", 5: "maybe", 6: "no", 7: "no", 8: "maybe", 9: "yes", 10: "maybe", 11: "yes", 12: "yes", 13: "yes", 14: "maybe", 15: "yes", 16: "no"}
OFF = JUDGE + """
const fieldsFor = (types) => types.map((type, i) => ({ name: "column " + i, type, relative: false }));
const pairOf = (fields, given) => ({ members: [0, 1].map((m) => ({ values: fields.map((f) => (given[f.type] ? given[f.type][m] : "")) })) });
const withOff = (given, off) => { const fields = fieldsFor(Object.keys(given)), pair = pairOf(fields, given); return suggest.suggest(rules, fields, pair, rules.comparePair(fields, pair), off); };
"""


# ---------------------------------------------------------------- the list

@needs_node
def test_every_rule_has_an_id_a_result_and_a_plain_text_and_they_stand_in_their_order():
    got = page("return suggest.RULES.map(({ number, id, result, text }) => [number, id, result, text]);")
    assert [r[0] for r in got] == ORDER
    assert [r[1] for r in got] == [f"SOP {n}" for n in ORDER]
    assert {r[0]: r[2] for r in got} == RESULT
    texts = [r[3] for r in got]
    assert len(set(texts)) == 16 and all(10 < len(t) < 170 and t.isascii() for t in texts)


@needs_node
def test_only_the_last_rule_cannot_be_turned_off():
    assert page("return [...suggest.RULES.map((r) => r.id), 'SOP 99', 'sop 1', '', 'toString'].filter((id) => !suggest.canSwitch(id));") == ["SOP 14", "SOP 99", "sop 1", "", "toString"]


@needs_node
def test_the_id_of_a_rule():
    assert page("return [suggest.ruleId(9), suggest.ruleId(16), suggest.ruleId('G1'), suggest.ruleText('SOP 14').length > 10, suggest.ruleText('X 1')];") == ["SOP 9", "SOP 16", "G1", True, ""]


@needs_node
@pytest.mark.parametrize("columns", [NORTHWIND, BLUEPEAK])
def test_with_nothing_off_every_client_gets_the_same_result(columns):
    got = page(OFF + f"""const fields = {json.dumps(columns)}.map((name, i) => ({{ name, type: {json.dumps(TYPES)}[i], relative: false }}));
      return {json.dumps(PAIRS)}.map((given) => {{ const pair = pairOf(fields, given), results = rules.comparePair(fields, pair);
        return [suggest.suggest(rules, fields, pair, results), suggest.suggest(rules, fields, pair, results, []), judge(fieldsFor({json.dumps(TYPES)}), given)[0]]; }});""")
    assert len(got) == 12 and all(a == b == c for a, b, c in got)
    assert {g[0]["rule"] for g in got} >= {2, 4, 6, 8, 9, 11, 14, 15}


# ---------------------------------------------------------------- a rule that is off

@needs_node
@pytest.mark.parametrize("given, off, expected", [
    ({"first_name": NAME, "pan": SAME_PAN}, [], [9, "yes", "high"]),
    ({"first_name": NAME, "pan": SAME_PAN}, ["SOP 9"], [14, "maybe", "medium"]),                          # nothing else applies
    ({"first_name": NAME, "pan": SAME_PAN, "dob": SAME_DOB}, ["SOP 9"], [11, "yes", "high"]),             # the next rule that applies decides
    ({"first_name": NAME, "pan": SAME_PAN, "dob": SAME_DOB}, ["SOP 11"], [9, "yes", "high"]),             # off, but it did not decide before
    ({"first_name": NAME, "pan": TWO_PANS, "dob": TWO_DOBS}, ["SOP 2"], [4, "no", "high"]),
    ({"first_name": NAME, "pan": TWO_PANS}, ["SOP 2"], [14, "maybe", "medium"]),
    ({"first_name": NAME, "pan": TWO_PANS, "dob": SAME_DOB}, ["SOP 2"], [14, "maybe", "low"]),            # SOP 11 would say Yes
    ({"first_name": NAME, "pan": SAME_PAN, "gender": TWO_GENDERS}, ["SOP 8"], [14, "maybe", "low"]),      # SOP 9 would say Yes
    ({"first_name": JOINT, "pan": SAME_PAN}, ["SOP 16"], [10, "maybe", "low"]),                                      # same PAN, names do not match
    ({"first_name": NAME, "pan": SAME_PAN}, ["SOP 14"], [9, "yes", "high"]),
    ({"first_name": NAME}, ["SOP 14"], [14, "maybe", "medium"]),                                          # always on
])
def test_a_rule_that_is_off_is_skipped_and_never_makes_a_pair_yes(given, off, expected):
    got = page(OFF + f"return withOff({json.dumps(given)}, {json.dumps(off)});")
    assert [got["rule"], got["decision"], got["confidence"]] == expected


@needs_node
def test_a_pair_held_back_from_yes_says_which_rule_is_off():
    got = page(OFF + f"return withOff({json.dumps({'first_name': NAME, 'pan': SAME_PAN, 'gender': TWO_GENDERS})}, ['SOP 8']);")
    assert got["reasons"][0] == "Not in the SOP, so Maybe: rule SOP 8 is off, and a rule that is off never makes a pair Yes"
    assert got["reasons"][1:] == ["same PAN", "same name"]


# Random mixes of what a pair may hold, in files that lack some of the columns, and two that are rare among them.
MIXES = OFF + """
const values = %s;
let seed = 7; const next = (n) => { seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return Math.floor((((t ^ (t >>> 14)) >>> 0) / 4294967296) * n); };
const rare = [['first_name', 'phone', 'city', [0, 0, 0]], ['first_name', 'dob', 'phone', [5, 0, 0]]];
const mixes = Array.from({ length: 3000 }, () => { const share = 20 + next(70), types = Object.keys(values).filter(() => next(100) < share), given = {};
  for (const type of types) given[type] = values[type][next(values[type].length)];
  return given; }).concat(rare.map((r) => Object.fromEntries([0, 1, 2].map((i) => [r[i], values[r[i]][r[3][i]]])))).map((given) => {
  const fields = fieldsFor(Object.keys(given)), pair = pairOf(fields, given); return { fields, pair, results: rules.comparePair(fields, pair) }; });
const ask = (m, off) => suggest.suggest(rules, m.fields, m.pair, m.results, off);
""" % json.dumps({
    "first_name": [NAME, NAME, JOINT, SIMILAR, INITIAL, INITIAL, ["RAVI SHAH", "MEENA SHAH"], ["RAVI SHAH HUF", "RAVI SHAH"], ["RAVI KUMAR SHAH", "RAVI SHAH"], ["", "RAVI SHAH"]],
    "pan": [SAME_PAN, TWO_PANS, ["", ""]], "aadhaar": [SAME_AADHAAR, ["", ""]], "passport": [["K7654321", "K7654321"], ["K7654321", "L1234568"], ["", ""]],
    "kyc": [SAME_PAN, ["K7654321", "L1234568"], ["", ""]], "dob": [SAME_DOB, TWO_DOBS, ["", ""]], "gender": [TWO_GENDERS, ["M", "M"], ["", ""]],
    "phone": [SAME_PHONE, ["", ""]], "email": [["RAVI.K@POST.INVALID"] * 2, ["", ""]], "city": [["PUNE", "PUNE"], ["PUNE", "NASHIK"]],
    "state": [["GOA", "GOA"], ["GOA", "KERALA"]], "postal": [["411001", "411001"], ["411001", "411002"]], "address": [["12 LAKE ROAD PUNE"] * 2, ["", ""]],
})


@needs_node
def test_a_rule_whose_columns_are_missing_never_decides_a_pair():
    got = page(MIXES + """const bad = [], fired = {}, missing = {};
      for (const m of mixes) { const s = ask(m), rule = suggest.RULES.find((r) => r.number === s.rule); fired[s.rule] = (fired[s.rule] || 0) + 1;
        for (const r of suggest.RULES) if (suggest.missingFor(r, m.fields)) missing[r.number] = (missing[r.number] || 0) + 1;
        if (suggest.missingFor(rule, m.fields)) bad.push([s, m.fields.map((f) => f.type)]); }
      return [bad.slice(0, 3), fired, missing];""")
    assert got[0] == []
    assert set(got[1]) == {str(n) for n in ORDER}, "each rule decided some pair"
    assert set(got[2]) == {str(n) for n in ORDER if n != 14}, "each rule but the last lacked its columns in some file"


@needs_node
def test_turning_rules_off_never_turns_a_no_or_a_maybe_into_yes():
    got = page(MIXES + """const ids = suggest.RULES.map((r) => r.id).filter(suggest.canSwitch), bad = []; let held = 0, changed = 0;
      for (const m of mixes) { const before = ask(m), sets = [[ids[next(ids.length)]], ids.filter(() => next(2)), ids];
        for (const off of sets) { const after = ask(m, off); changed += after.decision !== before.decision; held += /is off/.test(after.reasons[0]);
          if (off.includes(suggest.ruleId(after.rule)) || (after.decision === "yes" && before.decision !== "yes")) bad.push([before, after, off]); } }
      return [bad.slice(0, 3), held > 50, changed > 500, mixes.every((m) => ask(m, ids).rule === 14)];""")
    assert got == [[], True, True, True]


# ---------------------------------------------------------------- missing columns

@needs_node
@pytest.mark.parametrize("types, number, expected", [
    (["first_name", "pan"], 9, ""),
    (["first_name"], 9, "this file has no PAN or passport column"),
    (["first_name", "kyc"], 9, ""),                                                       # one column for any kind of ID
    (["pan"], 9, "this file has no name column"),
    (["org_name", "passport"], 9, ""),
    (["last_name", "pan"], 9, "this file has no name column"),                            # a last name alone is no name
    ([], 9, "this file has no name column and no PAN or passport column"),
    (["first_name", "pan"], 11, "this file has no birth date column"),
    (["first_name", "pan"], 7, "this file has no passport column"),
    (["first_name", "phone"], 12, "this file has no postal code or city column"),
    (["first_name", "phone", "city"], 12, ""),
    (["first_name", "phone", "city"], 15, "this file has no address, postal code, or city and state column"),
    (["first_name", "phone", "city", "state"], 15, ""),
    (["first_name", "gender"], 8, "this file has no ID, birth date, mobile or email column"),
    (["first_name", "dob"], 5, "this file has no ID column"), (["first_name", "phone", "dob"], 5, ""),
    (["first_name"], 5, "this file has no ID column"),
    ([], 14, ""),
])
def test_what_a_rule_misses_in_a_file(types, number, expected):
    got = page(f"""const fields = {json.dumps(types)}.map((type, i) => ({{ name: String(i), type, relative: false }}));
      return suggest.missingFor(suggest.RULES.find((r) => r.number === {number}), fields);""")
    assert got == expected


@needs_node
def test_a_column_about_a_relative_does_not_count():
    assert page("""return suggest.missingFor(suggest.RULES.find((r) => r.number === 4),
      [{ name: "a", type: "first_name", relative: false }, { name: "b", type: "dob", relative: true }, { name: "c", type: "pan", relative: false }]);""") == "this file has no birth date column"


# ---------------------------------------------------------------- the list on the Rules tab

LIST = SCREEN + """
const openTab = (name) => { if (tabNow() !== name) tab(name); };
const ruleList = () => { openTab("Rules"); return one(css("pr-sop")); };
const row = (id) => one(all((n) => n.tagName === "LI" && n.children.some((c) => c.textContent === id), ruleList()));
const box = (id) => one(all((n) => n.reviewKey === "rule-on:" + id, ruleList()));
const flip = (id, on) => { const b = box(id); b.checked = on; fire(b, "change"); };
const tags = () => { openTab("Suggestions"); return css("pr-suggestion-rule").map((n) => n.textContent); };
const showAll = () => { openTab("Suggestions"); pickIn("suggest-from", "low"); };
const profileOpen = async (given) => { openTab("Rules"); const input = one(all((n) => n.reviewKey === "profile-open"));
  input.files = [fileOf("a.pair-profile.json", new TextEncoder().encode(JSON.stringify(given)))]; fire(input, "change"); await until(() => !css("pr-profile-busy").length); return css("pr-profile")[0].textContent; };
const marks = () => counts();
"""
FEW = """
const file = { attributes: ["FULL_NAME", "MOBILE"].map((name) => ({ name })), scoreCounts: null, pairs: [["1", "RAVI NAIR", "RAVI NAIR"], ["2", "RAVI NAIR", "ANIL NAIR"]].map(([number, a, b]) =>
  ({ number, score: 5, original: 5, decision: null, problem: null, members: [a, b].map((name) => ({ memrecno: 1, source: "SRC", more: null, values: [name, "9812345670"] })) })) };
const app = mount({ reader: { ...reader, open: () => file } }); await app.openFile(fileOf());
click(one(all((n) => n.reviewKey === "tab:rules")));
"""


@needs_node
def test_the_rules_tab_lists_every_rule_with_a_switch():
    got = page(LIST + """const list = ruleList(), items = all((n) => n.tagName === "LI", list);
      return [items.map((n) => n.children[1].textContent), items.map((n) => all((x) => x.tagName === "INPUT", n)[0]).map((i) => [i.checked, i.disabled]),
        row("SOP 9").textContent, row("SOP 14").textContent, all((n) => n.tagName === "BUTTON", list).length];""", B)
    assert got[0] == [f"SOP {n}" for n in ORDER]
    assert got[1] == [[True, False]] * 15 + [[True, True]]
    assert "Yes" in got[2] and "Always on" in got[3]
    assert got[4] == 0, "nothing is off, so there is nothing to turn on"


@needs_node
def test_a_rule_without_its_columns_is_shown_off_with_the_reason():
    got = page(FEW + """const item = (id) => one(all((n) => n.tagName === "LI" && n.children.some((c) => c.textContent === id), one(css("pr-sop"))));
      return ["SOP 1", "SOP 9", "SOP 11", "SOP 14"].map((id) => { const input = all((n) => n.tagName === "INPUT", item(id))[0]; return [input.checked, input.disabled, item(id).textContent]; });""")
    assert [g[:2] for g in got] == [[True, False], [False, True], [False, True], [True, True]]
    assert "Off: this file has no PAN or passport column" in got[1][2] and "Off: this file has no birth date column" in got[2][2]


@needs_node
def test_a_switch_changes_the_suggestions_and_no_decision():
    got = page(LIST + """showAll(); const before = tags(), decided = marks(); const rule = before.find((t) => t !== "SOP 14");
      flip(rule, false); const off = [box(rule).checked, message(), marks() === decided]; showAll(); const after = tags();
      openTab("Rules"); click(button("Turn all on")); const on = [box(rule).checked, marks() === decided]; showAll();
      return [before.includes(rule), off, after.includes(rule), on, JSON.stringify(tags()) === JSON.stringify(before), rule];""", B)
    assert got[0] is True and got[1] == [False, f"Rule {got[5]} is off. No decision was changed.", True]
    assert got[2] is False and got[3] == [True, True] and got[4] is True


@needs_node
def test_each_suggestion_shows_its_rule_in_the_list_and_on_the_review_tab():
    got = page(LIST + """showAll(); const list = css("pr-suggestion-rule").map((n) => [n.textContent, n.getAttribute("title")]);
      openTab("Review"); click(one(all((n) => n.reviewKey === "suggest-strip"))); const strip = css("pr-suggestion-rule").map((n) => n.textContent);
      return [list, strip, css("pr-suggestion-row").length, suggest.RULES.map((r) => [r.id, r.text])];""", B)
    texts = dict(got[3])
    assert got[0] and all(texts[rule] == title for rule, title in got[0])
    assert len(got[1]) == 1 and got[1][0] in texts


@needs_node
def test_an_accepted_suggestion_keeps_what_it_said_when_a_rule_is_turned_off_later():
    got = page(LIST + """const rowsOf = () => { openTab("Suggestions"); click(button("Review report")); click(button("Export CSV", dialogBox())); return downloads[downloads.length - 1][1]; };
      showAll(); const rule = tags()[0], number = /\\d+/.exec(lines()[0])[0]; click(button("Accept suggestion for pair " + number));
      const before = rowsOf(); flip(rule, false); return [number, rule, before, rowsOf()];""", B)
    before, after = [[r for r in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))) if r["Pair number"] == got[0]][0] for text in got[2:]]
    assert before["Decided by"] == "Accepted suggestion" and before["Suggestion rule"] == got[1]
    assert after == before


@needs_node
def test_a_suggestion_that_is_undone_follows_the_rules_again():
    got = page(SMALL + """const of = () => ({ decision: "yes", rule: 9 }), item = session.find("12");
      session.accept([item], of, 1); const kept = item.given; session.undo(); const gone = item.given; session.accept([item], of, 1); session.goTo("12"); session.decide("no", 2); return [kept, gone, item.given];""")
    assert got == [{"decision": "yes", "rule": 9}, None, None]


# ---------------------------------------------------------------- switches in the client profile

BLANK = {"format": "openprofile-pair-profile", "version": 1, "name": "Northwind"}


@needs_node
def test_the_switches_are_part_of_the_profile():
    got = page(f"""const given = {json.dumps({**BLANK, "rules": {"off": ["sop 8", "SOP 12", "SOP 8"]}})}, one1 = profiles.read(JSON.stringify(given));
      return [one1.rules, profiles.read(profiles.write(one1)).rules, profiles.defaultProfile().rules, profiles.read({json.dumps(json.dumps(BLANK))}).rules];""")
    assert got == [{"off": ["SOP 8", "SOP 12"]}, {"off": ["SOP 8", "SOP 12"]}, {"off": []}, {"off": []}]


@needs_node
@pytest.mark.parametrize("given, message", [
    ({"off": "SOP 8"}, "rules.off must be a list"), ({"off": ["RAVI NAIR"]}, "rules.off: entry 1 must be the ID of a rule, such as SOP 8"),
    ({"on": ["RAVI NAIR"]}, "rules.on: entry 1 must be the ID of a rule, such as P4"), ({"more": []}, "rules has a setting that is not known: more"), ([], "rules must be a group of settings"),
])
def test_a_profile_with_wrong_switches_is_refused(given, message):
    got = page(f"""try {{ profiles.read({json.dumps(json.dumps({**BLANK, "rules": given}))}); return "read"; }} catch (error) {{ return [error.name, error.message]; }}""")
    assert got[0] == "PairProfileError" and message in got[1]


@needs_node
def test_switches_are_saved_loaded_and_reset_with_the_profile():
    got = page(LIST + """flip("SOP 9", false); click(button("Save profile")); click(button("Save", dialogBox())); const made = JSON.parse(downloads[downloads.length - 1][1]);
      const usual = () => button("Use the default").disabled, was = usual(); click(button("Use the default")); const reset = [box("SOP 9").checked, usual()];
      const decided = marks(); await profileOpen(made); return [made.rules, was, reset, box("SOP 9").checked, marks() === decided];""", B)
    assert got == [{"off": ["SOP 9"]}, False, [True, True], False, True]


@needs_node
@pytest.mark.parametrize("rule", ["SOP 99", "SOP 14"])
def test_a_profile_that_turns_off_a_rule_the_app_cannot_turn_off_is_refused(rule):
    got = page(LIST + f"""const said = await profileOpen({json.dumps({**BLANK, "rules": {"off": ["SOP 9", rule]}})}); return [said, box("SOP 9").checked];""", B)
    assert f"a.pair-profile.json was not loaded. It turns off {rule}, which this app does not have or cannot turn off. Nothing changed." in got[0]
    assert "In use: Default" in got[0] and got[1] is True


# ---------------------------------------------------------------- by hand or in bulk

@needs_node
def test_every_way_to_decide_says_whether_it_was_by_hand():
    got = page(SMALL + """const of = () => ({ decision: "yes" }), item = session.find("12"), out = {}; const take = (name) => { out[name] = item.bulk; session.undo(); };
      out.start = [item.bulk, session.find("11").bulk]; session.goTo("12"); session.decide("yes", 1); take("decide");
      session.accept([item], of, 1); take("accept"); session.accept([item, session.find("14")], of, 1, false, true); take("accept all");
      session.mark([item], "yes", 1); take("one in the table"); session.mark([item, session.find("14")], "yes", 1); take("two in the table");
      session.mark([item], "yes", 1, true); take("the one left of many"); session.applyRule({ value: "yes", conditions: [{ column: 0, test: "same" }] }, 1); take("rule"); out.end = item.bulk; return out;""")
    assert got == {"start": [None, None], "decide": False, "accept": False, "accept all": True, "one in the table": False, "two in the table": True,
                   "the one left of many": True, "rule": True, "end": None}


BULK = LIST + """
const goTo = (n) => { openTab("Review"); type(field("Pair number"), String(n)); fire(one(css("pr-goto")), "submit"); document.active = null; };
const reportNow = (kind) => { openTab("Suggestions"); click(button("Review report")); click(button("Export " + kind, dialogBox())); return downloads[downloads.length - 1]; };
const beside = async (name, data) => { openTab("Suggestions"); const input = one(all((n) => n.reviewKey === "report-open")); input.files = [fileOf(name, typeof data === "string" ? new TextEncoder().encode(data) : data)];
  fire(input, "change"); await until(() => !css("pr-report-busy").length); };
const again = async () => { click(button("Close file")); const ask = all((n) => n.tagName === "BUTTON", dialogBox()).filter((n) => /Close without/.test(n.textContent)); if (ask.length && dialogBox().open) click(ask[0]); await app.openFile(await file.getFile(), file); };
const how = () => { openTab("Suggestions"); return one(css("pr-how")).textContent; };
// 40 pairs are decided in the file. Then 41 and one suggestion by hand; bulkAccept takes the rest of the high ones.
const decideAll = () => { goTo(41); press("y"); openTab("Suggestions"); click(all((n) => String(n.reviewKey).startsWith("accept:high:"))[0]); };
const bulkAccept = () => { openTab("Suggestions"); click(acceptAll()); click(button("Accept", dialogBox())); };
"""


def made(text):
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


@needs_node
def test_the_report_and_the_screen_say_how_each_pair_was_decided():
    got = page(BULK + """decideAll(); const hand = how(); bulkAccept(); return [hand, how(), reportNow("CSV")[1]];""", B)
    assert got[0] == "Decided by hand: 2. In bulk: 0. Not known: 40."
    rows = made(got[2])
    ways = [r["How decided"] for r in rows]
    assert HEADERS[-2:] == ["Suggestion rule", "How decided"]
    assert ways.count("By hand") == 2 and ways.count("Not known") == 40 and ways.count("In bulk") > 3
    assert got[1] == f"Decided by hand: 2. In bulk: {ways.count('In bulk')}. Not known: 40."
    assert all((r["How decided"] == "") == (r["Final decision"] == "Undecided") for r in rows)
    assert all(r["Suggestion rule"].startswith("SOP ") for r in rows)


@needs_node
@pytest.mark.parametrize("kind", ["CSV", "Excel"])
def test_a_report_beside_its_file_brings_by_hand_and_in_bulk_back(kind):
    got = page(BULK + f"""decideAll(); bulkAccept(); const [name, data] = reportNow("{kind}"), before = how(); await saved(); await again(); const plain = how();
      await beside(name, data); const back = how(); click(button("Remove these labels")); return [before, plain, back, how()];""", B)
    assert "By hand" not in got[0] and got[0] == got[2] and got[0].startswith("Decided by hand: 2. In bulk: ")
    assert got[1] == got[3] and got[1].startswith("Decided by hand: 0. In bulk: 0. Not known: ")


@needs_node
def test_an_older_report_only_knows_that_a_bulk_rule_is_bulk():
    text = "Pair number,Decided by\r\n1,Person\r\n2,Accepted suggestion\r\n3,Bulk rule\r\n4,Bulk rule with score\r\n"
    got = page(BULK + f"await beside('old.csv', {json.dumps(text)}); return how();", B)
    assert got == "Decided by hand: 0. In bulk: 2. Not known: 38."


@needs_node
def test_a_pair_listed_twice_with_two_answers_is_not_known():
    text = "Pair number,Decided by,How decided\r\n1,Person,By hand\r\n1,Person,In bulk\r\n2,Person,In bulk\r\n2,Person,In bulk\r\n3,Person,by hand\r\n4,Person,anything\r\n"
    got = page(BULK + f"await beside('twice.csv', {json.dumps(text)}); return how();", B)
    assert got == "Decided by hand: 1. In bulk: 1. Not known: 38."


# ---------------------------------------------------------------- thresholds without the bulk answers

@needs_node
def test_threshold_work_can_leave_the_bulk_answers_out():
    got = page(BULK + """const lines2 = () => { openTab("Thresholds"); return one(css("pr-thresholds")).textContent; };
      const leave = () => { openTab("Thresholds"); return one(all((n) => n.reviewKey === "threshold-bulk")); };
      const out = [[leave().checked, leave().disabled, lines2()]]; decideAll(); bulkAccept(); const bulk = Number(/In bulk: (\\d+)/.exec(how())[1]);
      out.push([leave().checked, leave().disabled, lines2()]); const b = leave(); b.checked = true; fire(b, "change"); out.push([leave().checked, leave().disabled, lines2()]);
      click(button("Threshold report (CSV)")); const off = downloads[downloads.length - 1][1]; const c = leave(); c.checked = false; fire(c, "change"); click(button("Threshold report (CSV)"));
      return [bulk, out, off, downloads[downloads.length - 1][1]];""", B)
    bulk, (start, used, left), without, included = got
    assert start[:2] == [False, True] and "No pairs used here were decided in bulk" in start[2] and "Based on 40 reviewed pairs" in start[2]
    assert used[:2] == [False, False] and f"Leave out {bulk} pairs decided in bulk" in used[2] and f"Based on {42 + bulk} reviewed pairs" in used[2]
    assert f"How they were decided: 2 by hand, {bulk} in bulk, 40 not known." in used[2]
    assert left[:2] == [True, False] and "Based on 42 reviewed pairs" in left[2] and "How they were decided: 2 by hand, 0 in bulk, 40 not known." in left[2]
    assert f'Decided in bulk,"{bulk} pairs, left out"' in without and "Decided by hand,2" in without and "Hand or bulk not known,40" in without
    assert f'Decided in bulk,"{bulk} pairs, included"' in included


@needs_node
def test_a_score_rule_is_counted_once_when_both_boxes_apply():
    got = page(BULK + """const items = () => { openTab("Thresholds"); return Number(/Based on (\\d+) reviewed/.exec(one(css("pr-thresholds")).textContent)[1]); };
      const set = (key, on) => { openTab("Thresholds"); const b = one(all((n) => n.reviewKey === key)); if (b.disabled) return "disabled"; b.checked = on; fire(b, "change"); return items(); };
      openTab("Rules"); click(button("Use rule: High score and same PAN")); click(apply());
      return [items(), set("threshold-bulk", true), set("threshold-include", true) > 40, set("threshold-bulk", true)];""", B)
    assert got == [40, "disabled", True, 40]
