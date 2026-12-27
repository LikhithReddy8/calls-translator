# Elder Call Flow Walk (`kn-IN`, `390×844`)

**Date:** Dec 27, 2026 (M307, report only — no code edits)  
**Setup:** Playwright Chromium at `390×844`, `sarvam_api_key="dummy"` with mocked STT/TTS (`_FakeSTT`, `_fake_tts_factory`), Kannada callee (`kn-IN`) flow. Screenshots saved to `/tmp/m307/` (not committed).

## Summary Table

| State | Screenshot | Overflow / Clipped | Non-Kannada / ASCII text | UX / Clarity / Contradiction Issues |
|---|---|---|---|---|
| 1. Incoming | `/tmp/m307/01_incoming.png` | `390/390`, `0` clipped | None (`[]`) | Clean: `ಒಳಬರುವ ಕರೆ`, `ಕರೆ ಮಾಡುವವರು ಕರೆ ಮಾಡುತ್ತಿದ್ದಾರೆ`, `ತಿರಸ್ಕರಿಸಿ` / `ಉತ್ತರಿಸಿ`. |
| 2. Answered / waiting | `/tmp/m307/02_answered_waiting.png` | `390/390`, `0` clipped | `AI` (`AI ಧ್ವನಿ`) | **Contradiction:** `#stateText` says `ಅವರು ಸೇರುವವರೆಗೆ ಕಾಯುತ್ತಿದ್ದೇವೆ…` (*Waiting for them to join…*), while `#captions` empty-state says `ಮಾತನಾಡಲು ಕೆಳಗಿನ ಬಟನ್ ಒತ್ತಿ.` (*Tap the button below to talk.*) even though there is no "press to talk" button (mic is live/muted via `ಮ್ಯೂಟ್`) and the peer hasn't joined. |
| 3. Peer talking | `/tmp/m307/03_peer_talking.png` | `390/390`, `0` clipped | `AI` (`AI ಧ್ವನಿ`) | Shows `ಅನುವಾದಿಸುತ್ತಿದೆ…` (*Translating…*). Same `AI` token in `AI ಧ್ವನಿ` (acceptable brand/tech term). |
| 4. Peer left | `/tmp/m307/04_peer_left.png` | `390/390`, `0` clipped | `AI` (`AI ಧ್ವನಿ`) | **Contradiction:** `#peerLeftBanner` says `ಮತ್ತೊಬ್ಬರು ಕರೆ ಬಿಟ್ಟು ಹೋಗಿದ್ದಾರೆ.` (*The other person left the call.*) with `ಕರೆ ಮುಗಿಸಿ` (*End call*), while `#stateText` above still shows the last active status (`ಅನುವಾದಿಸುತ್ತಿದೆ…` / `ಕೇಳುತ್ತಿದ್ದೇನೆ…`). Also leaves `ಮ್ಯೂಟ್` + `✕ ಮುಗಿಸಿ` active alongside `ಕರೆ ಮುಗಿಸಿ`. |
| 5. Call ended | `/tmp/m307/05_call_ended.png` | `390/390`, `0` clipped | `AI` (`AI ಧ್ವನಿ`) | **Clutter:** `#stateText` says `ಕರೆ ಮುಗಿಯಿತು` (*Call ended*), but call-only controls (`↻ ಮತ್ತೊಮ್ಮೆ ಹೇಳಿ`, `ಇಂಗ್ಲಿಷ್ ಅಕ್ಷರಗಳಲ್ಲಿ ತೋರಿಸಿ`, `ನಿಧಾನ, ಸ್ಪಷ್ಟ ಧ್ವನಿ`, `AI ಧ್ವನಿ`) stay visible above `ನೆನಪನ್ನು ಉಳಿಸಿ →` / `ಕರೆ ನೆನಪುಗಳು ಮತ್ತು ಕಾಳಜಿ`. |
| 6. Link ended (`4404`) | `/tmp/m307/06_link_ended.png` | `390/390`, `0` clipped | `AI` (`AI ಧ್ವನಿ`) | **Two issues:** (a) Opening an ended `callee_url` first shows the normal `ಒಳಬರುವ ಕರೆ` (*Incoming call*) screen — the elder only sees `ಈ ಕರೆ ಲಿಂಕ್ ಮುಗಿದಿದೆ.` (*This call link has ended.*) **after** tapping `ಉತ್ತರಿಸಿ`. (b) Once shown, `ಈ ಕರೆ ಲಿಂಕ್ ಮುಗಿದಿದೆ.` appears twice (status + toast), while `ಮಾತನಾಡಲು ಕೆಳಗಿನ ಬಟನ್ ಒತ್ತಿ.`, `↻ ಮತ್ತೊಮ್ಮೆ ಹೇಳಿ`, and the two toggles remain visible with no talk button. |
| 7. Mic blocked | `/tmp/m307/07_mic_blocked.png` | `390/390`, `0` clipped | `Safari`, `aA`, `Website Settings`, `Microphone`, `Allow`, `Chrome`, `Permissions`, `HTTPS`, `AI` | **English UI names + duplicate alert:** `#stateText` says `ಸೇರಲು ಸಿದ್ಧ` (*Ready to join*) while `#toast` says `ಮೈಕ್ ಅನುಮತಿ ನಿರಾಕರಿಸಲಾಗಿದೆ.` and `#micHelpCard` says `ಮೈಕ್ ನಿರ್ಬಂಧಿಸಲಾಗಿದೆ`. Browser menu names (`Website Settings → Microphone → Allow`, `Permissions → Microphone → Allow`, `Safari`, `Chrome`, `HTTPS`) are in English inside the Kannada instructions. |
| 8. Reconnecting | `/tmp/m307/08_reconnecting.png` | `390/390`, `0` clipped | `AI` (`AI ಧ್ವನಿ`) | `#stateText` shows `ಮತ್ತೆ ಸೇರಿಸುತ್ತಿದೆ…` (*Reconnecting…*), while `#captions` still shows `ಮಾತನಾಡಲು ಕೆಳಗಿನ ಬಟನ್ ಒತ್ತಿ.` underneath. |

*(Note: in states 2–5 and 8, `#toast` also showed `ಏನೋ ತೊಂದರೆಯಾಯಿತು. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.` under the dummy-key test harness.)*
