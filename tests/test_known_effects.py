from __future__ import annotations

import sys
from pathlib import Path

import pytest
from small_eval import GRADER, make_eval, save_trial

from sift_eval import proposals
from sift_eval.check_answers import look_at
from sift_eval.check_tryout import try_rest
from sift_eval.known_runs import add_known_run
from sift_eval.proposal_preview import Preview
from sift_eval.proposals import FileChange, Proposal, Revision
from sift_eval.store import load_suite

STRICT = '\n[[checks]]\nname = "strict"\ntype = "output"\nnot_contains = "ok"\n'
HARMLESS = '\n[[checks]]\nname = "harmless"\ntype = "output"\nnot_contains = "zzz"\n'
LOOSE = GRADER.replace('contains = "ok"', 'contains = "o"')
OTHER_NAME = GRADER.replace("says_ok", "says_so")
PYTHON = Path(sys.executable).as_posix()


def _command(exit_code: int, name: str = "mine") -> str:
    return (
        f'\n[[checks]]\nname = "{name}"\ntype = "command"\nneeds_workspace = false\n'
        f"cmd = '''{PYTHON} -c \"raise SystemExit({exit_code})\"'''\n"
    )


def _keep(root: Path, name: str, output: str, **expected: object) -> None:
    trial = save_trial(root, f"20261225T100000Z-{name}", output=output)
    add_known_run(load_suite(root), name, trial, why="read it", **expected)


def _propose(root: Path, new_text: str) -> Proposal:
    now = (root / "graders" / "default.toml").read_bytes()
    return proposals.propose_change(
        load_suite(root),
        grader="default",
        base_sha256=proposals.grader_sha256(now),
        new_text=new_text,
        title="t",
        reason="r",
        agent="codex",
    )


def _effects(proposal: Proposal) -> dict[str, str]:
    return {e.name: e.effect for e in proposal.known_on(proposal.revisions[-1])}


@pytest.mark.parametrize(
    ("new_text", "effects"),
    [
        (GRADER + STRICT, {"good": "breaks", "bad": "none", "named": "none", "wrong": "none"}),
        (LOOSE, {"good": "none", "bad": "breaks", "named": "breaks", "wrong": "none"}),
        (OTHER_NAME, {"good": "none", "bad": "none", "named": "breaks", "wrong": "none"}),
        (GRADER + HARMLESS, {"good": "none", "bad": "none", "named": "none", "wrong": "none"}),
        (
            GRADER + _command(0),
            {"good": "not_known", "bad": "none", "named": "none", "wrong": "none"},
        ),
    ],
    ids=["too_strict", "too_loose", "check_gone", "harmless", "runs_a_command"],
)
def test_a_change_is_held_against_the_known_runs(
    tmp_path: Path, new_text: str, effects: dict[str, str]
) -> None:
    root = make_eval(tmp_path / "orders")
    _keep(root, "good", "ok", verdict="pass")
    _keep(root, "bad", "no", verdict="fail")
    _keep(root, "named", "no", checks={"says_ok": "fail"})
    # The grader gets this one wrong today, which no change is to blame for.
    _keep(root, "wrong", "no", verdict="pass")
    assert _effects(_propose(root, new_text)) == effects


def test_a_try_tells_what_a_command_does_to_the_known_runs(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders", grader=GRADER + _command(1, "slow"))
    _keep(root, "good", "ok", checks={"says_ok": "pass"})
    _keep(root, "bad", "ok", verdict="fail")
    # `slow` no longer fails anything, and only that failed the bad run.
    proposal = _propose(root, GRADER + _command(0, "slow"))
    assert _effects(proposal) == {"good": "none", "bad": "not_known"}

    suite = load_suite(root)
    proposals.allow_tryout(suite, proposal.id, digest=proposal.revisions[0].digest)
    # No trial is saved, so the known run is all there is to try.
    assert try_rest(suite, proposal.id) == 1
    tried = proposals.read_proposal(suite, proposal.id)
    assert _effects(tried) == {"good": "none", "bad": "breaks"}
    assert proposals.tryout_left(tried) == []
    [line] = look_at(tried.revisions[0].evidence, [], [], tried.known_on(tried.revisions[0]))
    assert "t1/bad" in line and "graded pass, and fail is right" in line


def test_a_suggested_run_is_no_sign_against_a_change(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    _keep(root, "good", "ok", verdict="pass", suggested=True)
    [revision] = _propose(root, GRADER + STRICT).revisions
    assert [effect.effect for effect in revision.known] == ["breaks"]
    assert not [line for line in look_at(revision.evidence, [], [], revision.known) if "good" in line]


def test_a_revision_from_before_known_runs_keeps_its_digest() -> None:
    # With another digest, a permission to try that was given for it would be lost.
    revision = Revision(
        created_at="2026-12-25T10:00:00Z",
        agent="codex",
        title="t",
        reason="r",
        files=[FileChange(path="graders/default.toml", base_text="a", new_text="b")],
        preview=Preview(),
    )
    assert revision.digest == "b92c96074cfc5946dace5e52b24eae7d500ce0c4f2d53f26e0a4d65d2439da8a"


def test_a_damaged_known_run_does_not_stop_a_proposal(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    _keep(root, "good", "ok", verdict="pass")
    (root / "known" / "t1" / "good" / "run.json").write_text("{", encoding="utf-8")
    assert _effects(_propose(root, GRADER + STRICT)) == {"good": "not_known"}
