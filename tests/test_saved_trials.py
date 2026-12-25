from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from small_eval import GRADER, make_eval, save_trial

from sift_eval.grader import grade_suite
from sift_eval.saved_trials import (
    TrialAddressError,
    TrialNotFoundError,
    find_trial_dir,
    list_trials,
    trial_reason,
    trial_record,
)
from sift_eval.store import load_suite

# The same table is read by ui/src/screens/failures/trialRecord.test.ts.
REASON_CASES = json.loads(
    (Path(__file__).parents[1] / "ui/src/screens/failures/reasonCases.json").read_text(
        encoding="utf-8"
    )
)


@pytest.mark.parametrize("case", REASON_CASES, ids=lambda case: case["name"])
def test_a_reason_is_the_one_the_trial_screen_gives(case: dict) -> None:
    grade = case["grade"]
    if grade is not None:
        checks = [SimpleNamespace(**check) for check in grade["checks"]]
        grade = SimpleNamespace(**{**grade, "checks": checks})
    assert trial_reason(SimpleNamespace(**case["run"]), grade) == case["reason"]


def test_a_listed_trial_names_the_check_that_failed_it(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    save_trial(root, "20261225T100000Z-aaa111", output="ok")
    save_trial(root, "20261225T110000Z-bbb222", output="no")
    grade_suite(load_suite(root))

    failed, passed = list_trials(load_suite(root), "default")

    assert (failed["verdict"], passed["verdict"]) == ("fail", "pass")
    assert passed["reason"] is None
    trial_dir = find_trial_dir(load_suite(root), "t1", "default", failed["trial_id"])
    record = trial_record(load_suite(root), "default", trial_dir)
    assert failed["reason"] == record["grade"]["checks"][0]["name"]


def test_a_trial_address_is_refused_or_not_found(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    saved = save_trial(root, "20261225T100000Z-aaa111")
    interrupted = saved.parent / "20261225T110000Z-bbb222"
    interrupted.mkdir()
    suite = load_suite(root)

    assert find_trial_dir(suite, "t1", "default", saved.name) == saved.resolve()
    for address in (("..", "default", saved.name), ("t1", "default", "../../../secret")):
        with pytest.raises(TrialAddressError):
            find_trial_dir(suite, *address)
    for missing in ("20261225T120000Z-ccc333", interrupted.name):
        with pytest.raises(TrialNotFoundError):
            find_trial_dir(suite, "t1", "default", missing)
    assert [trial["trial_id"] for trial in list_trials(suite, "default")] == [saved.name]


def test_a_record_says_when_its_grade_came_from_an_older_grader(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    trial_dir = save_trial(root, "20261225T100000Z-aaa111")
    grade_suite(load_suite(root))
    assert trial_record(load_suite(root), "default", trial_dir)["stale"] is False

    (root / "graders" / "default.toml").write_text(
        GRADER.replace('"ok"', '"done"'), encoding="utf-8"
    )
    record = trial_record(load_suite(root), "default", trial_dir)
    assert record["stale"] is True
    assert record["grade"]["verdict"] == "pass"
