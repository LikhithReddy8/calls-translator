"""Zero-API security regression tests for M61 self-review."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402
from calls_translator.memory import CallMemory  # noqa: E402


class TestSecurityAudit(unittest.TestCase):
    def _run(self, fn):
        async def runner():
            with tempfile.TemporaryDirectory() as td:
                cfg = config.Settings(
                    sarvam_api_key="sk_test_secret_12345",
                    host="127.0.0.1",
                    port=0,
                    vad_silence_ms=200,
                    echo_hangover_ms=250,
                    speculative_min_stable=2,
                    enable_speculative=True,
                    enable_clause_tts=True,
                    translator_engine="llm_stream",
                    utterance_merge_ms=600,
                    max_call_seconds=180,
                    max_daily_calls=20,
                    max_calls_per_ip_day=10,
                    demo_disabled=False,
                    usage_path=Path(td) / "usage.jsonl",
                    cache_dir=Path(td) / "caches",
                )
                app = server.create_app(cfg)
                async with TestClient(TestServer(app)) as c:
                    await fn(c, app)

        asyncio.run(runner())

    def test_owner_delete_and_no_path_traversal(self):
        async def body(c: TestClient, app):
            mem_svc = app[server.MEMORY_KEY]
            mem_svc.store.put_memory(
                CallMemory(
                    memory_id="mem123",
                    room_id="room1",
                    created_at="2026-12-26T00:00:00Z",
                    date_ist="2026-12-26",
                    lang_a="en-IN",
                    lang_b="kn-IN",
                    source="call",
                    summary_a="Private summary",
                    summary_b="ಖಾಸಗಿ ಸಾರಾಂಶ",
                    owner="owner-aaa",
                )
            )
            mem_svc.store.recap_path("mem123").write_bytes(b"RIFFtest")

            # Other device cannot list or delete
            r_del_other = await c.delete("/api/memories/mem123", headers={"Cookie": "ct_owner=owner-bbb"})
            self.assertEqual(r_del_other.status, 404)

            # Path traversal attempts -> 403/404
            for bad in (
                "/static/..%2Fcalls_translator/config.py",
                "/api/demo/assets/..%2Fusage",
                "/api/memories/..%2Ffoo/recap",
            ):
                rt = await c.get(bad)
                self.assertIn(rt.status, (403, 404))

        self._run(body)

    def test_csp_cookies_and_no_secret_in_errors(self):
        async def body(c: TestClient, _app):
            r = await c.get("/", headers={"X-Forwarded-Proto": "https"})
            self.assertEqual(r.status, 200)
            csp = r.headers.get("Content-Security-Policy", "")
            self.assertNotIn("unsafe-eval", csp)
            set_cookie = "; ".join(r.headers.getall("Set-Cookie", []))
            self.assertIn("HttpOnly", set_cookie)
            self.assertIn("SameSite=Lax", set_cookie)
            self.assertIn("Secure", set_cookie)

            # Invalid JSON body -> clean 400/502, no traceback or API key
            r_err = await c.post("/api/memories", data="not-json", headers={"Content-Type": "application/json"})
            txt = await r_err.text()
            self.assertNotIn("Traceback", txt)
            self.assertNotIn("sk_test_secret_12345", txt)

        self._run(body)


if __name__ == "__main__":
    unittest.main()
