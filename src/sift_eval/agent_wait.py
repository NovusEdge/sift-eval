"""`sift wait`: return when a person has written something that an agent has not been given.

sift hands a message over with the result of an agent's call, and cannot start a call. An
agent that can be woken by a command, as Claude Code is by one that ends in the background,
runs this and ends its turn, and pays for no turn until there is something to read.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from pathlib import Path

from sift_eval import agent_requests, proposals
from sift_eval.agent_activity import connected_agents
from sift_eval.eval_folders import evals_with_folder
from sift_eval.models import SuiteSpec

_POLL_SECS = 1.0
# A session's file can look old for a moment after the machine slept. Longer than this
# without one, and the agent that asked to be woken is gone.
_GONE_SECS = 90.0


class SessionGoneError(RuntimeError):
    """The session that waits has ended, so there is nobody to wake."""


def waiting(suite: SuiteSpec, session_id: str | None) -> set[str]:
    """What the session's next call would be given, each by a name of its own: a request,
    or what the person said about a proposal. With no session, what any agent's would."""
    connected = proposals.connected_ids(session_id)
    try:
        found = set(agent_requests.new_ids(suite, session_id))
        for proposal in proposals.list_proposals(suite)[0]:
            for number, _ in proposals.would_be_given(proposal, session_id, connected):
                found.add(f"{proposal.id}#{number}")
    except OSError:
        # A file that is being written. The next look reads it whole.
        return set()
    return found


def evals_with_something(paths: Sequence[Path], session_id: str | None) -> list[str]:
    """The names of the evals that hold something for the session."""
    return [
        suite.name
        for suite in evals_with_folder(paths, "proposals", "requests")
        if waiting(suite, session_id)
    ]


def _is_connected(session_id: str) -> bool:
    # Asked as nobody: a look in the session's own name would keep its file fresh, and a
    # session that has ended would then never look gone.
    return any(agent.id == session_id for agent in connected_agents())


def wait(paths: Sequence[Path], session_id: str | None) -> list[str]:
    """Block until one of the evals holds something for the session, and give their names."""
    gone_since: float | None = None
    while True:
        if session_id is None or _is_connected(session_id):
            gone_since = None
            found = evals_with_something(paths, session_id)
            if found:
                return found
        else:
            gone_since = gone_since or time.monotonic()
            if time.monotonic() - gone_since > _GONE_SECS:
                raise SessionGoneError(f"The session {session_id} has ended")
        time.sleep(_POLL_SECS)
