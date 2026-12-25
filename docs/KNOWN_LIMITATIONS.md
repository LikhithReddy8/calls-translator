# Known Limitations

## 1. Mid-sentence pauses `> 200 ms` can split a slow speaker's sentence (`M71`–`M73`)
- **What happens:** `saaras:v4` uses `vad_silence_ms=200` (`evals/M64_VAD.md` showed `160/120 ms` cut off vocative comma pauses). If an elder pauses `> 200 ms` mid-sentence (like the `400 ms` gap after `"तुम्ही सकाळी"` in `IL18_src.wav`, `evals/M72_MR_CLIP.md`), STT emits a `transcript.final` for the first fragment. Even when held for `utterance_merge_ms` (`600 ms`), the second clause's `transcript.final` only arrives *after* the speaker finishes speaking it (~`1.5–2.5 s` later), so the hold expires first (`tests/test_fragment_merge.py`, `xfail`).
- **Why not blindly hold all unpunctuated finals?** `saaras:v4` frequently omits terminal punctuation on *complete* Indic sentences (e.g. `kn-IN` `"ಹೌದು ಮಗು ಈಗ ತಿಂದೆ ಬಿ ಪಿ ಚೆನ್ನಾಗಿದೆ"` in `evals/M71_SMOKE.md`), so holding every unpunctuated final would add `+600 ms` to normal replies.

### Options for later
1. **Hold only while new speech partials are arriving:** If a `transcript.partial` or voiced audio arrives during the hold window, extend the hold until the 2nd clause finishes; otherwise flush at once. **Latency cost:** `0 ms` when the speaker actually finished; waits only when a 2nd clause is actively being spoken.
2. **Per-speaker "slow speaker" VAD mode:** Opt-in `vad_silence_ms=350–400` for speakers who pause often. **Latency cost:** `+150–200 ms` per turn for that speaker only.
3. **Send fragment, then re-send a merged correction:** Translate and speak the 1st fragment immediately, then emit a merged caption/clarification if a continuation arrives within `~2 s`. **Latency cost:** `0 ms` extra initial delay, at the cost of an extra update/turn on split sentences.
