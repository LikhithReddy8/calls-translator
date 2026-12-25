# M12 Cost per Minute & Unit Economics

Measured directly from real calls logged in `app/usage.jsonl` (gitignored) via:

```bash
python3 -m app.usage --cost --json
```

## Measured Two-Way Call Cost (2026-12-25)

| Scope | Rooms | STT Leg Min | Est. 2-Way Call Min | Total ₹ | ₹ / 2-Way Min |
|---|---:|---:|---:|---:|---:|
| **Real 2-leg browser calls (≥30s each)** | **2** | ~2.07 | ~1.03 | ₹2.12 | **₹2.05 / min** |
| **All call rooms (incl. short/burst tests)** | **22** | 7.12 | 3.56 | ₹8.17 | **₹2.29 / min** |

At **₹2.05 / minute**, a **5-minute two-way translated family call costs ~₹10.25** (~$0.12).

## Cost Breakdown by API (22 Call Rooms, ₹8.1722 Total)

| Layer | Model | Cost (₹) | Share |
|---|---|---:|---:|
| Text-to-Speech | `bulbul:v4-flash` | ₹3.8840 | **47.5%** |
| Streaming STT | `saaras:v4` | ₹3.5617 | **43.6%** |
| Translation fallback | `mayura:v1` | ₹0.5820 | **7.1%** |
| Streaming translation | `sarvam-105b-conversations` | ₹0.1446 | **1.8%** |

**Key takeaway:** Moving live translation from `mayura:v1` to streaming `sarvam-105b-conversations` cut translation to **1.8% of total call cost** while cutting first-clause latency to **263 ms p50**. Over **91%** of per-minute cost is now pure voice I/O (`saaras:v4` STT + `bulbul:v4-flash` TTS).

> Assumptions: 1 credit = ₹1; each two-way call runs two concurrent STT streams, so `est_twoway_call_min = total_stt_audio_sec / 120`.
