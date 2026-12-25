# M31 Per-Language Routing Table Report

Generated: `2026-12-25T20:28:21+05:30` · Directions: **`36`** (`6` family/medical items each from `inlaw_pack.json` + `fidelity_40.json`).
Candidates: **`sarvam-105b-conversations`** (v1 SSE) vs **`gemma4`** (v2 Token Factory SSE). Credits spent: **`2.7715`** (cap `4.0`).

**First-choice wins:** `gemma4`: **`23/36`** · `sarvam-105b-conversations`: **`13/36`**

Rule: highest `meaning` first; if within `0.1`, fewer `added` then faster first-token `p50_ms` wins.

| Direction | Winner (#1) | 105b meaning | 105b added | 105b p50 | gemma4 meaning | gemma4 added | gemma4 p50 |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `en-IN>kn-IN` | **gemma4** | 4.67 | 1 | 223.0 ms | 4.67 | 1 | 182.0 ms |
| `kn-IN>en-IN` | **105b** | 4.83 | 0 | 164.2 ms | 4.83 | 0 | 194.6 ms |
| `en-IN>hi-IN` | **gemma4** | 4.67 | 0 | 235.5 ms | 5.00 | 0 | 181.4 ms |
| `hi-IN>en-IN` | **gemma4** | 4.67 | 0 | 183.3 ms | 5.00 | 0 | 303.8 ms |
| `en-IN>te-IN` | **gemma4** | 4.67 | 1 | 187.3 ms | 4.83 | 0 | 190.4 ms |
| `te-IN>en-IN` | **105b** | 5.00 | 0 | 183.3 ms | 4.00 | 3 | 204.5 ms |
| `en-IN>ta-IN` | **gemma4** | 4.83 | 0 | 186.1 ms | 5.00 | 0 | 220.2 ms |
| `ta-IN>en-IN` | **105b** | 5.00 | 0 | 179.9 ms | 5.00 | 0 | 181.9 ms |
| `en-IN>ml-IN` | **105b** | 5.00 | 0 | 194.4 ms | 4.67 | 2 | 169.5 ms |
| `ml-IN>en-IN` | **105b** | 5.00 | 0 | 189.0 ms | 4.83 | 1 | 308.8 ms |
| `en-IN>mr-IN` | **gemma4** | 4.67 | 2 | 182.8 ms | 5.00 | 0 | 237.9 ms |
| `mr-IN>en-IN` | **105b** | 5.00 | 0 | 193.2 ms | 5.00 | 0 | 232.7 ms |
| `en-IN>bn-IN` | **gemma4** | 5.00 | 0 | 193.1 ms | 5.00 | 0 | 182.7 ms |
| `bn-IN>en-IN` | **105b** | 5.00 | 0 | 197.1 ms | 5.00 | 0 | 283.4 ms |
| `en-IN>gu-IN` | **105b** | 5.00 | 0 | 200.2 ms | 4.67 | 2 | 258.2 ms |
| `gu-IN>en-IN` | **gemma4** | 4.67 | 1 | 195.9 ms | 5.00 | 0 | 325.7 ms |
| `en-IN>pa-IN` | **gemma4** | 5.00 | 0 | 191.5 ms | 5.00 | 0 | 179.0 ms |
| `pa-IN>en-IN` | **gemma4** | 5.00 | 0 | 186.2 ms | 5.00 | 0 | 182.6 ms |
| `en-IN>od-IN` | **gemma4** | 4.67 | 1 | 186.6 ms | 5.00 | 0 | 170.5 ms |
| `od-IN>en-IN` | **105b** | 5.00 | 0 | 184.7 ms | 5.00 | 0 | 225.8 ms |
| `hi-IN>ta-IN` | **gemma4** | 3.00 | 2 | 184.4 ms | 5.00 | 0 | 186.1 ms |
| `ta-IN>hi-IN` | **105b** | 4.67 | 0 | 204.4 ms | 4.67 | 1 | 268.6 ms |
| `hi-IN>kn-IN` | **gemma4** | 4.67 | 1 | 197.3 ms | 5.00 | 0 | 169.6 ms |
| `kn-IN>hi-IN` | **gemma4** | 3.17 | 2 | 181.4 ms | 4.33 | 2 | 192.9 ms |
| `hi-IN>te-IN` | **gemma4** | 4.83 | 0 | 188.1 ms | 5.00 | 0 | 177.5 ms |
| `te-IN>hi-IN` | **gemma4** | 4.83 | 0 | 190.3 ms | 5.00 | 0 | 164.5 ms |
| `ta-IN>te-IN` | **gemma4** | 5.00 | 0 | 181.8 ms | 5.00 | 0 | 162.7 ms |
| `te-IN>ta-IN` | **105b** | 5.00 | 0 | 241.1 ms | 4.00 | 1 | 188.6 ms |
| `kn-IN>te-IN` | **105b** | 5.00 | 0 | 185.4 ms | 4.17 | 2 | 172.9 ms |
| `te-IN>kn-IN` | **gemma4** | 4.50 | 1 | 193.8 ms | 5.00 | 0 | 174.6 ms |
| `mr-IN>gu-IN` | **105b** | 5.00 | 0 | 180.3 ms | 4.83 | 0 | 207.6 ms |
| `gu-IN>mr-IN` | **gemma4** | 4.33 | 0 | 180.3 ms | 5.00 | 0 | 170.9 ms |
| `pa-IN>hi-IN` | **gemma4** | 4.50 | 1 | 194.2 ms | 4.50 | 0 | 173.9 ms |
| `hi-IN>pa-IN` | **gemma4** | 4.67 | 1 | 192.9 ms | 5.00 | 0 | 171.9 ms |
| `bn-IN>hi-IN` | **gemma4** | 4.33 | 2 | 192.8 ms | 5.00 | 0 | 169.3 ms |
| `hi-IN>bn-IN` | **gemma4** | 4.83 | 1 | 186.6 ms | 5.00 | 0 | 216.2 ms |
