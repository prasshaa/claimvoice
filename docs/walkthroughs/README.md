# ClaimVoice walkthroughs: one video per person

Silent videos with big captions (about 1–2 minutes each, 1280×800, MP4). They follow **one patient, Suresh Babu (Ward A / Bed 2, PM-JAY)**, from a freshly reset demo ward with the AI off (`./start.sh --reset --no-ai`), so you can repeat every step yourself. Everything the payer or TMS "answers" is **simulated** and labelled `SIM-…` on screen.

| # | Video | Who | Login (password `demo123`) | Covers |
|---|---|---|---|---|
| 1 | `01_desk_admission.mp4` | Insurance desk (Arogya Mitra) | `swathi` | login page, "Waiting on me", the queue, opening the case, eligibility, the journey bar, pre-auth form and PDF packet, documents, send pre-auth |
| 2 | `02_doctor.mp4` | Doctor | `dr.rao` (sign-off PIN `1234`) | home, a ward question in the command bar, admission note dictation, live payer checklist, package suggestion, missing items, sign-off with PIN, rounds for several patients |
| 3 | `03_nurse.mp4` | Ward nurse | `sister.lakshmi` | home, bedside sweep dictation, preview and confirm, abnormal-value alert to the doctor, TPR / drug / nursing charts, what a nurse cannot do |
| 4 | `04_desk_discharge_claim.mp4` | Insurance desk | `swathi` | discharge summary, claim packet, deadlines, a payer-query reply, filing the claim |
| 5 | `05_admin.mp4` (short) | Admin | `admin` | admit / import, reset demo, evals, "what's simulated" |

Videos 2–4 start from the point the story has reached (the earlier steps are fast-forwarded off camera), so each one makes sense on its own.


## The videos (no voiceover, captions only)

| File | Who | Length | Size |
|---|---|---|---|
| `01_desk_admission.mp4` | Desk (swathi) | 1:56 | 2.6 MB |
| `02_doctor.mp4` | Doctor (dr.rao) | 1:54 | 1.8 MB |
| `03_nurse.mp4` | Nurse (sister.lakshmi) | 1:29 | 1.2 MB |
| `04_desk_discharge_claim.mp4` | Desk again | 1:18 | 1.7 MB |
| `05_admin.mp4` (optional) | Admin | 0:39 | 0.6 MB |


## 00 · Full workflow script (rehearsal)

`00_full_workflow_script.md` is a presenter script with timestamps for one video in workflow order (problem story, three sourced numbers, Suresh Babu's journey Desk → Doctor → Desk → Nurse → Doctor → Desk, other ways in, what's simulated). The screen part can be re-recorded with `archive/scripts/walkthrough_voiced.py` (AI off, fresh reset). The narrated video itself is a local rehearsal aid and is not part of this repository.

## Who logs in for what

| Role | Login | Their job in one line | Cannot do |
|---|---|---|---|
| Desk (Arogya Mitra) | `swathi` | Registers and verifies the patient, sends pre-auth, answers payer queries, builds and files the claim | Sign clinical notes |
| Doctor | `dr.rao` (also `dr.srinivas`, `dr.prasad`) | Dictates the admission note, rounds and discharge summary; signs with name, registration number and PIN | Send to the payer (the desk does) |
| Ward nurse | `sister.lakshmi` | Charts vitals and medicines by dictation | Sign off, send to the payer, change a claim |
| Admin | `admin` | Admits or imports patients, resets the demo, shows evals | Not part of the clinical workflow |

Every screen starts with a green line, **ⓘ what this screen is for and who uses it**.

## The pieces you will see on every case

- **Journey bar**: six steps: 1 Arrival & registration (desk) · 2 Admission note (doctor) · 3 Pre-auth (desk) · 4 Treatment & rounds (doctor + nurse) · 5 Discharge (doctor, then desk) · 6 Claim & settlement (desk). The ring is the current step; below it: whose turn it is, what to do next, the deadline timer, and a **Go** button that jumps there.
- **Waiting on me**: each person's to-do list across all patients, nearest deadline first, with the reason. Say "next task" to jump to the top one.
- **Hand-offs**: a note appears when a case moves to another person ("Pre-auth pack ready, sent to desk").
- **Command bar** (top of every screen, `Ctrl+K`): short spoken or typed commands. Opens patients, lists your tasks, starts rounds, and answers ward questions (below). Anything that changes a claim asks first; signing asks for the PIN.
- **Wispr Flow** is the dictation tool: it *types* what you say into any box. ClaimVoice never records audio. In the videos the text is pasted as if Wispr Flow had typed it.
- **Structure & check** (🎙 button under desk free-text boxes, such as "Note for the next action"): tidies words that were already typed, pulls out key facts and flags what is missing, then asks *Use this / Keep my words / Cancel*. It is not a recorder. Doctors see the **live checklist** under the admission note instead (ticks off what the payer needs said).

### Ward questions in the command bar (read-only, answered from the saved cases only)

