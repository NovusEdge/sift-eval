"""Which saved grades a grader makes stale, and grading those trials again."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from sift_eval import __version__
from sift_eval.checkers.decision_model import provider_and_model
from sift_eval.eval_folders import LOAD_ERRORS
from sift_eval.grader import (
    _CHECK_TYPES_THAT_RUN_NO_COMMAND,
    _JUDGE_CHECK_TYPES,
    grade_trial,
)
from sift_eval.metrics import current_grader_hash
from sift_eval.models import CheckSpec, GradeRecord, GraderSpec, RunRecord, SuiteSpec
from sift_eval.store import discover_runs, read_grade, settings_in_hash


class VerdictChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task: str
    config_slug: str
    trial_id: str
    before: str
    after: str


class CheckCommand(BaseModel):
    check: str
    command: str


class JudgeCheck(BaseModel):
    check: str
    provider: str
    model: str
    endpoint: str | None
    """Where the trial's text is sent, when the check names an address of its own."""


class RegradeScope(BaseModel):
    """What grading again with a grader would take."""

    trials: int | None
    """Null when a saved grade cannot be read."""
    commands: list[CheckCommand]
    judge_checks: list[JudgeCheck]


class RegradeProgress(BaseModel):
    trials: int
    remaining: int
    changes: list[VerdictChange]


@dataclass(frozen=True)
class SavedGrade:
    run_dir: Path
    run: RunRecord
    grade: GradeRecord
    is_current: bool
    is_same_grader: bool
    """Made by this grader, though perhaps by another version of sift, which is stale too."""

    @property
    def key(self) -> str:
        return f"{self.run.task}/{self.run.config_slug}/{self.run.trial_id}"

    def changed_to(self, before: str, after: str) -> VerdictChange:
        return VerdictChange(
            task=self.run.task,
            config_slug=self.run.config_slug,
            trial_id=self.run.trial_id,
            before=before,
            after=after,
        )


def saved_grades(suite: SuiteSpec, grader: GraderSpec) -> Iterator[SavedGrade]:
    """Every trial with a grade by a grader of this name, the newest first.

    Each is compared with `grader` as given, which can be one that is not saved.
    """
    runs, _ = discover_runs(suite.runs_dir, suite.name)
    hashes: dict[tuple[str, str], str] = {}

    def expected_hash(run: RunRecord, version: str) -> str:
        key = (run.task, version)
        if key in hashes:
            return hashes[key]
        digest = current_grader_hash(
            suite, grader, run.task, run.task_snapshot, version=version
        )
        # A task that is gone is hashed as each trial saved it, so it differs by trial.
        if run.task in suite.tasks:
            hashes[key] = digest
        return digest

    for run_dir, run in sorted(
        runs, key=lambda found: (found[1].started_at, found[1].trial_id), reverse=True
    ):
        # As in `sift grade`: what stopped such a trial was not the agent.
        grade = None if run.status == "infra_error" else read_grade(run_dir, grader.name)
        if grade is None:
            continue
        made_by = str(grade.hash_inputs.get("sift_version", __version__))
        yield SavedGrade(
            run_dir,
            run,
            grade,
            is_current=grade.grader_hash == expected_hash(run, __version__),
            is_same_grader=grade.grader_hash == expected_hash(run, made_by),
        )


def _judge(check: CheckSpec) -> JudgeCheck:
    provider, model = provider_and_model(check.config)
    endpoint = str(check.config.get("endpoint", "")).strip() or None
    return JudgeCheck(check=check.name, provider=provider, model=model, endpoint=endpoint)


def regrade_scope(suite: SuiteSpec, grader: GraderSpec) -> RegradeScope:
    try:
        trials = sum(not saved.is_current for saved in saved_grades(suite, grader))
    except LOAD_ERRORS:
        # What would run is in the grader's text, so the rest is still known.
        trials = None
    return RegradeScope(
        trials=trials,
        commands=[
            CheckCommand(
                check=check.name,
                # An ael check has no cmd. It runs the program that `binary` names.
                command=str(check.config.get("cmd") or check.config.get("binary") or check.type),
            )
            for check in grader.checks
            if check.type not in _CHECK_TYPES_THAT_RUN_NO_COMMAND
        ],
        judge_checks=[_judge(check) for check in grader.checks if check.type in _JUDGE_CHECK_TYPES],
    )


# ponytail: one trial at a time. `jobs`, as `sift grade` has, if regrading takes too long.
def regrade_trials(
    suite: SuiteSpec, grader: GraderSpec, should_stop: Callable[[], bool] = lambda: False
) -> int:
    """Grade the trials whose grade is stale, and return how many this call graded.

    `grader` is graded with as given, also when its file has changed since: the checks of
    an accepted proposal can run commands, and those of a later edit were not accepted.

    A trial that has its new grade is current, so a call after one that was stopped
    takes up the rest.
    """
    stale = [saved for saved in saved_grades(suite, grader) if not saved.is_current]
    graded = 0
    for saved in stale:
        if should_stop():
            break
        _, action = grade_trial(
            suite, grader, saved.run_dir, saved.run, regrade=True, stale_only=True
        )
        graded += action == "graded"
    return graded


class Background:
    """Gradings that a server starts, one at a time, until it stops."""

    def __init__(self) -> None:
        self._pool = ThreadPoolExecutor(1, thread_name_prefix="grading")
        # By what it works on: the name of what it is for, what stops it, and its end.
        self._latest: dict[tuple[object, ...], tuple[str, threading.Event, Future[int]]] = {}

    def ensure_running(
        self,
        key: tuple[object, ...],
        name: str,
        work: Callable[[Callable[[], bool]], int],
    ) -> Future[int]:
        """Start `work`, which gets a function that says when to stop, unless it is running.

        Work with the same `key` under another name is stopped.
        """
        if key in self._latest:
            latest_name, stop, latest = self._latest[key]
            if latest_name == name and not latest.done():
                return latest
            stop.set()
        stop = threading.Event()
        running = self._pool.submit(work, stop.is_set)
        self._latest[key] = (name, stop, running)
        return running

    def latest(self, key: tuple[object, ...]) -> Future[int] | None:
        return self._latest[key][2] if key in self._latest else None

    def stop(self) -> None:
        """Ends after the trial that is being graded. The next call takes up the rest."""
        for _, stop, _ in self._latest.values():
            stop.set()
        self._pool.shutdown(wait=False, cancel_futures=True)


def regrade_progress(
    suite: SuiteSpec, grader: GraderSpec, verdicts_before: Mapping[str, str]
) -> RegradeProgress:
    """How far a regrade is, read from the saved grades, so any process can tell."""
    covered = [
        saved
        for saved in saved_grades(suite, grader)
        if saved.key in verdicts_before
    ]
    # As it reads in a saved grade.
    settings = json.loads(json.dumps(settings_in_hash(grader)))
    # Not only the current ones: a finished regrade stays finished when a new version of
    # sift or a change of the hidden tests makes its grades stale.
    graded = [
        saved
        for saved in covered
        if saved.is_current or saved.grade.hash_inputs.get("grader") == settings
    ]
    return RegradeProgress(
        trials=len(covered),
        remaining=len(covered) - len(graded),
        changes=[
            saved.changed_to(verdicts_before[saved.key], saved.grade.verdict)
            for saved in graded
            if saved.grade.verdict != verdicts_before[saved.key]
        ],
    )
