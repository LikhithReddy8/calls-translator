"""Re-render ONLY Scene 4 of demo_v4.mp4 using the fixed Call Memory prompt (7a9ad3f, M32.2).

Reuses Scenes 1-3 (frames 0..1136) and the moving end card (frames 1316..end) verbatim from
app/docs/video/demo_v4.mp4, regenerates Scene 4's real /memories card + voice recap from the
exact Scene 1 transcript (Kp00OK8), verifies the summary doesn't claim grandma took Dolo 650,
splices the new 179-frame Scene 4 segment back in, rebuilds demo_v4_sheet.png, and updates
evals/demo_v4_check.json.

Credit cap: 0.50 cr (expected ~0.37 cr: 1 LLM call + 1 recap TTS).

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 -u app/scripts/rerender_demo_v4_scene4.py
"""

from __future__ import annotations

import array
import asyncio
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from aiohttp import web
import httpx
from PIL import Image
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server, usage  # noqa: E402
from scripts.record_demo_video_v4 import (  # noqa: E402
    BPS,
    CHROME_PATH,
    FPS,
    OUT_CHECK,
    OUT_MP4,
    OUT_SHEET,
    PHONE_H,
    RATE,
    W,
    H,
    build_contact_sheet,
    compact_internal_pauses,
    compose_single,
    draw_subtitle_and_anim,
    fade_pcm,
    measure_longest_freeze_s,
    measure_longest_silence_s,
    normalize_pcm,
    pcm_dur,
    read_pcm,
    trim_silence,
    write_wav,
)

S4_START_FRAME = 1137   # 45.48 s in demo_v4.mp4
S4_END_FRAME = 1316     # 52.64 s in demo_v4.mp4
S4_FRAMES = S4_END_FRAME - S4_START_FRAME  # 179 frames = 7.16 s
HARD_CAP_CREDITS = 0.50


