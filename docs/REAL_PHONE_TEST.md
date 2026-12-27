# Real Two-Phone Test Script (10 Minutes)

Use two phones in separate rooms (or far enough apart to avoid direct voice bleed), with **Phone B (elder/callee) on speakerphone**.

- **Expected credit cost:** `₹1.69/min` on full calls ≥ 30 s (`₹2.34/min` average across 130 rooms; `evals/cost_per_min_dec26.json`). Two ~1-minute runs cost **~3.4–4.7 credits** total.

---

## Run 1: Default Flags (`BARGEIN_DURING_PLAYBACK=0`, `FRAGMENT_HOLD_ON_RESUME=0`)

1. **Start HTTPS tunnel** (needed for mobile microphone permission):
   ```bash
   ./scripts/tunnel.sh
   ```
2. **Phone A (Caller, English):** Open `https://<tunnel-host>/?key=<ACCESS_KEY>` (one tap unlocks and strips `?key=`). Pick `English` → `ಕನ್ನಡ · Kannada`, tap **Start call**, tap **Copy** on the invite link, and send it to Phone B.
3. **Phone B (Callee, Kannada, speakerphone):** Tap the invite link (already carries `&key=`). Confirm the screen is in Kannada (title `ಒಳಬರುವ ಕರೆ`, "Incoming call"), then tap **Answer** (green).
4. **Test lines to say (wait for translation audio to finish between turns 1–3):**
   - **Turn 1 (Phone A, English):** *"Did you take your Dolo 650 after lunch?"*
   - **Turn 2 (Phone B, Kannada):** *"ಹೌದು ಮಗೂ, ಈಗ ತಿಂದೆ. BP ಚೆನ್ನಾಗಿದೆ."*
   - **Turn 3 (Phone A, slow pause test):** *"Amma said she will bring... [pause 400 ms] ...metformin tomorrow morning."*
   - **Turn 4 (Phone B, barge-in test — start speaking *while* Phone A's translation is still playing on Phone B's speaker):** *"ಹೌದು ಮಗೂ, ಈಗ ತಿಂದೆ. BP ಚೆನ್ನಾಗಿದೆ."*
5. **What to watch for:**
   - Does `"Dolo 650"` stay `"Dolo 650"` in Kannada audio & captions?
   - Does Turn 3 split into two fragments on the `400 ms` pause?
   - On Turn 4 (speakerphone overlap), are the opening words (`"ಹೌದು ಮಗೂ…"`) dropped by the playback gate?
   - Does any speakerphone echo loop back into Phone A's captions?
6. **End call** on Phone B and check that `#afterCallHomeBtn` opens `/memories?lang=kn-IN` with no English home link.

---

## Run 2: Experimental Flags ON (`BARGEIN_DURING_PLAYBACK=1`, `FRAGMENT_HOLD_ON_RESUME=1`)

1. **Restart the server with both flags enabled:**
   Stop the running server first (Ctrl+C in its terminal), then from the workspace root:
   ```bash
   set -a && . spikes/.env && set +a && cd app && \
   BARGEIN_DURING_PLAYBACK=1 FRAGMENT_HOLD_ON_RESUME=1 python3 -m calls_translator.server
   ```
   The tunnel keeps running; the same link works. After the test, restart without the two flags to go back to defaults.
2. **Repeat steps 2–6** on a fresh call with the exact same 4 turns (keeping Phone B on speakerphone).
3. **Optional headphones check:** On Phone A, uncheck *"Using headphones? Turn off to talk over the translation."* (`aec_only`) only when both phones wear headphones.

---

## Results Table (Fill In After Both Runs)

| Run | Turn | Heard correctly? | First words kept? | Split on pause? | Any echo loop? | Notes |
|---|---|---|---|---|---|---|
| **Run 1 (Default OFF)** | 1 (`en→kn`, Dolo 650) | | | — | | |
| **Run 1 (Default OFF)** | 2 (`kn→en`, normal) | | | — | | |
| **Run 1 (Default OFF)** | 3 (`en→kn`, 400 ms pause) | | | | | |
| **Run 1 (Default OFF)** | 4 (`kn→en`, barge-in) | | | — | | |
| **Run 2 (Flags ON)** | 1 (`en→kn`, Dolo 650) | | | — | | |
| **Run 2 (Flags ON)** | 2 (`kn→en`, normal) | | | — | | |
| **Run 2 (Flags ON)** | 3 (`en→kn`, 400 ms pause) | | | | | |
| **Run 2 (Flags ON)** | 4 (`kn→en`, barge-in) | | | — | | |

