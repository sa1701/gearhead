"""The demo page and its two endpoints."""
import pytest
from fastapi.testclient import TestClient

from src.car import explain as car_explain, intake
from src.car.simulator import DEMO_FAULTS
from src.web.server import app

client = TestClient(app)


def test_the_page_loads():
    assert "simulated" in client.get("/car").text


def test_the_main_page_links_to_it():
    assert 'href="/car"' in client.get("/").text


@pytest.mark.parametrize("fault", sorted(DEMO_FAULTS))
def test_every_fault_on_the_list_runs(fault):
    body = client.post("/api/car/diagnose", json={"fault": fault, "seed": 5}).json()
    expected = {"none": "no_fault", "water_pump_slip": "not_sure", "ecm_fan_driver_dead": "not_sure"}.get(fault, "fixed")
    assert body["status"] == expected and body["hidden_fault"] == DEMO_FAULTS[fault]


def test_an_unknown_fault_is_refused():
    assert client.post("/api/car/diagnose", json={"fault": "flux_capacitor"}).status_code == 400


def test_a_complaint_is_sorted_into_symptoms(monkeypatch):
    monkeypatch.setattr(intake, "hear", lambda text: intake.Heard(True, ("losing_coolant",)))
    body = client.post("/api/car/hear", json={"complaint": "there is a puddle"}).json()
    assert body == {"understood": True, "about_cooling": True,
                    "symptoms": [{"id": "losing_coolant", "label": "Losing coolant"}]}


def test_the_page_still_works_with_the_model_off(monkeypatch):
    monkeypatch.setattr(intake, "local_model", lambda: 1 / 0)
    assert client.post("/api/car/hear", json={"complaint": "it is hot"}).json()["understood"] is False
    assert client.post("/api/car/explain", json={"fault": "cap_weak", "seed": 5}).json() == {"explanation": None}


@pytest.mark.parametrize("url, body", [("hear", {"complaint": "  "}), ("diagnose", {"symptoms": ["made_up"]}),
                                       ("explain", {"fault": "cap_weak"})])
def test_bad_requests_are_refused(url, body):
    assert client.post(f"/api/car/{url}", json=body).status_code == 400


def test_the_run_that_is_explained_is_the_run_that_was_shown(monkeypatch):
    shown = client.post("/api/car/diagnose", json={"symptoms": ["gauge_wrong"]}).json()
    explained = []
    monkeypatch.setattr(car_explain, "explanation", lambda result: explained.append(result) or "ok")
    client.post("/api/car/explain", json={"symptoms": ["gauge_wrong"], "seed": shown["seed"]})
    assert explained[0].log == shown["log"]


def test_a_symptom_repeated_many_times_counts_once():
    once, many = ({"fault": "fan_motor_dead", "seed": 5, "symptoms": ["hot_when_slow"] * n} for n in (1, 600))
    reply = client.post("/api/car/diagnose", json=many)
    assert reply.status_code == 200
    assert reply.json() == client.post("/api/car/diagnose", json=once).json()


def test_the_page_gets_the_odds_and_the_temperature_before_and_after_the_repair():
    body = client.post("/api/car/diagnose", json={"fault": "fan_motor_dead", "seed": 5}).json()
    checks = [step for step in body["log"] if step["step"] == "check"]
    assert all(0.97 < sum(step["odds"].values()) <= 1.01 for step in checks)
    assert checks[-1]["odds"]["fan_motor"] > 0.9
    before, after = body["first_drive"]["trace"], body["log"][-1]["trace"]
    assert len(before) == len(after) == 40
    assert max(before) >= 110 > max(after)


def test_a_broken_sensor_wire_leaves_a_gap_in_the_temperature():
    body = client.post("/api/car/diagnose", json={"fault": "sensor_open", "seed": 5}).json()
    assert set(body["first_drive"]["trace"]) == {None} and None not in body["log"][-1]["trace"]


def test_the_fan_shown_is_the_fan_in_the_run():
    body = client.post("/api/car/diagnose", json={"fault": "fan_motor_dead", "seed": 5}).json()
    before, after = body["first_drive"], body["log"][-1]
    assert not any(before["fan"])                       # dead motor, however hot it gets
    assert any(after["fan"]) and len(after["fan"]) == len(after["trace"])
    assert all(temp >= 95 for temp, on in zip(after["trace"], after["fan"]) if on)
