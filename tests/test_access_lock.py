"""Zero-credit tests for the optional ACCESS_KEY private lock."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
for _p in (APP_DIR, APP_DIR / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from calls_translator import server  # noqa: E402
from test_judge_limits import _make_cfg  # noqa: E402

REMOTE = {"CF-Connecting-IP": "203.0.113.7"}  # looks like tunnel traffic


class TestAccessLock(unittest.TestCase):
    def _run(self, body, key="s3cret-key"):
        async def run():
            with tempfile.TemporaryDirectory() as td, patch.dict("os.environ", {"ACCESS_KEY": key}):
                app = server.create_app(_make_cfg(td))
                async with TestClient(TestServer(app)) as c:
                    await body(c)

        asyncio.run(run())

    def test_locked_until_key_link_opened(self):
        async def body(c):
            self.assertEqual((await c.get("/", headers=REMOTE)).status, 403)
            self.assertEqual((await c.get("/api/status", headers=REMOTE)).status, 403)
            self.assertEqual((await c.post("/api/rooms", json={}, headers=REMOTE)).status, 403)
            self.assertEqual((await c.get("/?key=wrong", headers=REMOTE)).status, 403)
            r = await c.get("/?key=s3cret-key", headers=REMOTE, allow_redirects=False)
            self.assertEqual(r.status, 302)
            self.assertNotIn("key=", r.headers["Location"])
            self.assertEqual((await c.get("/", headers=REMOTE)).status, 200)
            self.assertEqual((await c.get("/api/status", headers=REMOTE)).status, 200)

        self._run(body)

    def test_local_health_check_and_unset_key_stay_open(self):
        async def body(c):
            self.assertEqual((await c.get("/api/status")).status, 200)

        self._run(body)

        async def body_open(c):
            self.assertEqual((await c.get("/", headers=REMOTE)).status, 200)

        self._run(body_open, key="")


    def test_room_info_share_link_keeps_key_and_stays_locked(self):
        async def body(c):
            await c.get("/?key=s3cret-key", headers=REMOTE)  # sets the access cookie
            r = await c.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"}, headers=REMOTE)
            self.assertEqual(r.status, 201)
            room_id = (await r.json())["room_id"]
            info = await (await c.get(f"/api/rooms/{room_id}", headers=REMOTE)).json()
            self.assertEqual(info["callee_url"], f"/call/{room_id}?role=callee&key=s3cret-key")
            c.session.cookie_jar.clear()
            self.assertEqual((await c.get(f"/api/rooms/{room_id}", headers=REMOTE)).status, 403)

        self._run(body)


if __name__ == "__main__":
    unittest.main()
