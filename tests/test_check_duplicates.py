"""tools/check_duplicates.py: curated totals from the design, masked real-file report."""
import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "check_duplicates.py"
spec = importlib.util.spec_from_file_location("check_duplicates", TOOL)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def test_tool_and_fixture_are_ascii_and_crlf():
    for path in [TOOL, tool.CURATED]:
        data = path.read_bytes()
        data.decode("ascii")
        assert data.count(b"\r\n") == data.count(b"\n") == data.count(b"\r"), path.name


def test_curated_fixture_is_the_57_row_file_of_the_design():
    columns = tool.column_samples(tool.CURATED)
    assert [c["name"] for c in columns] == ["mdmid", "finalmdmid", "doctor_name", "mobile", "email", "pan",
                                            "address", "pincode", "city", "state", "speciality"]
    assert len(columns[0]["values"]) == 57


def test_expected_totals_are_the_design_totals():
    doc = (REPO / "docs" / "design-duplicate-candidates.md").read_text(encoding="utf-8")
    assert "9 groups, 19 rows: 6 strong, 3 possible." in doc
    assert "6 groups under different IDs (13 rows); 3 already merged (6 rows)." in doc
    assert "Over-merges: 6 IDs checked, 3 listed (3 strong, 0 possible), 7 rows; 1 not enough data to confirm." in doc
    assert "1 PAN conflict; 2 shared-contact pairs; 1 weak pair outside groups; 2 lowered by specialty (1 still grouped)" in doc
    e = tool.EXPECTED
    assert (e["summary.groups"], e["summary.rows"], e["summary.strong"], e["summary.possible"]) == (9, 19, 6, 3)
    assert (e["summary.different"], e["summary.different_rows"], e["summary.merged"], e["summary.merged_rows"]) == (6, 13, 3, 6)
    assert (e["overmerge.checked"], e["overmerge.flagged"], e["overmerge.strong"], e["overmerge.possible"],
            e["overmerge.rows"], e["overmerge.not_confirmed"]) == (6, 3, 3, 0, 7, 1)
    assert (e["counts.pan_conflict_pans"], e["counts.shared_contact"], e["counts.weak_outside"],
            e["counts.lowered_by_specialty"], e["counts.lowered_still_grouped"]) == (1, 2, 1, 2, 1)
    # A PAN conflict is one PAN, on its rows; the pairs are a secondary count.
    assert (e["counts.pan_conflict_rows"], e["counts.pan_conflict_pairs"]) == (2, 1)
    assert tool.CURATED_SETTINGS["id"] == "finalmdmid"


def test_check_totals_names_each_difference():
    counts = {"groups": {"groups": 8}, "lists": {}, "overmerge": {"flagged": 3}}
    problems = tool.check_totals(counts)
    assert "summary.groups: expected 9, got 8" in problems
    assert not any(p.startswith("overmerge.flagged") for p in problems)
    assert "overmerge.checked: expected 6, got None" in problems


SECRET = ["Ravi Secret", "9123456780", "secret@mail.in", "SECRT1234Q", "ID-SECRET-7"]
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def fake_result():
    row = dict(zip(["doctor_name", "mobile", "email", "pan", "finalmdmid"], SECRET))
    pair = {"a": 101, "b": 202, "jw": 0.9, "grade": "pan_conflict", "reason": f"same PAN {SECRET[3]}",
            "evidence": {"pan": True}, "grouped": False}
    return {
        "rows": 5000, "candidate_pairs": 40, "graded_pairs": 12,
        "summary": {"groups": 1, "rows": 2, "strong": 1, "possible": 0, "note": SECRET[0]},
        "groups": [{"rows": [101, 202], "grade": "strong", "status": "different",
                    "links": [{"a": 101, "b": 202, "reason": SECRET[0]}]}],
        "large": [], "links": {"mobile": {"strong": 1, "example": SECRET[1]}},
        "lists": {"shared_contact": [pair]}, "pan_conflicts": [{"rows": [101, 202], "pairs": 1}],
        "counts": {"pan_conflict_pans": 1, "pan_conflict_rows": 2, "pan_conflict_pairs": 1,
                   "shared_contact": 0, "weak_outside": 0},
        "left_out": {"over_cap": [{"kind": "mobile", "value": SECRET[1], "rows": 14}],
                     "invalid": {"mobile": 3}, "name_blocks_over_cap": 0, "name_block_rows_over_cap": 0},
        "overmerge": {"flagged": [{"id": SECRET[4], "rows": [303, 404], "reason": SECRET[2]}],
                      "over_limit": [{"id": SECRET[4], "rows": 61}],
                      "summary": {"checked": 3, "flagged": 1, "strong": 1, "possible": 0, "rows": 2,
                                  "reasons": {"different_pan": 1}, "over_limit": 1},
                      "messages": [f"1 ID has more than 50 rows - {SECRET[4]}"]},
        "details": {"101": row},
        "seconds": 2.5,
    }


DETECTED = {"roles": {"name": "doctor_name"}, "address_on": False, "ready": True, "message": None}


