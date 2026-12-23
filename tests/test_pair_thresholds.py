"""Sample Pair Manager, step 6: thresholds (section 6 of docs/design-pair-review.md).

The first part tests the calculations on small lists worked out by hand; the second part runs the
Thresholds tab on the small page of tests/js/pair_review_page.js. All pairs are synthetic.
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path

import pytest

from test_pair_review import STATIC, needs_node, page
from test_pair_table import B, HELP, OPEN

# Seven decided pairs and one undecided pair; 200 pairs in Score Counts.
SMALL = """
const counts = [[4, 100], [5, 50], [6, 30], [7, 20]].map(([score, frequency]) => ({ score, frequency }));
const pairs = [[4.2, "no"], [4.6, "no"], [5.1, "no"], [5.5, "maybe"], [6.0, "yes"], [6.4, "yes"], [7.3, "yes"], [7.9, null]]
  .map(([score, decision]) => ({ score, decision }));
const rule = (yes, no, atLeast) => ({ yes, no, atLeast });
const lines = (r, p = pairs, c = counts) => thresholds.suggestLines(p, c, r);
const some = (n, score, decision) => Array.from({ length: n }, () => ({ score, decision }));
"""
SCREEN = OPEN + HELP + """
const text = (name) => css(name).map((n) => n.textContent);
const area = (i) => css("pr-area")[i].textContent;
const pop = () => css("pr-area-count").map((n) => n.textContent);
const slider = (name) => one(all((n) => n.getAttribute("role") === "slider" && n.getAttribute("aria-label") === name));
const at = (name) => slider(name).getAttribute("aria-valuetext");
const lineAt = () => [at("Clerical review from"), at("Autolink from")];
const key = (name, k, times = 1) => { for (let i = 0; i < times; i++) { slider(name).focus(); press(k); } };
const include = () => one(all((n) => n.tagName === "INPUT" && n.type === "checkbox", one(css("pr-thresholds"))));
const screenText = () => one(css("pr-thresholds")).textContent;
const reopen = async () => {
  click(button("Close file"));
  if (dialogBox().open) click(button("Close without saving"));
  await app.openFile(await file.getFile(), file);
};
const applyRule = (name) => { tab("Rules"); click(button(`Use rule: ${name}`)); click(apply()); tab("Thresholds"); };
const decide = (number, key) => { tab("Review"); type(field("Pair number"), String(number)); fire(css("pr-goto")[0], "submit"); fire(document.body, "keydown", { key }); tab("Thresholds"); };
tab('Thresholds');
"""


def small(script):
    return page(SMALL + script)


def screen(script, start=SCREEN):
    return page(start + script, B)


# ---------------------------------------------------------------- the suggested lines

@needs_node
def test_the_defaults_are_95_95_and_10():
    assert page("return thresholds.RULE;") == {"yes": 95, "no": 95, "atLeast": 10}


@needs_node
def test_the_suggested_lines_by_hand():
    got = small("return lines(rule(95, 95, 2));")
    # From 6.0 up: 3 of 3 Yes; from 5.0 up only 3 of 5. Below 5.0: 2 of 2 No; below 6.0 only 3 of 4.
    assert got["autolink"] == {"at": 6, "pairs": 3, "hits": 3, "weighted": 100, "near": {"pairs": 2, "hits": 2}}
    assert got["clerical"] == {"at": 5, "pairs": 2, "hits": 2, "weighted": 100, "near": {"pairs": 2, "hits": 2}}
    assert got["cross"] is False


@needs_node
def test_a_maybe_counts_against_both_lines():
    """5.0 up has 3 Yes, 1 No, 1 Maybe: 60%. Below 6.0 there are 3 No and 1 Maybe: 75%."""
    assert small("""return [lines(rule(60, 95, 2)).autolink.at, lines(rule(61, 95, 2)).autolink.at,
        lines(rule(95, 75, 2)).clerical.at, lines(rule(95, 76, 2)).clerical.at];""") == [5, 6, 6, 5]


@needs_node
def test_weak_scores_hidden_by_strong_ones_are_shown_beside_the_total():
    got = small("return lines(rule(60, 95, 2)).autolink;")
    assert (got["pairs"], got["hits"], got["near"]) == (5, 3, {"pairs": 2, "hits": 0})


@needs_node
def test_the_weighted_share_follows_score_counts():
    """Bands 5, 6 and 7 hold 50, 30 and 20 pairs, with 0, 100 and 100% Yes: 50 of 100.
    Bands 4 and 5 hold 100 and 50 pairs, with 100 and 50% No: 125 of 150."""
    got = small("return [lines(rule(60, 95, 2)).autolink.weighted, lines(rule(95, 75, 2)).clerical.weighted];")
    assert got[0] == 50
    assert got[1] == pytest.approx(83.333, abs=0.001)


@needs_node
def test_lines_that_cross_are_reported():
    got = small("return lines(rule(60, 75, 2));")
    assert (got["autolink"]["at"], got["clerical"]["at"], got["cross"]) == (5, 6, True)


@needs_node
@pytest.mark.parametrize("at_least, found", [(3, [6, None]), (4, [None, None])])
def test_too_few_reviewed_pairs_give_no_line(at_least, found):
    assert small(f"const l = lines(rule(95, 95, {at_least})); return [l.autolink && l.autolink.at, l.clerical && l.clerical.at];") == found


@needs_node
@pytest.mark.parametrize("yes, no, found", [(19, 1, True), (18, 1, False)])
def test_exactly_95_percent_is_enough(yes, no, found):
    """19 of 20 is 95%; 18 of 19 is 94.7%. The No stands at the lowest score of the same band."""
    assert small(f"""const l = lines(thresholds.RULE, [...some({yes}, 7.2, "yes"), ...some({no}, 7.0, "no")], [{{ score: 7, frequency: 9 }}]);
        return Boolean(l.autolink);""") is found


@needs_node
def test_undecided_pairs_and_pairs_without_a_score_are_left_out():
    assert small("""const extra = [...pairs, ...some(50, 6.2, null), ...some(50, null, "no")];
        return JSON.stringify(lines(rule(95, 95, 2), extra)) === JSON.stringify(lines(rule(95, 95, 2)));""") is True


@needs_node
def test_without_reviewed_pairs_there_is_no_line():
    assert small("return [lines(rule(95, 95, 1), some(5, 6, null)), lines(rule(95, 95, 1), [])];") == [
        {"autolink": None, "clerical": None, "cross": False}] * 2


@needs_node
def test_without_score_counts_the_lines_come_from_the_pairs_alone():
    got = small("return lines(rule(95, 95, 2), pairs, null);")
    # In half scores: from 6.0 up all Yes. Below 5.5 all three are No.
    assert (got["autolink"]["at"], got["autolink"]["weighted"]) == (6, None)
    assert (got["clerical"]["at"], got["clerical"]["pairs"], got["clerical"]["weighted"]) == (5.5, 3, None)


# ---------------------------------------------------------------- the three areas and the bars

@needs_node
def test_the_three_areas_by_hand():
    assert small("return thresholds.areas(pairs, counts, 5, 6);") == [
        {"population": 100, "yes": 0, "maybe": 0, "no": 2},
        {"population": 50, "yes": 0, "maybe": 1, "no": 1},
        {"population": 50, "yes": 3, "maybe": 0, "no": 0}]


@needs_node
def test_the_areas_always_add_up_to_score_counts():
    got = small("""const sums = [];
        for (let c = 4; c <= 8; c += 0.5) for (let a = c; a <= 8; a += 0.5) {
          const parts = thresholds.areas(pairs, counts, c, a), sum = (k) => parts.reduce((s, p) => s + p[k], 0);
          sums.push([sum("population"), sum("yes"), sum("maybe"), sum("no")].join());
        }
        return [sums.length, [...new Set(sums)]];""")
    assert got == [45, ["200,3,1,3"]]


@needs_node
def test_a_score_on_a_line_belongs_to_the_area_above_it():
    assert small("""const p = [{ score: 6, decision: "yes" }, { score: 5, decision: "no" }];
        return thresholds.areas(p, counts, 5, 6).map((x) => [x.yes, x.no]);""") == [[0, 0], [0, 1], [1, 0]]


@needs_node
def test_the_areas_without_score_counts():
    assert small("return thresholds.areas(pairs, null, 5, 6).map((a) => a.population);") == [None, None, None]


@needs_node
def test_the_bars_by_hand():
    got = small("return thresholds.bars(pairs, counts);")
    assert [(b["from"], b["yes"], b["maybe"], b["no"], b["population"]) for b in got] == [
        (4, 0, 0, 1, 100), (4.5, 0, 0, 1, 0), (5, 0, 0, 1, 50), (5.5, 0, 1, 0, 0),
        (6, 2, 0, 0, 30), (6.5, 0, 0, 0, 0), (7, 1, 0, 0, 20), (7.5, 0, 0, 0, 0)]
    assert {b["to"] - b["from"] for b in got} == {0.5}


@needs_node
def test_finer_score_counts_are_added_up_per_half_score():
    assert small("""return thresholds.bars([{ score: 4.4, decision: "no" }], [{ score: 4.1, frequency: 5 }, { score: 4.3, frequency: 6 }, { score: 4.5, frequency: 7 }])
        .map((b) => [b.from, b.no, b.population]);""") == [[4, 1, 11], [4.5, 0, 7]]


@needs_node
def test_a_very_wide_score_range_gets_wider_bars():
    got = small("""const b = thresholds.bars([{ score: -40, decision: "no" }, { score: 200, decision: "yes" }], null);
        return [b.length <= 120, b[0].from <= -40, b[b.length - 1].to > 200, b.reduce((s, x) => s + x.yes + x.no, 0)];""")
    assert got == [True, True, True, 2]


# ---------------------------------------------------------------- the tab

@needs_node
def test_the_thresholds_tab_hides_the_filters_and_the_pairs():
    got = screen("""return [all((n) => n.getAttribute("role") === "tab").map((n) => n.textContent), tabNow(),
        one(css("pr-filters")).hidden, css("pr-card").length];""")
    assert got[0] == ["Review", "Table", "Rules", "Suggestions", "Thresholds", "Accuracy"]
    assert got[1:] == ["Thresholds", True, 0]


@needs_node
def test_the_suggested_lines_of_the_synthetic_file():
    """40 decided pairs. From 13.0 up: 16 of 16 Yes; one step lower the No at 12.8 makes 16 of 17 (94.1%).
    Below 8.0 there are only 7 decided pairs, and below 8.5 only 6 of 10 are No."""
    got = screen("return [screenText(), lineAt(), pop()];")
    assert "Autolink from 13.0: 16 of 16 reviewed pairs from here up are Yes (100%)" in got[0]
    assert "Clerical review: no score meets the rule yet" in got[0]
    assert got[1] == ["3.0", "13.0"]
    assert got[2] == ["0", "57,279", "2,200"]       # of 59,479


@needs_node
def test_the_rule_can_be_changed():
    """With 5 pairs on each side: below 7.0 there are 5 of 5 No."""
    got = screen("""change(field("Reviewed pairs on each side, at least"), "5");
        const five = [lineAt(), pop(), area(0), area(1), area(2)];
        change(field("Reviewed pairs on each side, at least"), "0");
        const zero = field("Reviewed pairs on each side, at least").value;
        change(field("Autolink: Yes at least, in percent"), "90");
        const ninety = at("Autolink from");
        change(field("Autolink: Yes at least, in percent"), "101");
        return [...five, zero, ninety, field("Autolink: Yes at least, in percent").value];""")
    assert got[0] == ["7.0", "13.0"]
    assert got[1] == ["43,489", "13,790", "2,200"]
    assert "Yes 0" in got[2] and "No 5" in got[2] and "No reviewed pair on the wrong side" in got[2]
    assert "Yes 1" in got[3] and "Maybe 13" in got[3] and "No 5" in got[3] and "19 reviewed here" in got[3]
    assert "Yes 16" in got[4]
    # From 11.2 to 12.8 there are 1 Yes, 1 Maybe... 90% first holds from 12.0 up: 16 of 17.
    assert got[5:] == ["5", "12.0", "90"]


@needs_node
def test_the_frequency_assumption_is_written_on_the_tab():
    assert ('Assumption: "Frequency" in Score Counts is read as the number of pairs at that score in the whole population.'
            in screen("return screenText();"))


@needs_node
def test_the_lines_move_with_the_keys_in_half_steps_and_cannot_cross():
    got = screen("""const out = [];
        const now = () => out.push(lineAt().join(" "));
        key("Autolink from", "ArrowLeft"); now();
        key("Autolink from", "ArrowDown"); now();
        key("Clerical review from", "ArrowRight", 2); now();
        key("Clerical review from", "ArrowUp"); now();
        key("Clerical review from", "End"); now();
        key("Autolink from", "End"); now();
        key("Autolink from", "PageDown"); now();
        key("Autolink from", "Home"); now();
        key("Clerical review from", "Home"); now();
        return [out, document.activeElement === slider("Clerical review from"), tabNow(), slider("Autolink from").getAttribute("aria-valuemin"),
          slider("Autolink from").getAttribute("aria-valuemax")];""")
    assert got[0] == ["3.0 12.5", "3.0 12.0", "4.0 12.0", "4.5 12.0", "12.0 12.0", "12.0 22.0", "12.0 20.0", "12.0 12.0", "3.0 12.0"]
    assert got[1:] == [True, "Thresholds", "3", "22"]


@needs_node
def test_a_line_can_be_typed():
    got = screen("""const out = [];
        for (const [name, value] of [["Autolink from", "11.3"], ["Clerical review from", "7"], ["Clerical review from", ""], ["Clerical review from", "abc"],
          ["Clerical review from", "50"], ["Autolink from", "2"]]) {
          change(one(all((n) => n.tagName === "INPUT" && n.getAttribute("aria-label") === name)), value);
          out.push([...lineAt(), one(all((n) => n.tagName === "INPUT" && n.getAttribute("aria-label") === name)).value].join(" "));
        }
        return out;""")
    assert got == ["3.0 11.5 11.5", "7.0 11.5 7.0", "7.0 11.5 7.0", "7.0 11.5 7.0", "11.5 11.5 11.5", "11.5 11.5 11.5"]


@needs_node
def test_a_line_can_be_dragged():
    """The chart is 640 wide here, with 40 on the left and 6 on the right for 38 half scores from 3.0: 8.0 is at 196.3."""
    got = screen("""const line = slider("Clerical review from");
        fire(line, "pointermove", { clientX: 196, pointerId: 1 });
        const before = at("Clerical review from");
        fire(line, "pointerdown", { clientX: 40, pointerId: 1, button: 0 });
        fire(line, "pointermove", { clientX: 196, pointerId: 1 });
        const during = at("Clerical review from"), same = slider("Clerical review from") === line;
        fire(line, "pointerup", { clientX: 196, pointerId: 1 });
        fire(line, "pointermove", { clientX: 300, pointerId: 1 });
        return [before, during, same, at("Clerical review from"), pop()[0]];""")
    # Below 8.0: 43,489 + 2,421 + 2,058
    assert got == ["3.0", "8.0", True, "8.0", "47,968"]


@needs_node
def test_mistakes_on_the_wrong_side_are_named():
    got = screen("""key("Autolink from", "ArrowLeft");
        const linked = area(2);
        key("Clerical review from", "ArrowRight", 17);
        return [linked, at("Clerical review from"), area(0), area(1)];""")
    assert "1 No would be linked wrongly" in got[0]                 # 12.8
    assert got[1] == "11.5"
    assert "1 Yes would be lost" in got[2]                          # 11.2
    assert "11.5 to under 12.5" in got[3]


@needs_node
def test_lines_on_the_same_score_leave_no_review_area():
    got = screen("key('Clerical review from', 'End'); return [area(1), pop()];")
    assert "No scores" in got[0]
    assert got[1] == ["57,279", "0", "2,200"]


@needs_node
def test_back_to_suggested():
    got = screen("""const back = () => button("Back to suggested");
        const atFirst = back().disabled;
        key("Autolink from", "ArrowLeft", 3);
        const moved = [back().disabled, at("Autolink from")];
        click(back());
        return [atFirst, ...moved, back().disabled, at("Autolink from")];""")
    assert got == [True, False, "11.5", True, "13.0"]


@needs_node
def test_moved_lines_stay_when_the_tab_is_left_and_go_with_the_file():
    got = screen("""key("Autolink from", "ArrowLeft");
        tab("Review"); tab("Thresholds");
        const kept = at("Autolink from");
        await reopen(); tab("Thresholds");
        return [kept, at("Autolink from")];""")
    assert got == ["12.5", "13.0"]


@needs_node
def test_moving_the_lines_changes_no_decision():
    got = screen("""key("Autolink from", "ArrowLeft", 5); key("Clerical review from", "ArrowRight", 5);
        press("y"); press("n"); press("m"); press("u"); press("f");
        return [saveState(), counts().includes("40 of 120 decided"), tabNow(), file.writes, stored.size];""")
    assert got == ["No unsaved changes", True, "Thresholds", 0, 0]


@needs_node
def test_crossing_lines_give_a_message_and_no_review_count():
    """Yes at least 40%: from 3.0 up 17 of 40 are Yes (42.5%). No at least 50%: below 9.0 there are 7 No and 6 Maybe."""
    got = screen("""change(field("Reviewed pairs on each side, at least"), "5");
        change(field("Autolink: Yes at least, in percent"), "40");
        change(field("Clerical review: No at least, in percent"), "50");
        const crossed = [text("pr-warning").join(), pop()[1]];
        key("Autolink from", "End");
        return [...crossed, pop()[1]];""")
    assert "The two suggested lines cross" in got[0]
    assert got[1] == "-"
    assert got[2] != "-"


# ---------------------------------------------------------------- where the decisions come from

@needs_node
def test_the_sources_of_the_decisions_are_always_shown():
    got = screen("""const before = screenText();
        decide(41, "n"); decide(42, "n");
        return [before, screenText()];""")
    assert "Based on 40 reviewed pairs: 40 already in the file, 0 by a person, 0 from accepted suggestions, 0 by bulk rules. 80 undecided pairs are left out." in got[0]
    assert "The .xls does not say who made the 40 decisions already in it" in got[0]
    assert "Based on 42 reviewed pairs: 40 already in the file, 2 by a person, 0 from accepted suggestions, 0 by bulk rules. 78 undecided pairs are left out." in got[1]


SCORE_RULE = 'applyRule("High score and same PAN");'


@needs_node
def test_decisions_by_a_rule_with_a_score_are_left_out_until_they_are_included():
    got = screen(SCORE_RULE + """
        const out = [include().checked, screenText()];
        include().checked = true; fire(include(), "change");
        out.push(include().checked, screenText());
        include().checked = false; fire(include(), "change");
        out.push(include().checked, screenText() === out[1]);
        return out;""")
    assert got[0] is False
    assert "Include 8 pairs decided by rules that use the score (left out now: they would only repeat the score)" in got[1]
    assert "Based on 40 reviewed pairs: 40 already in the file, 0 by a person, 0 from accepted suggestions, 0 by bulk rules." in got[1]
    assert "16 of 16 reviewed pairs" in got[1]
    assert got[2] is True
    assert "Based on 48 reviewed pairs: 40 already in the file, 0 by a person, 0 from accepted suggestions, 8 by bulk rules." in got[3]
    assert "Autolink from 12.0: 24 of 25 reviewed pairs from here up are Yes (96%)" in got[3]
    assert "left out now" not in got[3]
    assert got[4:] == [False, True]


@needs_node
def test_decisions_by_a_rule_without_a_score_count():
    got = screen("""applyRule("Different valid PANs");
        return [screenText(), include().disabled];""")
    assert "Based on 66 reviewed pairs: 40 already in the file, 0 by a person, 0 from accepted suggestions, 26 by bulk rules." in got[0]
    assert "No pairs were decided by rules that use the score" in got[0]
    assert got[1] is True


@needs_node
def test_a_score_rule_decision_changed_by_a_person_counts():
    got = screen(SCORE_RULE + """
        decide(68, "n");
        return screenText();""")
    assert "Include 7 pairs" in got
    assert "Based on 41 reviewed pairs: 40 already in the file, 1 by a person" in got


@needs_node
def test_the_choice_to_include_goes_with_the_file():
    got = screen(SCORE_RULE + """
        include().checked = true; fire(include(), "change");
        await reopen();
        """ + SCORE_RULE + "return include().checked;")
    assert got is False


# ---------------------------------------------------------------- chart and table

@needs_node
def test_the_chart_has_hover_details_and_a_table_with_the_same_figures():
    got = screen("""const svg = one(all((n) => n.tagName === "SVG"));
        fire(svg, "pointermove", { clientX: 198, clientY: 100 });          // the bar of 8.0
        const tip = one(css("pr-tip")), shown = [tip.hidden, tip.textContent];
        fire(svg, "pointerleave", {});
        const table = one(all((n) => n.tagName === "TABLE"));
        const cells = all((n) => n.tagName === "TR", table).map((r) => r.children.map((c) => c.textContent));
        const column = (i) => cells.slice(1).reduce((s, r) => s + Number(r[i].replace(/,/g, "")), 0);
        return [shown, tip.hidden, cells[0], cells.length, cells.find((r) => r[0] === "8.0"), [1, 2, 3, 4].map(column)];""")
    assert got[0] == [False, "Score 8.0 to under 8.5Reviewed: Yes 0, Maybe 2, No 1Score Counts: 1,746"]
    assert got[1:4] == [True, ["Score from", "Yes", "Maybe", "No", "Score Counts"], 39]
    assert got[4] == ["8.0", "0", "2", "1", "1,746"]
    assert got[5] == [17, 13, 10, 59479]


@needs_node
def test_a_file_without_score_counts():
    got = page("""const app = mount({ reader: { ...reader, open: (...a) => ({ ...reader.open(...a), scoreCounts: null }) } });
        await app.openFile(fileOf()); """ + HELP + """tab("Thresholds");
        return [one(css("pr-thresholds")).textContent, css("pr-area-count").map((n) => n.textContent)];""", B)
    assert "This file has no Score Counts in the usual layout" in got[0]
    assert "Autolink from 13.0: 16 of 16" in got[0]
    assert "weighted" not in got[0] and "Assumption" not in got[0]
    assert got[1] == ["-", "-", "-"]


@needs_node
def test_a_file_without_decisions():
    got = page("""const app = mount(); await app.openFile(fileOf()); """ + HELP + """tab("Thresholds");
        return [one(css("pr-thresholds")).textContent, css("pr-area-count").map((n) => n.textContent)];""")
    assert "Autolink: no score meets the rule yet" in got[0]
    assert "Based on 0 reviewed pairs" in got[0]
    assert "No reviewed pairs here" in got[0]
    assert got[1] == ["0", "59,473", "0"]


# ---------------------------------------------------------------- the report

def _csv(text):
    return list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))


@needs_node
def test_the_threshold_report():
    got = screen(SCORE_RULE + """key("Autolink from", "ArrowLeft");
        click(button("Threshold report (CSV)"));
        const values = new Set(reader.open(bytes()).pairs.flatMap((p) => p.members.flatMap((m) => m.values)).filter((v) => typeof v === "string" && v.length > 3));
        const [name, csv] = downloads[0];
        return [name, csv, [...values].filter((v) => csv.includes(v)), file.writes];""")
    rows = _csv(got[1])
    find = lambda first: next(r for r in rows if r and r[0] == first)
    assert got[0] == "batch_thresholds.csv"
    assert find("Autolink rule")[1] == "Lowest score from which at least 95% of the reviewed pairs are Yes"
    assert find("Clerical review rule")[1] == "Highest score below which at least 95% of the reviewed pairs are No"
    assert find("Reviewed pairs on each side, at least")[1] == "10"
    assert find("Reviewed pairs used")[1] == "40"
    assert find("Undecided pairs, left out")[1] == "72"
    assert find("Decided by rules that use the score")[1] == "8 pairs, left out"
    assert find("Suggested autolink")[1:6] == ["13", "16", "16", "100", "100"]
    assert find("Suggested clerical review")[1] == "No score meets the rule yet"
    assert find("Lines moved by hand")[1] == "Yes"
    assert find("Autolink")[1:] == ["12.5", "", "2598", "4.4", "16", "0", "1"]       # 2,200 + 398
    assert find("Assumption")[1].startswith('"Frequency" in Score Counts is read as')
    table = rows[next(i for i, r in enumerate(rows) if r and r[0] == "Score from"):]
    assert table[1] == ["3", "0", "0", "0", "9006"]
    assert len(table) == 39
    assert got[2:] == [[], 0]


@needs_node
def test_the_threshold_report_says_when_score_rules_are_included():
    got = screen(SCORE_RULE + """include().checked = true; fire(include(), "change");
        click(button("Threshold report (CSV)")); return downloads[0][1];""")
    assert ["Decided by rules that use the score", "8 pairs, included"] in [r[:2] for r in _csv(got)]


@needs_node
def test_the_threshold_report_as_excel():
    got = screen("""click(button("Threshold report (Excel)"));
        return [downloads[0][0], Buffer.from(downloads[0][1]).toString("base64")];""")
    import base64

    import openpyxl
    data = io.BytesIO(base64.b64decode(got[1]))
    assert got[0] == "batch_thresholds.xlsx"
    assert zipfile.ZipFile(data).testzip() is None
    sheet = openpyxl.load_workbook(data)["Thresholds"]
    values = [[c.value for c in row] for row in sheet.iter_rows()]
    assert next(r for r in values if r[0] == "Suggested autolink")[1] == 13
    assert next(r for r in values if r[0] == 3)[4] == 9006


# ---------------------------------------------------------------- the files

def test_the_app_loads_the_module_before_the_screen():
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert index.index("/static/pair-thresholds.js") < index.index("/static/pair-review.js")
    assert "thresholds: window.OpenProfilePairThresholds" in app and "xlsx: window.OpenProfileXlsx" in app and "csv: window.OpenProfileCsv" in app


def test_the_module_has_no_network_or_storage_and_is_plain_ascii():
    file = STATIC / "pair-thresholds.js"
    source = file.read_text(encoding="utf-8").replace('"http://www.w3.org/2000/svg"', "")    # the name of SVG, not an address
    assert not re.search(r"fetch\(|XMLHttpRequest|https?:|localStorage|sessionStorage|indexedDB|setItem|innerHTML", source)
    for path in (file, Path(__file__)):
        data = path.read_bytes()
        assert data.isascii(), path.name
        assert data.count(b"\n") == data.count(b"\r\n") == data.count(b"\r"), path.name


def test_the_chart_uses_the_decision_colours():
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    for name in ("yes", "no", "maybe"):
        assert re.search(r"\.pr-fill-%s \{ fill: var\(--decide-%s\); \}" % (name, name), css)
