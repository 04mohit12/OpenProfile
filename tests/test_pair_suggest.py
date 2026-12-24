"""Sample Pair Manager, step 7: suggestions and accuracy (sections 5 and 7 of docs/design-pair-review.md).

The first part tests the rules on made-up pairs, the second the two tabs and the strip on the
small page of tests/js/pair_review_page.js. The review report has its own file, test_pair_report.py.
"""
from __future__ import annotations

import functools
import json

import pytest

from test_pair_review import STATIC, needs_node, page
from test_pair_table import B, HELP, OPEN

A_REVIEWED = "pair_review_batch_a_reviewed.xls"

# Two people with nothing in common to compare. A test fills in what it is about.
PAIR = """
const COLUMNS = ["PAN|numValue", "PASSPORT|numValue", "DOB|dayText", "GENDER|oneText", "XYZPHONE|telValue", "EMAIL|mailValue", "XYZNAME|theFirst", "XYZADDRESS|city", "XYZADDRESS|postalcode", "XYZADDRESS|district",
  "AADHAAR|numValue", "DRIVINGLICENSE|numValue", "VOTER|numValue", "XYZADDRESS|state", "XYZADDRESS|address1"];
const KEYS = ["pan", "passport", "dob", "gender", "phone", "email", "name", "city", "zip", "district", "aadhaar", "licence", "voter", "state", "line"];
const pairOf = (given) => ({ members: [0, 1].map((m) => ({ values: KEYS.map((k) => (given[k] ? given[k][m] : "")) })) });
const SOP_FIELDS = rules.fieldsOf(COLUMNS);                                     // once, as the page does for a file
const judge = (given) => suggest.suggest(rules, SOP_FIELDS, pairOf(given));
"""


def judge(**given):
    return page(PAIR + f"return judge({json.dumps(given)});")


def judged(*cases):
    """[decision, confidence] of several pairs, in one call."""
    return page(PAIR + f"return {json.dumps(cases)}.map((c) => {{ const s = judge(c); return [s.decision, s.confidence]; }});")


SAME_PAN = ["ABCPK1234L", "ABCPK1234L"]
TWO_PANS = ["ABCPK1234L", "ZZTPM9876Q"]
SAME_PASSPORT = ["K1234567", "K1234567"]
TWO_PASSPORTS = ["K1234567", "M7654321"]
SAME_AADHAAR = ["999941057058", "9999 4105 7058"]           # test numbers published by UIDAI
TWO_AADHAARS = ["999941057058", "999971658847"]
FAKE_AADHAAR = ["999941057059", "999941057059"]             # the check digit is wrong
SAME_LICENCE = ["MH1220110012345", "MH12 20110012345"]
TWO_LICENCES = ["MH1220110012345", "KA0520150054321"]
SAME_VOTER = ["ABX1234567", "ABX1234567"]
TWO_VOTERS = ["ABX1234567", "ZRT7654321"]
SAME_DOB = ["1984-05-12", "1984-05-12"]
TWO_DOBS = ["1984-05-12", "1991-11-30"]
SAME_PHONE = ["9812345670", "+91 98123 45670"]
SAME_EMAIL = ["ravi.k@post.invalid", "ravi.k@post.invalid"]
TWO_GENDERS = ["M", "F"]
NAME = ["RAVI KUMAR SHARMA", "RAVI KUMAR SHARMA"]
VARIANT = ["MOHD SALIM KHAN", "MOHAMMED SALIM KHAN"]
SIMILAR = ["LAXMI NARAYAN IYER", "LAKSHMI NARAYAN IYER"]
INITIAL = ["R KUMAR SHARMA", "RAVI KUMAR SHARMA"]
JOINED = ["RK SHARMA", "RAVI KUMAR SHARMA"]
UNFIT = ["RK SHARMA", "MEENA SHARMA"]                       # could be initials, but not of MEENA
FAMILY = ["RAVI SHARMA", "MEENA SHARMA"]
LAST_NAME = ["RAVI SHARMA", "RAVI PATEL"]
HUF = ["RAVI SHARMA HUF", "RAVI SHARMA"]
JOINT = ["RAVI SHARMA MRS MEENA SHARMA", "RAVI SHARMA"]
WIFE = ["MEENA SHARMA W/O RAVI SHARMA", "RAVI SHARMA"]
HERSELF = ["MEENA SHARMA W/O RAVI SHARMA", "MEENA SHARMA"]
EXTRA = ["RAVI SHARMA", "RAVI SHARMA MEENA"]
BOTH = ["RAVI AND MEENA SHARMA", "RAVI SHARMA"]
MDM_NOTE = "Apply False Positive Filter in MDM"
FAKE_DOB = ["1900-01-01", "1900-01-01"]
LONGER = ["RAVI SHARMA", "RAVI KUMAR SHARMA"]
LAST_SIMILAR = ["RAVI SHRIVASTAVA", "RAVI SHRIVASTAV"]
TAGGED = ["RAVI KUMAR SHARMA STAFF", "RAVI KUMAR SHARMA"]
SAME_CITY = ["PUNE", "Pune"]
SAME_STATE = ["MAHARASHTRA", "MAHARASHTRA"]
SAME_LINE = ["12 LAKE VIEW ROAD", "12 LAKE VIEW ROAD"]
SAME_ZIP = ["411001", "411001"]
TWO_ZIPS = ["411001", "411045"]
FAKE_ZIP = ["000000", "000000"]

YES_ID = "SOP Yes: matching PAN or passport"
YES_DOB = "SOP Yes: same or variant name, and same real birth date"
YES_ADDRESS = "SOP Yes: same, variant or compatible name, a matching identifier, and the same address"
YES_MOBILE = "SOP Yes: same or variant name, same mobile or email, and same city or postal code"
NO_HUF = "SOP No: HUF on one side only"
NO_JOINT = "SOP No: joint or spouse name"
NO_ID = "SOP No: conflicting valid PAN or passport"
NO_DOB = "SOP No: conflicting real birth dates"
NO_FIRST = "SOP No: different first names"
YES_COMPATIBLE = "SOP Yes: real birth date + mobile/email/locality"
DOB_ONLY = "SOP Maybe: compatible name and real birth date, without the same mobile, email, city or postal code"
NO_REAL_DOB = "SOP Maybe: compatible name and mobile or email, without the same real birth date or address"
NO_PLACE = "SOP Maybe: name and mobile or email, without the same city or postal code"
FUZZY = "SOP Maybe: similar first name with only a mobile or email"
PARTIAL = "SOP Maybe: partial match without a PAN or passport"
MIXED = "Not in the SOP, so Maybe: strong evidence disagrees"

