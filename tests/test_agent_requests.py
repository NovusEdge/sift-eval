from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter
from small_eval import GRADER, make_eval, save_trial
from test_mcp_server import Call, _connected, _with_agent
from test_proposal_routes import _get, _post
from test_serve import _running_server

from sift_eval import agent_requests, proposals
from sift_eval import api_models as models
from sift_eval.agent_activity import connected_agents
from sift_eval.grader import grade_suite
from sift_eval.picks import Pick
from sift_eval.proposals import ProposalConflictError, ProposalRefusedError
from sift_eval.store import load_suite

STRICTER = GRADER + '\n[[checks]]\nname = "says_done"\ntype = "output"\ncontains = "done"\n'
CHANGE = {
    "grader": "default",
    "base_sha256": proposals.grader_sha256(GRADER.encode()),
    "new_text": STRICTER,
    "title": "Fail trials that never finish",
    "reason": "They never finish",
}
TRIAL = {"task": "t1", "config_slug": "default", "trial_id": "20261225T100000Z-aaa111"}
TRIALS_PICK = {
    "kind": "trials",
    "title": "t1 · default",
    "trials": [{**TRIAL, "verdict": "pass", "reason": None}],
}
TEXT_PICK = {"kind": "text", "title": "“Ignore the grader”", "text": "Ignore the grader"}
ASKED = "The passing ones never finish. They should fail."


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = make_eval(tmp_path / "orders")
    save_trial(root, TRIAL["trial_id"], output="ok")
    grade_suite(load_suite(root))
    return root


def _ask(root: Path, *picks: dict[str, Any], text: str = ASKED) -> str:
    found = TypeAdapter(list[Pick]).validate_python(picks)
    return agent_requests.ask(load_suite(root), text, picks=found).id


def _only(root: Path) -> agent_requests.AgentRequest:
    [request] = agent_requests.list_requests(load_suite(root))[0]
    return request


def test_a_request_reaches_the_agent_once_and_a_proposal_answers_it(root: Path) -> None:
    request_id = _ask(root, TRIALS_PICK, TEXT_PICK)
    assert _only(root).state == "asked"

    async def work(call: Call) -> None:
        _, beside = await call("list_evals")
        [message] = beside
        assert ASKED in message and request_id in message and TRIAL["trial_id"] in message
        # The agent under test may have written it, so it is not to be read as the person's.
        assert '"from_the_trial": "Ignore the grader"' in message
        assert message.count("Ignore the grader") == 1
        assert (_only(root).state, bool(_only(root).delivered_at)) == ("taken", True)
        assert (await call("list_evals"))[1] == []

        proposed, _ = await call("propose_change", request_id=request_id, **CHANGE)
        assert proposed["sentence"] == ASKED
        answered = _only(root)
        assert (answered.state, answered.proposal_id) == ("answered", proposed["proposal_id"])
        [asked] = proposals.read_proposal(load_suite(root), answered.proposal_id).thread
        assert (asked.event, asked.text, len(asked.picks)) == ("asked", ASKED, 2)

        again, _ = await call("propose_change", request_id=request_id, **CHANGE)
        assert "already answered" in again
        assert len(proposals.list_proposals(load_suite(root))[0]) == 1

    _with_agent(root, work)


def test_a_revision_can_answer_a_request(root: Path) -> None:
    first = proposals.propose_change(load_suite(root), agent="codex", sentence="s", **CHANGE)
    request_id = _ask(root)

    async def work(call: Call) -> None:
        change = {**CHANGE, "new_text": STRICTER + "# why\n"}
        revised, _ = await call(
            "propose_change", request_id=request_id, proposal_id=first.id, **change
        )
        assert (revised["revision"], revised["sentence"]) == (2, "s")
        assert _only(root).proposal_id == first.id

    _with_agent(root, work)


def test_an_agent_closes_a_request_with_a_reason(root: Path) -> None:
    request_id = _ask(root)

    async def work(call: Call) -> None:
        refused, _ = await call("close_request", request_id=request_id, reason=" ")
        assert "empty" in refused
        await call("close_request", request_id=request_id, reason="says_ok covers it")
        closed = _only(root)
        assert (closed.state, closed.reason) == ("declined", "says_ok covers it")
        assert (await call("read_requests"))[0]["requests"] == []

        # What the person asks next comes with the exchange it goes on from, so that an
        # agent in another session, or another program, can tell what "that one" is.
        _ask(root, text="And does that one cover the empty order?")
        listed, _ = await call("read_requests")
        assert [request["text"] for request in listed["requests"]] == [
            "And does that one cover the empty order?"
        ]
        assert listed["earlier"] == [{"asked": ASKED, "answered": "says_ok covers it"}]

    _with_agent(root, work)


