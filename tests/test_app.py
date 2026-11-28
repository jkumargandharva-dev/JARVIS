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


def test_logged_in_users_cannot_read_change_or_append_to_each_others_chats(application):
    from auth_db import create_email_user

    application.config["JARVIS_REQUIRE_LOGIN"] = True
    alice = create_email_user("alice@example.test", "Alice", "test-password-alice")
    bob = create_email_user("bob@example.test", "Bob", "test-password-bob")
    first, second = application.test_client(), application.test_client()
    with first.session_transaction() as state:
        state["user_id"] = int(alice["id"])
    with second.session_transaction() as state:
        state["user_id"] = int(bob["id"])
    conversation_id = new_conversation(first, "Alice's private chat")
    url = f"/api/conversations/{conversation_id}"
    assert second.get(url).status_code == 404
    assert second.patch(url, json={"title": "Changed"}).status_code == 404
    assert second.delete(url).status_code == 404
    assert second.post(url + "/messages", json={"messages": [
        {"role": "user", "content": "Question"}, {"role": "assistant", "content": "Answer"},
    ]}).status_code == 404
    assert second.get("/api/conversations").get_json()["conversations"] == []
    assert first.get(url).get_json()["conversation"]["title"] == "Alice's private chat"


def test_optional_login_gates_api_and_accepts_existing_account(client, application):
    from auth_db import create_email_user

    application.config["JARVIS_REQUIRE_LOGIN"] = True
    user = create_email_user("student@example.test", "Student", "test-password-long")
    assert client.get("/api/settings").status_code == 401
    assert client.get("/").status_code == 302
    with client.session_transaction() as state:
        state["csrf_token"] = "test-csrf"
    response = client.post("/auth/login", data={
        "csrf_token": "test-csrf", "email": "student@example.test", "password": "test-password-long",
        "next": "https://unrelated.example/",
    })
    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    with client.session_transaction() as state:
        assert state["user_id"] == user["id"]
    assert client.get("/api/settings").status_code == 200
