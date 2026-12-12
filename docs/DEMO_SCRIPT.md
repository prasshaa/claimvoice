# ClaimVoice · finale talk material (13 Dec 2026)

Three parts:

1. [3-minute live demo](#1-three-minute-live-demo-round-1-mentors) for the Round 1 mentors, following one patient (Suresh Babu) through all six steps.
2. [60-second version](#2-sixty-second-version) and [mentor-drives-it guide](#3-mentor-drives-it-themselves-live-reliability-20).
3. [Round 2 pitch talk track](#4-round-2-pitch-talk-track-12-slide-deck) matched to the 12-slide deck (`claimvoice-v2.pptx`).

Judge questions and answers are in [JUDGE_QA.md](JUDGE_QA.md).

All numbers quoted here come from the README, `docs/ROBUSTNESS.md`, the Plan Page or the deck sources. Payer replies (TMS, TPA) are **simulated** and labelled on screen; say so out loud when one appears.

---

## 0. Before you start (setup checklist, 5 minutes)

- `./start.sh --reset` (fresh demo ward). Keep a second terminal ready with `./start.sh --no-ai --reset` in case the venue Wi-Fi fails; the rules path is the offline fallback and needs no key.
- If `.secrets/gemini_free.key` is in the repo folder, the chip at the top right says **AI assist on**. If it says **AI off · rules only**, that is fine: everything in this script works on rules.
- Logins (password `demo123`, sign-off PIN `1234`, Dr Rao's registration no. `TSMC/2011/04471`): desk `swathi`, doctor `dr.rao`, ward nurse `sister.lakshmi`, admin `admin`. Use the quick-login buttons on the login screen.
- Two windows: a **desktop** window for the desk (`swathi`) and a **phone-sized** window for the doctor and nurse. If you only have one window, log out and in between beats; budget about 5 s per switch.
- Wispr Flow: click into the box first, then speak. If Wispr Flow is unavailable, type the same lines; the app reads typed and dictated text the same way.
- Story patient: **Suresh Babu, Ward A / Bed 2**, PM-JAY, registered 41 h ago, waiting for the desk to verify the card.
- Rehearse with the stopwatch. The 3-minute version is tight: the clicks are short, the talking carries it.

---

## 1. Three-minute live demo (Round 1 mentors)

Format of each beat: **time · login · do · say (dictate) · narrate · fallback**.

### Beat 0 · Opening (0:00–0:15)

- **Screen:** login page, then log in as **`swathi`** (desk).
- **Narrate:** "ClaimVoice is one workflow for a patient's claim. Three people touch a case: the desk, the doctor and the ward nurse. I'll follow one patient, Suresh Babu in Bed 2, from arrival to claim. Every case has the same six-step journey bar, and each person's home is *Waiting on me*."
- **Fallback:** if the app is not running, start the walkthrough video `docs/claimvoice_walkthrough.mp4` (145 s, one patient through six steps) and narrate over it.

### Beat 1 · Arrival and registration (0:15–0:30) · desk `swathi`

- **Do:** On *Waiting on me*, point at the list ("every item says what to do and why, nearest deadline first"). Open **Suresh Babu** (or say `open bed 2` in the command bar). The journey bar shows **Step 1 of 6 · Arrival & registration · Desk's turn**. *Overview* → **Verify** the beneficiary card.
- **Narrate:** "The desk verifies the card. Watch the bar: it flips to *Doctor's turn*, and a hand-off notice appears. Nobody has to tell the doctor."
- **Fallback:** if **Verify** misbehaves, open **Lakshmi Devi** (seeded at step 2, verified, admission note due) and continue from beat 2 with her.

### Beat 2 · Admission note dictated and signed (0:30–1:00) · doctor `dr.rao`

- **Do:** Log in as `dr.rao` (phone window). *Waiting on me* shows "Dictate the admission note" with its 48 h timer. Open Suresh. Click in *Speak the admission note*.
- **Dictate:**
  > Suresh Babu, 33 year old male, pain in the right lower abdomen for 2 days with vomiting and fever. BP 120/80, pulse 92, temperature 100.4. USG abdomen shows an inflamed appendix 9 mm. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy tomorrow, stay 3 days, general ward.
- **Click:** **Save admission note** → check the draft (diagnosis, package SG017B, checklist) → sign with reg. `TSMC/2011/04471` and PIN `1234`.
- **Narrate while it processes:** "The rules read the dictation first and match the PM-JAY package; the AI only helps when the rules find no diagnosis. The checklist of what the payer needs always comes from the rules, so the AI can't mark something present that wasn't said. The doctor signs; the note is handed to the desk."
- **Optional flourish (if ahead of time):** add "stay 3 days, no wait, 4 days" to show a self-correction and the **Doctor said: …** line.
- **Fallback:** voice fails → type the same paragraph. AI fails or is slow → the chip switches to rules and the draft still appears within about 6 s. Nothing saves → open **Lakshmi Devi**, use *Start rounds → Use sample → Split*, and show a drafted note from the seeded state.

### Beat 3 · Pre-auth within 48 h (1:00–1:25) · desk `swathi`

- **Do:** Back to the desk window. *Waiting on me* shows the hand-off "Pre-auth pack ready". Open Suresh → *Documents* → **Upload** any image for each missing document → *Pre-auth* → **Confirm package** → **Mark ready to send** → pick *Approve* in the outcome list → **Send to TMS**.
- **Narrate:** "Pre-auth has to start within 48 hours of registration. The desk sees the missing documents before sending, not after a payer query. The payer reply is simulated and labelled. Approved: the patient moves to step 4, treatment."
- **Optional (if a mentor asks about queries):** open **Syed Imran**, whose payer query has a 2-hour clock, and dictate a reply: `reply to query for Syed Imran: ECG attached, troponin positive`.
- **Fallback:** uploads are slow → open **Syed Imran** (seeded at step 3) and show the pre-auth and query state without sending. If **Send** fails, say "the payer side is simulated anyway" and move on to beat 4 with **Venkat Rao** (seeded in treatment).

### Beat 4 · Treatment: nurse charts vitals and medicines (1:25–1:50) · nurse `sister.lakshmi`

- **Do:** Log in as `sister.lakshmi`. *Waiting on me* lists vitals and medicine rounds due. Click **Bedside sweep · dictate several beds**. Click in *Dictate the sweep*.
- **Dictate:**
  > Bed 2 Suresh Babu, temp 101.4, pulse 104, no wait 102, BP 118/76, SpO2 97; inj ceftriaxone 1 gram IV given, patient comfortable. Bed 4 Ramesh, pulse 84, sugar 142, took diet well.
- **Click:** **Split by bed and read** → show the preview split by bed, with the correction line ("no wait 102" → pulse 102) and the red flag → **Save to the chart**.
- **Narrate:** "The nurse dictates a sweep across beds. Each bed is matched, the correction is applied, and nothing is saved until she confirms. These entries build the TPR chart, drug chart and nursing notes, which are PM-JAY claim documents. 101.4 degrees is flagged: the doctor gets an alert, an alert only, never clinical advice."
- **Optional:** in the command bar say `what's waiting on me`, then `next task`. If asked about permissions: a nurse can't sign or submit; the app refuses in plain words.
- **Fallback:** voice fails → click **Use sample** on the sweep box (fills a sample sweep) or type the line. Split fails → **Add a bed by hand**. Nurse screen broken → open **Venkat Rao** as `dr.rao`; he is seeded with an SpO2 alert from the nurse.

### Beat 5 · Discharge: doctor dictates and signs (1:50–2:20) · doctor `dr.rao`

- **Do:** Log in as `dr.rao`. *Waiting on me* is led by the nurse alert. Open Suresh → red alert bar → **Seen · acknowledge**. *Daily note*: dictate, **Save note**.
- **Dictate (daily note):**
  > Post-op day 2, afebrile, pain 2 out of 10, wound clean, tolerating diet. Plan discharge today.
- **Do:** *Discharge*: dictate the summary, set **Surgery date** to yesterday's date, **Draft discharge summary** → sign with reg. `TSMC/2011/04471` and PIN `1234`.
- **Dictate (discharge summary):**
  > Post-op day 2, laparoscopic appendicectomy done, wound healthy, afebrile, tolerating diet. Condition at discharge stable. Discharge on paracetamol and pantoprazole. Follow up after 1 week for suture removal.
- **Narrate:** "The doctor reviews the nurse's alert and dictates the discharge summary at the bedside, in the NHA format. Once signed, the notice says the discharge pack is sent to the desk."
- **Fallback:** typing works for both boxes. If discharge drafting fails, open **Kavitha Reddy** (seeded at discharge, lap appendicectomy) as `dr.rao` or `swathi` and show the drafted discharge summary and pack.

### Beat 6 · Claim by day 15 (2:20–2:45) · desk `swathi`

- **Do:** Desk window → Suresh → *Discharge & claim* → **Upload** the missing pack documents (any image) → **Update discharge in TMS** → enter bill number `SSM/IP/26-3107`, bill date, amount `28000` → **Save bill details** → scroll the **Claim documents** list → **Submit claim to TMS**.
- **Narrate:** "The desk builds the pack. Look at the claim documents: the nurse's TPR chart, drug chart and nursing notes are filled from dictation; if one were missing it would be flagged here, never blocking. The claim goes in by day 15. The bar is on step 6. A query, deduction or rejection would stay on the same bar."
- **Fallback:** if uploads or submit fail, open **Padma Kumari** (seeded at step 6, discharged 12 days ago, claim due by day 15) and show the claim view and timer.

### Beat 7 · Close (2:45–3:00)

- **Do:** Show the desk *Waiting on me* or the queue with journey and turn per case.
- **Narrate:** "One patient, six steps, three people, and every screen says whose turn it is and what is due next. 34 of 44 core steps run on voice. Please try to break it: the mentor guide has the logins."
- **Fallback:** if time ran out earlier, close with the video's last frame or the journey bar screenshot.

### Timing summary

| Beat | Time | Login | Step |
|---|---|---|---|
| 0 Opening | 0:00–0:15 | `swathi` | — |
| 1 Arrival | 0:15–0:30 | `swathi` | 1 |
| 2 Admission note | 0:30–1:00 | `dr.rao` | 2 |
| 3 Pre-auth | 1:00–1:25 | `swathi` | 3 |
| 4 Nurse sweep | 1:25–1:50 | `sister.lakshmi` | 4 |
| 5 Discharge | 1:50–2:20 | `dr.rao` | 5 |
| 6 Claim | 2:20–2:45 | `swathi` | 5–6 |
| 7 Close | 2:45–3:00 | `swathi` | — |

### Seeded fallback map (after a reset)

| If you need to show… | Open |
|---|---|
| Step 2, admission note due | Lakshmi Devi |
| Step 3, 2-hour payer query | Syed Imran |
| Step 4, nurse SpO2 alert | Venkat Rao |
| Step 5, discharge | Ramesh Kumar (private, Star Health) or Kavitha Reddy |
| Step 6, claim by day 15 / review | Padma Kumari / Mohammed Rafi |
| Private TPA, same six steps | Anjali Sharma (HDFC ERGO) |

### If everything fails

Play `docs/claimvoice_walkthrough.mp4` and narrate the same seven beats. The screenshots `docs/screenshots/j00`–`j25` cover the same story if video playback fails too.

---

## 2. Sixty-second version

> "ClaimVoice is one workflow for a hospital claim. Watch one patient, Suresh Babu, Bed 2.
>
> **(0:00–0:08, desk `swathi`)** The desk's home is *Waiting on me*. I open Suresh and verify his card. The journey bar flips to *Doctor's turn*.
>
> **(0:08–0:22, doctor `dr.rao`)** The doctor dictates at the bedside: *'33 year old male, pain right lower abdomen 2 days with vomiting and fever. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy, stay 3 days.'* Rules match the PM-JAY package and list what the payer needs. He signs with his PIN. Handed to the desk.
>
> **(0:22–0:32, desk)** The desk confirms the package and sends pre-auth inside the 48-hour clock. The payer reply is simulated and labelled.
>
> **(0:32–0:44, nurse `sister.lakshmi`)** The nurse dictates a sweep: *'Bed 2 Suresh Babu, temp 101.4, pulse 104, no wait 102, BP 118/76, SpO2 97; inj ceftriaxone 1 gram IV given, patient comfortable.'* It builds the TPR and drug charts, and the fever alerts the doctor.
>
> **(0:44–0:55, doctor, then desk)** The doctor signs the discharge summary; the desk builds the pack, which now includes the nurse's charts, and submits the claim before day 15.
>
> **(0:55–1:00)** Six steps, three people, every screen says whose turn it is. 34 of 44 core steps run on voice."

Preparation for the 60-second cut: to fit the time, have the desk's pre-auth documents **already uploaded** and the doctor's discharge summary **already drafted** in a warm-up run, or show beats 3 and 6 on the seeded patients (Syed Imran, Padma Kumari). Practise the login switches; they cost the most time.

---

## 3. Mentor drives it themselves (live reliability, 20%)

Give the mentor the laptop with the app open at the login page, and `MENTOR_GUIDE.md`. Say: "Please try anything, including breaking it." Then offer these, in any order:

1. **Start clean:** log in as `admin` → **Reset demo** (under a second).
2. **One patient, six steps:** follow *Try it yourself* (top right) or the numbered walk in `MENTOR_GUIDE.md`, with Suresh Babu. Logins `swathi`, `dr.rao`, `sister.lakshmi`; password `demo123`; PIN `1234`.
3. **Speak off-script:** dictate with mistakes, self-corrections ("pulse 88, no wait, 118", "bed 4, sorry I mean bed 7"), Hinglish or Telugu-English. The draft uses the corrected value and shows **Doctor said: …**.
4. **Commands:** "what's waiting on me", "next task", "open bed 4", "Ramesh ka case dikhao", "reply to query for Syed Imran: …", "approve and sign bed 12" (asks for the PIN).
5. **Break it:** empty boxes, gibberish, two patients in one breath, a long ramble, double-click every button, run without internet or with `--no-ai`. Each step answers with a plain sentence and a manual way through; nothing half-saves.
6. **Nurse limits:** as `sister.lakshmi`, try to sign or send to the payer; the app refuses in plain words.
7. **Rounds with several patients:** `dr.rao` → *Start rounds* → *Use sample* → **Split**; a part it is unsure about stays unassigned until someone picks the patient.
8. **Evidence:** the **Evals** page (rules vs AI vs hybrid), *What's simulated*, `docs/ROBUSTNESS.md`.

What to say about reliability, if asked: fuzzing every endpoint found 482 problems in 2,401 requests before the fixes and 0 in 2,568 after; double-click duplicates went from 2 to 0; messy dictations 66/66 dev and 16/16 held-out; 108 tests. A slow or failed AI call gives up after 6 s and the rules answer; the chip shows the AI status.

If the mentor finds a bug: note it, say what you think caused it, and don't patch live unless asked.

---

## 4. Round 2 pitch talk track (12-slide deck)

Deck: `/workspace/slides/claimvoice-finale-nxwXuX/claimvoice-v2.pptx`. Target **about 3 min 30 s** (roughly 15–20 s per slide). Lines below follow the slide text and its speaker notes. Slide 12's ask is still marked *pending user confirmation* in the deck notes; confirm it before presenting.

| # | Slide | Say | ~Time |
|---|---|---|---|
| 1 | Title · ClaimVoice | "Hi, I'm Prathyusha, solo builder and AI product manager. ClaimVoice is a voice-to-claim co-pilot for Indian hospitals: the doctor, nurse and desk speak, and the claim file builds itself. It uses Wispr Flow for dictation." | 0:15 |
| 2 | The problem | "Claims leak between the ward and the desk: the doctor says the clinical story out loud, and the desk re-types it into the portal, under hard clocks. Pre-auth must start within 48 hours of registration, a pre-auth query must be answered in 2 hours, and the claim is due by day 15." | 0:20 |
| 3 | One patient. Three people. One flow. | "Every case follows the same six steps, from arrival to claim, shared by desk, doctor and nurse. Every case has a journey bar showing whose turn it is, and each role's home is *Waiting on me*." | 0:20 |
| 4 | 77% of core steps run on voice | "Wards already work by speaking. 34 of 44 core steps, 77%, can be done by voice: the doctor on rounds in English, Hinglish or Telugu, the nurse charting vitals and medicines, the desk dictating query replies." | 0:15 |
| 5 | Product · Rounds | "The doctor speaks the whole round once. ClaimVoice splits it by patient, matches bed and name with a confidence flag, and drafts each note for the desk. A part it is unsure about stays unassigned until someone picks the patient." | 0:18 |
| 6 | Product · Billing desk | "The desk works from one queue with every deadline running. A payer query is answered by dictation: *Structure & check* tidies the words and flags gaps, and nothing is saved until the desk confirms." | 0:15 |
| 7 | How it works · Rules first. AI where it helps. | "Rules parse every dictation first and own the payer checklist; Gemini only fills gaps, such as Telugu and Hindi. If the AI is slow or down, the rules take over after 6 seconds. A 70-item audit found 49 working, 11 simulated and labelled, 0 missing." | 0:20 |
| 8 | Evals · held-out first | "Hybrid is never worse than rules on our evals. On Telugu and Hindi notes, field extraction goes from 54.8% with rules to 97.6% with hybrid. These are synthetic and team-written sets, easier than real ward speech, and there is no hospital pilot yet." | 0:20 |
| 9 | Market | "We start where the volume is: 37,413 PM-JAY empanelled hospitals, beginning with Andhra Pradesh, Telangana and Karnataka. Insurers disallowed ₹18,521 crore under policy terms in FY 2024-25." | 0:15 |
| 10 | Competition & moat | "Claims startups start from documents; ambient scribes stop at clinical notes. We start at the bedside and carry the payer checklist and claim workflow. The moat is payer rules per state, code-mixed speech data, and a habit in the doctor and desk routine. Wispr Flow is our partner." | 0:20 |
| 11 | Risks | "Hallucination: rules own the checklist and a person confirms before anything is sent. Wrong patient: unsure rounds parts stay unassigned. Privacy: under DPDP the hospital is the data fiduciary. TMS and NHCX are simulated today and labelled. Adoption: one dictation on rounds, in the doctor's own language." | 0:20 |
| 12 | Roadmap & ask | "PM-JAY hospitals first, then private TPAs with their 1-hour and 3-hour cashless clocks, then live NHCX claims. My ask: intros to 3 PM-JAY hospitals for a pilot, 2 weeks on 30 to 50 claims, measuring time to approval and query rate before and after." | 0:15 |
| | **Total** | | **≈ 3:33** |

Shorten to 3 minutes by cutting slides 5 and 6 to one line each.