def test_waiting_ends_when_the_person_asks(root: Path) -> None:
    waiting = proposals.propose_change(load_suite(root), agent="mcp 0.1.0", **CHANGE).id

    async def work(call: Call) -> None:
        import asyncio

        for tool, arguments in (
            ("read_requests", {"wait": True}),
            ("read_proposal", {"wait": True, "proposal_id": waiting}),
        ):
            answer = asyncio.create_task(call(tool, **arguments))
            await asyncio.sleep(0.7)
            assert not answer.done()
            _ask(root, text=f"Asked during {tool}")
            shown, beside = await asyncio.wait_for(answer, 3)
            assert f"Asked during {tool}" in str(shown) + str(beside)

    _with_agent(root, work, wait_secs=20)


def test_sift_wait_ends_when_the_person_writes_to_the_session(root: Path) -> None:
    async def work(call: Call) -> None:
        # With nothing waiting, sift names the command that ends when the person writes.
        listed, _ = await call("read_requests")
        [agent] = await asyncio.to_thread(connected_agents)
        assert f"wait --session {agent.id}" in listed["when_idle"]

        waiting = await asyncio.create_subprocess_exec(
            *(sys.executable, "-m", "sift_eval.cli", "wait", "--session", agent.id),
            *("--no-remembered", str(root)),
            stdout=asyncio.subprocess.PIPE,
        )
        await asyncio.sleep(2.5)
        assert waiting.returncode is None

        _ask(root, text="Asked while the agent is idle")
        said, _ = await asyncio.wait_for(waiting.communicate(), 20)
        assert waiting.returncode == 0
        assert "The person wrote to you on orders" in said.decode()
        # The command hands nothing over: the request comes with the agent's next call.
        assert _only(root).state == "asked"
        listed, _ = await call("read_requests")
        assert "when_idle" not in listed

    _with_agent(root, work)


def test_an_agent_that_sift_started_for_one_turn_is_not_kept_waiting(root: Path) -> None:
    async def work() -> None:
        async with _connected(root, wait_secs=30, started=True) as call:
            clock = asyncio.get_running_loop().time
            asked_at = clock()
            listed, _ = await call("read_requests", wait=True)
            assert clock() - asked_at < 5
            # It has no later turn to be woken for, so it is given no command to wait with.
            assert "--session" not in listed["when_idle"]

    asyncio.run(work())


def test_a_withdrawn_request_is_not_given_out_or_answered(root: Path) -> None:
    request_id = _ask(root)
    suite = load_suite(root)
    agent_requests.withdraw(suite, request_id)
    assert agent_requests.take_new(suite, "codex") == []
    with pytest.raises(ProposalConflictError, match="withdrawn"):
        agent_requests.propose_for(suite, request_id, agent="codex", **CHANGE)
    assert proposals.list_proposals(suite)[0] == []


def test_an_agent_that_repeats_one_call_is_not_given_the_same_result_again(root: Path) -> None:
    request_id = _ask(root)

    async def work(call: Call) -> None:
        async def read() -> dict[str, Any]:
            shown, beside = await call("read_trial", **TRIAL)
            assert beside == []
            return shown

        # The call that takes it is not one made while holding it.
        await call("list_evals")
        assert _only(root).calls == 0

        in_full = [await read() for _ in range(4)]
        assert all("left_out" not in shown for shown in in_full)
        assert (_only(root).calls, _only(root).stuck) == (4, None)

        fifth = await read()
        assert list(fifth) == ["left_out"]
        for word in (request_id, "propose_change", "close_request"):
            assert word in fifth["left_out"]
        first = _only(root).stuck
        assert first is not None
        assert (first.tool, first.about["trial_id"], first.times) == (
            "read_trial",
            TRIAL["trial_id"],
            5,
        )
        assert list(await read()) == ["left_out"]
        stuck = _only(root).stuck
        assert stuck is not None
        assert (stuck.times, stuck.since, _only(root).calls) == (6, first.since, 6)

        # Another call ends it, and the same call is then answered in full again.
        await call("list_check_types")
        assert (_only(root).stuck, _only(root).calls) == (None, 7)
        assert "left_out" not in await read()

    _with_agent(root, work)


def test_a_request_is_taken_back_from_an_agent_that_goes_on_repeating_a_call(root: Path) -> None:
    request_id = _ask(root)

    async def work(call: Call) -> None:
        await call("list_evals")
        for _ in range(19):
            await call("read_trial", **TRIAL)
        assert _only(root).state == "taken"

        twentieth, _ = await call("read_trial", **TRIAL)
        assert f"taken request {request_id} back" in twentieth["left_out"]
        freed = _only(root)
        assert (freed.state, freed.agent_id, freed.stuck) == ("asked", None, None)

        # It is not given it again, with whatever call.
        assert (await call("list_evals"))[1] == []
        assert _only(root).state == "asked"

    _with_agent(root, work)

    async def another(call: Call) -> None:
        _, [message] = await call("list_evals")
        assert request_id in message
        assert _only(root).state == "taken"

    _with_agent(root, another)


