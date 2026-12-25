"""Which agents are connected, and a stream that tells an open page what to read again.

Agents write through `sift mcp`, another process, so the only way to notice is to look.
Looking also finds what a file watcher cannot: an agent that was killed.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Request, Response
from fastapi.sse import EventSourceResponse

from sift_eval import api_models as models
from sift_eval.agent_activity import AgentActivity, connected_agents
from sift_eval.eval_folders import find_eval_folders
from sift_eval.serve_http import _json_reply, _state

_LOOK_EVERY_SECS = 0.5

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


def _proposal_files(eval_dirs: set[Path]) -> set[tuple[str, int, int]]:
    """What the proposals board and a proposal show depends on: their own files, the requests,
    and the graders that a proposal would change."""
    found = set()
    for eval_dir in eval_dirs:
        for file in (
            *eval_dir.glob("proposals/*.json"),
            *eval_dir.glob("requests/*.json"),
            *eval_dir.glob("graders/*.toml"),
        ):
            try:
                status = file.stat()
            except OSError:
                # Removed since it was listed.
                continue
            found.add((str(file), status.st_mtime_ns, status.st_size))
    return found


def _look(served_paths: Sequence[Path]) -> dict[Literal["agents", "proposals"], Any]:
    eval_dirs = _eval_dirs(served_paths)
    return {"agents": _agents_on(eval_dirs), "proposals": _proposal_files(eval_dirs)}


@live_router.get("/api/agents", response_model=models.AgentList)
def list_agents(request: Request) -> Response:
    agents = _agents_on(_eval_dirs(_state(request).served_paths))
    return _json_reply(models.AgentList(agents=agents).model_dump())


@live_router.get("/api/events", response_class=EventSourceResponse)
async def stream_events(request: Request) -> AsyncIterator[models.Change]:
    """Says what kind of thing changed. A page reads it again from its own route."""
    state = _state(request)
    seen = await asyncio.to_thread(_look, state.served_paths)
    # A page that reads everything on this event misses nothing: what changes from here
    # on differs from `seen`. It also comes again after a lost connection.
    yield models.Change(changed=list(seen))
    while True:
        await asyncio.sleep(_LOOK_EVERY_SECS)
        now = await asyncio.to_thread(_look, state.served_paths)
        changed = [kind for kind in now if now[kind] != seen[kind]]
        seen = now
        if changed:
            yield models.Change(changed=changed)
