"""The optional OpenAI API uses an explicit key, independently of ChatGPT."""
import json

import httpx

from providers import resolve_provider, stream_chat


def test_openai_api_key_uses_the_configured_chat_model(monkeypatch, mock_provider):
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
