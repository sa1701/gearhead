"""Shared test setup."""
import os

# Tests never report to the real Sentry project. load_dotenv does not override a value
# that is already set, so this must run before src.config loads .env.
os.environ["SENTRY_DSN"] = ""

import pytest

from src.config import settings


@pytest.fixture(autouse=True)
def no_gate_model_from_the_local_env(monkeypatch):
    """A developer's .env may name a separate gate model. Tests start without one,
    so they never reach for a real Ollama server."""
    monkeypatch.setattr(settings, "ollama_gate_model", None)


@pytest.fixture(autouse=True)
def no_local_model_for_audio_explanations(monkeypatch):
    """The audio endpoint asks Ollama for wording. Tests never reach a real server;
    the ones about that feature supply their own fake model."""
    def _off():
        raise RuntimeError("no model in tests")
    monkeypatch.setattr("src.sound.explain._local_provider", _off)
