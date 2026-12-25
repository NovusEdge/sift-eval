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
from sift_eval.serve_http import _json_reply, _state

_LOOK_EVERY_SECS = 0.5

live_router = APIRouter()


def _agents_on(served_paths: Sequence[Path]) -> list[AgentActivity]:
    """The agents that serve one of these folders, one inside it or one around it."""

    def overlaps(a: Path, b: Path) -> bool:
        return a.is_relative_to(b) or b.is_relative_to(a)

    return [
        agent
        for agent in connected_agents()
        if any(overlaps(Path(own), served) for own in agent.paths for served in served_paths)
    ]


def _proposal_files(served_paths: Sequence[Path]) -> set[tuple[str, int, int]]:
    """What a proposal shows depends on: its own file, and the grader it would change."""
    found = set()
    for path in served_paths:
        for pattern in ("proposals/*.json", "graders/*.toml"):
            for file in (*path.glob(pattern), *path.glob(f"*/{pattern}")):
                try:
                    status = file.stat()
                except OSError:
                    # Removed since it was listed.
                    continue
                found.add((str(file), status.st_mtime_ns, status.st_size))
    return found


def _look(served_paths: Sequence[Path]) -> dict[Literal["agents", "proposals"], Any]:
    return {"agents": _agents_on(served_paths), "proposals": _proposal_files(served_paths)}


@live_router.get("/api/agents", response_model=models.AgentList)
def list_agents(request: Request) -> Response:
    agents = _agents_on(_state(request).served_paths)
    return _json_reply(models.AgentList(agents=agents).model_dump())


@live_router.get("/api/events", response_class=EventSourceResponse)
async def stream_events(request: Request) -> AsyncIterator[models.Change]:
    """Says what kind of thing changed. A page reads it again from its own route."""
    served_paths = _state(request).served_paths
    seen = await asyncio.to_thread(_look, served_paths)
    # A page that reads everything on this event misses nothing: what changes from here
    # on differs from `seen`. It also comes again after a lost connection.
    yield models.Change(changed=list(seen))
    while True:
        await asyncio.sleep(_LOOK_EVERY_SECS)
        now = await asyncio.to_thread(_look, served_paths)
        changed = [kind for kind in now if now[kind] != seen[kind]]
        seen = now
        if changed:
            yield models.Change(changed=changed)
