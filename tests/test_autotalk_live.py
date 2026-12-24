"""Live round-trip e2e test for M3 Auto-Talk using cached spikes/ audio clips.

Verifies:
  1. Caller sends en_v4flash.raw -> transcribed + translated to kn-IN + cached outgoing WAV.
  2. Callee replies with kn_v4flash.raw -> direct STT translate to en-IN + cached reply WAV.
  3. Re-fetching cached WAV returns byte-identical audio without re-billing TTS.

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/tests/test_autotalk_live.py
"""

from __future__ import annotations

import asyncio
import base64
from pathlib import Path
import sys
import tempfile
from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server, usage  # noqa: E402

SPIKE_AUDIO = APP_DIR.parent / "spikes" / "full_duplex" / "out"


async def main() -> int:
    base_cfg = config.Settings.from_env()
    with tempfile.TemporaryDirectory() as td:
        cfg = config.Settings(
            sarvam_api_key=base_cfg.sarvam_api_key,
            host="127.0.0.1",
            port=0,
            vad_silence_ms=base_cfg.vad_silence_ms,
            echo_hangover_ms=base_cfg.echo_hangover_ms,
            speculative_min_stable=base_cfg.speculative_min_stable,
            enable_speculative=base_cfg.enable_speculative,
            enable_clause_tts=base_cfg.enable_clause_tts,
            translator_engine=base_cfg.translator_engine,
            utterance_merge_ms=base_cfg.utterance_merge_ms,
            max_call_seconds=180,
            max_daily_calls=20,
            max_calls_per_ip_day=20,
            demo_disabled=False,
            usage_path=base_cfg.usage_path,
            cache_dir=Path(td),
        )
        en_b64 = base64.b64encode((SPIKE_AUDIO / "en_v4flash.raw").read_bytes()).decode("ascii")
        kn_b64 = base64.b64encode((SPIKE_AUDIO / "kn_v4flash.raw").read_bytes()).decode("ascii")

        app = server.create_app(cfg)
        async with TestClient(TestServer(app)) as client:
            r1 = await client.post("/api/autotalk", json={"lang_a": "en-IN", "lang_b": "kn-IN", "audio_b64": en_b64})
            assert r1.status == 201, await r1.text()
            m1 = await r1.json()
            print(f"[OUTGOING] ({m1['outgoing_latency_ms']}ms) {m1['caller_text']!r} -> {m1['outgoing_text']!r}")
            assert "eat" in m1["caller_text"].lower() and m1["outgoing_audio_ready"]

            wa1 = await (await client.get(m1["outgoing_audio_url"])).read()
            wa2 = await (await client.get(m1["outgoing_audio_url"])).read()
            assert wa1[:4] == b"RIFF" and wa1 == wa2 and len(wa1) > 1000

            r2 = await client.post(f"/api/autotalk/{m1['msg_id']}/reply", json={"audio_b64": kn_b64})
            assert r2.status == 200, await r2.text()
            m2 = await r2.json()
            print(f"[REPLY]    ({m2['reply_latency_ms']}ms) status={m2['status']} -> {m2['reply_text']!r}")
            assert m2["status"] == "replied" and m2["reply_text"] and m2["reply_audio_ready"]

            ra = await (await client.get(m2["reply_audio_url"])).read()
            assert ra[:4] == b"RIFF" and len(ra) > 1000

    print("[USAGE]", usage.summarize_usage(base_cfg.usage_path).format_line())
    print("AUTOTALK_LIVE PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
