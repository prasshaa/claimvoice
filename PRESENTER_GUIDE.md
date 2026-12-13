# ClaimVoice · PRESENTER GUIDE (finale, Sun 13 Dec 2026)

Read it top to bottom once, then follow it blindly. Every step has three parts:
**SAY** = the exact words · **DO** = the exact click or key (button names are exactly as the app shows them; checked live on 13 Dec, rules-only) · **TYPE** = the exact text to dictate with Wispr Flow (or paste).

Deck: `claimvoice-final.pptx` (15 slides). The words in section B are the deck's speaker notes, word for word.
Patient for everything: **Suresh Babu, Ward A / Bed 2, PM-JAY**. Logins, all password `demo123`: `swathi` (desk), `dr.rao` (doctor), `sister.lakshmi` (nurse), `admin`. Doctor sign-off: registration no. `TSMC/2011/04471`, PIN `1234`.
Say once, out loud, in each round: **"The payer and portal replies are simulated, and labelled."**

---

## 0. Setup checklist (10 minutes before each round)

1. **Terminal:**
   ```
   cd ~/claimvoice-app && git pull && ./start.sh --reset --no-ai --no-browser
   ```
   Open http://localhost:3000. Top-right chip must say **AI off · rules only**. That is the safe state; keep it. No wifi is needed except for Wispr Flow.
2. **Three windows (do not log in and out on stage):**
   - Window 1, Chrome: click **Swathi (Arogya Mitra)** (desk).
   - Window 2, Chrome **incognito**: click **Dr. Ananya Rao** (doctor).
   - Window 3, a second browser (Safari/Edge): click **Sister Lakshmi (Ward nurse)** (nurse).
   Switch with Cmd+Tab / Alt+Tab. (Two normal Chrome windows share one login; that is why window 2 is incognito.)
3. **Before you walk on, as the desk (window 1): verify Suresh.** Press **Ctrl/⌘+K**, type `open bed 2`, Enter. On *Overview* click **Verify**. Toast: "Beneficiary verified"; the bar flips to **Doctor's turn**. (Round 2 starts at the doctor's turn; Round 1 does this live.)
4. `demo.png` (any image) on the Desktop. Keep `lines.txt` (the TYPE blocks below) on the laptop for the typing backup.
5. Wispr Flow: click the doctor box, say one sentence, check the words appear. Turn on Do Not Disturb, plug in the charger, phone hotspot ready.
6. **Browser zoom 110–125%.**
7. **Reset between runs:** window with `admin` login (or log in as admin) → **Admit / import** → **Reset demo** → OK on the pop-up. Toast "Demo reset". Or restart the terminal command. Then repeat step 3. If anything looks odd: reset + hard refresh (Ctrl/⌘+Shift+R).

---

## A. ROUND 1 · mentor slot (4 min: about 2:30 live demo + Q&A)

Start with window 1 on the desk home, *Waiting on me* showing (Suresh not yet verified).

### A.0 The lines you will dictate (also in `lines.txt`)

**DOCTOR, admission note (English: safest for medical terms)**
```
Suresh Babu, 33 year old male, pain in the right lower abdomen for 2 days with vomiting and fever. BP 120/80, pulse 92, temperature 100.4. USG abdomen shows an inflamed appendix 9 mm with a faecolith. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy tomorrow, stay 3 days, general ward.
```
**NURSE, bedside sweep, Telugu-English (primary)**
```
Bed 2 Suresh Babu ki jwaram 101.4, pulse 104, kaadu 102, BP 118/76, SpO2 97. Injection ceftriaxone 1 gram IV ichanu, patient baagunnaru. Bed 4 Ramesh pulse 84, sugar 142, bhojanam baaga tinnaru.
```
**NURSE, Hinglish (optional extra, phase 2)**
```
Bed 2 Suresh Babu ka bukhar 101.4, nabz 104, nahi 102, BP 118/76, SpO2 97. Injection ceftriaxone 1 gram IV diya, mareez theek hai. Bed 4 Ramesh ka nabz 84, sugar 142, khana achhe se khaya.
```
**DOCTOR, gap fill** (pick "WBC count" in the list)
```
WBC 14500
```
**DOCTOR, ward questions (command bar)**
```
evariki jwaram undi
```
```
naa kinda entha mandi patients unnaru
```

### A.1 Timed script (2:30)