---

## Also check (Dec 26 night)

These fit inside the same ~10-minute test with no extra API calls beyond the run above:

- [ ] **Turn cue on speakerphone (M240):** While Phone A's translation plays on Phone B's speaker, Phone B shows `ಸ್ವಲ್ಪ ಕಾಯಿರಿ — ಅವರು ಮಾತನಾಡುತ್ತಿದ್ದಾರೆ` (`waitTurn`).
- [ ] **Tap-to-hear after screen lock (M241):** Lock and unlock Phone B mid-call; if mobile audio stays suspended, `🔊 ಕರೆ ಕೇಳಲು ಇಲ್ಲಿ ಒತ್ತಿ` (`tapToResume`) appears and tapping it resumes audio.
- [ ] **Captions stay pinned (M242):** New lines keep `#captions` scrolled to the bottom and briefly highlight the newest peer bubble; scrolling up to reread does not yank you back down.
- [ ] **Largest phone text size (M247):** Set Phone B's system text size to maximum; incoming buttons, toggles, and `/memories?lang=kn-IN` stay inside the screen with no horizontal scroll or clipped text.
- [ ] **30 s Wi-Fi drop recovery (M248):** Turn Wi-Fi/data off for ~30 s; Phone B stops retrying after backoff and shows `ಸಂಪರ್ಕ ಕಡಿತವಾಗಿದೆ` (`connectionLost`) + toast `ಸಂಪರ್ಕ ಕಡಿತವಾಗಿದೆ. ಮತ್ತೆ ಸೇರಲು ಮಾತನಾಡಲು ಒತ್ತಿ.` (`connectionLostToast`), and tapping the big button rejoins.
- [ ] **Second-screen takeover (M249):** Open the same invite link on a second phone while Phone B is in the call; Phone B shows `ಈ ಕರೆ ಬೇರೆ ಪರದೆಯಲ್ಲಿ ತೆರೆದಿದೆ.` (`movedToAnotherScreen`) with no retry button.
- [ ] **Caller 45 s no-answer nudge (M250):** Wait 45 s on Phone A before Phone B answers; Phone A shows *"No answer yet. Send them the link again?"* (`noAnswerYet`) and a **Send link again** (`sendLinkAgain`) button that disappears once Phone B joins.
- [ ] **Elder answers first (M252):** Have Phone B tap Answer before Phone A joins; Phone B shows `ಅವರು ಸೇರುವವರೆಗೆ ಕಾಯುತ್ತಿದ್ದೇವೆ…` (`waitingForJoin`) and flips to `ಕೇಳುತ್ತಿದ್ದೇನೆ…` (`listening`) as soon as Phone A joins.
- [ ] **Caller hangs up mid-sentence (M261):** Close/hang up Phone A while speaking; Phone B still hears the end of the sentence, then shows `ಮತ್ತೊಬ್ಬರು ಕರೆ ಬಿಟ್ಟು ಹೋಗಿದ್ದಾರೆ.` (`peerLeft`) with `ಕರೆ ಮುಗಿಸಿ` (`peerLeftHangup`).

---

## Also check (Dec 27 morning — reconnect & reload fixes)

These 3 checks add **~0 extra credits** (only one short hello is needed):

- [ ] **Caller locks phone while waiting alone (M297–M298):** On Phone A, start a call and wait alone. Lock Phone A's screen for `~20 s`, then unlock it. **Expected:** Phone A comes back to the waiting screen (*"Waiting for them to answer…"*), not *"This call link has ended."* Now open the invite link on Phone B and tap **Answer** — both sides connect and a quick *"Hello"* translates normally.
- [ ] **Mute, then reload the page (M296):** Mid-call, tap **Mute** on Phone A, then reload the browser tab. **Expected:** After reload, Phone A shows **unmuted** (not muted), and when you speak, Phone B hears your translated voice.
- [ ] **End call, then reopen the same link (M297–M298):** Tap **End** on **both** phones (the room only ends when nobody is left), then open the same invite link again on Phone B (Kannada). **Expected:** Phone B immediately shows `ಈ ಕರೆ ಲಿಂಕ್ ಮುಗಿದಿದೆ.` (`callLinkEnded` — *"This call link has ended."*).
