"""Profile comparison (frontend/static/profile-compare.js), run with Node.js.

Profiles here are hand-built so each threshold can be tested at its edge;
one test compares two real profiles of synthetic November/December files.
"""
import copy
import json
import random
import shutil
import subprocess
from pathlib import Path

import polars as pl
import pytest

from backend.app.core.profiler import profile_dataframe

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
COMPARE = STATIC / "profile-compare.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def node(script, payload):
    result = subprocess.run(
        [NODE, "-e", script, str(COMPARE), str(STATIC / "profile-store.js")],
        input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(result.stdout)


def compare(baseline, current, thresholds=None):
    script = (
        "const C = require(process.argv[1]);"
        "const p = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "if (p.thresholds) for (const [id, values] of Object.entries(p.thresholds))"
        "  Object.assign(C.COMPARE_THRESHOLDS.find((t) => t.id === id), values);"
        "process.stdout.write(JSON.stringify(C.compare(p.baseline, p.current)));"
    )
    return node(script, {"baseline": baseline, "current": current, "thresholds": thresholds})


def column(name, inferred="Text", rows=1000, **extra):
    base = {
        "name": name, "inferred_type": inferred, "data_type": "String", "total_rows": rows,
        "null_count": 0, "blank_count": 0, "filled_count": rows, "completeness_percentage": 100.0,
        "is_empty": False, "is_unique": False, "is_candidate_key": False,
        "distinct_count": 50, "validation_type": None, "validity_percentage": None, "invalid_count": 0,
        "top_values": [{"value": "A", "count": 600, "percentage": 60.0}, {"value": "B", "count": 400, "percentage": 40.0}],
        "all_values_listed": False,
        "placeholder_count": 0, "placeholder_values": [],
        "flag_other_count": 0, "flag_other_values": [],
        "top_patterns": [{"pattern": "A", "count": 1000, "percentage": 100.0}],
        "future_date_count": 0, "dummy_date_count": 0, "date_format_mix": [],
        "date_min": None, "date_max": None, "numeric_min": None, "numeric_max": None,
        "cleaned_max_length": 10, "max_length": 10,
    }
    base.update(extra)
    return base


def profile(columns, rows=1000, **extra):
    base = {
        "total_rows": rows, "total_columns": len(columns), "distinct_row_count": rows,
        "duplicate_row_count": 0, "duplicate_row_percentage": 0.0,
        "key_analysis": {"rows_checked": rows, "keys": [], "search_complete": True, "near_key": None},
        "relationships": {"rows_checked": rows, "search_complete": True, "rules": [], "exceptions": [],
                          "tendencies": [], "copies": [], "same_information": []},
        "columns": columns,
    }
    base.update(extra)
    return base


def one(name="state", **extra):
    return profile([column(name, **extra)])


def changes(result, check=None, column=None):
    found = result["changes"]
    if check:
        found = [c for c in found if c["check"] == check]
    if column:
        found = [c for c in found if c["column"] == column]
    return found


def level(result, check, column=None):
    found = changes(result, check, column)
    assert len(found) <= 1, found
    return found[0]["level"] if found else None


def with_column(prof, name, **values):
    prof = copy.deepcopy(prof)
    for c in prof["columns"]:
        if c["name"] == name:
            c.update(values)
    return prof


# ------------------------------------------------------------------ basics

def test_identical_profiles_have_no_changes():
    p = profile([column("mdm_id", "Identifier", is_unique=True, distinct_count=1000), column("state")])
    result = compare(p, p)
    assert result["changes"] == []
    assert result["verdict"]["significant"] == 0 and result["verdict"]["notable"] == 0
    assert result["unchanged"] == ["mdm_id", "state"]
    assert result["verdict"]["text"] == "No significant or notable changes; all 2 matched columns unchanged."


def test_saved_envelopes_are_accepted():
    p = one()
    saved = {"format": "openprofile.profile", "format_version": 1, "label": "Nov", "saved_at": "2026-11-10T09:15:00Z",
             "source": {"file_name": "nov.csv"}, "values_policy": {"mode": "include_values", "withheld_columns": []},
             "profile": p}
    result = compare(saved, {"label": "dec.csv", "profile": p})
    assert result["baseline"]["label"] == "Nov" and result["baseline"]["saved_at"] == "2026-11-10T09:15:00Z"
    assert result["current"]["label"] == "dec.csv"
    assert result["baseline"]["rows"] == 1000


def test_order_is_area_then_level_then_column_position():
    b = profile([column("a"), column("b"), column("c")])
    c = profile([column("a", completeness_percentage=98.0, null_count=20, filled_count=980),
                 column("b", completeness_percentage=90.0, null_count=100, filled_count=900),
                 column("c", inferred="Integer")])
    result = compare(b, c)
    order = [(x["area"], x["level"], x["column"]) for x in result["changes"]]
    assert order == [("structure", "significant", "c"), ("completeness", "significant", "b"),
                     ("completeness", "notable", "a")]


def test_verdict_counts_and_text():
    b = profile([column("a"), column("b"), column("c"), column("d")])
    c = profile([column("a", inferred="Integer"), column("b", completeness_percentage=98.0, null_count=20),
                 column("c"), column("d")])
    v = compare(b, c)["verdict"]
    assert (v["significant"], v["notable"], v["matched_columns"], v["unchanged_columns"]) == (1, 1, 4, 2)
    assert v["text"] == "1 significant, 1 notable change; 2 of 4 matched columns unchanged."
    assert v["different_files"] is False


def test_different_files_warning():
    b = profile([column("a"), column("b"), column("c")])
    c = profile([column("a"), column("x"), column("y")])
    v = compare(b, c)["verdict"]
    assert v["different_files"] is True
    assert "different files" in v["warning"]


def test_by_column_gives_the_highest_level():
    c = profile([column("state", completeness_percentage=98.0, null_count=20, inferred="Integer")])
    by = compare(one(), c)["by_column"]["state"]
    assert by["level"] == "significant"
    assert [x["check"] for x in by["changes"]] == ["Type changed", "Filled share dropped"]


# ------------------------------------------------------------------ structure

def test_removed_added_renamed_columns():
    b = profile([column("mdm_id"), column("Doctor Name"), column("old_col")])
    c = profile([column("mdm_id"), column("doctor name"), column("new_col")])
    result = compare(b, c)
    assert level(result, "Column removed", "old_col") == "significant"
    assert level(result, "Column added", "new_col") == "notable"
    renamed = changes(result, "Column renamed (case or spaces)")[0]
    assert renamed["level"] == "notable" and renamed["column"] == "doctor name" and renamed["baseline"] == "Doctor Name"
    assert result["verdict"]["matched_columns"] == 2


def test_column_order_is_info():
    b = profile([column("a"), column("b"), column("c")])
    c = profile([column("b"), column("a"), column("c")])
    moved = changes(compare(b, c), "Column order changed")
    assert len(moved) == 1 and moved[0]["level"] == "info"


def test_type_change():
    assert level(compare(one(), one(inferred="Integer")), "Type changed") == "significant"
    assert level(compare(one(inferred="Empty"), one()), "Type changed") == "notable"


# ------------------------------------------------------------------ volume and keys

@pytest.mark.parametrize("rows, expected", [
    (950, "significant"), (951, "notable"), (990, "notable"), (991, None),
    (1200, "significant"), (1199, "notable"), (1010, "notable"), (1009, None),
])
def test_row_count(rows, expected):
    result = compare(profile([column("a")]), profile([column("a", rows=rows)], rows=rows))
    assert level(result, "Row count changed") == expected


@pytest.mark.parametrize("before, after, expected", [
    ((0, 0.0), (1, 0.1), "significant"),
    ((10, 1.0), (15, 1.5), "significant"),
    ((10, 1.0), (15, 1.4), "notable"),
    ((10, 1.0), (14, 1.4), None),        # fewer than 5 rows more
    ((10, 1.0), (8, 0.8), None),
])
def test_duplicate_rows(before, after, expected):
    b = profile([column("a")], duplicate_row_count=before[0], duplicate_row_percentage=before[1])
    c = profile([column("a")], duplicate_row_count=after[0], duplicate_row_percentage=after[1])
    assert level(compare(b, c), "Duplicate rows increased") == expected


def keyed(keys, near=None, complete=True):
    p = profile([column("mdm_id", "Identifier"), column("pan_no", "Code"), column("state")])
    p["key_analysis"] = {"rows_checked": 1000, "keys": [{"columns": k} for k in keys], "search_complete": complete,
                         "near_key": near}
    return p


def test_row_key_lost_and_changed():
    assert level(compare(keyed([["mdm_id"]]), keyed([])), "Row key lost") == "significant"
    assert level(compare(keyed([["mdm_id"]]), keyed([["pan_no"]])), "Row key changed") == "significant"
    assert changes(compare(keyed([["mdm_id"], ["pan_no"]]), keyed([["pan_no"], ["mdm_id"]]))) == []


@pytest.mark.parametrize("after, expected", [(98.0, "significant"), (98.01, None)])
def test_near_key_uniqueness(after, expected):
    near = lambda pct: {"columns": ["mdm_id", "state"], "uniqueness_percentage": pct, "repeated_combination_count": 1}
    assert level(compare(keyed([], near(99.0)), keyed([], near(after))), "Near-key uniqueness dropped") == expected


def test_id_no_longer_unique():
    b = one("mdm_id", inferred="Identifier", is_unique=True, distinct_count=1000)
    c = one("mdm_id", inferred="Identifier", is_unique=False, distinct_count=998)
    assert level(compare(b, c), "ID no longer unique") == "significant"
    b2 = one("code", inferred="Code", is_unique=True, is_candidate_key=True)
    assert level(compare(b2, with_column(one("code", inferred="Code"), "code")), "ID no longer unique") == "significant"
    assert level(compare(one(is_unique=True), one()), "ID no longer unique") is None   # text, not a key


# ------------------------------------------------------------------ completeness

@pytest.mark.parametrize("after, expected, check", [
    (95.0, "significant", "Filled share dropped"),
    (95.01, "notable", "Filled share dropped"),
    (99.0, "notable", "Filled share dropped"),
    (99.01, None, "Filled share dropped"),
])
def test_completeness_drop(after, expected, check):
    c = one(completeness_percentage=after, null_count=round(1000 - after * 10))
    assert level(compare(one(), c), check) == expected


def test_completeness_rise_and_empty():
    b = one(completeness_percentage=80.0)
    assert level(compare(b, one(completeness_percentage=85.0)), "Filled share rose") == "notable"
    assert level(compare(b, one(completeness_percentage=84.99)), "Filled share rose") is None
    empty = one(completeness_percentage=0.0, is_empty=True, inferred="Empty")
    result = compare(b, empty)
    assert level(result, "Became empty") == "significant"
    assert level(result, "Type changed") is None                 # reported once, as empty


def test_noise_guard_needs_five_rows():
    b = profile([column("a", rows=100)], rows=100)
    c = profile([column("a", rows=100, completeness_percentage=96.0)], rows=100)   # 4 rows
    assert level(compare(b, c), "Filled share dropped") is None
    c = profile([column("a", rows=100, completeness_percentage=95.0)], rows=100)   # 5 rows
    assert level(compare(b, c), "Filled share dropped") == "significant"


# ------------------------------------------------------------------ validity

@pytest.mark.parametrize("after, expected", [(97.0, "significant"), (97.01, "notable"), (98.5, "notable"), (98.51, None)])
def test_validity_drop(after, expected):
    b = one("email", inferred="Email", validation_type="Email", validity_percentage=99.0)
    c = one("email", inferred="Email", validation_type="Email", validity_percentage=after)
    assert level(compare(b, c), "Validity dropped") == expected


def test_placeholders():
    b = one(placeholder_count=10, placeholder_values=[{"value": "NA", "count": 10}])
    c = one(placeholder_count=20, placeholder_values=[{"value": "NA", "count": 20}])
    assert level(compare(b, c), "Placeholders increased") == "significant"
    c = one(placeholder_count=19, placeholder_values=[{"value": "NA", "count": 12}, {"value": "NULL", "count": 7}])
    result = compare(b, c)
    assert level(result, "Placeholders increased") is None
    assert level(result, "New placeholder value") == "notable"
    assert changes(result, "New placeholder value")[0]["current"] == "NULL"


def test_future_and_dummy_dates_and_formats():
    d = dict(inferred="Date", date_min="2020-01-01", date_max="2026-10-31")
    b = one("visit_date", **d)
    assert level(compare(b, one("visit_date", **d, future_date_count=1)), "Future dates appeared") == "significant"
    b2 = one("visit_date", **d, future_date_count=3)
    assert level(compare(b2, one("visit_date", **d, future_date_count=8)), "Future dates increased") == "notable"
    assert level(compare(b2, one("visit_date", **d, future_date_count=7)), "Future dates increased") is None
    assert level(compare(b, one("visit_date", **d, dummy_date_count=10)), "Dummy dates increased") == "significant"
    assert level(compare(b, one("visit_date", **d, dummy_date_count=9)), "Dummy dates increased") is None
    mix = [{"format": "DD-MM-YYYY", "count": 900}]
    c = one("visit_date", **d, date_format_mix=mix + [{"format": "YYYY/MM/DD", "count": 100}])
    result = compare(one("visit_date", **d, date_format_mix=mix), c)
    assert level(result, "New date format") == "notable"


def test_new_flag_value():
    b = one("active_flag", flag_other_count=0, flag_other_values=[])
    c = one("active_flag", flag_other_count=6, flag_other_values=[{"value": "X", "count": 6}])
    assert level(compare(b, c), "New flag value") == "notable"


# ------------------------------------------------------------------ values

def listed(values, **extra):
    total = sum(n for _, n in values)
    top = [{"value": v, "count": n, "percentage": round(n / total * 100, 2)} for v, n in values]
    return one("specialty", inferred="Code", all_values_listed=True, distinct_count=len(values), top_values=top, **extra)


def test_new_and_disappeared_values_for_fully_listed_columns():
    b = listed([("CARD", 600), ("ORTH", 390), ("GEN", 10)])
    c = listed([("CARD", 600), ("ORTH", 380), ("ENT", 15), ("PSY", 5)])
    result = compare(b, c)
    new = {x["current"]: x["level"] for x in changes(result, "New value")}
    assert new == {"ENT": "significant", "PSY": "notable"}
    gone = changes(result, "Value disappeared")
    assert [(x["baseline"], x["level"]) for x in gone] == [("GEN", "significant")]
    small = compare(listed([("CARD", 600), ("ORTH", 391), ("GEN", 9)]), listed([("CARD", 600), ("ORTH", 400)]))
    assert level(small, "Value disappeared") == "notable"


def test_no_new_value_claims_without_a_full_list():
    b = one(top_values=[{"value": "A", "count": 600, "percentage": 60.0}])
    c = one(top_values=[{"value": "Z", "count": 600, "percentage": 60.0}])
    assert changes(compare(b, c), "New value") == []


def test_top_value_share_shift():
    b = one(top_values=[{"value": "A", "count": 600, "percentage": 60.0}])
    assert level(compare(b, one(top_values=[{"value": "A", "count": 500, "percentage": 50.0}])), "Top value share changed") == "notable"
    assert level(compare(b, one(top_values=[{"value": "A", "count": 501, "percentage": 50.1}])), "Top value share changed") is None


def test_distinct_count():
    assert level(compare(one(distinct_count=50), one(distinct_count=60)), "Distinct values changed") == "notable"
    assert level(compare(one(distinct_count=50), one(distinct_count=59)), "Distinct values changed") is None
    assert level(compare(one(distinct_count=10), one(distinct_count=13)), "Distinct values changed") is None   # under 5
    ids = dict(inferred="Identifier", is_unique=True)
    assert level(compare(one(distinct_count=500, **ids), one(distinct_count=900, **ids)), "Distinct values changed") is None


def test_new_pattern():
    b = one(top_patterns=[{"pattern": "AAAA", "count": 1000, "percentage": 100.0}])
    c = lambda pct: one(top_patterns=[{"pattern": "AAAA", "count": 1000 - pct * 10, "percentage": 100 - pct},
                                      {"pattern": "AAA9", "count": pct * 10, "percentage": pct}])
    assert level(compare(b, c(5)), "New pattern") == "significant"
    assert level(compare(b, c(4.9)), "New pattern") == "notable"
    assert level(compare(b, c(1)), "New pattern") == "notable"
    assert level(compare(b, c(0.9)), "New pattern") is None


def test_max_length_numeric_range_and_date_max():
    assert level(compare(one(cleaned_max_length=10), one(cleaned_max_length=12)), "Longer values") == "notable"
    assert level(compare(one(cleaned_max_length=10), one(cleaned_max_length=9)), "Longer values") is None
    n = dict(inferred="Integer")
    b = one("fees", numeric_min=100.0, numeric_max=900.0, **n)
    assert level(compare(b, one("fees", numeric_min=50.0, numeric_max=900.0, **n)), "Outside baseline range") == "notable"
    assert level(compare(b, one("fees", numeric_min=100.0, numeric_max=800.0, **n)), "Outside baseline range") is None
    d = dict(inferred="Date", date_min="2020-01-01")
    b = one("updated_on", date_max="2026-11-30", **d)
    assert level(compare(b, one("updated_on", date_max="2026-11-15", **d)), "Latest date moved back") == "notable"
    assert level(compare(b, one("updated_on", date_max="2026-12-31", **d)), "Latest date moved back") is None
    stuck = profile([column("updated_on", rows=1100, date_max="2026-11-30", **d)], rows=1100)
    assert level(compare(b, stuck), "Latest date did not move") == "notable"
    assert level(compare(b, b), "Latest date did not move") is None   # same rows: nothing new expected


# ------------------------------------------------------------------ relationships

def related(rules=(), exceptions=(), tendencies=(), copies=(), groups=(), complete=True):
    p = profile([column("mdm_id", "Identifier"), column("master_id", "Identifier"), column("state_code", "Code"),
                 column("state"), column("city"), column("city_copy")])
    rule = lambda a, b: {"determinant": a, "dependent": b, "tested_values": 100, "rows": 1000}
    exc = lambda a, b, pct: {**rule(a, b), "inconsistent_values": 2, "consistency_percentage": pct}
    p["relationships"] = {
        "rows_checked": 1000, "search_complete": complete,
        "rules": [rule(*r) for r in rules], "exceptions": [exc(*e) for e in exceptions],
        "tendencies": [exc(*e) for e in tendencies],
        "copies": [{"column": a, "copy_of": b, "rows": 1000} for a, b in copies],
        "same_information": [list(g) for g in groups],
    }
    return p


def test_rule_broken_by_group():
    b = related(rules=[("mdm_id", "master_id"), ("state_code", "state")])
    c = related(exceptions=[("mdm_id", "master_id", 98.0), ("state_code", "state", 98.0)])
    result = compare(b, c)
    assert level(result, "Rule broken", "mdm_id \u2192 master_id") == "significant"     # id group
    assert level(result, "Rule broken", "state_code \u2192 state") == "notable"


def test_rule_no_longer_reported_and_new_rule_are_info():
    result = compare(related(rules=[("state_code", "state")]), related(rules=[("state", "city")]))
    assert level(result, "Rule no longer reported") == "info"
    assert level(result, "New rule") == "info"


@pytest.mark.parametrize("after, expected", [(93.0, "significant"), (93.01, "notable"), (97.0, "notable"), (97.01, None)])
def test_exception_consistency(after, expected):
    b = related(exceptions=[("state_code", "state", 98.0)])
    c = related(exceptions=[("state_code", "state", after)])
    assert level(compare(b, c), "Consistency dropped") == expected


def test_new_exception_copy_broken_group_split():
    result = compare(related(copies=[("city_copy", "city")], groups=[("state_code", "state")]),
                     related(exceptions=[("state", "city", 99.0)]))
    assert level(result, "New exception") == "notable"
    assert level(result, "Copy broken") == "notable"
    assert level(result, "No longer the same information") == "notable"


# ------------------------------------------------------------------ not compared and privacy

def test_missing_fields_are_listed_not_compared():
    b = one()
    del b["columns"][0]["top_patterns"]
    del b["relationships"]
    result = compare(b, one())
    reasons = {(x["check"], x["reason"]) for x in result["not_compared"]}
    assert ("New pattern", "not measured in the baseline") in reasons
    assert any(x["area"] == "relationships" for x in result["not_compared"])
    assert result["changes"] == []


def test_withheld_values_are_never_shown():
    b = {"format": "openprofile.profile", "format_version": 1,
         "values_policy": {"mode": "include_values", "withheld_columns": ["doctor_name"]},
         "profile": profile([column("doctor_name", all_values_listed=True)])}
    del b["profile"]["columns"][0]["top_values"]
    c = profile([column("doctor_name", all_values_listed=True,
                        top_values=[{"value": "Dr Real Person", "count": 900, "percentage": 90.0}])])
    result = compare(b, c)
    assert "Dr Real Person" not in json.dumps(result)
    nc = [x for x in result["not_compared"] if x["column"] == "doctor_name"]
    assert nc and all(x["reason"] == "values withheld in the baseline (identity or name-like column)" for x in nc)


def test_counts_only_reason():
    b = {"format": "openprofile.profile", "format_version": 1,
         "values_policy": {"mode": "counts_only", "withheld_columns": []}, "profile": one()}
    del b["profile"]["columns"][0]["top_values"]
    reasons = {x["reason"] for x in compare(b, one())["not_compared"]}
    assert "values not saved in the baseline (counts only)" in reasons


# ------------------------------------------------------------------ thresholds

def test_threshold_table_lists_every_check_with_its_numbers():
    rows = node("const C = require(process.argv[1]); process.stdout.write(JSON.stringify(C.thresholdRows()));", {})
    by_check = {r["check"]: r for r in rows}
    assert by_check["Row count"]["significant"] == "decrease of 5% or more, or increase of 20% or more"
    assert by_check["Row count"]["notable"] == "change of 1% or more"
    assert by_check["Filled share (completeness)"]["significant"] == "drop of 5 pp or more, or column became empty"
    assert by_check["Validity"]["notable"] == "drop of 0.5 pp or more"
    assert len(rows) >= 24
    assert any("5 rows" in r["significant"] + r["notable"] for r in rows if r["check"] == "Noise guard")


def test_thresholds_come_from_the_constant_table():
    c = one(completeness_percentage=97.0, null_count=30)
    assert level(compare(one(), c), "Filled share dropped") == "notable"
    raised = compare(one(), c, thresholds={"completeness": {"significant": 3}})
    assert level(raised, "Filled share dropped") == "significant"


def test_compare_is_ascii():
    COMPARE.read_text(encoding="utf-8").encode("ascii")


# ------------------------------------------------------------------ real profiler, synthetic extracts

def doctor_master(month):
    random.seed(7)
    states = {"KA": "Karnataka", "TN": "Tamil Nadu", "MH": "Maharashtra", "DL": "Delhi"}
    specialties = ["CARD", "ORTH", "GEN", "DERM"]
    rows = []
    n = 2000 if month == "nov" else 2100
    for i in range(n):
        code = random.choice(list(states))
        spec = random.choice(specialties)
        email = f"doc{i}@clinic.example"
        if month == "dec":
            if i % 10 == 0:
                email = None                      # completeness drop of 10 pp
            if i >= 2050:
                spec = "ENT"                      # new specialty, 50 rows (2.4%)
        rows.append({"mdm_id": f"M{i:06d}", "specialty_code": spec, "state_code": code, "state": states[code],
                     "email": email})
    return pl.DataFrame(rows)


def test_november_december_extracts():
    nov = profile_dataframe(doctor_master("nov"))
    dec = profile_dataframe(doctor_master("dec"))
    result = compare(nov, dec)
    assert level(result, "Row count changed") == "notable"                 # +5%
    assert level(result, "Filled share dropped", "email") == "significant"
    assert level(result, "New value", "specialty_code") == "significant"
    assert result["verdict"]["matched_columns"] == 5
    assert "mdm_id" in result["unchanged"]
    assert compare(dec, dec)["changes"] == []
