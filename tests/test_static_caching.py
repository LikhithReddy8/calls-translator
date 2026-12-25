"""Zero-API tests for M58 gzip compression and Cache-Control/ETag headers."""

from __future__ import annotations

import asyncio
import gzip
from pathlib import Path
import sys
import tempfile
import unittest

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402


class TestStaticCaching(unittest.TestCase):
    def _run(self, fn):
        async def runner():
            with tempfile.TemporaryDirectory() as td:
                cfg = config.Settings(
                    sarvam_api_key="test",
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
                    await fn(c)

        asyncio.run(runner())

    def test_html_and_static_gzip_etag_and_cache_control(self):
        async def body(c: TestClient):
            # 1. HTML (/) -> gzip + no-cache + ETag -> 304 on If-None-Match
            r_home = await c.get("/", headers={"Accept-Encoding": "gzip, deflate"})
            self.assertEqual(r_home.status, 200)
            self.assertEqual(r_home.headers.get("Content-Encoding"), "gzip")
            self.assertEqual(r_home.headers.get("Cache-Control"), "no-cache")
            etag_home = r_home.headers.get("ETag")
            self.assertTrue(etag_home)
            raw = await r_home.read()
            self.assertIn(b"Calls Translator", raw)

            r_304 = await c.get("/", headers={"If-None-Match": etag_home, "Accept-Encoding": "gzip"})
            self.assertEqual(r_304.status, 304)
            self.assertEqual(r_304.headers.get("X-Content-Type-Options"), "nosniff")

            # 2. Static CSS & JS -> gzip + public max-age=3600 + ETag -> 304
            for path in ("/static/style.css", "/static/app.js"):
                r = await c.get(path, headers={"Accept-Encoding": "gzip"})
                self.assertEqual(r.status, 200)
                self.assertEqual(r.headers.get("Content-Encoding"), "gzip")
                self.assertIn("max-age=3600", r.headers.get("Cache-Control", ""))
                etag = r.headers.get("ETag")
                self.assertTrue(etag)
                body_bytes = await r.read()
                self.assertGreater(len(body_bytes), 100)

                r2 = await c.get(path, headers={"If-None-Match": etag})
                self.assertEqual(r2.status, 304)

            # 3. Without Accept-Encoding: gzip -> uncompressed bytes
            r_plain = await c.get("/static/style.css", headers={"Accept-Encoding": "identity"})
            self.assertEqual(r_plain.status, 200)
            self.assertIsNone(r_plain.headers.get("Content-Encoding"))
            plain_bytes = await r_plain.read()
            self.assertGreater(len(plain_bytes), len(gzip.compress(plain_bytes)))

        self._run(body)

    def test_routes_with_explicit_content_type_do_not_500(self):
        # Regression: /sw.js sets its own Content-Type; the gzip middleware also passed
        # content_type=, which aiohttp rejects -> 500 and the service worker never registered.
        async def body(c: TestClient):
            for path, ctype in (("/sw.js", "javascript"), ("/manifest.json", "json")):
                for enc in ("gzip", "identity"):
                    r = await c.get(path, headers={"Accept-Encoding": enc})
                    self.assertEqual(r.status, 200, f"{path} ({enc}) -> {r.status}")
                    self.assertIn(ctype, r.headers.get("Content-Type", ""))
                    self.assertGreater(len(await r.read()), 50)

        self._run(body)


if __name__ == "__main__":
    unittest.main()
