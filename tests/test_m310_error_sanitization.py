"""M310 #1 (zero API): raw exception text must never reach the client."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config  # noqa: E402
from calls_translator.room import CallRoom  # noqa: E402


def _make_settings(td: str) -> config.Settings:
    return config.Settings(
        sarvam_api_key="dummy",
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
        max_calls_per_ip_day=20,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
    )


class _FakeSTT:
    def __init__(self, *_a, **_kw):
        pass

    async def connect(self):
        return None

    async def send_audio(self, _d: bytes):
        return None

    async def finish(self):
        return None

    async def close(self, note: str = ""):
        return None

    def flush_usage(self, note=""):
        return None

    async def events(self):
        if False:
            yield {}


class _FakeWS:
    closed = False

    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, p: dict) -> None:
        self.sent.append(p)

    async def send_bytes(self, _b: bytes) -> None:
        return None

    async def close(self, **_kw) -> None:
        self.closed = True

    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration


class TestM310ErrorSanitization(unittest.TestCase):
    def test_tts_warmup_exception_detail_not_sent_to_client(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td, patch("calls_translator.room.PersistentSTTStream", _FakeSTT):
                room = CallRoom("r_m310", "en-IN", "kn-IN", _make_settings(td), MagicMock())
                ws = _FakeWS()
                with patch.object(room, "ensure_tts", side_effect=RuntimeError("secret-internal-detail")):
                    await room.handle_participant("caller", ws)  # type: ignore[arg-type]
                errs = [m for m in ws.sent if m.get("type") == "error"]
                self.assertTrue(errs, "expected an error message on TTS warmup failure")
                for err in errs:
                    self.assertNotIn("secret-internal-detail", err.get("message", ""))
                await room.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
