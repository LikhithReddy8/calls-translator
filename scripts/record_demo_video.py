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
                caller_href = await sp.get_attribute("#callerLink", "href")
                callee_href = await sp.get_attribute("#calleeLink", "href")
                room_id = caller_href.split("/call/")[1].split("?")[0]
                urls = {"caller": base + caller_href, "callee": base + callee_href}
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

                # Save Call Memory + voice recap (v2 outro segment, keeping total <= 60s).
                mem_browser = await p.chromium.launch(headless=True)
                mem_view = {"width": VIEW["width"] * 2 + 20, "height": VIEW["height"]}
                mem_ctx = await mem_browser.new_context(
                    viewport=mem_view, record_video_dir=str(tdp / "vid_mem"), record_video_size=mem_view
                )
                mem_vid_t0 = time.monotonic()
                mem_page = await mem_ctx.new_page()
                await mem_page.goto(base, wait_until="networkidle")
                mem_resp = await mem_page.evaluate(
                    """async (rid) => {
                        const r = await fetch(`/api/rooms/${encodeURIComponent(rid)}/memory`, { method: 'POST' });
                        return await r.json();
                    }""",
                    room_id,
                )
                recap_url = (mem_resp.get("memory") or {}).get("recap_audio_url")
                recap_pcm = b""
                if recap_url:
                    import base64
                    wav_b64 = await mem_page.evaluate(
                        """async (u) => {
                            const buf = new Uint8Array(await (await fetch(u)).arrayBuffer());
                            let s = ''; for (let i = 0; i < buf.length; i++) s += String.fromCharCode(buf[i]);
                            return btoa(s);
                        }""",
                        recap_url,
                    )
                    raw_wav = base64.b64decode(wav_b64)
                    if raw_wav[:4] == b"RIFF":
                        import io
                        with wave.open(io.BytesIO(raw_wav), "rb") as wf:
                            recap_pcm = wf.readframes(wf.getnframes())
                recap_dur_s = min(16.0, max(7.0, (len(recap_pcm) / float(RATE * BPS)) + 1.5)) if recap_pcm else 7.0
                await mem_page.goto(f"{base}/memories", wait_until="networkidle")
                mem_lead = max(0.0, time.monotonic() - mem_vid_t0)
                await asyncio.sleep(recap_dur_s)
                mem_video = mem_page.video
                await mem_ctx.close()
                video_paths["memory"] = Path(await mem_video.path())
                await mem_browser.close()
        finally:
            await runner.cleanup()

        print(f"bubbles={bubbles} chips={chips} recap_s={recap_dur_s:.1f} received_frames={ {r: len(v) for r, v in received.items()} }")
        if errors:
            print("JS errors:", errors)

        # Soundtrack: original voices + translated audio, followed by Call Memory voice recap.
        track = bytearray()
        for role in ("caller", "callee"):
            place(track, 0.0, mic_track(role))
            for t, pcm in received[role]:
                place(track, t, pcm)
        lead = 1.2
        call_dur = TOTAL_S - lead
        if recap_pcm:
            place(track, call_dur + 0.5, recap_pcm)
        audio = tdp / "soundtrack.wav"
        write_wav(audio, bytes(track))

        out = OUT_DIR / "demo_draft.mp4"
        call_mp4 = tdp / "call_part.mp4"
        mem_mp4 = tdp / "mem_part.mp4"
        total_out_dur = min(58.0, call_dur + recap_dur_s)
        mem_clip_dur = max(4.0, total_out_dur - call_dur)

        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-ss", f"{lead}", "-t", f"{call_dur:.2f}", "-i", str(video_paths["caller"]),
            "-ss", f"{lead}", "-t", f"{call_dur:.2f}", "-i", str(video_paths["callee"]),
            "-filter_complex",
            "[0:v]pad=iw+20:ih:0:0:color=0xF4F7F7[l];[l][1:v]hstack=inputs=2,fps=25,format=yuv420p[v]",
            "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-an", str(call_mp4),
        ], check=True)
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-ss", f"{mem_lead:.2f}", "-t", f"{mem_clip_dur:.2f}", "-i", str(video_paths["memory"]),
            "-vf", f"scale={VIEW['width']*2+20}:{VIEW['height']},fps=25,format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-an", str(mem_mp4),
        ], check=True)
        concat_list = tdp / "concat.txt"
        concat_list.write_text(f"file '{call_mp4}'\nfile '{mem_mp4}'\n", encoding="utf-8")
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-i", str(audio),
            "-map", "0:v", "-map", "1:a",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
            "-t", f"{total_out_dur:.2f}", "-shortest", str(out),
        ], check=True)
        poster = OUT_DIR / "demo_draft_poster.png"
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-ss", "18", "-i", str(out), "-frames:v", "1", str(poster),
        ], check=True)
        print(f"Saved {out} ({out.stat().st_size // 1024} KB, ~{total_out_dur:.1f}s)")
        print("[USAGE]", usage.summarize_usage(cfg.usage_path).format_line())
    return 0 if all(bubbles.values()) and not errors else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
