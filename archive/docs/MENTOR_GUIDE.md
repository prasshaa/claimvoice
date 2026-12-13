# ClaimVoice · mentor guide (5 minutes, off-script welcome)

ClaimVoice is **one workflow** for a patient, from arrival to claim, shared by three people: the **desk** (Arogya Mitra), the **doctor** and the **ward nurse**.
Dictation turns into a PM-JAY (or private TPA) pre-auth, daily notes, enhancements, nursing charts and the discharge claim. Every case shows the same
six-step **journey bar**, and each person's home is **Waiting on me**: what to do next, across all cases, nearest deadline first, with the reason.
Payer responses (TMS, TPA) are **simulated**; everything else runs for real on this laptop.

| Step | What happens | Whose turn |
|---|---|---|
| 1 | Arrival & registration | Desk |
| 2 | Admission note dictated and signed | Doctor |
| 3 | Pre-auth within 48 h (query replies within 2 h) | Desk |
| 4 | Treatment, daily rounds, vitals and medicines | Doctor + nurse |
| 5 | Discharge: doctor dictates and signs, then the desk builds the pack (private: final bill, 3 h authorisation) | Doctor, then desk |
| 6 | Claim by day 15; queries, settlement, rejection, resubmission | Desk |

## Start
```bash
./start.sh            # macOS / Linux  (Windows: start.bat)
./start.sh --reset    # fresh demo ward
./start.sh --no-ai    # rules only
```
The browser opens at http://localhost:3000. Quick-login buttons on the first screen, or:

| Who | Login | Use it for |
|---|---|---|
| Doctor | `dr.rao` | dictation, rounds, sign-off, reviewing nurse alerts (phone-sized window works best) |
| Ward nurse | `sister.lakshmi` | vitals and medicines by dictation, bedside sweep (phone-sized window works best) |
| Insurance desk | `swathi` | registration, documents, sending, queries, claims |
| Admin | `admin` | Reset demo, users |

Password `demo123` · sign-off PIN `1234` · Dr. Rao's registration no. `TSMC/2011/04471`.

The chip at the top right says **AI on**, **AI offline · rules only** or **AI off**. Rules always run first; the AI only helps and gives up after 6 s, so nothing waits on it.

## Talk to it
Every screen has a **command bar** (always visible; `Ctrl+K` / `⌘K` or `/` jumps to it). Wispr Flow, the Mac dictation key, or typing all work.

| Say | What happens |
|---|---|
| “open bed 4” · “Ramesh ka case dikhao” · “bed 12 open cheyyi” | opens the patient |
| “start rounds” / “next patient” / “previous patient” | rounds and walking the list |
| “what's waiting on me” · “aaj kya pending hai” · “ivala pending enti” | your tasks, most urgent first, with the reason |
| “next task” · “agla kaam” | jumps to the next task on your list |
| nurse: “chart bed 4: temp 99, pulse 88, BP 110/70” · “start sweep” | opens the chart preview / the bedside sweep |
| “how many patients are under me” · “mere kitne patient hain” · “any fever / alerts” · “which claims are due today” · “how many claims pending” | answers from the saved cases only (your own patients for the doctor, the ward for the nurse, the queue for the desk), with tappable patient links |
| “reply to query for Syed Imran: ECG attached, troponin positive” | opens the query with your words in the reply box |
| “approve and sign bed 12” | asks for the PIN, then signs |
| “extend stay for bed 9 by 2 days” | opens the enhancement with 2 days filled; dictate why |
| “note for bed 9: SpO2 94 on 2 litres” | saves a daily note |
| “mark discharged” · “send pre-auth” · “mark ready” | asks before anything changes |
| “undo” | reverses the last change (within the undo window) |
| “help” | the full list |

Correct yourself mid-sentence: “pulse 88, **no wait**, 118”, “bed 4, sorry I mean bed 7”, “general ward, nahi, HDU”. The draft uses the corrected value and shows **Doctor said: …**.

On the desk side every free-text box (query replies, justifications, cancel reasons, discharge summary, the note on any action) has **🎙 Structure & check**: it tidies your words, pulls out what matters, warns when something is missing, and you confirm before it is saved.

