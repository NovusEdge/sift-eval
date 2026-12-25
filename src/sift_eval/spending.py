"""The dollar limit of one `sift run` call."""

from __future__ import annotations

import threading
from collections.abc import Sequence

from sift_eval.models import ConfigSpec
from sift_eval.proc import check_not_stopped

# On Windows, Ctrl-C does not end a wait that has no time limit.
_LOOK_UP_SECS = 0.25
# Sums of dollar amounts such as 0.1 + 0.2 come out just above the limit they equal.
_ROUNDING_USD = 1e-9


class SpendingLimit:
    """Lets a trial start only while the call stays within its limit even if every running
    trial costs as much as its config allows.

    With no limit every trial starts at once.
    """

    def __init__(self, limit_usd: float | None) -> None:
        self.limit_usd = limit_usd
        self._spent_usd = 0.0
        self._reserved_usd: list[float] = []
        self._changed = threading.Condition()

    def reserve(self, trial_limit_usd: float | None) -> bool:
        """Wait until the trial fits. False when it cannot fit any more."""
        if self.limit_usd is None or trial_limit_usd is None:
            return True
        with self._changed:
            while True:
                check_not_stopped()
                committed = self._spent_usd + sum(self._reserved_usd)
                if committed + trial_limit_usd <= self.limit_usd + _ROUNDING_USD:
                    self._reserved_usd.append(trial_limit_usd)
                    return True
                if not self._reserved_usd:
                    return False
                # A running trial may end below its limit and leave room.
                self._changed.wait(_LOOK_UP_SECS)

    def settle(self, trial_limit_usd: float | None, cost_usd: float | None) -> None:
        """Replace a reservation with what the trial cost: its whole limit when nobody knows."""
        if self.limit_usd is None or trial_limit_usd is None:
            return
        with self._changed:
            self._reserved_usd.remove(trial_limit_usd)
            self._spent_usd += trial_limit_usd if cost_usd is None else max(cost_usd, 0.0)
            self._changed.notify_all()


def refuse_configs_without_a_limit(limit_usd: float | None, configs: Sequence[ConfigSpec]) -> None:
    """A trial with no limit of its own can spend any amount before it ends."""
    if limit_usd is None:
        return
    without = sorted({config.name for config in configs if config.max_cost_usd is None})
    if without:
        raise ValueError(
            "a cost limit for the whole run needs max_cost_usd in every config it runs; "
            f"missing in: {', '.join(without)}"
        )
