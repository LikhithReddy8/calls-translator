"""Tests for owner-scoped DELETE /api/memories/{id} and DELETE /api/autotalk/{id} (M38)."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import autotalk, config, memory, server  # noqa: E402


class TestDeleteOwnData(unittest.IsolatedAsyncioTestCase):
    async def _make_app(self, tmp: Path):
        cfg = config.Settings(
            **{
                **config.Settings.from_env().__dict__,
                "sarvam_api_key": "",
                "cache_dir": tmp / "caches",
                "usage_path": tmp / "usage.jsonl",
            }
        )
        return server.create_app(cfg), cfg

    async def test_memory_delete_owner_only_and_removes_wav_and_reminders(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, cfg = await self._make_app(Path(td))
            mem_store = app[server.MEMORY_KEY].store
            owner_a = "ownerTokenAAAAAAA111"
            owner_b = "ownerTokenBBBBBBB222"
            mem = memory.CallMemory(
                memory_id="mem123",
                room_id="r1",
                date_ist="2026-12-25",
                created_at=1000.0,
                lang_a="en-IN",
                lang_b="kn-IN",
                source="call",
                summary_a="Good call",
                summary_b="ಒಳ್ಳೆಯ ಕರೆ",
                recap_audio_ready=True,
                owner=owner_a,
            )
            rem = memory.CareReminder(
                reminder_id="rem123",
                memory_id="mem123",
                text="BP check",
                category="health",
                owner=owner_a,
            )
            mem_store.put_memory(mem)
            mem_store.add_reminder(rem)
            wav_path = mem_store.save_recap("mem123", b"RIFFfakewav")
            self.assertTrue(wav_path.is_file())

            async with TestClient(TestServer(app)) as client:
                # Other device gets 404 and data stays intact
                r_other = await client.delete("/api/memories/mem123", cookies={server.OWNER_COOKIE: owner_b})
                self.assertEqual(r_other.status, 404)
                r_missing = await client.delete("/api/memories/does_not_exist", cookies={server.OWNER_COOKIE: owner_b})
                self.assertEqual(r_missing.status, 404)
                self.assertEqual(await r_other.text(), await r_missing.text())
                self.assertIsNotNone(mem_store.get_memory("mem123"))
                self.assertTrue(wav_path.is_file())

                # Owner deletes -> 200, memory + reminder + WAV removed
                r_ok = await client.delete("/api/memories/mem123", cookies={server.OWNER_COOKIE: owner_a})
                self.assertEqual(r_ok.status, 200)
                self.assertIsNone(mem_store.get_memory("mem123"))
                self.assertEqual(mem_store.list_reminders(owner=owner_a), [])
                self.assertFalse(wav_path.is_file())

                # Reloading from disk confirms JSON was persisted
                reloaded = memory.MemoryStore(cfg.cache_dir / "memories")
                self.assertIsNone(reloaded.get_memory("mem123"))
                self.assertEqual(reloaded.list_reminders(owner=owner_a), [])

                # Subsequent GET/DELETE return 404
                self.assertEqual((await client.get("/api/memories/mem123")).status, 404)
                self.assertEqual((await client.delete("/api/memories/mem123", cookies={server.OWNER_COOKIE: owner_a})).status, 404)

    async def test_autotalk_delete_owner_only_and_removes_both_wavs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, cfg = await self._make_app(Path(td))
            at_store = app[server.AUTOTALK_KEY].store
            owner_a = "ownerTokenCCCCCCC333"
            owner_b = "ownerTokenDDDDDDD444"
            msg = autotalk.AutoTalkMessage(
                msg_id="at123",
                lang_a="en-IN",
                lang_b="kn-IN",
                status="replied",
                created_at=1000.0,
                caller_text="Hello",
                outgoing_text="ನಮಸ್ಕಾರ",
                outgoing_audio_ready=True,
                callee_text="ಚೆನ್ನಾಗಿದೆ",
                reply_text="All good",
                reply_audio_ready=True,
                owner=owner_a,
            )
            at_store.put(msg)
            out_wav = at_store.save_audio("at123", "outgoing", b"RIFFout")
            rep_wav = at_store.save_audio("at123", "reply", b"RIFFrep")
            self.assertTrue(out_wav.is_file() and rep_wav.is_file())

            async with TestClient(TestServer(app)) as client:
                # Other device gets 404, files stay intact
                r_other = await client.delete("/api/autotalk/at123", cookies={server.OWNER_COOKIE: owner_b})
                self.assertEqual(r_other.status, 404)
                r_missing = await client.delete("/api/autotalk/nope", cookies={server.OWNER_COOKIE: owner_b})
                self.assertEqual(r_missing.status, 404)
                self.assertEqual(await r_other.text(), await r_missing.text())
                self.assertIsNotNone(at_store.get("at123"))
                self.assertTrue(out_wav.is_file() and rep_wav.is_file())

                # Owner deletes -> 200, message + both WAVs removed
                r_ok = await client.delete("/api/autotalk/at123", cookies={server.OWNER_COOKIE: owner_a})
                self.assertEqual(r_ok.status, 200)
                self.assertIsNone(at_store.get("at123"))
                self.assertFalse(out_wav.exists())
                self.assertFalse(rep_wav.exists())

                reloaded = autotalk.AutoTalkStore(cfg.cache_dir / "autotalk")
                self.assertIsNone(reloaded.get("at123"))

    async def test_delete_buttons_have_confirm_and_48px_tap_target(self) -> None:
        mem_html = (APP_DIR / "web" / "memory.html").read_text(encoding="utf-8")
        at_html = (APP_DIR / "web" / "autotalk.html").read_text(encoding="utf-8")
        for html_txt in (mem_html, at_html):
            self.assertIn("Delete", html_txt)
            self.assertIn("confirm(", html_txt)
            self.assertIn("48px", html_txt)
            self.assertIn("method: 'DELETE'", html_txt)


if __name__ == "__main__":
    unittest.main()
