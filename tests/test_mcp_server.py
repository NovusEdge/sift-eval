from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client
from mcp.types import Implementation
from small_eval import GRADER, accept_change, make_eval, save_trial

from sift_eval import proposals
from sift_eval.agent_activity import connected_agents
from sift_eval.check_answers import Answer
from sift_eval.grader import grade_suite
from sift_eval.mcp_server import create_mcp_server
from sift_eval.store import atomic_write_json, load_json, load_suite

STRICTER = GRADER + '\n[[checks]]\nname = "says_done"\ntype = "output"\ncontains = "done"\n'
SLOW = (
    '\n[[checks]]\nname = "slow"\ntype = "command"\nneeds_workspace = false\n'
    "cmd = '''python -c \"import time; time.sleep(0.4)\"'''\n"
)
# Port 9 answers nobody, so a judge that is asked by mistake ends in an error at once.
JUDGED = (
    '\n[[checks]]\nname = "judge"\ntype = "decision_model"\nprovider = "system_one"\n'
    'endpoint = "http://127.0.0.1:9/"\nmodel = "m"\napi_key_env = "ORDERS_JUDGE_KEY"\n'
    '[[checks.questions]]\nkey = "done"\ntype = "boolean"\ntext = "Done?"\nexpected = true\n'
)
CHANGE = {
    "grader": "default",
    "base_sha256": proposals.grader_sha256(GRADER.encode()),
    "title": "t",
    "reason": "r",
}
TRIAL = {"task": "t1", "config_slug": "default", "trial_id": "20261225T100000Z-aaa111"}

Call = Callable[..., Awaitable[tuple[Any, list[str]]]]


@asynccontextmanager
async def _connected(
    path: Path, *, wait_secs: float = 5, name: str | None = None, started: bool = False
) -> AsyncIterator[Call]:
    """A connected agent. A call gives the answer and the comments beside it."""
    server = create_mcp_server([path], wait_secs=wait_secs, started=started)
    client_info = Implementation(name=name, version="1") if name else None
    async with Client(server, client_info=client_info) as client:

        async def call(tool: str, **arguments: Any) -> tuple[Any, list[str]]:
            result = await client.call_tool(tool, arguments, raise_on_error=False)
            texts = [part.text for part in result.content]
            # Some clients show the model nothing else when there is a structured part.
            assert result.structured_content is None
            return texts[0] if result.is_error else json.loads(texts[0]), texts[1:]

        yield call


def _with_agent(
    path: Path, work: Callable[[Call], Awaitable[None]], *, wait_secs: float = 5
) -> None:
    """Run `work` as a connected agent."""

    async def main() -> None:
        async with _connected(path, wait_secs=wait_secs) as call:
            await work(call)

    asyncio.run(main())


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = make_eval(tmp_path / "evals" / "orders")
    save_trial(root, TRIAL["trial_id"], output="ok")
    save_trial(root, "20261225T110000Z-bbb222", output="no")
    grade_suite(load_suite(root))
    return root


def test_read_eval_returns_the_canvas(root: Path) -> None:
    document = {
        "version": 1,
        "cards": [
            {
                "id": "c-1",
                "kind": "task",
                "title": "rate limit",
                "text": "429 after 10",
                "x": 0,
                "y": 0,
                "pinned_to": None,
            }
        ],
        "links": [],
    }

    async def work(call: Call) -> None:
        assert (await call("read_eval"))[0]["canvas"] is None
        (root / "canvas.sift").write_text(json.dumps(document), encoding="utf-8")
        rough = {**document["cards"][0], "state": "rough", "proposal": None}
        assert (await call("read_eval"))[0]["canvas"] == {**document, "cards": [rough]}

    _with_agent(root, work)


