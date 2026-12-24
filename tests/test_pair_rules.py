"""Sample Pair Manager, step 2: how two values of a pair are compared.

Every row of section 4 of docs/design-pair-review.md is a case here: the results,
each placeholder, each kind of word pairing, and each title, tag, relation,
variant and optional word. Every case also runs with the members swapped.
All cases go through Node in one call. All names and numbers are made up.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "frontend" / "static" / "pair-rules.js"
READER = ROOT / "frontend" / "static" / "pair-file.js"
FIXTURES = ROOT / "tests" / "fixtures"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

TITLES = ["MR", "MRS", "MS", "SMT", "SHRI", "SH", "KUMARI", "DR"]
TAGS = ["STAFF", "STF", "HUF", "CODE"]
RELATIONS = ["S/O", "D/O", "W/O", "H/O", "C/O"]
JOINT = {"titles": ["MRS", "MR", "SMT"], "relations": ["W/O", "H/O"], "joiners": ["AND", "&"], "alone": ["JT"],
         "note": "Apply False Positive Filter in MDM"}
VARIANTS = [["MOHD", "MD", "MOHAMMAD", "MOHAMMED", "MUHAMMAD"], ["GH", "GHULAM"], ["SK", "SHAIKH", "SHEIKH"],
            ["BHAT", "BHATT", "BUTT"], ["KR", "KUMAR"]]
OPTIONAL = ["DEVI", "KUMARI"]
PLACEHOLDERS = {
    "name": ["NA", "UNKNOWN", "TEST"],
    "dob": ["1900-01-01", "1901-01-01", "1970-01-01", "9999-12-31"], "postal": ["000000", "999999", "111111"],
    "gender": ["0", "U", "UNKNOWN", "NA"], "phone": ["0000000000", "9999999999", "1234567890", "0123456789", "123456789", "9876543210"],
    "aadhaar": ["123456789012"], "pan": ["ABCDE1234F"], "passport": [], "licence": [], "voter": [], "email": ["ABC@ABC.COM"],
    "any": ["NA", "N/A", "NULL", "NONE", "UNKNOWN", "-", "."],
}
EMAIL_NAMES = ["NA", "TEST", "NOEMAIL"]
EMAIL_DOMAINS = ["EXAMPLE.COM", "EXAMPLE.ORG", "EXAMPLE.NET", "EXAMPLE.IN"]
REAL = {"dob": "1988-04-12", "postal": "500001", "gender": "F", "phone": "9876501234", "name": "ASHA RAO",
        "pan": "ABCDP1234F", "passport": "K1234567", "aadhaar": "999941057058", "licence": "MH1220110012345", "voter": "ABX1234567",
        "email": "a@post.invalid", "address": "12 LAKE ROAD", "place": "PUNE", "other": "X"}


def node(body: str, *args):
    """Runs `body` with R = the rules, F = the reader and args = the arguments."""
    script = """
