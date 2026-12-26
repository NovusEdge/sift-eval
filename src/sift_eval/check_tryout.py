"""Trying the checks of a proposal that a preview cannot run, once the person allowed it."""

from __future__ import annotations

import errno
import shutil
import tempfile
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any

from sift_eval import proposals
from sift_eval.check_answers import Answer, TrialName, answer_from
from sift_eval.file_changes import FileChange
from sift_eval.grader import grade_trial
from sift_eval.hidden_tests import NothingDone, suite_with_overlay
from sift_eval.known_effects import KnownEffect, effect_by_grading
from sift_eval.known_runs import run_patch, without_step_checks
from sift_eval.models import GradeRecord, GraderSpec, RunRecord, SuiteSpec
from sift_eval.new_tasks import ReferencePatch
from sift_eval.runner import run_suite
from sift_eval.saved_trials import TrialAddressError, TrialNotFoundError, find_trial_dir
from sift_eval.store import load_json, trial_grades_lock


@contextmanager
def _no_grading_of(trial: Path) -> Iterator[None]:
    """While a grading runs, a check's command can have changed the trial's own files, which
    the grading puts back afterwards."""
    with ExitStack() as held:
        try:
            held.enter_context(trial_grades_lock(trial))
        except OSError as exc:
            # In a folder that cannot be written there is no lock, and no grading either.
            if exc.errno not in (errno.EACCES, errno.EPERM, errno.EROFS):
                raise
        yield


def _graded_copy(suite: SuiteSpec, grader: GraderSpec, saved: Path) -> GradeRecord:
    # Windows lets no one read a lock file that is held, so it cannot be copied.
    left_out = {"grades", ".grades.lock"}
    with tempfile.TemporaryDirectory(prefix="sift-try-", ignore_cleanup_errors=True) as folder:
        copy = Path(folder) / saved.name
        with _no_grading_of(saved):
            shutil.copytree(
                saved,
                copy,
                symlinks=True,
                ignore=lambda at, _: left_out if Path(at) == saved else set(),
            )
        # The copy of a read-only folder is read-only, and the grade is written in it.
        copy.chmod(0o700)
        run = RunRecord.from_dict(load_json(copy / "run.json"))
        grade, _ = grade_trial(suite, grader, copy, run, all_checks=True, copied_from=saved)
    return grade


def try_checks(
    suite: SuiteSpec, grader: GraderSpec, names: Collection[str], trial: TrialName
) -> list[Answer]:
    """One answer for each check in `names`, from a copy of the trial that is thrown away.

    The whole grader runs: checks with a command share one workspace, so one can depend on
    what an earlier one built there. `names` holds only checks that no preview can run. The
    others can answer differently here, because the copy lies elsewhere than the trial.
    """

    def no_answer(name: str, why: str) -> Answer:
        return Answer(**trial.model_dump(), check=name, verdict="error", notes=why)

    try:
        saved = find_trial_dir(suite, *trial.key)
    except (TrialAddressError, TrialNotFoundError):
        return [no_answer(name, "The trial is gone") for name in names]
    try:
        grade = _graded_copy(suite, grader, saved)
    except Exception as exc:  # noqa: BLE001
        # Raised, it would end every later call too, since each starts with the same trial.
        return [no_answer(name, f"The trial could not be graded: {exc}") for name in names]
    results = {result.name: result for result in grade.checks}
    return [
        answer_from(trial, results[name])
        if name in results
        else no_answer(name, "The grading gave no answer")
        for name in names
    ]


def try_nothing_done(
    suite: SuiteSpec,
    grader: GraderSpec,
    names: Collection[str],
    asked: NothingDone,
    changes: Sequence[FileChange],
) -> NothingDone:
    """What the changed hidden tests say of a trial in which the agent did nothing.

    The task's other hidden tests fail that trial already, so only the changed files are in
    the overlay. With the text they had before, it has to pass: otherwise a fail says nothing
    about what is new in them.
    """

    def not_known(why: str) -> NothingDone:
        return asked.model_copy(update={"effect": "not_known", "says": why})

    def failing(trial: Path, run: RunRecord, texts: dict[str, str | None]) -> dict[str, str]:
        with suite_with_overlay(suite, asked.task, texts, alone=True) as changed:
            grade, _ = grade_trial(changed, grader, trial, run, regrade=True, all_checks=True)
        return {r.name: r.verdict for r in grade.checks if r.name in names and r.verdict != "pass"}

    try:
        with tempfile.TemporaryDirectory(prefix="sift-try-", ignore_cleanup_errors=True) as made:
            # The name of the default config makes the checks run in its sandbox.
            [(trial, run)] = run_suite(
                suite.root_dir,
                config=suite.default_config,
                tasks=[asked.task],
                n=1,
                runs_dir=made,
                target=lambda _task, _ctx: "",
            ).runs
            if run.status != "ok":
                return not_known(f"the trial ended as {run.status}: {run.error}")
            before = failing(trial, run, {change.path: change.base_text for change in changes})
            if before:
                answers = ", ".join(f"{name!r} answers {said}" for name, said in before.items())
                return not_known(f"without what is new in these files, {answers} on it too")
            after = failing(trial, run, {change.path: change.new_text for change in changes})
    except Exception as exc:  # noqa: BLE001
        # Raised, it would end every later call too, since each starts with this trial.
        return not_known(f"it could not be graded: {type(exc).__name__}: {exc}")
    if "fail" in after.values():
        return asked.model_copy(update={"effect": "fails", "says": ""})
    if after:
        answers = ", ".join(f"{name!r} answers {said}" for name, said in after.items())
        return not_known(answers)
    return asked.model_copy(update={"effect": "passes", "says": ""})


