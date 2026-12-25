"""What a proposed check answers on saved trials, without saving any grade."""

from __future__ import annotations

from pathlib import Path

import pytest
from small_eval import GRADER, make_eval, save_trial

from sift_eval.check_answers import (
    Answer,
    Evidence,
    Example,
    gather_evidence,
    look_at,
    outcome,
)
from sift_eval.grader import grade_suite
from sift_eval.models import SuiteSpec
from sift_eval.proposal_preview import preview_change
from sift_eval.store import atomic_write_json, load_json, load_suite

DONE = '\n[[checks]]\nname = "says_done"\ntype = "output"\ncontains = "done"\n'
COMMAND = '\n[[checks]]\nname = "mine"\ntype = "command"\ncmd = "false"\n'
OLD_TRIAL, NEW_TRIAL = "20261225T100000Z-aaa111", "20261225T110000Z-bbb222"


def _example(trial_id: str, expected: str, check: str = "says_done") -> Example:
    return Example(
        task="t1",
        config_slug="default",
        trial_id=trial_id,
        check=check,
        expected=expected,
        why="w",
    )


def _write_grader(root: Path, text: str) -> None:
    (root / "graders" / "default.toml").write_text(text, encoding="utf-8")


def _evidence(
    root: Path, old: SuiteSpec, examples: list[Example], give_up_after: float = 30
) -> Evidence:
    before, new = old.graders["default"], load_suite(root).graders["default"]
    preview = preview_change(old, before, new, give_up_after=30)
    return gather_evidence(old, before, new, examples, preview, give_up_after=give_up_after)


