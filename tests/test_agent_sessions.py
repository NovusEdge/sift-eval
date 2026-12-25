"""Several agents connected to one eval: who is given what the person wrote."""

# The `root` fixture is that of test_agent_requests, and pytest passes it by name.
# ruff: noqa: F401, F811

from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

import pytest
from test_agent_requests import CHANGE, _ask, _only, root
from test_mcp_server import _connected, _with_agent
from test_proposal_routes import _get, _post
from test_serve import _running_server

from sift_eval import agent_requests, proposals
from sift_eval.agent_activity import activity_folder, connected_agents
from sift_eval.store import atomic_write_json, load_json, load_suite

REVISED = {**CHANGE, "new_text": CHANGE["new_text"] + "# why\n"}


def _session(name: str) -> str:
    [found] = [agent.id for agent in connected_agents() if agent.client == name]
    return found


def _propose(root: Path, agent_id: str | None = None) -> proposals.Proposal:
    return proposals.propose_change(
        load_suite(root), agent="someone 1", agent_id=agent_id, **CHANGE
    )


def test_a_request_is_held_until_the_session_that_has_it_leaves(root: Path) -> None:
    async def main() -> None:
        async with _connected(root, name="codex") as second:
            async with _connected(root, name="claude-code") as first:
                await second("list_check_types")
                request_id = _ask(root)
                assert request_id in (await first("list_evals"))[1][0]
                assert _only(root).agent_id == _session("claude-code")
                assert (await second("list_evals"))[1] == []

                listed, _ = await second("read_requests")
                assert [r["yours"] for r in listed["requests"]] == [False]
                listed, _ = await first("read_requests")
                assert [r["yours"] for r in listed["requests"]] == [True]
                for tool, arguments in (
                    ("close_request", {"reason": "No"}),
                    ("propose_change", CHANGE),
                ):
                    refused, _ = await second(tool, request_id=request_id, **arguments)
                    assert "claude-code" in refused
                assert _only(root).state == "taken"
                assert proposals.list_proposals(load_suite(root))[0] == []

            [message] = (await second("list_evals"))[1]
            assert request_id in message
            assert _only(root).agent_id == _session("codex")

    asyncio.run(main())


def test_an_addressed_message_waits_for_its_session(root: Path) -> None:
    proposal = _propose(root)

    async def main() -> None:
        async with _connected(root, name="claude-code", wait_secs=1) as other:
            async with _connected(root, name="codex") as addressed:
                await other("list_check_types")
                await addressed("list_check_types")
                suite, to = load_suite(root), _session("codex")
                agent_requests.ask(suite, "Only for one", to=to)
                digest = proposal.revisions[0].digest
                proposals.send_back(suite, proposal.id, "Also this", digest=digest, to=to)

                assert (await other("list_evals"))[1] == []
                # Nothing is returned early for what another session is given.
                loop = asyncio.get_running_loop()
                for tool, arguments in (
                    ("read_requests", {}),
                    ("read_proposal", {"proposal_id": proposal.id}),
                ):
                    started = loop.time()
                    shown, beside = await other(tool, wait=True, **arguments)
                    assert loop.time() - started >= 1
                    assert beside == [] and shown.get("answered", False) is False

            # It left before it asked for anything.
            beside = (await other("list_evals"))[1]
            assert len(beside) == 2 and "Also this" in beside[0] and "Only for one" in beside[1]

    asyncio.run(main())


@pytest.mark.parametrize("then", ["nothing", "reply", "revision", "resolved", "rejected"])
def test_a_comment_is_given_again_when_its_session_left_without_dealing_with_it(
    root: Path, then: str
) -> None:
    proposal = _propose(root)
    suite = load_suite(root)

    async def main() -> None:
        async with _connected(root, name="codex") as next_one:
            async with _connected(root, name="claude-code") as first:
                proposals.add_comment(suite, proposal.id, "Why?")
                assert "Why?" in (await first("list_evals"))[1][0]
                assert (await next_one("list_evals"))[1] == []
                if then == "reply":
                    await first("reply_to_proposal", proposal_id=proposal.id, text="Because")
                elif then == "revision":
                    await first("propose_change", proposal_id=proposal.id, **REVISED)
                elif then == "resolved":
                    proposals.resolve_comment(suite, proposal.id, 1)
                elif then == "rejected":
                    digest = proposal.revisions[0].digest
                    proposals.reject(suite, proposal.id, digest=digest)
                    # Said once: who has it is told, and nobody after that.
                    assert len((await first("list_evals"))[1]) == 1
            beside = (await next_one("list_evals"))[1]
            assert [("Why?" in text) for text in beside] == ([True] if then == "nothing" else [])
            assert (await next_one("list_evals"))[1] == []

    asyncio.run(main())


