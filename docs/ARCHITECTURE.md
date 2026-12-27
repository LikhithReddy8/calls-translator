# Architecture — The Life of One Spoken Sentence

This guide walks through what happens from the moment one person speaks into their phone until the other person hears the translated voice and sees the bilingual caption, naming the exact function (`file:line`) and measured timing from `evals/`.

```mermaid
flowchart LR
    MIC["1. Phone Mic + Echo Gate\n(room.py handle_participant, pipeline.py:355)"] --> STT["2. saaras:v4 STT\n(200 ms VAD, ~80 ms final)"]
    STT --> ROUTE["3. Model Router + LLM Stream\n(model_router.py:127, ~210 ms)"]
    ROUTE -.->|error / slow / >350 ms| FB["Failover: next model → mayura:v1"]
    ROUTE --> GUARD["4. Guards & Script Normaliser\n(glossary.py:642, 686)"]
    GUARD --> TTS["5. bulbul TTS / Own-Voice Clone\n(room.py tts.stream_text, ~100–190 ms TTFA)"]
    TTS --> PEER["6. Peer Audio + Caption\n(+ async Roman follow-up)"]
```

## Step-by-Step Pipeline

1. **Mic audio, echo gate & noise filter (`room.py handle_participant()`, `pipeline.py:355`):**
   - Browser sends `16 kHz` linear16 PCM frames (`20 ms` each) over `/ws/call/{room}/{role}` into `CallRoom.handle_participant` (`room.py handle_participant()`).
   - When the speaker's phone is playing peer audio (plus a `250 ms` hangover tail, `config.py ECHO_HANGOVER_MS`), `EchoGate` buffers up to `600 ms` of pre-roll frames (`room.py:122`) so replies starting right after playback never clip their first word.
   - `LiveNoiseFilter.process` (`pipeline.py:355`) runs a 120 Hz high-pass filter + cooker-whistle notch (`0.112 ms/frame` CPU; `evals/M35_LATENCY.md` residual server/guard overhead `0.0 / 1.0 ms` p50/p95).
   - If the listener starts speaking while peer TTS is playing (with headphones `aec_only`, or experimental `BARGEIN_DURING_PLAYBACK=1`), `BargeInGuard` (`room.py:193, 818, 909`) cancels the active TTS task after `300 ms` grace + `>= 2` partial words or `>= 400 ms` speech.

2. **Streaming speech recognition & `200 ms` VAD (`sarvam_client.py`, `pipeline.py:450`):**
   - Audio streams over a warm `saaras:v4` WebSocket (`stream_type=fast`, `vad_silence_ms=200`, `config.py VAD_SILENCE_MS`).
   - **Why `200 ms` VAD:** `evals/M64_VAD.md` (`1.9278` cr) tested `200 / 160 / 120 ms` across `en`/`kn`/`hi`/`ta` + elder pauses: `200 ms` had **`0/6`** false cut-offs (`768.8 ms` p50 `clip_EOS→Audio`), whereas `160 ms` and `120 ms` each cut off **`2/6`** sentences mid-clause right after vocative comma pauses.
   - **Measured STT timing (`evals/M35_LATENCY.md`, 22 live turns):** `clip_EOS → vad_end` lag is `319.1 ms` p50 (`293.7 ms` `en→kn`, `406.6 ms` `hi→ta`), and `vad_end → stt_final` is **`79.5 ms` p50 / `106.0 ms` p95**.
   - On `X → en-IN` (`direct_mode`), `saaras:v4` (`mode=translate`) outputs English directly (`0 ms` translate step; `490.6 ms` p50 `clip_EOS→Audio` on `kn→en`, `evals/M35_LATENCY.md`).
   - On `lang_a → lang_b`, `SpeculativeTracker.on_partial` (`pipeline.py:450`) can pre-translate stabilized partials in parallel; `on_final` (`pipeline.py:468`) commits cache hits or `handle_merged_final` (`room.py handle_merged_final()`) dispatches `speak_stream_to_peer` (`room.py speak_stream_to_peer()`).

