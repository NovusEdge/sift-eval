from __future__ import annotations

import multiprocessing
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from small_eval import GRADER, make_eval, save_trial

from sift_eval import proposals
from sift_eval.grader import grade_suite
from sift_eval.proposals import (
    Proposal,
    ProposalConflictError,
    ProposalNotFoundError,
    ProposalRefusedError,
)
from sift_eval.regrading import regrade_progress, regrade_trials
from sift_eval.store import atomic_write_json, load_json, load_suite

STRICTER = GRADER + '\n[[checks]]\nname = "says_done"\ntype = "output"\ncontains = "done"\n'
LAXER = GRADER.replace('contains = "ok"', 'contains = "o"')


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_eval(tmp_path / "orders")


def _grader_file(root: Path) -> Path:
    return root / "graders" / "default.toml"


def _propose(root: Path, new_text: str = STRICTER, **changed: Any) -> Proposal:
    base = proposals.grader_sha256(_grader_file(root).read_bytes())
    wanted = {"grader": "default", "base_sha256": base, "reason": "r", "agent": "codex 1"}
    return proposals.propose_change(load_suite(root), new_text=new_text, **{**wanted, **changed})


def _edit_file(root: Path, proposal: Proposal, **changed: Any) -> None:
    path = root / "proposals" / f"{proposal.id}.json"
    atomic_write_json(path, {**load_json(path), **changed})


def test_a_change_is_sent_back_revised_accepted_and_regraded(root: Path) -> None:
    save_trial(root, "20261225T100000Z-aaa111", output="ok")
    suite = load_suite(root)
    grade_suite(suite)

    first = _propose(root, reason="Trials that never finish pass")
    assert [c.after for c in first.revisions[0].preview.changes] == ["fail"]
    assert _grader_file(root).read_text(encoding="utf-8") == GRADER

    proposals.send_back(suite, first.id, "Too strict")
    # Handed over once: a second agent does not act on it again.
    delivered = proposals.take_undelivered(suite)
    assert [(i, e.event, e.text) for i, e in delivered] == [(first.id, "sent_back", "Too strict")]
    assert proposals.take_undelivered(suite) == []

    second = _propose(root, LAXER, proposal_id=first.id)
    assert (second.id, second.state, len(second.revisions)) == (first.id, "open", 2)
    accepted = proposals.accept(suite, first.id, revision=2)
    assert accepted.state == "accepted"
    assert _grader_file(root).read_text(encoding="utf-8") == LAXER
    assert [entry.event for _, entry in proposals.take_undelivered(suite)] == ["accepted"]

    suite = load_suite(root)
    started = proposals.start_regrade(suite, first.id)
    assert started.verdicts_before == {"t1/default/20261225T100000Z-aaa111": "pass"}
    assert regrade_trials(suite, "default") == 1
    assert regrade_progress(suite, "default", started.verdicts_before).remaining == 0
    # Asked for again after the regrade, the first verdicts are still the ones from before.
    assert proposals.start_regrade(suite, first.id).verdicts_before == started.verdicts_before


def test_only_the_revision_the_person_read_is_accepted(root: Path) -> None:
    proposal = _propose(root)
    _propose(root, LAXER, proposal_id=proposal.id)
    with pytest.raises(ProposalConflictError, match="revision"):
        proposals.accept(load_suite(root), proposal.id, revision=1)
    assert _grader_file(root).read_text(encoding="utf-8") == GRADER


def test_accepting_never_overwrites_a_grader_edited_since(root: Path) -> None:
    proposal = _propose(root)
    edited = GRADER + "# a note of mine\n"
    _grader_file(root).write_text(edited, encoding="utf-8")
    suite = load_suite(root)
    assert proposals.outdated_files(suite, proposal) == ["graders/default.toml"]
    with pytest.raises(ProposalConflictError, match="changed"):
        proposals.accept(suite, proposal.id, revision=1)
    assert _grader_file(root).read_text(encoding="utf-8") == edited


@pytest.mark.parametrize(
    ("on_disk", "started", "state"),
    [
        (STRICTER, True, "accepted"),
        (GRADER, True, "open"),
        # The agent wrote the grader itself. No person accepted anything.
        (STRICTER, False, "open"),
    ],
    ids=["stopped_after_the_grader", "stopped_before_the_grader", "written_by_the_agent"],
)
def test_an_acceptance_that_stopped_halfway_is_settled_when_read(
    root: Path, on_disk: str, started: bool, state: str
) -> None:
    proposal = _propose(root)
    _edit_file(root, proposal, accept_started_at="2026-12-25T10:00:00Z" if started else None)
    _grader_file(root).write_text(on_disk, encoding="utf-8")
    suite = load_suite(root)
    assert proposals.read_proposal(suite, proposal.id).state == state
    assert [p.state for p in proposals.list_proposals(suite)[0]] == [state]
    assert proposals.add_comment(suite, proposal.id, "Next?", agent="codex 1").state == state


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        ({"new_text": GRADER}, "changes nothing"),
        ({"new_text": GRADER.replace('"default"', '"other"')}, "name"),
        ({"new_text": GRADER.replace('"output"', '"outputs"')}, "did you mean 'output'"),
        ({"new_text": "[[checks]\n"}, "TOML"),
        ({"new_text": 'name = "default"\n'}, "no checks"),
        ({"reason": "  "}, "reason"),
        ({"grader": "nope"}, "no grader"),
    ],
)
def test_a_change_no_one_could_accept_is_refused(
    root: Path, changed: dict[str, str], said: str
) -> None:
    with pytest.raises(ProposalRefusedError, match=said):
        _propose(root, **changed)
    assert proposals.list_proposals(load_suite(root)) == ([], [])


