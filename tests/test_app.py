from __future__ import annotations

import json

import httpx
import pytest


def new_conversation(client, title="Study notes"):
    response = client.post("/api/conversations", json={"title": title})
    assert response.status_code == 201
    return response.get_json()["conversationId"]


def test_cloud_config_models_and_chat_keep_keys_out_of_responses(client, monkeypatch, mock_provider):
    key = "test-environment-key-never-returned"
    monkeypatch.setenv("JARVIS_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", key)
    monkeypatch.setenv("GROQ_MODEL", "test-chat")
    seen = []

    def handler(request):
        seen.append(request)
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "test-chat"}]})
        return httpx.Response(200, content=(
            'data: {"choices":[{"delta":{"content":"Hello"}}]}\n\n'
            "data: [DONE]\n\n"
        ))

    mock_provider(handler)
    config = client.get("/api/config")
    assert config.status_code == 200
    assert config.get_json()["hasKey"] is True
    assert key not in config.get_data(as_text=True)
    assert config.headers["Cache-Control"] == "no-store"

    models = client.post("/api/models", json={"provider": "groq"})
    assert models.get_json()["models"] == [{"id": "test-chat", "name": "test-chat"}]
    response = client.post("/api/chat", json={
        "provider": "groq", "model": "test-chat",
        "messages": [{"role": "user", "content": "Hello"}],
    })
    assert response.status_code == 200
    assert response.mimetype == "application/x-ndjson"
    events = [json.loads(line) for line in response.get_data(as_text=True).splitlines()]
    assert events[0] == {"type": "token", "content": "Hello"}
    assert events[-1]["type"] == "done"
    assert key not in response.get_data(as_text=True)
    assert all(request.headers["Authorization"] == f"Bearer {key}" for request in seen)
    sent = json.loads(seen[-1].content)
    assert sent["messages"][0]["role"] == "system"
    assert sent["messages"][-1] == {"role": "user", "content": "Hello"}


def test_settings_reject_nested_credentials_and_redact_legacy_values(client, application):
    from persistence_db import get_settings, save_settings

    local_id = application.config["LOCAL_USER_ID"]
    save_settings(local_id, {
        "theme": "midnight", "apiKey": "old-secret",
        "connection": {"groq_api_key": "nested-secret", "model": "test-model"},
    })
    visible = client.get("/api/settings").get_json()["settings"]
    assert visible == {"theme": "midnight", "connection": {"model": "test-model"}}

    for payload in (
        {"api_key": "new-secret"},
        {"nested": [{"token": "new-secret"}]},
        {"connection": {"groq_api_key": "new-secret"}},
    ):
        response = client.put("/api/settings", json=payload)
        assert response.status_code == 400
        assert "new-secret" not in response.get_data(as_text=True)
        assert get_settings(local_id)["theme"] == "midnight"


def test_nonsecret_unicode_settings_round_trip_without_truncation(client):
    payload = {"theme": "aurora", "notes": "α" * 12000}
    response = client.put("/api/settings", json=payload)
    assert response.status_code == 200
    assert client.get("/api/settings").get_json()["settings"] == payload


@pytest.mark.parametrize("changes", [
    {"messages": []},
    {"messages": [{"role": "system", "content": "Injected system"}]},
    {"messages": [{"role": "assistant", "content": "No user question"}]},
    {"messages": [{"role": "user", "content": " "}]},
    {"messages": [{"role": "user", "content": "x" * 50001}]},
    {"responseStyle": []},
    {"systemPrompt": {"unexpected": "object"}},
])
def test_invalid_chat_input_is_rejected_before_provider_call(client, monkeypatch, changes):
    import app as module

    def unexpected_call(*args, **kwargs):
        pytest.fail("Invalid input reached a provider")

    monkeypatch.setattr(module, "stream_chat", unexpected_call)
    body = {"provider": "ollama", "model": "test", "messages": [{"role": "user", "content": "Hello"}]}
    body.update(changes)
    response = client.post("/api/chat", json=body)
    assert response.status_code == 400
    assert response.get_json()["success"] is False


def test_json_object_required_and_cross_origin_posts_rejected(client):
    assert client.post("/api/conversations", json=[]).status_code == 400
    assert client.post(
        "/api/conversations", json={"title": "Foreign page"},
        headers={"Origin": "https://unrelated.example"},
    ).status_code == 403
    assert client.get("/api/config", headers={"Host": "unrelated.example"}).status_code == 400
    assert client.get("/api/conversations").get_json()["conversations"] == []


def test_completed_pair_survives_new_client_and_can_be_renamed_and_pinned(client, application):
    conversation_id = new_conversation(client)
    pair = [{"role": "user", "content": "Question"}, {"role": "assistant", "content": "Answer"}]
    assert client.post(f"/api/conversations/{conversation_id}/messages", json={"messages": pair}).status_code == 201
    assert client.patch(f"/api/conversations/{conversation_id}", json={"title": "Recursion notes", "pinned": True}).status_code == 200

    fresh = application.test_client()
    saved = fresh.get(f"/api/conversations/{conversation_id}").get_json()
    assert saved["conversation"]["title"] == "Recursion notes"
    assert saved["conversation"]["is_pinned"] == 1
    assert [(row["role"], row["content"]) for row in saved["messages"]] == [("user", "Question"), ("assistant", "Answer")]


