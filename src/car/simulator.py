"""A simulated Nissan Patrol Y61 cooling system and charge air sensor with a hidden fault.

Faults change physical quantities (resistance, voltage, heat flow, coolant level).
Codes and readings are then worked out from those quantities. Nothing here says
which test finds which fault: that knowledge lives in knowledge.py, and the two
files do not import each other.

From the manual (EC section, PDF pages 81 to 84, 115 to 123 and 124 to 127): the two
sensors' shared resistance and voltage table, thermostat opening temperature, cap relief pressure
and leak test pressure. Heat flows, the code thresholds and how badly each fault
behaves are ASSUMPTIONS chosen to be plausible. They are not measured from a car,
so a good score here does not show that GEARHEAD works on a real one.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from .link import RoadTest

BATTERY_V = 12.6
SUPPLY_V = 5.0
PULL_UP_KOHM = 1.05                     # fits the manual's voltage and resistance table
SENSOR_TABLE = [(-10, 9.2), (20, 2.5), (50, 0.84), (90, 0.248)]   # deg C, kOhm (mid values)
THERMOSTAT_OPENS_C = 82.0
THERMOSTAT_FULL_C = 95.0
CAP_RELIEF_KPA = 88.0
LEAK_TEST_KPA = 157.0

# Assumptions
AMBIENT_C = 38.0
FAN_ON_C = 95.0
OVERHEAT_CODE_C = 110.0
SENSOR_HIGH_V, SENSOR_LOW_V = 4.85, 0.10
HEAT_DRIVE_KW, HEAT_IDLE_KW = 35.0, 12.0
AIR_DRIVE, AIR_FAN, AIR_STILL = 1.0, 0.45, 0.05
HEAT_CAPACITY_KJ = 60.0
STEP_S = 5
TRACE_S = 30


@dataclass(frozen=True)
class Fault:
    name: str
    severity: float = 1.0        # 0 to 1
    intermittent: float = 0.0    # chance the fault is not showing at any one look


REPAIRS = {
    "repair_fan_supply": "fan_supply_open",
    "replace_fan_relay": "fan_relay_dead",
    "repair_fan_signal_wire": "fan_signal_open",
    "repair_fan_motor_wire": "fan_motor_wire_open",
    "replace_fan_motor": "fan_motor_dead",
    "repair_coolant_leak": "coolant_leak",
    "replace_radiator_cap": "cap_weak",
    "replace_thermostat": "thermostat_stuck",
    "clean_radiator": "radiator_blocked",
    "repair_head_gasket": "head_gasket",
    "replace_coolant_sensor": ("sensor_open", "sensor_reads_hot"),
    "repair_sensor_supply": "sensor_supply_open",
    "repair_sensor_ground": "sensor_ground_open",
    "replace_charge_sensor": "charge_sensor_open",
    "repair_charge_supply": "charge_supply_open",
    "repair_charge_ground": "charge_ground_open",
}


# Names for the demo page. The last three test its honesty: two it does not know, and no fault.
DEMO_FAULTS = {
    "fan_motor_dead": "Dead cooling fan motor",
    "fan_relay_dead": "Dead fan relay",
    "fan_supply_open": "Blown fan fuse",
    "fan_signal_open": "Broken fan signal wire",
    "fan_motor_wire_open": "Broken fan motor wire",
    "coolant_leak": "Coolant leak",
    "cap_weak": "Weak radiator cap",
    "thermostat_stuck": "Stuck thermostat",
    "radiator_blocked": "Blocked radiator",
    "head_gasket": "Leaking head gasket",
    "sensor_reads_hot": "Coolant sensor reading too hot",
    "sensor_open": "Dead coolant sensor",
    "sensor_supply_open": "Broken sensor supply wire",
    "sensor_ground_open": "Broken sensor ground wire",
    "charge_sensor_open": "Dead charge air temperature sensor",
    "charge_supply_open": "Broken charge air sensor supply wire",
    "charge_ground_open": "Broken charge air sensor ground wire",
    "water_pump_slip": "Worn water pump (GEARHEAD has not been taught this)",
    "ecm_fan_driver_dead": "Faulty engine computer (GEARHEAD has not been taught this)",
    "none": "Nothing wrong",
}


def sensor_kohm(temp_c: float) -> float:
    """Resistance at a temperature: straight lines on a log scale between table points."""
    table = SENSOR_TABLE
    for (t0, r0), (t1, r1) in zip(table, table[1:]):
        if temp_c <= t1 or t1 == table[-1][0]:
            share = (temp_c - t0) / (t1 - t0)
            return math.exp(math.log(r0) + share * (math.log(r1) - math.log(r0)))
    raise AssertionError("unreachable")


def temp_from_volts(volts: float) -> float:
    """What the engine computer believes the temperature is."""
    kohm = PULL_UP_KOHM * volts / (SUPPLY_V - volts)
    table = SENSOR_TABLE
    for (t0, r0), (t1, r1) in zip(table, table[1:]):
        if kohm >= r1 or t1 == table[-1][0]:
            share = (math.log(kohm) - math.log(r0)) / (math.log(r1) - math.log(r0))
            return t0 + share * (t1 - t0)
    raise AssertionError("unreachable")


class SimulatedCar:
    def __init__(self, faults: list[Fault], seed: int = 0):
        self.__faults = list(faults)
        self.__rng = random.Random(seed)
        self.__codes: set[int] = set()

    # --- the CarLink interface ---

    def read_codes(self) -> tuple[int, ...]:
        return tuple(sorted(self.__codes))

    def clear_codes(self) -> None:
        self.__codes.clear()

    def apply_fix(self, fix_id: str) -> None:
        cured = REPAIRS[fix_id]
        names = (cured,) if isinstance(cured, str) else cured
        self.__faults = [f for f in self.__faults if f.name not in names]

    def road_test(self) -> RoadTest:
        now = self.__showing()
        level = 1.0 - 0.4 * now.get("coolant_leak", 0)
        lost_per_run = (0.5 * now.get("coolant_leak", 0) + 0.8 * now.get("cap_weak", 0)
                        + 0.5 * now.get("head_gasket", 0))
        radiator = 1.0 - 0.65 * now.get("radiator_blocked", 0)
        flow = 1.0 - 0.75 * now.get("water_pump_slip", 0)
        max_open = 1.0 - 0.85 * now.get("thermostat_stuck", 0)
        extra_heat = 15.0 * now.get("head_gasket", 0)

        temp, peak_seen, codes, trace, fan_ran = 60.0, 0.0, set(), [], []
        if now.keys() & {"charge_sensor_open", "charge_supply_open", "charge_ground_open"}:
            codes.add(33)          # an open circuit holds the signal at 5 V
        steps = 20 * 60 // STEP_S
        for i in range(steps):
            volts = self.__sensor_volts(now, temp)
            sensor_bad = volts > SENSOR_HIGH_V or volts < SENSOR_LOW_V
            if i % (TRACE_S // STEP_S) == 0:
                trace.append(None if sensor_bad else round(temp_from_volts(volts), 1))
            if sensor_bad:
                codes.add(13)
                fan_wanted = True      # assumption: the fan runs when the sensor cannot be trusted
            else:
                seen = temp_from_volts(volts)
                peak_seen = max(peak_seen, seen)
                fan_wanted = seen >= FAN_ON_C
                if seen >= OVERHEAT_CODE_C:
                    codes.add(28)
            driving = i < steps // 2
            fan_on = fan_wanted and self.__fan_chain_ok(now)
            if i % (TRACE_S // STEP_S) == 0:
                fan_ran.append(fan_on)
            fan = AIR_FAN if fan_on else AIR_STILL
            air = AIR_DRIVE if driving else fan
            level = max(0.0, level - lost_per_run / steps)
            filled = min(1.0, max(0.05, (level - 0.3) / 0.5))
            opening = (temp - THERMOSTAT_OPENS_C) / (THERMOSTAT_FULL_C - THERMOSTAT_OPENS_C)
            opening = max(0.02, min(max_open, opening))
            heat_in = (HEAT_DRIVE_KW if driving else HEAT_IDLE_KW) + extra_heat
            heat_out = air * radiator * flow * opening * filled * (temp - AMBIENT_C)
            temp = min(135.0, temp + (heat_in - heat_out) * STEP_S / HEAT_CAPACITY_KJ)
        self.__codes |= codes
        return RoadTest(tuple(sorted(codes)), round(peak_seen + self.__rng.gauss(0, 0.5), 1),
                        tuple(trace), tuple(fan_ran))

    def run_test(self, test_id: str) -> float | bool:
        now, noise = self.__showing(), self.__rng.gauss
        broken = now.keys()
        if test_id == "fan_on_command":
            return self.__fan_chain_ok(now)
        if test_id == "fan_relay_supply_v":
            return round(abs(noise(0.05, 0.03)) if "fan_supply_open" in broken else noise(BATTERY_V, 0.15), 2)
        if test_id == "fan_motor_wire_continuity":
            return "fan_motor_wire_open" not in broken
        if test_id == "fan_signal_wire_continuity":
            return "fan_signal_open" not in broken
        if test_id == "fan_relay_switches":
            return "fan_relay_dead" not in broken
        if test_id == "fan_motor_runs_on_battery":
            return "fan_motor_dead" not in broken
        if test_id == "cooling_pressure_hold_kpa":
            drop = 90 * now.get("coolant_leak", 0) + 50 * now.get("head_gasket", 0)
            return round(LEAK_TEST_KPA - drop + noise(0, 1.0), 1)
        if test_id == "cap_relief_kpa":
            return round(CAP_RELIEF_KPA * (1 - 0.7 * now.get("cap_weak", 0)) + noise(0, 2.0), 1)
        if test_id == "thermostat_opening_c":
            return round(THERMOSTAT_OPENS_C + 25 * now.get("thermostat_stuck", 0) + noise(0, 0.8), 1)
        if test_id == "both_hoses_hot":     # judged by hand, so it is wrong now and then
            poor_flow = max(now.get("thermostat_stuck", 0), now.get("water_pump_slip", 0)) > 0.5
            return poor_flow if self.__rng.random() < 0.08 else not poor_flow
        if test_id == "radiator_clear":     # a partly blocked core is easy to miss by eye
            blocked = now.get("radiator_blocked", 0)
            return not (self.__rng.random() < blocked)
        if test_id == "coolant_level_ok":
            low = max(now.get("coolant_leak", 0), now.get("cap_weak", 0), now.get("head_gasket", 0))
            return not (self.__rng.random() < low)
        if test_id == "combustion_gas_absent":
            return not (self.__rng.random() < 0.95 * (now.get("head_gasket", 0) > 0))
        if test_id == "sensor_kohm_at_90c":
            if "sensor_open" in broken:
                return 9999.0
            return round(sensor_kohm(90) * self.__sensor_drift(now) * noise(1, 0.01), 3)
        if test_id == "sensor_supply_v":
            return round(abs(noise(0.05, 0.03)) if "sensor_supply_open" in broken else noise(SUPPLY_V, 0.05), 2)
        if test_id == "sensor_ground_continuity":
            return "sensor_ground_open" not in broken
        if test_id == "charge_sensor_kohm_at_20c":
            return 9999.0 if "charge_sensor_open" in broken else round(sensor_kohm(20) * noise(1, 0.01), 2)
        if test_id == "charge_supply_v":
            return round(abs(noise(0.05, 0.03)) if "charge_supply_open" in broken else noise(SUPPLY_V, 0.05), 2)
        if test_id == "charge_ground_continuity":
            return "charge_ground_open" not in broken
        raise KeyError(f"This car has no test called {test_id!r}")

    # --- hidden state ---

    def __showing(self) -> dict[str, float]:
        """The faults that show at this moment. An intermittent one may be hiding."""
        return {f.name: f.severity for f in self.__faults if self.__rng.random() >= f.intermittent}

    @staticmethod
    def __sensor_drift(now: dict[str, float]) -> float:
        return 1.0 - 0.65 * now.get("sensor_reads_hot", 0)

    def __sensor_volts(self, now: dict[str, float], temp_c: float) -> float:
        if now.keys() & {"sensor_open", "sensor_supply_open", "sensor_ground_open"}:
            return SUPPLY_V
        kohm = sensor_kohm(temp_c) * self.__sensor_drift(now)
        return SUPPLY_V * kohm / (kohm + PULL_UP_KOHM)

    @staticmethod
    def __fan_chain_ok(now: dict[str, float]) -> bool:
        return not now.keys() & {"fan_supply_open", "fan_relay_dead", "fan_signal_open",
                                 "fan_motor_wire_open", "fan_motor_dead", "ecm_fan_driver_dead"}
