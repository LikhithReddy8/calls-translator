"""Auto-Talk (M3): async translated voice messages between caller (lang_a) and callee (lang_b).

State flow:
  1. Caller submits voice (16 kHz PCM16) or text in lang_a -> translated to lang_b
     + synthesized to cached WAV (`outgoing.wav`). Status: "pending_reply".
  2. Callee opens /autotalk/{id}, plays cached `outgoing.wav`, and records/sends a
     reply in lang_b -> translated to lang_a + synthesized to cached WAV (`reply.wav`).
     Status: "replied".
  3. Replaying either audio file reads straight from disk (zero re-billing).
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import asdict, dataclass, field
import io
import json
from pathlib import Path
import secrets
import time
from typing import Dict, List, Optional
import wave

from .config import Settings
from .languages import normalize_lang, uses_direct_stt_translate
from .sarvam_client import PersistentSTTStream, PersistentTTSStream, PremiumTTSClient, StreamingLLMTranslator

SAMPLE_RATE = 16000
# Credit guards for the public demo: TTS/translate bill per character, STT per minute.
MAX_TEXT_CHARS = 500
MAX_AUDIO_SECONDS = 60
MAX_AUDIO_B64_CHARS = (SAMPLE_RATE * 2 * MAX_AUDIO_SECONDS * 4) // 3 + 4


def check_input_size(text: str, audio_b64: str) -> None:
    if len((text or "").strip()) > MAX_TEXT_CHARS:
        raise ValueError(f"Message too long (max {MAX_TEXT_CHARS} characters).")
    if len(audio_b64 or "") > MAX_AUDIO_B64_CHARS:
        raise ValueError(f"Recording too long (max {MAX_AUDIO_SECONDS} seconds).")


def wrap_pcm16_wav(pcm_bytes: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Wrap raw mono 16-bit little-endian PCM in a standard RIFF/WAV header."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


@dataclass
class AutoTalkMessage:
    msg_id: str
    lang_a: str
    lang_b: str
    status: str  # "pending_reply" | "replied"
    created_at: float
    caller_text: str
    outgoing_text: str
    outgoing_audio_ready: bool = False
    outgoing_latency_ms: int = 0
    replied_at: Optional[float] = None
    callee_text: str = ""
    reply_text: str = ""
    reply_audio_ready: bool = False
    reply_latency_ms: int = 0
    notes: List[str] = field(default_factory=list)
    owner: str = ""  # opaque per-device token; never returned to clients

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("owner", None)
        d["share_url"] = f"/autotalk/{self.msg_id}"
        d["outgoing_audio_url"] = f"/api/autotalk/{self.msg_id}/audio/outgoing" if self.outgoing_audio_ready else None
        d["reply_audio_url"] = f"/api/autotalk/{self.msg_id}/audio/reply" if self.reply_audio_ready else None
        return d


class AutoTalkStore:
    """Filesystem-backed store (JSON index + WAV audio cache) with zero paid DB."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir)
        self.audio_dir = self.base_dir / "audio"
        self.meta_path = self.base_dir / "messages.json"
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self._items: Dict[str, AutoTalkMessage] = {}
        self._load()

    def _load(self) -> None:
        if not self.meta_path.is_file():
            return
        try:
            raw = json.loads(self.meta_path.read_text(encoding="utf-8"))
        except Exception:
            return
        for row in raw:
            try:
                allowed = {k: v for k, v in row.items() if k in AutoTalkMessage.__dataclass_fields__}
                msg = AutoTalkMessage(**allowed)
                self._items[msg.msg_id] = msg
            except TypeError:
                continue

    def _save(self) -> None:
        rows = [asdict(m) for m in sorted(self._items.values(), key=lambda x: x.created_at, reverse=True)]
        self.meta_path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")

    def audio_path(self, msg_id: str, kind: str) -> Path:
        if kind not in ("outgoing", "reply"):
            raise ValueError(f"Invalid audio kind: {kind!r}")
        return self.audio_dir / f"{msg_id}_{kind}.wav"

    def save_audio(self, msg_id: str, kind: str, wav_bytes: bytes) -> Path:
        path = self.audio_path(msg_id, kind)
        path.write_bytes(wav_bytes)
        return path

    def read_audio(self, msg_id: str, kind: str) -> Optional[bytes]:
        path = self.audio_path(msg_id, kind)
        return path.read_bytes() if path.is_file() else None

    def put(self, msg: AutoTalkMessage) -> AutoTalkMessage:
        self._items[msg.msg_id] = msg
        self._save()
        return msg

    def get(self, msg_id: str) -> Optional[AutoTalkMessage]:
        return self._items.get(msg_id)

    def delete(self, msg_id: str, *, owner: str) -> bool:
        """Delete an Auto-Talk message and its cached WAV files if owned by `owner`."""
        msg = self._items.get(msg_id)
        if msg is None or not owner or msg.owner != owner:
            return False
        self._items.pop(msg_id, None)
        self._save()
        for kind in ("outgoing", "reply"):
            self.audio_path(msg_id, kind).unlink(missing_ok=True)
        return True

    def list_all(self, limit: int = 50, *, owner: Optional[str] = None) -> List[AutoTalkMessage]:
        items = [m for m in self._items.values() if owner is None or m.owner == owner]
        return sorted(items, key=lambda x: x.created_at, reverse=True)[:limit]


