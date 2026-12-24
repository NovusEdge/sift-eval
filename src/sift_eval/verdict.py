"""The verdict of parts 2 and 3 of docs/formalism.md.

Answers are "top" (the outcome holds), "bot" (it does not) and "unknown" (cannot
tell). Grades, lowest first, are "unobserved", "judged" and "checked". The Lean
model in formal/ proves the doc's claims about these functions, and
formal/table.json lists what `combine`, `state` and `verdict` return for every input.
"""

from __future__ import annotations

from collections.abc import Iterable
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


def _check_answer(check: Any) -> str:
    # The grader reports "fail" for a check that needs the workspace when the diff was
    # cut off. That record cannot settle the outcome either way.
    if check.verdict == "fail" and check.details.get("diff_truncated") is True:
        return UNKNOWN
    return _CHECK_ANSWER.get(check.verdict, UNKNOWN)


def _stop_answer(run_status: str, exit_code: int | None, timed_out: bool) -> str:
    if run_status == "ok":
        return TOP
    if run_status != "agent_error":
        # An infrastructure failure says nothing about how the agent would have stopped.
        return UNKNOWN
    # The runner also records agent_error when sift could not capture the diff of a run
    # that exited cleanly. That run did stop normally.
    if exit_code == 0 and not timed_out:
        return TOP
    return BOT


def graded_verdict(
    run_status: str,
    checks: Iterable[Any],
    *,
    exit_code: int | None = None,
    timed_out: bool = False,
) -> dict[str, Any] | None:
    """Read a trial's check results as the model's observers and return its verdict.

    Each check is the one observer of a wanted outcome named after it, and how the run
    stopped is one more wanted outcome. Every answer is graded "judged": no check lists
    assumptions that a program has tested, which the grade "checked" requires.

    `checks` are objects with `name`, `verdict` and `details`. Without `exit_code`, as
    for a stored grade that holds only the run status, every agent_error counts as not
    having stopped normally. Returns None for a grader with no checks, which observes
    nothing.
    """
    answers = [(check.name, _check_answer(check)) for check in checks]
    if not answers:
        return None
    answers.insert(0, (STOPPED_NORMALLY, _stop_answer(run_status, exit_code, timed_out)))

    combined = [(name, combine([(answer, "judged")])) for name, answer in answers]
    outcomes = [
        {"name": name, "kind": "wanted", "answer": c["answer"], "grade": c["grade"]}
        for name, c in combined
    ]
    result, grade = verdict(state(o["kind"], o["answer"], o["grade"]) for o in outcomes)
    return {
        "verdict": result,
        "grade": grade,
        "conflict": any(c["conflict"] for _, c in combined),
        "disputed": any(c["disputed"] for _, c in combined),
        "outcomes": outcomes,
    }
