"""M97 (zero API): Mocked tests for uncovered paths in calls_translator/autotalk.py."""

from __future__ import annotations

import asyncio
import base64
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import autotalk, config, server  # noqa: E402


def _cfg(td: str) -> config.Settings:
    return config.Settings(
        sarvam_api_key="test-key",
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
        max_calls_per_ip_day=10,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
    )


class TestAutoTalkBranches(unittest.TestCase):
    def test_store_corrupt_load_invalid_kind_and_owner_isolation(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _cfg(td)
            store = autotalk.AutoTalkStore(Path(td) / "autotalk")
            store.meta_path.write_text("{broken json", encoding="utf-8")
            autotalk.AutoTalkStore(Path(td) / "autotalk")  # must not raise on corrupt JSON

            store.meta_path.write_text('[{"unexpected_only": 1}]', encoding="utf-8")
            autotalk.AutoTalkStore(Path(td) / "autotalk")  # must skip TypeError rows

            with self.assertRaises(ValueError):
                store.audio_path("id1", "bad_kind")

            m1 = autotalk.AutoTalkMessage(
                msg_id="id_owner_a_123456",
                owner="owner-a",
                lang_a="en-IN",
                lang_b="kn-IN",
                status="pending_reply",
                created_at=10.0,
                caller_text="hi",
                outgoing_text="ನಮಸ್ಕಾರ",
            )
            m2 = autotalk.AutoTalkMessage(
                msg_id="id_owner_b_123456",
                owner="owner-b",
                lang_a="en-IN",
                lang_b="hi-IN",
                status="pending_reply",
                created_at=20.0,
                caller_text="hello",
                outgoing_text="नमस्ते",
            )
            store.put(m1)
            store.put(m2)
            store.save_audio(m1.msg_id, "outgoing", b"RIFF" + b"\x00" * 44)

            self.assertEqual([m.msg_id for m in store.list_all(owner="owner-a")], [m1.msg_id])
            self.assertFalse(store.delete(m1.msg_id, owner="owner-b"))
            self.assertIsNotNone(store.get(m1.msg_id))
            self.assertTrue(store.delete(m1.msg_id, owner="owner-a"))
            self.assertIsNone(store.read_audio(m1.msg_id, "outgoing"))

    def test_96bit_id_and_tts_fallback_and_close(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                store = autotalk.AutoTalkStore(Path(td) / "autotalk")
                llm = MagicMock()
                llm.translate = AsyncMock(return_value=("ನಮಸ್ಕಾರ", 12.0, []))

                premium = MagicMock()
                premium.synthesize_wav = AsyncMock(return_value=None)
                premium.close = AsyncMock()

                fake_tts = MagicMock()
                fake_tts.close = AsyncMock()

                async def fake_stream(_text, on_chunk, note=""):
                    await on_chunk(b"\x11\x22" * 16, 10.0)
                    return 32, 10.0

                fake_tts.stream_text = AsyncMock(side_effect=fake_stream)

                svc = autotalk.AutoTalkService(cfg, store, llm, premium_tts=None)
                svc.premium_tts = premium  # _owns_premium_tts remains True

                with patch("calls_translator.autotalk.PersistentTTSStream", return_value=fake_tts):
                    msg = await svc.create_message(
                        lang_a="en-IN", lang_b="kn-IN", text="Hello", owner="owner-1"
                    )
                await svc.close()

                self.assertGreaterEqual(len(msg.msg_id), 16)
                self.assertEqual(len(base64.urlsafe_b64decode(msg.msg_id + "==")), 12)
                self.assertTrue(store.read_audio(msg.msg_id, "outgoing").startswith(b"RIFF"))
                fake_tts.close.assert_awaited_once()
                premium.close.assert_awaited_once()

        asyncio.run(run())

    def test_tts_failure_still_closes_stream(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                store = autotalk.AutoTalkStore(Path(td) / "autotalk")
                llm = MagicMock()
                premium = MagicMock()
                premium.synthesize_wav = AsyncMock(return_value=None)

                fake_tts = MagicMock()
                fake_tts.stream_text = AsyncMock(side_effect=RuntimeError("tts ws failed"))
                fake_tts.close = AsyncMock()

                svc = autotalk.AutoTalkService(cfg, store, llm, premium_tts=premium)
                with patch("calls_translator.autotalk.PersistentTTSStream", return_value=fake_tts):
                    with self.assertRaises(RuntimeError):
                        await svc._synthesize_wav("hello", "kn-IN", note="test")

                fake_tts.close.assert_awaited_once()

        asyncio.run(run())

    def test_audio_stt_create_and_direct_reply_and_validation_errors(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                store = autotalk.AutoTalkStore(Path(td) / "autotalk")
                llm = MagicMock()
                llm.translate = AsyncMock(return_value=("ಊಟ ಆಯ್ತಾ?", 10.0, []))
                premium = MagicMock()
                premium.synthesize_wav = AsyncMock(return_value=b"RIFF" + b"\x00" * 44)

                def make_stt(events_list):
                    stt = MagicMock()
                    stt.connect = AsyncMock()
                    stt.send_audio = AsyncMock()
                    stt.finish = AsyncMock()
                    stt.flush_usage = MagicMock()
                    stt.close = AsyncMock()

                    async def ev_gen():
                        for item in events_list:
                            yield item

                    stt.events = ev_gen
                    return stt

                stt_in = make_stt([
                    {"event": "transcript.final", "text": "Did you eat?"},
                    {"event": "session.end"},
                ])
                stt_reply = make_stt([
                    {"event": "transcript.final", "text": "Yes, I ate."},
                    {"event": "session.end"},
                ])

                svc = autotalk.AutoTalkService(cfg, store, llm, premium_tts=premium)
                audio_b64 = base64.b64encode(b"\x01\x02" * 400).decode("ascii")

                with patch("calls_translator.autotalk.PersistentSTTStream", side_effect=[stt_in, stt_reply]):
                    msg = await svc.create_message(
                        lang_a="en-IN", lang_b="kn-IN", audio_b64=audio_b64, owner="owner-1"
                    )
                    replied = await svc.submit_reply(msg.msg_id, audio_b64=audio_b64)

                self.assertEqual(msg.caller_text, "Did you eat?")
                self.assertEqual(replied.reply_text, "Yes, I ate.")
                self.assertEqual(replied.callee_text, "(voice message)")

                with self.assertRaises(ValueError):
                    await svc.create_message(lang_a="en-IN", lang_b="kn-IN", text="", audio_b64="")
                with self.assertRaises(KeyError):
                    await svc.submit_reply("missing_id", text="hello")
                with self.assertRaises(ValueError):
                    # Re-create a pending message to test empty reply validation
                    pending = await svc.create_message(lang_a="en-IN", lang_b="kn-IN", text="Hi", owner="o")
                    await svc.submit_reply(pending.msg_id, text="", audio_b64="")

        asyncio.run(run())

    def test_http_missing_and_owner_only_delete_404(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                app = server.create_app(cfg)
                svc = app[server.AUTOTALK_KEY]
                msg = autotalk.AutoTalkMessage(
                    msg_id="tok96bit_1234567",
                    owner="owner-a-1234",
                    lang_a="en-IN",
                    lang_b="kn-IN",
                    status="pending_reply",
                    created_at=10.0,
                    caller_text="hi",
                    outgoing_text="ನಮಸ್ಕಾರ",
                    outgoing_audio_ready=True,
                )
                svc.store.put(msg)
                svc.store.save_audio(msg.msg_id, "outgoing", b"RIFF" + b"\x00" * 44)

                async with TestClient(TestServer(app)) as client:
                    r_miss = await client.get("/api/autotalk/does_not_exist_123")
                    self.assertEqual(r_miss.status, 404)

                    r_miss_audio = await client.get("/api/autotalk/does_not_exist_123/audio/outgoing")
                    self.assertEqual(r_miss_audio.status, 404)

                    # Different owner cannot list or delete
                    r_other_del = await client.delete(
                        f"/api/autotalk/{msg.msg_id}", cookies={"ct_owner": "owner-b-1234"}
                    )
                    self.assertEqual(r_other_del.status, 404)

                    r_other_list = await client.get("/api/autotalk", cookies={"ct_owner": "owner-b-1234"})
                    self.assertEqual((await r_other_list.json())["messages"], [])

                    # Real owner can list and delete
                    r_own_list = await client.get("/api/autotalk", cookies={"ct_owner": "owner-a-1234"})
                    self.assertEqual(len((await r_own_list.json())["messages"]), 1)

                    r_own_del = await client.delete(
                        f"/api/autotalk/{msg.msg_id}", cookies={"ct_owner": "owner-a-1234"}
                    )
                    self.assertEqual(r_own_del.status, 200)

                    r_after = await client.get(f"/api/autotalk/{msg.msg_id}")
                    self.assertEqual(r_after.status, 404)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
