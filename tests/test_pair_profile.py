"""Sample Pair Manager: client profiles (section 4 of docs/design-pair-review.md).

A profile holds the types of the columns of one client and the word lists of the rules. The
clients here are made up, and so are all their values.
"""
from __future__ import annotations

import json

import pytest

from test_pair_fields import BLUEPEAK, JUDGE, NORTHWIND, PAIRS, TYPES, USUAL
from test_pair_review import SMALL, START, STATIC, needs_node, page

# Another client: other tags, titles, joiners, spellings, surnames, short names and placeholders.
BLUE = {
    "format": "openprofile-pair-profile", "version": 1, "name": "Bluepeak",
    "fields": {"a": {"type": "first_name", "relative": False}, "b": {"type": "pan"}, "e": {"type": "phone"}, "d": {"type": "gender"}},
    "words": {
        "placeholders": {"name": ["DUMMY"], "pan": ["ZZZPZ9999Z"], "phone": ["98765 01234"], "passport": ["K1234567"], "dob": ["2001-02-03"], "any": ["NIL"]},
        "placeholderEmails": {"names": ["nomail"], "domains": ["blank.invalid"]},
        "names": {"titles": ["PROF"], "tags": ["DEPT", "UNIT"], "numbered": ["UNIT"], "relations": ["CO/O"], "variants": [["JON", "JONATHAN"]], "optional": ["LEE"]},
        "joint": {"titles": ["MADAM"], "relations": ["CO/O"], "joiners": ["PLUS"], "alone": ["DUO"], "surnames": ["STONE"], "others": ["LEE"], "note": "Send to the match team"},
        "shortNames": ["KIM"], "differentNames": [["MARTIN", "MARTINA"]],
    },
}
PROFILES = """
const given = %s, text = JSON.stringify(given);
const state4 = (role, x, y) => { const r = rules.compareValues(role, x, y); return `${r.state}|${r.note || ""}`; };
""" % json.dumps(BLUE)

# What the default words and those of the other client say about the same values.
COMPARE = PROFILES + """
const all4 = () => [
  state4("name", "PROF RAVI NAIR", "RAVI NAIR"), state4("name", "MR RAVI NAIR", "RAVI NAIR"),
  state4("name", "RAVI NAIR UNIT 12", "RAVI NAIR"), state4("name", "RAVI NAIR CODE 12", "RAVI NAIR"),
  state4("name", "JON STONE", "JONATHAN STONE"), state4("name", "MOHD ALI", "MUHAMMAD ALI"),
  state4("name", "MARTIN NAIR", "MARTINA NAIR"), state4("name", "RAMESH NAIR", "RAJESH NAIR"),
  state4("name", "DUMMY", "DUMMY"), state4("name", "TEST", "TEST"),
  state4("pan", "ZZZPZ9999Z", "ZZZPZ9999Z"), state4("pan", "ABCDE1234F", "ABCDE1234F"),
  state4("phone", "+91 98765 01234", "9876501234"), state4("phone", "9876543210", "9876543210"),
  state4("passport", "K1234567", "K1234567"), state4("dob", "03/02/2001", "2001-02-03"), state4("dob", "1900-01-01", "1900-01-01"),
  state4("email", "NOMAIL@post.invalid", "NOMAIL@post.invalid"), state4("email", "x@sub.blank.invalid", "x@sub.blank.invalid"), state4("email", "x@example.com", "x@example.com"),
  state4("other", "NIL", "NIL"), state4("other", "N/A", "N/A"),
  state4("name", "KIM NAIR", "K I M NAIR"), state4("name", "OM NAIR", "O M NAIR"),
  rules.JOINT_NAMES.note
];
"""

@needs_node
def test_the_default_profile_holds_the_lists_of_the_rules():
    got = page("""const w = profiles.defaultProfile().words, before = JSON.stringify(w);
      const same = JSON.stringify([w.placeholders, w.placeholderEmails, w.names, w.joint, w.differentNames, w.shortNames])
        === JSON.stringify([rules.PLACEHOLDERS, rules.PLACEHOLDER_EMAILS, rules.NAME_RULES, rules.JOINT_NAMES, rules.KNOWN_DIFFERENT_NAMES, rules.SHORT_REAL_NAMES]);
      w.names.titles.push("PROF"); w.placeholders.any.length = 0;                       // a copy: no other list changes
      return [same, JSON.stringify(profiles.defaultProfile().words) === before, rules.NAME_RULES.titles.includes("PROF"), rules.PLACEHOLDERS.any.length];""")
    assert got == [True, True, False, 7]


