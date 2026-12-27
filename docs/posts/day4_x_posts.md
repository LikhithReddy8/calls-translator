# Day 4 X posts (Dec 28). Each post is <= 280 characters. Do not post automatically.

## Dec 28 order (5/day cap, IST)
1. **09:30** — `1_silent_reload` (Mute + reload silent-call fix)
2. **12:00** — `2_reconnect_grace` (60 s reconnect grace + 4404 ended link)
3. **15:00** — `3_credit_cap_tts` (1.16-credit overshoot -> up-front cap on TTS/STT/translate)
4. **18:00** — `4_competitor_fairness` (TrueSay browser-link + summary doc rewrite)
5. **20:30** — `5_two_minute_proof` (40 zero-credit safety tests in ~18 s)

*(Backup: `6_setup_and_idle_slot`.)*

---

## 1_silent_reload

Caught a nasty call bug: tap Mute, then reload, and the screen showed "unmuted" while the server kept dropping every frame. Fixed server-side: a new seat connection now resets mute, buffered audio, and toggles.
#SarvamYearEndHackathon @SarvamAI @SarvamForDevs

Source: `1d6d424`, `calls_translator/room.py:400-409`, `tests/test_seat_settings_reset_on_reconnect.py`
Checked Dec 27 (M314): 259 chars; added @SarvamAI tag, verified commit hash and test.

---

## 2_reconnect_grace

A waiting caller's phone lock used to kill the room, leaving auto-reconnect in a dead call. Now unexpected drops keep the room for 60 s so reconnect can resume, End closes at once, and ended links answer 4404.
#SarvamYearEndHackathon @SarvamAI @SarvamForDevs

Source: `0be395f`, `8b8fc4d`, `calls_translator/room.py:225, 388-391, 1150-1155`, `tests/test_m298_reconnect_grace_pw.py`
Checked Dec 27 (M314): 258 chars; added @SarvamAI tag, verified commit hashes, room.py lines, and Playwright test.

---

## 3_credit_cap_tts

Honest bug story: an eval's automatic per-character fallback once blew past its credit cap (1.16 credits spent). credit_cap() now checks before LLM, STT, translate and TTS calls, and blocks long ones up front.
#SarvamYearEndHackathon @SarvamAI @SarvamForDevs

Source: `c2da02a`, `f73741a`, `537d1c6`, `calls_translator/budget.py`, `tests/test_m270_credit_cap.py`
Checked Dec 27 (M314, Claude reworded): 258 chars; added @SarvamAI tag, verified commit hashes and 6 tests in test_m270_credit_cap.py.

---

## 4_competitor_fairness

Docs check: TrueSay also does browser-link calls and post-call summaries, so we rewrote our comparison docs and removed "only we" claims. Focus stays 11 Indian languages, elder-first UX, and zero-credit checks.
#SarvamYearEndHackathon @SarvamAI @SarvamForDevs

Source: `8ee2ba1`, `37558ec`, `evals/COMPETITOR_FAIRNESS_DEC27.md`, `docs/SUBMISSION.md`, `docs/PITCH.md`
Checked Dec 27 (M314): 259 chars; added @SarvamAI tag, verified commit hashes and fairness audit.

---

## 5_two_minute_proof

Judges can verify our safety, security, and elder-edge-case checks with zero API credits: one pytest command runs 40 tests in ~18 s (ACCESS_KEY locks, fuzzing, reconnect grace, mute-reload reset, and credit caps).
#SarvamYearEndHackathon @SarvamAI @SarvamForDevs

Source: `da4fb2a`, `537d1c6`, `docs/JUDGE_WALKTHROUGH.md:35-77`
Checked Dec 27 (M314): 262 chars; added @SarvamAI tag, verified 40 passed in 17.60 s (Claude re-ran) and commit hashes.

---

## 6_setup_and_idle_slot (backup)

Closed the last two room-slot edge cases from our lifecycle audit: a setup error in handle_participant now frees the seat, and an idle WebSocket sending zero frames still hits max_call_seconds via a per-seat timer.
#SarvamYearEndHackathon @SarvamAI @SarvamForDevs

Source: `1f9c938`, `12ae2bb`, `calls_translator/room.py:397-470, 983-1002`, `tests/test_m301_setup_error_frees_seat.py`, `tests/test_m302_idle_limit.py`
Checked Dec 27 (M314): 263 chars; added @SarvamAI tag, verified commit hashes and tests.
