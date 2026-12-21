"""Opening a saved profile runs every render path without errors.

The real page scripts (app.js and the scripts it loads) run in Node with a
small fake DOM (tests/js/saved_profile_harness.js): open the file the way
"Open saved profile" does, show every column in the inspector, export to
Excel. Synthetic data only.
"""
import copy
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
HARNESS = ROOT / "tests" / "js" / "saved_profile_harness.js"
STORE = STATIC / "profile-store.js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
pytestmark = needs_node

WITHHELD_NOTE = "Examples withheld (identity column)"


def open_saved(saved, name="synthetic_profile.json", steps=("open", "inspect", "export"), baseline=None,
               fresh=False, tz=None):
    text = saved if isinstance(saved, str) else json.dumps(saved)
    env = {**os.environ, "TZ": tz} if tz else None
    result = subprocess.run(
        [NODE, str(HARNESS), str(STATIC)],
        input=json.dumps({"text": text, "name": name, "steps": list(steps), "baseline": baseline, "fresh": fresh}),
        capture_output=True, text=True, encoding="utf-8", timeout=60, env=env,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def save_with_store(profile, mode):
    script = (
        "const S = require(process.argv[1]);"
        "const p = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "process.stdout.write(JSON.stringify(S.save(p.profile, { mode: p.mode, label: 'Synthetic',"
        " savedAt: '2026-12-11T10:00:00+05:30', source: { file_name: 'synthetic.csv', file_type: 'csv' } })));"
    )
    result = subprocess.run(
        [NODE, "-e", script, str(STORE)], input=json.dumps({"profile": profile, "mode": mode}),
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(result.stdout)


def column(name, inferred="Text", distinct=40, **extra):
    base = {
        "name": name, "inferred_type": inferred, "data_type": "String", "total_rows": 600,
        "null_count": 0, "null_percentage": 0.0, "blank_count": 0, "blank_percentage": 0.0,
        "filled_count": 600, "completeness_percentage": 100.0,
        "distinct_count": distinct, "distinct_percentage": round(distinct / 6, 2),
        "is_unique": distinct == 600, "is_candidate_key": distinct == 600, "is_constant": False, "is_empty": False,
        "validation_type": None, "validity_percentage": None, "valid_count": None, "invalid_count": None,
        "top_values": [{"value": f"{name}-a", "count": 30, "percentage": 5.0},
                       {"value": f"{name}-b", "count": 20, "percentage": 3.33}],
        "all_values_listed": False,
        "placeholder_count": 1, "placeholder_values": [{"value": "NA", "count": 1}],
        "punctuation_variant_count": 1,
        "punctuation_variant_groups": [{"values": [{"value": "A.B", "count": 1}, {"value": "AB", "count": 2}]}],
        "flag_pair": None, "flag_other_count": 0, "flag_other_values": [],
        "top_patterns": [{"pattern": "AAAAA9999A", "count": 600, "percentage": 100.0}],
        "min_length": 3, "max_length": 12, "avg_length": 8.0,
        "date_format": None, "date_min": None, "date_max": None,
        "numeric_min": None, "numeric_max": None, "numeric_mean": None, "numeric_median": None,
        "numeric_q1": None, "numeric_q3": None, "numeric_stddev": None, "numeric_iqr": None,
    }
    base.update(extra)
    return base


def example(value, *deps):
    return {"value": value, "rows": sum(r for _, r in deps),
            "dependents": [{"value": v, "rows": r} for v, r in deps]}


def synthetic_profile():
    """A synthetic doctor master: mdm_id, PAN (identity), name, state, city,
    fee (numbers), registered_on (dates), gender (flag), with every kind of
    relationship and a near key."""
    columns = [
        column("mdm_id", "Identifier", 300, top_patterns=[{"pattern": "A99999", "count": 600, "percentage": 100.0}]),
        column("pan", "PAN", 301, validation_type="PAN", validity_percentage=100.0, valid_count=600, invalid_count=0,
               text_checked_count=600),
        column("doctor_name", "Text", 300),
        column("state", "Text", 5),
        column("city", "Text", 15),
        column("city_copy", "Text", 15),
        column("fee", "Integer", 50, data_type="Int64", numeric_min=100, numeric_max=149, numeric_mean=124.5,
               numeric_median=124.5, numeric_q1=112, numeric_q3=137, numeric_stddev=14.4, numeric_iqr=25),
        column("registered_on", "Date", 81, date_format="YYYY-MM-DD", date_min="2025-01-10", date_max="2025-09-18"),
        column("gender", "Flag", 3, flag_pair="M/F", flag_other_count=2,
               flag_other_values=[{"value": "X", "count": 2}]),
    ]
    rel = {
        "rows_checked": 600, "search_complete": True,
        "columns_considered": ["mdm_id", "pan", "state", "city"],
        "copies": [{"column": "city_copy", "copy_of": "city", "rows": 600}],
        "placeholders_left_out": [{"column": "city", "rows": 3}],
        "same_information": [["mdm_id", "doctor_name"]],
        "rules": [{"determinant": "city", "dependent": "state", "values": 15, "tested_values": 15, "rows": 600,
                   "coverage_percentage": 100.0, "low_coverage": False}],
        "exceptions": [
            {"determinant": "mdm_id", "dependent": "pan", "values": 300, "tested_values": 300, "rows": 600,
             "coverage_percentage": 100.0, "low_coverage": False, "inconsistent_values": 1,
             "consistency_percentage": 99.67,
             "examples": [example("M00005", ("ABCDE1005F", 1), ("ZZZZZ9999Z", 1))]},
            {"determinant": "city", "dependent": "state", "values": 15, "tested_values": 15, "rows": 600,
             "coverage_percentage": 100.0, "low_coverage": False, "inconsistent_values": 1,
             "consistency_percentage": 93.33,
             "examples": [example("Goa-city1", ("Goa", 39), ("Kerala", 1))]},
        ],
        "exceptions_hidden": 0,
        "tendencies": [
            {"determinant": "pan", "dependent": "gender", "values": 300, "tested_values": 300, "rows": 600,
             "coverage_percentage": 100.0, "low_coverage": False, "inconsistent_values": 2,
             "consistency_percentage": 99.33,
             "examples": [example("ABCDE1007F", ("M", 1), ("F", 1))]},
        ],
        "tendencies_hidden": 0,
    }
    near = {"columns": ["state", "city"], "repeated_combination_count": 1,
            "repeated_combinations": [{"values": ["Goa", "Goa-city1"], "rows": 2}]}
    return {
        "total_rows": 600, "total_columns": len(columns), "duplicate_row_count": 0,
        "duplicate_row_percentage": 0.0, "columns": columns, "relationships": rel,
        "key_analysis": {"rows_checked": 600, "duplicate_rows_excluded": 0,
                         "eligible_columns": ["mdm_id", "pan", "state"], "keys": [], "near_key": near},
    }


def include_values_saved():
    """Saved with "Include values": the PAN exception loses its examples (the
    store does this), and, as in older files, the tendency and the other
    exception carry no examples key either."""
    saved = save_with_store(synthetic_profile(), "include_values")
    rel = saved["profile"]["relationships"]
    for item in rel["tendencies"]:
        item.pop("examples", None)
    for rule in rel["rules"]:
        rule.pop("examples", None)
    return saved


def assert_clean(result):
    assert result["opened"], result["messages"]
    assert result["errors"] == []
    assert result["messages"]["open"]["text"] == ""
    assert "Showing a saved profile" in result["messages"]["results"]["text"]


# --- 1. Relationships without examples ---------------------------------------------------------

def test_fixture_matches_what_the_store_saves():
    saved = include_values_saved()
    policy = saved["values_policy"]
    assert policy["mode"] == "include_values"
    assert "pan" in policy["withheld_columns"]
    assert "examples" in policy["removed_fields"]
    pan_exception = next(e for e in saved["profile"]["relationships"]["exceptions"] if e["dependent"] == "pan")
    assert "examples" not in pan_exception
    assert all("examples" not in t for t in saved["profile"]["relationships"]["tendencies"])


def test_relationships_without_examples_open_cleanly():
    result = open_saved(include_values_saved(), steps=("open",))
    assert_clean(result)
    shown = "\n".join(result["texts"])
    assert "mdm_id → pan" in shown
    assert "Mostly consistent (tendencies)" in shown


def test_examples_withheld_by_the_values_policy_are_explained():
    result = open_saved(include_values_saved(), steps=("open",))
    shown = "\n".join(result["texts"])
    assert shown.count(WITHHELD_NOTE) == 2  # the mdm_id -> pan exception and the pan -> gender tendency
    # The city -> state exception still shows its examples, and no note.
    assert "Goa-city1" in shown


def test_examples_missing_for_another_reason_say_none_were_saved():
    saved = include_values_saved()
    rel = saved["profile"]["relationships"]
    city = next(e for e in rel["exceptions"] if e["dependent"] == "state")
    del city["examples"]
    result = open_saved(saved, steps=("open",))
    assert_clean(result)
    assert "Examples not saved in this file" in "\n".join(result["texts"])


def test_relationship_lists_may_be_missing():
    saved = include_values_saved()
    rel = saved["profile"]["relationships"]
    for key in ("copies", "placeholders_left_out", "same_information", "rules", "tendencies"):
        rel.pop(key)
    for e in rel["exceptions"]:
        e.pop("examples", None)
    result = open_saved(saved, steps=("open",))
    assert_clean(result)


# --- 2. Every field the values policy removes, on every render path -----------------------------
# Paths: overview (summary, key panel, relationships panel, column explorer),
# inspector (showColumnDetails for every column), Excel export (exportProfile("xlsx", ...)).

COLUMN_FIELDS = ["top_values", "placeholder_values", "punctuation_variant_groups", "flag_other_values",
                 "date_min", "date_max", "numeric_min", "numeric_max", "numeric_mean", "numeric_median",
                 "numeric_q1", "numeric_q3"]


def assert_no_errors(result):
    assert result["opened"], result["messages"]
    assert result["errors"] == []
    assert result["messages"]["open"]["text"] == ""
    assert "error" not in result["messages"]["results"]["cls"], result["messages"]["results"]["text"]
    broken = [t for t in result["texts"] + result["cells"] if "undefined" in t or "NaN" in t or "[object Object]" in t]
    assert broken == []


def test_inspector_relationships_without_examples():
    result = open_saved(include_values_saved(), steps=("open", "inspect"))
    assert_no_errors(result)
    assert WITHHELD_NOTE in "\n".join(result["texts"])


def test_excel_export_relationships_without_examples():
    result = open_saved(include_values_saved(), steps=("open", "export"))
    assert_no_errors(result)
    assert result["messages"]["results"]["text"].startswith("Excel file created")
    assert any(WITHHELD_NOTE in cell for cell in result["cells"])
    assert not any("ABCDE1005F" in cell for cell in result["cells"])


def test_near_key_with_a_withheld_column():
    profile = synthetic_profile()
    profile["key_analysis"]["near_key"]["columns"] = ["pan", "state"]
    profile["key_analysis"]["near_key"]["repeated_combinations"] = [{"values": ["ABCDE1005F", "Goa"], "rows": 2}]
    saved = save_with_store(profile, "include_values")
    assert "repeated_combinations" not in saved["profile"]["key_analysis"]["near_key"]
    result = open_saved(saved)
    assert_no_errors(result)
    assert "Repeated combinations withheld (identity column)" in "\n".join(result["texts"])


@pytest.mark.parametrize("field", COLUMN_FIELDS)
def test_column_field_removed_on_every_column(field):
    saved = include_values_saved()
    for col in saved["profile"]["columns"]:
        col.pop(field, None)
    assert_no_errors(open_saved(saved))


# --- 3. Counts only -----------------------------------------------------------------------------

def counts_only_saved():
    profile = synthetic_profile()
    profile["key_analysis"]["near_key"]["columns"] = ["state", "city"]
    return save_with_store(profile, "counts_only")


def test_counts_only_fixture_has_no_values():
    saved = counts_only_saved()
    policy = saved["values_policy"]
    assert policy["mode"] == "counts_only"
    for field in ("top_values", "placeholder_values", "punctuation_variant_groups", "flag_other_values",
                  "examples", "repeated_combinations"):
        assert field in policy["removed_fields"], field
    text = json.dumps(saved["profile"])
    for value in ("ABCDE1005F", "Goa-city1", "mdm_id-a", "A.B"):
        assert value not in text


def test_counts_only_profile_opens_inspects_and_exports_cleanly():
    result = open_saved(counts_only_saved())
    assert_no_errors(result)
    assert result["messages"]["results"]["text"].startswith("Excel file created")
    shown = "\n".join(result["texts"])
    assert "Examples withheld (counts only)" in shown
    assert "Repeated combinations withheld (counts only)" in shown
    assert any("Examples withheld (counts only)" in cell for cell in result["cells"])
    for value in ("ABCDE1005F", "Goa-city1", "mdm_id-a"):
        assert value not in shown
        assert not any(value in cell for cell in result["cells"])


# --- 4. Wrong file type -------------------------------------------------------------------------

WRONG_TYPE = ("This is not a saved OpenProfile profile (.json). "
              "To profile a CSV or Excel file, use 'browse files' above.")


@pytest.mark.parametrize("name, text", [
    ("doctors.csv", "mdm_id,state\nM00001,Goa\n"),
    ("doctors.xlsx", "PK\x03\x04\x14\x00binary workbook"),
    ("doctors.txt", "mdm_id|state\n"),
    ("broken.json", "mdm_id,state\nM00001,Goa\n"),
])
def test_wrong_file_type_says_how_to_profile_a_file(name, text):
    result = open_saved(text, name=name, steps=("open",))
    assert not result["opened"]
    assert result["errors"] == []
    assert result["messages"]["open"]["text"] == WRONG_TYPE
    assert "error" in result["messages"]["open"]["cls"]


@pytest.mark.parametrize("name", ["PROFILE.JSON", "Profile.Json"])
def test_json_extension_is_not_case_sensitive(name):
    result = open_saved(include_values_saved(), name=name, steps=("open",))
    assert_clean(result)


# --- 5. Counts only: no single record value --------------------------------------------------------

SINGLE_VALUE_FIELDS = ["numeric_min", "numeric_max", "numeric_median", "numeric_q1", "numeric_q3",
                       "date_min", "date_max"]
COUNTS_ONLY_NOTE = "withheld (counts only)"


def test_counts_only_saves_no_min_max_median_quartile_or_date():
    saved = counts_only_saved()
    cols = {c["name"]: c for c in saved["profile"]["columns"]}
    for name in ("fee", "registered_on"):
        for field in SINGLE_VALUE_FIELDS:
            assert field not in cols[name], (name, field)
    assert (cols["fee"]["numeric_mean"], cols["fee"]["numeric_stddev"], cols["fee"]["numeric_iqr"]) == (124.5, 14.4, 25)
    assert cols["registered_on"]["date_format"] == "YYYY-MM-DD"
    assert set(SINGLE_VALUE_FIELDS) <= set(saved["values_policy"]["removed_fields"])
    text = json.dumps(saved["profile"])
    assert "2025-01-10" not in text and "2025-09-18" not in text


def test_include_values_keeps_min_max_and_dates_of_other_columns():
    cols = {c["name"]: c for c in include_values_saved()["profile"]["columns"]}
    assert (cols["fee"]["numeric_min"], cols["fee"]["numeric_max"], cols["fee"]["numeric_median"]) == (100, 149, 124.5)
    assert (cols["fee"]["numeric_q1"], cols["fee"]["numeric_q3"]) == (112, 137)
    assert (cols["registered_on"]["date_min"], cols["registered_on"]["date_max"]) == ("2025-01-10", "2025-09-18")


def test_counts_only_inspector_says_single_values_are_withheld():
    result = open_saved(counts_only_saved(), steps=("open", "inspect"))
    assert_no_errors(result)
    fee, dates = result["inspected"]["fee"], result["inspected"]["registered_on"]
    for card in ("numericMin", "numericMax", "numericMedian", "numericQ1", "numericQ3"):
        assert fee[card].lower() == COUNTS_ONLY_NOTE, (card, fee[card])
    assert fee["numericMean"] == "124.5" and fee["numericIqr"] == "25"     # aggregates still shown
    assert dates["dateMin"].lower() == COUNTS_ONLY_NOTE and dates["dateMax"].lower() == COUNTS_ONLY_NOTE
    assert dates["dateFormat"] == "YYYY-MM-DD"


def test_counts_only_export_says_single_values_are_withheld():
    result = open_saved(counts_only_saved(), steps=("open", "export"))
    assert_no_errors(result)
    numeric = [c for c in result["cells"] if c.startswith("Min: ")]
    assert numeric, "numeric statistics row missing"
    assert f"Min: {COUNTS_ONLY_NOTE}, max: {COUNTS_ONLY_NOTE}" in numeric[0]
    assert "Mean: 124.5" in numeric[0] and "IQR: 25" in numeric[0]
    dates = [c for c in result["cells"] if c.startswith("Nulls: ") and "Earliest" in c]
    assert dates and f"Earliest: {COUNTS_ONLY_NOTE}" in dates[0] and f"Latest: {COUNTS_ONLY_NOTE}" in dates[0]
    comments = "\n".join(result["cells"])
    assert "mean 124.5" in comments and "2025-01-10" not in comments


def test_compare_with_a_counts_only_baseline_lists_ranges_as_not_compared():
    baseline = json.dumps(counts_only_saved())
    result = open_saved(include_values_saved(), steps=("open", "compare"), baseline=baseline)
    assert_no_errors(result)
    skipped = {(n["column"], n["check"]): n["reason"] for n in result["not_compared"]}
    assert skipped[("fee", "Numeric range")] == "values not saved in the baseline (counts only)"
    assert skipped[("registered_on", "Latest date")] == "values not saved in the baseline (counts only)"
    assert "Not compared" in "\n".join(result["texts"])


# --- 6. Placeholder values of withheld columns -------------------------------------------------------

IDENTITY_NOTE = "withheld (identity column)"


@pytest.mark.parametrize("mode", ["include_values", "counts_only"])
def test_withheld_placeholder_values_are_explained(mode):
    saved = save_with_store(synthetic_profile(), mode)
    pan = {c["name"]: c for c in saved["profile"]["columns"]}["pan"]
    assert "placeholder_values" not in pan and pan["placeholder_count"] == 1
    result = open_saved(saved)
    assert_no_errors(result)
    assert IDENTITY_NOTE in result["inspected"]["pan"]["textQualityList"].lower()
    comments = [c for c in result["cells"] if "placeholder value" in c]
    assert any(f"1 placeholder value should be treated as missing; values {IDENTITY_NOTE}." in c for c in comments)
    assert not any("()" in c for c in comments)
    cells = result["cells"]
    label = "Placeholder values (NA, NULL, -, ...)"
    pan_row = [cells[i + 2] for i in range(len(cells) - 2) if cells[i] == "pan" and cells[i + 1] == label]
    assert pan_row == [IDENTITY_NOTE]


# --- 7. Counts only: aggregates of tiny columns ------------------------------------------------------

def test_counts_only_tiny_column_aggregates_are_explained():
    profile = synthetic_profile()
    profile["columns"].append(column("bonus", "Integer", 2, data_type="Int64", null_count=598, filled_count=2,
                                     numeric_min=10, numeric_max=30, numeric_mean=20, numeric_median=20,
                                     numeric_q1=15, numeric_q3=25, numeric_stddev=14.14, numeric_iqr=10,
                                     numeric_outlier_count=0, numeric_invalid_count=0))
    profile["columns"].append(column("visit_date", "Date", 1, null_count=599, filled_count=1, date_format="YYYY-MM-DD",
                                     date_min="2024-05-06", date_max="2024-05-06",
                                     year_distribution=[{"year": 2024, "count": 1}]))
    result = open_saved(save_with_store(profile, "counts_only"))
    assert_no_errors(result)
    bonus = result["inspected"]["bonus"]
    for card in ("numericMean", "numericStddev", "numericIqr"):
        assert bonus[card].lower() == COUNTS_ONLY_NOTE, (card, bonus[card])
    assert result["inspected"]["fee"]["numericMean"] == "124.5"            # 600 values: mean kept
    assert COUNTS_ONLY_NOTE in result["inspected"]["visit_date"]["dateChecks"].lower()
    cells = result["cells"]
    stats = [cells[i + 2] for i in range(len(cells) - 2) if cells[i] == "bonus" and cells[i + 1] == "Numeric statistics"]
    assert stats and f"Mean: {COUNTS_ONLY_NOTE}" in stats[0] and f"IQR: {COUNTS_ONLY_NOTE}" in stats[0]
    years = [cells[i + 2] for i in range(len(cells) - 2)
             if cells[i] == "visit_date" and cells[i + 1] == "Year-wise distribution"]
    assert years == [COUNTS_ONLY_NOTE]


# --- 8. Examples of ID-number columns -----------------------------------------------------------------

@pytest.mark.parametrize("mode", ["include_values", "counts_only"])
def test_examples_of_id_number_columns_say_identity_column(mode):
    profile = synthetic_profile()
    profile["columns"] += [column("mrn", "Code", 600), column("reg_no", "Code", 300)]
    rel = profile["relationships"]
    rel["exceptions"].append({"determinant": "mrn", "dependent": "state", "values": 600, "tested_values": 600,
                              "rows": 600, "coverage_percentage": 100.0, "low_coverage": False,
                              "inconsistent_values": 1, "consistency_percentage": 99.83,
                              "examples": [example("MRN-0001", ("Goa", 1), ("Kerala", 1))]})
    rel["tendencies"].append({"determinant": "city", "dependent": "reg_no", "values": 15, "tested_values": 15,
                              "rows": 600, "coverage_percentage": 100.0, "low_coverage": False,
                              "inconsistent_values": 2, "consistency_percentage": 86.67,
                              "examples": [example("Goa-city1", ("REG-0001", 1), ("REG-0002", 1))]})
    result = open_saved(save_with_store(profile, mode), steps=("open",))
    assert_no_errors(result)
    shown = "\n".join(result["texts"])
    # mdm_id -> pan, pan -> gender, mrn -> state and city -> reg_no: the same note for each, in both modes.
    assert shown.count(WITHHELD_NOTE) == 4, shown
    assert "MRN-0001" not in shown and "REG-0001" not in shown


# --- 9. The header says a saved profile is open ------------------------------------------------------

def test_fresh_profile_shows_profile_complete():
    result = open_saved(synthetic_profile(), name="synthetic.csv", steps=("open",), fresh=True)
    assert result["opened"] and result["errors"] == []
    h = result["header"]
    assert h["complete"]["text"].strip() == "Profile complete" and not h["complete"]["hidden"]
    assert h["saved"]["hidden"] and h["origin"]["hidden"]
    assert not h["export"]["hidden"]


@pytest.mark.parametrize("mode,shown", [("include_values", "Include values"), ("counts_only", "Counts only")])
def test_saved_profile_shows_the_saved_badge(mode, shown):
    result = open_saved(save_with_store(synthetic_profile(), mode), name="doctor_nov.json", steps=("open",))
    assert_no_errors(result)
    h = result["header"]
    assert h["complete"]["hidden"]
    assert not h["saved"]["hidden"]
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<span class="status-tag status-saved hidden" id="savedProfileTag">' in html   # blue, not green
    assert h["saved"]["text"].strip() == "Saved profile \u00b7 saved 2026-12-11 \u00b7 Synthetic"
    assert not h["origin"]["hidden"]
    assert h["origin"]["text"] == f"Opened from doctor_nov.json \u00b7 values: {shown}"
    assert h["meta"]["text"] == "600 rows | 9 columns"           # the line under the name is unchanged
    assert not h["export"]["hidden"]                             # a saved profile exports all three formats too
    assert "Showing a saved profile" in result["messages"]["results"]["text"]   # the note stays


def test_saved_badge_uses_the_local_date():
    saved = save_with_store(synthetic_profile(), "include_values")
    saved["saved_at"] = "2026-12-11T20:30:00Z"                  # 02:00 on 12 December in India
    h = open_saved(saved, steps=("open",), tz="Asia/Kolkata")["header"]
    assert "saved 2026-12-12" in h["saved"]["text"]


def test_saved_badge_without_a_label():
    saved = save_with_store(synthetic_profile(), "counts_only")
    saved["label"] = ""
    h = open_saved(saved, steps=("open",))["header"]
    assert h["saved"]["text"].strip() == "Saved profile \u00b7 saved 2026-12-11"


def test_compare_header_says_current_is_a_saved_profile():
    baseline = json.dumps(counts_only_saved())
    result = open_saved(include_values_saved(), steps=("open", "compare"), baseline=baseline)
    assert_no_errors(result)
    strip = result["header"]["strip"]["text"]
    assert "Current: saved profile from 2026-12-11" in strip, strip
    assert "Baseline: Synthetic, saved 2026-12-11" in strip, strip


def test_compare_header_of_a_fresh_run_names_the_file():
    baseline = json.dumps(counts_only_saved())
    result = open_saved(synthetic_profile(), name="synthetic.csv", steps=("open", "compare"),
                        baseline=baseline, fresh=True)
    assert result["opened"] and result["errors"] == []
    strip = result["header"]["strip"]["text"]
    assert "Current: synthetic.csv" in strip and "saved profile" not in strip, strip
