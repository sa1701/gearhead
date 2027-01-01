"""The server stays small and quiet whatever a visitor sends."""
import pytest
from fastapi.testclient import TestClient

from src.web import server

client = TestClient(server.app)


@pytest.mark.parametrize("url, body", [
    ("/api/start", {"problem": "x" * (server.MAX_TEXT + 1)}),
    ("/api/answer", {"session_id": "any", "answer": "x" * (server.MAX_TEXT + 1)}),
])
def test_a_very_long_text_is_refused_before_any_model_runs(url, body):
    assert client.post(url, json=body).status_code == 422


def test_the_oldest_chat_is_dropped_when_there_are_too_many(monkeypatch):
    class _Session:
        def __init__(self, *args, **kwargs): pass
        def start(self): return {"type": "question", "text": "?"}
        def sources(self): return []

    monkeypatch.setattr(server, "has_manual", lambda car: True)
    monkeypatch.setattr(server, "DiagnosisSession", _Session)
    monkeypatch.setattr(server, "SESSIONS", {})
    monkeypatch.setattr(server, "MAX_SESSIONS", 3)
    ids = [client.post("/api/start", json={"problem": "brakes"}).json()["session_id"] for _ in range(5)]
    assert list(server.SESSIONS) == ids[-3:]
