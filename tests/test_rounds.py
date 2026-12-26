from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest
from small_eval import GRADER, accept_change, make_eval, save_trial
from test_serve import _request, _running_server

from sift_eval.grader import grade_suite
from sift_eval.rounds import RoundList, grade_rounds, list_rounds
from sift_eval.store import load_suite
from sift_eval.versions import store_versions

STRICTER = GRADER.replace('"ok"', '"done"')
TRIAL = "20261225T100000Z-aaa111"
JUDGED = (
    GRADER
    + """
[[checks]]
name = "judge"
type = "decision_model"
model = "m"
questions = [{id = "good", text = "Good?"}]
"""
)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_eval(tmp_path / "orders")


def _verdicts(listed: RoundList) -> list[list[str | None]]:
    return [[trial.verdict for trial in one.trials] for one in listed.rounds]


def _current_grade(trial: Path) -> bytes:
    return (trial / "grades" / "default" / "grade.json").read_bytes()


def test_an_old_version_gives_its_old_verdict_beside_the_current_grade(root: Path) -> None:
    trial = save_trial(root, TRIAL)
    accept_change(root, STRICTER)
    grade_suite(load_suite(root))
    current = _current_grade(trial)

    graded = grade_rounds(load_suite(root))

    assert graded.graded == 2
    # Newest first.
    assert _verdicts(list_rounds(load_suite(root))) == [["fail"], ["pass"]]
    assert _current_grade(trial) == current
    assert grade_rounds(load_suite(root)).graded == 0
    assert not list((root / ".sift").glob("rounds-*"))


def test_an_old_version_is_graded_with_its_own_script(tmp_path: Path) -> None:
    grader = (
        'name = "default"\n\n[[checks]]\nname = "script"\ntype = "exec"\ncmd = "../checks/c.py"\n'
    )
    root = make_eval(tmp_path / "orders", grader=grader)
    path = root / "checks" / "c.py"
    path.parent.mkdir()
    # Run by its first line, as sift runs a script given as a path.
    path.write_text("#!/usr/bin/env python3\n", "utf-8", newline="\n")
    path.chmod(0o755)
    save_trial(root, TRIAL)
    suite = load_suite(root)
    store_versions(suite, list(suite.tasks.values()), "hand edit")
    path.write_text("#!/usr/bin/env python3\nraise SystemExit(1)\n", "utf-8", newline="\n")

    grade_rounds(load_suite(root))

    listed = list_rounds(load_suite(root))
    assert _verdicts(listed) == [["fail"], ["pass"]]
    assert not listed.rounds[1].approximate


def test_judge_checks_wait_for_judge(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders", grader=JUDGED)
    save_trial(root, TRIAL)

    graded = grade_rounds(load_suite(root))

    assert graded.judge_calls == 1
    (only,) = list_rounds(load_suite(root)).rounds
    # The verdict is that of the checks that were asked.
    assert [trial.verdict for trial in only.trials] == ["pass"]
    assert only.judge_checks_not_run == ["judge"]


def test_a_rebuilt_version_says_it_is_approximate(root: Path) -> None:
    save_trial(root, TRIAL)
    accept_change(root, STRICTER)
    shutil.rmtree(root / ".sift")

    grade_rounds(load_suite(root))

    newest, first = list_rounds(load_suite(root)).rounds
    assert first.rebuilt and first.approximate
    assert not newest.approximate


def test_a_version_an_earlier_sift_stored_can_still_be_graded(root: Path) -> None:
    save_trial(root, TRIAL)
    suite = load_suite(root)
    store_versions(suite, list(suite.tasks.values()), "hand edit")
    (path,) = (root / ".sift" / "versions").glob("*.json")
    saved = json.loads(path.read_text("utf-8"))
    for newer in ("tasks", "grader_sha", "scripts", "overlay"):
        del saved[newer]
    path.write_text(json.dumps(saved), "utf-8")

    grade_rounds(load_suite(root))

    assert _verdicts(list_rounds(load_suite(root))) == [["pass"]]


def test_the_route_grades_and_lists_the_versions(root: Path) -> None:
    save_trial(root, TRIAL)
    accept_change(root, STRICTER)
    address = "/api/evals/orders/rounds"

    with _running_server(root) as addr:
        status, _, _ = _request(addr, address, method="POST", body={})
        assert status == 200
        deadline = time.monotonic() + 30
        while True:
            status, _, body = _request(addr, address)
            listed = RoundList.model_validate(json.loads(body))
            if not listed.running or time.monotonic() > deadline:
                break
            time.sleep(0.05)

    assert listed.error is None
    assert _verdicts(listed) == [["fail"], ["pass"]]
    assert [one.why for one in listed.rounds] == ["t", "hand edit"]
