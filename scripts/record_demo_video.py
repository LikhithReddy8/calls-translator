"""Record a draft demo video of a real 4-turn translated call (fallback for the judges' video).

Two real headless Chrome "phones" (caller = English, callee = Kannada) join one room through the actual UI.
Each fake mic plays its speaker's lines at scripted times. Playwright records both screens, and the translated
audio each phone receives (16 kHz PCM16 over the room WebSocket) is captured with timestamps. ffmpeg then
puts the two phones side by side and mixes a soundtrack of the original voices plus the translated voices
exactly when they played.

Cost: ~4 live turns (STT + translation + TTS), roughly ₹0.3–0.5. The source clips are the committed demo_assets/.

Usage (from the app/ directory):
    set -a && . ../spikes/.env && set +a && python3 scripts/record_demo_video.py
Output: docs/video/demo_draft.mp4
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

from aiohttp import web
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
from calls_translator import config, server, usage  # noqa: E402

RATE = 16000
BPS = 2  # bytes per sample (PCM16 mono)
DEMO = APP_DIR / "demo_assets"
OUT_DIR = APP_DIR / "docs" / "video"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
VIEW = {"width": 390, "height": 844}

# (start_second_on_timeline, role, clip). Gaps leave room for translation + playback + echo gate.
SCRIPT = [
    (1.0, "caller", "demo_02_caller_en"),   # "Did you take your Dolo 650 after lunch?"
    (9.0, "callee", "demo_01_callee_kn"),   # "ಹೌದು ಮಗೂ, ಈಗ ತಿಂದೆ. BP ಚೆನ್ನಾಗಿದೆ."
    (17.0, "caller", "demo_03_caller_en"),  # "Thatha, Amma said she will bring Metformin…"
    (27.0, "callee", "demo_04_callee_kn"),  # "ಸರಿ ಮಗೂ, ಭಾನುವಾರ ಮತ್ತೆ phone ಮಾಡು."
]
TOTAL_S = 38.0


def read_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wf:
        assert wf.getframerate() == RATE and wf.getnchannels() == 1 and wf.getsampwidth() == BPS, path
        return wf.readframes(wf.getnframes())


def write_wav(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(BPS)
        wf.setframerate(RATE)
        wf.writeframes(pcm)


def place(track: bytearray, start_s: float, pcm: bytes) -> None:
    """Mix pcm into track at start_s (sample-wise add with clipping)."""
    import array

    off = int(start_s * RATE) * BPS
    need = off + len(pcm)
    if need > len(track):
        track.extend(b"\x00" * (need - len(track)))
    dst = array.array("h", bytes(track[off:need]))
    src = array.array("h", pcm)
    for i in range(len(src)):
        v = dst[i] + src[i]
        dst[i] = 32767 if v > 32767 else (-32768 if v < -32768 else v)
    track[off:need] = dst.tobytes()


def mic_track(role: str) -> bytes:
    track = bytearray(int(TOTAL_S * RATE) * BPS)
    for start, r, clip in SCRIPT:
        if r == role:
            place(track, start, read_pcm(DEMO / f"{clip}.wav"))
    return bytes(track)


async def main() -> int:
    if not shutil.which("ffmpeg"):
        print("ffmpeg not found (brew install ffmpeg)")
        return 2
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        mic = {r: tdp / f"{r}_mic.wav" for r in ("caller", "callee")}
        for r, p in mic.items():
            write_wav(p, mic_track(r))

        app = server.create_app(cfg)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"

        received: dict[str, list[tuple[float, bytes]]] = {"caller": [], "callee": []}
        t_zero: dict[str, float] = {}
        errors: list[str] = []

        def monitor(page, role):
            page.on("pageerror", lambda e: errors.append(f"{role}: {e}"))

            def on_ws(ws):
                def on_frame(payload):
                    if isinstance(payload, (bytes, bytearray)) and role in t_zero:
                        received[role].append((time.monotonic() - t_zero[role], bytes(payload)))
                ws.on("framereceived", on_frame)
            page.on("websocket", on_ws)

        try:
            async with async_playwright() as p:
                def launch(wav: Path):
                    return p.chromium.launch(
                        executable_path=CHROME if Path(CHROME).is_file() else None,
                        headless=True,
                        args=[
                            "--use-fake-ui-for-media-stream",
                            "--use-fake-device-for-media-stream",
                            f"--use-file-for-fake-audio-capture={wav}%noloop",
                            "--autoplay-policy=no-user-gesture-required",
                            "--no-sandbox",
                        ],
                    )

                # Create the room first (unrecorded), so the videos open straight on the call screens.
                setup_browser = await p.chromium.launch(headless=True)
                sp = await (await setup_browser.new_context(viewport=VIEW)).new_page()
                await sp.goto(base, wait_until="networkidle")
                await sp.fill("#nameA", "Rohan")
                await sp.fill("#nameB", "Amma")
                await sp.click("button[type='submit']")
                await sp.wait_for_selector("#linksCard:not(.hidden)", timeout=5000)
                urls = {
                    "caller": base + await sp.get_attribute("#callerLink", "href"),
                    "callee": base + await sp.get_attribute("#calleeLink", "href"),
                }
                await setup_browser.close()

                browsers, ctxs, pages = {}, {}, {}
                for role in ("caller", "callee"):
                    browsers[role] = await launch(mic[role])
                    ctxs[role] = await browsers[role].new_context(
                        viewport=VIEW, record_video_dir=str(tdp / f"vid_{role}"), record_video_size=VIEW
                    )
                    pages[role] = await ctxs[role].new_page()
                    monitor(pages[role], role)
                for role in ("caller", "callee"):
                    await pages[role].goto(urls[role], wait_until="networkidle")
                # Join both at (almost) the same instant; the fake mic files start playing on capture start.
                await asyncio.gather(*(pages[r].click("#joinBtn") for r in ("caller", "callee")))
                for role in ("caller", "callee"):
                    t_zero[role] = time.monotonic()
                await asyncio.sleep(TOTAL_S)

                chips = {r: (await pages[r].locator("#latencyChip").text_content() or "").strip() for r in pages}
                bubbles = {r: await pages[r].locator("#captions .bubble").count() for r in pages}
                video_paths = {}
                for role in ("caller", "callee"):
                    video = pages[role].video
                    await ctxs[role].close()
                    video_paths[role] = Path(await video.path())
                    await browsers[role].close()
        finally:
            await runner.cleanup()

        print(f"bubbles={bubbles} chips={chips} received_frames={ {r: len(v) for r, v in received.items()} }")
        if errors:
            print("JS errors:", errors)

        # Soundtrack: original voices (from the mic tracks) + translated audio at the moment each phone got it.
        # The video timeline starts at page creation, slightly before t_zero; lead-in = navigation + join time.
        track = bytearray()
        for role in ("caller", "callee"):
            place(track, 0.0, mic_track(role))
            for t, pcm in received[role]:
                place(track, t, pcm)
        audio = tdp / "soundtrack.wav"
        write_wav(audio, bytes(track))

        out = OUT_DIR / "demo_draft.mp4"
        lead = 1.2  # approx seconds of page load before join; trimmed so audio and video line up
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-ss", f"{lead}", "-i", str(video_paths["caller"]),
            "-ss", f"{lead}", "-i", str(video_paths["callee"]),
            "-i", str(audio),
            "-filter_complex",
            "[0:v]pad=iw+20:ih:0:0:color=0xF4F7F7[l];[l][1:v]hstack=inputs=2,format=yuv420p[v]",
            "-map", "[v]", "-map", "2:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k", "-shortest", str(out),
        ]
        subprocess.run(cmd, check=True)
        print(f"Saved {out} ({out.stat().st_size // 1024} KB)")
        print("[USAGE]", usage.summarize_usage(cfg.usage_path).format_line())
    return 0 if all(bubbles.values()) and not errors else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
