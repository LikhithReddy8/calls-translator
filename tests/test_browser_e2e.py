"""Real browser E2E test (Playwright + Google Chrome fake mic) for Calls Translator.

Opens two real Chrome browser instances (caller + callee), creates a room via the
actual home UI, joins the call on both sides, feeds real WAV speech via Chrome's
--use-file-for-fake-audio-capture, asserts captions + incoming binary audio + HUD ms
on BOTH pages, and saves screenshots into app/docs/screens/.

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/tests/test_browser_e2e.py
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import threading
import time
import wave
from aiohttp import web
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server, usage  # noqa: E402

DEMO_DIR = APP_DIR / "demo_assets"
SCREENS_DIR = APP_DIR / "docs" / "screens"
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


async def wait_for_turn(page, stats: dict, label: str, timeout_s: float = 18.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        cap_count = await page.locator("#captions .bubble.peer").count()
        chip_txt = (await page.locator("#latencyChip").text_content() or "").strip()
        if cap_count >= 1 and "ms" in chip_txt and stats["binary_frames"] > 0:
            text = (await page.locator("#captions .bubble.peer .bubble-primary").first.text_content() or "").strip()
            sub = (await page.locator("#captions .bubble.peer .bubble-sub").first.text_content() or "").strip() if await page.locator("#captions .bubble.peer .bubble-sub").count() else ""
            print(f"[{label}] PASS primary={text!r} sub={sub!r} chip={chip_txt!r} ws_audio_frames={stats['binary_frames']} bytes={stats['binary_bytes']}")
            return
        await asyncio.sleep(0.25)
    cap_txt = await page.locator("#captions").text_content()
    chip_txt = await page.locator("#latencyChip").text_content()
    raise AssertionError(
        f"[{label}] timed out waiting for caption+audio+chip "
        f"(chip={chip_txt!r}, audio_frames={stats['binary_frames']}, captions={cap_txt!r})"
    )


async def main() -> int:
    SCREENS_DIR.mkdir(parents=True, exist_ok=True)
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"

    # Build staggered fake-mic WAVs so caller speaks first, then callee speaks after playback clears.
    with tempfile.TemporaryDirectory() as td:
        en_pcm = _read_pcm(DEMO_DIR / "demo_02_caller_en.wav")
        kn_pcm = _read_pcm(DEMO_DIR / "demo_01_callee_kn.wav")
        sil_1s = b"\x00" * (RATE * 2)
        # Caller: 0.6s lead silence + EN utterance + 14s silence
        caller_wav = Path(td) / "caller_mic.wav"
        _write_wav(caller_wav, sil_1s[: int(RATE * 2 * 0.6)] + en_pcm + sil_1s * 14)
        # Callee: 7.5s silence (wait for caller utterance + playback + gate) + KN utterance + 10s silence
        callee_wav = Path(td) / "callee_mic.wav"
        _write_wav(callee_wav, b"\x00" * int(RATE * 2 * 7.5) + kn_pcm + sil_1s * 10)

        app = server.create_app(cfg)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        base_url = f"http://127.0.0.1:{port}"
        print(f"Serving real UI on {base_url}")

        caller_stats = {"binary_frames": 0, "binary_bytes": 0, "errors": [], "gate": {}}
        callee_stats = {"binary_frames": 0, "binary_bytes": 0, "errors": [], "gate": {}}

        def attach_monitors(page, stats):
            page.on("pageerror", lambda e: stats["errors"].append(str(e)))

            def on_ws(ws):
                def on_frame(payload):
                    if isinstance(payload, (bytes, bytearray)):
                        stats["binary_frames"] += 1
                        stats["binary_bytes"] += len(payload)
                    elif isinstance(payload, str) and '"type": "gate"' in payload or (isinstance(payload, str) and '"type":"gate"' in payload):
                        import json
                        try:
                            stats["gate"] = json.loads(payload)
                        except Exception:
                            pass

                ws.on("framereceived", on_frame)

            page.on("websocket", on_ws)

        try:
            async with async_playwright() as p:
                launch_common = {
                    "executable_path": CHROME_PATH if Path(CHROME_PATH).is_file() else None,
                    "headless": True,
                }
                b_caller = await p.chromium.launch(
                    **launch_common,
                    args=[
                        "--use-fake-ui-for-media-stream",
                        "--use-fake-device-for-media-stream",
                        f"--use-file-for-fake-audio-capture={caller_wav}",
                        "--autoplay-policy=no-user-gesture-required",
                        "--no-sandbox",
                    ],
                )
                b_callee = await p.chromium.launch(
                    **launch_common,
                    args=[
                        "--use-fake-ui-for-media-stream",
                        "--use-fake-device-for-media-stream",
                        f"--use-file-for-fake-audio-capture={callee_wav}",
                        "--autoplay-policy=no-user-gesture-required",
                        "--no-sandbox",
                    ],
                )
                try:
                    ctx_a = await b_caller.new_context(viewport={"width": 1280, "height": 800})
                    ctx_b = await b_callee.new_context(viewport={"width": 1280, "height": 800})
                    p_caller = await ctx_a.new_page()
                    p_callee = await ctx_b.new_page()
                    attach_monitors(p_caller, caller_stats)
                    attach_monitors(p_callee, callee_stats)

                    # 1. Create room through the actual home UI (desktop + mobile 390x844 shots)
                    await p_caller.goto(base_url, wait_until="networkidle")
                    await p_caller.screenshot(path=str(SCREENS_DIR / "home.png"))
                    await p_caller.set_viewport_size({"width": 390, "height": 844})
                    await p_caller.screenshot(path=str(SCREENS_DIR / "home_mobile.png"))
                    await p_caller.set_viewport_size({"width": 1280, "height": 800})
                    await p_caller.fill("#nameA", "Rohan")
                    await p_caller.fill("#nameB", "Amma")
                    await p_caller.click("button[type='submit']")
                    await p_caller.wait_for_selector("#linksCard:not(.hidden)", timeout=5000)
                    caller_url = base_url + await p_caller.get_attribute("#callerLink", "href")
                    callee_url = base_url + await p_caller.get_attribute("#calleeLink", "href")
                    print(f"Room created via UI: caller={caller_url}")

                    # 2. Join call on both pages
                    await p_caller.goto(caller_url, wait_until="networkidle")
                    await p_callee.goto(callee_url, wait_until="networkidle")
                    await p_caller.click("#joinBtn")
                    await asyncio.sleep(0.4)
                    await p_callee.click("#answerBtn")

                    # 2b. Own voice is only offered: each person answers on their own screen.
                    await p_caller.wait_for_selector("#ownVoiceAsk:not(.hidden)", timeout=8000)
                    await p_callee.wait_for_selector("#ownVoiceAsk:not(.hidden)", timeout=8000)
                    await p_caller.click("#ownVoiceYes")
                    await p_callee.click("#ownVoiceNo")
                    await p_callee.wait_for_function(
                        "document.getElementById('ownVoiceText').textContent.includes('agreed')", timeout=5000)
                    assert await p_caller.is_hidden("#ownVoiceAsk") and await p_callee.is_hidden("#ownVoiceAsk")
                    print("[OWN_VOICE_CONSENT] caller=yes callee=no, prompts closed")

                    # 3. Wait for BOTH sides to receive caption + audio + latency chip
                    await wait_for_turn(p_callee, callee_stats, "CALLEE_RECV_EN_TO_KN", timeout_s=18.0)
                    await wait_for_turn(p_caller, caller_stats, "CALLER_RECV_KN_TO_EN", timeout_s=22.0)

                    # Assert bilingual own-words bubble on caller (English primary + Kannada subtitle!)
                    self_primary = (await p_caller.locator("#captions .bubble.self .bubble-primary").first.text_content() or "").strip()
                    self_sub = (await p_caller.locator("#captions .bubble.self .bubble-sub").first.text_content() or "").strip()
                    print(f"[CALLER_SELF_BILINGUAL] primary={self_primary!r} sub={self_sub!r}")
                    assert "dolo" in self_primary.lower(), f"Expected caller English primary, got {self_primary!r}"
                    assert any("\u0C80" <= ch <= "\u0CFF" for ch in self_sub), f"Expected Kannada subtitle, got {self_sub!r}"

                    # Assert bilingual own-words bubble on callee (Kannada primary + English subtitle!)
                    cself_primary = (await p_callee.locator("#captions .bubble.self .bubble-primary").first.text_content() or "").strip()
                    cself_sub = (await p_callee.locator("#captions .bubble.self .bubble-sub").first.text_content() or "").strip()
                    print(f"[CALLEE_SELF_BILINGUAL] primary={cself_primary!r} sub={cself_sub!r}")
                    assert any("\u0C80" <= ch <= "\u0CFF" for ch in cself_primary), f"Expected callee Kannada primary, got {cself_primary!r}"
                    assert "ate" in cself_sub.lower() or "bp" in cself_sub.lower(), f"Expected English subtitle, got {cself_sub!r}"

                    # 4. Save desktop & mobile (390x844) screenshots
                    await p_caller.screenshot(path=str(SCREENS_DIR / "caller.png"))
                    await p_callee.screenshot(path=str(SCREENS_DIR / "callee.png"))
                    await p_caller.set_viewport_size({"width": 390, "height": 844})
                    await p_callee.set_viewport_size({"width": 390, "height": 844})
                    await p_caller.screenshot(path=str(SCREENS_DIR / "caller_mobile.png"))
                    await p_callee.screenshot(path=str(SCREENS_DIR / "callee_mobile.png"))
                    assert not caller_stats["errors"], f"Caller JS errors: {caller_stats['errors']}"
                    assert not callee_stats["errors"], f"Callee JS errors: {callee_stats['errors']}"
                finally:
                    await b_caller.close()
                    await b_callee.close()
        finally:
            await runner.cleanup()

    print(f"Gate telemetry caller={caller_stats['gate']} callee={callee_stats['gate']}")
    print(f"Saved screenshots -> {SCREENS_DIR}")
    print("[USAGE]", usage.summarize_usage(cfg.usage_path).format_line())
    print("BROWSER_E2E PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