**Step 1 · 0:00–0:10 · Window 1 (desk)**
- SAY: "PM-JAY is India's free government health insurance; hospitals treat first and get paid only if the paperwork holds up. Doctors and nurses speak; the insurance desk retypes it, against PM-JAY deadlines: pre-auth within 48 hours, payer queries answered in 2 hours. In PM-JAY, 60% of rejected pre-auths in one audited state were avoidable. ClaimVoice fixes that at the bedside. This is one patient, Suresh Babu, Bed 2."
- DO: nothing; desk home with the **Waiting on me · desk** list is on screen.

**Step 2 · 0:10–0:20 · Window 1 (desk)**
- DO: press **Ctrl/⌘+K**, type `open bed 2`, press Enter. The case opens on **Overview**. Click **Verify**. Toast **Beneficiary verified**; the bar shows **Doctor's turn**.
- TYPE: `open bed 2`
- SAY: "The desk verifies the beneficiary card. See the bar: six steps, and now it is the doctor's turn. Nobody has to phone anyone. The registry and payer replies are simulated, and labelled."

**Step 3 · 0:20–0:25 · Window 2 (doctor)**
- DO: Cmd+Tab to window 2. Under **Waiting on me** click **Suresh Babu** (Dictate the admission note). (If it is not on top, press Ctrl/⌘+K, type `open bed 2`, Enter.) The page shows the box **Speak the admission note**.
- SAY: "The doctor's home lists only what a doctor must do, nearest deadline first."

**Step 4 · 0:25–0:50 · Window 2 (doctor)**
- DO: click the **Speak the admission note** box, dictate the doctor note with Wispr Flow (A.0). The checklist above the box ticks as you speak. Click **Save admission note**. Toast **Saved · desk notified**.
- TYPE/DICTATE: the **DOCTOR, admission note** block.
- SAY: say nothing while dictating. While it saves (about 2 s): "Wispr Flow turns my voice into text; ClaimVoice never records audio. Our rules read the note first; the AI is optional and is off right now."

**Step 5 · 0:50–1:05 · Window 2 (doctor)**
- DO: the card **Admission note saved** shows **Suggested package SG017B · fixed rate · 5 of 7 items covered**. Ticked: Diagnosis, Vitals (BP, pulse, SpO2), USG findings, Treatment plan, Expected days. Not ticked: **History / since when**, **WBC count**. In **Fill a gap by voice** choose **WBC count · e.g. "WBC 14500"**, click the box **Say just this item**, dictate `WBC 14500`, click **Add**. It now says **6 of 7 items covered**.
- SAY: "The package comes from the diagnosis, with its fixed rate, 20,000 rupees. The two unticked chips are what the payer would query. I say just that item, and it's covered, before sending instead of after a query."

**Step 6 · 1:05–1:17 · Window 2 (doctor)**
- DO: in **Sign off the pre-auth request** **Full name** is already filled (Dr. Ananya Rao); type **Registration no.** `TSMC/2011/04471`, **PIN** `1234`, click **Sign off**. Toast **Signed off · desk notified**.
- SAY: "The doctor signs; the pre-auth goes to the desk."

**Step 7 · 1:17–1:45 · Window 1 (desk)**
- DO: Cmd+Tab to window 1. **Waiting on me** now shows "Upload Photo of the patient on the hospital bed" for Suresh. Open Suresh (Ctrl/⌘+K, `open bed 2`). Click tab **Documents**. Two items need files: **Photo of the patient on the hospital bed** (red, button **Add photo**) and **USG abdomen report** ("Said, not uploaded", button **Upload**). Choose `demo.png` for each. The card reaches 5/5. Click tab **Pre-auth** → **Confirm package** (toast **Package confirmed**) → **Mark ready to send** (toast **Marked ready**) → **Download PDF** (the TMS-layout form opens).
- SAY: "The desk sees exactly which documents are missing and uploads them. The pack is ready. This PDF follows the TMS form order, so the desk can copy it across; the real TMS is not connected, that part is simulated. Core task done: from voice to a pre-auth pack, with the payer checklist, in about a minute and a half."

