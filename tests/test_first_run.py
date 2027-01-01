"""Someone who just downloaded GEARHEAD gets told what is missing, not a server error."""
import httpx
import pytest
from fastapi.testclient import TestClient

from src.ai import ollama_provider
from src.config import PROJECT_ROOT, NotSetUp, Settings, settings
from src.web import server

client = TestClient(server.app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def local_brain(monkeypatch):
    monkeypatch.setattr(settings, "provider", "ollama")
    monkeypatch.setattr(server, "has_manual", lambda car: True)


def _ask():
    return client.post("/api/start", json={"problem": "brakes shudder"})


def test_the_local_ai_is_not_running(monkeypatch):
    def refuse(*args, **kwargs):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr(ollama_provider.httpx, "get", refuse)
    reply = _ask()
    assert reply.status_code == 503
    assert "ollama serve" in reply.json()["detail"]


def test_the_model_was_never_downloaded(monkeypatch):
    missing = httpx.Response(404, json={"error": "model not found"}, request=httpx.Request("POST", "http://ollama/api/chat"))
    monkeypatch.setattr(ollama_provider.httpx, "get", lambda *args, **kwargs: None)
    monkeypatch.setattr(ollama_provider.httpx, "post", lambda *args, **kwargs: missing)
    with pytest.raises(NotSetUp, match="ollama pull some-model"):
        ollama_provider.OllamaProvider(model="some-model").complete("s", [{"role": "user", "content": "q"}])


def test_no_manual_is_loaded(monkeypatch):
    monkeypatch.setattr(server, "has_manual", lambda car: False)
    reply = _ask()
    assert reply.status_code == 503
    assert "ingest_manuals.py" in reply.json()["detail"] and "/car" in reply.json()["detail"]


def test_the_missing_key_message_names_this_folder():
    empty = Settings()
    empty.anthropic_api_key = ""
    with pytest.raises(NotSetUp) as error:
        empty.check()
    assert str(PROJECT_ROOT / ".env") in str(error.value)
