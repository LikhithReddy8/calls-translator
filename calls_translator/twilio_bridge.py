"""Twilio Media Streams PSTN bridge adapter (M8).

Converts Twilio's 8 kHz G.711 mu-law WebSocket protocol (`connected`, `start`,
`media`, `mark`, `stop`) to/from 16 kHz signed 16-bit linear PCM used by CallRoom
and Sarvam APIs using pure-Python G.711 mu-law and PCM16 resampling in
``audio_codec`` (no ``audioop`` dependency, Python 3.13+ compatible).

Ready for live PSTN the moment TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and
TWILIO_FROM_NUMBER are configured — no architecture changes needed.
"""

from __future__ import annotations


import base64
import json
import os
from typing import Awaitable, Callable, Optional
from aiohttp import web

from .audio_codec import lin2ulaw, resample_pcm16, ulaw2lin

TWILIO_RATE = 8000
APP_RATE = 16000
MULAW_CHUNK_BYTES = 160  # 20 ms at 8 kHz mu-law


def mulaw8k_to_pcm16k(mulaw_bytes: bytes) -> bytes:
    """Decode 8 kHz mu-law to 16 kHz signed 16-bit little-endian PCM."""
    if not mulaw_bytes:
        return b""
    pcm8 = ulaw2lin(mulaw_bytes)
    return resample_pcm16(pcm8, TWILIO_RATE, APP_RATE)


def pcm16k_to_mulaw8k(pcm16_bytes: bytes) -> bytes:
    """Downsample 16 kHz signed 16-bit PCM and encode as 8 kHz mu-law."""
    if not pcm16_bytes:
        return b""
    pcm8 = resample_pcm16(pcm16_bytes, APP_RATE, TWILIO_RATE)
    return lin2ulaw(pcm8)


def build_twiml_response(ws_url: str, *, greeting: str = "Connecting your translated call.") -> str:
    """Return TwiML XML that connects an answered phone call to our Media Stream WS."""
    safe_ws = ws_url.replace("&", "&amp;")
    safe_greet = greeting.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f"<Say>{safe_greet}</Say>"
        "<Connect>"
        f'<Stream url="{safe_ws}" />'
        "</Connect>"
        "</Response>"
    )


def twilio_configured() -> bool:
    return bool(
        os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
        and os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
        and os.environ.get("TWILIO_FROM_NUMBER", "").strip()
    )


class TwilioMediaBridge:
    """Handles one Twilio Media Streams WebSocket session cleanly."""

    def __init__(
        self,
        ws: web.WebSocketResponse,
        *,
        on_audio_pcm16k: Callable[[bytes], Awaitable[None]],
        on_stop: Optional[Callable[[], Awaitable[None]]] = None,
    ) -> None:
        self.ws = ws
        self.on_audio_pcm16k = on_audio_pcm16k
        self.on_stop = on_stop
        self.stream_sid: Optional[str] = None
        self.call_sid: Optional[str] = None
        self.custom_params: dict = {}
        self.media_in_count = 0
        self.media_out_count = 0
        self.marks_acked: list[str] = []
        self._mark_seq = 0

    async def send_pcm16k(self, pcm16_bytes: bytes, *, mark_name: str | None = None) -> None:
        """Encode 16 kHz PCM16 to 8 kHz mu-law chunks and emit Twilio `media` + optional `mark`."""
        if not self.stream_sid or self.ws.closed:
            return
        mulaw = pcm16k_to_mulaw8k(pcm16_bytes)
        for i in range(0, len(mulaw), MULAW_CHUNK_BYTES):
            chunk = mulaw[i : i + MULAW_CHUNK_BYTES]
            await self.ws.send_json(
                {
                    "event": "media",
                    "streamSid": self.stream_sid,
                    "media": {"payload": base64.b64encode(chunk).decode("ascii")},
                }
            )
            self.media_out_count += 1
        self._mark_seq += 1
        mname = mark_name or f"turn_{self._mark_seq}"
        await self.ws.send_json(
            {
                "event": "mark",
                "streamSid": self.stream_sid,
                "mark": {"name": mname},
            }
        )

    async def run(self) -> dict:
        """Consume Twilio WS events until `stop` or disconnect."""
        async for ws_msg in self.ws:
            if ws_msg.type != web.WSMsgType.TEXT:
                continue
            data = json.loads(ws_msg.data)
            ev = data.get("event")
            if ev == "connected":
                continue
            if ev == "start":
                start_obj = data.get("start") or {}
                self.stream_sid = start_obj.get("streamSid") or data.get("streamSid")
                self.call_sid = start_obj.get("callSid")
                self.custom_params = start_obj.get("customParameters") or {}
            elif ev == "media":
                payload = (data.get("media") or {}).get("payload", "")
                if payload:
                    self.media_in_count += 1
                    pcm16 = mulaw8k_to_pcm16k(base64.b64decode(payload))
                    await self.on_audio_pcm16k(pcm16)
            elif ev == "mark":
                mname = (data.get("mark") or {}).get("name", "")
                if mname:
                    self.marks_acked.append(mname)
            elif ev == "stop":
                if self.on_stop is not None:
                    await self.on_stop()
                break
        return {
            "stream_sid": self.stream_sid,
            "call_sid": self.call_sid,
            "media_in": self.media_in_count,
            "media_out": self.media_out_count,
            "marks_acked": list(self.marks_acked),
        }
