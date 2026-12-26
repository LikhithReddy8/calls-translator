"""M227 (zero API): Tests for BARGEIN_DURING_PLAYBACK (default OFF unchanged; ON flushes pre-roll & blocks echo)."""

from __future__ import annotations

import asyncio
import dataclasses
import math
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import wave

APP_DIR = Path(__file__).resolve().parent.parent
for _p in (APP_DIR, APP_DIR / "tests", APP_DIR / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from calls_translator import room  # noqa: E402
from calls_translator.pipeline import JudgeLimiter, PreRollBuffer  # noqa: E402
from repro_bargein_m223 import CLIP_PATH, FRAME_BYTES, run_sim  # noqa: E402
from test_judge_limits import _make_cfg  # noqa: E402


def _tone_frame(freq_hz: float = 440.0, amp: int = 4000, phase: float = 0.0) -> bytes:
    samples = [
        int(amp * math.sin(2.0 * math.pi * freq_hz * (i / 16000.0) + phase))
        for i in range(320)
    ]
    return struct.pack("<320h", *samples)


class _FakeSTT:
    def __init__(self) -> None:
        self.sent: list[bytes] = []

    async def connect(self) -> None:
        return None

    async def send_audio(self, pcm: bytes) -> None:
        self.sent.append(pcm)


class TestM227BargeInDuringPlayback(unittest.TestCase):
    def test_off_path_is_default_and_drops_overlap_while_on_keeps_kannada_clip(self) -> None:
        with wave.open(str(CLIP_PATH), "rb") as wf:
            pcm = wf.readframes(wf.getnframes())

        off = run_sim(pcm, 2000, bargein_on=False)
        on = run_sim(pcm, 2000, bargein_on=True)

        self.assertEqual(off["frames_forwarded_total"], 30)
        self.assertEqual(off["first_frame_forwarded_ms"], 2000)

        self.assertEqual(on["frames_forwarded_total"], 129)
        self.assertEqual(on["first_frame_forwarded_ms"], 20)
        self.assertEqual(on["frames_flushed_preroll"], 22)

    def test_echo_correlated_frames_never_trigger_when_on(self) -> None:
        tts_frame = _tone_frame(380.0, amp=5000)
        preroll = PreRollBuffer(max_ms=2000, frame_ms=20, speech_rms=500.0)
        preroll.record_played_tts(tts_frame)

        # Feed 40 echo-correlated frames (800 ms) during playback
        for _ in range(40):
            flush = preroll.push_gated_frame(tts_frame, in_hangover=False, allow_during_playback=True)
            self.assertFalse(flush)

        self.assertEqual(preroll.echo_suppressed_frames, 40)
        self.assertEqual(preroll.recent_speech_ms(), 0)
        self.assertFalse(preroll.has_speech())

    def test_room_bargein_during_playback_flushes_ordered_preroll_to_fake_stt(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg_on = dataclasses.replace(_make_cfg(td), bargein_during_playback=True, enable_noise_filter=False)
                self.assertFalse(_make_cfg(td).bargein_during_playback)

                mgr = room.RoomManager(cfg_on, None, JudgeLimiter())  # type: ignore[arg-type]
                rm = mgr.create_room("en-IN", "kn-IN")
                gate = rm.echo_gates["callee"]
                preroll = rm.preroll_buffers["callee"]
                guard = rm.barge_in_guards["callee"]

                # Pretend peer TTS started 500 ms ago (past 300 ms grace) and plays for 2000 ms
                now_start = 1000.0
                gate.trigger_playback(2.0, now=now_start)
                guard.on_tts_start(now=now_start - 0.5)

                barge_ins = 0
                fake_stt = _FakeSTT()
                # Distinct tagged frames so we can verify exact order after flush
                speech_frames = [_tone_frame(300.0 + idx * 5.0, amp=5000) for idx in range(25)]

                for idx, frame in enumerate(speech_frames):
                    now = now_start + idx * 0.020
                    if not gate.allow(now=now):
                        in_hangover = gate.is_in_hangover(now=now)
                        allow_pb = cfg_on.bargein_during_playback and not in_hangover
                        flush_early = preroll.push_gated_frame(
                            frame,
                            in_hangover=in_hangover,
                            allow_during_playback=allow_pb,
                        )
                        if allow_pb:
                            if preroll.recent_speech_ms() >= cfg_on.frame_ms:
                                guard.on_speech_start(now=now)
                            else:
                                guard.on_speech_end()
                            if guard.should_barge_in_on_audio(now=now):
                                barge_ins += 1
                                guard.on_tts_end()
                                gate.clear_playback_gate()
                                flush_early = True
                        if flush_early:
                            gate.clear_playback_gate()
                            for pf in preroll.drain_for_flush():
                                await fake_stt.send_audio(pf)
                        continue
                    await fake_stt.send_audio(frame)

                self.assertEqual(barge_ins, 1)
                self.assertEqual(fake_stt.sent, speech_frames)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
