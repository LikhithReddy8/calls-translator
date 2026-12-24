"""Live e2e test for M4 Call Memory (sarvam-105b-conversations summary + cached Bulbul recap).

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/tests/test_memory_live.py
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server, usage  # noqa: E402


async def main() -> int:
    base_cfg = config.Settings.from_env()
    with tempfile.TemporaryDirectory() as td:
        cfg = config.Settings(
            sarvam_api_key=base_cfg.sarvam_api_key,
            host="127.0.0.1",
            port=0,
            vad_silence_ms=200,
            echo_hangover_ms=250,
            speculative_min_stable=2,
            enable_speculative=True,
            enable_clause_tts=True,
            translator_engine="llm_stream",
            utterance_merge_ms=600,
            max_call_seconds=180,
            max_daily_calls=20,
            max_calls_per_ip_day=20,
            demo_disabled=False,
            usage_path=base_cfg.usage_path,
            cache_dir=Path(td),
        )
        transcript = [
            {"role": "callee", "src_lang": "kn-IN", "tgt_lang": "en-IN", "src_text": "ಹೌದು ಮಗೂ, ಈಗ ತಿಂದೆ. BP ಚೆನ್ನಾಗಿದೆ.", "tgt_text": "Yes child, I ate now. BP is good."},
            {"role": "caller", "src_lang": "en-IN", "tgt_lang": "kn-IN", "src_text": "Did you take your Dolo 650? Amma will bring Metformin tomorrow morning.", "tgt_text": "Dolo 650 ತಗೊಂಡ್ರಾ? ಅಮ್ಮ ನಾಳೆ ಬೆಳಿಗ್ಗೆ Metformin ತರ್ತೀನಿ ಅಂದ್ರು."},
            {"role": "callee", "src_lang": "kn-IN", "tgt_lang": "en-IN", "src_text": "ಸರಿ, ಭಾನುವಾರ ಮತ್ತೆ phone ಮಾಡು.", "tgt_text": "Okay, call me again on Sunday."},
        ]
        app = server.create_app(cfg)
        async with TestClient(TestServer(app)) as client:
            res = await client.post(
                "/api/memories",
                json={"lang_a": "en-IN", "lang_b": "kn-IN", "source": "demo", "transcript": transcript},
            )
            assert res.status == 201, await res.text()
            data = await res.json()
            mem = data["memory"]
            print(f"[MEMORY] used_llm={mem['used_llm']} recap={mem['recap_audio_ready']}")
            print(f"  summary_a: {mem['summary_a']}")
            print(f"  summary_b: {mem['summary_b']}")
            print(f"  health   : {mem['health_mentions']}")
            print(f"  promises : {mem['promises']}")
            print(f"  reminders: {[r['text'] for r in data['reminders']]}")
            print(f"  streak   : {data['streak']}")
            assert mem["used_llm"] is True, "Expected live Sarvam LLM summary"
            assert mem["summary_a"] and mem["summary_b"]
            assert mem["recap_audio_ready"] is True
            assert len(data["reminders"]) >= 2

            wav1 = await (await client.get(mem["recap_audio_url"])).read()
            wav2 = await (await client.get(mem["recap_audio_url"])).read()
            assert wav1[:4] == b"RIFF" and wav1 == wav2 and len(wav1) > 2000

    print("[USAGE]", usage.summarize_usage(base_cfg.usage_path).format_line())
    print("MEMORY_LIVE PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
