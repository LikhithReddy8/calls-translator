# M31 Per-Language Routing Table Report

Generated: `2026-12-26T18:18:58+05:30` · Directions: **`48`** (items per direction shown in `n`, `>=12` required by router to override default).
Candidates: **`sarvam-105b-conversations`** (v1 SSE) vs **`gemma4`** (v2 Token Factory SSE), raw words (`protect_terms=False`). Last run delta: **`0.8201`** cr.

**First-choice wins:** `gemma4`: **`30/48`** · `sarvam-105b-conversations`: **`18/48`**

Rule: highest `meaning` first; if within `0.1`, fewer `added` then faster first-token `p50_ms` wins.

| Direction | Winner (#1) | n | 105b meaning | 105b added | 105b p50 | gemma4 meaning | gemma4 added | gemma4 p50 |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `en-IN>kn-IN` | **gemma4** | 6 | 4.67 | 1 | 223.0 ms | 4.67 | 1 | 182.0 ms |
| `kn-IN>en-IN` | **105b** | 6 | 4.83 | 0 | 164.2 ms | 4.83 | 0 | 194.6 ms |
| `en-IN>hi-IN` | **gemma4** | 15 | 4.73 | 0 | 188.5 ms | 4.93 | 1 | 175.1 ms |
| `hi-IN>en-IN` | **gemma4** | 15 | 4.93 | 1 | 186.9 ms | 5.00 | 0 | 179.1 ms |
| `en-IN>te-IN` | **gemma4** | 6 | 4.67 | 1 | 187.3 ms | 4.83 | 0 | 190.4 ms |
| `te-IN>en-IN` | **105b** | 6 | 5.00 | 0 | 183.3 ms | 4.00 | 3 | 204.5 ms |
| `en-IN>ta-IN` | **gemma4** | 6 | 4.83 | 0 | 186.1 ms | 5.00 | 0 | 220.2 ms |
| `ta-IN>en-IN` | **105b** | 6 | 5.00 | 0 | 179.9 ms | 5.00 | 0 | 181.9 ms |
| `en-IN>ml-IN` | **105b** | 6 | 5.00 | 0 | 194.4 ms | 4.67 | 2 | 169.5 ms |
| `ml-IN>en-IN` | **105b** | 6 | 5.00 | 0 | 189.0 ms | 4.83 | 1 | 308.8 ms |
| `en-IN>mr-IN` | **gemma4** | 15 | 4.93 | 1 | 183.5 ms | 5.00 | 0 | 172.2 ms |
| `mr-IN>en-IN` | **105b** | 6 | 5.00 | 0 | 193.2 ms | 5.00 | 0 | 232.7 ms |
| `en-IN>bn-IN` | **gemma4** | 6 | 5.00 | 0 | 193.1 ms | 5.00 | 0 | 182.7 ms |
| `bn-IN>en-IN` | **105b** | 6 | 5.00 | 0 | 197.1 ms | 5.00 | 0 | 283.4 ms |
| `en-IN>gu-IN` | **105b** | 6 | 5.00 | 0 | 200.2 ms | 4.67 | 2 | 258.2 ms |
| `gu-IN>en-IN` | **gemma4** | 15 | 4.93 | 1 | 196.7 ms | 4.93 | 1 | 166.8 ms |
| `en-IN>pa-IN` | **gemma4** | 6 | 5.00 | 0 | 191.5 ms | 5.00 | 0 | 179.0 ms |
| `pa-IN>en-IN` | **gemma4** | 6 | 5.00 | 0 | 186.2 ms | 5.00 | 0 | 182.6 ms |
| `en-IN>od-IN` | **gemma4** | 15 | 4.00 | 0 | 180.3 ms | 5.00 | 0 | 163.3 ms |
| `od-IN>en-IN` | **105b** | 6 | 5.00 | 0 | 184.7 ms | 5.00 | 0 | 225.8 ms |
| `hi-IN>ta-IN` | **gemma4** | 6 | 3.00 | 2 | 184.4 ms | 5.00 | 0 | 186.1 ms |
| `ta-IN>hi-IN` | **105b** | 6 | 4.67 | 0 | 204.4 ms | 4.67 | 1 | 268.6 ms |
| `hi-IN>kn-IN` | **gemma4** | 6 | 4.67 | 1 | 197.3 ms | 5.00 | 0 | 169.6 ms |
| `kn-IN>hi-IN` | **gemma4** | 6 | 3.17 | 2 | 181.4 ms | 4.33 | 2 | 192.9 ms |
| `hi-IN>te-IN` | **gemma4** | 6 | 4.83 | 0 | 188.1 ms | 5.00 | 0 | 177.5 ms |
| `te-IN>hi-IN` | **gemma4** | 6 | 4.83 | 0 | 190.3 ms | 5.00 | 0 | 164.5 ms |
| `ta-IN>te-IN` | **gemma4** | 6 | 5.00 | 0 | 181.8 ms | 5.00 | 0 | 162.7 ms |
| `te-IN>ta-IN` | **105b** | 15 | 4.00 | 2 | 186.7 ms | 3.80 | 3 | 205.8 ms |
| `kn-IN>te-IN` | **gemma4** | 15 | 4.07 | 3 | 200.2 ms | 4.20 | 1 | 179.1 ms |
| `te-IN>kn-IN` | **gemma4** | 6 | 4.50 | 1 | 193.8 ms | 5.00 | 0 | 174.6 ms |
| `mr-IN>gu-IN` | **105b** | 6 | 5.00 | 0 | 180.3 ms | 4.83 | 0 | 207.6 ms |
| `gu-IN>mr-IN` | **gemma4** | 6 | 4.33 | 0 | 180.3 ms | 5.00 | 0 | 170.9 ms |
| `pa-IN>hi-IN` | **gemma4** | 6 | 4.50 | 1 | 194.2 ms | 4.50 | 0 | 173.9 ms |
| `hi-IN>pa-IN` | **gemma4** | 6 | 4.67 | 1 | 192.9 ms | 5.00 | 0 | 171.9 ms |
| `bn-IN>hi-IN` | **gemma4** | 6 | 4.33 | 2 | 192.8 ms | 5.00 | 0 | 169.3 ms |
| `hi-IN>bn-IN` | **gemma4** | 6 | 4.83 | 1 | 186.6 ms | 5.00 | 0 | 216.2 ms |
| `kn-IN>ta-IN` | **105b** | 6 | 4.67 | 1 | 347.1 ms | 4.33 | 0 | 319.9 ms |
| `ta-IN>kn-IN` | **gemma4** | 6 | 4.50 | 1 | 262.1 ms | 5.00 | 0 | 212.8 ms |
| `ta-IN>ml-IN` | **gemma4** | 6 | 3.50 | 1 | 272.0 ms | 4.83 | 1 | 260.7 ms |
| `ml-IN>ta-IN` | **gemma4** | 6 | 5.00 | 0 | 292.5 ms | 5.00 | 0 | 239.2 ms |
| `kn-IN>ml-IN` | **105b** | 6 | 3.17 | 1 | 225.3 ms | 2.33 | 1 | 291.3 ms |
| `ml-IN>kn-IN` | **gemma4** | 6 | 5.00 | 0 | 305.7 ms | 5.00 | 0 | 209.7 ms |
| `hi-IN>mr-IN` | **gemma4** | 6 | 3.67 | 1 | 255.4 ms | 5.00 | 0 | 278.1 ms |
| `mr-IN>hi-IN` | **105b** | 6 | 5.00 | 0 | 266.8 ms | 4.50 | 3 | 246.6 ms |
| `hi-IN>gu-IN` | **gemma4** | 6 | 4.17 | 1 | 247.3 ms | 5.00 | 0 | 288.9 ms |
| `gu-IN>hi-IN` | **105b** | 6 | 5.00 | 0 | 280.4 ms | 5.00 | 0 | 280.9 ms |
| `hi-IN>ml-IN` | **105b** | 6 | 5.00 | 0 | 260.1 ms | 5.00 | 0 | 321.6 ms |
| `ml-IN>hi-IN` | **105b** | 6 | 5.00 | 0 | 261.5 ms | 5.00 | 0 | 275.0 ms |
