"""Runtime configuration loaded from environment and optional app/.env."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(env_path: Path | None = None) -> None:
    """Minimal stdlib .env loader (does not overwrite already-set env vars)."""
    path = env_path or (APP_ROOT / ".env")
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    sarvam_api_key: str
    host: str
    port: int
    vad_silence_ms: int
    echo_hangover_ms: int
    speculative_min_stable: int
    enable_speculative: bool
    enable_clause_tts: bool
    translator_engine: str
    utterance_merge_ms: int
    max_call_seconds: int
    max_daily_calls: int
    max_calls_per_ip_day: int
    demo_disabled: bool
    usage_path: Path
    cache_dir: Path
    # Latency targets (ms, EOS -> first translated audio)
    target_direct_ms: int = 500
    target_translate_ms: int = 800
    target_tts_ttfa_ms: int = 120
    # Credit governance (1 credit = INR 1)
    starting_credits: float = 1100.0
    freeze_remaining_threshold: float = 520.0
    daily_budget_build: float = 120.0
    daily_budget_final: float = 100.0
    # API rate guardrails (req/min)
    translate_rpm_limit: int = 60
    llm_rpm_limit: int = 50
    sample_rate: int = 16000
    frame_ms: int = 20
    # Optional env-only override for Sarvam's latest TTS model (non-live REST audio only).
    premium_tts_model: str = ""
    enable_noise_filter: bool = True
    max_concurrent_rooms: int = 4
    api_ip_rpm: int = 60  # per client IP; headroom for a family or a class behind one shared NAT
    # Experimental M74 partial-gated hold (default OFF)
    fragment_hold_on_resume: bool = False
    fragment_resume_probe_ms: int = 300
    fragment_max_hold_ms: int = 4000
    # Optional TTS pronunciation dictionary (default OFF; uploads evals/pronunciations.json on startup)
    tts_pronunciation_dict: bool = False
    # Optional barge-in + pre-roll flush while peer TTS is playing (default OFF)
    bargein_during_playback: bool = False
    # Public /test link for people without the access key (0 = off). Its caps are separate from the owner's.
    guest_daily_calls: int = 0
    guest_calls_per_ip_day: int = 3
    guest_call_seconds: int = 120
    guest_max_rooms: int = 2

    @classmethod
    def from_env(cls, env_path: Path | None = None) -> "Settings":
        load_dotenv(env_path)
        return cls(
            sarvam_api_key=os.environ.get("SARVAM_API_KEY", "").strip(),
            host=os.environ.get("HOST", "0.0.0.0"),
            port=_env_int("PORT", 8000),
            vad_silence_ms=_env_int("VAD_SILENCE_MS", 200),
            echo_hangover_ms=_env_int("ECHO_HANGOVER_MS", 250),
            speculative_min_stable=_env_int("SPECULATIVE_MIN_STABLE", 2),
            enable_speculative=_env_bool("ENABLE_SPECULATIVE", True),
            enable_clause_tts=_env_bool("ENABLE_CLAUSE_TTS", True),
            translator_engine=os.environ.get("TRANSLATOR_ENGINE", "llm_stream").strip().lower() or "llm_stream",
            utterance_merge_ms=_env_int("UTTERANCE_MERGE_MS", 600),
            max_call_seconds=_env_int("MAX_CALL_SECONDS", 180),
            max_daily_calls=_env_int("MAX_DAILY_CALLS", 20),
            max_calls_per_ip_day=_env_int("MAX_CALLS_PER_IP_DAY", 10),
            demo_disabled=_env_bool("DEMO_DISABLED", False),
            usage_path=Path(os.environ.get("USAGE_PATH", str(APP_ROOT / "usage.jsonl"))),
            cache_dir=Path(os.environ.get("CACHE_DIR", str(APP_ROOT / "caches"))),
            premium_tts_model=os.environ.get("PREMIUM_TTS_MODEL", "").strip(),
            enable_noise_filter=_env_bool("ENABLE_NOISE_FILTER", True),
            max_concurrent_rooms=_env_int("MAX_CONCURRENT_ROOMS", 4),
            fragment_hold_on_resume=_env_bool("FRAGMENT_HOLD_ON_RESUME", False),
            fragment_resume_probe_ms=_env_int("FRAGMENT_RESUME_PROBE_MS", 300),
            fragment_max_hold_ms=_env_int("FRAGMENT_MAX_HOLD_MS", 4000),
            tts_pronunciation_dict=_env_bool("TTS_PRONUNCIATION_DICT", False),
            bargein_during_playback=_env_bool("BARGEIN_DURING_PLAYBACK", False),
            guest_daily_calls=_env_int("GUEST_DAILY_CALLS", 0),
            guest_calls_per_ip_day=_env_int("GUEST_CALLS_PER_IP_DAY", 3),
            guest_call_seconds=_env_int("GUEST_CALL_SECONDS", 120),
            guest_max_rooms=_env_int("GUEST_MAX_ROOMS", 2),
        )
