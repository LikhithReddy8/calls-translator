# Release checklist: Calls Translator

Status as of Dec 25, 2026, 20:45 IST. ✅ = done and tested, ⬜ = still to do.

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
- ✅ **Each person says yes on their own screen.** The setup choice only *offers* own-voice translation. When they join, each person is asked "Speak your translation in your own voice?" and nothing of their voice is collected until they tap Yes.
- ✅ **Either person can turn it off** during a call ("Don't use my voice"). Both people see when a cloned voice is in use.
- ✅ **Voice samples stay in memory only** and are deleted when the call ends. Nothing is written to disk.
- ✅ **A person's voice is cloned only from their own microphone**, never from the other person's audio.
- ✅ **Falls back to a gender-matched voice** if cloning fails.
- ⬜ Add an "AI voice" watermark check using Sarvam's clip-detection endpoint for any shared recordings.

## Quality
- ✅ Tested: number and dose guard, unit guard, script-purity guard, Kannada numbers spoken as words, tablet names kept in English.
- ✅ The translator follows general rules instead of word lists: faithful with no additions, the same family relation, names kept, the same politeness, everyday words, and the speaker's gender in verb forms.
- ✅ **A/B harness** (`scripts/mt_harness.py`): every translation change is measured on 70 sentences before it ships.
- ✅ **Best model per language, chosen live** (`calls_translator/model_router.py`):
  - each direction uses the model the harness measured best (Gemma 4 on Token Factory for Indian↔Indian, 28/30 family words vs 18/30);
  - a model that errors twice in a minute or slows past 900 ms sits out for 60 s, and the sentence fails over to the next model instead of dropping;
  - a direction only moves off the default on a clear win measured on 12+ items (a 6-item table once flipped two routes that then added words);
  - `/api/status` shows each model's live latency and whether it is benched.
- ✅ **The LLM sees the real words.** The old placeholder codes made it misread sentences ("அம்மா சாப்பிட்டாங்க" became "They took Amma"); without them the harness scored better on every metric.
- ⬜ Kannada→Hindi relation words are sometimes written as a sound-alike instead of the Hindi word (e.g. अत्तिगे).
- ⬜ Run a real-voice test with the user's family (not synthetic voices).

## Hosting (before a public release)
- ⬜ Move from the Mac plus quick tunnel to an always-on server in India (low latency), with a named domain and HTTPS.
- ⬜ Rotate `ACCESS_KEY` and the Sarvam key before going public. Use a separate key with its own spending cap for the public demo.
- ✅ **Monitoring:** `scripts/watchdog.py` polls `/api/status` (default 60 s) and alerts on low remaining credits, daily budget overshoot, freeze/kill-switch, unreachable server, or >10% error/fallback rate over the last 50 turns (`turn_health`); optional `--email` via `SMTP_*` env vars.
- ✅ Privacy page (`/privacy`, linked from the home and call screens): what's sent to Sarvam, what's kept and where, cookies, and how to delete it. Each statement was checked against the code.
- ✅ **Delete your own saved data:** each memory (with its reminders and voice recap) and each Auto-Talk message has a Delete button; only the device that saved it can delete it (others get a plain 404).
