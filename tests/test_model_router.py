"""Dynamic model selection: measured order per direction, live failover, benching."""
import asyncio
import json
import tempfile
from pathlib import Path

import httpx

from calls_translator import config, model_router
from calls_translator.model_router import GEMMA4, SARVAM_105B, ModelRouter


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_defaults_match_measured_routing():
    r = ModelRouter(table_path=Path("/nonexistent"))
    assert r.pick("hi-IN", "ta-IN")[0] == GEMMA4
    assert r.pick("en-IN", "kn-IN")[0] == SARVAM_105B
    assert r.pick("kn-IN", "en-IN")[0] == SARVAM_105B


def test_routing_table_overrides_defaults(tmp_path):
    p = tmp_path / "rt.json"
    p.write_text(json.dumps({"routes": {"en-IN>ta-IN": {"order": [GEMMA4, SARVAM_105B]},
                                        "en-IN>hi-IN": {"order": ["not-a-model"]}}}))
    r = ModelRouter(table_path=p)
    assert r.pick("en-IN", "ta-IN")[0] == GEMMA4
    assert r.pick("en-IN", "hi-IN")[0] == SARVAM_105B  # unknown model ignored


def test_two_errors_bench_a_model_then_it_returns():
    clk = Clock()
    r = ModelRouter(table_path=Path("/nonexistent"), clock=clk, cooldown_s=60)
    r.record_error(GEMMA4)
    assert r.pick("hi-IN", "ta-IN")[0] == GEMMA4
    r.record_error(GEMMA4)
    assert r.pick("hi-IN", "ta-IN")[0] == SARVAM_105B
    clk.t += 61
    assert r.pick("hi-IN", "ta-IN")[0] == GEMMA4


def test_slow_model_is_benched():
    clk = Clock()
    r = ModelRouter(table_path=Path("/nonexistent"), clock=clk, slow_ms=900)
    for _ in range(6):
        r.record_latency(SARVAM_105B, 2000)
    assert r.pick("en-IN", "kn-IN")[0] == GEMMA4


def test_one_fast_spike_does_not_bench():
    r = ModelRouter(table_path=Path("/nonexistent"), slow_ms=900)
    r.record_latency(SARVAM_105B, 300)
    r.record_latency(SARVAM_105B, 1500)  # ewma = 0.3*1500 + 0.7*300 = 660
    assert r.pick("en-IN", "kn-IN")[0] == SARVAM_105B


def _settings(td):
    return config.Settings(
        sarvam_api_key="dummy", host="127.0.0.1", port=0, vad_silence_ms=200, echo_hangover_ms=250,
        speculative_min_stable=2, enable_speculative=True, enable_clause_tts=True,
        translator_engine="llm_stream", utterance_merge_ms=600, max_call_seconds=180,
        max_daily_calls=5, max_calls_per_ip_day=5, demo_disabled=False,
        usage_path=Path(td) / "u.jsonl", cache_dir=Path(td),
    )


def test_failing_model_fails_over_to_next_within_the_same_sentence(monkeypatch):
    from calls_translator.sarvam_client import StreamingLLMTranslator

    monkeypatch.setattr(model_router, "_ROUTER", ModelRouter(table_path=Path("/nonexistent")))
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content)["model"]
        seen.append(model)
        if model == GEMMA4:
            return httpx.Response(503, text="overloaded")
        chunk = json.dumps({"choices": [{"delta": {"content": "மருமகளே, சாப்பிட்டாயா?"}}]})
        return httpx.Response(200, text=f"data: {chunk}\n\ndata: [DONE]\n\n")

    class NoFallback:
        async def translate(self, *a, **k):
            raise AssertionError("should not need mayura")

    async def run():
        with tempfile.TemporaryDirectory() as td:
            llm = StreamingLLMTranslator(_settings(td), NoFallback())
            await llm._http.aclose()
            llm._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            got = []

            async def on_clause(c, ms):
                got.append(c)

            out, *_ = await llm.stream_clauses("बहू, खाना खाया?", "hi-IN", "ta-IN",
                                               on_clause=on_clause, use_glossary=False)
            await llm._http.aclose()
            return out

    out = asyncio.run(run())
    assert seen == [GEMMA4, SARVAM_105B]
    assert "மருமகளே" in out


def test_llm_sees_real_words_not_placeholder_codes(monkeypatch):
    from calls_translator.sarvam_client import StreamingLLMTranslator

    monkeypatch.setattr(model_router, "_ROUTER", ModelRouter(table_path=Path("/nonexistent")))
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)["messages"][1]["content"])
        chunk = json.dumps({"choices": [{"delta": {"content": "Amma ate."}}]})
        return httpx.Response(200, text=f"data: {chunk}\n\ndata: [DONE]\n\n")

    async def run():
        with tempfile.TemporaryDirectory() as td:
            llm = StreamingLLMTranslator(_settings(td), None)
            await llm._http.aclose()
            llm._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))

            async def on_clause(c, ms):
                pass

            out, *_ = await llm.stream_clauses("அம்மா சாப்பிட்டாங்க", "ta-IN", "en-IN", on_clause=on_clause)
            await llm._http.aclose()
            return out

    assert asyncio.run(run()) == "Amma ate."
    assert "அம்மா" in sent[0] and "CT9" not in sent[0]


def test_table_switches_only_on_a_clear_win(tmp_path):
    p = tmp_path / "rt.json"
    p.write_text(json.dumps({"routes": {
        # a tie decided by latency: keep the default (105B for English pairs)
        "en-IN>kn-IN": {"order": [GEMMA4, SARVAM_105B], "scores": {
            GEMMA4: {"meaning": 4.67, "added": 1}, SARVAM_105B: {"meaning": 4.67, "added": 1}}},
        # a clear quality win: switch
        "en-IN>hi-IN": {"order": [GEMMA4, SARVAM_105B], "scores": {
            GEMMA4: {"meaning": 5.0, "added": 0, "n": 15}, SARVAM_105B: {"meaning": 4.67, "added": 0, "n": 15}}},
        # 105B clearly better on an Indian pair: switch away from the Gemma default
        "te-IN>ta-IN": {"order": [SARVAM_105B, GEMMA4], "scores": {
            SARVAM_105B: {"meaning": 5.0, "added": 0, "n": 15}, GEMMA4: {"meaning": 4.0, "added": 1, "n": 15}}},
    }}))
    r = ModelRouter(table_path=p)
    assert r.pick("en-IN", "kn-IN")[0] == SARVAM_105B
    assert r.pick("en-IN", "hi-IN")[0] == GEMMA4
    assert r.pick("te-IN", "ta-IN")[0] == SARVAM_105B


def test_small_sample_win_does_not_switch(tmp_path):
    p = tmp_path / "rt.json"
    p.write_text(json.dumps({"routes": {"kn-IN>te-IN": {"order": [SARVAM_105B, GEMMA4], "scores": {
        SARVAM_105B: {"meaning": 5.0, "added": 0, "n": 6}, GEMMA4: {"meaning": 4.17, "added": 2, "n": 6}}}}}))
    assert ModelRouter(table_path=p).pick("kn-IN", "te-IN")[0] == GEMMA4