def test_a_check_is_counted_per_task_and_asked_about_each_example(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    save_trial(root, OLD_TRIAL, output="ok done")
    save_trial(root, NEW_TRIAL, output="ok")
    old = load_suite(root)
    grade_suite(old)
    _write_grader(root, GRADER + DONE)

    examples = [_example(OLD_TRIAL, "pass"), _example(NEW_TRIAL, "pass")]
    found = _evidence(root, old, examples)
    assert [outcome(e, found.answers) for e in examples] == ["right", "wrong"]
    [count] = found.per_task
    assert (count.check, count.task, count.trials, count.fails) == ("says_done", "t1", 2, 1)
    assert (count.passing, count.passing_failed) == (2, 1)
    # The only trial whose verdict turns. Named by the agent, it is shown already.
    assert found.picks == []
    unnamed = _evidence(root, old, examples[:1])
    assert [pick.trial_id for pick in unnamed.picks] == [NEW_TRIAL]


def test_a_check_with_a_command_is_not_run_and_names_trials_to_try(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    save_trial(root, OLD_TRIAL)
    save_trial(root, NEW_TRIAL)
    old = load_suite(root)
    grade_suite(old)
    _write_grader(root, GRADER + COMMAND)

    example = _example(NEW_TRIAL, "fail", check="mine")
    found = _evidence(root, old, [example])
    assert (found.answers, found.per_task) == ([], [])
    assert list(found.not_run) == ["mine"]
    assert outcome(example, found.answers) == "not_known"
    # The newest passing trial of the task that the agent did not name.
    assert [pick.trial_id for pick in found.picks] == [OLD_TRIAL]


@pytest.mark.parametrize(("check", "times_counted"), [(DONE, 2), (COMMAND, 0)])
def test_a_grader_that_graded_nothing_yet_is_judged_by_what_the_default_one_passes(
    tmp_path: Path, check: str, times_counted: int
) -> None:
    root = make_eval(tmp_path / "orders")
    save_trial(root, OLD_TRIAL, output="ok done")
    save_trial(root, NEW_TRIAL, output="ok")
    intent = root / "graders" / "intent.toml"
    intent.write_text(GRADER.replace('"default"', '"intent"'), encoding="utf-8")
    old = load_suite(root)
    grade_suite(old)
    intent.write_text(intent.read_text(encoding="utf-8") + check, encoding="utf-8")

    before, new = old.graders["intent"], load_suite(root).graders["intent"]
    preview = preview_change(old, before, new, give_up_after=30)
    found = gather_evidence(old, before, new, [], preview, give_up_after=30)
    assert sum(count.passing for count in found.per_task) == times_counted
    assert [pick.trial_id for pick in found.picks] == [NEW_TRIAL]


def test_an_example_gets_an_answer_with_a_stale_grade_and_no_time_left(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    save_trial(root, OLD_TRIAL, output="ok")
    grade_suite(load_suite(root))
    # The grade is now by another grader than the one the change is made to.
    changed = GRADER.replace('contains = "ok"', 'contains = "o"')
    _write_grader(root, changed)
    old = load_suite(root)
    _write_grader(root, changed + DONE)

    example = _example(OLD_TRIAL, "fail")
    assert outcome(example, _evidence(root, old, [example]).answers) == "right"
    out_of_time = _evidence(root, old, [example], give_up_after=0)
    assert outcome(example, out_of_time.answers) == "right"
    assert (out_of_time.per_task, out_of_time.not_reached) == ([], 1)


@pytest.mark.parametrize(
    "check",
    [
        # The trial has no trace, so this one ends in an error.
        'type = "trajectory"\nmax_turns = 5\n',
        # Its diff is not whole, for which this one fails whatever it looks for.
        'type = "diff_guard"\nanti_cheat = true\n',
    ],
    ids=["error", "cut_off_diff"],
)
def test_a_trial_that_tells_nothing_about_a_check_is_no_fail_of_it(
    tmp_path: Path, check: str
) -> None:
    root = make_eval(tmp_path / "orders")
    run_file = save_trial(root, OLD_TRIAL, diff="diff --git a/a b/a\n") / "run.json"
    atomic_write_json(run_file, {**load_json(run_file), "workspace": {"diff_truncated": True}})
    old = load_suite(root)
    grade_suite(old)
    _write_grader(root, f'{GRADER}\n[[checks]]\nname = "new"\n{check}')
    [count] = _evidence(root, old, []).per_task
    assert (count.trials, count.fails, count.no_answer) == (1, 0, 1)


@pytest.mark.parametrize(
    ("grader", "said"),
    [
        (GRADER + DONE, ["fails every trial of t1 that passes today (1 of 1)"]),
        (f'{GRADER}\n[[checks]]\nname = "new"\ntype = "output"\ncontains = "o"\n', ["fails none"]),
        (f'{GRADER}\n[[checks]]\nname = "new"\ntype = "trajectory"\nmax_turns = 5\n', ["tells"]),
        # Loosened, so that it fails nothing is what it is for.
        (GRADER.replace('contains = "ok"', 'contains = "o"'), []),
    ],
    ids=["too_strict", "never_fails", "never_tells", "loosened"],
)
def test_numbers_that_point_to_a_wrong_check_are_said(
    tmp_path: Path, grader: str, said: list[str]
) -> None:
    root = make_eval(tmp_path / "orders")
    save_trial(root, OLD_TRIAL, output="ok")
    save_trial(root, NEW_TRIAL, output="neither")
    old = load_suite(root)
    grade_suite(old)
    _write_grader(root, grader)
    lines = look_at(_evidence(root, old, []), [], [])
    assert len(lines) == len(said)
    assert all(part in line for part, line in zip(said, lines))


def test_a_new_check_that_fails_nothing_is_said_when_no_trial_passes_either(
    tmp_path: Path,
) -> None:
    root = make_eval(tmp_path / "orders")
    save_trial(root, OLD_TRIAL, output="done")
    old = load_suite(root)
    grade_suite(old)
    _write_grader(root, GRADER + DONE)
    [line] = look_at(_evidence(root, old, []), [], [])
    assert "'says_done' fails none of the 1 saved trials" in line


@pytest.mark.parametrize(("second", "said"), [("error", 1), ("pass", 0)])
def test_a_check_that_answered_on_no_trial_it_was_tried_on_is_said(second: str, said: int) -> None:
    trials = {OLD_TRIAL: "uncertain", NEW_TRIAL: second}
    answers = [
        Answer(
            task="t1", config_slug="default", trial_id=trial, check="mine", verdict=verdict, notes=""
        )
        for trial, verdict in trials.items()
    ]
    evidence = Evidence(new_checks=["mine"], not_run={"mine": "a command check runs a command"})
    # Not tried yet, there is nothing to say.
    assert look_at(evidence, [], []) == []
    assert len(look_at(evidence, [], answers)) == said


def test_sift_picks_trials_when_every_saved_grade_is_stale(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    save_trial(root, OLD_TRIAL, output="ok")
    grade_suite(load_suite(root))
    # Another grader than the one that graded, so a preview compares no verdict.
    _write_grader(root, GRADER + "required = true\n")
    old = load_suite(root)
    _write_grader(root, GRADER + "required = true\n" + DONE)
    assert [pick.trial_id for pick in _evidence(root, old, []).picks] == [OLD_TRIAL]


@pytest.mark.parametrize(
    ("verdict", "cut_off", "expected", "result"),
    [
        ("fail", False, "fail", "right"),
        ("pass", False, "fail", "wrong"),
        ("fail", False, "pass", "wrong"),
        ("error", False, "pass", "not_known"),
        ("skipped", False, "fail", "not_known"),
        ("uncertain", False, "pass", "not_known"),
        ("fail", True, "fail", "not_known"),
    ],
)
def test_only_a_clear_answer_is_right_or_wrong(
    verdict: str, cut_off: bool, expected: str, result: str
) -> None:
    answer = Answer(
        task="t1",
        config_slug="default",
        trial_id=OLD_TRIAL,
        check="says_done",
        verdict=verdict,
        notes="",
        cut_off=cut_off,
    )
    assert outcome(_example(OLD_TRIAL, expected), [answer]) == result
