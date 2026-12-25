"""Zero-API tests for M66: normalize rare Tamil-only Devanagari letters in hi/mr."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import WSMsgType

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config  # noqa: E402
from calls_translator.glossary import normalize_devanagari_rare  # noqa: E402
from calls_translator.room import CallRoom  # noqa: E402


class TestDevanagariRareNormalizer(unittest.TestCase):
    def test_pure_char_map_for_hi_and_mr(self):
        self.assertEqual(normalize_devanagari_rare("ईगोस्प्रिऩ् 75 मिलीग्राम", "hi-IN"), "ईगोस्प्रिन् 75 मिलीग्राम")
        self.assertEqual(normalize_devanagari_rare("ताऩ ऱो ऴो", "mr-IN"), "तान रो ळो")
        # Untouched for non-Devanagari target languages
        self.assertEqual(normalize_devanagari_rare("ईगोस्प्रिऩ्", "en-IN"), "ईगोस्प्रिऩ्")
        self.assertEqual(normalize_devanagari_rare("ईगोस्प्रिऩ्", "kn-IN"), "ईगोस्प्रिऩ्")

    def test_room_normalizes_both_tts_and_caption_for_hi_target(self):
        async def run():
            tts_inputs = []

            class _FakeSTT:
                def __init__(self, *_a, **_kw):
                    self._ws = object()

                async def connect(self):
                    return None

                async def send_audio(self, _pcm):
                    return None

                async def finish(self):
                    return None

                def flush_usage(self, **_kw):
                    return None

                async def close(self, **_kw):
                    return None

                async def events(self):
                    yield {"event": "transcript.final", "text": "ஈகோஸ்ப்ரின் 75 மில்லிகிராம் சாப்பிட்டீங்களா?", "speech_end_ts": 0.0}
                    await asyncio.sleep(0.15)

            class _FakeTTS:
                def __init__(self, *_a, **_kw):
                    self._ws = object()

                async def connect(self):
                    return None

                async def stream_text(self, text, on_chunk, **_kw):
                    tts_inputs.append(text)
                    await on_chunk(b"\x01\x02" * 160, 10.0)
                    return 10.0, 18.0

                async def close(self, **_kw):
                    return None

            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                 patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
                cfg = config.Settings(
                    sarvam_api_key="test",
                    host="127.0.0.1",
                    port=0,
                    vad_silence_ms=200,
                    echo_hangover_ms=250,
                    speculative_min_stable=2,
                    enable_speculative=True,
                    enable_clause_tts=True,
                    translator_engine="llm_stream",
                    utterance_merge_ms=10,
                    max_call_seconds=180,
                    max_daily_calls=20,
                    max_calls_per_ip_day=10,
                    demo_disabled=False,
                    usage_path=Path(td) / "usage.jsonl",
                    cache_dir=Path(td) / "caches",
                )
                fallback = MagicMock()
                llm = MagicMock()
                llm.warm_route = AsyncMock()

                async def fake_stream_clauses(_src, _sl, _tl, *, on_clause, **_kw):
                    await on_clause("कन्ना, ईगोस्प्रिऩ् 75 मिलीग्राम खा लिया?", 20.0)
                    return "कन्ना, ईगोस्प्रिऩ् 75 मिलीग्राम खा लिया?", 20.0, 25.0, []

                llm.stream_clauses = fake_stream_clauses
                room = CallRoom("r_m66", "ta-IN", "hi-IN", cfg, fallback, llm_translator=llm)

                callee_ws = MagicMock()
                callee_ws.closed = False
                callee_ws.send_json = AsyncMock()
                callee_ws.send_bytes = AsyncMock()
                room.sockets["callee"] = callee_ws

                class _FakeCallerWS:
                    def __init__(self):
                        self.closed = False
                        self._msgs = [MagicMock(type=WSMsgType.BINARY, data=b"\x00\x00" * 160)]

                    async def send_json(self, _p):
                        return None

                    async def send_bytes(self, _b):
                        return None

                    async def close(self):
                        self.closed = True

                    def __aiter__(self):
                        return self

                    async def __anext__(self):
                        if self._msgs:
                            return self._msgs.pop(0)
                        await asyncio.sleep(0.35)
                        raise StopAsyncIteration

                await room.handle_participant("caller", _FakeCallerWS())  # type: ignore[arg-type]

                self.assertEqual(tts_inputs, ["कन्ना, ईगोस्प्रिन् 75 मिलीग्राम खा लिया?"])
                captions = [c.args[0] for c in callee_ws.send_json.call_args_list if c.args[0].get("type") == "caption"]
                self.assertEqual(len(captions), 1)
                self.assertIn("ईगोस्प्रिन्", captions[0]["tgt_text"])
                self.assertNotIn("ऩ", captions[0]["tgt_text"])
                await room.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
