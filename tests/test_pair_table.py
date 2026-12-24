"""Sample Pair Manager, step 5: the table and the bulk rules (sections 3 and 13 of docs/design-pair-review.md).

The first part tests the rules and the review itself; the second part runs the screen on the small
page of tests/js/pair_review_page.js. All pairs are synthetic.
"""
from __future__ import annotations

import re

import pytest

from test_pair_review import SMALL, needs_node, page

B = "pair_review_batch_b.xls"
# The screen with batch B, which has PAN and passport columns and 40 decided pairs, and its Table and Rules tabs.
OPEN = "const app = mount(); const file = onDisk(); const first = file.data; await app.openFile(await file.getFile(), file); "
HELP = """
const tab = (name) => click(one(all((n) => n.getAttribute("role") === "tab" && n.textContent === name)));
const tabNow = () => one(all((n) => n.getAttribute("role") === "tab" && n.getAttribute("aria-selected") === "true")).textContent;
const tick = (label, on = true) => { const box = field(label); box.focus(); box.checked = on; fire(box, "change"); };
const selectAll = () => one(all((n) => n.reviewKey === "select-all"));
const tickAll = (on = true) => { const box = selectAll(); box.checked = on; fire(box, "change"); };
const rows = () => all((n) => n.tagName === "TR" && n.reviewPair);
const bar = () => one(css("pr-action-bar"));
const preview = () => one(css("pr-preview")).textContent;
const has = (text, from) => all((n) => n.tagName === "BUTTON" && n.textContent === text, from).length;
const counts = () => css("pr-progress-text")[0].textContent;
const apply = () => one(all((n) => n.reviewKey === "rule-apply"));
"""
TABLE = OPEN + HELP + "tab('Table'); "
RULES = OPEN + HELP + "tab('Rules'); "

COLUMNS = """["XYZNAME|theFirst", "PAN|numValue", "PASSPORT|numValue", "DOB|dayText"]"""


def small(script):
    return page(SMALL + script)


def table(script, start=TABLE):
    return page(start + script, B)


def in_rules(script):
    return page(RULES + script, B)


# ---------------------------------------------------------------- the rules

@needs_node
@pytest.mark.parametrize("test, states", [
    ("same", ["exact", "similar"]), ("exact", ["exact"]), ("similar", ["similar"]),
    ("conflict", ["conflict"]), ("different", ["conflict", "different"]), ("none", ["none"]),
])
def test_a_field_condition(test, states):
    assert page(f"""return ["exact", "similar", "conflict", "different", "none"].filter((state) =>
        rules.ruleMatches({{ conditions: [{{ column: 0, test: "{test}" }}], value: "no" }}, {{ score: 9, results: [{{ state }}] }})).sort();""") == states


@needs_node
@pytest.mark.parametrize("condition, score, matches", [
    ("{column: 'score', test: 'min', value: 12}", "12", True),
    ("{column: 'score', test: 'min', value: 12}", "11.9", False),
    ("{column: 'score', test: 'max', value: 12}", "12", True),
    ("{column: 'score', test: 'max', value: 12}", "12.1", False),
    ("{column: 'score', test: 'min', value: null}", "12", False),      # no score typed yet
    ("{column: 'score', test: 'max', value: NaN}", "12", False),
    ("{column: 'score', test: 'min', value: 0}", "null", False),       # a pair without a score
    ("{column: 'score', test: 'max', value: 0}", "null", False),
    ("{column: 'score', test: 'min', value: -5}", "-4", True),
    ("{column: 'score', test: 'other', value: 1}", "1", False),
    ("{column: 9, test: 'same'}", "1", False),                         # not a column of this file
])
def test_a_score_condition(condition, score, matches):
    assert page(f"return rules.ruleMatches({{ conditions: [{condition}], value: 'yes' }}, {{ score: {score}, results: [] }});") is matches


@needs_node
def test_all_conditions_must_hold_and_no_condition_matches_nothing():
    assert page("""const item = { score: 12, results: [{ state: "exact" }, { state: "conflict" }] };
        const m = (...conditions) => rules.ruleMatches({ conditions, value: "no" }, item);
        const a = { column: 0, test: "exact" }, b = { column: 1, test: "conflict" }, c = { column: "score", test: "max", value: 5 };
        return [m(), m(a), m(a, b), m(a, b, c)];""") == [False, True, True, False]