const fs = require("fs"), R = require(process.argv[1]), F = require(process.argv[2]);
const args = JSON.parse(fs.readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify((() => { BODY })()));
""".replace("BODY", body)
    done = subprocess.run([NODE, "-e", script, str(MODULE), str(READER)], input=json.dumps(args).encode(), capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")[-1500:]
    return json.loads(done.stdout)


# (role, member 1, member 2, result, note or None when the note does not matter)
CASES = [
    # exact match
    ("name", "ASHA RAO", "asha  rao ", "exact", ""),
    ("name", "RAVI NAIR STAFF", "RAVI NAIR STAFF", "exact", ""),
    ("name", "RAVI NAIR S/O MOHAN", "RAVI NAIR S/O MOHAN", "exact", ""),
    ("pan", "ABCDP1234F", "abcdp1234f", "exact", ""),
    ("passport", "K1234567", "K1234567", "exact", ""),
    ("dob", "1988-04-12", "1988-04-12", "exact", ""),
    ("aadhaar", "999941057058", "9999 4105 7058", "exact", ""),
    ("licence", "MH1220110012345", "mh-12 2011 0012345", "exact", ""),
    ("voter", "ABX1234567", "abx1234567", "exact", ""),
    ("phone", "9876501234", "9876501234", "exact", ""),
    ("phone", 9876501234, "9876501234", "exact", ""),
    ("postal", "500001", 500001, "exact", ""),
    ("email", "A@post.invalid", "a@post.invalid", "exact", ""),
    ("address", "12 LAKE ROAD", "12 Lake Road", "exact", ""),
    ("other", "X", "X", "exact", ""),
    # similar
    ("phone", "+91 98765 01234", "9876501234", "similar", "same last 10 digits"),
    ("phone", "09876501234", "9876501234", "similar", "same last 10 digits"),
    ("dob", "1988-04-12", "1988-12-04", "similar", "day and month swapped"),
    ("dob", "1988-04-12", "1988-04-12 00:00:00", "similar", "same date, written differently"),
    ("dob", "1988-04-12", "12/04/1988", "similar", "same date, written differently"),
    ("dob", "1988-04-12", "19880412", "similar", "same date, written differently"),
    ("address", "12 LAKE ROAD NORTH END", "12 LAKE ROAD", "similar", "3 words shared"),        # 3 of 5 = 60%
    # conflict
    ("pan", "ABCDP1234F", "ABCDP1235F", "conflict", None),
    ("passport", "K1234567", "K1234568", "conflict", None),
    ("dob", "1988-04-12", "1988-04-13", "conflict", None),
    ("dob", "1988-04-12", "1989-12-04", "conflict", None),
    ("gender", "M", "F", "conflict", None),
    ("aadhaar", "999941057058", "999971658847", "conflict", "both valid"),
    ("licence", "MH1220110012345", "MH1220110012346", "conflict", "both valid"),
    ("voter", "ABX1234567", "ABX1234568", "conflict", "both valid"),
    # different, not a conflict
    ("name", "ASHA RAO", "MEENA PILLAI", "different", "different first name"),
    ("name", "ASHA RAO", "ASHA PILLAI", "different", "different name"),
    ("phone", "9876501234", "9876501235", "different", None),
    ("email", "a@post.invalid", "b@post.invalid", "different", None),
    ("address", "12 LAKE ROAD", "98 HILL STREET", "different", None),
    ("address", "12 LAKE ROAD NORTH", "12 LAKE STREET SOUTH", "different", None),                # 2 of 4 = 50%
    ("postal", "500001", "500002", "different", None),
    ("place", "PUNE", "MUMBAI", "different", None),
    # not evidence
    ("gender", "F", "f", "none", "the same, but not an identifier"),
    ("gender", "M", "Male", "none", "the same, but not an identifier"),
    ("gender", "FEMALE", "M", "conflict", None),
    ("aadhaar", "999941057058", "999941057059", "none", "not a valid Aadhaar"),                  # one digit wrong
    ("aadhaar", "999941057059", "999941057059", "none", "not a valid Aadhaar"),                  # equal, but invalid
    ("aadhaar", "99994105705", "999941057058", "none", "not a valid Aadhaar"),
    ("aadhaar", "199941057051", "199941057051", "none", "not a valid Aadhaar"),                  # never starts with 0 or 1
    ("licence", "MH12", "MH12", "exact", ""),                                                    # any form counts
    ("licence", "dl-12/1995 7788", "DL1219957788", "exact", ""),
    ("licence", 445566, "445566", "exact", ""),
    ("licence", "MH12", "MH1220110012345", "conflict", "both valid"),
    ("licence", "- -", "- -", "none", "placeholder"),                                            # no letter or digit
    ("licence", "N.A.", "N.A.", "none", "placeholder"),
    ("licence", "N-A", "MH1220110012345", "none", "placeholder in member 1"),
    ("licence", "0", "0", "none", "placeholder"),
    ("licence", "MH-00 0000", "MH-00 0000", "none", "placeholder"),
    ("pan", "abcde 1234 f", "ABCDE1234F", "none", "placeholder"),
    ("pan", "ABCDE1234F", "ABCPK1234L", "none", "placeholder in member 1"),
    ("phone", "+91 98765 43210", "9876543210", "none", "placeholder"),
    ("phone", "9812345670", "09876543210", "none", "placeholder in member 2"),
    ("voter", "1234567", "1234567", "none", "not a valid voter ID"),
    ("name", "", "", "none", "both blank"),
    ("name", "ASHA", None, "none", "only member 1 has it"),
    ("name", "  ", "ASHA", "none", "only member 2 has it"),
    ("pan", "ABCDP1234", "ABCDP1234", "none", "not a valid PAN"),
    ("pan", "ABCDP1234F", "ABCDP12345", "none", "not a valid PAN"),
    ("passport", "1234567", "K1234567", "none", "not a valid passport"),
    ("phone", "5876", "9876501234", "none", "placeholder in member 1"),                          # fewer than 10 digits
    ("phone", "12345", "12345", "none", "placeholder"),
    ("phone", "+91 88888 88888", "8888888888", "none", "placeholder"),                           # one digit repeated
    ("phone", "919999999999", "9876501234", "none", "placeholder in member 1"),
    ("phone", "9999999998", "9999999998", "exact", ""),
    ("phone", "LANDLINE", "LANDLINE", "none", "not a valid mobile"),
    ("aadhaar", "2222 2222 2222", "999941057058", "none", "placeholder in member 1"),
    ("aadhaar", "000000000000", "000000000000", "none", "placeholder"),
    ("pan", "AAAAA0000A", "AAAAA0000A", "none", "placeholder"),
    ("pan", "xxxxx9999x", "ABCDP1234F", "none", "placeholder in member 1"),                      # all letters the same
    ("pan", "ABCPK0000L", "ABCDP1234F", "none", "placeholder in member 1"),                      # numbers start at 0001
    ("pan", "AAAPA1234A", "AAAPA1234A", "exact", ""),
    ("passport", "K0000000", "K0000000", "none", "placeholder"),
    ("voter", "ABX0000000", "ABX0000000", "none", "placeholder"),
    ("licence", "MH0000000000000", "MH1220110012345", "none", "placeholder in member 1"),
    ("email", "na@post.invalid", "NA@post.invalid", "none", "placeholder"),
    ("email", "Test@post.invalid", "a@post.invalid", "none", "placeholder in member 1"),
    ("email", "noemail@post.invalid", "a@post.invalid", "none", "placeholder in member 1"),
    ("email", "ravi@example.com", "ravi@example.com", "none", "placeholder"),
    ("email", "ravi@mail.example.org", "ravi@mail.example.org", "none", "placeholder"),
    ("email", "nathan@post.invalid", "nathan@post.invalid", "exact", ""),                        # starts with NA, but is a name
    ("email", "ravi", "ravi", "none", "not a valid email"),
    ("email", "ravi@post", "a@post.invalid", "none", "not a valid email"),
    ("name", "Test Test", "ASHA RAO", "none", "placeholder in member 1"),
    ("name", "NA UNKNOWN", "NA", "none", "placeholder"),
    ("name", "TEST NAIR", "TEST NAIR", "exact", ""),                                             # one real word is enough
    ("dob", "01-01-1900", "01/01/1970", "none", "placeholder"),
    ("dob", "1-Jan-1970", "1970-01-01 00:00:00", "none", None),
    ("phone", "5876543210", "5876543210", "none", "not a valid mobile"),
    ("dob", "1988-02-31", "1988-02-31", "none", "not a valid date"),
    ("dob", "SOON", "1988-04-12", "none", "not a valid date"),
    ("dob", "1900-01-01 00:00:00", "1988-04-12", "none", "placeholder in member 1"),
    ("dob", "01/01/1900", "1988-04-12", "none", "placeholder in member 1"),
    ("postal", 0, "500001", "none", "placeholder in member 1"),                                  # 000000 stored as a number
    ("gender", 0, 0, "none", "placeholder"),
    ("phone", "+91 9999999999", "9999999999", "none", "placeholder"),
    ("name", "SMT", "SMT ASHA", "none", "no name words"),
    ("name", "S/O MOHAN", "S/O RAVI", "none", "no name words"),
]
# names: member 1, member 2, result, note
NAMES = [
    ("RAVI KUMAR NAIR", "NAIR RAVI KUMAR", "similar", "word order differs"),
    ("RAVI SURESH", "RAVI SURESHA", "similar", "similar spelling"),
    ("RAVI RAJU", "RAVI RAJA", "different", "different name"),                                   # short words must be equal
    ("R K NAIR", "RAVI KRISHNA NAIR", "similar", "initials match"),
    ("R NAIR", "RAVI NAIR", "similar", "initials match"),
    ("R", "RAVI", "different", "different name"),                                                # one initial is too little
    ("RAVI NAIR", "RAVI KRISHNA NAIR", "similar", "one name is shorter"),
    ("RAVI", "RAVI NAIR", "different", "different name"),
    # initials written together
    ("RK NAIR", "RAVI KUMAR NAIR", "similar", "initials match"),
    ("RK NAIR", "RAVI K NAIR", "similar", "initials match"),
    ("RK NAIR", "R K NAIR", "similar", "initials match"),                                        # not exact: written differently
    ("RKM NAIR", "RAVI KUMAR MOHAN NAIR", "similar", "initials match"),
    ("R KM NAIR", "RAVI KUMAR MOHAN NAIR", "similar", "initials match"),
    ("RK NAIR", "RAVI MOHAN KUMAR NAIR", "similar", "initials match, one name is shorter"),
    ("SK NAIR", "SURESH KUMAR NAIR", "similar", "initials match"),                               # SK is also a short form of SHAIKH
    ("SK NAIR", "SHAIKH KARIM NAIR", "similar", "spelling variant, one name is shorter"),        # here it is that short form
    ("RK NAIR", "RK NAIR", "exact", ""),
    ("RK NAIR", "NAIR RK", "similar", "word order differs"),
    ("RK NAIR", "KUMAR RAVI NAIR", "different", "different name"),                               # another order
    ("RK NAIR", "RAVI NAIR", "different", "different name"),                                     # K has no name to fit
    ("RKS NAIR", "RAVI KUMAR NAIR", "different", "different name"),                              # S has no name to fit
    ("RK NAIR", "RAVI KUMAR RAO", "different", "different name"),                                # another surname
    ("RK NAIR", "RS KUMAR NAIR", "different", "different name"),                                 # R does not stand for RS
    ("RK NAIR", "MEENA NAIR", "different", "different name"),                                    # does not fit, but proves nothing
    ("MD NAIR", "RAVI NAIR", "different", "different name"),
    ("MEENA RK NAIR", "RAVI KUMAR NAIR", "different", "different first name"),                   # MEENA is a full name
    ("RAM NAIR", "RAVI NAIR", "different", "different first name"),                              # RAM is a real name
    ("RAM NAIR", "RAVI ANIL MOHAN NAIR", "different", "different first name"),
    ("OM NAIR", "ONKAR MOHAN NAIR", "different", "different first name"),
    ("RAO ASHA", "MEENA PILLAI", "different", "different first name"),                           # a short surname in front
    ("MOHD", "MOHAMMED", "similar", "spelling variant"),
    ("MOHD SURESH K", "MOHAMMED SURESHA KHAN", "similar", "spelling variant, initials match"),
    ("RAVI NAIR STAFF", "NAIR RAVI", "similar", "word order differs; STAFF left out"),
    ("RAVI NAIR STAFF", "RAVI NAIR STF", "similar", "STAFF, STF left out"),
    ("RAVI NAIR CODE 1234", "RAVI NAIR", "similar", "CODE 1234 left out"),
    ("RAVI NAIR CODE", "RAVI NAIR", "similar", "CODE left out"),
    ("RAVI NAIR 1234", "RAVI NAIR", "similar", "one name is shorter"),                           # a number alone is a word
    ("MR. RAVI NAIR", "RAVI NAIR", "exact", ""),
    ("RAVI NAIR S/O MOHAN", "RAVI NAIR S/O SURESH", "similar", "S/O part left out"),
    ("RAVI NAIR S/O MOHAN D/O X", "RAVI NAIR", "similar", "S/O part left out"),
    ("RAVI NAIR S / O MOHAN", "RAVI NAIR", "similar", "S/O part left out"),
    ("RAVI NAIR S/O. MOHAN", "RAVI NAIR", "similar", "S/O part left out"),
    ("RAVI NAIR S/OMOHAN", "RAVI NAIR", "similar", "S/O part left out"),                         # no space after it
    ("RAVI STAFF S/O MOHAN HUF", "RAVI", "similar", "STAFF, S/O part left out"),
    ("DEVI PRASAD", "PRASAD", "different", None),                                                # a first name, not optional
    ("ANITA DEVI", "ANITA SHARMA", "different", "different name"),
    ("ANITA DEVI", "ANITA DEVI SHARMA", "different", "different name"),                           # an optional word is not a second shared name
    ("ANITA DEVI", "ANITA KUMARI", "similar", "DEVI, KUMARI optional"),
    ("ANITA DEVI SHARMA", "ANITA SHARMA", "similar", "DEVI optional"),
    ("ANITA DEVI", "DEVI ANITA", "similar", "word order differs"),
    ("ANITA DEVI", "SUNITA DEVI", "different", "different first name"),
    ("KUMARI ANITA", "ANITA", "exact", ""),                                                      # a title at the front
    ("SMT KUMARI ANITA", "ANITA", "exact", ""),
    ("KUMARI", "KUMARI", "exact", ""),                                                           # nothing else to go by
    ("ANITA KUMARI", "ANITA KUMAR", "different", "different name"),                              # not a misspelling
    ("\u0906\u0936\u093e \u0930\u093e\u0935", "\u0906\u0936\u093e \u0930\u093e\u0935", "exact", ""),
    ("\u0906\u0936\u093e \u0930\u093e\u0935", "\u0930\u093e\u0935 \u0906\u0936\u093e", "similar", "word order differs"),
]
CASES += [("name", *c) for c in NAMES]
# Two words, their Jaro-Winkler similarity (X read as KSH), and whether they count as the same name.
SIMILAR_WORDS = [
    # at or above 0.90
    ("LAXMI", "LAKSHMI", 1.0, True), ("LAXMAN", "LAKSHMAN", 1.0, True), ("DIXIT", "DIKSHIT", 1.0, True),
    ("SRINIVAS", "SHRINIVAS", 0.967, True), ("PRASAD", "PRASHAD", 0.971, True), ("SURESH", "SURESHA", 0.971, True),
    ("SANTOSH", "SANTHOSH", 0.932, True), ("RAJKUMAR", "RAJKUMARI", 0.978, True), ("PRAVIN", "PRAVEEN", 0.910, True),
    ("SUBHASH", "SUBASH", 0.908, True), ("MAHESHA", "MAHESH", 0.971, True), ("PRIYANKA", "PRIYANCA", 0.950, True),
    ("KAVITA", "KAVITHA", 0.971, True),
    # just below 0.90
    ("SUNIL", "SUNITA", 0.893, False), ("VIJAY", "VINAY", 0.893, False), ("PRASAD", "PRASANNA", 0.892, False),
    ("KAVITA", "SAVITA", 0.889, False), ("RAJENDRA", "RAVINDRA", 0.867, False), ("SURESH", "RAMESH", 0.778, False),
    ("MEENA", "SURESH", 0.456, False),
    # under 5 letters: must be equal, whatever the similarity
    ("RAM", "RAJ", 0.822, False), ("RAJU", "RAJA", 0.883, False), ("AMIT", "ANIT", 0.850, False),
    ("RAJ", "RAJA", 0.942, False), ("AMIT", "AMITA", 0.960, False), ("RAMA", "RAMAN", 0.960, False),
    ("HARI", "HARISH", 0.933, False), ("SHYAM", "SHAM", 0.947, False),
]
CASES += [("name", f"{a} NAIR", f"{b} NAIR", "similar" if same else "different", "similar spelling" if same else "different first name")
          for a, b, _, same in SIMILAR_WORDS]
# The list of 2026-12-23: real names that look alike. Listed words are different, whatever their similarity.
KNOWN_DIFFERENT = [
    ["RAMESH", "RAJESH", "RAKESH", "MAHESH", "NARESH", "SURESH", "DINESH", "MUKESH", "RITESH", "HITESH"],
    ["SUNIL", "SUSHIL"], ["ANITA", "ANIKA", "ANKITA"], ["SUDESH", "SURESH"], ["VINOD", "VIJAY"], ["PRIYA", "PRIYANKA"],
]
# Short words that are real names, so never initials. The first seven are the user's, the rest were added.
SHORT_NAMES = ["OM", "JAI", "RAM", "RAJ", "ANU", "SAI", "DEV",
               "ADI", "ALI", "AVI", "BAL", "EVA", "GUL", "HEM", "IRA", "JAY", "JOY", "LAL", "PAL", "RIA", "ROY", "RUP", "SAM", "TEJ", "UMA", "VED", "VIR", "ZIA",
               "DAS", "DEY", "JHA", "RAO", "SEN"]
LISTED_PAIRS = [(a, b) for row in KNOWN_DIFFERENT for i, a in enumerate(row) for b in row[i + 1:]]
CASES += [("name", f"{a} NAIR", f"{b} NAIR", "different", "different first name") for a, b in LISTED_PAIRS]
CASES += [("name", f"RAVI {a}", f"RAVI {b}", "different", "different name") for a, b in LISTED_PAIRS]      # as a last name too
CASES += [("name", f"{a} NAIR", f"{a} NAIR", "exact", "") for a in sorted({w for row in KNOWN_DIFFERENT for w in row})]
CASES += [("name", f"{t} RAVI NAIR", "RAVI NAIR", "exact", "") for t in TITLES]
CASES += [("name", f"RAVI NAIR {t}", "RAVI NAIR", "similar", f"{t} left out") for t in TAGS]
CASES += [("name", f"RAVI NAIR {r} MOHAN LAL", "RAVI NAIR", "similar", f"{r} part left out") for r in RELATIONS]
CASES += [("name", f"ANITA {w}", "ANITA", "similar", f"{w} optional") for w in OPTIONAL]
CASES += [("name", f"RAVI {a} NAIR", f"RAVI {b} NAIR", "similar", "spelling variant")
          for row in VARIANTS for i, a in enumerate(row) for b in row[i + 1:]]
CASES += [("name", f"RAVI {row[0]} NAIR", f"RAVI {other[0]} NAIR", "different", "different name")
          for i, row in enumerate(VARIANTS) for other in VARIANTS[i + 1:]]
for kind, values in PLACEHOLDERS.items():
    for value in values:
        for role in (REAL if kind == "any" else [kind]):
            CASES += [(role, value, REAL[role], "none", "placeholder in member 1"), (role, value, value, "none", "placeholder")]
# A value without a letter or a digit is blank, in every field.
CASES += [(role, value, REAL[role], "none", "placeholder in member 1") for role in REAL for value in (",", "--", "/ /", "*", "( )", "\u2013")]
CASES += [(role, value, value, "none", "placeholder") for role in REAL for value in (",", "--", "***")]
IDS = [f"{i}-{c[0]}-{c[1]}-{c[2]}".encode("ascii", "replace").decode() for i, c in enumerate(CASES)]


@pytest.fixture(scope="module")
def results():
    return node("return args[0].map(([role, x, y]) => [R.compareValues(role, x, y), R.compareValues(role, y, x)]);",
                [c[:3] for c in CASES])


@pytest.mark.parametrize("i", range(len(CASES)), ids=IDS)
def test_compare(results, i):
    _, _, _, state, note = CASES[i]
    got, swapped = results[i]
    assert got["state"] == swapped["state"] == state
    if note is not None:
        assert got["note"] == note
    numbers = {"member 1": "member 2", "member 2": "member 1"}
    for old, new in numbers.items():
        if old in got["note"]:
            assert swapped["note"] == got["note"].replace(old, new)
            return
    words = lambda text: sorted(re.sub(" left out| optional|[;,]", "", text).split())
    assert words(swapped["note"]) == words(got["note"])          # the words can come in another order


def test_the_lists_are_named_constants_with_the_agreed_values():
    got = node("return [R.NAME_RULES, R.PLACEHOLDERS, R.PLACEHOLDER_EMAILS, R.PLACEHOLDER_SHAPES.map((s) => [s.role, s.text]), R.JOINT_NAMES];")
    surnames, others = got[4].pop("surnames"), got[4].pop("others")
    assert got[4] == JOINT
    assert {"SHARMA", "SHAH", "KHAN", "BHAT", "NAIR"} <= set(surnames) and {"KUMAR", "SINGH", "DEVI"} <= set(others)
    assert not set(surnames) & set(others) and all(w == w.upper() for w in surnames + others)
    # A word of these lists would hide a second person.
    assert not {"RAVI", "MEENA", "SALMA", "ASHA"} & set(surnames + others)
    assert got[0] == {"titles": TITLES, "tags": TAGS, "numbered": ["CODE"], "relations": RELATIONS, "variants": VARIANTS, "optional": OPTIONAL, "phrases": []}
    assert got[1] == PLACEHOLDERS
    assert got[2] == {"names": EMAIL_NAMES, "domains": EMAIL_DOMAINS}
    assert got[3] == [["phone", "one digit repeated"], ["phone", "fewer than 10 digits"], ["aadhaar", "one digit repeated"],
                      ["pan", "all letters the same"], ["pan", "digits 0000"], ["passport", "only zeros"], ["licence", "only zeros"], ["voter", "only zeros"]]


def test_word_similarity_is_jaro_winkler():
    rows, limits = node("return [args[0].map(([a, b]) => [R.wordSimilarity(a, b), R.wordSimilarity(b, a)]), R.SIMILAR_WORDS];", SIMILAR_WORDS)
    assert limits == {"atLeast": 0.90, "minLetters": 5}
    for (a, b, value, same), (one, two) in zip(SIMILAR_WORDS, rows):
        assert one == two == pytest.approx(value, abs=0.0006), (a, b)
        assert same == (one >= 0.90 and min(len(a), len(b)) >= 5), (a, b)


def test_jaro_winkler_gives_the_published_values():
    got = node("return args[0].map(([a, b]) => R.wordSimilarity(a, b));",
               [["MARTHA", "MARHTA"], ["DWAYNE", "DUANE"], ["JONES", "JOHNSON"], ["ABC", "ABC"], ["ABC", "DEF"]])
    assert got == pytest.approx([0.9611, 0.84, 0.8324, 1, 0], abs=0.0001)


def test_the_limits_are_named_constants_that_can_be_changed():
    got = node("""
