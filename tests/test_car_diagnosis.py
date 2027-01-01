"""The planner's sums and the fix-and-recheck loop."""
import pytest

from src.car import planner
from src.car.knowledge import CAUSES, CHECKS
from src.car.link import RoadTest
from src.car.session import diagnose
from src.car.simulator import Fault, SimulatedCar


def test_beliefs_always_add_up_to_one():
    beliefs = planner.start([28])
    for check_id in CHECKS:
        beliefs = planner.update(beliefs, check_id, ok=False)
        assert sum(beliefs.values()) == pytest.approx(1.0)


def test_the_stored_code_decides_where_it_looks_first():
    beliefs = planner.start([13])
    assert beliefs["sensor"] > 10 * beliefs["fan_motor"]


def test_a_failed_check_raises_the_causes_it_points_to():
    before = planner.start([28])
    after = planner.update(before, "cap_relief_kpa", ok=False)
    assert after["cap"] > before["cap"] and after["fan_motor"] < before["fan_motor"]


def test_it_does_not_start_with_the_slowest_check():
    assert planner.best_check(planner.start([28]), list(CHECKS)) != "thermostat_opening_c"


def test_finds_and_confirms_a_dead_fan_motor():
    result = diagnose(SimulatedCar([Fault("fan_motor_dead")], seed=4))
    assert (result.status, result.cause) == ("fixed", "fan_motor")
    assert result.log[-1]["confirmed"] and result.log[-1]["page"] == CAUSES["fan_motor"].page


def test_a_healthy_car_is_left_alone():
    result = diagnose(SimulatedCar([], seed=5))
    assert result.status == "no_fault" and result.fixes_tried == []


def test_a_fault_it_does_not_know_ends_in_not_sure():
    result = diagnose(SimulatedCar([Fault("ecm_fan_driver_dead")], seed=6))
    assert result.status == "not_sure" and result.fixes_tried == []


class NeverCured:
    """A car whose cap tests bad, but where no repair makes the code go away."""
    def read_codes(self): return (28,)
    def clear_codes(self): pass
    def apply_fix(self, fix_id): pass
    def road_test(self): return RoadTest((28,), 120.0)
    def run_test(self, test_id):
        check = CHECKS[test_id]
        good = True if check.low is None else (check.low + check.high) / 2
        return 30.0 if test_id == "cap_relief_kpa" else good


def test_a_fix_that_does_not_cure_the_car_is_never_called_fixed():
    result = diagnose(NeverCured())
    assert result.status == "not_sure" and result.cause is None
    assert all(not step["confirmed"] for step in result.log if step["step"] == "fix")


def test_hot_coolant_checks_carry_a_warning():
    for check_id in ("cap_relief_kpa", "cooling_pressure_hold_kpa", "coolant_level_ok"):
        assert "hot" in CHECKS[check_id].warning.lower()


@pytest.mark.parametrize("name", ["ecm_fan_driver_dead", "water_pump_slip"])
@pytest.mark.parametrize("seed", range(15))
def test_no_part_is_replaced_by_elimination(name, seed):
    assert diagnose(SimulatedCar([Fault(name, 0.9)], seed=seed)).fixes_tried == []


def test_a_second_fault_is_found_after_the_first_repair():
    car = SimulatedCar([Fault("fan_relay_dead"), Fault("coolant_leak", 0.9)], seed=7)
    result = diagnose(car)
    assert result.status == "fixed" and set(result.fixes_tried) == {"fan_relay", "leak"}


def test_it_looks_again_when_the_first_round_proves_nothing():
    result = diagnose(SimulatedCar([Fault("ecm_fan_driver_dead")], seed=8))
    assert [step["step"] for step in result.log].count("again") == 1


def test_a_proven_leak_is_repaired_even_if_the_coolant_level_looked_fine():
    results = [diagnose(SimulatedCar([Fault("coolant_leak", 0.9)], seed=seed)) for seed in range(60)]
    assert all(r.cause == "leak" for r in results)


def test_only_checks_that_could_explain_the_code_are_run():
    car = SimulatedCar([Fault("water_pump_slip")], seed=3)
    car.road_test()
    assert car.read_codes() == (28,)
    explains = {check for cause in CAUSES.values() if cause.code == 28 for check in cause.fails}
    assert set(diagnose(car).checks_run) <= explains


class _HidesTwice(SimulatedCar):
    """A dead charge air sensor that looks fine the first two times it is measured."""
    looks = 0

    def run_test(self, test_id):
        if test_id != "charge_sensor_kohm_at_20c":
            return super().run_test(test_id)
        self.looks += 1
        return 2.5 if self.looks <= 2 else super().run_test(test_id)


def test_a_cheap_check_gets_a_third_look_for_a_fault_that_comes_and_goes():
    car = _HidesTwice([Fault("charge_sensor_open")], seed=3)
    result = diagnose(car)
    assert (result.status, result.cause, car.looks) == ("fixed", "charge_sensor", 3)


class _Readings:
    """A car with code 28 whose checks all pass, except the ones listed, from the second look on."""

    def __init__(self, bad_later=()):
        self.bad_later, self.taken = set(bad_later), []

    def read_codes(self):
        return (28,)

    def run_test(self, check_id):
        bad = check_id in self.bad_later and check_id in self.taken
        self.taken.append(check_id)
        check = CHECKS[check_id]
        good = True if check.low is None else (check.low + check.high) / 2
        return good if not bad else (False if check.low is None else check.low / 2)

    def apply_fix(self, fix): pass

    def clear_codes(self): pass

    def road_test(self):
        return RoadTest(codes=(), peak_coolant_c=90.0)


def test_the_second_look_uses_the_quick_checks_and_leaves_the_thermostat_in():
    car = _Readings()
    assert diagnose(car).status == "not_sure"
    assert car.taken.count("thermostat_opening_c") == 1
    assert car.taken.count("fan_motor_runs_on_battery") == 1
    assert car.taken.count("fan_on_command") > 1


def test_a_quick_check_that_fails_on_the_second_look_leads_to_the_parts_own_check():
    car = _Readings(bad_later=("fan_on_command", "fan_motor_runs_on_battery"))
    result = diagnose(car)
    assert (result.status, result.cause) == ("fixed", "fan_motor")
    assert car.taken.count("thermostat_opening_c") == 1


def test_a_repair_that_did_not_cure_it_comes_with_the_new_odds():
    for seed in range(40):
        car = SimulatedCar([Fault("fan_motor_dead", 1.0), Fault("cap_weak", 1.0)], seed)
        failed = [step for step in diagnose(car).log if step["step"] == "fix" and not step["confirmed"]]
        for step in failed:
            assert step["odds"] and step["cause"] not in step["odds"]
        if failed:
            return
    raise AssertionError("no seed needed a second repair")