OTHER_ID = "SOP Maybe: matching Aadhaar, driving licence or voter ID, without the same address"
RULES = [
    # rule, what the pair holds, suggestion, confidence, the SOP rule that opens the reason, words the reason must hold
    (1, dict(name=HUF), "no", "medium", NO_HUF, ["a family account, not the person"]),
    (1, dict(name=HUF, pan=TWO_PANS), "no", "high", NO_HUF, ["different PANs"]),
    (1, dict(name=HUF, pan=SAME_PAN, phone=SAME_PHONE), "no", "medium", NO_HUF, []),
    # joint and spouse names, the decision of the SOP owner of 2026-12-23
    (16, dict(name=JOINT), "no", "high", NO_JOINT, ["one name may hold a second person", MDM_NOTE]),
    (16, dict(name=WIFE, phone=SAME_PHONE, city=SAME_CITY, zip=SAME_ZIP), "no", "high", NO_JOINT, ["although the mobile is the same", MDM_NOTE]),
    (16, dict(name=EXTRA, gender=TWO_GENDERS, pan=SAME_PAN), "no", "high", NO_JOINT, ["same PAN - likely the primary holder's", "different gender", MDM_NOTE]),
    (16, dict(name=JOINT, pan=SAME_PAN, phone=SAME_PHONE, dob=SAME_DOB, city=SAME_CITY, zip=SAME_ZIP), "no", "high", NO_JOINT, ["same PAN - likely the primary holder's", MDM_NOTE]),
    (16, dict(name=BOTH), "no", "high", NO_JOINT, ["one name may hold a second person", MDM_NOTE]),
    (16, dict(name=HERSELF, gender=["F", "M"], pan=SAME_PAN), "no", "high", NO_JOINT, ["same PAN - likely the primary holder's", "different gender", MDM_NOTE]),
    (9, dict(name=HERSELF, gender=["F", "F"], pan=SAME_PAN), "yes", "high", YES_ID, ["same PAN"]),
    (15, dict(name=HERSELF, phone=SAME_PHONE, zip=SAME_ZIP), "yes", "high", YES_ADDRESS, ["same mobile"]),
    (16, dict(name=JOINT, pan=TWO_PANS), "no", "high", NO_JOINT, ["different valid PANs", MDM_NOTE]),
    (16, dict(name=JOINT, dob=TWO_DOBS), "no", "high", NO_JOINT, ["different birth dates", MDM_NOTE]),
    (16, dict(name=BOTH, gender=TWO_GENDERS, dob=SAME_DOB, email=SAME_EMAIL), "no", "high", NO_JOINT, ["although the email is the same", MDM_NOTE]),
    (15, dict(name=NAME, licence=["MH12", "mh-12"], zip=SAME_ZIP), "yes", "high", YES_ADDRESS, ["same driving licence"]),
    (14, dict(name=["RAVI SHARMA", "RAVI PATEL"], dob=SAME_DOB, phone=SAME_PHONE, city=SAME_CITY, zip=SAME_ZIP), "maybe", "low", PARTIAL, ["the names do not match well enough"]),
    (10, dict(name=["RAVI SHARMA", "RAVI PATEL"], pan=SAME_PAN, zip=SAME_ZIP), "maybe", "low", MIXED, ["same PAN, but the names do not match well enough"]),
    (2, dict(name=NAME, pan=TWO_PANS), "no", "high", NO_ID, ["different valid PANs"]),
    (2, dict(name=NAME, pan=TWO_PANS, passport=SAME_PASSPORT), "no", "high", NO_ID, ["different valid PANs"]),
    (2, dict(name=FAMILY, pan=TWO_PANS, dob=TWO_DOBS), "no", "high", NO_ID, ["different birth dates", "different first names"]),
    (2, dict(name=NAME, pan=TWO_PANS, dob=SAME_DOB, phone=SAME_PHONE, city=SAME_CITY), "no", "low", NO_ID, ["although the name, birth date and mobile agree"]),
    (2, dict(name=NAME, pan=TWO_PANS, dob=SAME_DOB, email=SAME_EMAIL), "no", "low", NO_ID, ["although the name, birth date and email agree"]),
    (3, dict(name=NAME, pan=SAME_PAN, dob=TWO_DOBS), "maybe", "low", MIXED, ["same PAN, but different birth dates"]),
    (3, dict(name=NAME, passport=SAME_PASSPORT, dob=TWO_DOBS), "maybe", "low", MIXED, ["same passport, but different birth dates"]),
    (4, dict(name=NAME, dob=TWO_DOBS), "no", "high", NO_DOB, ["different birth dates, both real"]),
    (4, dict(name=NAME, dob=TWO_DOBS, phone=SAME_PHONE, city=SAME_CITY, zip=SAME_ZIP), "no", "medium", NO_DOB, ["although the mobile is the same"]),
    (4, dict(name=NAME, dob=TWO_DOBS, email=SAME_EMAIL), "no", "medium", NO_DOB, ["although the email is the same"]),
    (4, dict(name=FAMILY, dob=TWO_DOBS, phone=SAME_PHONE), "no", "high", NO_DOB, ["different first names"]),
    (5, dict(name=FAMILY, pan=SAME_PAN), "maybe", "low", MIXED, ["same PAN, but different first names"]),
    # different first names, but the same real birth date and the same mobile: both are needed
    (5, dict(name=FAMILY, phone=SAME_PHONE, dob=SAME_DOB), "maybe", "low", MIXED, [MIXED + "; same birth date and mobile, but different first names"]),
    (5, dict(name=FAMILY, phone=SAME_PHONE, dob=["1984-05-12", "12/05/1984"], email=SAME_EMAIL, city=SAME_CITY, zip=SAME_ZIP), "maybe", "low", MIXED, []),
    (5, dict(name=["RAMESH SHARMA", "RAJESH SHARMA"], phone=SAME_PHONE, dob=SAME_DOB), "maybe", "low", MIXED, []),
    (5, dict(name=["RAM SHARMA", "RAVI SHARMA"], phone=SAME_PHONE, dob=SAME_DOB), "maybe", "low", MIXED, []),
    (5, dict(name=["ASHA RAO", "MEENA PILLAI"], phone=SAME_PHONE, dob=SAME_DOB), "maybe", "low", MIXED, []),
    (5, dict(name=FAMILY, phone=SAME_PHONE, dob=SAME_DOB, gender=TWO_GENDERS), "maybe", "low", MIXED, ["different gender"]),
    (6, dict(name=FAMILY, phone=SAME_PHONE, dob=SAME_DOB, passport=TWO_PASSPORTS), "no", "high", NO_FIRST, ["different valid passports"]),
    (2, dict(name=FAMILY, phone=SAME_PHONE, dob=SAME_DOB, pan=TWO_PANS), "no", "high", NO_ID, ["different first names"]),
    (1, dict(name=["RAVI SHARMA HUF", "MEENA SHARMA"], phone=SAME_PHONE, dob=SAME_DOB), "no", "medium", NO_HUF, []),
    (6, dict(name=FAMILY, dob=SAME_DOB), "no", "medium", NO_FIRST, []),
    (5, dict(name=FAMILY, dob=SAME_DOB, email=SAME_EMAIL, city=SAME_CITY, zip=SAME_ZIP), "maybe", "low", MIXED, ["same birth date and email, but different first names"]),
    (5, dict(name=FAMILY, dob=SAME_DOB, email=SAME_EMAIL, phone=SAME_PHONE), "maybe", "low", MIXED, ["same birth date, mobile and email, but"]),
    (6, dict(name=FAMILY, dob=SAME_DOB, phone=["9999999999", "9999999999"]), "no", "medium", NO_FIRST, []),
    (6, dict(name=FAMILY, phone=SAME_PHONE, city=SAME_CITY), "no", "medium", NO_FIRST, ["same mobile: likely one family"]),
    (6, dict(name=FAMILY, phone=SAME_PHONE, dob=FAKE_DOB), "no", "medium", NO_FIRST, ["same mobile: likely one family"]),
    (6, dict(name=FAMILY, phone=SAME_PHONE, dob=["1984-05-12", "1984-12-05"]), "no", "medium", NO_FIRST, []),
    (6, dict(name=FAMILY), "no", "medium", NO_FIRST, []),
    (6, dict(name=FAMILY, email=SAME_EMAIL), "no", "medium", NO_FIRST, ["same email: likely one family"]),
    (6, dict(name=FAMILY, gender=TWO_GENDERS), "no", "high", NO_FIRST, ["different gender"]),
    (6, dict(name=FAMILY, passport=TWO_PASSPORTS), "no", "high", NO_FIRST, ["different valid passports"]),
    (6, dict(name=["RAMESH SHARMA", "RAJESH SHARMA"], phone=SAME_PHONE), "no", "medium", NO_FIRST, []),
    (7, dict(name=NAME, passport=TWO_PASSPORTS), "no", "medium", NO_ID, ["different valid passports"]),
    (7, dict(name=NAME, passport=TWO_PASSPORTS, phone=SAME_PHONE, city=SAME_CITY), "no", "medium", NO_ID, ["different valid passports"]),
    (8, dict(name=NAME, pan=SAME_PAN, gender=TWO_GENDERS), "maybe", "low", MIXED, ["same PAN, but different gender"]),
    (8, dict(name=NAME, phone=SAME_PHONE, city=SAME_CITY, gender=TWO_GENDERS), "maybe", "low", MIXED, ["same mobile, but different gender"]),
    (8, dict(name=NAME, dob=SAME_DOB, gender=TWO_GENDERS), "maybe", "low", MIXED, ["same birth date, but different gender"]),
    # Yes, way 1: the ID
    (9, dict(name=NAME, pan=SAME_PAN), "yes", "high", YES_ID, ["same PAN", "same name"]),
    (9, dict(name=NAME, passport=SAME_PASSPORT, phone=SAME_PHONE, dob=SAME_DOB), "yes", "high", YES_ID, ["same passport", "same mobile", "same birth date"]),
    (9, dict(name=SIMILAR, pan=SAME_PAN), "yes", "high", YES_ID, ["same PAN", "the first name is only similar"]),
    (9, dict(name=NAME, passport=TWO_PASSPORTS, pan=SAME_PAN), "yes", "high", YES_ID, ["the passports differ"]),
    (10, dict(name=LAST_NAME, pan=SAME_PAN), "maybe", "low", MIXED, ["same PAN, but the names do not match well enough"]),
    (10, dict(pan=SAME_PAN), "maybe", "low", MIXED, ["same PAN, but a name is missing"]),
    # Yes, way 2: name and birth date
    (11, dict(name=NAME, dob=SAME_DOB), "yes", "medium", YES_DOB, ["same birth date", "same name"]),
    (11, dict(name=NAME, dob=["1984-05-12", "12/05/1984"]), "yes", "medium", YES_DOB, []),
    (11, dict(name=VARIANT, dob=SAME_DOB), "yes", "medium", YES_DOB, ["listed variant of the name"]),
    (11, dict(name=TAGGED, dob=SAME_DOB), "yes", "medium", YES_DOB, ["same name"]),
    (11, dict(name=NAME, dob=SAME_DOB, phone=SAME_PHONE), "yes", "high", YES_DOB, ["same mobile"]),
    (11, dict(name=VARIANT, dob=SAME_DOB, email=SAME_EMAIL), "yes", "high", YES_DOB, ["same email"]),
    # Yes, way 3: name, mobile and locality
    (12, dict(name=NAME, phone=SAME_PHONE, city=SAME_CITY), "yes", "medium", YES_MOBILE, ["same mobile", "same city", "same name"]),
    (12, dict(name=NAME, email=SAME_EMAIL, city=SAME_CITY), "yes", "medium", YES_MOBILE, ["same email", "same city", "same name"]),
    (12, dict(name=VARIANT, email=SAME_EMAIL, city=SAME_CITY, state=["GOA", "KERALA"]), "yes", "medium", YES_MOBILE, []),
    (12, dict(name=NAME, phone=SAME_PHONE, zip=["000000", "411001"], city=SAME_CITY), "yes", "medium", YES_MOBILE, ["same city"]),
    (12, dict(name=NAME, phone=SAME_PHONE, dob=FAKE_DOB, city=SAME_CITY), "yes", "medium", YES_MOBILE, []),
    # Yes, way 4: compatible name, birth date, and mobile or locality
    (13, dict(name=INITIAL, dob=SAME_DOB, phone=SAME_PHONE), "yes", "medium", YES_COMPATIBLE, [YES_COMPATIBLE + "; name compatible (initials); same birth date; same mobile"]),
    (13, dict(name=INITIAL, dob=SAME_DOB, city=SAME_CITY), "yes", "medium", YES_COMPATIBLE, ["same city"]),
    (13, dict(name=INITIAL, dob=SAME_DOB, email=SAME_EMAIL), "yes", "medium", YES_COMPATIBLE, ["same email"]),
    (13, dict(name=LONGER, dob=SAME_DOB, phone=SAME_PHONE), "yes", "medium", YES_COMPATIBLE, ["name compatible (middle name absent)"]),
    (13, dict(name=["R SHARMA", "RAVI KUMAR SHARMA"], dob=SAME_DOB, phone=SAME_PHONE), "yes", "medium", YES_COMPATIBLE, ["name compatible (initials, middle name absent)"]),
    (13, dict(name=INITIAL, dob=SAME_DOB, phone=SAME_PHONE, zip=TWO_ZIPS), "yes", "medium", YES_COMPATIBLE, ["same mobile"]),
    (13, dict(name=INITIAL, dob=SAME_DOB, phone=SAME_PHONE, email=SAME_EMAIL, city=SAME_CITY), "yes", "medium", YES_COMPATIBLE, ["same email"]),
    # a compatible name with less, or with a conflict
    (14, dict(name=INITIAL, dob=SAME_DOB), "maybe", "low", DOB_ONLY, ["name compatible (initials)", "same birth date"]),
    (14, dict(name=INITIAL, dob=SAME_DOB, city=SAME_CITY, zip=TWO_ZIPS), "maybe", "low", DOB_ONLY, []),
    (14, dict(name=INITIAL, dob=SAME_DOB, city=["NA", "NA"], zip=FAKE_ZIP), "maybe", "low", DOB_ONLY, []),
    (14, dict(name=INITIAL, phone=SAME_PHONE, city=SAME_CITY), "maybe", "low", NO_REAL_DOB, ["name compatible (initials)", "same mobile"]),
    (14, dict(name=INITIAL, phone=SAME_PHONE, city=SAME_CITY, dob=FAKE_DOB), "maybe", "low", NO_REAL_DOB, []),
    (14, dict(name=INITIAL, phone=SAME_PHONE, city=SAME_CITY, dob=["1984-05-12", "1984-12-05"]), "maybe", "low", NO_REAL_DOB, []),
    (14, dict(name=INITIAL, email=SAME_EMAIL), "maybe", "low", NO_REAL_DOB, []),
    (14, dict(name=INITIAL, city=SAME_CITY), "maybe", "low", PARTIAL, []),
    (14, dict(name=INITIAL, dob=SAME_DOB, phone=SAME_PHONE, passport=TWO_PASSPORTS), "maybe", "low", MIXED, []),
    (8, dict(name=INITIAL, dob=SAME_DOB, phone=SAME_PHONE, gender=TWO_GENDERS), "maybe", "low", MIXED, []),
    (4, dict(name=INITIAL, dob=TWO_DOBS, phone=SAME_PHONE, city=SAME_CITY), "no", "medium", NO_DOB, []),
    (2, dict(name=INITIAL, dob=SAME_DOB, phone=SAME_PHONE, pan=TWO_PANS), "no", "low", NO_ID, []),
    (9, dict(name=INITIAL, pan=SAME_PAN), "yes", "high", YES_ID, ["name compatible (initials)"]),
    # initials written together are the same as initials
    (13, dict(name=JOINED, dob=SAME_DOB, phone=SAME_PHONE), "yes", "medium", YES_COMPATIBLE, [YES_COMPATIBLE + "; name compatible (initials); same birth date; same mobile"]),
    (13, dict(name=JOINED, dob=SAME_DOB, city=SAME_CITY), "yes", "medium", YES_COMPATIBLE, ["same city"]),
    (13, dict(name=["RK SHARMA", "R K SHARMA"], dob=SAME_DOB, phone=SAME_PHONE), "yes", "medium", YES_COMPATIBLE, ["name compatible (initials); same"]),
    (14, dict(name=["RK SHARMA", "R K SHARMA"], dob=SAME_DOB), "maybe", "low", DOB_ONLY, []),
    (14, dict(name=JOINED, dob=SAME_DOB), "maybe", "low", DOB_ONLY, ["name compatible (initials)"]),
    (14, dict(name=JOINED, phone=SAME_PHONE, city=SAME_CITY), "maybe", "low", NO_REAL_DOB, []),
    (9, dict(name=JOINED, pan=SAME_PAN), "yes", "high", YES_ID, ["name compatible (initials)"]),
    (2, dict(name=JOINED, pan=TWO_PANS), "no", "high", NO_ID, []),
    (4, dict(name=JOINED, dob=TWO_DOBS), "no", "high", NO_DOB, []),
    # a word that could be initials is never a different first name, so No needs another ground
    (14, dict(name=UNFIT), "maybe", "low", PARTIAL, ["the names do not match well enough"]),
    (14, dict(name=UNFIT, dob=SAME_DOB, phone=SAME_PHONE, city=SAME_CITY), "maybe", "low", PARTIAL, ["same mobile, but the names do not match well enough"]),
    (14, dict(name=UNFIT, gender=TWO_GENDERS), "maybe", "low", PARTIAL, ["different gender"]),
    (14, dict(name=["RK SHARMA", "VS PATEL"]), "maybe", "low", PARTIAL, []),
    (10, dict(name=UNFIT, pan=SAME_PAN), "maybe", "low", MIXED, ["the names do not match well enough"]),
    (4, dict(name=UNFIT, dob=TWO_DOBS), "no", "high", NO_DOB, []),
    (2, dict(name=UNFIT, pan=TWO_PANS), "no", "high", NO_ID, []),
    (7, dict(name=UNFIT, passport=TWO_PASSPORTS), "no", "medium", NO_ID, []),
    (6, dict(name=["RAM SHARMA", "RAVI SHARMA"], phone=SAME_PHONE), "no", "medium", NO_FIRST, []),
    (6, dict(name=["OM SHARMA", "RAVI SHARMA"]), "no", "medium", NO_FIRST, []),
    # Yes, the definite match: the name, one identifier, and the address
    (15, dict(name=NAME, phone=SAME_PHONE, zip=SAME_ZIP), "yes", "high", YES_ADDRESS, [YES_ADDRESS + "; same mobile; same postal code; same name"]),
    (15, dict(name=NAME, email=SAME_EMAIL, zip=SAME_ZIP), "yes", "high", YES_ADDRESS, ["same email; same postal code"]),
    (15, dict(name=NAME, dob=SAME_DOB, zip=SAME_ZIP), "yes", "high", YES_ADDRESS, ["same birth date; same postal code"]),
    (15, dict(name=NAME, pan=SAME_PAN, city=SAME_CITY, state=SAME_STATE), "yes", "high", YES_ADDRESS, ["same PAN; same city and state"]),
    (15, dict(name=NAME, passport=SAME_PASSPORT, zip=SAME_ZIP), "yes", "high", YES_ADDRESS, ["same passport"]),
    (15, dict(name=NAME, aadhaar=SAME_AADHAAR, zip=SAME_ZIP), "yes", "high", YES_ADDRESS, ["same Aadhaar"]),
    (15, dict(name=NAME, licence=SAME_LICENCE, city=SAME_CITY, state=SAME_STATE), "yes", "high", YES_ADDRESS, ["same driving licence"]),
    (15, dict(name=NAME, voter=SAME_VOTER, zip=SAME_ZIP), "yes", "high", YES_ADDRESS, ["same voter ID"]),
    (15, dict(name=VARIANT, phone=SAME_PHONE, zip=SAME_ZIP), "yes", "high", YES_ADDRESS, ["listed variant of the name"]),
    (15, dict(name=VARIANT, email=SAME_EMAIL, city=SAME_CITY, zip=SAME_ZIP), "yes", "high", YES_ADDRESS, ["same email"]),
    (15, dict(name=NAME, phone=SAME_PHONE, zip=SAME_ZIP, city=["BANGALORE", "BENGALURU"]), "yes", "high", YES_ADDRESS, ["same postal code"]),
    (15, dict(name=INITIAL, dob=SAME_DOB, zip=SAME_ZIP, city=["BANGALORE", "BENGALURU"]), "yes", "high", YES_ADDRESS, ["name compatible (initials)"]),
    (15, dict(name=LONGER, phone=SAME_PHONE, city=SAME_CITY, state=SAME_STATE), "yes", "high", YES_ADDRESS, ["name compatible (middle name absent)"]),
    (15, dict(name=JOINED, email=SAME_EMAIL, zip=SAME_ZIP), "yes", "high", YES_ADDRESS, []),
    # the city and the state are enough, also with another postal code, but the reviewer is told
    (15, dict(name=NAME, phone=SAME_PHONE, city=SAME_CITY, state=SAME_STATE, zip=TWO_ZIPS), "yes", "high", YES_ADDRESS, ["same city and state", "different postal codes"]),
    # the full address
    (15, dict(name=NAME, phone=SAME_PHONE, line=SAME_LINE), "yes", "high", YES_ADDRESS, ["same address"]),
    (15, dict(name=NAME, phone=SAME_PHONE, line=["12 LAKE VIEW ROAD", "12 LAKE VIEW RD"], city=SAME_CITY), "yes", "high", YES_ADDRESS, ["same address"]),
    (14, dict(name=NAME, phone=SAME_PHONE, line=["12 LAKE VIEW ROAD", "12 LAKE VIEW RD"]), "maybe", "medium", NO_PLACE, []),
    (12, dict(name=NAME, phone=SAME_PHONE, line=["12 LAKE VIEW ROAD", "14 LAKE VIEW ROAD"], city=SAME_CITY), "yes", "medium", YES_MOBILE, ["same city"]),
    (15, dict(name=NAME, phone=SAME_PHONE, line=["12, Lake View Road", "12 LAKE VIEW ROAD"]), "yes", "high", YES_ADDRESS, ["same address"]),
    (14, dict(name=SIMILAR, aadhaar=SAME_AADHAAR, zip=SAME_ZIP), "maybe", "low", PARTIAL, ["same Aadhaar"]),
    (14, dict(name=NAME, phone=SAME_PHONE, line=SAME_LINE, zip=TWO_ZIPS), "maybe", "medium", NO_PLACE, ["different postal codes"]),
    (14, dict(name=NAME, phone=SAME_PHONE, line=SAME_LINE, city=["PUNE", "NAGPUR"]), "maybe", "medium", NO_PLACE, []),
    (14, dict(name=NAME, phone=SAME_PHONE, line=["PUNE ROAD", "PUNE ROAD"]), "maybe", "medium", NO_PLACE, []),
    # the address alone is never enough, however much of it is the same
    (14, dict(name=NAME, city=SAME_CITY, state=SAME_STATE), "maybe", "medium", PARTIAL, []),
    (14, dict(name=NAME, city=SAME_CITY, state=SAME_STATE, zip=SAME_ZIP, line=SAME_LINE, gender=["F", "F"]), "maybe", "medium", PARTIAL, []),
    (14, dict(name=NAME, city=SAME_CITY, state=SAME_STATE, zip=SAME_ZIP, dob=FAKE_DOB, phone=["9999999999", "9999999999"]), "maybe", "medium", PARTIAL, []),
    (14, dict(name=NAME, phone=SAME_PHONE, state=SAME_STATE), "maybe", "medium", NO_PLACE, []),
    (14, dict(name=NAME, phone=SAME_PHONE, city=["NA", "NA"], state=SAME_STATE, zip=FAKE_ZIP), "maybe", "medium", NO_PLACE, []),
    # an only similar name, or a conflict, still stops it
    (14, dict(name=SIMILAR, dob=SAME_DOB, phone=SAME_PHONE, zip=SAME_ZIP), "maybe", "low", PARTIAL, ["the first name is only similar"]),
    (14, dict(name=NAME, phone=SAME_PHONE, zip=SAME_ZIP, aadhaar=TWO_AADHAARS), "maybe", "low", MIXED, ["same mobile, but different valid Aadhaar numbers"]),
    (14, dict(name=NAME, dob=SAME_DOB, zip=SAME_ZIP, passport=TWO_PASSPORTS), "maybe", "low", MIXED, ["same birth date, but different valid passports"]),
    (7, dict(name=NAME, email=SAME_EMAIL, zip=SAME_ZIP, passport=TWO_PASSPORTS), "no", "medium", NO_ID, []),
    (8, dict(name=NAME, phone=SAME_PHONE, zip=SAME_ZIP, gender=TWO_GENDERS), "maybe", "low", MIXED, ["same mobile, but different gender"]),
    (4, dict(name=NAME, phone=SAME_PHONE, zip=SAME_ZIP, dob=TWO_DOBS), "no", "medium", NO_DOB, []),
    (15, dict(name=NAME, pan=SAME_PAN, zip=SAME_ZIP, voter=TWO_VOTERS), "yes", "high", YES_ADDRESS, ["the voter IDs differ"]),
    # Aadhaar, driving licence and voter ID
    (2, dict(name=NAME, pan=TWO_PANS, aadhaar=SAME_AADHAAR), "no", "low", NO_ID, ["although the name and Aadhaar agree"]),
    (3, dict(name=NAME, aadhaar=SAME_AADHAAR, dob=TWO_DOBS), "maybe", "low", MIXED, ["same Aadhaar, but different birth dates"]),
    (3, dict(name=NAME, voter=SAME_VOTER, dob=TWO_DOBS), "maybe", "low", MIXED, ["same voter ID, but different birth dates"]),
    (5, dict(name=FAMILY, aadhaar=SAME_AADHAAR), "maybe", "low", MIXED, ["same Aadhaar, but different first names"]),
    (5, dict(name=FAMILY, licence=SAME_LICENCE), "maybe", "low", MIXED, ["same driving licence, but different first names"]),
    (6, dict(name=FAMILY, aadhaar=TWO_AADHAARS), "no", "high", NO_FIRST, ["different valid Aadhaar numbers"]),
    (6, dict(name=FAMILY, phone=SAME_PHONE, dob=SAME_DOB, aadhaar=TWO_AADHAARS), "no", "high", NO_FIRST, []),
    (8, dict(name=NAME, aadhaar=SAME_AADHAAR, gender=TWO_GENDERS), "maybe", "low", MIXED, ["same Aadhaar, but different gender"]),
    (10, dict(name=LAST_NAME, licence=SAME_LICENCE), "maybe", "low", MIXED, ["same driving licence, but the names do not match well enough"]),
    (11, dict(name=NAME, dob=SAME_DOB, aadhaar=SAME_AADHAAR), "yes", "high", YES_DOB, ["same Aadhaar"]),
    (14, dict(name=NAME, aadhaar=SAME_AADHAAR), "maybe", "medium", OTHER_ID, ["same Aadhaar", "same name"]),
    (14, dict(name=NAME, licence=SAME_LICENCE), "maybe", "medium", OTHER_ID, ["same driving licence"]),
    (14, dict(name=SIMILAR, voter=SAME_VOTER), "maybe", "low", OTHER_ID, ["same voter ID", "the first name is only similar"]),
    # a different one stops every Yes; only PAN and passport give No
    (14, dict(name=NAME, pan=SAME_PAN, aadhaar=TWO_AADHAARS), "maybe", "low", MIXED, ["same PAN, but different valid Aadhaar numbers"]),
    (14, dict(name=NAME, dob=SAME_DOB, aadhaar=TWO_AADHAARS), "maybe", "low", MIXED, ["same birth date, but different valid Aadhaar numbers"]),
    (14, dict(name=NAME, phone=SAME_PHONE, city=SAME_CITY, licence=TWO_LICENCES), "maybe", "low", MIXED, ["same mobile, but different valid driving licences"]),
    (14, dict(name=NAME, dob=SAME_DOB, voter=TWO_VOTERS), "maybe", "low", MIXED, ["same birth date, but different valid voter IDs"]),
    (14, dict(name=NAME, aadhaar=TWO_AADHAARS), "maybe", "low", PARTIAL, ["different valid Aadhaar numbers"]),
    (9, dict(name=NAME, pan=SAME_PAN, licence=TWO_LICENCES), "yes", "high", YES_ID, ["the driving licences differ"]),
    # an Aadhaar that fails its check digit says nothing
    (14, dict(name=NAME, aadhaar=FAKE_AADHAAR), "maybe", "medium", PARTIAL, []),
    (9, dict(name=NAME, pan=SAME_PAN, aadhaar=["999941057059", "999971658847"]), "yes", "high", YES_ID, []),
    # everything else is Maybe
    (14, dict(name=NAME, email=SAME_EMAIL), "maybe", "medium", NO_PLACE, ["same email", "same name"]),
    (14, dict(name=NAME, phone=SAME_PHONE), "maybe", "medium", NO_PLACE, ["same mobile", "same name"]),
    (14, dict(name=NAME, phone=SAME_PHONE, email=SAME_EMAIL), "maybe", "medium", NO_PLACE, ["same mobile", "same email"]),
    (14, dict(name=NAME, phone=SAME_PHONE, zip=FAKE_ZIP), "maybe", "medium", NO_PLACE, []),
    (14, dict(name=NAME, phone=SAME_PHONE, zip=TWO_ZIPS), "maybe", "medium", NO_PLACE, ["different postal codes"]),
    (14, dict(name=NAME, phone=SAME_PHONE, zip=TWO_ZIPS, city=SAME_CITY), "maybe", "medium", NO_PLACE, ["different postal codes"]),
    (14, dict(name=NAME, phone=SAME_PHONE, city=["PUNE", "NAGPUR"]), "maybe", "medium", NO_PLACE, ["different cities"]),
    (14, dict(name=NAME, phone=SAME_PHONE, city=["NA", "NA"], district=SAME_CITY), "maybe", "medium", NO_PLACE, []),
    (14, dict(name=SIMILAR, phone=SAME_PHONE), "maybe", "low", FUZZY, ["same mobile", "the first name is only similar"]),
    (14, dict(name=SIMILAR, phone=SAME_PHONE, city=SAME_CITY, zip=SAME_ZIP), "maybe", "low", FUZZY, ["the first name is only similar"]),
    (14, dict(name=SIMILAR, email=SAME_EMAIL), "maybe", "low", FUZZY, ["same email"]),
    (14, dict(name=SIMILAR, phone=SAME_PHONE, dob=SAME_DOB, city=SAME_CITY), "maybe", "low", PARTIAL, ["same birth date", "the first name is only similar"]),
    (14, dict(name=LONGER, dob=SAME_DOB), "maybe", "medium", DOB_ONLY, ["same birth date", "name compatible (middle name absent)"]),
    (14, dict(name=LAST_SIMILAR, dob=SAME_DOB), "maybe", "medium", PARTIAL, ["the full names are not the same"]),
    (14, dict(name=LONGER, phone=SAME_PHONE, city=SAME_CITY), "maybe", "medium", NO_REAL_DOB, ["same mobile", "name compatible (middle name absent)"]),
    (14, dict(name=NAME, dob=SAME_DOB, passport=TWO_PASSPORTS), "maybe", "low", MIXED, ["same birth date, but different valid passports"]),
    (14, dict(name=NAME, dob=["1984-05-12", "1984-12-05"]), "maybe", "medium", PARTIAL, []),
    (14, dict(name=NAME, dob=FAKE_DOB), "maybe", "medium", PARTIAL, ["same name"]),
    (14, dict(name=NAME), "maybe", "medium", PARTIAL, ["no PAN, passport, mobile or email matches", "same name"]),
    (14, dict(name=NAME, city=SAME_CITY, zip=SAME_ZIP), "maybe", "medium", PARTIAL, []),
    (14, dict(name=SIMILAR, dob=SAME_DOB, gender=["F", "F"]), "maybe", "low", PARTIAL, ["the first name is only similar"]),
    (14, dict(name=LAST_NAME, phone=SAME_PHONE), "maybe", "low", PARTIAL, ["same mobile, but the names do not match well enough"]),
    (14, dict(), "maybe", "low", PARTIAL, ["a name is missing"]),
]


