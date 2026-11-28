"""Tests run against isolated databases and never contact a model provider."""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def clean_provider_environment(monkeypatch):
    """A developer's .env or shell credentials must not affect test requests."""
    prefixes = ("OLLAMA_", "GROQ_", "OPENROUTER_", "GEMINI_", "CUSTOM_", "OPENAI_")
    exact = {"JARVIS_PROVIDER", "JARVIS_BASE_URL", "JARVIS_MODEL", "JARVIS_API_KEY", "JARVIS_REQUIRE_LOGIN"}
    for name in list(os.environ):
        if name in exact or name.startswith(prefixes):
            monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def isolated_chatgpt_storage(tmp_path, monkeypatch):
    import auth_db
    import chatgpt_auth

    monkeypatch.setattr(auth_db, "DATABASE_PATH", tmp_path / "workspace.sqlite3")
    monkeypatch.setattr(chatgpt_auth, "AUTH_DIRECTORY", tmp_path / "chatgpt-accounts")
    monkeypatch.setattr(chatgpt_auth, "_metadata_cache", None)
    monkeypatch.setattr(chatgpt_auth, "_jwks_cache", None)
    monkeypatch.setattr(chatgpt_auth, "_pending", {})


@pytest.fixture(autouse=True)
def block_real_http(monkeypatch):
    def reject_network(*args, **kwargs):
        pytest.fail("A test attempted an unmocked network request")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", reject_network)


@pytest.fixture
def mock_provider(monkeypatch):
    """Install a real httpx client with a fake in-process transport."""
    import providers

    original_client = httpx.Client

    def install(handler):
        transport = httpx.MockTransport(handler)
        monkeypatch.setattr(
            providers.httpx,
            "Client",
            lambda **kwargs: original_client(transport=transport, **kwargs),
        )

    return install


@pytest.fixture
def application(tmp_path, monkeypatch):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.setenv("JARVIS_DATABASE", str(tmp_path / "import.sqlite3"))
    monkeypatch.setenv("JARVIS_REQUIRE_LOGIN", "0")
    module = importlib.import_module("app")
    import auth_db
    import persistence_db

    monkeypatch.setattr(auth_db, "DATABASE_PATH", tmp_path / "test.sqlite3")
    auth_db.init_db()
    persistence_db.init_persistence_db()
    local_id = auth_db.ensure_local_user()
    monkeypatch.setitem(module.app.config, "TESTING", True)
    monkeypatch.setitem(module.app.config, "SECRET_KEY", "test-session-secret-not-a-real-key")
    monkeypatch.setitem(module.app.config, "JARVIS_REQUIRE_LOGIN", False)
    monkeypatch.setitem(module.app.config, "LOCAL_USER_ID", local_id)
    module._request_windows.clear()
    return module.app


@pytest.fixture
def client(application):
    return application.test_client()