const first = (a, b) => R.compareValues("name", a + " NAIR", b + " NAIR").note, before = [first("SUNIL", "SUNITA"), first("RAJ", "RAJA")];
R.SIMILAR_WORDS.atLeast = 0.85; R.SIMILAR_WORDS.minLetters = 3;
return [...before, first("SUNIL", "SUNITA"), first("RAJ", "RAJA")];
""")
    assert got == ["different first name"] * 2 + ["similar spelling"] * 2


def test_the_known_different_names_are_a_named_list():
    assert node("return R.KNOWN_DIFFERENT_NAMES;") == KNOWN_DIFFERENT


def test_the_list_overrides_a_similarity_above_the_limit():
    """These reach 0.90 on their own, so without the list they would be similar."""
    pairs = [["RAMESH", "RAJESH"], ["SURESH", "SUDESH"], ["ANITA", "ANIKA"], ["ANITA", "ANKITA"], ["PRIYA", "PRIYANKA"]]
    got = node("""
const look = () => args[0].map(([a, b]) => R.compareValues("name", a + " NAIR", b + " NAIR").note);
const over = args[0].map(([a, b]) => R.wordSimilarity(a, b) >= R.SIMILAR_WORDS.atLeast), listed = look();
R.KNOWN_DIFFERENT_NAMES.length = 0;
return [over, listed, look()];
""", pairs)
    assert got == [[True] * 5, ["different first name"] * 5, ["similar spelling"] * 5]


def test_a_name_can_be_added_to_the_known_different_names():
    got = node("""