class AutoTalkService:
    """Orchestrates STT -> translate -> cached TTS for Auto-Talk messages."""

    def __init__(
        self,
        settings: Settings,
        store: AutoTalkStore,
        llm_translator: StreamingLLMTranslator,
        *,
        premium_tts: PremiumTTSClient | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.llm_translator = llm_translator
        self._owns_premium_tts = premium_tts is None
        self.premium_tts = premium_tts or PremiumTTSClient(settings)

    async def close(self) -> None:
        if self._owns_premium_tts:
            await self.premium_tts.close()

    async def _transcribe_pcm(self, pcm_bytes: bytes, lang_code: str, *, mode: str, note: str) -> str:
        stt = PersistentSTTStream(self.settings, lang_code, mode=mode, vad_silence_ms=350)
        finals: List[str] = []
        frame_bytes = 640
        silence = b"\x00" * frame_bytes
        try:
            await stt.connect()

            async def reader():
                async for msg in stt.events():
                    ev = msg.get("event")
                    if ev == "transcript.final":
                        txt = msg.get("text", "").strip()
                        if txt:
                            finals.append(txt)
                    elif ev == "session.end":
                        break

            rt = asyncio.create_task(reader())
            for i in range(0, len(pcm_bytes), frame_bytes):
                chunk = pcm_bytes[i : i + frame_bytes]
                if len(chunk) < frame_bytes:
                    chunk += b"\x00" * (frame_bytes - len(chunk))
                await stt.send_audio(chunk)
                await asyncio.sleep(0.01)
            for _ in range(45):
                await stt.send_audio(silence)
                await asyncio.sleep(0.01)
            await stt.finish()
            await asyncio.wait_for(rt, timeout=12.0)
        finally:
            stt.flush_usage(note=note)
            await stt.close(note=note)
        return " ".join(finals).strip()

    async def _synthesize_wav(self, text: str, lang_code: str, *, note: str) -> bytes:
        # Prefer Sarvam's latest TTS model (non-live REST) when configured; fall back to flash WS.
        wav = await self.premium_tts.synthesize_wav(text, lang_code, note=note)
        if wav is not None:
            return wav
        tts = PersistentTTSStream(self.settings, lang_code)
        pcm = bytearray()

        async def collect(chunk: bytes, _ttfa) -> None:
            pcm.extend(chunk)

        try:
            await tts.stream_text(text, collect, note=note)
        finally:
            await tts.close()
        return wrap_pcm16_wav(bytes(pcm), sample_rate=self.settings.sample_rate)

    async def create_message(
        self,
        *,
        lang_a: str,
        lang_b: str,
        text: str = "",
        audio_b64: str = "",
        owner: str = "",
    ) -> AutoTalkMessage:
        check_input_size(text, audio_b64)
        t0 = time.perf_counter()
        la = normalize_lang(lang_a, allow_auto=False)
        lb = normalize_lang(lang_b, allow_auto=False)
        msg_id = secrets.token_urlsafe(12)  # share-link id: 96 bits, unguessable

        src_text = text.strip()
        if not src_text and audio_b64:
            pcm = base64.b64decode(audio_b64)
            src_text = await self._transcribe_pcm(pcm, la, mode="transcribe", note=f"autotalk:{msg_id}:in")
        if not src_text:
            raise ValueError("Provide either text or spoken audio.")

        out_text, _tr_ms, notes = await self.llm_translator.translate(
            src_text, la, lb, note=f"autotalk:{msg_id}:out"
        )
        wav = await self._synthesize_wav(out_text, lb, note=f"autotalk:{msg_id}:out")
        self.store.save_audio(msg_id, "outgoing", wav)

        elapsed_ms = round((time.perf_counter() - t0) * 1000)
        msg = AutoTalkMessage(
            msg_id=msg_id,
            owner=owner,
            lang_a=la,
            lang_b=lb,
            status="pending_reply",
            created_at=time.time(),
            caller_text=src_text,
            outgoing_text=out_text,
            outgoing_audio_ready=True,
            outgoing_latency_ms=elapsed_ms,
            notes=notes,
        )
        return self.store.put(msg)

    async def submit_reply(
        self,
        msg_id: str,
        *,
        text: str = "",
        audio_b64: str = "",
    ) -> AutoTalkMessage:
        msg = self.store.get(msg_id)
        if msg is None:
            raise KeyError(f"Auto-Talk message not found: {msg_id}")
        if msg.status == "replied":
            raise ValueError("This message already has a reply.")
        check_input_size(text, audio_b64)
        t0 = time.perf_counter()
        direct = uses_direct_stt_translate(msg.lang_b, msg.lang_a)

        callee_text = text.strip()
        reply_text = ""
        notes: List[str] = []
        if not callee_text and audio_b64:
            pcm = base64.b64decode(audio_b64)
            if direct:
                reply_text = await self._transcribe_pcm(
                    pcm, msg.lang_b, mode="translate", note=f"autotalk:{msg_id}:reply"
                )
                callee_text = "(voice message)"
            else:
                callee_text = await self._transcribe_pcm(
                    pcm, msg.lang_b, mode="transcribe", note=f"autotalk:{msg_id}:reply"
                )
        if not callee_text and not reply_text:
            raise ValueError("Provide either reply text or spoken audio.")

        if not reply_text:
            reply_text, _tr_ms, notes = await self.llm_translator.translate(
                callee_text, msg.lang_b, msg.lang_a, note=f"autotalk:{msg_id}:reply"
            )
        wav = await self._synthesize_wav(reply_text, msg.lang_a, note=f"autotalk:{msg_id}:reply")
        self.store.save_audio(msg_id, "reply", wav)

        msg.status = "replied"
        msg.replied_at = time.time()
        msg.callee_text = callee_text
        msg.reply_text = reply_text
        msg.reply_audio_ready = True
        msg.reply_latency_ms = round((time.perf_counter() - t0) * 1000)
        msg.notes = list(msg.notes) + notes
        return self.store.put(msg)
