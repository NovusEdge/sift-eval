import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from sift_eval.models import GradeRecord
from sift_eval.verdict import combine, graded_verdict, state, verdict

# The expected result of the model for every input, printed by the Lean
# formalization in formal/ and checked there against its proofs.
TABLE = json.loads((Path(__file__).parents[1] / "formal" / "table.json").read_text())


@pytest.mark.parametrize("row", TABLE["combine"], ids=lambda row: ",".join(row["votes"]) or "none")
def test_combine_matches_the_formal_table(row):
    votes = [tuple(vote.split(":")) for vote in row["votes"]]
    expected = {key: row[key] for key in ("answer", "grade", "conflict", "disputed")}
    assert combine(votes) == expected
    assert combine(reversed(votes + votes)) == expected


@pytest.mark.parametrize(
    "row", TABLE["state"], ids=lambda row: f"{row['kind']}-{row['answer']}-{row['grade']}"
)
def test_state_matches_the_formal_table(row):
    assert state(row["kind"], row["answer"], row["grade"]) == row["state"]


@pytest.mark.parametrize("row", TABLE["verdict"], ids=lambda row: ",".join(row["states"]) or "none")
def test_verdict_matches_the_formal_table(row):
    assert verdict(row["states"]) == (row["verdict"], row["grade"])
    assert verdict(reversed(row["states"] + row["states"])) == (row["verdict"], row["grade"])


STOPPED = "stopped_normally"


def _check(name, check_verdict, **details):
    return SimpleNamespace(name=name, verdict=check_verdict, details=details)


def _graded(run_status, *checks):
    result = graded_verdict(run_status, checks)
    return result["verdict"], result["grade"]


def test_a_checker_error_does_not_hide_a_failed_check():
    assert _graded("ok", _check("tests", "fail"), _check("judge", "error")) == ("fail", "judged")


def test_an_error_or_uncertain_check_alone_leaves_the_verdict_unknown():
    assert _graded("ok", _check("tests", "pass"), _check("judge", "error")) == ("unknown", None)
    assert _graded("ok", _check("tests", "pass"), _check("judge", "uncertain")) == ("unknown", None)
    assert _graded("ok", _check("tests", "pass"), _check("judge", "skipped")) == ("unknown", None)


def test_a_truncated_diff_settles_nothing():
    truncated = _check("tests", "fail", diff_truncated=True)
    assert _graded("ok", truncated) == ("unknown", None)
    assert _graded("ok", truncated, _check("style", "fail")) == ("fail", "judged")


def test_only_a_failed_check_is_excused_by_a_truncated_diff():
    # An exec checker writes its own details; a pass that carries the flag stays a pass.
    assert _graded("ok", _check("custom", "pass", diff_truncated=True)) == ("pass", "judged")


def test_a_run_that_did_not_stop_normally_fails():
    assert _graded("agent_error", _check("tests", "pass")) == ("fail", "judged")


def test_a_clean_exit_whose_diff_sift_could_not_capture_did_stop_normally():
    result = graded_verdict("agent_error", [_check("tests", "pass")], exit_code=0, timed_out=False)
    assert result["verdict"] == "pass"
    timed_out = graded_verdict("agent_error", [_check("tests", "pass")], exit_code=0, timed_out=True)
    assert timed_out["verdict"] == "fail"


def test_an_infrastructure_failure_says_nothing_about_how_the_run_stopped():
    assert _graded("infra_error", _check("tests", "pass")) == ("unknown", None)


def test_every_check_passing_is_a_judged_pass():
    result = graded_verdict("ok", [_check("tests", "pass"), _check("style", "pass")])
    assert result == {
        "verdict": "pass",
        "grade": "judged",
        "conflict": False,
        "disputed": False,
        "outcomes": [
            {
                "name": "stopped_normally",
                "kind": "wanted",
                "answer": "top",
                "grade": "checked",
                "conflict": False,
                "disputed": False,
                "checks": [],
            },
            {
                "name": "tests",
                "kind": "wanted",
                "answer": "top",
                "grade": "judged",
                "conflict": False,
                "disputed": False,
                "checks": ["tests"],
            },
            {
                "name": "style",
                "kind": "wanted",
                "answer": "top",
                "grade": "judged",
                "conflict": False,
                "disputed": False,
                "checks": ["style"],
            },
        ],
    }


def _sound(name, check_verdict, *holds):
    """A check that lists assumptions, each holding or not."""
    assumptions = [{"name": f"a{i}", "holds": h} for i, h in enumerate(holds)]
    return SimpleNamespace(name=name, verdict=check_verdict, details={}, assumptions=assumptions)


def test_an_answer_whose_assumptions_hold_is_checked():
    result = graded_verdict("ok", [_sound("guard", "pass", True, True)], exit_code=0)
    assert (result["verdict"], result["grade"]) == ("pass", "checked")

    # A pass is only as strong as its weakest answer.
    mixed = graded_verdict("ok", [_sound("guard", "pass"), _check("judge", "pass")], exit_code=0)
    assert (mixed["verdict"], mixed["grade"]) == ("pass", "judged")

    # A fail takes the grade of its strongest bad answer.
    failed = graded_verdict("ok", [_sound("guard", "fail"), _check("judge", "fail")], exit_code=0)
    assert (failed["verdict"], failed["grade"]) == ("fail", "checked")


