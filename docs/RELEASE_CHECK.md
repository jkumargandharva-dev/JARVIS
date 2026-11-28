# JARVIS release check

**Status: local tests, browser review, and all three CI jobs passed.** JARVIS opens directly, defaults to Ollama, and offers optional API-key connections. There are no login, signup, or provider sign-in screens. Local Ollama needs no account credential; all optional API keys remain blank for the user to fill in locally. The selected model and microphone behaviour still need checking on the computer used for the demonstration.

## Acceptance record

Update this table with the actual result, date, and relevant commit or CI run. Keep credentials and personal conversation content out of the record.

The current no-login build is [commit `ba9cec1`](https://github.com/jkumargandharva-dev/JARVIS/commit/ba9cec1f30355687165b2543417725c72940c963). Its full suite passed **71 tests** locally and on both CI platforms, and all three jobs succeeded in [JARVIS checks run 46146741565](https://github.com/jkumargandharva-dev/JARVIS/actions/runs/46146741565). Browser review covered the same source.

| Check | Current evidence | Remaining check |
| --- | --- | --- |
| Backend regression suite | **71 tests passed locally and on Ubuntu and Windows CI** for the current no-login update. | Re-run after relevant code changes. |
| GitHub Actions | **All three jobs passed:** Ubuntu backend checks, Windows launcher and backend checks, and live Ollama integration. | Re-run after relevant code changes. |
| Direct workspace and connection controls | **Browser review passed on the latest source:** `/` opens directly into the workspace. Connections lists only Ollama, OpenAI API, Groq, OpenRouter, Gemini, and custom, with no account controls or authorization option. OpenAI shows a blank key, `gpt-5.4-mini`, and separate-billing guidance. The [workspace screenshot](images/jarvis-workspace.jpg) was refreshed from this version. | Recheck after relevant interface changes. |
| Interface and streaming behaviour | Current automated checks passed, and CI completed two real streamed exchanges through Flask. Browser review confirmed the workspace and connection controls. | Complete a real reply and check Stop in the browser used for recording. |
| Saved chats | Passing local and CI regression coverage includes persistence, rename/pin, conversation isolation, and atomic message-pair saves. | Reopen the actual recorded conversation after restarting JARVIS. |
| Windows launcher | Current Windows CI passed `--setup-only` in a path containing spaces, dependency reuse from a different working directory, and Flask startup with a successful `/health` check. The normal interactive pause branch was statically reviewed only. | Check normal double-click launch on the student's Windows computer. |
| Connection checker | Automated checks passed for metadata/chat modes, failures, and report redaction. Live Ollama CI also passed model discovery and explicit `--chat` generation. | Check the intended provider on the user's computer. |
| Local Ollama | **Real inference passed in GitHub-hosted Linux CI** with Ollama `v0.40.19` and `smollm2:135m`: model discovery, checker generation, and two streamed Flask turns all completed. | Verify the chosen model's quality and performance on the user's computer. |
| Cloud provider | **Not verified live.** No provider credential is configured in this build environment. | Configure the intended provider locally and complete one real streamed reply. |
| Microphone and read-aloud | **Not verified on the user's browser/device.** | Check browser support, permission, recognized text, and audible output. |

Passing model discovery confirms an endpoint can list models. Record a completed `--chat` check separately as evidence of generation. Neither check measures answer quality or establishes support for every model from that provider.

The CI model `smollm2:135m` is an integration smoke test, not a recommendation for answer quality or performance. Its successful run does not verify the user's laptop or optional cloud credentials.

## Local acceptance steps

1. Start JARVIS and confirm the workspace opens directly without a login or signup screen.
2. Select an installed Ollama model with Load models, or enter your own key for the chosen API provider. Run the matching checker command from [SETUP.md](SETUP.md).
3. Send a harmless short question and confirm that a nonempty reply finishes. Try Stop during a separate reply and confirm that the interface becomes usable again.
4. Rename and pin the completed chat. Restart JARVIS, reopen it, and verify the saved messages.
5. Change a preset wallpaper, upload a local image, and adjust the appearance controls. Confirm that text remains readable and the chosen appearance survives a reload.
6. If showing voice, test it in the same browser and microphone setup used for recording. Otherwise omit voice from the demonstration.

## Record live results on the user's computer

| Item | Result to fill in after testing |
| --- | --- |
| Commit | Pending |
| Date, OS, browser | Pending |
| Provider and exact model | Pending |
| Model-list check | Pending |
| Complete real streamed reply | Pending |
| Stop and subsequent new message | Pending |
| Chat reopened after restart | Pending |
| Wallpaper upload and reload | Pending |
| Voice input / read-aloud, if demonstrated | Pending |

Use [DEMO.md](DEMO.md) to record the behaviour that passed. Keep inference checks on the user's computer pending until they have actually happened; prepared source and installation instructions can still be delivered. Do not describe mock responses as live model output.