@needs_node
@pytest.mark.parametrize("rule,given,decision,confidence,sop,words", RULES, ids=[f"{r[0]}-{'-'.join(r[1])}-{i}" for i, r in enumerate(RULES)])
def test_each_rule_of_the_design(rule, given, decision, confidence, sop, words):
    got = judge(**given)
    assert (got["rule"], got["decision"], got["confidence"]) == (rule, decision, confidence), got
    assert got["reasons"][0] == sop
    for word in words:
        assert word in "; ".join(got["reasons"])


@needs_node
@pytest.mark.parametrize("weak", [
    dict(name=SIMILAR), dict(name=SIMILAR, dob=SAME_DOB), dict(name=SIMILAR, dob=SAME_DOB, gender=["F", "F"]),
    dict(name=SIMILAR, phone=["9999999999", "9999999999"]), dict(name=SIMILAR, phone=["01123456", "01123456"]),
    dict(name=SIMILAR, email=["NA", "NA"]), dict(name=SIMILAR, email=["none given", "none given"]),
    dict(name=SIMILAR, pan=["UNKNOWN", "UNKNOWN"]), dict(name=SIMILAR, pan=["ABC123", "ABC123"]),
    dict(name=SIMILAR, passport=["0", "0"], dob=FAKE_DOB),
    dict(name=SIMILAR, phone=SAME_PHONE), dict(name=SIMILAR, email=SAME_EMAIL),
    dict(name=SIMILAR, phone=SAME_PHONE, email=SAME_EMAIL, dob=SAME_DOB, city=SAME_CITY, zip=SAME_ZIP)
])
def test_a_similar_first_name_without_an_id_never_gives_yes(weak):
    got = judge(**weak)
    assert got["decision"] == "maybe" and got["confidence"] == "low"


