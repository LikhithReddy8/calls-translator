# Hard-Coded UI Strings Audit (`web/`)

**Date:** Dec 27, 2026 (M273, report only — no code or i18n changes)
**Scope:** User-visible English strings (button text, `aria-label`, `placeholder`, headings, labels, status/toast text) in `web/*.html` and `web/app.js` that do **not** go through `web/i18n.js` (`ui.*` / `CT_GET_LOCALE`) or `web/autotalk_i18n.js` (`CT_AUTOTALK_I18N`).

> Note: `web/app.js` routes all call-screen UI strings through `ui.*` (with English `|| '...'` fallbacks if a locale key is missing); the only non-`ui.*` strings on `/call` are the `<title>`, the Developer statistics drawer (`#devDrawer`), and raw server error `msg.message` shown to the caller.

| `file:line` | String | Screen it shows on | Who sees it |
|---|---|---|---|
| `web/call.html:9` | `Call · Calls Translator` (`<title>`) | Live call tab title | both |
| `web/call.html:60` | `Developer statistics` (`aria-label`) | Live call dev drawer (`#devDrawer`) | both (caller-focused) |
| `web/call.html:62` | `EOS → Audio` | Live call dev drawer (`#devDrawer`) | both (caller-focused) |
| `web/call.html:63` | `TTS TTFA` | Live call dev drawer (`#devDrawer`) | both (caller-focused) |
| `web/call.html:64` | `Direct p50/p95` | Live call dev drawer (`#devDrawer`) | both (caller-focused) |
| `web/call.html:65` | `Translate p50/p95` | Live call dev drawer (`#devDrawer`) | both (caller-focused) |
| `web/call.html:68`, `web/app.js:895` | `fwd 0 · drop 0` / `fwd ${msg.forwarded_frames} · drop ${msg.dropped_frames}` | Live call dev drawer (`#gateMeta`) | both (caller-focused) |
| `web/app.js:903` | Server `msg.message` (English error string when `role === 'caller'`) | Live call error toast | caller |
| `web/memory.html:97` | `[${r.category}]` (server category tag, e.g. `health`, `followup`) | Call Memories (`/memories?lang=`) | both |
| `web/memory.html:124` | ` · LLM` / ` · template` | Call Memories (`/memories?lang=`) | both |
| `web/privacy.html:9` | `Privacy · Calls Translator` (`<title>`) | Privacy page (`/privacy?lang=`) | both |
| `web/privacy.html:14` | `← Home` | Privacy page (`/privacy?lang=`) | both |
| `web/privacy.html:15` | `Privacy` | Privacy page (`/privacy?lang=`) | both |
| `web/privacy.html:16` | `A plain description of what this app sends, stores, and clears — matching the current code.` | Privacy page (`/privacy?lang=`) | both |
| `web/privacy.html:24-61` | Full privacy sections (`What is sent to Sarvam AI`, `What is stored on this server`, `Cookies`, `How to delete data`) | Privacy page (`/privacy?lang=`) | both |
| `web/privacy.html:64-65` | `Questions about a hosted instance should go to whoever runs that server.` / `← Back to home` | Privacy page (`/privacy?lang=`) | both |
| `web/autotalk.html:9` | `Auto-Talk · Calls Translator` (`<title>`) | Auto-Talk (`/autotalk`) | both |
| `web/autotalk.html:14-16` | `← Back to Live Calls`, `Auto-Talk`, subtitle | Auto-Talk (`/autotalk` sender view) | caller |
| `web/autotalk.html:19-23` | `Live mode needs a Sarvam API key.`, `Watch the demo video`, `run the offline demo / tests` | Auto-Talk no-key banner (`#atNoKeyBanner`) | both |
| `web/autotalk.html:26-39` | Composer card (`Send an async translated message`, `From (lang_a)`, `To (lang_b)`, placeholder `Did you take your BP tablet after lunch?`, `Record Voice`, `Send Auto-Talk`) | Auto-Talk (`/autotalk` sender view) | caller |
| `web/autotalk.html:47` | `pending` (initial `#detailBadge` text before `applyRecipient`) | Auto-Talk detail card | both |
| `web/autotalk.html:84-85` | `Recent Auto-Talk messages`, `No messages yet.` | Auto-Talk inbox (`#inboxCard`) | caller |
| `web/autotalk.html:154,156,178` | `caller · ...`, `translated · ...`, `reply · ...` | Auto-Talk detail meta (`#callerMeta`, `#outMeta`, `#replyMeta`) | both |
| `web/autotalk.html:206,209,211,217` | `Delete`, `Delete this Auto-Talk message`, `Delete this Auto-Talk message and its audio?`, `Could not delete message.` | Auto-Talk inbox delete controls | caller |
| `web/index.html:9,15-16` | `Calls Translator`, `Talk to anyone in their language`, subtitle | Home / Create Call (`/`) | caller |
| `web/index.html:23,27,33-34,37-38,43-49,53,55` | Form labels, placeholders (`e.g. Rohan`, `e.g. Amma`), voice options (`Man`, `Woman`), clone checkbox text, `Start call` | Home / Create Call (`/`) | caller |
| `web/index.html:61,64-65,68-69` | `Invite ready`, `Copy`, `Share`, `Join my side`, `Open their side` | Home / Invite card (`/`) | caller |
| `web/index.html:73-77,82,84` | `More features`, `One-Laptop Judge Mode`, `Voice Messages`, `Memories & Care`, `Try Demo Call`, `Powered by Sarvam AI: ...`, `Privacy` | Home / Nav & footer (`/`) | caller |
| `web/index.html:102,110,112,133,148,153,160,164-165` | `Auto-detect`, `Demo is temporarily paused.`, `Demo limit: ...`, `Could not start call.`, `Copied!`, `Join my translated call`, `Running a 4-turn demo call…`, `Demo failed.`, `Done! Saved memory + ...` | Home / JS status & errors (`/`) | caller |
| `web/try.html:8,36-90,111,144` | Entire One-Laptop Judge Mode UI (`← Home`, `One-Laptop Judge Mode`, `Start session`, `Shared Mic:`, `Off`, `🎙 Caller listens`, `🎙 Callee listens`, `AI voice`, `▶ Play sample (English)`, `▶ Play sample (Kannada)`, `Wait for the other side to finish…`, etc.) | Judge Mode (`/try`) | caller (judge) |
