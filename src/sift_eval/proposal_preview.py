"""The verdicts a changed grader would give saved trials, worked out without saving any."""

from __future__ import annotations

import json
import time
from typing import Any

from pydantic import BaseModel, ConfigDict

from sift_eval.checkers import CheckContext, run_builtin_check
from sift_eval.grader import (
    _CHECK_TYPES_THAT_RUN_NO_COMMAND,
    _JUDGE_CHECK_TYPES,
    combine_results,
    skipped_judge_result,
)
from sift_eval.models import CheckResult, CheckSpec, GraderSpec, SuiteSpec, TaskSpec
from sift_eval.regrading import SavedGrade, VerdictChange, saved_grades
from sift_eval.validate import is_known_check_type


class CheckFailedToRunError(Exception):
    """A changed check stops with an exception on a saved trial, as a grading would."""


class Preview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    not_possible: str | None = None
    """Why there is no preview. Everything else is then empty."""
    compared: int = 0
    changes: list[VerdictChange] = []
    graded_changes: list[VerdictChange] = []
    """The same for the graded verdict, which `[outcomes]` can change on its own."""
    by_another_sift: int = 0
    """How many of the compared trials were graded by another version of sift. Its checks
    can differ, so for these a regrade can also change what the proposal does not touch."""
    stale: int = 0
    """Trials left out because their saved grade is not by the grader as it is now."""
    needs_skipped_check: int = 0
    """Trials left out because a judge skipped at their grading would count now."""
    not_reached: int = 0


def _what_decides_the_answer(check: CheckSpec) -> str:
    settings = check.to_dict()
    # An exec check's script is handed all of its settings, so any of them can matter.
    if check.type != "exec":
        for key in ("required", "layer", "outcome"):
            settings.pop(key, None)
    return json.dumps(settings, sort_keys=True)


def _checks_with_a_command(grader: GraderSpec) -> list[str]:
    return [
        _what_decides_the_answer(check)
        for check in grader.checks
        if check.type not in _CHECK_TYPES_THAT_RUN_NO_COMMAND
        # A misspelled type is an error at every grading and runs nothing.
        and is_known_check_type(check.type)
    ]


def _why_not_possible(checks_to_run: list[CheckSpec], old: GraderSpec, new: GraderSpec) -> str | None:
    for check in checks_to_run:
        does = None
        if check.type in _JUDGE_CHECK_TYPES:
            does = f"a {check.type} check calls a model"
        elif check.type not in _CHECK_TYPES_THAT_RUN_NO_COMMAND:
            does = f"a {check.type} check runs a command"
        elif check.needs_workspace:
            does = "it needs the trial's workspace rebuilt"
        if does:
            return f"{check.name!r} is new or changed, and {does}, which no preview does."
    if _checks_with_a_command(old) != _checks_with_a_command(new):
        return (
            "A check that runs a command was removed or moved. Those checks share one "
            "workspace, so the ones after it could answer differently."
        )
    return None


def _new_verdicts(
    suite: SuiteSpec, saved: SavedGrade, new: GraderSpec, to_run: set[str]
) -> tuple[str, str] | None:
    """The verdict and the graded verdict `new` gives this trial, or None when they need
    an answer nobody has."""
    saved_results = {result.name: result for result in saved.grade.checks}
    task = suite.tasks.get(saved.run.task) or TaskSpec.from_snapshot(
        saved.run.task, saved.run.task_snapshot
    )
    results: list[CheckResult] = []
    required_failed = False
    for check in new.checks:
        if check.name in to_run:
            # These types write no log, so nothing is made in the artifacts folder.
            context = CheckContext(
                run_dir=saved.run_dir,
                run=saved.run,
                task=task,
                grade_artifacts_dir=saved.run_dir / "grades" / new.name / "artifacts",
                suite_dir=suite.root_dir,
            )
            try:
                result = run_builtin_check(check, context)
            except Exception as exc:
                raise CheckFailedToRunError(
                    f"check {check.name!r} stops on trial {saved.key} with "
                    f"{type(exc).__name__}: {exc}"
                ) from exc
        elif required_failed and check.type in _JUDGE_CHECK_TYPES:
            result = skipped_judge_result(check)
        else:
            result = saved_results.get(check.name)
            if result is None or result.verdict == "skipped":
                return None
        result.counted = not required_failed
        results.append(result)
        if check.required and result.verdict in ("fail", "error"):
            required_failed = True
    verdict, _, graded = combine_results(saved.run, new, results)
    return verdict, _graded(graded)


def _graded(verdict: dict[str, Any] | None) -> str:
    return str((verdict or {}).get("verdict", "unknown"))


def preview_change(
    suite: SuiteSpec, old: GraderSpec, new: GraderSpec, *, give_up_after: float
) -> Preview:
    """What replacing `old` with `new` does to the saved verdicts.

    Takes the newest trial first, and starts no trial after `give_up_after` seconds.
    """
    kept = {check.name: _what_decides_the_answer(check) for check in old.checks}
    checks_to_run = [
        check for check in new.checks if kept.get(check.name) != _what_decides_the_answer(check)
    ]
    not_possible = _why_not_possible(checks_to_run, old, new)
    if not_possible:
        return Preview(not_possible=not_possible)

    to_run = {check.name for check in checks_to_run}
    stop_at = time.monotonic() + give_up_after
    preview = Preview()
    for saved in saved_grades(suite, old):
        if time.monotonic() >= stop_at:
            preview.not_reached += 1
        elif not saved.is_same_grader:
            preview.stale += 1
        elif (verdicts := _new_verdicts(suite, saved, new, to_run)) is None:
            preview.needs_skipped_check += 1
        else:
            preview.compared += 1
            preview.by_another_sift += not saved.is_current
            verdict, graded = verdicts
            graded_before = _graded(saved.grade.graded_verdict)
            if verdict != saved.grade.verdict:
                preview.changes.append(saved.changed_to(saved.grade.verdict, verdict))
            if graded != graded_before:
                preview.graded_changes.append(saved.changed_to(graded_before, graded))
    return preview
