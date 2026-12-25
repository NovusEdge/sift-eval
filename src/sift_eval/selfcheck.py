"""Does a grader answer rightly where the right answer is known? A run that changes nothing
has to fail every task, and each of the eval's known runs says what it has to get."""

from __future__ import annotations

import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sift_eval.eval_hashes import hash_eval
from sift_eval.grader import checks_outside_sandbox_warning, grade_suite
from sift_eval.known_runs import grade_known_runs
from sift_eval.models import UnknownNameError
from sift_eval.runner import run_suite
from sift_eval.selfcheck_record import save_selfcheck
from sift_eval.store import load_suite, utc_now_iso


def check_grader(
    suite_dir: Path | str,
    *,
    config: str | None = None,
    grader: str | None = None,
    tasks: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Grade, for each task, one trial in which the agent did nothing, and the known runs.

    A task that passes such a trial measures nothing: its checks hold before any work is
    done. The trials are kept in a temporary folder, so they reach no report. They are
    saved under ``config``'s name, which makes the checks run in that config's sandbox,
    as they do for a real trial. The config's runner is not started.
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
    with tempfile.TemporaryDirectory(prefix="sift-selfcheck-") as runs_dir:
        summary = run_suite(
            suite_dir,
            config=config,
            tasks=tasks,
            n=1,
            runs_dir=runs_dir,
            target=lambda _task, _ctx: "",
        )
        graded = grade_suite(
            load_suite(Path(suite_dir), runs_dir_override=Path(runs_dir)), grader_name=grader
        )
        grade_of_trial = {trial_dir.name: grade for trial_dir, grade in graded.results}

    rows = []
    for trial_dir, run in sorted(summary.runs, key=lambda item: item[1].task):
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
        rows.append(row)
    known = grade_known_runs(suite, config=config, grader=grader, tasks=tasks)
    counted = [row for row in known if not row["suggested"]]
    has_to_pass = {row["task"] for row in counted if row["expected"]["verdict"] == "pass"}
    warning = checks_outside_sandbox_warning(suite.graders[grader], [suite.configs[config]])
    result = {
        "config": config,
        "grader": grader,
        "warnings": [warning] if warning else [],
        "tasks": rows,
        "known": known,
        "without_known_good": [row["task"] for row in rows if row["task"] not in has_to_pass],
        "ok": all(row["verdict"] == "fail" for row in rows)
        and not any(row["wrong"] for row in counted),
    }
    try:
        save_selfcheck(suite, hashes, result, checked_at=checked_at)
    except OSError as exc:
        result["warnings"].append(
            f"the result could not be saved, so sift report --ready will not know it: {exc}"
        )
    return result
