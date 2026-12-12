# ClaimVoice · mentor guide (5 minutes, off-script welcome)

ClaimVoice turns a doctor's dictation into a PM-JAY pre-auth, daily notes, enhancements and the discharge claim, and gives the
Arogya Mitra desk one queue ordered by deadline. Payer responses (TMS, TPA) are **simulated**; everything else runs for real on this laptop.

## Start
```bash
./start.sh            # macOS / Linux  (Windows: start.bat)
./start.sh --reset    # fresh demo ward
./start.sh --no-ai    # rules only
```
The browser opens at http://localhost:3000. Quick-login buttons on the first screen, or:

| Who | Login | Use it for |
|---|---|---|
| Doctor | `dr.rao` | dictation, rounds, sign-off (phone-sized window works best) |
| Insurance desk | `swathi` | queue, documents, sending, queries, claims |
| Admin | `admin` | Reset demo, users |

Password `demo123` · sign-off PIN `1234` · Dr. Rao's registration no. `TSMC/2011/04471`.

The chip at the top right says **AI on**, **AI offline · rules only** or **AI off**. Rules always run first; the AI only helps and gives up after 6 s, so nothing waits on it.

## Talk to it
Every screen has a **command bar** (always visible; `Ctrl+K` / `⌘K` or `/` jumps to it). Wispr Flow, the Mac dictation key, or typing all work.

| Say | What happens |
|---|---|
| “open bed 4” · “Ramesh ka case dikhao” · “bed 12 open cheyyi” | opens the patient |
| “start rounds” / “next patient” / “previous patient” | rounds and walking the list |
| “what's pending today” · “aaj kya pending hai” · “ivala pending enti” | deadlines, most urgent first |
| “reply to query for Syed Imran: ECG attached, troponin positive” | opens the query with your words in the reply box |
| “approve and sign bed 12” | asks for the PIN, then signs |
| “extend stay for bed 9 by 2 days” | opens the enhancement with 2 days filled; dictate why |
| “note for bed 9: SpO2 94 on 2 litres” | saves a daily note |
| “mark discharged” · “send pre-auth” · “mark ready” | asks before anything changes |
| “undo” | reverses the last change (within the undo window) |
| “help” | the full list |

Correct yourself mid-sentence: “pulse 88, **no wait**, 118”, “bed 4, sorry I mean bed 7”, “general ward, nahi, HDU”. The draft uses the corrected value and shows **Doctor said: …**.

On the desk side every free-text box (query replies, justifications, cancel reasons, discharge summary, the note on any action) has **🎙 Structure & check**: it tidies your words, pulls out what matters, warns when something is missing, and you confirm before it is saved.

## Try these (also in the app: **Try it yourself**, top right)
1. `dr.rao` → **Start rounds** → *Use sample* (or dictate your own, any mix of Hindi/Telugu/English) → **Split** → each part shows the patient and a confidence colour → **Save all**.
2. Open **Suresh Babu (bed 2)** → dictate an admission note with a correction in it → see the package, the checklist and “Doctor said …”.
3. Command bar: “approve and sign bed 12” → PIN `1234`.
4. Log out → `swathi` → say “what's pending today” → the 2-hour query on Syed Imran is first → “reply to query for Syed Imran: …”.
5. **Lakshmi Devi** → fix the name mismatch → upload any image for the documents → **Mark ready** → **Send** (simulated TMS answers).
6. **Anjali Sharma** (HDFC ERGO, private) → Cashless · TPA → draft the email reply to the TPA's query.
7. **Break it**: empty boxes, gibberish, two patients in one breath, a 5-minute ramble, double-click every button, `./start.sh` without internet. Each step answers with a sentence and a manual way through; nothing half-saves.

Reset any time: log in as `admin` → **Reset demo** (under a second), or `./start.sh --reset`.

## Where the evidence is
- **Evals** page (desk/admin): field accuracy on held-out dictations, rules vs AI, robustness before/after, voice coverage.
- `docs/ROBUSTNESS.md`: 66+16 messy dictations, 57 commands, 2,500 fuzz requests, double-clicks.
- `docs/GAP_AUDIT.md`: 70-item audit of what is real, simulated or out of scope.
- `docs/screenshots/`, `docs/claimvoice_walkthrough.mp4`.
