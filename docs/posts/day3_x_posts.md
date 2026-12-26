# Day 3 X posts (Dec 27). Each post is <= 280 characters. Do not post automatically.

## 1_three_bugs

Automated checks caught 3 real bugs before release: /sw.js & /manifest.json 500s, non-object JSON crashing APIs (500/502), and Docker missing routing_table.json (en->od fell off Gemma 4). All 3 fixed with tests.
#SarvamYearEndHackathon @SarvamForDevs

Source: `4ed7a2a`, `80d8d6b`, `349cf5d`, `tests/test_all_routes_ok.py`, `tests/test_api_bad_bodies.py`, `tests/test_dockerfile_static.py`

---

## 2_ci_docker

Every push now runs 3 CI jobs: pytest on Python 3.11 and 3.13 (1 expected audioop skip on 3.13), plus a Docker build that boots the container and checks /api/status and /sw.js return 200. 232 tests, 90% coverage.
#SarvamYearEndHackathon @SarvamForDevs

Source: `.github/workflows/tests.yml`, `91eeefa`, `0f29ac2`, `463212b`, `docs/COVERAGE.md`

---

## 3_ai_voice

Every live call now labels the voice it plays in the listener's own language: "AI voice", or "AI copy of their voice" when cloned (11 languages). Auto-Talk messages and saved recaps carry the AI voice label too.
#SarvamYearEndHackathon @SarvamForDevs

Source: `c811848`, `5cb70f2`, `web/i18n.js`, `tests/test_ai_voice_badge_pw.py`

---

## 4_amma_variance

Honest eval note: en->mr turned "Amma" into "आजी" (grandmother) in 3/4 live calls vs 1/9 direct calls. Our prompt tweak didn't beat noise so we reverted it — same payload, just model variance at temp 0.1.
#SarvamYearEndHackathon @SarvamForDevs

Source: `e258a95`, `scripts/smoke_live_m71.py`, `calls_translator/sarvam_client.py`