**Step 8 · 1:45–2:22 · Window 3 (nurse), then window 2 (doctor). THE STRONGEST FEATURE.**
- DO (nurse): Cmd+Tab to window 3. Click nav **Bedside sweep**. Click the box under **Dictate the sweep**, dictate the Telugu-English line (A.0). Click **Split by bed and read**. Point at two lines: **You said: "kaadu 102" → used 102 (not 104)** and the red **Abnormal, the doctor will be alerted: Temperature 101.4 °F is high; Pulse 102 is high**. Click **Save to the chart (2 beds)**. Toast **Saved to 2 charts · 1 alert sent to the doctor**.
- DO (doctor): Cmd+Tab to window 2. Press **Ctrl/⌘+K**, type `evariki jwaram undi`, Enter. Card: **2 patient(s) with a fever alert under you** (Venkat Rao, Suresh Babu). Click **Close**. Press Ctrl/⌘+K, type `naa kinda entha mandi patients unnaru`, Enter. Card: **4 patient(s) in the ward under you, and 1 discharged with claims in progress**. Tap **Suresh Babu**'s name.
- SAY: "Now the ward nurse, in Telugu-English: two beds in one sentence, with a self-correction. She sees a preview; nothing is saved until she confirms. The high temperature raises an alert for the doctor: an alert only, we give no clinical advice. Back to the doctor: I ask the ward in plain words, in Telugu-English. Our first hospitals are in AP, Telangana and Karnataka, so the ward speaks Telugu-English; it works in Hinglish too for phase 2. The answer is counted from saved data, never invented. Three roles, one workflow."

**Step 9 · 2:22–2:30 · Window 2 (doctor)**
- DO: stay on the answer.
- SAY: "Everything you saw also works typed, with no AI and no internet. We want three PM-JAY hospitals for a two-week pilot."

### A.2 If you run late, cut in this order
1) the two uploads (say "the desk uploads these, I'll skip ahead", go straight to **Pre-auth** → **Download PDF**), 2) the **WBC 14500** gap fill, 3) the second ward question, 4) the Verify step (do it before the slot). **Never cut the doctor dictation or the nurse sweep.**

### A.3 If it breaks (60-second backup)
SAY: "Wispr Flow is our dictation layer; if it drops, any dictation tool or the keyboard works, because ClaimVoice just reads the text box. Same words, typed."
1. Window 2: paste the doctor note from `lines.txt` → **Save admission note** → sign off.
2. Window 1: open Suresh → **Pre-auth** → **Download PDF**.
3. Window 3: paste the nurse line → **Split by bed and read** → **Save to the chart (2 beds)**.
4. Window 2: Ctrl/⌘+K, `evariki jwaram undi`.
If the whole laptop fails: play `docs/walkthroughs/04_desk_discharge_claim.mp4` and say "this is a recording". If the page looks stuck: Ctrl/⌘+Shift+R; if still wrong: admin → **Reset demo**.

### A.4 If the mentor asks for more or wants to drive
- Mentor drives: say "Please, it works on any text; typing is fine." Let them type any dictation into the doctor box. Typo or Hinglish both work.
- Messy note (doctor box on a fresh case): `Suresh Babu, pet dard aur bukhar, uh, since 3 days, USG mein appendix soojan, diagnosis acute appendicitis, plan lap appendicectomy, stay 3 days, no wait 4 days` → SG017B, stay becomes 4 days.
- Break it: empty box, one word, command `chart bed 99`, nurse command "send pre-auth for bed 2": each answers in plain words.
- If asked "what if Gemini is down": "This is that mode."

### A.5 Round 1 Q&A (about 1:30) → use section C.

---

## B. ROUND 2 · stage (6:00 = about 4:30 talk + live demo, then about 1:30 Q&A)

Before you walk on: reset the demo (setup step 7), verify Suresh as the desk (setup step 3), windows 1–3 as in setup, projector on window 2 (doctor) at "Doctor's turn". Use slides in order. **Say the SAY lines exactly.** Slide clicker or keyboard: next slide after each block.

| Time | Slide | Length |
|---|---|---|
| 0:00 | 1 | 8 s |
| 0:08 | 2 (quick context) | 20 s |
| 0:28 | 3 | 10 s |
| 0:38 | 4 | 10 s |
| 0:48 | 5 | 15 s |
| 1:03 | 6 | 18 s |
| 1:21 | 7 | 12 s |
| 1:33 | 8 | 7 s |
| 1:40 | 9 | 10 s |
| 1:50 | 10 | 12 s |
| 2:02 | 11 | 6 s |
| **2:08–3:38** | **12 LIVE DEMO** | **90 s** |
| 3:38 | 13 | 12 s |
| 3:50 | 14 | 5 s |
| 3:55–4:30 | 15 | 35 s, briskly |
| 4:30–6:00 | Q&A | about 1:30 |

**Slide 1 · INDIA RUNS ON VOICE · ClaimVoice** (0:00–0:08)
- SAY: "I'm Prathyusha. ClaimVoice: the doctor speaks once, and the PM-JAY claim builds itself."