const look = () => ["PRAVINA", "PRAVIN"].map((w) => R.compareValues("name", "PRAVEEN RAO", w + " RAO").note), before = look();
R.KNOWN_DIFFERENT_NAMES.push(["PRAVEEN", "PRAVIN"]);
return [before, look()];
""")
    assert got[0][1] == "similar spelling" and got[1][1] == "different first name"
    assert got[0][0] == got[1][0]                                  # only the words that were added


def test_no_two_words_are_both_variants_and_known_different():
    assert node("""
return R.KNOWN_DIFFERENT_NAMES.flatMap((row) => R.NAME_RULES.variants.filter((v) => row.filter((w) => v.includes(w)).length > 1));
""") == []


def test_the_short_real_names_are_a_named_list():
    listed = node("return R.SHORT_REAL_NAMES;")
    assert listed == SHORT_NAMES and len(set(listed)) == len(listed)
    assert all(w.isalpha() and w.isupper() and len(w) in (2, 3) for w in listed)        # longer words are never split


def test_a_name_can_be_added_to_and_taken_from_the_short_real_names():
    got = node("""
const look = (a, b) => { const c = R.compareValues("name", a, b); return [c.note, R.compatibleNames(a, b)]; };
const all = () => [look("RIN NAIR", "RAVI NAIR"), look("RIN NAIR", "RAVI INDRA NAND NAIR"), look("RAM NAIR", "RAVI ANIL MOHAN NAIR")], before = all();
R.SHORT_REAL_NAMES.push("RIN"); R.SHORT_REAL_NAMES.splice(R.SHORT_REAL_NAMES.indexOf("RAM"), 1);
return [before, all()];
""")
    initials, none = ["initials match", "initials"], ["different first name", ""]
    assert got == [[["different name", ""], initials, none], [none, none, initials]]


def test_no_listed_short_name_is_ever_split():
    """The other name has a word for each letter, so only the list keeps the word whole."""
    got = node("""