def test_the_rules_hold_no_word_of_a_client():
    source = "".join((STATIC / name).read_text(encoding="utf-8") for name in ("pair-rules.js", "pair-suggest.js", "pair-review.js"))
    for word in ('"SHARMA"', '"MOHD"', '"STAFF"', '"STF"', '"CODE"', "9876543210", "ABCDE1234F", "EXAMPLE.COM", "NOEMAIL", "RAMESH", "False Positive Filter", '"JT"', "1901-01-01"):
        assert word not in source, word


@needs_node
def test_a_saved_profile_reads_back_the_same():
    got = page(PROFILES + """const usual = profiles.defaultProfile(), blue = profiles.read(text), again = profiles.read(profiles.write(blue));
      return [JSON.stringify(profiles.read(profiles.write(usual))) === JSON.stringify(usual), JSON.stringify(again) === JSON.stringify(blue),
        profiles.read("\\ufeff" + profiles.write(usual)).name, profiles.fileName("Blue Peak / Test"), profiles.fileName("***"), blue];""")
    assert got[:5] == [True, True, "Default", "blue-peak-test.pair-profile.json", "client.pair-profile.json"]
    words = got[5]["words"]
    assert words["placeholders"]["phone"] == ["9876501234"] and words["placeholderEmails"] == {"names": ["NOMAIL"], "domains": ["BLANK.INVALID"]}
    # A list that the file leaves out keeps its default.
    assert words["placeholders"]["postal"] == ["000000", "999999", "111111"]
    assert got[5]["fields"]["b"] == {"type": "pan", "relative": False}


@needs_node
def test_the_words_of_a_profile_replace_those_of_the_default():
    got = page(COMPARE + """const usual = all4(); rules.useWords(profiles.read(text).words); const blue = all4();
      rules.useWords(profiles.defaultProfile().words); return [usual, blue, JSON.stringify(all4()) === JSON.stringify(usual)];""")
    usual, blue, back = got
    assert back
    names = ["PROF", "MR", "UNIT 12", "CODE 12", "JON", "MOHD", "MARTIN", "RAMESH", "DUMMY", "TEST", "pan ZZZ", "pan ABC", "phone 98765 01234", "phone 9876543210",
             "passport", "dob 2001", "dob 1900", "nomail@", "@blank", "@example", "NIL", "N/A", "KIM", "OM", "note"]
    differ = {n: (u, b) for n, u, b in zip(names, usual, blue) if u != b}
    assert {n: "none" for n, (u, b) in differ.items() if u.startswith("none")} == {n: "none" for n in ("TEST", "pan ABC", "phone 9876543210", "dob 1900", "@example", "N/A")}
    assert {n: "none" for n, (u, b) in differ.items() if b.startswith("none")} == {n: "none" for n in ("DUMMY", "pan ZZZ", "phone 98765 01234", "passport", "dob 2001", "nomail@", "@blank", "NIL")}
    assert set(names) - set(differ) == set(), "every line must show a word of one of the two profiles"
    assert differ["note"] == ("Apply False Positive Filter in MDM", "Send to the match team")


@needs_node
def test_a_joint_name_follows_the_words_of_the_profile():
    got = page(PROFILES + JUDGE + """const fields = [{ name: "a", type: "first_name", relative: false }];
      const both = () => [["RAVI PLUS MEENA", "RAVI"], ["RAVI AND MEENA", "RAVI"], ["RAVI NAIR DUO", "RAVI NAIR"]].map((n) => judge(fields, { first_name: n })[0].decision);
      const usual = both(); rules.useWords(profiles.read(text).words); return [usual, both(), judge(fields, { first_name: ["RAVI PLUS MEENA", "RAVI"] })[0].reasons.pop()];""")
    assert got == [["maybe", "no", "maybe"], ["no", "maybe", "no"], "Send to the match team"]


@needs_node
@pytest.mark.parametrize("columns", [USUAL, NORTHWIND, BLUEPEAK], ids=["usual", "northwind", "bluepeak"])
def test_a_profile_gives_the_columns_of_a_client_their_types(columns):
    fields = {name: {"type": kind, "relative": False} for name, kind in zip(columns, TYPES)}
    got = page(JUDGE + f"""const profile = {{ ...profiles.defaultProfile(), fields: {json.dumps(fields)} }}, columns = {json.dumps(columns)};
      const fields = profiles.fieldsFor(profiles.read(profiles.write(profile)), columns), usual = rules.fieldsOf({json.dumps(USUAL)});
      return [fields, {json.dumps(PAIRS)}.map((given) => JSON.stringify(judge(fields, given)) === JSON.stringify(judge(usual, given)))];""")
    assert got[0] == [{"name": n, "type": t, "relative": False} for n, t in zip(columns, TYPES)]
    assert got[1] == [True] * len(PAIRS)