def test_a_comment_goes_to_the_session_that_sent_the_last_revision(root: Path) -> None:
    async def main() -> None:
        # Two sessions of one program have one name.
        async with _connected(root, name="claude-code") as other:
            await other("list_check_types")
            first_id = _session("claude-code")
            async with _connected(root, name="claude-code") as maker:
                made, _ = await maker("propose_change", **CHANGE)
                proposals.add_comment(load_suite(root), made["proposal_id"], "Why?")
                assert (await other("list_evals"))[1] == []
                assert "Why?" in (await maker("list_evals"))[1][0]
                with _running_server(root) as addr:
                    path = f"/api/evals/orders/proposals/{made['proposal_id']}"
                    [revision] = (await asyncio.to_thread(_get, addr, path))[1]["revisions"]
                    assert revision["agent_id"] not in (None, first_id)
                [entry] = proposals.read_proposal(load_suite(root), made["proposal_id"]).thread
                assert entry.delivered_to is not None and entry.delivered_to.id != first_id

    asyncio.run(main())


def test_the_person_addresses_a_message_over_http(root: Path) -> None:
    proposal = _propose(root)

    async def main() -> None:
        async with _connected(root, name="codex") as call:
            await call("list_check_types")
            to = _session("codex")
            await asyncio.to_thread(over_http, to)

    def over_http(to: str) -> None:
        base = "/api/evals/orders"
        one = f"{base}/proposals/{proposal.id}"
        digest = proposal.revisions[0].digest
        posts = (
            (f"{base}/requests", {"text": "x"}),
            (f"{one}/comment", {"text": "x"}),
            (f"{one}/send-back", {"text": "x", "digest": digest}),
        )
        with _running_server(root) as addr:
            for path, body in posts:
                for wrong in ("", 3, None):
                    status, refused = _post(addr, path, {**body, "to": wrong})
                    assert (status, refused["code"]) == (400, "invalid_request")
            assert _post(addr, posts[0][0], {"text": "x", "to": to})[1]["to"] == {
                "id": to,
                "client": "codex",
            }
            # Gone by now, so anyone can take it.
            assert _post(addr, posts[0][0], {"text": "y", "to": "gone"})[1]["to"] is None
            _post(addr, posts[1][0], {"text": "x", "to": to})
            _post(addr, posts[2][0], {**posts[2][1], "to": to})
            thread = _get(addr, one)[1]["thread"]
            assert [entry["to"]["id"] for entry in thread] == [to, to]

    asyncio.run(main())


def test_files_from_before_sessions_keep_what_they_meant(root: Path) -> None:
    proposal = _propose(root)
    request_id = _ask(root)
    path = root / "requests" / f"{request_id}.json"
    old = load_json(path)
    del old["agent_id"], old["to"]
    atomic_write_json(path, {**old, "state": "taken", "agent": "codex 1"})

    async def work(call) -> None:
        assert (await call("list_evals"))[1] == []
        listed, _ = await call("read_requests")
        assert [(r["given_to"], r["yours"]) for r in listed["requests"]] == [("codex 1", True)]

    _with_agent(root, work)

    # An answer and a permission to try name the digest, so the session is no part of it.
    [revision] = proposal.revisions
    sent_by_a_session = revision.model_copy(update={"agent_id": "1-a"})
    assert sent_by_a_session.digest == revision.digest


@pytest.mark.parametrize("given_with", ["reply", "revision", "reopened"])
def test_a_comment_given_after_the_agents_last_word_goes_to_the_next(
    root: Path, given_with: str
) -> None:
    proposal = _propose(root)
    suite = load_suite(root)

    async def main() -> None:
        async with _connected(root, name="codex") as next_one:
            async with _connected(root, name="claude-code") as first:
                proposals.add_comment(suite, proposal.id, "Why?")
                # Each call was made without the comment, which comes beside its result.
                if given_with == "reply":
                    _, beside = await first(
                        "reply_to_proposal", proposal_id=proposal.id, text="Of before"
                    )
                elif given_with == "revision":
                    _, beside = await first("propose_change", proposal_id=proposal.id, **REVISED)
                else:
                    await first("list_evals")
                    await first(
                        "reply_to_proposal",
                        proposal_id=proposal.id,
                        text="Did it",
                        resolves=[{"comment": 1, "note": "Done"}],
                    )
                    proposals.reopen_comment(suite, proposal.id, 1)
                    _, beside = await first("list_evals")
                assert "Why?" in beside[0]
            assert ["Why?" in text for text in (await next_one("list_evals"))[1]] == [True]

    asyncio.run(main())


