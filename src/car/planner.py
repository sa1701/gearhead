"""Work out the cause by choosing the check that tells us most per minute.

It keeps a probability for every cause, plus one for "something not on my list".
After each reading the probabilities are updated with Bayes' rule. The next check is
the one expected to remove the most uncertainty for the time it takes.
"""
from __future__ import annotations

import math
from collections.abc import Iterable

from .knowledge import CAUSES, CHECKS

UNKNOWN = "unknown"
UNKNOWN_PRIOR = 0.05
UNKNOWN_FAILS = 0.15       # how often an unlisted fault makes any one check look bad
OTHER_CODE_WEIGHT = 0.01   # a cause that belongs to a code we did not see
SURE_AT = 0.90
SETUP_MINUTES = 2          # so a very quick check is not treated as free


def start(codes: Iterable[int], repaired: Iterable[str] = ()) -> dict[str, float]:
    """Starting beliefs: every cause of a stored code is equally likely, except parts already repaired."""
    codes = set(codes)
    weights = {name: 1.0 if cause.code in codes else OTHER_CODE_WEIGHT for name, cause in CAUSES.items()}
    weights.update({name: 0.0 for name in repaired})
    total = sum(weights.values())
    beliefs = {name: (1 - UNKNOWN_PRIOR) * w / total for name, w in weights.items()}
    beliefs[UNKNOWN] = UNKNOWN_PRIOR
    return beliefs


def chance_it_fails(check_id: str, cause: str) -> float:
    if cause == UNKNOWN:
        return UNKNOWN_FAILS
    check = CHECKS[check_id]
    return 1 - check.miss if check_id in CAUSES[cause].fails else check.false_alarm


def update(beliefs: dict[str, float], check_id: str, ok: bool) -> dict[str, float]:
    """Beliefs after seeing one check pass or fail."""
    weighed = {}
    for cause, belief in beliefs.items():
        fails = chance_it_fails(check_id, cause)
        weighed[cause] = belief * ((1 - fails) if ok else fails)
    total = sum(weighed.values())
    return {cause: w / total for cause, w in weighed.items()}


def uncertainty(beliefs: dict[str, float]) -> float:
    return -sum(b * math.log2(b) for b in beliefs.values() if b > 0)


def value_per_minute(beliefs: dict[str, float], check_id: str) -> float:
    """Expected drop in uncertainty from a check, per minute it takes."""
    p_fail = sum(b * chance_it_fails(check_id, c) for c, b in beliefs.items())
    after = (p_fail * uncertainty(update(beliefs, check_id, ok=False))
             + (1 - p_fail) * uncertainty(update(beliefs, check_id, ok=True)))
    return (uncertainty(beliefs) - after) / (CHECKS[check_id].minutes + SETUP_MINUTES)


def best_check(beliefs: dict[str, float], left: list[str]) -> str:
    return max(left, key=lambda check_id: value_per_minute(beliefs, check_id))


def own_check(cause: str) -> str:
    """The check that best proves this cause: shared with the fewest others, then the most trustworthy."""
    shared = lambda check_id: sum(check_id in other.fails for other in CAUSES.values())
    return min(CAUSES[cause].fails, key=lambda check_id: (shared(check_id), CHECKS[check_id].false_alarm))


def points_to_one_cause(check_id: str) -> bool:
    """True if a bad result can only mean one part on the list."""
    return sum(check_id in cause.fails for cause in CAUSES.values()) == 1


def leader(beliefs: dict[str, float]) -> tuple[str, float]:
    return max(beliefs.items(), key=lambda item: item[1])
