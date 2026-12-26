"""Pure low-latency primitives: echo gate, clause splitter, speculative tracker, latency HUD, judge caps."""

from __future__ import annotations

from array import array
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import math
import re
import time
from typing import Deque, Dict, List, Optional, Tuple

IST = timezone(timedelta(hours=5, minutes=30))


class EchoGate:
    """Server-side half-duplex mute + playback hangover gate."""

    def __init__(self, hangover_ms: int = 250) -> None:
        self.hangover_s = max(0, hangover_ms) / 1000.0
        self.muted = False
        self.playback_until = 0.0
        self.gate_until = 0.0
        self.forwarded_frames = 0
        self.dropped_frames = 0

    def trigger_playback(self, duration_s: float, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        dur = max(0.0, duration_s)
        self.playback_until = max(self.playback_until, ts + dur)
        self.gate_until = max(self.gate_until, ts + dur + self.hangover_s)

    def clear_playback_gate(self) -> None:
        """Drop playback hangover immediately (e.g. on listener barge-in) without unmuting."""
        self.playback_until = 0.0
        self.gate_until = 0.0

    def is_in_hangover(self, now: float | None = None) -> bool:
        """True during the post-playback hangover window (when early replies often start)."""
        if self.muted:
            return False
        ts = time.monotonic() if now is None else now
        return self.playback_until <= ts < self.gate_until

    def is_gated(self, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        return self.muted or (ts < self.gate_until)

    def allow(self, now: float | None = None) -> bool:
        if self.is_gated(now):
            self.dropped_frames += 1
            return False
        self.forwarded_frames += 1
        return True

    def snapshot(self, now: float | None = None) -> dict:
        ts = time.monotonic() if now is None else now
        return {
            "muted": self.muted,
            "gated": self.is_gated(ts),
            "hangover_ms_left": max(0, round((self.gate_until - ts) * 1000)),
            "forwarded_frames": self.forwarded_frames,
            "dropped_frames": self.dropped_frames,
        }


def _count_meaningful_words(text: str) -> int:
    return sum(
        1
        for tok in (text or "").strip().split()
        if any(ch.isalnum() or ("\u0900" <= ch <= "\u0DFF") for ch in tok)
    )


class BargeInGuard:
    """Prevents coughs/echo from falsely interrupting peer TTS during a live call.

    Rules:
    - Never interrupt on raw `vad.speech_start` alone.
    - Never interrupt during the first `grace_ms` (default 300 ms) of peer TTS.
    - Interrupt only on a non-empty STT partial with >= `min_partial_words` (default 2)
      OR sustained listener speech lasting >= `min_speech_ms` (default 400 ms).
    """

    def __init__(
        self,
        *,
        grace_ms: int = 300,
        min_speech_ms: int = 400,
        min_partial_words: int = 2,
    ) -> None:
        self.grace_s = max(0, grace_ms) / 1000.0
        self.min_speech_s = max(0, min_speech_ms) / 1000.0
        self.min_partial_words = max(1, min_partial_words)
        self._tts_started_at: Optional[float] = None
        self._speech_started_at: Optional[float] = None

    def on_tts_start(self, now: float | None = None) -> None:
        self._tts_started_at = time.monotonic() if now is None else now
        self._speech_started_at = None

    def on_tts_end(self) -> None:
        self._tts_started_at = None
        self._speech_started_at = None

    def on_speech_start(self, now: float | None = None) -> bool:
        """Record speech start; always returns False (never barge in on raw speech_start)."""
        if self._speech_started_at is None:
            self._speech_started_at = time.monotonic() if now is None else now
        return False

    def on_speech_end(self) -> None:
        self._speech_started_at = None

    def past_grace(self, now: float | None = None) -> bool:
        if self._tts_started_at is None:
            return False
        ts = time.monotonic() if now is None else now
        return (ts - self._tts_started_at) >= self.grace_s

    def _speech_long_enough(self, ts: float) -> bool:
        return self._speech_started_at is not None and (ts - self._speech_started_at) >= self.min_speech_s

    def should_barge_in_on_audio(self, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        return self.past_grace(ts) and self._speech_long_enough(ts)

    def should_barge_in_on_partial(self, text: str, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        if not self.past_grace(ts):
            return False
        if not (text or "").strip():
            return False
        return _count_meaningful_words(text) >= self.min_partial_words or self._speech_long_enough(ts)


def frame_rms(pcm16: bytes) -> float:
    """Compute RMS amplitude (0..32768) of mono 16-bit little-endian PCM bytes."""
    n_bytes = len(pcm16) - (len(pcm16) % 2)
    if n_bytes < 2:
        return 0.0
    samples = array("h")
    samples.frombytes(pcm16[:n_bytes])
    if not samples:
        return 0.0
    mean_sq = sum(s * s for s in samples) / float(len(samples))
    return math.sqrt(mean_sq)


def frame_abs_correlation(a: bytes, b: bytes, *, stride: int = 4) -> float:
    """Fast normalized |Pearson/cosine| correlation between two PCM16 frames."""
    n = min(len(a), len(b))
    n -= n % 2
    if n < 8:
        return 0.0
    sa = array("h")
    sb = array("h")
    sa.frombytes(a[:n])
    sb.frombytes(b[:n])
    dot = 0.0
    na = 0.0
    nb = 0.0
    for i in range(0, len(sa), max(1, stride)):
        xa = float(sa[i])
        xb = float(sb[i])
        dot += xa * xb
        na += xa * xa
        nb += xb * xb
    denom = math.sqrt(na * nb)
    if denom <= 1e-6:
        return 0.0
    return abs(dot) / denom


class PreRollBuffer:
    """Rolling 600 ms gated mic buffer to prevent first-word clipping after TTS.

    Stores non-echo mic frames arriving during playback/hangover. Any frame that
    correlates strongly with recently played TTS audio is dropped immediately so
    acoustic speakerphone echo is never flushed into STT.
    """

    def __init__(
        self,
        *,
        max_ms: int = 600,
        frame_ms: int = 20,
        speech_rms: float = 500.0,
        echo_corr_threshold: float = 0.55,
        min_hangover_speech_frames: int = 2,
        tts_history_frames: int = 10,
        frame_bytes: int = 640,
    ) -> None:
        self.frame_ms = max(1, frame_ms)
        self.max_frames = max(1, max_ms // self.frame_ms)
        self.speech_rms = speech_rms
        self.echo_corr_threshold = echo_corr_threshold
        self.min_hangover_speech_frames = max(1, min_hangover_speech_frames)
        self.frame_bytes = frame_bytes

        self._frames: Deque[Tuple[bytes, bool]] = deque(maxlen=self.max_frames)
        self._played_tts: Deque[bytes] = deque(maxlen=max(1, tts_history_frames))
        self.gated_ms_total: int = 0
        self.flushed_preroll_frames: int = 0
        self.flushed_preroll_ms_total: int = 0
        self.echo_suppressed_frames: int = 0
        self._recent_speech_run: int = 0

    def record_played_tts(self, pcm_chunk: bytes) -> None:
        """Record recently sent TTS audio frames on this listener's leg for echo checks."""
        usable = len(pcm_chunk) - (len(pcm_chunk) % 2)
        if usable < 2:
            return
        for off in range(0, usable, self.frame_bytes):
            seg = pcm_chunk[off : off + self.frame_bytes]
            if len(seg) >= 64:
                self._played_tts.append(seg)

    def _looks_like_echo(self, pcm_frame: bytes, mic_rms: float) -> bool:
        if not self._played_tts or mic_rms < self.speech_rms * 0.45:
            return False
        for ref in self._played_tts:
            if frame_rms(ref) < 250.0:
                continue
            if frame_abs_correlation(pcm_frame, ref) >= self.echo_corr_threshold:
                return True
        return False

    def push_gated_frame(
        self,
        pcm_frame: bytes,
        *,
        in_hangover: bool = False,
        allow_during_playback: bool = False,
    ) -> bool:
        """Buffer a gated mic frame (unless echo). Returns True to flush early in hangover."""
        self.gated_ms_total += self.frame_ms
        if not in_hangover and not allow_during_playback:
            # While peer TTS is still playing, anything the mic hears is most likely echo that
            # correlation can miss on a real speakerphone. Only keep speech from the hangover tail.
            self._frames.clear()
            self._recent_speech_run = 0
            return False
        rms = frame_rms(pcm_frame)
        if self._looks_like_echo(pcm_frame, rms):
            self.echo_suppressed_frames += 1
            self._recent_speech_run = 0
            return False
        is_speech = rms >= self.speech_rms
        self._frames.append((pcm_frame, is_speech))
        if is_speech:
            self._recent_speech_run += 1
        else:
            self._recent_speech_run = 0
        return in_hangover and (self._recent_speech_run >= self.min_hangover_speech_frames)

    def recent_speech_ms(self) -> int:
        return self._recent_speech_run * self.frame_ms

    def has_speech(self) -> bool:
        return any(is_speech for _pcm, is_speech in self._frames)

    def drain_for_flush(self) -> List[bytes]:
        """Return buffered non-echo frames starting 1 frame before the first speech onset."""
        if not self._frames:
            return []
        items = list(self._frames)
        self._frames.clear()
        self._recent_speech_run = 0
        first_idx = next((i for i, (_pcm, is_sp) in enumerate(items) if is_sp), None)
        if first_idx is None:
            return []
        start = max(0, first_idx - 1)  # keep 20ms lead-in for soft consonant onsets
        out = [pcm for pcm, _is_sp in items[start:]]
        self.flushed_preroll_frames += len(out)
        self.flushed_preroll_ms_total += len(out) * self.frame_ms
        return out

    def clear(self) -> None:
        self._frames.clear()
        self._recent_speech_run = 0

    def snapshot(self) -> dict:
        return {
            "gated_ms": self.gated_ms_total,
            "flushed_preroll_ms": self.flushed_preroll_ms_total,
            "flushed_preroll_frames": self.flushed_preroll_frames,
            "echo_suppressed_frames": self.echo_suppressed_frames,
            "buffered_frames": len(self._frames),
        }


def _make_biquad_hpf(cutoff_hz: float, sample_rate: int, q: float = 0.7071) -> Tuple[float, float, float, float, float]:
    w0 = 2.0 * math.pi * cutoff_hz / sample_rate
    cw = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q)
    a0 = 1.0 + alpha
    b0 = ((1.0 + cw) / 2.0) / a0
    b1 = (-(1.0 + cw)) / a0
    b2 = ((1.0 + cw) / 2.0) / a0
    a1 = (-2.0 * cw) / a0
    a2 = (1.0 - alpha) / a0
    return b0, b1, b2, a1, a2


def _make_biquad_notch(center_hz: float, sample_rate: int, q: float = 3.2) -> Tuple[float, float, float, float, float]:
    w0 = 2.0 * math.pi * center_hz / sample_rate
    cw = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q)
    a0 = 1.0 + alpha
    b0 = 1.0 / a0
    b1 = (-2.0 * cw) / a0
    b2 = 1.0 / a0
    a1 = (-2.0 * cw) / a0
    a2 = (1.0 - alpha) / a0
    return b0, b1, b2, a1, a2


class LiveNoiseFilter:
    """Ultra-fast pure-stdlib DSP filter for live 16 kHz PCM16 mic frames (<1 ms/frame).

    - Always applies a 2nd-order Butterworth 120 Hz high-pass filter (removes ceiling
      fan / traffic low-frequency rumble).
    - Runs a cheap 2-frequency Goertzel whistle detector (2.4 & 2.75 kHz). Only when
      narrowband whistle energy exceeds 40% of frame energy does it engage a stateful
      2.55 kHz biquad notch filter (suppresses pressure-cooker whistles cleanly).
    """

    def __init__(self, sample_rate: int = 16000, *, hpf_hz: float = 120.0, whistle_ratio: float = 0.40) -> None:
        self.sample_rate = sample_rate
        self.whistle_ratio = whistle_ratio
        self._hpf = _make_biquad_hpf(hpf_hz, sample_rate)
        self._notch = _make_biquad_notch(2550.0, sample_rate, q=1.8)
        # Precompute Goertzel coefficients across the cooker-whistle band (2.3-2.9 kHz)
        self._g_coeffs = tuple(
            2.0 * math.cos(2.0 * math.pi * hz / sample_rate)
            for hz in (2400.0, 2550.0, 2750.0)
        )
        self._hpf_z1 = 0.0
        self._hpf_z2 = 0.0
        self._n_z1 = 0.0
        self._n_z2 = 0.0
        self.whistle_frames: int = 0
        self.frames_processed: int = 0

    def _detect_whistle(self, samples: array, total_energy: float) -> bool:
        if total_energy < 320.0 * 320.0 * max(1, len(samples)):
            return False
        n = len(samples)
        peak_bin = 0.0
        for coeff in self._g_coeffs:
            s1 = 0.0
            s2 = 0.0
            for x in samples:
                s0 = x + coeff * s1 - s2
                s2 = s1
                s1 = s0
            pwr = (s1 * s1 + s2 * s2 - coeff * s1 * s2) * (2.0 / max(1, n))
            if pwr > peak_bin:
                peak_bin = pwr
        return (peak_bin / (total_energy + 1e-6)) >= self.whistle_ratio

    def process(self, pcm16: bytes) -> bytes:
        n_bytes = len(pcm16) - (len(pcm16) % 2)
        if n_bytes < 2:
            return pcm16
        samples = array("h")
        samples.frombytes(pcm16[:n_bytes])
        b0, b1, b2, a1, a2 = self._hpf
        z1, z2 = self._hpf_z1, self._hpf_z2
        out = [0.0] * len(samples)
        energy = 0.0
        for i, raw in enumerate(samples):
            x = float(raw)
            y = b0 * x + z1
            z1 = b1 * x - a1 * y + z2
            z2 = b2 * x - a2 * y
            out[i] = y
            energy += y * y
        self._hpf_z1, self._hpf_z2 = z1, z2

        if self._detect_whistle(samples, energy):
            self.whistle_frames += 1
            nb0, nb1, nb2, na1, na2 = self._notch
            nz1, nz2 = self._n_z1, self._n_z2
            for i, x in enumerate(out):
                y = nb0 * x + nz1
                nz1 = nb1 * x - na1 * y + nz2
                nz2 = nb2 * x - na2 * y
                out[i] = y
            self._n_z1, self._n_z2 = nz1, nz2
        else:
            # Decay notch state gently when inactive
            self._n_z1 *= 0.5
            self._n_z2 *= 0.5

        self.frames_processed += 1
        res = array("h", (32767 if v > 32767.0 else (-32768 if v < -32768.0 else int(v)) for v in out))
        return res.tobytes()


# Clause-level boundaries suitable for streaming translated text into Bulbul WS early
_CLAUSE_BOUNDARY_RE = re.compile(r"(?<=[,.;:!?।॥])\s+")


def split_clauses(text: str, *, min_chars: int = 12) -> List[str]:
    """Split a sentence into natural speakable clauses so TTS starts on clause 1."""
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return []
    parts = [p.strip() for p in _CLAUSE_BOUNDARY_RE.split(cleaned) if p.strip()]
    if len(parts) <= 1:
        return [cleaned]
    merged: List[str] = []
    for part in parts:
        if merged and len(merged[-1]) < min_chars:
            merged[-1] = f"{merged[-1]} {part}"
        else:
            merged.append(part)
    return merged


@dataclass
class SpeculativeDecision:
    action: str  # "wait" | "speculate" | "commit_hit" | "commit_patch"
    text: str
    reason: str = ""


class SpeculativeTracker:
    """Starts translation/TTS on stable partials and reconciles cleanly on final.

    If a partial stays unchanged across `min_stable` consecutive updates (and meets
    `min_words`), emit `speculate`. On `final`: if it matches the speculated text
    (ignoring case/punctuation/whitespace), emit `commit_hit` (0 ms extra work!);
    otherwise emit `commit_patch` so the caller cancels/updates audio.
    """

    def __init__(self, min_stable: int = 2, min_words: int = 2) -> None:
        self.min_stable = max(1, min_stable)
        self.min_words = max(1, min_words)
        self._last_norm = ""
        self._repeat_count = 0
        self._speculated_text: Optional[str] = None
        self._speculated_norm: Optional[str] = None

    @staticmethod
    def _norm(text: str) -> str:
        t = re.sub(r"[^\w\s\u0900-\u0DFF]", "", text.lower(), flags=re.UNICODE)
        return " ".join(t.split())

    def reset(self) -> None:
        self._last_norm = ""
        self._repeat_count = 0
        self._speculated_text = None
        self._speculated_norm = None

    def on_partial(self, text: str) -> SpeculativeDecision:
        cleaned = text.strip()
        norm = self._norm(cleaned)
        if not norm or len(norm.split()) < self.min_words:
            return SpeculativeDecision("wait", cleaned, "too_short")
        if norm == self._last_norm:
            self._repeat_count += 1
        else:
            self._last_norm = norm
            self._repeat_count = 1
        if self._speculated_norm == norm:
            return SpeculativeDecision("wait", cleaned, "already_speculated")
        if self._repeat_count >= self.min_stable:
            self._speculated_text = cleaned
            self._speculated_norm = norm
            return SpeculativeDecision("speculate", cleaned, f"stable_x{self._repeat_count}")
        return SpeculativeDecision("wait", cleaned, f"count_{self._repeat_count}")

    def on_final(self, text: str) -> SpeculativeDecision:
        cleaned = text.strip()
        norm = self._norm(cleaned)
        had_spec = self._speculated_norm
        self.reset()
        if had_spec is not None and had_spec == norm:
            return SpeculativeDecision("commit_hit", cleaned, "matched_speculation")
        if had_spec is not None:
            return SpeculativeDecision("commit_patch", cleaned, "diverged_from_speculation")
        return SpeculativeDecision("commit_patch", cleaned, "no_speculation")


_TERMINAL_PUNCT_RE = re.compile(r"[.?!।॥]\s*$")


class UtteranceBuffer:
    """Merges consecutive STT finals split by aggressive VAD (e.g. 280ms).

    If a final ends cleanly with terminal punctuation (., ?, !, ।, ॥), emit it
    immediately (0 ms added latency). Otherwise hold briefly up to `window_ms`
    so a continuation final like "lunch, Ajji?" merges with "Did you eat".
    """

    def __init__(self, window_ms: int = 600) -> None:
        self.window_s = max(0, window_ms) / 1000.0
        self._parts: List[str] = []
        self._deadline: float = 0.0

    def has_pending(self) -> bool:
        return bool(self._parts)

    def push_final(self, text: str, *, now: float | None = None) -> Optional[str]:
        """Add a final chunk; return merged utterance immediately if complete."""
        cleaned = " ".join(text.strip().split())
        if not cleaned:
            return None
        ts = time.monotonic() if now is None else now
        self._parts.append(cleaned)
        if _TERMINAL_PUNCT_RE.search(cleaned):
            return self.flush()
        self._deadline = ts + self.window_s
        return None

    def extend_on_speech(self, *, now: float | None = None) -> None:
        """If VAD detects speech restarting within the merge window, hold a bit longer."""
        if not self._parts:
            return
        ts = time.monotonic() if now is None else now
        self._deadline = max(self._deadline, ts + self.window_s)

    def remaining_s(self, *, now: float | None = None) -> float:
        if not self._parts:
            return 0.0
        ts = time.monotonic() if now is None else now
        return max(0.0, self._deadline - ts)

    def flush(self) -> Optional[str]:
        if not self._parts:
            return None
        merged = " ".join(self._parts)
        self._parts.clear()
        self._deadline = 0.0
        return merged


_DANGLING_WORDS = frozenset(
    {
        # Determiners / possessives / conjunctions / prepositions
        "a", "an", "the", "my", "your", "his", "her", "our", "their", "this", "that",
        "these", "those", "and", "or", "but", "because", "if", "when", "while", "since",
        "to", "for", "of", "with", "from", "into", "after", "before", "about", "in", "on", "at",
        # Auxiliary / common transitive verbs frequently paused after mid-sentence
        "do", "did", "does", "have", "has", "had", "will", "would", "can", "could", "should",
        "is", "are", "was", "were", "want", "need", "take", "eat", "drink", "bring", "give",
        "get", "send", "make", "tell", "ask", "call", "buy", "take",
    }
)
_STANDALONE_OK = frozenset(
    {
        "yes", "no", "ok", "okay", "sure", "bye", "thanks", "hello", "hi", "done", "good", "fine",
        "ಹೌದು", "ಇಲ್ಲ", "ಸರಿ", "हाँ", "नहीं", "अच्छा", "ठीक", "అవును", "కాదు", "సరే",
        "ஆமா", "இல்லை", "சரி", "അതെ", "അല്ല", "ശരി", "हो", "नाही", "হ্যাঁ", "না",
        "હા", "ના", "ਹਾਂ", "ਨਹੀਂ", "ହଁ", "ନା",
    }
)
_BARE_PRONOUNS = frozenset({"i", "me", "we", "you", "he", "she", "they", "it", "this", "that", "my", "your"})
_VOCATIVE_WORDS = frozenset({"grandma", "grandpa", "thatha", "amma", "appa", "dadi", "dada", "paati", "nanna", "mom", "dad", "listen", "wait", "excuse"})


def is_likely_incomplete(text: str) -> bool:
    """True if a STT final looks like a mid-sentence fragment even with fake VAD punctuation."""
    raw = (text or "").strip()
    if not raw:
        return False
    has_term_punct = bool(re.search(r"[.?!।॥]\s*$", raw))
    stripped = re.sub(r"[.?!,;:।॥]+$", "", raw).strip()
    # Count both Latin and Indic words
    all_tokens = [t for t in stripped.split() if any(ch.isalnum() or ("\u0900" <= ch <= "\u0DFF") for ch in t)]
    if not all_tokens:
        return False
    if len(all_tokens) == 1 and all_tokens[0].lower() in _STANDALONE_OK:
        return False
    words = [w.lower() for w in re.findall(r"[A-Za-z']+", stripped)]
    if len(all_tokens) == 1 and words:
        w = words[0]
        if w in _VOCATIVE_WORDS or w in _DANGLING_WORDS or w in _BARE_PRONOUNS:
            return True
    # Any <=2-word final with NO sentence-ending punctuation (and not a known standalone reply)
    # should be held briefly for continuation across all languages (fixes mr->en "Me." cuts).
    if len(all_tokens) <= 2 and not has_term_punct:
        return True
    if words:
        return words[-1] in _DANGLING_WORDS
    return False


def join_fragments(first: str, second: str) -> str:
    """Join two STT fragments cleanly, turning fake mid-sentence '.'/'?' into a comma/space."""
    a = first.strip()
    b = second.strip()
    if not a:
        return b
    if not b:
        return a
    a_clean = re.sub(r"[.?!]+$", "", a).strip()
    first_words = re.findall(r"[A-Za-z']+", a_clean)
    if len(first_words) == 1 and first_words[0].lower() in _VOCATIVE_WORDS:
        a_out = f"{a_clean},"
    else:
        a_out = a_clean
    b_first = re.match(r"^([A-Za-z']+)", b)
    if b_first:
        fw = b_first.group(1)
        if len(fw) > 1 and fw[0].isupper() and fw[1:].islower() and fw.lower() not in _VOCATIVE_WORDS and fw.lower() != "i":
            b = b[0].lower() + b[1:]
    return f"{a_out} {b}"


class AdaptivePauseModel:
    """Learns a speaker's mid-sentence pause length to avoid chopping slow speech.

    Fast speakers keep snappy behavior (0 ms wait on complete sentences); when a
    speaker pauses 400-900ms between incomplete fragments, the hold window expands
    smoothly up to `max_window_ms` so future utterances merge into one coherent turn.
    """

    def __init__(self, base_window_ms: int = 900, max_window_ms: int = 1250) -> None:
        self.base_window_ms = max(200, base_window_ms)
        self.max_window_ms = max(self.base_window_ms, max_window_ms)
        self._window_ms = float(self.base_window_ms)
        self._samples = 0

    def window_s(self) -> float:
        return self._window_ms / 1000.0

    def window_ms(self) -> int:
        return round(self._window_ms)

    def observe_gap(self, gap_ms: float) -> int:
        """Record an observed inter-fragment pause and return the updated window (ms)."""
        clamped = min(float(self.max_window_ms), max(150.0, gap_ms))
        needed = min(float(self.max_window_ms), clamped * 1.25 + 180.0)
        if self._samples == 0:
            self._window_ms = max(self._window_ms, needed)
        else:
            # Expand quickly for slow speakers, shrink slowly to avoid re-chopping.
            alpha = 0.55 if needed > self._window_ms else 0.15
            self._window_ms = min(float(self.max_window_ms), max(float(self.base_window_ms), (1 - alpha) * self._window_ms + alpha * needed))
        self._samples += 1
        return round(self._window_ms)


@dataclass
class TurnMetric:
    direction: str          # "direct" (X->en) or "translate" (lang_a->lang_b)
    src_lang: str
    tgt_lang: str
    eos_to_first_audio_ms: float
    stt_final_ms: float = 0.0
    translate_ms: float = 0.0
    tts_ttfa_ms: float = 0.0
    speculative_hit: bool = False
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {
            "direction": self.direction,
            "src_lang": self.src_lang,
            "tgt_lang": self.tgt_lang,
            "eos_to_first_audio_ms": round(self.eos_to_first_audio_ms),
            "stt_final_ms": round(self.stt_final_ms),
            "translate_ms": round(self.translate_ms),
            "tts_ttfa_ms": round(self.tts_ttfa_ms),
            "speculative_hit": self.speculative_hit,
        }


class LatencyTracker:
    """Tracks per-turn ms latencies and computes p50/p95 for the live HUD."""

    def __init__(self, window: int = 200) -> None:
        self._samples: Dict[str, Deque[float]] = {
            "direct": deque(maxlen=window),
            "translate": deque(maxlen=window),
            "tts_ttfa": deque(maxlen=window),
        }
        self.last_turn: Optional[TurnMetric] = None

    def record(self, metric: TurnMetric) -> None:
        self.last_turn = metric
        bucket = "direct" if metric.direction == "direct" else "translate"
        self._samples[bucket].append(metric.eos_to_first_audio_ms)
        if metric.tts_ttfa_ms > 0:
            self._samples["tts_ttfa"].append(metric.tts_ttfa_ms)

    @staticmethod
    def _percentile(vals: List[float], pct: float) -> Optional[int]:
        if not vals:
            return None
        s = sorted(vals)
        idx = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
        return round(s[idx])

    def snapshot(self) -> dict:
        out: dict = {"last": self.last_turn.to_dict() if self.last_turn else None}
        for key, dq in self._samples.items():
            vals = list(dq)
            out[key] = {
                "count": len(vals),
                "p50_ms": self._percentile(vals, 50),
                "p95_ms": self._percentile(vals, 95),
            }
        return out


class JudgeLimiter:
    """Hosted demo protection: daily cap, per-IP cap, max duration, and kill switch."""

    def __init__(
        self,
        *,
        max_daily_calls: int = 20,
        max_calls_per_ip_day: int = 10,
        max_call_seconds: int = 180,
        disabled: bool = False,
    ) -> None:
        self.max_daily_calls = max_daily_calls
        self.max_calls_per_ip_day = max_calls_per_ip_day
        self.max_call_seconds = max_call_seconds
        self.disabled = disabled
        self._day = datetime.now(IST).strftime("%Y-%m-%d")
        self._total_today = 0
        self._by_ip: Dict[str, int] = {}

    def _roll_day(self, day: str | None = None) -> None:
        cur = day or datetime.now(IST).strftime("%Y-%m-%d")
        if cur != self._day:
            self._day = cur
            self._total_today = 0
            self._by_ip.clear()

    def check_and_allow(self, client_ip: str, *, day: str | None = None) -> Tuple[bool, str]:
        self._roll_day(day)
        if self.disabled:
            return False, "Demo is temporarily paused by the operator. Try again shortly."
        if self._total_today >= self.max_daily_calls:
            return False, f"Daily demo limit ({self.max_daily_calls} calls) reached. Resets at midnight IST."
        ip_count = self._by_ip.get(client_ip, 0)
        if ip_count >= self.max_calls_per_ip_day:
            return False, f"Per-device demo limit ({self.max_calls_per_ip_day} calls/day) reached."
        self._total_today += 1
        self._by_ip[client_ip] = ip_count + 1
        return True, ""

    def status(self, *, day: str | None = None) -> dict:
        self._roll_day(day)
        return {
            "disabled": self.disabled,
            "date": self._day,
            "calls_today": self._total_today,
            "max_daily_calls": self.max_daily_calls,
            "max_calls_per_ip_day": self.max_calls_per_ip_day,
            "max_call_seconds": self.max_call_seconds,
        }
