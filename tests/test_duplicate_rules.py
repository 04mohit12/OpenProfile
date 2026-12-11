"""Duplicate-candidate rules (frontend/static/duplicate-rules.js), run with Node.js.

All values are synthetic and written here. Nothing comes from real files.
"""
import json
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


def test_how_matches_are_graded_table():
    rows = run("return D.thresholdRows();")
    assert [r["value"] for r in rows] == [
        "0.92 or more", "0.85 or more", "below 0.85", "0.85 or more", "10 rows", "100 rows",
        "20 rows", "2 to 50 rows", "off", "off", "90%",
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
    assert (s["split_groups"], s["split_rows"], s["large_linked"]) == (0, 0, 0)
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
    assert (s["split_groups"], s["split_rows"], s["large_linked"]) == (2, 50, 0)
    assert s["groups"] == 10 and all(len(g["rows"]) == 5 and g["grade"] == "strong" for g in got["groups"])
    assert got["messages"] == [
        "2 large groups split into parts of up to 20 (50 rows). "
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


def test_group_cap_follows_its_constant():
    e, _ = cliques_chained(1, 3, 5)
    assert groups(e, thresholds={"group_cap": {"rows": 10}})["summary"]["split_groups"] == 1


# ---------------------------------------------------------------- file hygiene

def test_rules_file_is_ascii_and_crlf():
    data = RULES.read_bytes()
    data.decode("ascii")
    assert data.count(b"\r\n") == data.count(b"\n") == data.count(b"\r")
