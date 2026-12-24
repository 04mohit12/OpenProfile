"""Sample Pair Manager: field types (section 4 of docs/design-pair-review.md).

The rules read the type of a field, never its column name. The files of the two made-up
clients here have other column names than the usual ones. All values are made up.
"""
from __future__ import annotations

import json
import re

import pytest

from test_pair_review import STATIC, page
from test_pair_suggest import FAMILY, NAME, SAME_DOB, SAME_PAN, SAME_PHONE, TWO_DOBS, TWO_GENDERS, TWO_PANS, WIFE

# The same person fields, as three systems name them. The second and third are the made-up clients.
TYPES = ["first_name", "pan", "dob", "gender", "phone", "city", "state", "postal", "address"]
USUAL = ["XYZNAME|theFirst", "PAN|numValue", "DOB|dayText", "GENDER|oneText", "XYZPHONE|telValue", "XYZADDRESS|city", "XYZADDRESS|state", "XYZADDRESS|postalcode", "XYZADDRESS|address1"]
NORTHWIND = ["CUST_FULL_NM", "TAX_REF", "BORN_ON", "SX", "CONTACT_NO", "TOWN", "REGION", "PIN", "STREET"]
BLUEPEAK = ["a", "b", "c", "d", "e", "f", "g", "h", "i"]
# Names that say something else than the type. The type must win.
MISLEADING = ["PAN|city", "XYZNAME|x", "PHONE", "STATE", "DOB|dayText", "GENDER", "EMAIL", "PASSPORT|numValue", "FATHER_NAME"]

PLACE = {"city": ["PUNE", "PUNE"], "state": ["MAHARASHTRA", "MAHARASHTRA"]}
PAIRS = [
    {"first_name": NAME, "pan": SAME_PAN}, {"first_name": NAME, "pan": TWO_PANS}, {"first_name": NAME, "dob": SAME_DOB, "phone": SAME_PHONE},
    {"first_name": NAME, "dob": TWO_DOBS}, {"first_name": FAMILY, "phone": SAME_PHONE}, {"first_name": WIFE, "phone": SAME_PHONE},
    {"first_name": NAME, "phone": SAME_PHONE, **PLACE}, {"first_name": NAME, "phone": SAME_PHONE, "postal": ["411001", "411001"]},
    {"first_name": NAME, "phone": SAME_PHONE, "address": ["12 LAKE ROAD PUNE", "12 LAKE ROAD PUNE"]},
    {"first_name": NAME, "pan": SAME_PAN, "gender": TWO_GENDERS}, {"phone": SAME_PHONE}, {},
]

JUDGE = """
const judge = (fields, given) => {
  const pair = { members: [0, 1].map((m) => ({ values: fields.map((f) => (given[f.type] ? given[f.type][m] : "")) })) };
  const results = rules.comparePair(fields, pair);
  return [suggest.suggest(rules, fields, pair, results), results.map(({ column, ...rest }) => rest)];
};
"""


def test_the_rules_do_not_read_column_names():
    got = page(JUDGE + f"""return {json.dumps([USUAL, NORTHWIND, BLUEPEAK, MISLEADING])}.map((names) => {{
        const fields = names.map((name, i) => ({{ name, type: {json.dumps(TYPES)}[i], relative: false }}));
        return {json.dumps(PAIRS)}.map((given) => judge(fields, given)); }});""")
    assert got[1] == got[0] and got[2] == got[0] and got[3] == got[0]
    assert {s["decision"] for s, _ in got[0]} == {"yes", "no", "maybe"}


def test_the_rules_hold_no_words_of_column_names():
    source = "".join((STATIC / name).read_text(encoding="utf-8") for name in ("pair-rules.js", "pair-suggest.js"))
    assert not re.search(r"theFirst|numValue|XYZNAME|XYZADDRESS|PHNUMBER|DISTRICT/|/CITY|/STATE|NOMINEE|\\.column\\b", source)


@pytest.mark.parametrize("names, types", [
    (USUAL, ["first_name", "pan", "dob", "gender", "phone", "city", "state", "postal", "address"]),
    (["XYZNAME|theMiddle", "XYZNAME|theLast", "SURNAME", "FAMILY_NAME", "NAME"], ["middle_name", "last_name", "last_name", "last_name", "full_name"]),
    (["XYZADDRESS|district", "XYZADDRESS|subdistrict", "KYC|numValue", "DL|numValue", "SOMETHING|else", "CITYINFO|state"], ["district", "district", "kyc", "licence", "other", "state"]),
], ids=["usual", "names", "more"])
def test_a_type_is_suggested_from_the_column_name(names, types):
    assert page(f"return rules.fieldsOf({json.dumps(names)}).map((f) => f.type);") == types


def test_columns_about_a_relative_are_marked_and_say_nothing_about_the_person():
    got = page(JUDGE + """const fields = rules.fieldsOf(["FATHER_NAME", "NOMINEE|birthOn", "XYZNAME|theFirst"]);
        const own = fields.map((f) => ({ ...f, relative: false }));
        const given = { full_name: ["RAVI SHARMA", "RAVI SHARMA"], dob: ["1984-05-12", "1991-11-30"], first_name: ["RAVI SHARMA", "RAVI SHARMA"] };
        return [fields.map((f) => f.relative), judge(fields, given)[0].decision, judge(own, given)[0].decision];""")
    assert got == [[True, True, False], "maybe", "no"]


def test_a_column_that_is_not_used_is_never_evidence():
    got = page(JUDGE + """const fields = [{ name: "A", type: "full_name", relative: false }, { name: "B", type: "unused", relative: false }];
        return judge(fields, { full_name: ["RAVI SHARMA", "RAVI SHARMA"], unused: ["ABCPK1234L", "ABCPK1234L"] })[1].map((r) => [r.state, r.note]);""")
    assert got == [["exact", ""], ["none", "column not used"]]


def test_every_type_has_a_label_and_a_role_the_rules_know():
    got = page("""return Object.entries(fieldTypes.FIELD_TYPES).map(([id, t]) => [id, t.label, t.role, rules.compareValues(t.role, "ZZ", "QQ").state, fieldTypes.TYPE_WORDS.every((w) => w[0] in fieldTypes.FIELD_TYPES)]);""")
    roles = {"name", "pan", "aadhaar", "passport", "licence", "voter", "kyc", "dob", "gender", "phone", "email", "address", "place", "postal", "other", "unused"}
    assert {row[2] for row in got} == roles and len({row[1] for row in got}) == len(got) and all(row[1] and row[4] for row in got)
