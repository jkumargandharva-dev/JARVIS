# Set up JARVIS

## 1. Open the project in VS Code

Install Python 3.11 or newer. Open the repository folder using **File → Open Folder**, then open a terminal inside that folder.

For the easiest start, double-click `start-jarvis.cmd` or run this in the VS Code terminal:

```powershell
.\start-jarvis.cmd
```

It creates `.venv` on the first run, installs the production dependencies when needed, prints the local address, and runs JARVIS in that window. Later runs reuse the environment unless `requirements.txt` changes. The first setup needs network access to download dependencies.

To perform setup without starting the server:

```powershell
.\start-jarvis.cmd --setup-only
```

This mode exits after setup and does not pause. For manual setup, create a virtual environment and install the production dependencies yourself:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If VS Code asks you to choose an interpreter, choose `.venv\Scripts\python.exe`. The application does not require Node.js or a frontend build step.

For macOS or Linux, use `python3 -m venv .venv`, then `.venv/bin/python` in place of the Windows Python path.

## 2. Start the application

The launcher starts the server after setup. For a manual launch:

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

### ChatGPT account — default

New installations default to **ChatGPT**; an existing saved provider selection is retained. No API key is required for this account-based route.

1. Start JARVIS and open connection settings.
2. Select **ChatGPT · use your plan** and choose **Continue with ChatGPT**. Use the launcher's `http://127.0.0.1:PORT` address for this flow, normally `http://127.0.0.1:5000`.
3. In the OpenAI page, select the account you intend to use and review the permission to use its ChatGPT plan. Complete this consent yourself.
4. Return to JARVIS and choose **Load models**. Select a model from the account-specific list, choose **Save connection**, then send a short question.

The **Active account** control shows the selected connection. **Add account** starts a separate authorization, **Reauthorize** lets you renew or review consent, and **Sign out** ends the selected local session. After changing accounts, load that account's model list again. Use **Manage ChatGPT usage** to review the applicable usage controls.

