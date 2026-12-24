# Calls Translator

Real-time two-way voice translation for **any call between any two people**, across **any Sarvam-supported language pair** (`en`, `kn`, `hi`, `te`, `ta`, `ml`, `mr`, `bn`, `gu`, `pa`, `od`) with language auto-detect.

Built fresh during **Sarvam Year-End Hackathon (Dec 25–29, 2026)**. Demo story for **Resolution 06: "Call Family More"**.

## Why This Matters
Existing smartphone call translators (Samsung Live Translate, Pixel Voice Translate) cover only **Hindi** (plus Gujarati on Samsung) among Indian languages and require flagship phones. **Calls Translator** targets Kannada, Telugu, Tamil, Hindi, and more — starting with a mobile-first PWA and expanding to plain PSTN keypad phones.

## Current Milestone: M1 — Live Two-Way PWA Bridge
- Generic `caller` (`lang_a`) ⇄ `callee` (`lang_b`, supports auto-detect) WebSocket bridge.
- Asymmetric low-latency pipeline:
  - `X → en-IN`: `saaras:v4` realtime STT (`mode=translate`, `stream_type=fast`, configurable 280 ms VAD) → `bulbul:v4-flash` WS (skips `/translate`).
  - `lang_a → lang_b`: `saaras:v4` (`mode=transcribe`, speculative stable-partial tracking) → `mayura:v1` (`modern-colloquial` + glossary) → clause-by-clause `bulbul:v4-flash` WS.
- `bulbul:v3` automatic fallback for `ml-IN` and `od-IN` (where `v4-flash` persona voices are not yet in `sarvamai` 0.1.50).
- WebRTC AEC + server-side half-duplex mute gate with **250 ms playback hangover**.
- Caption rule: `saaras:v4` `mode=translate` partials (source script) are shown only in a labeled `Hearing (<lang>)` pill, never as English captions.
- Live millisecond HUD (`EOS → 1st audio`, `TTS TTFA`, `p50/p95`).
- Credit meter (`app/usage.jsonl` + `python3 -m app.usage`) and hosted-demo judge caps (`3-min` call, daily/IP caps, kill switch).

## Quickstart
```bash
pip install -r requirements.txt
cp .env.example .env   # add SARVAM_API_KEY
python3 -m calls_translator.server
```

Open `http://localhost:8000` (or expose over HTTPS with `cloudflared tunnel --url http://localhost:8000` for mobile mics).

## Tests
```bash
python3 -m unittest tests/test_unit.py -v
# Live serial e2e (uses cached clips, small credit usage):
python3 tests/test_e2e_live.py
```

## Check Usage Meter
```bash
python3 -m calls_translator.usage
```

## Freshness & AI Disclosure
- Written fresh in `app/` starting Dec 25, 2026. Pre-hackathon API benchmarks in the separate research folder (`spikes/`) were used solely as reference data (not copied wholesale).
- **AI coding tools used:** Antigravity and Claude Code assisted with architecture, implementation, tests, and docs. Runtime uses **only Sarvam AI APIs** (zero third-party LLM spend).
