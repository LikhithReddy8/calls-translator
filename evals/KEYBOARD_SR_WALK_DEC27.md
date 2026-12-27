# Keyboard-Only & Screen-Reader Walk (`Dec 27, 2026`)

**Date:** Dec 27, 2026 (M326, report only — no code edits)  
**Setup:** Playwright Chromium at `1280×800`, `sarvam_api_key="dummy"` with mocked STT/TTS (`_FakeSTT`, `_fake_tts_factory`). Keyboard-only navigation (`Tab`, `Enter`, `Space`) + `aria_snapshot()`.

## Page-by-Page Summary

| Page | Tab Order (Count) | Focus Traps | Missing Focus Ring (`outline:none` + `box-shadow:none`) | Enter / Space |
|---|---|---|---|---|
| **Home (`/`)** | `13` controls (`#langA` → `#langB` → `#nameA` → `#nameB` → `#voiceA` → `#voiceB` → `#cloneVoice` → `Start call` → `One-Laptop Judge Mode` → `Voice Messages` → `Memories & Care` → `#demoBtn` → `Privacy`) | None | **`SELECT#langA`, `SELECT#langB`, `INPUT#nameA`, `INPUT#nameB`, `SELECT#voiceA`, `SELECT#voiceB`** (`6` form fields) | `Enter` on `Start call` creates room; `Space` activates `#copyCallee`. |
| **Judge Mode (`/try`)** | `4` active pre-start (`← Home` → `#langA` → `#langB` → `#startBtn`; sample/mic buttons disabled until started) | None | **`SELECT#langA`, `SELECT#langB`** (`2` form fields) | `Enter` on `#startBtn` opens both legs (`startBtn` disables). |
| **Caller Call (`/call/*`)** | `6` active in-call (`#muteBtn` → `#hangupBtn` → `#romanToggle` → `#slowVoiceToggle` → `#gateToggle` → `#privacyLink`; `#replayBtn` disabled until audio) | None | None (`0`) | `Enter` on `#joinBtn` joins; `Space` toggles `#muteBtn` (`aria-pressed="true"`); `Enter` on `#hangupBtn` ends call (`Call ended`). |
| **Elder Incoming (`kn-IN`)** | `2` (`#declineBtn` → `#answerBtn`) | None | None (`0`) | `Enter` on `#answerBtn` answers the call. |
| **Memories (`/memories`)** | `1` when empty (`#memBackLink`) | None | None (`0`) | Standard `<a>` link. |

## Screen-Reader (`aria_snapshot`) Check — `call.html` In-Call & Elder Incoming

- **Caller in-call (`aria_snapshot`):**
  - `link "Back to home"`, `status "Translation latency"`, `button "Developer statistics"`, `heading "Guest" [level=1]`, `timer "Call duration"`, `note "AI voice"`, `region "Call captions"`
  - `button "Mute microphone"` (not `"🎙"`), `button "End call"` (not `"✕"`), `button "Say that again"`, `button "Show in English letters"`, `button "Slower, clearer voice"`, `checkbox "Using headphones? Turn off to talk over the translation." [checked]`, `link "Privacy"`
  - **Verdict:** Every button has a clear accessible name out of context.
- **Elder incoming (`kn-IN`, `aria_snapshot`):**
  - `dialog "ನಿಮಗೆ ಕರೆ ಬರುತ್ತಿದೆ"`, `heading "ನಿಮಗೆ ಕರೆ ಬರುತ್ತಿದೆ" [level=1]`, `button "ಕರೆ ತಿರಸ್ಕರಿಸಿ"`, `button "ಕರೆಗೆ ಉತ್ತರಿಸಿ"`
  - **Verdict:** Clear Kannada labels out of context (`☎` avatar is `aria-hidden="true"`).

## Real Issue Found

1. **Missing keyboard focus ring on `<select>` and `<input>` fields (`/` and `/try`):** `SELECT#langA`, `SELECT#langB`, `INPUT#nameA`, `INPUT#nameB`, `SELECT#voiceA`, `SELECT#voiceB` compute `outline: none 3px` and `box-shadow: none` when focused via `Tab`, making keyboard focus hard to see on form fields. Buttons, checkboxes, and links all show a visible focus ring.
