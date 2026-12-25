# M63 — Test Coverage (`calls_translator/`)

Measured with `coverage run --source=calls_translator -m pytest -q` (temporary `.venv_cov` deleted after).

- **Baseline (`167` tests):** `4,218` statements, `824` missed, **`80%`** total coverage.
- **After M63 (`169` tests, +`tests/test_live_turn_and_failover.py`):** `4,218` statements, `813` missed, **`81%`** total coverage (`169 passed` in `37.83 s`).

## Per-Module Coverage

| Module | Stmts | Miss (After) | Cover (Before → After) |
|---|---:|---:|---:|
| `calls_translator/__init__.py` | 1 | 0 | **100%** |
| `calls_translator/access.py` | 30 | 0 | **100%** |
| `calls_translator/config.py` | 65 | 2 | **97%** |
| `calls_translator/model_router.py` | 110 | 3 | **97%** |
| `calls_translator/languages.py` | 47 | 2 | **96%** |
| `calls_translator/pipeline.py` | 492 | 22 | **96%** |
| `calls_translator/transliterate.py` | 50 | 2 | **96%** |
| `calls_translator/twilio_bridge.py` | 77 | 4 | **95%** |
| `calls_translator/spoken_numbers.py` | 93 | 6 | **94%** |
| `calls_translator/glossary.py` | 373 | 25 | **93%** |
| `calls_translator/server.py` | 453 | 62 | **86%** |
| `calls_translator/memory.py` | 337 | 60 | **82%** |
| `calls_translator/usage.py` | 150 | 30 | **80%** |
| `calls_translator/audio_codec.py` | 90 | 19 | **79%** |
| `calls_translator/autotalk.py` | 214 | 46 | **79%** |
| `calls_translator/room.py` | 706 | 204 | `70%` → **71%** |
| `calls_translator/sarvam_client.py` | 692 | 213 | **69%** (`216 → 213` miss) |
| `calls_translator/greetings.py` | 64 | 22 | **66%** |
| `calls_translator/demo.py` | 174 | 91 | **48%** |
| **TOTAL** | **4,218** | **813** | `80%` → **81%** |

## Focused Tests Added (`tests/test_live_turn_and_failover.py`)
Targeting the two lowest-covered live-call modules (`sarvam_client.py` at `69%`, `room.py` at `70%`):
1. **`StreamingLLMTranslator.translate` failover & hedge:** verifies `src_lang == tgt_lang` no-op, `mayura:v1` winning the hedge when LLM stalls past `hedge_ms`, `mayura:v1` fallback when `stream_clauses` raises, and `translator_engine="mayura"` direct routing.
2. **`CallRoom.handle_participant` live turn handling:** drives a stubbed `direct_mode` (`kn-IN → en-IN`) turn through `PersistentSTTStream.events()` + `PersistentTTSStream.stream_text()` and verifies `caption` broadcast (`tgt_text`), PCM audio delivery, `transcript_log` recording, and `on_turn_outcome`.