const other = (w) => w.split("").map((c) => c + "ZZZZ").join(" ") + " NAIR", look = (w) => R.compatibleNames(w + " NAIR", other(w));
const listed = R.SHORT_REAL_NAMES.map(look); R.SHORT_REAL_NAMES.length = 0;
return [listed, args[0].map(look)];
""", SHORT_NAMES)
    assert got == [[""] * len(SHORT_NAMES), ["initials"] * len(SHORT_NAMES)]


def test_a_listed_name_still_fits_its_own_misspelling_and_initial():
    got = node("""
return [["RAJESH", "RAJESHA"], ["SURESH", "SURESHH"], ["RAMESH", "R"], ["ANITA", "ANITHA"]]
  .map(([a, b]) => R.compareValues("name", a + " KUMAR NAIR", b + " KUMAR NAIR").note);
""")
    assert got == ["similar spelling", "similar spelling", "initials match", "similar spelling"]


def test_the_most_similar_word_is_paired_first():
    got = node("return R.compareValues('name', args[0], args[1]).align;", "RAMESH SURESH", "RAJESH RAMESHA SURESHA")
    assert ["RAMESH", "RAMESHA", "spelling"] in got and ["SURESH", "SURESHA", "spelling"] in got


def test_the_lists_can_be_edited_in_one_place():
    got = node("""
const before = R.compareValues("name", "SONU RAO", "SONIYA RAO").state;
R.NAME_RULES.variants.push(["SONU", "SONIYA"]);
R.NAME_RULES.titles.push("PROF");
return [before, R.compareValues("name", "SONU RAO", "SONIYA RAO").state, R.compareValues("name", "PROF RAVI NAIR", "RAVI NAIR").state];
""")
    assert got == ["different", "similar", "exact"]


@pytest.mark.parametrize("x, y, huf, fits, first", [
    ("RAVI NAIR HUF", "RAVI NAIR", True, True, False),
    ("RAVI NAIR HUF", "RAVI NAIR HUF", False, True, False),
    ("RAVI NAIR HUF", "NAIR RAVI HUF", False, True, False),
    ("ASHA RAO", "MEENA RAO", False, False, True),
    ("ASHA RAO", "ASHA NAIR", False, False, False),
    ("RAO ASHA", "ASHA NAIR", False, False, False),
    ("RK NAIR", "RAVI KUMAR NAIR", False, True, False),
    ("RK NAIR", "MEENA NAIR", False, False, False),
    ("RAM NAIR", "MEENA NAIR", False, False, True),
])
def test_name_facts_used_by_the_suggestions(x, y, huf, fits, first):
    for a, b in ((x, y), (y, x)):
        got = node("return R.compareValues('name', args[0], args[1]);", a, b)
        assert (got["huf"], got["fits"], got["firstDiffers"]) == (huf, fits, first)


def test_pairings_say_which_word_went_with_which():
    got = node("return R.compareValues('name', args[0], args[1]).align;", "MOHD R SURESH DEVI NAIR", "MOHAMMED RAVI SURESHA")
    assert got == [["MOHD", "MOHAMMED", "variant"], ["R", "RAVI", "initial"], ["SURESH", "SURESHA", "spelling"],
                   ["DEVI", "", "optional"], ["NAIR", "", "only"]]


def test_random_names_give_the_same_result_with_the_members_swapped():
    got = node("""
