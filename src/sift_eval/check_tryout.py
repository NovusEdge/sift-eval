"""Trying the checks of a proposal that a preview cannot run, once the person allowed it."""

from __future__ import annotations

import errno
import shutil
import tempfile
from collections.abc import Callable, Collection, Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

from sift_eval import proposals
from sift_eval.check_answers import Answer, TrialName, answer_from
from sift_eval.grader import grade_trial
from sift_eval.known_effects import KnownEffect, effect_by_grading
from sift_eval.models import GradeRecord, GraderSpec, RunRecord, SuiteSpec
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
        proposed = proposals.proposed_suite(suite, proposal)
        asked = left[0]
        if isinstance(asked, KnownEffect):
            effect = effect_by_grading(suite, proposed, grader, asked)
            proposals.save_tryout_answers(suite, proposal_id, latest.digest, known=[effect])
        else:
            answers = try_checks(proposed, grader, latest.evidence.not_run, asked)
            proposals.save_tryout_answers(suite, proposal_id, latest.digest, answers)
        tried += 1
    return tried
