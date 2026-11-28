"""Small HTTP adapters for Ollama and OpenAI-compatible chat services.

No provider SDK is required. Credentials live only in the request/environment;
upstream error bodies are deliberately not echoed into the browser or logs.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Iterator
from urllib.parse import urlsplit, urlunsplit

import httpx


PROVIDERS = {
    "chatgpt": {"name": "ChatGPT plan", "baseUrl": "https://api.openai.com/v1", "requiresKey": False},
    "openai": {"name": "OpenAI API", "baseUrl": "https://api.openai.com/v1", "requiresKey": True},
    "ollama": {"name": "Ollama", "baseUrl": "http://localhost:11434", "requiresKey": False},
    "groq": {"name": "Groq", "baseUrl": "https://api.groq.com/openai/v1", "requiresKey": True},
    "openrouter": {"name": "OpenRouter", "baseUrl": "https://openrouter.ai/api/v1", "requiresKey": True},
    "gemini": {"name": "Google Gemini", "baseUrl": "https://generativelanguage.googleapis.com/v1beta/openai", "requiresKey": True},
    "custom": {"name": "Custom compatible API", "baseUrl": "", "requiresKey": True},
}
MAX_REPLY_CHARS = 120_000


class ProviderError(Exception):
    def __init__(self, message: str, status_code: int = 400, *, code: str | None = None, request_id: str | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.request_id = request_id


@dataclass(frozen=True)
class ProviderConfig:
    provider: str
    base_url: str
    model: str = ""
    api_key: str = field(default="", repr=False)
    _chatgpt_session: tuple[str, str, int] | None = field(default=None, repr=False, compare=False)


def default_provider() -> str:
    candidate = os.getenv("JARVIS_PROVIDER", "chatgpt").strip().lower()
    return candidate if candidate in PROVIDERS else "chatgpt"


def default_base_url(provider: str) -> str:
    if provider == "chatgpt":
        return str(PROVIDERS[provider]["baseUrl"])
    specific = os.getenv(f"{provider.upper()}_BASE_URL", "").strip()
    selected = os.getenv("JARVIS_BASE_URL", "").strip() if provider == default_provider() else ""
    return specific or selected or str(PROVIDERS[provider]["baseUrl"])


def default_model(provider: str) -> str:
    specific = os.getenv(f"{provider.upper()}_MODEL", "").strip()
    selected = os.getenv("JARVIS_MODEL", "").strip() if provider == default_provider() else ""
    return specific or selected or ("gpt-5.4-mini" if provider == "openai" else "")


def _environment_key(provider: str) -> str:
    if provider == "chatgpt":
        return ""  # OAuth credentials never come from an API-key setting.
    specific = os.getenv(f"{provider.upper()}_API_KEY", "").strip()
    selected = os.getenv("JARVIS_API_KEY", "").strip() if provider == default_provider() else ""
    return specific or selected


def provider_catalog() -> list[dict[str, Any]]:
    return [
        {
            "id": provider,
            "name": entry["name"],
            "baseUrl": default_base_url(provider),
            "requiresKey": entry["requiresKey"],
            "hasKey": bool(_environment_key(provider)),
            "model": default_model(provider),
        }
        for provider, entry in PROVIDERS.items()
    ]


def _normalise_url(value: str, provider: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        raise ProviderError("Enter the provider's base URL in Connection settings.")
    value = value.strip().rstrip("/")
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
        _ = parsed.port
    except ValueError:
        raise ProviderError("The provider base URL is invalid.") from None
    if (not hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
            or any(c.isspace() for c in value) or "\\" in value):
        raise ProviderError("Use a base URL without credentials, query parameters, or fragments.")
    if parsed.scheme not in {"http", "https"}:
        raise ProviderError("The provider URL must start with https:// or a local Ollama http:// address.")
    if parsed.scheme == "http":
        local_host = hostname.lower() in {"localhost", "localhost.localdomain"}
        try:
            address = ipaddress.ip_address(hostname)
            local_host = local_host or address.is_loopback or address.is_private
        except ValueError:
            pass
        if provider != "ollama" or not local_host:
            raise ProviderError("Cloud providers require HTTPS. HTTP is supported only for local Ollama addresses.")
    # Reject operation URLs: the adapter appends the endpoint itself.
    if parsed.path.rstrip("/").endswith(("/chat/completions", "/api/chat", "/api/tags", "/models")):
        raise ProviderError("Enter the base URL, without /chat/completions, /api/chat, or /models.")
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"), "", ""))


def resolve_provider(data: dict[str, Any], require_model: bool = True, *, chatgpt_token: str | None = None) -> ProviderConfig:
    provider = data.get("provider", default_provider())
    if not isinstance(provider, str) or provider not in PROVIDERS:
        raise ProviderError("Choose a supported provider in Connection settings.")
    base_url = _normalise_url(data.get("baseUrl") or default_base_url(provider), provider)
    if provider == "chatgpt" and base_url != PROVIDERS["chatgpt"]["baseUrl"]:
        raise ProviderError("ChatGPT sign-in can only use the official OpenAI API endpoint.")
    model = data.get("model", default_model(provider))
    if not isinstance(model, str) or len(model) > 200 or any(ord(c) < 32 for c in model):
        raise ProviderError("Enter a valid model ID.")
    model = model.strip()
    if provider == "chatgpt":
        if data.get("apiKey"):
            raise ProviderError("Use Continue with ChatGPT for your plan, or select OpenAI API for an API key.")
        if not isinstance(chatgpt_token, str) or not chatgpt_token:
            raise ProviderError("Continue with ChatGPT in Connections before using your plan.", 401)
        if require_model and not model:
            raise ProviderError("Load models for your signed-in ChatGPT account and choose one.")
        return ProviderConfig(provider=provider, base_url=base_url, model=model, api_key=chatgpt_token)
    if require_model and not model:
        raise ProviderError("Choose or enter a model in Connection settings before sending a message.")
    key = data.get("apiKey", "")
    if not isinstance(key, str) or len(key) > 4096 or any(c in key for c in "\r\n\x00"):
        raise ProviderError("The API key format is invalid.")
    key = key.strip()
    if not key:
        # An edited endpoint must never receive a key from a different .env target.
        try:
            configured_base = _normalise_url(default_base_url(provider), provider)
        except ProviderError:
            configured_base = ""
        if base_url == configured_base:
            key = _environment_key(provider)
    if PROVIDERS[provider]["requiresKey"] and not key:
        raise ProviderError("Enter an API key for this provider, or configure its key in your local .env file.")
    return ProviderConfig(provider=provider, base_url=base_url, model=model, api_key=key)


def _headers(config: ProviderConfig) -> dict[str, str]:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if config.api_key:
        headers["Authorization"] = f"Bearer {config.api_key}"
    return headers


def _client() -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(120.0, connect=5.0, write=15.0, pool=5.0),
        follow_redirects=False,
        trust_env=False,
    )


def _check_response(response: httpx.Response, provider: str) -> None:
    code = response.status_code
    if 200 <= code < 300:
        return
    if provider == "chatgpt":
        try:
            response.read()
            detail = response.json()
        except (ValueError, TypeError):
            detail = {}
        raise _chatgpt_failure(detail, status_code=code, request_id=response.headers.get("x-request-id"))
    if code in {401, 403}:
        raise ProviderError("The provider rejected this API key. Check the key and its permissions.", 401)
    if code == 429:
        raise ProviderError("The provider's request limit or available quota was reached. Wait a moment or check your provider account.", 429)
    if code == 404:
        detail = "Make sure the model is installed in Ollama." if provider == "ollama" else "Check the base URL and exact model ID."
        raise ProviderError(f"The provider could not find this endpoint or model. {detail}", 404)
    if code in {408, 504}:
        raise ProviderError("The provider took too long to respond. Try again or choose a smaller model.", 504)
    if 300 <= code < 400:
        raise ProviderError("The provider redirected this request. Enter its final API base URL; redirects are not followed with API keys.", 502)
    if code in {400, 422}:
        raise ProviderError("The provider could not accept this request. Check the model ID and choose a text-chat model.", 400)
    raise ProviderError("The provider is unavailable right now. Check its status or try a different model.", 502)


def _chatgpt_failure(payload: Any, *, status_code: int = 502, request_id: str | None = None) -> ProviderError:
    """Keep actionable error codes without echoing provider bodies or credentials."""
    detail = payload if isinstance(payload, dict) else {}
    if isinstance(detail.get("response"), dict):
        detail = detail["response"]
    if isinstance(detail.get("error"), dict):
        detail = detail["error"]
    code = detail.get("code")
    if not isinstance(code, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,120}", code):
        code = None
    if not isinstance(request_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", request_id):
        request_id = None
    messages = {
        "subscription_sharing_user_not_eligible": (403, "ChatGPT plan usage is unavailable for this account or workspace. Check its eligibility and permissions."),
        "subscription_sharing_usage_limit_exceeded": (429, "The ChatGPT plan or app usage limit was reached. Review ChatGPT Settings → Usage before trying again."),
        "subscription_sharing_usage_unavailable": (503, "ChatGPT could not check available usage. Try again later; your sign-in has been kept."),
        "subscription_sharing_user_unavailable": (503, "ChatGPT account information is temporarily unavailable. Try again later."),
        "subscription_sharing_unsupported_capability": (400, "This ChatGPT connection does not support the requested model or feature. Choose an available text model."),
        "subscription_sharing_route_not_supported": (403, "ChatGPT plan usage requires the supported Responses API route."),
        "subscription_sharing_invalid_user": (401, "ChatGPT could not validate this account. Check the selected account and its sign-in."),
        "chatpass_v2_scope_not_authorized": (403, "ChatGPT plan usage was not authorized for this connection. Review its sign-in permission."),
        "chatpass_v2_invalid_authorization_context": (403, "ChatGPT plan usage was not authorized for this connection. Review its sign-in permission."),
    }
    if code in messages:
        stream_status, message = messages[code]
        if status_code == 502:
            status_code = stream_status
    else:
        message = {
            401: "ChatGPT could not authorize this request. Check the selected account and plan permission.",
            403: "ChatGPT account or policy permissions prevented this request.",
            429: "ChatGPT usage is currently limited. Review ChatGPT Settings → Usage.",
            503: "ChatGPT plan routing is temporarily unavailable. Your sign-in has been kept; try again later.",
        }.get(status_code, "ChatGPT did not complete this reply. Check the selected model and try again.")
    return ProviderError(message, status_code, code=code, request_id=request_id)


def _network_error(error: httpx.HTTPError, config: ProviderConfig) -> ProviderError:
    if isinstance(error, httpx.TimeoutException):
        return ProviderError("The model took too long to respond. Try again; a smaller local model may load faster.", 504)
    if config.provider == "ollama":
        return ProviderError("Could not connect to Ollama. Start Ollama on this computer and check its base URL (usually http://localhost:11434).", 503)
    return ProviderError("Could not reach the cloud provider. Check your connection and API base URL.", 503)


def list_models(config: ProviderConfig) -> list[dict[str, str]]:
    endpoint = "/api/tags" if config.provider == "ollama" else "/models"
    try:
        with _client() as client:
            response = client.get(config.base_url + endpoint, headers=_headers(config), timeout=15.0)
            _check_response(response, config.provider)
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError("Invalid model response")
            rows = data.get("models" if config.provider in {"ollama", "chatgpt"} else "data")
            if not isinstance(rows, list):
                raise ValueError("Missing models")
            models: list[dict[str, str]] = []
            seen: set[str] = set()
            for row in rows[:3000]:
                if not isinstance(row, dict):
                    continue
                if config.provider == "chatgpt":
                    if row.get("visibility") != "list":
                        continue
                    model_id = row.get("slug")
                else:
                    model_id = row.get("name") if config.provider == "ollama" else row.get("id")
                if not isinstance(model_id, str) or not model_id or len(model_id) > 200 or model_id in seen:
                    continue
                seen.add(model_id)
                name = row.get("display_name", model_id) if config.provider == "chatgpt" else row.get("name", model_id)
                models.append({"id": model_id, "name": name if isinstance(name, str) else model_id})
            if config.provider == "chatgpt":
                return models  # The account catalog order is meaningful.
            return sorted(models, key=lambda model: model["id"].lower())
    except ProviderError:
        raise
    except httpx.HTTPError as error:
        raise _network_error(error, config) from None
    except (ValueError, TypeError):
        if config.provider == "chatgpt":
            raise ProviderError("ChatGPT did not return a supported account model list. Try Load models again or review the selected account's access.", 502) from None
        raise ProviderError("The endpoint did not return a supported model list. Check the base URL, or enter a model ID manually.", 502) from None


def _json_event(payload: str, *, check_error: bool = True) -> dict[str, Any]:
    try:
        event = json.loads(payload)
        if not isinstance(event, dict):
            raise ValueError
    except (ValueError, TypeError):
        raise ProviderError("The provider returned an unreadable stream. Check that this endpoint supports streaming chat.", 502) from None
    if check_error and event.get("error"):
        raise ProviderError("The provider stopped this reply. Check the selected model and provider account, then try again.", 502)
    return event


def _sse_events(response: httpx.Response) -> Iterator[str]:
    """Join complete SSE events, including multi-line data fields and comments."""
    data_lines: list[str] = []
    for line in response.iter_lines():
        if line == "":
            if data_lines:
                yield "\n".join(data_lines)
                data_lines = []
        elif line.startswith("data:"):
            value = line[5:]
            data_lines.append(value[1:] if value.startswith(" ") else value)
    if data_lines:
        yield "\n".join(data_lines)


def stream_chat(config: ProviderConfig, messages: list[dict[str, str]]) -> Iterator[dict[str, Any]]:
    endpoint = "/api/chat" if config.provider == "ollama" else "/chat/completions"
    payload = {"model": config.model, "messages": messages, "stream": True}
    if config.provider == "chatgpt":
        endpoint = "/responses"
        payload = {
            "model": config.model, "stream": True, "store": False,
            "input": [{"role": "developer" if item["role"] == "system" else item["role"],
                       "content": item["content"]} for item in messages],
        }
    total_chars = 0
    finished = False
    try:
        # Context managers close both response and client on normal completion,
        # provider errors, or GeneratorExit after the browser cancels a request.
        with _client() as client:
            with client.stream("POST", config.base_url + endpoint, json=payload, headers=_headers(config)) as response:
                _check_response(response, config.provider)
                if config.provider == "ollama":
                    for line in response.iter_lines():
                        if not line.strip():
                            continue
                        event = _json_event(line)
                        message = event.get("message", {})
                        content = message.get("content", "") if isinstance(message, dict) else ""
                        if isinstance(content, str) and content:
                            total_chars += len(content)
                            if total_chars > MAX_REPLY_CHARS:
                                raise ProviderError("This reply exceeded the length limit. Ask the model to continue in a shorter reply.", 502)
                            yield {"type": "token", "content": content}
                        if event.get("done") is True:
                            finished = True
                            break
                elif config.provider == "chatgpt":
                    for chunk in _sse_events(response):
                        if chunk.strip() == "[DONE]":
                            break  # Only response.completed proves success.
                        event = _json_event(chunk, check_error=False)
                        event_type = event.get("type")
                        if event_type in {"response.failed", "response.incomplete", "error"} or event.get("error"):
                            raise _chatgpt_failure(event, request_id=response.headers.get("x-request-id"))
                        if event_type in {"response.output_text.delta", "response.refusal.delta"}:
                            content = event.get("delta", "")
                            if isinstance(content, str) and content:
                                total_chars += len(content)
                                if total_chars > MAX_REPLY_CHARS:
                                    raise ProviderError("This reply exceeded the length limit. Ask for a shorter reply.", 502)
                                yield {"type": "token", "content": content}
                        if event_type == "response.completed":
                            finished = True
                            break
                else:
                    for chunk in _sse_events(response):
                        if chunk.strip() == "[DONE]":
                            finished = True
                            break
                        event = _json_event(chunk)
                        choices = event.get("choices", [])
                        if not isinstance(choices, list) or not choices:
                            continue  # Some providers emit a final usage-only event.
                        first = choices[0]
                        if not isinstance(first, dict):
                            continue
                        if first.get("finish_reason") == "error":
                            raise ProviderError("The provider stopped this reply before completion. Try again or choose a different model.", 502)
                        if first.get("finish_reason") == "content_filter":
                            raise ProviderError("The provider could not complete this reply because of its content filter. Try rephrasing your request.", 502)
                        delta = first.get("delta", {})
                        content = delta.get("content", "") if isinstance(delta, dict) else ""
                        if isinstance(content, str) and content:
                            total_chars += len(content)
                            if total_chars > MAX_REPLY_CHARS:
                                raise ProviderError("This reply exceeded the length limit. Ask the model to continue in a shorter reply.", 502)
                            yield {"type": "token", "content": content}
                        if first.get("finish_reason"):
                            finished = True
                if not finished:
                    raise ProviderError("The connection ended before the reply finished. Please try again.", 502)
                if total_chars == 0:
                    raise ProviderError("The model returned no text. Choose a text-chat model or try a different prompt.", 502)
                yield {"type": "done", "model": config.model, "provider": config.provider}
    except ProviderError:
        raise
    except httpx.HTTPError as error:
        raise _network_error(error, config) from None
