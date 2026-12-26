"""What a person picked on a page of `sift serve`, to go with what they write to an agent."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from sift_eval.check_answers import TrialName


class PickedTrial(TrialName):
    verdict: str | None = None
    """What the page showed. The trial can have been graded again since."""
    reason: str | None = None
    """The check that failed, or what else ended it."""


class Pick(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["trials", "finding", "check", "task", "config", "lines", "text", "canvas"]
    """The text of a `canvas` pick is the person's own words."""
    title: str = Field(max_length=500)
    """What the person sees, with `detail`, where the pick is shown again."""
    detail: str = Field(default="", max_length=500)
    trials: list[PickedTrial] = Field(default=[], max_length=300)
    name: str | None = None
    """Of the check, task or config."""
    path: str | None = None
    """The file that `lines` are of. `text` holds them."""
    first_line: int | None = None
    last_line: int | None = None
    revision: int | None = None
    """The revision of the proposal whose diff the lines are in, from 1."""
    text: str | None = Field(default=None, max_length=10_000)

    def for_agent(self) -> dict[str, Any]:
        if self.kind != "text":
            return self.model_dump(exclude_defaults=True)
        # Text on a page can be a trial's own, and the title quotes it.
        return {"kind": "text", "detail": self.detail, "from_the_trial": self.text}