COMPATIBLE = [
    # name 1, name 2, how the names are compatible ("" = they are not)
    ("R KUMAR SHARMA", "RAVI KUMAR SHARMA", "initials"),
    ("R K SHARMA", "RAVI KUMAR SHARMA", "initials"),
    ("R.K. SHARMA", "RAVI KUMAR SHARMA", "initials"),
    ("RAVI K SHARMA", "RAVI KUMAR SHARMA", "initials"),
    ("RAVI K SHARMA", "R KUMAR SHARMA", "initials"),
    ("RAVI SHARMA", "RAVI KUMAR SHARMA", "middle name absent"),
    ("RAVI SHARMA", "RAVI MOHAN KUMAR SHARMA", "middle name absent"),
    ("R SHARMA", "RAVI KUMAR SHARMA", "initials, middle name absent"),
    ("RAVI SHARMA", "R K SHARMA", "initials, middle name absent"),
    ("M SALIM KHAN", "MOHAMMED SALIM KHAN", "initials"),
    ("MOHD KHAN", "MOHAMMED SALIM KHAN", "middle name absent"),
    ("MR R SHARMA STAFF", "RAVI SHARMA S/O MOHAN", "initials"),
    ("RK SHARMA", "RAVI KUMAR SHARMA", "initials"),        # initials written together
    ("RK SHARMA", "RAVI K SHARMA", "initials"),
    ("RK SHARMA", "R KUMAR SHARMA", "initials"),
    ("RK SHARMA", "R.K. SHARMA", "initials"),
    ("RKM SHARMA", "RAVI KUMAR MOHAN SHARMA", "initials"),
    ("R KM SHARMA", "RAVI KUMAR MOHAN SHARMA", "initials"),
    ("RK SHARMA", "RAVI MOHAN KUMAR SHARMA", "initials, middle name absent"),
    ("MR RK SHARMA STAFF", "RAVI KUMAR SHARMA S/O MOHAN", "initials"),
    ("SK SHARMA", "SURESH KUMAR SHARMA", "initials"),
    ("SK KHAN", "SHAIKH KARIM KHAN", "middle name absent"),   # SK is SHAIKH here, so it stays whole
    ("RK SHARMA", "RAVI SHARMA", ""),                      # K fits no given name
    ("RK SHARMA", "RAVI KR SHARMA", "initials"),           # KR is KUMAR
    ("MA KHAN", "MD ASLAM KHAN", "initials"),              # MD is MOHAMMED
    ("RKS SHARMA", "RAVI KUMAR SHARMA", ""),               # S would be the surname
    ("KR SHARMA", "RAVI KUMAR SHARMA", ""),                # another order
    ("RK SHARMA", "RAVI KUMAR PATEL", ""),
    ("RAVI RK", "RAVI RAMESH KUMAR", ""),                  # in the place of the surname
    ("RAM SHARMA", "RAVI SHARMA", ""),                     # short real names are never split
    ("RAM SHARMA", "RAVI ANIL MOHAN SHARMA", ""),
    ("OM SHARMA", "ONKAR MOHAN SHARMA", ""),
    ("RAMU SHARMA", "RAVI ANIL MOHAN UDAY SHARMA", ""),    # four letters
    ("K SHARMA", "RAVI KUMAR SHARMA", ""),                 # K fits the middle name, not the first
    ("RAVI M SHARMA", "RAVI KUMAR SHARMA", ""),            # the middle initial does not fit
    ("RAVI K M SHARMA", "RAVI MOHAN KUMAR SHARMA", ""),    # the initials are in another order
    ("RAVI MOHAN SHARMA", "RAVI KUMAR SHARMA", ""),        # two different middle names
    ("R SHARMA", "RAVI PATEL", ""),
    ("R SHRIVASTAVA", "RAVI SHRIVASTAV", ""),              # the surname is only similar
    ("RAVI KUMAR S", "RAVI KUMAR SHARMA", ""),             # the surname is an initial
    ("R KUMAR S", "RAVI KUMAR S", ""),
    ("RAVI KUMAR", "RAVI KUMAR SHARMA", ""),               # the surname is missing
    ("RAVI", "RAVI SHARMA", ""),
    ("LAXMI IYER", "LAKSHMI NARAYAN IYER", ""),            # the first name is only similar
    ("S DEVI", "SITA DEVI", ""),                           # DEVI is an optional word, not a surname
]


