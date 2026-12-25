"""How the checks a proposal changes answer on saved trials: on those named as examples, on
the trials of every task, and on a few that sift picks itself."""

from __future__ import annotations

import time
from collections.abc import Iterable, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from sift_eval.models import CheckResult, GraderSpec, RunRecord, SuiteSpec
from sift_eval.proposal_preview import Preview, answer_unsaved, changed_checks, why_not_run
from sift_eval.regrading import saved_grades
from sift_eval.saved_trials import TrialAddressError, TrialNotFoundError, find_trial_dir
from sift_eval.store import load_json

MOST_EXAMPLES = 10
MOST_PICKS = 10


class Saved(BaseModel):
    # A later version's file is refused, not read in part and written back without the rest.
    model_config = ConfigDict(extra="forbid")


class TrialName(Saved):
    task: str
    config_slug: str
    trial_id: str

    @property
    def key(self) -> tuple[str, str, str]:
        return self.task, self.config_slug, self.trial_id


class Example(TrialName):
    """A trial that shows what a check is for, with the answer it should give there."""

    check: str
    expected: Literal["pass", "fail"]
    why: str = Field(max_length=300)


class Answer(TrialName):
    check: str
    verdict: str
    notes: str
    cut_off: bool = False
    """It failed because the saved diff is not whole, which says nothing about the check."""

    @property
    def clear_verdict(self) -> str | None:
        return self.verdict if self.verdict in ("pass", "fail") and not self.cut_off else None


class TaskCount(Saved):
    check: str
    task: str
    trials: int = 0
    fails: int = 0
    no_answer: int = 0
    """Trials that tell nothing about the check: it gave neither pass nor fail, or failed
    because the saved diff is not whole."""
    passing: int = 0
    """Trials that pass today."""
    passing_failed: int = 0


class Evidence(Saved):
    answers: list[Answer] = []
    """On the examples and the picks."""
    per_task: list[TaskCount] = []
    picks: list[TrialName] = []
    """Trials sift chose, so that the person does not see only those the agent named."""
    not_run: dict[str, str] = {}
    """The checks that were run on no trial, each with the reason."""
    not_reached: int = 0
    """Trials left out of `per_task` because the time was over."""


def outcome(
    example: Example, answers: Iterable[Answer]
) -> Literal["right", "wrong", "not_known"]:
    for answer in answers:
        if (answer.key, answer.check) == (example.key, example.check):
            if answer.clear_verdict is None:
                return "not_known"
            return "right" if answer.verdict == example.expected else "wrong"
    return "not_known"


def answer_from(trial: TrialName, result: CheckResult) -> Answer:
    return Answer(
        task=trial.task,
        config_slug=trial.config_slug,
        trial_id=trial.trial_id,
        check=result.name,
        verdict=result.verdict,
        notes=result.notes,
        cut_off=bool(result.details.get("diff_truncated")),
    )


def gather_evidence(
    suite: SuiteSpec,
    old: GraderSpec,
    new: GraderSpec,
    examples: Sequence[Example],
    preview: Preview,
    *,
    give_up_after: float,
) -> Evidence:
    """Run the checks that differ between `old` and `new`, where that needs no command.

    `give_up_after` ends the count per task. The examples and the picks are few, and are
    answered whatever their saved grade is and however long the count took.
    """
    found = Evidence()
    to_run = []
    for check in changed_checks(old, new):
        reason = why_not_run(check)
        if reason:
            found.not_run[check.name] = reason
        else:
            to_run.append(check)

    stop_at = time.monotonic() + give_up_after
    named = {example.key for example in examples}
    counts: dict[tuple[str, str], TaskCount] = {}
    newest_passing: dict[str, TrialName] = {}
    for saved in saved_grades(suite, old):
        run = saved.run
        trial = TrialName(task=run.task, config_slug=run.config_slug, trial_id=run.trial_id)
        passes = saved.grade.verdict == "pass"
        if passes and trial.key not in named:
            newest_passing.setdefault(run.task, trial)
        if not to_run:
            continue
        if time.monotonic() >= stop_at:
            found.not_reached += 1
            continue
        for check in to_run:
            result = answer_unsaved(suite, new.name, check, saved.run_dir, run)
            verdict = answer_from(trial, result).clear_verdict
            count = counts.setdefault(
                (check.name, run.task), TaskCount(check=check.name, task=run.task)
            )
            count.trials += 1
            count.fails += verdict == "fail"
            count.no_answer += verdict is None
            count.passing += passes
            count.passing_failed += passes and verdict == "fail"
    order = [check.name for check in to_run]
    found.per_task = sorted(counts.values(), key=lambda c: (order.index(c.check), c.task))

    newest_changed: dict[str, TrialName] = {}
    for change in preview.changes:
        name = TrialName(
            task=change.task, config_slug=change.config_slug, trial_id=change.trial_id
        )
        newest_changed.setdefault(change.task, name)
    picked = newest_passing if preview.not_possible else newest_changed
    found.picks = list(picked.values())[:MOST_PICKS]

    asked = {(example.key, example.check): example for example in examples}
    asked |= {(pick.key, check.name): pick for pick in found.picks for check in to_run}
    checks = {check.name: check for check in to_run}
    for (_, check_name), trial in asked.items():
        if check_name not in checks:
            continue
        try:
            run_dir = find_trial_dir(suite, *trial.key)
        except (TrialAddressError, TrialNotFoundError):
            continue
        run = RunRecord.from_dict(load_json(run_dir / "run.json"))
        result = answer_unsaved(suite, new.name, checks[check_name], run_dir, run)
        found.answers.append(answer_from(trial, result))
    return found
