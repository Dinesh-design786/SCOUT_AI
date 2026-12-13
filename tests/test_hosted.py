import pytest
from fastapi.testclient import TestClient

import app
from scout.graph import model_client


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    for key in ("OPENAI_API_KEY", "GEMINI_API_KEY", "OPENAI_MODEL", "GEMINI_MODEL"):
        monkeypatch.delenv(key, raising=False)


def test_no_local_inference():
    assert model_client() is None


def test_provider_routing(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    assert model_client().model_name == "gpt-4.1-mini"
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini")
    client = model_client()
    assert client.model_name == "gemini-3.1-flash-lite"
    assert (
        client.openai_api_base
        == "https://generativelanguage.googleapis.com/v1beta/openai/"
    )
    monkeypatch.setattr(app, "model", client)
    health = TestClient(app.app).get("/health")
    assert "test-gemini" not in health.text
    assert health.json()["provider"] == "Google Gemini"


def test_demo_limit(monkeypatch):
    from collections import deque

    monkeypatch.setattr(app, "starts", deque([app.monotonic()] * 20))
    client = TestClient(app.app)
    assert client.post("/runs", json={}).status_code == 429
    assert client.get("/sample").status_code == 200
