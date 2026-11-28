"""Public ChatGPT plan route contracts, with isolated mocked HTTP responses."""
import json

import httpx
import pytest

from providers import (
    ProviderError, default_base_url, default_model, default_provider,
    list_models, provider_catalog, resolve_provider, stream_chat,
)


def chatgpt_config():
    return resolve_provider({"provider": "chatgpt", "model": "account-model"}, chatgpt_token="oauth-test-token")


def sse(*events):
    return "".join("data: " + json.dumps(event) + "\n\n" for event in events)


def test_chatgpt_is_default_but_api_billing_stays_separate(monkeypatch):
    assert default_provider() == "chatgpt"
    assert default_model("chatgpt") == ""
    assert default_model("openai") == "gpt-5.4-mini"
    monkeypatch.setenv("JARVIS_API_KEY", "must-not-be-used-for-oauth")
    monkeypatch.setenv("CHATGPT_API_KEY", "also-not-an-oauth-login")
    with pytest.raises(ProviderError, match="Continue with ChatGPT"):
        resolve_provider({"provider": "chatgpt", "model": "account-model"})
    assert next(row for row in provider_catalog() if row["id"] == "chatgpt")["hasKey"] is False
    assert "oauth-test-token" not in repr(chatgpt_config())


def test_chatgpt_token_cannot_be_sent_to_an_edited_endpoint(monkeypatch):
    monkeypatch.setenv("CHATGPT_BASE_URL", "https://another.example/v1")
    monkeypatch.setenv("JARVIS_BASE_URL", "https://another.example/v1")
    assert default_base_url("chatgpt") == "https://api.openai.com/v1"
    with pytest.raises(ProviderError, match="official OpenAI"):
        resolve_provider({"provider": "chatgpt", "model": "test", "baseUrl": "https://another.example/v1"},
                         chatgpt_token="oauth-test-token")
    with pytest.raises(ProviderError, match="Continue with ChatGPT"):
        resolve_provider({"provider": "chatgpt", "model": "test", "apiKey": "browser-supplied-token"},
                         chatgpt_token="oauth-test-token")


def test_chatgpt_model_catalog_filters_visibility_and_preserves_order(mock_provider):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"models": [
            {"slug": "z-model", "display_name": "Preferred", "visibility": "list"},
            {"slug": "hidden-model", "display_name": "Hidden", "visibility": "hide"},
            {"slug": "a-model", "display_name": "Another", "visibility": "list"},
        ]})

    mock_provider(handler)
    assert list_models(chatgpt_config()) == [
        {"id": "z-model", "name": "Preferred"}, {"id": "a-model", "name": "Another"},
    ]
    assert str(seen[0].url) == "https://api.openai.com/v1/models"
    assert seen[0].headers["Authorization"] == "Bearer oauth-test-token"


def test_chatgpt_responses_stream_has_required_body_and_terminal_event(mock_provider):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, content=sse(
            {"type": "response.created", "response": {"status": "in_progress"}},
            {"type": "response.output_text.delta", "delta": "Hello "},
            {"type": "response.output_text.delta", "delta": "there."},
            {"type": "response.completed", "response": {"status": "completed"}},
        ))

    mock_provider(handler)
    messages = [
        {"role": "system", "content": "Be helpful."},
        {"role": "user", "content": "First question"},
        {"role": "assistant", "content": "Earlier answer"},
        {"role": "user", "content": "Follow-up"},
    ]
    events = list(stream_chat(chatgpt_config(), messages))
    assert events == [
        {"type": "token", "content": "Hello "}, {"type": "token", "content": "there."},
        {"type": "done", "model": "account-model", "provider": "chatgpt"},
    ]
    assert str(seen[0].url) == "https://api.openai.com/v1/responses"
    body = json.loads(seen[0].content)
    assert body == {
        "model": "account-model", "stream": True, "store": False,
        "input": [{"role": "developer", "content": "Be helpful."}, *messages[1:]],
    }


@pytest.mark.parametrize("terminal", ["response.failed", "response.incomplete"])
def test_failed_or_incomplete_chatgpt_stream_is_not_success(mock_provider, terminal):
    mock_provider(lambda request: httpx.Response(200, content=sse(
        {"type": "response.output_text.delta", "delta": "Partial"},
        {"type": terminal, "response": {"status": "failed"}},
    )))
    stream = stream_chat(chatgpt_config(), [{"role": "user", "content": "Hello"}])
    assert next(stream)["content"] == "Partial"
    with pytest.raises(ProviderError):
        list(stream)


def test_usage_failure_after_stream_start_preserves_code_without_fallback(mock_provider):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, headers={"x-request-id": "req_test_123"}, content=sse(
            {"type": "response.output_text.delta", "delta": "Partial"},
            {"type": "response.failed", "response": {"error": {
                "code": "subscription_sharing_usage_limit_exceeded",
                "message": "private upstream detail oauth-test-token",
            }}},
        ))

    mock_provider(handler)
    with pytest.raises(ProviderError) as caught:
        list(stream_chat(chatgpt_config(), [{"role": "user", "content": "Hello"}]))
    assert caught.value.status_code == 429
    assert caught.value.code == "subscription_sharing_usage_limit_exceeded"
    assert caught.value.request_id == "req_test_123"
    assert "oauth-test-token" not in str(caught.value)
    assert "private upstream detail" not in str(caught.value)
    assert len(seen) == 1


def test_done_marker_without_response_completed_is_rejected(mock_provider):
    mock_provider(lambda request: httpx.Response(200, content=(
        sse({"type": "response.output_text.delta", "delta": "Partial"}) + "data: [DONE]\n\n"
    )))
    with pytest.raises(ProviderError, match="before the reply finished"):
        list(stream_chat(chatgpt_config(), [{"role": "user", "content": "Hello"}]))


def test_direct_admission_failure_preserves_http_status_without_raw_body(mock_provider):
    mock_provider(lambda request: httpx.Response(403, headers={"x-request-id": "req_denied"},
                                               json={"detail": "private restriction text"}))
    with pytest.raises(ProviderError) as caught:
        list_models(chatgpt_config())
    assert caught.value.status_code == 403
    assert caught.value.request_id == "req_denied"
    assert "private restriction text" not in str(caught.value)


def test_openai_api_key_uses_chat_completions_not_plan_route(monkeypatch, mock_provider):
    monkeypatch.setenv("OPENAI_API_KEY", "api-test-key")
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, content=(
            'data: {"choices":[{"delta":{"content":"API answer"},"finish_reason":"stop"}]}\n\n'
            'data: [DONE]\n\n'
        ))

    mock_provider(handler)
    config = resolve_provider({"provider": "openai"})
    assert list(stream_chat(config, [{"role": "user", "content": "Hello"}]))[-1]["type"] == "done"
    assert str(seen[0].url) == "https://api.openai.com/v1/chat/completions"
    assert seen[0].headers["Authorization"] == "Bearer api-test-key"
    assert json.loads(seen[0].content)["model"] == "gpt-5.4-mini"


def test_stopping_responses_stream_closes_upstream(mock_provider):
    class Tracked(httpx.SyncByteStream):
        closed = False

        def __iter__(self):
            yield sse({"type": "response.output_text.delta", "delta": "First"}).encode()
            yield sse({"type": "response.completed"}).encode()

        def close(self):
            self.closed = True

    tracked = Tracked()
    mock_provider(lambda request: httpx.Response(200, stream=tracked))
    stream = stream_chat(chatgpt_config(), [{"role": "user", "content": "Hello"}])
    assert next(stream)["content"] == "First"
    stream.close()
    assert tracked.closed
