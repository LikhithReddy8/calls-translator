# Test Coverage (`calls_translator/`)

Measured in a clean temporary venv (`/tmp/ct_nopw`, no Playwright, Dec 27, 2026):
- **Without Playwright (`305` passed, `2` skipped, `1` xfailed — reproducible on fresh install):**
  `coverage run --source=calls_translator -m pytest -q && coverage report --sort=cover`
  → `4,498` statements, `267` missed, **`94%`** total coverage (every module ≥ `83%`).
- **With Playwright:** skipped in this refresh (`coverage` is not installed in the system Python with Playwright). Prior M180 Playwright run was `92%` (`4,276` statements, `357` missed).

## History
- **M63 (`169` tests):** `4,218` statements, `813` missed, **`81%`** total coverage.
- **After M92–M93 (`193` passed, `1` xfailed):** `4,255` statements, `683` missed, **`84%`** total coverage.
- **After M95–M97 (`207` passed, `1` xfailed):** `4,255` statements, `529` missed, **`88%`** total coverage.
- **After M99–M101 (`221` passed, `1` xfailed in `54.73 s`):** `4,255` statements, `439` missed, **`90%`** total coverage (every module ≥ `81%`).
- **After M180 (`239` passed no-PW / `250` passed with Playwright, `1` xfailed):** `4,276` statements, `369` missed (**`91%`** no-PW) / `357` missed (**`92%`** with Playwright), every module ≥ `85%`.
- **After M212 (`260` passed no-PW, `2` skipped, `1` xfailed):** `4,416` statements, `375` missed (**`92%`** no-PW).
- **After M263 (Dec 27, 2026; `290` passed no-PW, `2` skipped, `1` xfailed):** `4,454` statements, `359` missed (**`92%`** no-PW).
- **After M285 (Dec 27, 2026; `294` passed no-PW, `2` skipped, `1` xfailed):** `4,498` statements, `361` missed (**`92%`** no-PW).
- **After M287 (Dec 27, 2026; `297` passed no-PW, `2` skipped, `1` xfailed):** `4,498` statements, `337` missed (**`93%`** no-PW; `room.py` `85% → 88%`).
- **After M288 (Dec 27, 2026; `300` passed no-PW, `2` skipped, `1` xfailed):** `4,498` statements, `312` missed (**`93%`** no-PW; `room.py` `88% → 91%`).
- **After M289 (Dec 27, 2026; `303` passed no-PW, `2` skipped, `1` xfailed):** `4,498` statements, `282` missed (**`94%`** no-PW; `sarvam_client.py` `87% → 91%`).
- **After M290 (Dec 27, 2026; `305` passed no-PW, `2` skipped, `1` xfailed):** `4,498` statements, `267` missed (**`94%`** no-PW; `server.py` `92% → 95%`).

## Per-Module Coverage (Dec 27, 2026)

Table shows the reproducible **no-Playwright** run (`305` passed, `2` skipped, `1` xfailed, `25.17 s`).

| Module | Stmts | Miss (no-PW) | Cover (no-PW) |
|---|---:|---:|---:|
| `calls_translator/__init__.py` | 1 | 0 | **100%** |
| `calls_translator/access.py` | 30 | 0 | **100%** |
| `calls_translator/greetings.py` | 64 | 0 | **100%** |
| `calls_translator/audio_codec.py` | 90 | 1 | **99%** |
| `calls_translator/autotalk.py` | 214 | 1 | **99%** |
| `calls_translator/usage.py` | 152 | 1 | **99%** |
| `calls_translator/languages.py` | 49 | 1 | **98%** |
| `calls_translator/model_router.py` | 110 | 1 | **99%** |
| `calls_translator/config.py` | 70 | 2 | **97%** |
| `calls_translator/demo.py` | 174 | 5 | **97%** |
| `calls_translator/pipeline.py` | 494 | 21 | **96%** |
| `calls_translator/transliterate.py` | 52 | 2 | **96%** |
| `calls_translator/twilio_bridge.py` | 77 | 4 | **95%** |
| `calls_translator/budget.py` | 32 | 2 | **94%** |
| `calls_translator/memory.py` | 337 | 19 | **94%** |
| `calls_translator/spoken_numbers.py` | 93 | 6 | **94%** |
| `calls_translator/glossary.py` | 378 | 25 | **93%** |
| `calls_translator/server.py` | 497 | 24 | **95%** |
| `calls_translator/sarvam_client.py` | 710 | 66 | **91%** |
| `calls_translator/room.py` | 798 | 73 | **91%** |
| `calls_translator/pronunciation_dict.py` | 76 | 13 | **83%** |
| **TOTAL** | **4,498** | **267** | **94%** |

## Focused Live-Call Branch Tests
- **M63 (`tests/test_live_turn_and_failover.py`):** `StreamingLLMTranslator.translate` hedge/failover + `CallRoom.handle_participant` live turn.
- **M92 (`tests/test_room_branches.py`):** `room.py` (`71%` → `79%`) own-voice toggle + clone fallback, mute/unmute, close during TTS.
- **M93 (`tests/test_client_branches.py`):** `sarvam_client.py` (`69%` → `81%`) `stream_clauses` 429 failover + sanity/`mayura:v1` fallback, `PersistentTTSStream` WS retry + RIFF strip + 422 error frame, `PersistentSTTStream` URL mapping + events + usage.
- **M95 (`tests/test_demo_branches.py`):** `demo.py` (`48%` → `97%`) cache hit/miss, `_play_turn`, `run_scripted_demo`, `_cli_main`.
- **M96 (`tests/test_greetings_branches.py`):** `greetings.py` (`66%` → `100%`) cache hit (0 Sarvam calls), `PremiumTTSClient` + WS fallback, empty PCM error.
- **M97 (`tests/test_autotalk_branches.py`):** `autotalk.py` (`79%` → `99%`) owner-only list/delete, 96-bit id, 404s, TTS fallback, STT audio create/reply.
- **M99–M100 (`tests/test_room_branches2.py`):** `room.py` (`79%` → `85%`, `< 1 s`) STT error/reconnect, `spec_inflight` hit/miss, `FRAGMENT_HOLD_ON_RESUME=1` hold/merge/max-hold.
- **M100 (`tests/test_usage_branches.py`):** `usage.py` (`80%` → `99%`) `main(["--cost", "--json"])`, missing/corrupt JSONL, unknown API credit estimate, flags (temp files only).
- **M101 (`tests/test_audio_codec.py`):** `audio_codec.py` (`79%` → `99%`) `16000 ↔ 22050` arbitrary-ratio resample round-trip + big-endian `byteswap` simulation.
- **M180 (`tests/test_m180_coverage.py`):** `memory.py` (`82%` → `94%`) LLM summary valid/fenced/prose/invalid JSON, HTTP error, empty transcript, usage logging; `sarvam_client.py` (`81%` → `85%`) `TranslateClient.translate()` success/glossary/usage, 402/429/500, timeout, missing key.
