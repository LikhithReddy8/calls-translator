# M17 Noisy-Home Robustness Evaluation

Live evaluation of `Calls Translator`'s real STT path (`PersistentSTTStream` on `saaras:v4`, `stream_type=fast`, `vad_silence_ms=200`) across **4 typical Indian home noise conditions** at **15, 10, and 5 dB SNR**, using the 4 committed `demo_assets/*.wav` clips plus **10 extra cached TTS lines** (`kn-IN`, `hi-IN`, `te-IN`, `ta-IN`).

- **Runner:** [`app/tests/eval_noise_live.py`](../tests/eval_noise_live.py) (seeded `numpy` noise, zero large WAVs committed)
- **Raw results:** [`app/evals/noise_report.json`](../evals/noise_report.json)
- **API budget used:** **62 / 80** max live calls (10 TTS + 48 noisy STT + 4 DSP-filtered 5 dB retries; ~₹2.80)

## Results by SNR

| SNR | Clips | Meaning (1–5) | Strict Digit % | Semantic # %* | `vad→final` p50 |
|---|---:|---:|---:|---:|---:|
| **15 dB** (quiet fan / distant traffic) | 12 | **5.00 / 5** | **100.0%** (8/8) | **100.0%** (8/8) | 97.5 ms |
| **10 dB** (loud fan / moderate TV) | 17 | **4.65 / 5** | **84.6%** (11/13) | **100.0%** (13/13) | 95.0 ms |
| **5 dB** (very loud TV / kitchen whistle) | 19 | **4.58 / 5** | **76.9%** (10/13) | **92.3%** (12/13) | 88.0 ms |

*\*Of 5 strict-digit misses at 10/5 dB, 4 were harmless spoken formatting (`"1"`→`"one"`, `"8:00"`→`"8 o'clock"`). Only **1** (`te_med`, TV babble, 5 dB) was a genuine numeric error.*

## Results by Noise Type (across 15 / 10 / 5 dB)

| Noise Type | Synthetic Model | Clips | Meaning (1–5) | Strict Digit % | `vad→final` p50 |
|---|---|---:|---:|---:|---:|
| `ceiling_fan` | Pink noise (`1/f`) | 12 | **4.83 / 5** | 88.9% | 96.5 ms |
| `traffic` | Brown rumble + dual-tone horn | 12 | **4.83 / 5** | 88.9% | 94.0 ms |
| `cooker_whistle` | Two 2.3–2.8 kHz tone bursts + hiss | 12 | **4.67 / 5** | 87.5% | 84.0 ms |
| `tv_babble` | Overlapped reversed/shifted speech | 12 | **4.50 / 5** | 75.0% | 94.5 ms |

## Key Safety Catch & DSP Pre-Filter (Before → After at 5 dB)

We tested a lightweight FFT pre-filter (**120 Hz high-pass** + **2.25–2.9 kHz cooker-whistle notch**) on the 4 degraded 5 dB runs:

| Clip | Noise (5 dB) | Before (raw) | After (HPF + notch) | Score |
|---|---|---|---|---|
| **`te_med`** | `tv_babble` | `"Take 5000 liters of syrup in the morning."` *(critical!)* | **`"Take 5 ml syrup in the morning."`** | **3 → 5 (`num` False→True)** |
| `demo_03_caller_en` | `tv_babble` | `"Amma said she will be meeting formin tomorrow morning."` | `"Yes, yes. Amma said she will bring medicine tomorrow morning."` | 3 → 3 *(restored `bring`)* |
| `hi_med` | `cooker_whistle` | `"Take one Dolo 650 tablet at night."` | `"Take one Dolo 650 tablet at night."` | 3 → 3 *(harmless `one`/`1`)* |
| `ta_time` | `traffic` | `"Let's talk on Friday at 8 o'clock."` | `"Let's talk on Friday at 8 o'clock."` | 3 → 3 *(harmless `8 o'clock`)* |

- **DSP pre-filter aggregate (4 degraded 5 dB runs):** meaning **`3.00 → 3.50`**, strict digits **`0.0% → 33.3%`**, semantic numbers **`66.7% → 100.0%`**.

## Takeaways for Production
- **`saaras:v4`** stays remarkably accurate (`5.00/5` at 15 dB, `4.65/5` at 10 dB, `4.58/5` at 5 dB) with sub-100 ms `vad→final` even in loud Indian homes.
- **TV babble at 5 dB is the hardest case** (overlapping speech confuses dosage units like `5 ml` → `5000 liters`). This reinforces pairing **server-side HPF/notch filtering** (optional toggle) with our **M11 caption number guard** for health/dose calls.
