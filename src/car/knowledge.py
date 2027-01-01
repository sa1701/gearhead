"""What GEARHEAD knows about codes 13, 28 and 33 on the Patrol Y61.

Every check, limit and page comes from the EC section of the workshop manual. Pages
are PDF pages, the same numbering the rest of the app cites; the printed page number
is two lower (PDF page 121 is printed EC-119). Wording is our own.

`minutes` are rough estimates, not from the manual. They stop the planner from
choosing a 45 minute job when a 2 minute look would tell it nearly as much.
"""
from __future__ import annotations

from dataclasses import dataclass

SOURCE_FILE = "ec.pdf"
HOT_CAP_WARNING = "Never open the radiator cap while the engine is hot. Let it cool first."

CODES = {
    13: "Coolant temperature sensor signal out of range",
    28: "Engine overheating",
    33: "Charge air temperature sensor signal out of range",
}


@dataclass(frozen=True)
class Check:
    label: str
    page: int
    minutes: int
    low: float | None = None     # None for a yes or no check, where yes is good
    high: float | None = None
    unit: str = ""
    warning: str = ""
    miss: float = 0.03           # chance it looks fine when the part is bad
    false_alarm: float = 0.02    # chance it looks bad when the part is fine

    def is_ok(self, reading: float | bool) -> bool:
        if self.low is None or self.high is None:
            return bool(reading)
        return self.low <= float(reading) <= self.high


@dataclass(frozen=True)
class Cause:
    label: str
    fix: str
    fix_label: str
    page: int
    code: int
    fails: tuple[str, ...]       # the checks this cause should make look bad


CHECKS: dict[str, Check] = {
    "fan_on_command": Check("Cooling fan runs when switched on with the scan tool", 119, 3),
    "fan_relay_supply_v": Check("Battery voltage at the fan relay", 119, 6, 11.0, 14.0, "V"),
    "fan_motor_wire_continuity": Check("Wiring from relay to fan motor and ground is unbroken", 119, 10),
    "fan_signal_wire_continuity": Check("Wire from engine computer to fan relay is unbroken", 120, 12),
    "fan_relay_switches": Check("Fan relay switches when powered", 123, 6),
    "fan_motor_runs_on_battery": Check("Fan motor runs straight from the battery", 123, 8),
    "cooling_pressure_hold_kpa": Check("Cooling system holds 157 kPa", 121, 12, 150.0, 162.0, "kPa", HOT_CAP_WARNING),
    "cap_relief_kpa": Check("Radiator cap relief pressure", 121, 6, 78.0, 98.0, "kPa", HOT_CAP_WARNING),
    "thermostat_opening_c": Check("Thermostat opening temperature", 121, 50, 79.0, 85.0, "°C", HOT_CAP_WARNING),
    "both_hoses_hot": Check("Upper and lower radiator hoses both get hot", 122, 12,
                            warning="Hoses can burn. Keep clear of the fan.", miss=0.10, false_alarm=0.10),
    "radiator_clear": Check("Radiator and grille are not blocked", 122, 3, miss=0.20),
    "coolant_level_ok": Check("Coolant is up to the mark", 122, 3, warning=HOT_CAP_WARNING, miss=0.20),
    "combustion_gas_absent": Check("No combustion gas in the coolant", 122, 18, warning=HOT_CAP_WARNING, miss=0.08),
    "sensor_kohm_at_90c": Check("Coolant sensor resistance at 90 °C", 84, 20, 0.230, 0.266, "kΩ"),
    "sensor_supply_v": Check("5 V supply at the coolant sensor plug", 83, 6, 4.5, 5.5, "V"),
    "sensor_ground_continuity": Check("Coolant sensor ground wire is unbroken", 83, 6),
    "charge_sensor_kohm_at_20c": Check("Charge air sensor resistance at 20 °C", 127, 8, 2.1, 2.9, "kΩ"),
    "charge_supply_v": Check("5 V supply at the charge air sensor plug", 126, 6, 4.5, 5.5, "V"),
    "charge_ground_continuity": Check("Charge air sensor ground wire is unbroken", 126, 6),
}

CAUSES: dict[str, Cause] = {
    "fan_supply": Cause("Fan relay has no power (fuse, fusible link or wiring)", "repair_fan_supply",
                        "Repair the fan relay supply", 119, 28, ("fan_on_command", "fan_relay_supply_v")),
    "fan_relay": Cause("Failed cooling fan relay", "replace_fan_relay", "Replace the fan relay", 120, 28,
                       ("fan_on_command", "fan_relay_switches")),
    "fan_signal": Cause("Broken wire from engine computer to fan relay", "repair_fan_signal_wire",
                        "Repair the relay signal wire", 120, 28, ("fan_on_command", "fan_signal_wire_continuity")),
    "fan_motor_wire": Cause("Broken fan motor wiring or ground", "repair_fan_motor_wire",
                            "Repair the fan motor wiring", 119, 28, ("fan_on_command", "fan_motor_wire_continuity")),
    "fan_motor": Cause("Failed cooling fan motor", "replace_fan_motor", "Replace the fan motor", 120, 28,
                       ("fan_on_command", "fan_motor_runs_on_battery")),
    "leak": Cause("Coolant leak (hose, radiator or water pump)", "repair_coolant_leak", "Find and repair the leak",
                  121, 28, ("cooling_pressure_hold_kpa", "coolant_level_ok")),
    "cap": Cause("Weak radiator cap", "replace_radiator_cap", "Replace the radiator cap", 121, 28,
                 ("cap_relief_kpa", "coolant_level_ok")),
    "thermostat": Cause("Thermostat not opening properly", "replace_thermostat", "Replace the thermostat", 121, 28,
                        ("thermostat_opening_c", "both_hoses_hot")),
    "radiator": Cause("Blocked radiator or grille", "clean_radiator", "Clear the radiator and grille", 122, 28,
                      ("radiator_clear",)),
    "head_gasket": Cause("Combustion gas leaking into the coolant", "repair_head_gasket",
                         "Inspect the cylinder head and gasket", 122, 28,
                         ("combustion_gas_absent", "cooling_pressure_hold_kpa", "coolant_level_ok")),
    "sensor_drift": Cause("Coolant sensor reads too hot", "replace_coolant_sensor", "Replace the coolant sensor",
                          121, 28, ("sensor_kohm_at_90c",)),
    "sensor": Cause("Failed coolant sensor", "replace_coolant_sensor", "Replace the coolant sensor", 83, 13,
                    ("sensor_kohm_at_90c",)),
    "sensor_supply": Cause("Broken supply wire to the coolant sensor", "repair_sensor_supply",
                           "Repair the sensor supply wire", 83, 13, ("sensor_supply_v",)),
    "sensor_ground": Cause("Broken ground wire at the coolant sensor", "repair_sensor_ground",
                           "Repair the sensor ground wire", 83, 13, ("sensor_ground_continuity",)),
    "charge_sensor": Cause("Failed charge air temperature sensor", "replace_charge_sensor",
                           "Replace the charge air temperature sensor", 127, 33, ("charge_sensor_kohm_at_20c",)),
    "charge_supply": Cause("Broken supply wire to the charge air sensor", "repair_charge_supply",
                           "Repair the charge air sensor supply wire", 126, 33, ("charge_supply_v",)),
    "charge_ground": Cause("Broken ground wire at the charge air sensor", "repair_charge_ground",
                           "Repair the charge air sensor ground wire", 126, 33, ("charge_ground_continuity",)),
}