@needs_node
def test_a_column_that_the_profile_does_not_name_keeps_its_suggested_type():
    got = page("""const p = { ...profiles.defaultProfile(), fields: { "PAN|idNumber": { type: "other", relative: false }, X: { type: "phone", relative: true } } };
      const names = ["PAN|idNumber", "X", "PERNAME|onmFirst", "FATHER_NAME", "__proto__", "constructor"], fields = profiles.fieldsFor(p, names);
      const next = profiles.withFields(p, fields); return [fields.map((f) => [f.name, f.type, f.relative]), Object.keys(next.fields), Object.keys(p.fields).length];""")
    assert got == [[["PAN|idNumber", "other", False], ["X", "phone", True], ["PERNAME|onmFirst", "first_name", False], ["FATHER_NAME", "full_name", True],
                    ["__proto__", "other", False], ["constructor", "other", False]], ["PAN|idNumber", "X", "PERNAME|onmFirst", "FATHER_NAME", "__proto__", "constructor"], 2]


BAD = [
    ("[]", "does not hold a client profile"), ("{", "does not hold a client profile"), ('{"format":"other"}', "does not hold a client profile"),
    ({"version": 2}, "another version"), ({"extra": 1}, "not known: extra"), ({"name": ""}, "name must be a text"), ({"name": "x" * 81}, "at most 80"),
    ({"words": {"names": {"title": []}}}, "names has a setting that is not known: title"), ({"words": []}, "must be a group"),
    ({"words": {"names": {"titles": "MR"}}}, "names.titles must be a list"), ({"words": {"names": {"titles": ["MR", "TWO WORDS"]}}}, "names.titles: entry 2 must be one word"),
    ({"words": {"names": {"titles": [1]}}}, "entry 1"), ({"words": {"names": {"titles": ["x" * 81]}}}, "entry 1"), ({"words": {"names": {"titles": ["A"] * 5001}}}, "at most 5000"),
    ({"words": {"names": {"relations": ["S/(O"]}}}, "names.relations: entry 1"), ({"words": {"joint": {"relations": ["WIFE"]}}}, "joint.relations: entry 1"),
    ({"words": {"joint": {"joiners": ["+"]}}}, "joint.joiners: entry 1"), ({"words": {"joint": {"note": " "}}}, "joint.note"),
    ({"words": {"names": {"variants": [["ONE"]]}}}, "row 1 must have two words"), ({"words": {"names": {"variants": ["ONE"]}}}, "row 1 must be a list"),
    ({"words": {"names": {"numbered": ["BRANCH"]}}}, "names.numbered"), ({"words": {"placeholders": {"dob": ["01/01/1900"]}}}, "placeholders.dob: entry 1 must be a date"),
    ({"words": {"placeholders": {"pan": ["--"]}}}, "placeholders.pan"), ({"words": {"placeholderEmails": {"domains": ["COM"]}}}, "placeholderEmails.domains"),
    ({"fields": []}, "fields must"), ({"fields": {"a": {"type": "salary"}}}, "fields, column 1: this field type is not known"), ({"fields": {"a": {"type": "constructor"}}}, "not known"),
    ({"fields": {"a": {"type": "pan", "relative": "no"}}}, "true or false"), ({"fields": {"a": {"type": "pan", "example": "x"}}}, "not known: example"),
]


@needs_node
def test_a_file_that_is_no_profile_is_refused_with_the_place_of_the_problem():
    texts = [t if isinstance(t, str) else json.dumps({"format": "openprofile-pair-profile", "version": 1, "name": "X", **t}) for t, _ in BAD]
    got = page(f"""return {json.dumps(texts)}.map((t) => {{ try {{ profiles.read(t); return "read"; }} catch (e) {{ return e.name + ": " + e.message; }} }});""")
    for (given, part), message in zip(BAD, got):
        assert message.startswith("PairProfileError: ") and part in message, (str(given)[:80], message)


# ---------------------------------------------------------------- the screen

