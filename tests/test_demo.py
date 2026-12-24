"""Zero-credit unit tests for M5 Demo Mode script, cache check, and API routes.

Run from workspace root:
    python3 -m unittest app/tests/test_demo.py -v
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

from calls_translator import config, demo, server  # noqa: E402


class TestDemoMode(unittest.TestCase):
    def test_demo_script_and_cache_hit(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = config.Settings(
                sarvam_api_key="fake_key",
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
                max_daily_calls=10,
                max_calls_per_ip_day=10,
                demo_disabled=False,
                usage_path=Path(td) / "usage.jsonl",
                cache_dir=Path(td),
            )
            self.assertEqual(len(demo.DEFAULT_DEMO_SCRIPT), 4)
            cdir = demo.demo_cache_dir(cfg)
            cdir.mkdir(parents=True, exist_ok=True)
            for t in demo.DEFAULT_DEMO_SCRIPT:
                (cdir / f"{t.clip_id}.raw").write_bytes(b"\x00\x00" * 320)

            clips = asyncio.run(demo.ensure_demo_clips(cfg))
            self.assertTrue(all(was_cached for _pcm, was_cached in clips.values()))

    def test_demo_script_route(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = config.Settings(
                    sarvam_api_key="super_secret_demo_key",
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
                    max_daily_calls=10,
                    max_calls_per_ip_day=10,
                    demo_disabled=False,
                    usage_path=Path(td) / "usage.jsonl",
                    cache_dir=Path(td),
                )
                app = server.create_app(cfg)
                async with TestClient(TestServer(app)) as client:
                    r = await client.get("/api/demo/script")
                    self.assertEqual(r.status, 200)
                    txt = await r.text()
                    self.assertNotIn("super_secret_demo_key", txt)
                    data = await r.json()
                    self.assertEqual(len(data["turns"]), 4)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