@needs_node
@pytest.mark.parametrize("one,two,how", COMPATIBLE, ids=[f"{a}-{b}" for a, b, _ in COMPATIBLE])
def test_which_names_are_compatible(one, two, how):
    for pair in ([one, two], [two, one]):
        got = judge(name=pair, dob=SAME_DOB, phone=SAME_PHONE, city=SAME_CITY)
        assert (got["rule"] == 13 and got["decision"] == "yes" and got["confidence"] == "medium") == bool(how), got
        assert f"name compatible ({how})" in got["reasons"] if how else got["decision"] != "yes" and "name compatible" not in "; ".join(got["reasons"])


@needs_node
def test_placeholders_are_not_evidence_for_or_against():
    plain = judge(name=NAME)
    assert judge(name=NAME, dob=["1900-01-01", "1984-05-12"], gender=["0", "F"], phone=["0000000000", "9812345670"]) == plain
    assert judge(name=NAME, dob=FAKE_DOB, gender=["0", "0"]) == plain
    for given in (dict(pan=["AAAAA0000A", "AAAAA0000A"]), dict(pan=["AAAAA0000A", "ABCPK1234L"]), dict(passport=["K0000000", "K0000000"]),
                  dict(aadhaar=["1234 5678 9012", "123456789012"]), dict(dob=["01-01-1970", "1970-01-01"]), dict(phone=["8888888888", "8888888888"]),
                  dict(phone=["98765", "98765"]), dict(email=["na@post.invalid", "na@post.invalid"]), dict(email=["ravi@example.com", "ravi@example.com"]),
                  dict(voter=["ABX0000000", "ABX0000000"]), dict(licence=["MH0000000000000", "MH0000000000000"]),
                  dict(pan=["ABCDE1234F", "ABCDE1234F"]), dict(phone=["9876543210", "+91 98765 43210"]), dict(licence=["N.A.", "NA"])):
        assert judge(name=NAME, **given) == plain, given