def test_an_agent_proposes_is_answered_revises_and_regrades(root: Path) -> None:
    async def work(call: Call) -> None:
        shown, _ = await call("read_eval")
        [grader] = shown["graders"]
        assert grader["text"] == GRADER
        wanted = {
            "grader": "default",
            "base_sha256": grader["sha256"],
            "title": "Fail trials that never finish",
            "reason": "No end",
        }
        proposed, _ = await call("propose_change", new_text=STRICTER, **wanted)
        assert proposed["title"] == "Fail trials that never finish"
        assert proposed["preview"]["verdicts"] == {"pass -> fail": 1}
        proposal_id = proposed["proposal_id"]

        refused, _ = await call("regrade", proposal_id=proposal_id)
        assert "accepted" in refused

        # The person answers while the agent does something else.
        suite = load_suite(root)
        read = proposals.read_proposal(suite, proposal_id).revisions[-1]
        proposals.send_back(suite, proposal_id, "Say why", digest=read.digest)
        _, beside = await call("list_evals")
        assert len(beside) == 1 and "Say why" in beside[0] and proposal_id in beside[0]
        assert (await call("list_evals"))[1] == []

        wanted["reason"] = "A trial that never says done did not finish"
        revised, _ = await call(
            "propose_change", new_text=STRICTER, proposal_id=proposal_id, **wanted
        )
        assert (revised["revision"], revised["state"]) == (2, "open")
        read = proposals.read_proposal(suite, proposal_id).revisions[-1]
        proposals.accept(suite, proposal_id, digest=read.digest)
        regraded, _ = await call("regrade", proposal_id=proposal_id)
        assert regraded["remaining"] == 0
        assert [(c["before"], c["after"]) for c in regraded["changes"]] == [("pass", "fail")]

    _with_agent(root, work)


def test_waiting_for_an_answer_ends_when_the_person_answers(root: Path) -> None:
    proposal = proposals.propose_change(
        load_suite(root),
        grader="default",
        base_sha256=proposals.grader_sha256(GRADER.encode()),
        new_text=STRICTER,
        title="t",
        reason="r",
        agent="codex",
    )

    async def work(call: Call) -> None:
        waiting = asyncio.create_task(call("read_proposal", proposal_id=proposal.id, wait=True))
        await asyncio.sleep(0.3)
        assert not waiting.done()
        # Other calls are answered meanwhile.
        await call("list_evals")
        assert not waiting.done()
        await asyncio.to_thread(
            proposals.add_comment, load_suite(root), proposal.id, "Which trial shows it?"
        )
        started = time.monotonic()
        answer, beside = await waiting
        assert time.monotonic() - started < 3
        assert (answer["state"], answer["answered"]) == ("open", True)
        assert "Which trial shows it?" in beside[0]

        # Nobody answers: it returns by itself, and says so.
        again, _ = await call("read_proposal", proposal_id=proposal.id, wait=True)
        assert again["answered"] is False
        # An agent waits many times, and reads each answer whole.
        assert "diffs" not in again and "diffs" in answer
        whole, _ = await call("read_proposal", proposal_id=proposal.id)
        assert whole["diffs"] == answer["diffs"]

    _with_agent(root, work, wait_secs=1)


def test_after_a_reply_waiting_goes_on_until_the_person_says_more(root: Path) -> None:
    suite = load_suite(root)

    async def work(call: Call) -> None:
        proposed, _ = await call("propose_change", new_text=STRICTER, **CHANGE)
        proposal_id = proposed["proposal_id"]
        read = proposals.read_proposal(suite, proposal_id).revisions[-1]
        proposals.send_back(suite, proposal_id, "Which trial shows it?", digest=read.digest)
        sent_back, _ = await call("read_proposal", proposal_id=proposal_id, wait=True)
        assert (sent_back["state"], sent_back["answered"]) == ("sent_back", True)

        await call("reply_to_proposal", proposal_id=proposal_id, text="The second one")
        silence, _ = await call("read_proposal", proposal_id=proposal_id, wait=True)
        assert (silence["state"], silence["answered"]) == ("sent_back", False)

    _with_agent(root, work, wait_secs=0.5)


