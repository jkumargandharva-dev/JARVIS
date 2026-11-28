# Set up JARVIS

## 1. Open the project in VS Code

Install Python 3.11 or newer. Open the repository folder using **File → Open Folder**, then open a terminal inside that folder.

Create a virtual environment and install the production dependencies:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If VS Code asks you to choose an interpreter, choose `.venv\Scripts\python.exe`. The application does not require Node.js or a frontend build step.

For macOS or Linux, use `python3 -m venv .venv`, then `.venv/bin/python` in place of the Windows Python path.

## 2. Start the application

```powershell
.\.venv\Scripts\python.exe app.py
```

Leave the terminal running and open **http://127.0.0.1:5000** in your browser. Stop the server with Ctrl+C when finished.

The default host is `127.0.0.1`, for local use. If port 5000 is occupied, set another port in PowerShell before starting:

```powershell
$env:PORT = "5001"
.\.venv\Scripts\python.exe app.py
```

Then open `http://127.0.0.1:5001`.

## 3. Choose where replies come from

### Ollama on your computer

Install [Ollama](https://ollama.com/download), then download a model in another terminal:

```powershell
ollama pull qwen2.5:0.5b
```

This is an example of a small model, not a recommendation for every computer or task. Choose another model if your hardware and quality requirements call for it. Models consume storage and memory, and the first response may take longer while the model loads.

If Ollama is not already running, start it:

```powershell
ollama serve
```

If it says the port is already in use, the background Ollama application may already be serving. In JARVIS connection settings, choose Ollama, enter `http://localhost:11434`, fetch models, and select one of the installed model names.

You can inspect installed models from a terminal:

```powershell
ollama list
```

JARVIS talks to Ollama from its Python server. Running Flask on the same computer as Ollama makes `localhost` refer to the correct machine. Hosting Flask elsewhere requires a separately configured reachable model server.

### Cloud provider

Obtain your own key from the provider you want to use. Select its preset in JARVIS, enter the key, then fetch models or enter a supported chat model ID.

| Provider | Base URL | Key variable for optional `.env` setup |
| --- | --- | --- |
| Groq | `https://api.groq.com/openai/v1` | `GROQ_API_KEY` |
| OpenRouter | `https://openrouter.ai/api/v1` | `OPENROUTER_API_KEY` |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | `GEMINI_API_KEY` |
| Custom compatible service | Its documented API root | `CUSTOM_API_KEY` |

Use the API root shown above, not the full `/chat/completions` URL. The app adds the endpoint path. A model-list response may include non-chat models; choose a model that supports chat completion.

The custom option is for **OpenAI-compatible chat-completions APIs**. An unrelated service's key or a different API shape will not work automatically.

## 4. Optional local environment configuration

Copy the example file:

```powershell
Copy-Item .env.example .env
```

Edit `.env` locally. To start with Ollama, for example:

```dotenv
JARVIS_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:0.5b
```

For a cloud provider, select the corresponding provider and add its real key and supported model ID to your local `.env`. Restart Flask after changing environment variables.

Keys entered in the browser are held in page memory and cleared on reload. Keys in `.env` persist on your computer. They are not returned by settings APIs or saved as preferences in SQLite. A changed custom endpoint does not automatically receive another provider's environment key.

Never commit your populated `.env`, paste a real key into a screenshot, or place it in frontend source. `.env.example` contains blank placeholders only.

## 5. Wallpapers, chats, and attachments

Use the appearance controls to choose a built-in wallpaper or upload your own image. Adjust brightness and blur to keep conversation text readable. Custom wallpaper data belongs to the local browser installation; retain the original image if you want to move it elsewhere.

Chats are saved in the local SQLite database. Use the conversation controls to rename, pin, delete, or export them. Closing and reopening the app preserves stored conversations.

Text attachments add their contents to the message context sent to the selected model. Use notes, plain text, Markdown, or code files. Large files are limited, and binary documents require a separate extraction feature.

Voice input and read-aloud depend on browser support and permissions. Some speech-recognition implementations use an online service even when chat uses a local model. Keyboard input remains available.

## 6. Optional login

For the existing account sign-in flow, configure:

```dotenv
JARVIS_REQUIRE_LOGIN=1
FLASK_SECRET_KEY=replace-with-a-long-random-secret-generated-on-your-computer
```

Use the register or login page shown by the application. Existing accounts and conversations remain in the same database. Default local mode provides a personal workspace without requiring registration.

Google sign-in is an optional existing integration. It needs your own OAuth application and matching redirect URI; it is not required for local chat or email/password sign-in.

## 7. Data and backups

The default database is `jarvis.sqlite3` beside the application. `JARVIS_DATABASE` can point to another local path. To back it up reliably, stop Flask and copy the database file. Keep your existing database when updating the code; schema setup adds missing tables or columns without requiring a reset.

The application is intended to run locally. Turning on login alone is not a complete production deployment plan.

## Troubleshooting

| Problem | Check |
| --- | --- |
| Python or `py` is not found | Install Python and restart the terminal; check `py --version` or `python --version`. |
| A Python module is missing | Install `requirements.txt` with the same virtual-environment Python used to launch the app. |
| Ollama cannot be reached | Confirm Ollama is running and its URL is reachable from the Flask computer. |
| No Ollama models are listed | Download a model and compare the results of `ollama list`. |
| A cloud key is rejected | Check the selected provider, key, account access, and base URL. |
| A model cannot be found | Fetch models again or verify the provider's exact model ID. |
| Rate limit or quota error | Check the provider account's current limits and usage. |
| First reply is slow | A local model may be loading or exceed comfortable memory capacity. Try a suitable smaller model. |
| Voice input is unavailable | Check browser API support and microphone permission; use text input if unsupported. |
| Saved preferences disappear | Check whether the browser is in private mode or its storage was cleared. |

## Run regression checks

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

These checks use temporary databases and fake HTTP responses. They validate integration behaviour without contacting a model or spending API credit. A successful test run does not replace trying your own configured provider.