@needs_node
def test_a_placeholder_name_is_not_a_name():
    for name in (["TEST", "TEST"], ["NA", "NA"], ["UNKNOWN", "RAVI NAIR"], ["TEST TEST", "TEST TEST"]):
        assert judge(name=name, pan=SAME_PAN) == judge(name=["", ""], pan=SAME_PAN), name
    # in a file with one column for each part, a placeholder part is left out
    got = page("""const columns = ["XYZNAME|theFirst", "XYZNAME|theLast", "PAN|numValue"];
        const pair = (one, two) => { const p = { members: [{ values: [...one, "ABCPK1234L"] }, { values: [...two, "ABCPK1234L"] }] };
          return suggest.suggest(rules, rules.fieldsOf(columns), p); };
        return [pair(["RAVI", "NA"], ["RAVI", "NA"]), pair(["RAVI", ""], ["RAVI", ""]), pair(["NA", "NAIR"], ["NA", "NAIR"]), pair(["", "NAIR"], ["", "NAIR"])];""")
    assert got[0] == got[1] and got[0]["decision"] == "yes"
    assert got[2] == got[3] and got[2]["decision"] == "maybe"


@needs_node
def test_the_same_gender_says_nothing():
    for given in (dict(name=NAME), dict(name=NAME, dob=SAME_DOB), dict(name=FAMILY, phone=SAME_PHONE), dict(gender=["", ""])):
        assert judge(**{**given, "gender": ["F", "F"]}) == judge(**{**given, "gender": ["", ""]})


# In parts, so that a slow computer stays far from the time limit of one run.
SOP_PARTS = 16


