"""Which agents are connected, and a stream that tells an open page what to read again.

Agents write through `sift mcp`, another process, so the only way to notice is to look.
Looking also finds what a file watcher cannot: an agent that was killed.
"""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import AsyncIterator, Iterable, Sequence
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Request, Response
from fastapi.sse import EventSourceResponse

from sift_eval import api_models as models
from sift_eval.agent_activity import AgentActivity, connected_agents
from sift_eval.batches import record_paths
from sift_eval.eval_folders import LOAD_ERRORS, find_eval_folders
from sift_eval.intent import INTENT_FILE
from sift_eval.serve_http import ServeState, _json_reply, _state
from sift_eval.started_agent import read_choice
from sift_eval.store import read_runs_location, saved_trials_fingerprint

_LOOK_EVERY_SECS = 0.5
# Trials are looked at less often: that stats every trial's folder, which took 14 ms for
# 450 trials, against under 1 ms for the rest of a look.
_LOOKS_PER_TRIALS_LOOK = 4
_Kind = Literal["agents", "proposals", "batches", "trials"]

live_router = APIRouter()


def _eval_dirs(paths: Sequence[Path]) -> set[Path]:
    return {found.path for found in find_eval_folders(paths)}


def _agents_on(eval_dirs: set[Path]) -> list[AgentActivity]:
    """The agents whose server finds one of these evals too, from whatever folder it started."""
    return [
        agent
        for agent in connected_agents()
        if eval_dirs & _eval_dirs([Path(path) for path in agent.paths])
    ]


def _file_states(files: Iterable[Path]) -> set[tuple[str, int, int]]:
    found = set()
    for file in files:
        try:
            status = file.stat()
        except OSError:
            # Removed since it was listed.
            continue
        found.add((str(file), status.st_mtime_ns, status.st_size))
    return found


def _proposal_files(eval_dirs: set[Path]) -> set[tuple[str, int, int]]:
    """What the proposals board and a proposal show depends on: their own files, the requests,
    and the graders and the intent that a proposal would change."""
    return _file_states(
        file
        for eval_dir in eval_dirs
        for pattern in ("proposals/*.json", "requests/*.json", "graders/*.toml", INTENT_FILE)
        for file in eval_dir.glob(pattern)
    )


def _runs_locations(eval_dirs: set[Path]) -> set[tuple[Path, str]]:
    found = set()
    for eval_dir in eval_dirs:
        try:
            found.add(read_runs_location(eval_dir))
        except LOAD_ERRORS:
            continue
    return found


def _started(state: ServeState) -> models.StartedAgentState | None:
    agent = read_choice() if state.starter is not None else None
    if agent is None or state.starter is None:
        return None
    turns = [
        models.StartedTurn(eval_path=str(folder), running=running, failure=failure)
        for folder, running, failure in state.starter.state()
    ]
    return models.StartedAgentState(program=agent.program, model=agent.model, turns=turns)


def look(state: ServeState, *, with_trials: bool = True) -> dict[_Kind, Any]:
    """What there is to see, by kind. A kind that differs from an earlier look changed."""
    eval_dirs = _eval_dirs(state.served_paths)
    locations = _runs_locations(eval_dirs)
    seen: dict[_Kind, Any] = {
        "agents": (_agents_on(eval_dirs), _started(state)),
        "proposals": _proposal_files(eval_dirs),
        "batches": _file_states(
            path for runs_dir, suite in locations for path in record_paths(runs_dir / suite)
        ),
    }
    if with_trials:
        seen["trials"] = {
            (runs_dir, suite, saved_trials_fingerprint(runs_dir, suite, None))
            for runs_dir, suite in locations
        }
    return seen


@live_router.get("/api/agents", response_model=models.AgentList)
def list_agents(request: Request) -> Response:
    state = _state(request)
    agents = _agents_on(_eval_dirs(state.served_paths))
    return _json_reply(models.AgentList(agents=agents, started=_started(state)).model_dump())


@live_router.get("/api/events", response_class=EventSourceResponse)
async def stream_events(request: Request) -> AsyncIterator[models.Change]:
    """Says what kind of thing changed. A page reads it again from its own route."""
    state = _state(request)
    seen = await asyncio.to_thread(look, state)
    # A page that reads everything on this event misses nothing: what changes from here
    # on differs from `seen`. It also comes again after a lost connection.
    yield models.Change(changed=list(seen))
    for count in itertools.count(1):
        await asyncio.sleep(_LOOK_EVERY_SECS)
        with_trials = count % _LOOKS_PER_TRIALS_LOOK == 0
        now = await asyncio.to_thread(look, state, with_trials=with_trials)
        changed = [kind for kind in now if now[kind] != seen[kind]]
        seen |= now
        if changed:
            yield models.Change(changed=changed)
