from __future__ import annotations

import base64
import binascii
import os
import time
from collections import defaultdict, deque
from typing import Any

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request, session
from google import genai
from google.genai import types

from auth_db import init_db
from auth_routes import auth, login_required
from persistence_db import (
    add_message,
    create_conversation,
    delete_conversation,
    get_conversation,
    get_settings,
    import_conversation,
    init_persistence_db,
    list_conversations,
    save_settings,
    set_conversation_pinned,
)


load_dotenv()

# Keep the frontend contract stable while allowing deployment-specific limits.
MAX_REQUEST_BYTES = int(os.getenv("JARVIS_MAX_REQUEST_BYTES", str(10 * 1024 * 1024)))
MAX_QUESTION_CHARS = int(os.getenv("JARVIS_MAX_QUESTION_CHARS", "12000"))
MAX_HISTORY_MESSAGES = int(os.getenv("JARVIS_MAX_HISTORY_MESSAGES", "30"))
MAX_HISTORY_MESSAGE_CHARS = int(os.getenv("JARVIS_MAX_HISTORY_MESSAGE_CHARS", "8000"))
MAX_IMAGE_BYTES = int(os.getenv("JARVIS_MAX_IMAGE_BYTES", str(6 * 1024 * 1024)))
RATE_LIMIT_REQUESTS = int(os.getenv("JARVIS_RATE_LIMIT_REQUESTS", "30"))
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("JARVIS_RATE_LIMIT_WINDOW_SECONDS", "60"))
MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")

ALLOWED_RESPONSE_STYLES = {"balanced", "concise", "detailed", "professional"}
ALLOWED_IMAGE_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES
app.config["SECRET_KEY"] = os.getenv("FLASK_SECRET_KEY")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.getenv("FLASK_COOKIE_SECURE", "0") == "1"
app.config["PERMANENT_SESSION_LIFETIME"] = 60 * 60 * 24 * 30

if not app.config["SECRET_KEY"]:
    app.logger.warning("FLASK_SECRET_KEY is not configured; authentication sessions will be unavailable.")

app.register_blueprint(auth)
init_db()
init_persistence_db()

# This is intentionally a small in-memory limiter for the local-first phase.
# It prevents accidental request storms but is not a replacement for a shared
# production rate limiter when accounts/cloud persistence are introduced.
_request_windows: dict[str, deque[float]] = defaultdict(deque)


def _json_error(message: str, status_code: int):
    return jsonify({"success": False, "error": message}), status_code


def _client_ip() -> str:
    # Do not trust forwarded headers in the local app unless a trusted proxy is
    # explicitly configured later.
    return request.remote_addr or "local"


def _rate_limit_exceeded() -> bool:
    now = time.monotonic()
    window = _request_windows[_client_ip()]
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS

    while window and window[0] <= cutoff:
        window.popleft()

    if len(window) >= RATE_LIMIT_REQUESTS:
        return True

    window.append(now)
    return False


def _clean_text(value: Any, max_chars: int) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:max_chars]


def _normalise_history(raw_history: Any) -> list[dict[str, str]]:
    if not isinstance(raw_history, list):
        return []

    cleaned: list[dict[str, str]] = []
    for item in raw_history[-MAX_HISTORY_MESSAGES:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        text = _clean_text(item.get("text"), MAX_HISTORY_MESSAGE_CHARS)
        if role in {"user", "assistant"} and text:
            cleaned.append({"role": role, "text": text})
    return cleaned


def _decode_image(data_url: Any) -> tuple[bytes, str] | None:
    if not isinstance(data_url, str) or not data_url:
        return None

    try:
        header, encoded = data_url.split(",", 1)
        if not header.startswith("data:") or ";base64" not in header:
            raise ValueError("Invalid image data URL")

        mime_type = header[5:].split(";", 1)[0].lower()
        if mime_type not in ALLOWED_IMAGE_MIME_TYPES:
            raise ValueError("Unsupported image type")

        image_bytes = base64.b64decode(encoded, validate=True)
        if not image_bytes or len(image_bytes) > MAX_IMAGE_BYTES:
            raise ValueError("Image is empty or too large")
        return image_bytes, mime_type
    except (ValueError, UnicodeError, binascii.Error):
        return None


def _build_system_instruction(response_style: str, confirm_actions: bool) -> str:
    instruction = (
        "You are JARVIS, a helpful, highly intelligent AI assistant. "
        "Be accurate, transparent about uncertainty, and do not claim to have "
        "performed actions you cannot actually perform. "
    )

    style_instructions = {
        "concise": "Provide brief, direct answers with no unnecessary filler. ",
        "detailed": "Provide comprehensive explanations with useful structure and examples. ",
        "professional": "Maintain a formal, professional, and corporate tone. ",
        "balanced": "Balance clarity, useful detail, and brevity. ",
    }
    instruction += style_instructions[response_style]

    if confirm_actions:
        instruction += (
            "For any request to perform a consequential system action, ask for "
            "explicit confirmation before proceeding. "
        )
    else:
        instruction += (
            "Explain what would be required for consequential system actions; "
            "never imply that an action was executed when no tool is available. "
        )

    return instruction


def _build_prompt(question: str, history: list[dict[str, str]], system_instruction: str) -> str:
    parts = [f"System Context: {system_instruction}"]
    for message in history:
        speaker = "User" if message["role"] == "user" else "JARVIS"
        parts.append(f"{speaker}: {message['text']}")
    if question:
        parts.append(f"User: {question}")
    else:
        parts.append("User: [Attached an image]")
    return "\n\n".join(parts)


@app.errorhandler(413)
def request_too_large(_error):
    return _json_error("This request is too large. Please use a smaller prompt or attachment.", 413)


@app.errorhandler(400)
def malformed_request(_error):
    return _json_error("The request format is invalid.", 400)


@app.route("/")
@login_required
def home():
    return render_template("index.html")


@app.route("/settings")
@login_required
def settings():
    return render_template("settings.html")


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"ok": True, "configured": bool(os.getenv("GEMINI_API_KEY"))})


