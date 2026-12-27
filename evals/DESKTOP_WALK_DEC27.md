# Desktop Walk (`1280×800` & `1440×900`, `en-IN` + `kn-IN`)

**Date:** Dec 27, 2026 (M313, report only — no code edits)  
**Setup:** Playwright Chromium at `1280×800` and `1440×900`, `sarvam_api_key="dummy"` with mocked STT/TTS (`_FakeSTT`, `_fake_tts_factory`). Screenshots saved to `/tmp/m313/` (not committed). `0` JS `pageerror`s, `0` horizontal overflow, `0` clipped buttons across all 26 captures.

## Layout & Width Summary

| Page | `mainW` | `maxBtnW` | Overflow / Clipped | Notes |
|---|---|---|---|---|
| Home (`/`) | `520 px` | `448 px` (`Start call`) | `0` | Centred card; clean. |
| Home share card | `520 px` | `448 px` | `0` | Expands to `sh=1183` at `1280×800` (requires scroll). |
| Try Demo Call | `520 px` | `448 px` | `0` | Expands to `sh=1198` at `1280×800`. |
| One-Laptop Judge Mode (`/try`) | `1120 px` | `220 px` | `0` | Side-by-side panes fit `1280×800` (`sh=800`) without scroll. |
| Caller waiting / talking / ended | `520 px` | `491 px` | `0` | `sh=964` while active; `sh=800`/`900` when ended. |
| Elder incoming / in-call (`kn-IN`) | `520 px` | `491 px` | `0` | Clean Kannada layout; `☎` avatar on no-name incoming. |
| Memories (`/memories`) | `520 px` | — | `0` | Clean empty state; fits above the fold. |
| Auto-Talk (`/autotalk`) | `520 px` | `219 px` | `0` | **Issue #1 below** (`lang_a` / `lang_b` shown in UI). |
| Privacy (`/privacy`) | `520 px` | — | `0` | Clean readable column (`sh=2424`). |
| Deck (`docs/deck/index.html` via `file://`) | `1280` / `1440 px` | `71 px` (`← Prev`) | `0` | Full-bleed slide (`1 / 10`); **Issue #2 below**. |

## Findings (Things a Judge Would Notice)

1. **Developer variable names (`lang_a`, `lang_b`) visible on `/autotalk`:**
   - The subtitle reads: *"Record or type a voice message in `lang_a`. Your callee hears it in `lang_b`, taps to talk back…"* and the two dropdown labels read `From (lang_a)` and `To (lang_b)`. Should be plain labels (`Your language` / `Their language`).
2. **Deck Slide 1 (`docs/deck/index.html`) latency claim `~0.2–0.7 s`:**
   - Slide 1 says *"live two-way voice translation in ~0.2–0.7 s"*, whereas `README.md` reports `690 ms` (`en→hi`) and `730–749 ms` (`en→kn`) end-to-end p50 (`~0.5–0.7 s` after you stop speaking). `~0.2 s` (`183–192 ms`) is the per-hop LLM TTFT, not full two-way voice translation.
3. **Minor vertical scroll on `1280×800`:**
   - Home share card (`sh=1183`), Demo Call (`sh=1198`), and active call (`sh=964`) extend past `800 px`, so lower controls require scrolling on a 13" laptop.
