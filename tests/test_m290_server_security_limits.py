"""M290 (zero API): Server security, access-lock, limits, and error-header tests."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402
from calls_translator.memory import CallMemory  # noqa: E402


def _cfg(td: str, *, demo_disabled: bool = False, api_ip_rpm: int = 60) -> config.Settings:
    return config.Settings(
        sarvam_api_key="dummy",
        host="127.0.0.1",
        port=0,
        vad_silence_ms=200,
        echo_hangover_ms=250,
        speculative_min_stable=2,
        enable_speculative=False,
        enable_clause_tts=True,
        translator_engine="llm_stream",
        utterance_merge_ms=600,
        max_call_seconds=180,
        max_daily_calls=20,
        max_calls_per_ip_day=10,
        demo_disabled=demo_disabled,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
        api_ip_rpm=api_ip_rpm,
    )


class TestM290ServerSecurityLimits(unittest.TestCase):
    def test_stranger_access_lock_and_rate_limit_no_store(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, {"ACCESS_KEY": "secret-m290"}):
                cfg = _cfg(td, api_ip_rpm=2)
                app = server.create_app(cfg)
                async with TestClient(TestServer(app)) as client:
                    stranger = {"X-Forwarded-For": "203.0.113.55"}

                    # Stranger without key is blocked (403) on all public/API routes
                    for method, path in (
                        ("GET", "/"),
                        ("GET", "/try"),
                        ("GET", "/memories"),
                        ("GET", "/api/memories"),
                        ("POST", "/api/rooms"),
                        ("POST", "/api/autotalk"),
                        ("GET", "/api/greeting/kn-IN"),
                        ("POST", "/api/demo/run"),
                    ):
                        resp = await client.request(method, path, headers=stranger)
                        self.assertEqual(resp.status, 403, f"{method} {path} should return 403 without key")
                        if path.startswith("/api/"):
                            self.assertIn("no-store", resp.headers.get("Cache-Control", ""))

                    # Wrong key also returns 403
                    bad = await client.get("/?key=wrong-key", headers=stranger)
                    self.assertEqual(bad.status, 403)

                    # Correct key unlocks via HttpOnly cookie and strips key from URL
                    ok = await client.get("/?key=secret-m290", headers=stranger, allow_redirects=False)
                    self.assertEqual(ok.status, 302)
                    self.assertIn("ct_access", ok.cookies)
                    self.assertTrue(ok.cookies["ct_access"]["httponly"])

                    # Per-IP rate limit (rpm=2) trips on 3rd API call with 429 + no-store
                    r1 = await client.get("/api/status", headers=stranger)
                    self.assertEqual(r1.status, 200)
                    r2 = await client.get("/api/status", headers=stranger)
                    self.assertEqual(r2.status, 200)
                    r3 = await client.get("/api/status", headers=stranger)
                    self.assertEqual(r3.status, 429)
                    self.assertIn("no-store", r3.headers.get("Cache-Control", ""))

        asyncio.run(run())

    def test_error_paths_preserve_no_store_and_sanitize_inputs(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                app = server.create_app(cfg)
                mem_store = app[server.MEMORY_KEY].store
                mem_store.put_memory(CallMemory(
                    memory_id="m290_no_wav",
                    room_id="r290",
                    date_ist="2026-12-27",
                    created_at=10.0,
                    lang_a="en-IN",
                    lang_b="kn-IN",
                    source="call",
                    summary_a="Test",
                    summary_b="ಪರೀಕ್ಷೆ",
                    owner="own",
                ))
                async with TestClient(TestServer(app)) as client:
                    # Invalid gate_mode falls back to aec+gate
                    r_room = await client.post("/api/rooms", json={"gate_mode": "bogus"})
                    self.assertEqual(r_room.status, 201)
                    d_room = await r_room.json()
                    self.assertEqual(app[server.MANAGER_KEY].get(d_room["room_id"]).gate_mode, "aec+gate")

                    # Missing recap WAV -> 404 + no-store
                    r_recap = await client.get("/api/memories/m290_no_wav/recap.wav")
                    self.assertEqual(r_recap.status, 404)
                    self.assertIn("no-store", r_recap.headers.get("Cache-Control", ""))

                    # Bad autotalk JSON body -> 400 + no-store; missing reply -> 404 + no-store
                    r_bad_at = await client.post("/api/autotalk", data="{bad", headers={"Content-Type": "application/json"})
                    self.assertEqual(r_bad_at.status, 400)
                    self.assertIn("no-store", r_bad_at.headers.get("Cache-Control", ""))

                    r_miss_reply = await client.post("/api/autotalk/missing_id/reply", json={"text": "hi"})
                    self.assertEqual(r_miss_reply.status, 404)
                    self.assertIn("no-store", r_miss_reply.headers.get("Cache-Control", ""))

                    # Memories create with non-list transcript -> 400 + no-store
                    r_bad_mem = await client.post("/api/memories", json={"transcript": "not-a-list"})
                    self.assertEqual(r_bad_mem.status, 400)
                    self.assertIn("no-store", r_bad_mem.headers.get("Cache-Control", ""))

                    # Service failure -> 502 + no-store (autotalk, memories, greeting, demo)
                    with patch.object(app[server.AUTOTALK_KEY], "create_message", AsyncMock(side_effect=RuntimeError("boom"))):
                        r_at_err = await client.post("/api/autotalk", json={"text": "hello"})
                        self.assertEqual(r_at_err.status, 502)
                        self.assertIn("no-store", r_at_err.headers.get("Cache-Control", ""))

                    with patch.object(app[server.MEMORY_KEY], "create_memory", AsyncMock(side_effect=RuntimeError("boom"))):
                        r_mem_err = await client.post("/api/memories", json={"transcript": []})
                        self.assertEqual(r_mem_err.status, 502)
                        self.assertIn("no-store", r_mem_err.headers.get("Cache-Control", ""))

                    with patch.object(app[server.GREETING_KEY], "get_cached", return_value=None), \
                         patch.object(app[server.GREETING_KEY], "get_or_synthesize", AsyncMock(side_effect=RuntimeError("boom"))):
                        r_gr_err = await client.get("/api/greeting/kn-IN")
                        self.assertEqual(r_gr_err.status, 502)
                        self.assertIn("no-store", r_gr_err.headers.get("Cache-Control", ""))

                    with patch("calls_translator.server.run_scripted_demo", AsyncMock(side_effect=RuntimeError("boom"))):
                        r_demo_err = await client.post("/api/demo/run")
                        self.assertEqual(r_demo_err.status, 502)
                        self.assertIn("no-store", r_demo_err.headers.get("Cache-Control", ""))

                    # Demo asset 404 vs 200 wav
                    r_asset_404 = await client.get("/api/demo/assets/no_such_clip")
                    self.assertEqual(r_asset_404.status, 404)
                    r_asset_ok = await client.get("/api/demo/assets/demo_01_callee_kn")
                    self.assertEqual(r_asset_ok.status, 200)
                    self.assertEqual(r_asset_ok.content_type, "audio/wav")

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