@needs_node
def test_the_text_of_a_rule_has_the_full_column_names():
    assert page(f"""const c = {COLUMNS};
        return rules.ruleText({{ value: "no", conditions: [{{ column: "score", test: "min", value: 12.5 }}, {{ column: 1, test: "conflict" }},
          {{ column: 0, test: "same" }}, {{ column: "score", test: "max", value: 20 }}] }}, c);""") == (
        "Score at least 12.5 and PAN|numValue is a conflict and XYZNAME|theFirst is the same or similar and Score at most 20")


@needs_node
def test_only_a_score_condition_makes_it_a_score_rule():
    assert page("""return [[{ column: 0, test: "same" }], [{ column: 0, test: "same" }, { column: "score", test: "max", value: 3 }]]
        .map((conditions) => rules.usesScore({ conditions, value: "no" }));""") == [False, True]


@needs_node
def test_starter_rules_are_found_by_role_and_skipped_without_their_columns():
    got = page(f"""const text = (columns) => rules.starterRules(rules.fieldsOf(columns)).map((s) => [s.name, s.value, rules.ruleText(s, columns)]);
        return [text({COLUMNS}), text(["PASSPORT|numValue", "FULLNAME|name", "BIRTHDT|dob"]), text(["XYZNAME|theFirst", "DOB|dayText"]), text([])];""")
    assert [(name, value) for name, value, _ in got[0]] == [
        ("Different valid PANs", "no"), ("Same PAN and same name", "yes"), ("Different birth dates, no PAN to compare", "no"),
        ("High score and same PAN", "yes")]
    assert got[0][0][2] == "PAN|numValue is a conflict"
    assert got[0][1][2] == "PAN|numValue is exactly the same and XYZNAME|theFirst is the same or similar"
    assert got[0][2][2] == "DOB|dayText is a conflict and PAN|numValue is not evidence"
    assert got[0][3][2] == "Score at least 17 and PAN|numValue is exactly the same"
    assert got[1:] == [[], [], []]


@needs_node
def test_starter_rules_use_every_name_column_or_leave_the_rule_out():
    got = page("""const text = (n) => { const columns = ["PAN|numValue", ...Array.from({ length: n }, (_, i) => `XYZNAME|part${i}`)];
          return rules.starterRules(rules.fieldsOf(columns)).filter((s) => s.name === "Same PAN and same name").map((s) => rules.ruleText(s, columns)); };
        return [text(0), text(2), text(4), rules.MAX_CONDITIONS];""")
    assert got == [[], ["PAN|numValue is exactly the same and XYZNAME|part0 is the same or similar and XYZNAME|part1 is the same or similar"], [], 4]


@needs_node
def test_starter_rules_on_a_realistic_file():
    got = page("""const session = review.createSession(reader.open(bytes()), rules);
        return rules.starterRules(session.fields).map((s) => { const p = session.preview(s);
          return [p.matching.length, p.open.length, p.open.slice(0, 3).map((i) => i.number)]; });""", B)
    assert got == [[35, 26, ["41", "44", "48"]], [49, 34, ["42", "43", "47"]], [7, 6, ["45", "53", "55"]], [15, 8, ["68", "73", "79"]]]


# ---------------------------------------------------------------- the review: rules and marks

CONFLICT = "const rule = { conditions: [{ column: 1, test: 'conflict' }], value: 'no' }; "
SAME = "const rule = { conditions: [{ column: 0, test: 'same' }], value: 'maybe' }; "
LIST = "const list = () => session.items.map((i) => `${i.number} ${i.decision || '-'} ${i.from || '-'}`); "


@needs_node
def test_the_preview_changes_nothing_and_equals_what_is_applied():
    got = small(SAME + LIST + """const before = list(), p = session.preview(rule), after = list();
        const applied = session.applyRule(rule, 5000);
        return { same: JSON.stringify(before) === JSON.stringify(after), matching: p.matching.map((i) => i.number), open: p.open.map((i) => i.number),
          applied: applied.map((i) => i.number), list: list(), time: session.find("12").time, changed: session.counts().changed };""")
    assert got["same"]
    assert got["matching"] == ["12", "14", "13", "20", "21"]
    assert got["open"] == got["applied"] == ["12", "14", "20"]
    assert got["list"] == ["11 no file", "12 maybe rule", "14 maybe rule", "13 yes file", "20 maybe rule", "21 maybe file"]
    assert got["time"] == 5000 and got["changed"] == 3


@needs_node
def test_a_rule_reaches_pairs_the_filter_hides_and_keeps_the_filter():
    assert small(SAME + """session.setFilter({ conflict: true });
        return [session.applyRule(rule, 1).length, session.filter.conflict, shown(), here()];""") == [3, True, ["14"], "14"]


