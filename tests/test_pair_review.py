"""Sample Pair Manager, step 3: the Review screen (section 3 of docs/design-pair-review.md).

The first part tests the review itself: filters, moving, deciding, Undo, labels.
The second part runs the screen on a small page (tests/js/pair_review_page.js) that
delivers clicks and keys. All pairs are synthetic.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
MODULE = STATIC / "pair-review.js"
PAGE = ROOT / "tests" / "js" / "pair_review_page.js"
FIXTURES = ROOT / "tests" / "fixtures"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def page(script, file="pair_review_batch_a.xls"):
    done = subprocess.run([NODE, str(PAGE), str(STATIC), str(FIXTURES / file)], input=json.dumps({"script": script}),
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


# Six small pairs with known scores and decisions. Pair 14 has a conflicting birth date.
SMALL = """
const member = (name, dob) => ({ memrecno: 1, source: "SRC", more: null, values: [name, dob] });
const pair = (number, score, decision, problem, one, two) =>
  ({ number, score, original: score, decision, problem: problem || null, members: [member(...one), member(...two)] });
const small = () => ({ attributes: [{ name: "PERNAME|onmFirst" }, { name: "DOB|dateVal" }], scoreCounts: null, pairs: [
  pair("11", 5, "no", null, ["RAVI NAIR", "1980-01-02"], ["ANIL NAIR", "1980-01-02"]),
  pair("12", 8, null, null, ["RAVI NAIR", "1980-01-02"], ["RAVI NAIR", "1980-01-02"]),
  pair("14", "9.5", null, null, ["RAVI NAIR", "1980-01-02"], ["RAVI NAIR", "1991-07-02"]),
  pair("13", 12, "yes", null, ["MOHD ALI", "1980-01-02"], ["MOHAMMED ALI", "1980-01-02"]),
  pair("20", null, null, null, ["RAVI NAIR", null], ["RAVI NAIR", null]),
  pair("21", 15, "maybe", null, ["RAVI NAIR", "1980-01-02"], ["RAVI NAIR", "1900-01-01"])
] });
const session = review.createSession(small(), rules);
const shown = () => session.view().list.map((i) => i.number);
const here = () => { const v = session.view(); return v.item && v.item.number; };
"""
START = "const app = mount(); await app.openFile(fileOf()); "


# ---------------------------------------------------------------- the review itself

@needs_node
@pytest.mark.parametrize("change, expected", [
    ("{}", ["11", "12", "14", "13", "20", "21"]),
    ("{status: 'undecided'}", ["12", "14", "20"]),
    ("{status: 'yes'}", ["13"]),
    ("{status: 'no'}", ["11"]),
    ("{status: 'maybe'}", ["21"]),
    ("{from: 8}", ["12", "14", "13", "21"]),                 # the limit counts; a pair without a score does not
    ("{to: 9.5}", ["11", "12", "14"]),
    ("{from: 8, to: 12}", ["12", "14", "13"]),
    ("{from: 12, to: 8}", []),
    ("{conflict: true}", ["14"]),
    ("{joint: true}", []),
    ("{by: 'file'}", ["11", "13", "21"]),
    ("{by: 'person'}", []),
    ("{status: 'undecided', from: 9, conflict: true}", ["14"]),
])
def test_filters(change, expected):
    assert page(SMALL + f"session.setFilter({change}); return shown();") == expected


@needs_node
def test_the_review_starts_at_the_first_undecided_pair():
    assert page(SMALL + "return here();") == "12"
    assert page(SMALL + """const f = small(); f.pairs.forEach((p) => { p.decision = "no"; });
        return review.createSession(f, rules).view().item.number;""") == "11"


@needs_node
def test_previous_and_next_stay_inside_the_filter():
    assert page(SMALL + """session.setFilter({ status: "undecided" });
        const out = [];
        for (const by of [-1, 1, 1, 1, -1]) out.push([session.step(by), here()]);
        return out;""") == [[False, "12"], [True, "14"], [True, "20"], [False, "20"], [True, "14"]]


@needs_node
def test_go_to_uses_the_pair_number_and_clears_a_filter_that_hides_the_pair():
    assert page(SMALL + """const out = [];
        const go = (n) => { const r = session.goTo(n); out.push([r && r.item.number, r && r.cleared, here(), session.filter.status]); };
        session.setFilter({ status: "undecided" });
        go("3"); go(" 14 "); go("13");
        return out;""") == [[None, None, "12", "undecided"], ["14", False, "14", "undecided"], ["13", True, "13", "all"]]


@needs_node
def test_a_decision_moves_to_the_next_pair_and_undo_comes_back():
    assert page(SMALL + """const out = [];
        const note = (r) => out.push([r && r.number, r && r.decision, r && r.from, here()]);
        note(session.decide("yes", 1000)); note(session.decide("maybe", 2000));
        const back = () => (session.undo() || [])[0];
        note(back()); note(back()); note(back());
        out.push(session.counts());
        return out;""") == [
        ["12", "yes", "person", "14"], ["14", "maybe", "person", "13"],
        ["14", None, "", "14"], ["12", None, "", "12"], [None, None, None, "12"],
        {"all": 6, "undecided": 3, "yes": 1, "no": 1, "maybe": 1, "changed": 0}]


@needs_node
def test_go_to_next_can_be_switched_off_and_clearing_stays_on_the_pair():
    assert page(SMALL + """const out = [];
        out.push(session.decide(null, 1), session.canUndo);
        session.goToNext = false; session.decide("yes", 1000); out.push(here());
        session.goToNext = true; const c = session.decide(null, 2000);
        out.push(here(), c.decision, c.from, c.time, session.counts().changed);
        return out;""") == [None, False, "12", "12", None, "", None, 0]


@needs_node
def test_deciding_inside_a_filter_goes_to_the_next_undecided_pair():
    assert page(SMALL + """session.setFilter({ status: "undecided" });
        const out = [here()];
        for (const d of ["yes", "no", "yes"]) { session.decide(d, 1); out.push(here()); }
        out.push(session.decide("yes", 1));
        session.undo(); out.push(here());
        return out;""") == ["12", "14", "20", None, None, "20"]


@needs_node
def test_a_changed_decision_counts_as_unsaved_and_the_same_one_does_not():
    assert page(SMALL + """const out = [];
        for (const d of ["yes", "no"]) { session.goTo("11"); session.decide(d, 1); out.push(session.counts().changed, session.find("11").from); }
        return out;""") == [1, "person", 0, "person"]


@needs_node
def test_speed_needs_five_decisions_and_leaves_breaks_out():
    build = """const f = small(); f.pairs = Array.from({ length: 40 }, (_, i) => ({ ...f.pairs[1], number: String(i + 1) }));
        const s = review.createSession(f, rules);
        const run = (seconds) => { let t = 1e12; for (const x of seconds) { t += x * 1000; s.decide("yes", t); } return s.speed(); };"""
    assert page(SMALL + build + "return run([0, 10, 10, 10]);") is None
    assert page(SMALL + build + "return run([0, 10, 10, 10, 10]);") == 360
    assert page(SMALL + build + "return run([0, 10, 10, 301, 10, 10]);") == 360          # 5 min 1 s is a break
    assert page(SMALL + build + "return run([0, 100, 100, 100, 100].concat(Array(20).fill(10)));") == 360   # only the last 20
    assert page("return [review.timeLeft(360, 5), review.timeLeft(360, 60), review.timeLeft(360, 900)];") == [
        "under a minute", "10 min", "2.5 hours"]


LABELS = """
const columns = ["DOB|dateVal", "PERNAME|onmFirst", "PERADDRESS|address1", "PERADDRESS|city", "PAN|idNumber", "PAN|idNumber", "NOTE"];
const labels = review.labelsOf(rules.fieldsOf(columns), rules.roleOf);
const keys = (list) => list.map((l) => (l.on ? "" : "-") + l.key);
"""


@needs_node
def test_labels_are_readable_and_every_column_has_its_own():
    got = page(LABELS + "return labels.map((l) => [l.key, l.text]);")
    assert got == [["#memrecno", "Member record"], ["#source", "Source"], ["#more", "Has more data?"],
                   ["DOB|dateVal", "Birth date"], ["PERNAME|onmFirst", "Name"], ["PERADDRESS|address1", "Address 1"],
                   ["PERADDRESS|city", "City"], ["PAN|idNumber", "PAN (idNumber)"], ["PAN|idNumber#2", "PAN (idNumber)"],
                   ["NOTE", "NOTE"]]


@needs_node
def test_a_remembered_layout_fits_files_with_other_columns():
    got = page(LABELS + """
        const saved = { order: ["NOTE", "GONE", "DOB|dateVal"], hidden: ["#source", "GONE"], rows: "mine" };
        const layout = review.applyLayout(labels, saved);
        const again = review.layoutToSave(layout, saved, "mine");
        return [keys(layout), again, keys(review.applyLayout(labels, null)), keys(review.applyLayout(labels, again))];""")
    layout = ["NOTE", "DOB|dateVal", "#memrecno", "-#source", "#more", "PERNAME|onmFirst", "PERADDRESS|address1",
              "PERADDRESS|city", "PAN|idNumber", "PAN|idNumber#2"]
    assert got[0] == got[3] == layout
    assert got[1] == {"order": [k.lstrip("-") for k in layout] + ["GONE"], "hidden": ["#source", "GONE"], "rows": "mine"}
    assert got[2][:4] == ["#memrecno", "#source", "#more", "DOB|dateVal"]


@needs_node
def test_row_orders():
    got = page(SMALL + """
        const labels = review.labelsOf(session.fields, rules.roleOf);
        const mine = review.applyLayout(labels, { order: ["DOB|dateVal", "#source"], hidden: ["#more"] });
        const rows = (n, order) => review.gridRows(session.find(n), labels, mine, order).map((r) => r.label.text + ":" + r.state);
        return [rows("11", "file"), rows("11", "mine"), rows("11", "differences"), rows("14", "differences"), rows("21", "differences")];""")
    assert got == [
        ["Member record:info", "Source:info", "Name:different", "Birth date:exact"],
        ["Birth date:exact", "Source:info", "Member record:info", "Name:different"],
        ["Name:different", "Birth date:exact", "Source:info", "Member record:info"],
        ["Birth date:conflict", "Name:exact", "Source:info", "Member record:info"],
        ["Name:exact", "Birth date:none", "Source:info", "Member record:info"]]


@needs_node
@pytest.mark.parametrize("one, two, expected", [
    ("MOHD ALI", "MOHAMMED ALI", [["MOHD = MOHAMMED", "spelling variant"]]),
    ("SURESH NAIR", "SURESHA NAIR", [["SURESH = SURESHA", "similar spelling"]]),
    ("R NAIR", "RAVI NAIR", [["R = RAVI", "initial"]]),
    ("RK NAIR", "RAVI KUMAR NAIR", [["R = RAVI", "initial"], ["K = KUMAR", "initial"]]),
    ("RAVI NAIR", "ANIL NAIR", [["RAVI \u2260 ANIL", "different word"]]),
    ("RAVI KUMAR NAIR", "RAVI NAIR", [["KUMAR", "only in member 1"]]),
    ("ANITA", "ANITA DEVI", [["DEVI", "may be missing"]]),
    ("RAVI NAIR STAFF", "RAVI NAIR", [["STAFF", "left out"]]),
    ("RAVI NAIR", "RAVI NAIR", []),
    ("RAVI NAIR", None, []),
])
def test_word_notes_under_names(one, two, expected):
    assert page(f"return review.nameNotes(rules.compareValues('name', {json.dumps(one)}, {json.dumps(two)}));") == expected


# ---------------------------------------------------------------- the screen

@needs_node
def test_opening_a_file_shows_its_name_and_the_first_pair():
    got = page("""const app = mount();
        const before = [css("dropzone").length, css("pr-card").length];
        await app.openFile(fileOf("batch.xls"));
        return { before, after: [css("dropzone").length, title()], head: css("pr-file")[0].children[0].textContent,
          of: css("pr-card-head")[0].children[0].textContent, progress: css("pr-progress")[0].getAttribute("aria-label") };""")
    assert got["before"] == [1, 0] and got["after"] == [0, "Pair 1"]
    assert got["head"].startswith("batch.xls120 pairs \u00b7 scores ") and got["head"].endswith("4,82,310 members in total")
    assert got["of"] == "Pair 11 of 120" and got["progress"] == "0 of 120 pairs decided"


@needs_node
def test_a_wrong_file_keeps_the_open_screen_and_says_why():
    got = page("""const app = mount(), out = [];
        await app.openFile(fileOf("a.csv", new TextEncoder().encode("a,b"))); out.push(css("pr-open-message")[0].textContent);
        await app.openFile({ name: "x.xls", arrayBuffer: async () => { throw new Error("C:/secret path"); } }); out.push(css("pr-open-message")[0].textContent);
        await app.openFile(fileOf()); out.push(title());
        return out;""")
    assert got == ["This is not an Excel .xls file. Open the file that MDM exported.",
                   "This file could not be read. Nothing was changed.", "Pair 1"]


@needs_node
@pytest.mark.parametrize("problem, start", [
    ("rows-differ", "The two rows of this pair hold different Same? values in the file"),
    ("second-row-only", "Only the second row of this pair has a Same? value"),
    ("other-text", "Same? holds a text other than Yes, No or Maybe"),
])
def test_rows_that_disagree_are_shown_as_undecided_with_the_reason(problem, start):
    got = page(SMALL + f"""const f = small(); f.pairs[1].problem = "{problem}";
        const app = mount({{ reader: {{ open: () => f }} }}); await app.openFile(fileOf());
        const out = [title(), css("pr-problem")[0].textContent];
        click(all((n) => n.names.has("pr-decide-yes"))[0]); press("ArrowLeft");
        return out.concat(title(), css("pr-problem").length);""")
    assert got[0] == got[2] == "Pair 12" and got[3] == 0
    assert got[1].startswith(start) and got[1].endswith("Your decision is written to both rows.")


@needs_node
def test_customer_values_are_text_and_never_in_a_field():
    got = page("""
        const tricky = '<img src=x onerror=alert(1)> "&amp;';
        const m = { memrecno: tricky, source: tricky, more: tricky, values: [tricky, tricky] };
        const f = { attributes: [{ name: "PERNAME|onmFirst" }, { name: "NOTE" }], scoreCounts: null,
          pairs: [{ number: "1", score: 5, original: 5, decision: null, problem: null, members: [m, m] }] };
        const app = mount({ reader: { open: () => f } }); await app.openFile(fileOf());
        const cells = css("pr-value");
        const fields = all((n) => ["INPUT", "TEXTAREA", "SELECT"].includes(n.tagName) || n.getAttribute("contenteditable") !== null);
        return { cells: cells.map((c) => c.textContent === tricky), kinds: cells.map((c) => all(() => true, c).map((n) => n.tagName)),
          inGrid: fields.filter((n) => { for (let p = n; p; p = p.parentNode) if (p.names.has("pr-grid")) return true; return false; }).length,
          held: fields.filter((n) => n.value.includes("img")).length };""")
    assert got["cells"] == [True] * 10
    assert set(sum(got["kinds"], [])) <= {"MARK"}
    assert got["inGrid"] == got["held"] == 0
    source = MODULE.read_text(encoding="utf-8")
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|contenteditable", source, re.I)


@needs_node
def test_blank_values_and_different_characters_are_marked():
    got = page(SMALL + """const app = mount({ reader: { open: small } }); await app.openFile(fileOf());
        const row = (label) => css("pr-row").find((r) => r.children[0].childNodes[0] === label);
        const out = [];
        for (const n of ["14", "20"]) {
          type(field("Pair number"), n); fire(one(css("pr-goto")), "submit");
          const cells = row("Birth date").children;
          out.push([title(), cells[1].textContent, cells[2].textContent, css("pr-blank", row("Birth date")).length,
            all((x) => x.tagName === "MARK", cells[2]).map((x) => x.textContent).join(""), css("pr-evidence", cells[3])[0].children[0].textContent]);
        }
        return out;""")
    assert got[0][:4] == ["Pair 14", "1980-01-02", "1991-07-02", 0] and got[0][4] and got[0][5] == "\u2715"
    assert got[1] == ["Pair 20", "blank", "blank", 2, "", "\u2013"]


@needs_node
def test_every_comparison_has_a_word_besides_its_colour():
    got = page(START + """return css("pr-row").slice(1).map((r) => [r.className, r.children[3].children.map((c) => c.childNodes.map((x) => x.textContent || x).join(" ")).join(" ")]);""")
    words = {"exact": "Exact", "similar": "Similar", "conflict": "Conflict", "different": "Different", "none": "Not evidence"}
    assert len(got) == 12
    for classes, text in got:
        state = classes.split("pr-row-")[1]
        assert (text == "") if state == "info" else (words[state] in text)


@needs_node
def test_keys_decide_move_undo_and_leave_focus_mode():
    assert page(START + """const out = [];
        for (const [key, more] of [["y"], ["N"], ["m"], ["ArrowLeft"], ["u"], ["z", { ctrlKey: true }], ["ArrowRight"], ["f"], ["Escape"]]) {
          const e = press(key, more);
          out.push([key, title(), message(), e.defaultPrevented, document.body.names.has("pair-focus")]);
        }
        return out;""") == [
        ["y", "Pair 2", "Pair 1 marked Yes|Undo", True, False],
        ["N", "Pair 3", "Pair 2 marked No|Undo", True, False],
        ["m", "Pair 4", "Pair 3 marked Maybe|Undo", True, False],
        ["ArrowLeft", "Pair 3", "Pair 3 marked Maybe|Undo", True, False],
        ["u", "Pair 3", "Pair 3 is undecided again|Undo", True, False],
        ["z", "Pair 3", "Pair 3 put back to Maybe", True, False],
        ["ArrowRight", "Pair 4", "Pair 3 put back to Maybe", True, False],
        ["f", "Pair 4", "Pair 3 put back to Maybe", True, True],
        ["Escape", "Pair 4", "Pair 3 put back to Maybe", False, False]]


@needs_node
def test_keys_never_change_a_filter():
    got = page(START + """const by = labelled("Decided by"), order = labelled("Order");
        const start = JSON.stringify([by.value, title(), rowLabels()]), out = [];
        const status = () => all((n) => n.getAttribute("aria-pressed") === "true", one(css("pr-filters"))).map((n) => n.childNodes[0]);
        by.focus();
        for (const key of ["p", "a", "ArrowRight", "ArrowLeft"]) out.push(press(key).defaultPrevented);
        out.push(press("ArrowDown").defaultPrevented, press(" ").defaultPrevented);      // the list itself still works
        for (const key of ["y", "n", "m", "u", "f", "f"]) press(key);
        return { out, status: status(), shown: css("pr-shown")[0].textContent, by: labelled("Decided by").value,
          order: labelled("Order").children.find((o) => o.selected).value };""")
    assert got == {"out": [True, True, True, True, False, False], "status": ["All"], "shown": "", "by": "any", "order": "file"}


@needs_node
def test_keys_do_nothing_in_a_field_a_dialog_another_screen_or_with_alt():
    assert page(START + """const out = [];
        const tryKeys = (name) => { for (const k of ["y", "ArrowRight", "f"]) press(k); press("z", { ctrlKey: true }); out.push([name, title(), css("pr-message")[0].textContent]); };
        field("Pair number").focus(); tryKeys("field");
        field("Score from").focus(); tryKeys("score");
        document.active = null;
        click(button("Labels")); tryKeys("dialog"); click(button("Done"));
        state.active = false; tryKeys("other screen"); press("k", { ctrlKey: true }); state.active = true;
        out.push(css("pr-palette")[0].open);
        press("y", { altKey: true }); press("y", { repeat: true }); out.push(title());
        return out;""") == [["field", "Pair 1", ""], ["score", "Pair 1", ""], ["dialog", "Pair 1", ""], ["other screen", "Pair 1", ""], False, "Pair 1"]


@needs_node
def test_a_held_key_moves_but_never_decides_again():
    assert page(START + """const out = [];
        press("ArrowRight", { repeat: true }); out.push(title());
        css("pr-decide-yes")[0].focus();
        out.push(press("Enter", { repeat: true }).defaultPrevented, press("Enter").defaultPrevented);
        return out;""") == ["Pair 2", True, False]


@needs_node
def test_letter_and_arrow_keys_can_be_switched_off():
    assert page(START + """const box = all((n) => n.tagName === "INPUT" && n.type === "checkbox")[1];
        box.checked = false; fire(box, "change");
        press("y"); press("ArrowRight"); const out = [title(), all((n) => n.tagName === "KBD").map((n) => n.textContent)];
        press("k", { ctrlKey: true }); out.push(css("pr-palette")[0].open);
        return out;""") == ["Pair 1", ["Ctrl S", "Ctrl K"], True]


@needs_node
def test_ctrl_s_never_saves_the_page_with_customer_values():
    assert page(START + """return [press("s", { ctrlKey: true }).defaultPrevented, message(), title()];""") == [
        True, "No unsaved changes", "Pair 1"]


@needs_node
def test_filter_bar_shows_counts_and_an_empty_result_can_be_cleared():
    got = page(START + """const bar = one(css("pr-filters")), out = [];
        const texts = () => css("pr-group", bar)[0].children.map((n) => n.textContent);
        out.push(texts(), css("pr-shown")[0].textContent, button("Clear filters").hidden);
        press("y"); press("n");
        click(all((n) => n.textContent === "Yes 1", bar)[0]);
        out.push(texts(), title(), css("pr-shown")[0].textContent, button("Clear filters").hidden);
        click(all((n) => n.textContent === "Maybe 0", bar)[0]);
        out.push(title() || null, css("pr-empty")[0].textContent);
        click(button("Clear filters", css("pr-empty")[0]));
        return out.concat(title());""")
    assert got == [["All 120", "Undecided 120", "Yes 0", "No 0", "Maybe 0"], "", True,
                   ["All 120", "Undecided 118", "Yes 1", "No 1", "Maybe 0"], "Pair 1", "1 pair shown", False,
                   "No pairs match these filters",
                   "No pairs match these filtersChange or clear the filters to see pairs again.Clear filtersPair 2 marked NoUndo", "Pair 3"]


@needs_node
def test_score_boxes_filter_while_typing_and_are_emptied_when_filters_are_cleared():
    got = page(START + """const from = field("Score from"), to = field("Score to"), out = [];
        const shown = () => css("pr-shown")[0].textContent;
        type(from, "10"); out.push(shown()); type(from, "10."); out.push(from.value, shown()); type(to, "x"); out.push(shown());
        from.focus(); press("k", { ctrlKey: true });
        type(css("pr-palette")[0].children[0], "show all"); press("Enter");
        return out.concat(from.value, shown(), document.active === from);""")
    assert re.fullmatch(r"\d+ pairs shown", got[0]) and got[1:4] == ["10.", got[0], got[0]]
    assert got[4:] == ["", "", True]


@needs_node
def test_go_to_pair_box():
    assert page(START + """const box = field("Pair number"), out = [];
        const go = (n) => { box.focus(); box.value = n; fire(one(css("pr-goto")), "submit"); out.push([title(), box.value, message()]); };
        go("47"); go("999"); go("");
        return out;""") == [
            ["Pair 47", "", ""], ["Pair 47", "999", "This file has no pair 999"], ["Pair 47", "", "This file has no pair 999"]]


@needs_node
def test_command_palette():
    got = page(START + """const box = css("pr-palette")[0], input = box.children[0], out = [];
        const options = () => all((n) => n.getAttribute("role") === "option", box);
        const list = (text) => { type(input, text); return options().map((n) => n.childNodes[0].textContent); };
        const opened = press("k", { ctrlKey: true });
        out.push(opened.defaultPrevented, box.open, document.active === input);
        out.push(list("go to 47"), list("pair 47"), list("47"), list("999"), box.textContent, list("zzz"), list("undecided"));
        list(""); const first = options()[0];
        press("ArrowDown"); out.push(first.getAttribute("aria-selected"), input.getAttribute("aria-activedescendant"));
        press("ArrowUp"); press("ArrowUp"); out.push(input.getAttribute("aria-activedescendant") === "pairCommand" + (options().length - 1));
        type(input, "47"); press("Enter"); out.push(box.open, title());
        press("k", { ctrlKey: true }); type(input, "conflict"); click(options()[0]); out.push(box.open, css("pr-shown")[0].textContent);
        press("k", { ctrlKey: true }); fire(box, "click"); out.push(box.open);
        return out;""")
    assert got == [True, True, True, ["Go to pair 47"], ["Go to pair 47"], ["Go to pair 47"], [], "This file has no pair 999", [],
                   ["Show Undecided (120)"], "false", "pairCommand1", True, False, "Pair 47", False, "35 pairs shown", False]


@needs_node
def test_labels_dialog_hides_moves_and_remembers_labels_only():
    got = page(START + """const dialog = css("pr-dialog")[0], out = {};
        const values = [...new Set(css("pr-value").map((c) => c.textContent).filter((t) => t.length > 3 && t !== "blank"))];
        out.start = rowLabels().slice(0, 5);
        click(button("Labels")); out.open = dialog.open;
        const up = "Move Name up";
        for (let i = 0; i < 3; i++) click(button(up));
        out.focus = document.active.getAttribute("aria-label");
        const box = (text) => all((n) => n.tagName === "LI", dialog).find((li) => li.children[1].textContent.trim().startsWith(text)).children[1].children[0];
        const source = box("Source"); source.checked = false; fire(source, "change");
        click(button("Done"));
        out.after = rowLabels(); out.order = labelled("Order").children.find((o) => o.selected).value;
        const kept = [...stored.values()].join("");
        out.keys = [...stored.keys()]; out.parsed = JSON.parse(kept); out.leaks = values.filter((v) => kept.includes(v));
        root.replaceChildren(); const again = mount(); await again.openFile(fileOf()); out.again = rowLabels();
        click(button("Labels")); click(button("Show all, in file order")); out.reset = rowLabels().slice(0, 5);
        return out;""")
    assert got["start"] == ["Member record", "Source", "Has more data?", "Birth date", "Gender"]
    assert got["open"] is True and got["focus"] == "Move Name up"
    assert "Source" not in got["after"] and got["after"].index("Name") < got["after"].index("Postal code")
    assert got["order"] == "mine" and got["again"] == got["after"] and got["reset"] == got["start"]
    assert got["keys"] == ["openprofile-pair-labels"] and set(got["parsed"]) == {"order", "hidden", "rows"}
    assert got["parsed"]["hidden"] == ["#source"] and got["leaks"] == []


@needs_node
def test_labels_can_be_dragged():
    assert page(START + """click(button("Labels"));
        const items = all((n) => n.tagName === "LI", css("pr-dialog")[0]);
        fire(items[7], "dragstart"); const over = fire(items[0], "dragover").defaultPrevented; fire(items[0], "drop");
        return [over, rowLabels()[0]];""") == [True, page(START + "return rowLabels()[7];")]


@needs_node
def test_blocked_or_damaged_storage_does_not_stop_the_review():
    assert page("""const blocked = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); } };
        const app = mount({ storage: blocked }); await app.openFile(fileOf());
        change(labelled("Order"), "differences"); return title();""") == "Pair 1"
    assert page("""stored.set("openprofile-pair-labels", '{"order": 5, "hidden": [1, null], "rows": "x"}');
        const app = mount(); await app.openFile(fileOf()); return rowLabels()[0];""") == "Member record"
    assert page("const app = mount({ storage: null }); await app.openFile(fileOf()); return title();") == "Pair 1"


@needs_node
def test_nothing_but_the_labels_is_stored_and_nothing_is_sent():
    source = MODULE.read_text(encoding="utf-8")
    assert not re.search(r"fetch\(|XMLHttpRequest|sendBeacon|WebSocket|sessionStorage|indexedDB|\bcaches\b|document\.cookie|https?:", source)
    assert re.findall(r"\.setItem\((\w+)", source) == ["LAYOUT_KEY"]
    assert page(START + "press('y'); press('n'); click(button('Compact')); return [...stored.keys()];") == []


# One pair with an Aadhaar column and a KYC column. The Aadhaar numbers are test numbers published by UIDAI.
AADHAAR = """
const person = (values) => ({ memrecno: 1, source: "SRC", more: null, values });
const idFile = { attributes: ["PERNAME|onmFirst", "AADHAAR|idNumber", "KYC|idNumber", "VOTER|idNumber"].map((name) => ({ name })), scoreCounts: null, pairs: [
  { number: "1", score: 9, original: 9, decision: null, problem: null,
    members: [person(["RAVI NAIR", "9999 4105 7058", "999941057058", "ABX1234567"]), person(["RAVI NAIR", "9999 7165 8847", "999941057058", "ABX1234567"])] },
  { number: "2", score: 8, original: 8, decision: null, problem: null,
    members: [person(["ASHA RAO", "999941057058", "ABCPK1234L", ""]), person(["ASHA RAO", "", "ABCPK1234L", ""])] }] };
