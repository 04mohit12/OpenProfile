"""Duplicate-candidate rules (frontend/static/duplicate-rules.js), run with Node.js.

All values are synthetic and written here. Nothing comes from real files.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "frontend" / "static" / "duplicate-rules.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def run(body, payload=None):
    """Runs `body` with D = the rules module and p = payload; body returns a JSON value."""
    script = (
        "const D = require(process.argv[1]);"
        "const p = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "if (p.thresholds) for (const [id, values] of Object.entries(p.thresholds))"
        "  Object.assign(D.DUPLICATE_THRESHOLDS.find((t) => t.id === id), values);"
        f"const out = (() => {{ {body} }})();"
        "process.stdout.write(JSON.stringify(out === undefined ? null : out));"
    )
    result = subprocess.run(
        [NODE, "-e", script, str(RULES)],
        input=json.dumps(payload or {}), capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(result.stdout)


def apply(fn, values, thresholds=None):
    return run(f"return p.values.map((v) => D.{fn}(v));", {"values": values, "thresholds": thresholds})


# ---------------------------------------------------------------- thresholds

def test_thresholds_live_in_one_object_with_the_approved_values():
    t = run("return Object.fromEntries(D.DUPLICATE_THRESHOLDS.map((x) => [x.id, x]));")
    assert t["name_similar"]["min"] == 0.92
    assert t["name_with_pan"]["min"] == 0.85
    assert t["specialty"]["below"] == 0.85
    assert t["address_similar"]["min"] == 0.85
    assert t["contact_cap"]["rows"] == 10
    assert t["name_block_cap"]["rows"] == 100
    assert t["group_cap"]["rows"] == 20
    assert (t["overmerge_rows"]["min"], t["overmerge_rows"]["max"]) == (2, 50)
    assert t["weak_default"]["on"] is False
    assert t["shared_contact_default"]["on"] is False
    assert t["id_filled"]["min"] == 0.9
    assert t["column_shape"]["min"] == 0.5
    assert t["list_examples"]["count"] == 50


def test_how_matches_are_graded_table():
    rows = run("return D.thresholdRows();")
    assert [r["value"] for r in rows] == [
        "0.92 or more", "0.85 or more", "below 0.85", "0.85 or more", "10 rows", "100 rows",
        "20 rows", "2 to 50 rows", "off", "off", "90%", "50%", "first 50",
        # Over-merge grades: rules in words, after the numbers.
        "a different PAN, mobile, email or specialty, or no name word in common",
        "a different PAN, or no name word in common and a different mobile or email",
        "a different mobile, email or specialty with a name word in common; or no name word in common and no different contact",
        "a name word in common and nothing else to compare: counted, not listed",
    ]
    assert all(r["rule"] and isinstance(r["rule"], str) for r in rows)
    assert rows[0]["rule"].startswith("Similar name")


def test_table_follows_a_changed_constant():
    rows = run("return D.thresholdRows();",
               {"thresholds": {"name_similar": {"min": 0.95}, "overmerge_rows": {"max": 49},
                               "weak_default": {"on": True}}})
    values = [r["value"] for r in rows]
    assert values[0] == "0.95 or more"
    assert values[7] == "2 to 49 rows"
    assert values[8] == "on"


def test_no_threshold_number_outside_the_object():
    source = RULES.read_text(encoding="utf-8")
    start = source.index("const DUPLICATE_THRESHOLDS = [")
    end = source.index("];", start)
    rest = source[:start] + source[end:]
    for literal in ["0.92", "0.85", "0.9", "0.5", "50", "20", "10", "100"]:
        assert not re.search(rf"(?<![0-9.]){re.escape(literal)}(?![0-9])", rest), literal


def test_limit_finds_an_entry_and_refuses_an_unknown_id():
    assert run("return D.limit('group_cap').rows;") == 20
    assert run("try { D.limit('nope'); return 'no error'; } catch (e) { return e.message; }") \
        == "Unknown duplicate threshold: nope"


# ---------------------------------------------------------------- names

def test_name_normalisation_drops_titles_and_sorts_words():
    assert apply("normName", [
        "Dr. Rajesh Kumar Sharma", "Sharma Rajesh Kumar", "DR R.K. SHARMA", "Smt. Neha Singh",
        "Doctor Prof. Anil Mehta", "Mr Shri Sri Kum Ms Miss Mrs Ravi", "  dr   anil--mehta  ",
    ]) == [
        "KUMAR RAJESH SHARMA", "KUMAR RAJESH SHARMA", "K R SHARMA", "NEHA SINGH",
        "ANIL MEHTA", "RAVI", "ANIL MEHTA",
    ]


def test_name_titles_are_whole_words_only():
    # DRISHTI starts with DR, SRINIVAS with SRI, MSD is not MS.
    assert apply("normName", ["Drishti Rao", "Srinivas Iyer", "Msd Khan"]) \
        == ["DRISHTI RAO", "IYER SRINIVAS", "KHAN MSD"]


def test_name_apostrophes_are_removed_not_split():
    assert apply("normName", ["Dr. Leena D'Souza", "O'Brien Mary"]) == ["DSOUZA LEENA", "MARY OBRIEN"]


def test_name_empty_or_missing_gives_empty():
    assert apply("normName", [None, "", "  ", "Dr.", "123"]) == ["", "", "", "", ""]


def test_name_words_are_the_sorted_list():
    assert apply("nameWords", ["Dr R.K. Sharma", None]) == [["K", "R", "SHARMA"], []]


# ---------------------------------------------------------------- contacts

def test_mobile_forms_reduce_to_ten_digits():
    assert apply("normMobile", [
        "9876501234", "+91 98765 01234", "+91-9876501234", "919876501234", "09876501234", " 98765-01234 ",
    ]) == ["9876501234"] * 6


def test_mobile_invalid_forms_are_empty():
    assert apply("normMobile", [
        "987650123",        # 9 digits
        "19876501234",      # 11 digits, not a leading 0
        "0919876501234",    # 13 digits
        "5876501234",       # starts with 5
        "9999999999",       # one repeated digit
        "0000000000",
        None, "", "n/a",
    ]) == [None] * 9


def test_email_is_trimmed_and_lower_case():
    assert apply("normEmail", [" Priya.V@Example.COM ", "contest@clinic.in", "a.b@c.co.in"]) \
        == ["priya.v@example.com", "contest@clinic.in", "a.b@c.co.in"]


def test_email_placeholders_and_bad_shapes_are_empty():
    assert apply("normEmail", [
        "noemail@example.com", "test@clinic.in", "dummy.user@clinic.in", "na@test.com",
        "abc", "a@b", "a b@c.in", "a@@c.in", None, "",
    ]) == [None] * 10


def test_pan_shape():
    assert apply("normPan", [" abcde1234f ", "ABCDE1234F", "ABCD1234F", "ABCDE12345", "", None]) \
        == ["ABCDE1234F", "ABCDE1234F", None, None, None, None]


def test_pin_shape():
    assert apply("normPin", ["400001", " 560034 ", "040001", "40001", "4000011", "", None]) \
        == ["400001", "560034", None, None, None, None, None]


def test_specialty_keeps_letters_and_words():
    assert apply("normSpec", ["Obstetrics & Gynaecology", " cardiology ", None, "--", "Obstetrics and Gynaecology"]) \
        == ["GYNAECOLOGY OBSTETRICS", "CARDIOLOGY", "", "", "AND GYNAECOLOGY OBSTETRICS"]


def test_id_placeholders_are_empty():
    assert apply("normId", ["", " NULL ", "na", "N/A", "0", "-", None, " F1001 ", "00"]) \
        == [None, None, None, None, None, None, None, "F1001", "00"]


# ---------------------------------------------------------------- initials and specialty

def initials(pairs):
    return run("return p.pairs.map(([a, b]) => D.initialsMatch(a, b));", {"pairs": pairs})


def test_initials_match():
    assert initials([
        [["K", "R", "SHARMA"], ["KUMAR", "RAJESH", "SHARMA"]],   # R K SHARMA fits RAJESH KUMAR SHARMA
        [["KUMAR", "RAJESH", "SHARMA"], ["K", "R", "SHARMA"]],   # either order
        [["D", "VERMA"], ["DEEPAK", "VERMA"]],
        [["R", "SHARMA"], ["KUMAR", "RAJESH", "SHARMA"]],        # first letters differ in number
        [["K", "R", "VERMA"], ["KUMAR", "RAJESH", "SHARMA"]],    # full word not in the other
        [["DEEPAK", "S"], ["DEEPAK", "VERMA"]],                  # first letters differ
        [["RAJESH", "SHARMA"], ["RAJESH", "SHARMA"]],            # no one-letter word: not this rule
        [[], []],
    ]) == [True, True, True, False, False, False, False, False]


def spec(cases, thresholds=None):
    return run("return p.cases.map(([a, b, s]) => D.specialtyDiffers(a, b, s));",
               {"cases": cases, "thresholds": thresholds})


def test_specialty_differs():
    assert spec([
        ["CARDIOLOGY", "CARDIOLOGIST", 0.93],
        ["PAEDIATRICS", "PEDIATRICS", 0.913],
        ["CARDIOLOGY", "DERMATOLOGY", 0.801],
        ["ENT", "ONCOLOGY", 0.486],
        ["GYNAECOLOGY", "AND GYNAECOLOGY OBSTETRICS", 0.54],     # word rule: the same
        ["AND GYNAECOLOGY OBSTETRICS", "GYNAECOLOGY", 0.54],     # either order
        ["NEUROLOGY", "NEUROSURGERY", 0.872],
        ["", "ENT", 0.0],                                        # one side empty: not different
        ["ENT", "", 0.0],
        ["CARDIOLOGY", "X", 0.849],                              # edge
        ["CARDIOLOGY", "X", 0.85],
    ]) == [False, False, True, True, False, False, False, False, False, True, False]


def test_specialty_follows_its_constant():
    assert spec([["NEUROLOGY", "NEUROSURGERY", 0.872]], {"specialty": {"below": 0.9}}) == [True]


# ---------------------------------------------------------------- grades

def pair(**f):
    base = {"jw": 0.0, "initials": False, "same_pan": False, "diff_pan": False, "same_mob": False,
            "same_email": False, "same_pin": False, "similar_address": False, "diff_spec": False}
    base.update(f)
    return base


def grade(pairs, thresholds=None):
    return run("return p.pairs.map((f) => D.gradePair(f));", {"pairs": pairs, "thresholds": thresholds})


CASES = {
    # name: (features, base, grade) - cases from the design's section 10
    "A initials + mobile": (pair(initials=True, jw=0.643, same_mob=True), "strong", "strong"),
    "C Anitha / Anita, one contact": (pair(jw=0.944, same_mob=True), "possible", "possible"),
    "D same PAN, MOHD": (pair(jw=0.938, same_pan=True), "strong", "strong"),
    "F Suresh / Ramesh, one contact": (pair(jw=0.905, same_mob=True), "shared_contact", "shared_contact"),
    "H different PANs": (pair(jw=1.0, diff_pan=True, same_pin=True, same_mob=True), "diff_pan", "diff_pan"),
    "I same name and PIN": (pair(jw=1.0, same_pin=True), "weak", "weak"),
    "K both contacts": (pair(jw=0.983, same_mob=True, same_email=True), "strong", "strong"),
    "L Rajesh / Rakesh, clinic mobile": (pair(jw=0.959, same_mob=True, same_pin=True), "possible", "possible"),
    "M husband and wife": (pair(jw=0.618, same_email=True, same_pin=True), "shared_contact", "shared_contact"),
    "N same PAN, different names": (pair(jw=0.54, same_pan=True), "pan_conflict", "pan_conflict"),
    "N2 same PAN, initials": (pair(jw=0.6, initials=True, same_pan=True), "strong", "strong"),
    "O same name, different specialty": (pair(jw=1.0, same_mob=True, diff_spec=True), "strong", "possible"),
    "O2 similar name, different specialty": (pair(jw=0.983, same_mob=True, diff_spec=True), "possible", "spec_lowered"),
    "weak, different specialty": (pair(jw=1.0, same_pin=True, diff_spec=True), "weak", "spec_lowered"),
    "same PAN, different specialty": (pair(jw=1.0, same_pan=True, diff_spec=True), "strong", "possible"),
    "PAN conflict, different specialty": (pair(jw=0.5, same_pan=True, diff_spec=True), "pan_conflict", "pan_conflict"),
    "shared contact, different specialty": (pair(jw=0.5, same_mob=True, diff_spec=True), "shared_contact", "shared_contact"),
    "rule 9 similar address": (pair(jw=0.95, same_pin=True, similar_address=True), "possible", "possible"),
    "similar name and PIN, no address": (pair(jw=0.95, same_pin=True), "none", "none"),
    "name alone": (pair(jw=0.99), "none", "none"),
    "nothing": (pair(), "none", "none"),
}


@pytest.mark.parametrize("name", list(CASES))
def test_grade_cases(name):
    features, base, final = CASES[name]
    got = grade([features])[0]
    assert (got["base"], got["grade"]) == (base, final)


def test_grade_name_threshold_edges():
    got = grade([pair(jw=0.919, same_mob=True), pair(jw=0.92, same_mob=True),
                 pair(jw=0.849, same_pan=True), pair(jw=0.85, same_pan=True)])
    assert [g["grade"] for g in got] == ["shared_contact", "possible", "pan_conflict", "strong"]


def test_grade_follows_changed_constants():
    got = grade([CASES["C Anitha / Anita, one contact"][0], CASES["D same PAN, MOHD"][0]],
                {"name_similar": {"min": 0.95}, "name_with_pan": {"min": 0.95}})
    assert [g["grade"] for g in got] == ["shared_contact", "pan_conflict"]


def test_grouped_grades_follow_the_switches():
    assert run("return [D.groupedGrades(), D.groupedGrades({ weak: true, shared: true })];") == [
        ["strong", "possible"], ["strong", "possible", "weak", "shared_contact"]]
    assert run("return D.groupedGrades();", {"thresholds": {"weak_default": {"on": True}}}) \
        == ["strong", "possible", "weak"]


# ---------------------------------------------------------------- reasons

def reasons(items):
    return run("return p.items.map(([f, a, b]) => D.pairReason(f, D.gradePair(f), a, b));", {"items": items})


def test_reasons_in_plain_words():
    got = reasons([
        [pair(jw=0.959, same_mob=True, same_pin=True), ["RAJESH", "SHARMA"], ["RAKESH", "SHARMA"]],
        [pair(jw=0.643, initials=True, same_pan=True, same_mob=True, same_email=True),
         ["K", "R", "SHARMA"], ["KUMAR", "RAJESH", "SHARMA"]],
        [pair(jw=1.0, same_mob=True, same_pin=True, diff_spec=True), ["KIRAN", "RAO"], ["KIRAN", "RAO"]],
        [pair(jw=0.618, same_email=True, same_pin=True), ["ANIL", "MEHTA"], ["MEHTA", "SUNITA"]],
        [pair(jw=0.54, same_pan=True), ["KUMAR", "VINOD", "YADAV"], ["ALI", "FARHAN"]],
        [pair(jw=1.0, same_pin=True), ["NEHA", "SINGH"], ["NEHA", "SINGH"]],
        [pair(jw=1.0, diff_pan=True, same_pin=True), ["AMIT", "GUPTA"], ["AMIT", "GUPTA"]],
        [pair(jw=0.983, same_mob=True, diff_spec=True), ["ASHOK", "BHAT"], ["ASHOK", "BHATT"]],
    ])
    assert got == [
        "name similarity 0.96 (RAJESH / RAKESH), same mobile, same PIN: may be a typo, or two doctors sharing a clinic contact",
        "same PAN, initials match (K R SHARMA fits KUMAR RAJESH SHARMA), same mobile, same email",
        "same name, same mobile, same PIN; different specialty (lowered from strong)",
        "name similarity 0.62 (ANIL / SUNITA), same email, same PIN: may be family or colleagues sharing a contact",
        "same PAN on different names (name similarity 0.54): one PAN is probably wrong",
        "same name, same PIN only: not grouped unless switched on",
        "different PANs: not grouped",
        "name similarity 0.98 (BHAT / BHATT), same mobile; different specialty: not grouped",
    ]


# ---------------------------------------------------------------- groups

def groups(edges, ids=None, options=None, thresholds=None):
    return run("return D.buildGroups(p.edges, p.ids || {}, p.options || {});",
               {"edges": edges, "ids": ids, "options": options, "thresholds": thresholds})


def test_group_joins_strong_and_possible_links():
    got = groups([[1, 2, "strong"], [2, 3, "possible"], [7, 8, "strong"]],
                 {"1": "F1", "2": "F2", "3": "F3", "7": "F7", "8": "F7"})
    assert [(g["rows"], g["grade"], g["status"]) for g in got["groups"]] == [
        ([1, 2, 3], "possible", "different"),
        ([7, 8], "strong", "merged"),
    ]
    s = got["summary"]
    assert (s["groups"], s["rows"], s["strong"], s["possible"]) == (2, 5, 1, 1)
    assert (s["different"], s["different_rows"], s["merged"], s["merged_rows"]) == (1, 3, 1, 2)
    assert (s["split_groups"], s["split_rows"], s["split_dropped"], s["large_linked"]) == (0, 0, 0, 0)
    assert got["messages"] == []


def test_group_with_an_empty_id_counts_as_different():
    got = groups([[1, 2, "strong"]], {"1": "F1"})
    assert got["groups"][0]["status"] == "different"


def test_weak_and_shared_links_join_only_when_switched_on():
    edges = [[1, 2, "strong"], [3, 4, "weak"], [5, 6, "shared_contact"], [7, 8, "pan_conflict"]]
    assert len(groups(edges)["groups"]) == 1
    assert len(groups(edges, options={"weak": True})["groups"]) == 2
    assert len(groups(edges, options={"weak": True, "shared": True})["groups"]) == 3
    assert len(groups(edges, thresholds={"weak_default": {"on": True}})["groups"]) == 2


def test_groups_list_different_ids_first_then_larger():
    got = groups([[1, 2, "strong"], [3, 4, "strong"], [4, 5, "strong"], [6, 7, "strong"]],
                 {"1": "A", "2": "A", "3": "B", "4": "B", "5": "B", "6": "C", "7": "D"})
    assert [g["rows"] for g in got["groups"]] == [[6, 7], [3, 4, 5], [1, 2]]


def cliques_chained(start, cliques, size):
    """`cliques` strong cliques of `size` rows, chained by possible links."""
    edges, rows = [], []
    for c in range(cliques):
        members = list(range(start + c * size, start + (c + 1) * size))
        rows += members
        edges += [[members[0], m, "strong"] for m in members[1:]]
        if c:
            edges.append([members[0] - 1, members[0], "possible"])
    return edges, rows


def test_two_groups_of_25_rows_are_split():
    e1, _ = cliques_chained(1, 5, 5)
    e2, _ = cliques_chained(101, 5, 5)
    got = groups(e1 + e2)
    s = got["summary"]
    assert (s["split_groups"], s["split_rows"], s["split_dropped"], s["large_linked"]) == (2, 50, 0, 0)
    assert s["groups"] == 10 and all(len(g["rows"]) == 5 and g["grade"] == "strong" for g in got["groups"])
    assert got["messages"] == [
        "2 large groups split into parts of up to 20 (50 rows). "
        "Parts are joined by strong links only; links between parts are listed in each part."
    ]


def test_a_split_25_row_group_counts_the_rows_left_alone():
    # 4 strong cliques of 5, chained by possible links, plus 5 rows linked only by possible links
    edges, _ = cliques_chained(1, 4, 5)
    edges += [[20, r, "possible"] for r in range(21, 26)]
    got = groups(edges)
    s = got["summary"]
    assert (s["split_groups"], s["split_rows"], s["split_dropped"]) == (1, 25, 5)
    assert [len(g["rows"]) for g in got["groups"]] == [5, 5, 5, 5]
    assert got["messages"] == [
        "1 large group split into parts of up to 20 (25 rows); 5 rows left without a strong link. "
        "Parts are joined by strong links only; links between parts are listed in each part."
    ]


def test_a_part_still_over_20_rows_is_listed_for_a_manual_look():
    edges = [[1, r, "strong"] for r in range(2, 26)] + [[25, 26, "possible"], [26, 27, "strong"]]
    got = groups(edges)
    s = got["summary"]
    assert (s["split_groups"], s["split_rows"], s["large_linked"], s["large_linked_rows"]) == (1, 27, 1, 25)
    assert [g["rows"] for g in got["groups"]] == [[26, 27]]
    assert got["large"] == [{"rows": list(range(1, 26))}]
    assert got["messages"] == [
        "1 large group split into parts of up to 20 (27 rows). "
        "Parts are joined by strong links only; links between parts are listed in each part.",
        "1 linked group still over 20 rows after splitting: check by hand.",
    ]


def test_group_cap_boundary_20_kept_21_split():
    e20, _ = cliques_chained(1, 4, 5)
    assert groups(e20)["summary"]["split_groups"] == 0
    e21 = e20 + [[20, 21, "possible"]]
    got = groups(e21)
    assert got["summary"]["split_groups"] == 1
    assert sorted(len(g["rows"]) for g in got["groups"]) == [5, 5, 5, 5]   # row 21 alone is dropped
    assert got["summary"]["split_dropped"] == 1
    assert "(21 rows); 1 row left without a strong link." in got["messages"][0]


def test_group_cap_follows_its_constant():
    e, _ = cliques_chained(1, 3, 5)
    assert groups(e, thresholds={"group_cap": {"rows": 10}})["summary"]["split_groups"] == 1


# ---------------------------------------------------------------- over-merges

def link(id_, a, b, **f):
    """One pair of rows under an ID. A shared mobile, email or PAN comes with its
    value and the number of rows in the file that hold it (2 unless given)."""
    base = {"id": id_, "a": a, "b": b, "jw": 0.5, "initials": False, "same_pan": False, "diff_pan": False,
            "same_mob": False, "same_email": False, "diff_mob": False, "diff_email": False,
            "diff_spec": False, "shared_word": None}
    shared = {"same_mob": ("mobile", "9812345678"), "same_email": ("email", "a.doctor@example.com"),
              "same_pan": ("pan", "ABCPK1234L")}
    for flag, (kind, value) in shared.items():
        if f.get(flag) and kind not in f and f"{kind}_rows" not in f:
            base[kind], base[f"{kind}_rows"] = value, 2
    base.update(f)
    return base


def overmerge(sizes, pairs, column=None, thresholds=None):
    return run("return D.checkOverMerges(p.sizes, p.pairs, p.column);",
               {"sizes": sizes, "pairs": pairs, "column": column, "thresholds": thresholds})


def test_overmerge_cases_p_to_t():
    sizes = [{"id": i, "rows": 2} for i in ["F1300", "F1310", "F1320", "F1340"]] + [{"id": "F1330", "rows": 3}]
    pairs = [
        # P: different people, different mobile and specialty, no common word
        link("F1300", 47, 48, jw=0.51, diff_mob=True, diff_spec=True),
        # Q: one word in common, nothing else to compare
        link("F1310", 49, 50, jw=0.698, shared_word="RITU"),
        # R: same name, different PANs
        link("F1320", 51, 52, jw=1.0, diff_pan=True),
        # S: two Manoj Tiwari rows (same mobile) and Pooja Saxena
        link("F1330", 53, 54, jw=1.0, same_mob=True),
        link("F1330", 53, 55, jw=0.45, diff_mob=True, diff_spec=True),
        link("F1330", 54, 55, jw=0.45, diff_mob=True, diff_spec=True),
        # T: correct merge, initials and same email
        link("F1340", 56, 57, jw=0.8, initials=True, same_email=True),
    ]
    got = overmerge(sizes, pairs)
    flagged = {f["id"]: f for f in got["flagged"]}
    # Q (F1310) has nothing to compare but one shared name word: not enough data to confirm.
    assert set(flagged) == {"F1300", "F1320", "F1330"}
    assert {i: f["grade"] for i, f in flagged.items()} == {"F1300": "strong", "F1320": "strong", "F1330": "strong"}
    assert flagged["F1330"]["parts"] == [[53, 54], [55]]
    assert flagged["F1330"]["rows"] == [53, 54, 55]
    s = got["summary"]
    assert (s["checked"], s["flagged"], s["strong"], s["possible"], s["rows"]) == (5, 3, 3, 0, 7)
    assert (s["not_confirmed"], s["not_confirmed_rows"]) == (1, 2)
    assert s["reasons"] == {"diff_mob": 2, "diff_spec": 2, "diff_pan": 1}
    assert (s["over_limit"], got["over_limit"], got["messages"]) == (0, [], [])
    assert [f["id"] for f in got["flagged"]] == ["F1300", "F1320", "F1330"]
    [q] = got["not_confirmed"]
    assert (q["id"], q["rows"], q["parts"]) == ("F1310", [49, 50], [[49], [50]])
    assert q["reason"] == "nothing else to compare; one name word in common (RITU): may be a name change"
    assert flagged["F1300"]["reason"] == "different mobile, different specialty"
    assert flagged["F1320"]["reason"] == "different PAN"


def test_overmerge_chain_makes_one_part():
    pairs = [link("X", 1, 2, same_mob=True), link("X", 2, 3, same_email=True), link("X", 1, 3, diff_mob=True)]
    assert overmerge([{"id": "X", "rows": 3}], pairs)["flagged"] == []


def test_overmerge_row_with_nothing_to_compare_is_its_own_part():
    pairs = [link("X", 1, 2, jw=1.0, same_mob=True), link("X", 1, 3, jw=0.0), link("X", 2, 3, jw=0.0)]
    got = overmerge([{"id": "X", "rows": 3}], pairs)
    assert [(f["parts"], f["grade"]) for f in got["flagged"]] == [([[1, 2], [3]], "possible")]


def test_overmerge_similar_name_initials_or_contact_support_a_pair():
    for f in [{"jw": 0.92}, {"initials": True}, {"same_pan": True}, {"same_mob": True}, {"same_email": True}]:
        assert overmerge([{"id": "X", "rows": 2}], [link("X", 1, 2, **f)])["flagged"] == [], f
    assert len(overmerge([{"id": "X", "rows": 2}], [link("X", 1, 2, jw=0.919)])["flagged"]) == 1
    # a different PAN is never support, even with the same name and mobile
    got = overmerge([{"id": "X", "rows": 2}], [link("X", 1, 2, jw=1.0, same_mob=True, diff_pan=True)])
    assert got["flagged"][0]["grade"] == "strong"


def test_overmerge_contradiction_with_a_shared_word_is_possible():
    got = overmerge([{"id": "X", "rows": 2}], [link("X", 1, 2, jw=0.7, diff_mob=True, shared_word="RITU")])
    assert got["flagged"][0]["grade"] == "possible"


def test_overmerge_listed_only_on_a_real_difference_and_graded_by_it():
    def graded(**f):
        got = overmerge([{"id": "X", "rows": 2}], [link("X", 1, 2, jw=0.6, **f)])
        if got["flagged"]:
            return got["flagged"][0]["grade"]
        return "not_confirmed" if got["not_confirmed"] else None
    # strong: a different PAN, or no name word in common and a different contact
    assert graded(diff_pan=True) == "strong"
    assert graded(diff_pan=True, shared_word="RAVI") == "strong"
    assert graded(diff_mob=True) == "strong"
    assert graded(diff_email=True) == "strong"
    # possible: a different contact or specialty with a name word in common,
    # or a different specialty alone, or no name word in common alone
    assert graded(diff_mob=True, shared_word="RAVI") == "possible"
    assert graded(diff_email=True, shared_word="RAVI") == "possible"
    assert graded(diff_spec=True, shared_word="RAVI") == "possible"
    assert graded(diff_spec=True) == "possible"
    assert graded() == "possible"
    # a name word in common and nothing else: not enough data to confirm
    assert graded(shared_word="RAVI") == "not_confirmed"


def test_overmerge_not_confirmed_counts_all_and_keeps_the_first_50_examples():
    sizes = [{"id": f"N{i:03d}", "rows": 2} for i in range(60)]
    pairs = [link(f"N{i:03d}", 2 * i, 2 * i + 1, shared_word="RAVI") for i in range(60)]
    got = overmerge(sizes, pairs)
    s = got["summary"]
    assert got["flagged"] == [] and (s["flagged"], s["rows"], s["reasons"]) == (0, 0, {})
    assert (s["not_confirmed"], s["not_confirmed_rows"]) == (60, 120)
    assert [x["id"] for x in got["not_confirmed"]] == [f"N{i:03d}" for i in range(50)]
    assert len(overmerge(sizes, pairs, thresholds={"list_examples": {"count": 5}})["not_confirmed"]) == 5


def test_groups_carry_the_number_of_distinct_filled_ids():
    pairs = [[1, 2, "strong"], [2, 3, "strong"], [4, 5, "strong"], [6, 7, "strong"], [8, 9, "strong"]]
    ids = {"1": "A", "2": "B", "3": "A", "4": "C", "5": "C", "6": "D", "8": "E", "9": "F"}
    got = run("return D.buildGroups(p.pairs, p.ids, {}).groups.map((g) => [g.rows, g.status, g.ids]);",
              {"pairs": pairs, "ids": ids})
    assert got == [[[1, 2, 3], "different", 2], [[6, 7], "different", 1], [[8, 9], "different", 2], [[4, 5], "merged", 1]]
    assert run("return D.buildGroups([[1, 2, 'strong']], {}, {}).groups.map((g) => g.ids);") == [0]


def test_listed_groups_keep_every_different_group_and_the_first_50_already_merged():
    groups = [{"rows": [i, i + 1000], "status": "different" if i % 4 == 0 else "merged"} for i in range(240)]
    body = "return [D.listedGroups(p.g, {}), D.listedGroups(p.g, { merged: true })].map((l) => l.map((g) => g.rows[0]));"
    examples, every = run(body, {"g": groups})
    merged = [i for i in range(240) if i % 4]
    assert examples == sorted([i for i in range(240) if i % 4 == 0] + merged[:50])
    assert every == list(range(240))
    five, _ = run(body, {"g": groups, "thresholds": {"list_examples": {"count": 5}}})
    assert five == sorted([i for i in range(240) if i % 4 == 0] + merged[:5])


CLINIC = "9876543210"


def test_overmerge_clinic_mobile_on_12_rows_does_not_link():
    pair = link("X", 1, 2, jw=0.42, same_mob=True, mobile=CLINIC, mobile_rows=12)
    got = overmerge([{"id": "X", "rows": 2}], [pair])
    assert [(f["parts"], f["grade"]) for f in got["flagged"]] == [([[1], [2]], "possible")]
    assert got["flagged"][0]["reason"] == "nothing else to compare; mobile on 12 rows: not counted"
    assert got["summary"]["reasons"] == {"nothing_to_compare": 1, "shared_over_cap": 1}


def test_overmerge_shared_value_at_the_cap_still_links():
    pair = link("X", 1, 2, jw=0.42, same_mob=True, mobile=CLINIC, mobile_rows=10)
    assert overmerge([{"id": "X", "rows": 2}], [pair])["flagged"] == []
    got = overmerge([{"id": "X", "rows": 2}], [pair], thresholds={"contact_cap": {"rows": 9}})
    assert len(got["flagged"]) == 1


def test_overmerge_shared_email_or_pan_over_the_cap_does_not_link():
    for f in [{"same_email": True, "email": "clinic@example.com", "email_rows": 11},
              {"same_pan": True, "pan": "ABCPE1234F", "pan_rows": 11}]:
        got = overmerge([{"id": "X", "rows": 2}], [link("X", 1, 2, jw=0.42, **f)])
        assert len(got["flagged"]) == 1, f


def test_overmerge_placeholder_values_do_not_link():
    for f in [{"same_mob": True, "mobile": "9999999999", "mobile_rows": 2},
              {"same_email": True, "email": "dummy@example.com", "email_rows": 2},
              {"same_pan": True, "pan": "NA", "pan_rows": 2}]:
        got = overmerge([{"id": "X", "rows": 2}], [link("X", 1, 2, jw=0.42, **f)])
        assert len(got["flagged"]) == 1, f
        assert "placeholder" in got["flagged"][0]["reason"], f


def test_overmerge_shared_value_without_a_row_count_does_not_link():
    # The engine always sends the count; without it the value is not trusted.
    got = overmerge([{"id": "X", "rows": 2}], [link("X", 1, 2, jw=0.42, same_mob=True, mobile=CLINIC)])
    assert len(got["flagged"]) == 1


def big_id(id_, rows, start=1):
    """An ID of `rows` rows in two unlinked halves (similar names inside each half)."""
    members = list(range(start, start + rows))
    half = set(members[: rows // 2])
    return [link(id_, a, b, jw=0.95 if ((a in half) == (b in half)) else 0.3)
            for i, a in enumerate(members) for b in members[i + 1:]]


def test_overmerge_50_rows_compared_51_listed():
    sizes = [{"id": "F50", "rows": 50}, {"id": "F51", "rows": 51}]
    got = overmerge(sizes, big_id("F50", 50))
    assert [f["id"] for f in got["flagged"]] == ["F50"]
    assert [len(p) for p in got["flagged"][0]["parts"]] == [25, 25]
    assert got["summary"]["checked"] == 1
    assert got["summary"]["over_limit"] == 1
    assert got["over_limit"] == [{"id": "F51", "rows": 51}]
    assert got["messages"] == ["1 ID has more than 50 rows - not compared, check by hand"]


def test_overmerge_ids_over_50_rows_largest_first_with_the_column_name():
    sizes = [{"id": "F9001", "rows": 51}, {"id": "F9002", "rows": 64}, {"id": "F9003", "rows": 2}]
    got = overmerge(sizes, [link("F9003", 1, 2, same_mob=True)], column="finalmdmid")
    assert got["over_limit"] == [{"id": "F9002", "rows": 64}, {"id": "F9001", "rows": 51}]
    assert got["messages"] == ["2 finalmdmids have more than 50 rows - not compared, check by hand"]
    assert got["summary"]["checked"] == 1


def test_overmerge_pairs_outside_the_range_are_ignored():
    # The engine should not send them; if it does, they are not compared.
    got = overmerge([{"id": "F51", "rows": 51}], [link("F51", 1, 2, jw=0.1)])
    assert got["flagged"] == [] and got["summary"]["checked"] == 0


def test_overmerge_empty_id_is_skipped():
    got = overmerge([{"id": None, "rows": 60}, {"id": None, "rows": 2}], [link(None, 1, 2)])
    assert got["summary"]["checked"] == 0 and got["over_limit"] == [] and got["flagged"] == []


def test_overmerge_range_follows_its_constant():
    sizes = [{"id": "F50", "rows": 50}]
    got = overmerge(sizes, big_id("F50", 50), thresholds={"overmerge_rows": {"max": 49}})
    assert got["flagged"] == []
    assert got["over_limit"] == [{"id": "F50", "rows": 50}]
    assert got["messages"] == ["1 ID has more than 49 rows - not compared, check by hand"]


# ---------------------------------------------------------------- columns and the ID

NAMES = ["Dr Rajesh Kumar Sharma", "Anita Rao", "Vijay Kulkarni", "Seema Banerjee"]
MOBILES = ["9812345678", "+91 98123 45679", "09812345670", "8812345671"]
EMAILS = ["a@example.com", "b@example.com", "c@example.org", "d@example.in"]
PANS = ["ABCPK1234L", "ABCPK1234M", "abcpk1234n", "ABCPK1234P"]
PINS = ["411001", "560034", "110017", "400050"]


def col(name, values):
    return {"name": name, "values": values}


def detect(columns, thresholds=None):
    return run("return D.detectColumns(p.columns);", {"columns": columns, "thresholds": thresholds})


def test_detect_finds_each_role_from_name_and_shape():
    got = detect([
        col("finalmdmid", ["F1", "F2", "F3", "F4"]), col("doctor_name", NAMES), col("mobile_no", MOBILES),
        col("email_id", EMAILS), col("panno", PANS), col("pincode", PINS),
        col("speciality", ["CARDIOLOGY"] * 4), col("city", ["PUNE"] * 4), col("state", ["MH"] * 4),
        col("address_line1", ["12 MG Road"] * 4),
    ])
    assert got["roles"] == {
        "name": "doctor_name", "name_parts": None, "mobile": "mobile_no", "email": "email_id", "pan": "panno",
        "pin": "pincode", "specialty": "speciality", "city": "city", "state": "state", "address": "address_line1",
    }
    assert got["address_on"] is False
    assert (got["ready"], got["message"]) == (True, None)


def test_detect_skips_columns_whose_values_have_the_wrong_shape():
    half = MOBILES[:2] + ["n/a", "call clinic"]
    less = MOBILES[:1] + ["n/a", "call clinic", "123"]
    got = detect([col("name", NAMES), col("phone", less), col("mobile", half), col("pan", ["X", "Y", "Z", PANS[0]])])
    assert (got["roles"]["mobile"], got["roles"]["pan"]) == ("mobile", None)


def test_detect_shape_counts_only_filled_values():
    got = detect([col("name", NAMES), col("email", EMAILS[:2] + ["", None, "  "])])
    assert got["roles"]["email"] == "email"


def test_detect_name_is_not_a_file_hospital_or_city_name():
    got = detect([col("file_name", NAMES), col("hospital_name", NAMES), col("city_name", NAMES),
                  col("HCPName", NAMES), col("mobile", MOBILES)])
    assert got["roles"]["name"] == "HCPName"
    assert got["roles"]["city"] == "city_name"


def test_detect_joins_first_middle_and_last_name_when_there_is_no_full_name():
    got = detect([col("first_name", ["Rajesh"] * 4), col("middle_name", ["K"] * 4),
                  col("LastName", ["Sharma"] * 4), col("pin", PINS)])
    assert got["roles"]["name"] is None
    assert got["roles"]["name_parts"] == {"first": "first_name", "middle": "middle_name", "last": "LastName"}
    assert got["ready"] is True


def test_detect_contact_word_endings_and_number_suffixes():
    got = detect([col("name", NAMES), col("altmob", MOBILES), col("contact_no", MOBILES), col("emailaddr", EMAILS)])
    assert (got["roles"]["mobile"], got["roles"]["email"]) == ("altmob", "emailaddr")


def test_detect_panel_is_not_pan():
    got = detect([col("name", NAMES), col("panel", PANS)])
    assert got["roles"]["pan"] is None


def test_detect_other_postcodes_are_kept_as_text():
    got = detect([col("name", NAMES), col("zip", ["SW1A 1AA", "10001", "EC1A 1BB", "94105"])])
    assert got["roles"]["pin"] == "zip"
    assert got["pin_india"] is False
    assert detect([col("name", NAMES), col("zip", PINS)])["pin_india"] is True


def test_detect_needs_a_name_and_one_matching_column():
    for columns in [[col("doctor_name", NAMES)], [col("mobile", MOBILES), col("email", EMAILS)]]:
        got = detect(columns)
        assert got["ready"] is False
        assert got["message"] == ("Duplicate check needs a name column and at least one of mobile, "
                                  "email, PAN or PIN. Pick them under Columns used.")


def ids(columns, roles=None, key=None, thresholds=None):
    return run("return D.suggestId(p.columns, p.roles || {}, p.key || null);",
               {"columns": [{"name": n, "filled": f} for n, f in columns], "roles": roles, "key": key,
                "thresholds": thresholds})


def test_suggest_final_mdm_id_over_mdmid():
    got = ids([("mdmid", 1.0), ("finalmdmid", 1.0)], key="mdmid")
    assert got["candidates"] == ["mdmid", "finalmdmid"]
    assert got["suggested"] == "finalmdmid"
    assert got["why"] == 'finalmdmid looks like the merged ID (its name has "final")'


def test_suggest_each_merge_word_wins_over_a_plain_id():
    for name, word in [("golden_id", "golden"), ("master_code", "master"), ("survivor_id", "survivor"),
                       ("merged_id", "merged"), ("parent_id", "parent"), ("surviving_id", "surviving"),
                       ("WinnerId", "winner"), ("gold_no", "gold")]:
        got = ids([("id", 1.0), (name, 1.0)], key="id")
        assert (got["suggested"], got["why"]) == (name, f'{name} looks like the merged ID (its name has "{word}")')


def test_suggest_mdm_alone_is_not_a_merge_word():
    got = ids([("mdm_id", 1.0), ("doctor_code", 1.0)], key="doctor_code")
    assert (got["suggested"], got["why"]) == ("doctor_code", "doctor_code is the key found in the Keys panel")


def test_suggest_first_candidate_when_no_merge_word_and_no_key():
    got = ids([("name", 1.0), ("hcp_id", 0.95), ("doc_no", 1.0)])
    assert (got["suggested"], got["why"]) == ("hcp_id", "hcp_id is the first ID-like column")


def test_suggest_key_column_counts_even_without_an_id_word():
    got = ids([("registration", 1.0)], key="registration")
    assert got["candidates"] == ["registration"]


def test_suggest_only_columns_filled_at_least_90_percent():
    got = ids([("final_id", 0.899), ("hcp_id", 0.9)])
    assert (got["candidates"], got["suggested"]) == (["hcp_id"], "hcp_id")
    got = ids([("final_id", 0.85)], thresholds={"id_filled": {"min": 0.8}})
    assert got["suggested"] == "final_id"


def test_suggest_skips_columns_used_for_contact_roles():
    roles = {"mobile": "mobile_no", "email": "email_id", "pan": "pan_number"}
    got = ids([("mobile_no", 1.0), ("email_id", 1.0), ("pan_number", 1.0)], roles=roles)
    assert (got["candidates"], got["suggested"]) == ([], None)
    assert got["why"] == ("No ID column found: groups are listed without the merged / different split, "
                          "and the over-merge check does not run.")


def test_suggest_skips_any_column_used_for_a_role():
    roles = {"pin": "pincode", "name_parts": {"first": "first_name", "middle": None, "last": "surname_code"}}
    got = ids([("pincode", 1.0), ("surname_code", 1.0), ("hcp_code", 1.0)], roles=roles)
    assert got["candidates"] == ["hcp_code"]


# ---------------------------------------------------------------- file hygiene

def test_rules_file_is_ascii_and_crlf():
    data = RULES.read_bytes()
    data.decode("ascii")
    assert data.count(b"\r\n") == data.count(b"\n") == data.count(b"\r")


# ---------------------------------------------------------------- engine inputs
# browser-duplicates.js cleans values in SQL and builds pair features with
# pairFeatures(); the SQL cleaners are checked against these on the same
# inputs by tools/check_duplicates.py.

def test_cleaners_strip_the_same_spaces_as_the_sql():
    # Only these characters are stripped at the ends, in JS and in SQL.
    assert run("return D.SPACE_CHARS.split('').map((c) => c.charCodeAt(0));") == [32, 9, 13, 10, 12, 11, 160]
    assert apply("normPan", ["\u00a0abcps1234k\t", "\u2003ABCPS1234K"]) == ["ABCPS1234K", None]
    assert apply("normId", ["\u00a0 NA \t", " F1001\u00a0"]) == [None, "F1001"]
    assert apply("normPin", ["\t400053\u00a0"]) == ["400053"]


def test_names_keep_only_ascii_letters_before_upper_case():
    # Upper-casing first would turn some non-ASCII letters into ASCII ones
    # (dotless i becomes I); SQL keeps A-Z only, so JS does too.
    assert apply("normName", ["Dr. Ay\u0131e Khan", "Jos\u00e9 D'Souza", "stra\u00dfe"]) == [
        "AY E KHAN", "DSOUZA JOS", "E STRA",
    ]
    assert apply("normSpec", ["\u0131ENT", "Cardiology"]) == ["ENT", "CARDIOLOGY"]


def test_address_normalisation_keeps_letters_digits_and_word_order():
    assert apply("normAddress", ["12, Linking Rd.", "  flat 4-B   MG road ", "", None, "---"]) == [
        "12 LINKING RD", "FLAT 4 B MG ROAD", None, None, None,
    ]


ROW_A = {"words": ["KUMAR", "RAJESH", "SHARMA"], "spec": "CARDIOLOGY", "mobile": "9876501234",
         "email": "rk@x.in", "pan": "ABCPS1234K", "pin": "400053", "address": "12 LINKING ROAD",
         "mobile_rows": 3, "email_rows": 2, "pan_rows": 2}


def features(a, b, scores, options=None):
    return run("return D.pairFeatures(p.a, p.b, p.scores, p.options);",
               {"a": a, "b": b, "scores": scores, "options": options or {}})


def test_pair_features_compare_cleaned_values():
    b = {**ROW_A, "words": ["K", "R", "SHARMA"], "spec": "CARDIOLOGIST", "mobile": "9876501234",
         "email": None, "pan": "ABCPS1234K", "pin": "400053"}
    f = features(ROW_A, b, {"jw": 0.7, "spec_jw": 0.93})
    assert f["initials"] is True
    assert (f["same_mob"], f["diff_mob"], f["same_email"], f["diff_email"]) == (True, False, False, False)
    assert (f["same_pan"], f["diff_pan"], f["same_pin"], f["diff_pin"]) == (True, False, True, False)
    assert f["diff_spec"] is False and f["similar_address"] is False
    assert (f["mobile"], f["mobile_rows"], f["pan"], f["pan_rows"]) == ("9876501234", 3, "ABCPS1234K", 2)
    assert f["email"] is None and f["email_rows"] is None


def test_pair_features_differences_and_specialty():
    b = {**ROW_A, "words": ["KAPOOR", "RAJESH"], "spec": "DERMATOLOGY", "mobile": "9830044556",
         "email": "other@x.in", "pan": "CDWPG9022H", "pin": "110024", "mobile_rows": 1}
    f = features(ROW_A, b, {"jw": 0.6, "spec_jw": 0.5})
    assert (f["diff_mob"], f["diff_email"], f["diff_pan"], f["diff_pin"]) == (True, True, True, True)
    assert (f["same_mob"], f["same_email"], f["same_pan"], f["same_pin"]) == (False, False, False, False)
    assert f["diff_spec"] is True
    # A word of 3+ letters in both names (a possible name change).
    assert f["shared_word"] == "RAJESH"
    assert f["mobile"] is None   # values are carried only when shared


def test_pair_features_shared_word_needs_three_letters():
    a = {**ROW_A, "words": ["AL", "RITU"]}
    assert features(a, {**ROW_A, "words": ["AL", "RITU", "X"]}, {"jw": 0.8})["shared_word"] == "RITU"
    assert features(a, {**ROW_A, "words": ["AL", "BO"]}, {"jw": 0.5})["shared_word"] is None


def test_pair_features_address_counts_only_when_switched_on():
    b = {**ROW_A, "address": "12 LINKING RD"}
    assert features(ROW_A, b, {"jw": 1, "address_jw": 0.9})["similar_address"] is False
    assert features(ROW_A, b, {"jw": 1, "address_jw": 0.9}, {"address_on": True})["similar_address"] is True
    assert features(ROW_A, b, {"jw": 1, "address_jw": 0.84}, {"address_on": True})["similar_address"] is False
    no_address = {**ROW_A, "address": None}
    assert features(ROW_A, no_address, {"jw": 1, "address_jw": 0.99}, {"address_on": True})["similar_address"] is False


def test_grading_counts_a_shared_value_only_within_the_cap():
    # The over-merge check reads the raw equality and the row counts;
    # grading sees a shared value only when it is usable.
    over = {**ROW_A, "mobile_rows": 12, "pan": None, "email": None}
    f = features(over, {**over, "words": ["KUMAR", "RAJESH", "SHARMA"]}, {"jw": 1})
    assert f["same_mob"] is True and f["mobile_rows"] == 12
    graded = run("const g = D.forGrading(D.pairFeatures(p.a, p.b, p.s)); return [g.same_mob, D.gradePair(g).grade];",
                 {"a": over, "b": over, "s": {"jw": 1}})
    assert graded == [False, "weak"]
    within = {**over, "mobile_rows": 10}
    graded = run("const g = D.forGrading(D.pairFeatures(p.a, p.b, p.s)); return [g.same_mob, D.gradePair(g).grade];",
                 {"a": within, "b": within, "s": {"jw": 1}})
    assert graded == [True, "strong"]


# ---------------------------------------------------------------- PAN conflicts

def test_pan_conflicts_count_distinct_pans_and_rows_not_pairs():
    # One PAN on 3 rows with different names gives 3 pairs: it is 1 PAN, 3 rows.
    pairs = [{"a": 1, "b": 2, "pan": "SYNPA1111A"}, {"a": 1, "b": 3, "pan": "SYNPA1111A"},
             {"a": 2, "b": 3, "pan": "SYNPA1111A"}, {"a": 8, "b": 9, "pan": "SYNPB2222B"}]
    got = run("return D.panConflicts(p.pairs);", {"pairs": pairs})
    assert (got["pans"], got["rows"], got["pairs"]) == (2, 5, 4)
    assert [(g["rows"], g["pairs"]) for g in got["groups"]] == [([1, 2, 3], 3), ([8, 9], 1)]
    # The PAN value itself is not kept: the rows' details show it.
    assert "SYNPA1111A" not in json.dumps(got) and "SYNPB2222B" not in json.dumps(got)


def test_pan_conflicts_list_larger_pans_first_and_are_empty_without_pairs():
    pairs = [{"a": 5, "b": 6, "pan": "SYNPC3333C"}, {"a": 1, "b": 7, "pan": "SYNPD4444D"},
             {"a": 7, "b": 4, "pan": "SYNPD4444D"}]
    got = run("return [D.panConflicts(p.pairs), D.panConflicts([])];", {"pairs": pairs})
    assert [g["rows"] for g in got[0]["groups"]] == [[1, 4, 7], [5, 6]]
    assert got[1] == {"groups": [], "pans": 0, "rows": 0, "pairs": 0}


# ---------------------------------------------------------------- pair lists

# 120 weak pairs (the first 20 inside groups), 60 shared-contact, 70 lowered by specialty, 3 different PANs.
LIST_PAIRS = """
const graded = [];
let r = 0;
const add = (grade, k) => { for (let i = 0; i < k; i++) { graded.push({ a: r, b: r + 1, grade, reason: "x" }); r += 2; } };
add("weak", 120); add("shared_contact", 60); add("spec_lowered", 70); add("diff_pan", 3);
const together = (p) => p.grade === "weak" && p.a < 40;
"""


def test_pair_lists_keep_counts_and_the_first_50_examples_outside_groups():
    got = run(LIST_PAIRS + "return D.pairLists(graded, together, {});")
    lists, totals, counts = got["lists"], got["totals"], got["counts"]
    assert {k: len(v) for k, v in lists.items()} == {"shared_contact": 50, "weak": 50, "spec_lowered": 50, "diff_pan": 3}
    assert all(not p["grouped"] for k in ("weak", "shared_contact", "spec_lowered") for p in lists[k])
    assert lists["weak"][0]["a"] == 40
    assert totals == {"shared_contact": 60, "weak": 100, "spec_lowered": 70, "diff_pan": 3}
    assert counts == {"shared_contact": 60, "shared_contact_outside": 60, "weak": 120, "weak_outside": 100,
                      "spec_lowered": 70, "spec_lowered_outside": 70, "pan_veto": 3}


def test_pair_lists_are_complete_for_a_tier_that_is_switched_on():
    got = run(LIST_PAIRS + "return [D.pairLists(graded, together, { weak: true }), D.pairLists(graded, together, { shared: true })];")
    weak_on, shared_on = got
    assert len(weak_on["lists"]["weak"]) == 120 and weak_on["totals"]["weak"] == 120
    assert len(weak_on["lists"]["shared_contact"]) == 50
    assert len(shared_on["lists"]["shared_contact"]) == 60 and shared_on["totals"]["shared_contact"] == 60
    assert len(shared_on["lists"]["weak"]) == 50
    assert weak_on["counts"] == shared_on["counts"]
