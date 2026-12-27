"""M198 (zero API): Two-browser Playwright integration test over stubbed STT/TTS/LLM/Clone.

Covers in one live two-socket call:
1. Simultaneous own-voice consent (caller Yes + callee No) keeps caller's revoke button
   visible, and real callee reconnect does not re-prompt #ownVoiceAsk.
2. Stray POST /api/rooms/{id}/decline after answer returns 409 and leaves caller live.
3. Error toast split: caller sees raw server message; elder sees localized ui.callError.
4. Mid-turn CloneTTSStream failure resets callee to Listening, reverts #aiVoiceBadge to
   aiVoice, shows unavailable copy, and drops the broken clone stream.
5. DROP (caller page.close(), no hang-up button) flushes an incomplete pending fragment
   so callee still renders its caption.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from aiohttp import web
import pytest
pytest.importorskip("playwright")  # skip (not error) when Playwright is missing, even if the file is named on the command line
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402


_FAKE_MEDIA_INIT = """
  window.AudioContext = class FakeAC {
    constructor() { this.sampleRate = 16000; this.state = 'running'; this.currentTime = 0; this.destination = {}; }
    async resume() {}
    async close() {}
    async decodeAudioData() { return { duration: 0.1 }; }
    createOscillator() { return { type: '', frequency: { setValueAtTime() {} }, connect() {}, start() {}, stop() {} }; }
    createGain() { return { gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {} }; }
    createBuffer(c, l, r) { return { duration: l / r, copyToChannel() {} }; }
    createBufferSource() { return { buffer: null, connect() {}, start() {}, stop() {} }; }
    createMediaStreamSource() { return { connect() {}, disconnect() {} }; }
    createScriptProcessor() {
      const node = {
        connect() {
          window.__proc = node;
          setTimeout(() => {
            if (node.onaudioprocess) {
              const ch = new Float32Array(2048);
              for (let i = 0; i < ch.length; i++) ch[i] = 0.01;
              node.onaudioprocess({ inputBuffer: { getChannelData: () => ch } });
            }
          }, 100);
        },
        disconnect() {},
        onaudioprocess: null,
      };
      return node;
    }
  };
  Object.defineProperty(navigator, 'mediaDevices', {
    value: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) },
  });
