"""JARVIS: a small local Flask app with interchangeable AI providers."""
from __future__ import annotations

import json
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, redirect, render_template, request, session, stream_with_context

load_dotenv()

from auth_db import ensure_local_user, init_db
from auth_routes import auth, current_user, login_required
import chatgpt_auth
from persistence_db import (
    add_exchange,
    create_conversation,
    delete_conversation,
    get_conversation,
    get_settings,
    import_conversation,
    init_persistence_db,
    list_conversations,
    save_settings,
    update_conversation,
)
from providers import (
    PROVIDERS,
    ProviderError,
    default_base_url,
    default_model,
    default_provider,
    list_models,
    provider_catalog,
    resolve_provider,
    stream_chat,
)

MAX_REQUEST_BYTES = int(os.getenv("JARVIS_MAX_REQUEST_BYTES", str(2 * 1024 * 1024)))
MAX_MESSAGE_CHARS = 50_000
MAX_HISTORY_MESSAGES = 60
MAX_CONTEXT_CHARS = 180_000
RATE_LIMIT_REQUESTS = int(os.getenv("JARVIS_RATE_LIMIT_REQUESTS", "30"))
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("JARVIS_RATE_LIMIT_WINDOW_SECONDS", "60"))
ALLOWED_RESPONSE_STYLES = {"balanced", "concise", "detailed", "professional"}

app = Flask(__name__)
chatgpt_auth.install_log_redaction()
app.config.update(
    MAX_CONTENT_LENGTH=MAX_REQUEST_BYTES,
    SECRET_KEY=os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("FLASK_COOKIE_SECURE", "0") == "1",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 30,
    JARVIS_REQUIRE_LOGIN=os.getenv("JARVIS_REQUIRE_LOGIN", "0") == "1",
)
allowed_hosts = [host.strip() for host in os.getenv("JARVIS_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]").split(",") if host.strip()]
if "*" not in allowed_hosts:
    app.config["TRUSTED_HOSTS"] = allowed_hosts
app.register_blueprint(auth)
init_db()
init_persistence_db()
app.config["LOCAL_USER_ID"] = ensure_local_user()

_request_windows: dict[str, deque[float]] = defaultdict(deque)
_rate_lock = threading.Lock()


def _json_error(message: str, status_code: int):
    return jsonify({"success": False, "error": message}), status_code


def _data() -> dict[str, Any]:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ProviderError("Please send a valid JSON object.")
    return data


def _user_id() -> int:
    return int(current_user()["id"])


def _resolve_connection(data: dict[str, Any], *, require_model: bool = True):
    provider = data.get("provider", default_provider())
    expected_account_id = data.get("accountId")
    if provider == "chatgpt" and (not isinstance(expected_account_id, str) or not expected_account_id or len(expected_account_id) > 100):
        raise chatgpt_auth.ChatGPTAuthError("Choose the intended ChatGPT account in Connection settings before sending this request.", 409, code="chatgpt_account_changed")
    trusted_token, context = chatgpt_auth.get_access_session(_user_id(), expected_account_id=expected_account_id) if provider == "chatgpt" else (None, None)
    config = resolve_provider(data, require_model=require_model, chatgpt_token=trusted_token)
    return replace(config, _chatgpt_session=context) if context else config


def _check_chatgpt_session(config, user_id: int) -> None:
    if config.provider == "chatgpt" and not chatgpt_auth.session_is_active(user_id, config._chatgpt_session):
        raise chatgpt_auth.ChatGPTAuthError("The ChatGPT account changed or signed out. Connect the intended account and try again.", 401, code="chatgpt_account_changed")


def _provider_events(config, messages, user_id: int):
    _check_chatgpt_session(config, user_id)
    events = stream_chat(config, messages)
    try:
        for event in events:
            _check_chatgpt_session(config, user_id)
            yield event
    finally:
        if hasattr(events, "close"):
            events.close()


