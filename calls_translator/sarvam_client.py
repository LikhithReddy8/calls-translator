"""Persistent Sarvam AI clients with HTTP/WS reuse, rate tracking, and usage metering."""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import time
from typing import AsyncIterator, Awaitable, Callable, List, Optional, Tuple
import httpx
import websockets

from .config import Settings
from .glossary import finalize_translation, prepare_for_translate
from .languages import get_language
from .pipeline import split_clauses
from .usage import record_usage

STT_WS_BASE = "wss://api.sarvam.ai/speech-to-text-realtime/ws"
TTS_WS_BASE = "wss://api.sarvam.ai/text-to-speech/ws"
TRANSLATE_URL = "https://api.sarvam.ai/translate"


class SarvamAPIError(RuntimeError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"Sarvam API error ({status}): {message}")
        self.status = status
        self.message = message


class TranslateClient:
    """Keep-alive HTTP client for mayura:v1 with glossary protection and usage logging."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._http = httpx.AsyncClient(
            timeout=httpx.Timeout(12.0, connect=5.0),
            limits=httpx.Limits(max_keepalive_connections=6, max_connections=10),
        )
        self._recent_calls: List[float] = []

    async def warm(self) -> None:
        """No-billing TCP/TLS pre-connect hint (safe no-op if network unavailable)."""
        try:
            await self._http.head("https://api.sarvam.ai/", timeout=3.0)
        except Exception:
            pass

    async def close(self) -> None:
        await self._http.aclose()

    def _check_rpm(self) -> None:
        now = time.monotonic()
        self._recent_calls = [t for t in self._recent_calls if now - t < 60.0]
        if len(self._recent_calls) >= self.settings.translate_rpm_limit:
            raise SarvamAPIError(429, "Client-side translate RPM guard reached (60/min).")
        self._recent_calls.append(now)

    async def translate(
        self,
        text: str,
        src_lang: str,
        tgt_lang: str,
        *,
        mode: str = "modern-colloquial",
        use_glossary: bool = True,
        note: str = "",
    ) -> Tuple[str, float, List[str]]:
        """Translate text, returning (translated_text, latency_ms, glossary_notes)."""
        cleaned = text.strip()
        if not cleaned or src_lang == tgt_lang:
            return cleaned, 0.0, []
        if not self.settings.sarvam_api_key:
            raise SarvamAPIError(401, "SARVAM_API_KEY is not configured.")

        self._check_rpm()
        prepared = prepare_for_translate(cleaned, src_lang, tgt_lang) if use_glossary else None
        payload_text = prepared.text if prepared else cleaned
        api_src = "auto" if src_lang == "unknown" else src_lang

        t0 = time.perf_counter()
        resp = await self._http.post(
            TRANSLATE_URL,
            headers={"api-subscription-key": self.settings.sarvam_api_key},
            json={
                "input": payload_text,
                "source_language_code": api_src,
                "target_language_code": tgt_lang,
                "model": "mayura:v1",
                "mode": mode,
            },
        )
        dt_ms = (time.perf_counter() - t0) * 1000.0
        if resp.status_code == 402:
            raise SarvamAPIError(402, "Sarvam credits exhausted (402).")
        if resp.status_code == 429:
            raise SarvamAPIError(429, "Sarvam translate rate limit hit (429).")
        if resp.status_code >= 400:
            raise SarvamAPIError(resp.status_code, resp.text[:200])

        raw_out = resp.json().get("translated_text", "")
        record_usage(
            "translate",
            "mayura:v1",
            chars=len(payload_text),
            note=note,
            path=self.settings.usage_path,
        )
        notes: List[str] = []
        final_out = raw_out
        if prepared is not None:
            final_out, notes = finalize_translation(raw_out, prepared, tgt_lang)
        return final_out, dt_ms, notes


class PersistentTTSStream:
    """Single warm WebSocket connection to Bulbul TTS for one language/speaker."""

    def __init__(
        self,
        settings: Settings,
        lang_code: str,
        *,
        speaker: str | None = None,
        sample_rate: int | None = None,
        encoding: str = "linear16",
    ) -> None:
        spec = get_language(lang_code)
        self.settings = settings
        self.lang_code = spec.code
        self.model = spec.tts_model
        self.speaker = speaker or spec.chat_speaker
        self.sample_rate = sample_rate or settings.sample_rate
        self.encoding = encoding
        self._ws = None
        self._lock = asyncio.Lock()
        self._keepalive_task: Optional[asyncio.Task] = None
        self._closed = False

    async def connect(self) -> None:
        if self._ws is not None and self._ws.state.name == "OPEN":
            return
        url = f"{TTS_WS_BASE}?model={self.model}&send_completion_event=true"
        self._ws = await websockets.connect(
            url,
            additional_headers={"Api-Subscription-Key": self.settings.sarvam_api_key},
            ping_interval=None,
        )
        await self._ws.send(
            json.dumps(
                {
                    "type": "config",
                    "data": {
                        "language_code": self.lang_code,
                        "speaker": self.speaker,
                        "output_audio_codec": self.encoding,
                        "speech_sample_rate": str(self.sample_rate),
                    },
                }
            )
        )
        if self._keepalive_task is None or self._keepalive_task.done():
            self._keepalive_task = asyncio.create_task(self._keepalive_loop())

    async def _keepalive_loop(self) -> None:
        try:
            while not self._closed:
                await asyncio.sleep(28.0)
                if self._ws is None or self._ws.state.name != "OPEN":
                    continue
                if self._lock.locked():
                    continue
                try:
                    await self._ws.send(json.dumps({"type": "ping"}))
                except Exception:
                    break
        except asyncio.CancelledError:
            pass

    async def close(self) -> None:
        self._closed = True
        if self._keepalive_task and not self._keepalive_task.done():
            self._keepalive_task.cancel()
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None

    async def _synthesize_segment(
        self,
        text: str,
        on_chunk: Callable[[bytes, Optional[float]], Awaitable[None]],
        *,
        is_first_segment: bool,
    ) -> Tuple[int, Optional[float]]:
        """Stream one flushed segment over the warm socket; retry once on drop."""
        for attempt in range(2):
            try:
                await self.connect()
                assert self._ws is not None
                t0 = time.perf_counter()
                await self._ws.send(json.dumps({"type": "text", "data": {"text": text}}))
                await self._ws.send(json.dumps({"type": "flush"}))
                ttfa_ms: Optional[float] = None
                total_bytes = 0
                first_chunk = True
                while True:
                    raw = await asyncio.wait_for(self._ws.recv(), timeout=15.0)
                    msg = json.loads(raw)
                    mtype = msg.get("type")
                    if mtype == "audio":
                        chunk = base64.b64decode(msg["data"]["audio"])
                        if first_chunk and chunk[:4] == b"RIFF":
                            chunk = chunk[44:]
                        first_chunk = False
                        if not chunk:
                            continue
                        if ttfa_ms is None:
                            ttfa_ms = (time.perf_counter() - t0) * 1000.0
                            await on_chunk(chunk, ttfa_ms if is_first_segment else None)
                        else:
                            await on_chunk(chunk, None)
                        total_bytes += len(chunk)
                    elif mtype == "event" and msg.get("data", {}).get("event_type") == "final":
                        break
                    elif mtype == "error":
                        raise SarvamAPIError(422, json.dumps(msg.get("data", msg)))
                return total_bytes, ttfa_ms
            except (websockets.ConnectionClosed, asyncio.TimeoutError):
                self._ws = None
                if attempt == 1:
                    raise
        return 0, None

    async def stream_text(
        self,
        text: str,
        on_chunk: Callable[[bytes, Optional[float]], Awaitable[None]],
        *,
        clause_streaming: bool | None = None,
        note: str = "",
    ) -> Tuple[int, Optional[float]]:
        """Stream text (optionally clause-by-clause) and log usage."""
        cleaned = text.strip()
        if not cleaned:
            return 0, None
        use_clauses = self.settings.enable_clause_tts if clause_streaming is None else clause_streaming
        clauses = split_clauses(cleaned) if use_clauses else [cleaned]

        async with self._lock:
            total_bytes = 0
            first_ttfa: Optional[float] = None
            for idx, clause in enumerate(clauses):
                seg_bytes, seg_ttfa = await self._synthesize_segment(
                    clause,
                    on_chunk,
                    is_first_segment=(idx == 0),
                )
                total_bytes += seg_bytes
                if first_ttfa is None and seg_ttfa is not None:
                    first_ttfa = seg_ttfa

        record_usage(
            "tts",
            self.model,
            chars=len(cleaned),
            note=note,
            path=self.settings.usage_path,
        )
        return total_bytes, first_ttfa


class PersistentSTTStream:
    """Warm WebSocket connection to saaras:v4 realtime STT (transcribe or translate)."""

    def __init__(
        self,
        settings: Settings,
        lang_code: str,
        *,
        mode: str = "transcribe",
        encoding: str = "linear16",
        sample_rate: int | None = None,
        vad_silence_ms: int | None = None,
    ) -> None:
        self.settings = settings
        self.lang_code = lang_code
        self.mode = mode
        self.encoding = encoding
        self.sample_rate = sample_rate or settings.sample_rate
        self.vad_silence_ms = vad_silence_ms or settings.vad_silence_ms
        self._ws = None
        self._audio_bytes_sent = 0
        self._usage_logged = False

    def build_url(self) -> str:
        return (
            f"{STT_WS_BASE}"
            f"?language_code={self.lang_code}&model=saaras:v4&mode={self.mode}"
            f"&stream_type=fast&endpointing=vad"
            f"&silence_duration_ms={self.vad_silence_ms}"
            f"&encoding={self.encoding}&sample_rate={self.sample_rate}"
        )

    async def connect(self) -> None:
        if self._ws is not None and self._ws.state.name == "OPEN":
            return
        self._ws = await websockets.connect(
            self.build_url(),
            additional_headers={"API-SUBSCRIPTION-KEY": self.settings.sarvam_api_key},
        )

    async def send_audio(self, pcm_bytes: bytes) -> None:
        await self.connect()
        assert self._ws is not None
        self._audio_bytes_sent += len(pcm_bytes)
        await self._ws.send(
            json.dumps(
                {
                    "event": "audio_input",
                    "audio": base64.b64encode(pcm_bytes).decode("ascii"),
                }
            )
        )

    async def finish(self) -> None:
        if self._ws is not None and self._ws.state.name == "OPEN":
            await self._ws.send(json.dumps({"event": "end"}))

    async def events(self) -> AsyncIterator[dict]:
        await self.connect()
        assert self._ws is not None
        async for raw in self._ws:
            yield json.loads(raw)

    def flush_usage(self, note: str = "") -> None:
        if self._usage_logged or self._audio_bytes_sent <= 0:
            return
        self._usage_logged = True
        bps = self.sample_rate * (1 if self.encoding == "mulaw" else 2)
        sec = self._audio_bytes_sent / float(bps)
        record_usage(
            "stt",
            "saaras:v4",
            audio_sec=sec,
            note=note,
            path=self.settings.usage_path,
        )

    async def close(self, note: str = "") -> None:
        self.flush_usage(note=note)
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
