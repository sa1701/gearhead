"""The model may only reword the log of a finished diagnosis."""
import pytest

from src.car import explain, intake
from src.car.session import diagnose
from src.car.simulator import Fault, SimulatedCar


class FakeModel:
    def __init__(self, reply="", boom=False):
        self.reply, self.boom, self.prompts = reply, boom, []

    def complete(self, system, messages, max_tokens=4096, **kw):
        if self.boom:
            raise TimeoutError("slow")
        self.prompts.append(messages[0]["content"])
        return self.reply


def _result(fault):
    car = SimulatedCar([Fault(fault, 0.95)] if fault else [], 5)
    car.road_test()
    return diagnose(car)


def _explain(monkeypatch, result, **kw):
    model = FakeModel(**kw)
    monkeypatch.setattr(intake, "local_model", lambda: model)
    return explain.explanation(result), model


def test_good_wording_is_kept(monkeypatch):
    text, model = _explain(monkeypatch, _result("fan_relay_dead"), reply="<think>x</think> The fan relay had failed.")
    assert text == "The fan relay had failed."
    assert "Failed cooling fan relay" in model.prompts[0]


@pytest.mark.parametrize("reply", ["", "This will cost 400 dirhams.", "We ran nineteen checks."])
def test_empty_or_made_up_numbers_are_thrown_away(monkeypatch, reply):
    assert _explain(monkeypatch, _result("fan_relay_dead"), reply=reply)[0] is None


@pytest.mark.parametrize("fault", ["water_pump_slip", "ecm_fan_driver_dead", None])
def test_the_model_is_not_asked_when_nothing_was_proven(monkeypatch, fault):
    text, model = _explain(monkeypatch, _result(fault), reply="The cooling system works properly.")
    assert text is None and model.prompts == []


def test_a_failed_yes_or_no_check_cannot_be_read_as_a_pass():
    line = next(x for x in explain.build_prompt(_result("fan_motor_dead")).splitlines() if "straight from the battery" in x)
    assert "NO, this is not true" in line and "FAILED" in line


def test_the_model_being_off_is_fine(monkeypatch):
    assert _explain(monkeypatch, _result("coolant_leak"), boom=True)[0] is None
