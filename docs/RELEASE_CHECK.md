# JARVIS release check

**Status: local tests and browser review passed; current CI pending.** JARVIS opens directly, defaults to Ollama, and offers optional API-key connections. There are no login, signup, or provider sign-in screens. All example keys remain blank for the user to fill in locally. The selected model and microphone behaviour still need checking on the computer used for the demonstration.

## Acceptance record

Update this table with the actual result, date, and relevant commit or CI run. Keep credentials and personal conversation content out of the record.

The current update removes the account flows. Its full local suite passed **71 tests**, and the latest interface passed browser review. Current CI results are pending; earlier verified results are recorded separately below.

| Check | Current evidence | Remaining check |
| --- | --- | --- |
| Backend regression suite | **71 tests passed locally** for the current no-login update. | Record the current CI result. |
| GitHub Actions | **Pending for the current update.** | Record its commit and Ubuntu, Windows, and live Ollama job results. |
| Direct workspace and connection controls | **Browser review passed on the latest source:** `/` opens directly into the workspace. Connections lists only Ollama, OpenAI API, Groq, OpenRouter, Gemini, and custom, with no account controls or authorization option. OpenAI shows a blank key, `gpt-5.4-mini`, and separate-billing guidance. The [workspace screenshot](images/jarvis-workspace.jpg) was refreshed from this version. | Recheck after relevant interface changes. |
| Interface and streaming behaviour | An earlier mocked-provider walkthrough covered chat behaviour. | Repeat the walkthrough against this update and complete a real reply with the selected model. |
| Saved chats | Passing local regression coverage includes persistence, rename/pin, conversation isolation, and atomic message-pair saves. | Reopen the actual recorded conversation after restarting JARVIS. |
| Windows launcher | Earlier Windows CI passed setup, dependency reuse, and Flask startup; see the previous-build evidence below. The normal interactive pause branch was statically reviewed only. | Re-run current CI and check normal double-click launch on the student's Windows computer. |
| Connection checker | Local automated checks passed for metadata/chat modes, failures, and report redaction. | Check the intended provider on the user's computer. |
| Local Ollama | Real CI inference passed for the previous build; current verification is pending. | Re-run the current integration job and verify the chosen model's performance on the user's computer. |
| Cloud provider | **Not verified live.** No provider credential is configured in this build environment. | Configure the intended provider locally and complete one real streamed reply. |
| Microphone and read-aloud | **Not verified on the user's browser/device.** | Check browser support, permission, recognized text, and audible output. |

Passing model discovery confirms an endpoint can list models. Record a completed `--chat` check separately as evidence of generation. Neither check measures answer quality or establishes support for every model from that provider.

## Previous verified build

[Commit `0f56f1e`](https://github.com/jkumargandharva-dev/JARVIS/commit/0f56f1e477b2ae719a05c095728e54b79e4adca5) passed all three jobs in [JARVIS checks run 46145998709](https://github.com/jkumargandharva-dev/JARVIS/actions/runs/46145998709). These results belong to the earlier implementation; they do not certify the current no-login update.

- **96 backend tests passed** on Ubuntu and Windows.
- Windows passed `--setup-only` in a path containing spaces, dependency reuse from a different working directory, and Flask startup with a successful `/health` check.
- Real Ollama `v0.40.19` with `smollm2:135m` passed model discovery (1 model), explicit `--chat` generation (95 reply characters), and two completed streamed Flask turns (108 and 83 reply characters).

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
