"""A canvas card's state, worked out from the proposals and requests that name it.

The UI works the same states out in `ui/src/screens/eval/canvas/cardStates.ts`; both run
the cases in `cardStateCases.json`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from sift_eval.agent_requests import AgentRequest
from sift_eval.proposals import Proposal, State

CardStateName = Literal["rough", "proposed", "sent_back", "rejected", "not_done", "folded"]

# A withdrawn proposal is absent: it says nothing about its cards.
_SHOWN: dict[State, CardStateName] = {
    "open": "proposed",
    "sent_back": "sent_back",
    "rejected": "rejected",
    "accepted": "folded",
}


@dataclass(frozen=True)
class Naming:
    """The cards one proposal's latest revision names."""

    proposal_id: str
    state: State
    at: str
    cards: frozenset[str]


@dataclass(frozen=True)
class Closing:
    """The cards of a request that the agent closed without a proposal naming them."""

    at: str
    cards: frozenset[str]


@dataclass(frozen=True)
class CardState:
    state: CardStateName
    proposal: str | None = None


def card_state(card_id: str, namings: Sequence[Naming], closings: Sequence[Closing]) -> CardState:
    # Times are whole seconds. A closing is written after the proposals it read, so it wins
    # a tie with one; between two proposals the later id wins.
    events = [
        ((naming.at, 0, naming.proposal_id), CardState(_SHOWN[naming.state], naming.proposal_id))
        for naming in namings
        if card_id in naming.cards and naming.state in _SHOWN
    ]
    events += [
        ((closing.at, 1, ""), CardState("not_done"))
        for closing in closings
        if card_id in closing.cards
    ]
    if not events:
        return CardState("rough")
    return max(events, key=lambda event: event[0])[1]


def namings_of(saved: Sequence[Proposal]) -> list[Naming]:
    return [
        Naming(
            proposal.id,
            proposal.state,
            proposal.revisions[-1].created_at,
            frozenset(card.id for card in proposal.revisions[-1].cards),
        )
        for proposal in saved
    ]


def closings_of(requests: Sequence[AgentRequest]) -> list[Closing]:
    return [
        Closing(request.not_done.at, frozenset(request.not_done.cards))
        for request in requests
        if request.not_done is not None
    ]
