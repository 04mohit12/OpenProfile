"""Sample Pair Manager, step 7: suggestions and accuracy (sections 5 and 7 of docs/design-pair-review.md).

The first part tests the rules on made-up pairs, the second the two tabs and the strip on the
small page of tests/js/pair_review_page.js. The review report has its own file, test_pair_report.py.
"""
from __future__ import annotations

import json

import pytest

from test_pair_review import STATIC, needs_node, page
from test_pair_table import B, HELP, OPEN

A_REVIEWED = "pair_review_batch_a_reviewed.xls"

# Two people with nothing in common to compare. A test fills in what it is about.
PAIR = """
const COLUMNS = ["PAN|idNumber", "PASSPORT|idNumber", "DOB|dateVal", "GENDER|attrVal", "PERPHONE|phNumber", "EMAIL|emailAddr", "PERNAME|onmFirst"];
const KEYS = ["pan", "passport", "dob", "gender", "phone", "email", "name"];
const pairOf = (given) => ({ members: [0, 1].map((m) => ({ values: KEYS.map((k) => (given[k] ? given[k][m] : "")) })) });
const judge = (given) => suggest.suggest(rules, COLUMNS, pairOf(given));
"""


def judge(**given):
    return page(PAIR + f"return judge({json.dumps(given)});")


SAME_PAN = ["ABCPK1234L", "ABCPK1234L"]
TWO_PANS = ["ABCPK1234L", "ZZTPM9876Q"]
SAME_PASSPORT = ["K1234567", "K1234567"]
TWO_PASSPORTS = ["K1234567", "M7654321"]
SAME_DOB = ["1984-05-12", "1984-05-12"]
TWO_DOBS = ["1984-05-12", "1991-11-30"]
SAME_PHONE = ["9812345670", "+91 98123 45670"]
SAME_EMAIL = ["ravi.k@example.com", "ravi.k@example.com"]
TWO_GENDERS = ["M", "F"]
NAME = ["RAVI KUMAR SHARMA", "RAVI KUMAR SHARMA"]
VARIANT = ["MOHD SALIM KHAN", "MOHAMMED SALIM KHAN"]
SIMILAR = ["LAXMI NARAYAN IYER", "LAKSHMI NARAYAN IYER"]
INITIAL = ["R KUMAR SHARMA", "RAVI KUMAR SHARMA"]
FAMILY = ["RAVI SHARMA", "MEENA SHARMA"]
LAST_NAME = ["RAVI SHARMA", "RAVI PATEL"]
HUF = ["RAVI SHARMA HUF", "RAVI SHARMA"]
FAKE_DOB = ["1900-01-01", "1900-01-01"]

