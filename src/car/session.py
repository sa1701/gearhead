"""The closed loop: read codes, test, fix, then read the car again to confirm.

A fix only counts as confirmed when the codes are cleared, the car is driven, and the
fault does not come back. If it does come back, GEARHEAD admits the fix was wrong and
carries on with what it has learned.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from . import planner
from .knowledge import CAUSES, CHECKS, CODES, SOURCE_FILE
from .link import CarLink

MAX_FIXES = 3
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


def diagnose(car: CarLink, choose: Chooser = planner.best_check, sure_at: float = planner.SURE_AT) -> Result:
    result = Result(status="not_sure")
    codes = car.read_codes() or car.road_test().codes
    if not codes:
        result.status = "no_fault"
        result.log.append({"step": "codes", "text": "No codes stored, and none after a road test."})
        return result
    result.log.append({"step": "codes", "text": "; ".join(f"Code {c}: {CODES.get(c, 'not known')}" for c in codes)})

    beliefs = planner.start(codes)
    left = list(CHECKS)
    while len(result.fixes_tried) < MAX_FIXES:
        cause, belief = planner.leader(beliefs)
        if belief < sure_at and left:
            check_id = choose(beliefs, left)
            left.remove(check_id)
            check, reading = CHECKS[check_id], car.run_test(check_id)
            ok = check.is_ok(reading)
            beliefs = planner.update(beliefs, check_id, ok)
            result.checks_run.append(check_id)
            result.minutes += check.minutes
            result.log.append({"step": "check", "id": check_id, "text": check.label, "reading": reading,
                               "unit": check.unit, "ok": ok, "warning": check.warning, **_page(check.page)})
            continue
        if cause == planner.UNKNOWN or belief < sure_at:
            result.log.append({"step": "stop", "text": "The checks do not point to one cause I know. "
                                                       "I am not going to guess at a repair."})
            return result

        known = CAUSES[cause]
        car.apply_fix(known.fix)
        car.clear_codes()
        result.fixes_tried.append(cause)
        after = car.road_test()
        cured = not after.codes
        result.log.append({"step": "fix", "cause": cause, "text": known.fix_label, "because": known.label,
                           "belief": round(belief, 3), "confirmed": cured,
                           "peak_coolant_c": after.peak_coolant_c, **_page(known.page)})
        if cured:
            result.status, result.cause = "fixed", cause
            return result
        beliefs = planner.rule_out(beliefs, cause)
    return result
