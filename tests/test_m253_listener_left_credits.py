"""M253 (zero API): unit tests ensuring no credits are spent after a listener leaves or a turn is cancelled."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config  # noqa: E402
from calls_translator.room import CallRoom  # noqa: E402
from calls_translator.sarvam_client import StreamingLLMTranslator  # noqa: E402


def _make_settings(td: str) -> config.Settings:
    return config.Settings(
        sarvam_api_key="",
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


class TestM253ListenerLeftCredits(unittest.TestCase):
    def test_barge_in_force_cancels_tts_even_within_grace(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                room = CallRoom("r-tts", "en-IN", "kn-IN", _make_settings(td), MagicMock())
                cancelled = False

                async def slow_tts() -> None:
                    nonlocal cancelled
                    try:
                        await asyncio.sleep(5)
                    except asyncio.CancelledError:
                        cancelled = True
                        raise

                task = asyncio.create_task(slow_tts())
                await asyncio.sleep(0)
                room.active_tts_tasks["callee"] = task
                room.barge_in_guards["callee"].on_tts_start()
                # Within 300 ms grace: force=True still cancels immediately on disconnect
                stopped = await room.barge_in("callee", force=True)
                self.assertTrue(stopped)
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertTrue(cancelled)
                await room.close()

        asyncio.run(run())

    def test_prewarm_clone_skips_when_peer_absent(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                room = CallRoom("r-prewarm", "en-IN", "kn-IN", _make_settings(td), MagicMock())
                room.sockets["caller"] = MagicMock()
                with patch.object(room, "ensure_tts", new=AsyncMock()) as mock_ensure:
                    await room._prewarm_clone("caller")
                    mock_ensure.assert_not_called()
                await room.close()

        asyncio.run(run())

    def test_hedge_does_not_fire_after_outer_turn_cancelled(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                fallback = MagicMock()
                fallback.translate = AsyncMock(return_value=("hedged", 10.0, []))
                tr = StreamingLLMTranslator(_make_settings(td), fallback)

                async def slow_stream(*_args, **_kwargs):
                    await asyncio.sleep(5)
                    return "llm", 100.0, 100.0, []

                with patch.object(tr, "stream_clauses", side_effect=slow_stream):
                    task = asyncio.create_task(
                        tr.translate("hello", "en-IN", "kn-IN", hedge_ms=50)
                    )
                    await asyncio.sleep(0.01)
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                    # Wait past the 50 ms hedge deadline to prove the orphaned hedge was cancelled
                    await asyncio.sleep(0.08)
                    fallback.translate.assert_not_called()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