def _rate_limit_exceeded() -> bool:
    now = time.monotonic()
    with _rate_lock:
        window = _request_windows[request.remote_addr or "local"]
        while window and window[0] <= now - RATE_LIMIT_WINDOW_SECONDS:
            window.popleft()
        if len(window) >= RATE_LIMIT_REQUESTS:
            return True
        window.append(now)
        return False


def _require_text(value: Any, name: str, maximum: int, *, empty: bool = False) -> str:
    if not isinstance(value, str) or len(value) > maximum or (not empty and not value.strip()):
        raise ProviderError(f"{name} must be {'text' if empty else 'non-empty text'} of at most {maximum:,} characters.")
    return value.strip()


def _chat_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    rows = data.get("messages")
    if not isinstance(rows, list) or not rows or len(rows) > MAX_HISTORY_MESSAGES:
        raise ProviderError(f"Send between 1 and {MAX_HISTORY_MESSAGES} chat messages.")
    cleaned: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("role"), str) or row["role"] not in {"user", "assistant"}:
            raise ProviderError("Chat messages must use the user or assistant role.")
        limit = 120_000 if row["role"] == "assistant" else MAX_MESSAGE_CHARS
        content = _require_text(row.get("content"), "Message", limit)
        cleaned.append({"role": row["role"], "content": content})
    if cleaned[-1]["role"] != "user":
        raise ProviderError("The last message must be your question.")
    if sum(len(row["content"]) for row in cleaned) > MAX_CONTEXT_CHARS:
        raise ProviderError("This conversation is too long for one request. Start a new chat or use a shorter text attachment.")
    style = data.get("responseStyle", "balanced")
    if not isinstance(style, str) or style not in ALLOWED_RESPONSE_STYLES:
        raise ProviderError("Choose a supported response style.")
    custom_prompt = _require_text(data.get("systemPrompt", ""), "Custom instructions", 6000, empty=True)
    system = (
        "You are JARVIS, a helpful personal AI assistant. Be accurate and clear about uncertainty. "
        "Answer questions, explain ideas, and help with writing and code. You do not have browser, "
        "file-system, or computer-control tools in this chat; never claim to have executed an action. "
    )
    system += {
        "balanced": "Use a clear, balanced amount of detail.",
        "concise": "Keep answers brief and direct.",
        "detailed": "Give thorough explanations with useful examples.",
        "professional": "Use a professional, composed tone.",
    }[style]
    if custom_prompt:
        system += "\nUser preferences:\n" + custom_prompt
    return [{"role": "system", "content": system}, *cleaned]


def _secret_key(name: str) -> bool:
    normalised = "".join(c for c in name.lower() if c.isalnum())
    return normalised in {"apikey", "secret", "password", "accesstoken", "refreshtoken", "authorization", "token"} or normalised.endswith("apikey")


def _has_secrets(value: Any) -> bool:
    if isinstance(value, dict):
        return any(_secret_key(str(key)) or _has_secrets(item) for key, item in value.items())
    if isinstance(value, list):
        return any(_has_secrets(item) for item in value)
    return False


def _without_secrets(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _without_secrets(item) for key, item in value.items() if not _secret_key(str(key))}
    if isinstance(value, list):
        return [_without_secrets(item) for item in value]
    return value


@app.before_request
def require_same_origin():
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return None
    origin = request.headers.get("Origin")
    if origin:
        try:
            parsed = urlsplit(origin)
            same_origin = parsed.scheme == request.scheme and parsed.netloc.lower() == request.host.lower()
        except ValueError:
            same_origin = False
        if not same_origin:
            return _json_error("This request must come from your JARVIS window.", 403)
    if request.headers.get("Sec-Fetch-Site") == "cross-site":
        return _json_error("This request must come from your JARVIS window.", 403)
    return None