@needs_node
@pytest.mark.parametrize("part", range(SOP_PARTS))
def test_one_part_of_every_suggestion_follows_the_sop(part):
    judged, _, bad, turned, _, _ = sop_part(part)
    assert (judged, bad, turned) == (86400 // SOP_PARTS, [], 0)


@functools.lru_cache(maxsize=None)                            # each part runs once, for its own test and for the total
def sop_part(part):
    script = PAIR + """
const PART = %PART%, PARTS = %PARTS%;
const choices = {
  pan: [["", ""], ["ABCPK1234L", "ABCPK1234L"], ["ABCPK1234L", "ZZTPM9876Q"], ["NA", "NA"], ["ABC", "ABC"]],
  passport: [["", ""], ["K1234567", "K1234567"], ["K1234567", "M7654321"]],
  dob: [["", ""], ["1984-05-12", "1984-05-12"], ["1984-05-12", "1991-11-30"], ["1900-01-01", "1900-01-01"], ["1984-05-12", "1984-12-05"]],
  gender: [["", ""], ["M", "M"], ["M", "F"], ["0", "0"]],
  phone: [["", ""], ["9812345670", "919812345670"], ["9812345670", "9712345671"], ["9999999999", "9999999999"]],
  email: [["", ""], ["RAVI.K@POST.INVALID", "ravi.k@post.invalid"], ["NA", "NA"], ["a@b.co", "c@d.co"]],
  name: [["", ""], ["RAVI KUMAR CODE 771", "RAVI KUMAR"], ["LAXMI IYER", "LAKSHMI IYER"], ["MOHD KHAN", "MD KHAN"], ["RAVI SHAH", "MEENA SHAH"],
    ["RAVI SHAH HUF", "RAVI SHAH"], ["R SHAH", "RAVI SHAH"], ["RAMESH SHAH", "RAJESH SHAH"], ["ANITA DEVI", "ANITA"], ["RAVI S/O MOHAN", "RAVI"],
    ["RAVI SHAH", "RAVI KUMAR SHAH"], ["RK SHAH", "RAVI KUMAR SHAH"], ["RK SHAH", "MEENA SHAH"], ["RAM SHAH", "RAVI SHAH"],
    ["RAVI SHAH MRS MEENA SHAH", "RAVI SHAH"], ["RAVI SHAH", "RAVI SHAH MEENA"],
    ["RAVI & MEENA SHAH", "RAVI SHAH"], ["RAVI", "RAVI SHAH"]]
};
// The five ways to Yes and the grounds for No, written out again from the SOP. The names by their place in the list above.
const PLACES = [{}, { city: ["PUNE", "PUNE"], zip: ["411001", "411001"] }, { city: ["NA", "NA"], zip: ["000000", "000000"], district: ["PUNE", "PUNE"] },
  { city: ["PUNE", "PUNE"], state: ["GOA", "GOA"] }, { city: ["PUNE", "PUNE"] }];
const sameName = [1, 3, 8, 9], fuzzy = [2], compatible = [6, 10, 11], couldBeInitials = [11, 12], otherFirst = [4, 7, 13];
let list = [{}];
for (const k of Object.keys(choices)) list = list.flatMap((g) => choices[k].map((v, i) => ({ ...g, [k]: v, ["i" + k]: i })));
const bad = [], seen = new Set(), checked = { addressOnly: 0, definite: 0, fuzzyContact: 0, noPlace: 0, noDob: 0, dobOnly: 0, compatibleYes: 0, initialsNo: 0, otherNo: 0, otherMaybe: 0, joint: 0 };
let yes = 0, judged = 0;
list.forEach((given, at) => {
  if (at % PARTS !== PART) return;
  judged += 1;
  given.place = (at + Math.floor(at / 7)) % 5; Object.assign(given, { city: ["", ""], zip: ["", ""], district: ["", ""], state: ["", ""] }, PLACES[given.place]);
  const got = judge(given), text = got.reasons.join("; ").toUpperCase();
  seen.add(got.rule);
  const { ipan, ipassport, idob, iphone, iemail, iname, place } = given, id = ipan === 1 || ipassport === 1, named = sameName.includes(iname);
  const contact = iphone === 1 || iemail === 1, address = place === 1 || place === 3, city = address || place === 4;
  const allowed = id || (named && idob === 1) || (named && contact && city);
  const fourth = compatible.includes(iname) && idob === 1 && (contact || city);
  const definite = (named || compatible.includes(iname)) && address && (id || idob === 1 || contact);
  if (got.decision === "yes") { yes += 1; if (!allowed && !fourth && !definite) bad.push(["yes", given]); }
  if (definite && ipan !== 2 && ipassport !== 2 && idob !== 2 && given.igender !== 2) {
    checked.definite += 1; if (got.decision !== "yes" || got.confidence !== "high" || got.rule !== 15) bad.push(["definite", given, got]);
  }
  // A joint or spouse name is always No, High, with the note for the MDM team. No other pair gets the note.
  // A marker is enough. Without one: another given name and different genders, and never for a surname more.
  const joint = iname === 14 || iname === 16 || (iname === 15 && given.igender === 2);
  if (joint && (ipan === 1) !== text.includes("SAME PAN - LIKELY THE PRIMARY HOLDER'S")) bad.push(["primary holder", given, got]);
  if (joint) checked.joint += 1;
  if (joint !== (got.decision === "no" && got.confidence === "high" && got.rule === 16) || joint !== text.endsWith("APPLY FALSE POSITIVE FILTER IN MDM")) bad.push(["joint", given, got]);
  const never = (what, holds) => { if (holds) { checked[what] += 1; if (got.decision === "yes") bad.push([what, given]); } };
  never("addressOnly", !id && idob !== 1 && !contact && city);
  never("fuzzyContact", !id && fuzzy.includes(iname) && (iphone === 1 || iemail === 1));
  never("noPlace", !id && idob !== 1 && contact && !city);
  never("noDob", !id && compatible.includes(iname) && idob !== 1 && !address);
  never("dobOnly", !id && compatible.includes(iname) && idob === 1 && !contact && !city);
  if (fourth && !id && ipan !== 2 && ipassport !== 2 && given.igender !== 2) {
    checked.compatibleYes += 1; if (got.decision !== "yes" || got.confidence !== (address ? "high" : "medium")) bad.push(["compatible", given, got]);
  }
  const conflict = ipan === 2 || idob === 2 || ipassport === 2;
  if (couldBeInitials.includes(iname) && !conflict) { checked.initialsNo += 1; if (got.decision === "no") bad.push(["initials gave No", given]); }
  // Different first names give No, unless the real birth date and the mobile or email are both the same.
  if (otherFirst.includes(iname) && !conflict && !id) {
    const both = idob === 1 && contact; checked[both ? "otherMaybe" : "otherNo"] += 1;
    if (both ? got.decision !== "maybe" || got.confidence !== "low" : got.decision !== "no") bad.push(["other first name", given, got]);
  }
  if ((ipan === 2 || (idob === 2 && !id) || (ipassport === 2 && ipan !== 1 && idob !== 1)) && got.decision !== "no") bad.push(["conflict", given]);
  if (!/^(SOP (Yes|No|Maybe): |Not in the SOP, so Maybe: )/.test(got.reasons[0]) || !got.reasons[0].includes({ yes: "Yes", no: "No", maybe: "Maybe" }[got.decision])) bad.push(["sop", given, got]);
  if (!text || KEYS.some((k) => (given[k] || []).some((v) => v.length > 2 && v.split(/[^A-Z0-9@.]+/i).some((w) => w.length > 2 && !["HUF", "CODE"].includes(w) && text.includes(w.toUpperCase()))))) bad.push(["value", given, text]);
});
let turned = 0;
for (let i = 0; i < list.length; i += 13) {
  if (i % PARTS !== PART) continue;
  const other = Object.fromEntries(Object.entries(list[i]).map(([k, v]) => [k, Array.isArray(v) ? [...v].reverse() : v]));
  if (JSON.stringify(judge(list[i])) !== JSON.stringify(judge(other))) turned += 1;
}
return [judged, yes, bad.slice(0, 3), turned, [...seen], checked];"""
    return page(script.replace("%PARTS%", str(SOP_PARTS)).replace("%PART%", str(part)))


@needs_node
def test_every_suggestion_follows_the_sop_and_no_reason_holds_a_value():
    """What the 16 parts found, added up. Together they judge every pair once."""
    judged, yes, bad, turned, seen, checked = zip(*map(sop_part, range(SOP_PARTS)))
    assert (sum(judged), sum(bad, []), sum(turned), sorted(set(sum(seen, [])))) == (86400, [], 0, list(range(1, 17)))
    total = {what: sum(run[what] for run in checked) for what in checked[0]}
    assert sum(yes) > 0 and min(total.values()) >= 100, f"each ban, and the ways four and five, were really tried: {total}"


@needs_node
def test_every_mix_of_the_ids_the_name_and_the_address():
    """The whole decision, written out a second time, for the identifiers that are not in the test above."""
    got = page(PAIR + """
const N = ["", ""];
const choices = {
  pan: [N, ["ABCPK1234L", "ABCPK1234L"], ["ABCPK1234L", "ZZTPM9876Q"]],
  aadhaar: [N, ["999941057058", "9999 4105 7058"], ["999941057058", "999971658847"], ["999941057059", "999941057059"]],
  voter: [N, ["ABX1234567", "ABX1234567"], ["ABX1234567", "ZRT7654321"]],
  licence: [N, ["MH1220110012345", "MH1220110012345"], ["MH1220110012345", "KA0520150054321"]],
  dob: [N, ["1984-05-12", "1984-05-12"], ["1984-05-12", "1991-11-30"]],
  email: [N, ["ravi@post.invalid", "ravi@post.invalid"]],
  name: [["RAVI SHAH", "RAVI SHAH"], ["R SHAH", "RAVI SHAH"], ["LAXMI SHAH", "LAXMY SHAH"], ["RAVI SHAH", "MEENA SHAH"]],
  zip: [N, ["411001", "411001"], ["411001", "400001"]]
};
let list = [{}];
for (const k of Object.keys(choices)) list = list.flatMap((g) => choices[k].map((v, i) => ({ ...g, [k]: v, ["i" + k]: i })));
const bad = [], count = { yes: 0, no: 0, maybe: 0 };
for (const g of list) {
  const [pan, aadhaar, voter, licence, dob, email, name, zip] = Object.keys(choices).map((k) => g["i" + k]);
  const id = pan === 1 || aadhaar === 1 || voter === 1 || licence === 1, other = name === 3, good = name < 2;
  const idsDiffer = aadhaar === 2 || (!id && (voter === 2 || licence === 2)), anyDiffers = aadhaar === 2 || voter === 2 || licence === 2;
  const want = pan === 2 ? "no" : dob === 2 ? (id ? "maybe" : "no") : other ? (id || (dob === 1 && email === 1 && !anyDiffers) ? "maybe" : "no")
    : idsDiffer ? "maybe" : pan === 1 ? "yes" : good && zip === 1 && (id || dob === 1 || email === 1) ? "yes"
    : name === 0 && dob === 1 ? "yes" : name === 1 && dob === 1 && email === 1 ? "yes" : "maybe";
  const got = judge(g); count[got.decision] += 1;
  if (got.decision !== want) bad.push([want, g, got]);
}
return [list.length, bad.slice(0, 3), Object.values(count).every((n) => n > 1000)];""")
    assert got == [7776, [], True]


@needs_node
def test_name_columns_are_read_as_one_name():
    got = page("""
const judge = (columns, one, two) => { const s = suggest.suggest(rules, rules.fieldsOf(columns), { members: [{ values: one }, { values: two }] }); return [s.rule, s.decision, s.confidence, s.reasons.join("; ")]; };
const parts = ["XYZNAME|theFirst", "XYZNAME|theMiddle", "XYZNAME|theLast", "XYZPHONE|telValue", "XYZADDRESS|city"], mobile = "9812345670";
return [
  judge(parts, ["RAVI", "", "SHARMA", mobile, "PUNE"], ["RAVI", "", "SHARMA", mobile, "PUNE"]),
  judge(parts, ["RAVI", "", "SHARMA", mobile, "PUNE"], ["RAVI", "KUMAR", "SHARMA", mobile, "PUNE"]),
  judge(parts, ["RAVI", "", "SHARMA", mobile, "PUNE"], ["RAVI", "", "PATEL", mobile, "PUNE"]),
  judge(parts, ["RAVI", "", "SHARMA", mobile, "PUNE"], ["MEENA", "", "SHARMA", mobile, "PUNE"]),
  judge(parts, ["", "", "SHARMA", mobile, "PUNE"], ["MEENA", "", "PATEL", mobile, "PUNE"]),
  judge(["XYZNAME|theLast", "XYZNAME|theFirst", "XYZPHONE|telValue", "XYZADDRESS|city"], ["SHARMA", "LAXMI", mobile, "PUNE"], ["SHARMA", "LAKSHMI", mobile, "PUNE"]),
  judge(["FATHERNAME|theFirst", "XYZNAME|theFirst", "XYZPHONE|telValue", "XYZADDRESS|city"], ["MOHAN SHARMA", "RAVI SHARMA", mobile, "PUNE"], ["SURESH PATEL", "RAVI SHARMA", mobile, "PUNE"]),
  judge(["XYZPHONE|telValue", "MOBILE|telValue", "XYZNAME|theFirst", "XYZADDRESS|city"], ["9712345671", mobile, "RAVI SHARMA", "PUNE"], [mobile, mobile, "RAVI SHARMA", "PUNE"]),
  judge(["XYZPHONE|telValue", "XYZNAME|theFirst", "NOMINEEADDRESS|city"], [mobile, "RAVI SHARMA", "PUNE"], [mobile, "RAVI SHARMA", "PUNE"])
];""")
    assert [g[:3] for g in got] == [[12, "yes", "medium"], [14, "maybe", "medium"], [14, "maybe", "low"], [6, "no", "medium"], [14, "maybe", "low"],
                                    [14, "maybe", "low"], [12, "yes", "medium"], [12, "yes", "medium"], [14, "maybe", "medium"]]
    assert "a name is missing" in got[4][3]


@needs_node
@pytest.mark.parametrize("columns,one,two", [
    (["XYZNAME|theFirst", "NOMINEE|birthOn"], ["RAVI SHARMA", "1984-05-12"], ["RAVI SHARMA", "1984-05-12"]),
    (["XYZNAME|theFirst", "NOMINEE|birthOn"], ["RAVI SHARMA", "1984-05-12"], ["RAVI SHARMA", "1991-11-30"]),
    (["XYZNAME|theFirst", "SPOUSEPAN|PAN"], ["RAVI SHARMA", "ABCPK1234L"], ["RAVI SHARMA", "ABCPK1234L"]),
])
def test_the_columns_of_a_relative_are_not_evidence(columns, one, two):
    got = page(f"return suggest.suggest(rules, rules.fieldsOf({json.dumps(columns)}), {{ members: [{{ values: {json.dumps(one)} }}, {{ values: {json.dumps(two)} }}] }});")
    assert [got["rule"], got["decision"]] == [14, "maybe"]


COMPARED = """const file = reader.open(bytes()), columns = file.attributes.map((a) => a.name), counts = {};
for (const p of file.pairs.filter((x) => x.decision)) { const s = suggest.suggest(rules, rules.fieldsOf(columns), p); const key = s.decision === p.decision ? "agree" : p.decision + " in the file: " + s.reasons.filter((r) => /^SOP|first name|full names|compatible/.test(r)).join("; "); counts[key] = (counts[key] || 0) + 1; }
return counts;"""


@needs_node
def test_batch_a_differs_only_where_the_sop_asks_for_more():
    assert page(COMPARED, A_REVIEWED) == {
        "agree": 114,
        f"yes in the file: {NO_PLACE}": 6,
    }


@needs_node
def test_batch_b_agrees_in_every_decided_pair():
    assert page(COMPARED, B) == {"agree": 40}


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
    assert "114 of 120 agree" in got[0] and got[1] == "95%" and len(got[2]) == 2 and got[3] is False
    assert "Suggested Yes4800" in got[2][0] and "Suggested No0420" in got[2][0] and "Suggested Maybe6024" in got[2][0]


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
    places = [index.index(name) for name in ("pair-fields.js", "pair-rules.js", "pair-suggest.js", "pair-report.js", "pair-review.js")]
    assert places == sorted(places)
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "suggest: window.OpenProfilePairSuggest" in app and "report: window.OpenProfilePairReport" in app
    for name in ("pair-suggest.js", "pair-report.js"):
        data = (STATIC / name).read_bytes()
        assert data.isascii() and data.count(b"\r\n") == data.count(b"\n") == data.count(b"\r")
        code = data.decode("ascii")
        for word in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "localStorage", "sessionStorage", "indexedDB", "https:"):
            assert word not in code


