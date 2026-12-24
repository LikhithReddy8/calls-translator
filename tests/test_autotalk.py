"""Zero-credit unit tests for M3 Auto-Talk store, WAV wrapping, and API routes.

Run from workspace root:
    python3 -m unittest app/tests/test_autotalk.py -v
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
import wave
import io

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import autotalk, config, server  # noqa: E402


class TestAutoTalk(unittest.TestCase):
    def test_wrap_pcm16_wav_valid_header(self):
        pcm = b"\x00\x00" * 1600
        wav = autotalk.wrap_pcm16_wav(pcm, sample_rate=16000)
        self.assertEqual(wav[:4], b"RIFF")
        with wave.open(io.BytesIO(wav), "rb") as wf:
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getframerate(), 16000)
            self.assertEqual(wf.getnframes(), 1600)

    def test_store_persistence_and_audio_cache(self):
        with tempfile.TemporaryDirectory() as td:
            st = autotalk.AutoTalkStore(Path(td))
            msg = autotalk.AutoTalkMessage(
                msg_id="m1",
                lang_a="en-IN",
                lang_b="kn-IN",
                status="pending_reply",
                created_at=100.0,
                caller_text="Hello",
                outgoing_text="ನಮಸ್ಕಾರ",
                outgoing_audio_ready=True,
            )
            st.put(msg)
            wav = autotalk.wrap_pcm16_wav(b"\x01\x00" * 320)
            st.save_audio("m1", "outgoing", wav)

            # Reload from disk
            st2 = autotalk.AutoTalkStore(Path(td))
            loaded = st2.get("m1")
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.outgoing_text, "ನಮಸ್ಕಾರ")
            self.assertEqual(st2.read_audio("m1", "outgoing"), wav)

    def test_autotalk_http_routes_mocked_service(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = config.Settings(
                    sarvam_api_key="fake_key_never_leak",
                    host="127.0.0.1",
                    port=0,
                    vad_silence_ms=280,
                    echo_hangover_ms=250,
                    speculative_min_stable=2,
                    enable_speculative=True,
                    enable_clause_tts=True,
                    translator_engine="llm_stream",
                    utterance_merge_ms=600,
                    max_call_seconds=180,
                    max_daily_calls=10,
                    max_calls_per_ip_day=10,
                    demo_disabled=False,
                    usage_path=Path(td) / "usage.jsonl",
                    cache_dir=Path(td) / "cache",
                )
                app = server.create_app(cfg)
                svc = app[server.AUTOTALK_KEY]
                wav_out = autotalk.wrap_pcm16_wav(b"\x00\x00" * 640)
                wav_rep = autotalk.wrap_pcm16_wav(b"\x02\x00" * 640)

                async def fake_tr(text, src, tgt, **_kw):
                    return ("ನಮಸ್ಕಾರ", 10.0, []) if tgt == "kn-IN" else ("Hello back", 10.0, [])

                async def fake_tts(text, lang, *, note):
                    return wav_out if lang == "kn-IN" else wav_rep

                svc.llm_translator.translate = fake_tr
                svc._synthesize_wav = fake_tts

                async with TestClient(TestServer(app)) as client:
                    r_page = await client.get("/autotalk")
                    self.assertEqual(r_page.status, 200)
                    self.assertNotIn("fake_key_never_leak", await r_page.text())

                    r_create = await client.post(
                        "/api/autotalk",
                        json={"lang_a": "en-IN", "lang_b": "kn-IN", "text": "Hello"},
                    )
                    self.assertEqual(r_create.status, 201)
                    created = await r_create.json()
                    mid = created["msg_id"]
                    self.assertEqual(created["status"], "pending_reply")
                    self.assertEqual(created["outgoing_text"], "ನಮಸ್ಕಾರ")

                    r_audio = await client.get(f"/api/autotalk/{mid}/audio/outgoing")
                    self.assertEqual(r_audio.status, 200)
                    self.assertEqual(await r_audio.read(), wav_out)

                    r_rep = await client.post(f"/api/autotalk/{mid}/reply", json={"text": "ಹಲೋ"})
                    self.assertEqual(r_rep.status, 200)
                    replied = await r_rep.json()
                    self.assertEqual(replied["status"], "replied")
                    self.assertEqual(replied["reply_text"], "Hello back")

                    r_raudio = await client.get(f"/api/autotalk/{mid}/audio/reply")
                    self.assertEqual(r_raudio.status, 200)
                    self.assertEqual(await r_raudio.read(), wav_rep)

                    r_404 = await client.get("/api/autotalk/nope")
                    self.assertEqual(r_404.status, 404)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
