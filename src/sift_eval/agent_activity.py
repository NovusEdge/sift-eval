"""Which agents work through `sift mcp`: one small file per running server.

It shows what an agent did through sift. What it did with its own tools is not in it.
"""

from __future__ import annotations

import os
import secrets
import threading
import time
from collections.abc import Sequence
from pathlib import Path

from platformdirs import user_cache_path
from pydantic import BaseModel

from sift_eval.store import atomic_write_json, load_json, utc_now_iso

REFRESH_SECS = 15
# Three refreshes, so that one that comes late does not make an agent blink.
_CONNECTED_SECS = 3 * REFRESH_SECS
_KEPT_CALLS = 50
_LEFT_BEHIND_SECS = 24 * 3600


class ToolCall(BaseModel):
    at: str
    tool: str
    about: dict[str, str]
    """What the call named, such as the eval and the trial."""


class AgentActivity(BaseModel):
    id: str
    client: str
    client_version: str
    started_at: str
    paths: list[str]
    calls: list[ToolCall] = []


def activity_folder() -> Path:
    return user_cache_path("sift", appauthor=False) / "agents"


class ActivityFile:
    """The file of this process. Written once a client has said who it is.

    A cache folder that cannot be written costs the person the view of this agent, and
    must not cost the agent its tools, so no method raises for one.
    """

    def __init__(self, paths: Sequence[Path]) -> None:
        self._lock = threading.Lock()
        self._activity = AgentActivity(
            id=f"{os.getpid()}-{secrets.token_hex(4)}",
            client="",
            client_version="",
            started_at=utc_now_iso(),
            paths=[str(path) for path in paths],
        )

    @property
    def id(self) -> str:
        return self._activity.id

    @property
    def _path(self) -> Path:
        return activity_folder() / f"{self._activity.id}.json"

    def connected(self, client: str, version: str) -> None:
        if (self._activity.client, self._activity.client_version) == (client, version):
            return
        with self._lock:
            self._activity.client = client
            self._activity.client_version = version
        _remove_files_left_behind()
        self.refresh()

    def record(self, tool: str, about: dict[str, str]) -> None:
        with self._lock:
            calls = [*self._activity.calls, ToolCall(at=utc_now_iso(), tool=tool, about=about)]
            self._activity.calls = calls[-_KEPT_CALLS:]
        self.refresh()

    def refresh(self) -> None:
        with self._lock:
            if not self._activity.client:
                return
            try:
                atomic_write_json(self._path, self._activity.model_dump())
            except OSError:
                pass

    def remove(self) -> None:
        with self._lock:
            # Set back, so that a refresh that was waiting for the lock writes nothing.
            self._activity.client = ""
            try:
                self._path.unlink(missing_ok=True)
            except OSError:
                pass


def _age_secs(path: Path) -> float:
    return time.time() - path.stat().st_mtime


def _remove_files_left_behind() -> None:
    """A server that was killed did not remove its file."""
    for path in activity_folder().glob("*.json"):
        try:
            if _age_secs(path) > _LEFT_BEHIND_SECS:
                path.unlink()
        except OSError:
            continue


def connected_agents() -> list[AgentActivity]:
    """The agents whose server refreshed its file lately, the one that acted last first."""
    found: list[AgentActivity] = []
    for path in activity_folder().glob("*.json"):
        try:
            if _age_secs(path) <= _CONNECTED_SECS:
                found.append(AgentActivity.model_validate(load_json(path)))
        except (OSError, ValueError):
            # Removed since it was listed, or damaged.
            continue
    return sorted(
        found, key=lambda a: a.calls[-1].at if a.calls else a.started_at, reverse=True
    )
