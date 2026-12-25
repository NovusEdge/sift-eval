from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st
from small_eval import GRADER, make_eval, save_trial

from sift_eval.grader import grade_suite
from sift_eval.models import GraderSpec, SuiteSpec
from sift_eval.proposal_preview import preview_change
from sift_eval.regrading import VerdictChange, saved_grades
from sift_eval.store import atomic_write_json, compute_grader_hash, load_json, load_suite

CHECKS = {
    "says_ok": 'type = "output"\ncontains = "ok"',
    "says_done": 'type = "output"\ncontains = "done"',
    "no_bash": 'type = "trajectory"\nforbidden_tools = ["Bash"]',
    "tests_kept": 'type = "diff_guard"\nimmutable_paths = ["tests/*"]',
    # No trial here has a workspace, so this one answers "error" and its answer is reused.
    "builds": 'type = "command"\ncmd = "true"',
}
# The same names with other settings: what a revised check looks like.
REVISED = {
    "says_ok": 'type = "output"\ncontains = "done"',
    "no_bash": 'type = "trajectory"\nforbidden_tools = ["Edit"]',
}
TOUCHES_TESTS = (
    "diff --git a/tests/a.py b/tests/a.py\n--- a/tests/a.py\n+++ b/tests/a.py\n"
    "@@ -1 +1 @@\n-old\n+new\n"
)


OUTCOMES = ["", 'kind = "forbidden"', 'kind = "watched"', "unobserved = true"]


def _grader(checks: list[tuple[str, bool, bool, str]]) -> str:
    text = 'name = "default"\n'
    for name, required, revised, _ in checks:
        settings_text = REVISED.get(name, CHECKS[name]) if revised else CHECKS[name]
        text += f'\n[[checks]]\nname = "{name}"\n{settings_text}\n'
        text += f"required = {str(required).lower()}\n"
    for name, _, _, outcome in checks:
        if outcome:
            text += f"\n[outcomes.{name}]\n{outcome}\n"
    return text


def _graders(*, revised: bool) -> st.SearchStrategy[str]:
    check = st.tuples(
        st.sampled_from(sorted(CHECKS)),
        st.booleans(),
        st.booleans() if revised else st.just(False),
        st.sampled_from(OUTCOMES),
    )
    checks = st.lists(check, min_size=1, unique_by=lambda c: c[0])
    # sift loads no grader without a wanted outcome.
    return checks.filter(lambda cs: any("kind" not in c[3] for c in cs)).map(_grader)


def _verdicts(suite: SuiteSpec, grader: GraderSpec) -> dict[str, tuple[str, str]]:
    return {
        saved.key: (saved.grade.verdict, saved.grade.graded_verdict["verdict"])
        for saved in saved_grades(suite, grader)
    }


def _changed(changes: list[VerdictChange]) -> dict[str, tuple[str, str]]:
    return {f"{c.task}/{c.config_slug}/{c.trial_id}": (c.before, c.after) for c in changes}


TRIALS = st.lists(
    st.fixed_dictionaries(
        {
            "output": st.sampled_from(["ok", "done", "ok done", ""]),
            "status": st.sampled_from(["ok", "ok", "agent_error"]),
            "diff": st.sampled_from(["", TOUCHES_TESTS]),
            "tool": st.sampled_from(["Bash", "Edit", None]),
        }
    ),
    min_size=1,
    max_size=4,
)


FAILS_FIRST = [("says_done", True, False, ""), ("builds", False, False, "")]


@settings(max_examples=100, deadline=None)
# A required check now fails before one that answers "error", which then no longer counts.
@example(
    old=_grader(list(reversed(FAILS_FIRST))),
    new=_grader(FAILS_FIRST),
    trials=[{"output": "ok", "status": "ok", "diff": "", "tool": None}],
)
@given(old=_graders(revised=False), new=_graders(revised=True), trials=TRIALS)
def test_a_preview_gives_the_verdicts_a_regrade_gives(old: str, new: str, trials: list) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = make_eval(Path(folder) / "orders", grader=old)
        for second, trial in enumerate(trials):
            tool = trial["tool"]
            call = {"type": "tool_call", "id": "c1", "name": tool, "args": {}, "turn": 1}
            save_trial(
                root,
                f"20261225T10000{second}Z-aaa11{second}",
                output=trial["output"],
                status=trial["status"],
                diff=trial["diff"],
                trace=[call] if tool else [],
            )
        before = load_suite(root)
        grade_suite(before)
        old_grader = before.graders["default"]
        verdicts_before = _verdicts(before, old_grader)

        (root / "graders" / "default.toml").write_text(new, encoding="utf-8")
        after = load_suite(root)
        new_grader = after.graders["default"]
        preview = preview_change(after, old_grader, new_grader, give_up_after=30)
        assert _verdicts(after, old_grader) == verdicts_before

        if preview.not_possible:
            assert ("builds" in old) or ("builds" in new)
            return
        grade_suite(after, regrade=True)
        regraded = _verdicts(after, new_grader)
        assert preview.compared == len(trials)
        passing = sum(verdict == "pass" for verdict, _ in verdicts_before.values())
        counts = [(count.task, count.compared, count.passing) for count in preview.per_task]
        assert counts == [("t1", len(trials), passing)]
        for which, changes in enumerate((preview.changes, preview.graded_changes)):
            assert _changed(changes) == {
                key: (verdicts_before[key][which], verdicts[which])
                for key, verdicts in regraded.items()
                if verdicts[which] != verdicts_before[key][which]
            }


