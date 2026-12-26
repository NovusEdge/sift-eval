"""Proposals that name the canvas cards they answer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter
from small_eval import GRADER, make_eval
from test_mcp_server import CHANGE, Call, _with_agent
from test_proposal_routes import _get
from test_serve import _running_server

from sift_eval import agent_requests, proposals
from sift_eval.card_states import stages_of
from sift_eval.file_changes import FileChange
from sift_eval.picks import Pick
from sift_eval.proposal_preview import Preview
from sift_eval.proposals import (
    Proposal,
    ProposalConflictError,
    ProposalRefusedError,
    Revision,
)
from sift_eval.store import atomic_write_json, load_json, load_suite

STRICTER = GRADER + '\n[[checks]]\nname = "says_done"\ntype = "output"\ncontains = "done"\n'
LAXER = GRADER.replace('contains = "ok"', 'contains = "o"')
# What main computed for the revision below before cards existed.
DIGEST_BEFORE_CARDS = "5d60259b3bc7c67b264af22fd52e8dbc6fd3c4ffcfd287714025aae1d5ae00ad"


def card(card_id: str, title: str, text: str = "", kind: str = "check") -> dict[str, Any]:
    return {
        "id": card_id,
        "kind": kind,
        "title": title,
        "text": text,
        "x": 0,
        "y": 0,
        "pinned_to": None,
    }


def write_canvas(root: Path, *cards: dict[str, Any]) -> None:
    doc = {"version": 1, "cards": list(cards), "links": []}
    (root / "canvas.sift").write_text(json.dumps(doc), encoding="utf-8")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = make_eval(tmp_path / "orders")
    write_canvas(
        root, card("c-rate", "rate limit", "429 after 10 requests"), card("c-slow", "slow")
    )
    return root


def propose(root: Path, new_text: str = STRICTER, **changed: Any) -> Proposal:
    base = proposals.grader_sha256((root / "graders" / "default.toml").read_bytes())
    return proposals.propose_change(
        load_suite(root),
        grader="default",
        base_sha256=base,
        new_text=new_text,
        title="t",
        reason="r",
        agent="codex",
        **changed,
    )


def copies(proposal: Proposal) -> list[tuple[str, str, str]]:
    return [(c.id, c.title, c.text) for c in proposal.revisions[-1].cards]


def test_a_proposal_keeps_the_cards_words_as_they_were(root: Path) -> None:
    made = propose(root, cards=["c-rate"])
    write_canvas(root, card("c-rate", "edited later"), card("c-slow", "slow"))
    saved = proposals.read_proposal(load_suite(root), made.id)
    assert copies(saved) == [("c-rate", "rate limit", "429 after 10 requests")]


def test_a_revision_without_cards_keeps_them_and_an_empty_list_drops_them(root: Path) -> None:
    first = propose(root, cards=["c-rate", "c-slow"])
    kept = propose(root, LAXER, proposal_id=first.id)
    assert [c[0] for c in copies(kept)] == ["c-rate", "c-slow"]
    narrowed = propose(root, STRICTER, proposal_id=first.id, cards=["c-slow"])
    assert [c[0] for c in copies(narrowed)] == ["c-slow"]
    cleared = propose(root, LAXER, proposal_id=first.id, cards=[])
    assert copies(cleared) == []


def test_a_kept_card_that_was_deleted_since_stays_in_the_revision(root: Path) -> None:
    first = propose(root, cards=["c-rate"])
    write_canvas(root, card("c-slow", "slow"))
    revised = propose(root, LAXER, proposal_id=first.id)
    assert copies(revised) == [("c-rate", "rate limit", "429 after 10 requests")]


@pytest.mark.parametrize("canvas", ["present", "missing", "broken"])
def test_an_unknown_card_is_refused_by_name(root: Path, canvas: str) -> None:
    if canvas == "missing":
        (root / "canvas.sift").unlink()
    if canvas == "broken":
        (root / "canvas.sift").write_text("{", encoding="utf-8")
    with pytest.raises(ProposalRefusedError, match="c-gone") as refused:
        propose(root, cards=["c-rate", "c-gone"])
    # The agent has to learn that the file, not its id, is what is wrong.
    assert (f"canvas.sift is {canvas}" in str(refused.value)) == (canvas != "present")
    assert proposals.list_proposals(load_suite(root))[0] == []


def test_a_revision_without_cards_has_the_digest_it_had_before_cards_existed() -> None:
    # A saved tryout names its revision by digest; a new digest would drop every tryout.
    revision = Revision(
        created_at="2026-12-26T10:00:00Z",
        agent="codex",
        title="t",
        reason="r",
        files=[FileChange(path="graders/default.toml", base_text="a\n", new_text="b\n")],
        preview=Preview(),
    )
    assert revision.digest == DIGEST_BEFORE_CARDS


@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("propose_change", {"new_text": STRICTER, **CHANGE}),
        (
            "propose_hidden_tests",
            {
                "task": "t1",
                "files": [{"path": "test_x.py", "text": "x\n"}],
                "title": "t",
                "reason": "r",
            },
        ),
        (
            "propose_task",
            {
                "name": "t2",
                "prompt": "p",
                "workspace": "w",
                "reference_patch": "p",
                "title": "t",
                "reason": "r",
            },
        ),
    ],
)
def test_every_propose_tool_checks_its_cards(
    root: Path, tool: str, arguments: dict[str, Any]
) -> None:
    async def work(call: Call) -> None:
        refused, _ = await call(tool, cards=["c-gone"], **arguments)
        assert "holds no card c-gone" in refused

    _with_agent(root, work)


def test_the_tools_answer_shows_the_copied_cards(root: Path) -> None:
    async def work(call: Call) -> None:
        answer, _ = await call("propose_change", new_text=STRICTER, cards=["c-rate"], **CHANGE)
        assert answer["cards"] == [
            {"id": "c-rate", "title": "rate limit", "text": "429 after 10 requests"}
        ]

    _with_agent(root, work)


def ask_about(root: Path, *card_ids: str) -> str:
    picks = [
        {"kind": "canvas", "name": card_id, "title": f"Card: {card_id}", "text": "words"}
        for card_id in card_ids
    ]
    whole = {"kind": "canvas", "name": "canvas.sift", "title": "canvas 2 cards"}
    found = TypeAdapter(list[Pick]).validate_python([*picks, whole])
    return agent_requests.ask(load_suite(root), "Do these", picks=found).id


def test_closing_after_a_proposal_marks_only_the_unnamed_cards(root: Path) -> None:
    request_id = ask_about(root, "c-rate", "c-slow")
    suite = load_suite(root)
    agent_requests.propose_for(
        suite,
        request_id,
        agent="codex",
        propose=proposals.propose_change,
        grader="default",
        base_sha256=proposals.grader_sha256(GRADER.encode()),
        new_text=STRICTER,
        title="t",
        reason="r",
        cards=["c-rate"],
    )
    closed = agent_requests.decline(
        suite, request_id, "No tool can propose a config", agent="codex"
    )
    assert closed.state == "answered"
    assert closed.not_done is not None
    assert (closed.not_done.cards, closed.not_done.reason) == (
        ["c-slow"],
        "No tool can propose a config",
    )
    with pytest.raises(ProposalConflictError):
        agent_requests.decline(suite, request_id, "again", agent="codex")


def test_a_proposal_from_before_the_request_does_not_answer_its_cards(root: Path) -> None:
    made = propose(root, cards=["c-rate"])
    # Times have whole seconds, so the proposal is moved back to come before the request.
    path = root / "proposals" / f"{made.id}.json"
    saved = load_json(path)
    saved["revisions"][-1]["created_at"] = "2026-01-01T00:00:00Z"
    atomic_write_json(path, saved)
    request_id = ask_about(root, "c-rate")
    closed = agent_requests.decline(
        load_suite(root), request_id, "Already proposed", agent="codex"
    )
    assert closed.state == "declined"
    assert closed.not_done is not None and closed.not_done.cards == ["c-rate"]


def test_a_request_without_cards_closes_as_before(root: Path) -> None:
    request_id = agent_requests.ask(load_suite(root), "Is the grader right?").id
    closed = agent_requests.decline(load_suite(root), request_id, "It is", agent="codex")
    assert (closed.state, closed.not_done) == ("declined", None)
    saved = json.loads((root / "requests" / f"{request_id}.json").read_text(encoding="utf-8"))
    assert "not_done" not in saved


def test_close_request_tells_the_agent_which_cards_are_not_done(root: Path) -> None:
    request_id = ask_about(root, "c-slow")

    async def work(call: Call) -> None:
        answer, _ = await call("close_request", request_id=request_id, reason="Needs a config")
        assert answer["not_done"] == ["c-slow"]

    _with_agent(root, work)


def test_a_grader_change_names_the_checks_it_adds_or_changes(root: Path) -> None:
    changed = STRICTER.replace('contains = "ok"', 'contains = "okay"')
    revision = propose(root, changed).revisions[-1]
    assert stages_of(root, revision) == ["check says_ok", "check says_done"]


def test_the_proposal_list_carries_cards_stages_and_checks(root: Path) -> None:
    made = propose(root, cards=["c-rate"])
    with _running_server(root) as addr:
        status, listed = _get(addr, "/api/evals/orders/proposals")
        [entry] = listed["proposals"]
        assert status == 200
        assert entry["cards"] == [
            {"id": "c-rate", "title": "rate limit", "text": "429 after 10 requests"}
        ]
        assert entry["revised_at"] == made.revisions[-1].created_at
        assert entry["stages"] == ["check says_done"]
        assert (entry["nothing_done"], entry["reference"]) == (None, None)
        _, page = _get(addr, f"/api/evals/orders/proposals/{made.id}")
        assert page["revisions"][-1]["cards"] == entry["cards"]
