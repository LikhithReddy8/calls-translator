# Non-Call Pages Walk (`390×844`, `en-IN` & `kn-IN`)

**Date:** Dec 27, 2026 (M311, report only — no code edits)  
**Setup:** Playwright Chromium at `390×844`, `sarvam_api_key="dummy"`. Screenshots saved to `/tmp/m311/` (not committed). Contrast threshold: `< 4.5:1`; tap-target threshold: `< 44×44 px`.

## Summary Table

| Page & Locale | Screenshot | Overflow / Clipped | Tap Targets `< 44px` | Contrast `< 4.5:1` | Notes / English on `kn` pages |
|---|---|---|---|---|---|
| Home (`en-IN`) | `/tmp/m311/01_home_en.png` | `390/390`, `0` clipped | `#cloneVoice` `<input>` is `24×24` px (wrapped in `<label>`) | `0` real (`.hero-icon` `☎` uses `linear-gradient`, not flat bg) | Clean setup form. |
| Home share card (`en-IN`) | `/tmp/m311/02_home_share_en.png` | `390/390`; `#shareUrlText` `sw=442, cw=217` | `#cloneVoice` `24×24` px | `0` real | Long invite URL overflows/clips inside `.share-box` (`442 px` vs `217 px`); Copy/Share buttons work. |
| Home (`/?lang=kn-IN`) | `/tmp/m311/03_home_kn.png` | `390/390`, `0` clipped | `#cloneVoice` `24×24` px | `0` real | `/` ignores `?lang=kn-IN` and renders in English (caller setup page). |
| Elder landing (`en-IN`) | `/tmp/m311/04_elder_landing_en.png` | `390/390`, `0` clipped (`#incomingAvatar` `sw=130, cw=112` on circle) | `0` | `0` real (`#incomingAvatar` uses `linear-gradient`) | Clean. |
| Elder landing (`kn-IN`) | `/tmp/m311/05_elder_landing_kn.png` | `390/390`, `0` clipped (`#incomingAvatar` `sw=130, cw=112`) | `0` | `0` real | Zero English text (`ascii_words: []`); Kannada UI (`ಒಳಬರುವ ಕರೆ`, `ತಿರಸ್ಕರಿಸಿ`, `ಉತ್ತರಿಸಿ`). |
| Memories empty (`en-IN`) | `/tmp/m311/06_memories_empty_en.png` | `390/390`, `0` clipped | `0` | `0` | Clean empty state. |
| Memories empty (`kn-IN`) | `/tmp/m311/07_memories_empty_kn.png` | `390/390`, `0` clipped | `0` | `0` | Zero English text (`ascii_words: []`). |
| Memories filled (`en-IN`) | `/tmp/m311/08_memories_filled_en.png` | `390/390`, `0` clipped | `0` | `0` | 2 seeded memories + 1 care reminder render cleanly. |
| Memories filled (`kn-IN`) | `/tmp/m311/09_memories_filled_kn.png` | `390/390`, `0` clipped | `0` | `0` | All UI chrome is Kannada; only seeded English summary/reminder content (`summary_a`, `Take Dolo 650…`) appears in English. |
| Auto-Talk (`en-IN`) | `/tmp/m311/10_autotalk_en.png` | `390/390`, `0` clipped | `0` | `0` | Clean. |
| Auto-Talk (`?lang=kn-IN`) | `/tmp/m311/11_autotalk_kn.png` | `390/390`, `0` clipped | `0` | `0` | `/autotalk` ignores `?lang=kn-IN` and renders in English (caller composer). |
| Privacy (`en-IN`) | `/tmp/m311/12_privacy_en.png` | `390/390`, `0` clipped | `0` | `0` | Clean. |
| Privacy (`?lang=kn-IN`) | `/tmp/m311/13_privacy_kn.png` | `390/390`, `0` clipped | `0` | `0` | `/privacy` ignores `?lang=kn-IN` and renders in English. |