# ---- values without a letter or a digit, and documents that are issued again

@needs_node
def test_punctuation_in_any_field_is_never_evidence():
    """A comma in the city and the state of both members used to count as the same address: Yes, High."""
    base = {"name": NAME, "phone": SAME_PHONE}
    fields = ["pan", "passport", "dob", "gender", "email", "city", "zip", "district", "aadhaar", "licence", "voter", "state", "line"]
    marks = [",", ".", "-", "--", "/", "*", ", , ,"]
    got = judged(base, {**base, "city": [",", ","], "state": [",", ","]}, *({**base, f: [m, m]} for f in fields for m in marks),
                 *({**base, f: [m, "X1"]} for f in ("licence", "city", "state") for m in marks))
    assert got[0] == ["maybe", "medium"]
    assert [g for g in got if g != got[0]] == []


@needs_node
@pytest.mark.parametrize("strong", [{"pan": SAME_PAN}, {"aadhaar": SAME_AADHAAR}, {"pan": SAME_PAN, "aadhaar": SAME_AADHAAR}], ids=["pan", "aadhaar", "both"])
def test_another_passport_licence_or_voter_id_never_weakens_a_match_on_a_strong_id(strong):
    """Rule G4: these documents are issued again with a new number."""
    others = [{"passport": TWO_PASSPORTS}, {"licence": TWO_LICENCES}, {"voter": TWO_VOTERS}, {"passport": TWO_PASSPORTS, "licence": TWO_LICENCES, "voter": TWO_VOTERS}]
    for more in ({}, {"dob": SAME_DOB}, {"phone": SAME_PHONE}, {"zip": ["411001", "411001"]}):
        base = {"name": NAME, **strong, **more}
        got = judged(base, *({**base, **other} for other in others))
        assert got == [got[0]] * 5
        assert got[0][0] == "yes" or "pan" not in strong


@pytest.mark.parametrize("kind, two", [("pan", TWO_PANS), ("aadhaar", TWO_AADHAARS)])
def test_a_different_pan_or_aadhaar_always_counts_as_a_conflict(kind, two):
    """Only a different passport, licence or voter ID is ignored beside a matching strong ID. A different
    PAN gives No; a different Aadhaar holds back every Yes."""
    strong = {"pan": {"passport": SAME_PASSPORT, "aadhaar": SAME_AADHAAR}, "aadhaar": {"pan": SAME_PAN, "passport": SAME_PASSPORT}}[kind]
    beside = [{}, *({key: value} for key, value in strong.items()), strong]
    base = {"name": NAME, "dob": SAME_DOB, "phone": SAME_PHONE, "zip": ["411001", "411001"]}
    assert {got[0] for got in judged(*({**base, **ids} for ids in beside))} == {"yes"}
    assert {got[0] for got in judged(*({**base, **ids, kind: two} for ids in beside))} == {"no" if kind == "pan" else "maybe"}