RULES = [
    # rule, what the pair holds, suggestion, confidence, words the reasons must hold
    (1, dict(name=HUF), "no", "medium", ["HUF on one side only"]),
    (1, dict(name=HUF, pan=TWO_PANS), "no", "high", ["HUF on one side only", "different PANs"]),
    (1, dict(name=HUF, pan=SAME_PAN, phone=SAME_PHONE), "no", "medium", ["HUF"]),
    (2, dict(name=NAME, pan=TWO_PANS), "no", "high", ["Different valid PANs"]),
    (2, dict(name=FAMILY, pan=TWO_PANS, dob=TWO_DOBS), "no", "high", ["Different valid PANs", "different birth dates", "different first names"]),
    (2, dict(name=NAME, pan=TWO_PANS, dob=SAME_DOB, phone=SAME_PHONE), "no", "low", ["although the name, birth date and mobile agree"]),
    (2, dict(name=NAME, pan=TWO_PANS, dob=SAME_DOB, email=SAME_EMAIL), "no", "low", ["although the name, birth date and email agree"]),
    (3, dict(name=NAME, pan=SAME_PAN, dob=TWO_DOBS), "maybe", "low", ["Same PAN, but different birth dates"]),
    (3, dict(name=NAME, passport=SAME_PASSPORT, dob=TWO_DOBS), "maybe", "low", ["Same passport, but different birth dates"]),
    (4, dict(name=NAME, dob=TWO_DOBS), "no", "high", ["Different birth dates, both real"]),
    (4, dict(name=NAME, dob=TWO_DOBS, phone=SAME_PHONE), "no", "medium", ["Different birth dates", "although the mobile is the same"]),
    (4, dict(name=NAME, dob=TWO_DOBS, email=SAME_EMAIL), "no", "medium", ["although the email is the same"]),
    (4, dict(name=FAMILY, dob=TWO_DOBS, phone=SAME_PHONE), "no", "high", ["different first names"]),
    (5, dict(name=FAMILY, pan=SAME_PAN), "maybe", "low", ["Same PAN, but different first names"]),
    (6, dict(name=FAMILY), "no", "medium", ["Different first names"]),
    (6, dict(name=FAMILY, phone=SAME_PHONE, dob=SAME_DOB), "no", "medium", ["likely one family"]),
    (6, dict(name=FAMILY, email=SAME_EMAIL), "no", "medium", ["same email", "likely one family"]),
    (6, dict(name=FAMILY, gender=TWO_GENDERS), "no", "high", ["different gender"]),
    (6, dict(name=FAMILY, passport=TWO_PASSPORTS), "no", "high", ["different valid passports"]),
    (6, dict(name=["RAMESH SHARMA", "RAJESH SHARMA"], phone=SAME_PHONE), "no", "medium", ["Different first names"]),
    (7, dict(name=NAME, passport=TWO_PASSPORTS), "no", "medium", ["Different valid passports"]),
    (8, dict(name=NAME, pan=SAME_PAN, gender=TWO_GENDERS), "maybe", "low", ["Same PAN, but different gender"]),
    (8, dict(name=NAME, phone=SAME_PHONE, gender=TWO_GENDERS), "maybe", "low", ["Same mobile, but different gender"]),
    (9, dict(name=NAME, pan=SAME_PAN), "yes", "high", ["Same PAN", "same name"]),
    (9, dict(name=NAME, passport=SAME_PASSPORT, phone=SAME_PHONE, dob=SAME_DOB), "yes", "high", ["Same passport", "same mobile", "same birth date"]),
    (9, dict(name=NAME, phone=SAME_PHONE, dob=SAME_DOB), "yes", "high", ["Same mobile", "same birth date"]),
    (9, dict(name=NAME, phone=SAME_PHONE), "yes", "medium", ["Same mobile", "same name"]),
    (9, dict(name=NAME, email=SAME_EMAIL, dob=SAME_DOB), "yes", "high", ["Same email"]),
    (9, dict(name=NAME, email=SAME_EMAIL), "yes", "medium", ["Same email"]),
    (9, dict(name=VARIANT, phone=SAME_PHONE, dob=SAME_DOB), "yes", "high", ["similar name"]),
    (9, dict(name=SIMILAR, pan=SAME_PAN), "yes", "high", ["Same PAN", "first name is only similar"]),
    (9, dict(name=SIMILAR, phone=SAME_PHONE, dob=SAME_DOB), "yes", "medium", ["Same mobile", "first name is only similar"]),
    (9, dict(name=SIMILAR, phone=SAME_PHONE), "yes", "low", ["first name is only similar"]),
    (9, dict(name=SIMILAR, email=SAME_EMAIL), "yes", "low", ["first name is only similar"]),
    (9, dict(name=INITIAL, phone=SAME_PHONE), "yes", "low", ["first name is only an initial"]),
    (9, dict(name=NAME, passport=TWO_PASSPORTS, pan=SAME_PAN), "yes", "high", ["the passports differ"]),
    (10, dict(name=LAST_NAME, pan=SAME_PAN), "maybe", "low", ["Same PAN, but the names do not match well enough"]),
    (10, dict(pan=SAME_PAN), "maybe", "low", ["Same PAN, but a name is missing"]),
    (11, dict(name=NAME), "maybe", "medium", ["No PAN, passport, mobile or email matches", "same name"]),
    (11, dict(name=NAME, dob=SAME_DOB), "maybe", "medium", ["same birth date"]),
    (11, dict(name=VARIANT, dob=SAME_DOB), "maybe", "medium", ["similar name"]),
    (11, dict(name=SIMILAR, dob=SAME_DOB, gender=["F", "F"]), "maybe", "low", ["first name is only similar"]),
    (11, dict(name=LAST_NAME, phone=SAME_PHONE), "maybe", "low", ["Same mobile, but the names do not match well enough"]),
    (11, dict(), "maybe", "low", ["a name is missing"]),
]