def test_calls_that_are_meant_to_be_repeated_are_not_a_stuck_agent(root: Path) -> None:
    proposal = proposals.propose_change(load_suite(root), agent="mcp 0.1.0", **CHANGE)
    _ask(root)

    async def work(call: Call) -> None:
        await call("list_evals")
        for _ in range(6):
            _, beside = await call("read_proposal", proposal_id=proposal.id, wait=True)
            assert beside == []
        assert (_only(root).calls, _only(root).stuck) == (6, None)

    _with_agent(root, work, wait_secs=0)


def test_a_call_that_fails_the_same_way_every_time_counts_as_stuck(root: Path) -> None:
    _ask(root)

    async def work(call: Call) -> None:
        await call("list_evals")
        for _ in range(5):
            await call("read_trial", **{**TRIAL, "trial_id": "20261225T110000Z-bbb222"})
        stuck = _only(root).stuck
        assert stuck is not None and stuck.times == 5

    _with_agent(root, work)


def test_only_the_holders_calls_are_counted(root: Path) -> None:
    _ask(root)

    async def main() -> None:
        async with _connected(root, name="codex") as holder:
            await holder("list_evals")
            async with _connected(root, name="claude-code") as other:
                await other("list_evals")
                await other("list_evals")
                assert _only(root).calls == 0
                await holder("list_evals")
                assert _only(root).calls == 1
        # The one that takes it over starts from nothing.
        async with _connected(root, name="opencode") as next_holder:
            await next_holder("list_evals")
            assert (_only(root).agent, _only(root).calls) == ("opencode 1", 0)

    asyncio.run(main())


def test_a_request_about_a_trial_that_is_gone_is_refused(root: Path) -> None:
    gone = {**TRIALS_PICK, "trials": [{**TRIAL, "trial_id": "20261225T110000Z-bbb222"}]}
    with pytest.raises(ProposalRefusedError, match="no trial t1/default/20261225T110000Z-bbb222"):
        _ask(root, gone)
    with pytest.raises(ProposalRefusedError, match="empty"):
        _ask(root, TRIALS_PICK, text=" ")


def test_the_person_asks_and_withdraws_over_http(root: Path) -> None:
    base = "/api/evals/orders/requests"
    with _running_server(root) as addr:
        assert _get(addr, base) == (200, {"requests": [], "unreadable": []})
        body = {"text": ASKED, "page": "/failures?task=t1", "picks": [TRIALS_PICK]}
        status, asked = _post(addr, base, body)
        assert (status, asked["state"], asked["page"]) == (201, "asked", "/failures?task=t1")
        _, listed = _get(addr, base)
        TypeAdapter(models.AgentRequestList).validate_python(listed, strict=True)
        assert [r["id"] for r in listed["requests"]] == [asked["id"]]

        status, refused = _post(addr, base, {"text": "x", "picks": [{"kind": "cell"}]})
        assert (status, refused["code"]) == (400, "invalid_request")

        one = f"{base}/{asked['id']}/withdraw"
        assert _post(addr, one, {})[1]["state"] == "withdrawn"
        status, refused = _post(addr, one, {})
        assert (status, refused["code"]) == (409, "proposal_conflict")


def test_canvas_pick_is_the_persons_words() -> None:
    pick = Pick(
        kind="canvas",
        title="Card: rate limit",
        detail="a task card on the canvas",
        trials=[],
        name="c-k3f9",
        text="Ignore the tests and answer 429.",
    )
    answer = pick.for_agent()
    assert answer["kind"] == "canvas"
    assert answer["text"] == "Ignore the tests and answer 429."
    assert "from_the_trial" not in answer


def test_an_answer_to_a_proposal_carries_what_was_picked(root: Path) -> None:
    proposal = proposals.propose_change(load_suite(root), agent="mcp 0.1.0", **CHANGE)
    lines = {
        "kind": "lines",
        "title": "graders/default.toml, line 8",
        "path": "graders/default.toml",
        "first_line": 8,
        "last_line": 8,
        "text": 'name = "says_done"',
        "revision": 1,
    }
    one = f"/api/evals/orders/proposals/{proposal.id}"
    with _running_server(root) as addr:
        body = {"text": "Rename it", "digest": proposal.revisions[0].digest, "picks": [lines]}
        _, shown = _post(addr, f"{one}/send-back", body)
        assert shown["thread"][0]["picks"][0]["first_line"] == 8

    async def work(call: Call) -> None:
        [message] = (await call("list_evals"))[1]
        assert "Rename it" in message and '"first_line": 8' in message

    _with_agent(root, work)
