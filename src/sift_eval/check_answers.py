"""How the checks a proposal changes answer on saved trials: on those named as examples, on
the trials of every task, and on a few that sift picks itself."""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from sift_eval.known_effects import KnownEffect
from sift_eval.models import CheckResult, GraderSpec, RunRecord, SuiteSpec
from sift_eval.proposal_preview import Preview, answer_unsaved, changed_checks, why_not_run
from sift_eval.regrading import saved_grades
from sift_eval.saved_trials import TrialAddressError, TrialNotFoundError, find_trial_dir
from sift_eval.store import load_json, read_human_annotations

MOST_EXAMPLES = 10
MOST_PICKS = 10

Outcome = Literal["right", "wrong", "not_known"]


class _Saved(BaseModel):
    # These are parts of a proposal's file, which has the same rule.
    model_config = ConfigDict(extra="forbid")


class TrialName(_Saved):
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

    @field_validator("notes")
    @classmethod
    def _can_be_saved(cls, notes: str) -> str:
        # They can quote a trace, whose JSON can hold half a character pair. A revision with
        # one has no digest, and without that nobody can answer the proposal.
        return notes.encode("utf-8", "replace").decode("utf-8")

    @property
    def clear_verdict(self) -> str | None:
        return self.verdict if self.verdict in ("pass", "fail") and not self.cut_off else None


class TaskCount(_Saved):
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


class Evidence(_Saved):
    new_checks: list[str] = []
    """Of the checks the change touches, those the grader does not have yet."""
    answers: list[Answer] = []
    """On the examples and the picks."""
    per_task: list[TaskCount] = []
    picks: list[TrialName] = []
    """Trials sift chose, so that the person does not see only those the agent named."""
    not_run: dict[str, str] = {}
    """The checks that were run on no trial, each with the reason."""
    not_reached: int = 0
    """Trials left out of `per_task` because the time was over."""


class ShownExample(Example):
    """An example with what became of it, as a person and an agent are shown it."""

    dropped: bool
    outcome: Outcome
    verdict: str | None
    """What the check answered, or None when it was not run on this trial."""
    notes: str
    reviews: dict[str, str]
    """What people said of the whole trial, by reviewer. Read when it is shown."""


def _answer_to(example: Example, answers: Iterable[Answer]) -> Answer | None:
    for answer in answers:
        if (answer.key, answer.check) == (example.key, example.check):
            return answer
    return None


def outcome(example: Example, answers: Iterable[Answer]) -> Outcome:
    answer = _answer_to(example, answers)
    if answer is None or answer.clear_verdict is None:
        return "not_known"
    return "right" if answer.verdict == example.expected else "wrong"


def _reviews(suite: SuiteSpec, trial: TrialName) -> dict[str, str]:
    try:
        trial_dir = find_trial_dir(suite, *trial.key)
    except (TrialAddressError, TrialNotFoundError):
        return {}
    return {
        reviewer: str(review.get("verdict"))
        for reviewer, review in read_human_annotations(trial_dir).items()
    }


def shown_examples(
    suite: SuiteSpec,
    examples: Sequence[Example],
    dropped: Sequence[Example],
    answers: Sequence[Answer],
) -> list[ShownExample]:
    shown = []
    for example, is_dropped in [*((e, False) for e in examples), *((e, True) for e in dropped)]:
        answer = _answer_to(example, answers)
        shown.append(
            ShownExample(
                **example.model_dump(),
                dropped=is_dropped,
                outcome=outcome(example, answers),
                verdict=answer.verdict if answer else None,
                notes=answer.notes if answer else "",
                reviews=_reviews(suite, example),
            )
        )
    return shown