**Slide 2 · Quick context: how PM-JAY works** (0:08–0:28)
- SAY: "Quick context. Ayushman Bharat PM-JAY is India's government health insurance. It covers poor families up to ₹5 lakh a year for hospital care, free and cashless, at more than 37,000 empanelled hospitals, many of them private. The patient pays nothing. The hospital treats first and gets paid later. To get paid, the insurance desk files a pre-auth before treatment and a claim after discharge, with the doctor's notes as proof. If the notes are missing or don't match, the payer queries, cuts or rejects. So the money depends on documentation. That's where our three users come in."
- DO: next slide.

**Slide 3 · The user** (0:28–0:38)
- SAY: "Our users are three people in a 20-to-150-bed private PM-JAY hospital: the doctor, the ward nurse and the insurance desk. The desk re-types their notes against PM-JAY deadlines: pre-auth within 48 hours, payer queries answered in 2 hours, the claim by day 15."

**Slide 4 · What it costs** (0:38–0:48)
- SAY: "It costs real money: 18,521 crore rupees cut from claims in a year, and in Bihar 72% of paid PM-JAY claims were paid late. Our 50-bed value is a hypothesis the pilot tests."
- Say "cut from claims", never "lost to paperwork".

**Slide 5 · Evidence from real users** (0:48–1:03)
- SAY: "A doctor at Manipal in Bengaluru told me about 5 minutes of a 20-minute visit go on typing notes, with no autofill. In the press: doctors forced to do insurance work, TPAs waiting on the treating doctor, and Telangana payments due in 40 days taking 350 to 400."
- Do not name the doctor unless he agreed.

**Slide 6 · Market** (1:03–1:21)
- SAY: "We start with 7,478 PM-JAY hospitals in AP, Telangana and Karnataka. The south holds 17% of the cards but 53% of the patients; Karnataka has the most admissions of any state; Aarogyasri has run since 2007. I'm a Telugu speaker in Bengaluru, so I run the pilots myself. The Hindi belt is phase 2."

**Slide 7 · Competitors** (1:21–1:33)
- SAY: "Claims AI like CareNav, Anitum and LeapHealth start from documents already written. Scribes like Augnito and EkaScribe stop at the note. Nobody captures the PM-JAY claim by voice at the bedside."
- If asked: CareNav is the closest; it also nudges doctors (via WhatsApp). Ours: doctor, nurse and desk captured by voice in one flow, with the PM-JAY checklist enforced by rules.

**Slide 8 · Why switch, why voice, moat** (1:33–1:40)
- SAY: "Doctors already talk the case. We turn that talk into the claim, with PM-JAY rules that are hard to copy."

**Slide 9 · Adoption** (1:40–1:50)
- SAY: "Adoption, with the arithmetic on screen: if 1 to 3% of 7,478 hospitals pay within three years, that's 75 to 224. The rate is a hypothesis; the free pilot tests it."

**Slide 10 · How it works** (1:50–2:02)
- SAY: "Not a chatbot. Wispr Flow dictation goes into our rules engine, and the checklist always comes from rules. Gemini only helps with wording. The portal hand-offs are simulated today, and labelled."

**Slide 11 · Voice, end to end** (2:02–2:08)
- SAY: "34 of 44 core steps already run on voice, in English, Telugu-English and Hinglish. Let me show you."
- DO: switch to the app window (window 2, doctor) now.

**Slide 12 · LIVE DEMO (90 s, not a video)** (2:08–3:38) · start on window 2 at "Doctor's turn". **Use the Telugu-English line below** (it is the tested one).

**Step 12.1 · 0:00–0:08 · Window 2 (doctor)**
- DO: **Waiting on me** → click **Suresh Babu** (Dictate the admission note). (Fallback: Ctrl/⌘+K, `open bed 2`.)
- SAY: "Suresh Babu is registered and his card verified. It's the doctor's turn."

**Step 12.2 · 0:08–0:35 · Window 2**
- DO: click the box **Speak the admission note**, dictate the doctor note (A.0), click **Save admission note**. Chips show **5 of 7 items covered**.
- SAY: (silent while dictating) "Rules read it first; the AI is off. Package SG017B and its rate come from the diagnosis; these chips are what the payer will ask for."

**Step 12.3 · 0:35–0:45 · Window 2**
- DO: **Sign off the pre-auth request**: Full name is pre-filled; type Registration no. `TSMC/2011/04471`, PIN `1234`, click **Sign off**.
- SAY: "Signed. It goes to the desk."