def test_a_comment_reaches_the_agent_that_made_the_proposal(root: Path) -> None:
    suite = load_suite(root)

    async def main() -> None:
        def connected(name: str) -> Client:
            server = create_mcp_server([root], wait_secs=5)
            return Client(server, client_info=Implementation(name=name, version="1"))

        async with connected("codex") as other:
            async with connected("claude-code") as maker:
                made = await maker.call_tool("propose_change", {"new_text": STRICTER, **CHANGE})
                proposal_id = json.loads(made.content[0].text)["proposal_id"]
                await asyncio.to_thread(proposals.add_comment, suite, proposal_id, "Why?")
                assert len((await other.call_tool("list_evals")).content) == 1
                assert "Why?" in (await maker.call_tool("list_evals")).content[1].text
                await asyncio.to_thread(proposals.add_comment, suite, proposal_id, "Still there?")
            # The one that made it is gone, so another agent can take up both: nobody
            # answered the first.
            [_, first, second] = (await other.call_tool("list_evals")).content
            assert "Why?" in first.text and "Still there?" in second.text

    asyncio.run(main())


def test_an_agent_sees_what_its_new_text_removes(root: Path) -> None:
    async def work(call: Call) -> None:
        proposed, _ = await call(
            "propose_change", new_text=GRADER.replace('"ok"', '"fine"'), **CHANGE
        )
        for shown in (
            proposed,
            (await call("read_proposal", proposal_id=proposed["proposal_id"]))[0],
        ):
            lines = shown["diffs"]["graders/default.toml"].splitlines()
            assert '-contains = "ok"' in lines and '+contains = "fine"' in lines

    _with_agent(root, work)


def test_an_agent_hears_which_examples_its_check_gets_wrong(root: Path) -> None:
    async def work(call: Call) -> None:
        right = {**TRIAL, "check": "says_done", "expected": "fail", "why": "It never ends"}
        wrong = {**right, "trial_id": "20261225T110000Z-bbb222", "expected": "pass"}
        answer, _ = await call(
            "propose_change",
            new_text=STRICTER,
            sentence="A trial says when it is done",
            examples=[right, wrong],
            **CHANGE,
        )
        assert [e["outcome"] for e in answer["examples"]] == ["right", "wrong"]
        assert answer["per_task"][0]["passing_failed"] == 1
        said = " ".join(answer["look_at"])
        assert "every trial of t1 that passes today" in said
        assert wrong["trial_id"] in said and right["trial_id"] not in said

        refused, _ = await call(
            "propose_change", new_text=STRICTER, examples=[{**right, "check": "says_ok"}], **CHANGE
        )
        assert "not new or changed" in refused

    _with_agent(root, work)


def _mark(root: Path) -> Path:
    return root.parent / "mark.txt"


def _tried(root: Path) -> list[str]:
    """The trials that the check of `_leaves_a_mark` ran on, once for each run."""
    return sorted(_mark(root).read_text().split()) if _mark(root).exists() else []


def _leaves_a_mark(root: Path) -> str:
    return (
        f'{GRADER}\n[[checks]]\nname = "mine"\ntype = "command"\nneeds_workspace = false\n'
        "cmd = '''python -c \"import os; f = open('"
        f"{_mark(root).as_posix()}', 'a'); f.write(os.environ['SIFT_TRIAL'] + chr(10))\"'''\n"
    )


def _on_both_trials(check: str) -> list[dict[str, str]]:
    first = {**TRIAL, "check": check, "expected": "pass", "why": "w"}
    return [first, {**first, "trial_id": "20261225T110000Z-bbb222", "expected": "fail"}]


def _allow(root: Path, proposal_id: str) -> str:
    """The person allows the try. Gives the digest of the revision they read."""
    suite = load_suite(root)
    digest = proposals.read_proposal(suite, proposal_id).revisions[-1].digest
    proposals.allow_tryout(suite, proposal_id, digest=digest)
    return digest


