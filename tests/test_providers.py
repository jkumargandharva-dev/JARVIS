from __future__ import annotations

import json

import httpx
import pytest

from providers import ProviderConfig, ProviderError, list_models, resolve_provider, stream_chat


MESSAGES = [{"role": "user", "content": "Hello"}]


def test_ollama_stream_preserves_history_and_reads_completion(mock_provider):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(
            200,
            content=(
                '{"message":{"content":"Hello "},"done":false}\n'
                '{"message":{"content":"student"},"done":false}\n'
                '{"message":{"content":""},"done":true}\n'
            ),
        )

    mock_provider(handler)
    history = [{"role": "system", "content": "Be helpful"}, *MESSAGES]
    config = resolve_provider({"provider": "ollama", "model": "test-local"})
    events = list(stream_chat(config, history))

    assert events == [
        {"type": "token", "content": "Hello "},
        {"type": "token", "content": "student"},
        {"type": "done", "model": "test-local", "provider": "ollama"},
    ]
    assert str(seen[0].url) == "http://localhost:11434/api/chat"
    assert "authorization" not in seen[0].headers
    assert json.loads(seen[0].content) == {
        "model": "test-local", "messages": history, "stream": True
    }


def test_cloud_sse_accepts_comments_multiline_and_usage_events(mock_provider):
    seen = []
    body = (
        ": provider keepalive\n\n"
        'data: {"choices":[{"delta":{"role":"assistant"}}]}\n\n'
        'data: {"choices":\n'
        'data: [{"delta":{"content":"Hello"}}]}\n\n'
        'data: {"choices":[],"usage":{"total_tokens":7}}\n\n'
        'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
        "data: [DONE]\n\n"
    )

    def handler(request):
        seen.append(request)
        return httpx.Response(200, content=body, headers={"Content-Type": "text/event-stream"})

    mock_provider(handler)
    config = resolve_provider({"provider": "groq", "model": "test-cloud", "apiKey": "test-key"})
    events = list(stream_chat(config, MESSAGES))

    assert events[0] == {"type": "token", "content": "Hello"}
    assert events[-1]["type"] == "done"
    assert str(seen[0].url) == "https://api.groq.com/openai/v1/chat/completions"
    assert seen[0].headers["Authorization"] == "Bearer test-key"


@pytest.mark.parametrize(
    "config,payload,endpoint",
    [
        (ProviderConfig("ollama", "http://localhost:11434"),
         {"models": [{"name": "z"}, {"name": "a"}, {"name": "a"}, None]}, "/api/tags"),
        (ProviderConfig("openrouter", "https://openrouter.ai/api/v1", api_key="test-key"),
         {"data": [{"id": "z"}, {"id": "a"}, {"id": "a"}, None]}, "/models"),
    ],
)
def test_model_discovery_handles_provider_shapes(mock_provider, config, payload, endpoint):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=payload)

    mock_provider(handler)
    assert list_models(config) == [{"id": "a", "name": "a"}, {"id": "z", "name": "z"}]
    assert str(seen[0].url) == config.base_url + endpoint


@pytest.mark.parametrize("status,expected", [(401, 401), (429, 429), (302, 502)])
def test_provider_failures_do_not_echo_sensitive_upstream_body(mock_provider, status, expected):
    secret = "test-secret-that-must-not-appear"
    mock_provider(lambda request: httpx.Response(
        status, json={"error": {"message": f"debug key={secret}"}},
        headers={"Location": "https://unexpected.example/"},
    ))
    config = ProviderConfig("groq", "https://api.groq.com/openai/v1", "test-model", secret)
    with pytest.raises(ProviderError) as failure:
        list(stream_chat(config, MESSAGES))
    assert failure.value.status_code == expected
    assert secret not in str(failure.value)
    assert secret not in repr(config)