**Step 12.4 · 0:45–1:00 · Window 1 (desk)**
- DO: Cmd+Tab. **Waiting on me** → Suresh (or `open bed 2`) → tab **Pre-auth** → **Download PDF**.
- SAY: "The desk gets the checklist and a TMS-order packet to copy across. The TMS side is simulated."

**Step 12.5 · 1:00–1:20 · Window 3 (nurse)**
- DO: **Bedside sweep** → click the box → dictate the Telugu-English nurse line (A.0) → **Split by bed and read** → **Save to the chart (2 beds)**.
- SAY: "The nurse, in Telugu-English, two beds, one sentence. The fever raises an alert for the doctor."

**Step 12.6 · 1:20–1:30 · Window 2 (doctor)**
- DO: Ctrl/⌘+K, type `evariki jwaram undi`, Enter; tap **Suresh Babu**.
- SAY: "The doctor asks the ward in Telugu-English. The answer is counted from saved data, never invented."

**If Wispr or wifi fails:** say "ClaimVoice just reads the text box", paste from `lines.txt`. Never play a video.
Then advance to slide 13.

**Slide 13 · Risks & fallbacks** (3:38–3:50)
- SAY: "Every risk has a fallback: rules own the checklist, a doctor signs every claim, typing works if Wispr drops, and the hospital owns consent under the DPDP Act."
- If asked: Telugu script input has a known miss; romanised Telugu-English works.

**Slide 14 · What we don't know yet** (3:50–3:55)
- SAY: "What we don't know yet, real ward speech above all, the pilot measures."

**Slide 15 · Roadmap & ask** (3:55–4:30, briskly)
- SAY: "At Arintra, a Y Combinator-backed startup that makes US insurance claims accurate, I was the sole PM for the AI that reads doctors' notes and assigns the procedure codes a claim needs to get paid. I took it to production and raised automation from 88% to 95%. There I learned one thing: if the documentation is right, the claim gets paid; if it isn't, it's denied. ClaimVoice brings that to India's PM-JAY hospitals, by voice, at the bedside. Our ask: pilot hospitals in AP, Telangana and Karnataka, and intros to hospital networks and TPAs. Thank you."
- Then: "Happy to take questions." Q&A → section C.

---

## C. TOUGH QUESTIONS (say 2–3 sentences, then stop)

1. **Did you build it, or is it APIs?** "The engine is ours: the PM-JAY package and checklist rules, the deadlines, the role-aware task list, the nurse and doctor flows, in FastAPI and plain JavaScript. Wispr Flow does dictation and Gemini only assists with wording, and it is off in this demo. The TMS and NHCX hand-offs are simulated and labelled."
2. **What if the voice or AI fails?** "Rules run first, so the checklist never depends on the AI. A Gemini call over 6 seconds or a failure is dropped and the rules answer; after a failure we stay on rules for 45 seconds. If Wispr drops, typing works because ClaimVoice reads the text box. This demo is that mode."
3. **Who is the user?** "The insurance desk (Arogyamitra) and the treating doctor at a 20-to-150-bed private PM-JAY hospital in AP, Telangana or Karnataka, plus the ward nurse. The desk owns the pain, so we start there, then the doctor, then the nurse."
4. **Why south first?** "Five southern states hold 17% of Ayushman cards but 53% of PM-JAY patients, and about 70% of AP scheme patients are treated privately. Karnataka has the most admissions, Aarogyasri began in AP in 2007, and I'm a Telugu speaker in Bengaluru, so I can sit in the ward myself. The Hindi belt is phase 2; Hinglish already works."
5. **Did you talk to real users?** "I interviewed a doctor at Manipal Hospital, Bengaluru: about 5 minutes of a roughly 20-minute visit goes on typing notes that must be grammatically correct, with no keyword help or autofill, and he said scribes help. Published voices from FAIMA, TPAs and Telangana's hospital association back it. I haven't yet sat with an Arogyamitra; that's my first pilot step."
6. **Why you?** "At Arintra, a Y Combinator-backed startup that makes US insurance claims accurate, I was the sole PM for the AI that reads doctors' notes and assigns the procedure codes a claim needs to get paid. I took it to production and raised automation from 88% to 95%. ClaimVoice brings that to PM-JAY hospitals, by voice, at the bedside."
7. **Who are your competitors?** "CareNav is the closest; it also nudges doctors, via WhatsApp. Anitum and LeapHealth start from documents already written; Augnito and EkaScribe stop at the note. We capture doctor, nurse and desk by voice in one flow, with the PM-JAY checklist enforced by rules. The real incumbent is the manual desk with phone calls."
8. **How will you get adoption?** "Warm intros in AP, Telangana and Karnataka to 20-to-150-bed private hospitals. A free two-week pilot on 30 to 50 claims, with the desk first. If 1 to 3% of 7,478 hospitals pay within three years that is 75 to 224; that rate is a hypothesis the pilot tests."
9. **How will you price it?** "Hypothesis, not validated: a monthly subscription by beds after a free pilot. I haven't set a price or tested willingness to pay; that is something the pilot measures."
10. **What does the AI cost?** "The AI is optional. Our 265 evaluation calls cost about 22 US cents at list price, roughly 7 paise a call, and rules run free."
11. **Consent and data?** "Under the DPDP Act the hospital is the data fiduciary and we are the processor; the main duties start 13 May 2027. Design: doctor-initiated dictation only, no ambient recording, audit log, consent notices. The demo uses invented patients in a local database; production controls are planned, not built."
12. **What don't you know yet?** "Real ward speech accuracy: our test sets were written by us. Value per hospital: 5.07 lakh or 0.39 lakh a year are both hypotheses. Price, and rejection rates in our three states, which aren't published. The pilot is designed to answer each one."