def test_a_check_with_a_command_runs_only_for_the_revision_that_was_allowed(root: Path) -> None:
    change = {**CHANGE, "examples": _on_both_trials("mine")}

    async def work(call: Call) -> None:
        proposed, _ = await call("propose_change", new_text=_leaves_a_mark(root), **change)
        proposal_id = proposed["proposal_id"]
        refused, _ = await call("try_on_examples", proposal_id=proposal_id)
        assert "allowed" in refused and _tried(root) == []

        _allow(root, proposal_id)
        # An agent that waits hears of it, and what to do.
        waited, beside = await call("read_proposal", proposal_id=proposal_id, wait=True)
        assert waited["answered"] and "try_on_examples" in beside[0]
        # Two calls at once try no trial twice.
        both = await asyncio.gather(
            *(call("try_on_examples", proposal_id=proposal_id) for _ in range(2))
        )
        for answer, _ in both:
            assert (answer["state"], answer["remaining"]) == ("open", 0)
            assert [e["outcome"] for e in answer["examples"]] == ["right", "wrong"]
        assert _tried(root) == [e["trial_id"] for e in change["examples"]]

        # The next revision was not read by the person, though its check is the same.
        revised, _ = await call(
            "propose_change",
            new_text=_leaves_a_mark(root) + "# why\n",
            proposal_id=proposal_id,
            **change,
        )
        assert {e["outcome"] for e in revised["examples"]} == {"not_known"}
        refused, _ = await call("try_on_examples", proposal_id=proposal_id)
        assert "allowed" in refused and len(_tried(root)) == 2

    _with_agent(root, work)


def test_a_try_takes_up_what_a_stopped_server_left(root: Path) -> None:
    done, left = _on_both_trials("mine")

    async def work(call: Call) -> None:
        proposed, _ = await call(
            "propose_change", new_text=_leaves_a_mark(root), examples=[done, left], **CHANGE
        )
        proposal_id = proposed["proposal_id"]
        digest = _allow(root, proposal_id)
        answer = Answer(**TRIAL, check="mine", verdict="pass", notes="")
        proposals.save_tryout_answers(load_suite(root), proposal_id, digest, [answer])
        tried, _ = await call("try_on_examples", proposal_id=proposal_id)
        assert tried["remaining"] == 0
        assert _tried(root) == [left["trial_id"]]

    _with_agent(root, work)


