# JARVIS

A personal AI chat workspace built with **Python, Flask, and plain HTML/CSS/JavaScript**. Choose a wallpaper, keep your conversations organized, and connect your ChatGPT account, a local Ollama model, or a compatible cloud API.

JARVIS is an interface around the model you connect. It does not train its own model or control your computer.

![JARVIS workspace](docs/images/jarvis-workspace.jpg)

<details>
<summary>Wallpaper and appearance controls</summary>

![Wallpaper and appearance controls](docs/images/jarvis-appearance.jpg)

</details>

<details>
<summary>ChatGPT connection setup</summary>

![ChatGPT connection before account sign-in](docs/images/jarvis-chatgpt-connection.jpg)

</details>

## Features

- Streaming replies with a stop control, formatted text, and copyable code.
- **Continue with ChatGPT** for account-authorized plan usage, with the model choices available to that account.
- Ollama model discovery and optional API-key presets for OpenAI, Groq, OpenRouter, and Gemini, plus a custom compatible endpoint.
- Saved conversations with search, rename, pin, delete, and export.
- Preset wallpapers and custom image uploads, with brightness and blur controls.
- Text-file attachments for including notes or code in a conversation.
- Browser voice input and read-aloud where those browser APIs are supported.
- A local SQLite database for conversations, plus browser storage for appearance and connection preferences.
- Optional account login using the existing authentication system.

API-key connections require the **matching provider, API key, base URL, and model ID**. ChatGPT account sign-in is a separate connection and does not require an API key.

## Quick start on Windows

Install Python 3.11 or newer, then double-click **`start-jarvis.cmd`** in the project folder. You can also run it from the VS Code terminal:

```powershell
.\start-jarvis.cmd
```

The launcher creates `.venv` on the first run and installs dependencies when needed. Later runs reuse that environment; a change to `requirements.txt` triggers installation again. Leave its window open while using JARVIS and open the local URL it prints, normally **http://127.0.0.1:5000**.

<details>
<summary>Manual setup in VS Code</summary>

Open this folder in VS Code and use its terminal:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Using the virtual environment's Python directly avoids PowerShell activation-policy issues.

</details>

On macOS or Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

The interface can open before a model is connected. A real AI reply requires authorized ChatGPT plan access, a running Ollama model, or a working API-key connection. See [the setup guide](docs/SETUP.md) for configuration and troubleshooting.

### Connect your ChatGPT account — default

1. Open connection settings and select **ChatGPT · use your plan**.
2. Choose **Continue with ChatGPT**. Complete sign-in and review the permission to use your ChatGPT plan in the OpenAI page that opens.
3. Return to JARVIS, choose **Load models**, select a model returned for your account, and choose **Save connection**.

New installations select ChatGPT by default; an existing saved provider selection is retained.