SCREEN = PROFILES + START + """
const openTab = (name) => { const t = one(all((n) => n.reviewKey === "tab:" + name)); if (t.getAttribute("aria-selected") !== "true") click(t); };
const profileBox = () => one(css("pr-profile"));
const inBox = (text) => one(all((n) => n.tagName === "BUTTON" && n.textContent === text, profileBox()));
const loadProfile = async (data, name) => { openTab("rules"); const input = one(all((n) => n.reviewKey === "profile-open"));
  input.files = [fileOf(name || "blue.pair-profile.json", new TextEncoder().encode(data))]; fire(input, "change"); await until(() => !css("pr-profile-busy").length); };
const decisions = () => JSON.stringify([css("pr-progress").map((n) => n.getAttribute("aria-label")), css("pr-save-state")[0].textContent]);
"""


@needs_node
def test_a_loaded_profile_is_named_and_can_be_taken_back():
    got = page(SCREEN + """openTab("rules"); const first = [profileBox().textContent, inBox("Use the default").disabled];
      await loadProfile(text); const loaded = [profileBox().textContent, inBox("Use the default").disabled, rules.JOINT_NAMES.note];
      click(inBox("Use the default")); return [first, loaded, profileBox().textContent === first[0], rules.JOINT_NAMES.note, stored];""")
    assert "Default" in got[0][0] and got[0][1] is True
    assert "Bluepeak" in got[1][0] and got[1][1:] == [False, "Send to the match team"]
    assert got[2] is True and got[3] == "Apply False Positive Filter in MDM"
    assert "Bluepeak" not in json.dumps(got[4]) and "pair-profile" not in json.dumps(got[4])


@needs_node
def test_a_profile_that_cannot_be_read_changes_nothing():
    got = page(SCREEN + """await loadProfile(text); await loadProfile("{}", "notes.json"); const one1 = [profileBox().textContent, rules.JOINT_NAMES.note];
      await loadProfile(JSON.stringify({ ...given, words: { names: { titles: ["A B"] } } }), "bad.json"); const two = profileBox().textContent;
      const input = one(all((n) => n.reviewKey === "profile-open")); input.files = [{ name: "big.json", size: 2e6, arrayBuffer: async () => { throw new Error("read"); } }];
      fire(input, "change"); await until(() => !css("pr-profile-busy").length); return [one1, two, profileBox().textContent];""")
    assert "notes.json was not loaded. It does not hold a client profile." in got[0][0] and "Bluepeak" in got[0][0] and got[0][1] == "Send to the match team"
    assert "bad.json was not loaded. names.titles: entry 1 must be one word." in got[1]
    assert "big.json was not loaded." in got[2]


@needs_node
def test_the_pairs_are_compared_again_and_no_decision_changes():
    got = page(SMALL + PROFILES + """
      const marks = () => session.items.map((i) => [i.number, i.decision, i.from, i.time, i.bulk]);
      session.accept([session.find("12")], () => ({ decision: "yes" }), 5); session.mark([session.find("20")], "no", 6);
      const before = marks(), was = session.items.map((i) => i.results[0].state);
      const profile = profiles.read(JSON.stringify({ ...given, fields: { "DOB|dateVal": { type: "unused" } } })); rules.useWords(profile.words);
      session.compareAgain(profiles.fieldsFor(profile, session.columns));
      const after = marks(), now = session.items.map((i) => [i.results[0].state, i.results[1].state, i.conflict]), fields = session.fields.map((f) => f.type);
      session.undo(); return [JSON.stringify(before) === JSON.stringify(after), was, now, fields, session.find("20").decision, session.canUndo];""")
    assert got[0] is True
    assert got[1][3] == "similar" and got[2][3][0] != "similar"                 # MOHD and MOHAMMED: one name in the default words only
    assert {row[1] for row in got[2]} == {"none"} and not any(row[2] for row in got[2])   # the birth date is not used any more
    assert got[3] == ["first_name", "unused"] and got[4] is None and got[5] is True


@needs_node
def test_a_decided_pair_keeps_its_note_for_mdm():
    got = page(SMALL + PROFILES + """
      const file = small(), names = [["RAVI AND MEENA", "RAVI"], ["RAVI AND MEENA", "RAVI"], ["RAVI PLUS MEENA", "RAVI"]];
      names.forEach((n, i) => n.forEach((v, m) => { file.pairs[i + 1].members[m].values = [v, null]; }));
      const s = review.createSession(file, rules), at = (n) => s.find(n), look = () => ["12", "14", "13"].map((n) => at(n).joint);
      s.mark([at("12")], "no", 1); const first = look(); rules.useWords(profiles.read(text).words); s.compareAgain(s.fields); const second = look();
      const noted = Boolean(s.noteOf(at("12"))); s.undo(); return [first, second, noted, look()];""")
    # 12 was decided by the default words, and keeps what was true then. 14 is not decided: AND joins no names here. 13 was Yes in the file.
    assert got == [[True, True, False], [True, False, False], True, [False, False, False]]