@needs_node
@pytest.mark.parametrize("rule,given,decision,confidence,words", RULES, ids=[f"{r[0]}-{'-'.join(r[1])}-{i}" for i, r in enumerate(RULES)])
def test_each_rule_of_the_design(rule, given, decision, confidence, words):
    got = judge(**given)
    assert (got["rule"], got["decision"], got["confidence"]) == (rule, decision, confidence), got
    for word in words:
        assert word in "; ".join(got["reasons"])


@needs_node
@pytest.mark.parametrize("weak", [
    dict(name=SIMILAR), dict(name=SIMILAR, dob=SAME_DOB), dict(name=SIMILAR, dob=SAME_DOB, gender=["F", "F"]),
    dict(name=SIMILAR, phone=["9999999999", "9999999999"]), dict(name=SIMILAR, phone=["01123456", "01123456"]),
    dict(name=SIMILAR, email=["NA", "NA"]), dict(name=SIMILAR, email=["none given", "none given"]),
    dict(name=SIMILAR, pan=["UNKNOWN", "UNKNOWN"]), dict(name=SIMILAR, pan=["ABC123", "ABC123"]),
    dict(name=SIMILAR, passport=["0", "0"], dob=FAKE_DOB)
])
def test_a_similar_first_name_alone_never_gives_yes(weak):
    got = judge(**weak)
    assert got["decision"] == "maybe" and got["confidence"] == "low"


@needs_node
def test_placeholders_are_not_evidence_for_or_against():
    plain = judge(name=NAME)
    assert judge(name=NAME, dob=["1900-01-01", "1984-05-12"], gender=["0", "F"], phone=["0000000000", "9812345670"]) == plain
    assert judge(name=NAME, dob=FAKE_DOB, gender=["0", "0"]) == plain


