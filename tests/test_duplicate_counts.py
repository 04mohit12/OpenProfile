"""Duplicate-check counts in saved profiles (build step 9).

Saved profiles keep only counts and column names, never a
value, a row number or an ID. Synthetic data only (see test_duplicate_panel.py).
"""
import pytest

from test_duplicate_panel import HEADLINE, SAVED_NOTE, browser_profile, needs_node, page, result


@needs_node
def test_saved_profile_shows_saved_counts_only():
    value = page("""
      const c = OpenProfileDuplicatePanel.countsOnly(R);
      const text = JSON.stringify(OpenProfileStore.save({ ...P, duplicate_check: c }, { mode: "include_values", label: "S",
        source: { file_name: "doctors.csv", file_type: "csv" } }));
      await openSavedProfile({ target: { files: [{ name: "s.json", text: async () => text }], value: "" } });
      return { texts: texts("dupNote").concat(texts("dupHeadline"), texts("dupDetails")),
               button: Boolean(find(document.getElementById("dupDetails"), (n) => n.tagName === "BUTTON")) };
    """, P=browser_profile(), R=result())
    assert SAVED_NOTE in value["texts"] and HEADLINE in value["texts"]
    assert not value["button"]


# --------------------------------------------------------------- what is saved

@needs_node
@pytest.mark.parametrize("mode", ["include_values", "counts_only"])
def test_store_keeps_only_the_counts(mode):
    value = page("""
      const c = OpenProfileDuplicatePanel.countsOnly(R);
      const dirty = { ...c, details: R.details, groups_list: R.groups, overmerge: { ...c.overmerge, ids: ["X1"] } };
      return OpenProfileStore.save({ ...P, duplicate_check: dirty }, { mode: M, label: "S",
        source: { file_name: "d.csv", file_type: "csv" } }).profile.duplicate_check;
    """, P=browser_profile(), R=result(), M=mode)
    assert "details" not in value and "groups_list" not in value
    assert "ids" not in value["overmerge"]
    assert value["different"] == 6 and value["id_column"] == "finalmdmid"
    assert (value["pan_conflict_pans"], value["pan_conflict_rows"]) == (1, 2)