@needs_node
def test_a_loaded_profile_changes_suggestions_and_leaves_the_file_alone():
    got = page(SCREEN + """openTab("suggestions"); const counts = () => css("pr-accept-all").length + "|" + one(all((n) => n.getAttribute && n.getAttribute("role") === "tabpanel")).textContent.replace("The default profile is in use, with the suggested column types. No decision was changed.", "");
      const first = counts(), saved = decisions();
      await loadProfile(JSON.stringify({ ...given, words: {}, fields: { "PAN|idNumber": { type: "unused" }, "PERNAME|onmFirst": { type: "unused" } } }));
      openTab("suggestions"); const second = counts(); openTab("rules"); click(inBox("Use the default")); openTab("suggestions");
      return [first !== second, counts() === first, decisions() === saved];""")
    assert got == [True, True, True]


@needs_node
def test_a_saved_profile_holds_columns_and_words_but_no_value_of_the_file():
    got = page(SCREEN + """openTab("rules"); click(inBox("Save profile")); type(field("Profile name"), "  Blue   Peak "); click(button("Save", dialogBox()));
      const [name, data] = downloads.pop(), saved = Buffer.from(data).toString("utf8"), profile = profiles.read(saved);
      const values = reader.open(bytes()).pairs.flatMap((p) => p.members.flatMap((m) => m.values)).filter((v) => String(v || "").length > 6).map(String);
      const usual = JSON.stringify(profiles.defaultProfile());      // 1900-01-01 stands in the file and in the default words
      const columns = reader.open(bytes()).attributes.map((a) => a.name);
      return [name, profile.name, Object.keys(profile.fields).length === new Set(columns).size, values.length > 100, values.filter((v) => saved.includes(JSON.stringify(v)) && !usual.includes(JSON.stringify(v))), profileBox().textContent];""")
    assert got[:4] == ["blue-peak.pair-profile.json", "Blue Peak", True, True]
    assert got[4] == [] and "Blue Peak" in got[5]


@needs_node
def test_a_profile_stays_for_the_next_file_and_a_save_needs_a_name():
    got = page(SCREEN + """await loadProfile(text); click(button("Close file")); await app.openFile(fileOf()); openTab("rules"); const next = profileBox().textContent;
      click(inBox("Save profile")); type(field("Profile name"), " "); click(button("Save", dialogBox())); return [next, downloads.length, profileBox().textContent];""")
    assert "Bluepeak" in got[0] and got[1] == 0 and "The name must be a text" in got[2]


@needs_node
def test_a_profile_read_after_the_file_was_closed_is_not_used():
    got = page(SCREEN + """openTab("rules"); const input = one(all((n) => n.reviewKey === "profile-open")); let give;
      input.files = [{ name: "a.json", size: 5, arrayBuffer: () => new Promise((done) => { give = done; }) }]; fire(input, "change");
      click(button("Close file")); await app.openFile(fileOf()); give(new TextEncoder().encode(text).buffer); await pause(30); openTab("rules");
      return [profileBox().textContent, css("pr-profile-busy").length, rules.JOINT_NAMES.note];""")
    assert "Default" in got[0] and got[1:] == [0, "Apply False Positive Filter in MDM"]


@needs_node
def test_the_help_shows_the_words_of_the_loaded_profile():
    got = page(SCREEN + """const help = () => { click(button("How pairs are compared")); const t = dialogBox().textContent; dialogBox().close(); return t; };
      await loadProfile(text); return help();""")
    assert "MARTIN, MARTINA" in got and "Send to the match team" in got and "UNIT" in got and "RAMESH" not in got


def test_client_profiles_are_never_committed():
    lines = (STATIC.parents[1] / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "*.pair-profile.json" in lines
    assert not [p for p in STATIC.parents[1].glob("tests/**/*.pair-profile.json")]


def test_the_module_is_loaded_before_the_rules_and_stays_in_the_browser():
    index, app = [(STATIC / name).read_text(encoding="utf-8") for name in ("index.html", "app.js")]
    places = [index.index(name) for name in ("pair-fields.js", "pair-profile.js", "pair-rules.js", "pair-review.js")]
    assert places == sorted(places) and "profiles: window.OpenProfilePairProfile" in app
    source = (STATIC / "pair-profile.js").read_text(encoding="utf-8")
    assert source.isascii() and not [w for w in ("fetch(", "XMLHttp", "localStorage", "sessionStorage", "indexedDB", "innerHTML") if w in source]
