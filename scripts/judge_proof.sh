#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
"${PYTHON:-python3}" -m pytest -q \
  tests/test_room_branches.py tests/test_m253_listener_left_credits.py \
  tests/test_m255_ws_rest_fuzz.py tests/test_m256_all_endpoints_fuzz.py \
  tests/test_m257_path_traversal_and_key_leak.py tests/test_m258_security_headers_and_cookies.py \
  tests/test_ws_close_codes.py tests/test_access_lock.py tests/test_access_lock_call_ws.py \
  tests/test_seat_settings_reset_on_reconnect.py tests/test_m301_setup_error_frees_seat.py \
  tests/test_m302_idle_limit.py tests/test_m270_credit_cap.py \
  tests/test_m240_turn_cue_pw.py tests/test_m241_resume_audio_pw.py \
  tests/test_m248_reconnect_drop_pw.py tests/test_m252_elder_answers_first_pw.py \
  tests/test_two_browser_m198_pw.py
