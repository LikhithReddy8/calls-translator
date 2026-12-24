"""Zero-credit tests: per-device privacy scoping and credit guards on public endpoints.

Run from workspace root:
    python3 -m unittest app/tests/test_privacy_guards.py -v
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import time
import unittest

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
for _p in (APP_DIR, APP_DIR / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from calls_translator import server  # noqa: E402
from calls_translator.autotalk import MAX_TEXT_CHARS, AutoTalkMessage  # noqa: E402
from calls_translator.memory import CallMemory, CareReminder  # noqa: E402
from test_judge_limits import _make_cfg  # noqa: E402


def _owner_of(client: TestClient) -> str:
    cookies = client.session.cookie_jar.filter_cookies(client.make_url("/"))
    return cookies[server.OWNER_COOKIE].value


def _msg(msg_id: str, owner: str) -> AutoTalkMessage:
    return AutoTalkMessage(
        msg_id=msg_id, lang_a="en-IN", lang_b="kn-IN", status="pending_reply",
        created_at=time.time(), caller_text="hi", outgoing_text="ನಮಸ್ಕಾರ", owner=owner,
    )


def _mem(mem_id: str, owner: str) -> CallMemory:
    return CallMemory(
        memory_id=mem_id, room_id="r1", date_ist="2026-12-25", created_at=time.time(),
        lang_a="en-IN", lang_b="kn-IN", source="call", summary_a="BP is fine", summary_b="BP ಸರಿ ಇದೆ",
        owner=owner,
    )


class TestPrivacyAndGuards(unittest.TestCase):
    def _run(self, coro_fn, **cfg_kw):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                app = server.create_app(_make_cfg(td, **cfg_kw))
                srv = TestServer(app)
                async with TestClient(srv) as a, TestClient(srv) as b:
                    await a.get("/api/status")
                    await b.get("/api/status")
                    await coro_fn(app, a, b)

        asyncio.run(run())

    def test_lists_are_scoped_to_device(self):
        async def body(app, a, b):
            oa, ob = _owner_of(a), _owner_of(b)
            self.assertNotEqual(oa, ob)
            at_store = app[server.AUTOTALK_KEY].store
            mem_store = app[server.MEMORY_KEY].store
            at_store.put(_msg("msgA", oa))
            at_store.put(_msg("msgB", ob))
            mem_store.put_memory(_mem("memA", oa))
            mem_store.add_reminder(CareReminder(reminder_id="remA", memory_id="memA", text="Dolo 650", category="health", owner=oa))

            ja = await (await a.get("/api/autotalk")).json()
            jb = await (await b.get("/api/autotalk")).json()
            self.assertEqual([m["msg_id"] for m in ja["messages"]], ["msgA"])
            self.assertEqual([m["msg_id"] for m in jb["messages"]], ["msgB"])
            self.assertNotIn("owner", ja["messages"][0])

            ma = await (await a.get("/api/memories")).json()
            mb = await (await b.get("/api/memories")).json()
            self.assertEqual([m["memory_id"] for m in ma["memories"]], ["memA"])
            self.assertEqual(len(ma["reminders"]), 1)
            self.assertEqual(mb["memories"], [])
            self.assertEqual(mb["reminders"], [])
            self.assertNotIn("owner", ma["memories"][0])
            self.assertNotIn("owner", ma["reminders"][0])

            # Share links still work by unguessable id from any device.
            self.assertEqual((await b.get("/api/autotalk/msgA")).status, 200)
            self.assertEqual((await b.get("/api/memories/memA")).status, 200)

            # Only the owning device can tick a reminder.
            self.assertEqual((await b.post("/api/reminders/remA/toggle")).status, 404)
            self.assertEqual((await a.post("/api/reminders/remA/toggle")).status, 200)

        self._run(body)

    def test_oversized_autotalk_rejected_before_any_api_call(self):
        async def body(app, a, _b):
            r = await a.post("/api/autotalk", json={"text": "x" * (MAX_TEXT_CHARS + 1)})
            self.assertEqual(r.status, 400)
            self.assertIn("too long", (await r.json())["error"])
            r = await a.post("/api/autotalk", json={"audio_b64": "A" * 3_000_000})
            self.assertEqual(r.status, 400)
            self.assertEqual(app[server.LIMITER_KEY].status()["calls_today"], 0)

        self._run(body)

    def test_paid_endpoints_respect_daily_cap(self):
        async def body(app, a, _b):
            app[server.AUTOTALK_KEY].store.put(_msg("m1", _owner_of(a)))
            for method, path, payload in (
                ("post", "/api/autotalk", {"text": "hello"}),
                ("post", "/api/autotalk/m1/reply", {"text": "ok"}),
                ("post", "/api/memories", {"transcript": []}),
                ("post", "/api/demo/run", None),
            ):
                r = await getattr(a, method)(path, json=payload)
                self.assertEqual(r.status, 429, path)

        self._run(body, max_daily=0)

    def test_reply_only_once(self):
        async def body(app, a, _b):
            m = _msg("m2", _owner_of(a))
            m.status = "replied"
            app[server.AUTOTALK_KEY].store.put(m)
            r = await a.post("/api/autotalk/m2/reply", json={"text": "again"})
            self.assertEqual(r.status, 400)

        self._run(body)


if __name__ == "__main__":
    unittest.main()