This route is designed for the official [Sign in with ChatGPT flow for open-source and locally hosted apps](https://developers.openai.com/siwc/token-sharing-open-source). Account eligibility, granted permissions, and shared plan limits determine availability. It does not give JARVIS access to your existing ChatGPT conversations or memories. See [OpenAI's plan-usage guidance](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites).

JARVIS does **not** automatically switch to a paid API when plan usage is unavailable. The optional OpenAI API-key connection uses [separate API-platform billing](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform). Your ChatGPT consent and a real account-backed reply still need to be completed on your own computer.

### Check a connection

After setup and any required account sign-in, this command checks the configured provider's model-list endpoint without generating a reply:

```powershell
.\.venv\Scripts\python.exe check_connection.py
```

For an explicit live test, add `--chat` and a model you have installed or can access:

```powershell
.\.venv\Scripts\python.exe check_connection.py --provider ollama --chat --model qwen2.5:0.5b
```

The live test sends one short prompt. ChatGPT checks use the locally authorized account and its applicable allowance; API-key providers may charge for usage. Keys for those optional providers come from local environment variables or `.env`. Add `--json` for a report that excludes credentials, endpoint URLs, and prompt/reply text. See [the release checklist](docs/RELEASE_CHECK.md) for verification status and [the demo guide](docs/DEMO.md) for recording actual results.

### Connect Ollama

1. Install [Ollama](https://ollama.com/download) on the same computer as JARVIS.
2. Download a model. For example, `ollama pull qwen2.5:0.5b` downloads [this small model](https://ollama.com/library/qwen2.5:0.5b); suitability, speed, and answer quality depend on your hardware and the chosen model.
3. Keep Ollama running, open JARVIS connection settings, and select **Ollama**.
4. Use `http://localhost:11434` as the base URL, fetch the installed models, and choose one.

Local Ollama normally needs no API key. Installing dependencies and downloading a model need network access; local inference can then run without a cloud provider when the selected model is installed locally.

### Connect an optional API-key provider

Select a provider, enter its API key, and select or enter a supported chat model. Use these base URLs:

| Provider | Base URL |
| --- | --- |
| OpenAI API — separate billing | `https://api.openai.com/v1` |
| Groq | `https://api.groq.com/openai/v1` |
| OpenRouter | `https://openrouter.ai/api/v1` |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` |

Keys entered in the interface stay in page memory and are cleared on reload. For an optional persistent local configuration, copy `.env.example` to `.env` and fill in the relevant variables. `.env` is excluded from Git; never put a real key in `.env.example`.

ChatGPT and other cloud requests send the prompt, included JARVIS conversation context, and attached text to the selected service. Availability, model access, usage limits, and any charges depend on the selected connection.

## How it works

The browser calls the local Flask server. The server translates a chat request for the selected connection and streams the response back. ChatGPT account access uses the Responses API with its authorized OAuth token. Ollama uses newline-delimited JSON; other cloud adapters handle their supported server-sent events. The frontend receives one consistent event format.

| Area | Location |
| --- | --- |
| Flask routes and request validation | `app.py` |
| Provider selection and streaming adapters | `providers.py` |
| ChatGPT account authorization and local credential storage | `chatgpt_auth.py` |
| SQLite conversation storage | `persistence_db.py` |
| Optional JARVIS account sign-in | `auth_db.py`, `auth_routes.py` |
| Interface and browser interactions | `templates/`, `static/` |
| Windows setup and launch | `start-jarvis.cmd` |
| Provider diagnostics | `check_connection.py` |
| Backend regression tests | `tests/` |

Existing databases are reused. You do not need to delete your chats or reinstall the database to use the rebuild. Keep a copy of `jarvis.sqlite3` before moving the app to another computer.

## Development and tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Run those commands with the virtual environment's Python. The Python test suite uses mocked provider responses, generated test identities, and temporary SQLite databases, so it requires no real account credentials or model charges. GitHub Actions runs these checks on pushes and pull requests, checks the Windows launcher, and has a separate real Ollama smoke job on pushes. See [the release checklist](docs/RELEASE_CHECK.md) for recorded results.

The isolated suite covers streaming formats and failures, ChatGPT authorization handling, credential routing, settings validation, conversation ownership, and atomic message-pair storage. It does not establish live ChatGPT account access or answer quality; complete your own connection in the app.

## Current boundaries

- Designed for personal use on one computer. Default local mode does not require login; do not expose that mode publicly.
- Browser voice features vary by browser and may use the browser vendor's online speech service. They are separate from Ollama.
- Attachments currently provide text context; PDFs, images, and audio are not decoded as chat attachments.
- Stopping a response closes the stream. Whether a cloud provider also stops processing or billing immediately depends on the provider.
- Conversations live in SQLite; custom wallpaper data lives in the browser. Back up the database or export important chats before moving installations. Clearing browser storage removes its saved wallpaper without deleting the SQLite database.

## API references

- [ChatGPT account sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in), [account models and inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference), and [preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)
- [Ollama chat](https://docs.ollama.com/api/chat), [installed models](https://docs.ollama.com/api/tags), and [streaming errors](https://docs.ollama.com/api/errors)
- [Groq API reference](https://console.groq.com/docs/api-reference)
- [OpenRouter streaming](https://openrouter.ai/docs/api_reference/streaming)
- [Gemini OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai)
