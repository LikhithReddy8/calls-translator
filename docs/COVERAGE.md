# Test Coverage (`calls_translator/`)

Measured with `coverage run --source=calls_translator -m pytest -q` (temporary `.venv_cov` deleted after).

- **M63 (`169` tests):** `4,218` statements, `813` missed, **`81%`** total coverage.
- **After M92–M93 (`193` passed, `1` xfailed in `51.20 s`):** `4,255` statements, `683` missed, **`84%`** total coverage.

## Per-Module Coverage

| Module | Stmts | Miss | Cover |
|---|---:|---:|---:|
| `calls_translator/__init__.py` | 1 | 0 | **100%** |
| `calls_translator/access.py` | 30 | 0 | **100%** |
| `calls_translator/config.py` | 68 | 2 | **97%** |
| `calls_translator/model_router.py` | 110 | 3 | **97%** |
| `calls_translator/languages.py` | 47 | 2 | **96%** |
| `calls_translator/pipeline.py` | 492 | 21 | **96%** |
| `calls_translator/transliterate.py` | 50 | 2 | **96%** |
| `calls_translator/twilio_bridge.py` | 77 | 4 | **95%** |
| `calls_translator/spoken_numbers.py` | 93 | 6 | **94%** |
| `calls_translator/glossary.py` | 378 | 25 | **93%** |
| `calls_translator/server.py` | 453 | 62 | **86%** |
| `calls_translator/memory.py` | 337 | 60 | **82%** |
| `calls_translator/sarvam_client.py` | 692 | 132 | **81%** |
| `calls_translator/usage.py` | 150 | 30 | **80%** |
| `calls_translator/audio_codec.py` | 90 | 19 | **79%** |
| `calls_translator/autotalk.py` | 214 | 46 | **79%** |
| `calls_translator/room.py` | 735 | 156 | **79%** |
| `calls_translator/greetings.py` | 64 | 22 | **66%** |
| `calls_translator/demo.py` | 174 | 91 | **48%** |
| **TOTAL** | **4,255** | **683** | **84%** |

## Focused Live-Call Branch Tests
- **M63 (`tests/test_live_turn_and_failover.py`):** `StreamingLLMTranslator.translate` hedge/failover + `CallRoom.handle_participant` live turn.
- **M92 (`tests/test_room_branches.py`):** `room.py` (`71%` → `79%`) own-voice toggle + clone fallback, mute/unmute, close during TTS.
- **M93 (`tests/test_client_branches.py`):** `sarvam_client.py` (`69%` → `81%`) `stream_clauses` 429 failover + sanity/`mayura:v1` fallback, `PersistentTTSStream` WS retry + RIFF strip + 422 error frame, `PersistentSTTStream` URL mapping + events + usage.