def try_new_task(
    proposed: SuiteSpec, grader: GraderSpec, asked: NothingDone | ReferencePatch, patch: str
) -> NothingDone | ReferencePatch:
    """What the grader says of a proposed task when nothing was done, or with the reference
    patch. `proposed` is the eval with the task."""

    def answered(effect: str, says: str = "") -> NothingDone | ReferencePatch:
        return asked.model_copy(update={"effect": effect, "says": says})

    # Neither run has an agent's steps, and a guard of them would answer `uncertain` on both.
    grader = without_step_checks(grader)
    about: dict[str, Any] = {
        "config": proposed.default_config,
        "add_task": proposed.tasks[asked.task],
    }
    try:
        with tempfile.TemporaryDirectory(prefix="sift-try-", ignore_cleanup_errors=True) as made:
            if isinstance(asked, NothingDone):
                [(trial, run)] = run_suite(
                    proposed.root_dir,
                    tasks=[asked.task],
                    n=1,
                    runs_dir=made,
                    target=lambda _task, _ctx: "",
                    **about,
                ).runs
                if run.status != "ok":
                    return answered("not_known", f"the trial ended as {run.status}: {run.error}")
            else:
                trial, run = run_patch(
                    proposed.root_dir, asked.task, patch.encode("utf-8"), runs_dir=made, **about
                )
                if run.workspace and run.workspace.get("diff_truncated"):
                    return answered("not_known", "the patch is too large to be graded whole")
            grade, _ = grade_trial(proposed, grader, trial, run)
    except Exception as exc:  # noqa: BLE001
        # Raised, it would end every later call too, since each starts with this trial.
        return answered("not_known", f"it could not be graded: {type(exc).__name__}: {exc}")
    if grade.verdict == "pass":
        return answered("passes")
    says = ", ".join(
        f"{r.name!r} answers {r.verdict}"
        for r in grade.checks
        if r.verdict in ("fail", "error", "uncertain")
    )
    # An error or an `uncertain` is no sign that the work is missing.
    return answered(
        "fails" if grade.verdict == "fail" else "not_known", says or f"it is graded {grade.verdict}"
    )


def try_rest(
    suite: SuiteSpec, proposal_id: str, should_stop: Callable[[], bool] = lambda: False
) -> int:
    """Try a proposal on the trials it has no answers for, and return how many were tried.

    The proposal is read again before each trial, so that nothing runs for a revision the
    person has not allowed, or after they gave their answer.
    """
    tried = 0
    while not should_stop():
        proposal = proposals.read_proposal(suite, proposal_id)
        left = proposals.tryout_left(proposal)
        if not left:
            break
        latest = proposal.revisions[-1]
        grader = proposals.proposed_grader(suite, proposal)
        asked, names = left[0], latest.evidence.not_run
        found: dict[str, Any]
        if latest.new_task is not None:
            assert isinstance(asked, NothingDone | ReferencePatch)
            with proposals.proposed_suite(suite, proposal) as proposed:
                result = try_new_task(proposed, grader, asked, latest.new_task.patch)
            is_reference = isinstance(result, ReferencePatch)
            found = {"reference" if is_reference else "nothing_done": result}
        elif isinstance(asked, NothingDone):
            found = {"nothing_done": try_nothing_done(suite, grader, names, asked, latest.files)}
        else:
            with proposals.proposed_suite(suite, proposal) as proposed:
                if isinstance(asked, KnownEffect):
                    found = {"known": [effect_by_grading(suite, proposed, grader, asked)]}
                else:
                    found = {"answers": try_checks(proposed, grader, names, asked)}
        proposals.save_tryout_answers(suite, proposal_id, latest.digest, **found)
        tried += 1
    return tried
