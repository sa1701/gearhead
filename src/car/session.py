"""The closed loop: read codes, test, fix, then read the car again to confirm.

A fix only counts as confirmed when the codes are cleared, the car is driven, and the
fault does not come back. If it does come back, GEARHEAD admits the fix was wrong and
looks for a second fault.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from . import planner
from .knowledge import CAUSES, CHECKS, CODES, SOURCE_FILE
from .link import CarLink

MAX_FIXES = 3
ROUNDS = 2          # times through the checks before giving up
MAX_ROUNDS = 4      # more looks are allowed while they are cheap, for a fault that comes and goes
CHEAP_MINUTES = 320  # total work after which there is no third or fourth look
Chooser = Callable[[dict[str, float], list[str]], str]


@dataclass
class Result:
    status: str                       # "fixed", "not_sure" or "no_fault"
    cause: str | None = None          # the cause whose fix was confirmed
    fixes_tried: list[str] = field(default_factory=list)
    checks_run: list[str] = field(default_factory=list)
    minutes: int = 0
    log: list[dict] = field(default_factory=list)


def _page(page: int) -> dict:
    return {"source_file": SOURCE_FILE, "page": page}


def _odds(beliefs: dict[str, float]) -> dict[str, float]:
    """How likely each cause looks at this point, for showing the reasoning. Tiny odds are left out."""
    return {cause: round(belief, 3) for cause, belief in beliefs.items() if belief >= 0.0005}


def _checks_for(codes: tuple[int, ...]) -> list[str]:
    """The checks that could explain these codes. Testing anything else only costs time."""
    wanted = {check_id for cause in CAUSES.values() if cause.code in codes for check_id in cause.fails}
    return [check_id for check_id in CHECKS if check_id in wanted]


def _second_look(codes: tuple[int, ...], seen: dict[str, bool], repaired: list[str]) -> list[str]:
    """What to check again when everything was checked and nothing was proven.

    The quickest check for each cause comes first: if the fan runs, its five parts need no
    second test. Once a check has looked bad, the causes it points to get their own check.
    """
    wanted = set()
    for name, cause in CAUSES.items():
        if cause.code in codes and name not in repaired:
            suspect = any(not seen.get(check_id, True) for check_id in cause.fails)
            wanted.add(planner.own_check(name) if suspect else min(cause.fails, key=lambda c: CHECKS[c].minutes))
    return [check_id for check_id in CHECKS if check_id in wanted and seen.get(check_id, True)]


def _ready_to_repair(beliefs: dict[str, float], bad: set[str], sure_at: float) -> str | None:
    """The cause to repair now, or None. A part is only repaired if its own check looked bad.

    Being the last one left is not enough: the real fault may be something not on the list.
    Once a check has failed, only the causes that can make it fail are compared.
    """
    for cause, belief in sorted(beliefs.items(), key=lambda item: -item[1]):
        if cause == planner.UNKNOWN or belief == 0:
            continue
        own = planner.own_check(cause)
        rivals = sum(beliefs[other] for other, known in CAUSES.items() if own in known.fails)
        if own in bad and belief >= sure_at * rivals:
            return cause
    return None


def diagnose(car: CarLink, choose: Chooser = planner.best_check, sure_at: float = planner.SURE_AT) -> Result:
    result = Result(status="not_sure")
    codes = car.read_codes() or car.road_test().codes
    if not codes:
        result.status = "no_fault"
        result.log.append({"step": "codes", "text": "No codes stored, and none after a road test."})
        return result
    result.log.append({"step": "codes", "text": "; ".join(f"Code {c}: {CODES.get(c, 'not known')}" for c in codes)})

    beliefs, left, seen, rounds = planner.start(codes), _checks_for(codes), {}, 1
    looked: set[str] = set()      # checks done in this round
    result.log[-1]["odds"] = _odds(beliefs)
    while len(result.fixes_tried) < MAX_FIXES:
        cause = _ready_to_repair(beliefs, {c for c, ok in seen.items() if not ok}, sure_at)
        if cause is None:
            if not left:
                again = _second_look(codes, seen, result.fixes_tried)
                cheap = result.minutes + sum(CHECKS[c].minutes for c in again) <= CHEAP_MINUTES
                if not again or rounds >= (MAX_ROUNDS if cheap else ROUNDS):
                    break
                rounds += 1      # a fault that comes and goes may have been hiding, so look again
                left, looked = again, set()
                beliefs = planner.start(codes, result.fixes_tried)
                for check_id, ok in seen.items():
                    if not ok:
                        beliefs = planner.update(beliefs, check_id, ok)
                result.log.append({"step": "again", "text": "Nothing proven yet. Checking again in case the fault comes and goes.",
                                   "odds": _odds(beliefs)})
            check_id = choose(beliefs, left)
            left.remove(check_id)
            check, reading = CHECKS[check_id], car.run_test(check_id)
            ok = seen[check_id] = check.is_ok(reading)
            beliefs = planner.update(beliefs, check_id, ok)
            looked.add(check_id)
            if rounds > 1 and not ok:
                left += [c for c in _second_look(codes, seen, result.fixes_tried) if c not in looked and c not in left]
            result.checks_run.append(check_id)
            result.minutes += check.minutes
            result.log.append({"step": "check", "id": check_id, "text": check.label, "reading": reading,
                               "unit": check.unit, "ok": ok, "warning": check.warning,
                               "low": check.low, "high": check.high, "minutes": check.minutes,
                               "odds": _odds(beliefs), **_page(check.page)})
            continue

        known, belief = CAUSES[cause], beliefs[cause]
        car.apply_fix(known.fix)
        car.clear_codes()
        result.fixes_tried.append(cause)
        after = car.road_test()
        cured = not after.codes
        result.log.append({"step": "fix", "cause": cause, "text": known.fix_label, "because": known.label,
                           "belief": round(belief, 3), "confirmed": cured,
                           "peak_coolant_c": after.peak_coolant_c, "trace": list(after.trace),
                           "fan": list(after.fan), **_page(known.page)})
        if cured:
            result.status, result.cause = "fixed", cause
            return result
        # Still not right, so there may be a second fault. Keep the readings this part could
        # not have caused, and take the others again now that it is repaired.
        codes, rounds = after.codes, 1
        seen = {c: ok for c, ok in seen.items() if c not in known.fails}
        left = [c for c in _checks_for(codes) if c not in seen]
        beliefs = planner.start(codes, result.fixes_tried)
        for check_id, ok in seen.items():
            beliefs = planner.update(beliefs, check_id, ok)
        result.log[-1]["odds"] = _odds(beliefs)
    result.log.append({"step": "stop", "text": "The checks do not prove a cause I know. "
                                               "I am not going to guess at a repair."})
    return result