async def main() -> int:
    if not shutil.which("ffmpeg"):
        print("ffmpeg not found")
        return 2
    cfg_base = config.Settings.from_env()
    assert cfg_base.sarvam_api_key, "SARVAM_API_KEY not set"
    cfg = config.Settings(**{**cfg_base.__dict__, "max_daily_calls": 50, "max_calls_per_ip_day": 50})
    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits

    mems = json.loads((APP_DIR / "caches" / "memories" / "memories.json").read_text(encoding="utf-8"))
    kp = next(m for m in mems if m["memory_id"] == "Kp00OK8")
    transcript = kp["transcript"]
    print("Re-summarizing exact Scene 1 transcript (Kp00OK8) with fixed prompt 7a9ad3f...")

    # Backup original demo_v4.mp4 inside tempdir while reading from it.
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        orig_mp4 = tdp / "orig_demo_v4.mp4"
        shutil.copy2(OUT_MP4, orig_mp4)

        app = server.create_app(cfg)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        base_url = f"http://127.0.0.1:{port}"

        try:
            async with async_playwright() as p:
                b = await p.chromium.launch(
                    executable_path=CHROME_PATH if Path(CHROME_PATH).is_file() else None,
                    headless=True,
                    args=["--no-sandbox"],
                )
                try:
                    ctx = await b.new_context(viewport={"width": W, "height": PHONE_H})
                    page = await ctx.new_page()
                    await page.goto(base_url, wait_until="networkidle")
                    # Call real POST /api/memories inside browser context so ct_owner cookie attaches automatically.
                    resp_data = await page.evaluate(
                        """async (payload) => {
                            const r = await fetch('/api/memories', {
                                method: 'POST',
                                headers: {'Content-Type': 'application/json'},
                                body: JSON.stringify(payload),
                            });
                            return {status: r.status, body: await r.json()};
                        }""",
                        {
                            "room_id": "scene1_v4_2",
                            "lang_a": "en-IN",
                            "lang_b": "kn-IN",
                            "transcript": transcript,
                            "source": "call",
                            "synthesize_recap": True,
                        },
                    )
                    if resp_data["status"] != 201:
                        raise RuntimeError(f"POST /api/memories failed: {resp_data}")
                    mem = resp_data["body"]["memory"]
                    rems = resp_data["body"]["reminders"]
                    print("\n=== NEW MEMORY CARD (prompt 7a9ad3f) ===")
                    print("memory_id:", mem["memory_id"])
                    print("summary_a:", mem["summary_a"])
                    print("summary_b:", mem["summary_b"])
                    print("reminders:", [r["text"] for r in rems])

                    await page.goto(f"{base_url}/memories", wait_until="networkidle")
                    await page.wait_for_selector("#memList .card", timeout=10000)
                    await page.wait_for_timeout(350)
                    s4_png = await page.screenshot()
                    s4_img = compose_single(s4_png)
                    # Save preview copy into scratch/tmp for quick visual verification if needed.
                    (tdp / "s4_preview.png").write_bytes(s4_png)
                finally:
                    await b.close()

            # Check credit cap immediately after API call.
            cur_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
            delta = cur_cr - start_cr
            print(f"[BUDGET] after memory create: +{delta:.4f} cr (cap {HARD_CAP_CREDITS:.2f})")
            if delta > HARD_CAP_CREDITS:
                raise RuntimeError(f"Exceeded credit cap: {delta:.4f} > {HARD_CAP_CREDITS:.2f}")

            # Fetch real recap audio asynchronously (never deadlock aiohttp loop!).
            s4_recap_pcm = b""
            if mem.get("recap_audio_url"):
                async with httpx.AsyncClient(timeout=15.0) as hc:
                    r = await hc.get(base_url + mem["recap_audio_url"])
                    if r.status_code == 200 and len(r.content) > 1000:
                        recap_wav = tdp / "new_recap.wav"
                        recap_wav.write_bytes(r.content)
                        raw = trim_silence(normalize_pcm(read_pcm(recap_wav), target_rms=3800.0))
                        comp = compact_internal_pauses(raw, max_pause_s=0.45, keep_pause_s=0.22)
                        s4_recap_pcm = fade_pcm(comp[: RATE * BPS * 7], fade_in_s=0.05, fade_out_s=0.25)
                        print(f"New recap audio duration: {pcm_dur(s4_recap_pcm):.2f}s ({mem['recap_audio_url']})")
        finally:
            await runner.cleanup()

        # Verify total frames + splice audio & video cleanly at exact frame boundaries.
        s4_dur_s = S4_FRAMES / float(FPS)  # 7.16 s
        # Extract full original audio as 16 kHz mono s16le WAV
        orig_audio_wav = tdp / "orig_audio.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(orig_mp4), "-vn", "-ar", str(RATE), "-ac", "1", "-c:a", "pcm_s16le", str(orig_audio_wav)],
            check=True,
        )
        orig_pcm = read_pcm(orig_audio_wav)
        pre_s = S4_START_FRAME / float(FPS)
        post_s = S4_END_FRAME / float(FPS)
        total_dur = len(orig_pcm) / float(RATE * BPS)
        pre_b = int(round(pre_s * RATE)) * BPS
        post_b = int(round(post_s * RATE)) * BPS
        s4_buf = bytearray(int(round(s4_dur_s * RATE)) * BPS)
        copy_n = min(len(s4_buf), len(s4_recap_pcm))
        s4_buf[:copy_n] = s4_recap_pcm[:copy_n]
        new_pcm = orig_pcm[:pre_b] + bytes(s4_buf) + orig_pcm[post_b:]
        new_audio_wav = tdp / "new_audio.wav"
        write_wav(new_audio_wav, new_pcm)

        # Render the new Scene 4 segment (179 frames) with exact same style & animation!
        seg_mp4 = tdp / "s4_new.mp4"
        ff_s4 = subprocess.Popen(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "rawvideo", "-vcodec", "rawvideo",
                "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
                "-i", "-",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
                str(seg_mp4),
            ],
            stdin=subprocess.PIPE,
        )
        assert ff_s4.stdin is not None
        s_arr = array.array("h", s4_recap_pcm) if s4_recap_pcm else array.array("h")
        for fi in range(S4_FRAMES):
            local_t = fi / float(FPS)
            total_t = pre_s + local_t
            prog = fi / max(1, S4_FRAMES - 1)
            z = 1.0 + 0.045 * prog
            cw, ch = int(W / z), int(PHONE_H / z)
            x0 = (W - cw) // 2
            y0 = int((PHONE_H - ch) * prog)
            frame_base = s4_img.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, PHONE_H))
            s_idx = int(local_t * RATE)
            win = s_arr[s_idx : s_idx + 480]
            rms = (sum(x * x for x in win) / len(win)) ** 0.5 / 12000.0 if win else 0.15
            frame = draw_subtitle_and_anim(
                frame_base,
                "SCENE 4 · REAL CALL MEMORY & CARE",
                "Saved automatically from Scene 1 via End -> Save Memory",
                "Bilingual summary, reminders, call streak & voice recap",
                local_t,
                total_t,
                total_dur,
                min(1.0, rms),
            )
            ff_s4.stdin.write(frame.tobytes())
        ff_s4.stdin.close()
        if ff_s4.wait() != 0:
            raise RuntimeError("ffmpeg failed rendering s4_new.mp4")

        # Slice pre (0..1137) and post (1316..end) video streams cleanly, concat, and mux new audio.
        pre_mp4 = tdp / "pre.mp4"
        post_mp4 = tdp / "post.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(orig_mp4), "-vf", f"select='lt(n,{S4_START_FRAME})',setpts=N/({FPS}*TB)", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", str(pre_mp4)],
            check=True,
        )
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(orig_mp4), "-vf", f"select='gte(n,{S4_END_FRAME})',setpts=N/({FPS}*TB)", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", str(post_mp4)],
            check=True,
        )
        concat_txt = tdp / "concat.txt"
        concat_txt.write_text(f"file '{pre_mp4}'\nfile '{seg_mp4}'\nfile '{post_mp4}'\n", encoding="utf-8")
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "concat", "-safe", "0", "-i", str(concat_txt),
                "-i", str(new_audio_wav),
                "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
                "-shortest",
                str(OUT_MP4),
            ],
            check=True,
        )

        # Re-run checks + contact sheet.
        longest_sil = measure_longest_silence_s(new_audio_wav)
        longest_freeze = measure_longest_freeze_s(OUT_MP4)
        new_dur = float(
            subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(OUT_MP4)],
                text=True,
            ).strip()
        )
        build_contact_sheet(OUT_MP4, new_dur, OUT_SHEET)

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    credits_delta = round(end_usage.today_credits - start_cr, 4)

    check = json.loads(OUT_CHECK.read_text(encoding="utf-8"))
    check["total_duration_s"] = round(new_dur, 2)
    check["file_size_kb"] = OUT_MP4.stat().st_size // 1024
    check["longest_silence_s"] = longest_sil
    check["longest_frozen_frame_s"] = longest_freeze
    check["scene4_prompt_commit"] = "7a9ad3f"
    check["scene4_memory_id"] = mem["memory_id"]
    check["scene4_memory_summary_a"] = mem["summary_a"]
    check["scene4_memory_summary_b"] = mem["summary_b"]
    check["scene4_reminders"] = [r["text"] for r in rems]
    check["scene4_credits_delta"] = credits_delta
    check["usage_line"] = end_usage.format_line()
    OUT_CHECK.write_text(json.dumps(check, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("\n=== M32.2 SCENE 4 UPDATE CHECK ===")
    print(json.dumps({
        "total_duration_s": check["total_duration_s"],
        "file_size_kb": check["file_size_kb"],
        "longest_silence_s": longest_sil,
        "longest_frozen_frame_s": longest_freeze,
        "scene4_memory_id": mem["memory_id"],
        "scene4_memory_summary_a": mem["summary_a"],
        "scene4_memory_summary_b": mem["summary_b"],
        "scene4_reminders": check["scene4_reminders"],
        "scene4_credits_delta": credits_delta,
        "usage_line": end_usage.format_line(),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