BUILD = '\n[[checks]]\nname = "build"\ntype = "command"\ncmd = "make"\n'
TESTS = '\n[[checks]]\nname = "tests"\ntype = "command"\ncmd = "pytest"\n'
JUDGE = '\n[[checks]]\nname = "judge"\ntype = "decision_model"\nprovider = "openai"\n'


@pytest.mark.parametrize(
    ("old_checks", "new_checks", "said"),
    [
        ("", TESTS, "runs a command"),
        ("", JUDGE, "calls a model"),
        # `tests` can pass only because `build` ran before it in the same workspace.
        (BUILD + TESTS, TESTS, "removed or moved"),
        (BUILD + TESTS, TESTS + BUILD, "removed or moved"),
    ],
    ids=["new_command", "new_judge", "removed_command", "moved_command"],
)
def test_no_preview_when_only_a_real_grading_could_tell(
    tmp_path: Path, old_checks: str, new_checks: str, said: str
) -> None:
    root = make_eval(tmp_path / "orders", grader=GRADER + old_checks)
    save_trial(root, "20261225T100000Z-aaa111")
    old = load_suite(root)
    grade_suite(old)
    (root / "graders" / "default.toml").write_text(GRADER + new_checks, encoding="utf-8")
    suite = load_suite(root)
    preview = preview_change(
        suite, old.graders["default"], suite.graders["default"], give_up_after=30
    )
    assert preview.not_possible is not None and said in preview.not_possible
    assert (preview.compared, preview.changes) == (0, [])


def test_a_trial_the_preview_cannot_judge_is_counted_and_left_out(tmp_path: Path) -> None:
    judged = (
        'name = "default"\n\n[[checks]]\nname = "says_ok"\ntype = "output"\ncontains = "ok"\n'
        'required = {required}\n\n[[checks]]\nname = "judge"\ntype = "decision_model"\n'
        'provider = "openai"\n'
    )
    root = make_eval(tmp_path / "orders", grader=judged.format(required="true"))
    stale = save_trial(root, "20261225T100000Z-aaa111", output="no")
    save_trial(root, "20261225T110000Z-bbb222", output="no")
    old = load_suite(root)
    # Both fail the required check, so the judge is skipped and no model is called.
    grade_suite(old)
    grade_file = stale / "grades" / "default" / "grade.json"
    atomic_write_json(grade_file, {**load_json(grade_file), "grader_hash": "of another grader"})

    # The judge's answer would count now, and nobody has it.
    (root / "graders" / "default.toml").write_text(
        judged.format(required="false"), encoding="utf-8"
    )
    suite = load_suite(root)
    graders = old.graders["default"], suite.graders["default"]
    preview = preview_change(suite, *graders, give_up_after=30)
    assert (preview.compared, preview.stale, preview.needs_skipped_check) == (0, 1, 1)
    assert preview.per_task == []

    out_of_time = preview_change(suite, *graders, give_up_after=0)
    assert (out_of_time.compared, out_of_time.not_reached) == (0, 2)


def test_a_grade_from_before_a_sift_update_is_still_previewed(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    trial = save_trial(root, "20261225T100000Z-aaa111", output="ok")
    old = load_suite(root)
    grade_suite(old)
    digest, inputs = compute_grader_hash(
        old.graders["default"], task=old.tasks["t1"], version="0.0.1"
    )
    grade_file = trial / "grades" / "default" / "grade.json"
    atomic_write_json(
        grade_file, {**load_json(grade_file), "grader_hash": digest, "hash_inputs": inputs}
    )
    (root / "graders" / "default.toml").write_text(
        GRADER.replace('"ok"', '"done"'), encoding="utf-8"
    )
    suite = load_suite(root)
    preview = preview_change(
        suite, old.graders["default"], suite.graders["default"], give_up_after=30
    )
    assert (preview.compared, preview.by_another_sift, preview.stale) == (1, 1, 0)
    assert [(c.before, c.after) for c in preview.changes] == [("pass", "fail")]