@app.route("/api/conversations", methods=["GET", "POST"])
@login_required
def conversations_api():
    user_id = int(session["user_id"])
    if request.method == "GET":
        rows = list_conversations(user_id)
        return jsonify({
            "success": True,
            "conversations": [dict(row) for row in rows],
        })

    data = request.get_json(silent=True) or {}
    title = _clean_text(data.get("title"), 160) or "New Chat"
    temporary = bool(data.get("temporary", False))
    conversation_id = create_conversation(user_id, title, temporary=temporary)
    return jsonify({"success": True, "conversationId": conversation_id}), 201


@app.route("/api/conversations/<int:conversation_id>", methods=["GET", "PATCH", "DELETE"])
@login_required
def conversation_api(conversation_id: int):
    user_id = int(session["user_id"])
    if request.method == "PATCH":
        data = request.get_json(silent=True) or {}
        if not isinstance(data.get("pinned"), bool):
            return _json_error("The pinned value must be true or false.", 400)
        if not set_conversation_pinned(user_id, conversation_id, data["pinned"]):
            return _json_error("Conversation not found.", 404)
        return jsonify({"success": True, "pinned": data["pinned"]})

    if request.method == "DELETE":
        if not delete_conversation(user_id, conversation_id):
            return _json_error("Conversation not found.", 404)
        return jsonify({"success": True})

    result = get_conversation(user_id, conversation_id)
    if result is None:
        return _json_error("Conversation not found.", 404)
    conversation, messages = result
    return jsonify({
        "success": True,
        "conversation": dict(conversation),
        "messages": [dict(message) for message in messages],
    })


@app.route("/api/settings", methods=["GET", "PUT"])
@login_required
def settings_api():
    user_id = int(session["user_id"])
    if request.method == "GET":
        return jsonify({"success": True, "settings": get_settings(user_id)})
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _json_error("Settings must be a JSON object.", 400)
    save_settings(user_id, data)
    return jsonify({"success": True, "settings": get_settings(user_id)})


@app.route("/api/import-local-history", methods=["POST"])
@login_required
def import_local_history_api():
    user_id = int(session["user_id"])
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("conversations"), list):
        return _json_error("A conversations list is required.", 400)

    imported_ids = []
    for item in data["conversations"][:50]:
        if not isinstance(item, dict):
            continue
        messages = item.get("messages", [])
        if not isinstance(messages, list):
            continue
        conversation_id = import_conversation(
            user_id,
            _clean_text(item.get("title"), 160) or "Imported Chat",
            messages,
        )
        if conversation_id is not None:
            imported_ids.append(conversation_id)
    return jsonify({"success": True, "imported": len(imported_ids), "conversationIds": imported_ids})


@app.route("/ask", methods=["POST"])
@login_required
def ask():
    if _rate_limit_exceeded():
        return _json_error("Too many requests. Please wait a moment and try again.", 429)

    if not os.getenv("GEMINI_API_KEY"):
        return _json_error("JARVIS is not configured with an AI provider key.", 503)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _json_error("Please send a valid JSON request.", 400)

    question = _clean_text(data.get("question"), MAX_QUESTION_CHARS)
    attachment_data = data.get("attachment")
    history = _normalise_history(data.get("history", []))
    response_style = data.get("responseStyle", "balanced")
    if response_style not in ALLOWED_RESPONSE_STYLES:
        response_style = "balanced"
    confirm_actions = data.get("confirmActions", True)
    if not isinstance(confirm_actions, bool):
        confirm_actions = True
    conversation_id = data.get("conversationId")
    if not isinstance(conversation_id, int) or conversation_id <= 0:
        conversation_id = None
    save_history = data.get("saveHistory", False) is True

    image = _decode_image(attachment_data) if attachment_data else None
    if attachment_data and image is None:
        return _json_error("That image is invalid, unsupported, or too large.", 400)

    if not question and image is None:
        return _json_error("Please enter a question or attach a supported image.", 400)

    system_instruction = _build_system_instruction(response_style, confirm_actions)
    contents_to_send: list[Any] = [
        _build_prompt(question, history, system_instruction)
    ]
    if image is not None:
        image_bytes, mime_type = image
        contents_to_send.append(
            types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
        )

    try:
        client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=contents_to_send,
        )
        answer = _clean_text(getattr(response, "text", ""), 30000)
        if not answer:
            return _json_error("JARVIS returned an empty response. Please try again.", 502)

        if save_history and conversation_id is not None:
            user_id = int(session["user_id"])
            user_text = question or "[Attached an image]"
            add_message(user_id, conversation_id, "user", user_text)
            add_message(user_id, conversation_id, "assistant", answer)

        return jsonify({"success": True, "response": answer})
    except Exception as error:  # Provider-specific exceptions vary by SDK version.
        error_text = str(error).upper()
        if "429" in error_text or "RESOURCE_EXHAUSTED" in error_text:
            return _json_error("The AI provider quota is temporarily unavailable.", 429)
        if "API KEY" in error_text or "PERMISSION_DENIED" in error_text or "UNAUTHENTICATED" in error_text:
            return _json_error("The AI provider configuration is invalid.", 503)
        app.logger.exception("AI request failed: %s", type(error).__name__)
        return _json_error("JARVIS could not process the request right now.", 502)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(
        host="0.0.0.0",
        port=port,
        debug=False,
        threaded=True,
        use_reloader=False
    )
