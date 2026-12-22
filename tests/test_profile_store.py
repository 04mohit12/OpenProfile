"""Saved profiles (frontend/static/profile-store.js): format, values policy, loading.

The store runs in the browser; these tests run the same file with Node.js.
"""
import copy
import json
import shutil
import subprocess
from pathlib import Path

import polars as pl
import pytest

from backend.app.core.profiler import profile_dataframe

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
STORE = STATIC / "profile-store.js"
FIXTURE_V1 = ROOT / "tests" / "fixtures" / "saved_profile_v1.json"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

SAVED_AT = "2026-11-10T09:15:00+05:30"
SOURCE = {"file_name": "doctor_master_2026-11.csv", "file_type": "csv", "delimiter": "Comma (,)", "engine": "server"}


def run_store(calls):
    """Runs [method, *args] calls on OpenProfileStore in one Node process.
    Each result is {"ok": value} or {"error": message}."""
    script = (
        "const S = require(process.argv[1]);"
        "const calls = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "const out = calls.map(([name, ...args]) => {"
        "  try { const v = S[name](...args); return { ok: v === undefined ? null : v }; }"
        "  catch (e) { return { error: String(e.message || e) }; }"
        "});"
        "process.stdout.write(JSON.stringify(out));"
    )
    result = subprocess.run(
        [NODE, "-e", script, str(STORE)],
        input=json.dumps(calls), capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(result.stdout)


def store(name, *args):
    (result,) = run_store([[name, *args]])
    assert "ok" in result, result
    return result["ok"]


def store_error(name, *args):
    (result,) = run_store([[name, *args]])
    assert "error" in result, result
    return result["error"]


def column(name, inferred="Text", **extra):
    base = {
        "name": name, "inferred_type": inferred, "data_type": "String", "total_rows": 100,
        "null_count": 2, "blank_count": 1, "completeness_percentage": 97.0, "distinct_count": 4,
        "validation_type": None, "validity_percentage": None,
        "top_values": [{"value": f"{name}-v1", "count": 60, "percentage": 60.0}],
        "all_values_listed": True,
        "placeholder_count": 1, "placeholder_values": [{"value": "NA", "count": 1}],
        "punctuation_variant_count": 1,
        "punctuation_variant_groups": [{"values": [{"value": "A.B", "count": 1}, {"value": "AB", "count": 2}]}],
        "flag_other_count": 0, "flag_other_values": [],
        "top_patterns": [{"pattern": "Aaaa", "count": 60, "percentage": 60.0}],
        "date_min": None, "date_max": None,
        "numeric_min": None, "numeric_max": None, "numeric_mean": None, "numeric_median": None,
        "numeric_q1": None, "numeric_q3": None, "numeric_stddev": None,
    }
    base.update(extra)
    return base


def mdm_profile():
    """A hand-built profile of a doctor master with identity, name and code columns."""
    columns = [
        column("mdm_id", "Identifier"),
        column("doctor_name"),
        column("FirstName"),
        column("email", "Email", validation_type="Email", validity_percentage=99.1),
        column("mobile", "Phone Number", validation_type="Phone Number", validity_percentage=98.9,
               numeric_min=9000000000.0, numeric_max=9999999999.0),
        column("pan_no", "Code"),
        column("name_code", "Code"),
        column("specialty_code", "Code"),
        column("state"),
        column("dob", "Date", date_min="1950-01-01", date_max="1999-12-31"),
        column("fees", "Integer", numeric_min=100.0, numeric_max=900.0, numeric_mean=450.0),
    ]
    example = lambda a, b: {"value": f"{a}-x", "rows": 3,
                            "dependents": [{"value": f"{b}-1", "rows": 2}, {"value": f"{b}-2", "rows": 1}]}
    exception = lambda a, b: {"determinant": a, "dependent": b, "tested_values": 50, "inconsistent_values": 1,
                              "consistency_percentage": 98.0, "examples": [example(a, b)]}
    return {
        "total_rows": 100, "total_columns": len(columns), "distinct_row_count": 100,
        "duplicate_row_count": 0, "duplicate_row_percentage": 0.0,
        "delimiter": "Comma (,)", "delimiter_character": ",",
        "seconds_total": 1.5,
        "rejected_examples": [{"line": 3, "error": "x", "text": "a raw row"}],
        "key_analysis": {
            "rows_checked": 100, "keys": [], "key_size": None, "search_complete": True,
            "near_key": {"columns": ["mdm_id", "email"], "uniqueness_percentage": 99.0,
                         "repeated_combination_count": 1,
                         "repeated_combinations": [{"values": ["M1", "a@b.c"], "rows": 2}]},
        },
        "relationships": {
            "rows_checked": 100, "rules": [], "copies": [],
            "exceptions": [exception("pan_no", "mdm_id"), exception("specialty_code", "state")],
            "tendencies": [exception("mdm_id", "state")],
        },
        "columns": columns,
    }


def save(profile, mode="include_values", **options):
    return store("save", profile, {"mode": mode, "label": "Doctor master - November",
                                   "source": SOURCE, "savedAt": SAVED_AT, **options})


def by_name(saved):
    return {c["name"]: c for c in saved["profile"]["columns"]}


# ------------------------------------------------------------------ format

@needs_node
def test_save_wraps_the_profile_in_a_versioned_envelope():
    saved = save(mdm_profile())
    assert saved["format"] == "openprofile.profile"
    assert saved["format_version"] == 1
    assert saved["saved_at"] == SAVED_AT
    assert saved["label"] == "Doctor master - November"
    assert saved["source"] == SOURCE
    assert saved["values_policy"]["mode"] == "include_values"
    assert saved["profile"]["total_rows"] == 100


@needs_node
def test_save_drops_timings_and_rejected_rows():
    saved = save(mdm_profile())["profile"]
    assert "seconds_total" not in saved
    assert "rejected_examples" not in saved
    assert saved["delimiter"] == "Comma (,)"


@needs_node
def test_every_field_the_profiler_writes_is_saved():
    profile = profile_dataframe(pl.DataFrame({"id": ["1", "2", "3"], "city": ["A", "B", "A"]}))
    saved = store("save", profile, {"mode": "include_values", "savedAt": SAVED_AT})["profile"]
    assert set(profile) <= set(saved)
    assert saved["columns"][0].keys() == profile["columns"][0].keys()


@needs_node
def test_save_does_not_change_the_profile_on_screen():
    profile = mdm_profile()
    (result, again) = run_store([["save", profile, {"mode": "counts_only"}], ["save", profile, {"mode": "include_values"}]])
    assert "top_values" in again["ok"]["profile"]["columns"][0]   # the first call worked on a copy


@needs_node
def test_mode_is_required():
    assert "Include values" in store_error("save", mdm_profile(), {"mode": "everything"})


@needs_node
def test_file_name():
    assert store("fileName", "doctor_master_2026-11.csv", "json", "2026-12-21") == "doctor_master_2026-11_profile_2026-12-21.json"
    assert store("fileName", "Book1.xlsx - Sheet 1", "json", "2026-12-21") == "Book1_Sheet_1_profile_2026-12-21.json"


# ------------------------------------------------------------------ values policy

@needs_node
def test_identity_and_name_like_columns_are_withheld():
    saved = save(mdm_profile())
    assert saved["values_policy"]["withheld_columns"] == ["doctor_name", "FirstName", "email", "mobile", "pan_no"]


REGISTRATION_NAMES = [
    "mrn", "MRN", "patient_mrn", "mrn_no", "MrnNumber",
    "regno", "reg_no", "RegNo", "reg_number", "registration_no", "registration_number", "RegistrationNo",
    "regn_no", "doctor_reg_no", "mci_reg_no",
    "mci", "mci_no", "mcino", "doctor_mci", "nmc_no", "nmc_registration_number",
    "licence_no", "license_no", "license_number", "LicenseNo", "lic_no", "drug_licence", "driving_licence",
    "driving_license_no", "dl_no", "DLNo", "dl_number",
    "passport", "passport_no", "PassportNumber", "voter_id", "VoterID", "voterid", "epic", "epic_no",
    "aadhaar_no", "aadhar", "adhaar_number", "adhar_no",
]
NOT_REGISTRATION_NAMES = [
    "region", "region_code", "regular", "regular_visits", "regd_office", "registered_on", "reg_date",
    "registration_date", "date_of_registration", "registration_status",
    "mrn_flag", "has_mrn", "is_licenced", "mrn_count",   # facts about the MRN, not the number itself
    "licence_expiry", "license_type", "license_status", "passport_expiry", "dl_issue_date",
    "voter_count", "dl", "epicentre", "specialty_code", "state", "fees",
]


@needs_node
@pytest.mark.parametrize("name", REGISTRATION_NAMES)
def test_registration_and_licence_numbers_are_withheld(name):
    assert store("isWithheldColumn", column(name, "Code")) is True
    assert store("isWithheldColumn", column(name)) is True


@needs_node
@pytest.mark.parametrize("name", NOT_REGISTRATION_NAMES)
def test_similar_names_are_not_withheld(name):
    assert store("isWithheldColumn", column(name)) is False


@needs_node
@pytest.mark.parametrize("mode", ["include_values", "counts_only"])
def test_saved_profile_withholds_mrn_values(mode):
    profile = {"total_rows": 100, "total_columns": 3, "columns": [
        column("patient_mrn", "Code", numeric_min=100001.0, numeric_max=199999.0),
        column("reg_no", "Code"),
        column("region", "Text"),
    ]}
    saved = save(profile, mode)
    assert saved["values_policy"]["withheld_columns"] == ["patient_mrn", "reg_no"]
    cols = by_name(saved)
    for name in ("patient_mrn", "reg_no"):
        assert "top_values" not in cols[name] and "numeric_min" not in cols[name]
        assert cols[name]["distinct_count"] == 4 and cols[name]["top_patterns"][0]["pattern"] == "Aaaa"
    text = json.dumps(saved["profile"])
    assert "patient_mrn-v1" not in text and "reg_no-v1" not in text and "100001" not in text
    assert ("region-v1" in text) == (mode == "include_values")


@needs_node
@pytest.mark.parametrize("mode", ["include_values", "counts_only"])
def test_withheld_columns_keep_no_placeholder_values(mode):
    profile = mdm_profile()
    profile["columns"].append(column("mrn", "Code"))
    saved = save(profile, mode)
    cols = by_name(saved)
    for name in ["doctor_name", "FirstName", "email", "mobile", "pan_no", "mrn"]:
        assert name in saved["values_policy"]["withheld_columns"]
        assert "placeholder_values" not in cols[name], name
        assert cols[name]["placeholder_count"] == 1, name
    assert "placeholder_values" in saved["values_policy"]["removed_fields"]
    # Other columns: kept with "Include values", removed with "Counts only".
    assert ("placeholder_values" in cols["state"]) == (mode == "include_values")


@needs_node
def test_withheld_columns_lose_values_but_keep_counts():
    cols = by_name(save(mdm_profile()))
    for name in ["doctor_name", "FirstName", "email", "mobile", "pan_no"]:
        c = cols[name]
        for field in ["top_values", "punctuation_variant_groups", "flag_other_values",
                      "date_min", "date_max", "numeric_min", "numeric_max", "numeric_mean", "numeric_median",
                      "numeric_q1", "numeric_q3"]:
            assert field not in c, (name, field)
        assert c["null_count"] == 2 and c["distinct_count"] == 4 and c["completeness_percentage"] == 97.0
        assert c["top_patterns"][0]["pattern"] == "Aaaa"       # masks hold no letters or digits
        assert "placeholder_values" not in c and c["placeholder_count"] == 1   # count kept, values withheld
    assert cols["email"]["validity_percentage"] == 99.1


@needs_node
def test_other_columns_keep_values_when_values_are_included():
    cols = by_name(save(mdm_profile()))
    for name in ["mdm_id", "name_code", "specialty_code", "state"]:
        assert cols[name]["top_values"][0]["value"] == f"{name}-v1", name
    assert cols["dob"]["date_min"] == "1950-01-01"
    assert cols["fees"]["numeric_max"] == 900.0


@needs_node
def test_code_columns_keep_values_but_identity_wins():
    withheld = save(mdm_profile())["values_policy"]["withheld_columns"]
    assert "name_code" not in withheld and "specialty_code" not in withheld
    assert "pan_no" in withheld


@needs_node
def test_examples_and_repeated_combinations_of_withheld_columns_are_removed():
    saved = save(mdm_profile())["profile"]
    pan, specialty = saved["relationships"]["exceptions"]
    assert "examples" not in pan
    assert pan["inconsistent_values"] == 1
    assert specialty["examples"][0]["value"] == "specialty_code-x"
    assert saved["relationships"]["tendencies"][0]["examples"]          # mdm_id -> state
    assert "repeated_combinations" not in saved["key_analysis"]["near_key"]   # mdm_id + email
    assert saved["key_analysis"]["near_key"]["repeated_combination_count"] == 1


@needs_node
@pytest.mark.parametrize("mode", ["include_values", "counts_only"])
def test_examples_of_id_number_columns_are_removed(mode):
    """Rules, exceptions and tendencies lose their examples when either side is an
    ID-number column (mrn, reg_no), as they do for pan."""
    profile = mdm_profile()
    profile["columns"] += [column("mrn", "Code"), column("reg_no", "Code"), column("visit_type", "Code")]
    sample = [{"determinant_value": "X", "dependents": [{"value": "Y", "rows": 1}]}]
    rel = lambda a, b: {"determinant": a, "dependent": b, "tested_values": 50, "inconsistent_values": 1,
                        "examples": list(sample)}
    profile["relationships"]["rules"] = [rel("mrn", "visit_type"), rel("visit_type", "reg_no")]
    profile["relationships"]["exceptions"] += [rel("mrn", "state"), rel("state", "reg_no")]
    profile["relationships"]["tendencies"] += [rel("reg_no", "visit_type"), rel("visit_type", "mrn")]
    saved = save(profile, mode)
    assert {"mrn", "reg_no"} <= set(saved["values_policy"]["withheld_columns"])
    r = saved["profile"]["relationships"]
    for item in r["rules"] + r["exceptions"] + r["tendencies"]:
        if {"mrn", "reg_no", "pan_no"} & {item["determinant"], item["dependent"]}:
            assert "examples" not in item, item
    assert "examples" in saved["values_policy"]["removed_fields"]
    # Without an ID-number column, Include values keeps the examples.
    assert ("examples" in r["tendencies"][0]) == (mode == "include_values")     # mdm_id -> state


@needs_node
def test_near_key_examples_kept_without_withheld_columns():
    profile = mdm_profile()
    profile["key_analysis"]["near_key"]["columns"] = ["mdm_id", "state"]
    assert save(profile)["profile"]["key_analysis"]["near_key"]["repeated_combinations"]


@needs_node
def test_counts_only_removes_every_value_list():
    saved = save(mdm_profile(), mode="counts_only")
    assert saved["values_policy"]["mode"] == "counts_only"
    profile = saved["profile"]
    for c in profile["columns"]:
        for field in ["top_values", "placeholder_values", "punctuation_variant_groups", "flag_other_values"]:
            assert field not in c, (c["name"], field)
        assert "null_count" in c and "top_patterns" in c
    for e in profile["relationships"]["exceptions"] + profile["relationships"]["tendencies"]:
        assert "examples" not in e
    assert "repeated_combinations" not in profile["key_analysis"]["near_key"]
    cols = {c["name"]: c for c in profile["columns"]}
    assert cols["fees"]["numeric_mean"] == 450.0                       # aggregates kept
    assert "numeric_max" not in cols["fees"] and "date_max" not in cols["dob"]   # single record values removed
    assert "numeric_max" not in cols["mobile"]                         # identity: still withheld


SINGLE_VALUE_FIELDS = ["numeric_min", "numeric_max", "numeric_median", "numeric_q1", "numeric_q3",
                       "date_min", "date_max"]
AGGREGATE_FIELDS = ["numeric_mean", "numeric_stddev", "numeric_iqr", "numeric_outlier_count", "numeric_invalid_count",
                    "null_count", "blank_count", "distinct_count", "top_patterns", "length_distribution",
                    "year_distribution", "min_length", "max_length", "avg_length", "date_format"]


def statistics_profile():
    """A synthetic numeric column and a date column, neither identity nor name-like."""
    numbers = dict(numeric_min=100.0, numeric_max=900.0, numeric_mean=450.0, numeric_median=420.0,
                   numeric_q1=250.0, numeric_q3=650.0, numeric_stddev=180.5, numeric_iqr=400.0,
                   numeric_outlier_count=2, numeric_invalid_count=1,
                   length_distribution=[{"length": 3, "count": 98}], year_distribution=[],
                   min_length=3, max_length=3, avg_length=3.0, date_format=None)
    dates = dict(date_format="YYYY-MM-DD", date_min="2019-04-01", date_max="2026-03-31",
                 year_distribution=[{"year": 2019, "count": 40}, {"year": 2026, "count": 58}],
                 length_distribution=[{"length": 10, "count": 98}], min_length=10, max_length=10, avg_length=10.0,
                 numeric_stddev=None, numeric_iqr=None, numeric_outlier_count=None, numeric_invalid_count=None)
    columns = [column("consultation_fee", "Integer", **numbers), column("visit_date", "Date", **dates)]
    return {"total_rows": 100, "total_columns": 2, "columns": columns}


@needs_node
def test_counts_only_keeps_no_single_record_value_in_any_column():
    saved = save(statistics_profile(), mode="counts_only")
    assert saved["values_policy"]["withheld_columns"] == []
    for c in saved["profile"]["columns"]:
        for field in SINGLE_VALUE_FIELDS:
            assert field not in c, (c["name"], field)
        for field in AGGREGATE_FIELDS:
            assert field in c, (c["name"], field)
    fee = by_name(saved)["consultation_fee"]
    assert (fee["numeric_mean"], fee["numeric_stddev"], fee["numeric_iqr"], fee["numeric_outlier_count"]) == \
        (450.0, 180.5, 400.0, 2)
    for field in SINGLE_VALUE_FIELDS:
        assert field in saved["values_policy"]["removed_fields"], field


TINY_AGGREGATES = ["numeric_mean", "numeric_stddev", "numeric_iqr"]


def tiny_profile():
    """Numeric columns filled in 1, 2 and 5 rows; one with 10 filled rows of which
    9 are not numbers; 3 and 5 numbers left once "NA" and other text are taken off;
    a date column with 2 dated rows."""
    def numbers(name, filled, invalid=0, placeholders=0):
        return column(name, "Integer", null_count=100 - filled, blank_count=0, filled_count=filled,
                      placeholder_count=placeholders,
                      numeric_mean=120.0, numeric_stddev=14.1, numeric_iqr=10.0,
                      numeric_outlier_count=0, numeric_invalid_count=invalid)
    dates = column("visit_date", "Date", null_count=98, blank_count=0, filled_count=2, date_format="YYYY-MM-DD",
                   year_distribution=[{"year": 2024, "count": 1}, {"year": 2026, "count": 1}])
    big_dates = column("joined_on", "Date", null_count=0, blank_count=0, filled_count=100, date_format="YYYY-MM-DD",
                       year_distribution=[{"year": 2024, "count": 40}, {"year": 2026, "count": 60}])
    columns = [numbers("fee_1", 1), numbers("fee_2", 2), numbers("fee_5", 5), numbers("fee_mixed", 10, invalid=9),
               numbers("fee_na", 10, invalid=1, placeholders=6), numbers("fee_na_5", 11, invalid=1, placeholders=5),
               dates, big_dates]
    return {"total_rows": 100, "total_columns": len(columns), "columns": columns}


@needs_node
def test_counts_only_removes_aggregates_of_fewer_than_five_values():
    saved = save(tiny_profile(), mode="counts_only")
    cols = by_name(saved)
    for name in ("fee_1", "fee_2", "fee_mixed", "fee_na"):      # fee_mixed: 1 number among 10 filled rows
        for field in TINY_AGGREGATES:
            assert field not in cols[name], (name, field)
        assert cols[name]["numeric_outlier_count"] == 0 and "null_count" in cols[name]
    assert [cols["fee_5"][f] for f in TINY_AGGREGATES] == [120.0, 14.1, 10.0]
    assert [cols["fee_na_5"][f] for f in TINY_AGGREGATES] == [120.0, 14.1, 10.0]
    assert "year_distribution" not in cols["visit_date"]          # 2 dated rows: each year is a record's
    assert cols["joined_on"]["year_distribution"][1]["count"] == 60
    assert set(TINY_AGGREGATES + ["year_distribution"]) <= set(saved["values_policy"]["removed_fields"])


@needs_node
def test_include_values_keeps_aggregates_of_tiny_columns():
    cols = by_name(save(tiny_profile(), mode="include_values"))
    assert [cols["fee_1"][f] for f in TINY_AGGREGATES] == [120.0, 14.1, 10.0]
    assert len(cols["visit_date"]["year_distribution"]) == 2


@needs_node
def test_filled_count_falls_back_to_rows_minus_missing():
    profile = tiny_profile()
    for c in profile["columns"]:
        del c["filled_count"]
    cols = by_name(save(profile, mode="counts_only"))
    assert "numeric_mean" not in cols["fee_2"] and cols["fee_5"]["numeric_mean"] == 120.0


@needs_node
def test_include_values_keeps_single_values_of_other_columns():
    saved = save(statistics_profile(), mode="include_values")
    cols = by_name(saved)
    assert cols["consultation_fee"]["numeric_min"] == 100.0 and cols["consultation_fee"]["numeric_q3"] == 650.0
    assert cols["visit_date"]["date_min"] == "2019-04-01" and cols["visit_date"]["date_max"] == "2026-03-31"
    assert not set(SINGLE_VALUE_FIELDS) & set(saved["values_policy"]["removed_fields"])


@needs_node
def test_policy_lists_what_was_removed():
    policy = save(mdm_profile(), mode="counts_only")["values_policy"]
    assert "top_values" in policy["removed_fields"]
    assert "examples" in policy["removed_fields"]
    assert policy["rule"]


# ------------------------------------------------------------------ loading

@needs_node
def test_round_trip():
    saved = save(mdm_profile())
    text = store("serialize", saved)
    assert store("load", text) == saved


@needs_node
def test_newer_format_is_refused():
    saved = save(mdm_profile())
    saved["format_version"] = 2
    message = store_error("load", json.dumps(saved))
    assert "newer" in message and "reload" in message.lower()


@needs_node
@pytest.mark.parametrize("text, words", [
    ("not json", "This is not a saved OpenProfile profile (.json). To profile a CSV or Excel file, "
                 "use 'browse files' above."),
    ("mdm_id,pan\nM1,X\n", "To profile a CSV or Excel file, use 'browse files' above."),
    (json.dumps({"hello": 1}), "not an OpenProfile profile"),
    (json.dumps([1, 2]), "not an OpenProfile profile"),
    (json.dumps({"format": "openprofile.profile", "format_version": "1", "profile": {}}), "format version"),
    (json.dumps({"format": "openprofile.profile", "format_version": 1, "profile": {"columns": "x"}}), "no profile"),
])
def test_bad_files_are_refused(text, words):
    assert words in store_error("load", text)


@needs_node
def test_a_bare_profile_is_upgraded_from_version_0():
    profile = mdm_profile()
    loaded = store("load", json.dumps(profile))
    assert loaded["format_version"] == 1
    assert loaded["values_policy"]["mode"] == "unknown"
    assert loaded["saved_at"] is None
    assert loaded["profile"] == profile


@needs_node
def test_missing_fields_stay_missing():
    saved = save(mdm_profile())
    del saved["profile"]["relationships"]["copies"]
    del saved["profile"]["columns"][0]["top_patterns"]
    loaded = store("load", json.dumps(saved))
    assert "copies" not in loaded["profile"]["relationships"]
    assert "top_patterns" not in loaded["profile"]["columns"][0]


@needs_node
def test_frozen_version_1_file_still_loads():
    loaded = store("load", FIXTURE_V1.read_text(encoding="utf-8"))
    assert loaded["format_version"] == 1
    assert loaded["source"]["file_name"] == "doctor_master_2026-11.csv"
    assert len(loaded["profile"]["columns"]) == 11


# ------------------------------------------------------------------ page wiring

def _text(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def test_store_is_ascii():
    _text(STORE).encode("ascii")


def test_page_loads_the_store_before_the_app():
    html = _text(STATIC / "index.html")
    assert html.index('src="/static/lab/profile-rules.js"') < html.index('src="/static/profile-store.js"') \
        < html.index('src="/static/app.js"')


def test_save_choice_and_warning_on_the_page():
    html = _text(STATIC / "index.html")
    for needle in ['id="exportJsonItem"', 'id="exportPanel"', 'value="include_values"', 'value="counts_only"',
                   "Include values", "Counts only", "may contain personal data", 'id="exportConfirm"',
                   'id="openSavedInput"']:
        assert needle in html, needle
    app = _text(STATIC / "app.js")
    assert "OpenProfileStore.save(" in app and "OpenProfileStore.load(" in app