const app = mount({ reader: { ...reader, open: () => idFile } }); await app.openFile(fileOf());
const values = () => css("pr-value").map((n) => n.textContent), reveal = () => one(all((n) => n.reviewKey === "reveal"));
"""


@needs_node
def test_an_aadhaar_is_masked_until_it_is_revealed():
    got = page(AADHAAR + """const out = [values(), reveal().textContent, reveal().getAttribute("aria-pressed"), root.textContent.includes("4105")];
        click(reveal()); out.push(values(), reveal().getAttribute("aria-pressed")); press("ArrowRight"); out.push(title(), values());
        click(reveal()); out.push(values(), [...stored.keys()]); return out;""")
    assert got[0][-6:] == ["XXXX XXXX 7058", "XXXX XXXX 8847", "XXXXXXXX7058", "XXXXXXXX7058", "ABX1234567", "ABX1234567"]
    assert got[1:4] == ["Show Aadhaar", None, False]                    # a button that is off has no aria-pressed
    assert got[4][-6:-2] == ["9999 4105 7058", "9999 7165 8847", "999941057058", "999941057058"] and got[5] == "true"
    assert got[6] == "Pair 2" and "999941057058" in got[7]
    assert "XXXXXXXX7058" in got[8] and "999941057058" not in got[8] and "ABCPK1234L" in got[8] and got[9] == []


@needs_node
def test_the_aadhaar_is_masked_again_in_the_next_file_and_has_a_command():
    got = page(AADHAAR + """const run = (text) => { press("k", { ctrlKey: true }); type(field("Pair number or command"), text); press("Enter"); };
        run("show aadhaar"); const out = [values().includes("999941057058")]; click(button("Close file"));
        await app.openFile(fileOf()); out.push(values().includes("999941057058")); return out;""")
    assert got == [True, False]


# Pair 1 holds a couple on one side, pair 2 one person, pair 3 a wife and her husband, decided Yes in the file.
COUPLES = """
const person = (memrecno, values) => ({ memrecno, source: "SRC", more: null, values });
const two = (number, decision, one, other) => ({ number, score: 9, original: 9, decision, problem: null, members: [one, other] });
const couples = () => ({ attributes: ["PERNAME|onmFirst", "GENDER|attrVal"].map((name) => ({ name })), scoreCounts: null, pairs: [
  two("1", null, person(501, ["RAVI NAIR MRS ASHA NAIR", "M"]), person(502, ["RAVI NAIR", "M"])),
  two("2", null, person(503, ["RAVI NAIR", "M"]), person(504, ["RAVI NAIR", "M"])),
  two("3", "yes", person(505, ["ASHA NAIR W/O RAVI NAIR", "F"]), person(506, ["RAVI NAIR", "M"])),
  two("4", "no", person(507, ["RAVI NAIR ASHA", "F"]), person(508, ["RAVI NAIR", "M"]))] });
