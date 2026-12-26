"""M258 (zero API): Verify security headers on all HTML/API routes and ct_access cookie flags."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402


def _cfg(td: str) -> config.Settings:
    return config.Settings(
        sarvam_api_key="",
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
        max_calls_per_ip_day=20,
        api_ip_rpm=500,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
    )


class TestM258SecurityHeadersAndCookies(unittest.TestCase):
    def test_security_headers_on_pages_and_api_routes(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                app = server.create_app(_cfg(td))
                async with TestClient(TestServer(app)) as client:
                    pages = ["/", "/privacy", "/try", "/call/test-room", "/autotalk", "/memories"]
                    apis = [
                        "/api/status",
                        "/api/languages",
                        "/api/rooms/nonexistent",
                        "/api/autotalk",
                        "/api/memories",
                        "/api/demo/script",
                    ]
                    for path in pages + apis:
                        resp = await client.get(path)
                        h = resp.headers
                        csp = h.get("Content-Security-Policy", "")
                        self.assertIn("default-src 'self'", csp, path)
                        self.assertIn("connect-src 'self' ws: wss:", csp, path)
                        self.assertIn("frame-ancestors 'none'", csp, path)
                        self.assertNotIn("unsafe-eval", csp, path)
                        self.assertEqual(h.get("X-Content-Type-Options"), "nosniff", path)
                        self.assertEqual(h.get("Referrer-Policy"), "no-referrer", path)
                        self.assertEqual(h.get("X-Frame-Options"), "DENY", path)
                        self.assertIn("microphone=(self)", h.get("Permissions-Policy", ""), path)
                        if path.startswith("/api/"):
                            self.assertEqual(h.get("Cache-Control"), "no-store", path)

        asyncio.run(run())

    def test_ct_access_cookie_flags_http_and_https(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td, \
                 patch.dict(os.environ, {"ACCESS_KEY": "fake-ak-456"}):
                app = server.create_app(_cfg(td))
                async with TestClient(TestServer(app)) as client:
                    for proto, expect_secure in (("http", False), ("https", True)):
                        resp = await client.get(
                            "/?key=fake-ak-456",
                            headers={"X-Forwarded-For": "203.0.113.10", "X-Forwarded-Proto": proto},
                            allow_redirects=False,
                        )
                        self.assertEqual(resp.status, 302)
                        self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
                        c = resp.cookies.get("ct_access")
                        self.assertIsNotNone(c)
                        self.assertTrue(c["httponly"])
                        self.assertEqual(c["samesite"], "Lax")
                        self.assertEqual(str(c["max-age"]), str(30 * 86400))
                        self.assertEqual(c["path"], "/")
                        self.assertEqual(bool(c["secure"]), expect_secure)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
