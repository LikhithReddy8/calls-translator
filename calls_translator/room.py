"""CallRoom state machine: dual-leg live translation with echo gating & ms HUD."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import secrets
import time
from typing import Dict, List, Optional

from aiohttp import web

from .config import Settings
from .languages import normalize_lang, uses_direct_stt_translate
from .pipeline import EchoGate, JudgeLimiter, LatencyTracker, SpeculativeTracker, TurnMetric
from .sarvam_client import PersistentSTTStream, PersistentTTSStream, SarvamAPIError, TranslateClient


@dataclass
class TranscriptEntry:
    ts: float
    role: str
    src_lang: str
    tgt_lang: str
    src_text: str
    tgt_text: str
    latency_ms: int

    def to_dict(self) -> dict:
        return {
            "ts": round(self.ts, 3),
            "role": self.role,
            "src_lang": self.src_lang,
            "tgt_lang": self.tgt_lang,
            "src_text": self.src_text,
            "tgt_text": self.tgt_text,
            "latency_ms": self.latency_ms,
        }


class CallRoom:
    """Two-party translated call room with generic caller/callee roles."""

    def __init__(
        self,
        room_id: str,
        lang_a: str,
        lang_b: str,
        settings: Settings,
        translator: TranslateClient,
        *,
        gate_mode: str = "aec+gate",
    ) -> None:
        self.room_id = room_id
        self.lang_a = normalize_lang(lang_a, allow_auto=False)
        self.lang_b = normalize_lang(lang_b, allow_auto=True)
        self.settings = settings
        self.translator = translator
        self.gate_mode = gate_mode
        self.created_at = time.time()
        self.started_at: Optional[float] = None
        self.ended = False

        self.sockets: Dict[str, web.WebSocketResponse] = {}
        self.echo_gates: Dict[str, EchoGate] = {
            "caller": EchoGate(settings.echo_hangover_ms),
            "callee": EchoGate(settings.echo_hangover_ms),
        }
        self.tts_streams: Dict[str, PersistentTTSStream] = {}
        self.transcript_log: List[TranscriptEntry] = []
        self.latency = LatencyTracker()
        self._tasks: List[asyncio.Task] = []

    def peer_role(self, role: str) -> str:
        return "callee" if role == "caller" else "caller"

    def leg_languages(self, speaker_role: str) -> tuple[str, str]:
        if speaker_role == "caller":
            target = self.lang_b if self.lang_b != "unknown" else "en-IN"
            return self.lang_a, target
        return self.lang_b, self.lang_a

    def resolved_info(self) -> dict:
        return {
            "room_id": self.room_id,
            "lang_a": self.lang_a,
            "lang_b": self.lang_b,
            "gate_mode": self.gate_mode,
            "participants": sorted(self.sockets.keys()),
            "transcript_count": len(self.transcript_log),
            "max_call_seconds": self.settings.max_call_seconds,
            "latency": self.latency.snapshot(),
            "ended": self.ended,
        }

    async def send_json(self, role: str, payload: dict) -> None:
        ws = self.sockets.get(role)
        if ws is not None and not ws.closed:
            try:
                await ws.send_json(payload)
            except Exception:
                pass

    async def broadcast_json(self, payload: dict) -> None:
        for role in list(self.sockets.keys()):
            await self.send_json(role, payload)

    async def send_audio(self, role: str, pcm_bytes: bytes) -> None:
        ws = self.sockets.get(role)
        if ws is not None and not ws.closed:
            try:
                await ws.send_bytes(pcm_bytes)
            except Exception:
                pass

    async def ensure_tts(self, lang_code: str) -> PersistentTTSStream:
        stream = self.tts_streams.get(lang_code)
        if stream is None:
            stream = PersistentTTSStream(self.settings, lang_code)
            await stream.connect()
            self.tts_streams[lang_code] = stream
        return stream

    async def close(self) -> None:
        if self.ended:
            return
        self.ended = True
        for t in self._tasks:
            if not t.done():
                t.cancel()
        for stream in list(self.tts_streams.values()):
            await stream.close()
        self.tts_streams.clear()

    async def handle_participant(self, role: str, ws: web.WebSocketResponse) -> None:
        """Serve one participant WebSocket for the duration of their call."""
        if role not in ("caller", "callee"):
            await ws.close(code=1008, message=b"role must be caller or callee")
            return

        self.sockets[role] = ws
        if self.started_at is None:
            self.started_at = time.monotonic()

        peer = self.peer_role(role)
        src_lang, tgt_lang = self.leg_languages(role)
        direct_mode = uses_direct_stt_translate(src_lang, tgt_lang)
        stt_mode = "translate" if direct_mode else "transcribe"

        # Pre-warm peer TTS WS sequentially to avoid burst WS close code 1003.
        try:
            await self.ensure_tts(tgt_lang)
        except Exception as exc:
            await self.send_json(role, {"type": "error", "message": f"TTS warmup error: {exc}"})

        await self.send_json(
            role,
            {
                "type": "ready",
                "room_id": self.room_id,
                "role": role,
                "src_lang": src_lang,
                "tgt_lang": tgt_lang,
                "direct_translate": direct_mode,
                "gate_mode": self.gate_mode,
                "max_call_seconds": self.settings.max_call_seconds,
                "targets_ms": {
                    "direct": self.settings.target_direct_ms,
                    "translate": self.settings.target_translate_ms,
                    "tts_ttfa": self.settings.target_tts_ttfa_ms,
                },
            },
        )
        await self.broadcast_json({"type": "participants", "roles": sorted(self.sockets.keys())})

        stt = PersistentSTTStream(self.settings, src_lang, mode=stt_mode)
        spec_tracker = SpeculativeTracker(min_stable=self.settings.speculative_min_stable)
        speech_end_at: Optional[float] = None
        last_audio_at: Optional[float] = None
        spec_in_flight: Optional[str] = None

        async def speak_to_peer(
            final_text: str,
            *,
            src_text: str,
            stt_ms: float,
            tr_ms: float,
            is_speculative: bool,
            direction: str,
            eos_ref: float,
            glossary_notes: List[str] | None = None,
        ) -> None:
            peer_gate = self.echo_gates[peer]
            first_audio_recorded = False
            first_ttfa_ms = 0.0
            total_bytes = 0

            await self.broadcast_json({"type": "state", "speaker": role, "status": "playing"})
            await self.send_json(
                peer,
                {
                    "type": "caption",
                    "role": role,
                    "src_lang": src_lang,
                    "tgt_lang": tgt_lang,
                    "src_text": src_text,
                    "tgt_text": final_text,
                    "is_final": not is_speculative,
                    "speculative": is_speculative,
                    "glossary_notes": glossary_notes or [],
                },
            )
            await self.send_json(
                role,
                {
                    "type": "caption_echo",
                    "src_text": src_text,
                    "tgt_text": final_text,
                    "is_final": not is_speculative,
                },
            )

            async def on_chunk(chunk: bytes, ttfa_ms: Optional[float]) -> None:
                nonlocal first_audio_recorded, first_ttfa_ms, total_bytes
                total_bytes += len(chunk)
                if not first_audio_recorded:
                    first_audio_recorded = True
                    first_ttfa_ms = ttfa_ms or 0.0
                    eos_to_audio = (time.perf_counter() - eos_ref) * 1000.0
                    metric = TurnMetric(
                        direction=direction,
                        src_lang=src_lang,
                        tgt_lang=tgt_lang,
                        eos_to_first_audio_ms=max(0.0, eos_to_audio),
                        stt_final_ms=stt_ms,
                        translate_ms=tr_ms,
                        tts_ttfa_ms=first_ttfa_ms,
                        speculative_hit=is_speculative,
                    )
                    self.latency.record(metric)
                    await self.broadcast_json({"type": "latency", "hud": self.latency.snapshot()})
                await self.send_audio(peer, chunk)

            tts = await self.ensure_tts(tgt_lang)
            if self.gate_mode == "aec+gate":
                # Pre-gate slightly while chunks start streaming so speakerphone bleed can't slip in.
                peer_gate.trigger_playback(0.6)
            total_bytes, _ = await tts.stream_text(
                final_text,
                on_chunk,
                note=f"room:{self.room_id}:{role}",
            )
            if self.gate_mode == "aec+gate":
                dur_s = total_bytes / float(self.settings.sample_rate * 2)
                peer_gate.trigger_playback(dur_s)
                await self.send_json(peer, {"type": "gate", **peer_gate.snapshot()})

            if not is_speculative:
                last_ms = (
                    self.latency.last_turn.eos_to_first_audio_ms if self.latency.last_turn else 0.0
                )
                self.transcript_log.append(
                    TranscriptEntry(
                        ts=time.time(),
                        role=role,
                        src_lang=src_lang,
                        tgt_lang=tgt_lang,
                        src_text=src_text,
                        tgt_text=final_text,
                        latency_ms=round(last_ms),
                    )
                )
            await self.broadcast_json({"type": "state", "speaker": role, "status": "listening"})

        async def handle_final_text(text: str, eos_ref: float) -> None:
            nonlocal spec_in_flight
            decision = spec_tracker.on_final(text)
            if direct_mode:
                stt_ms = (time.perf_counter() - eos_ref) * 1000.0
                await speak_to_peer(
                    text,
                    src_text="",
                    stt_ms=stt_ms,
                    tr_ms=0.0,
                    is_speculative=False,
                    direction="direct",
                    eos_ref=eos_ref,
                )
                spec_in_flight = None
                return

            if decision.action == "commit_hit" and spec_in_flight is not None:
                # Already translated & spoken speculatively!
                spec_in_flight = None
                return

            if spec_in_flight is not None and decision.action == "commit_patch":
                await self.send_json(peer, {"type": "cancel_audio"})
                spec_in_flight = None

            stt_ms = (time.perf_counter() - eos_ref) * 1000.0
            await self.broadcast_json({"type": "state", "speaker": role, "status": "translating"})
            translated, tr_ms, notes = await self.translator.translate(
                text, src_lang, tgt_lang, note=f"room:{self.room_id}:{role}"
            )
            await speak_to_peer(
                translated,
                src_text=text,
                stt_ms=stt_ms,
                tr_ms=tr_ms,
                is_speculative=False,
                direction="translate",
                eos_ref=eos_ref,
                glossary_notes=notes,
            )

        async def pump_stt() -> None:
            nonlocal speech_end_at, spec_in_flight
            try:
                async for msg in stt.events():
                    ev = msg.get("event")
                    now = time.perf_counter()
                    if ev == "vad.speech_start":
                        speech_end_at = None
                        await self.broadcast_json({"type": "state", "speaker": role, "status": "listening"})
                    elif ev == "vad.speech_end":
                        speech_end_at = now
                    elif ev in ("transcript.partial", "transcript.final"):
                        # If caller chose auto-detect ("unknown"), remember detected language once surfaced.
                        det = msg.get("language_code")
                        if det and det != "unknown" and role == "callee" and self.lang_b == "unknown":
                            try:
                                self.lang_b = normalize_lang(det, allow_auto=False)
                                await self.broadcast_json({"type": "lang_detected", "role": role, "lang": self.lang_b})
                            except ValueError:
                                pass
                        if ev == "transcript.partial":
                            ptxt = msg.get("text", "").strip()
                            if not ptxt:
                                continue
                            if direct_mode:
                                # saaras:v4 mode=translate emits partials in source script (NOT English).
                                # Emit as labeled `hearing` event so UI never shows it as an English caption.
                                await self.broadcast_json(
                                    {"type": "hearing", "role": role, "lang": src_lang, "text": ptxt}
                                )
                            else:
                                await self.broadcast_json(
                                    {"type": "hearing", "role": role, "lang": src_lang, "text": ptxt}
                                )
                                if self.settings.enable_speculative:
                                    dec = spec_tracker.on_partial(ptxt)
                                    if dec.action == "speculate":
                                        spec_in_flight = dec.text
                                        eos_ref = last_audio_at or now
                                        translated, tr_ms, notes = await self.translator.translate(
                                            dec.text,
                                            src_lang,
                                            tgt_lang,
                                            note=f"room:{self.room_id}:{role}:spec",
                                        )
                                        await speak_to_peer(
                                            translated,
                                            src_text=dec.text,
                                            stt_ms=0.0,
                                            tr_ms=tr_ms,
                                            is_speculative=True,
                                            direction="translate",
                                            eos_ref=eos_ref,
                                            glossary_notes=notes,
                                        )
                        else:
                            ftxt = msg.get("text", "").strip()
                            if ftxt:
                                eos_ref = speech_end_at or last_audio_at or now
                                await handle_final_text(ftxt, eos_ref)
                                speech_end_at = None
                    elif ev == "session.end":
                        break
                    elif ev == "error":
                        await self.send_json(role, {"type": "error", "message": str(msg)})
            except SarvamAPIError as exc:
                await self.broadcast_json({"type": "error", "status": exc.status, "message": exc.message})
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                await self.send_json(role, {"type": "error", "message": f"STT stream error: {exc}"})

        stt_task: Optional[asyncio.Task] = None
        try:
            async for ws_msg in ws:
                if self.started_at and (time.monotonic() - self.started_at) >= self.settings.max_call_seconds:
                    await self.broadcast_json(
                        {"type": "limit_reached", "message": "Demo call time limit reached."}
                    )
                    break

                if ws_msg.type == web.WSMsgType.BINARY:
                    gate = self.echo_gates[role]
                    if self.gate_mode == "aec+gate" and not gate.allow():
                        await self.send_json(role, {"type": "gate", **gate.snapshot()})
                        continue
                    if self.gate_mode != "aec+gate" and gate.muted:
                        gate.dropped_frames += 1
                        await self.send_json(role, {"type": "gate", **gate.snapshot()})
                        continue
                    last_audio_at = time.perf_counter()
                    if stt_task is None:
                        await stt.connect()
                        stt_task = asyncio.create_task(pump_stt())
                    await stt.send_audio(ws_msg.data)
                elif ws_msg.type == web.WSMsgType.TEXT:
                    ctrl = json.loads(ws_msg.data)
                    ctype = ctrl.get("type")
                    if ctype == "mute":
                        gate = self.echo_gates[role]
                        gate.muted = bool(ctrl.get("value", True))
                        await self.send_json(role, {"type": "gate", **gate.snapshot()})
                    elif ctype == "gate_mode":
                        mode = str(ctrl.get("mode", "aec+gate"))
                        if mode in ("aec+gate", "aec_only"):
                            self.gate_mode = mode
                            await self.broadcast_json({"type": "gate_mode", "mode": mode})
                    elif ctype == "hangup":
                        await stt.finish()
                        break
                    elif ctype == "ping":
                        await self.send_json(role, {"type": "pong"})
        finally:
            # Log STT usage synchronously first so cancellation during shutdown never drops billing.
            stt.flush_usage(note=f"room:{self.room_id}:{role}")
            if stt_task is not None:
                try:
                    await asyncio.wait_for(stt_task, timeout=2.0)
                except (asyncio.TimeoutError, asyncio.CancelledError):
                    stt_task.cancel()
            await stt.close(note=f"room:{self.room_id}:{role}")
            self.sockets.pop(role, None)
            await self.broadcast_json({"type": "participants", "roles": sorted(self.sockets.keys())})
            if not self.sockets:
                await self.close()


class RoomManager:
    def __init__(self, settings: Settings, translator: TranslateClient, limiter: JudgeLimiter) -> None:
        self.settings = settings
        self.translator = translator
        self.limiter = limiter
        self.rooms: Dict[str, CallRoom] = {}

    def create_room(self, lang_a: str, lang_b: str, *, gate_mode: str = "aec+gate") -> CallRoom:
        room_id = secrets.token_urlsafe(6)
        room = CallRoom(room_id, lang_a, lang_b, self.settings, self.translator, gate_mode=gate_mode)
        self.rooms[room_id] = room
        return room

    def get(self, room_id: str) -> Optional[CallRoom]:
        return self.rooms.get(room_id)