const words = ["R", "K", "RAVI", "KUMAR", "KR", "KUMARI", "DEVI", "MOHD", "MD", "SURESH", "SURESHA", "SURASH", "RAMESH", "RAJESH", "SUDESH", "RAMESHA", "LAXMI", "LAKSHMI", "S", "STAFF", "HUF", "SMT", "S/O", "BHAT", "BUTT", "RK", "SK", "RKS", "RAM"];
let seed = 7; const next = (n) => (seed = (seed * 48271) % 2147483647) % n;
const name = () => Array.from({ length: 1 + next(5) }, () => words[next(words.length)]).join(" ");
const bad = [], states = {};
for (let i = 0; i < 40000; i++) {
  const x = name(), y = name(), a = R.compareValues("name", x, y), b = R.compareValues("name", y, x);
  states[a.state] = (states[a.state] || 0) + 1;
  const pairs = (r, s) => (r.align || []).map((p) => [p[s], p[1 - s], p[2]].join(">")).sort().join();
  if (a.state !== b.state || a.fits !== b.fits || a.huf !== b.huf || R.compatibleNames(x, y) !== R.compatibleNames(y, x) || !!a.firstDiffers !== !!b.firstDiffers || pairs(a, 0) !== pairs(b, 1)) bad.push([x, y]);
}
return [bad.slice(0, 5), states];
""")
    assert got[0] == []
    assert set(got[1]) == {"exact", "similar", "different", "none"}


@pytest.mark.parametrize("column, role", [
    ("XYZNAME|theFirst", "name"), ("PAN|numValue", "pan"), ("PASSPORT|numValue", "passport"), ("DOB|dayText", "dob"),
    ("GENDER|oneText", "gender"), ("XYZPHONE|telValue", "phone"), ("EMAIL|address", "email"), ("XYZADDRESS|postalcode", "postal"),
    ("XYZADDRESS|address1", "address"), ("XYZADDRESS|city", "place"), ("XYZADDRESS|district", "place"),
    ("XYZADDRESS|subdistrict", "place"), ("XYZADDRESS|cityName", "place"), ("SOMETHING|else", "other"), ("COMPANY|numValue", "other"),
    ("AADHAAR|numValue", "aadhaar"), ("KYC|aadharNo", "aadhaar"), ("KYC|ADHAR", "aadhaar"), ("UID|numValue", "aadhaar"), ("FLUID|level", "other"),
    ("DRIVINGLICENSE|numValue", "licence"), ("KYC|drivingLicence", "licence"), ("KYC|DL_NO", "licence"), ("DL|numValue", "licence"), ("DRIVINGLICENSE|numIssuer", "other"), ("DRIVINGLICENSE|expiryDate", "other"), ("DRIVINGLICENSE|numType", "other"), ("HANDLE|dlx", "other"),
    ("VOTER|numValue", "voter"), ("KYC|voterId", "voter"), ("EPIC|numValue", "voter"), ("VOTERID|voterName", "name"),
    ("KYC|numValue", "kyc"), ("XYZKYC|value", "kyc"), ("KYC|PAN", "pan"), ("KYC|passportNo", "passport"),
])
def test_role_comes_from_the_column_name(column, role):
    assert node("return R.roleOf(R.fieldsOf([args[0]])[0]);", column) == role


def verhoeff_digit(text):
    """The check digit, worked out from the dihedral group instead of the usual tables."""
    def times(a, b):
        if a < 5:
            return (a + b) % 5 + (0 if b < 5 else 5) if b < 5 else (a + b - 5) % 5 + 5
        return (a - b) % 5 + 5 if b < 5 else (a - b) % 5
    turn, check = [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], 0
    for place, digit in enumerate(reversed(text), 1):
        value = int(digit)
        for _ in range(place):
            value = turn[value]
        check = times(check, value)
    return str(next(d for d in range(10) if times(check, d) == 0))


def test_the_aadhaar_check_digit_is_verhoeff():
    assert verhoeff_digit("236") == "3"                                       # the example in the literature
    starts = [str(23456789012 + 7654321 * i) for i in range(60)]
    whole = [s + verhoeff_digit(s) for s in starts]
    wrong = [s + str((int(verhoeff_digit(s)) + 1 + i % 9) % 10) for i, s in enumerate(starts)]
    swapped = [w[:4] + w[5] + w[4] + w[6:] for w in whole if w[4] != w[5]]
    got = node("return args.map((list) => list.map((n) => R.isAadhaar(n)));", whole, wrong, swapped)
    assert all(got[0]) and not any(got[1]) and len(swapped) > 40 and not any(got[2])


def test_a_kyc_column_is_read_by_the_shape_of_the_number():
    got = node("""