@needs_node
def test_a_rule_with_nothing_to_mark_is_not_a_step():
    assert small(SAME + """const out = [session.applyRule(rule, 1).length, session.applyRule(rule, 2).length, session.rulesUsed().length];
        session.undo(); out.push(session.canUndo, session.rulesUsed().length); return out;""") == [3, 0, 1, False, 0]


@needs_node
def test_normal_undo_takes_a_rule_back_in_one_step_and_in_order():
    assert small(SAME + LIST + """session.goTo("14"); session.decide("no", 1000);
        session.applyRule(rule, 2000); session.goTo("13"); session.decide("no", 3000);
        const undone = [];
        for (let i = 0; i < 4; i++) { const u = session.undo(); undone.push([u && u.map((x) => x.number), here()]); }
        return [undone, list()];""") == [
        [[["13"], "13"], [["12", "20"], "13"], [["14"], "14"], [None, "14"]],
        ["11 no file", "12 - -", "14 - -", "13 yes file", "20 - -", "21 maybe file"]]


@needs_node
def test_undo_rule_keeps_what_a_person_changed_since_and_can_be_undone():
    got = small(SAME + LIST + """session.applyRule(rule, 1000);
        session.goTo("14"); session.decide("yes", 2000);
        const used = session.rulesUsed().map((u) => [u.count, u.time, u.rule.value]);
        const cleared = session.undoRule(session.rulesUsed()[0].rule).map((i) => i.number), after = list(), left = session.rulesUsed().length;
        session.undo();
        return { used, cleared, after, left, back: list(), again: session.rulesUsed().map((u) => u.count) };""")
    assert got["used"] == [[2, 1000, "maybe"]] and got["cleared"] == ["12", "20"]
    assert got["after"] == ["11 no file", "12 - -", "14 yes person", "13 yes file", "20 - -", "21 maybe file"]
    assert got["left"] == 0 and got["again"] == [2]
    assert got["back"] == ["11 no file", "12 maybe rule", "14 yes person", "13 yes file", "20 maybe rule", "21 maybe file"]


@needs_node
def test_two_rules_are_listed_and_undone_apart():
    assert small(CONFLICT + LIST + """session.applyRule(rule, 1); const other = { conditions: [{ column: 0, test: "exact" }], value: "yes" };
        session.applyRule(other, 2);
        const out = [session.rulesUsed().map((u) => u.count)];
        session.undoRule(session.rulesUsed()[0].rule);
        return [...out, session.rulesUsed().map((u) => u.count), list()];""") == [
        [1, 2], [2], ["11 no file", "12 yes rule", "14 - -", "13 yes file", "20 yes rule", "21 maybe file"]]


@needs_node
def test_editing_the_rule_later_does_not_change_a_used_one():
    assert small(SAME + """session.applyRule(rule, 1); rule.value = "no"; rule.conditions[0].test = "conflict"; rule.conditions.push({});
        const used = session.rulesUsed()[0].rule;
        return [used.value, used.conditions, session.undoRule(used).length];""") == [
        "maybe", [{"column": 0, "test": "same"}], 3]


@needs_node
def test_marks_from_the_table_are_a_persons_one_step_and_left_out_of_the_speed():
    got = small(LIST + """const pick = (...n) => n.map((x) => session.find(x));
        const marked = session.mark(pick("11", "12", "13"), "no", 1000).map((i) => i.number), after = list(), at = here();
        const nothing = session.mark(pick("12"), "no", 1000).length;
        session.undo();
        const out = { marked, after, at, nothing, back: list(), can: session.canUndo };
        session.mark(session.items, "yes", 5000);
        return { ...out, speed: session.speed() };""")
    assert got["marked"] == ["12", "13"], "pair 11 is already No"
    assert got["after"] == ["11 no file", "12 no person", "14 - -", "13 no person", "20 - -", "21 maybe file"]
    assert got["at"] == "12" and got["nothing"] == 0 and got["can"] is False
    assert got["back"] == ["11 no file", "12 - -", "14 - -", "13 yes file", "20 - -", "21 maybe file"]
    assert got["speed"] is None


@needs_node
def test_a_hand_decision_after_a_table_mark_counts_for_the_speed_again():
    assert small("""session.goToNext = false; session.mark(session.items, "yes", 5000);
        session.items.forEach((item, i) => { session.goTo(item.number); session.decide("no", 10000 + 36000 * i); });
        return session.speed();""") == 100


@needs_node
def test_the_filter_decided_by_a_rule():
    assert small(SAME + "session.applyRule(rule, 1); session.setFilter({ by: 'rule' }); return shown();") == ["12", "14", "20"]


