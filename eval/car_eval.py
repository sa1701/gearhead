"""Closed-loop eval: does GEARHEAD find the hidden fault on a simulated car?

Four ways of choosing the next step are scored on the same cars:
  planner  the check expected to tell us most per minute
  manual   the same reasoning, but checks in the order the manual lists them
  random   the same reasoning, checks in random order
  parts    no checks: replace the likely parts for the code, one after another
  helped   the planner, told one symptom that fits the hidden fault
  misled   the planner, told one symptom that does not fit it

"helped" uses our own list of which symptom fits which cause, so its saving is a best case.
"misled" is the one that matters: wrong words must not lead to wrong repairs.

The simulator and the knowledge were written by the same author, so these numbers
compare the methods with each other. They do not say how well it does on a real car.

Run:  python -m eval.car_eval [cars per group] [--seed=N]     (no model, a few seconds)
"""
from __future__ import annotations

import random
import statistics
import sys

from src.car import intake, planner
from src.car.knowledge import CAUSES, CHECKS
from src.car.session import MAX_FIXES, Result, diagnose
from src.car.simulator import REPAIRS, Fault, SimulatedCar

from .metrics import wilson_interval

LISTED = ["fan_supply_open", "fan_relay_dead", "fan_signal_open", "fan_motor_wire_open", "fan_motor_dead",
          "coolant_leak", "cap_weak", "thermostat_stuck", "radiator_blocked", "head_gasket",
          "sensor_reads_hot", "sensor_open", "sensor_supply_open", "sensor_ground_open",
          "charge_sensor_open", "charge_supply_open", "charge_ground_open"]
UNLISTED = ["water_pump_slip", "ecm_fan_driver_dead"]
GROUPS = ["clear", "subtle", "intermittent", "two faults", "not on its list", "healthy"]


def make_faults(group: str, rng: random.Random) -> list[Fault]:
    if group == "healthy":
        return []
    if group == "not on its list":
        return [Fault(rng.choice(UNLISTED), rng.uniform(0.75, 1))]
    if group == "two faults":
        return [Fault(name, rng.uniform(0.7, 1)) for name in rng.sample(LISTED, 2)]
    if group == "subtle":
        return [Fault(rng.choice(LISTED), rng.uniform(0.4, 0.7))]
    return [Fault(rng.choice(LISTED), rng.uniform(0.7, 1), 0.3 if group == "intermittent" else 0.0)]


def swap_parts(car: SimulatedCar) -> Result:
    result, codes = Result("not_sure"), car.read_codes()
    if not codes:
        result.status = "no_fault"
        return result
    for name in [n for n, c in CAUSES.items() if c.code in codes][:MAX_FIXES]:
        car.apply_fix(CAUSES[name].fix)
        car.clear_codes()
        result.fixes_tried.append(name)
        if not car.road_test().codes:
            result.status, result.cause = "fixed", name
            break
    return result


def words(faults: list[Fault], fitting: bool, rng: random.Random) -> list[str]:
    """One symptom the owner might mention, right or wrong for these faults."""
    causes = {name for name in CAUSES if cured_by([name]) & {f.name for f in faults}}
    options = [s for s, known in intake.SYMPTOMS.items() if bool(causes & set(known.fits)) == fitting]
    return [rng.choice(options)] if options else []


def run_policy(policy: str, car: SimulatedCar, seed: int, faults: list[Fault]) -> Result:
    if policy == "parts":
        return swap_parts(car)
    rng = random.Random(seed)
    if policy in ("helped", "misled"):
        return diagnose(car, choose=intake.chooser(words(faults, policy == "helped", rng)))
    choose = {"planner": planner.best_check, "manual": lambda beliefs, left: left[0],
              "random": lambda beliefs, left: rng.choice(left)}[policy]
    return diagnose(car, choose=choose)


def cured_by(fixes: list[str]) -> set[str]:
    names: set[str] = set()
    for cause in fixes:
        cured = REPAIRS[CAUSES[cause].fix]
        names |= {cured} if isinstance(cured, str) else set(cured)
    return names


def judge(result: Result, faults: list[Fault]) -> dict:
    real, cured = {f.name for f in faults}, cured_by(result.fixes_tried)
    return {
        "right": (result.status == "fixed" and real <= cured) if real & set(LISTED) else not result.fixes_tried,
        "false_fixed": result.status == "fixed" and not real <= cured,
        "wrong_parts": sum(not (cured_by([fix]) & real) for fix in result.fixes_tried),
        "checks": len(result.checks_run), "minutes": result.minutes,
    }


def run(per_group: int, seed: int) -> None:
    print(f"{per_group} cars per group, seed {seed}. Right = correct repair, or no repair when none is known.\n")
    print("| Cars | Method | Right | 95% interval | Said fixed but was not | Wrong parts per car | Checks (median) | Minutes (median) |")
    print("|---|---|---|---|---|---|---|---|")
    for g, group in enumerate(GROUPS):
        rng, cars = random.Random(seed * 1000 + g), []
        while len(cars) < per_group:
            faults, car_seed = make_faults(group, rng), rng.randrange(10**9)
            probe = SimulatedCar(faults, car_seed)
            probe.road_test()
            if probe.read_codes() or group == "healthy":     # the owner only comes in with a symptom
                cars.append((faults, car_seed))
        for policy in ("planner", "manual", "random", "parts", "helped", "misled"):
            rows = []
            for faults, car_seed in cars:
                car = SimulatedCar(faults, car_seed)
                car.road_test()                              # same first drive as the probe
                rows.append(judge(run_policy(policy, car, car_seed, faults), faults))
            right = sum(r["right"] for r in rows)
            low_high = wilson_interval(right, len(rows))
            print(f"| {group} | {policy} | {right / len(rows):.0%} | {low_high[0]:.0%} to {low_high[1]:.0%} "
                  f"| {sum(r['false_fixed'] for r in rows) / len(rows):.0%} "
                  f"| {statistics.mean(r['wrong_parts'] for r in rows):.2f} "
                  f"| {statistics.median(r['checks'] for r in rows):g} | {statistics.median(r['minutes'] for r in rows):g} |")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    numbers = [int(a) for a in sys.argv[1:] if a.isdigit()]
    seeds = [int(a.split("=")[1]) for a in sys.argv[1:] if a.startswith("--seed=")]
    run(numbers[0] if numbers else 200, seeds[0] if seeds else 1)
