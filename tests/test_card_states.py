"""A canvas card's state, from the proposals that name it and the requests that held it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from small_eval import GRADER, make_eval
from test_mcp_server import Call, _with_agent
from test_proposal_cards import LAXER, card, propose, write_canvas

from sift_eval import agent_requests, proposals
from sift_eval.card_states import CardState, Closing, Naming, card_state
from sift_eval.picks import Pick
from sift_eval.store import load_suite

CASES = (
    Path(__file__).parents[1]
    / "ui"
    / "src"
    / "screens"
    / "eval"
    / "canvas"
    / "cardStateCases.json"
)


def _server_cases() -> list[dict[str, Any]]:
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    return [case for case in cases if "brought_back" not in case]


@pytest.mark.parametrize("case", _server_cases(), ids=lambda case: case["name"])
def test_a_cards_state_follows_its_latest_event(case: dict[str, Any]) -> None:
    namings = [
        Naming(p["id"], p["state"], p["revised_at"], frozenset(p["cards"]))
        for p in case["proposals"]
    ]
    closings = [Closing(c["at"], frozenset(c["cards"])) for c in case["closings"]]
    wanted = case["expect"]
    assert card_state(case["card"], namings, closings) == CardState(
        wanted["state"], wanted["proposal"]
    )


def test_read_eval_gives_each_card_its_state(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    write_canvas(
        root, card("c-rate", "rate limit"), card("c-slow", "slow"), card("c-cfg", "config")
    )
    made = propose(root, cards=["c-rate"])
    proposals.accept(load_suite(root), made.id, digest=made.revisions[-1].digest)
    # Only the latest revision says which cards a proposal answers.
    dropped = propose(root, LAXER, cards=["c-slow"])
    propose(root, GRADER, proposal_id=dropped.id, cards=[])
    suite = load_suite(root)
    pick = Pick(kind="canvas", name="c-cfg", title="Card: config", text="add a config")
    asked = agent_requests.ask(suite, "add a config", picks=[pick])

    async def work(call: Call) -> None:
        await call("close_request", request_id=asked.id, reason="no tool makes a config")
        shown, _ = await call("read_eval")
        states = {c["id"]: (c["state"], c["proposal"]) for c in shown["canvas"]["cards"]}
        assert states == {
            "c-rate": ("folded", made.id),
            "c-slow": ("rough", None),
            "c-cfg": ("not_done", None),
        }
        assert shown["canvas_error"] is None

    _with_agent(root, work)


def test_read_eval_says_why_a_broken_canvas_is_null(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    (root / "canvas.sift").write_text('{"version": 2}', encoding="utf-8")

    async def work(call: Call) -> None:
        shown, _ = await call("read_eval")
        assert shown["canvas"] is None
        assert "version must be 1" in shown["canvas_error"]

    _with_agent(root, work)