@needs_node
def test_undo_says_how_many_pairs_it_puts_back():
    assert small(SAME + """const out = [session.undoSize]; session.goTo("14"); session.decide("no", 1); out.push(session.undoSize);
        session.applyRule(rule, 1); out.push(session.undoSize); return out;""") == [0, 1, 2]


# ---------------------------------------------------------------- the tabs

@needs_node
def test_the_tabs_and_their_parts():
    got = table("""const seen = () => [tabNow(), css("pr-card").length, css("pr-table").length, css("pr-rule-box").length, one(css("pr-filters")).hidden === true];
const out = [seen()]; tab("Rules"); out.push(seen()); tab("Review"); out.push(seen());
const tabs = all((n) => n.getAttribute("role") === "tab");
return { out, names: tabs.map((t) => t.textContent), index: tabs.map((t) => t.getAttribute("tabindex")),
  list: one(all((n) => n.getAttribute("role") === "tablist")).getAttribute("aria-label"),
  panel: one(all((n) => n.getAttribute("role") === "tabpanel")).getAttribute("aria-label") };""")
    assert got["out"] == [["Table", 0, 1, 0, False], ["Rules", 0, 0, 5, True], ["Review", 1, 0, 0, False]]
    assert got["names"] == ["Review", "Table", "Rules", "Suggestions", "Thresholds", "Accuracy"] and got["index"] == ["0"] + ["-1"] * 5
    assert got["list"] and got["panel"] == "Review"


@needs_node
def test_arrow_keys_move_between_the_tabs_and_not_between_the_pairs():
    assert table("""tab("Review"); const pair = title(), out = [];
const last = all((n) => n.getAttribute("role") === "tab").length - 1;
for (const key of ["ArrowRight", "ArrowLeft", "ArrowLeft", "ArrowRight"]) { press(key); out.push([tabNow(), document.active.textContent]); }
tab("Review"); return [out, title() === pair, last];""") == [[["Table", "Table"], ["Review", "Review"], ["Accuracy", "Accuracy"], ["Review", "Review"]], True, 5]


@needs_node
def test_there_are_no_tabs_before_a_file_is_open_and_a_new_file_starts_in_review():
    assert page(HELP + """const app = mount(); const tabs = () => all((n) => n.getAttribute("role") === "tab").length; const out = [tabs()];
await app.openFile(fileOf()); out.push(tabs(), tabNow()); tab("Rules"); click(button("Close file")); out.push(tabs());
await app.openFile(fileOf()); out.push(tabNow(), one(css("pr-filters")).hidden === true); return out;""", B) == [0, 6, "Review", 0, "Review", False]


@needs_node
@pytest.mark.parametrize("name", ["Table", "Rules", "Suggestions", "Thresholds", "Accuracy"])
def test_letter_and_arrow_keys_decide_nothing_outside_the_review(name):
    assert table(f"""tab("{name}"); const before = counts(); document.active = null;
for (const key of ["y", "n", "m", "u", "f", "ArrowRight", "ArrowLeft"]) press(key);
return [counts() === before, tabNow(), document.body.classList.contains("pair-focus")];""") == [True, name, False]


@needs_node
def test_undo_save_and_commands_work_in_every_tab():
    assert table("""tab("Review"); press("y"); const out = [];
tab("Rules"); press("k", { ctrlKey: true }); out.push(css("pr-palette")[0].open); css("pr-palette")[0].close();
press("s", { ctrlKey: true }); out.push(dialogBox().open); dialogBox().close();
press("z", { ctrlKey: true }); out.push(saveState(), tabNow()); return out;""") == [True, True, "No unsaved changes", "Rules"]


# ---------------------------------------------------------------- the table

@needs_node
def test_the_table_shows_the_pairs_of_the_filter():
    got = table("""const heads = all((n) => n.tagName === "TH").map((n) => n.textContent.trim());
const row = rows()[0], out = { heads, rows: rows().length, row: row.children.map((c) => c.textContent), more: one(css("pr-more")).textContent };
click(button("Undecided 80")); out.undecided = [rows().length, rows()[0].reviewPair, one(css("pr-more")).textContent];
type(field("Score from"), "21"); out.high = rows().length;
type(field("Score from"), "99"); out.none = [rows().length, css("pr-empty").length, has("Clear filters")]; return out;""")
    assert got["heads"][1:] == ["Pair", "Score", "Names", "PAN", "Passport", "Birth date", "Phone", "Email", "Decision", "Decided by"]
    assert got["rows"] == 40 and got["row"][1] == "1" and got["row"][-1] == "In the file"
    assert "Show 40 more" in got["more"] and "40 of 120 shown" in got["more"] and "every pair in the filter" in got["more"]
    assert got["undecided"][:2] == [40, "41"] and "40 of 80 shown" in got["undecided"][2]
    assert 0 < got["high"] < 40 and got["none"][0] == 0 and got["none"][1] == 1 and got["none"][2] >= 1


