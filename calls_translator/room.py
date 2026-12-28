"""CallRoom state machine: dual-leg live translation with echo gating & ms HUD."""

from __future__ import annotations

import asyncio
import io
import struct
import wave
from collections import deque
from dataclasses import dataclass, replace
import json
import logging
import re
import secrets
import time
from typing import Callable, Deque, Dict, List, Optional, Tuple

from aiohttp import web

from .config import Settings
from .glossary import fix_stt_direct_kinship, format_caption_with_guards, normalize_devanagari_rare, normalize_source_kinship
from .languages import normalize_gender, normalize_lang, uses_direct_stt_translate, voice_for
from .pipeline import (
    AdaptivePauseModel,
    BargeInGuard,
    EchoGate,
    JudgeLimiter,
    LatencyTracker,
    LiveNoiseFilter,
    PreRollBuffer,
    SpeculativeTracker,
    TurnMetric,
    UtteranceBuffer,
    is_likely_incomplete,
    join_fragments,
    split_clauses,
)
from .sarvam_client import CloneTTSStream, PersistentSTTStream, PersistentTTSStream, SarvamAPIError, StreamingLLMTranslator, TranslateClient
from .transliterate import TransliterateClient

logger = logging.getLogger(__name__)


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
        llm_translator: StreamingLLMTranslator | None = None,
        gate_mode: str = "aec+gate",
        caller_voice: str | None = None,
        callee_voice: str | None = None,
        clone_voice: bool = False,
        on_turn_outcome: Callable[[bool, bool], None] | None = None,
        transliterator: TransliterateClient | None = None,
    ) -> None:
        self.room_id = room_id
        self._on_turn_outcome = on_turn_outcome
        self.transliterator = transliterator
        self.roman_enabled: set[str] = set()
        self.slow_voice: set[str] = set()
        self._caption_seq: int = 0
        # Own-voice translation is *offered* per room; each person must say yes on their own
        # screen before ~4 s of their clear speech is used to speak their translation in their voice.
        self.clone_voice = bool(clone_voice)
        self.voice_consent: set[str] = set()
        self.voice_samples: Dict[str, bytearray] = {"caller": bytearray(), "callee": bytearray()}
        self.voice_refs: Dict[str, bytes] = {}
        self.clone_failed: set[str] = set()
        self._voice_step_sent: Dict[str, int] = {"caller": 0, "callee": 0}
        # Gender of each *speaker*; the peer hears them in a matching voice.
        self.voices: Dict[str, Optional[str]] = {
            "caller": normalize_gender(caller_voice),
            "callee": normalize_gender(callee_voice),
        }
        self.lang_a = normalize_lang(lang_a, allow_auto=False)
        self.lang_b = normalize_lang(lang_b, allow_auto=True)
        self.settings = settings
        self.translator = translator
        self.llm_translator = llm_translator
        self.gate_mode = gate_mode
        self.created_at = time.time()
        self.started_at: Optional[float] = None
        self.callee_ever_joined = False
        self.declined = False
        self.ended = False
        self.guest = False  # created from the public /test link

        self.sockets: Dict[str, web.WebSocketResponse] = {}
        self.echo_gates: Dict[str, EchoGate] = {
            "caller": EchoGate(settings.echo_hangover_ms),
            "callee": EchoGate(settings.echo_hangover_ms),
        }
        self.tts_streams: Dict[str, PersistentTTSStream] = {}
        # Active peer-speaking TTS task keyed by the *listener* role receiving audio (for barge-in).
        self.active_tts_tasks: Dict[str, asyncio.Task] = {}
        self.barge_in_guards: Dict[str, BargeInGuard] = {
            "caller": BargeInGuard(grace_ms=300, min_speech_ms=400, min_partial_words=2),
            "callee": BargeInGuard(grace_ms=300, min_speech_ms=400, min_partial_words=2),
        }
        # Rolling 600ms pre-roll buffer per listener so replies starting in hangover never clip.
        preroll_max_ms = 2000 if settings.bargein_during_playback else 600
        self.preroll_buffers: Dict[str, PreRollBuffer] = {
            "caller": PreRollBuffer(max_ms=preroll_max_ms, frame_ms=settings.frame_ms),
            "callee": PreRollBuffer(max_ms=preroll_max_ms, frame_ms=settings.frame_ms),
        }
        # Lightweight pure-stdlib DSP filter (<0.15 ms/frame): 120 Hz HPF + adaptive whistle notch.
        self.noise_filters: Dict[str, LiveNoiseFilter] = {
            "caller": LiveNoiseFilter(settings.sample_rate),
            "callee": LiveNoiseFilter(settings.sample_rate),
        }
        self.barge_in_count: int = 0
        self.transcript_log: List[TranscriptEntry] = []
        self.latency = LatencyTracker()
        self._tasks: set[asyncio.Task] = set()
        self._empty_close_task: Optional[asyncio.Task] = None
        self.someone_hung_up = False  # once anyone taps End, the call is over: no reconnect grace
        self.spec_inflight: Dict[str, asyncio.Task] = {}

    def _track_task(self, coro) -> asyncio.Task:
        t = asyncio.create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)
        return t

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
            "voices": dict(self.voices),
            "clone_voice": self.clone_voice,
            "own_voice_ready": sorted(self.voice_refs),
            "participants": sorted(self.sockets.keys()),
            "transcript_count": len(self.transcript_log),
            "barge_in_count": self.barge_in_count,
            "preroll": {r: buf.snapshot() for r, buf in self.preroll_buffers.items()},
            "max_call_seconds": self.settings.max_call_seconds,
            "latency": self.latency.snapshot(),
            "declined": self.declined,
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
        buf = self.preroll_buffers.get(role)
        if buf is not None:
            buf.record_played_tts(pcm_bytes)
        ws = self.sockets.get(role)
        if ws is not None and not ws.closed:
            try:
                await ws.send_bytes(pcm_bytes)
            except Exception:
                pass

    async def barge_in(self, listener_role: str, *, force: bool = False, now: float | None = None) -> bool:
        """Stop the peer's active TTS immediately when genuine listener speech is confirmed."""
        task = self.active_tts_tasks.get(listener_role)
        if task is None or task.done():
            self.active_tts_tasks.pop(listener_role, None)
            return False
        guard = self.barge_in_guards.get(listener_role)
        if not force and guard is not None and not guard.past_grace(now):
            return False
        self.active_tts_tasks.pop(listener_role, None)
        task.cancel()
        if guard is not None:
            guard.on_tts_end()
        gate = self.echo_gates.get(listener_role)
        if gate is not None:
            gate.clear_playback_gate()
        self.barge_in_count += 1
        await self.send_json(listener_role, {"type": "cancel_audio", "reason": "barge_in"})
        await self.broadcast_json({"type": "barge_in", "by": listener_role, "count": self.barge_in_count})
        return True

    SLOW_VOICE_PACE = 0.90
    # A dropped socket (phone locked, network blip) may come back: app.js retries for ~45 s.
    RECONNECT_GRACE_S = 60.0

    async def ensure_tts(
        self,
        lang_code: str,
        speaker_role: str | None = None,
        *,
        listener_role: str | None = None,
    ) -> PersistentTTSStream:
        """Warm TTS in the listener's language, matching speaker gender and listener pace."""
        gender = self.voices.get(speaker_role) if speaker_role else None
        pace = self.SLOW_VOICE_PACE if (listener_role and listener_role in self.slow_voice) else 1.0
        ref = (self.voice_refs.get(speaker_role)
               if (speaker_role and self.clone_voice and speaker_role in self.voice_consent) else None)
        if ref is not None and speaker_role not in self.clone_failed and pace == 1.0:
            ckey = f"{lang_code}|clone:{speaker_role}"
            cstream = self.tts_streams.get(ckey)
            if cstream is not None:
                return cstream
            try:
                cstream = CloneTTSStream(self.settings, lang_code, ref)
                await cstream.connect()
                self.tts_streams[ckey] = cstream
                await self.broadcast_json({"type": "own_voice", "role": speaker_role, "status": "on"})
                return cstream
            except Exception as exc:
                # Cloning unavailable (beta access, network): keep the gender-matched voice.
                logger.warning("room %s: own voice for %s unavailable: %s", self.room_id, speaker_role, type(exc).__name__)
                self.clone_failed.add(speaker_role)
                await self.broadcast_json({"type": "own_voice", "role": speaker_role, "status": "off", "reason": "unavailable"})
        pace_tag = f"|pace:{pace:.2f}" if pace != 1.0 else ""
        key = f"{lang_code}|{gender or 'default'}{pace_tag}"
        stream = self.tts_streams.get(key)
        if stream is None:
            model, speaker = voice_for(lang_code, gender)
            extra = {"pace": pace} if pace != 1.0 else {}
            stream = PersistentTTSStream(self.settings, lang_code, speaker=speaker, model=model, **extra)
            await stream.connect()
            self.tts_streams[key] = stream
        return stream

    async def _prewarm_slow_tts(self, listener_role: str) -> None:
        """Pre-warm the slow TTS socket in the background so toggling never stalls Turn 1."""
        try:
            speaker_role = self.peer_role(listener_role)
            _, tgt = self.leg_languages(speaker_role)
            await self.ensure_tts(tgt, speaker_role, listener_role=listener_role)
        except Exception:
            pass

    async def set_own_voice(self, role: str, enabled: bool) -> None:
        """A person's own yes/no to having their voice cloned. Changeable at any time."""
        if role not in ("caller", "callee"):
            return
        if enabled and self.clone_voice:
            self.voice_consent.add(role)
            self.clone_failed.discard(role)
            await self.broadcast_json({"type": "own_voice", "role": role, "status": "consented"})
            return
        self.voice_consent.discard(role)
        self.clone_failed.add(role)
        self.voice_refs.pop(role, None)
        self.voice_samples[role].clear()
        self._voice_step_sent[role] = 0
        for key in [k for k in self.tts_streams if k.endswith(f"|clone:{role}")]:
            stream = self.tts_streams.pop(key)
            await stream.close()
        await self.broadcast_json({"type": "own_voice", "role": role, "status": "off"})

    SPEC_INFLIGHT_MAX_WAIT_S = 1.2  # safety cap only (errors / stalls)

    @staticmethod
    def should_wait_for_early(text: str) -> bool:
        """Multi-clause sentences stream faster than a full early translation; don't wait for those."""
        return len(split_clauses(text)) <= 1

    CLONE_SAMPLE_SECONDS = 4.0
    # Low enough for soft voices and laptop mics; silence after the noise filter stays far below it.
    _VOICED_RMS = 300.0
    _VOICE_STEP_S = 0.5  # how often the learning progress is sent to the screens

    def collect_voice_sample(self, role: str, frame: bytes) -> Optional[bytes]:
        """Keep clear speech frames; return a WAV once enough is collected (once per role)."""
        if (not self.clone_voice or role not in self.voice_consent or role in self.voice_refs
                or role in self.clone_failed or len(frame) < 2):
            return None
        n = len(frame) // 2
        samples = struct.unpack(f"<{n}h", frame[: n * 2])
        rms = (sum(v * v for v in samples) / n) ** 0.5
        if rms < self._VOICED_RMS:
            return None
        buf = self.voice_samples[role]
        buf.extend(frame[: n * 2])
        if len(buf) < int(self.CLONE_SAMPLE_SECONDS * self.settings.sample_rate * 2):
            return None
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.settings.sample_rate)
            w.writeframes(bytes(buf))
        self.voice_refs[role] = out.getvalue()
        buf.clear()
        return self.voice_refs[role]

    def _voice_sample_seconds(self, role: str) -> float:
        return len(self.voice_samples[role]) / (self.settings.sample_rate * 2)

    async def track_voice_sample(self, role: str, frame: bytes) -> None:
        """Feed one mic frame to the voice sample and tell both screens how far along it is."""
        base = {"type": "own_voice", "role": role, "need": self.CLONE_SAMPLE_SECONDS}
        if self.collect_voice_sample(role, frame) is not None:
            logger.info("room %s: own voice for %s learnt", self.room_id, role)
            await self.broadcast_json({**base, "status": "learnt", "have": self.CLONE_SAMPLE_SECONDS})
            self._track_task(self._prewarm_clone(role))
            return
        step = int(self._voice_sample_seconds(role) / self._VOICE_STEP_S)
        if step > self._voice_step_sent[role]:
            self._voice_step_sent[role] = step
            await self.broadcast_json({**base, "status": "learning", "have": step * self._VOICE_STEP_S})

    async def _prewarm_clone(self, role: str) -> None:
        """Open the cloned-voice socket in the background so the next reply has no setup delay."""
        if self.ended or self.peer_role(role) not in self.sockets:
            return
        try:
            _, tgt = self.leg_languages(role)
            await self.ensure_tts(tgt, role)
        except Exception:
            pass

    async def _send_roman_followup(self, target_role: str, caption_id: str, text: str, src_lang: str) -> None:
        """Background task: send Roman transliteration after the caption without delaying audio."""
        if self.transliterator is None or self.ended or target_role not in self.roman_enabled:
            return
        try:
            roman = await self.transliterator.transliterate_to_roman(
                text, src_lang, note=f"room:{self.room_id}:{target_role}:roman"
            )
            if roman and not self.ended and target_role in self.roman_enabled:
                await self.send_json(
                    target_role,
                    {"type": "caption_roman", "caption_id": caption_id, "roman": roman},
                )
        except Exception:
            pass

    async def _close_if_still_empty(self, delay_s: float) -> None:
        try:
            await asyncio.sleep(delay_s)
        except asyncio.CancelledError:
            return
        if not self.sockets:
            await self.close()

    async def close(self) -> None:
        if self.ended:
            return
        self.ended = True
        grace = self._empty_close_task
        if grace is not None and grace is not asyncio.current_task() and not grace.done():
            grace.cancel()
        pending = [t for t in list(self._tasks) if not t.done()]
        for t in pending:
            t.cancel()
        if pending:
            # Bounded: a task stuck on a dead socket must not hold up call teardown.
            await asyncio.wait(pending, timeout=2.0)
        self._tasks.clear()
        self.spec_inflight.clear()
        for stream in list(self.tts_streams.values()):
            await stream.close()
        self.tts_streams.clear()
        for role in sorted(self.voice_consent - set(self.voice_refs) - self.clone_failed):
            logger.info("room %s: own voice for %s not learnt: %.1f of %.1f s",
                        self.room_id, role, self._voice_sample_seconds(role), self.CLONE_SAMPLE_SECONDS)
        # Voice samples never outlive the call (nothing is written to disk).
        self.voice_refs.clear()
        for buf in self.voice_samples.values():
            buf.clear()

    async def handle_participant(self, role: str, ws: web.WebSocketResponse) -> None:
        """Serve one participant WebSocket for the duration of their call."""
        if role not in ("caller", "callee"):
            await ws.close(code=1008, message=b"role must be caller or callee")
            return
        if self.ended:
            # An old link reopened after the call ended (rooms linger ~10 min): say so instead of a dead "ready".
            await ws.close(code=4404, message=b"call has ended")
            return

        # Newest connection for a role wins (phone reconnects); close the stale one so
        # two STT streams never run (and bill) for the same seat.
        stale = self.sockets.get(role)
        self.sockets[role] = ws
        try:
            if self._empty_close_task is not None and not self._empty_close_task.done():
                self._empty_close_task.cancel()  # someone came back within the grace period
            self._empty_close_task = None
            # A new page starts unmuted with its toggles off and re-sends whatever is on (web/app.js
            # ws.onopen), so drop the old page's per-seat settings. Otherwise a reload after Mute
            # leaves the server dropping every frame while the new page shows "unmuted".
            self.echo_gates[role].muted = False
            self.preroll_buffers[role].clear()
            self.roman_enabled.discard(role)
            self.slow_voice.discard(role)
            if role == "callee":
                self.callee_ever_joined = True
            if stale is not None and stale is not ws and not stale.closed:
                try:
                    await stale.close(code=4000, message=b"replaced by a newer connection")
                except Exception:
                    pass
            if self.started_at is None:
                self.started_at = time.monotonic()

            peer = self.peer_role(role)
            src_lang, tgt_lang = self.leg_languages(role)
            direct_mode = uses_direct_stt_translate(src_lang, tgt_lang)
            stt_mode = "translate" if direct_mode else "transcribe"

            if self.llm_translator is not None:
                self._track_task(self.llm_translator.warm_route(src_lang, tgt_lang))
            # Pre-warm peer TTS WS sequentially to avoid burst WS close code 1003.
            try:
                await self.ensure_tts(tgt_lang, role)
            except Exception as exc:
                logger.warning("room %s: TTS warmup failed for %s: %s", self.room_id, role, type(exc).__name__)
                if self._on_turn_outcome is not None:
                    self._on_turn_outcome(True, False)
                await self.send_json(role, {"type": "error", "message": "Voice setup had a problem. Your call still works; please try again if you can't hear them."})

            # Also send human-friendly native names so the call screen stays consumer-friendly.
            from .languages import LANGUAGES
            src_meta = LANGUAGES.get(src_lang)
            tgt_meta = LANGUAGES.get(tgt_lang)
            await self.send_json(
                role,
                {
                    "type": "ready",
                    "room_id": self.room_id,
                    "role": role,
                    "src_lang": src_lang,
                    "tgt_lang": tgt_lang,
                    "src_label": src_meta.native_name if src_meta else "Auto-detect",
                    "tgt_label": tgt_meta.native_name if tgt_meta else tgt_lang,
                    "direct_translate": direct_mode,
                    "gate_mode": self.gate_mode,
                    "own_voice_offered": self.clone_voice,
                    "own_voice_consent": role in self.voice_consent,
                    "peer_own_voice": bool(self.clone_voice and self.peer_role(role) in self.voice_consent),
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
            utt_buf = UtteranceBuffer(window_ms=self.settings.utterance_merge_ms)
            pause_model = AdaptivePauseModel(base_window_ms=max(900, self.settings.utterance_merge_ms), max_window_ms=1300)
        except BaseException:
            if self.sockets.get(role) is ws:
                self.sockets.pop(role, None)
            if not self.sockets and not self.ended:
                self._empty_close_task = asyncio.create_task(self._close_if_still_empty(self.RECONNECT_GRACE_S))
            raise
        spec_cache: Dict[str, tuple[str, float, List[str]]] = {}
        active_turn_task: Optional[asyncio.Task] = None
        active_turn_audio_sent = False
        active_turn_text = ""
        active_turn_deadline = 0.0
        pending_parts: List[str] = []
        pending_direct_src: List[str] = []
        pending_flush_task: Optional[asyncio.Task] = None
        last_fragment_at: Optional[float] = None
        pending_hold_deadline: float = 0.0
        pending_hold_extended: bool = False
        speech_end_at: Optional[float] = None
        last_audio_at: Optional[float] = None
        last_partial_text = ""
        last_direct_src_text = ""

        async def speak_stream_to_peer(
            src_text: str,
            *,
            text_for_caption: str,
            stt_ms: float,
            direction: str,
            eos_ref: float,
            speculative_hit: bool = False,
            prebuilt_text: Optional[str] = None,
            prebuilt_tr_ms: float = 0.0,
            glossary_notes: List[str] | None = None,
        ) -> None:
            if self.ended or peer not in self.sockets:
                return
            src_text = normalize_source_kinship(src_text, src_lang)
            text_for_caption = normalize_source_kinship(text_for_caption, src_lang)
            peer_gate = self.echo_gates[peer]
            first_audio_recorded = False
            first_ttfa_ms = 0.0
            first_tr_ms = prebuilt_tr_ms
            total_bytes = 0

            await self.broadcast_json({"type": "state", "speaker": role, "status": "playing"})
            cur_task = asyncio.current_task()
            if cur_task is not None:
                self.active_tts_tasks[peer] = cur_task
                self.barge_in_guards[peer].on_tts_start()
            tts = None

            async def on_chunk(chunk: bytes, ttfa_ms: Optional[float]) -> None:
                nonlocal first_audio_recorded, first_ttfa_ms, total_bytes, active_turn_audio_sent
                if cur_task is not None and self.active_tts_tasks.get(peer) is not cur_task:
                    raise asyncio.CancelledError()
                total_bytes += len(chunk)
                if not first_audio_recorded:
                    first_audio_recorded = True
                    active_turn_audio_sent = True
                    first_ttfa_ms = ttfa_ms or 0.0
                    eos_to_audio = (time.perf_counter() - eos_ref) * 1000.0
                    metric = TurnMetric(
                        direction=direction,
                        src_lang=src_lang,
                        tgt_lang=tgt_lang,
                        eos_to_first_audio_ms=max(0.0, eos_to_audio),
                        stt_final_ms=stt_ms,
                        translate_ms=first_tr_ms,
                        tts_ttfa_ms=first_ttfa_ms,
                        speculative_hit=speculative_hit,
                    )
                    self.latency.record(metric)
                    await self.broadcast_json({"type": "latency", "hud": self.latency.snapshot()})
                await self.send_audio(peer, chunk)

            final_text = normalize_devanagari_rare(prebuilt_text if prebuilt_text is not None else text_for_caption, tgt_lang)
            final_notes = list(glossary_notes or [])
            try:
                # Inside the try so a voice-service connect failure gets the same recovery as a mid-turn one.
                tts = await self.ensure_tts(tgt_lang, role, listener_role=peer)
                if self.gate_mode == "aec+gate":
                    peer_gate.trigger_playback(0.6)
                if prebuilt_text is not None:
                    seg_bytes, _ = await tts.stream_text(
                        final_text,
                        on_chunk,
                        note=f"room:{self.room_id}:{role}",
                    )
                    total_bytes = max(total_bytes, seg_bytes)
                elif self.llm_translator is not None and not direct_mode:
                    async def on_clause(clause: str, tr_clause_ms: float) -> None:
                        nonlocal first_tr_ms
                        if first_tr_ms == 0.0:
                            first_tr_ms = tr_clause_ms
                        await tts.stream_text(
                            normalize_devanagari_rare(clause, tgt_lang),
                            on_chunk,
                            clause_streaming=False,
                            note=f"room:{self.room_id}:{role}:clause",
                        )

                    final_text, first_tr_ms, _total_tr_ms, final_notes = await self.llm_translator.stream_clauses(
                        src_text,
                        src_lang,
                        tgt_lang,
                        on_clause=on_clause,
                        speaker_gender=self.voices.get(role),
                        note=f"room:{self.room_id}:{role}",
                    )
                    final_text = normalize_devanagari_rare(final_text, tgt_lang)
                else:
                    translated, tr_ms, final_notes = await self.translator.translate(
                        src_text, src_lang, tgt_lang, note=f"room:{self.room_id}:{role}"
                    )
                    first_tr_ms = tr_ms
                    final_text = normalize_devanagari_rare(translated, tgt_lang)
                    seg_bytes, _ = await tts.stream_text(
                        final_text,
                        on_chunk,
                        note=f"room:{self.room_id}:{role}",
                    )
                    total_bytes = max(total_bytes, seg_bytes)
            except asyncio.CancelledError:
                await self.broadcast_json({"type": "state", "speaker": role, "status": "listening"})
                raise
            except Exception as exc:
                if self._on_turn_outcome is not None:
                    self._on_turn_outcome(True, False)
                ckey = f"{tgt_lang}|clone:{role}"
                if tts is not None and self.tts_streams.get(ckey) is tts:
                    # Drop the broken clone stream so the next turn falls back to the standard voice.
                    self.clone_failed.add(role)
                    self.tts_streams.pop(ckey, None)
                    try:
                        await tts.close()
                    except Exception:
                        pass
                    await self.broadcast_json({"type": "own_voice", "role": role, "status": "off", "reason": "unavailable"})
                # Never leave the listener stuck on "Speaking…": reset state and tell the speaker.
                logger.warning("room %s: turn from %s failed: %s", self.room_id, role, type(exc).__name__)
                await self.broadcast_json({"type": "state", "speaker": role, "status": "listening"})
                await self.send_json(role, {"type": "error", "message": "Could not deliver that line. Please say it again."})
                return
            finally:
                if cur_task is not None and self.active_tts_tasks.get(peer) is cur_task:
                    self.active_tts_tasks.pop(peer, None)
                    self.barge_in_guards[peer].on_tts_end()

            if self.gate_mode == "aec+gate":
                dur_s = total_bytes / float(self.settings.sample_rate * 2)
                peer_gate.trigger_playback(dur_s)
                await self.send_json(peer, {"type": "gate", **peer_gate.snapshot()})

            caption_tgt, guard_notes, num_check, unit_check = format_caption_with_guards(src_text, final_text)
            if guard_notes:
                final_notes = list(final_notes) + guard_notes
            if self._on_turn_outcome is not None:
                is_fallback = any("fallback" in str(n).lower() for n in final_notes)
                self._on_turn_outcome(False, is_fallback)

            self._caption_seq += 1
            caption_id = f"c{self._caption_seq}"
            await self.send_json(
                peer,
                {
                    "type": "caption",
                    "caption_id": caption_id,
                    "role": role,
                    "src_lang": src_lang,
                    "tgt_lang": tgt_lang,
                    "src_text": src_text,
                    "tgt_text": caption_tgt,
                    "is_final": True,
                    "speculative": speculative_hit,
                    "glossary_notes": final_notes,
                    "number_mismatch": not num_check.ok,
                    "unit_mismatch": not unit_check.ok,
                },
            )
            await self.send_json(
                role,
                {
                    "type": "caption_echo",
                    "caption_id": caption_id,
                    "src_text": src_text,
                    "tgt_text": caption_tgt,
                    "is_final": True,
                },
            )
            # Fire-and-forget Roman transliteration strictly AFTER captions/audio are sent.
            if self.transliterator is not None:
                if peer in self.roman_enabled and tgt_lang != "en-IN":
                    self._track_task(self._send_roman_followup(peer, caption_id, caption_tgt, tgt_lang))
                if role in self.roman_enabled and src_lang != "en-IN":
                    self._track_task(self._send_roman_followup(role, caption_id, src_text, src_lang))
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

        async def handle_merged_final(text: str, eos_ref: float, *, direct_src_text: str = "") -> None:
            decision = spec_tracker.on_final(text)
            if direct_mode:
                fixed_text, kin_notes = fix_stt_direct_kinship(direct_src_text, text, src_lang)
                stt_ms = (time.perf_counter() - eos_ref) * 1000.0
                await speak_stream_to_peer(
                    direct_src_text,
                    text_for_caption=fixed_text,
                    prebuilt_text=fixed_text,
                    stt_ms=stt_ms,
                    direction="direct",
                    eos_ref=eos_ref,
                    glossary_notes=kin_notes,
                )
                return

            stt_ms = (time.perf_counter() - eos_ref) * 1000.0
            await self.broadcast_json({"type": "state", "speaker": role, "status": "translating"})
            norm_key = SpeculativeTracker._norm(text)
            cached = spec_cache.pop(norm_key, None)
            inflight_key = f"{role}:{norm_key}"
            inflight = self.spec_inflight.get(inflight_key)
            if cached is None and inflight is not None and not inflight.done() and self.should_wait_for_early(text):
                # One-clause sentence: the early translation (started ~80 ms sooner) finishes about
                # when streaming would speak its first clause, so waiting for it is never slower.
                try:
                    await asyncio.wait_for(asyncio.shield(inflight), timeout=self.SPEC_INFLIGHT_MAX_WAIT_S)
                except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                    pass
                cached = spec_cache.pop(norm_key, None)
            if cached is not None and decision.action in ("commit_hit", "commit_patch"):
                translated, tr_ms, notes = cached
                await speak_stream_to_peer(
                    text,
                    text_for_caption=translated,
                    prebuilt_text=translated,
                    prebuilt_tr_ms=tr_ms,
                    stt_ms=stt_ms,
                    direction="translate",
                    eos_ref=eos_ref,
                    speculative_hit=True,
                    glossary_notes=notes,
                )
                return

            await speak_stream_to_peer(
                text,
                text_for_caption="",
                prebuilt_text=None,
                stt_ms=stt_ms,
                direction="translate",
                eos_ref=eos_ref,
            )

        async def flush_pending_incomplete(eos_ref: float, *, wait_s: Optional[float] = None) -> None:
            nonlocal pending_parts, pending_direct_src, last_fragment_at, pending_hold_deadline, pending_hold_extended
            try:
                # Hold up to utterance_merge_ms (default 600ms) for direct-mode short fragments,
                # adaptive window for longer non-direct turns, or safety cap while actively speaking.
                if wait_s is None:
                    wait_s = min(pause_model.window_s(), max(0.25, self.settings.utterance_merge_ms / 1000.0)) if direct_mode else pause_model.window_s()
                await asyncio.sleep(wait_s)
                if not pending_parts:
                    return
                merged = pending_parts[0]
                for frag in pending_parts[1:]:
                    merged = join_fragments(merged, frag)
                merged_src = " ".join(s for s in pending_direct_src if s).strip()
                pending_parts = []
                pending_direct_src = []
                last_fragment_at = None
                pending_hold_deadline = 0.0
                pending_hold_extended = False
                await handle_merged_final(merged, eos_ref, direct_src_text=merged_src)
            except asyncio.CancelledError:
                pass

        async def dispatch_speculative_final(ftxt: str, eos_ref: float, now: float, *, direct_src_text: str = "") -> None:
            """Start translate+TTS IMMEDIATELY on complete finals; hold incomplete fragments adaptively."""
            nonlocal active_turn_task, active_turn_audio_sent, active_turn_text, active_turn_deadline
            nonlocal pending_parts, pending_direct_src, pending_flush_task, last_fragment_at, pending_hold_deadline, pending_hold_extended

            if pending_parts and last_fragment_at is not None:
                gap_ms = (now - last_fragment_at) * 1000.0
                pause_model.observe_gap(gap_ms)
                merged = pending_parts[0]
                for frag in pending_parts[1:]:
                    merged = join_fragments(merged, frag)
                merged = join_fragments(merged, ftxt)
                if direct_src_text:
                    pending_direct_src.append(direct_src_text)
                merged_src = " ".join(s for s in pending_direct_src if s).strip()
                if pending_flush_task and not pending_flush_task.done():
                    pending_flush_task.cancel()
                if is_likely_incomplete(ftxt):
                    pending_parts = [merged]
                    pending_direct_src = [merged_src] if merged_src else []
                    last_fragment_at = now
                    pending_hold_deadline = now + (self.settings.fragment_max_hold_ms / 1000.0)
                    pending_hold_extended = False
                    pending_flush_task = asyncio.create_task(flush_pending_incomplete(eos_ref))
                    return
                pending_parts = []
                pending_direct_src = []
                last_fragment_at = None
                pending_hold_deadline = 0.0
                pending_hold_extended = False
                ftxt = merged
                direct_src_text = merged_src
            elif is_likely_incomplete(ftxt):
                # Hold short/incomplete finals (<=2 words without terminal punct or bare pronoun)
                # for ALL languages including direct mode (fixes mr->en "Me." early cut).
                pending_parts = [ftxt]
                pending_direct_src = [direct_src_text] if direct_src_text else []
                last_fragment_at = now
                pending_hold_deadline = now + (self.settings.fragment_max_hold_ms / 1000.0)
                pending_hold_extended = False
                if pending_flush_task and not pending_flush_task.done():
                    pending_flush_task.cancel()
                pending_flush_task = asyncio.create_task(flush_pending_incomplete(eos_ref))
                return
            elif self.settings.fragment_hold_on_resume and not re.search(r"[.?!।॥]\s*$", ftxt):
                # M74 prototype (default OFF): probe 300ms for resumed speech before flushing.
                pending_parts = [ftxt]
                pending_direct_src = [direct_src_text] if direct_src_text else []
                last_fragment_at = now
                pending_hold_deadline = now + (self.settings.fragment_max_hold_ms / 1000.0)
                pending_hold_extended = False
                if pending_flush_task and not pending_flush_task.done():
                    pending_flush_task.cancel()
                pending_flush_task = asyncio.create_task(
                    flush_pending_incomplete(eos_ref, wait_s=self.settings.fragment_resume_probe_ms / 1000.0)
                )
                return

            within_merge = active_turn_text and (now <= active_turn_deadline)
            if within_merge and active_turn_task is not None and not active_turn_task.done() and not active_turn_audio_sent:
                # Continuation arrived BEFORE any audio hit the listener -> cancel & merge!
                active_turn_task.cancel()
                try:
                    await active_turn_task
                except (asyncio.CancelledError, Exception):
                    pass
                merged = join_fragments(active_turn_text, ftxt)
                active_turn_text = merged
                active_turn_deadline = now + pause_model.window_s()
                active_turn_audio_sent = False
                active_turn_task = asyncio.create_task(handle_merged_final(merged, eos_ref, direct_src_text=direct_src_text))
                return

            if within_merge and active_turn_audio_sent:
                # Audio already streamed to peer -> simply append the continuation seamlessly.
                active_turn_text = join_fragments(active_turn_text, ftxt)
                active_turn_deadline = now + pause_model.window_s()
                active_turn_audio_sent = False
                active_turn_task = asyncio.create_task(handle_merged_final(ftxt, eos_ref, direct_src_text=direct_src_text))
                return

            # Complete utterance: start immediately with ZERO merge wait!
            active_turn_text = ftxt
            active_turn_deadline = now + utt_buf.window_s
            active_turn_audio_sent = False
            active_turn_task = asyncio.create_task(handle_merged_final(ftxt, eos_ref, direct_src_text=direct_src_text))

        async def prefetch_speculative(partial_text: str) -> None:
            """Overlap translation HTTP with the tail of speech so final hits 0 ms translate."""
            norm_key = SpeculativeTracker._norm(partial_text)
            inflight_key = f"{role}:{norm_key}"
            if not norm_key or norm_key in spec_cache or inflight_key in self.spec_inflight:
                return
            self.spec_inflight[inflight_key] = asyncio.current_task()  # type: ignore[assignment]
            try:
                if self.llm_translator is not None:
                    tr, ms, notes = await self.llm_translator.translate(
                        partial_text, src_lang, tgt_lang, note=f"room:{self.room_id}:{role}:spec",
                        speaker_gender=self.voices.get(role),
                    )
                else:
                    tr, ms, notes = await self.translator.translate(
                        partial_text, src_lang, tgt_lang, note=f"room:{self.room_id}:{role}:spec"
                    )
                spec_cache[norm_key] = (tr, ms, notes)
            except Exception:
                pass
            finally:
                self.spec_inflight.pop(inflight_key, None)

        async def pump_stt() -> None:
            nonlocal speech_end_at, last_partial_text, last_direct_src_text, active_turn_deadline, pending_flush_task, pending_hold_extended
            reconnect_attempts = 0
            while not self.ended and not ws.closed:
                try:
                    async for msg in stt.events():
                        reconnect_attempts = 0
                        ev = msg.get("event")
                        now = time.perf_counter()
                        if ev == "vad.speech_start":
                            speech_end_at = None
                            # Never interrupt peer TTS on raw speech_start alone; record start time.
                            self.barge_in_guards[role].on_speech_start()
                            if pending_parts and pending_flush_task and not pending_flush_task.done():
                                # Speaker resumed within the merge window -> hold (up to 4.5s safety cap,
                                # or fragment_max_hold_ms when fragment_hold_on_resume is on).
                                cap_s = max(0.05, pending_hold_deadline - now) if (self.settings.fragment_hold_on_resume and pending_hold_deadline > 0) else 4.5
                                pending_hold_extended = True
                                pending_flush_task.cancel()
                                pending_flush_task = asyncio.create_task(
                                    flush_pending_incomplete(last_audio_at or now, wait_s=cap_s)
                                )
                            if active_turn_text and now <= active_turn_deadline:
                                active_turn_deadline = max(active_turn_deadline, now + pause_model.window_s())
                            await self.broadcast_json({"type": "state", "speaker": role, "status": "listening"})
                        elif ev == "vad.speech_end":
                            speech_end_at = now
                            self.barge_in_guards[role].on_speech_end()
                            if pending_parts and pending_flush_task and not pending_flush_task.done():
                                pending_flush_task.cancel()
                                pending_flush_task = asyncio.create_task(flush_pending_incomplete(now))
                            if (not direct_mode) and self.settings.enable_speculative and last_partial_text:
                                asyncio.create_task(prefetch_speculative(last_partial_text))
                        elif ev in ("transcript.partial", "transcript.final"):
                            det = (msg.get("language_code") or msg.get("detected_language") or ("" if direct_mode else msg.get("language")))
                            if det and det not in ("unknown", "auto") and role == "callee" and self.lang_b == "unknown":
                                try:
                                    self.lang_b = normalize_lang(det, allow_auto=False)
                                    await self.broadcast_json({"type": "lang_detected", "role": role, "lang": self.lang_b})
                                except ValueError:
                                    pass
                            if ev == "transcript.partial":
                                ptxt = msg.get("text", "").strip()
                                if not ptxt:
                                    continue
                                if (
                                    self.settings.fragment_hold_on_resume
                                    and pending_parts
                                    and pending_flush_task
                                    and not pending_flush_task.done()
                                    and not pending_hold_extended
                                ):
                                    pending_hold_extended = True
                                    cap_s = max(0.05, pending_hold_deadline - now) if pending_hold_deadline > 0 else (self.settings.fragment_max_hold_ms / 1000.0)
                                    pending_flush_task.cancel()
                                    pending_flush_task = asyncio.create_task(
                                        flush_pending_incomplete(last_audio_at or now, wait_s=cap_s)
                                    )
                                # Confirmed barge-in: >=2 meaningful words or >=400ms speech past 300ms TTS grace.
                                if self.barge_in_guards[role].should_barge_in_on_partial(ptxt):
                                    await self.barge_in(role)
                                last_partial_text = ptxt
                                if direct_mode:
                                    # Keep latest source-script partial so callee's own bubble shows
                                    # their original Kannada/Hindi/Telugu/Tamil alongside English!
                                    if len(ptxt) >= len(last_direct_src_text) or (not last_direct_src_text):
                                        last_direct_src_text = ptxt
                                await self.broadcast_json(
                                    {"type": "hearing", "role": role, "lang": src_lang, "text": ptxt}
                                )
                                if (not direct_mode) and self.settings.enable_speculative:
                                    dec = spec_tracker.on_partial(ptxt)
                                    if dec.action == "speculate":
                                        self._track_task(prefetch_speculative(dec.text))
                            else:
                                ftxt = msg.get("text", "").strip()
                                direct_src = last_direct_src_text if direct_mode else ""
                                last_partial_text = ""
                                last_direct_src_text = ""
                                if ftxt:
                                    eos_ref = speech_end_at or last_audio_at or now
                                    speech_end_at = None
                                    await dispatch_speculative_final(ftxt, eos_ref, now, direct_src_text=direct_src)
                        elif ev == "session.end":
                            if active_turn_task is not None and not active_turn_task.done():
                                try:
                                    await asyncio.wait_for(active_turn_task, timeout=4.0)
                                except (asyncio.TimeoutError, asyncio.CancelledError):
                                    pass
                            return
                        elif ev == "error":
                            logger.warning("room %s: STT event error for %s", self.room_id, role)
                            await self.send_json(role, {"type": "error", "message": "Speech recognition had a problem. Please say that again."})
                    return
                except SarvamAPIError as exc:
                    await self.broadcast_json({"type": "error", "status": exc.status, "message": exc.message})
                    return
                except asyncio.CancelledError:
                    return
                except Exception as exc:
                    reconnect_attempts += 1
                    if reconnect_attempts > 2 or self.ended or ws.closed:
                        logger.warning("room %s: STT stream failed for %s: %s", self.room_id, role, type(exc).__name__)
                        await self.send_json(role, {"type": "error", "message": "Speech recognition lost connection. Please try again."})
                        return
                    await self.send_json(role, {"type": "state", "speaker": role, "status": "reconnecting"})
                    await asyncio.sleep(0.5 * reconnect_attempts)
                    try:
                        await stt.close(note=f"room:{self.room_id}:{role}:reconnect")
                        stt._ws = None
                        await stt.connect()
                    except Exception:
                        pass

        async def enforce_call_limit() -> None:
            if self.started_at is None:
                return
            remaining = (self.started_at + self.settings.max_call_seconds + 2.0) - time.monotonic()
            if remaining > 0:
                await asyncio.sleep(remaining)
            if not self.ended and not ws.closed:
                await self.broadcast_json(
                    {"type": "limit_reached", "message": "Demo call time limit reached."}
                )
                try:
                    await ws.close(code=1000, message=b"Demo call time limit reached.")
                except Exception:
                    pass

        stt_task: Optional[asyncio.Task] = None
        limit_task: Optional[asyncio.Task] = asyncio.create_task(enforce_call_limit())
        hung_up = False
        try:
            async for ws_msg in ws:
                if self.started_at and (time.monotonic() - self.started_at) >= self.settings.max_call_seconds:
                    await self.broadcast_json(
                        {"type": "limit_reached", "message": "Demo call time limit reached."}
                    )
                    break

                if ws_msg.type == web.WSMsgType.BINARY:
                    if len(ws_msg.data) < 2 or (len(ws_msg.data) % 2) != 0:
                        continue
                    if self.peer_role(role) not in self.sockets:
                        # Nobody to hear it yet: don't spend STT/translate/TTS credits on an empty room.
                        self.preroll_buffers[role].clear()
                        continue
                    gate = self.echo_gates[role]
                    preroll = self.preroll_buffers[role]
                    if self.gate_mode == "aec+gate" and not gate.allow():
                        if gate.muted:
                            preroll.clear()
                        else:
                            in_hangover = gate.is_in_hangover()
                            allow_pb = self.settings.bargein_during_playback and not in_hangover
                            flush_early = preroll.push_gated_frame(
                                ws_msg.data,
                                in_hangover=in_hangover,
                                allow_during_playback=allow_pb,
                            )
                            if allow_pb:
                                guard = self.barge_in_guards[role]
                                if preroll.recent_speech_ms() >= self.settings.frame_ms:
                                    guard.on_speech_start()
                                else:
                                    guard.on_speech_end()
                                if guard.should_barge_in_on_audio():
                                    await self.barge_in(role)
                                    flush_early = True
                            if flush_early:
                                if allow_pb:
                                    last_audio_at = time.perf_counter()
                                gate.clear_playback_gate()
                                if stt_task is None:
                                    await stt.connect()
                                    stt_task = asyncio.create_task(pump_stt())
                                nfilter = self.noise_filters[role] if self.settings.enable_noise_filter else None
                                for pre_frame in preroll.drain_for_flush():
                                    await stt.send_audio(nfilter.process(pre_frame) if nfilter else pre_frame)
                        await self.send_json(role, {"type": "gate", **gate.snapshot(), **preroll.snapshot()})
                        continue
                    if self.gate_mode != "aec+gate" and gate.muted:
                        gate.dropped_frames += 1
                        preroll.clear()
                        await self.send_json(role, {"type": "gate", **gate.snapshot(), **preroll.snapshot()})
                        continue
                    last_audio_at = time.perf_counter()
                    if role in self.active_tts_tasks and self.barge_in_guards[role].should_barge_in_on_audio():
                        await self.barge_in(role)
                    if stt_task is None:
                        await stt.connect()
                        stt_task = asyncio.create_task(pump_stt())
                    nfilter = self.noise_filters[role] if self.settings.enable_noise_filter else None
                    if preroll.has_speech():
                        for pre_frame in preroll.drain_for_flush():
                            await stt.send_audio(nfilter.process(pre_frame) if nfilter else pre_frame)
                    else:
                        preroll.clear()
                    frame = nfilter.process(ws_msg.data) if nfilter else ws_msg.data
                    await stt.send_audio(frame)
                    await self.track_voice_sample(role, frame)
                elif ws_msg.type == web.WSMsgType.TEXT:
                    try:
                        ctrl = json.loads(ws_msg.data)
                    except (ValueError, TypeError):
                        await self.send_json(role, {"type": "error", "message": "Invalid JSON control message."})
                        continue
                    if not isinstance(ctrl, dict):
                        await self.send_json(role, {"type": "error", "message": "Control message must be a JSON object."})
                        continue
                    ctype = ctrl.get("type")
                    if not isinstance(ctype, str):
                        continue
                    if ctype == "mute":
                        val = ctrl.get("value")
                        if not isinstance(val, bool):
                            await self.send_json(role, {"type": "error", "message": "mute.value must be a boolean."})
                            continue
                        gate = self.echo_gates[role]
                        gate.muted = val
                        if gate.muted:
                            self.preroll_buffers[role].clear()
                        await self.send_json(role, {"type": "gate", **gate.snapshot(), **self.preroll_buffers[role].snapshot()})
                    elif ctype == "gate_mode":
                        mode = ctrl.get("mode")
                        if isinstance(mode, str) and mode in ("aec+gate", "aec_only"):
                            self.gate_mode = mode
                            await self.broadcast_json({"type": "gate_mode", "mode": mode})
                    elif ctype == "barge_in":
                        if await self.barge_in(role, force=True):
                            preroll = self.preroll_buffers[role]
                            if preroll.has_speech():
                                if stt_task is None:
                                    await stt.connect()
                                    stt_task = asyncio.create_task(pump_stt())
                                for pre_frame in preroll.drain_for_flush():
                                    await stt.send_audio(pre_frame)
                    elif ctype == "hangup":
                        hung_up = True
                        self.someone_hung_up = True
                        await stt.finish()
                        break
                    elif ctype == "own_voice":
                        enabled = ctrl.get("enabled")
                        if not isinstance(enabled, bool):
                            await self.send_json(role, {"type": "error", "message": "own_voice.enabled must be a boolean."})
                            continue
                        await self.set_own_voice(role, enabled)
                    elif ctype == "roman_captions":
                        enabled = ctrl.get("enabled")
                        if not isinstance(enabled, bool):
                            await self.send_json(role, {"type": "error", "message": "roman_captions.enabled must be a boolean."})
                            continue
                        if enabled:
                            self.roman_enabled.add(role)
                        else:
                            self.roman_enabled.discard(role)
                    elif ctype == "slow_voice":
                        enabled = ctrl.get("enabled")
                        if not isinstance(enabled, bool):
                            await self.send_json(role, {"type": "error", "message": "slow_voice.enabled must be a boolean."})
                            continue
                        if enabled:
                            self.slow_voice.add(role)
                            self._track_task(self._prewarm_slow_tts(role))
                        else:
                            self.slow_voice.discard(role)
                    elif ctype == "ping":
                        await self.send_json(role, {"type": "pong"})
        finally:
            if limit_task is not None and not limit_task.done():
                limit_task.cancel()
            # Log STT usage synchronously first so cancellation during shutdown never drops billing.
            stt.flush_usage(note=f"room:{self.room_id}:{role}")
            if stt_task is not None:
                try:
                    await asyncio.wait_for(stt_task, timeout=2.0)
                except (asyncio.TimeoutError, asyncio.CancelledError):
                    stt_task.cancel()
            if pending_flush_task is not None and not pending_flush_task.done():
                pending_flush_task.cancel()
            # Don't cancel active_turn_task here: the listener is still on the call, so the speaker's
            # last sentence should still reach them (session.end above already waited for it).
            if pending_parts:
                peer_ws = self.sockets.get(peer)
                if peer_ws is not None and not peer_ws.closed and not self.ended:
                    merged = pending_parts[0]
                    for frag in pending_parts[1:]:
                        merged = join_fragments(merged, frag)
                    merged_src = " ".join(s for s in pending_direct_src if s).strip()
                    pending_parts = []
                    pending_direct_src = []
                    last_fragment_at = None
                    pending_hold_deadline = 0.0
                    pending_hold_extended = False
                    try:
                        await asyncio.wait_for(
                            handle_merged_final(merged, last_audio_at or time.perf_counter(), direct_src_text=merged_src),
                            timeout=5.0,
                        )
                    except Exception:
                        pass
                else:
                    pending_parts = []
                    pending_direct_src = []
            await stt.close(note=f"room:{self.room_id}:{role}")
            if self.sockets.get(role) is ws:  # a reconnect may already own this seat
                self.sockets.pop(role, None)
                # They left: stop the voice still being made for them (not a barge-in, so no count/broadcast).
                tts_task = self.active_tts_tasks.pop(role, None)
                if tts_task is not None and not tts_task.done():
                    tts_task.cancel()
            await self.broadcast_json({"type": "participants", "roles": sorted(self.sockets.keys())})
            if not self.sockets:
                if hung_up or self.someone_hung_up:
                    await self.close()
                else:
                    # Unexpected drop: keep the room for a reconnect instead of killing the call.
                    self._empty_close_task = asyncio.create_task(self._close_if_still_empty(self.RECONNECT_GRACE_S))


class RoomManager:
    def __init__(
        self,
        settings: Settings,
        translator: TranslateClient,
        limiter: JudgeLimiter,
        *,
        llm_translator: StreamingLLMTranslator | None = None,
        transliterator: TransliterateClient | None = None,
    ) -> None:
        self.settings = settings
        self.translator = translator
        self.llm_translator = llm_translator
        self.transliterator = transliterator
        self.limiter = limiter
        self.rooms: Dict[str, CallRoom] = {}
        # Tiny rolling counter of recent turn outcomes: (errored, fallback).
        self._turn_outcomes: Deque[Tuple[bool, bool]] = deque(maxlen=50)

    def record_turn_outcome(self, errored: bool, fallback: bool = False) -> None:
        self._turn_outcomes.append((bool(errored), bool(fallback)))

    def turn_health_snapshot(self) -> dict:
        total = len(self._turn_outcomes)
        errors = sum(1 for e, _ in self._turn_outcomes if e)
        fallbacks = sum(1 for e, f in self._turn_outcomes if not e and f)
        bad = errors + fallbacks
        return {
            "window": self._turn_outcomes.maxlen or 50,
            "turns": total,
            "errors": errors,
            "fallbacks": fallbacks,
            "error_rate": round(bad / total, 4) if total else 0.0,
        }

    ENDED_ROOM_TTL_S = 600.0
    UNJOINED_ROOM_TTL_S = 3600.0  # a link nobody ever opened is dropped after an hour

    def prune_ended_rooms(self, *, ttl_s: float | None = None, now: float | None = None) -> int:
        ts = time.time() if now is None else now
        limit = self.ENDED_ROOM_TTL_S if ttl_s is None else ttl_s
        stale = [rid for rid, r in self.rooms.items() if r.ended and (ts - r.created_at) >= limit]
        stale += [
            rid for rid, r in self.rooms.items()
            if not r.ended and not r.sockets and r.started_at is None
            and (ts - r.created_at) >= self.UNJOINED_ROOM_TTL_S
        ]
        for rid in stale:
            self.rooms.pop(rid, None)
        return len(stale)

    def create_room(
        self,
        lang_a: str,
        lang_b: str,
        *,
        gate_mode: str = "aec+gate",
        caller_voice: str | None = None,
        callee_voice: str | None = None,
        clone_voice: bool = False,
        guest: bool = False,
    ) -> CallRoom:
        self.prune_ended_rooms()
        room_id = secrets.token_urlsafe(12)  # share-link id: 96 bits, unguessable
        room = CallRoom(
            room_id,
            lang_a,
            lang_b,
            replace(self.settings, max_call_seconds=self.settings.guest_call_seconds) if guest else self.settings,
            self.translator,
            llm_translator=self.llm_translator,
            gate_mode=gate_mode,
            caller_voice=caller_voice,
            callee_voice=callee_voice,
            clone_voice=clone_voice,
            on_turn_outcome=self.record_turn_outcome,
            transliterator=self.transliterator,
        )
        room.guest = guest
        self.rooms[room_id] = room
        return room

    def is_guest_room(self, room_id: str) -> bool:
        room = self.rooms.get(room_id)
        return bool(room and room.guest)

    def get(self, room_id: str) -> Optional[CallRoom]:
        return self.rooms.get(room_id)

    PENDING_JOIN_GRACE_S = 180.0  # an un-joined room holds a slot for at most 3 minutes

    def active_count(self, *, now: float | None = None, guests_only: bool = False) -> int:
        """Rooms with someone connected, plus freshly created rooms still waiting for a join."""
        ts = time.time() if now is None else now
        return sum(
            1
            for r in self.rooms.values()
            if (not guests_only or r.guest) and not r.ended and (r.sockets or ts - r.created_at < self.PENDING_JOIN_GRACE_S)
        )

    def can_accept_room(self) -> bool:
        return self.active_count() < max(1, self.settings.max_concurrent_rooms)
