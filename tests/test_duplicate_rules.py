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
        "0.92 or more", "0.85 or more", "below 0.85", "10 rows", "100 rows",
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
    assert values[6] == "2 to 49 rows"
    assert values[7] == "on"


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
    assert apply("normSpec", ["Obstetrics & Gynaecology", " cardiology ", None, "--"]) \
        == ["OBSTETRICS GYNAECOLOGY", "CARDIOLOGY", "", ""]


def test_id_placeholders_are_empty():
    assert apply("normId", ["", " NULL ", "na", "N/A", "0", "-", None, " F1001 ", "00"]) \
        == [None, None, None, None, None, None, None, "F1001", "00"]


# ---------------------------------------------------------------- file hygiene

def test_rules_file_is_ascii_and_crlf():
    data = RULES.read_bytes()
    data.decode("ascii")
    assert data.count(b"\r\n") == data.count(b"\n") == data.count(b"\r")