def test_a_change_to_a_grader_the_agent_has_not_reread_is_refused(root: Path) -> None:
    with pytest.raises(ProposalConflictError, match="Read it again"):
        _propose(root, base_sha256=proposals.grader_sha256(b"an older text"))


@pytest.mark.parametrize("path", ["../../evil.toml", "eval.toml", "/etc/evil.toml"])
def test_accepting_writes_only_to_a_grader_of_the_eval(root: Path, path: str) -> None:
    proposal = _propose(root)
    revision = proposal.revisions[0].model_dump()
    revision["files"][0]["path"] = path
    _edit_file(root, proposal, revisions=[revision])
    eval_toml = (root / "eval.toml").read_text(encoding="utf-8")
    with pytest.raises(ProposalConflictError, match="not a grader"):
        proposals.accept(load_suite(root), proposal.id, revision=1)
    assert (root / "eval.toml").read_text(encoding="utf-8") == eval_toml
    assert not (root.parent.parent / "evil.toml").exists()


def test_a_grader_keeps_its_windows_line_endings(root: Path) -> None:
    _grader_file(root).write_bytes(GRADER.replace("\n", "\r\n").encode())
    proposal = _propose(root, STRICTER)
    proposals.accept(load_suite(root), proposal.id, revision=1)
    assert _grader_file(root).read_bytes() == STRICTER.replace("\n", "\r\n").encode()


def test_an_answered_proposal_takes_comments_and_no_second_answer(root: Path) -> None:
    proposal = _propose(root)
    suite = load_suite(root)
    proposals.reject(suite, proposal.id, "Not a fault")
    with pytest.raises(ProposalConflictError, match="rejected"):
        proposals.accept(suite, proposal.id, revision=1)
    with pytest.raises(ProposalConflictError, match="rejected"):
        _propose(root, LAXER, proposal_id=proposal.id)
    after = proposals.add_comment(suite, proposal.id, "Understood", agent="codex 1")
    assert [(e.author, e.event) for e in after.thread] == [
        ("person", "rejected"),
        ("agent", "comment"),
    ]


def test_a_file_that_cannot_be_read_hides_no_other_proposal(root: Path) -> None:
    proposal = _propose(root)
    (root / "proposals" / "conflicted.json").write_text("<<<<<<< HEAD\n", encoding="utf-8")
    suite = load_suite(root)
    found, unreadable = proposals.list_proposals(suite)
    assert [p.id for p in found] == [proposal.id]
    assert len(unreadable) == 1 and "conflicted.json" in unreadable[0]
    for missing in ("nope", "../eval", ""):
        with pytest.raises(ProposalNotFoundError):
            proposals.read_proposal(suite, missing)


def _wait_for_the_other(root: Path, me: str) -> None:
    # Without it, one process is done before the other has started.
    (root / f"ready-{me}").touch()
    give_up_at = time.monotonic() + 30
    while len(list(root.glob("ready-*"))) < 2 and time.monotonic() < give_up_at:
        time.sleep(0.001)


def _comment_ten_times(root: Path, proposal_id: str) -> None:
    _wait_for_the_other(root, "comments")
    for number in range(10):
        proposals.add_comment(load_suite(root), proposal_id, f"comment {number}")


def _revise_ten_times(root: Path, proposal_id: str) -> None:
    _wait_for_the_other(root, "revisions")
    for number in range(10):
        _propose(root, f"{STRICTER}# {number}\n", proposal_id=proposal_id)


def test_two_processes_lose_nothing_of_each_other(root: Path) -> None:
    proposal = _propose(root)
    # spawn: what Windows and macOS do, and the test process has threads.
    with ProcessPoolExecutor(2, mp_context=multiprocessing.get_context("spawn")) as pool:
        for work in [
            pool.submit(_comment_ten_times, root, proposal.id),
            pool.submit(_revise_ten_times, root, proposal.id),
        ]:
            work.result(timeout=60)
    after = proposals.read_proposal(load_suite(root), proposal.id)
    assert (len(after.thread), len(after.revisions)) == (10, 11)