def test_an_answer_with_a_failed_assumption_is_no_answer():
    result = graded_verdict("ok", [_sound("guard", "pass", True, False)], exit_code=0)
    assert (result["verdict"], result["grade"]) == ("unknown", None)
    assert _outcome(result, "guard")["answer"] == "unknown"


def test_how_the_run_stopped_is_checked_when_the_exit_code_is_known():
    def stopped(run_status, **run):
        outcome = _outcome(graded_verdict(run_status, [_check("t", "pass")], **run), STOPPED)
        return outcome["answer"], outcome["grade"]

    assert stopped("ok") == ("top", "checked")
    assert stopped("agent_error", exit_code=1) == ("bot", "checked")
    assert stopped("agent_error", exit_code=0, timed_out=True) == ("bot", "checked")
    # A stored grade holds the status alone, which also covers a failed diff capture.
    assert stopped("agent_error") == ("bot", "judged")


def _outcome(result, name):
    return next(o for o in result["outcomes"] if o["name"] == name)


def _checks_voting(outcome):
    """One check per vote of a formal spec case, answering that vote at its grade."""
    # A check's "pass" is the outcome's good answer, or "it holds" for a watched one.
    pass_answer = "bot" if outcome["kind"] == "forbidden" else "top"
    checks = []
    for position, vote in enumerate(outcome["votes"], start=1):
        answer, _, grade = vote.partition(":")
        check_verdict = "error" if answer == "unknown" else "fail"
        if answer == pass_answer:
            check_verdict = "pass"
        check = _check(f"{outcome['name']}.k{position}", check_verdict)
        if grade == "checked":
            check.assumptions = []
        checks.append(check)
    return checks


def _spec_case_id(row):
    return ";".join(
        f"{o['kind']}{'-unobserved' if o['unobserved'] else ''}[{','.join(o['votes'])}]"
        for o in row["outcomes"]
    )


@pytest.mark.parametrize("row", TABLE["spec"], ids=_spec_case_id)
def test_graded_verdict_matches_the_formal_spec_cases(row):
    checks_of = {o["name"]: _checks_voting(o) for o in row["outcomes"]}
    checks = [check for checks in checks_of.values() for check in checks]
    result = graded_verdict(
        "ok",
        checks,
        outcome_of={check.name: name for name, checks in checks_of.items() for check in checks},
        outcomes={
            o["name"]: {"kind": o["kind"], "unobserved": o["unobserved"]} for o in row["outcomes"]
        },
    )
    if not checks:
        # Lean gives a spec with no observer a verdict; sift grades nothing without a check.
        assert result is None
        return

    for key in ("verdict", "grade", "conflict", "disputed"):
        assert result[key] == row[key], key
    for expected in row["outcomes"]:
        entry = _outcome(result, expected["name"])
        for key in ("answer", "grade", "conflict", "disputed"):
            assert entry[key] == expected[key], (expected["name"], key)


def test_checks_of_one_outcome_are_combined_without_a_majority_vote():
    outcome_of = {"a": "fixed", "b": "fixed", "c": "fixed"}
    declared = {"fixed": {}}

    def fixed(*verdicts):
        checks = [_check(name, v) for name, v in zip("abc", verdicts, strict=True)]
        result = graded_verdict("ok", checks, outcome_of=outcome_of, outcomes=declared)
        return result["verdict"], _outcome(result, "fixed")["answer"]

    assert fixed("pass", "pass", "error") == ("pass", "top")
    assert fixed("pass", "pass", "fail") == ("unknown", "unknown")
    assert _outcome(
        graded_verdict(
            "ok", [_check("a", "pass")], outcome_of={"a": "fixed"}, outcomes=declared
        ),
        "fixed",
    )["checks"] == ["a"]


def test_the_unobserved_mark_accepts_an_outcome_only_where_no_check_could_tell():
    declared = {"docs updated": {"unobserved": True}}
    outcome_of = {"judge": "docs updated"}

    def graded(check_verdict):
        result = graded_verdict(
            "ok", [_check("judge", check_verdict)], outcome_of=outcome_of, outcomes=declared
        )
        return result["verdict"], result["grade"]

    # A judge skipped after a required failure was never asked, so nothing is accepted.
    assert graded("skipped") == ("unknown", None)


def test_a_grader_can_stop_a_timeout_from_failing_the_trial():
    checks = [_check("tests", "pass")]
    assert graded_verdict("agent_error", checks)["verdict"] == "fail"
    watched = graded_verdict(
        "agent_error", checks, outcomes={"stopped_normally": {"kind": "watched"}}
    )
    assert watched["verdict"] == "pass"


def test_a_grader_with_no_checks_has_no_graded_verdict():
    assert graded_verdict("ok", []) is None


def test_a_grade_file_written_before_the_field_existed_gets_it_when_read():
    stored = {
        "schema_version": 1,
        "grader": "default",
        "grader_hash": "abc",
        "hash_inputs": {},
        "verdict": "error",
        "graded_at": "2026-12-01T00:00:00Z",
        "run_status": "ok",
        "checks": [
            {"name": "tests", "type": "command", "layer": "outcome", "verdict": "fail"},
            {"name": "judge", "type": "decision_model", "layer": "quality", "verdict": "error"},
        ],
    }
    grade = GradeRecord.from_dict(stored)
    assert grade.verdict == "error"
    assert grade.graded_verdict["verdict"] == "fail"
    assert GradeRecord.from_dict(grade.to_dict()).graded_verdict == grade.graded_verdict
