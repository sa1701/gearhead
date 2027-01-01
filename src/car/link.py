"""What GEARHEAD can do to a car, whether the car is simulated or real.

The diagnosis code only ever sees this interface. It never sees which fault a
simulated car was given, so it has to work the cause out from readings.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class RoadTest:
    """What the car reports after a 10 minute drive and a 10 minute idle."""
    codes: tuple[int, ...]
    peak_coolant_c: float   # as the engine computer sees it, not the true temperature
    trace: tuple[float | None, ...] = ()   # the same temperature every 30 s, None when the signal is out of range
    fan: tuple[bool, ...] = ()             # was the cooling fan running at those same moments


class CarLink(Protocol):
    def read_codes(self) -> tuple[int, ...]: ...
    def clear_codes(self) -> None: ...
    def road_test(self) -> RoadTest: ...
    def run_test(self, test_id: str) -> float | bool: ...
    def apply_fix(self, fix_id: str) -> None: ...
