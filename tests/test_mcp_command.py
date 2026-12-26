from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from small_eval import GRADER, accept_change, make_eval, save_trial
from test_serve import _request, _running_server

from sift_eval.grader import grade_suite
from sift_eval.mcp_server import create_mcp_server
from sift_eval.models import RunRecord
from sift_eval.runner import SIFT_TOOL_NAMES, sift_tools_warning
from sift_eval.store import load_json, load_suite, make_trial_id

READS_STDIN = (
    '\n[[checks]]\nname = "greedy"\ntype = "command"\nneeds_workspace = false\n'
    "cmd = '''python -c \"import sys; sys.exit(len(sys.stdin.read()))\"'''\n"
)


def _command(*arguments: str) -> list[str]:
    return [sys.executable, "-m", "sift_eval.cli", "mcp", *arguments]


def test_a_real_server_regrades_with_a_command_that_reads_its_input(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    save_trial(root, "20261225T100000Z-aaa111")
    grade_suite(load_suite(root))
    proposal_id = accept_change(root, GRADER + READS_STDIN)

    async def work() -> None:
        program, *arguments = _command(str(root))
        transport = StdioTransport(program, arguments, env=dict(os.environ))
        async with asyncio.timeout(40), Client(transport) as client:
            result = await client.call_tool("regrade", {"proposal_id": proposal_id})
            assert json.loads(result.content[0].text)["remaining"] == 0
            assert len(await client.list_tools()) == len(SIFT_TOOL_NAMES)

    asyncio.run(work())
    grade = load_json(
        root / "runs/orders/t1/default/20261225T100000Z-aaa111/grades/default/grade.json"
    )
    assert grade["verdict"] == "pass"


# An agent whose task has no workspace works in the trial's folder, where sift saves nothing
# but `artifacts/` before the agent has ended.
@pytest.mark.parametrize("folder", ["sift-ws-abc123/src", f"{make_trial_id()}/artifacts"])
def test_no_server_starts_inside_a_trial(tmp_path: Path, folder: str) -> None:
    root = make_eval(tmp_path / "orders")
    inside = tmp_path / folder
    inside.mkdir(parents=True)
    done = subprocess.run(
        _command(str(root)), cwd=inside, capture_output=True, text=True, timeout=30, input=""
    )
    assert (done.returncode, done.stdout) == (2, "")
    assert "trial" in done.stderr and len(done.stderr.splitlines()) == 1


def test_a_run_warns_about_a_trial_that_had_sifts_tools(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")

    def trial(name: str, tool: str, servers: list[str]) -> tuple[Path, RunRecord]:
        event = {"type": "tool_call", "id": "c1", "name": tool, "args": {}, "turn": 1}
        folder = save_trial(root, name, trace=[event])
        run = RunRecord.from_dict(load_json(folder / "run.json"))
        run.agent = {"program": "claude", "loaded": {"mcp_servers": servers}}
        return folder, run

    clean = trial("20261225T100000Z-aaa111", "Bash", ["github"])
    assert sift_tools_warning([clean]) is None
    for number, (tool, servers) in enumerate(
        [
            ("Bash", ["github", "sift"]),
            ("mcp__evals__read_eval", []),  # Claude Code and Codex, under another name.
            ("sift_propose_change", []),  # opencode.
        ]
    ):
        found = trial(f"20261225T11000{number}Z-bbb222", tool, servers)
        warning = sift_tools_warning([clean, found])
        assert warning is not None
        assert str(found[0]) in warning and str(clean[0]) not in warning


def test_the_warning_and_the_clients_know_what_each_tool_is(tmp_path: Path) -> None:
    async def only_reads() -> dict[str, bool]:
        async with Client(create_mcp_server([make_eval(tmp_path / "orders")])) as client:
            tools = await client.list_tools()
            return {t.name: t.annotations.model_dump(by_alias=True)["readOnlyHint"] for t in tools}

    reads = asyncio.run(only_reads())
    assert set(reads) == SIFT_TOOL_NAMES
    # `codex exec` refuses a tool that is not marked, since it cannot ask.
    writing = {name for name, is_read in reads.items() if not is_read}
    assert writing == {
        "close_request",
        "propose_change",
        "propose_hidden_tests",
        "propose_task",
        "regrade",
        "reply_to_proposal",
        "try_on_examples",
    }


def test_an_agent_and_a_server_started_later_on_an_eval_find_each_other(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    elsewhere = tmp_path / "project"
    elsewhere.mkdir()

    async def work() -> None:
        program, *arguments = _command()
        transport = StdioTransport(program, arguments, env=dict(os.environ), cwd=str(elsewhere))
        async with asyncio.timeout(40), Client(transport) as client:
            # The server starts after the agent has connected, as with a registered client.
            with _running_server(root) as address:
                # An answer means the server has recorded what it serves.
                await asyncio.to_thread(_request, address, "/api/agents")
                result = await client.call_tool("list_evals", {})
                assert "orders" in result.content[0].text
                _, _, body = await asyncio.to_thread(_request, address, "/api/agents")
                assert len(json.loads(body)["agents"]) == 1

    asyncio.run(work())