@needs_node
def test_every_yes_has_a_match_and_no_reason_holds_a_value():
    got = page(PAIR + """
const choices = {
  pan: [["", ""], ["ABCPK1234L", "ABCPK1234L"], ["ABCPK1234L", "ZZTPM9876Q"], ["NA", "NA"], ["ABC", "ABC"]],
  passport: [["", ""], ["K1234567", "K1234567"], ["K1234567", "M7654321"]],
  dob: [["", ""], ["1984-05-12", "1984-05-12"], ["1984-05-12", "1991-11-30"], ["1900-01-01", "1900-01-01"], ["1984-05-12", "1984-12-05"]],
  gender: [["", ""], ["M", "M"], ["M", "F"], ["0", "0"]],
  phone: [["", ""], ["9812345670", "919812345670"], ["9812345670", "9712345671"], ["9999999999", "9999999999"]],
  email: [["", ""], ["RAVI.K@EXAMPLE.COM", "ravi.k@example.com"], ["NA", "NA"], ["a@b.co", "c@d.co"]],
  name: [["", ""], ["RAVI KUMAR CODE 771", "RAVI KUMAR"], ["LAXMI IYER", "LAKSHMI IYER"], ["MOHD KHAN", "MD KHAN"], ["RAVI SHAH", "MEENA SHAH"],
    ["RAVI SHAH HUF", "RAVI SHAH"], ["R SHAH", "RAVI SHAH"], ["RAMESH SHAH", "RAJESH SHAH"], ["ANITA DEVI", "ANITA"], ["RAVI S/O MOHAN", "RAVI"]]
};
const strong = { pan: 1, passport: 1, phone: 1, email: 1 };
let list = [{}];
for (const k of KEYS) list = list.flatMap((g) => choices[k].map((v, i) => ({ ...g, [k]: v, ["i" + k]: i })));
const bad = [], seen = new Set();
let yes = 0;
for (const given of list) {
  const got = judge(given), text = got.reasons.join("; ").toUpperCase();
  seen.add(got.rule);
  if (got.decision === "yes") { yes += 1; if (!Object.keys(strong).some((k) => given["i" + k] === strong[k])) bad.push(["yes", given]); }
  if (!text || KEYS.some((k) => given[k].some((v) => v.length > 2 && v.split(/[^A-Z0-9@.]+/i).some((w) => w.length > 2 && w !== "HUF" && text.includes(w.toUpperCase()))))) bad.push(["value", given, text]);
}
let turned = 0;
for (let i = 0; i < list.length; i += 13) {
  const other = Object.fromEntries(Object.entries(list[i]).map(([k, v]) => [k, Array.isArray(v) ? [...v].reverse() : v]));
  if (JSON.stringify(judge(list[i])) !== JSON.stringify(judge(other))) turned += 1;
}
return [list.length, yes > 0, bad.slice(0, 3), turned, [...seen].sort((a, b) => a - b)];""")
    assert got == [48000, True, [], 0, list(range(1, 12))]


@needs_node
def test_name_columns_are_read_as_one_name():
    got = page("""
const judge = (columns, one, two) => { const s = suggest.suggest(rules, columns, { members: [{ values: one }, { values: two }] }); return [s.rule, s.decision, s.confidence, s.reasons.join("; ")]; };
const parts = ["PERNAME|onmFirst", "PERNAME|onmMiddle", "PERNAME|onmLast", "PERPHONE|phNumber"], mobile = "9812345670";
return [
  judge(parts, ["RAVI", "", "SHARMA", mobile], ["RAVI", "KUMAR", "SHARMA", mobile]),
  judge(parts, ["RAVI", "", "SHARMA", mobile], ["RAVI", "", "PATEL", mobile]),
  judge(parts, ["RAVI", "", "SHARMA", mobile], ["MEENA", "", "SHARMA", mobile]),
  judge(parts, ["", "", "SHARMA", mobile], ["MEENA", "", "PATEL", mobile]),
  judge(["PERNAME|onmLast", "PERNAME|onmFirst", "PERPHONE|phNumber"], ["SHARMA", "LAXMI", mobile], ["SHARMA", "LAKSHMI", mobile]),
  judge(["FATHERNAME|onmFirst", "PERNAME|onmFirst", "PERPHONE|phNumber"], ["MOHAN SHARMA", "RAVI SHARMA", mobile], ["SURESH PATEL", "RAVI SHARMA", mobile]),
  judge(["PERPHONE|phNumber", "MOBILE|phNumber", "PERNAME|onmFirst"], ["9712345671", mobile, "RAVI SHARMA"], [mobile, mobile, "RAVI SHARMA"])
];""")
    assert [g[:3] for g in got] == [[9, "yes", "medium"], [11, "maybe", "low"], [6, "no", "medium"], [11, "maybe", "low"], [9, "yes", "low"],
                                    [9, "yes", "medium"], [9, "yes", "medium"]]
    assert "a name is missing" in got[3][3]


@needs_node
def test_the_suggestions_agree_with_the_intended_answers_of_the_synthetic_file():
    got = page("""const file = reader.open(bytes()), columns = file.attributes.map((a) => a.name);
return file.pairs.filter((p) => suggest.suggest(rules, columns, p).decision !== p.decision).map((p) => p.number);""", A_REVIEWED)
    assert got == []