const read = (x, y) => { const r = R.comparePair(R.fieldsOf(["KYC|numValue"]), { members: [{ values: [x] }, { values: [y] }] })[0]; return [r.role, r.state, r.note]; };
return args[0].map(([x, y]) => read(x, y));""", [
        ["ABCPK1234L", "ABCPK1234L"], ["ABCPK1234L", "ZZTPM9876Q"], ["K1234567", "K1234567"], ["ABX1234567", "ABX1234567"],
        ["MH12 20110012345", "MH1220110012345"], ["MH12", "MH12"], ["9999 4105 7058", "999941057058"], ["999941057058", "999971658847"], ["999941057059", "999941057059"],
        ["ABCPK1234L", "K1234567"], ["Y", "Y"], ["ABCPK1234L", ""], ["", ""]])
    assert got == [
        ["pan", "exact", ""], ["pan", "conflict", "both valid"], ["passport", "exact", ""], ["voter", "exact", ""],
        ["licence", "exact", ""], ["kyc", "none", "not a known ID number"], ["aadhaar", "exact", ""], ["aadhaar", "conflict", "both valid"], ["aadhaar", "none", "not a valid Aadhaar"],
        ["kyc", "none", "different kinds of ID"], ["kyc", "none", "not a known ID number"], ["kyc", "none", "only member 1 has it"], ["kyc", "none", "both blank"]]


def test_an_aadhaar_is_masked_to_its_last_four_digits():
    got = node("return args[0].map(([role, v]) => R.masked(role, v));", [
        ["aadhaar", "999941057058"], ["aadhaar", "9999 4105 7058"], ["aadhaar", 999941057058], ["aadhaar", "99994105705"], ["aadhaar", ""], ["aadhaar", None],
        ["kyc", "9999-4105-7058"], ["kyc", "ABCPK1234L"], ["pan", "ABCPK1234L"], ["phone", "919812345670"]])
    assert got == ["XXXXXXXX7058", "XXXX XXXX 7058", "XXXXXXXX7058", "XXXXXXX5705", "", "", "XXXX-XXXX-7058", "ABCPK1234L", "ABCPK1234L", "919812345670"]


# ---------------------------------------------------------------- joint and spouse names

COUPLE = "RAVI SHARMA MRS MEENA SHARMA"
# name 1, name 2, gender 1, gender 2, whether the pair is a false positive candidate
JOINT_PAIRS = [
    # a marker inside one name is enough, whatever the genders
    (COUPLE, "RAVI SHARMA", "", "", True),
    (COUPLE, "RAVI SHARMA", "M", "M", True),
    (COUPLE, "MEENA SHARMA", "F", "F", True),
    ("MEENA SHARMA MR RAVI SHARMA", "MEENA SHARMA", "", "", True),
    ("RAVI SHARMA SMT MEENA SHARMA", "RAVI SHARMA", "", "", True),
    ("RAVI SMT MEENA", "RAVI", "M", "M", True),
    ("RAVI AND MEENA SHARMA", "RAVI SHARMA", "", "", True),
    ("RAVI AND MEENA SHARMA", "RAVI SHARMA", "M", "M", True),
    ("RAVI & MEENA SHARMA", "MEENA SHARMA", "", "", True),
    ("RAVI SHARMA&MEENA SHARMA", "MEENA SHARMA", "Male", "Female", True),
    ("RAVI & M SHARMA", "RAVI SHARMA", "", "", True),                            # the second person by an initial
    ("MR RAVI AND SMT MEENA SHARMA", "RAVI SHARMA", "", "", True),
    ("MEENA SHARMA W/O RAVI SHARMA", "RAVI SHARMA", "", "", True),
    ("MEENA W / O RAVI SHARMA", "RAVI SHARMA", "F", "M", True),
    ("RAVI SHARMA H/O MEENA SHARMA", "MEENA SHARMA", "", "", True),
    ("MEENA SHARMA W/O RAVI SHARMA", "MEENA SHARMA", "F", "F", False),           # the wife herself is one person
    ("MEENA SHARMA W/O RAVI SHARMA", "MEENA SHARMA", "", "", False),
    ("MEENA SHARMA W/O RAVI SHARMA", "MEENA SHARMA", "F", "", False),
    ("MEENA W/O RAVI", "MEENA SHARMA", "F", "F", False),
    ("RAVI H/O MEENA", "RAVI", "", "", False),
    ("RAVI H/O MEENA", "RAVI", "M", "M", False),
    ("MEENA SHARMA W/O RAVI SHARMA", "MEENA SHARMA", "F", "M", True),            # but not when the genders differ
    ("MEENA SHARMA W/O RAVI SHARMA", "RAVI SHARMA", "F", "F", True),             # beside the husband, whatever the genders
    ("RAVI SHARMA JT", "RAVI SHARMA", "", "", True),
    # no marker: another given name after the surname, and different genders
    ("RAVI SHARMA MEENA", "RAVI SHARMA", "F", "M", True),
    ("MOHAMMED KHAN SALMA", "MOHD KHAN", "F", "M", True),
    ("RAVI SHARMA MEENA SHARMA", "RAVI SHARMA", "M", "F", True),
    ("RAVI SHARMA MEENA", "RAVI", "M", "F", True),
    ("RAVI BORKAR MEENA BORKAR", "RAVI BORKAR", "M", "F", True),                 # not a listed surname, but it stands there twice
    ("RAVI SHARMA MEENA SHARMA", "MEENA SHARMA", "M", "F", True),                # the second of the two
    ("RAVI KUMAR MEENA KUMAR", "RAVI KUMAR", "M", "F", True),
    ("RAVI SHARMA MEENA SHARMA", "PRIYA SHARMA", "M", "F", False),
    ("RAVI SINGH MEENA", "RAVI SINGH", "M", "F", False),                         # MEENA is a surname as well
    ("RAVI MEENA SHARMA", "MEENA SHARMA", "M", "F", False),                      # no surname between the two
    ("RAVI SHARMA MEENA", "RAVI SHARMA", "M", "M", False),
    ("RAVI SHARMA MEENA", "RAVI SHARMA", "", "", False),
    ("RAVI SHARMA MEENA", "MR RAVI SHARMA", "F", "", False),                     # a title is not a gender
    ("RAVI SHARMA", "RAVI", "M", "F", False),                                    # only a surname more
    ("RAVI SHARMA", "RAVI", "", "", False),
    ("RAVI BORKAR", "RAVI", "M", "F", False),                                    # a surname that is not listed
    ("RAVI KUMAR SHARMA", "RAVI KUMAR", "M", "F", False),
    ("RAVI KUMAR BORKAR", "RAVI KUMAR", "M", "F", False),
    ("ANITA SHARMA JOSHI", "ANITA SHARMA", "M", "F", False),                     # two surnames
    ("RAVI SHARMA KUMAR", "RAVI SHARMA", "M", "F", False),
    ("RAVI SHARMA K", "RAVI SHARMA", "M", "F", False),                           # an initial is no given name
    ("SHARMA RAVI KUMAR", "SHARMA RAVI", "M", "F", False),                       # the surname first
    ("RAVI KUMAR SHARMA", "RAVI SHARMA", "M", "F", False),                       # a middle name
    ("ANITA DEVI", "ANITA", "F", "M", False),
    # one person, or nothing that says there are two
    ("RAVI SHARMA", "RAVI SHARMA", "M", "F", False),
    ("MR RAVI SHARMA", "RAVI SHARMA", "", "", False),                            # a title in front of the name
    ("DR SMT MEENA SHARMA", "MEENA SHARMA", "", "", False),
    ("RAVI KUMAR", "MR RAVI", "", "", False),
    ("ANAND SHARMA", "ANAND", "", "", False),                                    # AND inside a word
    ("RAVI & MEENA SHARMA", "RAVI AND MEENA SHARMA", "M", "F", False),           # both hold two people
    ("SHARMA MR RAVI", "RAVI SHARMA", "", "", False),                            # the surname first: nobody else is named
    ("SHARMA MR RAVI KUMAR", "RAVI SHARMA", "M", "M", False),
    ("RAVI SHARMA MRS", "RAVI SHARMA", "", "", False),                           # nobody after the marker
    ("RAVI SHARMA &", "RAVI SHARMA", "", "", False),
    ("MEENA SHARMA W/O", "MEENA SHARMA", "F", "F", False),
    ("MEENA SHARMA W/O RAVI SHARMA", "PRIYA SHARMA", "F", "F", False),           # only the surname is shared
    (COUPLE, "PRIYA SHARMA", "", "", False),
    (COUPLE, "SUNIL PATEL", "M", "F", False),
    ("RAVI SHARMA S/O MOHAN SHARMA", "MOHAN SHARMA", "M", "M", False),
    (COUPLE, "NA", "M", "F", False),
    (COUPLE, "", "M", "F", False),
]


def test_joint_and_spouse_names_are_found_whatever_the_order_of_the_members():
    got = node("""
