# JARVIS release check

**Status: setup prepared; user authorization pending.** ChatGPT is the default connection. The user will complete **Continue with ChatGPT** consent or enter an optional provider API key. Source preparation and automated checks do not require these credentials. Real account-backed inference and microphone behaviour still need checking on the computer used for the demonstration.

## Acceptance record

Update this table with the actual result, date, and relevant commit or CI run. Keep credentials and personal conversation content out of the record.

| Check | Current evidence | Remaining check |
| --- | --- | --- |
| Backend regression suite | **96 tests passed locally**, including uninterrupted replies during routine same-account token renewal. | Record the GitHub Actions result for this update. |
| GitHub Actions | **Pending for this update.** Earlier rebuild checks passed. | Record the current commit and workflow run after these changes. |
| Interface and streaming behaviour | Mocked-provider walkthrough covered chat behaviour. Current connection UI was checked: ChatGPT shows sign-in controls without API-key/base-URL fields; optional OpenAI API shows a blank key field and separate-billing guidance. No account sign-in was attempted. | Repeat a short chat with a real selected model after user consent. |
| Saved chats | Automated coverage includes persistence, rename/pin, ownership, and atomic message-pair saves. | Reopen the actual recorded conversation after restarting JARVIS. |
| Windows launcher | Implemented and reviewed locally; its Windows CI checks are prepared. | Record the actual Windows CI result and a start on the student's Windows computer. |
| Connection checker | Implemented; local automated checks cover metadata/chat modes, failures, and report redaction. | Run against the intended authorized account or provider on the user's computer. |
| ChatGPT authorization handling | Passing local tests cover signed test identities, account separation, refresh/revocation, and callback privacy with mocked HTTP. | Real account authorization remains the user's step; automated checks do not grant consent. |
| ChatGPT account consent | **User action pending.** No account permission has been granted by the assistant. | Complete Continue with ChatGPT on the intended account and load its available models. |
| ChatGPT plan inference | **Not verified with the user's account.** | Complete one real streamed reply after user consent and confirm applicable plan permission/limits. |
| Local Ollama | **Not verified live.** This build environment has no Ollama executable or listener at `127.0.0.1:11434`. | Start Ollama, select an installed model, and complete one real streamed reply. |
| Cloud provider | **Not verified live.** No provider credential is configured in this build environment. | Configure the intended provider locally and complete one real streamed reply. |
| Microphone and read-aloud | **Not verified on the user's browser/device.** | Check browser support, permission, recognized text, and audible output. |

Passing model discovery confirms an endpoint can list models. Record a completed `--chat` check separately as evidence of generation. Neither check measures answer quality or establishes support for every model from that provider.

## Local acceptance steps

1. Start JARVIS and open the workspace.
2. For the default ChatGPT route, complete Continue with ChatGPT and Load models. Alternatively, select an Ollama model or enter your own key for the chosen API provider. Run the matching checker command from [SETUP.md](SETUP.md).
3. Send a harmless short question and confirm that a nonempty reply finishes. Try Stop during a separate reply and confirm that the interface becomes usable again.
4. Rename and pin the completed chat. Restart JARVIS, reopen it, and verify the saved messages.
5. Change a preset wallpaper, upload a local image, and adjust the appearance controls. Confirm that text remains readable and the chosen appearance survives a reload.
6. If showing voice, test it in the same browser and microphone setup used for recording. Otherwise omit voice from the demonstration.

## Record live results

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

Use [DEMO.md](DEMO.md) to record the behaviour that passed. Keep the user-consent and live-inference entries pending until they have actually happened; prepared source and installation instructions can still be delivered. Do not describe mock responses as live model output.
