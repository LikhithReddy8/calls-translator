"""With ACCESS_KEY set, a stranger can't open a real room's call page or its live WebSocket (zero API)."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp import WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402

STRANGER = {"X-Forwarded-For": "203.0.113.9"}


class TestAccessLockCallAndWebSocket(unittest.TestCase):
    def test_stranger_is_refused_on_call_page_and_websocket(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, {"ACCESS_KEY": "lock-test-key"}):
                cfg = config.Settings(
                    sarvam_api_key="dummy", host="127.0.0.1", port=0, vad_silence_ms=200,
                    echo_hangover_ms=250, speculative_min_stable=2, enable_speculative=False,
                    enable_clause_tts=True, translator_engine="llm_stream", utterance_merge_ms=600,
                    max_call_seconds=180, max_daily_calls=20, max_calls_per_ip_day=20,
                    demo_disabled=False, usage_path=Path(td) / "usage.jsonl", cache_dir=Path(td) / "caches",
                )
                async with TestClient(TestServer(server.create_app(cfg))) as c:
                    made = await c.post(
                        "/api/rooms",
                        json={"caller_lang": "en-IN", "callee_lang": "kn-IN"},
                        headers={"Cookie": "ct_access=lock-test-key", **STRANGER},
                    )
                    self.assertEqual(made.status, 201)
                    room_id = (await made.json())["room_id"]

                    page = await c.get(f"/call/{room_id}?role=callee", headers=STRANGER)
                    self.assertEqual(page.status, 403)

                    with self.assertRaises(WSServerHandshakeError) as ctx:
                        await c.ws_connect(f"/ws/{room_id}?role=callee", headers=STRANGER)
                    self.assertEqual(ctx.exception.status, 403)

                    # The holder of the cookie still gets in.
                    ok = await c.get(f"/call/{room_id}?role=callee", headers={"Cookie": "ct_access=lock-test-key", **STRANGER})
                    self.assertEqual(ok.status, 200)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
