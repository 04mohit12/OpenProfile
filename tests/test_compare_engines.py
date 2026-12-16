"""tools/compare_engines.py masks mismatch paths unless --show-values is given.

It is run on real data (column names only), so a path must never carry a
value: only field names the profiler writes and the file's own column names
are shown; anything else becomes ***. The browser part needs a real browser
and is not tested here; the reporting is.
"""
import copy
import importlib.util
import json
from pathlib import Path

from fastapi.encoders import jsonable_encoder

from backend.app.services.file_profiler import profile_csv

TOOL = Path(__file__).resolve().parents[1] / "tools" / "compare_engines.py"
spec = importlib.util.spec_from_file_location("compare_engines", TOOL)
compare_engines = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare_engines)

SECRET = "Zorbatown"   # synthetic value that must not appear in masked output


def synthetic_profile(tmp_path):
    path = tmp_path / "people.csv"
    rows = ["id,city,amount"] + [f"{i},{SECRET}{i % 3},{i}.5" for i in range(30)]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return jsonable_encoder(profile_csv(str(path)))


def browser_with_value_paths(main):
    """A browser result whose differences would put values into paths.

    Adds a value-keyed field (value_counts) to both results, with different
    counts; no profile field is keyed by value today, but one may be later.
    """
    for column in main["columns"]:
        if column["name"] == "city":
            column["value_counts"] = {f"{SECRET}0": 2}
    browser = copy.deepcopy(main)
    city = next(c for c in browser["columns"] if c["name"] == "city")
    city["top_values"][0]["value"] = "other"                 # value inside a known field
    city["value_counts"] = {f"{SECRET}0": 1}                  # a field keyed by a value
    browser["columns"].append({**city, "name": f"{SECRET}1"})  # header misread as data
    return browser


def report(main, browser, show_values):
    lines, differences, _checked = compare_engines.report_lines(main, browser, show_values, limit=100)
    return "\n".join(lines), differences


def test_mismatch_paths_are_masked_by_default(tmp_path):
    main = synthetic_profile(tmp_path)
    text, differences = report(main, browser_with_value_paths(main), show_values=False)
    assert differences >= 3
    assert SECRET not in text
    assert "columns[city].top_values[0].value" in text      # known field, own column
    assert "columns[city].***" in text                       # value-keyed field
    assert "columns (names or order)" in text
    assert "main=" not in text and "other" not in text       # no values at all


def test_show_values_prints_paths_and_values_for_synthetic_files(tmp_path):
    main = synthetic_profile(tmp_path)
    text, _ = report(main, browser_with_value_paths(main), show_values=True)
    assert f"columns[city].value_counts.{SECRET}0" in text
    assert "browser='other'" in text


def test_every_field_the_profiler_writes_is_a_known_name(tmp_path):
    known = compare_engines.known_field_names()
    seen = set()

    def walk(node):
        if isinstance(node, dict):
            seen.update(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(synthetic_profile(tmp_path))
    assert seen - known == set()
    assert SECRET not in "".join(known)


def test_equal_profiles_report_no_paths(tmp_path):
    main = synthetic_profile(tmp_path)
    text, differences = report(main, copy.deepcopy(main), show_values=False)
    assert differences == 0 and text == ""


def test_multipass_option_reaches_the_browser_engine():
    # --multipass runs the browser engine as for large files, so the usual
    # field-by-field comparison also covers the multi-pass path.
    assert 'params.get("multipass")' in compare_engines.HARNESS_PAGE
    assert 'engine.profileFile(file, "auto", () => {}, options)' in compare_engines.HARNESS_PAGE
    budget = json.loads(compare_engines.SMALL_MULTIPASS_BUDGET)
    assert budget["groupBytes"] < 100 and budget["aggBytes"] > 0