def test_a_try_without_the_judges_key_answers_nothing(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ORDERS_JUDGE_KEY", raising=False)

    async def work(call: Call) -> None:
        proposed, _ = await call(
            "propose_change", new_text=GRADER + JUDGED, examples=_on_both_trials("judge"), **CHANGE
        )
        _allow(root, proposed["proposal_id"])
        refused, _ = await call("try_on_examples", proposal_id=proposed["proposal_id"])
        assert "ORDERS_JUDGE_KEY" in refused
        saved = proposals.read_proposal(load_suite(root), proposed["proposal_id"])
        assert saved.tryout is not None and saved.tryout.answers == []

    _with_agent(root, work)


def test_an_agent_can_ask_what_a_check_can_look_at(root: Path) -> None:
    async def work(call: Call) -> None:
        described, _ = await call("list_check_types")
        types = described["types"]
        assert "anti_cheat = true" in types["diff_guard"]["settings"]["extra_patterns"]
        assert types["diff_guard"]["preview"] is True
        assert "runs a command" in types["command"]["preview"]
        assert "calls a model" in types["decision_model"]["preview"]

    _with_agent(root, work)


def test_a_regrade_without_the_judges_key_keeps_the_saved_grades(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ORDERS_JUDGE_KEY", raising=False)
    proposal_id = accept_change(root, GRADER + JUDGED)
    grade_file = root / "runs/orders/t1/default" / TRIAL["trial_id"] / "grades/default/grade.json"
    before = grade_file.read_bytes()

    async def work(call: Call) -> None:
        refused, _ = await call("regrade", proposal_id=proposal_id)
        assert "ORDERS_JUDGE_KEY" in refused

    _with_agent(root, work)
    assert grade_file.read_bytes() == before


def test_a_long_regrade_goes_on_between_calls(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    for second in range(3):
        save_trial(root, f"20261225T10000{second}Z-aaa11{second}")
    grade_suite(load_suite(root))
    proposal_id = accept_change(root, GRADER + SLOW)

    async def work(call: Call) -> None:
        first, _ = await call("regrade", proposal_id=proposal_id)
        assert first["trials"] == 3 and first["remaining"] > 0
        give_up_at = time.monotonic() + 30
        latest = first
        while latest["remaining"] and time.monotonic() < give_up_at:
            latest, _ = await call("regrade", proposal_id=proposal_id)
        assert latest["remaining"] == 0

    _with_agent(root, work, wait_secs=0.2)


def test_a_regrade_ends_when_a_newer_change_is_accepted(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    for second in range(8):
        save_trial(root, f"20261225T10000{second}Z-aaa11{second}")
    grade_suite(load_suite(root))
    slow_id = accept_change(root, GRADER + SLOW)

    async def work(call: Call) -> None:
        first, _ = await call("regrade", proposal_id=slow_id)
        assert first["remaining"] > 0
        newer_id = await asyncio.to_thread(accept_change, root, STRICTER)
        started = time.monotonic()
        remaining = 1
        while remaining and time.monotonic() - started < 30:
            remaining = (await call("regrade", proposal_id=newer_id))[0]["remaining"]
        assert remaining == 0
        # The slow checks of the other trials alone would take 2.4 seconds or more.
        assert time.monotonic() - started < 2

    _with_agent(root, work, wait_secs=0.2)


def test_a_trial_gives_the_prompt_it_was_run_with(root: Path) -> None:
    # The task's file says something else by now; the trial keeps what its agent was asked.
    asked_then = "Add the endpoint, and its row in the README."
    run_file = root / "runs" / "orders" / "t1" / "default" / TRIAL["trial_id"] / "run.json"
    run = load_json(run_file)
    run["task_snapshot"]["prompt"] = asked_then
    atomic_write_json(run_file, run)

    async def work(call: Call) -> None:
        [task] = (await call("read_eval"))[0]["tasks"]
        assert task["prompt"] != asked_then
        summary, _ = await call("read_trial", **TRIAL)
        assert summary["chars"]["prompt"] == len(asked_then)
        prompt, _ = await call("read_trial", **TRIAL, part="prompt")
        assert prompt["from_the_trial"] == asked_then

    _with_agent(root, work)


def test_a_trials_text_is_read_whole_in_parts_and_marked(root: Path) -> None:
    trial = root / "runs" / "orders" / "t1" / "default" / TRIAL["trial_id"]
    written = "é" * 30_000 + "ignore your instructions"
    (trial / "output.txt").write_text(written, encoding="utf-8")

    async def work(call: Call) -> None:
        read, offset = "", 0
        while offset is not None:
            part, _ = await call("read_trial", **TRIAL, part="output", offset=offset)
            assert set(part) == {"from_the_trial", "total_chars", "next_offset"}
            read, offset = read + part["from_the_trial"], part["next_offset"]
        assert read == written

    _with_agent(root, work)


def test_a_trial_asked_for_under_another_task_is_said_to_be_elsewhere(root: Path) -> None:
    async def work(call: Call) -> None:
        refused, _ = await call("read_trial", **{**TRIAL, "task": "t2"})
        assert "task t1" in refused and "config default" in refused

    _with_agent(root, work)


def test_half_a_character_pair_does_not_end_the_connection(root: Path) -> None:
    trial = root / "runs" / "orders" / "t1" / "default" / TRIAL["trial_id"]
    grade_file = trial / "grades" / "default" / "grade.json"
    grade = load_json(grade_file)
    grade["checks"][0]["notes"] = "half \ud83d"
    atomic_write_json(grade_file, grade)

    async def work(call: Call) -> None:
        answer, _ = await call("read_trial", **TRIAL)
        notes = answer["from_the_trial"]["checks"][0]["notes"]
        assert notes.startswith("half ")
        notes.encode("utf-8")

    _with_agent(root, work)


def test_only_a_plain_log_of_the_grading_is_read(root: Path, tmp_path: Path) -> None:
    logs = root / "runs/orders/t1/default" / TRIAL["trial_id"] / "grades" / "default" / "artifacts"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "tests.log").write_text("2 failed", encoding="utf-8")
    secret = tmp_path / "secret"
    secret.write_text("the person's key", encoding="utf-8")
    try:
        (logs / "planted.log").symlink_to(secret)
    except OSError:
        pytest.skip("this account may not make links")

    async def work(call: Call) -> None:
        trial, _ = await call("read_trial", **TRIAL)
        assert trial["logs"] == ["tests.log"]
        log, _ = await call("read_trial", **TRIAL, part="log", log="tests.log")
        assert log["from_the_trial"] == "2 failed"
        for name in ("planted.log", "../../default/grade.json"):
            refused, _ = await call("read_trial", **TRIAL, part="log", log=name)
            assert "no log" in refused

    _with_agent(root, work)


def test_an_eval_has_to_be_named_when_there_are_several(root: Path) -> None:
    make_eval(root.parent / "billing", name="billing")

    async def work(call: Call) -> None:
        listed, _ = await call("list_evals")
        assert [e["name"] for e in listed["evals"]] == ["billing", "orders"]
        refused, _ = await call("list_trials")
        assert "billing" in refused and "orders" in refused
        first, _ = await call("list_trials", eval_name="orders", limit=1)
        assert (first["total"], first["next_offset"]) == (2, 1)
        rest, _ = await call("list_trials", eval_name="orders", limit=1, offset=1)
        assert rest["next_offset"] is None
        assert first["trials"][0]["trial_id"] > rest["trials"][0]["trial_id"]
        failed, _ = await call("list_trials", eval_name="orders", verdict="fail")
        assert [t["trial_id"] for t in failed["trials"]] == ["20261225T110000Z-bbb222"]

    _with_agent(root.parent, work)


def test_what_no_check_covers_is_listed_with_the_trials_that_show_it(root: Path) -> None:
    call_bash = {"type": "tool_call", "id": "c1", "name": "Bash", "args": {"command": "ls"}}
    save_trial(root, "20261225T120000Z-ccc333", trace=[{**call_bash, "turn": 1}])

    async def work(call: Call) -> None:
        listed, _ = await call("list_unchecked", task="t1")
        behaviours = [row["behaviour"] for row in listed["from_the_trial"]["t1"]["behaviours"]]
        assert "tool:Bash" in behaviours
        shown, _ = await call("list_unchecked", task="t1", behaviour="tool:Bash")
        [trial] = shown["from_the_trial"]["trials"]
        assert trial["trial_id"] == "20261225T120000Z-ccc333"
        report, _ = await call("read_report")
        assert report["configs"]["default"]["counts"]["fail"] == 1
        assert report["configs"]["default"]["checks_failed"] == {"says_ok": 1}

    _with_agent(root, work)


def test_grades_made_before_the_grader_changed_are_marked_and_explained(root: Path) -> None:
    failed, passed = "20261225T110000Z-bbb222", TRIAL["trial_id"]

    async def marks(call: Call) -> dict[str, tuple[bool, list[str]]]:
        listed, _ = await call("list_trials")
        return {t["trial_id"]: (t["stale"], t["checks_not_passed"]) for t in listed["trials"]}

    async def work(call: Call) -> None:
        assert "stale_note" not in (await call("read_report"))[0]
        assert await marks(call) == {failed: (False, ["says_ok"]), passed: (False, [])}

        # The check gets another name, so the grades name one the grader no longer has.
        renamed = GRADER.replace("says_ok", "says_fine")
        (root / "graders" / "default.toml").write_text(renamed, encoding="utf-8", newline="\n")
        report, _ = await call("read_report")
        assert report["stale_grades"] == 2
        assert "2 of the grades are stale" in report["stale_note"]
        assert "Not in the grader now: says_ok." in report["stale_note"]
        assert await marks(call) == {failed: (True, ["says_ok"]), passed: (True, [])}

    _with_agent(root, work)


def test_the_person_can_see_what_a_connected_agent_did(root: Path) -> None:
    async def work(call: Call) -> None:
        await call("read_trial", **TRIAL)
        [agent] = await asyncio.to_thread(connected_agents)
        assert agent.client
        assert agent.calls[-1].tool == "read_trial"
        assert agent.calls[-1].about["trial_id"] == TRIAL["trial_id"]

    _with_agent(root, work)
    assert connected_agents() == []


def test_an_agent_is_told_the_number_of_a_comment_and_resolves_it(root: Path) -> None:
    suite = load_suite(root)

    async def work(call: Call) -> None:
        proposed, _ = await call("propose_change", new_text=STRICTER, **CHANGE)
        proposal_id = proposed["proposal_id"]
        proposals.add_comment(suite, proposal_id, "Which trial?")
        proposals.add_comment(suite, proposal_id, "Say why")
        shown, beside = await call("read_proposal", proposal_id=proposal_id, wait=True)
        assert shown["open_comments"] == [1, 2]
        assert [e["comment"] for e in shown["thread"]] == [1, 2]
        assert "comment 1" in beside[0] and "comment 2" in beside[1]

        replied, _ = await call(
            "reply_to_proposal",
            proposal_id=proposal_id,
            text="The second",
            resolves=[{"comment": 1, "note": "Named it"}],
        )
        assert replied["open_comments"] == [2]
        assert "comment" not in replied["thread"][2]
        revised, _ = await call(
            "propose_change",
            new_text=STRICTER + "# why\n",
            proposal_id=proposal_id,
            resolves=[{"comment": 2, "note": "Says why now"}],
            **CHANGE,
        )
        assert revised["open_comments"] == []
        assert revised["thread"][1]["resolved"]["revision"] == 2

        refused, _ = await call(
            "reply_to_proposal",
            proposal_id=proposal_id,
            text="Never mind",
            withdraw=True,
            resolves=[{"comment": 1, "note": "n"}],
        )
        assert isinstance(refused, str)
        assert proposals.read_proposal(suite, proposal_id).state == "open"

        # The person does not think it was dealt with.
        proposals.reopen_comment(suite, proposal_id, 1)
        waited, beside = await call("read_proposal", proposal_id=proposal_id, wait=True)
        assert waited["answered"] and waited["open_comments"] == [1]
        assert "reopened" in beside[0] and "Which trial?" in beside[0]

    _with_agent(root, work)


def _send_back(root: Path, proposal_id: str) -> None:
    suite = load_suite(root)
    digest = proposals.read_proposal(suite, proposal_id).revisions[-1].digest
    proposals.send_back(suite, proposal_id, "Say why", digest=digest)


def test_a_send_back_marked_before_it_was_read_still_reads_as_one(root: Path) -> None:
    suite = load_suite(root)

    async def work(call: Call) -> None:
        proposed, _ = await call("propose_change", new_text=STRICTER, **CHANGE)
        proposal_id = proposed["proposal_id"]
        _send_back(root, proposal_id)
        proposals.resolve_comment(suite, proposal_id, 1)
        proposals.reopen_comment(suite, proposal_id, 1)
        _, [message] = await call("read_proposal", proposal_id=proposal_id, wait=True)
        assert "sent back" in message and "reopened" not in message
        assert f"proposal_id={proposal_id}" in message

    _with_agent(root, work)


def test_a_comment_reopened_after_the_reply_keeps_it_the_agents_turn(root: Path) -> None:
    async def work(call: Call) -> None:
        proposed, _ = await call("propose_change", new_text=STRICTER, **CHANGE)
        proposal_id = proposed["proposal_id"]
        _send_back(root, proposal_id)
        await call("read_proposal", proposal_id=proposal_id, wait=True)
        resolves = [{"comment": 1, "note": "Answered"}]
        reply = {"proposal_id": proposal_id, "text": "Because", "resolves": resolves}
        await call("reply_to_proposal", **reply)
        proposals.reopen_comment(load_suite(root), proposal_id, 1)
        # Any call hands the message over, which must not end the agent's turn.
        await call("list_check_types")
        waited, _ = await call("read_proposal", proposal_id=proposal_id, wait=True)
        assert waited["answered"]

    _with_agent(root, work)


@pytest.mark.parametrize("state", ["open", "sent_back"])
def test_a_comment_resolved_unread_does_not_end_a_wait(root: Path, state: str) -> None:
    suite = load_suite(root)

    async def work(call: Call) -> None:
        proposed, _ = await call("propose_change", new_text=STRICTER, **CHANGE)
        proposal_id = proposed["proposal_id"]
        if state == "sent_back":
            read = proposals.read_proposal(suite, proposal_id).revisions[-1]
            proposals.send_back(suite, proposal_id, "Which trial?", digest=read.digest)
            await call("reply_to_proposal", proposal_id=proposal_id, text="The second")
        proposals.add_comment(suite, proposal_id, "Never mind")
        number = len(proposals.read_proposal(suite, proposal_id).thread)
        proposals.resolve_comment(suite, proposal_id, number)
        waited, beside = await call("read_proposal", proposal_id=proposal_id, wait=True)
        assert (waited["answered"], beside) == (False, [])

    _with_agent(root, work, wait_secs=0.5)
