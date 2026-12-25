"""Which agents work through `sift mcp`: one small file per running server.

It shows what an agent did through sift. What it did with its own tools is not in it.
"""

from __future__ import annotations

import os
import secrets
import tempfile
import threading
import time
from collections.abc import Collection, Sequence
from pathlib import Path
from typing import Any

from platformdirs import user_cache_path
from pydantic import BaseModel, Field

from sift_eval.store import atomic_write_json, load_json, utc_now_iso

REFRESH_SECS = 15
# Three refreshes, so that one that comes late does not make an agent blink.
_CONNECTED_SECS = 3 * REFRESH_SECS
_KEPT_CALLS = 50
_LEFT_BEHIND_SECS = 24 * 3600


def without_default(schema: dict[str, Any]) -> None:
    """For a field that the UI's types are to have as optional: with a default in the schema,
    their generator makes it required."""
    schema.pop("default", None)


class ToolCall(BaseModel):
    at: str
    tool: str
    about: dict[str, str]
    """What the call named, such as the eval and the trial."""
    times: int = Field(
        default=1,
        description="How many identical calls in a row this stands for, `at` being the latest",
        json_schema_extra=without_default,
    )
    unchanged: int = Field(
        default=0,
        json_schema_extra=without_default,
        description="How many of them, up to the latest, returned what the one before returned",
    )


class AgentActivity(BaseModel):
    id: str
    client: str
    client_version: str
    started_at: str
    paths: list[str]
    calls: list[ToolCall] = []


def activity_folder() -> Path:
    return user_cache_path("sift", appauthor=False) / "agents"


def _folder_mark() -> str | None:
    """Tells this activity folder from every other one. Its path does not: two containers
    can have the same."""
    mark = activity_folder().with_name("agents-id")
    try:
        mark.parent.mkdir(parents=True, exist_ok=True)
        try:
            with mark.open("x", encoding="utf-8") as file:
                file.write(secrets.token_hex(4))
        except FileExistsError:
            pass
        return mark.read_text(encoding="utf-8") or None
    except OSError:
        return None


def _new_session_id() -> str:
    try:
        activity_folder().mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=activity_folder()):
            mark = _folder_mark()
    except OSError:
        mark = None
    # A session that nobody can see gets a mark that no folder has.
    return f"{mark or secrets.token_hex(4)}-{os.getpid()}-{secrets.token_hex(4)}"


def has_left(session_id: str, connected: Collection[str]) -> bool:
    """Whether a session is known to have gone. One whose activity file would be in another
    folder, such as that of a container or another machine, can be at work unseen."""
    return session_id not in connected and session_id.startswith(f"{_folder_mark()}-")


class ActivityFile:
    """The file of this process. Written once a client has said who it is.

    A cache folder that cannot be written costs the person the view of this agent, and
    must not cost the agent its tools, so no method raises for one.
    """

    def __init__(self, paths: Sequence[Path]) -> None:
        self._lock = threading.Lock()
        self._activity = AgentActivity(
            id=_new_session_id(),
            client="",
            client_version="",
            started_at=utc_now_iso(),
            paths=[str(path) for path in paths],
        )
        # Of the result of the last entry's latest answered call.
        self._digest: str | None = None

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

    def record(self, tool: str, about: dict[str, str]) -> ToolCall:
        """Note a call as it starts. `answered` takes what this returns."""
        with self._lock:
            calls = self._activity.calls
            last = calls[-1] if calls else None
            if last is not None and (last.tool, last.about) == (tool, about):
                last.times += 1
                last.at = utc_now_iso()
            else:
                last = ToolCall(at=utc_now_iso(), tool=tool, about=about)
                self._activity.calls = [*calls, last][-_KEPT_CALLS:]
                self._digest = None
        self.refresh()
        return last

    def answered(self, call: ToolCall, digest: str | None) -> ToolCall:
        """Count whether a call's result is the one before it, and give the call as it is now.
        `digest` is None for a result that is expected to repeat, which ends the count."""
        with self._lock:
            # Another call can have started meanwhile, and the digest is then not this entry's.
            if not self._activity.calls or self._activity.calls[-1] is not call:
                return call.model_copy()
            same = digest is not None and digest == self._digest
            call.unchanged = call.unchanged + 1 if same else 0
            self._digest = digest
            now = call.model_copy()
        self.refresh()
        return now

    def refresh(self) -> None:
        with self._lock:
            if not self._activity.client:
                return
            _keep_through_sleep(self._path)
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


def _keep_through_sleep(own: Path) -> None:
    """While the machine sleeps no session refreshes its file, so after it every one looks
    gone. The session that sees this first, by the age of its `own` file, gives those that
    were connected before the sleep the time to refresh theirs."""
    try:
        if _age_secs(own) <= _CONNECTED_SECS:
            return
        connected_since = own.stat().st_mtime - _CONNECTED_SECS
    except OSError:
        return
    # Its own file last: once that one is new, the others are taken at their age.
    others = [path for path in activity_folder().glob("*.json") if path != own]
    for path in [*others, own]:
        try:
            if path.stat().st_mtime >= connected_since:
                os.utime(path)
        except OSError:
            continue


def connected_agents(session_id: str | None = None) -> list[AgentActivity]:
    """The agents whose server refreshed its file lately, the one that acted last first.
    `session_id` is the session that asks."""
    if session_id is not None:
        _keep_through_sleep(activity_folder() / f"{session_id}.json")
    found: list[AgentActivity] = []
    for path in activity_folder().glob("*.json"):
        try:
            if _age_secs(path) <= _CONNECTED_SECS:
                found.append(AgentActivity.model_validate(load_json(path)))
        except (OSError, ValueError):
            # Removed since it was listed, or damaged.
            continue
    return sorted(found, key=lambda a: a.calls[-1].at if a.calls else a.started_at, reverse=True)