"""


class TestTwoBrowserM198PW(unittest.TestCase):
    def test_two_browser_consent_409_error_split_clone_fail_and_drop_flush(self):
        stt_queues: dict[str, asyncio.Queue] = {}
        stt_connected: list[str] = []
        clone_stream_calls = {"n": 0}
        clone_closed = {"n": 0}

        class _QueuedSTT:
            def __init__(self, _settings, lang_code: str, **_kw) -> None:
                self._lang = lang_code
                self._q: asyncio.Queue = stt_queues.setdefault(lang_code, asyncio.Queue())
                self._ws = object()

            async def connect(self) -> None:
                stt_connected.append(self._lang)

            async def send_audio(self, _data: bytes) -> None:
                return None

            async def finish(self) -> None:
                return None

            def flush_usage(self, note: str = "") -> None:
                return None

            async def close(self, note: str = "") -> None:
                return None

            async def events(self):
                while True:
                    ev = await self._q.get()
                    if ev is None:
                        yield {"event": "session.end"}
                        return
                    yield ev

        class _StdTTS:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def stream_text(self, _text, on_chunk, **_kw):
                await on_chunk(b"\x01\x02" * 80, 5.0)
                return 160, 10.0

            async def close(self) -> None:
                return None

        class _FailMidTurnClone:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def stream_text(self, _text, _on_chunk, **_kw):
                clone_stream_calls["n"] += 1
                raise RuntimeError("clone stream dropped")

            async def close(self) -> None:
                clone_closed["n"] += 1

        class _FakeLLM:
            def __init__(self, *_a, **_kw) -> None:
                pass

            async def warm_route(self, *_a, **_kw) -> None:
                return None

            async def stream_clauses(self, src_text, _sl, _tl, *, on_clause, **_kw):
                out = f"TR({src_text})"
                await on_clause(out, 10.0)
                return out, 10.0, 15.0, []

            async def close(self) -> None:
                return None

        async def run():
            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.server.StreamingLLMTranslator", _FakeLLM), \
                 patch("calls_translator.room.PersistentSTTStream", _QueuedSTT), \
                 patch("calls_translator.room.PersistentTTSStream", _StdTTS), \
                 patch("calls_translator.room.CloneTTSStream", _FailMidTurnClone):
                cfg = config.Settings(
                    sarvam_api_key="",
                    host="127.0.0.1",
                    port=0,
                    vad_silence_ms=200,
                    echo_hangover_ms=250,
                    speculative_min_stable=2,
                    enable_speculative=False,
                    enable_clause_tts=True,
                    translator_engine="llm_stream",
                    utterance_merge_ms=2500,
                    max_call_seconds=180,
                    max_daily_calls=20,
                    max_calls_per_ip_day=20,
                    demo_disabled=False,
                    usage_path=Path(td) / "usage.jsonl",
                    cache_dir=Path(td) / "caches",
                )
                app = server.create_app(cfg)
                runner = web.AppRunner(app)
                await runner.setup()
                site = web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
                try:
                    async with async_playwright() as p:
                        browser = await p.chromium.launch(headless=True)
                        try:
                            caller_ctx = await browser.new_context(viewport={"width": 390, "height": 844})
                            callee_ctx = await browser.new_context(viewport={"width": 390, "height": 844})
                            await caller_ctx.add_init_script(_FAKE_MEDIA_INIT)
                            await callee_ctx.add_init_script(_FAKE_MEDIA_INIT)
                            try:
                                r = await caller_ctx.request.post(
                                    f"{base}/api/rooms",
                                    data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": True},
                                )
                                self.assertEqual(r.status, 201)
                                rid = (await r.json())["room_id"]
                                room = app[server.MANAGER_KEY].get(rid)
                                self.assertIsNotNone(room)

                                caller = await caller_ctx.new_page()
                                callee = await callee_ctx.new_page()
                                await caller.goto(f"{base}/call/{rid}?role=caller", wait_until="domcontentloaded")
                                await callee.goto(f"{base}/call/{rid}?role=callee&lang=kn-IN", wait_until="domcontentloaded")
                                await callee.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)
                                kn = await callee.evaluate("() => window.CT_GET_LOCALE('kn-IN')")

                                await caller.locator("#joinBtn").click()
                                await callee.locator("#answerBtn").click()
                                await caller.locator("#activeControls").wait_for(state="visible", timeout=5000)
                                await callee.locator("#activeControls").wait_for(state="visible", timeout=5000)

                                # Wait for both sockets and caller's STT loop to start from fake PCM frame
                                for _ in range(60):
                                    if "caller" in room.sockets and "callee" in room.sockets and "en-IN" in stt_connected:
                                        break
                                    await asyncio.sleep(0.05)
                                self.assertIn("caller", room.sockets)
                                self.assertIn("callee", room.sockets)
                                self.assertIn("en-IN", stt_connected)

                                # (1) Caller Yes + Callee No -> caller #ownVoiceOff stays visible; callee reconnect skips #ownVoiceAsk
                                await caller.locator("#ownVoiceYes").click()
                                await caller.locator("#ownVoiceOff").wait_for(state="visible", timeout=5000)
                                await callee.locator("#peerOwnVoiceNote").wait_for(state="visible", timeout=5000)

                                await callee.locator("#ownVoiceNo").click()
                                await callee.locator("#ownVoiceAsk").wait_for(state="hidden", timeout=5000)
                                await asyncio.sleep(0.15)
                                self.assertTrue(await caller.locator("#ownVoiceOff").is_visible())

                                old_callee_ws = room.sockets["callee"]
                                await old_callee_ws.close()
                                for _ in range(80):
                                    cur = room.sockets.get("callee")
                                    if cur is not None and cur is not old_callee_ws:
                                        break
                                    await asyncio.sleep(0.05)
                                self.assertIsNot(room.sockets.get("callee"), old_callee_ws)
                                await asyncio.sleep(0.15)
                                self.assertTrue(await callee.locator("#ownVoiceAsk").is_hidden())

                                # (2) Stray POST /decline after answer -> 409, caller undisturbed
                                r_dec = await caller_ctx.request.post(f"{base}/api/rooms/{rid}/decline")
                                self.assertEqual(r_dec.status, 409)
                                self.assertFalse(room.declined)
                                self.assertTrue(await caller.locator("#activeControls").is_visible())

                                # (3) Error toast split: caller keeps specific text, elder gets localized ui.callError
                                await room.send_json("caller", {"type": "error", "message": "SPECIFIC_CALLER_ERR"})
                                await caller.wait_for_function(
                                    "() => document.getElementById('toast').textContent.includes('SPECIFIC_CALLER_ERR')",
                                    timeout=5000,
                                )
                                await room.send_json("callee", {"type": "error", "message": "INTERNAL_RAW_ERR"})
                                await callee.wait_for_function(
                                    "(txt) => document.getElementById('toast').textContent.trim() === txt",
                                    arg=kn["callError"],
                                    timeout=5000,
                                )
                                self.assertNotIn("INTERNAL_RAW_ERR", await callee.locator("#toast").text_content() or "")

                                # (4) Mid-turn CloneTTSStream failure -> recovery + badge revert + unavailable copy + stream dropped
                                room.voice_refs["caller"] = b"RIFFfakewav"
                                stt_queues["en-IN"].put_nowait({"event": "transcript.final", "text": "First cloned line."})
                                await caller.wait_for_function(
                                    "() => document.getElementById('toast').textContent.includes('Could not deliver that line.')",
                                    timeout=5000,
                                )
                                await callee.wait_for_function(
                                    "(txt) => document.getElementById('peerOwnVoiceText').textContent.trim() === txt",
                                    arg=kn["ownVoicePeerUnavailable"],
                                    timeout=5000,
                                )
                                await callee.wait_for_function(
                                    "(txt) => document.getElementById('stateText').textContent.trim() === txt",
                                    arg=kn["listening"],
                                    timeout=5000,
                                )
                                self.assertEqual(
                                    (await callee.locator("#aiVoiceBadge").text_content() or "").strip(),
                                    kn["aiVoice"],
                                )
                                self.assertEqual(clone_stream_calls["n"], 1)
                                self.assertEqual(clone_closed["n"], 1)
                                self.assertIn("caller", room.clone_failed)
                                self.assertNotIn("kn-IN|clone:caller", room.tts_streams)

                                # (5) DROP (close caller page, NO hang-up button) flushes pending incomplete fragment to callee
                                stt_queues["en-IN"].put_nowait({"event": "transcript.final", "text": "And take"})
                                await asyncio.sleep(0.15)
                                await caller.close()
                                # Release STT generator cleanly so finally: flushes pending_parts immediately
                                stt_queues["en-IN"].put_nowait(None)

                                await callee.wait_for_function(
                                    "() => document.getElementById('captions').textContent.includes('TR(And take)')",
                                    timeout=5000,
                                )
                                await callee.locator("#peerLeftBanner").wait_for(state="visible", timeout=5000)

                                await callee.close()
                            finally:
                                await caller_ctx.close()
                                await callee_ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())

    def test_elder_answers_first_speakerphone_wait_cue_and_mid_playback_leave(self):
        stt_queues: dict[str, asyncio.Queue] = {}
        stt_connected: list[str] = []
        stt_audio_frames: dict[str, int] = {"en-IN": 0, "kn-IN": 0}
        tts_cancelled = {"n": 0}

        class _QueuedSTT:
            def __init__(self, _settings, lang_code: str, **_kw) -> None:
                self._lang = lang_code
                self._q: asyncio.Queue = stt_queues.setdefault(lang_code, asyncio.Queue())
                self._ws = object()

            async def connect(self) -> None:
                stt_connected.append(self._lang)

            async def send_audio(self, _data: bytes) -> None:
                stt_audio_frames[self._lang] = stt_audio_frames.get(self._lang, 0) + 1

            async def finish(self) -> None:
                return None

            def flush_usage(self, note: str = "") -> None:
                return None

            async def close(self, note: str = "") -> None:
                self._q.put_nowait(None)

            async def events(self):
                while True:
                    ev = await self._q.get()
                    if ev is None:
                        yield {"event": "session.end"}
                        return
                    yield ev

        class _StubLLM:
            def __init__(self, _settings, _fallback) -> None:
                pass

            async def warm_route(self, *_a, **_kw) -> None:
                return None

            async def stream_clauses(self, text: str, src: str, tgt: str, on_clause, **_kw):
                out = f"TR({text})"
                await on_clause(out, 12.0)
                return out, 12.0, 15.0, []

            async def close(self) -> None:
                return None

        class _StubTr:
            def __init__(self, *_a, **_kw) -> None:
                pass

            async def close(self) -> None:
                return None

        class _SlowStubTTS:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def stream_text(self, _text: str, on_chunk, **_kw):
                await on_chunk(b"\x00\x01" * 320, 10.0)
                try:
                    await asyncio.sleep(5)
                except asyncio.CancelledError:
                    tts_cancelled["n"] += 1
                    raise
                return 640, 10.0

            async def close(self) -> None:
                return None

        async def run() -> None:
            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _QueuedSTT), \
                 patch("calls_translator.room.PersistentTTSStream", _SlowStubTTS), \
                 patch("calls_translator.server.StreamingLLMTranslator", _StubLLM), \
                 patch("calls_translator.server.TranslateClient", _StubTr):
                cfg = config.Settings(
                    sarvam_api_key="dummy",
                    host="127.0.0.1",
                    port=0,
                    vad_silence_ms=200,
                    echo_hangover_ms=250,
                    speculative_min_stable=2,
                    enable_speculative=False,
                    enable_clause_tts=True,
                    translator_engine="llm_stream",
                    utterance_merge_ms=600,
                    max_call_seconds=180,
                    max_daily_calls=20,
                    max_calls_per_ip_day=20,
                    demo_disabled=False,
                    usage_path=Path(td) / "usage.jsonl",
                    cache_dir=Path(td) / "caches",
                )
                app = server.create_app(cfg)
                runner = web.AppRunner(app)
                await runner.setup()
                site = web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
                try:
                    async with async_playwright() as p:
                        browser = await p.chromium.launch(headless=True)
                        caller_ctx = await browser.new_context(viewport={"width": 390, "height": 844})
                        callee_ctx = await browser.new_context(viewport={"width": 390, "height": 844})
                        await caller_ctx.add_init_script(_FAKE_MEDIA_INIT)
                        await callee_ctx.add_init_script(_FAKE_MEDIA_INIT)
                        try:
                            r = await caller_ctx.request.post(
                                f"{base}/api/rooms",
                                data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": False},
                            )
                            self.assertEqual(r.status, 201)
                            rid = (await r.json())["room_id"]

                            # 1. Elder answers first -> waitingForJoin, 0 STT frames received on server
                            callee = await callee_ctx.new_page()
                            await callee.goto(f"{base}/call/{rid}?role=callee&lang=kn-IN", wait_until="domcontentloaded")
                            await callee.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)
                            kn = await callee.evaluate("() => window.CT_GET_LOCALE('kn-IN')")
                            await callee.locator("#answerBtn").click()
                            await callee.wait_for_function(
                                "(txt) => document.getElementById('stateText').textContent.trim() === txt",
                                arg=kn["waitingForJoin"],
                                timeout=5000,
                            )
                            await asyncio.sleep(0.2)
                            self.assertEqual(stt_audio_frames["kn-IN"], 0)
                            self.assertNotIn("kn-IN", stt_connected)

                            # 2. Caller joins -> both flip to Listening
                            caller = await caller_ctx.new_page()
                            await caller.goto(f"{base}/call/{rid}?role=caller", wait_until="domcontentloaded")
                            en = await caller.evaluate("() => window.CT_GET_LOCALE('en-IN')")
                            await caller.locator("#joinBtn").click()
                            await caller.wait_for_function(
                                "(txt) => document.getElementById('stateText').textContent.trim() === txt",
                                arg=en["listening"],
                                timeout=5000,
                            )
                            await callee.wait_for_function(
                                "(txt) => document.getElementById('stateText').textContent.trim() === txt",
                                arg=kn["listening"],
                                timeout=5000,
                            )

                            # 3. Caller speaks -> elder gets waitTurn during playback
                            await caller.evaluate("""() => {
                              if (window.__proc && window.__proc.onaudioprocess) {
                                const ch = new Float32Array(2048).fill(0.05);
                                window.__proc.onaudioprocess({ inputBuffer: { getChannelData: () => ch } });
                              }
                            }""")
                            for _ in range(40):
                                if "en-IN" in stt_connected:
                                    break
                                await asyncio.sleep(0.05)
                            self.assertIn("en-IN", stt_connected)
                            stt_queues["en-IN"].put_nowait({"event": "transcript.final", "text": "Take your medicine now."})
                            await callee.wait_for_function(
                                "(txt) => document.getElementById('stateText').textContent.trim() === txt",
                                arg=kn["waitTurn"],
                                timeout=5000,
                            )

                            # 4. Caller closes tab mid-playback -> elder sees the Kannada peer-left banner, and the caller's last
                            #    sentence keeps playing for the elder (the listener is still on the call; M253 only stops
                            #    voice for a listener who left)
                            await caller.close()
                            await callee.locator("#peerLeftBanner").wait_for(state="visible", timeout=5000)
                            self.assertEqual((await callee.locator("#peerLeftText").text_content() or "").strip(), kn["peerLeft"])
                            self.assertEqual((await callee.locator("#peerLeftHangupBtn").text_content() or "").strip(), kn["peerLeftHangup"])
                            self.assertEqual(tts_cancelled["n"], 0)
                            await callee.close()
                        finally:
                            await caller_ctx.close()
                            await callee_ctx.close()
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
