# ClaimVoice · finale-day run sheet (Sun 13 Dec 2026)

Rules in one line: **Round 1** (2:30–4:30 pm) is a 4-minute slot with a mentor who has not seen us: about 2–3 minutes of **live** demo, then Q&A. **Round 2** (top 15, 5:00–6:30 pm) is 6 minutes on stage including Q&A, deck plus a **live** demo (a recorded video does not count). Jury: problem and market 25%, competitive edge and adoption 25%, technical depth and relevance 25%, risks and challenges 25% ("do you answer straight").

Everything below uses **one patient: Suresh Babu, Ward A / Bed 2, PM-JAY**, on a fresh demo ward. Payer replies are **simulated**; say so out loud once.

- [A. Round 1: 2:30 live script](#a-round-1-demo-script-230)
- [B. Round 2: 6-minute run of show](#b-round-2-six-minute-stage-run)
- [C. Q&A cheat sheet](#c-qa-cheat-sheet)
- [D. Numbers you may say](#d-numbers-you-may-say)

---

## 0. Setup (do this once, before 2:00 pm, and again before 5:00 pm)

1. In the project folder: `./start.sh --reset --no-ai --no-browser`, then open http://localhost:3000. **Run the demo with AI off.** Every line below was tested rules-only; the result is the same every time and needs no wifi. (The chip at the top right says "AI off · rules only". That is fine; it is the safest state.)
2. **Three windows, no logging in and out on stage:**
   - Window 1, Chrome: log in as **`swathi`** (desk). Desktop size.
   - Window 2, Chrome **incognito** (separate login): **`dr.rao`** (doctor).
   - Window 3, another browser (Safari or Edge): **`sister.lakshmi`** (nurse).
   Password for all: `demo123`. Sign-off: registration no. **`TSMC/2011/04471`**, PIN **`1234`**. Switch windows with Cmd+Tab / Alt+Tab. (A cookie is shared inside one browser, so two Chrome windows in the same profile would log each other out; that is why the second one is incognito.)
3. Put **one image** on the Desktop called `demo.png` (any photo or screenshot). The desk uploads it for each missing document.
4. Keep `docs/FINALE_DEMO.md` open on your phone, and a text file `lines.txt` on the laptop with the three lines from section A.1 (for the typing backup).
5. Test Wispr Flow once in the doctor window: click the box, speak, check the words appear. Turn on Do Not Disturb, plug in the charger, keep your phone hotspot ready.
6. Between runs: log in as `admin` → **Admit / import → Reset demo** (under a second), or restart with `--reset`. A reset also clears any half-typed text. Suresh is then back at "registered", waiting for the desk to verify his card.
7. Browser zoom 110–125%, so the back row can read it.

If anything looks off: reset, hard-refresh (Ctrl/Cmd+Shift+R).

---

## A. Round 1 demo script (2:30)

**The idea:** do the core task live (doctor dictates, the pre-auth pack is built with its checklist), then show the **strongest feature**: the nurse's bedside round in Hinglish and the doctor asking the ward a question.

### A.1 The lines (exact)

**Doctor, admission note (Wispr Flow):**
> Suresh Babu, 33 year old male, pain in the right lower abdomen for 2 days with vomiting and fever. BP 120/80, pulse 92, temperature 100.4. USG abdomen shows an inflamed appendix 9 mm with a faecolith. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy tomorrow, stay 3 days, general ward.

**Nurse, bedside sweep, Telugu-English (primary line; Wispr Flow):**
> Bed 2 Suresh Babu ki jwaram 101.4, pulse 104, kaadu 102, BP 118/76, SpO2 97. Injection ceftriaxone 1 gram IV ichanu, patient baagunnaru. Bed 4 Ramesh pulse 84, sugar 142, bhojanam baaga tinnaru.

*(Checked rules-only: Suresh temp 101.4, pulse 102 (the "kaadu 102" correction is understood, like "no wait"), BP 118/76, SpO2 97, ceftriaxone 1 gram IV given, note "Patient baagunnaru"; Ramesh pulse 84, sugar 142, note "Bhojanam baaga tinnaru". Temperature and pulse are flagged high, so the doctor gets an alert. Variants that also work: "kadu 102", "ledu 102", "kaadu kaadu 102", "jvaram", "bagunnaru", "manchiga unnaru", "annam".)*

**Nurse, the same sweep in Hinglish (alternative: "and it also works in Hinglish"):**
> Bed 2 Suresh Babu ka bukhar 101.4, nabz 104, nahi 102, BP 118/76, SpO2 97. Injection ceftriaxone 1 gram IV diya, mareez theek hai. Bed 4 Ramesh ka nabz 84, sugar 142, khana achhe se khaya.

**Doctor, admission note (keep English: safest for Wispr accuracy on medical terms).** Optional flourish, the same note in Telugu-English (checked rules-only: suggests SG017B, 3 days, ₹20,000; only the WBC count is left as a gap):
> Suresh Babu, 33 years male, 2 rojulu nundi kudi vaipu kadupu noppi, vanthulu, jwaram. BP 120/80, pulse 92, temperature 100.4. USG lo appendix inflamed 9 mm faecolith undi. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy repu, 3 rojulu stay, general ward.

**Doctor, ward questions, Telugu-English (typed or dictated into the command bar, Ctrl/⌘+K). Pick two:**
> evariki jwaram undi
> naa kinda entha mandi patients unnaru
> emaina alerts unnaya

*(Checked rules-only, in demo order, after the nurse has saved: "evariki jwaram undi" answers "2 patient(s) with a fever alert under you" (Venkat Rao, seeded, and Suresh Babu); "naa kinda entha mandi patients unnaru" answers 4 patients in the ward under you plus 1 discharged; "emaina alerts unnaya" answers 3 patients with an open alert. Desk: "ee roju claims emaina due unnaya" answers what is due. English and Hinglish questions still work.)*

**Talk track (one line, say it with the nurse step):** "Our first hospitals are in AP, Telangana and Karnataka, so the ward speaks Telugu-English; it works in Hinglish too for phase 2."

**Language note:** the app reads English, Hinglish and Telugu-English in **Roman letters** (as Wispr Flow types them). Telugu **script** has a known miss (a STEMI written in Telugu script was read as a urinary tract infection by the rules); the package was still right and a check warns the desk.

### A.2 Timed script

| Time | Window | Do | Say |
|---|---|---|---|
| **0:00–0:10** | 1 desk | Desk home, *Waiting on me* showing. | "Doctors and nurses speak; the insurance desk retypes it, under hard clocks: pre-auth within 48 hours, payer queries in 2. In PM-JAY, 60% of rejected pre-auths in one audited state were avoidable. ClaimVoice fixes that at the bedside. This is one patient, Suresh Babu, Bed 2." |
| **0:10–0:20** | 1 desk | In the command bar type or say **`open bed 2`**. *Overview* → **Verify** the card. The journey bar flips to **Doctor's turn**. | "The desk verifies the beneficiary card. See the bar: six steps, and now it is the doctor's turn. Nobody has to phone anyone. (The registry and payer replies are simulated, and labelled.)" |
| **0:20–0:25** | 2 doctor | Cmd+Tab. *Waiting on me* → open Suresh → the *Speak the admission note* box. | "The doctor's home lists only what a doctor must do, nearest deadline first." |
| **0:25–0:50** | 2 doctor | Click the box. **Dictate the admission note with Wispr Flow** (A.1). The checklist above the box ticks as you speak. Click **Save admission note**. | Say nothing while dictating. **While it processes (about 2 s):** "Wispr Flow turns my voice into text; ClaimVoice never records audio. Our rules read the note first; the AI is optional and is off right now." |
| **0:50–1:05** | 2 doctor | The page shows **Suggested package SG017B · 5 of 7 items covered**. Two chips are not ticked: **History / since when** and **WBC count**. In *Fill a gap by voice* pick **WBC count**, say **"WBC 14500"**, click **Add**: it becomes **6 of 7**. | "The package comes from the diagnosis, with its fixed rate, ₹20,000. The two unticked chips are what the payer would query. I say just that item, and it's covered, before sending instead of after a query." |
| **1:05–1:17** | 2 doctor | Sign: reg. no. `TSMC/2011/04471`, PIN `1234`, **Sign off**. | "The doctor signs; the pre-auth goes to the desk." |
| **1:17–1:45** | 1 desk | Cmd+Tab. *Waiting on me* has the hand-off. Open Suresh → **Documents** → upload `demo.png` on the three red items (card, bed photo, USG report) → **Pre-auth** → **Confirm package** → **Mark ready to send** → **Download PDF** (the pre-auth form in TMS layout opens). | "The desk sees exactly which documents are missing and uploads them. The pack is ready. This PDF follows the TMS form order, so the desk can copy it across; the real TMS is not connected, that part is simulated. Core task done: from voice to a pre-auth pack, with the payer checklist, in about a minute and a half." |
| **1:45–2:22** | 3 nurse → 2 doctor | **Strongest feature.** Window 3: **Bedside sweep** → click the box → **dictate the Telugu-English line** (A.1; Hinglish also works) → **Split by bed and read**. Point at the line "You said: kaadu 102 → used 102 (not 104)" and the red "Abnormal, the doctor will be alerted". **Save to the chart**. Cmd+Tab to window 2, command bar: **`evariki jwaram undi`**, then **`naa kinda entha mandi patients unnaru`**. Tap Suresh's name. | "Now the ward nurse, in Telugu-English: two beds in one sentence, with a self-correction. She sees a preview; nothing is saved until she confirms. The high temperature raises an alert for the doctor: an alert only, we give no clinical advice. Back to the doctor: I ask the ward in plain words, in Telugu-English. Our first hospitals are in AP, Telangana and Karnataka, so the ward speaks Telugu-English; it works in Hinglish too for phase 2. The answer is counted from saved data, never invented. Three roles, one workflow." |
| **2:22–2:30** | 2 doctor | Stay on the answer card. | "Everything you saw also works typed, with no AI and no internet. We want three PM-JAY hospitals for a two-week pilot." |

Checked on 13 Dec in three separate browsers, rules only, no page errors: after the save the page says "5 of 7 items covered", "WBC 14500" makes it 6 of 7 and "vomiting since 2 days, known diabetic" makes it 7 of 7; the nurse preview shows the correction and the high-temperature box; "any fever or alerts" answers "2 patient(s) with a fever alert under you" (Venkat Rao, who is seeded with one, and Suresh Babu); "mere kitne patient hain" answers 4 patients in the ward plus 1 discharged.

**If you are running late, cut in this order:** (1) the three uploads (say "the desk uploads these, I'll skip ahead" and just show the checklist and the **Download PDF** button), (2) the *WBC 14500* gap-fill, (3) the second ward question, (4) the verify step (do it before the slot). Never cut the doctor dictation or the nurse sweep.

### A.3 Why the nurse Telugu-English round is the strongest feature (my recommendation)

- **It shows what a chatbot cannot:** three different people, three different screens, one shared task list, with an alert crossing from nurse to doctor and a question answered from the hospital's own data.
- **It is the safest live feature:** it runs rules-only and was checked on this exact line, so it does not depend on wifi, Gemini or Wispr.
- **The alternative, a messy dictation turned into a complete claim with missing-item chips, is already inside the core step** (the chips appear right after the doctor saves). Showing it again would repeat. Keep it as the **mentor-asks-for-more** option (see A.5).
- **It fits the theme and the market** ("India Runs on Voice", first hospitals in AP, Telangana and Karnataka): Telugu-English, self-correction, two patients in one breath; Hinglish is the same feature for phase 2.

### A.4 60-second backup path (Wispr or wifi fails)

ClaimVoice runs on localhost; only Wispr Flow needs the internet. **Say:** "Wispr Flow is our dictation layer; if it drops, any dictation tool or the keyboard works, because ClaimVoice just reads the text box. Same words, typed." Then:

1. **0:00–0:20** Window 2 (doctor): paste the admission note from `lines.txt` into the box → **Save admission note** → show the chips → sign (`TSMC/2011/04471`, `1234`).
2. **0:20–0:35** Window 1 (desk): open Suresh → **Pre-auth** → **Download PDF**. (Skip the uploads.)
3. **0:35–0:55** Window 3 (nurse): paste the Telugu-English line → **Split by bed and read** → **Save to the chart**.
4. **0:55–1:00** Window 2: type `any fever or alerts` → tap Suresh.

If the laptop itself fails: play `docs/walkthroughs/04_desk_discharge_claim.mp4` or the per-role videos and narrate; say it is a recording.

### A.5 If the mentor drives, or asks for more

- **Messy dictation** (on a fresh case, as the doctor): "Suresh Babu, pet dard aur bukhar, uh, since 3 days, USG mein appendix soojan, diagnosis acute appendicitis, plan lap appendicectomy, stay 3 days, no wait 4 days". Checked rules-only: it finds acute appendicitis, package SG017B, and the stay becomes **4 days** (the self-correction is used). Show the unticked chips next.
- **Rounds:** `dr.rao` → **Start rounds** → **Use sample** → **Split by patient**: one dictation becomes per-patient notes; an unsure part stays unassigned.
- **Break it:** empty box, one word, a wrong bed ("chart bed 99"), the nurse typing "send pre-auth for bed 2" (refused in plain words). Each answers with a plain sentence.
- **Kill the AI:** nothing to do; it is already off. If a mentor asks "what if Gemini is down?", say "this is that mode".
- **Seeded patients** if you need a state quickly: Lakshmi Devi (admission note due), Syed Imran (payer query, 2-hour clock), Venkat Rao (nurse SpO2 alert), Padma Kumari and Mohammed Rafi (claim stage).

---

## B. Round 2: six-minute stage run

Total 6:00 = **4:10 of talk and live demo** + **1:50 of Q&A**. (If the stage manager insists on 3:30 of talk, cut slide 4 and slide 7 to one sentence each, and shorten the risks slide by 10 seconds.)

**Before you walk on:** reset the ward, verify Suresh as the desk (so the demo starts at "doctor's turn" and fits 90 seconds), windows 1–3 as in the setup, projector on the doctor window.

| Time | Slide | Say (about) |
|---|---|---|
| **0:00–0:10** | 1. Title | "I'm Prathyusha, solo builder and AI product manager. ClaimVoice: the claim writes itself while the doctor speaks. It uses Wispr Flow for voice." |
| **0:10–0:30** | 2. User and pain | "The user is a 20 to 150-bed private hospital on PM-JAY or insurance. Three people share every claim: the doctor, the ward nurse and the desk. The doctor says the story out loud and the desk retypes it into TMS under hard clocks: pre-auth in 48 hours, payer queries in 2, claim by day 15." |
| **0:30–0:50** | 3. Stats | "Insurers paid only 71% of what was claimed in FY 2024-25 (IRDAI). In PM-JAY, the CAG's audit of Bihar found 60% of rejected pre-auths were avoidable: wrong package, started late, queries ignored. And 46% of rejected claims were the hospital's own paperwork lapses. This is the scale: 12.69 crore admissions, 37,413 hospitals (PIB)." |
| **0:50–1:05** | 4. Evidence | "We measured it: 115 automated tests, 66 of 66 messy dictations and 16 of 16 held-out with the AI off, and zero problems in 2,568 fuzz requests. These are our own synthetic sets, not real ward speech; I'll say that again under unknowns." |
| **1:05–1:15** | 5. Market | "Start with PM-JAY hospitals in Andhra Pradesh (2,493), Telangana (1,425) and Karnataka (3,560): 7,478 hospitals, public and private (Rajya Sabha Q2035, 1 Mar 2025). Telangana's list is mostly public: 507 private of 1,525. Then private TPAs." |
| **1:15–1:35** | 6. Competition, why switch, moat | "Voice scribes like Augnito stop at the clinical note and coding suggestions; claims tools start from documents. We start at the bedside and carry the PM-JAY payer checklist, the deadlines and the hand-offs between three roles. Why switch: the gaps are found before the pre-auth is sent, not after a query. The moat is not the AI. It is the payer rules per state and package, and the habit of three people using one task list; a big vendor could copy the code, not the rule upkeep quickly." |
| **1:35–1:45** | 7. Adoption | "Adoption starts with the desk, who owns the pain, then the doctor. The pilot: two weeks, 30 to 50 claims, free; we measure desk minutes per claim, query rate and claims filed inside the deadline." |
| **1:45–3:15** | **8. LIVE DEMO (90 s)** | See B.1 below. |
| **3:15–3:40** | 9. Risks and fallbacks | "Wrong output: rules own the checklist, a person confirms every save, and a doctor signs with a PIN. AI or Wispr down: it switches to rules-only after 6 seconds and typing always works; this demo is running with the AI off. Privacy: it runs on the hospital's own machine and only text, never audio, can reach an AI, and only if the hospital turns it on. The TMS link is simulated and labelled." |
| **3:40–3:55** | 10. Unknowns | "What I don't know: whether real doctors dictate this way on a busy ward, real accuracy on real speech, how fast hospitals will give us integration access, and what they will pay. I have not yet tested it with real users in person; the pilot is built to answer exactly that." |
| **3:55–4:10** | 11. Ask | "I'm asking for three PM-JAY hospitals for a two-week pilot, and an introduction to someone who can talk to us about TMS or NHCX integration. Thank you." |
| **4:10–6:00** | Q&A | Section C. |

### B.1 The 90-second live demo (starts at "Doctor's turn")

| Time | Do | Say |
|---|---|---|
| 0:00–0:08 | Window 2 (doctor), *Waiting on me*, open Suresh. | "Suresh Babu is registered and the desk has verified his card. It's the doctor's turn." |
| 0:08–0:35 | Dictate the admission note (A.1). Click **Save admission note**. | (silent while speaking) "Rules read it first; the AI is off. Package SG017B and its rate come from the diagnosis, and these chips are what the payer will ask for." |
| 0:35–0:45 | Sign: `TSMC/2011/04471`, `1234`. | "Signed. It goes to the desk." |
| 0:45–1:00 | Window 1 (desk): *Waiting on me* → Suresh → **Pre-auth** → **Download PDF**. | "The desk gets the checklist and a TMS-order packet to copy across. The TMS side is simulated." |
| 1:00–1:20 | Window 3 (nurse): Telugu-English sweep → **Split by bed and read** → **Save**. | "The nurse, in Telugu-English, two beds, one sentence. She confirms, then it's saved. The fever raises an alert for the doctor." |
| 1:20–1:30 | Window 2: type `evariki jwaram undi`; tap Suresh. | "And the doctor can ask the ward. The answer is counted from saved data, never invented." |

If the demo breaks, do not joke or apologise at length. Say: "That's why we built a typing path and a rules-only mode," switch to the backup in A.4, and keep going.

### B.2 Jury criteria checklist

| Criterion (25% each) | Where we say it |
|---|---|
| Problem and market | Slides 2, 3, 5 (sourced numbers, user, start segment) |
| Competitive edge and adoption | Slides 6, 7 (Augnito and claims tools, moat, pilot) |
| Technical depth and relevance (does the live product deliver; does the build fit the problem) | Slide 4 and the live demo (rules, roles, nurse parser, ward questions, PDF packet) |
| Risks and challenges (do you answer straight) | Slides 9 and 10, and every Q&A answer below |

---

## C. Q&A cheat sheet

Say each in two or three sentences, then stop. Where a number appears, it is in section D.

**1. What did you build yourselves, and what is an API?**
We built the product logic: the rules engine that reads every dictation, the PM-JAY package and checklist logic, the deadlines, the role model (doctor, nurse, desk, admin), the nurse ward-round parser, the command bar and ward questions, the PDF and FHIR packets, and the evals and fuzz harness. Wispr Flow does the speech-to-text and Gemini is an optional assist; the app works with neither. That is about 7,600 lines of Python plus the web app, written over about two weeks.

**2. What if Wispr Flow or Gemini fails?**
Wispr Flow only types into a text box, so if it fails we type or paste the same words. If Gemini is slow or down, the call times out after 6 seconds and the app stays on its rules for 45 seconds; you see "AI offline · rules only", not an error. We tested a rejected key and a timeout, and everything in today's demo runs with the AI off.

**3. Who is the user, exactly?**
The insurance desk (the Arogya Mitra or claims coordinator) in a 20 to 150-bed private hospital is the buyer and daily user. The doctor and ward nurse are contributors: they dictate, and ClaimVoice shows each of them only their own next task. Our evidence for this user is desk research and published audits, not interviews yet.

**4. How is this not just a chatbot?**
There is no chat. It is a workflow with state: six steps, deadlines, roles and hand-offs, and the rules decide the payer checklist, not a language model. The AI only assists and every AI answer is checked against the words that were actually dictated.

**5. Why voice?**
Wards already run by speaking, and the doctor's time is the scarcest. In a survey of over 2,000 respondents, 73.9% reported excessive clerical workload (FAIMA, via Medical Dialogues, Nov 2025); that is a survey, not a time study. Voice gets the information from the person who knows it at the moment they know it, which is what the payer's checklist needs.

**6. Hinglish and Telugu: what works and where does it miss?**
Hinglish and Telugu-English in Roman letters work in the rules for the lines we tested, including self-corrections like "nahi 102" and "kaadu 102". Telugu-English is the primary demo language because our first hospitals are in AP, Telangana and Karnataka. The known weak spot is Telugu and Hindi fields in rules-only mode: on our held-out Telugu/Hindi set the rules read fields at 54.8%, and with the AI assist it is 97.6%. One miss we left in: a STEMI dictated in Telugu script was read as a urinary tract infection by the rules; the package was still right and a check warns the desk. We have not measured Wispr Flow's own Telugu accuracy; our tests are on text.

**7. Who are the competitors and why do you win?**
Voice scribes such as Augnito do clinical documentation and suggest codes and say they help reduce claim denials, from their own site; claims-automation tools start from documents. We start at the bedside and own the PM-JAY pre-auth checklist, the deadlines and the nurse-doctor-desk hand-offs. I have not used Augnito's product, so I compare only what their public pages say.

**8. What stops a big EMR or Augnito from copying it?**
Honestly, nothing technical stops them. What is hard to copy fast is the upkeep of payer rules by state, package and scheme version, and getting three roles to share one task list in a small hospital that has no EMR. If they build it, we are a pilot partner, a rules layer, or we lose; I would rather say that than claim a moat we cannot prove.

**9. How many users will adopt? (hypothesis)**
Hypothesis, not a measurement: the desk adopts first because it owns the pain, and the doctor follows if it saves their time. Our pilot pass mark is a target we set, at least half of eligible notes dictated by week two, and fewer payer queries than the hospital's last 30 to 50 claims. For scale only: 1% of the 37,413 empanelled hospitals would be about 374 hospitals, an illustration, not a forecast.

**10. Pricing?**
Not set, and I will not pretend it is. Our assumption-based model for a 50-bed hospital gives about ₹0.4 lakh a year in the conservative case and about ₹5 lakh in the base case (mostly avoided rejections), so any price has to be a small fraction of that, and the free pilot exists to find out which case is real. We have not tested willingness to pay.

**11. API cost per claim?** *(estimate)*
Gemini 3.1 Flash-Lite lists at $0.25 per million input tokens and $1.50 per million output tokens on the paid tier (Google AI pricing page, checked 13 Dec 2026). Our 265 eval calls used 231,799 input and 107,477 output tokens, which is about $0.22 at list price, roughly $0.0008 or ₹0.07 per call. At an assumed 10 AI calls per claim that is under ₹1; with the AI off it is zero. The free tier costs nothing but Google may use free-tier content to improve its products, so we use it only for demos with synthetic data, never real patients.

**12. How accurate is it, and how did you measure it?**
On our own synthetic dictations, rules only: 66 of 66 messy dictations (dev), 16 of 16 held-out, 42 of 42 and 15 of 15 on commands, and nurse sets 24 of 24 and 12 of 12. Held-out sets were written before the fixes, but some misses from first runs were later fixed, so they are partly tuned and I say so. These are not real ward recordings, so real accuracy is unknown until the pilot.

**13. Consent and patient data? DPDP?**
It runs on the hospital's own computer; the database is local. ClaimVoice never receives audio; Wispr Flow's processing falls under its own terms, and the hospital can choose typing instead. If the AI is turned on, only the dictated text goes to the AI provider. The DPDP Act's main duties (notice, consent, security, breach reporting) are scheduled to start on 13 May 2027 per MeitY; the hospital would be the data fiduciary, and we would need to be a processor under a contract. We are not DPDP-certified and I am not a lawyer.

**14. TMS integration is simulated. How will you integrate?**
Today we produce the files a desk copies into TMS (PDF packets in TMS order and FHIR bundles in the NHCX style), and we label every payer reply as simulated. We do not have TMS or NHCX access. The path is a pilot hospital's own TMS login first, which is copy-and-paste for the desk, then an NHA sandbox or an integration partner; I do not know the timeline.

**15. Did you talk to real users?**
I interviewed a doctor at Manipal Hospital, Bengaluru: about 5 minutes of a ~20-minute visit goes on typing notes that must be grammatically correct, with no keyword help or autofill, and he said scribes help. Published voices from FAIMA, TPAs and Telangana's hospital association back it; I haven't yet sat with an Arogyamitra, and that's my first pilot step.

**16. What don't you know yet?**
Whether real doctors will dictate in this structure on a busy ward; accuracy on real speech and accents; how often real payers send queries; whether a hospital will pay; how quickly we can get TMS or NHCX access. The nurse features were built in one evening and no real nurse has used them.

**17. Why you?**
At Arintra, a Y Combinator-backed startup that makes US insurance claims accurate, I was the sole PM for the AI that reads doctors' notes and assigns the procedure codes a claim needs to get paid; I took it to production and raised automation from 88% to 95%. If the documentation is right, the claim gets paid; if not, it's denied. ClaimVoice brings that to PM-JAY hospitals, by voice, at the bedside.

**18. What is the biggest risk that could kill it?**
Access and trust. Without hospitals willing to run it on real claims and give integration access, the product stays a demo; and one wrong, unreviewed suggestion would cost the desk's trust. That is why every save is confirmed by a person and why the first step is a small pilot, not a big launch.

**19. Why south first?**
Five southern states hold 17% of Ayushman cards but 53% of PM-JAY patients, and about 70% of AP scheme patients were treated in private hospitals (Indian Express, 9 Mar 2024); Karnataka has the most PM-JAY admissions, 153 lakh by 30 Jun 2026 (Lok Sabha Q2111), and Aarogyasri began in AP in 2007. I am a Telugu speaker with roots in Andhra, based in Bengaluru, so I can sit with these hospitals and hear the ward as it speaks. The Hindi belt is phase 2: Hinglish already works, and the Bihar CAG audit found 60% of pre-auth rejections avoidable.

**Extra: "which parts did you do vs the AI coding tools?"** Answer straight: if you used AI coding tools, say so. The design, the rules and the testing are yours; the code was written with assistance. Do not deny it.

---

## D. Numbers you may say

| Number | Source |
|---|---|
| 71% of the amount claimed was paid; ₹18,521 cr (14%) disallowed; ₹11,412 cr (8.6%) repudiated, FY 2024-25 | IRDAI Annual Report 2024-25, Table I.29 |
| 60% of rejected PM-JAY pre-auths avoidable (wrong package 24%, late start 22%, queries 13%) | CAG Report No. 4 of 2025 (Bihar), Table 1.6; one state, mostly public hospitals |
| 46% of rejected claims from the hospital's own lapses (unanswered queries 14%, missing documents 9%, wrong package 6%, etc.) | CAG Report No. 4 of 2025 (Bihar), Table 1.7 |
| 12.69 crore admissions, ₹1.92 lakh crore, 37,413 hospitals (30 Jun 2026) | PIB / MoHFW, 4 Aug 2026 |
| 73.9% of over 2,000 respondents report excessive clerical workload | FAIMA survey via Medical Dialogues, 6 Nov 2025 |
| 115 tests; 66/66 dev and 16/16 held-out dictations; 42/42 and 15/15 commands; 24/24 and 12/12 nurse sets; fuzz 0 problems in 2,568 requests; double-click duplicates 0 of 10 actions | Our own runs, rules only, 13 Dec 2026 (`docs/ROBUSTNESS.md`, `scripts/robustness.py`) |
| Telugu/Hindi held-out field extraction: rules 54.8%, AI 100%, hybrid 97.6% | Our Evals page, Gemini free-tier run, 9 Dec 2026; synthetic text |
| 70-item gap audit: 49 working, 11 simulated, 1 partial, 0 missing, 9 out of scope | `docs/GAP_AUDIT.md` |
| Voice coverage: 34 of 44 core steps (77%) | In-app coverage page |
| AI call: ≈ ₹0.07 each at list price (estimate) | 231,799 + 107,477 tokens over 265 calls, Google AI pricing page |

**Do not say:** a national PM-JAY rejection rate (none is published); that Bihar's rates apply to private hospitals; any time-saved number per claim (it is a pilot measurement); that ClaimVoice is integrated with TMS or NHCX; that nurses or doctors have used it; "HIPAA/DPDP compliant".
