# Small-Screen & 200% Text Audit (`evals/SMALL_SCREEN_DEC27.md`)

**Date:** Dec 27, 2026 (M276, zero API, `SARVAM_API_KEY=dummy`, `PORT=8013`)
**Viewports tested:** `320×640` and `390×844`, each with `document.documentElement.style.fontSize = '200%'`
**Screenshots:** saved locally under `/tmp/m276/` (not committed)

## Findings & Fixes (`web/style.css`)

| Page | Size | Problem | Element | Status |
|---|---|---|---|---|
| `/call/<room>?role=callee&lang=kn-IN` (incoming) | `320×640` | None | — | Pass |
| `/call/<room>?role=callee&lang=kn-IN` (in-call) | `320×640` | Horizontal scroll (`scrollWidth=369 > clientWidth=320`): `#callHero` squeezed `.contact-meta` / `#stateText` instead of wrapping `#callTimer` | `#callHero.contact-hero`, `.contact-meta`, `.contact-sub > span` | **Fixed** in `web/style.css` (`flex-wrap: wrap` on `.contact-hero`, `flex: 1 1 140px` + `overflow-wrap: anywhere` on `.contact-meta` / `.contact-name`, `min-width: 0; overflow-wrap: anywhere` on `.contact-sub > span`); re-verified `0` issues |
| `/autotalk/<id>?for=callee&lang=kn-IN` | `320×640` | None | — | Pass |
| `/memories?lang=kn-IN` | `320×640` | None | — | Pass |
| `/privacy?lang=kn-IN` | `320×640` | Horizontal scroll (`scrollWidth=587 > clientWidth=320`): long `<code>` paths inside `.card` / `li` did not wrap | `.card`, `.card li`, `.card code` | **Fixed** in `web/style.css` (`min-width: 0; overflow-wrap: anywhere` on `.card`, `.card code`, `.card li`); re-verified `0` issues |
| `/call/<room>?role=callee&lang=kn-IN` (incoming) | `390×844` | None | — | Pass |
| `/call/<room>?role=callee&lang=kn-IN` (in-call) | `390×844` | None | — | Pass |
| `/autotalk/<id>?for=callee&lang=kn-IN` | `390×844` | None | — | Pass |
| `/memories?lang=kn-IN` | `390×844` | None | — | Pass |
| `/privacy?lang=kn-IN` | `390×844` | Horizontal scroll (`scrollWidth=587 > clientWidth=390`): long `<code>` paths inside `.card` / `li` did not wrap | `.card`, `.card li`, `.card code` | **Fixed** in `web/style.css` (same rule); re-verified `0` issues |

**Post-fix result:** All 10 `(page, size)` combinations pass at 200% root font-size with `0` horizontal scroll, `0` clipped or overlapping controls, and `0` tap targets `<44 px` (verified by `tests/test_m276_small_screen_pw.py`).