@needs_node
def test_names_are_shown_with_their_differences_and_blank_as_blank():
    got = page("""const opened = reader.open(bytes());   // the reader's own values are frozen
const named = (pair, ...names) => ({ ...pair, members: pair.members.map((m, i) => ({ ...m, values: [names[i], ...m.values.slice(1)] })) });
const [a, b, ...others] = opened.pairs; const f = { ...opened, pairs: [named(a, "RAVI NAIR", "ANIL NAIR"), named(b, "RAVI NAIR", null), ...others] };
const app = mount({ reader: { ...reader, open: () => f } }); await app.openFile(fileOf()); """ + HELP + """tab("Table");
const names = (i) => css("pr-names", rows()[i])[0].children.map((c) => c.textContent);
return [names(0), all((n) => n.tagName === "MARK", rows()[0]).map((n) => n.textContent), names(1)[1]];""", B)
    assert got == [["RAVI NAIR", "ANIL NAIR"], ["RAVI", "ANIL"], "blank"]


@needs_node
def test_show_more_adds_rows_until_all_are_there():
    assert table("""const out = [];
for (let i = 0; i < 2; i++) { click(one(all((n) => n.reviewKey === "show-more"))); out.push(rows().length); }
out.push(css("pr-more").length); tab("Review"); tab("Table"); out.push(rows().length); return out;""") == [80, 120, 0, 120]


@needs_node
def test_select_all_covers_every_filtered_pair_and_shows_the_count():
    got = table("""const label = () => one(css("pr-select-all")).textContent.trim(), out = { all: label() };
click(button("Undecided 80")); out.filtered = label(); tickAll();
out.bar = bar().textContent; out.ticked = rows().every((r) => all((n) => n.type === "checkbox" || n.getAttribute("type") === "checkbox", r)[0].checked);
click(button("Mark Maybe")); out.message = message(); out.counts = counts();
click(button("All 120")); out.decided = Object.keys(decisionsIn(first)).length; return out;""")
    assert got["all"] == "Select all 120 pairs" and got["filtered"] == "Select all 80 pairs in this filter"
    assert "80 pairs selected" in got["bar"] and got["ticked"]
    assert got["message"].startswith("80 pairs marked Maybe") and got["message"].endswith("Undo")
    assert "120 of 120 decided" in got["counts"] and "Maybe 93" in got["counts"] and "Yes 17" in got["counts"] and "No 10" in got["counts"]


@needs_node
def test_ticking_pairs_and_marking_them():
    got = table("""click(button("Undecided 80")); const out = { hint: bar().textContent, none: has("Mark No") };
tick("Select pair 41"); tick("Select pair 43"); tick("Select pair 44"); tick("Select pair 43", false);
out.bar = bar().textContent; out.some = [selectAll().checked, selectAll().indeterminate]; out.focus = document.active.getAttribute("aria-label");
click(button("Mark No")); out.message = message(); out.after = bar().textContent; out.open = dialogBox().open;
click(button("All 120")); click(button("Undo", one(css("pr-message")))); out.undone = [message(), saveState()]; return out;""")
    assert "Tick pairs to decide several at once" in got["hint"] and got["none"] == 0
    assert "2 pairs selected" in got["bar"] and got["some"] == [False, True] and got["focus"] == "Select pair 43"
    assert got["message"] == "2 pairs marked No|Undo" and "selected" not in got["after"] and not got["open"]
    assert got["undone"] == ["2 pairs put back", "No unsaved changes"]


@needs_node
def test_a_changed_filter_drops_the_selection_and_the_extra_rows():
    assert table("""click(one(all((n) => n.reviewKey === "show-more"))); tickAll();
const out = [bar().textContent.includes("120 pairs selected")]; click(button("Undecided 80"));
out.push(bar().textContent.includes("selected"), rows().length); tickAll(); click(button("Clear filters")); out.push(bar().textContent.includes("selected"), rows().length);
tickAll(); click(button("Clear selection")); out.push(bar().textContent.includes("selected")); return out;""") == [True, False, 40, False, 40, False]


