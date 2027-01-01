"""Someone who just downloaded GEARHEAD gets told what is missing, not a server error."""
import re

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
    have = httpx.Response(200, json={"models": [{"name": "qwen3:8b"}, {"name": "mine:latest"}]})
    monkeypatch.setattr(ollama_provider.httpx, "get", lambda *args, **kwargs: have)
    with pytest.raises(NotSetUp, match="ollama pull some-model"):
        ollama_provider.OllamaProvider(model="some-model")
    for name in ("qwen3:8b", "mine", "Qwen3:8B", "library/qwen3:8b"):     # Ollama accepts all of these
        ollama_provider.OllamaProvider(model=name)


def test_no_manual_is_loaded(monkeypatch):
    monkeypatch.setattr(server, "has_manual", lambda car: False)
    reply = _ask()
    assert reply.status_code == 503
    detail = reply.json()["detail"]
    assert "manuals/nissan-patrol-y61" in detail          # the folder ingest_manuals.py reads
    assert "ingest_manuals.py" in detail and "/car" in detail


def test_the_missing_key_message_names_this_folder():
    empty = Settings()
    empty.anthropic_api_key = ""
    with pytest.raises(NotSetUp) as error:
        empty.check()
    assert str(PROJECT_ROOT / ".env") in str(error.value)


def test_the_example_env_file_copied_as_it_is_means_no_key(monkeypatch):
    line = next(l for l in (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8").splitlines() if l.startswith("ANTHROPIC_API_KEY="))
    copied = Settings()
    copied.provider, copied.anthropic_api_key = "auto", line.split("=", 1)[1]
    assert copied.resolved_provider() == "ollama"
    copied.anthropic_api_key = "sk-ant-api03-abc"
    assert copied.resolved_provider() == "claude"


@pytest.mark.parametrize("page", ["/", "/car", "/viewer"])
def test_the_pages_load_nothing_from_outside(page):
    html = client.get(page).text
    loaded = re.findall(r'<(?:link|script|img|iframe)[^>]*(?:href|src)="(https?://[^"]+)"', html)
    assert loaded == []