# ---------------------------------------------------------------- accuracy, counted by hand


@needs_node
def test_agreement_counts():
    got = page("""const s = (suggested, confidence, decision) => ({ suggested, confidence, decision });
return suggest.agreement([s("yes", "high", "yes"), s("yes", "high", "yes"), s("yes", "medium", "no"), s("no", "high", "no"), s("maybe", "low", "yes"), s("maybe", "low", "maybe")]);""")
    assert got["pairs"] == 6 and got["agree"] == 4
    assert got["table"] == {"yes": {"yes": 2, "no": 1, "maybe": 0}, "no": {"yes": 0, "no": 1, "maybe": 0}, "maybe": {"yes": 1, "no": 0, "maybe": 1}}
    assert got["byConfidence"] == {"high": {"pairs": 3, "agree": 3}, "medium": {"pairs": 1, "agree": 0}, "low": {"pairs": 2, "agree": 1}}


# ---------------------------------------------------------------- the Suggestions tab

SCREEN = OPEN + HELP + """
const text = (name) => css(name).map((n) => n.textContent);
const acceptAll = () => one(all((n) => n.reviewKey === "accept-all"));
const pickIn = (key, value) => change(one(all((n) => n.reviewKey === key)), value);
const lines = () => css("pr-suggestion-row").map((n) => n.textContent);
const file2 = () => reader.open(file.data);
const saved = async () => { press("s", { ctrlKey: true }); click(button("Save", dialogBox())); await until(() => saveState() !== "Writing and checking the file"); };
"""


def screen(script, pair_file=None):
    return page(SCREEN + script, *([pair_file] if pair_file else []))


@needs_node
def test_the_tab_lists_undecided_pairs_and_changes_nothing_by_itself():
    got = screen("""const before = counts(); tab("Suggestions"); const box = css("pr-suggestions")[0].textContent;
return [before === counts(), saveState(), box, css("pr-suggestion-group").map((n) => n.textContent), acceptAll().textContent, lines().length, tabNow()];""", B)
    assert got[0] is True and got[1] == "No unsaved changes" and got[6] == "Suggestions"
    assert "No AI service is used. A suggestion becomes a decision only when you accept it." in got[2]
    assert [g.split(" confidence")[0] for g in got[3]] == ["High", "Medium", "Low"]
    numbers = [int(g.split(" confidence")[1].split(" undecided")[0]) for g in got[3]]
    assert sum(numbers) == 80 and got[4] == f"Accept {numbers[0]} suggestions"
    assert 0 < got[5] < 80


@needs_node
def test_opening_showing_and_exporting_never_write_to_same():
    got = screen("""const at = () => decisionsIn(first), before = JSON.stringify(at());
tab("Suggestions"); pickIn("suggest-from", "low"); tab("Accuracy"); tab("Review"); click(button("Suggestion")); press("ArrowRight"); tab("Suggestions");
click(acceptAll()); click(button("Cancel", dialogBox()));
return [counts(), saveState(), file.writes, before === JSON.stringify(at())];""", B)
    assert "40 of 120 decided" in got[0] and got[1:] == ["No unsaved changes", 0, True]


@needs_node
def test_accept_one_sets_that_pair_only_and_undo_takes_it_back():
    got = screen("""tab("Suggestions"); const row = css("pr-suggestion-row")[0], number = all((n) => n.tagName === "BUTTON", row)[0].textContent.match(/\\d+/)[0];
const all0 = lines().length, before = counts(); click(button("Accept suggestion for pair " + number)); const after = counts(), said = message();
click(button("Undo", one(css("pr-message")))); const undone = counts() === before;
click(button("Accept suggestion for pair " + number)); await saved();
const now = decisionsIn(file.data), was = decisionsIn(first), changed = Object.keys(now).filter((k) => now[k] !== was[k]);
tab("Review"); type(field("Pair number"), number); fire(one(css("pr-goto")), "submit");
return [before, after, said, undone, changed.length === 1 && changed[0] === number, css("pr-by")[0].textContent];""", B)
    assert "40 of 120" in got[0] and "41 of 120" in got[1]
    assert got[2].startswith("Suggestion accepted for pair ") and got[2].endswith("|Undo")
    assert got[3] is True and got[4] is True and got[5].startswith("Accepted suggestion, ")


