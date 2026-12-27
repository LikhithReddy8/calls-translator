# Slow-Phone 3G + 4× CPU Load Check (`Dec 27, 2026`)

**Date:** Dec 27, 2026 (M327, report only — no code edits)  
**Setup:** Playwright Chromium at `390×844`, CDP `Network.emulateNetworkConditions` (`400 kbps` down/up, `400 ms` RTT), `Emulation.setCPUThrottlingRate(4)`, gzip enabled.

## Results

| Page (Pass) | Requests | Total Bytes | First Paint | DOMContentLoaded | Load | Answer Clickable | SW Controlled |
|---|---:|---:|---:|---:|---:|---:|---|
| `/call/<room>?role=callee` (1st) | `5` | `53,091` B (`51.8 KB`) | `1,652 ms` | `2,224 ms` | `2,230.7 ms` | **`2,326.7 ms`** | `false` |
| `/call/<room>?role=callee` (2nd) | `5` | `635` B | `480 ms` | `473 ms` | `477.5 ms` | **`516.9 ms`** | `false` (HTTP cache) |
| `/` (Home, 1st) | `4` | `9,108` B (`8.9 KB`) | — | `1,173 ms` | `1,179.0 ms` | — | `true` |
| `/memories?lang=kn-IN` (1st) | `4` | `38,815` B (`37.9 KB`) | `1,172 ms` | `1,685 ms` | `1,686.7 ms` | — | `false` |

## Largest 5 Files on Elder's Call Page (`/call/<room>?role=callee`, 1st visit)

1. `/static/i18n.js` — `29,662` B (`56%` of page weight)
2. `/static/app.js` — `13,550` B
3. `/static/style.css` — `5,738` B
4. `/call/<room>?role=callee` — `4,141` B
5. `/api/rooms/<id>` — `0` B (`304`/small JSON body)

## Observations

- **Already very lean (`51.8 KB` total, `~2.3 s` to clickable Answer on 3G + 4× CPU):** Zero external fonts, zero images, zero third-party JS frameworks.
- **Second visit (`2,326.7 ms → 516.9 ms`):** HTTP `Cache-Control: public, max-age=3600` serves `i18n.js`, `app.js`, and `style.css` at `0` transferred bytes. Note that `sw_controlled` is `false` on `/call/*` and `/memories` (`sw.js` is only registered on `/`), so repeat speed on `/call/*` comes from browser HTTP caching rather than the service worker.
- **Largest optional optimization:** `/static/i18n.js` (`29,662` B) bundles all `11` languages + Auto-Talk strings into one file (`~10/11` unused by a single elder). Splitting per-locale or trimming unused keys would save `~25 KB` on first load, though `2.3 s` on 3G is already fast.
