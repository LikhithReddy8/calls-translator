"""Cached one-line spoken greetings for the elder-first callee incoming-call screen (M23).

Uses Sarvam's latest TTS model (env `PREMIUM_TTS_MODEL`, never logged) when available for
the language, falling back to `bulbul:v4-flash` / `bulbul:v3` WS. Each language WAV is cached
on disk under `<cache_dir>/greetings/<lang>.wav` so subsequent answers cost 0 API calls.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict, Optional

from .autotalk import wrap_pcm16_wav
from .config import Settings
from .languages import get_language, normalize_lang
from .sarvam_client import PersistentTTSStream, PremiumTTSClient

logger = logging.getLogger(__name__)

# Generic, warm one-line greeting per language (no brand/family-specific nicknames).
GREETING_TEXTS: Dict[str, str] = {
    "en-IN": "Incoming call. Just speak normally after answering.",
    "kn-IN": "ಕರೆ ಬರುತ್ತಿದೆ. ಈಗ ಸಾಮಾನ್ಯವಾಗಿ ಮಾತನಾಡಿ.",
    "hi-IN": "कॉल आ रही है। अब सामान्य रूप से बात करें।",
    "te-IN": "కాల్ వస్తోంది. ఇప్పుడు సాధారణంగా మాట్లాడండి.",
    "ta-IN": "அழைப்பு வருகிறது. இப்போது சாதாரணமாகப் பேசுங்கள்.",
    "ml-IN": "കോൾ വരുന്നുണ്ട്. ഇനി സാധാരണ പോലെ സംസാരിക്കൂ.",
    "mr-IN": "कॉल येत आहे. आता नेहमीप्रमाणे बोला.",
    "bn-IN": "কল আসছে। এখন স্বাভাবিকভাবে কথা বলুন।",
    "gu-IN": "કોલ આવી રહ્યો છે. હવે સામાન્ય રીતે વાત કરો.",
    "pa-IN": "ਕਾਲ ਆ ਰਹੀ ਹੈ। ਹੁਣ ਆਮ ਵਾਂਗ ਗੱਲ ਕਰੋ।",
    "od-IN": "କଲ୍ ଆସୁଛି। ଏବେ ସାଧାରଣ ଭାବରେ କଥା ହୁଅନ୍ତୁ।",
}

INDIC_GREETING_LANGS = (
    "kn-IN",
    "hi-IN",
    "te-IN",
    "ta-IN",
    "ml-IN",
    "mr-IN",
    "bn-IN",
    "gu-IN",
    "pa-IN",
    "od-IN",
)


class GreetingService:
    """Disk-cached one-line callee greeting synthesizer."""

    def __init__(self, settings: Settings, premium_tts: PremiumTTSClient | None = None) -> None:
        self.settings = settings
        self.premium_tts = premium_tts
        self.cache_dir = Path(settings.cache_dir) / "greetings"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, lang_code: str) -> Path:
        return self.cache_dir / f"{lang_code}.wav"

    def get_cached(self, lang_code: str) -> Optional[bytes]:
        norm = normalize_lang(lang_code, allow_auto=False)
        p = self._path(norm)
        if p.is_file():
            data = p.read_bytes()
            if data[:4] == b"RIFF" and len(data) > 44:
                return data
        return None

    async def get_or_synthesize(self, lang_code: str) -> tuple[bytes, bool, str]:
        """Return (wav_bytes, cache_hit, source)."""
        norm = normalize_lang(lang_code, allow_auto=False)
        cached = self.get_cached(norm)
        if cached is not None:
            return cached, True, "cache"

        text = GREETING_TEXTS.get(norm) or GREETING_TEXTS["en-IN"]
        pcm = b""
        rate = self.settings.sample_rate
        source = "none"

        if self.premium_tts is not None and self.premium_tts.is_available_for(norm):
            res = await self.premium_tts.synthesize_pcm(
                text,
                norm,
                note=f"greeting:{norm}",
                emotion_tag="<happy>" if norm == "en-IN" else "",
                sample_rate=rate,
            )
            if res is not None:
                pcm, rate = res
                source = "premium-tts"

        if not pcm:
            spec = get_language(norm)
            tts = PersistentTTSStream(
                self.settings,
                norm,
                speaker=spec.recap_speaker,
            )
            try:
                await tts.connect()
                chunks: list[bytes] = []

                async def _collect(chunk: bytes, _ttfa: Optional[float]) -> None:
                    if chunk:
                        chunks.append(chunk)

                await tts.stream_text(text, _collect, clause_streaming=False)
                pcm = b"".join(chunks)
                rate = self.settings.sample_rate
                source = spec.tts_model
            finally:
                await tts.close()

        if not pcm:
            raise RuntimeError(f"Empty greeting audio for {norm}")

        wav = wrap_pcm16_wav(pcm, sample_rate=rate)
        target = self._path(norm)
        tmp = target.with_suffix(".wav.tmp")
        tmp.write_bytes(wav)
        tmp.replace(target)
        logger.info("Cached greeting WAV for %s (%d bytes, source=%s)", norm, len(wav), source)
        return wav, False, source
