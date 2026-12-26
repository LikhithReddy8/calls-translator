"""Optional Sarvam TTS pronunciation dictionary loader & cache (M210, OFF by default)."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Optional

import httpx

from .config import APP_ROOT, Settings

logger = logging.getLogger(__name__)

PRONUNCIATION_DICT_URL = "https://api.sarvam.ai/text-to-speech/pronunciation-dictionary"
DEFAULT_PRONUNCIATIONS_PATH = APP_ROOT / "evals" / "pronunciations.json"
CACHE_FILENAME = "pronunciation_dict.json"
SUPPORTED_DICT_MODELS = frozenset({"bulbul:v4-flash", "bulbul:v3"})


def dict_id_for_model(model: str, dict_id: str) -> str:
    """Return `dict_id` only for supported standard Bulbul models (never clone or others)."""
    clean_id = (dict_id or "").strip()
    if not clean_id or model not in SUPPORTED_DICT_MODELS:
        return ""
    return clean_id


def get_cached_dict_id(cache_dir: Path, expected_sha256: str = "") -> str:
    """Read cached dictionary_id from disk, returning '' on miss or error."""
    cache_path = cache_dir / CACHE_FILENAME
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(data, dict):
        return ""
    if expected_sha256 and data.get("sha256") != expected_sha256:
        return ""
    val = data.get("dict_id")
    return val.strip() if isinstance(val, str) else ""


def _write_cache(cache_dir: Path, sha256: str, dict_id: str) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / CACHE_FILENAME).write_text(
        json.dumps({"sha256": sha256, "dict_id": dict_id}, indent=2) + "\n",
        encoding="utf-8",
    )


async def ensure_pronunciation_dict(
    settings: Settings,
    dict_path: Optional[Path] = None,
    http_client: Optional[httpx.AsyncClient] = None,
) -> str:
    """Upload or update `evals/pronunciations.json` when enabled; return dict_id or ''."""
    if not settings.tts_pronunciation_dict or not settings.sarvam_api_key:
        return ""

    src_path = dict_path or DEFAULT_PRONUNCIATIONS_PATH
    try:
        raw_bytes = src_path.read_bytes()
        json.loads(raw_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        logger.warning("Pronunciation dictionary unreadable (%s): %s", src_path, exc)
        return ""

    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    cached_exact = get_cached_dict_id(settings.cache_dir, expected_sha256=sha256)
    if cached_exact:
        return cached_exact

    existing_id = get_cached_dict_id(settings.cache_dir)
    headers = {"api-subscription-key": settings.sarvam_api_key}
    files = {"file": ("pronunciations.json", raw_bytes, "application/json")}

    own_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=15.0)
    try:
        if existing_id:
            resp = await client.put(
                f"{PRONUNCIATION_DICT_URL}?dict_id={existing_id}",
                headers=headers,
                files=files,
            )
            if resp.status_code < 400:
                _write_cache(settings.cache_dir, sha256, existing_id)
                return existing_id
            logger.warning(
                "Pronunciation dictionary PUT failed (status=%s); falling back to no dict_id.",
                resp.status_code,
            )
            return ""

        resp = await client.post(PRONUNCIATION_DICT_URL, headers=headers, files=files)
        if resp.status_code >= 400:
            logger.warning(
                "Pronunciation dictionary POST failed (status=%s); falling back to no dict_id.",
                resp.status_code,
            )
            return ""
        body = resp.json()
        new_id = (body.get("dictionary_id") or "").strip() if isinstance(body, dict) else ""
        if not new_id:
            logger.warning("Pronunciation dictionary response missing dictionary_id; falling back.")
            return ""
        _write_cache(settings.cache_dir, sha256, new_id)
        return new_id
    except Exception as exc:
        logger.warning("Pronunciation dictionary upload failed (%s); falling back to no dict_id.", exc)
        return ""
    finally:
        if own_client:
            await client.aclose()
