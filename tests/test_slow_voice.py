"""Tests for M41: listener-controlled slower, clearer voice (pace=0.85 + larger captions)."""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, room, sarvam_client  # noqa: E402


class TestPersistentTTSPace(unittest.IsolatedAsyncioTestCase):
    async def test_pace_clamping_and_config_payload(self) -> None:
        cfg = config.Settings(**{**config.Settings.from_env().__dict__, "sarvam_api_key": "test-key"})
        s_lo = sarvam_client.PersistentTTSStream(cfg, "kn-IN", pace=0.1)
        s_hi = sarvam_client.PersistentTTSStream(cfg, "kn-IN", pace=5.0)
        self.assertEqual(s_lo.pace, 0.5)
        self.assertEqual(s_hi.pace, 2.0)

        for pace_in, expect_key in ((1.0, False), (0.85, True)):
            sent_payloads = []
            fake_ws = MagicMock()
            fake_ws.state = MagicMock(name="OPEN")
            fake_ws.state.name = "OPEN"

            async def _send(raw):
                sent_payloads.append(json.loads(raw))

            fake_ws.send = _send
            s = sarvam_client.PersistentTTSStream(cfg, "kn-IN", speaker="chaitra_kn_conversation", pace=pace_in)
            with patch("calls_translator.sarvam_client.websockets.connect", new=AsyncMock(return_value=fake_ws)):
                await s.connect()
                await s.close()
            cfg_msg = sent_payloads[0]
            self.assertEqual(cfg_msg["type"], "config")
            if expect_key:
                self.assertEqual(cfg_msg["data"]["pace"], 0.85)
            else:
                self.assertNotIn("pace", cfg_msg["data"])


class TestSlowVoicePerListenerRouting(unittest.IsolatedAsyncioTestCase):
    async def test_slow_stream_isolated_per_listener_keeping_normal_warm(self) -> None:
        cfg = config.Settings(**{**config.Settings.from_env().__dict__, "sarvam_api_key": "test-key"})
        call = room.CallRoom(
            "rm_slow", "en-IN", "kn-IN", cfg, MagicMock(), caller_voice="male", callee_voice="female"
        )
        created = []

        class FakeTTS:
            def __init__(self, _settings, lang_code, *, speaker=None, model=None, pace=1.0):
                self.lang_code = lang_code
                self.speaker = speaker
                self.model = model
                self.pace = pace
                created.append((lang_code, speaker, pace))

            async def connect(self):
                return None

            async def close(self):
                return None

        with patch("calls_translator.room.PersistentTTSStream", FakeTTS):
            # Normal stream warmed for callee
            s_norm_1 = await call.ensure_tts("kn-IN", "caller", listener_role="callee")
            self.assertEqual(s_norm_1.pace, 1.0)
            self.assertIn("kn-IN|male", call.tts_streams)

            # Callee enables slow_voice -> separate |pace:0.90 stream opened; normal stays warm
            call.slow_voice.add("callee")
            s_slow = await call.ensure_tts("kn-IN", "caller", listener_role="callee")
            self.assertEqual(s_slow.pace, 0.90)
            self.assertIsNot(s_slow, s_norm_1)
            self.assertIn("kn-IN|male", call.tts_streams)
            self.assertIn("kn-IN|male|pace:0.90", call.tts_streams)

            # Caller (slow_voice OFF) still receives normal warm stream
            s_caller_recv = await call.ensure_tts("kn-IN", "caller", listener_role="caller")
            self.assertIs(s_caller_recv, s_norm_1)

            # Callee disables slow_voice -> immediately reuses warm normal stream
            call.slow_voice.discard("callee")
            s_norm_2 = await call.ensure_tts("kn-IN", "caller", listener_role="callee")
            self.assertIs(s_norm_2, s_norm_1)

        self.assertEqual(len(created), 2)


class TestSlowVoiceUI(unittest.TestCase):
    def test_call_html_css_and_js_have_48px_toggle_and_larger_caption_style(self) -> None:
        call_html = (APP_DIR / "web" / "call.html").read_text(encoding="utf-8")
        style_css = (APP_DIR / "web" / "style.css").read_text(encoding="utf-8")
        app_js = (APP_DIR / "web" / "app.js").read_text(encoding="utf-8")

        self.assertIn('id="slowVoiceToggle"', call_html)
        self.assertIn("Slower, clearer voice", call_html)
        self.assertIsNone(re.search(r"\bon[a-z]+\s*=", call_html, flags=re.IGNORECASE))
        self.assertIn(".slow-voice-toggle", style_css)
        self.assertIn("body.slow-voice .bubble-primary", style_css)
        self.assertIn("ct_slow_voice", app_js)
        self.assertIn("slow_voice", app_js)
        self.assertIn("aria-pressed", app_js)
        self.assertIn("Slower voice uses a standard voice, not their own.", call_html)
        self.assertIn("slowVoiceCloneNote", app_js)
        self.assertIn("peerOwnVoiceActive", app_js)


if __name__ == "__main__":
    unittest.main()
