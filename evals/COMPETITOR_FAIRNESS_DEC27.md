# Competitor Fairness Audit (`evals/COMPETITOR_FAIRNESS_DEC27.md`)

**Date:** Dec 27, 2026 (M282, report only — no doc edits made)
**Facts checked against TrueSay (`https://truesayai.com/`, launched Dec 12, 2026):**
- Other side joins via a **browser link** (no app, no account).
- Live subtitles or spoken translation.
- Bilingual transcript + **AI summary after the call**.

Our docs already credit TrueSay with `Browser link` in the `App / flagship?` column, and `docs/SUBMISSION.md:93` already scopes its `vs TrueSay / TaiTalk` claims to open-source latency, number/unit guards, DSP, PSTN adapter, and `₹1.69/min` cost. The remaining lines below could mislead a reader into thinking only Calls Translator offers browser-link calls or post-call summaries:

| `file:line` | Current wording | Why unfair / imprecise | Proposed honest rewrite |
|---|---|---|---|
| `README.md:47` | `## Why This Doesn't Exist Yet` | Implies no browser-link call translator or post-call summary exists yet (TrueSay launched Dec 12, 2026). | `## How Calls Translator Compares` (or `## Why Existing Tools Fall Short for Indian Families`) |
| `README.md:56` | `\| **TrueSay** \| Lists \`ta\`, \`te\`, \`kn\` \| Browser link \| No \| Not documented \| No \|` | `No` in `Memory + care reminders` erases TrueSay's post-call bilingual transcript + AI summary. | Change last cell to `Summary + transcript (no care reminders)` (or `AI summary only; no care reminders / voice recap`) |
| `README.md:60` | `- **Calls Translator** combines Indic call translation + feature-phone readiness + exact number/medicine fidelity + post-call family memory:` | `post-call family memory` blurs into post-call summaries; our differentiator is **care reminders + voice recap** plus `Indic↔Indic` (`kn⇄hi`), open source, and `₹1.69/min`. | `- **Calls Translator** combines 11-language Indic↔Indic call translation + mock-tested PSTN readiness + live exact-number/unit fidelity + care reminders with cached voice recaps:` |
| `docs/PITCH.md:25` | `\| **TrueSay** \| Lists \`ta\`, \`te\`, \`kn\` (browser link) \| Browser link \| No \| Not documented \| No \|` | Same `No` in `Family memory + care reminders` column. | Change last cell to `Summary + transcript (no care reminders)` |
| `docs/deck/index.html:130` | `<h2>Nobody combines Indic call translation + PSTN + care memory.</h2>` | `care memory` could be read as "post-call summary" (which TrueSay has). | `<h2>Nobody combines 11-lang Indic↔Indic calls + dose guard + PSTN + care reminders.</h2>` |
| `docs/deck/index.html:137` | `<tr><td>TrueSay</td><td>Lists ta, te, kn</td><td>Browser link</td><td>No</td><td>Not documented</td><td>No</td></tr>` | `No` in `Memory + reminders` column ignores TrueSay's AI summary. | Change last `<td>` to `Summary only (no reminders)` |
| `docs/SUBMISSION.md:93` | `- **vs TrueSay / TaiTalk / generic apps:** Open-source verifiable sub-second latency, **100% live exact-number fidelity**, **`5 ml → 5000 liters` dose/unit safety guard**, **noisy-home DSP (<0.14 ms/frame)**, **keypad-phone PSTN adapter built + mock-tested**, and **₹1.69/min** unit economics...` | Already fair (does not claim exclusive zero-install or post-call summary); optional polish to also mention `11-lang Indic↔Indic (incl. kn⇄hi)` and `care reminders + voice recap`. | Optional: prepend `**11-language Indic↔Indic calls (incl. kn⇄hi)**, ` and add `**auto-extracted care reminders + voice recap**, ` |
