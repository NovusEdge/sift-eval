"""`sift serve` starts the chosen agent for a message that nobody takes."""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from small_eval import make_eval
from stand_ins import add_program

from sift_eval import agent_requests, agent_starter, started_agent
from sift_eval.agent_starter import Starter
from sift_eval.cli import main
from sift_eval.started_agent import StartedAgent
from sift_eval.store import load_suite

# Stands in for opencode: it finds the eval in the config sift gave it, as opencode finds
# sift's server there, and answers what waits when the test tells it to.
STAND_IN = (
    "import json, os, sys\n"
    "from pathlib import Path\n"
    "from sift_eval import agent_requests\n"
    "from sift_eval.store import load_suite\n"
    "with open(os.environ['CALLS'], 'a', encoding='utf-8') as calls:\n"
    "    calls.write(json.dumps(sys.argv[1:]) + '\\n')\n"
    "if os.environ.get('ANSWERS') != '1':\n"
    "    print('no key for the model', file=sys.stderr)\n"
    "    sys.exit(3)\n"
    "server = json.loads(os.environ['OPENCODE_CONFIG_CONTENT'])['mcp']['sift']['command']\n"
    "suite = load_suite(Path(server[-1]))\n"
    "for request in agent_requests.take_new(suite, 'stand-in'):\n"
    "    agent_requests.decline(suite, request.id, 'Three of them.', agent='stand-in')\n"
)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_eval(tmp_path / "evals" / "orders")


@pytest.fixture
def calls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[], int]:
    """How often the stand-in was started. It is the only `opencode` on PATH."""
    add_program(tmp_path / "bin", "opencode", STAND_IN)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    record = tmp_path / "calls.jsonl"
    monkeypatch.setenv("CALLS", str(record))
    for name in ("_LOOK_EVERY_SECS", "_NOBODY_THERE_SECS"):
        monkeypatch.setattr(agent_starter, name, 0.05)
    return lambda: len(record.read_text().splitlines()) if record.exists() else 0


@pytest.fixture
def starter(root: Path) -> Iterator[Starter]:
    starter = Starter(lambda: [root.parent])
    starter.start()
    yield starter
    starter.stop()


def _until(is_so: Callable[[], object]) -> None:
    give_up_at = time.monotonic() + 20
    while not is_so():
        assert time.monotonic() < give_up_at, "waited 20 seconds"
        time.sleep(0.05)


def _only(root: Path) -> agent_requests.AgentRequest:
    [request] = agent_requests.list_requests(load_suite(root))[0]
    return request


def test_a_message_nobody_takes_is_answered_by_the_agent_sift_starts(
    root: Path, calls: Callable[[], int], starter: Starter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANSWERS", "1")
    started_agent.write_choice(StartedAgent("opencode", model="some/model"))
    agent_requests.ask(load_suite(root), "How many trials are there?")

    _until(lambda: _only(root).state == "declined")
    assert _only(root).reason == "Three of them."
    _until(lambda: not starter.state())
    assert calls() == 1


def test_an_agent_that_leaves_the_message_is_not_started_again_for_it(
    root: Path, calls: Callable[[], int], starter: Starter
) -> None:
    started_agent.write_choice(StartedAgent("opencode"))
    agent_requests.ask(load_suite(root), "How many trials are there?")

    _until(lambda: any(failure for _, _, failure in starter.state()))
    [(folder, is_running, failure)] = starter.state()
    assert (folder, is_running) == (root, False)
    assert failure == "opencode ended with exit code 3: no key for the model"
    # Twenty more looks.
    time.sleep(1)
    assert calls() == 1 and _only(root).state == "asked"

    # What the person writes next is a new reason to start it.
    agent_requests.ask(load_suite(root), "And how many passed?")
    _until(lambda: calls() == 2)


def test_sift_starts_nothing_until_the_person_chose_an_agent(
    root: Path, calls: Callable[[], int], starter: Starter
) -> None:
    agent_requests.ask(load_suite(root), "How many trials are there?")
    time.sleep(1)
    assert calls() == 0 and not starter.state()


def test_sift_agent_keeps_the_choice_and_takes_it_back() -> None:
    assert main(["agent", "opencode", "--model", "some/model", "--env", "A=b"]) == 0
    assert started_agent.read_choice() == StartedAgent("opencode", "some/model", env={"A": "b"})

    own = "pi -p --tools 'mcp__sift__*' {prompt}"
    assert main(["agent", "pi", "--command", own]) == 0
    chosen = started_agent.read_choice()
    assert chosen is not None
    argv, _ = started_agent.command_for(chosen, Path("orders"))
    assert argv == ["pi", "-p", "--tools", "mcp__sift__*", started_agent.PROMPT]

    # No command is known for it, and none was given.
    assert main(["agent", "goose"]) == 2
    assert started_agent.read_choice() == chosen

    assert main(["agent", "off"]) == 0
    assert started_agent.read_choice() is None
