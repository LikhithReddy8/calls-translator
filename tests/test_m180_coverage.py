"""M180 (zero API): Mocked tests for memory.py LLM summary path and TranslateClient.translate()."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock

import httpx

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, memory, sarvam_client  # noqa: E402


def _cfg(td: str, api_key: str = "test-key") -> config.Settings:
    return config.Settings(
        sarvam_api_key=api_key,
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


def _sample_transcript() -> list[dict]:
    return [
        {"role": "caller", "src_text": "Did you take your tablet?", "tgt_text": "ನೀವು ಮಾತ್ರೆ ತಗೊಂಡ್ರಾ?"},
        {"role": "callee", "src_text": "ನಾನು ಊಟ ಮಾಡಿದೆ.", "tgt_text": "I ate now."},
    ]


def _llm_json_payload() -> dict:
    return {
        "summary_a": "She said she had eaten. The tablet was not confirmed.",
        "summary_b": "ಅವರು ಊಟ ಮಾಡಿರುವುದಾಗಿ ಹೇಳಿದರು. ಮಾತ್ರೆ ಬಗ್ಗೆ ಖಚಿತವಾಗಲಿಲ್ಲ.",
        "highlights": ["Checked on lunch and tablet"],
        "health_mentions": ["tablet not confirmed"],
        "promises": ["check again tonight"],
    }


def _chat_resp(content: str, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json={"choices": [{"message": {"content": content}}]})


def _read_usage(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class TestMemoryLLMSummaryM180(unittest.TestCase):
    def _run_create(self, content: str | httpx.Response, *, transcript=None):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                store = memory.MemoryStore(Path(td) / "mem")
                svc = memory.MemoryService(cfg, store)
                try:
                    resp = content if isinstance(content, httpx.Response) else _chat_resp(content)
                    svc._http.post = AsyncMock(return_value=resp)
                    mem, rems = await svc.create_memory(
                        room_id="r1",
                        lang_a="en-IN",
                        lang_b="kn-IN",
                        transcript=_sample_transcript() if transcript is None else transcript,
                        synthesize_recap=False,
                    )
                    usage_rows = _read_usage(cfg.usage_path)
                    posted = svc._http.post.call_args
                    return mem, rems, usage_rows, posted
                finally:
                    await svc.close()

        return asyncio.run(run())

    def test_valid_json_summary_and_usage_logged(self):
        payload = _llm_json_payload()
        mem, rems, usage_rows, posted = self._run_create(json.dumps(payload))
        self.assertTrue(mem.used_llm)
        self.assertEqual(mem.fallback_reason, "")
        self.assertEqual(mem.summary_a, payload["summary_a"])
        self.assertEqual(mem.summary_b, payload["summary_b"])
        self.assertEqual(mem.highlights, payload["highlights"])
        self.assertEqual(mem.health_mentions, payload["health_mentions"])
        self.assertEqual(mem.promises, payload["promises"])
        self.assertEqual(len(rems), 2)
        self.assertEqual(len(usage_rows), 1)
        self.assertEqual(usage_rows[0]["api"], "llm")
        self.assertEqual(usage_rows[0]["model"], memory.FAST_LLM_MODEL)
        self.assertEqual(usage_rows[0]["note"], f"memory:{mem.memory_id}")
        # Prompt must wrap transcript inside data tags
        user_msg = posted.kwargs["json"]["messages"][1]["content"]
        self.assertIn("<transcript>", user_msg)
        self.assertIn("Did you take your tablet?", user_msg)

    def test_json_in_code_fence_parses(self):
        payload = _llm_json_payload()
        fenced = f"```json\n{json.dumps(payload)}\n```"
        mem, _rems, usage_rows, _posted = self._run_create(fenced)
        self.assertTrue(mem.used_llm)
        self.assertEqual(mem.summary_a, payload["summary_a"])
        self.assertEqual(len(usage_rows), 1)

    def test_extra_prose_around_json_parses(self):
        payload = _llm_json_payload()
        wrapped = f"Here is the memory card:\n{json.dumps(payload)}\nLet me know if you need edits."
        mem, _rems, usage_rows, _posted = self._run_create(wrapped)
        self.assertTrue(mem.used_llm)
        self.assertEqual(mem.summary_b, payload["summary_b"])
        self.assertEqual(len(usage_rows), 1)

    def test_invalid_json_falls_back_and_still_logs_usage(self):
        mem, _rems, usage_rows, _posted = self._run_create("Sorry, I cannot format that as JSON.")
        self.assertFalse(mem.used_llm)
        self.assertTrue(mem.fallback_reason.startswith("invalid_json:"))
        self.assertIn("Call completed (2 translated turns).", mem.summary_a)
        self.assertEqual(len(usage_rows), 1)
        self.assertEqual(usage_rows[0]["api"], "llm")

    def test_http_error_falls_back_without_logging_usage(self):
        err_resp = httpx.Response(503, text="upstream down")
        mem, _rems, usage_rows, _posted = self._run_create(err_resp)
        self.assertFalse(mem.used_llm)
        self.assertTrue(mem.fallback_reason.startswith("http_503:"))
        self.assertEqual(usage_rows, [])

    def test_empty_transcript_skips_http_call(self):
        mem, _rems, usage_rows, posted = self._run_create("{}", transcript=[])
        self.assertFalse(mem.used_llm)
        self.assertEqual(mem.fallback_reason, "empty_transcript")
        self.assertIsNone(posted)
        self.assertEqual(usage_rows, [])


class TestTranslateClientM180(unittest.TestCase):
    def test_translate_success_glossary_and_usage(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                client = sarvam_client.TranslateClient(cfg)
                try:
                    # Same language short-circuits without HTTP
                    out0, ms0, notes0 = await client.translate("hello", "en-IN", "en-IN")
                    self.assertEqual((out0, ms0, notes0), ("hello", 0.0, []))

                    client._http.post = AsyncMock(
                        return_value=httpx.Response(200, json={"translated_text": "ನನ್ನ BP 120 ಇದೆ"})
                    )
                    out, dt_ms, _notes = await client.translate(
                        "My BP is 120",
                        "unknown",
                        "kn-IN",
                        note="unit:m180",
                    )
                    self.assertIn("120", out)
                    self.assertGreaterEqual(dt_ms, 0.0)
                    sent = client._http.post.call_args.kwargs["json"]
                    self.assertEqual(sent["source_language_code"], "auto")
                    self.assertEqual(sent["target_language_code"], "kn-IN")
                    self.assertEqual(sent["model"], "mayura:v1")

                    rows = _read_usage(cfg.usage_path)
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(rows[0]["api"], "translate")
                    self.assertEqual(rows[0]["model"], "mayura:v1")
                    self.assertEqual(rows[0]["note"], "unit:m180")
                finally:
                    await client.close()

        asyncio.run(run())

    def test_translate_non_200_raises_sarvam_api_error(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                client = sarvam_client.TranslateClient(_cfg(td))
                try:
                    for status in (402, 429, 500):
                        client._http.post = AsyncMock(return_value=httpx.Response(status, text="boom"))
                        with self.assertRaises(sarvam_client.SarvamAPIError) as ctx:
                            await client.translate("hello", "en-IN", "kn-IN")
                        self.assertEqual(ctx.exception.status, status)
                finally:
                    await client.close()

        asyncio.run(run())

    def test_translate_timeout_propagates(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                client = sarvam_client.TranslateClient(_cfg(td))
                try:
                    client._http.post = AsyncMock(side_effect=httpx.ReadTimeout("timed out"))
                    with self.assertRaises(httpx.ReadTimeout):
                        await client.translate("hello", "en-IN", "kn-IN")
                finally:
                    await client.close()

        asyncio.run(run())

    def test_translate_missing_key_raises_401(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                client = sarvam_client.TranslateClient(_cfg(td, api_key=""))
                try:
                    with self.assertRaises(sarvam_client.SarvamAPIError) as ctx:
                        await client.translate("hello", "en-IN", "kn-IN")
                    self.assertEqual(ctx.exception.status, 401)
                finally:
                    await client.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