Two extras if asked: *Wrong package suggested?* "The desk confirms from the top three with reasons, a check warns before sending, every change is in the audit trail, and the doctor signs." *Is Wispr a competitor?* "No, a partner: the dictation layer; any tool that types into a text box works."

---

## D. NUMBERS YOU MAY SAY (nothing else)

| Number | Meaning | Source in a few words |
|---|---|---|
| 18,521 crore (14%) | cut from claims, FY 2024-25 | IRDAI annual report 2024-25 |
| 71% | paid of amount claimed | IRDAI annual report 2024-25 |
| 72% | paid PM-JAY claims paid late (Bihar) | CAG report 4 of 2025 |
| 60% | rejected pre-auths avoidable | CAG report 4 of 2025 (Bihar) |
| 46% | rejected claims were hospital lapses | CAG report 4 of 2025 (Bihar) |
| 73.9% | doctors say clerical work excessive | FAIMA survey, Medical Dialogues, 6 Nov 2025 |
| 53% | claimants rejected or partly paid | LocalCircles, Jan 2025 |
| 5 min of 20 min | visit spent typing notes | my interview, Manipal Hospital |
| 12.69 crore / 1.92 lakh crore | PM-JAY admissions / value | PIB, 30 Jun 2026 |
| 37,413 | PM-JAY hospitals | PIB, 30 Jun 2026 |
| 7,478 = 2,493 + 1,425 + 3,560 | AP + TG + KA hospitals | Rajya Sabha Q2035, 1 Mar 2025 |
| 507 of 1,525 | Telangana private empanelled | Lok Sabha Q314, Feb 2026 |
| 17% cards, 53% patients | five southern states | Indian Express, 9 Mar 2024 |
| about 70% | AP scheme patients treated privately | Indian Express, 9 Mar 2024 |
| 153 lakh | Karnataka PM-JAY admissions | Lok Sabha Q2111 |
| 2007 | Aarogyasri began in AP | public record |
| 1–3% = 75–224 | adoption in 3 years (hypothesis) | our estimate |
| ₹5.07 lakh / ₹0.39 lakh a year | 50-bed hospital value (hypothesis) | our model |
| 137 tests; 49 working, 11 simulated, 1 partial, 9 out of scope, 0 missing (70 items) | what's built | repo, commit run 13 Dec |
| 34 of 44 (77%) | core steps by voice | repo gap audit |
| 66/66 dev, 16/16 held-out | messy dictations | repo evals, rules only |
| 49/49, 21/21 | commands | repo evals, rules only |
| 26/26, 14/14 | nurse dictations | repo evals, rules only |
| 0 problems in 2,568 requests | fuzz | repo, rules only |
| 6 s timeout, 45 s cooldown | AI fallback | repo |
| 265 calls, about ₹0.07 a call | AI eval cost | repo + Gemini list price |
| 69% of hard terms (was 41%), 2.7% English error | Wispr Canto-2 | Wispr Flow, Nov 2025 |
| 88% → 95% | automation at Arintra | my work |
| 13 May 2027 | DPDP main duties | MeitY |

**Do NOT say** "23% of the coding market", "time saved", any price, any user count, "UP has a lower private share", or that the TMS/NHCX/payer sides are real. Telugu **script** input has a known miss; say "romanised Telugu-English works".
