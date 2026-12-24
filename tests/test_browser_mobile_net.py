"""Playwright CDP mobile-network emulation test (150 ms RTT, 1.5 Mbps) for M7.

Tests real two-Chrome call under simulated 3G/weak-4G mobile conditions and reports
the latency hit vs clean-network baseline (396 ms en->kn / 176 ms kn->en).

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/tests/test_browser_mobile_net.py
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import time
import wave
from aiohttp import web
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server, usage  # noqa: E402

DEMO_DIR = APP_DIR / "demo_assets"
CHROME_PATH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
RATE = 16000


def _read_pcm(wav_path: Path) -> bytes:
    with wave.open(str(wav_path), "rb") as wf:
        return wf.readframes(wf.getnframes())


def _write_wav(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(RATE)
        wf.writeframes(pcm)


async def wait_chip(page, label: str, timeout_s: float = 25.0) -> str:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        cnt = await page.locator("#captions .bubble.peer").count()
        chip = (await page.locator("#latencyChip").text_content() or "").strip()
        if cnt >= 1 and "ms" in chip:
            print(f"[MOBILE_NET {label}] PASS chip={chip!r}")
            return chip
        await asyncio.sleep(0.25)
    raise AssertionError(f"[MOBILE_NET {label}] timed out")


async def main() -> int:
    cfg = config.Settings.from_env()
    with tempfile.TemporaryDirectory() as td:
        en_pcm = _read_pcm(DEMO_DIR / "demo_02_caller_en.wav")
        kn_pcm = _read_pcm(DEMO_DIR / "demo_01_callee_kn.wav")
        sil_1s = b"\x00" * (RATE * 2)
        caller_wav = Path(td) / "caller.wav"
        callee_wav = Path(td) / "callee.wav"
        _write_wav(caller_wav, sil_1s[: int(RATE * 2 * 0.6)] + en_pcm + sil_1s * 18)
        _write_wav(callee_wav, b"\x00" * int(RATE * 2 * 8.5) + kn_pcm + sil_1s * 12)

        app = server.create_app(cfg)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        base_url = f"http://127.0.0.1:{port}"

        try:
            async with async_playwright() as p:
                launch_common = {"executable_path": CHROME_PATH if Path(CHROME_PATH).is_file() else None, "headless": True}
                b_caller = await p.chromium.launch(
                    **launch_common,
                    args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={caller_wav}", "--autoplay-policy=no-user-gesture-required", "--no-sandbox"],
                )
                b_callee = await p.chromium.launch(
                    **launch_common,
                    args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={callee_wav}", "--autoplay-policy=no-user-gesture-required", "--no-sandbox"],
                )
                try:
                    ctx_a = await b_caller.new_context(viewport={"width": 390, "height": 844})
                    ctx_b = await b_callee.new_context(viewport={"width": 390, "height": 844})
                    p_caller = await ctx_a.new_page()
                    p_callee = await ctx_b.new_page()

                    # Apply CDP mobile network emulation (150ms RTT, 1.5 Mbps up/down) on caller
                    cdp = await ctx_a.new_cdp_session(p_caller)
                    await cdp.send("Network.enable")
                    await cdp.send(
                        "Network.emulateNetworkConditions",
                        {
                            "offline": False,
                            "latency": 150,
                            "downloadThroughput": int(1.5 * 1024 * 1024 / 8),
                            "uploadThroughput": int(1.5 * 1024 * 1024 / 8),
                        },
                    )

                    await p_caller.goto(base_url, wait_until="networkidle")
                    await p_caller.click("button[type='submit']")
                    await p_caller.wait_for_selector("#linksCard:not(.hidden)", timeout=8000)
                    c_url = base_url + await p_caller.get_attribute("#callerLink", "href")
                    e_url = base_url + await p_caller.get_attribute("#calleeLink", "href")

                    await p_caller.goto(c_url, wait_until="networkidle")
                    await p_callee.goto(e_url, wait_until="networkidle")
                    await p_caller.click("#joinBtn")
                    await asyncio.sleep(0.6)
                    await p_callee.click("#joinBtn")

                    chip_en_kn = await wait_chip(p_callee, "EN_TO_KN")
                    chip_kn_en = await wait_chip(p_caller, "KN_TO_EN")
                    print(f"[SUMMARY] Under 150ms RTT / 1.5 Mbps: en->kn={chip_en_kn} (clean 396 ms), kn->en={chip_kn_en} (clean 176 ms)")
                finally:
                    await b_caller.close()
                    await b_callee.close()
        finally:
            await runner.cleanup()

    print("[USAGE]", usage.summarize_usage(cfg.usage_path).format_line())
    print("MOBILE_NET_E2E PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
