# Cost per Minute & Unit Economics

Measured directly from real calls logged in `app/usage.jsonl` (gitignored) via:

```bash
python3 -m app.usage --cost --json
```

Frozen snapshot: [`evals/cost_per_min_dec26.json`](../evals/cost_per_min_dec26.json) (**2026-12-26**).

## Measured Two-Way Call Cost (2026-12-26)

| Scope | Rooms | STT Leg Min | Est. 2-Way Call Min | Total ₹ | ₹ / 2-Way Min |
|---|---:|---:|---:|---:|---:|
| **Real 2-leg browser calls (≥30s each)** | **6** | — | — | — | **₹1.69 / min** |
| **All call rooms (incl. short test clips)** | **130** | 31.0 | 15.5 | ₹36.35 | **₹2.34 / min** |

At **₹1.69 / minute**, a **5-minute two-way translated family call costs ~₹8.45**. Short test clips inflate the all-rooms average (`₹2.34 / min` across 130 rooms).

## Cost Breakdown by API (130 Call Rooms, ₹36.35 Total)

| Layer | Model | Cost (₹) | Share |
|---|---|---:|---:|
| Text-to-Speech | `bulbul:v4-flash` / `bulbul:v3` | ₹18.7120 | **51%** *(51.5%)* |
| Streaming STT | `saaras:v4` | ₹15.5009 | **43%** *(42.6%)* |
| LLM translation | `sarvam-105b-conversations` / Gemma 4 | ₹1.1240 | **3.1%** |
| Translation fallback | `mayura:v1` | ₹1.0120 | **2.8%** |

**Key takeaway:** Streaming LLM translation accounts for just **3.1%** (`₹1.12 / ₹36.35`) of room credits. Over **94%** of per-minute cost is pure voice I/O (`saaras:v4` STT + Bulbul TTS).

> Assumptions: 1 credit = ₹1; each two-way call runs two concurrent STT streams, so `est_twoway_call_min = total_stt_audio_sec / 120`.