const columns = ["XYZNAME|theFirst", "GENDER|oneText"];
return args[0].map(([x, y, g, k]) => [[[x, g], [y, k]], [[y, k], [x, g]]].map((m) => {
  const r = R.comparePair(R.fieldsOf(columns), { members: m.map((values) => ({ values })) })[0]; return [Boolean(r.joint), r.state, r.note]; }));
""", JOINT_PAIRS)
    for case, (one, two) in zip(JOINT_PAIRS, got):
        assert one[0] == two[0] == case[4] and one[1] == two[1], (case, one, two)
        if case[4]:
            assert one[1:] == two[1:] == ["conflict", "possible joint or spouse name"], case


def test_a_name_that_may_hold_two_people_does_not_fit_one_of_them():
    for x, y in [("RAVI AND MEENA SHARMA", "RAVI SHARMA"), ("RAVI SHARMA & MEENA SHARMA", "MEENA SHARMA"), ("RAVI SHARMA JT", "RAVI SHARMA")]:
        for a, b in ((x, y), (y, x)):
            got = node("return R.compareValues('name', args[0], args[1]);", a, b)
            assert (got["state"], got["note"], got["fits"], got["firstDiffers"]) == ("different", "one name may hold two people", False, False), (a, b)


def test_a_joint_name_over_several_columns_is_marked_once_and_not_for_relatives():
    got = node("""
const columns = ["XYZNAME|theFirst", "XYZNAME|theMiddle", "XYZNAME|theLast", "GENDER|oneText", "FATHERNAME|theFirst", "NOMINEE|gender"];
const joint = (one, two) => R.comparePair(R.fieldsOf(columns), { members: [{ values: one }, { values: two }] }).map((r) => (r.joint ? r.state : "-")).join(" ");
return [joint(["RAVI", "", "SHARMA MRS MEENA", "M", "", ""], ["RAVI", "", "SHARMA", "M", "", ""]),
  joint(["RAVI", "SHARMA", "MEENA", "F", "", ""], ["RAVI", "SHARMA", "", "M", "", ""]),
  joint(["RAVI", "", "SHARMA", "M", "MOHAN SHARMA MRS UMA SHARMA", ""], ["RAVI", "", "SHARMA", "M", "MOHAN SHARMA", ""]),
  joint(["RAVI", "SHARMA", "MEENA", "", "", "M"], ["RAVI", "SHARMA", "", "", "", "F"])];""")
    assert got == ["- - conflict - - -", "conflict - - - - -", "- - - - - -", "- - - - - -"]


def test_compare_pair_reads_a_file_from_the_reader():
    got = node("""
const file = F.open(new Uint8Array(fs.readFileSync(args[0]))), names = file.attributes.map((a) => a.name);
return file.pairs.map((p) => R.comparePair(R.fieldsOf(names), p).map((r) => [r.column, r.role, r.state]));
""", str(FIXTURES / "pair_review_batch_b.xls"))
    assert len(got) > 50 and {len(rows) for rows in got} == {len(got[0])}
    assert {r[2] for rows in got for r in rows} == {"exact", "similar", "conflict", "different", "none"}


# ---------------------------------------------------------------- difference marks

# role, member 1, member 2, marked text of each side (the marked parts, in order)
MARKS = [
    ("pan", "ABCDP1234F", "ABCDP1235F", ["4"], ["5"]),
    ("dob", "1988-04-12", "1988-04-13", ["2"], ["3"]),
    ("phone", "+91 9876501234", "9876501234", ["+91 "], []),
    ("name", "MOHD NAIR", "MOHAMMED NAIR", [], ["AMME"]),
    ("name", "R NAIR", "RAVI NAIR", [], ["AVI"]),
    ("name", "RAVI NAIR", "RAVI KRISHNA NAIR", [], ["KRISHNA"]),
    ("name", "RK NAIR", "RAVI KRISHNA NAIR", [], ["AVI", "RISHNA"]),
    ("name", "R.K. NAIR", "RK NAIR", [], []),
    ("name", "RAVI NAIR S/O MOHAN", "NAIR RAVI", [], []),
    ("voter", "ABX1234567", "ABX1234568", ["7"], ["8"]),
    ("pan", "ABCDP1234F", "ZYXWV9876K", [], []),                   # nothing in common: no marks
    ("name", "ASHA RAO", "ASHA RAO", [], []),
    ("dob", "1900-01-01", "1988-04-12", [], []),                   # not evidence: no marks
    ("pan", None, "ABCDP1234F", [], []),
]


def test_marks_show_what_differs_and_keep_every_character():
    got = node("return args[0].map(([role, x, y]) => R.differenceMarks(R.compareValues(role, x, y), role, x, y));", [m[:3] for m in MARKS])
    for (role, x, y, one, two), sides in zip(MARKS, got):
        for value, wanted, parts in zip((x, y), (one, two), sides):
            assert "".join(p[0] for p in parts) == ("" if value is None else str(value))
            assert [p[0] for p in parts if p[1]] == wanted, (role, x, y)


def test_marks_never_change_a_value_of_a_file():
    got = node("""
let checked = 0;
for (const name of args) {
  const file = F.open(new Uint8Array(fs.readFileSync(name))), names = file.attributes.map((a) => a.name);
  for (const p of file.pairs) R.comparePair(R.fieldsOf(names), p).forEach((r, i) => {
    const v = p.members.map((m) => (m.values[i] == null ? "" : String(m.values[i])));
    R.differenceMarks(r, r.role, v[0], v[1]).forEach((parts, k) => { checked++; if (parts.map((q) => q[0]).join("") !== v[k]) throw new Error("changed " + p.number); });
  });
}
return checked;
""", *[str(FIXTURES / f) for f in ("pair_review_batch_a.xls", "pair_review_batch_b.xls")])
    assert got > 1000


def test_module_is_ascii_and_uses_no_storage_or_network():
    source = MODULE.read_bytes()
    assert source.isascii()
    for word in (b"localStorage", b"sessionStorage", b"indexedDB", b"fetch(", b"XMLHttpRequest", b"sendBeacon", b"console."):
        assert word not in source