@needs_node
def test_the_selection_outlives_a_visit_to_the_review():
    assert table("""tick("Select pair 5"); tab("Review"); tab("Table"); return [field("Select pair 5").checked, bar().textContent.includes("1 pair selected")];""") == [True, True]


@needs_node
def test_a_selection_with_decided_pairs_asks_first():
    ask = """tick("Select pair 1"); tick("Select pair 2"); click(button("Undecided 80")); click(button("All 120"));
for (const n of [38, 39, 40, 41, 42]) { if (n === 41) click(one(all((x) => x.reviewKey === "show-more"))); tick(`Select pair ${n}`); }
click(button("Mark No")); const text = dialogBox().textContent, focus = document.active.textContent, before = saveState(); """
    got = table(ask + """click(button("Mark only the 2 undecided", dialogBox())); return [text, focus, before, message(), decisionsIn(first)["40"], saveState()];""")
    assert "Some of these are already decided" in got[0] and "3 of the 5 selected pairs already have a decision." in got[0]
    assert "Cancel" in got[0] and "Change all 5" in got[0]
    assert got[1] == "Mark only the 2 undecided" and got[2] == "No unsaved changes"
    assert got[3] == "2 pairs marked No|Undo" and got[5] == "2 unsaved changes"
    got = table(ask + "click(button('Cancel', dialogBox())); return [saveState(), bar().textContent.includes('5 pairs selected')];")
    assert got == ["No unsaved changes", True]


@needs_node
def test_changing_all_and_a_selection_of_decided_pairs_only():
    got = table("""tick("Select pair 2"); tick("Select pair 3"); click(button("Mark Maybe"));   // both are Yes in the file
const text = dialogBox().textContent; click(button("Change all 2", dialogBox()));
return [text.includes("Mark only"), text.includes("All 2 selected pairs already have a decision."), message(), rows()[1].children.map((c) => c.textContent).slice(-2)];""")
    assert got[:2] == [False, True] and got[2] == "2 pairs marked Maybe|Undo"
    assert "Maybe" in got[3][0] and got[3][1].startswith("Person")


@needs_node
def test_one_decided_pair_is_asked_about_in_plain_words():
    got = table("""tick("Select pair 2"); click(button("Mark Maybe"));
const text = dialogBox().textContent; click(button("Change it", dialogBox())); return [text, message()];""")
    assert "Already decided" in got[0] and "This pair already has a decision." in got[0]
    assert "Some of these" not in got[0] and "1 of the 1" not in got[0]
    assert got[1] == "1 pair marked Maybe|Undo"


@needs_node
def test_a_pair_number_opens_the_pair_in_the_review():
    assert table("""click(button("Undecided 80")); click(button("Open pair 47")); return [tabNow(), title(), document.active.names.has("pr-card")];""") == ["Review", "Pair 47", True]


@needs_node
def test_go_to_pair_opens_the_review():
    assert table("""const box = field("Pair number"); type(box, "60"); fire(css("pr-goto")[0], "submit"); return [tabNow(), title()];""") == ["Review", "Pair 60"]


@needs_node
def test_a_file_without_names_or_ids_has_no_columns_for_them():
    assert page("""const opened = reader.open(bytes()); const f = { ...opened, attributes: opened.attributes.map((a, i) => ({ ...a, name: `OTHER|field${i}` })) };
const app = mount({ reader: { ...reader, open: () => f } }); await app.openFile(fileOf()); """ + HELP + """tab("Table");
return all((n) => n.tagName === "TH").map((n) => n.textContent.trim()).slice(1);""") == ["Pair", "Score", "Decision", "Decided by"]


# ---------------------------------------------------------------- the rules screen

@needs_node
def test_the_rules_screen_starts_with_a_preview_and_marks_nothing():
    got = in_rules("""const out = { box: css("pr-rule-box").map((n) => n.textContent), preview: preview(), apply: apply().textContent, state: saveState() };
out.links = all((n) => n.tagName === "BUTTON" && /^Open pair /.test(n.getAttribute("aria-label") || ""), one(css("pr-preview"))).length;
out.values = [field("Condition 1, field").value, field("Condition 1, test").value]; return out;""")
    assert "Mark pairs by a rule" in got["box"][0] and "never changed" in got["box"][0]
    assert "Starter rules" in got["box"][1] and "Nothing is marked yet" in got["box"][1] and "Rules used on this file" in got["box"][2]
    assert "None yet" in got["box"][2]
    assert "26 undecided pairs would be marked No" in got["preview"] and "35 pairs match. 9 already decided, left as they are." in got["preview"]
    assert got["links"] == 14 and "and 12 more" in got["preview"]
    assert got["apply"] == "Mark 26 pairs as No" and got["state"] == "No unsaved changes"


