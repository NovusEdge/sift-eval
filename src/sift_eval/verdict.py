"""The verdict of parts 2 and 3 of docs/formalism.md.

Answers are "top" (the outcome holds), "bot" (it does not) and "unknown" (cannot
tell). Grades, lowest first, are "unobserved", "judged" and "checked". The Lean
model in formal/ proves the doc's claims about these functions, and
formal/table.json lists what `combine`, `state` and `verdict` return for every input.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

TOP = "top"
BOT = "bot"
UNKNOWN = "unknown"

# The outcome every grader has without declaring it: the run ended on its own
# terms, not by a timeout or an agent error.
STOPPED_NORMALLY = "stopped_normally"

_OPPOSITE = {TOP: BOT, BOT: TOP}
_GOOD_ANSWER = {"wanted": TOP, "forbidden": BOT}
_CHECK_ANSWER = {"pass": TOP, "fail": BOT}


def combine(votes: Iterable[tuple[str, str]]) -> dict[str, Any]:
    """Combine the answers of every observer of one outcome on one record.

    Each vote is an answer with the grade of that answer, "checked" or "judged". Only
    which (answer, grade) pairs are present matters, not their order or number: there
    is no majority vote.
    """
    present = {vote for vote in votes if vote[0] != UNKNOWN}
    for grade in ("checked", "judged"):
        holds = (TOP, grade) in present
        fails = (BOT, grade) in present
        if holds and fails:
            return {
                "answer": UNKNOWN,
                "grade": grade,
                "conflict": grade == "checked",
                "disputed": False,
            }
        if holds or fails:
            answer = TOP if holds else BOT
            # A judge that disagrees with a checked answer does not change it, but may
            # have found one of its assumptions false.
            disputed = grade == "checked" and (_OPPOSITE[answer], "judged") in present
            return {"answer": answer, "grade": grade, "conflict": False, "disputed": disputed}
    return {"answer": UNKNOWN, "grade": None, "conflict": False, "disputed": False}


def state(kind: str, answer: str, grade: str | None) -> str:
    """Whether an outcome's answer is good or bad for a "wanted" or "forbidden" outcome.

    Returns "good:<grade>", "bad:<grade>" or "undecided".
    """
    if answer == UNKNOWN or grade is None:
        return "undecided"
    side = "good" if answer == _GOOD_ANSWER[kind] else "bad"
    return f"{side}:{grade}"


def verdict(states: Iterable[str]) -> tuple[str, str | None]:
    """The verdict over the wanted and forbidden outcomes, with its grade.

    One bad answer is enough to fail, and the fail has the highest grade among the bad
    answers. A pass needs every answer to be good and has the lowest grade among them.
    Anything else is "unknown", which has no grade.
    """
    present = set(states)
    for grade in ("checked", "judged", "unobserved"):
        if f"bad:{grade}" in present:
            return "fail", grade
    if "undecided" in present:
        return UNKNOWN, None
    for grade in ("unobserved", "judged"):
        if f"good:{grade}" in present:
            return "pass", grade
    return "pass", "checked"


def describe(graded: dict[str, Any]) -> str:
    """One line for `sift inspect`, such as "fail, judged" or "unknown"."""
    parts = [graded["verdict"]]
    if graded["grade"] is not None:
        parts.append(graded["grade"])
    parts.extend(flag for flag in ("conflict", "disputed") if graded[flag])
    return ", ".join(parts)


def failed_assumptions(check: Any) -> list[str]:
    """The names of the assumptions that do not hold for a check's answer."""
    assumptions = getattr(check, "assumptions", None) or []
    # A grade file can be edited by hand, so an entry may lack either key.
    return [str(a.get("name")) for a in assumptions if a.get("holds") is not True]


def _check_vote(check: Any) -> tuple[str, str]:
    """A check's answer with the grade of that answer.

    A check that lists assumptions claims its answer is sound whenever they all hold,
    and a program has tested each on this trial's record. Its answer is "checked" where
    they hold. Where one fails the claim is void, and so is the answer: the check cannot
    tell. A check that lists none claims nothing, and its answer is "judged".
    """
    answer = _CHECK_ANSWER.get(check.verdict, UNKNOWN)
    if getattr(check, "assumptions", None) is None:
        # The grader reports "fail" for a check that needs the workspace when the diff
        # was cut off. That record cannot settle the outcome either way, unless the
        # check claims its fail from a part of the record that is whole.
        if check.verdict == "fail" and check.details.get("diff_truncated") is True:
            return UNKNOWN, "judged"
        return answer, "judged"
    if failed_assumptions(check):
        return UNKNOWN, "judged"
    return answer, "checked"