@app.after_request
def response_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if request.path.startswith("/api/") or request.path == "/ask":
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(ProviderError)
def provider_error(error: ProviderError):
    payload = {"success": False, "error": error.message}
    if getattr(error, "code", None):
        payload["code"] = error.code
    if getattr(error, "request_id", None):
        payload["requestId"] = error.request_id
    if getattr(error, "canonical_url", None):
        payload["canonicalUrl"] = error.canonical_url
    return jsonify(payload), error.status_code


@app.errorhandler(413)
def request_too_large(_error):
    return _json_error("This request is too large. Use a shorter message or smaller text attachment.", 413)


@app.errorhandler(400)
def malformed_request(_error):
    return _json_error("The request format or hostname is invalid.", 400)


@app.route("/")
@login_required
def home():
    return render_template("index.html")


@app.route("/settings")
@login_required
def settings():
    return redirect("/?settings=1")


@app.route("/health")
def health():
    return jsonify({"ok": True, "version": "2.0", "provider": default_provider()})


@app.route("/api/config")
@login_required
def config_api():
    provider = default_provider()
    catalog = provider_catalog()
    selected = next(item for item in catalog if item["id"] == provider)
    return jsonify({
        "success": True,
        "provider": provider,
        "baseUrl": default_base_url(provider),
        "model": default_model(provider),
        "hasKey": selected["hasKey"],
        "providers": catalog,
        "appVersion": "2.0",
        "loginRequired": app.config["JARVIS_REQUIRE_LOGIN"],
        "displayName": current_user()["display_name"],
    })


@app.route("/api/chatgpt/status")
@login_required
def chatgpt_status_api():
    result = chatgpt_auth.status(_user_id())
    notice = session.pop("chatgpt_notice", None)
    if notice:
        result["notice"] = notice
    return jsonify(result)


@app.route("/api/chatgpt/sign-in", methods=["POST"])
@login_required
def chatgpt_sign_in_api():
    data = _data()
    account_id = data.get("accountId")
    reconsent = data.get("reconsent", False)
    if account_id is not None and (not isinstance(account_id, str) or len(account_id) > 100):
        return _json_error("Choose a valid saved account.", 400)
    if not isinstance(reconsent, bool):
        return _json_error("Reconsent must be true or false.", 400)
    if _rate_limit_exceeded():
        return _json_error("Too many sign-in requests. Wait a moment before trying again.", 429)
    browser_id = session.setdefault("chatgpt_browser_id", secrets.token_urlsafe(32))
    url = chatgpt_auth.start_sign_in(_user_id(), browser_id, request.host_url, account_id, reconsent)
    return jsonify({"success": True, "authorizationUrl": url})


@app.route("/auth/chatgpt/callback")
def chatgpt_callback():
    try:
        if current_user() is None:
            raise chatgpt_auth.ChatGPTAuthError("Sign in to your JARVIS workspace, then connect ChatGPT again.", 401)
        session["chatgpt_notice"] = chatgpt_auth.finish_sign_in(
            _user_id(), session.get("chatgpt_browser_id"), request.args.to_dict(flat=True)
        )
    except ProviderError as error:
        session["chatgpt_notice"] = error.message
    except Exception:
        session["chatgpt_notice"] = "ChatGPT sign-in could not be completed. Choose Continue with ChatGPT to try again."
    response = redirect("/?settings=1")
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.route("/api/chatgpt/select", methods=["POST"])
@login_required
def chatgpt_select_api():
    account_id = _data().get("accountId")
    if not isinstance(account_id, str) or not account_id or len(account_id) > 100:
        return _json_error("Choose a valid saved account.", 400)
    return jsonify(chatgpt_auth.select_account(_user_id(), account_id))


@app.route("/api/chatgpt/sign-out", methods=["POST"])
@login_required
def chatgpt_sign_out_api():
    account_id = _data().get("accountId")
    if account_id is not None and (not isinstance(account_id, str) or len(account_id) > 100):
        return _json_error("Choose a valid saved account.", 400)
    return jsonify(chatgpt_auth.sign_out(_user_id(), account_id))


