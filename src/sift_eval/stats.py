"""Exact binomial interval and tests for `sift report`, on the standard library alone."""

from __future__ import annotations

import math
from collections.abc import Callable


def clopper_pearson(passes: int, trials: int, level: float) -> tuple[float, float] | None:
    """The exact two-sided interval for a pass probability, or None with no trials."""
    if trials == 0:
        return None
    tail = (1 - level) / 2
    low = 0.0 if passes == 0 else _solve(lambda p: _tail(p, passes, trials, trials) < tail)
    high = 1.0 if passes == trials else _solve(lambda p: _tail(p, 0, passes, trials) > tail)
    return low, high


def _tail(p: float, first: int, last: int, trials: int) -> float:
    """P(first <= X <= last) for X ~ Binomial(trials, p), with 0 < p < 1."""
    # In logs: math.comb(n, i) stops fitting in a float a little past n = 1000.
    log_p, log_q = math.log(p), math.log1p(-p)
    return math.fsum(
        math.exp(
            math.lgamma(trials + 1)
            - math.lgamma(i + 1)
            - math.lgamma(trials - i + 1)
            + i * log_p
            + (trials - i) * log_q
        )
        for i in range(first, last + 1)
    )


def _solve(is_below_root: Callable[[float], bool]) -> float:
    low, high = 0.0, 1.0
    for _ in range(50):
        mid = (low + high) / 2
        if is_below_root(mid):
            low = mid
        else:
            high = mid
    return (low + high) / 2


def sign_test(a_wins: int, b_wins: int) -> float:
    """Two-sided p of the exact sign test, ties already dropped."""
    n = a_wins + b_wins
    one_side = sum(math.comb(n, i) for i in range(min(a_wins, b_wins) + 1))
    return min(1.0, 2 * one_side / 2**n)


def fisher_exact(a_pass: int, a_not_pass: int, b_pass: int, b_not_pass: int) -> float:
    """Two-sided p of Fisher's exact test on a 2x2 table: the chance, with the margins
    fixed, of a table no more likely than this one."""
    a_total, b_total = a_pass + a_not_pass, b_pass + b_not_pass
    passes = a_pass + b_pass
    # Counts of tables, as whole numbers, so equally likely tables compare equal.
    ways = [
        math.comb(a_total, x) * math.comb(b_total, passes - x)
        for x in range(max(0, passes - b_total), min(a_total, passes) + 1)
    ]
    observed = math.comb(a_total, a_pass) * math.comb(b_total, b_pass)
    return sum(w for w in ways if w <= observed) / math.comb(a_total + b_total, passes)
