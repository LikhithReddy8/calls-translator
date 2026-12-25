"""Pre-warm and disk-cache the 10 Indic callee greeting WAVs (M23, max 10 live calls).

Run from workspace root:
    set -a && . spikes/.env && set +a && python3 app/tests/warm_greetings_live.py
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, usage  # noqa: E402
from calls_translator.greetings import INDIC_GREETING_LANGS, GreetingService  # noqa: E402
from calls_translator.sarvam_client import PremiumTTSClient  # noqa: E402


async def main() -> int:
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    premium = PremiumTTSClient(cfg)
    svc = GreetingService(cfg, premium_tts=premium)
    live_calls = 0
    try:
        for lang in INDIC_GREETING_LANGS:
            wav, hit, src = await svc.get_or_synthesize(lang)
            if not hit:
                live_calls += 1
            print(f"[GREETING] {lang}: {'CACHE' if hit else 'LIVE'} bytes={len(wav)} src={src}")
            if not hit:
                await asyncio.sleep(0.25)
    finally:
        await premium.close()

    print(f"GREETINGS_WARMED count={len(INDIC_GREETING_LANGS)} live_calls={live_calls}")
    print("[USAGE]", usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).format_line())
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
