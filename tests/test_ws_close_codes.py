"""Zero-credit: the server's close codes match what web/app.js treats as final (no retry loop)."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import aiohttp
from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
for _p in (APP_DIR, APP_DIR / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from calls_translator import server  # noqa: E402
from test_judge_limits import _make_cfg  # noqa: E402


class TestWsCloseCodes(unittest.TestCase):
    def test_missing_room_closes_with_4404(self):
        async def run():
            with tempfile.TemporaryDirectory() as td, patch.dict("os.environ", {"ACCESS_KEY": ""}):
                app = server.create_app(_make_cfg(td))
                async with TestClient(TestServer(app)) as c:
                    ws = await c.ws_connect("/ws/call/no-such-room/callee")
                    first = await ws.receive_json(timeout=5)
                    self.assertEqual(first.get("type"), "error")
                    msg = await ws.receive(timeout=5)
                    self.assertEqual(msg.type, aiohttp.WSMsgType.CLOSE)
                    self.assertEqual(ws.close_code, 4404)

        asyncio.run(run())

    def test_client_treats_server_final_codes_as_final(self):
        js = (APP_DIR / "web" / "app.js").read_text()
        for code in ("1008", "4000", "4404"):
            self.assertIn(f"ev.code === {code}", js)


if __name__ == "__main__":
    unittest.main()