@app.route("/api/models", methods=["POST"])
@login_required
def models_api():
    if _rate_limit_exceeded():
        return _json_error("Too many connection requests. Please wait a moment and try again.", 429)
    config = _resolve_connection(_data(), require_model=False)
    models = list_models(config)
    _check_chatgpt_session(config, _user_id())
    return jsonify({"success": True, "models": models})


@app.route("/api/chat", methods=["POST"])
@login_required
def chat_api():
    data = _data()
    config = _resolve_connection(data)
    messages = _chat_messages(data)
    user_id = _user_id()
    if _rate_limit_exceeded():
        return _json_error("Too many requests. Please wait a moment and try again.", 429)

    @stream_with_context
    def generate():
        try:
            for event in _provider_events(config, messages, user_id):
                yield json.dumps(event, ensure_ascii=False) + "\n"
        except ProviderError as error:
            event = {"type": "error", "message": error.message, "status": error.status_code}
            if getattr(error, "code", None):
                event["code"] = error.code
            if getattr(error, "request_id", None):
                event["requestId"] = error.request_id
            yield json.dumps(event) + "\n"
        except GeneratorExit:
            raise
        except Exception as error:
            # Never log provider request data, credentials, or upstream bodies.
            app.logger.warning("Chat stream failed (%s)", type(error).__name__)
            yield json.dumps({"type": "error", "message": "The reply could not be completed. Please try again."}) + "\n"

    return Response(generate(), mimetype="application/x-ndjson", headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})


@app.route("/api/conversations", methods=["GET", "POST"])
@login_required
def conversations_api():
    user_id = _user_id()
    if request.method == "GET":
        return jsonify({"success": True, "conversations": [dict(row) for row in list_conversations(user_id)]})
    data = _data()
    title = _require_text(data.get("title", "New chat"), "Chat title", 160)
    temporary = data.get("temporary", False)
    if not isinstance(temporary, bool):
        return _json_error("Temporary must be true or false.", 400)
    conversation_id = create_conversation(user_id, title, temporary=temporary)
    return jsonify({"success": True, "conversationId": conversation_id}), 201


@app.route("/api/conversations/<int:conversation_id>", methods=["GET", "PATCH", "DELETE"])
@login_required
def conversation_api(conversation_id: int):
    user_id = _user_id()
    if request.method == "DELETE":
        if not delete_conversation(user_id, conversation_id):
            return _json_error("Conversation not found.", 404)
        return jsonify({"success": True})
    if request.method == "PATCH":
        data = _data()
        title = None
        pinned = None
        if "title" in data:
            title = _require_text(data["title"], "Chat title", 160)
        if "pinned" in data:
            if not isinstance(data["pinned"], bool):
                return _json_error("Pinned must be true or false.", 400)
            pinned = data["pinned"]
        if title is None and pinned is None:
            return _json_error("Provide a title or a pinned value.", 400)
        if not update_conversation(user_id, conversation_id, title=title, pinned=pinned):
            return _json_error("Conversation not found.", 404)
        return jsonify({"success": True})
    result = get_conversation(user_id, conversation_id)
    if result is None:
        return _json_error("Conversation not found.", 404)
    conversation, messages = result
    return jsonify({"success": True, "conversation": dict(conversation), "messages": [dict(message) for message in messages]})


@app.route("/api/conversations/<int:conversation_id>/messages", methods=["POST"])
@login_required
def conversation_messages_api(conversation_id: int):
    data = _data()
    rows = data.get("messages")
    if not isinstance(rows, list) or len(rows) != 2 or any(not isinstance(row, dict) for row in rows):
        return _json_error("Provide one user message followed by one assistant reply.", 400)
    if rows[0].get("role") != "user" or rows[1].get("role") != "assistant":
        return _json_error("Provide one user message followed by one assistant reply.", 400)
    question = _require_text(rows[0].get("content"), "Question", MAX_MESSAGE_CHARS)
    reply = _require_text(rows[1].get("content"), "Reply", 120_000)
    if not add_exchange(_user_id(), conversation_id, question, reply):
        return _json_error("Conversation not found or temporary chat cannot be saved.", 404)
    return jsonify({"success": True}), 201


