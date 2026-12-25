from __future__ import annotations

import itertools
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from small_eval import GRADER, make_eval, save_trial

from sift_eval.grader import grade_suite
from sift_eval.regrading import regrade_progress, regrade_scope, regrade_trials, saved_grades
from sift_eval.store import load_suite

STRICTER = GRADER + '\n[[checks]]\nname = "says_done"\ntype = "output"\ncontains = "done"\n'


def _graded_eval_with_a_new_grader(folder: Path) -> tuple[Path, dict[str, str]]:
    """Four graded trials, the grader changed after that, and the verdicts from before it."""
    root = make_eval(folder)
    for second, output in enumerate(("ok", "ok done", "ok done", "no")):
        save_trial(root, f"20261225T10000{second}Z-aaa11{second}", output=output)
    suite = load_suite(root)
    grade_suite(suite)
    before = {
        saved.key: saved.grade.verdict for saved in saved_grades(suite, suite.graders["default"])
    }
    (root / "graders" / "default.toml").write_text(STRICTER, encoding="utf-8")
    return root, before


def test_a_stopped_regrade_goes_on_where_it_stopped(tmp_path: Path) -> None:
    root, before = _graded_eval_with_a_new_grader(tmp_path / "orders")
    suite = load_suite(root)
    save_trial(root, "20261225T110000Z-bbb222")  # Never graded, so there is nothing to redo.

    grader = suite.graders["default"]

    asked = itertools.count()
    assert regrade_trials(suite, grader, should_stop=lambda: next(asked) == 1) == 1
    halfway = regrade_progress(suite, grader, before)
    assert (halfway.trials, halfway.remaining) == (4, 3)

    assert regrade_trials(suite, grader) == 3
    done = regrade_progress(suite, grader, before)
    assert done.remaining == 0
    assert [(c.trial_id, c.before, c.after) for c in done.changes] == [
        ("20261225T100000Z-aaa110", "pass", "fail")
    ]
    assert regrade_trials(suite, grader) == 0

    # Hidden tests added later make the grades stale. The regrade was finished all the same.
    (root / "hidden").mkdir()
    (root / "hidden" / "test_a.py").write_text("", encoding="utf-8")
    task = root / "tasks" / "t1.toml"
    task.write_text(
        task.read_text(encoding="utf-8") + 'overlay = "../hidden"\n', encoding="utf-8"
    )
    suite = load_suite(root)
    assert regrade_scope(suite, grader).trials == 4
    assert regrade_progress(suite, grader, before) == done


def test_two_regrades_at_once_grade_no_trial_twice(tmp_path: Path) -> None:
    root, _ = _graded_eval_with_a_new_grader(tmp_path / "orders")
    suite = load_suite(root)
    with ThreadPoolExecutor(2) as pool:
        graded = pool.map(lambda _: regrade_trials(suite, suite.graders["default"]), range(2))
        assert sum(graded) == 4


def test_no_trial_is_missed_while_its_new_grade_is_put_in_place(tmp_path: Path) -> None:
    root, _ = _graded_eval_with_a_new_grader(tmp_path / "orders")
    suite = load_suite(root)
    with ThreadPoolExecutor(1) as pool:
        grading = pool.submit(lambda: [grade_suite(suite, regrade=True) for _ in range(60)])
        counts = set()
        while not grading.done():
            counts.add(sum(1 for _ in saved_grades(suite, suite.graders["default"])))
        grading.result()
    assert counts == {4}


def test_the_scope_names_the_commands_and_judges_a_regrade_would_run(tmp_path: Path) -> None:
    root, _ = _graded_eval_with_a_new_grader(tmp_path / "orders")
    grader = root / "graders" / "default.toml"
    grader.write_text(
        STRICTER
        + '\n[[checks]]\nname = "tests"\ntype = "command"\ncmd = "pytest -q"\n'
        + '\n[[checks]]\nname = "rules"\ntype = "ael"\nbinary = "./my-ael"\n'
        + '\n[[checks]]\nname = "judge"\ntype = "decision_model"\nprovider = "vertex"\n'
        + '\n[[checks]]\nname = "own"\ntype = "decision_model"\nprovider = "system_one"\n'
        + 'model = "m1"\nendpoint = "https://judge.example/v1"\n',
        encoding="utf-8",
    )
    suite = load_suite(root)
    scope = regrade_scope(suite, suite.graders["default"])
    assert scope.trials == 4
    assert [(c.check, c.command) for c in scope.commands] == [
        ("tests", "pytest -q"),
        ("rules", "./my-ael"),
    ]
    [vertex, own] = scope.judge_checks
    assert (vertex.check, vertex.provider, vertex.endpoint) == ("judge", "vertex", None)
    assert vertex.model  # the one that is asked when the check names none
    assert (own.provider, own.model, own.endpoint) == (
        "system_one",
        "m1",
        "https://judge.example/v1",
    )

    # A new comment in the file changes no answer, so no grade is stale.
    grader.write_text(GRADER + "\n# why: see the notes\n", encoding="utf-8")
    suite = load_suite(root)
    assert regrade_scope(suite, suite.graders["default"]).trials == 0
