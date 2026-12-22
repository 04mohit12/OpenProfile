"""The synthetic files with planted errors, and the tool that scores the checks on them."""
import csv
import json

import pytest

from backend.app.services.file_profiler import profile_csv
from tools import make_check_data, score_checks


def test_same_seed_same_files_and_another_seed_others(tmp_path):
    for folder, seed in (("a", 3), ("b", 3), ("c", 4)):
        make_check_data.make(tmp_path / folder, seed=seed, files=["claims", "library"], scale=0.1)
    read = lambda folder, name: (tmp_path / folder / name).read_bytes()  # noqa: E731
    for name in ("claims.csv", "library.csv", "truth.json"):
        assert read("a", name) == read("b", name)
        assert read("a", name) != read("c", name)


def test_every_domain_names_real_columns_and_both_kinds(tmp_path):
    truth = make_check_data.make(tmp_path, seed=3, scale=0.1)
    assert json.loads((tmp_path / "truth.json").read_text(encoding="utf-8")) == truth
    assert len(truth["files"]) == 12
    assert set(score_checks.BLIND) < {name[:-4] for name in truth["files"]}
    for name, entry in truth["files"].items():
        with open(tmp_path / name, encoding="utf-8", newline="") as f:
            header = set(next(csv.reader(f)))
        assert entry["planted"] and entry["clean"], name
        for item in entry["planted"] + entry["clean"] + entry["also_fair"]:
            assert item["check"] in score_checks.CHECKS
            assert item["column"] in header and (item.get("other") or item["column"]) in header


def test_unknown_file_is_refused(tmp_path):
    with pytest.raises(ValueError, match="Unknown file"):
        make_check_data.make(tmp_path, files=["nothing"])


def test_scorer_tells_found_missed_false_alarm_and_also_fair(tmp_path):
    rows = [[f"{i}.5", f"{i}.5", f"{i}.5", f"{i}.5"] for i in range(1, 301)]
    for column in (0, 1, 2):
        rows[column][column] = "-7.5"
    path = tmp_path / "t.csv"
    path.write_text("\n".join(",".join(r) for r in [["price", "cost", "rate", "weight"], *rows]), encoding="utf-8")
    truth = {"planted": [{"check": "negative", "column": "price", "rows": 1},
                         {"check": "negative", "column": "weight", "rows": 2}],
             "also_fair": [{"check": "negative", "column": "cost"}],
             "clean": [{"check": "negative", "column": "rate", "why": "a rate can be negative"}]}
    assert sorted(score_checks.score(path, truth)) == [
        ("negative", "also fair", "cost", None, 1, "not declared"),
        ("negative", "false alarm", "rate", None, 1, "a rate can be negative"),
        ("negative", "found", "price", None, 1, 1),
        ("negative", "missed", "weight", None, None, 2),
    ]


def test_checks_keep_their_score_on_two_files(tmp_path):
    """A rule change that finds less, or flags clean columns, shows here first."""
    truth = make_check_data.make(tmp_path, seed=1, files=["claims", "freight"])
    results = [r for name, t in truth["files"].items() for r in score_checks.score(tmp_path / name, t)]
    assert [r for r in results if r[1] in ("missed", "false alarm")] == []
    assert sum(r[1] == "found" for r in results) == sum(
        len({(p["check"], p["column"], p.get("other")) for p in t["planted"]}) for t in truth["files"].values())


def test_scorer_reads_a_file_as_the_app_does(tmp_path):
    make_check_data.make(tmp_path, seed=1, files=["claims"], scale=0.2)
    path = tmp_path / "claims.csv"
    app = score_checks.flagged(profile_csv(str(path)))
    truth = json.loads((tmp_path / "truth.json").read_text(encoding="utf-8"))["files"]["claims.csv"]
    scored = {(r[0], r[2], r[3]): r[4] for r in score_checks.score(path, truth) if r[1] != "missed"}
    assert app == scored and app


def test_count_of_one_file_shows_names_and_rows_but_no_value(tmp_path, capsys):
    path = tmp_path / "orders.csv"
    rows = [f"X{i:05d},2024-01-{i % 9 + 1:02d},2024-02-{i % 9 + 1:02d}" for i in range(300)]
    rows[7] = "secret,2024-03-05,2024-02-01"
    path.write_text("\n".join(["Order Code,start_date,end_date", *rows]), encoding="utf-8")
    assert score_checks.main(["--count", str(path)]) == 0
    out = capsys.readouterr().out
    assert "shape" in out and "Order Code" in out and "end_date | start_date" in out
    assert not any(value in out for value in ("secret", "X0", "2024", "LL", "A99"))


def test_count_of_an_unreadable_file_shows_only_the_error_type(tmp_path, capsys):
    path = tmp_path / "private_name.csv"
    path.write_text("a,b\n1,2\nsecret,2,3,4\n", encoding="utf-8")
    assert score_checks.main(["--count", str(path)]) == 1
    out = capsys.readouterr()
    assert "could not be profiled" in out.out
    assert "secret" not in out.out + out.err