3. **Model router & streaming translation (`model_router.py:127`, `sarvam_client.py:363, 527`):**
   - `ModelRouter.pick` (`model_router.py:127`) selects the best model per direction from `evals/routing_table.json` (`n >= 12` clear-win rule): `sarvam-105b-conversations` (`/v1`) for most `en ↔ Indic`, and `gemma4` on Token Factory (`/v2`) for `Indian ↔ Indian` + `en-IN → od-IN`.
   - `StreamingLLMTranslator.stream_clauses` (`sarvam_client.py:363`) streams clause-by-clause output so TTS can start speaking clause 1 immediately.
   - **Measured translation timing (`evals/M35_LATENCY.md`):** first-clause translation p50 is **`210.5 ms`** overall (`230.0 ms` `en→kn`, `283.0 ms` `hi→ta`, `194.0 ms` `ta→hi`, `203.0 ms` `en→hi`; **`0 ms`** when `spec=True` hits).
   - **Failover path (`model_router.py:127`, `sarvam_client.py:527, 136`):**
     1. If the primary model errors before emitting a token, `stream_clauses` / `ModelRouter` records the error (`2` errors in `60 s` or EWMA `> 900 ms` benches that model for `60 s`) and retries the next candidate model.
     2. In `StreamingLLMTranslator.translate` (`sarvam_client.py:527`), a **`350 ms` hedge** races `mayura:v1` (`TranslateClient.translate`, `sarvam_client.py:136`) in parallel; if the LLM stalls or raises, `mayura:v1` answers cleanly.

### How the model is picked

| Pair group (110 ordered pairs) | Primary | Fallbacks | Source / eval |
|---|---|---|---|
| `en-IN ↔ Indic` (19 pairs, except `en-IN → od-IN`) | `sarvam-105b-conversations` | `gemma4`, `mayura:v1` (`350 ms` hedge) | `evals/routing_table.json` (`ModelRouter._load`, `ModelRouter._clear_win` `MIN_ITEMS=12`) + `default_order` |
| `en-IN → od-IN` (1 pair) | `gemma4` | `sarvam-105b-conversations`, `mayura:v1` (`350 ms` hedge) | `evals/routing_table.json` (`scripts/mt_route_table.py`) |
| `Indic ↔ Indic` (28 measured pairs) | `gemma4` | `sarvam-105b-conversations`, `mayura:v1` (`350 ms` hedge) | `evals/routing_table.json` (`scripts/mt_route_table.py`, `ModelRouter._clear_win`) |
| `Indic ↔ Indic` (62 unmeasured pairs) | `gemma4` | `sarvam-105b-conversations`, `mayura:v1` (`350 ms` hedge) | `ModelRouter.default_order` (`model_router.py`) |
| `X → en-IN` direct STT mode | `saaras:v4` (`mode=translate`) | — (direct audio→English) | `evals/M35_LATENCY.md` (`CallRoom` direct mode) |

*Note: 12 more `Indic ↔ Indic` directions measured Dec 26 (`n=6`, below the `MIN_ITEMS=12` bar, no switch; `0746b9d`).*

4. **Guards & script normaliser (`sarvam_client.py:602`, `glossary.py:642, 686`):**
   - `_apply_number_guard` (`sarvam_client.py:602`) checks exact digit preservation (`100%` on 27 digit items in `docs/FIDELITY_EVAL.md`).
   - `normalize_devanagari_rare` (`glossary.py:686`) maps Tamil/Dravidian-only Devanagari letters (`ऩ→न`, `ऱ→र`, `ऴ→ळ`) for `hi-IN`/`mr-IN` before both TTS and captions.
   - `format_caption_with_guards` (`glossary.py:642`) runs number + unit/magnitude checks (`ml↔l`, `mg↔g` across all 11 languages) and appends a script-neutral `⚠ [...]` hint only if mismatched.