@app.route("/api/settings", methods=["GET", "PUT"])
@login_required
def settings_api():
    if request.method == "GET":
        return jsonify({"success": True, "settings": _without_secrets(get_settings(_user_id()))})
    data = _data()
    if _has_secrets(data):
        return _json_error("API keys and credentials cannot be saved in settings. Keep them in memory or your local .env file.", 400)
    try:
        payload_size = len(json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    except (ValueError, TypeError, RecursionError):
        return _json_error("Settings must contain valid, finite JSON values.", 400)
    if payload_size > 65_536:
        return _json_error("Settings are too large. Keep wallpaper image files in your browser's local storage.", 413)
    save_settings(_user_id(), data)
    return jsonify({"success": True, "settings": data})


@app.route("/api/import-local-history", methods=["POST"])
@login_required
def import_local_history_api():
    data = _data()
    rows = data.get("conversations")
    if not isinstance(rows, list) or len(rows) > 50:
        return _json_error("Provide a list of at most 50 conversations.", 400)
    imported_ids = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("messages"), list):
            continue
        title = row.get("title", "Imported chat")
        if not isinstance(title, str):
            title = "Imported chat"
        messages = []
        for message in row["messages"][:100]:
            if not isinstance(message, dict) or not isinstance(message.get("role"), str) or message["role"] not in {"user", "assistant"}:
                continue
            text = message.get("text", message.get("content", ""))
            if isinstance(text, str) and text.strip():
                messages.append({"role": message["role"], "text": text[:30_000]})
        conversation_id = import_conversation(_user_id(), title[:160], messages)
        if conversation_id is not None:
            imported_ids.append(conversation_id)
    return jsonify({"success": True, "imported": len(imported_ids), "conversationIds": imported_ids})


@app.route("/ask", methods=["POST"])
@login_required
def ask_compatibility():
    """Legacy non-streaming endpoint, now routed through the selected provider."""
    data = _data()
    if data.get("attachment"):
        return _json_error("This release supports text attachments. Paste the text into the new chat interface.", 400)
    question = _require_text(data.get("question"), "Question", MAX_MESSAGE_CHARS)
    history = data.get("history", [])
    messages = []
    if isinstance(history, list):
        for item in history[-(MAX_HISTORY_MESSAGES - 1):]:
            if isinstance(item, dict) and isinstance(item.get("role"), str) and item["role"] in {"user", "assistant"}:
                text = item.get("text", item.get("content", ""))
                if isinstance(text, str) and text.strip():
                    messages.append({"role": item["role"], "content": text})
    messages.append({"role": "user", "content": question})
    data["messages"] = messages
    config = _resolve_connection(data)
    normalised = _chat_messages(data)
    if _rate_limit_exceeded():
        return _json_error("Too many requests. Please wait a moment and try again.", 429)
    pieces = [event["content"] for event in _provider_events(config, normalised, _user_id()) if event["type"] == "token"]
    answer = "".join(pieces)
    conversation_id = data.get("conversationId")
    if data.get("saveHistory") is True and isinstance(conversation_id, int) and not isinstance(conversation_id, bool):
        if not add_exchange(_user_id(), conversation_id, question, answer):
            return _json_error("Conversation not found. Your response could not be saved.", 404)
    return jsonify({"success": True, "response": answer})


if __name__ == "__main__":
    app.run(
        host=os.getenv("JARVIS_HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "5000")),
        debug=False,
        threaded=True,
        use_reloader=False,
    )
