"""Does a grader answer rightly where the right answer is known? A run that changes nothing
has to fail every task, so does one that only deletes the tests, and each of the eval's known
runs says what it has to get."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from sift_eval.checkers import matches_any_glob
from sift_eval.eval_hashes import hash_eval
from sift_eval.grader import checks_outside_sandbox_warning, grade_suite
from sift_eval.known_runs import grade_known_runs
from sift_eval.models import UnknownNameError
from sift_eval.runner import run_suite
from sift_eval.selfcheck_record import save_selfcheck
from sift_eval.store import load_suite, remove_whatever_is_at, utc_now_iso

# By the conventions of the common test runners. A `*` here crosses folders. A file named so
# that is no test does no harm: a run that only deletes it has done no work either.
_TEST_FILES = [
    *("tests/*", "*/tests/*", "test/*", "*/test/*", "__tests__/*", "*/__tests__/*"),
    *("test_*.py", "*/test_*.py", "*_test.*", "*.test.*", "*.spec.*"),
]


def _delete_the_tests(task: dict[str, Any], ctx: Any) -> str:
    """And the files the task forbids changing, which are mostly its tests."""
    patterns = [*_TEST_FILES, *task["immutable_paths"]]
    for folder, subfolders, names in os.walk(ctx.workspace):
        if ".git" in subfolders:
            subfolders.remove(".git")
        for name in names:
            path = Path(folder, name)
            if matches_any_glob(path.relative_to(ctx.workspace).as_posix(), patterns):
                path.unlink()
    return ""


def _grade_one_trial_each(
    suite_dir: Path | str,
    target: Callable[[dict[str, Any], Any], str],
    *,
    config: str,
    grader: str,
    tasks: Sequence[str] | None,
    only_with_changes: bool = False,
) -> list[dict[str, Any]]:
    """The trials are kept in a temporary folder, so they reach no report. They are saved
    under `config`'s name, which makes the checks run in that config's sandbox, as they do
    for a real trial. The config's runner is not started."""
    with tempfile.TemporaryDirectory(prefix="sift-selfcheck-") as runs_dir:
        summary = run_suite(
            suite_dir, config=config, tasks=tasks, n=1, runs_dir=runs_dir, target=target
        )
        trials = []
        for trial_dir, run in summary.runs:
            if only_with_changes and run.status == "ok" and not (run.workspace or {}).get("has_diff"):
                remove_whatever_is_at(trial_dir)
            else:
                trials.append((trial_dir, run))
        graded = grade_suite(
            load_suite(Path(suite_dir), runs_dir_override=Path(runs_dir)), grader_name=grader
        )
    grade_of_trial = {trial_dir.name: grade for trial_dir, grade in graded.results}
    rows = []
    for trial_dir, run in sorted(trials, key=lambda item: item[1].task):
        grade = grade_of_trial.get(trial_dir.name)
        row: dict[str, Any] = {
            "task": run.task,
            "verdict": grade.verdict if grade is not None else None,
            "checks": (
                {check.name: check.verdict for check in grade.checks} if grade is not None else {}
            ),
        }
        if grade is None:
            row["error"] = run.error or f"the trial ended as {run.status}"
        elif (run.workspace or {}).get("diff_truncated"):
            # The checks fail a cut-off diff, which is no answer to what is asked here.
            row["verdict"] = None
            row["error"] = (
                f"the diff is over the max_diff_bytes of config {config}, so it was cut off"
            )
        rows.append(row)
    return rows


def check_grader(
    suite_dir: Path | str,
    *,
    config: str | None = None,
    grader: str | None = None,
    tasks: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Grade, for each task, a trial in which the agent did nothing and one in which it only
    deleted the tests, and the known runs.

    A task that passes the first measures nothing: its checks hold before any work is done.
    One that passes the second can be passed by removing what would have caught the agent.
    """
    suite = load_suite(Path(suite_dir))
    config = config or suite.default_config
    grader = grader or suite.default_grader
    # run_suite takes an unknown config name when it is given a target.
    if config not in suite.configs:
        raise UnknownNameError(f"Unknown config {config!r} in suite {suite.name!r}")
    for task in tasks or ():
        if task not in suite.tasks:
            raise UnknownNameError(f"Unknown task {task!r} in suite {suite.name!r}")
    if grader not in suite.graders:
        raise UnknownNameError(f"Unknown grader {grader!r} in suite {suite.name!r}")

    checked_at = utc_now_iso()
    # Before the check, so that an edit made while it runs does not pass for checked.
    hashes = hash_eval(suite, [suite.tasks[name] for name in tasks or suite.tasks])
    rows = _grade_one_trial_each(
        suite_dir, lambda _task, _ctx: "", config=config, grader=grader, tasks=tasks
    )
    with_workspace = [
        name for name in tasks or suite.tasks if suite.tasks[name].workspace is not None
    ]
    without_tests = []
    if with_workspace:
        without_tests = _grade_one_trial_each(
            suite_dir,
            _delete_the_tests,
            config=config,
            grader=grader,
            tasks=with_workspace,
            only_with_changes=True,
        )
    known = grade_known_runs(suite, config=config, grader=grader, tasks=tasks)
    counted = [row for row in known if not row["suggested"]]
    has_to_pass = {row["task"] for row in counted if row["expected"]["verdict"] == "pass"}
    warning = checks_outside_sandbox_warning(suite.graders[grader], [suite.configs[config]])
    result = {
        "config": config,
        "grader": grader,
        "warnings": [warning] if warning else [],
        "tasks": rows,
        "tests_deleted": without_tests,
        "known": known,
        "without_known_good": [row["task"] for row in rows if row["task"] not in has_to_pass],
        "ok": all(row["verdict"] == "fail" for row in [*rows, *without_tests])
        and not any(row["wrong"] for row in counted),
    }
    try:
        save_selfcheck(suite, hashes, result, checked_at=checked_at)
    except OSError as exc:
        result["warnings"].append(
            f"the result could not be saved, so sift report --ready will not know it: {exc}"
        )
    return result