5. **Voice synthesis (`room.py tts.stream_text()`, `sarvam_client.py`):**
   - Each clause goes immediately into a warm `bulbul:v4-flash` WebSocket (`bulbul:v3` for `ml`/`od` and female `ta`/`pa` voices; `0.90×` pace when the listener enables Slower Voice).
   - If that speaker opted in to own-voice translation on their own screen, a `~6 s` in-memory voice sample drives `CloneTTSStream` instead.
   - **Measured TTS TTFA:** **`98.5–108 ms` p50** (`evals/M35_LATENCY.md`, `evals/M68_CLONE_TTFA.md`) on `bulbul:v4-flash`, and **`180–190 ms`** on `bulbul:v3` (`ml`/`od` in `docs/LANG_MATRIX.md`). Own-voice `CloneTTSStream` measured **`379.3 / 501.2 ms`** p50/p95 across 5 turns (`379–501 ms` on 1st turn per stream, **`313–345 ms`** steady-state on warm streams with `connect()` pre-warmed outside the timer; `evals/M68_CLONE_TTFA.md`).

6. **Peer audio, bilingual caption, Roman follow-up & hang-up memory (`room.py:324, send_json()`, `memory.py:444`):**
   - PCM audio chunks stream over the peer WebSocket (`room.py on_chunk()`), followed by the `caption` JSON (`room.py send_json()`) and `latency` HUD update (`0.0 ms` local server/guard residual p50, `evals/M35_LATENCY.md`).
   - If the listener enabled *"Show in English letters"*, `TransliterateClient` runs **asynchronously after** the caption and audio are already sent (`room.py:324, 587`), sending a `caption_roman` patch without delaying speech.
   - On hang-up, `CallRoom.close()` clears `voice_samples` and `voice_refs` (`room.py:354`). If a participant clicks *Save memory*, `MemoryService.create_memory` (`memory.py:444`) summarizes `room.transcript_log` into a bilingual card + care reminders + optional cached voice recap (`0.51` cr for 2 full smoke calls + memory save in `evals/M48_SMOKE.md`).
   - Listeners always see a localized **"AI voice"** label (or **"AI copy of their voice"** when own-voice cloning is active) via `updateAiVoiceBadge` (`web/app.js:459`), with matching labels on Auto-Talk audio and saved voice recaps.

## What Is Kept in Memory vs Disk

| Data | Where stored | Lifetime / Scope |
|---|---|---|
| Own-voice cloning audio samples (`voice_samples`, `voice_refs`) | **RAM only** (`CallRoom`, `room.py voice_samples, voice_refs`) | **Never written to disk**; cleared on hang-up (`room.py:354`). |
| Active call sockets, `transcript_log`, `spec_inflight`, `ModelRouter` health | **RAM only** (`CallRoom` / `ModelRouter`) | Pruned `600 s` after call end (`evals/M47_SOAK.md`). |
| Saved Call Memories, Care Reminders, recap WAVs | **Disk** (`CACHE_DIR/memories/`, `memory.py`) | Scoped per `ct_owner` cookie; 96-bit share IDs; owner can delete (`DELETE /api/memories/{id}`). |
| Auto-Talk voice messages & translated WAVs | **Disk** (`CACHE_DIR/autotalk/`, `autotalk.py`) | Scoped per `ct_owner`; 96-bit share IDs; owner can delete (`DELETE /api/autotalk/{id}`). |
| Per-call API credit usage log | **Disk** (`USAGE_PATH` `usage.jsonl`, `usage.py`) | Local cost accounting (`₹1.69/min` over 6 full calls, `evals/cost_per_min_dec26.json`), no audio or keys. |

- **API input guard:** mutating JSON endpoints parse bodies through `_json_object` (`server.py:201`), returning `400` on non-object JSON instead of `500`/`502`.
- **Elder-side localisation (`web/i18n.js`, `88` keys × `11` languages):** `/call` consent/toggles/`#privacyLink`/`#captions` `aria-label` (`web/app.js applyLocale()`), `/privacy?lang=xx-IN` 3-sentence summary (`web/privacy.js`), and `/autotalk/{msg_id}?for=callee` recipient view (`web/autotalk_i18n.js`, sender stays English); covered by `tests/test_callee_i18n_m155_pw.py` and `tests/test_autotalk_i18n_m160_pw.py`.

## Credit safety

