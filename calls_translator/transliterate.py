"""Optional post-caption Roman transliteration via Sarvam AI /transliterate (M40).

Used strictly AFTER live captions and audio have already been sent, so it adds zero latency
to the call. Skips English/ASCII-only text, caches results in memory, and fails silently
(returning "") if the API errors or times out.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Tuple

import httpx

from .config import Settings
from .budget import check_budget
from .usage import record_usage

TRANSLITERATE_URL = "https://api.sarvam.ai/transliterate"
MAX_CACHE_ENTRIES = 512


def _has_indic_chars(text: str) -> bool:
    return any("\u0900" <= ch <= "\u0DFF" for ch in text)


class TransliterateClient:
    """Async client for Sarvam AI transliteration (Indic script -> Latin letters)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._http = httpx.AsyncClient(
            timeout=httpx.Timeout(6.0, connect=3.0),
            limits=httpx.Limits(max_keepalive_connections=4, max_connections=6),
        )
        self._cache: "OrderedDict[Tuple[str, str], str]" = OrderedDict()

    async def close(self) -> None:
        await self._http.aclose()

    def _cache_get(self, key: Tuple[str, str]) -> str | None:
        val = self._cache.get(key)
        if val is not None:
            self._cache.move_to_end(key)
        return val

    def _cache_put(self, key: Tuple[str, str], value: str) -> None:
        self._cache[key] = value
        self._cache.move_to_end(key)
        while len(self._cache) > MAX_CACHE_ENTRIES:
            self._cache.popitem(last=False)

    async def transliterate_to_roman(self, text: str, src_lang: str, *, note: str = "") -> str:
        """Transliterate Indic `text` to Roman letters; returns '' on skip/error."""
        cleaned = (text or "").strip()
        if not cleaned or src_lang in ("", "en-IN", "unknown", "auto") or not _has_indic_chars(cleaned):
            return ""
        if not self.settings.sarvam_api_key:
            return ""
        check_budget()
        key = (src_lang, cleaned)
        cached = self._cache_get(key)
        if cached is not None:
            return cached

        payload = {
            "input": cleaned[:1000],
            "source_language_code": src_lang,
            "target_language_code": "en-IN",
            "numerals_format": "international",
        }
        try:
            resp = await self._http.post(
                TRANSLITERATE_URL,
                headers={
                    "api-subscription-key": self.settings.sarvam_api_key,
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            if resp.status_code != 200:
                return ""
            data = resp.json()
            out = str(data.get("transliterated_text") or "").strip()
            record_usage(
                "translate",
                "transliterate",
                chars=len(cleaned[:1000]),
                note=note,
                path=self.settings.usage_path,
            )
            if out:
                self._cache_put(key, out)
            return out
        except Exception:
            return ""
