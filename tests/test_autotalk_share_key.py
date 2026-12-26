"""Zero API: with ACCESS_KEY set, auto-talk share links carry the one-tap unlock (the recipient is on another phone)."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
for _p in (APP_DIR, APP_DIR / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from calls_translator import server  # noqa: E402
from calls_translator.autotalk import AutoTalkMessage  # noqa: E402
from test_judge_limits import _make_cfg  # noqa: E402


def _share_urls(env_key: str) -> list[str]:
    async def run() -> list[str]:
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, {"ACCESS_KEY": env_key}):
            app = server.create_app(_make_cfg(td))
            async with TestClient(TestServer(app)) as c:
                await c.get("/api/status")  # local direct request: passes the lock, sets the owner cookie
                owner = c.session.cookie_jar.filter_cookies(c.make_url("/"))[server.OWNER_COOKIE].value
                app[server.AUTOTALK_KEY].store.put(AutoTalkMessage(
                    msg_id="atkey1", lang_a="en-IN", lang_b="kn-IN", status="pending_reply",
                    created_at=time.time(), caller_text="Hello", outgoing_text="ನಮಸ್ಕಾರ", owner=owner,
                ))
                listed = (await (await c.get("/api/autotalk")).json())["messages"]
                one = await (await c.get("/api/autotalk/atkey1")).json()
                return [m["share_url"] for m in listed] + [one["share_url"]]

    return asyncio.run(run())


class TestAutoTalkShareKey(unittest.TestCase):
    def test_share_url_carries_key_when_locked(self) -> None:
        self.assertEqual(_share_urls("k3y/+x"), ["/autotalk/atkey1?key=k3y%2F%2Bx"] * 2)

    def test_share_url_plain_when_unlocked(self) -> None:
        self.assertEqual(_share_urls(""), ["/autotalk/atkey1"] * 2)


if __name__ == "__main__":
    unittest.main()
