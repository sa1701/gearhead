"""The demo page and its two endpoints."""
import pytest
from fastapi.testclient import TestClient

from src.car.simulator import DEMO_FAULTS
from src.web.server import app

client = TestClient(app)


def test_the_page_loads():
    assert "simulated" in client.get("/car").text


@pytest.mark.parametrize("fault", sorted(DEMO_FAULTS))
def test_every_fault_on_the_list_runs(fault):
    body = client.post("/api/car/diagnose", json={"fault": fault, "seed": 5}).json()
    expected = {"none": "no_fault", "water_pump_slip": "not_sure", "ecm_fan_driver_dead": "not_sure"}.get(fault, "fixed")
    assert body["status"] == expected and body["hidden_fault"] == DEMO_FAULTS[fault]


def test_an_unknown_fault_is_refused():
    assert client.post("/api/car/diagnose", json={"fault": "flux_capacitor"}).status_code == 400
