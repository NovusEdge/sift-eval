"""Proposals that change intent.md together with the grader that enforces it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from small_eval import GRADER, make_eval, save_trial
from test_decision_model import _start_stub_server
from test_intent import _judge

from sift_eval import file_changes, proposals
from sift_eval.check_tryout import try_rest
from sift_eval.grader import grade_suite
from sift_eval.proposals import Proposal, ProposalConflictError, ProposalRefusedError
from sift_eval.store import atomic_write_json, load_json, load_suite

STRICTER = GRADER + '\n[[checks]]\nname = "says_done"\ntype = "output"\ncontains = "done"\n'
INTENT = "# Intent\n\nThe answer says ok.\n"
MORE = INTENT + "It says when it is done.\n"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = make_eval(tmp_path / "orders")
    (folder / "intent.md").write_text(INTENT, encoding="utf-8", newline="\n")
    return folder


def _texts(root: Path) -> tuple[str, str | None]:
    intent = root / "intent.md"
    held = intent.read_text(encoding="utf-8") if intent.exists() else None
    return (root / "graders" / "default.toml").read_text(encoding="utf-8"), held


def _propose(
    root: Path, new_intent: str | None = MORE, new_text: str = STRICTER, **changed: Any
) -> Proposal:
    intent = root / "intent.md"
    read = proposals.grader_sha256(intent.read_bytes()) if intent.exists() else None
    wanted = {
        "grader": "default",
        "base_sha256": proposals.grader_sha256((root / "graders" / "default.toml").read_bytes()),
        "title": "t",
        "reason": "r",
        "agent": "codex 1",
        "base_intent_sha256": read,
    }
    return proposals.propose_change(
        load_suite(root), new_text=new_text, new_intent=new_intent, **{**wanted, **changed}
    )


def _accept(root: Path, proposal: Proposal) -> Proposal:
    digest = proposal.revisions[-1].digest
    return proposals.accept(load_suite(root), proposal.id, digest=digest)


@pytest.mark.parametrize("had_one", [True, False])
def test_both_files_are_accepted_together(root: Path, had_one: bool) -> None:
    if not had_one:
        (root / "intent.md").unlink()
    proposal = _propose(root)
    assert _texts(root) == (GRADER, INTENT if had_one else None)
    assert _accept(root, proposal).state == "accepted"
    assert _texts(root) == (STRICTER, MORE)


def test_an_intent_that_changed_since_is_not_overwritten(root: Path) -> None:
    proposal = _propose(root)
    (root / "intent.md").write_text("The person's new text\n", encoding="utf-8")
    assert proposals.outdated_files(load_suite(root), proposal) == ["intent.md"]
    with pytest.raises(ProposalConflictError, match=r"intent\.md changed"):
        _accept(root, proposal)
    assert _texts(root) == (GRADER, "The person's new text\n")


@pytest.mark.parametrize("had_one", [True, False])
@pytest.mark.parametrize("written", ["grader", "intent"])
def test_an_acceptance_that_wrote_one_file_is_undone(
    root: Path, had_one: bool, written: str
) -> None:
    if not had_one:
        (root / "intent.md").unlink()
    before = _texts(root)
    proposal = _propose(root)
    path = root / "proposals" / f"{proposal.id}.json"
    started = {"started_at": "2026-12-26T10:00:00Z", "text": ""}
    atomic_write_json(path, {**load_json(path), "acceptance": started})
    if written == "grader":
        (root / "graders" / "default.toml").write_text(STRICTER, encoding="utf-8", newline="\n")
    else:
        (root / "intent.md").write_text(MORE, encoding="utf-8", newline="\n")

    assert proposals.read_proposal(load_suite(root), proposal.id).state == "open"
    assert _texts(root) == before
    assert _accept(root, proposal).state == "accepted"


def test_a_write_that_fails_leaves_neither_file_changed(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    proposal = _propose(root)
    write = file_changes.atomic_write_bytes

    def refuses_the_intent(path: Path, payload: bytes) -> None:
        if path.name == "intent.md":
            raise OSError("Read-only file")
        write(path, payload)

    monkeypatch.setattr(file_changes, "atomic_write_bytes", refuses_the_intent)
    with pytest.raises(OSError, match="Read-only"):
        _accept(root, proposal)
    assert _texts(root) == (GRADER, INTENT)


def test_a_revision_keeps_the_intent_until_it_is_taken_out(root: Path) -> None:
    first = _propose(root)
    second = _propose(root, None, STRICTER + "# why\n", proposal_id=first.id)
    assert [change.path for change in second.revisions[-1].files] == [
        "graders/default.toml",
        "intent.md",
    ]
    third = _propose(root, INTENT, proposal_id=first.id)
    assert [change.path for change in third.revisions[-1].files] == ["graders/default.toml"]


@pytest.mark.parametrize(
    ("new_intent", "said"),
    [(MORE + "\n## t2\n\nMore.\n", "names no task"), (" \n", "empty")],
)
def test_an_intent_that_would_not_work_is_refused(root: Path, new_intent: str, said: str) -> None:
    with pytest.raises(ProposalRefusedError, match=said):
        _propose(root, new_intent)


def test_a_fault_the_intent_had_before_is_no_reason_to_refuse(root: Path) -> None:
    faulty = "## notes\n\nFor nobody.\n"
    (root / "intent.md").write_text(faulty, encoding="utf-8", newline="\n")
    assert _propose(root, "A line above.\n\n" + faulty).state == "open"


def test_a_judge_is_tried_with_the_proposed_intent(root: Path) -> None:
    srv, received = _start_stub_server(
        lambda *_: (200, {"answers": {"q": {"type": "noul", "noul": 0.9}}})
    )
    try:
        judge = _judge(f"http://127.0.0.1:{srv.server_address[1]}/v1/systemone")
        (root / "graders" / "default.toml").write_text(judge, encoding="utf-8", newline="\n")
        save_trial(root, "20261226T100000Z-aaa111")
        grade_suite(load_suite(root))
        # The judge's own settings stay. What it is shown does not.
        proposal = _propose(root, new_text=judge + "# why\n")
        assert list(proposal.revisions[0].evidence.not_run) == ["judge"]
        assert proposal.revisions[0].preview.not_possible is not None

        suite = load_suite(root)
        proposals.allow_tryout(suite, proposal.id, digest=proposal.revisions[0].digest)
        assert try_rest(suite, proposal.id) == 1
    finally:
        srv.shutdown()
        srv.server_close()
    before, tried = (call["body"]["state"] for call in received)
    assert ("when it is done" in before, "when it is done" in tried) == (False, True)
