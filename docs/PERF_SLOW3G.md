# M58 — Slow 3G Web Performance (`390×844` Mobile)

Measured with Playwright + CDP network throttling (**Slow 3G:** `400 kbps`, `400 ms` RTT) via `scripts/perf_slow3g_m58.py` against `http://127.0.0.1:8000` (after data saved in `evals/m58_perf.json`).

## Before vs After

| Page | Requests | Before (Bytes / Interactive) | After (Bytes / Interactive) | First Paint / FCP (After) | Savings |
|---|---:|---:|---:|---:|---|
| **Home (`/`)** | `2` | `26.6 KB` / `1,480 ms` | **`8.5 KB`** (`8,538 B`) / **`1,146 ms`** (`1,145.6 ms`) | `1,104 ms` / `1,104 ms` | **`-68%` bytes**, **`-334 ms`** |
| **Call (`/call/{room}?role=caller`)** | `4` | `100 KB` / `2,772 ms` | **`27.7 KB`** (`27,748 B`) / **`1,473 ms`** (`1,472.9 ms`) | `1,252 ms` / `1,252 ms` | **`-72%` bytes**, **`-1,299 ms`** |

## Changes (`calls_translator/server.py`)
- Added `compression_and_cache_middleware`:
  - **Gzip compression** (`Content-Encoding: gzip`, `Vary: Accept-Encoding`) for compressible text assets (`text/html`, `text/css`, `application/javascript`, `text/javascript`, `application/json`, `application/manifest+json`) `>= 256` bytes.
  - **Caching & ETag (`304 Not Modified`)**: `Cache-Control: public, max-age=3600, must-revalidate` + `ETag` on `/static/*` text assets, and `Cache-Control: no-cache` + `ETag` on HTML pages.
  - **Media safety:** audio/video files stay on `aiohttp.web.FileResponse` so byte-`Range` requests continue to work on Safari.
  - **Security headers:** `CSP` and all security headers remain intact on `200` and `304` responses (`tests/test_static_caching.py`, `163` tests passing).
