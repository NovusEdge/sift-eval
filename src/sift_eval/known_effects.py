"""What a changed grader does to the known runs: which right answers it would turn wrong."""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from sift_eval.known_runs import (
    KnownRun,
    grade_a_copy,
    known_run_files,
    parse_known_run,
    without_checks_of_steps,
    wrong_answers,
)
from sift_eval.models import CheckSpec, GraderSpec, RunRecord, SuiteSpec
from sift_eval.proposal_preview import (
    answer_unsaved,
    changed_checks,
    checks_with_a_command,
    why_not_run,
)
from sift_eval.store import KNOWN_DIR, KNOWN_FILE, _load_toml, load_json


class KnownEffect(BaseModel):
    # Part of a proposal's file, which has the same rule.
    model_config = ConfigDict(extra="forbid")

    task: str
    name: str
    why: str
    suggested: bool = False
    """No person has confirmed what its right answer is."""
    effect: Literal["breaks", "none", "not_known"]
    """`breaks` when an answer that is right today would be wrong. One that is wrong today
    already is no effect of the change."""
    says: list[str] = []
    """What would be wrong, or why it is not known."""

    @property
    def key(self) -> tuple[str, str]:
        return self.task, self.name


class _Unsaved:
    """What checks answer on one known run, as far as that takes no command and no model."""

    def __init__(self, suite: SuiteSpec, known: KnownRun, run: RunRecord, grader: str) -> None:
        self.suite, self.known, self.run, self.grader = suite, known, run, grader

    def answer(self, check: CheckSpec) -> str | None:
        if why_not_run(check):
            return None
        lay = self.known.trial_folder
        return answer_unsaved(
            self.suite,
            self.grader,
            check,
            self.known.folder,
            self.run,
            copied_from=self.suite.root_dir / lay if lay else None,
        ).verdict

    def may_have_answered(self, check: CheckSpec, right: str) -> bool:
        return self.answer(check) in (None, right)


def _without_grading(
    unsaved: _Unsaved, old: GraderSpec, new: GraderSpec, asked_anew: Collection[str]
) -> tuple[list[str], list[str]]:
    """What the change turns wrong for sure, and what only a grading can tell."""
    known = unsaved.known
    before = {check.name: check for check in old.checks}
    after = {check.name: check for check in new.checks}
    changed = {check.name for check in changed_checks(old, new, asked_anew=asked_anew)}
    # Checks with a command share a workspace, so one can answer differently once another
    # is gone or comes before it. One added after the rest changes no answer of theirs.
    commands = checks_with_a_command(old)
    moved = checks_with_a_command(new)[: len(commands)] != commands
    breaks, not_known = [], []

    for name, right in known.checks.items():
        if name not in before:
            continue
        if name not in after:
            if unsaved.may_have_answered(before[name], right):
                breaks.append(f"check {name!r} is gone, and it has to answer {right}")
        elif name not in changed:
            if moved and why_not_run(after[name]):
                not_known.append(f"check {name!r} runs after other commands than before")
        else:
            now = unsaved.answer(after[name])
            if now is None:
                not_known.append(f"check {name!r} has not been run on it")
            elif now != right and unsaved.may_have_answered(before[name], right):
                breaks.append(f"check {name!r} would answer {now}, and {right} is right")

    fails_today = any(unsaved.answer(check) not in (None, "pass") for check in old.checks)
    if known.verdict == "pass" and not fails_today:
        for name in sorted(changed - known.checks.keys()):
            now = unsaved.answer(after[name])
            if now is None:
                not_known.append(f"check {name!r} has not been run on it")
            elif now != "pass":
                breaks.append(f"check {name!r} would answer {now}, and the run has to pass")
        if moved and not not_known:
            not_known.append("the checks with a command were changed, and it has to pass them")
    # A run that ended in an error is graded a fail whatever the checks say.
    elif known.verdict == "fail" and unsaved.run.status == "ok":
        lost = [check for check in old.checks if check.name in changed or check.name not in after]
        if moved or any(unsaved.may_have_answered(check, "fail") for check in lost):
            answers = [unsaved.answer(check) for check in new.checks]
            if "fail" not in answers and None in answers:
                not_known.append("a check that may have failed it was changed or removed")
            elif "fail" not in answers:
                breaks.append("no check would fail it, and it has to fail")
    return breaks, not_known


def effects_on_known_runs(
    suite: SuiteSpec,
    old: GraderSpec,
    new: GraderSpec,
    *,
    asked_anew: Collection[str] = (),
    only_task: str | None = None,
) -> list[KnownEffect]:
    """What replacing `old` with `new` does to each known run. Runs no command and asks no
    model, so some are not known. `asked_anew` and `only_task` are as in `gather_evidence`."""
    found = []
    for path in known_run_files(suite.root_dir):
        try:
            known = parse_known_run(_load_toml(path), path)
            run = RunRecord.from_dict(load_json(known.folder / "run.json"))
        except (OSError, ValueError, KeyError) as exc:
            found.append(_unreadable(path, exc))
            continue
        if known.grader not in (None, new.name):
            continue
        breaks, not_known = [], []
        if only_task in (None, known.task):
            breaks, not_known = _without_grading(
                _Unsaved(suite, known, run, new.name),
                without_checks_of_steps(known, old),
                without_checks_of_steps(known, new),
                asked_anew,
            )
        found.append(
            KnownEffect(
                task=known.task,
                name=known.name,
                why=known.why,
                suggested=known.suggested,
                effect="breaks" if breaks else "not_known" if not_known else "none",
                says=breaks or not_known,
            )
        )
    return found


def _unreadable(path: Path, exc: Exception) -> KnownEffect:
    return KnownEffect(
        task=path.parent.parent.name,
        name=path.parent.name,
        why="",
        effect="not_known",
        says=[f"it could not be read: {exc}"],
    )


def effect_by_grading(
    suite: SuiteSpec, proposed: SuiteSpec, new: GraderSpec, asked: KnownEffect
) -> KnownEffect:
    """The same for one known run, from grading a copy of it. The grader of `suite` that has
    the name of `new` is the one it would replace. `proposed` is the eval after the change."""
    try:
        path = suite.root_dir / KNOWN_DIR / asked.task / asked.name / KNOWN_FILE
        known = parse_known_run(_load_toml(path), path)
        wrong = wrong_answers(known, grade_a_copy(proposed, new, known))
        if wrong:
            already = wrong_answers(known, grade_a_copy(suite, suite.graders[new.name], known))
            wrong = {what: says for what, says in wrong.items() if what not in already}
    except Exception as exc:  # noqa: BLE001
        # Raised, it would end every later call too, since each starts with the same run.
        said = f"it could not be graded: {type(exc).__name__}: {exc}"
        return asked.model_copy(update={"effect": "not_known", "says": [said]})
    return asked.model_copy(
        update={"effect": "breaks" if wrong else "none", "says": list(wrong.values())}
    )