OpenAI documents this flow for [open-source and locally hosted apps](https://developers.openai.com/siwc/token-sharing-open-source). Plan use depends on your account, the permissions you grant, feature availability, and shared usage limits. It does not import your existing ChatGPT conversations or memories. Review app usage and limits in [ChatGPT Settings → Usage](https://chatgpt.com/settings/usage).

JARVIS will not automatically fall back to another paid connection if ChatGPT plan usage is unavailable. Selecting the separate **OpenAI API** option requires an API key and uses [API-platform billing](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform), which is distinct from this sign-in route.

The application setup can be prepared without your credentials. Your sign-in consent and a real reply using your ChatGPT plan remain the steps to complete on your computer. See [OpenAI's account and plan-usage help](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites) if sign-in succeeds but plan permission or usage is unavailable.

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

### Optional API-key provider

Obtain your own key from the provider you want to use. Select its preset in JARVIS, enter the key, then fetch models or enter a supported chat model ID.

| Provider | Base URL | Key variable for optional `.env` setup |
| --- | --- | --- |
| OpenAI API — separate billing | `https://api.openai.com/v1` | `OPENAI_API_KEY` |
| Groq | `https://api.groq.com/openai/v1` | `GROQ_API_KEY` |
| OpenRouter | `https://openrouter.ai/api/v1` | `OPENROUTER_API_KEY` |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | `GEMINI_API_KEY` |
| Custom compatible service | Its documented API root | `CUSTOM_API_KEY` |

Use the API root shown above rather than a full operation URL such as `/chat/completions` or `/responses`. The app adds the endpoint path. A model-list response may include models unsuitable for this chat interface; choose a supported text-chat model.

The custom option is for **OpenAI-compatible chat-completions APIs**. An unrelated service's key or a different API shape will not work automatically.

## 4. Optional local environment configuration

Copy the example file:

```powershell
Copy-Item .env.example .env
```

The example selects the ChatGPT account route and leaves API keys blank:

```dotenv
JARVIS_PROVIDER=chatgpt
```

Complete ChatGPT sign-in from the interface and choose an available model with **Load models**. Do not paste account access or refresh tokens into `.env` or the API-key field.

To use Ollama instead, edit `.env` locally, for example:

```dotenv
JARVIS_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:0.5b
```

For an API-key provider, select the corresponding provider and add its real key and supported model ID to your local `.env`. The optional OpenAI API example uses `OPENAI_MODEL=gpt-5.4-mini`; this is independent of the account-specific ChatGPT model picker. Restart Flask after changing environment variables.

API keys entered in the browser are held in page memory and cleared on reload. Keys in `.env` persist on your computer. They are not returned by settings APIs or saved as preferences in SQLite. A changed custom endpoint does not automatically receive another provider's environment key. ChatGPT authorization uses separate local credential storage, handled by the sign-in flow.

ChatGPT registration and credential files are stored outside the repository:

| System | Application-data folder |
| --- | --- |
| Windows | `%LOCALAPPDATA%\JARVIS` |
| macOS | `~/Library/Application Support/JARVIS` |
| Linux | `$XDG_DATA_HOME/jarvis`, or `~/.local/share/jarvis` when unset |

`registrations.json` retains the installation/account registration mapping; `credentials.json` holds the authorization credentials. Keep both private and use the app's account controls. They do not belong in Git, screenshots, or troubleshooting reports. No client ID or client secret needs to be entered manually.

Never commit your populated `.env`, paste a real key into a screenshot, or place it in frontend source. `.env.example` contains blank placeholders only.

### Diagnose the configured connection

Run the checker with the same virtual environment:

```powershell
.\.venv\Scripts\python.exe check_connection.py
```

By default it uses the configured provider and calls only its model-list endpoint. It does not generate a reply. For ChatGPT, finish the interface sign-in first; the checker uses that locally saved authorization. A successful model-list check shows that the endpoint is reachable and accepted the request; it does not prove that a particular chat model can generate.

To test one real streamed reply from an installed Ollama model:

```powershell
.\.venv\Scripts\python.exe check_connection.py --provider ollama --chat --model qwen2.5:0.5b
```

For a cloud provider, set its key in your local `.env` or environment, replace `YOUR_CHAT_MODEL` with a supported model ID, and run:

```powershell
.\.venv\Scripts\python.exe check_connection.py --provider groq --chat --model YOUR_CHAT_MODEL --json
```

`--chat` sends one fixed short prompt. A successful result requires nonempty streamed text and a completion event. It calls generation directly, so a provider that does not support model discovery can still be tested. A ChatGPT check uses the applicable account allowance; an API-key cloud check may consume provider credit.

| Option | Behaviour |
| --- | --- |
| `--provider` | Select `chatgpt`, `openai`, `ollama`, `groq`, `openrouter`, `gemini`, or `custom` instead of the configured default. |
| `--model MODEL` | Supply the model ID; required for `--chat` unless a model is already configured. |
| `--chat` | Generate one real short streamed reply. |
| `--json` | Print a structured report without keys, base URLs, upstream bodies, or prompt/reply text. |

The checker reads `.env` beside the script; existing shell environment variables take priority. It has no key argument and cannot read an API key entered only in the browser. ChatGPT uses its separate local sign-in record in default local mode. With `JARVIS_REQUIRE_LOGIN=1`, use the signed-in JARVIS interface for ChatGPT checks; the command-line checker does not select another local user's account. Exit codes are **0** for a successful check, **1** for a provider or runtime failure, **2** for a configuration/argument error, and **130** if interrupted.

Record live results in [RELEASE_CHECK.md](RELEASE_CHECK.md). Share the JSON report when asking for troubleshooting help; keep your `.env` private.

## 5. Wallpapers, chats, and attachments

Use the appearance controls to choose a built-in wallpaper or upload your own image. Adjust brightness and blur to keep conversation text readable. Custom wallpaper data belongs to the local browser installation; retain the original image if you want to move it elsewhere.

Chats are saved in the local SQLite database. Use the conversation controls to rename, pin, delete, or export them. Closing and reopening the app preserves stored conversations.

Text attachments add their contents to the message context sent to the selected model. Use notes, plain text, Markdown, or code files. Large files are limited, and binary documents require a separate extraction feature.

Voice input and read-aloud depend on browser support and permissions. Some speech-recognition implementations use an online service even when chat uses a local model. Keyboard input remains available.

## 6. Optional JARVIS login

This controls JARVIS's own local account login. It is independent of **Continue with ChatGPT**, which authorizes the model connection. For the existing JARVIS account sign-in flow, configure:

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
| The launcher reports an incompatible or broken `.venv` | Close the app, rename that environment folder, and rerun the launcher. Keep `jarvis.sqlite3` and your project files. |
| A Python module is missing | Install `requirements.txt` with the same virtual-environment Python used to launch the app. |
| Ollama cannot be reached | Confirm Ollama is running and its URL is reachable from the Flask computer. |
| No Ollama models are listed | Download a model and compare the results of `ollama list`. |
| A cloud key is rejected | Check the selected provider, key, account access, and base URL. |
| ChatGPT asks you to connect | Complete Continue with ChatGPT and review the plan-use permission; do not enter an API key for this route. |
| ChatGPT signs in but cannot generate | Check granted plan permission, account model choices, and applicable usage limits. JARVIS will not switch to a paid API automatically. |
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
