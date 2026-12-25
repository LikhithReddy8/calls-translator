"""Capture refreshed README screenshots from the CURRENT UI (M42, credit cap 0.60 cr).

Follows tests/test_browser_e2e.py style (real aiohttp server, real Chromium browsers,
fake mic reusing cached demo WAVs). Uses a temp cache_dir for a clean synthetic memory card
(0 extra LLM/TTS spend, zero private data) and does NOT touch README.md.

Shots saved to app/docs/screens/:
  - home.png, home_mobile.png
  - callee_incoming_mobile.png
  - own_voice_prompt_mobile.png   (NEW: real per-person own-voice consent dialog)
  - caller.png, caller_mobile.png (refreshed with both toggles + live call bubbles)
  - callee.png, callee_mobile.png (refreshed with both toggles + live Kannada + Roman line)
  - roman_captions_mobile.png     (NEW: both toggles ON, Roman line under Kannada caption)
  - memory.png, memory_mobile.png (refreshed with Delete button)
  - privacy.png, privacy_mobile.png (NEW: plain /privacy page)

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 -u app/scripts/capture_readme_screens_m42.py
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

from calls_translator import config, memory, server, usage  # noqa: E402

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


async def wait_for_caption_and_roman(page, label: str, timeout_s: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        caps = await page.locator("#captions .bubble.peer").count()
        romans = await page.locator("#captions .bubble.peer .bubble-roman").count()
        if caps >= 1 and romans >= 1:
            p1 = (await page.locator("#captions .bubble.peer .bubble-primary").first.text_content() or "").strip()
            pr = (await page.locator("#captions .bubble.peer .bubble-roman").first.text_content() or "").strip()
            print(f"[{label}] PASS primary={p1!r} roman={pr!r}", flush=True)
            return
        await asyncio.sleep(0.25)
    raise AssertionError(f"[{label}] timed out waiting for caption + Roman line")


async def main() -> int:
    SCREENS_DIR.mkdir(parents=True, exist_ok=True)
    cfg_base = config.Settings.from_env()
    assert cfg_base.sarvam_api_key, "SARVAM_API_KEY not set"
    start_cr = usage.summarize_usage(cfg_base.usage_path, starting_credits=cfg_base.starting_credits).today_credits

    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        cfg = config.Settings(
            **{
                **cfg_base.__dict__,
                "cache_dir": tdp / "caches",
                "max_concurrent_rooms": 6,
                "max_daily_calls": 30,
                "max_calls_per_ip_day": 30,
            }
        )
        # Copy real cached Kannada greeting into temp cache_dir (0 API calls)
        g_src = APP_DIR / "caches" / "greetings" / "kn-IN.wav"
        g_dst = cfg.cache_dir / "greetings" / "kn-IN.wav"
        g_dst.parent.mkdir(parents=True, exist_ok=True)
        if g_src.is_file():
            g_dst.write_bytes(g_src.read_bytes())

        en_pcm = _read_pcm(DEMO_DIR / "demo_02_caller_en.wav")
        kn_pcm = _read_pcm(DEMO_DIR / "demo_01_callee_kn.wav")
        sil_1s = b"\x00" * (RATE * 2)
        caller_wav = tdp / "caller_mic.wav"
        callee_wav = tdp / "callee_mic.wav"
        _write_wav(caller_wav, sil_1s[: int(RATE * 2 * 1.2)] + en_pcm + sil_1s * 16)
        _write_wav(callee_wav, sil_1s * 9 + kn_pcm + sil_1s * 12)

        app = server.create_app(cfg)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        base_url = f"http://127.0.0.1:{port}"
        print(f"Serving real UI on {base_url}", flush=True)

        # Seed a clean synthetic memory card with Delete button (zero private data, zero extra LLM/TTS cost)
        owner_tok = "demoScreenOwnerToken1234"
        mem_store = app[server.MEMORY_KEY].store
        mem_store.put_memory(
            memory.CallMemory(
                memory_id="demoMem1",
                room_id="demoRoom",
                date_ist="2026-12-25",
                created_at=time.time(),
                lang_a="en-IN",
                lang_b="kn-IN",
                source="call",
                summary_a="Rohan asked whether grandma had taken Dolo 650 after lunch. Grandma said she had just eaten and her BP is good; taking Dolo 650 was not confirmed.",
                summary_b="ರೋಹನ್ ಊಟದ ನಂತರ Dolo 650 ತೆಗೆದುಕೊಂಡಿದ್ದಾರೆಯೇ ಎಂದು ಕೇಳಿದರು. ಅಜ್ಜಿ ಈಗ ಊಟ ಮಾಡಿದ್ದು ಬಿಪಿ ಚೆನ್ನಾಗಿದೆ ಎಂದು ಹೇಳಿದರು; ಮಾತ್ರೆ ತೆಗೆದುಕೊಂಡಿದ್ದು ಖಚಿತವಾಗಲಿಲ್ಲ.",
                highlights=["Grandma said she ate", "BP is good"],
                health_mentions=["Dolo 650", "BP is good"],
                promises=["Call again on Sunday"],
                recap_audio_ready=True,
                used_llm=True,
                owner=owner_tok,
            )
        )
        mem_store.add_reminder(
            memory.CareReminder(
                reminder_id="demoRem1",
                memory_id="demoMem1",
                text="Confirm Dolo 650 after lunch",
                category="health",
                owner=owner_tok,
            )
        )
        mem_store.add_reminder(
            memory.CareReminder(
                reminder_id="demoRem2",
                memory_id="demoMem1",
                text="Call again on Sunday",
                category="followup",
                owner=owner_tok,
            )
        )
        if g_src.is_file():
            mem_store.save_recap("demoMem1", g_src.read_bytes())

        try:
            async with async_playwright() as p:
                launch_common = {
                    "executable_path": CHROME_PATH if Path(CHROME_PATH).is_file() else None,
                    "headless": True,
                }
                b_a = await p.chromium.launch(
                    **launch_common,
                    args=[
                        "--use-fake-ui-for-media-stream",
                        "--use-fake-device-for-media-stream",
                        f"--use-file-for-fake-audio-capture={caller_wav}",
                        "--autoplay-policy=no-user-gesture-required",
                        "--no-sandbox",
                    ],
                )
                b_b = await p.chromium.launch(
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
                    ctx_a = await b_a.new_context(viewport={"width": 1280, "height": 800})
                    ctx_b = await b_b.new_context(viewport={"width": 390, "height": 844})
                    p_a = await ctx_a.new_page()
                    p_b = await ctx_b.new_page()

                    # 1. Home desktop + mobile
                    await p_a.goto(base_url, wait_until="networkidle")
                    await p_a.screenshot(path=str(SCREENS_DIR / "home.png"))
                    await p_a.set_viewport_size({"width": 390, "height": 844})
                    await p_a.screenshot(path=str(SCREENS_DIR / "home_mobile.png"))
                    await p_a.set_viewport_size({"width": 1280, "height": 800})

                    # Create room with own-voice offered (Rohan male <-> Grandma female)
                    await p_a.fill("#nameA", "Rohan")
                    await p_a.fill("#nameB", "Grandma")
                    await p_a.select_option("#voiceA", "male")
                    await p_a.select_option("#voiceB", "female")
                    await p_a.check("#cloneVoice")
                    await p_a.click("button[type='submit']")
                    await p_a.wait_for_selector("#linksCard:not(.hidden)", timeout=8000)
                    caller_url = base_url + await p_a.get_attribute("#callerLink", "href")
                    callee_url = base_url + await p_a.get_attribute("#calleeLink", "href")

                    # 2. Callee incoming-call screen (mobile)
                    await p_a.goto(caller_url, wait_until="networkidle")
                    await p_b.goto(callee_url, wait_until="networkidle")
                    await p_b.wait_for_selector("#answerBtn", timeout=8000)
                    await p_b.wait_for_timeout(200)
                    await p_b.screenshot(path=str(SCREENS_DIR / "callee_incoming_mobile.png"))

                    # 3. Join both sides & capture real per-person own-voice prompt
                    await p_a.click("#joinBtn")
                    await asyncio.sleep(0.35)
                    await p_b.click("#answerBtn")
                    await p_a.wait_for_selector("#ownVoiceAsk:not(.hidden)", timeout=10000)
                    await p_b.wait_for_selector("#ownVoiceAsk:not(.hidden)", timeout=10000)
                    await p_a.set_viewport_size({"width": 390, "height": 844})
                    await p_a.screenshot(path=str(SCREENS_DIR / "own_voice_prompt_mobile.png"))
                    await p_a.set_viewport_size({"width": 1280, "height": 800})

                    # Decline own-voice for fast clean live capture, turn ON Roman + Slower voice on callee
                    await p_a.click("#ownVoiceNo")
                    await p_b.click("#ownVoiceNo")
                    await p_b.click("#romanToggle")
                    await p_b.click("#slowVoiceToggle")

                    # 4. Wait for live EN -> KN caption + real Sarvam Roman transliteration line!
                    await wait_for_caption_and_roman(p_b, "CALLEE_KN_ROMAN", timeout_s=22.0)
                    await p_b.wait_for_timeout(250)
                    await p_b.screenshot(path=str(SCREENS_DIR / "roman_captions_mobile.png"))
                    await p_b.screenshot(path=str(SCREENS_DIR / "callee_mobile.png"))
                    await p_b.set_viewport_size({"width": 1280, "height": 800})
                    await p_b.screenshot(path=str(SCREENS_DIR / "callee.png"))
                    await p_b.set_viewport_size({"width": 390, "height": 844})

                    # 5. Wait for live KN -> EN turn so caller shows both bubbles cleanly
                    deadline = time.monotonic() + 20.0
                    while time.monotonic() < deadline:
                        if await p_a.locator("#captions .bubble.peer").count() >= 1:
                            break
                        await asyncio.sleep(0.25)
                    await p_a.wait_for_timeout(300)
                    await p_a.screenshot(path=str(SCREENS_DIR / "caller.png"))
                    await p_a.set_viewport_size({"width": 390, "height": 844})
                    await p_a.screenshot(path=str(SCREENS_DIR / "caller_mobile.png"))

                    # 6. /memories (with Delete button) & /privacy (desktop + mobile)
                    mem_ctx = await b_a.new_context(viewport={"width": 1280, "height": 800})
                    await mem_ctx.add_cookies([{"name": server.OWNER_COOKIE, "value": owner_tok, "url": base_url}])
                    mp = await mem_ctx.new_page()
                    await mp.goto(f"{base_url}/memories", wait_until="networkidle")
                    await mp.wait_for_selector("#memList .card button", timeout=8000)
                    await mp.screenshot(path=str(SCREENS_DIR / "memory.png"), full_page=True)
                    await mp.set_viewport_size({"width": 390, "height": 844})
                    await mp.screenshot(path=str(SCREENS_DIR / "memory_mobile.png"), full_page=True)

                    await mp.set_viewport_size({"width": 1280, "height": 800})
                    await mp.goto(f"{base_url}/privacy", wait_until="networkidle")
                    await mp.screenshot(path=str(SCREENS_DIR / "privacy.png"), full_page=True)
                    await mp.set_viewport_size({"width": 390, "height": 844})
                    await mp.screenshot(path=str(SCREENS_DIR / "privacy_mobile.png"), full_page=True)
                    await mem_ctx.close()
                finally:
                    await b_a.close()
                    await b_b.close()
        finally:
            await runner.cleanup()

    end_usage = usage.summarize_usage(cfg_base.usage_path, starting_credits=cfg_base.starting_credits)
    delta = round(end_usage.today_credits - start_cr, 4)
    print(f"M42 screenshots complete! credits_delta={delta:.4f} (cap 0.60)", flush=True)
    print("[USAGE]", end_usage.format_line(), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
