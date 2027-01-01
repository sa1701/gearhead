"""The owner's words may change the order of the checks, never what gets repaired."""
import pytest

from src.car import intake, planner
from src.car.knowledge import CAUSES, CHECKS
from src.car.session import diagnose
from src.car.simulator import Fault, SimulatedCar


class FakeModel:
    def __init__(self, reply="", boom=False):
        self.reply, self.boom = reply, boom

    def complete(self, system, messages, max_tokens=4096, **kw):
        if self.boom:
            raise TimeoutError("slow")
        return self.reply


def _hear(monkeypatch, **kw):
    monkeypatch.setattr(intake, "local_model", lambda: FakeModel(**kw))
    return intake.hear("it gets hot in traffic")


def test_every_symptom_points_at_causes_we_know():
    assert all(s.fits and set(s.fits) <= set(CAUSES) for s in intake.SYMPTOMS.values())


def test_a_good_reply_is_read(monkeypatch):
    heard = _hear(monkeypatch, reply='{"about_cooling": true, "symptoms": ["hot_when_slow", "hot_when_slow"]}')
    assert heard == intake.Heard(True, ("hot_when_slow",))


@pytest.mark.parametrize("reply", ["", "the fan is dead", "[]", '{"symptoms": []}',
                                   '{"about_cooling": "yes", "symptoms": []}',
                                   '{"about_cooling": true, "symptoms": ["replace_engine"]}',
                                   '{"about_cooling": true, "symptoms": [["x"]]}'])
def test_a_reply_off_the_list_is_thrown_away(monkeypatch, reply):
    assert _hear(monkeypatch, reply=reply) is None


def test_no_model_means_no_hints(monkeypatch):
    assert _hear(monkeypatch, boom=True) is None


def test_no_words_means_the_usual_order():
    beliefs = planner.start((28,))
    assert intake.chooser([])(beliefs, list(CHECKS)) == planner.best_check(beliefs, list(CHECKS))


def _order(words, beliefs):
    left, order = list(CHECKS), []
    while left:
        order.append(intake.chooser(words)(beliefs, left))
        left.remove(order[-1])
    return order


def test_words_move_a_fitting_check_forward_and_leave_the_beliefs_alone():
    beliefs = planner.start((28,))
    before = dict(beliefs)
    usual, hinted = _order([], beliefs), _order(["losing_coolant"], beliefs)
    assert hinted.index("cap_relief_kpa") < usual.index("cap_relief_kpa")
    assert beliefs == before


@pytest.mark.parametrize("words", [["losing_coolant"], ["gauge_wrong"], list(intake.SYMPTOMS)])
@pytest.mark.parametrize("seed", range(10))
def test_misleading_words_do_not_cause_a_wrong_repair(words, seed):
    for fault, cause in (("fan_motor_dead", "fan_motor"), ("head_gasket", "head_gasket")):
        car = SimulatedCar([Fault(fault, 0.95)], seed)
        car.road_test()
        result = diagnose(car, choose=intake.chooser(words))
        assert result.status == "fixed" and result.fixes_tried == [cause]
