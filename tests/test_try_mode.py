"""Zero-credit tests for M13b one-laptop judge mode (/try) and demo assets route.

Run from workspace root:
    python3 -m unittest app/tests/test_try_mode.py -v
"""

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


class TestTryMode(unittest.TestCase):
    def test_try_page_home_link_and_demo_assets(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                secret = "secret_try_mode_key_999"
                cfg = config.Settings(
                    sarvam_api_key=secret,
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
                    max_daily_calls=5,
                    max_calls_per_ip_day=5,
                    demo_disabled=False,
                    usage_path=Path(td) / "u.jsonl",
                    cache_dir=Path(td),
                )
                app = server.create_app(cfg)
                async with TestClient(TestServer(app)) as client:
                    # Home links to /try
                    r_home = await client.get("/")
                    self.assertEqual(r_home.status, 200)
                    self.assertIn('href="/try"', await r_home.text())

                    # /try split view renders cleanly without leaking keys
                    r_try = await client.get("/try")
                    self.assertEqual(r_try.status, 200)
                    html = await r_try.text()
                    self.assertNotIn(secret, html)
                    self.assertIn("One-Laptop Judge Mode", html)
                    self.assertIn("Play sample (English)", html)
                    self.assertIn("Play sample (Kannada)", html)
                    self.assertIn("callerChip", html)
                    self.assertIn("calleeChip", html)
                    self.assertIn("Speak as Caller", html)
                    self.assertIn("Speak as Callee", html)
                    self.assertNotIn("— ms", html)

                    # Valid demo asset returns WAV bytes
                    r_wav = await client.get("/api/demo/assets/demo_02_caller_en")
                    self.assertEqual(r_wav.status, 200)
                    body = await r_wav.read()
                    self.assertEqual(body[:4], b"RIFF")

                    # Invalid or traversal clip ids are rejected
                    r_bad = await client.get("/api/demo/assets/nonexistent_clip")
                    self.assertEqual(r_bad.status, 404)
                    r_trav = await client.get("/api/demo/assets/..%2Fserver.py")
                    self.assertEqual(r_trav.status, 404)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
