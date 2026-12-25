# Release checklist: Calls Translator

Status as of Dec 25, 2026, 20:15 IST. ✅ = done and tested, ⬜ = still to do.

## Security and privacy
- ✅ **Private access lock:** set `ACCESS_KEY` and only devices that opened `/?key=…` once can use the app (30-day HttpOnly cookie, the key is removed from the URL). Requests from the same machine are exempt.
- ✅ **Per-device data:** Auto-Talk messages, memories, reminders and streaks are scoped to the device that created them.
- ✅ **Cost limits:** calls per day, per-IP limits, a kill switch, max 4 live calls at once, and input size caps on text and audio. Unused calls free their slot after 3 minutes.
- ✅ **Browser security headers:**
  - a Content-Security-Policy (no off-site scripts, can't be embedded in other sites);
  - `Referrer-Policy: no-referrer`, so the private link never leaks to other sites;
  - microphone allowed only on this site, and camera and location blocked;
  - HSTS on HTTPS.
- ✅ **Prompt-injection guard:** speech is wrapped and treated only as text to translate, never as instructions.
- ✅ **No secrets in the repo:** keys are only in a `chmod 600` env file, and every push is scanned across the full git history.
- ✅ **No HTML injection:** user and model text is always inserted as text, not HTML.
- ✅ **Pinned dependencies** (`requirements.txt`).

## Voice cloning (own-voice calls)
- ✅ **Opt-in** on the setup screen, with a plain explanation that a short clip of each voice is sent to Sarvam.
- ✅ **Either person can turn it off** during a call ("Don't use my voice"). Both people see when a cloned voice is in use.
- ✅ **Voice samples stay in memory only** and are deleted when the call ends. Nothing is written to disk.
- ✅ **A person's voice is cloned only from their own microphone**, never from the other person's audio.
- ✅ **Falls back to a gender-matched voice** if cloning fails.
- ⬜ Ask the callee for consent on their own incoming-call screen before cloning them (right now the caller's setup choice covers both).
- ⬜ Add an "AI voice" watermark check using Sarvam's clip-detection endpoint for any shared recordings.

## Quality
- ✅ Tested: number and dose guard, unit guard, script-purity guard, Kannada numbers spoken as words, tablet names kept in English.
- ✅ The translator follows general rules instead of word lists: faithful with no additions, the same family relation, names kept, the same politeness, everyday words, and the speaker's gender in verb forms.
- ✅ **A/B harness** (`scripts/mt_harness.py`): every translation change is measured on 70 sentences before it ships.
- ⬜ **Family words between two Indian languages are still weak.** We're testing whether Sarvam's dedicated translation models do better (M29.2).
- ⬜ Run a real-voice test with the user's family (not synthetic voices).

## Hosting (before a public release)
- ⬜ Move from the Mac plus quick tunnel to an always-on server in India (low latency), with a named domain and HTTPS.
- ⬜ Rotate `ACCESS_KEY` and the Sarvam key before going public. Use a separate key with its own spending cap for the public demo.
- ⬜ Monitoring: alert when the credits or error rate crosses a threshold.
- ⬜ Privacy page: what's sent to Sarvam (audio, text, optional voice clip), what's kept (memories on the server, voice clips never), and how to delete it.