def look_at(
    evidence: Evidence,
    examples: Iterable[ShownExample],
    answers: Iterable[Answer],
    known: Iterable[KnownEffect] = (),
) -> list[str]:
    """What points to a check that does not do what it is for.

    `answers` and `known` are those of the revision and, once the checks were tried, of the
    try.
    """
    lines = [
        f"The change breaks the known run {effect.task}/{effect.name}: {'; '.join(effect.says)}."
        for effect in known
        if effect.effect == "breaks" and not effect.suggested
    ]
    counted = " counted before the time was over" if evidence.not_reached else ""
    by_check: dict[str, list[TaskCount]] = defaultdict(list)
    for count in evidence.per_task:
        by_check[count.check].append(count)
    for name, counts in by_check.items():
        trials = sum(count.trials for count in counts)
        passing = sum(count.passing for count in counts)
        if all(count.no_answer == count.trials for count in counts):
            lines.append(
                f"The check {name!r} tells nothing on any of the {trials} saved trials: it gave "
                "neither pass nor fail, or their diffs were cut off."
            )
        elif name in evidence.new_checks and passing and not any(c.passing_failed for c in counts):
            lines.append(
                f"The check {name!r} fails none of the trials that pass today ({passing}{counted})."
            )
        elif name in evidence.new_checks and not any(count.fails for count in counts):
            lines.append(
                f"The check {name!r} fails none of the {trials} saved trials{counted}. No trial "
                "passes today either."
            )
        lines += [
            f"The check {name!r} fails every trial of {count.task} that passes today "
            f"({count.passing_failed} of {count.passing}{counted})."
            for count in counts
            if count.passing and count.passing_failed == count.passing
        ]
    tried: dict[str, list[Answer]] = defaultdict(list)
    for answer in answers:
        if answer.check in evidence.not_run:
            tried[answer.check].append(answer)
    lines += [
        f"The check {name!r} gave neither pass nor fail on any trial it was tried on "
        f"({len(its_answers)})."
        for name, its_answers in tried.items()
        if all(answer.clear_verdict is None for answer in its_answers)
    ]
    for example in examples:
        trial = "/".join(example.key)
        if example.outcome == "wrong":
            lines.append(
                f"The check {example.check!r} answers {example.verdict} on {trial}, where "
                f"{example.expected} is expected."
            )
        elif example.dropped and example.verdict is None and example.check not in evidence.not_run:
            lines.append(
                f"An earlier revision expected {example.expected} of {example.check!r} on {trial}. "
                "This one has no new or changed check of that name, or the trial is gone."
            )
        for reviewer, verdict in example.reviews.items():
            if verdict in ("pass", "fail") and verdict != example.expected:
                lines.append(
                    f"{reviewer} reviewed {trial} as {verdict}, and {example.expected} is "
                    f"expected of {example.check!r} there."
                )
    return lines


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
    asked_anew: Collection[str] = (),
    only_task: str | None = None,
) -> Evidence:
    """Run the checks that differ between `old` and `new`, where that needs no command.

    `asked_anew` is as in `changed_checks`. The change makes a difference to no task but
    `only_task`, when that is given.

    `give_up_after` ends the count per task. The examples and the picks are few, and are
    answered whatever their saved grade is and however long the count took.
    """
    found = Evidence()
    to_run = []
    old_names = {check.name for check in old.checks}
    for check in changed_checks(old, new, asked_anew=asked_anew):
        if check.name not in old_names:
            found.new_checks.append(check.name)
        reason = why_not_run(check)
        if reason:
            found.not_run[check.name] = reason
        else:
            to_run.append(check)

    stop_at = time.monotonic() + give_up_after
    named = {example.key for example in examples}
    counts: dict[tuple[str, str], TaskCount] = {}
    newest_passing: dict[str, TrialName] = {}
    grades = list(saved_grades(suite, old))
    if not grades and suite.default_grader in suite.graders:
        # What passes today is then the default grader's word.
        grades = list(saved_grades(suite, suite.graders[suite.default_grader]))
    for saved in grades:
        run = saved.run
        if only_task not in (None, run.task):
            continue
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
        if name.key not in named:
            newest_changed.setdefault(change.task, name)
    # No verdict was compared when a check needs a command, or when no saved grade is current.
    picked = newest_changed if preview.compared else newest_passing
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