@needs_node
def test_applying_marks_exactly_the_previewed_pairs_and_each_undo_works():
    got = in_rules("""click(apply()); await pause(1); const out = { message: message(), counts: counts(), apply: [apply().textContent, apply().disabled] };
out.used = css("pr-rule-box")[2].textContent;
press("s", { ctrlKey: true }); click(button("Save", dialogBox())); await until(() => file.writes === 1 && /^All/.test(saveState()));
const was = decisionsIn(first), is = decisionsIn(file.data);
out.changed = Object.keys(is).filter((n) => is[n] !== was[n]); out.kept = Object.keys(was).every((n) => was[n] === is[n]);
out.value = out.changed.every((n) => is[n] === "no"); out.other = reader.differences(first, file.data);
tab("Table"); change(labelled("Decided by"), "rule"); out.rule = rows().map((r) => r.reviewPair); out.by = rows()[0].children.slice(-1)[0].textContent;
tab("Rules"); click(button("Undo rule")); out.undoRule = [message(), saveState(), css("pr-rule-box")[2].textContent.includes("None yet")];
press("z", { ctrlKey: true }); out.back = [message(), saveState()];
press("z", { ctrlKey: true }); out.gone = [message(), saveState()]; return out;""")
    assert got["message"] == "26 pairs marked No by a rule|Undo" and "66 of 120 decided" in got["counts"]
    assert got["apply"] == ["Nothing to mark", True]
    assert "PAN|numValue is a conflict" in got["used"] and "26 pairs" in got["used"] and "uses the score" not in got["used"]
    assert len(got["changed"]) == 26 and got["changed"][:4] == ["41", "44", "48", "52"]
    assert got["kept"] and got["value"] and got["other"] == [] and got["rule"] == got["changed"] and got["by"].startswith("Rule")
    assert got["undoRule"] == ["26 pairs are undecided again|Undo", "26 unsaved changes. Time to save.", True]
    assert got["back"] == ["26 pairs put back", "All changes saved, " + got["back"][1][-5:]]
    assert got["gone"] == ["26 pairs put back", "26 unsaved changes. Time to save."]


@needs_node
def test_building_a_rule():
    got = in_rules("""const out = []; click(button("Add condition"));
change(field("Condition 1, test"), "exact"); change(field("Condition 2, field"), "score"); change(field("Condition 2, test"), "min");
out.push(preview(), apply().disabled); const box = field("Condition 2, score");
type(box, "17"); out.push(preview().includes("8 undecided pairs would be marked No"), field("Condition 2, score") === box, apply().textContent);
out.push(live(), preview().includes("This rule uses the score"));
click(button("Yes", css("pr-rule-box")[0])); out.push(apply().textContent);
click(apply()); out.push(css("pr-rule-box")[2].textContent.includes("uses the score"));
click(button("Remove condition 1")); out.push(field("Condition 1, score").value, all((n) => /^Remove condition/.test(n.getAttribute("aria-label") || "")).length);
for (let i = 0; i < 3; i++) click(button("Add condition")); out.push(button("Add condition").disabled); return out;"""
                   .replace("const out = [];", "const live = () => one(all((n) => n.getAttribute('role') === 'status')).textContent; const out = [];"))
    assert "Enter a score" in got[0] and got[1] is True
    assert got[2:5] == [True, True, "Mark 8 pairs as No"]
    assert "8 undecided pairs" in got[5] and got[6] is True
    assert got[7] == "Mark 8 pairs as Yes" and got[8] is True
    assert got[9:] == ["17", 0, True]


@needs_node
def test_a_rule_that_matches_nothing_or_only_decided_pairs():
    assert in_rules("""const out = []; change(field("Condition 1, field"), "score"); type(field("Condition 1, score"), "99");
out.push([preview().includes("No pair matches"), apply().textContent, apply().disabled]);
type(field("Condition 1, score"), "0"); change(field("Condition 1, test"), "min"); click(apply());
out.push([preview().includes("120 pairs match. All are already decided."), apply().textContent]); return out;""") == [
        [True, "Nothing to mark", True], [True, "Nothing to mark"]]


@needs_node
def test_a_starter_rule_opens_the_preview_only():
    got = in_rules("""const use = all((n) => n.tagName === "BUTTON" && n.textContent === "Use"); const labels = use.map((n) => n.getAttribute("aria-label"));
click(use[1]); return [labels, preview().includes("34 undecided pairs would be marked Yes"), saveState(), field("Condition 2, test").value];""")
    assert got == [["Use rule: Different valid PANs", "Use rule: Same PAN and same name", "Use rule: Different birth dates, no PAN to compare",
                    "Use rule: High score and same PAN"], True, "No unsaved changes", "same"]


