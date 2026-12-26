from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Any

import pytest
from small_eval import GRADER, accept_change, make_eval, save_trial
from test_serve import _request, _running_server

from sift_eval.grader import grade_suite
from sift_eval.known_runs import add_known_run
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
    assert [(judge.check, judge.model) for judge in only.judges] == [("judge", "m")]


def test_a_rebuilt_version_says_it_is_approximate(root: Path) -> None:
    save_trial(root, TRIAL)
    accept_change(root, STRICTER)
    shutil.rmtree(root / ".sift")

    grade_rounds(load_suite(root))

    newest, first = list_rounds(load_suite(root)).rounds
    assert first.rebuilt and first.approximate
    assert not newest.approximate
    assert newest.proposal_id and first.proposal_id is None


def test_a_version_an_earlier_sift_stored_can_still_be_graded(root: Path) -> None:
    save_trial(root, TRIAL)
    suite = load_suite(root)
    store_versions(suite, list(suite.tasks.values()), "hand edit")
    (path,) = (root / ".sift" / "versions").glob("*.json")
    saved = json.loads(path.read_text("utf-8"))
    for newer in ("grader_sha", "scripts", "overlay"):
        del saved[newer]
    path.write_text(json.dumps(saved), "utf-8")
    (path.parent / "log.jsonl").unlink()

    grade_rounds(load_suite(root))

    assert _verdicts(list_rounds(load_suite(root))) == [["pass"]]


def test_going_back_to_a_version_is_a_round_with_its_verdicts(root: Path) -> None:
    save_trial(root, TRIAL)
    accept_change(root, STRICTER)
    accept_change(root, GRADER, title="back")

    # The first round alone.
    assert grade_rounds(load_suite(root), round_number=0).graded == 1
    # The newest is the same version, so it has the grade already.
    assert _verdicts(list_rounds(load_suite(root))) == [["pass"], [None], ["pass"]]
    assert grade_rounds(load_suite(root)).graded == 1
    listed = list_rounds(load_suite(root))
    assert _verdicts(listed) == [["pass"], ["fail"], ["pass"]]
    assert [one.number for one in listed.rounds] == [2, 1, 0]


def test_the_route_grades_and_lists_the_versions(root: Path) -> None:
    save_trial(root, TRIAL)
    accept_change(root, STRICTER)
    address = "/api/evals/orders/rounds"

    with _running_server(root) as addr:

        def graded(body: dict[str, object]) -> RoundList:
            status, _, _ = _request(addr, address, method="POST", body=body)
            assert status == 200
            deadline = time.monotonic() + 30
            while True:
                _, _, reply = _request(addr, address)
                listed = RoundList.model_validate(json.loads(reply))
                if not listed.running or time.monotonic() > deadline:
                    return listed
                time.sleep(0.05)

        # The accept made the log, so round 0 can be asked for at once.
        assert _verdicts(graded({"round": 0})) == [[None], ["pass"]]
        assert _request(addr, address, method="POST", body={"round": 2})[0] == 400
        listed = graded({})

    assert listed.error is None
    assert _verdicts(listed) == [["fail"], ["pass"]]
    assert [one.why for one in listed.rounds] == ["t", "first version"]
    accepted, by_hand = (one.proposal_id for one in listed.rounds)
    assert accepted and by_hand is None


def _known(root: Path, name: str, **expected: Any) -> Path:
    trial = root / "runs" / "orders" / "t1" / "default" / TRIAL
    return add_known_run(load_suite(root), name, trial, why="w", **expected)


def _wrong(listed: RoundList) -> list[list[list[str] | None]]:
    return [[known.wrong for known in one.known_runs] for one in listed.rounds]


def _files(folder: Path) -> dict[str, bytes]:
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file() and path.suffix != ".lock"
    }


def test_each_version_answers_the_known_runs_until_one_is_edited(root: Path) -> None:
    save_trial(root, TRIAL)
    known = _known(root, "good", verdict="pass")
    accept_change(root, STRICTER)
    committed = _files(root / "known")
    stored = _files(root)

    assert _wrong(list_rounds(load_suite(root))) == [[None], [None]]
    assert _files(root) == stored

    grade_rounds(load_suite(root))

    # Newest first: the stricter version gets it wrong.
    assert _wrong(list_rounds(load_suite(root))) == [[["graded fail, and pass is right"]], [[]]]
    assert _files(root / "known") == committed

    toml = known / "known.toml"
    toml.write_text(toml.read_text("utf-8").replace('"pass"', '"fail"'), "utf-8")
    assert _wrong(list_rounds(load_suite(root))) == [[None], [None]]
    assert grade_rounds(load_suite(root)).graded == 2
    assert _wrong(list_rounds(load_suite(root))) == [[[]], [["graded pass, and fail is right"]]]


def test_a_known_answer_that_needs_an_unasked_judge_is_not_wrong(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders", grader=JUDGED)
    save_trial(root, TRIAL)
    # The judge could still fail it, so a pass without the judge says nothing yet.
    _known(root, "a-bad", verdict="fail")
    _known(root, "b-judged", checks={"judge": "pass"})
    # No judge turns a failed check back, so this one is settled.
    _known(root, "c-wrong", checks={"says_ok": "fail"})

    graded = grade_rounds(load_suite(root))

    (only,) = list_rounds(load_suite(root)).rounds
    assert [known.wrong for known in only.known_runs] == [
        None,
        None,
        ["check 'says_ok' answers pass, and fail is right"],
    ]
    assert graded.judge_calls == only.judge_calls == 4
    # A trial's flips are not partial for want of a known run's judge.
    assert only.judge_checks_not_run == ["judge"]