| You say | Answers |
|---|---|
| "how many patients are under me" · "mere kitne patient hain" · "kitne patients hain" | doctor: own patients; nurse: the ward; desk: the queue, with tappable names |
| "any fever" · "any alerts" · "koi alert hai" · "kisi ko bukhar hai kya" · "any abnormal vitals" | patients with an open nurse alert (alert only, no advice) |
| "which claims are due today" · "deadlines" · "what's overdue" | claims or deadlines due within 24 hours, else the nearest ones |
| "how many claims are pending" · "kitne claims pending hain" | claims still to submit or with the payer |
| "who's waiting on me" · "what's pending today" · "next task" | your task list |

If it does not understand, it says what it can do and shows three or four example chips to tap.

## Video 1 · Desk: from arrival to pre-auth (`swathi`)

1. Login page: pick the person. Desk = `swathi`.
2. **Home = Waiting on me** plus the **queue table**: one row per patient with journey dots, package, documents done, checks, deadline, next step.
3. Open **Suresh Babu** (registered 41 h ago; pre-auth must start within 48 h).
4. **Journey bar** (step 1, desk's turn) and the **tabs**.
5. **Overview → eligibility**: confirm the PM-JAY card is valid (the Aadhaar/BIS check is simulated). The case is handed to the doctor.
6. (Doctor's admission note happens in video 2.) Back on **Waiting on me**: "Pre-auth pack ready".
7. **Pre-auth tab**: the TMS-layout form filled from the doctor's words, missing items flagged, **Download PDF** (what the desk copies into TMS and uploads; TMS is simulated), the suggested package and what the payer needs said, **Confirm package**.
8. **Documents tab**: red = missing, green = uploaded; upload each one.
9. **Mark ready to send** (enabled only when nothing is missing), choose the simulated payer reply, **Send to TMS**. Journey moves to step 4.
10. **Hand-offs tab**: who passed the case to whom, and the PDF packets.

## Video 2 · Doctor (`dr.rao`)

1. Home: **Waiting on me**, then the patient cards with the one thing needed from you.
2. Command bar: "how many patients are under me" → answer card with tappable patient names.
3. Open Suresh Babu → journey bar (doctor's turn, 48 h timer).
4. **Admission note**: dictate (pasted as if typed by Wispr Flow). The **live checklist** ticks off what the PM-JAY payer needs said.
5. **Save admission note**: package suggested (SG017B), items covered, items **still missing** (fill a gap by voice).
6. **Sign-off**: name, registration number `TSMC/2011/04471`, PIN `1234`. The desk is notified.
7. **Rounds**: dictate several patients at once → **Split by patient** → per-patient parts with bed/name confidence; unsure parts stay *Unassigned* → **Save all** (undo available).

## Video 3 · Nurse (`sister.lakshmi`)

1. Home: **Waiting on me** (vitals and medicines due, charts missing) and **My ward** (last vitals, what is due, chart status, alerts).
2. **Bedside sweep**: dictate `Bed 2 Suresh Babu, temp 101.4, pulse 104, no wait 102, BP 118/76, SpO2 97; inj ceftriaxone 1 gram IV given, patient comfortable. Bed 4 Ramesh, pulse 84, sugar 142, took diet well.`
3. **Split by bed and read**: one card per bed, matched to the patient; "no wait 102" corrected the pulse; abnormal values are flagged for the doctor (**alert only, no clinical advice**); medicines have drug, dose, route and given/held/refused. Nothing is saved yet.
4. **Save to the chart**: stored; the doctor gets an alert.
5. **Patient charts**: TPR chart, drug chart and nursing notes. These are PM-JAY claim documents.
6. What a nurse cannot do: the command bar refuses to send or sign ("Nurses can chart vitals and medicines, but can't send anything to the payer or sign off").

## Video 4 · Desk: discharge to claim (`swathi`)

1. **Waiting on me** shows the doctor's discharge hand-off.
2. **Discharge & claim tab**: the summary the doctor signed (NHA format). Upload the discharge pack, **Update discharge in TMS** (simulated).
3. Bill number, date, amount → **Save bill details**. The **claim documents** list includes the nurse's TPR chart, drug chart and nursing notes.
4. **Deadlines**: claim due by day 15 (hard stop day 45); the timer chip shows time left.
5. **Hand-offs tab**: the claim packet PDF.
6. **Payer query reply** (Syed Imran): pre-auth queries must be answered within 2 h, at most 2.
7. **Submit claim** with a simulated payer reply. The journey bar shows step 6.

## Video 5 · Admin (`admin`)

Admit / import patients (one by hand, or paste a CSV from the hospital system), **Reset demo**, **Evals** (measured accuracy on synthetic test dictations), **What's simulated** (honest list of what is real and what is a stand-in).

## Recreate or re-record

```bash
./start.sh --reset --no-ai --no-browser           # fresh ward, rules only
CHROME=/usr/bin/google-chrome python scripts/walkthrough_videos.py http://localhost:3000 docs/walkthroughs desk doctor nurse desk2 admin
```
