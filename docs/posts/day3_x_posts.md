# Day 3 X posts (Dec 27). Each post is <= 280 characters. Do not post automatically.

## Dec 27 order (5/day cap, IST)
1. **09:30** — `3_ai_voice` (11-language AI-voice disclosure on calls, Auto-Talk, and recaps)
2. **12:00** — `5_one_tap_link` (one-tap unlock fix on callee & Auto-Talk share links)
3. **15:00** — `7_bargein_honest` (honest speakerphone overlap gap + `BARGEIN_DURING_PLAYBACK`)
4. **18:00** — `6_pronunciation_dict` (honest live A/B on BP + Dolo, kept off by default)
5. **20:30** — `2_ci_docker` (4 CI jobs, 328-test Chromium suite, Docker, 92% coverage)

*(Backups: `1_three_bugs`, `4_amma_variance`, `8_elder_edge_cases`.)*

---

## 1_three_bugs

Automated checks caught 3 real bugs before release: /sw.js & /manifest.json 500s, non-object JSON crashing APIs (500/502), and Docker missing routing_table.json (en->od fell off Gemma 4). All 3 fixed with tests.
#SarvamYearEndHackathon @SarvamForDevs

Source: `4ed7a2a`, `80d8d6b`, `349cf5d`, `tests/test_all_routes_ok.py`, `tests/test_api_bad_bodies.py`, `tests/test_dockerfile_static.py`
Checked 00:15 Dec 27: verified hashes, test files, and char count; no change needed.

---

## 2_ci_docker

Every push runs 4 CI jobs: pytest on Python 3.11 & 3.13, the full 328-test suite in headless Chromium (incl. Kannada elder screens), and a Docker build checking /api/status and /sw.js return 200. 92% coverage.
#SarvamYearEndHackathon @SarvamForDevs

Source: `.github/workflows/tests.yml`, `91eeefa`, `0f29ac2`, `463212b`, `docs/COVERAGE.md`
Checked 00:15 Dec 27: updated 290-test -> 324-test to match current suite; 01:58 Dec 27: 324 -> 328 after M270; 4 CI jobs and 92% coverage verified.

---

## 3_ai_voice

(Skip if day2 5_ai_voice was posted on Dec 26: same topic.)

Every live call now labels the voice it plays in the listener's own language: "AI voice", or "AI copy of their voice" when cloned (11 languages). Auto-Talk messages and saved recaps carry the AI voice label too.
#SarvamYearEndHackathon @SarvamForDevs

Source: `c811848`, `5cb70f2`, `web/i18n.js`, `tests/test_ai_voice_badge_pw.py`
Checked 00:15 Dec 27: verified 11-language AI-voice badge on calls, Auto-Talk, and recaps; no change needed.

---

## 4_amma_variance

Honest eval note: en→mr sometimes turns "Amma" (mother) into "आजी" (grandmother): 3/4 live calls, 1/9 direct calls. A general prompt rule didn't clear our harness's win bar, so we reverted it and reported it to Sarvam.
#SarvamYearEndHackathon @SarvamForDevs

Source: `e258a95`, `evals/M119_RELATION_RULE_AB.md`, `evals/m120_amma.json`, `docs/FEEDBACK.md` #21
Checked 00:15 Dec 27: verified eval counts (3/4 live, 1/9 direct) and char count; no change needed.


---

## 5_one_tap_link

Caught a real bug: the call link sent to the other phone didn't carry the unlock, so they'd hit a private page. Fixed for calls & Auto-Talk: one tap unlocks, then it moves from the URL into an HttpOnly cookie.
#SarvamYearEndHackathon @SarvamForDevs

Source: `4e8bff6`, `a5ffa2a`, `calls_translator/access.py`, `calls_translator/server.py`, `tests/test_m205_key_link_pw.py`
Checked 00:15 Dec 27: verified HttpOnly ct_access cookie and share-link ?key= forwarding; no change needed.

---

## 6_pronunciation_dict

Honest test: wired Sarvam's TTS pronunciation dictionary for medicine & acronym terms, then ran a live A/B on a Kannada line with BP + Dolo. Speech-to-text heard the same words both ways, so it stays off by default.
#SarvamYearEndHackathon @SarvamForDevs

Source: `e08b676`, `e45b533`, `calls_translator/pronunciation_dict.py`, `docs/proposals/PRONUNCIATION_DICT.md`, `tests/test_m210_pronunciation_dict.py`
Checked 00:15 Dec 27: verified TTS_PRONUNCIATION_DICT stays 0 by default and no beta TTS model name used; no change needed.

---

## 7_bargein_honest

Evening smoke caught a gap: on speakerphone, words said while your phone plays the translation are dropped (echo safety; 103/130 frames at 2s overlap). Fix is behind BARGEIN_DURING_PLAYBACK, kept off until real-phone tests.
#SarvamYearEndHackathon @SarvamForDevs

Source: `evals/SMOKE_DEC26_EVENING.md`, `evals/M223_BARGEIN_REPRO.md`, `e2fc9c1`, `docs/KNOWN_LIMITATIONS.md`
Checked 00:15 Dec 27: verified 103/130 frames at 2s overlap and BARGEIN_DURING_PLAYBACK=0 default; no change needed.

---

## 8_elder_edge_cases

Built for real elder phone calls: a speakerphone wait cue during playback, tap-to-resume when mobile audio suspends, a clean retry instead of endless Reconnecting, and zero credits spent when a room is empty.
#SarvamYearEndHackathon @SarvamForDevs

Source: `61d9966`, `ec5c6b9`, `f5e0b4f`, `cb37134`, `4e69aa1` (server drops audio while alone, `tests/test_room_branches.py::TestRoomBranches::test_audio_is_not_processed_while_alone_in_room`), `3e8fe64`, `tests/test_m240_turn_cue_pw.py`, `tests/test_m241_resume_audio_pw.py`, `tests/test_m248_reconnect_drop_pw.py`, `tests/test_m252_elder_answers_first_pw.py`, `tests/test_m253_listener_left_credits.py`
Checked 00:15 Dec 27: drafted new backup post covering M240/M241/M248/M252/M253 with verified hashes and tests.