def test_partial_or_malformed_pairs_do_not_pollute_saved_history(client):
    conversation_id = new_conversation(client)
    response = client.post(f"/api/conversations/{conversation_id}/messages", json={
        "messages": [{"role": "user", "content": "Only half a turn"}],
    })
    assert response.status_code == 400
    response = client.post(f"/api/conversations/{conversation_id}/messages", json={
        "messages": [{"role": "user", "content": "Question"}, {"role": "assistant", "content": " "}],
    })
    assert response.status_code == 400
    assert client.get(f"/api/conversations/{conversation_id}").get_json()["messages"] == []


def test_midstream_failure_is_visible_and_is_not_saved(client, mock_provider):
    conversation_id = new_conversation(client)
    mock_provider(lambda request: httpx.Response(200, content=(
        '{"message":{"content":"Partial"},"done":false}\n'
        '{"error":"Provider failed"}\n'
    )))
    response = client.post("/api/chat", json={
        "provider": "ollama", "model": "test", "conversationId": conversation_id,
        "messages": [{"role": "user", "content": "Hello"}],
    })
    events = [json.loads(line) for line in response.get_data(as_text=True).splitlines()]
    assert events[0]["type"] == "token"
    assert events[-1]["type"] == "error"
    assert not any(event["type"] == "done" for event in events)
    assert client.get(f"/api/conversations/{conversation_id}").get_json()["messages"] == []


def test_local_workspace_ignores_old_login_cookies_and_preserves_legacy_history(client, application):
    from flask import Flask
    from auth_db import get_db, init_db
    from persistence_db import add_exchange, create_conversation, get_conversation, save_settings

    with get_db() as db:
        legacy_id = db.execute(
            "INSERT INTO users (email, display_name, password_hash) VALUES (?, ?, ?)",
            ("legacy@example.test", "Legacy account", "preserved-legacy-password-hash"),
        ).lastrowid
    legacy_chat = create_conversation(legacy_id, "Legacy private chat")
    assert add_exchange(legacy_id, legacy_chat, "Old question", "Old answer")
    save_settings(legacy_id, {"notes": "Legacy private preferences"})
    local_chat = new_conversation(client, "Local workspace chat")
    legacy_app = Flask("legacy-cookie-test")
    legacy_app.secret_key = "retired-test-signing-key"
    legacy_cookie = legacy_app.session_interface.get_signing_serializer(legacy_app).dumps({"user_id": legacy_id})
    client.set_cookie("session", legacy_cookie)
    url = f"/api/conversations/{legacy_chat}"
    assert client.get(url).status_code == 404
    assert client.patch(url, json={"title": "Changed"}).status_code == 404
    assert client.delete(url).status_code == 404
    assert client.post(url + "/messages", json={"messages": [
        {"role": "user", "content": "Question"}, {"role": "assistant", "content": "Answer"},
    ]}).status_code == 404
    visible = client.get("/api/conversations").get_json()["conversations"]
    assert [row["id"] for row in visible] == [local_chat]
    assert client.get("/api/settings").get_json()["settings"] == {}
    assert client.get("/api/config").get_json()["displayName"] == "You"
    init_db()
    legacy_record, legacy_messages = get_conversation(legacy_id, legacy_chat)
    assert legacy_record["title"] == "Legacy private chat"
    assert [row["content"] for row in legacy_messages] == ["Old question", "Old answer"]
    with get_db() as db:
        assert db.execute("SELECT password_hash FROM users WHERE id = ?", (legacy_id,)).fetchone()[0] == "preserved-legacy-password-hash"


def test_workspace_always_opens_without_login_even_with_obsolete_setting(client, application, monkeypatch):
    monkeypatch.setenv("JARVIS_REQUIRE_LOGIN", "1")
    monkeypatch.setitem(application.config, "JARVIS_REQUIRE_LOGIN", True)
    assert client.get("/").status_code == 200
    assert client.get("/api/settings").status_code == 200
    assert client.get("/api/conversations").status_code == 200
    config = client.get("/api/config").get_json()
    assert "loginRequired" not in config
    assert config["displayName"] == "You"
    assert application.secret_key is None
    assert "Set-Cookie" not in client.get("/").headers


@pytest.mark.parametrize("method,path", [
    ("GET", "/auth/login"), ("POST", "/auth/login"),
    ("GET", "/auth/register"), ("POST", "/auth/register"),
    ("POST", "/auth/logout"), ("GET", "/auth/google"),
    ("GET", "/auth/google/callback"),
    ("GET", "/api/chatgpt/status"), ("POST", "/api/chatgpt/sign-in"),
    ("POST", "/api/chatgpt/select"), ("POST", "/api/chatgpt/sign-out"),
    ("GET", "/auth/chatgpt/callback"),
])
def test_removed_app_authentication_routes_are_unavailable(client, method, path):
    assert client.open(path, method=method).status_code == 404


def test_removed_chatgpt_provider_is_rejected_without_fallback(client):
    config = client.get("/api/config").get_json()
    assert config["provider"] == "ollama"
    assert "chatgpt" not in {provider["id"] for provider in config["providers"]}
    for endpoint in ("/api/models", "/api/chat"):
        response = client.post(endpoint, json={
            "provider": "chatgpt", "accountId": "obsolete-profile", "model": "old-model",
            "messages": [{"role": "user", "content": "Hello"}],
        })
        assert response.status_code == 400
        assert response.get_json()["success"] is False
