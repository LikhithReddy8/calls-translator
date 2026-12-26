# M219 Evening Live `/try` Smoke (Dec 26, 2026)

Tested on the running local server (`http://127.0.0.1:8000/try`) in headless Chromium after M200–M218.

| Step | Caption shown | Latency chip | Console errors |
|---|---|---|---|
| **Play sample (English)** (`en-IN → kn-IN`) | `ಊಟ ಆದ್ಮೇಲೆ ನೀವು Dolo 650 ತಗೊಂಡ್ರಾ?` / `Did you take your Dolo 650 after lunch?` | `⚡ 601 ms` | `0` |
| **Play sample (Kannada)** (`kn-IN → en-IN`) | `The fee is good.` / `ಚೆನ್ನಾಗಿದೆ` | `⚡ 232 ms` | `0` |

- **Credits (`python3 -m calls_translator.usage --cost --json`):**
  - Before: `remaining=1000.1336` (`today=15.6738`)
  - After run 1 (before retry): `remaining=1000.0182` (`0.1155` cr; `calleeChip` `⚡ 495 ms`)
  - After run 2 (full both-leg capture): `remaining=999.8495` (`0.1687` cr; `0.2842` cr total, within `1.0` cr cap)
