"""Zero-credit unit tests for M16 PreRollBuffer and echo-correlation suppression.

Run from workspace root:
    python3 -m unittest app/tests/test_preroll.py -v
"""

from __future__ import annotations

from array import array
import math
from pathlib import Path
import sys
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import pipeline  # noqa: E402


def _sine_frame(freq_hz: float, amp: int = 4000, samples: int = 320, rate: int = 16000) -> bytes:
    arr = array("h", (int(amp * math.sin(2 * math.pi * freq_hz * i / rate)) for i in range(samples)))
    return arr.tobytes()


def _silence_frame(samples: int = 320) -> bytes:
    return b"\x00\x00" * samples


class TestPreRollAndEchoSuppression(unittest.TestCase):
    def test_echo_gate_hangover_detection(self):
        gate = pipeline.EchoGate(hangover_ms=250)
        gate.trigger_playback(1.0, now=10.0)
        self.assertFalse(gate.is_in_hangover(now=10.5))   # during playback
        self.assertTrue(gate.is_in_hangover(now=11.1))    # inside 250ms hangover
        self.assertFalse(gate.is_in_hangover(now=11.3))   # past hangover
        gate.clear_playback_gate()
        self.assertFalse(gate.is_in_hangover(now=11.1))

    def test_preroll_flushes_real_speech_in_hangover_with_lead_in(self):
        buf = pipeline.PreRollBuffer(max_ms=600, frame_ms=20, speech_rms=500.0, min_hangover_speech_frames=2)
        tts_ref = _sine_frame(300.0, amp=4000)
        user_voice = _sine_frame(530.0, amp=4000)  # uncorrelated with 300 Hz TTS
        buf.record_played_tts(tts_ref)

        # Silence frame followed by 2 speech frames inside hangover
        self.assertFalse(buf.push_gated_frame(_silence_frame(), in_hangover=True))
        self.assertFalse(buf.push_gated_frame(user_voice, in_hangover=True))
        self.assertTrue(buf.push_gated_frame(user_voice, in_hangover=True))

        flushed = buf.drain_for_flush()
        # Includes 1 silence lead-in frame + 2 speech frames = 60ms
        self.assertEqual(len(flushed), 3)
        snap = buf.snapshot()
        self.assertEqual(snap["gated_ms"], 60)
        self.assertEqual(snap["flushed_preroll_ms"], 60)
        self.assertEqual(snap["echo_suppressed_frames"], 0)
        self.assertEqual(snap["buffered_frames"], 0)

    def test_preroll_never_flushes_tts_echo(self):
        buf = pipeline.PreRollBuffer(max_ms=600, frame_ms=20, speech_rms=500.0, echo_corr_threshold=0.55)
        tts_ref = _sine_frame(440.0, amp=5000)
        # Attenuated speakerphone bleed (0.4x gain, identical phase/frequency)
        echo_bleed = _sine_frame(440.0, amp=2000)
        buf.record_played_tts(tts_ref)

        self.assertFalse(buf.push_gated_frame(echo_bleed, in_hangover=True))
        self.assertFalse(buf.push_gated_frame(echo_bleed, in_hangover=True))
        self.assertFalse(buf.has_speech())
        self.assertEqual(buf.drain_for_flush(), [])
        snap = buf.snapshot()
        self.assertEqual(snap["echo_suppressed_frames"], 2)
        self.assertEqual(snap["flushed_preroll_ms"], 0)

    def test_preroll_caps_at_600ms_and_clears_on_mute(self):
        buf = pipeline.PreRollBuffer(max_ms=600, frame_ms=20, speech_rms=500.0)
        voice = _sine_frame(610.0, amp=3500)
        for _ in range(10):
            buf.push_gated_frame(voice, in_hangover=False)
        self.assertEqual(buf.snapshot()["buffered_frames"], 0)  # never buffer during active playback
        for _ in range(35):
            buf.push_gated_frame(voice, in_hangover=True)
        self.assertEqual(buf.snapshot()["buffered_frames"], 30)  # 600ms / 20ms
        self.assertEqual(buf.snapshot()["gated_ms"], 900)
        buf.clear()
        self.assertEqual(buf.snapshot()["buffered_frames"], 0)
        self.assertFalse(buf.has_speech())


if __name__ == "__main__":
    unittest.main()