@needs_node
def test_a_double_click_accepts_one_pair():
    assert "41 of 120" in screen("""tab("Suggestions"); const again = () => one(all((n) => n.reviewKey === "accept:high:0"));
again().focus(); fire(again(), "click", { detail: 1 }); fire(again(), "click", { detail: 2 }); return counts();""", B)


@needs_node
def test_accept_all_starts_at_high_shows_the_counts_and_is_one_undo_step():
    got = screen("""tab("Suggestions"); const chosen = () => one(all((n) => n.tagName === "OPTION" && n.selected, one(all((n) => n.reviewKey === "suggest-from")))).value;
const start = [chosen(), acceptAll().textContent];
click(acceptAll()); const shown = dialogBox().textContent, untouched = counts(); click(button("Accept", dialogBox()));
const after = [counts(), message(), acceptAll().textContent, acceptAll().disabled];
click(button("Undo", one(css("pr-message")))); const undone = counts() === untouched;
pickIn("suggest-from", "low"); const low = acceptAll().textContent;
tab("Review"); tab("Suggestions"); const back = chosen();
pickIn("suggest-from", "medium"); const medium = acceptAll().textContent; click(acceptAll()); click(button("Accept", dialogBox()));
return [start, shown, after, undone, low, back, medium, chosen(), counts()];""", B)
    n = int(got[0][1].split()[1])
    assert got[0][0] == "high" and f"Accept {n} suggestions?" in got[1]
    assert "Pairs that already have a decision are not changed." in got[1]
    assert all(word in got[1] for word in ("Yes", "No", "Maybe"))
    assert f"{40 + n} of 120" in got[2][0] and got[2][1] == f"{n} suggestions accepted|Undo" and got[2][2:] == ["Nothing to accept", True]
    assert got[3] is True and got[4] == "Accept 80 suggestions" and got[5] == "high" and got[7] == "high"
    assert int(got[6].split()[1]) >= n


@needs_node
def test_accept_all_of_one_kind():
    got = screen("""tab("Suggestions"); pickIn("suggest-from", "low"); const sizes = ["yes", "no", "maybe"].map((k) => { pickIn("suggest-kind", k); return Number((acceptAll().textContent.match(/\\d+/) || [0])[0]); });
pickIn("suggest-kind", "no"); const shown = new Set(lines().map((t) => /Yes|No|Maybe/.exec(t)[0]));
const was = decisionsIn(first); click(acceptAll()); click(button("Accept", dialogBox())); await saved(); const now = decisionsIn(file.data);
return [sizes, [...shown], [...new Set(Object.keys(now).filter((k) => !was[k]).map((k) => now[k]))], Object.keys(was).every((k) => was[k] === now[k])];""", B)
    assert sum(got[0]) == 80 and got[1] == ["No"] and got[2] == ["no"] and got[3] is True


@needs_node
def test_only_same_changes_when_suggestions_are_saved():
    assert screen("""tab("Suggestions"); click(acceptAll()); click(button("Accept", dialogBox())); await saved();
const a = reader.open(first), b = file2(); const rest = (f) => JSON.stringify([f.attributes, f.scoreCounts, f.pairs.map((p) => [p.number, p.score, p.members])]);
return [rest(a) === rest(b), Object.keys(decisionsIn(file.data)).length > 40];""", B) == [True, True]


