# Bug Review of `44d16ed^..HEAD` (`calls_translator/`, `web/`, `scripts/`)

**Date:** Dec 27, 2026 (M291, report only — no fixes made)
**Scope:** `git diff 44d16ed^..HEAD -- calls_translator web scripts`

## Findings

1. **`calls_translator/sarvam_client.py:1030-1065` (`PremiumTTSClient.synthesize_pcm` skips `check_budget()`)**
   - **What breaks:** Every other Sarvam client in `sarvam_client.py` (`TranslateClient`, `StreamingLLMTranslator`, `PersistentTTSStream`, `CloneTTSStream`, `PersistentSTTStream`) and `TransliterateClient` checks `check_budget()`, but `PremiumTTSClient.synthesize_pcm` has no `check_budget()` call. Calling it inside `credit_cap(...)` continues to spend even after the cap is reached (note: if added, `except Exception` inside `synthesize_pcm` must re-raise `BudgetExceeded`).
   - **How to reproduce:** Enter `with credit_cap(0.01):`, record `0.02` credits via `record_usage(...)`, then call `await PremiumTTSClient(cfg).synthesize_pcm("hello", "en-IN")` — it still issues `POST /text-to-speech` instead of raising `BudgetExceeded`.

2. **`calls_translator/sarvam_client.py:831` (`PersistentTTSStream.stream_text` omits `upcoming` per-character check)**
   - **What breaks:** `TTS_PER_1K_CHARS` (`2.00` credits / 1k chars in `usage.py:25`) is billed per character just like `TranslateClient` (`TRANSLATE_PER_1K_CHARS = 2.00`). While `TranslateClient.translate` (`sarvam_client.py:155`) passes `upcoming=estimate_credits("translate", chars=len(cleaned))` to `check_budget()`, `PersistentTTSStream.stream_text` (`line 831`) calls `check_budget()` with `upcoming=0.0`. A single long `stream_text()` call under `credit_cap()` can overshoot the cap in one shot.
   - **How to reproduce:** Enter `with credit_cap(0.05):` (`spent = 0.0`) and call `await tts.stream_text("x" * 500, on_chunk)` (`1.00` credit > `0.05` cap) — `check_budget()` passes and sends the 500-char TTS request.

3. **`scripts/mt_harness.py:255-275` (and `scripts/mt_strategy_ab.py`, `scripts/mt_route_table.py` direct `httpx` judge/LLM calls skip `check_budget()`)**
   - **What breaks:** These scripts wrap `asyncio.run(main())` in `credit_cap(...)` and call `usage.record_usage(...)` after their direct `httpx.AsyncClient.post(CHAT_URL, ...)` judge/eval calls, but never call `check_budget()` before sending those direct HTTP requests. If the cap is reached during the judge loop, direct `httpx` calls keep firing until a `sarvam_client.py` method is called.
   - **How to reproduce:** Run `mt_harness.py` with a cap that trips mid-judge-loop; `record_usage()` at `line 275` increments `b.spent >= max_credits`, and the next judge iteration at `line 251` still posts to `CHAT_URL`.

## Clean Areas Checked
- `web/autotalk.html:153-180` (`setMeta` hides `#callerMeta`, `#outMeta`, `#replyMeta` in `isCalleeView` only; caller view unchanged): **no bug**.
- `web/memory.html:48,98,122-130` (`isNonEnglish` hides `[category]`, `LLM|template` pill, and raw language codes on non-English `?lang=`; English unchanged): **no bug**.
- `web/style.css` (`minmax(0, 1fr)`, `overflow-wrap: anywhere` on `.shell > *`, `.card`, `.hud-cell`, `.contact-hero`, `.notice .chip-link`): **no bug** (normal `390×844` and `1280×800` layouts verified).
