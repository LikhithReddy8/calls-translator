"""M289 (zero API): Fake-HTTP tests for hedge/fallback ordering, error/retry, and usage/budget paths in sarvam_client.py."""

from __future__ import annotations

import asyncio
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock

import httpx

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config  # noqa: E402
from calls_translator.budget import BudgetExceeded, credit_cap  # noqa: E402
from calls_translator.sarvam_client import (  # noqa: E402
    SarvamAPIError,
    StreamingLLMTranslator,
    TranslateClient,
)


def _cfg(td: str) -> config.Settings:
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
        max_calls_per_ip_day=10,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
    )


def _fake_translate_resp(text: str, status: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = {"translated_text": text}
    resp.text = json.dumps({"translated_text": text})
    resp.aread = AsyncMock(return_value=b"err")
    return resp


class _FakeSSEStream:
    def __init__(self, lines: list[str], status_code: int = 200, body: bytes = b"err"):
        self._lines = lines
        self.status_code = status_code
        self._body = body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False

    async def aread(self) -> bytes:
        return self._body

    async def aiter_lines(self):
        for ln in self._lines:
            yield ln


def _sse_lines(tokens: list[str], *, include_bad_json: bool = False) -> list[str]:
    out: list[str] = ["event: ping"]
    if include_bad_json:
        out.append("data: {not-valid-json")
        out.append("data: " + json.dumps({"choices": [{"delta": {}}]}))
    for tok in tokens:
        out.append("data: " + json.dumps({"choices": [{"delta": {"content": tok}}]}))
    out.append("data: [DONE]")
    return out


def _read_usage(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class TestM289SarvamClientPaths(unittest.TestCase):
    def test_hedge_and_clause_streaming_with_hints_and_script_clean(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                fb = TranslateClient(cfg)
                fb._http = MagicMock(post=AsyncMock(return_value=_fake_translate_resp("mayura_ok")), aclose=AsyncMock())
                llm = StreamingLLMTranslator(cfg, fb)

                # 1. stream_clauses with hints, malformed SSE line, multi-clause split, and Devanagari->Gurmukhi clean
                lines = _sse_lines(["ਤੁਸੀਂ 650 ਲਓ. ", "5 ml दवाई"], include_bad_json=True)
                llm._http = MagicMock(
                    stream=MagicMock(return_value=_FakeSSEStream(lines)),
                    get=AsyncMock(),
                    head=AsyncMock(),
                    aclose=AsyncMock(),
                )
                clauses: list[str] = []

                async def on_clause(c: str, _ms: float) -> None:
                    clauses.append(c)

                out, _f, _t, notes = await llm.stream_clauses(
                    "Take 650 and 5 ml.",
                    "en-IN",
                    "pa-IN",
                    on_clause=on_clause,
                    use_glossary=True,
                    digit_hint=["650"],
                    unit_hint=["5 ml"],
                    script_hint="Gurmukhi",
                    speaker_gender="female",
                    note="m289_clauses",
                )
                self.assertEqual(len(clauses), 2)
                self.assertIn("650", out)
                self.assertEqual(fb._http.post.await_count, 0)
                rows = _read_usage(cfg.usage_path)
                self.assertEqual([r["api"] for r in rows], ["llm"])

                # 2. translate() hedge stands down when LLM finishes before hedge_ms
                llm._http.stream = MagicMock(return_value=_FakeSSEStream(_sse_lines(["ನಮಸ್ಕಾರ"])))
                out2, _ms2, _n2 = await llm.translate(
                    "Hello", "en-IN", "kn-IN", hedge_ms=500, use_glossary=False, note="m289_llm_win"
                )
                self.assertEqual(out2, "ನಮಸ್ಕಾರ")
                self.assertEqual(fb._http.post.await_count, 0)

                # 3. translate() empty LLM output trips sanity check -> falls back to mayura:v1 and records usage
                llm._http.stream = MagicMock(return_value=_FakeSSEStream(_sse_lines(["   "])))
                out3, _ms3, notes3 = await llm.translate(
                    "Hello", "en-IN", "kn-IN", hedge_ms=500, use_glossary=False, note="m289_empty_fb"
                )
                self.assertEqual(out3, "mayura_ok")
                self.assertTrue(any("sanity_fallback:empty_output" in n for n in notes3))
                self.assertGreaterEqual(fb._http.post.await_count, 1)
                rows_after = _read_usage(cfg.usage_path)
                self.assertIn("translate", [r["api"] for r in rows_after])

                await llm.warm()
                await fb.warm()
                await llm.close()
                await fb.close()

        asyncio.run(run())

    def test_402_aborts_without_fallback_and_rpm_limit_falls_back(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = replace(_cfg(td), llm_rpm_limit=2, translate_rpm_limit=1)
                fb = TranslateClient(cfg)
                fb._http = MagicMock(post=AsyncMock(return_value=_fake_translate_resp("rpm_fb_ok")), aclose=AsyncMock())
                llm = StreamingLLMTranslator(cfg, fb)

                # 402 credits exhausted must abort immediately without calling mayura fallback
                llm._http = MagicMock(
                    stream=MagicMock(return_value=_FakeSSEStream([], status_code=402)),
                    aclose=AsyncMock(),
                )

                async def noop(_c: str, _ms: float) -> None:
                    return None

                with self.assertRaises(SarvamAPIError) as ctx402:
                    await llm.stream_clauses("Hello", "en-IN", "kn-IN", on_clause=noop, use_glossary=False)
                self.assertEqual(ctx402.exception.status, 402)
                self.assertEqual(fb._http.post.await_count, 0)

                # Exhaust LLM RPM -> stream_clauses catches 429 and falls back to mayura:v1
                llm._http.stream = MagicMock(return_value=_FakeSSEStream(_sse_lines(["ಸರಿ"])))
                out1, _f1, _t1, _n1 = await llm.stream_clauses("Okay", "en-IN", "kn-IN", on_clause=noop, use_glossary=False)
                self.assertEqual(out1, "ಸರಿ")
                out2, _f2, _t2, notes2 = await llm.stream_clauses("Good", "en-IN", "kn-IN", on_clause=noop, use_glossary=False)
                self.assertEqual(out2, "rpm_fb_ok")
                self.assertIn("fallback:mayura:v1", notes2)

                # TranslateClient RPM guard reached on 2nd call
                with self.assertRaises(SarvamAPIError) as ctx429:
                    await fb.translate("Second translate", "en-IN", "kn-IN", use_glossary=False)
                self.assertEqual(ctx429.exception.status, 429)

                await llm.close()
                await fb.close()

        asyncio.run(run())

    def test_budget_and_usage_recorded_across_llm_and_mayura_paths(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                fb = TranslateClient(cfg)
                fb._http = MagicMock(post=AsyncMock(return_value=_fake_translate_resp("fb_ok")), aclose=AsyncMock())
                llm = StreamingLLMTranslator(cfg, fb)
                llm._http = MagicMock(
                    stream=MagicMock(return_value=_FakeSSEStream([], status_code=500, body=b"upstream 500")),
                    aclose=AsyncMock(),
                )

                async def noop(_c: str, _ms: float) -> None:
                    return None

                # 25 chars via mayura fallback = 0.05 credits -> allowed at cap=0.05, trips before next LLM call
                with credit_cap(0.05, "m289_budget"):
                    out, _f, _t, notes = await llm.stream_clauses(
                        "x" * 25, "en-IN", "kn-IN", on_clause=noop, use_glossary=False, note="b1"
                    )
                    self.assertEqual(out, "fb_ok")
                    self.assertIn("fallback:mayura:v1", notes)
                    with self.assertRaises(BudgetExceeded):
                        await llm.stream_clauses("hello", "en-IN", "kn-IN", on_clause=noop, use_glossary=False)

                rows = _read_usage(cfg.usage_path)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["api"], "translate")
                self.assertGreater(rows[0]["est_credits"], 0.04)

                await llm.close()
                await fb.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