def test_a_sleep_of_the_machine_takes_nothing_from_a_connected_session(root: Path) -> None:
    async def main() -> None:
        async with _connected(root, name="codex", wait_secs=2) as waiting:
            async with _connected(root, name="claude-code") as holder:
                held = _ask(root)
                assert len((await holder("list_evals"))[1]) == 1
                agent_requests.ask(load_suite(root), "Only for one", to=_session("claude-code"))
                await waiting("list_check_types")
                call = asyncio.create_task(waiting("read_requests", wait=True))
                await asyncio.sleep(0.5)
                before_the_sleep = time.time() - 600
                for file in activity_folder().glob("*.json"):
                    os.utime(file, (before_the_sleep, before_the_sleep))
                listed, beside = await call
                assert beside == []
                assert [r["yours"] for r in listed["requests"]] == [False, False]
                assert "Only for one" in (await holder("list_evals"))[1][0]
            # Both, in either order: ids made in the same second sort at random.
            beside = (await waiting("list_evals"))[1]
            assert len(beside) == 2 and held in "".join(beside)

    asyncio.run(main())


def test_sessions_that_cannot_see_each_other_are_given_a_message_once(root: Path) -> None:
    # As when each runs in a container of its own, or the cache folder is read-only.
    cache = activity_folder().parent
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text("A file, so that no folder can be made here", encoding="utf-8")
    proposal = _propose(root)

    async def main() -> None:
        async with _connected(root, name="codex") as one, _connected(root, name="x") as two:
            _ask(root)
            proposals.add_comment(load_suite(root), proposal.id, "Why?")
            given = [len((await call("list_evals"))[1]) for call in (one, two, one, two)]
            assert given == [2, 0, 0, 0]

    asyncio.run(main())


def test_a_session_does_not_resolve_a_comment_that_is_for_another(root: Path) -> None:
    async def main() -> None:
        async with _connected(root, name="codex") as maker:
            async with _connected(root, name="claude-code") as addressed:
                await addressed("list_check_types")
                made, _ = await maker("propose_change", **CHANGE)
                suite, proposal_id = load_suite(root), made["proposal_id"]
                proposals.add_comment(suite, proposal_id, "One", to=_session("claude-code"))
                shown, _ = await maker("read_proposal", proposal_id=proposal_id)
                assert shown["open_comments"] == []
                assert shown["thread"][0]["yours"] is False

                dealt = {
                    "proposal_id": proposal_id,
                    "resolves": [{"comment": 1, "note": "Done"}],
                }
                for tool, arguments in (
                    ("reply_to_proposal", {"text": "Did it"}),
                    ("propose_change", REVISED),
                ):
                    refused, _ = await maker(tool, **dealt, **arguments)
                    assert "claude-code" in refused
                saved = proposals.read_proposal(suite, proposal_id)
                assert (len(saved.revisions), len(saved.thread)) == (1, 1)

                assert "One" in (await addressed("list_evals"))[1][0]
                shown, _ = await addressed("reply_to_proposal", text="Did it", **dealt)
                assert shown["thread"][0]["resolved"]["note"] == "Done"

    asyncio.run(main())


def test_a_comment_to_another_session_does_not_hide_a_send_back(root: Path) -> None:
    async def main() -> None:
        async with _connected(root, name="claude-code", wait_secs=1) as maker:
            async with _connected(root, name="codex") as other:
                await other("list_check_types")
                made, _ = await maker("propose_change", **CHANGE)
                suite, proposal_id = load_suite(root), made["proposal_id"]
                digest = proposals.read_proposal(suite, proposal_id).revisions[0].digest
                proposals.send_back(suite, proposal_id, "Also this", digest=digest)
                await maker("read_proposal", proposal_id=proposal_id, wait=True)
                proposals.add_comment(suite, proposal_id, "One", to=_session("codex"))
                shown, _ = await maker("read_proposal", proposal_id=proposal_id, wait=True)
                assert shown["answered"] is True

    asyncio.run(main())
