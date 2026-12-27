"""M329 (zero API): tests for scripts/check_live_link.py against a local server + key redaction."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import pytest

pytest.importorskip("playwright")  # the checker drives a real browser
from aiohttp import web  # noqa: E402

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402
from scripts.check_live_link import format_table, redact  # noqa: E402


def _settings(td: str) -> config.Settings:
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
        max_calls_per_ip_day=20,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
    )


class TestCheckLiveLink(unittest.TestCase):
    def test_redact_strips_raw_and_encoded_access_key(self) -> None:
        secret = "s3cr3t+key/val"
        table = format_table(
            [("open", True, f"url=http://127.0.0.1/?key={secret}&x=s3cr3t%2Bkey%2Fval")],
            secret,
        )
        self.assertNotIn(secret, table)
        self.assertNotIn("s3cr3t%2Bkey%2Fval", table)
        self.assertIn("<key>", table)
        self.assertEqual(redact("no key here", ""), "no key here")

    def test_checker_passes_and_redacts_against_local_server(self) -> None:
        pytest.importorskip("playwright")

        async def run() -> None:
            secret = "m329-test-secret-key"
            with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, {"ACCESS_KEY": secret}):
                app = server.create_app(_settings(td))
                runner = web.AppRunner(app)
                await runner.setup()
                site = web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
                try:
                    env = {**os.environ, "ACCESS_KEY": secret}
                    proc = await asyncio.create_subprocess_exec(
                        sys.executable,
                        str(APP_DIR / "scripts" / "check_live_link.py"),
                        "--base",
                        base,
                        "--simulate-remote-ip",
                        "203.0.113.5",
                        cwd=str(APP_DIR),
                        env=env,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                    )
                    out_b, _ = await proc.communicate()
                    out = out_b.decode("utf-8", errors="replace")
                    self.assertEqual(proc.returncode, 0, f"check_live_link failed:\n{out}")
                    self.assertNotIn(secret, out)
                    self.assertNotIn("FAIL", out)
                    self.assertIn("PASS", out)
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
