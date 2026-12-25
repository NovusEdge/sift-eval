"""`sift serve` starts the person's chosen agent when they wrote and nobody takes it.

sift gives an agent a message with the result of a call and cannot make an agent call. So
for a message that waits, it runs the agent's own command for one turn. Nothing runs, and
nothing is spent, while the person writes nothing.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from sift_eval import agent_wait, proc
from sift_eval.eval_folders import evals_with_folder
from sift_eval.live_routes import _agents_on
from sift_eval.models import SuiteSpec
from sift_eval.started_agent import StartedAgent, command_for, read_choice

_LOOK_EVERY_SECS = 1.0
# With no agent on the eval, only long enough for a message written in two parts.
_NOBODY_THERE_SECS = 2.0
# A connected agent that waits takes a message within seconds. One that sits idle never
# does, and sift cannot tell the two apart.
_LEFT_TO_OTHERS_SECS = 30.0
_TURN_LIMIT_SECS = 15 * 60.0


@dataclass
class _Eval:
    waiting_since: float | None = None
    is_running: bool = False
    # What a turn was started for and still waits. sift starts no second turn for the same
    # things: an agent that fails once would fail, and cost, again and again.
    tried: frozenset[str] = frozenset()
    tried_by: StartedAgent | None = None
    failure: str | None = None


def _what_went_wrong(program: str, done: proc.ProcResult) -> str:
    if done.timed_out:
        return f"{program} was stopped after {_TURN_LIMIT_SECS / 60:.0f} minutes"
    said = [line for line in done.stderr.splitlines() if line.strip()]
    ended = f"{program} ended with exit code {done.exit_code}" if done.exit_code else None
    if ended and said:
        return f"{ended}: {said[-1].strip()[:300]}"
    return ended or f"{program} ended without an answer"


class Starter:
    """Looks once a second, in a thread of its own, for the life of the server."""

    def __init__(self, served_paths: Callable[[], Sequence[Path]]) -> None:
        # Asked at each look: a folder the person adds in the UI is served from then on.
        self._paths = served_paths
        self._evals: dict[Path, _Eval] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="sift-starter", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """Ends the agents that run, too: they would work, and cost, with no server left."""
        self._stop.set()
        proc.end_running()

    def state(self) -> list[tuple[Path, bool, str | None]]:
        """For each eval with something to say: its folder, whether its agent runs, and
        why the last turn left the person without an answer."""
        with self._lock:
            return [
                (folder, about.is_running, about.failure)
                for folder, about in self._evals.items()
                if about.is_running or about.failure
            ]

    def _run(self) -> None:
        while not self._stop.wait(_LOOK_EVERY_SECS):
            agent = read_choice()
            if agent is None:
                continue
            for suite in evals_with_folder(self._paths(), "proposals", "requests"):
                self._look(agent, suite)

    def _look(self, agent: StartedAgent, suite: SuiteSpec) -> None:
        with self._lock:
            about = self._evals.setdefault(suite.root_dir, _Eval())
            if about.is_running:
                return
        found = agent_wait.waiting(suite, None)
        # Another agent may answer what one left, so a change of agent asks again.
        tried = about.tried & found if about.tried_by == agent else frozenset()
        about.tried, about.tried_by = tried, agent
        if not found - tried:
            about.waiting_since = None
            # One the agent held when it was stopped is free again only later.
            about.failure = (
                (about.failure or f"{agent.program} left it unanswered") if found else None
            )
            return
        now = time.monotonic()
        if about.waiting_since is None:
            about.waiting_since = now
        is_someone_there = bool(_agents_on({suite.root_dir}))
        patience = _LEFT_TO_OTHERS_SECS if is_someone_there else _NOBODY_THERE_SECS
        if now - about.waiting_since < patience:
            return
        with self._lock:
            about.is_running, about.waiting_since = True, None
            about.tried = tried | found
        threading.Thread(
            target=self._turn, args=(agent, suite, found), name="sift-started-agent", daemon=True
        ).start()

    def _turn(self, agent: StartedAgent, suite: SuiteSpec, found: set[str]) -> None:
        failure: str | None = None
        # An empty folder: the agent's own file tools, where it has any, find nothing there.
        home = tempfile.mkdtemp(prefix="sift-agent-")
        try:
            argv, added = command_for(agent, suite.root_dir)
            done = proc.run_process(
                argv, cwd=Path(home), env={**os.environ, **added}, timeout_secs=_TURN_LIMIT_SECS
            )
        except OSError as exc:
            done, failure = None, f"Could not start {agent.program}: {exc}"
        finally:
            shutil.rmtree(home, ignore_errors=True)
        is_left = bool(found & agent_wait.waiting(suite, None))
        if is_left and done is not None:
            failure = _what_went_wrong(agent.program, done)
        with self._lock:
            about = self._evals[suite.root_dir]
            about.is_running = False
            # Not a failure where another agent answered in the meantime.
            about.failure = failure if is_left else None
