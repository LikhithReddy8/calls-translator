"""Pure-Python G.711 mu-law and PCM16 resampling helpers (Python 3.13+ safe).

Replaces stdlib ``audioop`` (removed in Python 3.13) for Twilio Media Streams
8 kHz mu-law <-> 16 kHz signed 16-bit little-endian PCM conversion.
"""

from __future__ import annotations

import array
import sys

_BIAS = 0x84
_CLIP = 32635


def _ulaw_byte_to_lin(u: int) -> int:
    u = (~u) & 0xFF
    sign = u & 0x80
    exp = (u >> 4) & 0x07
    mantissa = u & 0x0F
    t = ((mantissa << 3) + _BIAS) << exp
    return (_BIAS - t) if sign else (t - _BIAS)


_ULAW_TO_LIN: tuple[int, ...] = tuple(_ulaw_byte_to_lin(i) for i in range(256))


def _lin_to_ulaw_sample(sample: int) -> int:
    sign = 0
    if sample < 0:
        sign = 0x80
        sample = -sample
    if sample > _CLIP:
        sample = _CLIP
    sample += _BIAS
    exp = 7
    mask = 0x4000
    while exp > 0 and not (sample & mask):
        exp -= 1
        mask >>= 1
    mantissa = (sample >> (exp + 3)) & 0x0F
    return (~(sign | (exp << 4) | mantissa)) & 0xFF


def _pcm_to_array(pcm16_bytes: bytes) -> array.array:
    n = (len(pcm16_bytes) // 2) * 2
    arr = array.array("h")
    arr.frombytes(pcm16_bytes[:n])
    if sys.byteorder != "little":
        arr.byteswap()
    return arr


def _array_to_pcm(arr: array.array) -> bytes:
    if sys.byteorder != "little":
        out = array.array("h", arr)
        out.byteswap()
        return out.tobytes()
    return arr.tobytes()


def ulaw2lin(mulaw_bytes: bytes) -> bytes:
    """Decode 8-bit G.711 mu-law bytes to signed 16-bit little-endian PCM."""
    if not mulaw_bytes:
        return b""
    table = _ULAW_TO_LIN
    arr = array.array("h", (table[b] for b in mulaw_bytes))
    return _array_to_pcm(arr)


def lin2ulaw(pcm16_bytes: bytes) -> bytes:
    """Encode signed 16-bit little-endian PCM to 8-bit G.711 mu-law bytes."""
    if len(pcm16_bytes) < 2:
        return b""
    arr = _pcm_to_array(pcm16_bytes)
    enc = _lin_to_ulaw_sample
    return bytes(enc(s) for s in arr)


def resample_pcm16(pcm16_bytes: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Resample mono signed 16-bit LE PCM between ``src_rate`` and ``dst_rate``."""
    if len(pcm16_bytes) < 2 or src_rate <= 0 or dst_rate <= 0:
        return b""
    if src_rate == dst_rate:
        return pcm16_bytes[: (len(pcm16_bytes) // 2) * 2]

    src = _pcm_to_array(pcm16_bytes)
    n = len(src)
    if n == 0:
        return b""

    if dst_rate == 2 * src_rate:
        out = array.array("h", [0]) * (n * 2)
        for i in range(n - 1):
            s0 = src[i]
            out[2 * i] = s0
            out[2 * i + 1] = (s0 + src[i + 1]) >> 1
        out[2 * (n - 1)] = src[-1]
        out[2 * (n - 1) + 1] = src[-1]
        return _array_to_pcm(out)

    if src_rate == 2 * dst_rate:
        m = n // 2
        if m == 0:
            return b""
        out = array.array("h", ((src[2 * i] + src[2 * i + 1]) >> 1 for i in range(m)))
        return _array_to_pcm(out)

    out_len = max(1, (n * dst_rate) // src_rate)
    out = array.array("h")
    scale = src_rate / float(dst_rate)
    last = n - 1
    for j in range(out_len):
        pos = j * scale
        idx = int(pos)
        if idx >= last:
            out.append(src[last])
        else:
            frac = pos - idx
            val = int(src[idx] * (1.0 - frac) + src[idx + 1] * frac)
            out.append(max(-32768, min(32767, val)))
    return _array_to_pcm(out)
