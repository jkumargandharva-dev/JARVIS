# JARVIS

A personal AI chat workspace built with **Python, Flask, and plain HTML/CSS/JavaScript**. Choose a wallpaper, keep your conversations organized, and connect either a local Ollama model or a compatible cloud provider.

JARVIS is an interface around the model you connect. It does not train its own model or control your computer.

![JARVIS workspace](docs/images/jarvis-workspace.jpg)

<details>
<summary>Wallpaper and appearance controls</summary>

![Wallpaper and appearance controls](docs/images/jarvis-appearance.jpg)

</details>

## Features

- Streaming replies with a stop control, formatted text, and copyable code.
- Ollama model discovery and cloud presets for Groq, OpenRouter, and Gemini, plus a custom OpenAI-compatible endpoint.
- Saved conversations with search, rename, pin, delete, and export.
- Preset wallpapers and custom image uploads, with brightness and blur controls.
- Text-file attachments for including notes or code in a conversation.
- Browser voice input and read-aloud where those browser APIs are supported.
- A local SQLite database for conversations, plus browser storage for appearance and connection preferences.
- Optional account login using the existing authentication system.

Cloud access requires the **matching provider, API key, base URL, and model ID**. A key for one service will not work with an unrelated endpoint, and services with different APIs need a separate adapter.

## Quick start on Windows

Install Python 3.11 or newer, open this folder in VS Code, and use its terminal:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open **http://127.0.0.1:5000**. Using the virtual environment's Python directly avoids PowerShell activation-policy issues.

On macOS or Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

The interface can open before a model is connected. A real AI reply requires a running Ollama model or a working cloud connection. See [the setup guide](docs/SETUP.md) for configuration and troubleshooting.

### Connect Ollama

1. Install [Ollama](https://ollama.com/download) on the same computer as JARVIS.
2. Download a model. For example, `ollama pull qwen2.5:0.5b` downloads [this small model](https://ollama.com/library/qwen2.5:0.5b); suitability, speed, and answer quality depend on your hardware and the chosen model.
3. Keep Ollama running, open JARVIS connection settings, and select **Ollama**.
4. Use `http://localhost:11434` as the base URL, fetch the installed models, and choose one.

Local Ollama normally needs no API key. Installing dependencies and downloading a model need network access; local inference can then run without a cloud provider when the selected model is installed locally.

### Connect a cloud provider

Select a provider, enter its API key, and select or enter a supported chat model. These presets use the OpenAI-compatible chat-completions API:

| Provider | Base URL |
| --- | --- |
| Groq | `https://api.groq.com/openai/v1` |
| OpenRouter | `https://openrouter.ai/api/v1` |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` |

Keys entered in the interface stay in page memory and are cleared on reload. For an optional persistent local configuration, copy `.env.example` to `.env` and fill in the relevant variables. `.env` is excluded from Git; never put a real key in `.env.example`.

Cloud requests send the prompt, included conversation context, and attached text to the selected provider. Provider availability, model access, usage limits, and pricing are managed by that provider.

## How it works

The browser calls the local Flask server. The server translates a chat request for the selected provider and streams the response back to the page. Ollama uses newline-delimited JSON; cloud connections use server-sent events. The frontend receives one consistent event format.

| Area | Location |
| --- | --- |
| Flask routes and request validation | `app.py` |
| Provider selection and streaming adapters | `providers.py` |
| SQLite conversation storage | `persistence_db.py` |
| Accounts and optional sign-in | `auth_db.py`, `auth_routes.py` |
| Interface and browser interactions | `templates/`, `static/` |
| Backend regression tests | `tests/` |

Existing databases are reused. You do not need to delete your chats or reinstall the database to use the rebuild. Keep a copy of `jarvis.sqlite3` before moving the app to another computer.

## Development and tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Run those commands with the virtual environment's Python. Tests use mocked provider responses and temporary SQLite databases, so they require no real API key and incur no model charges. GitHub Actions runs the backend checks on pushes and pull requests.

Tests cover streaming formats and failures, credential routing, settings validation, conversation ownership, and atomic message-pair storage. They do not establish live availability or answer quality for a provider; verify your own connection from the app.

## Current boundaries

- Designed for personal use on one computer. Default local mode does not require login; do not expose that mode publicly.
- Browser voice features vary by browser and may use the browser vendor's online speech service. They are separate from Ollama.
- Attachments currently provide text context; PDFs, images, and audio are not decoded as chat attachments.
- Stopping a response closes the stream. Whether a cloud provider also stops processing or billing immediately depends on the provider.
- Conversations live in SQLite; custom wallpaper data lives in the browser. Back up the database or export important chats before moving installations. Clearing browser storage removes its saved wallpaper without deleting the SQLite database.

## API references

- [Ollama chat](https://docs.ollama.com/api/chat), [installed models](https://docs.ollama.com/api/tags), and [streaming errors](https://docs.ollama.com/api/errors)
- [Groq API reference](https://console.groq.com/docs/api-reference)
- [OpenRouter streaming](https://openrouter.ai/docs/api_reference/streaming)
- [Gemini OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai)