"""
COUPLES_SHOWN = COUPLES + """const app = mount({ reader: { ...reader, open: couples } }); await app.openFile(fileOf());
const noteLine = () => css("pr-mdm-note").map((n) => n.textContent).join("|"), noteButton = () => one(all((n) => n.reviewKey === "mdm-note"));
"""
MDM_NOTE = "Apply False Positive Filter in MDM"


@needs_node
def test_a_joint_pair_marked_no_gets_the_note_and_the_reviewer_can_remove_it():
    got = page(COUPLES + """const s = review.createSession(couples(), rules), notes = () => s.items.map((i) => s.noteOf(i)), out = [notes()]; s.goToNext = false;
        s.goTo("1"); s.decide("no", 1); out.push(notes()); s.setNote(s.find("1"), false); out.push(notes());
        s.setNote(s.find("1"), true); out.push(notes()); s.setNote(s.find("1"), false);
        s.decide("maybe", 2); out.push(notes()); s.undo(); out.push(notes());           // Undo brings the removed note back as removed
        s.decide("yes", 3); s.decide("no", 4); out.push(notes());                       // a new No has the note again
        s.goTo("2"); s.decide("no", 5); out.push(notes());                              // not a joint name: no note
        s.setFilter({ joint: true }); out.push(s.view().list.map((i) => i.number)); return out;""")
    none, first = ["", "", "", MDM_NOTE], [MDM_NOTE, "", "", MDM_NOTE]
    assert got == [none, first, none, first, none, none, first, first, ["1", "3", "4"]]


@needs_node
def test_every_way_to_no_adds_the_note():
    got = page(COUPLES + """const fresh = () => review.createSession(couples(), rules), noted = (s) => s.items.filter((i) => s.noteOf(i)).map((i) => i.number), out = [];
        let s = fresh(); s.mark(s.items, "no", 1); out.push(noted(s)); s = fresh();
        s.accept(s.items, (i) => suggest.suggest(rules, s.fields, i.pair, i.results), 1); out.push(noted(s)); s = fresh();
        s.applyRule({ value: "no", conditions: [{ column: "score", test: "max", value: 10 }] }, 1); out.push(noted(s)); return out;""")
    assert got == [["1", "3", "4"], ["1", "4"], ["1", "4"]]


@needs_node
def test_the_note_on_the_screen():
    got = page(COUPLES_SHOWN + """const out = [noteLine()];
        one(all((n) => n.reviewKey === "go-to-next")).checked = false; fire(one(all((n) => n.reviewKey === "go-to-next")), "change");
        press("n"); out.push(message(), noteLine()); click(noteButton()); out.push(message(), noteLine()); click(noteButton()); out.push(noteLine());
        press("y"); out.push(message(), noteLine()); return out;""")
    assert got[0] == "" and got[1].startswith(f"Pair 1 marked No, with the note: {MDM_NOTE}")
    assert got[2] == f"Note for the report: {MDM_NOTE}Remove the note" and got[3].startswith("Note removed from pair 1")
    assert got[4] == "The note for MDM was removed.Add the note" and got[5] == got[2]
    assert got[6].startswith("Pair 1 marked Yes") and "note" not in got[6] and got[7] == ""


@needs_node
def test_the_filter_for_false_positive_candidates():
    got = page(COUPLES_SHOWN + """const toggle = () => button("False positive candidates"), shownText = () => css("pr-shown")[0].textContent; const out = [toggle().getAttribute("aria-pressed")];
        click(toggle()); out.push(toggle().getAttribute("aria-pressed"), shownText()); click(button("Clear filters")); out.push(shownText(), toggle().getAttribute("aria-pressed"));
        press("k", { ctrlKey: true }); type(field("Pair number or command"), "false positive"); press("Enter"); out.push(shownText()); return out;""")
    assert got == ["false", "true", "3 pairs shown", "", "false", "3 pairs shown"]


@needs_node
def test_the_key_fields_and_the_table_show_the_new_ids():
    got = page(AADHAAR + """const chips = () => css("pr-chip").map((n) => n.childNodes[0]); const out = [chips()]; press("ArrowRight"); out.push(chips());
        click(button("Table")); out.push(css("pr-table")[0].textContent.includes("AadhaarVoter ID"), css("pr-table")[0].textContent.includes("7058")); return out;""")
    assert got == [["Name", "Aadhaar", "IdNumber", "Voter ID"], ["Name", "IdNumber", "Aadhaar", "Voter ID"], True, False]


@needs_node
def test_a_file_without_an_aadhaar_has_no_reveal_button():
    assert page(START + """return all((n) => n.reviewKey === "reveal").length;""") == 0


@needs_node
def test_closing_asks_first_when_decisions_would_be_lost():
    assert page(START + """const out = [], dialog = css("pr-dialog")[0];
        const leaving = () => fire(windowListeners, "beforeunload").defaultPrevented;
        out.push(leaving(), saveState());
        press("y"); out.push(leaving(), saveState());
        click(button("Close file")); out.push(dialog.open, dialog.children[1].textContent);
        click(button("Stay")); out.push(title());
        click(button("Close file")); click(button("Close without saving")); out.push(css("dropzone").length, leaving(), root.textContent.includes("batch.xls"));
        await app.openFile(fileOf()); click(button("Close file")); out.push(css("dropzone").length);
        return out;""") == [
        False, "No unsaved changes", True, "1 unsaved change", True, "1 decision is not saved.", "Pair 2", 1, False, False, 1]


@needs_node
def test_a_file_dropped_beside_the_drop_area_does_not_replace_the_page():
    assert page(START + """const files = { dataTransfer: { types: ["Files"], files: [{}] } }, text = { dataTransfer: { types: ["text/plain"] } };
        const out = [fire(root, "drop", files).defaultPrevented, message(), title(), fire(root, "drop", text).defaultPrevented];
        state.active = false; out.push(fire(root, "drop", files).defaultPrevented); return out;""") == [
        True, "Close this file before you open another one", "Pair 1", False, False]


@needs_node
def test_focus_returns_after_a_redraw_and_after_a_dialog():
    assert page(START + """const out = [], now = () => document.active && (document.active.reviewKey || document.active.tagName);
        click(css("pr-decide-yes")[0]); out.push(now());
        click(button("Undo", one(css("pr-message")))); out.push(now());
        click(button("Labels")); click(button("Move Name up")); click(button("Done")); out.push(now());
        document.active = null; press("k", { ctrlKey: true }); one(css("pr-palette")).close(); out.push(now());
        return out;""") == ["decide:yes", "card", "labels", "card"]


@needs_node
def test_keys_can_be_switched_off_from_the_commands():
    # The checkbox is hidden on narrow screens, so the command must be there too.
    assert page(START + """const run = (text) => { press("k", { ctrlKey: true }); const box = css("pr-palette")[0].children[0];
          box.value = text; fire(box, "input"); fire(box, "keydown", { key: "Enter" }); };
        const out = []; run("turn keys off"); press("y"); out.push(title());
        run("turn keys on"); press("y"); out.push(title()); return out;""") == ["Pair 1", "Pair 2"]


@needs_node
def test_leaving_the_screen_closes_dialogs_and_focus_mode():
    assert page(START + """click(button("Labels")); app.leave(); const out = [css("pr-dialog")[0].open];
        press("f"); out.push(document.body.names.has("pair-focus")); app.leave(); out.push(document.body.names.has("pair-focus"), title());
        return out;""") == [False, True, False, "Pair 1"]


@needs_node
def test_the_rule_lists_can_be_read_on_the_screen():
    text = page(START + """click(button("How pairs are compared")); return css("pr-dialog")[0].textContent;""")
    assert "Similar spelling: Jaro-Winkler similarity of at least 0.90. Words under 5 letters must be equal or listed. X is read as KSH." in text
    assert "Different names, however similar: RAMESH, RAJESH, RAKESH, MAHESH, NARESH, SURESH, DINESH, MUKESH, RITESH, HITESH" in text
    assert "Different names, however similar: SUNIL, SUSHIL" in text and "Different names, however similar: PRIYA, PRIYANKA" in text
    assert "Short real names, never read as initials: OM, JAI, RAM, RAJ, ANU, SAI, DEV, " in text
    assert "Initials written together: RK is read as R K when each letter fits a name of the other member, in order." in text
    for part in ["MR, MRS, MS, SMT, SHRI, SH, KUMARI, DR", "STAFF, STF, HUF, CODE", "S/O, D/O, W/O, H/O, C/O",
                 "MOHD = MD = MOHAMMAD = MOHAMMED = MUHAMMAD", "GH = GHULAM", "SK = SHAIKH = SHEIKH", "BHAT = BHATT = BUTT",
                 "KR = KUMAR", "DEVI, KUMARI", "1900-01-01", "000000", "9999999999",
                 "Name: NA, UNKNOWN, TEST", "Phone: one digit repeated, fewer than 10 digits, 0000000000", "Aadhaar: one digit repeated, 123456789012",
                 "PAN: all letters the same, digits 0000, ABCDE1234F", "123456789, 9876543210", "Voter ID: only zeros", "Email: NA@, TEST@, NOEMAIL@, ABC@ABC.COM, @EXAMPLE.COM"]:
        assert part in text


@needs_node
def test_the_help_says_what_the_colours_and_the_suggestions_mean():
    got = page(START + """click(button("How pairs are compared")); const box = css("pr-dialog")[0];
        return [box.textContent, all((n) => n.tagName === "H3", box).map((n) => n.textContent)];""")
    text, titles = got
    assert titles == ["Names", "Identifiers and the address", "Joint and spouse names", "Values that only fill a field"]
    for part in [
        # the colours
        "Two valid values that cannot both be right: PAN, Aadhaar, passport, driving licence, voter ID, birth date or gender. Also a name that may hold a second person.",
        "Blank, a value that only fills the field, or an ID that is not valid. The same gender too: it does not identify a person.",
        # the definite match
        "Identifiers: PAN, Aadhaar, passport, driving licence, voter ID, real birth date, mobile, email.",
        "Definite match: a name that fits, one matching identifier and the same address suggest Yes, High.",
        "The same address: the same postal code, the same city and state, or the same address line. Alone it is never enough.",
        "Gender: only a conflict counts.",
        # joint names, from the lists
        "Between two names: MRS, MR, SMT, AND, &", "Anywhere in a name: JT", "With a name after it: W/O, H/O",
        "The wife or husband alone: MEENA W/O RAVI beside MEENA is one person, unless the genders differ.",
        "One of these is enough, whatever the genders. The other name must be one of the two people.",
        "Without one: the longer name adds another given name after the surname, and the genders differ. One more surname is not enough: RAVI and RAVI SHARMA.",
        "Surnames known for this: AGARWAL, ", "Never read as another person: BAI, ",
        "Driving licence: any number counts, without spaces and hyphens.",
        "Same PAN: likely the primary holder's, so the suggestion stays No.",
        "Suggestion: No, High, with the note: Apply False Positive Filter in MDM"]:
        assert part in text, part


@needs_node
def test_decided_by_shows_the_file_or_a_person_with_the_time():
    got = page(START + """const by = () => css("pr-by")[0].textContent, out = [title(), by()];
        press("n"); press("ArrowLeft"); out.push(by()); return out;""", "pair_review_batch_a_reviewed.xls")
    assert got[:2] == ["Pair 1", "Already in the file"] and re.fullmatch(r"A person, \d\d:\d\d", got[2])


# ---------------------------------------------------------------- in the app

def _static(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_the_scripts_are_loaded_before_the_app():
    scripts = re.findall(r'<script[^>]*src="[^"]*?([\w-]+\.js)[^"]*"', _static("index.html"))
    at = [scripts.index(s) for s in ("pair-file.js", "pair-rules.js", "pair-review.js", "app.js")]
    assert at == sorted(at)
    assert "being built" not in _static("index.html")


def test_the_app_mounts_the_screen_and_leaves_it():
    app = _static("app.js")
    assert "OpenProfilePairReview.mount(" in app
    assert re.search(r'isActive: \(\) => state\.view === "pair-review" && \$\("loginScreen"\)\.classList\.contains\("hidden"\)', app)
    assert re.search(r"function navigateTo\(view\) \{[^}]*pairReview[^}]*leave\(\)", app, re.S)


def test_the_module_is_plain_ascii_with_windows_line_ends():
    for file in (MODULE, PAGE, Path(__file__)):
        data = file.read_bytes()
        assert data.isascii(), file.name
        assert data.count(b"\n") == data.count(b"\r\n") == data.count(b"\r"), file.name


# ---------------------------------------------------------------- colours

def _tokens(selector):
    body = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", _static("styles.css")).group(1)
    return dict(re.findall(r"(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{6})\s*;", body))


def _contrast(a, b):
    def light(colour):
        parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, bl = [p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl
    high, low = sorted((light(a), light(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("selector", [":root", 'html[data-theme="dark"]'])
def test_decision_colours_are_readable_and_are_not_evidence_colours(selector):
    tokens = _tokens(selector)
    for name in ("yes", "no", "maybe"):
        assert _contrast(tokens[f"--decide-{name}"], tokens[f"--decide-{name}-text"]) >= 4.5
        evidence = {v for k, v in tokens.items() if k.startswith(("--ok", "--warn", "--bad", "--muted"))}
        assert tokens[f"--decide-{name}"] not in evidence
    css = _static("styles.css")
    for name in ("yes", "no", "maybe"):
        assert re.search(r"\.pr-badge-%s \{[^}]*var\(--decide-%s\)[^}]*var\(--decide-%s-text\)" % (name, name, name), css)


def test_motion_stops_when_the_system_asks_for_it():
    css = _static("styles.css")
    pair = css[css.index("/* Sample Pair Manager"):]
    assert re.findall(r"transition:[^;]*?(\d+)ms", pair) and set(re.findall(r"(\d+)ms", pair)) == {"150"}
    assert "animation" not in pair and "gradient" not in pair
    assert re.search(r"prefers-reduced-motion: reduce\) \{\s*#pairReviewView \*[^}]*transition: none", pair)
