"""M204 (zero API): Owner isolation for memories/reminders/autotalk + static innerHTML XSS check."""

from __future__ import annotations

import asyncio
from pathlib import Path
import re
import sys
import tempfile
import time
import unittest

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = APP_DIR / "web"
for _p in (APP_DIR, APP_DIR / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from calls_translator import server  # noqa: E402
from calls_translator.autotalk import AutoTalkMessage  # noqa: E402
from calls_translator.memory import CallMemory, CareReminder  # noqa: E402
from test_judge_limits import _make_cfg  # noqa: E402


def _owner_of(client: TestClient) -> str:
    cookies = client.session.cookie_jar.filter_cookies(client.make_url("/"))
    return cookies[server.OWNER_COOKIE].value


class TestM204OwnerIsolationAndXSS(unittest.TestCase):
    def test_owner_isolation_across_memories_reminders_and_autotalk(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                app = server.create_app(_make_cfg(td))
                srv = TestServer(app)
                async with TestClient(srv) as a, TestClient(srv) as b:
                    await a.get("/api/status")
                    await b.get("/api/status")
                    oa, ob = _owner_of(a), _owner_of(b)
                    self.assertNotEqual(oa, ob)

                    mem_store = app[server.MEMORY_KEY].store
                    at_store = app[server.AUTOTALK_KEY].store

                    mem_store.put_memory(CallMemory(
                        memory_id="m204_mem_a",
                        room_id="r204",
                        date_ist="2026-12-26",
                        created_at=time.time(),
                        lang_a="en-IN",
                        lang_b="kn-IN",
                        source="call",
                        summary_a="Summary A",
                        summary_b="ಸಾರಾಂಶ A",
                        owner=oa,
                    ))
                    mem_store.add_reminder(CareReminder(
                        reminder_id="m204_rem_a",
                        memory_id="m204_mem_a",
                        text="Take BP tablet",
                        category="health",
                        owner=oa,
                    ))
                    at_store.put(AutoTalkMessage(
                        msg_id="m204_at_a",
                        lang_a="en-IN",
                        lang_b="kn-IN",
                        status="pending_reply",
                        created_at=time.time(),
                        caller_text="Hello",
                        outgoing_text="ನಮಸ್ಕಾರ",
                        owner=oa,
                    ))

                    # B must never see A's memories, reminders, or autotalk messages in lists
                    mb = await (await b.get("/api/memories")).json()
                    self.assertEqual(mb["memories"], [])
                    self.assertEqual(mb["reminders"], [])
                    ab = await (await b.get("/api/autotalk")).json()
                    self.assertEqual(ab["messages"], [])

                    # B cannot toggle A's reminder or delete A's memory/autotalk
                    self.assertEqual((await b.post("/api/reminders/m204_rem_a/toggle")).status, 404)
                    self.assertEqual((await b.delete("/api/memories/m204_mem_a")).status, 404)
                    self.assertEqual((await b.delete("/api/autotalk/m204_at_a")).status, 404)

                    # A still sees and can manage its own records
                    ma = await (await a.get("/api/memories")).json()
                    self.assertEqual([m["memory_id"] for m in ma["memories"]], ["m204_mem_a"])
                    self.assertEqual([r["reminder_id"] for r in ma["reminders"]], ["m204_rem_a"])
                    aa = await (await a.get("/api/autotalk")).json()
                    self.assertEqual([m["msg_id"] for m in aa["messages"]], ["m204_at_a"])

                    self.assertEqual((await a.delete("/api/memories/m204_mem_a")).status, 200)
                    self.assertEqual((await a.delete("/api/autotalk/m204_at_a")).status, 200)

        asyncio.run(run())

    def test_memory_and_try_never_assign_non_empty_innerhtml(self) -> None:
        for name in ("memory.html", "try.html"):
            txt = (WEB_DIR / name).read_text(encoding="utf-8")
            assignments = re.findall(r"\.innerHTML\s*=\s*([^\n;]+)", txt)
            for rhs in assignments:
                self.assertIn(
                    rhs.strip(),
                    ("''", '""'),
                    f"{name} assigns non-empty innerHTML: {rhs!r}",
                )


if __name__ == "__main__":
    unittest.main()
