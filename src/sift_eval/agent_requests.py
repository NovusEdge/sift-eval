"""What a person asks an agent for before there is a proposal, one JSON file each.

Written by `sift serve` and `sift mcp` like proposals, and under the same lock.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from sift_eval import proposals
from sift_eval.models import SuiteSpec
from sift_eval.picks import Pick
from sift_eval.proposals import (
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
    suite: SuiteSpec, text: str, *, picks: Sequence[Pick] = (), page: str = ""
) -> AgentRequest:
    request = AgentRequest(
        id=make_trial_id(),
        created_at=utc_now_iso(),
        text=_checked_text(text, "request"),
        page=page[:_MAX_PAGE_CHARS],
        picks=_checked_picks(suite, picks),
    )
    with _locked(suite):
        _write(suite, request)
    return request


def withdraw(suite: SuiteSpec, request_id: str) -> AgentRequest:
    with _changing(suite, request_id) as request:
        _end(request, "withdrawn")
    return request


def decline(suite: SuiteSpec, request_id: str, reason: str, *, agent: str) -> AgentRequest:
    reason = _checked_text(reason, "reason")
    with _changing(suite, request_id) as request:
        _end(request, "declined")
        request.agent, request.reason = agent, reason
    return request


def has_new(suite: SuiteSpec) -> bool:
    return any(request.state == "asked" for request in open_requests(suite))


def take_new(suite: SuiteSpec, agent: str) -> list[AgentRequest]:
    """Those that no agent has been given yet. They count as given to `agent` now."""
    taken = []
    for waiting in open_requests(suite):
        if waiting.state != "asked":
            continue
        try:
            with _changing(suite, waiting.id) as request:
                if request.state != "asked":
                    continue
                request.state, request.agent = "taken", agent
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
    sentence: str | None = None,
    proposal_id: str | None = None,
    **change: Any,
) -> Proposal:
    """`proposals.propose_change` as the answer to a request, which the thread then holds."""
    request = _read_saved(_file_of(suite, request_id), AgentRequest, "request")
    _require_open(request)
    asked = ThreadEntry(
        at=request.created_at,
        author="person",
        event="asked",
        text=request.text,
        picks=request.picks,
        # An agent that read it from a list was never handed it.
        delivered_at=request.delivered_at or utc_now_iso(),
    )
    if proposal_id is None:
        sentence = sentence or request.text
    proposal = proposals.propose_change(
        suite, agent=agent, sentence=sentence, proposal_id=proposal_id, asked=asked, **change
    )
    with _changing(suite, request_id) as request:
        # The person can have withdrawn it during the preview. The proposal then stands alone.
        if request.is_open:
            _end(request, "answered")
            request.agent, request.proposal_id = agent, proposal.id
    return proposal