@needs_node
def test_more_pairs_of_a_group_are_shown_on_request_and_a_pair_opens():
    got = screen("""tab("Suggestions"); const n = lines().length; click(all((x) => String(x.reviewKey).startsWith("suggest-more:"))[0]); const more = lines().length;
const link = css("pr-link", css("pr-suggestion-row")[0])[0], number = link.textContent.match(/\\d+/)[0]; click(link);
return [more > n, tabNow(), title() === "Pair " + number];""", B)
    assert got == [True, "Review", True]


@needs_node
def test_nothing_left_to_suggest():
    got = page(SCREEN + """tab("Suggestions"); return [css("pr-suggestions")[0].textContent, acceptAll().disabled, lines().length];""", A_REVIEWED)
    assert "Every pair has a decision." in got[0] and got[1:] == [True, 0]


# ---------------------------------------------------------------- the strip on the Review tab


@needs_node
def test_the_suggestion_is_hidden_on_the_review_tab_until_asked_for():
    got = screen("""const strip = () => css("pr-suggestion").map((n) => n.textContent); const hidden = strip().length;
click(button("Suggestion")); const shown = strip()[0], has1 = has("Accept"), was = title();
click(button("Accept")); const after = [title() !== was, counts(), message()]; press("ArrowLeft");
const by = css("pr-by")[0].textContent, own = strip()[0], accept = has("Accept");
click(button("Suggestion")); return [hidden, shown, has1, after, by, own, accept, strip().length];""", B)
    assert got[0] == 0 and got[1].startswith("Suggestion") and "confidence" in got[1] and got[2] == 1
    assert got[3][0] is True and "41 of 120" in got[3][1] and got[3][2].startswith("Suggestion accepted for pair")
    assert got[4].startswith("Accepted suggestion") and "Same as the decision" in got[5] and got[6] == 0 and got[7] == 0


@needs_node
def test_another_decision_than_the_suggested_one_is_a_decision_of_a_person():
    got = screen("""click(button("Suggestion")); const strip = css("pr-suggestion")[0].textContent, suggested = /Yes|No|Maybe/.exec(strip)[0];
press(suggested === "No" ? "y" : "n"); press("ArrowLeft"); return [css("pr-by")[0].textContent, css("pr-suggestion")[0].textContent];""", B)
    assert got[0].startswith("A person") and "The decision is different" in got[1]


# ---------------------------------------------------------------- where a decision came from


@needs_node
def test_accepted_suggestions_can_be_filtered_and_show_in_the_table():
    got = screen("""tab("Suggestions"); click(button("Accept suggestion for pair " + css("pr-link")[0].textContent.match(/\\d+/)[0]));
tab("Table"); change(labelled("Decided by"), "suggestion"); return [rows().length, css("pr-from", rows()[0])[0].textContent];""", B)
    assert got == [1, "Suggestion"]


@needs_node
def test_accepted_suggestions_do_not_count_as_review_speed():
    assert "Speed shows after 5 decisions" in screen("""tab("Suggestions");
for (let i = 0; i < 8; i++) { state.time += 9000; click(one(all((n) => n.reviewKey === "accept:high:0"))); } return css("pr-pace")[0].textContent;""", B)


@needs_node
def test_the_thresholds_tab_counts_accepted_suggestions():
    got = screen("""tab("Suggestions"); click(button("Accept suggestion for pair " + css("pr-link")[0].textContent.match(/\\d+/)[0]));
tab("Thresholds"); const shown = css("pr-threshold-side")[0].textContent; click(button("Threshold report (CSV)")); return [shown, downloads[0][1]];""", B)
    assert "Based on 41 reviewed pairs: 40 already in the file, 0 by a person, 1 from accepted suggestions, 0 by bulk rules." in got[0]
    assert "From accepted suggestions,1" in got[1]


# ---------------------------------------------------------------- the Accuracy tab


