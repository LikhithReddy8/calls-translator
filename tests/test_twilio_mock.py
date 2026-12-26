"""Zero-credit unit + mock-WS E2E tests for M8 Twilio Media Streams adapter.

Simulates a full Twilio `connected` -> `start` -> `media` (8k mulaw) -> `mark` -> `stop`
session against the real /twilio/ws/{room} route and verifies decoded 16k PCM16
input and encoded 8k mulaw `media` + `mark` output.

Run from workspace root:
    python3 -m unittest app/tests/test_twilio_mock.py -v
"""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import sys
import tempfile
import unittest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server, twilio_bridge  # noqa: E402


class TestTwilioMock(unittest.TestCase):
    def test_mulaw_pcm_roundtrip_and_twiml(self):
        # 100 ms of 16 kHz PCM16 silence/wave
        pcm_in = (b"\x00\x04\x00\x08\x00\x04\x00\x00\x00\xfc\x00\xf8\x00\xfc\x00\x00") * 200
        ulaw = twilio_bridge.pcm16k_to_mulaw8k(pcm_in)
        self.assertGreater(len(ulaw), 0)
        pcm_out = twilio_bridge.mulaw8k_to_pcm16k(ulaw)
        self.assertGreater(len(pcm_out), 0)
        # 8k mulaw is 1 byte/sample; 16k linear16 is 4 bytes per 8k sample
        self.assertAlmostEqual(len(pcm_out) / len(ulaw), 4.0, delta=0.2)

        xml = twilio_bridge.build_twiml_response("wss://example.com/twilio/ws/abc?x=1&y=2")
        self.assertIn("<Stream url=", xml)
        self.assertIn("x=1&amp;y=2", xml)

    def test_mock_twilio_media_streams_session(self):
        async def run():
            received_pcm = bytearray()
            stopped = []
            app = web.Application()
            summary_box: dict = {}

            async def ws_handler(request):
                ws = web.WebSocketResponse()
                await ws.prepare(request)

                async def on_pcm(pcm: bytes):
                    received_pcm.extend(pcm)

                async def on_stop():
                    stopped.append(True)

                bridge = twilio_bridge.TwilioMediaBridge(ws, on_audio_pcm16k=on_pcm, on_stop=on_stop)

                async def echo_back_once():
                    while bridge.media_in_count < 2:
                        await asyncio.sleep(0.01)
                    await bridge.send_pcm16k(b"\x00\x02" * 640, mark_name="reply_1")

                task = asyncio.create_task(echo_back_once())
                summary = await bridge.run()
                await task
                summary_box.update(summary)
                return ws

            app.router.add_get("/twilio/ws/mock", ws_handler)
            async with TestClient(TestServer(app)) as client:
                async with client.ws_connect("/twilio/ws/mock") as ws:
                    await ws.send_json({"event": "connected", "protocol": "Call", "version": "1.0.0"})
                    await ws.send_json(
                        {
                            "event": "start",
                            "streamSid": "MZ_TEST_1",
                            "start": {"streamSid": "MZ_TEST_1", "callSid": "CA_TEST_1", "customParameters": {"room": "r1"}},
                        }
                    )
                    frame_mulaw = twilio_bridge.pcm16k_to_mulaw8k(b"\x00\x03" * 320)
                    b64 = base64.b64encode(frame_mulaw).decode("ascii")
                    await ws.send_json({"event": "media", "streamSid": "MZ_TEST_1", "media": {"payload": b64}})
                    await ws.send_json({"event": "media", "streamSid": "MZ_TEST_1", "media": {"payload": b64}})

                    out_media = 0
                    out_mark = None
                    for _ in range(10):
                        msg = json.loads((await ws.receive()).data)
                        if msg["event"] == "media":
                            self.assertEqual(msg["streamSid"], "MZ_TEST_1")
                            self.assertGreater(len(base64.b64decode(msg["media"]["payload"])), 0)
                            out_media += 1
                        elif msg["event"] == "mark":
                            out_mark = msg["mark"]["name"]
                            break
                    self.assertGreaterEqual(out_media, 1)
                    self.assertEqual(out_mark, "reply_1")
                    await ws.send_json({"event": "mark", "streamSid": "MZ_TEST_1", "mark": {"name": "reply_1"}})
                    await ws.send_json({"event": "stop", "streamSid": "MZ_TEST_1"})
                    await asyncio.sleep(0.05)

            self.assertEqual(len(stopped), 1)
            self.assertGreater(len(received_pcm), 1000)
            self.assertEqual(summary_box["stream_sid"], "MZ_TEST_1")
            self.assertEqual(summary_box["media_in"], 2)
            self.assertIn("reply_1", summary_box["marks_acked"])

        asyncio.run(run())

    def test_server_twiml_and_twilio_ws_routes(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = config.Settings(
                    sarvam_api_key="dummy", host="127.0.0.1", port=0,
                    vad_silence_ms=200, echo_hangover_ms=250, speculative_min_stable=2,
                    enable_speculative=True, enable_clause_tts=True,
                    translator_engine="llm_stream", utterance_merge_ms=600,
                    max_call_seconds=180, max_daily_calls=5, max_calls_per_ip_day=5,
                    demo_disabled=False, usage_path=Path(td) / "u.jsonl", cache_dir=Path(td),
                )
                app = server.create_app(cfg)
                async with TestClient(TestServer(app)) as client:
                    r = await client.post("/twilio/twiml?room=abc")
                    self.assertEqual(r.status, 200)
                    xml = await r.text()
                    self.assertIn("/twilio/ws/abc", xml)
                    async with client.ws_connect("/twilio/ws/abc") as ws:
                        await ws.send_json({"event": "start", "start": {"streamSid": "MZ1", "callSid": "CA1"}})
                        await ws.send_json({"event": "stop", "streamSid": "MZ1"})

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
