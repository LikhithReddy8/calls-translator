"""M257 (zero API): Security check for path traversal and secret/path/stack-trace leaks."""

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


FAKE_API_KEY = "fake-sk-123"
FAKE_ACCESS_KEY = "fake-ak-456"


class TestM257PathTraversalAndKeyLeak(unittest.TestCase):
    def test_traversal_blocked_and_no_keys_paths_or_tracebacks_leaked(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td, \
                 patch.dict(os.environ, {"ACCESS_KEY": FAKE_ACCESS_KEY}):
                cfg = config.Settings(
                    sarvam_api_key=FAKE_API_KEY,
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
                app = server.create_app(cfg)
                async with TestClient(TestServer(app)) as client:
                    # Unlock session cookie with ACCESS_KEY (cookie carries auth, not responses)
                    unlock = await client.get(f"/?key={FAKE_ACCESS_KEY}", allow_redirects=False)
                    self.assertIn(unlock.status, (200, 302, 303))

                    traversal_paths = [
                        "/../spikes/.env",
                        "/%2e%2e/%2e%2e/spikes/.env",
                        "/static/..%2f..%2fcalls_translator/config.py",
                        "/static/%2e%2e/%2e%2e/calls_translator/config.py",
                        "/static/..%252f..%252fcalls_translator/config.py",
                        "/static/..\\..\\calls_translator\\config.py",
                        "/web/../../README.md",
                        "/caches/pronunciation_dict.json",
                        "/usage.jsonl",
                        "/.git/config",
                        "/HANDOFF.md",
                        "/call/..%2f..%2f.env",
                        "/api/demo/assets/..%2f..%2f.env",
                        "/api/greeting/..%2f..%2f.env",
                        "/api/autotalk/..%2f..%2f.env/audio/out",
                        "/api/memories/..%2f..%2f.env/recap",
                    ]

                    forbidden = (FAKE_API_KEY, FAKE_ACCESS_KEY, "Traceback", str(APP_DIR))

                    for path in traversal_paths:
                        resp = await client.get(path)
                        body = await resp.text()
                        self.assertIn(resp.status, (400, 403, 404), f"{path} returned {resp.status}")
                        for secret in forbidden:
                            self.assertNotIn(secret, body, f"{path} leaked {secret!r}")

                    # Also check normal GET routes and error responses never leak keys/paths/tracebacks
                    for path in (
                        "/",
                        "/privacy",
                        "/try",
                        "/autotalk",
                        "/memories",
                        "/api/status",
                        "/api/languages",
                        "/api/rooms/nonexistent",
                        "/api/autotalk/nonexistent",
                        "/api/memories/nonexistent",
                        "/api/demo/script",
                    ):
                        resp = await client.get(path)
                        body = await resp.text()
                        self.assertLess(resp.status, 500, f"{path} returned {resp.status}")
                        for secret in forbidden:
                            self.assertNotIn(secret, body, f"{path} leaked {secret!r}")

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
