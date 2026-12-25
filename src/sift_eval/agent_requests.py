"""What a person asks an agent for before there is a proposal, one JSON file each.

Written by `sift serve` and `sift mcp` like proposals, and under the same lock.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from sift_eval import proposals
from sift_eval.agent_activity import has_left
from sift_eval.models import SuiteSpec
from sift_eval.picks import Pick
from sift_eval.proposals import (
    AgentSession,
    Proposal,
    ProposalConflictError,
    ProposalNotFoundError,
    ProposalUnreadableError,
    ThreadEntry,
    _checked_picks,
    _checked_text,
    _locked,
    _read_saved,
    _saved_file,
    _WithId,
    addressee,
    connected_ids,
    may_take,
)
from sift_eval.store import atomic_write_json, make_trial_id, utc_now_iso

_FOLDER = "requests"
_MAX_PAGE_CHARS = 2_000

RequestState = Literal["asked", "taken", "answered", "declined", "withdrawn"]


class AgentRequest(_WithId):
    schema_version: Literal[1] = 1
    created_at: str
    text: str
    page: str = ""
    """The screen it was written on, with its filters, as a path inside the eval."""
    picks: list[Pick] = Field(default=[])
    state: RequestState = "asked"
    agent: str | None = None
    """The one that was given it, or that answered."""
    agent_id: str | None = None
    """Its session. The request is free again when that one disconnects."""
    to: AgentSession | None = None
    """The session the person addressed it to."""
    delivered_at: str | None = None
    ended_at: str | None = None
    reason: str = ""
    """Why the agent declined."""
    proposal_id: str | None = None

    @property
    def is_open(self) -> bool:
        return self.state in ("asked", "taken")


def _file_of(suite: SuiteSpec, request_id: str) -> Path:
    return _saved_file(suite, _FOLDER, request_id, "request")


def _write(suite: SuiteSpec, request: AgentRequest) -> None:
    atomic_write_json(_file_of(suite, request.id), request.model_dump())


@contextmanager
def _changing(suite: SuiteSpec, request_id: str) -> Iterator[AgentRequest]:
    """The request as it is now, written back when the block ends without an error."""
    with _locked(suite):
        request = _read_saved(_file_of(suite, request_id), AgentRequest, "request")
        yield request
        _write(suite, request)


def _require_open(request: AgentRequest) -> None:
    if not request.is_open:
        raise ProposalConflictError(f"The request is already {request.state}")


def _end(request: AgentRequest, state: RequestState) -> None:
    _require_open(request)
    request.state = state
    request.ended_at = utc_now_iso()


def _owner(request: AgentRequest, connected: Collection[str]) -> str | None:
    """The session that holds it, while that one is connected, else the one it is addressed to."""
    if request.agent_id in connected:
        return request.agent_id
    return request.to.id if request.to else None


def is_yours(request: AgentRequest, session_id: str | None, connected: Collection[str]) -> bool:
    """Whether this session may answer it."""
    return may_take(session_id, connected, _owner(request, connected))


def _is_free_for(request: AgentRequest, session_id: str | None) -> bool:
    """Whether the next call of this session is given it."""
    connected = connected_ids(session_id)
    if request.state == "taken":
        # Without a session id, as in an old file, nobody can tell whether the holder left.
        if request.agent_id is None or not has_left(request.agent_id, connected):
            return False
    elif request.state != "asked":
        return False
    return is_yours(request, session_id, connected)


def _require_yours(request: AgentRequest, session_id: str | None) -> None:
    connected = connected_ids(session_id)
    if is_yours(request, session_id, connected):
        return
    held = request.agent_id in connected or request.to is None
    name = request.agent if held else request.to.client
    raise ProposalConflictError(
        f"The request is for {name}, in another session that is connected. Leave it to that agent."
    )


def list_requests(suite: SuiteSpec) -> tuple[list[AgentRequest], list[str]]:
    """The requests, newest first, and what is wrong with each file that holds none."""
    found: list[AgentRequest] = []
    unreadable: list[str] = []
    # An id starts with the time it was made.
    for path in sorted((suite.root_dir / _FOLDER).glob("*.json"), reverse=True):
        try:
            found.append(_read_saved(path, AgentRequest, "request"))
        except ProposalNotFoundError:
            continue
        except ProposalUnreadableError as exc:
            unreadable.append(str(exc))
    return found, unreadable


def open_requests(suite: SuiteSpec) -> list[AgentRequest]:
    """Those that nobody has answered, oldest first."""
    return [request for request in reversed(list_requests(suite)[0]) if request.is_open]


def ask(
    suite: SuiteSpec,
    text: str,
    *,
    picks: Sequence[Pick] = (),
    page: str = "",
    to: str | None = None,
) -> AgentRequest:
    request = AgentRequest(
        id=make_trial_id(),
        created_at=utc_now_iso(),
        text=_checked_text(text, "request"),
        page=page[:_MAX_PAGE_CHARS],
        picks=_checked_picks(suite, picks),
        to=addressee(to),
    )
    with _locked(suite):
        _write(suite, request)
    return request


def withdraw(suite: SuiteSpec, request_id: str) -> AgentRequest:
    with _changing(suite, request_id) as request:
        _end(request, "withdrawn")
    return request


def decline(
    suite: SuiteSpec, request_id: str, reason: str, *, agent: str, agent_id: str | None = None
) -> AgentRequest:
    reason = _checked_text(reason, "reason")
    with _changing(suite, request_id) as request:
        _require_open(request)
        _require_yours(request, agent_id)
        _end(request, "declined")
        request.agent, request.agent_id, request.reason = agent, agent_id, reason
    return request


def has_new(suite: SuiteSpec, agent_id: str | None) -> bool:
    return any(_is_free_for(request, agent_id) for request in open_requests(suite))


def _take(request: AgentRequest, agent: str, agent_id: str | None) -> None:
    request.state, request.agent, request.agent_id = "taken", agent, agent_id


def take_new(suite: SuiteSpec, agent: str, agent_id: str | None = None) -> list[AgentRequest]:
    """Those that nobody holds and this session may have. They count as given to it now."""
    taken = []
    for waiting in open_requests(suite):
        if not _is_free_for(waiting, agent_id):
            continue
        try:
            with _changing(suite, waiting.id) as request:
                if not _is_free_for(request, agent_id):
                    continue
                _take(request, agent, agent_id)
                request.delivered_at = utc_now_iso()
        except (OSError, ProposalConflictError, ProposalNotFoundError, ProposalUnreadableError):
            # Left for a later call, so that the others marked by now are not lost.
            continue
        taken.append(request)
    return taken


def propose_for(
    suite: SuiteSpec,
    request_id: str,
    *,
    agent: str,
    agent_id: str | None = None,
    sentence: str | None = None,
    proposal_id: str | None = None,
    **change: Any,
) -> Proposal:
    """`proposals.propose_change` as the answer to a request, which the thread then holds."""
    # Taken before the preview, so that no other session is given it meanwhile.
    with _changing(suite, request_id) as request:
        _require_open(request)
        _require_yours(request, agent_id)
        _take(request, agent, agent_id)
        request.delivered_at = request.delivered_at or utc_now_iso()
    asked = ThreadEntry(
        at=request.created_at,
        author="person",
        event="asked",
        text=request.text,
        picks=request.picks,
        delivered_at=request.delivered_at,
    )
    if proposal_id is None:
        sentence = sentence or request.text
    proposal = proposals.propose_change(
        suite,
        agent=agent,
        agent_id=agent_id,
        sentence=sentence,
        proposal_id=proposal_id,
        asked=asked,
        **change,
    )
    with _changing(suite, request_id) as request:
        # The person can have withdrawn it during the preview. The proposal then stands alone.
        if request.is_open:
            _end(request, "answered")
            request.agent, request.agent_id = agent, agent_id
            request.proposal_id = proposal.id
    return proposal
