"""The verdicts a changed grader would give saved trials, worked out without saving any."""

from __future__ import annotations

import json
import time
from collections.abc import Collection
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from sift_eval.checkers import CheckContext, run_builtin_check
from sift_eval.grader import (
    _CHECK_TYPES_THAT_RUN_NO_COMMAND,
    _JUDGE_CHECK_TYPES,
    combine_results,
    skipped_judge_result,
)
from sift_eval.models import (
    CheckResult,
    CheckSpec,
    GraderSpec,
    RunRecord,
    SuiteSpec,
    TaskSpec,
)
from sift_eval.regrading import SavedGrade, VerdictChange, saved_grades
from sift_eval.validate import is_known_check_type


class CheckFailedToRunError(Exception):
    """A changed check stops with an exception on a saved trial, as a grading would."""


class ComparedTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task: str
    compared: int = 0
    passing: int = 0
    """Of the compared trials, those whose saved verdict is a pass."""


class Preview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    not_possible: str | None = None
    """Why there is no preview. Everything else is then empty."""
    compared: int = 0
    per_task: list[ComparedTask] = []
    """The compared trials by task. Empty in a preview from before this was counted."""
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


def checks_with_a_command(grader: GraderSpec) -> list[str]:
    return [
        _what_decides_the_answer(check)
        for check in grader.checks
        if check.type not in _CHECK_TYPES_THAT_RUN_NO_COMMAND
        # A misspelled type is an error at every grading and runs nothing.
        and is_known_check_type(check.type)
    ]


def changed_checks(
    old: GraderSpec, new: GraderSpec, *, asked_anew: Collection[str] = ()
) -> list[CheckSpec]:
    """The checks of `new` whose answers on a saved trial nobody has yet.

    `asked_anew` names those that another file makes answer anew, such as a judge that is
    shown an intent.md which changes too.
    """
    kept = {check.name: _what_decides_the_answer(check) for check in old.checks}
    return [
        check
        for check in new.checks
        if kept.get(check.name) != _what_decides_the_answer(check)
        or check.name in asked_anew
    ]


def why_not_run(check: CheckSpec) -> str | None:
    """Why this check runs only in a real grading, or None for one that can run at any time."""
    if check.type in _JUDGE_CHECK_TYPES:
        return f"this {check.type} check calls a model"
    if check.type not in _CHECK_TYPES_THAT_RUN_NO_COMMAND:
        return f"this {check.type} check runs a command"
    if check.needs_workspace:
        return "it needs the trial's workspace rebuilt"
    return None


def _why_not_possible(checks_to_run: list[CheckSpec], old: GraderSpec, new: GraderSpec) -> str | None:
    for check in checks_to_run:
        does = why_not_run(check)
        if does:
            return (
                f"No saved answer of {check.name!r} holds for this change, and {does}, which no "
                "preview does."
            )
    if checks_with_a_command(old) != checks_with_a_command(new):
        return (
            "A check that runs a command was removed or moved. Those checks share one "
            "workspace, so the ones after it could answer differently."
        )
    return None


def answer_unsaved(
    suite: SuiteSpec,
    grader_name: str,
    check: CheckSpec,
    run_dir: Path,
    run: RunRecord,
    *,
    copied_from: Path | None = None,
) -> CheckResult:
    """The answer of a check that `why_not_run` has nothing against. Nothing is written.

    `copied_from` is where the trial lay, when `run_dir` is a copy of it.
    """
    context = CheckContext(
        run_dir=run_dir,
        run=run,
        task=suite.tasks.get(run.task) or TaskSpec.from_snapshot(run.task, run.task_snapshot),
        # These types write no log, so nothing is made in the artifacts folder.
        grade_artifacts_dir=run_dir / "grades" / grader_name / "artifacts",
        suite_dir=suite.root_dir,
        copied_from=copied_from,
    )
    try:
        return run_builtin_check(check, context)
    except Exception as exc:
        raise CheckFailedToRunError(
            f"check {check.name!r} stops on trial {run.task}/{run.config_slug}/{run.trial_id} "
            f"with {type(exc).__name__}: {exc}"
        ) from exc


def _new_verdicts(
    suite: SuiteSpec, saved: SavedGrade, new: GraderSpec, to_run: set[str]
) -> tuple[str, str] | None:
    """The verdict and the graded verdict `new` gives this trial, or None when they need
    an answer nobody has."""
    saved_results = {result.name: result for result in saved.grade.checks}
    results: list[CheckResult] = []
    required_failed = False
    for check in new.checks:
        if check.name in to_run:
            result = answer_unsaved(suite, new.name, check, saved.run_dir, saved.run)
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
    suite: SuiteSpec,
    old: GraderSpec,
    new: GraderSpec,
    *,
    give_up_after: float,
    asked_anew: Collection[str] = (),
) -> Preview:
    """What replacing `old` with `new` does to the saved verdicts.

    Takes the newest trial first, and starts no trial after `give_up_after` seconds.
    """
    checks_to_run = changed_checks(old, new, asked_anew=asked_anew)
    not_possible = _why_not_possible(checks_to_run, old, new)
    if not_possible:
        return Preview(not_possible=not_possible)

    to_run = {check.name for check in checks_to_run}
    stop_at = time.monotonic() + give_up_after
    preview = Preview()
    per_task: dict[str, ComparedTask] = {}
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
            task = saved.run.task
            count = per_task.setdefault(task, ComparedTask(task=task))
            count.compared += 1
            count.passing += saved.grade.verdict == "pass"
            verdict, graded = verdicts
            graded_before = _graded(saved.grade.graded_verdict)
            if verdict != saved.grade.verdict:
                preview.changes.append(saved.changed_to(saved.grade.verdict, verdict))
            if graded != graded_before:
                preview.graded_changes.append(saved.changed_to(graded_before, graded))
    preview.per_task = sorted(per_task.values(), key=lambda count: count.task)
    return preview