def masked_counts(result=None, extra_groups=0):
    """Run the page's maskedCounts() in Node. extra_groups adds that many groups, and every
    result carries a part that cannot be turned into JSON, as a too-large result cannot."""
    script = tool.MASK_JS + """
const [result, detected, extra] = JSON.parse(require("fs").readFileSync(0, "utf8"));
for (let i = 0; i < extra; i++) result.groups.push({ rows: [i, i + 1, i + 2], grade: "possible",
  links: [{ a: i, b: i + 1, reason: "Ravi Secret" }] });
result.details = { toJSON() { throw new RangeError("Invalid string length"); } };
process.stdout.write(JSON.stringify(maskedCounts(result, detected)));
"""
    run = subprocess.run([NODE, "-e", script], input=json.dumps([result or fake_result(), DETECTED, extra_groups]),
                         capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def assert_no_values(text):
    for value in SECRET:
        assert value not in text, value
    for rid in ["101", "202", "303", "404"]:
        assert not re.search(rf"(?<![0-9.]){rid}(?![0-9])", text), rid


def test_page_sends_back_counts_only():
    page = tool.HARNESS_PAGE
    assert "out.result" not in page and "...out" not in page
    assert "out.counts = maskedCounts(result, detected)" in page
    assert tool.MASK_JS in page


@needs_node
def test_masked_counts_hold_counts_only():
    counts = masked_counts()
    report = tool.masked_report(counts, 3.0, {"renderer_private_gb": 1.2})
    assert_no_values(json.dumps(report))
    assert report["groups"] == {"groups": 1, "rows": 2, "strong": 1, "possible": 0}
    assert report["group_sizes"] == [2]
    assert report["links_by_reason"] == {"mobile": {"strong": 1}}
    assert (report["lists"]["pan_conflict_pans"], report["lists"]["pan_conflict_rows"]) == (1, 2)
    assert report["overmerge"]["flagged"] == 1 and report["overmerge"]["over_limit_rows"] == [61]
    assert report["overmerge"]["by_reason"] == {"different_pan": 1}
    assert report["left_out"]["values_over_cap"] == 1 and report["left_out"]["rows_on_values_over_cap"] == 14
    assert report["engine_seconds"] == 2.5 and report["wall_seconds"] == 3.0
    assert report["peak_memory"] == {"renderer_private_gb": 1.2}


def link(grade="strong", jw=1.0, initials=False, **evidence):
    return {"a": 1, "b": 2, "grade": grade, "jw": jw, "initials": initials, "reason": SECRET[0],
            "evidence": {"pan": False, "mobile": False, "email": False, **evidence}}


@needs_node
def test_different_id_groups_by_strongest_evidence_and_size_and_over_merges_by_reason():
    result = fake_result()
    group = lambda size, status, *links: {"rows": list(range(size)), "grade": "strong", "status": status, "links": list(links)}
    result["groups"] = [
        group(2, "different", link(mobile=True), link(pan=True)),               # same PAN wins
        group(3, "different", link(mobile=True), link(jw=0.95, email=True)),    # same mobile
        group(5, "different", link(email=True)),                                # same email
        group(6, "different", link(jw=0.6, initials=True, mobile=True)),        # initials + contact
        group(10, "different", link("possible", jw=0.95, mobile=True)),         # similar name + contact
        group(11, "different", link("possible", jw=0.93)),                      # other (name, PIN, address)
        group(20, "different", link("shared_contact", jw=0.4, mobile=True)),    # other (names differ)
        group(2, "merged", link(pan=True)),                                     # not a different-ID group
    ]
    flag = lambda *keys: {"id": SECRET[4], "rows": [303, 404], "grade": "possible", "reasons": list(keys), "reason": SECRET[2]}
    result["overmerge"]["flagged"] = [
        flag("diff_pan", "diff_mob"), flag("diff_mob", "shared_word"), flag("diff_email"),
        flag("diff_spec", "shared_word"), flag("nothing_to_compare"), flag("shared_word", "shared_over_cap"),
    ]
    report = masked_counts(result)
    assert_no_values(json.dumps(report))
    different = report["different_groups"]
    assert different["by_evidence"] == {"same_pan": 1, "same_mobile": 1, "same_email": 1, "initials_and_contact": 1,
                                        "similar_name_and_contact": 1, "other": 2}
    assert different["by_size"] == {"2": 1, "3-5": 2, "6-10": 2, "11-20": 2, "over_20": 0}
    om = report["overmerge"]
    assert om["by_main_reason"] == {"different_pan": 1, "different_mobile": 1, "different_email": 1,
                                    "different_specialty": 1, "no_name_word_in_common": 1, "other": 1}
    assert om["no_name_word_in_common"] == 3


@needs_node
def test_different_id_groups_by_distinct_ids_crossed_with_strongest_evidence():
    result = fake_result()
    g = lambda ids, *links: {"rows": [1, 2], "grade": "strong", "status": "different", "ids": ids, "links": list(links)}
    result["groups"] = [
        g(2, link(pan=True)), g(2, link(mobile=True)), g(3, link(email=True)), g(4, link(pan=True)),
        g(5, link("possible", jw=0.93)), g(6, link(mobile=True)), g(9, link(pan=True)), g(1, link(pan=True)),
        {"rows": [1, 2], "grade": "strong", "status": "merged", "ids": 1, "links": [link(pan=True)]},
    ]
    report = masked_counts(result)
    zero = dict.fromkeys(["same_pan", "same_mobile", "same_email", "initials_and_contact",
                          "similar_name_and_contact", "other"], 0)
    assert report["different_groups"]["by_distinct_ids"] == {
        "under_2": {**zero, "same_pan": 1},
        "2": {**zero, "same_pan": 1, "same_mobile": 1},
        "3": {**zero, "same_email": 1},
        "4-5": {**zero, "same_pan": 1, "other": 1},
        "6+": {**zero, "same_pan": 1, "same_mobile": 1},
    }


@needs_node
def test_oversized_result_is_never_sent_back():
    counts = masked_counts(extra_groups=50000)
    text = json.dumps(counts)
    assert len(text) < 5000
    assert_no_values(text)
    assert counts["group_sizes"] == [3] * 10


def test_edge_inputs_cover_the_cleaner_rules():
    text = tool.edge_csv()
    for needle in ["+91 ", "+91-", "919876501234", "09876501234", "9999999999", "noemail@example.com",
                   "D'Souza", "\u0131", "\u00a0", " NA ", "null"]:
        assert needle in text, needle
