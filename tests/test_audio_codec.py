"""Unit tests for pure-Python G.711 mu-law and PCM16 resampling (M53)."""

from __future__ import annotations

import importlib
import math
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator.audio_codec import lin2ulaw, resample_pcm16, ulaw2lin  # noqa: E402


class TestAudioCodec(unittest.TestCase):
    def test_known_mulaw_vectors(self):
        # Standard ITU-T G.711 mu-law endpoints and zero encodings
        self.assertEqual(struct.unpack("<h", ulaw2lin(b"\xff"))[0], 0)
        self.assertEqual(struct.unpack("<h", ulaw2lin(b"\x7f"))[0], 0)
        self.assertEqual(struct.unpack("<h", ulaw2lin(b"\x00"))[0], -32124)
        self.assertEqual(struct.unpack("<h", ulaw2lin(b"\x80"))[0], 32124)

        self.assertEqual(lin2ulaw(struct.pack("<h", 0)), b"\xff")
        self.assertEqual(lin2ulaw(struct.pack("<h", 32767)), b"\x80")
        self.assertEqual(lin2ulaw(struct.pack("<h", -32768)), b"\x00")

    def test_empty_and_odd_byte_inputs(self):
        self.assertEqual(ulaw2lin(b""), b"")
        self.assertEqual(lin2ulaw(b""), b"")
        self.assertEqual(lin2ulaw(b"\x00"), b"")
        self.assertEqual(resample_pcm16(b"", 8000, 16000), b"")
        self.assertEqual(resample_pcm16(b"\x01", 8000, 16000), b"")

    def test_roundtrip_sine_wave(self):
        samples = [int(12000 * math.sin(2.0 * math.pi * 440.0 * i / 8000.0)) for i in range(160)]
        pcm = struct.pack(f"<{len(samples)}h", *samples)
        enc = lin2ulaw(pcm)
        self.assertEqual(len(enc), 160)
        dec = struct.unpack(f"<{len(samples)}h", ulaw2lin(enc))
        max_err = max(abs(a - b) for a, b in zip(samples, dec))
        self.assertLess(max_err, 512)

    def test_resample_8k_16k_and_noop(self):
        samples8 = [1000 * i for i in range(10)]
        pcm8 = struct.pack("<10h", *samples8)
        self.assertEqual(resample_pcm16(pcm8, 8000, 8000), pcm8)

        pcm16 = resample_pcm16(pcm8, 8000, 16000)
        self.assertEqual(len(pcm16), len(pcm8) * 2)
        up = struct.unpack("<20h", pcm16)
        self.assertEqual(up[0], 0)
        self.assertEqual(up[1], 500)
        self.assertEqual(up[2], 1000)

        down_pcm = resample_pcm16(pcm16, 16000, 8000)
        self.assertEqual(len(down_pcm), len(pcm8))

    def test_matches_audioop_when_available(self):
        try:
            import audioop  # type: ignore
        except ImportError:
            self.skipTest("audioop removed on Python 3.13+")

        # Exact match on all 256 mu-law codewords
        all_ulaw = bytes(range(256))
        self.assertEqual(ulaw2lin(all_ulaw), audioop.ulaw2lin(all_ulaw, 2))

        # Representative PCM16 samples decode back close to audioop's mu-law
        test_vals = [-32768, -20000, -4096, -512, -64, 0, 64, 512, 4096, 20000, 32767]
        pcm = struct.pack(f"<{len(test_vals)}h", *test_vals)
        got = ulaw2lin(lin2ulaw(pcm))
        ref = audioop.ulaw2lin(audioop.lin2ulaw(pcm, 2), 2)
        got_s = struct.unpack(f"<{len(test_vals)}h", got)
        ref_s = struct.unpack(f"<{len(test_vals)}h", ref)
        for g, r in zip(got_s, ref_s):
            self.assertLessEqual(abs(g - r), 64)

    def test_imports_without_audioop_python313_sim(self):
        with patch.dict(sys.modules, {"audioop": None, "audioop_lts": None}):
            tb = importlib.import_module("calls_translator.twilio_bridge")
            importlib.reload(tb)
            srv = importlib.import_module("calls_translator.server")
            importlib.reload(srv)
            self.assertEqual(len(tb.pcm16k_to_mulaw8k(b"\x00\x00" * 320)), 160)


if __name__ == "__main__":
    unittest.main()
