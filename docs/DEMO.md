# Record a short JARVIS demonstration

Aim for **60–90 seconds** showing a few working features. Complete the relevant checks in [RELEASE_CHECK.md](RELEASE_CHECK.md) first. Use a clean demonstration conversation and keep API-key fields, `.env`, and personal messages off screen.

## Shot list

| Time | Show | Suggested narration |
| --- | --- | --- |
| 0–10 seconds | Open the JARVIS workspace. | “This is JARVIS, a personal AI workspace I’m rebuilding as a student project with Python, Flask, and HTML, CSS, and JavaScript.” |
| 10–25 seconds | Switch a wallpaper and adjust blur or brightness. | “The workspace has preset wallpapers, image uploads, and appearance controls.” |
| 25–35 seconds | Show the selected connection and model, with credential fields and private account details closed. | “It supports ChatGPT account sign-in, local Ollama, and optional compatible APIs. This recording uses [actual connection and model].” |
| 35–60 seconds | Send a short question and let the real reply stream. | “Here is a real response from that connected model.” Then let the interface speak for itself. |
| 60–75 seconds | Rename or pin the chat, then reopen it from history. | “I can organize saved conversations and return to them later.” |
| 75–90 seconds | Open the repository's README and setup section. | “The repository includes setup instructions, a connection checker, and automated integration tests. The AI replies come from the selected model.” |

Use a prompt you can assess, such as **“Explain a stack in three short bullet points.”** Show the actual answer. If generation takes longer, make a visible cut or shorten another segment; do not imply a response time that was not observed.

### If no live provider is available yet

Record an **“Interface preview”** instead. Show wallpapers, settings, and conversation controls using clearly labelled demonstration data. Replace the generation segment with: “The interface and connection adapters are implemented. ChatGPT account consent and a real reply on my computer are still pending.”

Only include microphone or read-aloud footage after it works on the recording device. The first recording does not need every feature.

## LinkedIn text — unpublished draft

> I’m rebuilding JARVIS as a student project: a customizable AI chat workspace built with Python, Flask, and HTML/CSS/JavaScript.
>
> The rebuild includes wallpapers, saved conversations, streaming chat, a Windows launcher, and a connection checker. It supports ChatGPT account sign-in, local Ollama, and optional compatible API providers.
>
> The backend has automated tests, and the interface has been checked with mocked responses. My ChatGPT account consent, real account-backed replies, and microphone checks are still pending on my own setup. Account usage follows the permissions and limits of the selected connection.
>
> JARVIS is an interface around the selected model; I haven’t trained a new language model. My focus is making the workspace useful and understandable as a student project.
>
> GitHub: https://github.com/jkumargandharva-dev/JARVIS
>
> #Python #StudentProjects

Before publishing, replace the verification paragraph with the actual results recorded in the release checklist and link to the reviewed commit or release. This file is a draft only; it does not publish a post.