@needs_node
def test_a_file_without_a_pan_says_no_starter_rule_fits():
    assert page(OPEN + HELP + """tab("Rules"); return [css("pr-rule-box")[1].textContent.includes("No starter rule fits the columns of this file"),
        field("Condition 1, field").value, preview().includes("29 undecided pairs would be marked No")];""") == [True, "0", True]


@needs_node
def test_a_pair_number_in_the_preview_opens_the_pair():
    assert in_rules("click(button('Open pair 44')); return [tabNow(), title()];") == ["Review", "Pair 44"]


@needs_node
def test_a_hand_decision_after_a_rule_is_a_persons():
    assert in_rules("""click(apply()); tab("Review");
const box = field("Pair number"); type(box, "44"); fire(css("pr-goto")[0], "submit"); const before = one(css("pr-by")).textContent; click(css("pr-decide-maybe")[0]);
const goto2 = field("Pair number"); type(goto2, "44"); fire(css("pr-goto")[0], "submit"); const after = one(css("pr-by")).textContent;
tab("Rules"); click(button("Undo rule")); return [before.split(",")[0], after.split(",")[0], message(), saveState()];""") == [
        "A rule", "A person", "25 pairs are undecided again|Undo", "1 unsaved change"]


# ---------------------------------------------------------------- commands, saving, privacy

@needs_node
def test_commands_open_the_tabs_and_starter_rules_and_never_apply_one():
    got = table("""tab("Review"); const run = (text) => { press("k", { ctrlKey: true }); const box = field("Pair number or command"); type(box, text);
  const names = all((n) => n.getAttribute("role") === "option").map((n) => n.children[0].textContent); press("Enter"); return names; };
const out = []; out.push(run("open table"), tabNow(), run("same name"), tabNow(), preview().includes("34 undecided"), saveState(), run("show maybe"), tabNow());
tab("Rules"); click(apply()); press("k", { ctrlKey: true }); type(field("Pair number or command"), "undo");
out.push(all((n) => n.getAttribute("role") === "option").map((n) => n.children[0].textContent)); return out;""")
    assert got[0] == ["Open the table"] and got[1] == "Table"
    assert got[2] == ["Same PAN and same name: Yes"] and got[3:6] == ["Rules", True, "No unsaved changes"]
    assert got[6][0].startswith("Show Maybe") and got[7] == "Review"
    assert got[8] == ["Undo the last 34 decisions"]


@needs_node
def test_a_bulk_change_saves_when_automatic_saving_is_on():
    assert in_rules("""press("s", { ctrlKey: true }); if (dialogBox().open) dialogBox().close(); tab("Review"); press("y"); press("s", { ctrlKey: true });
const box = all((n) => n.tagName === "INPUT" && n.getAttribute("type") === "checkbox", dialogBox())[0]; box.checked = true; fire(box, "change");
click(button("Save", dialogBox())); await until(() => file.writes === 1 && /^All/.test(saveState()));
tab("Rules"); click(apply()); await until(() => file.writes === 2 && /^All/.test(saveState())); return Object.keys(decisionsIn(file.data)).length;""") >= 65


@needs_node
def test_the_reminder_counts_from_the_bulk_change():
    got = in_rules("""click(apply()); const out = [message()]; tab("Review");
let presses = 0; while (presses < 80 && !message().includes("time to save")) { press("m"); presses += 1; }
return [...out, saveState()];""")
    assert got == ["26 pairs marked No by a rule|Undo", "51 unsaved changes. Time to save."]   # 26 by the rule and 25 more


@needs_node
def test_no_field_holds_a_customer_value_and_the_browser_keeps_none():
    got = table("""const values = () => all((n) => n.tagName === "INPUT").map((n) => n.value || "").filter(Boolean); tickAll(); const out = [...values()];
tab("Rules"); click(apply()); out.push(...values()); tab("Review"); out.push(...values());
return [out, [...stored.keys()], all((n) => n.getAttribute("contenteditable")).length];""")
    assert got == [[], [], 0]


@needs_node
def test_the_rules_module_still_has_no_network_or_storage():
    from test_pair_review import STATIC
    source = (STATIC / "pair-rules.js").read_text(encoding="utf-8")
    assert not re.search(r"fetch\(|XMLHttpRequest|https?:|localStorage|sessionStorage|indexedDB|setItem", source)
