"""The simulated car must behave like a car, and must keep its fault to itself."""
import ast
from pathlib import Path

import pytest

from src.car.knowledge import CAUSES, CHECKS
from src.car.simulator import REPAIRS, Fault, SimulatedCar, sensor_kohm, temp_from_volts

SRC = Path(__file__).resolve().parent.parent / "src" / "car"
OVERHEATS = ["fan_supply_open", "fan_relay_dead", "fan_signal_open", "fan_motor_wire_open", "fan_motor_dead",
             "coolant_leak", "cap_weak", "thermostat_stuck", "radiator_blocked", "head_gasket", "sensor_reads_hot",
             "water_pump_slip", "ecm_fan_driver_dead"]


def test_a_healthy_car_sets_no_code_and_passes_every_sure_check():
    car = SimulatedCar([], seed=1)
    drive = car.road_test()
    assert drive.codes == () and 82 < drive.peak_coolant_c < 105
    for check_id, check in CHECKS.items():
        if check_id != "both_hoses_hot":     # judged by hand, wrong now and then on purpose
            assert check.is_ok(car.run_test(check_id)), check_id


@pytest.mark.parametrize("name", OVERHEATS)
def test_cooling_faults_overheat(name):
    assert SimulatedCar([Fault(name, 0.85)], seed=2).road_test().codes == (28,)


@pytest.mark.parametrize("name", ["sensor_open", "sensor_supply_open", "sensor_ground_open"])
def test_sensor_circuit_faults_set_code_13(name):
    assert SimulatedCar([Fault(name)], seed=2).road_test().codes == (13,)


@pytest.mark.parametrize("fix_id", sorted(REPAIRS))
def test_the_right_repair_cures_the_car(fix_id):
    cured = REPAIRS[fix_id]
    car = SimulatedCar([Fault(cured if isinstance(cured, str) else cured[0], 0.85)], seed=3)
    assert car.road_test().codes
    car.apply_fix(fix_id)
    car.clear_codes()
    assert car.road_test().codes == ()


def test_the_sensor_curve_matches_the_manual_table():
    assert 2.1 <= sensor_kohm(20) <= 2.9 and 0.68 <= sensor_kohm(50) <= 1.0 and 0.236 <= sensor_kohm(90) <= 0.260
    assert temp_from_volts(3.5) == pytest.approx(20, abs=3)
    assert temp_from_volts(1.0) == pytest.approx(90, abs=3)


def test_every_fix_gearhead_knows_exists_on_the_car():
    assert {cause.fix for cause in CAUSES.values()} <= set(REPAIRS)


def test_every_check_a_cause_mentions_exists():
    for cause in CAUSES.values():
        assert set(cause.fails) <= set(CHECKS)


def test_the_fault_cannot_be_read_from_the_car():
    assert not [name for name in vars(SimulatedCar([Fault("cap_weak")])) if "__" not in name]


@pytest.mark.parametrize("module", ["planner.py", "session.py", "knowledge.py", "link.py"])
def test_the_diagnosis_side_never_imports_the_simulator(module):
    tree = ast.parse((SRC / module).read_text(encoding="utf-8"))
    names = {alias.name for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}
    names |= {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert not any("simulator" in name for name in names)