- **Alone-in-room audio drop (`calls_translator/room.py:CallRoom.handle_participant`):** binary mic frames are dropped (`preroll.clear()`) while `peer not in self.sockets` (`tests/test_room_branches.py::TestRoomBranches::test_audio_is_not_processed_while_alone_in_room`).
- **Listener-left TTS cancel & early return (`calls_translator/room.py:CallRoom.handle_participant`, `speak_stream_to_peer`):** on disconnect, `active_tts_tasks.pop(role, None)` cancels the departing listener's active TTS task directly without bumping `barge_in_count`, and `speak_stream_to_peer` returns early if `self.ended or peer not in self.sockets` (`tests/test_m253_listener_left_credits.py::TestM253ListenerLeftCredits::test_leaving_cancels_their_tts_without_counting_a_barge_in`).
- **Clone prewarm skip (`calls_translator/room.py:CallRoom._prewarm_clone`):** returns early when `self.ended or self.peer_role(role) not in self.sockets` (`tests/test_m253_listener_left_credits.py::TestM253ListenerLeftCredits::test_prewarm_clone_skips_when_peer_absent`).
- **350 ms Mayura hedge cleanup (`calls_translator/sarvam_client.py:StreamingLLMTranslator.translate`):** `try ... finally` cancels both `llm_task` and `hedge_task` if the outer turn is cancelled (`tests/test_m253_listener_left_credits.py::TestM253ListenerLeftCredits::test_hedge_does_not_fire_after_outer_turn_cancelled`).
- **Client mic gated while alone (`web/app.js:pushPcmFrames`):** stops sending mic PCM frames while `peerPresentKnown && !peerPresent` (`tests/test_m252_elder_answers_first_pw.py::TestM252ElderAnswersFirstPW::test_callee_alone_shows_waiting_and_no_mic_stream_then_flips_to_listening_when_caller_arrives`).
- **Room & rate limits (`calls_translator/config.py:Settings.from_env`, `calls_translator/server.py`):** `MAX_CALL_SECONDS=180`, `MAX_DAILY_CALLS=20`, `MAX_CALLS_PER_IP_DAY=10`, and `MAX_CONCURRENT_ROOMS=4` (`tests/test_limits.py`, `tests/test_judge_limits.py`).
- **Script/eval hard credit cap (`calls_translator/budget.py:credit_cap`, `check_budget`, `BudgetExceeded`):** wraps eval scripts in `scripts/` (live calls in `calls_translator/room.py` are unaffected), tracks `record_usage()` spend across all APIs and automatic fallbacks, and blocks per-character `TranslateClient.translate` calls up front via `check_budget(upcoming=...)` before they can overshoot (`tests/test_m270_credit_cap.py`).
- **Per-character `mayura:v1` billing (`calls_translator/usage.py:TRANSLATE_PER_1K_CHARS`):** `mayura:v1` (fallback/hedge) is billed per character via `TRANSLATE_PER_1K_CHARS` rather than per token (`LLM_IN_PER_1M_TOKENS` / `LLM_OUT_PER_1M_TOKENS`), so long fallback calls cost more than an LLM turn.

## Reconnects

- **60 s reconnect grace (`calls_translator/room.py:225, 352-358, 397-399, 1150-1155`):** when the last socket drops unexpectedly (without `"hangup"`), `CallRoom` keeps the room open for `RECONNECT_GRACE_S = 60.0` s (`_close_if_still_empty`) so `web/app.js` auto-reconnect (`~45 s` retry window) can resume the call. Pressing End (`"hangup"`) still calls `close()` immediately (`tests/test_m298_reconnect_grace_pw.py`).
- **`4404` on ended rooms (`calls_translator/room.py:388-391`):** reopening a link whose room already ended closes the WebSocket with `4404` (`"call has ended"`), showing the localized `"This call link has ended."` (`callLinkEnded`) screen (`tests/test_m298_reconnect_grace_pw.py`).
- **Per-seat reset on reconnect (`calls_translator/room.py:395-406`):** a new connection for a seat clears the previous page's `echo_gates[role].muted`, `preroll_buffers[role]`, `roman_enabled`, and `slow_voice` so a reloaded page starts clean and re-sends its active toggles (`tests/test_seat_settings_reset_on_reconnect.py`).