@pytest.mark.parametrize(
    "tail",
    [
        'data: {"error":{"message":"upstream failure"}}\n\n',
        'data: {"choices":[{"delta":{},"finish_reason":"error"}]}\n\n',
    ],
)
def test_partial_cloud_failures_never_emit_done(mock_provider, tail):
    body = 'data: {"choices":[{"delta":{"content":"Partial"}}]}\n\n' + tail
    mock_provider(lambda request: httpx.Response(200, content=body))
    config = ProviderConfig("groq", "https://api.groq.com/openai/v1", "test", "test-key")
    events = stream_chat(config, MESSAGES)
    assert next(events) == {"type": "token", "content": "Partial"}
    with pytest.raises(ProviderError):
        list(events)


@pytest.mark.parametrize(
    "body",
    [
        '{"message":{"content":""},"done":true}\n',
        '{"message":{"content":"Unfinished"},"done":false}\n',
        '{"error":"model failed, internal details"}\n',
        "not json\n",
    ],
)
def test_empty_interrupted_and_invalid_ollama_responses_fail(mock_provider, body):
    mock_provider(lambda request: httpx.Response(200, content=body))
    config = ProviderConfig("ollama", "http://localhost:11434", "test")
    with pytest.raises(ProviderError) as failure:
        list(stream_chat(config, MESSAGES))
    assert failure.value.status_code == 502


@pytest.mark.parametrize("kind,expected", [(httpx.ConnectError, 503), (httpx.ReadTimeout, 504)])
def test_network_failures_provide_actionable_errors(mock_provider, kind, expected):
    def handler(request):
        raise kind("private upstream details", request=request)

    mock_provider(handler)
    config = ProviderConfig("ollama", "http://localhost:11434", "test")
    with pytest.raises(ProviderError) as failure:
        list(stream_chat(config, MESSAGES))
    assert failure.value.status_code == expected
    assert "private upstream details" not in str(failure.value)


def test_environment_key_cannot_follow_an_edited_endpoint(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "environment-secret")
    normal = resolve_provider({"provider": "groq", "model": "test"})
    assert normal.api_key == "environment-secret"

    with pytest.raises(ProviderError, match="API key"):
        resolve_provider({"provider": "groq", "baseUrl": "https://other.example/v1", "model": "test"})

    explicit = resolve_provider({
        "provider": "groq", "baseUrl": "https://other.example/v1",
        "model": "test", "apiKey": "explicit-other-key",
    })
    assert explicit.api_key == "explicit-other-key"


def test_selected_default_key_does_not_leak_to_another_provider(monkeypatch):
    monkeypatch.setenv("JARVIS_PROVIDER", "groq")
    monkeypatch.setenv("JARVIS_API_KEY", "groq-only-secret")
    assert resolve_provider({"provider": "groq", "model": "test"}).api_key == "groq-only-secret"
    assert resolve_provider({"provider": "ollama", "model": "test"}).api_key == ""
    with pytest.raises(ProviderError, match="API key"):
        resolve_provider({"provider": "openrouter", "model": "test"})


@pytest.mark.parametrize("url", [
    "http://cloud.example/v1",
    "https://user:password@cloud.example/v1",
    "https://cloud.example/v1?api_key=secret",
    "https://cloud.example/v1/chat/completions",
])
def test_invalid_cloud_endpoint_is_rejected_before_network_access(url):
    with pytest.raises(ProviderError):
        resolve_provider({"provider": "custom", "baseUrl": url, "model": "test", "apiKey": "test-key"})


def test_stopping_generator_closes_upstream_stream(mock_provider):
    class TrackedStream(httpx.SyncByteStream):
        closed = False

        def __iter__(self):
            yield b'{"message":{"content":"First"},"done":false}\n'
            yield b'{"message":{"content":"Second"},"done":false}\n'
            yield b'{"done":true}\n'

        def close(self):
            self.closed = True

    tracked = TrackedStream()
    mock_provider(lambda request: httpx.Response(200, stream=tracked))
    stream = stream_chat(ProviderConfig("ollama", "http://localhost:11434", "test"), MESSAGES)
    assert next(stream)["content"] == "First"
    stream.close()
    assert tracked.closed