## Walk ONE patient through all six steps (about 10 minutes; also in-app: **Try it yourself**, top right)
Patient: **Suresh Babu, Ward A / Bed 2** (PM-JAY). He is already registered and waiting for the desk. Log out and in between steps (Quick demo login buttons). Password `demo123`, PIN `1234`.

1. **Desk (`swathi`) · step 1.** Home shows *Waiting on me*. Open Suresh Babu → *Overview* → **Verify** the beneficiary card. The journey bar says *Desk's turn*; after verifying it flips to *Doctor's turn* and a hand-off notice appears.
2. **Doctor (`dr.rao`) · step 2.** *Waiting on me* now has “Dictate the admission note” with its 48 h timer. Open him and dictate (try a self-correction), e.g. `33 year old male, pain right lower abdomen 2 days with vomiting and fever. BP 120/80, pulse 92. USG shows an inflamed appendix. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy tomorrow, stay 3 days, general ward.` → **Save admission note** → sign with reg. `TSMC/2011/04471` and PIN `1234`. Notice: *Pre-auth pack ready, sent to desk*.
3. **Desk (`swathi`) · step 3.** *Waiting on me* shows the hand-off. *Documents*: upload any image for each missing one → *Pre-auth*: **Confirm package** → **Mark ready** → pick *Approve* → **Send** (payer is SIMULATED). The patient moves to step 4 and the turn goes to the nurse.
4. **Nurse (`sister.lakshmi`) · step 4.** *Waiting on me* lists vitals and medicine rounds. **Bedside sweep** → dictate `Bed 2 Suresh Babu, temp 101.4, pulse 104, no wait 102, BP 118/76, SpO2 97; inj ceftriaxone 1 gram IV given. Bed 4 Ramesh, pulse 84, sugar 142, took diet well.` → **Split by bed and read** → check/edit each bed → **Save to the chart**. 101.4 °F is flagged: the doctor gets an alert (an alert only, never advice). Also try: “what's waiting on me”, “next task”, and trying to sign (the app refuses in plain words).
5. **Doctor (`dr.rao`) · step 5.** The alert leads *Waiting on me*. Open Suresh → the red alert bar → **Seen · acknowledge** → *Daily note*: dictate `Post-op day 2, afebrile, pain 2 out of 10, wound clean, tolerating diet. Plan discharge today.` → *Discharge*: dictate the summary, set the **surgery date**, **Draft** → sign. Notice: *Discharge pack: summary signed, sent to desk*.
6. **Desk (`swathi`) · steps 5 and 6.** *Discharge & claim*: upload the three pack documents → **Update discharge** (simulated TMS) → enter the bill (number, date, amount) → **Save** → the claim documents now include the nurse's TPR chart, drug chart and nursing notes (listed and flagged, never blocking) → **Submit claim** (simulated payer). Bar shows step 6; a deduction or query would stay on the same bar.

Other things to try: **Anjali Sharma** (private, HDFC ERGO) shows the same six steps (cashless request, 3 h authorisation, settlement); the other seeded patients sit at different steps so each role's *Waiting on me* is full (Lakshmi Devi at step 2, Syed Imran's 2-hour query at step 3, Venkat Rao with an SpO2 alert at step 4, Ramesh Kumar discharge at step 5, Padma Kumari's claim and Mohammed Rafi's review at step 6).

**Break it**: empty boxes, gibberish, two patients in one breath, a 5-minute ramble, double-click every button, `./start.sh` without internet. Each step answers with a sentence and a manual way through; nothing half-saves.

Reset any time: log in as `admin` → **Reset demo** (under a second), or `./start.sh --reset`.

## Where the evidence is
- **Evals** page (desk/admin): field accuracy on held-out dictations, rules vs AI, robustness before/after, voice coverage.
- `docs/ROBUSTNESS.md`: 66+16 messy dictations, 57 commands, 2,500 fuzz requests, double-clicks, and the ward-nurse set (24+12 dictations, 39 "what's waiting" commands, 572 nurse-role fuzz requests).
- `docs/GAP_AUDIT.md`: 70-item audit of what is real, simulated or out of scope.
- `docs/screenshots/`, `docs/claimvoice_walkthrough.mp4`.
