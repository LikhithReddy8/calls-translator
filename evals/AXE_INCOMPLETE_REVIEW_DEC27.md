# Axe-Core `incomplete` Review (`Dec 27, 2026`)

**Date:** Dec 27, 2026 (M324, report only — no fixes)  
**Raw output:** `evals/axe_incomplete_dec27.json` (across all `9` URLs × `2` viewports + `4` `call_states`).

## Verdicts by Rule & Element

| Rule ID | Page(s) | Element(s) | Axe Reason | Verdict | Notes |
|---|---|---|---|---|---|
| `aria-prohibited-attr` | `/try` (`390×844` & `1280×800`) | `#callerChip`, `#calleeChip` (`<span>`), `#callerCaptions`, `#calleeCaptions` (`<div>`) | `aria-label` on `generic` element without an ARIA `role` (`web/try.html:71, 74, 84, 87`) | **Real problem** | ARIA 1.2 prohibits `aria-label` on `<div>`/`<span>` without a `role` (e.g. `role="status"` / `role="region"` / `role="log"`). Screen readers may ignore the `aria-label`. |
| `color-contrast` | `/`, `/call/*`, `/try`, `/autotalk`, `/memories*`, `/privacy*`, `call_states` | `h1`, `p`, `#homeLink`, `#aiVoiceBadge`, `#gateToggleText`, `#audioRouteHint`, `#privacyLink`, `#incomingEyebrow`, `#incomingSub`, `#atSubtitle`, `#memHeading`, `#memSubtitle`, `header > a`, `.subtitle`, `a[aria-label="Back to home"]` | Background `linear-gradient(...)` on `body` (`web/style.css:27`) | **False alarm** | Verified by `CONTRAST_ON_GRADIENT_JS` (`scripts/axe_audit.py` M323): `0` violations across all `9` URLs × `2` viewports + `4` `call_states` (`--ink` `#0f2027` / `--muted` `#45565c` over `#e6f2ef`–`#f4f7f6` are `≥ 4.5:1`). |
| `color-contrast` | `/`, `/privacy`, `/privacy?lang=kn-IN` | `.check-row > span`, `.stack:nth-child(3) > ul > li:nth-child(2)` | Partially overlaps other elements | **False alarm** | Standard `--ink` (`#0f2027`) / `--muted` (`#45565c`) text on `#ffffff` card (`> 7:1`); inline `<code>` / `<input>` boxes trigger axe's overlap heuristic. |
| `color-contrast` | `/try` (`390×844` & `1280×800`) | `.muted` | Element content contains only non-text characters | **False alarm** | Decorative non-text separator/glyph. |