@needs_node
def test_accuracy_of_a_reviewed_file():
    got = page(SCREEN + """tab("Accuracy"); return [css("pr-accuracy")[0].textContent, css("pr-share")[0].textContent, css("pr-matrix").map((n) => n.textContent), filtersShown()];
function filtersShown() { return !css("pr-filters")[0].hidden; }""", A_REVIEWED)
    assert "Compared with 120 decisions" in got[0] and "Counts only: no names, IDs or pair numbers." in got[0]
    assert "120 of 120 agree" in got[0] and got[1] == "100%" and len(got[2]) == 2 and got[3] is False
    assert "54" in got[2][0] and "42" in got[2][0] and "24" in got[2][0]


@needs_node
def test_accuracy_counts_only_decisions_of_people():
    got = screen("""const said = () => css("pr-accuracy")[0].textContent; tab("Accuracy"); const start = said();
tab("Rules"); click(apply()); tab("Accuracy"); const ruled = said();
tab("Suggestions"); click(acceptAll()); click(button("Accept", dialogBox())); tab("Accuracy"); const accepted = said();
const open = reader.open(first).pairs.length - Number(counts().match(/(\\d+) of 120/)[1]);
tab("Review"); for (const n of [41, 42, 43, 44, 45, 46, 47, 48]) { type(field("Pair number"), String(n)); fire(one(css("pr-goto")), "submit"); document.active = null; press("m"); } tab("Accuracy"); const person = said();
const box = one(all((n) => n.reviewKey === "accuracy-file")); box.checked = false; fire(box, "change"); return [start, accepted, ruled, person, said(), open];""", B)
    assert "Compared with 40 decisions" in got[0] and "left out" not in got[0]
    assert "Compared with 40 decisions" in got[1] and "were not decided independently" in got[1] and "accepted suggestions" in got[1]
    assert "Compared with 40 decisions" in got[2] and "bulk-rule decision" in got[2]
    assert got[5] < 40, "the rule and the suggestions really decided pairs"
    assert "Compared with 48 decisions" in got[3]
    assert "Compared with 8 decisions" in got[4]


@needs_node
def test_accuracy_says_that_the_file_does_not_name_who_decided():
    got = screen("""tab("Accuracy"); return css("pr-accuracy")[0].textContent;""", B)
    assert "Count the 40 decisions already in the file" in got and "The .xls does not say who made them" in got


@needs_node
def test_accuracy_without_decisions_and_with_none_counted():
    got = page(SCREEN + """tab("Accuracy"); return [css("pr-accuracy")[0].textContent, css("pr-share").length];""")
    assert "Decide some pairs, or open a reviewed file." in got[0] and got[1] == 0


@needs_node
def test_the_tabs_show_no_customer_value():
    got = page(SCREEN + """tab("Suggestions"); pickIn("suggest-from", "low"); const one1 = css("pr-suggestions")[0].textContent; tab("Accuracy"); const shownText = (one1 + css("pr-accuracy")[0].textContent).toUpperCase();
const words = new Set(reader.open(first).pairs.flatMap((p) => p.members.flatMap((m) => m.values)).filter((v) => String(v || "").length > 5).map((v) => String(v).toUpperCase()));
return [words.size > 50, [...words].filter((w) => shownText.includes(w))];""", B)
    assert got == [True, []]


# ---------------------------------------------------------------- the module


def test_the_files_are_loaded_in_order_and_stay_in_the_browser():
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    places = [index.index(name) for name in ("pair-rules.js", "pair-suggest.js", "pair-report.js", "pair-review.js")]
    assert places == sorted(places)
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "suggest: window.OpenProfilePairSuggest" in app and "report: window.OpenProfilePairReport" in app
    for name in ("pair-suggest.js", "pair-report.js"):
        data = (STATIC / name).read_bytes()
        assert data.isascii() and data.count(b"\r\n") == data.count(b"\n") == data.count(b"\r")
        code = data.decode("ascii")
        for word in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "localStorage", "sessionStorage", "indexedDB", "https:"):
            assert word not in code
