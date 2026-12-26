"""What a person asks an agent for before there is a proposal, one JSON file each.

Written by `sift serve` and `sift mcp` like proposals, and under the same lock.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from sift_eval import proposals
from sift_eval.agent_activity import ToolCall, has_left
from sift_eval.canvas_file import CARD_ID_PREFIX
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
    _Saved,
    _saved_file,
    _WithId,
    addressee,
    connected_ids,
    may_take,
)
from sift_eval.store import atomic_write_json, make_trial_id, utc_now_iso

_FOLDER = "requests"
_MAX_PAGE_CHARS = 2_000
# This many identical results in a row from one call, and its agent counts as stuck.
STUCK_AFTER = 5
# This many, and the request it holds is taken back from it.
TAKEN_BACK_AFTER = 20

RequestState = Literal["asked", "taken", "answered", "declined", "withdrawn"]


class StuckCall(_Saved):
    """A call that the holder keeps making and that keeps returning the same."""

    tool: str
    about: dict[str, str]
    times: int = Field(description="How many results in a row have been the same")
    since: str = Field(description="When the holder was first seen to be stuck")


class NotDone(_Saved):
    """The cards of a request that the agent closed without a proposal naming them."""

    cards: list[str]
    at: str
    reason: str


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
    calls: int = Field(default=0, description="Calls the holder has made since it took it")
    last_call_at: str | None = Field(default=None, description="When the latest of them was")
    stuck: StuckCall | None = Field(
        default=None, description="Set while the holder repeats a call to no effect"
    )
    taken_back_from: list[AgentSession] = Field(
        default=[],
        description="The sessions it was taken back from, for repeating a call to no effect. "
        "None of them is given it again",
    )
    not_done: NotDone | None = Field(
        default=None,
        description="The canvas cards of the request that no proposal names, set when the "
        "agent closed it",
    )

    @property
    def is_open(self) -> bool:
        return self.state in ("asked", "taken")


def _file_of(suite: SuiteSpec, request_id: str) -> Path:
    return _saved_file(suite, _FOLDER, request_id, "request")


def _write(suite: SuiteSpec, request: AgentRequest) -> None:
    # An older sift refuses a file with a field it does not know, so these are left out
    # until they say something.
    later_fields = ("calls", "last_call_at", "stuck", "taken_back_from", "not_done")
    unset = {name for name in later_fields if not getattr(request, name)}
    atomic_write_json(_file_of(suite, request.id), request.model_dump(exclude=unset))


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
    request.stuck = None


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
    if any(session.id == session_id for session in request.taken_back_from):
        return False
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


def card_ids(request: AgentRequest) -> list[str]:
    """The canvas cards the person picked. A stage or the whole canvas is no card."""
    named = (
        pick.name
        for pick in request.picks
        if pick.kind == "canvas" and pick.name and pick.name.startswith(CARD_ID_PREFIX)
    )
    return list(dict.fromkeys(named))


def unanswered_cards(request: AgentRequest, saved: Sequence[Proposal]) -> list[str]:
    """The request's cards that no proposal revised since it was asked names."""
    named = {
        card.id
        for proposal in saved
        if proposal.state != "withdrawn"
        and proposal.revisions[-1].created_at >= request.created_at
        for card in proposal.revisions[-1].cards
    }
    return [card_id for card_id in card_ids(request) if card_id not in named]


def decline(
    suite: SuiteSpec, request_id: str, reason: str, *, agent: str, agent_id: str | None = None
) -> AgentRequest:
    """Close a request without a proposal, or close what proposals left of its cards."""
    reason = _checked_text(reason, "reason")
    # Read before the lock: reading a proposal can take the same lock to settle an acceptance.
    saved = proposals.list_proposals(suite)[0]
    with _changing(suite, request_id) as request:
        left = unanswered_cards(request, saved)
        if request.state == "answered" and left and request.not_done is None:
            _require_yours(request, agent_id)
        else:
            _require_open(request)
            _require_yours(request, agent_id)
            _end(request, "declined")
            _hold(request, agent, agent_id)
            request.reason = reason
        if left:
            request.not_done = NotDone(cards=left, at=utc_now_iso(), reason=reason)
    return request


def new_ids(suite: SuiteSpec, agent_id: str | None) -> list[str]:
    """The requests that the session's next call is given. With no session, any agent's."""
    return [request.id for request in open_requests(suite) if _is_free_for(request, agent_id)]


def has_new(suite: SuiteSpec, agent_id: str | None) -> bool:
    return bool(new_ids(suite, agent_id))


def _hold(request: AgentRequest, agent: str, agent_id: str | None) -> None:
    if request.agent_id != agent_id:
        request.calls, request.last_call_at, request.stuck = 0, None, None
    request.agent, request.agent_id = agent, agent_id


def _take(request: AgentRequest, agent: str, agent_id: str | None) -> None:
    _hold(request, agent, agent_id)
    request.state = "taken"


def held_ids(suite: SuiteSpec, agent_id: str) -> list[str]:
    return [request.id for request in open_requests(suite) if request.agent_id == agent_id]


def _take_back(request: AgentRequest, session: AgentSession) -> None:
    """Free it for another session. This one can still answer it, and is not given it again."""
    request.state = "asked"
    request.agent, request.agent_id = None, None
    request.calls, request.last_call_at, request.stuck = 0, None, None
    request.taken_back_from.append(session)
    # Addressed to the one that gave it nothing, it would wait for that one for good.
    if request.to is not None and request.to.id == session.id:
        request.to = None


def count_call(
    suite: SuiteSpec, request_id: str, session: AgentSession, call: ToolCall
) -> AgentRequest:
    """Count a call on a request that its agent held when it made it."""
    with _changing(suite, request_id) as request:
        # Taken over by another session during the call.
        if request.agent_id != session.id:
            return request
        request.calls += 1
        request.last_call_at = call.at
        times = call.unchanged + 1
        if times >= TAKEN_BACK_AFTER:
            _take_back(request, session)
        elif times >= STUCK_AFTER:
            since = request.stuck.since if request.stuck else call.at
            request.stuck = StuckCall(tool=call.tool, about=call.about, times=times, since=since)
        else:
            request.stuck = None
    return request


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
    propose: Callable[..., Proposal] = proposals.propose_change,
    **change: Any,
) -> Proposal:
    """`propose` as the answer to a request, which the thread then holds."""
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
    proposal = propose(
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