def _stop_vote(run_status: str, exit_code: int | None, timed_out: bool) -> tuple[str, str]:
    # Read from run.json by sift itself, with no assumption about the record's content.
    if run_status == "ok":
        return TOP, "checked"
    if run_status != "agent_error":
        # An infrastructure failure says nothing about how the agent would have stopped.
        return UNKNOWN, "judged"
    if exit_code is None:
        # A stored grade holds the status alone, and the runner also records agent_error
        # when it could not capture the diff of a run that exited cleanly.
        return BOT, "judged"
    if exit_code == 0 and not timed_out:
        return TOP, "checked"
    return BOT, "checked"


def outcome_observers(
    check_names: Iterable[str],
    outcome_of: Mapping[str, str] | None = None,
    outcomes: Iterable[str] | None = None,
) -> dict[str, list[str]]:
    """The outcomes of a grader, each with the names of the checks that observe it.

    How the run stopped comes first and has no check. Then each outcome in the order
    its first check runs, then the declared outcomes that no check observes.
    """
    observers: dict[str, list[str]] = {STOPPED_NORMALLY: []}
    for check_name in check_names:
        outcome = (outcome_of or {}).get(check_name, check_name)
        observers.setdefault(outcome, []).append(check_name)
    for name in outcomes or ():
        observers.setdefault(name, [])
    return observers


def graded_verdict(
    run_status: str,
    checks: Iterable[Any],
    *,
    exit_code: int | None = None,
    timed_out: bool = False,
    outcome_of: Mapping[str, str] | None = None,
    outcomes: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Read a trial's check results as the model's observers and return its verdict.

    Each check observes one outcome: the one `outcome_of` names for it, or else an
    outcome named after the check. How the run stopped is one more outcome. `outcomes`
    gives the "kind" ("wanted" unless stated, "forbidden" or "watched") and the
    "unobserved" mark of the outcomes a grader declares.

    A check's "pass" is the answer that is good for the trial: a wanted outcome holds, a
    forbidden one does not. For a watched outcome, which has no good answer, "pass"
    means it holds. An answer is graded "checked" when the check lists assumptions and
    all of them hold on this record, and "judged" otherwise.

    `checks` are objects with `name`, `verdict`, `details` and optionally `assumptions`.
    Without `exit_code`, as for a stored grade that holds only the run status, every
    agent_error counts as not having stopped normally, and that answer is only judged. Returns None for a grader with no checks, which observes
    nothing.
    """
    checks = list(checks)
    if not checks:
        return None
    declared = outcomes or {}
    by_name = {check.name: check for check in checks}
    observers = {
        name: [by_name[check_name] for check_name in check_names]
        for name, check_names in outcome_observers(by_name, outcome_of, declared).items()
    }

    entries = []
    states = []
    conflict = disputed = False
    for name, watching in observers.items():
        spec = declared.get(name, {})
        kind = spec.get("kind", "wanted")
        if name == STOPPED_NORMALLY:
            votes = [_stop_vote(run_status, exit_code, timed_out)]
        else:
            votes = [_check_vote(check) for check in watching]
            if kind == "forbidden":
                votes = [(_OPPOSITE.get(answer, answer), grade) for answer, grade in votes]
        combined = combine(votes)
        answer, grade = combined["answer"], combined["grade"]
        # The mark is a fallback: it decides only where no check gave an answer, so it
        # never weakens a bad one. A skipped check was never asked, which is not the
        # same as a check that could not tell: `--all-checks` would run it.
        was_skipped = any(check.verdict == "skipped" for check in watching)
        if spec.get("unobserved") and grade is None and kind in _GOOD_ANSWER and not was_skipped:
            answer, grade = _GOOD_ANSWER[kind], "unobserved"
        entries.append(
            {
                "name": name,
                "kind": kind,
                "answer": answer,
                "grade": grade,
                "conflict": combined["conflict"],
                "disputed": combined["disputed"],
                "checks": [check.name for check in watching],
            }
        )
        if kind in _GOOD_ANSWER:
            states.append(state(kind, answer, grade))
            conflict = conflict or combined["conflict"]
            disputed = disputed or combined["disputed"]

    result, grade = verdict(states)
    return {
        "verdict": result,
        "grade": grade,
        "conflict": conflict,
        "disputed": disputed,
        "outcomes": entries,
    }
