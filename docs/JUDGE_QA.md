# ClaimVoice · judge Q&A (finale, 13 Dec 2026)

Round 2 jury criteria, each 25%: **problem & market**, **competitive edge & moat**, **technical depth**, **risks**. Each answer is short enough to say in 20–30 seconds; the *If pressed* line is the backup detail.

**Honesty rules for every answer**
- Use only the numbers below. They come from the README, `docs/ROBUSTNESS.md`, `docs/GAP_AUDIT.md`, the Plan Page or the deck sources.
- Say plainly what is simulated: TMS, NHCX, BIS, HIS and every payer decision.
- Say plainly what is unmeasured: time saved, willingness to pay, real-ward accuracy.

---

## A. Problem & market (25%)

**1. What problem are you solving, and for whom?**
Claims leak between the ward and the desk. The doctor says the clinical story out loud on rounds, and the desk re-types it into the payer portal under hard clocks. The users are the hospital's doctor, ward nurse and insurance desk; the hospital bears the delay.
*If pressed:* PM-JAY clocks: pre-auth within 48 h of registration, pre-auth query reply within 2 h (at most 2 queries), claim by day 15, hard stop at day 45 (NHA order, 1 Jun 2026).

**2. Why voice?**
Speaking is how wards already work, and typing claim forms competes with patient care. ClaimVoice lets the doctor, nurse and desk dictate in English, Hinglish or Telugu-English, and 34 of 44 core steps (77%) can be done by voice.
*If pressed:* the time saved per claim is a hypothesis to measure in a pilot; we don't claim a number.

**3. Why PM-JAY first?**
PM-JAY is package-based, document-heavy and has standardised rules and fixed timelines, and it is a large network: 37,413 empanelled hospitals as of 30 Jun 2026. Private TPA cashless runs on the same six-step workflow and comes next.

**4. How big is the market?**
TAM: cashless claim documentation across Indian hospitals, 3.26 crore health claims paid by insurers in FY 2024-25 and 12.69 crore PM-JAY admissions authorised since launch. Beachhead: PM-JAY hospitals in Andhra Pradesh (2,493), Telangana (1,425) and Karnataka (3,560), total 7,478, public and private (Rajya Sabha Q2035, 1 Mar 2025). Telangana's list is mostly public: 507 private of 1,525 (Lok Sabha Q314, Feb 2026).
*If pressed:* a 3-year target of about 75 to 224 hospitals (1 to 3% of the 7,478 beachhead hospitals) is an estimate, not a forecast.

**5. Who is the buyer, and who pays?**
The hospital. It creates the documents and bears the delay: beds stay occupied, cash is stuck, and the desk chases doctors. Hospitals can also be reached one at a time, while insurers need enterprise procurement. This is a hypothesis to validate in interviews.
*If pressed:* patients suffer the delays (LocalCircles: 6 in 10 claimants waited 6 to 48 hours on discharge day), so they are the impact story, not the buyer.

**6. How will you price it?** *(hypothesis, not validated)*
Hypothesis: a per-hospital monthly subscription by bed count, with a free pilot, and an optional per-claim tier for small hospitals. We have not set a price and have not tested willingness to pay.

**7. What is your go-to-market?**
First 10 hospitals through warm intros via doctors, hospital admins and billing managers in AP, Telangana and Karnataka, targeting 20 to 150 bed private hospitals empanelled with PM-JAY. Channels: PM-JAY empanelment networks and state health agencies, TPA partnerships, hospital chains, HMIS vendors, and the Wispr Flow India ecosystem. Pilot offer: 2 weeks on 30 to 50 claims, measuring time to approval and query rate before and after.

**8. Did you talk to users?**
I interviewed a doctor at Manipal Hospital, Bengaluru: about 5 minutes of a ~20-minute visit goes on typing notes, with no keyword help or autofill, and he said scribes help. Published voices from FAIMA, TPAs and Telangana's hospital association back it. I haven't yet sat with an Arogyamitra; that is my first pilot step. The workflow is also built from NHA manuals, the HBP package master and TMS training videos.

**9. Why now?**
IRDAI expects cashless authorisation within 1 hour and discharge authorisation within 3 hours (May 2024). NHCX is live and carries PM-JAY claims, and Indian voice AI is now good at Hinglish.

*Jury angle, VCs (Nexus, PeakXV, Together Fund):* questions 4–7. Lead with the buyer and the beachhead, and label estimates and hypotheses as such.
*Jury angle, The Product Folks:* questions 2, 5 and 8. Talk about the user (doctor, nurse, desk) and admit the missing interviews.

---

## B. Competitive edge & moat (25%)

**10. Who are the competitors?**
Claims startups such as CareNav, Anitum and LeapHealth start from documents the desk has already collected. Ambient scribes such as EkaScribe, Augnito and Suki turn voice into clinical notes but have no payer checklist, claim stages or query replies. Nimblefin combines revenue-cycle software with a scribe aimed at clinical notes. The manual desk plus phone calls is the real incumbent.

**11. What stops a claims startup or a scribe from adding your feature?**
They can add features. Our bet is the combination: capture at the bedside, a live payer checklist that tells the doctor what to say, and the claim workflow across doctor, nurse and desk. The moat we are building is a payer-requirement knowledge base per payer and state, code-mixed medical speech data with consented corrections, and a workflow embedded in the daily routine.
*If pressed:* today the moat is mostly the rules engine and the workflow; the data advantage only comes with real usage, which needs pilots.

**12. Is Wispr Flow a competitor?**
No, a partner. Wispr Flow is the dictation layer; ClaimVoice is the claims workflow on top of it. Any dictation tool that types into a text box works, which also reduces dependence on one vendor.

**13. Why would a busy doctor adopt this?**
One dictation on rounds, in their own language, instead of a new form. The doctor signs as today, and nothing is sent without a person confirming.
*If pressed:* adoption is unproven until a pilot; FAIMA reports 73.9% of doctors say clerical work is excessive, which is the pain we target.

**14. What about the nurse? Why add a role?**
Vitals and medicine charts are PM-JAY claim documents, and they are written at the bedside. The nurse dictates a sweep across beds, and the entries build the TPR chart, drug chart and nursing notes. Missing charts are flagged before discharge or claim.

*Jury angle, Cars24 founder:* questions 10–12. Expect "why won't an incumbent copy you" and "what's your distribution"; answer with the workflow plus data flywheel, and the hospital-by-hospital channel.
*Jury angle, Scaler CPO:* questions 13–14 and the one-workflow design (journey bar, *Waiting on me*).

---

## C. Technical depth (25%)

**15. How does it work under the hood?**
Dictation (Wispr Flow) → speech clean-up (numbers as words, "no wait / nahi / kaadu" corrections, typos) → rules engine (package match, HBP 2022 checklists, 100/50/25 ladder, bed-rate maths, deadlines) → Gemini assist only for gaps → checklist → draft for a person to confirm. Stack: FastAPI, SQLite, plain JavaScript, runs offline.

**16. Why rules first instead of letting the model do everything?**
The payer checklist must be dependable. In evals the AI sometimes wrote a history or room type the doctor never said, which dropped missing-info recall to 81.8% against the rules' 97.4%. Hybrid keeps the rules' checklist on purpose: a missed item costs a payer query, a false flag costs one extra sentence.

**17. Where does the AI actually help?**
Telugu and Hindi. On the held-out Telugu and Hindi set, rules read fields at 54.8%; AI 100%, hybrid 97.6%. The AI also helps with diagnosis wording the rules dictionary misses and splits rounds using the ward list.
*If pressed:* AI use is kept lean: it assists only, responses are cached, and all AI eval runs so far total 265 calls on a free-tier key.

**18. How accurate is it?**
Held-out v2 (24 notes, 8 rounds, never tuned on): package top-1 100% for rules, AI and hybrid; field extraction 95.8% rules, 100% hybrid. Rounds patient assignment is 100% wherever rounds exist. Robustness on the rules path: messy dictations 66/66 dev and 16/16 held-out; commands 49/49 dev and 21/21 held-out; nurse dictations 26/26 dev and 14/14 held-out; 0 problems in 2,568 fuzz requests; 137 tests.

**19. What are the honest limits of those numbers?**
- The data is synthetic or written by the same team, so it is easier than real ward speech.
- There is no real hospital pilot yet.
- The payer side (TMS, TPA decisions) is simulated and labelled.
- Held-out v1 was used to fix the parser later, so it is no longer a clean held-out set; the nurse held-out set was also fixed after its first run (9/12 → 12/12).
- One known miss remains: held-out v3 **t06**, STEMI dictated in Telugu script, where the rules read "Urinary tract infection" and hybrid keeps it. The package top-1 is still right and the diagnosis-vs-package check warns the desk. It was not tuned away because v3 is held out.
- Nursing was tested on the **rules path only**; no AI-on nursing evals were run. Nurse dictations: 26/26 dev and 14/14 held-out after fixes (first run 19/24 and 9/12 on the earlier sets).

**20. What happens if the AI is slow, down or over quota?**
A call that takes over 6 seconds or fails is dropped and the rules answer; after a failure the app stays on rules for 45 seconds. The chip at the top shows *AI assist on*, *AI offline · rules only* or *AI off*. Without a key or without internet the whole app runs on rules.

**21. How do you stop the wrong patient getting a note on rounds?**
Each part carries a bed and name confidence; a part it is unsure about stays unassigned until someone picks the patient. A bed/name conflict is flagged rather than guessed.

**22. How is "one workflow" built, not just three screens?**
One task list per role is the single source for the journey bar, each role's *Waiting on me*, the voice commands "what's waiting on me" and "next task", and the hand-off notices, so they cannot disagree. The nurse's permissions are enforced by one server guard: nurses can chart and read, but cannot sign off or submit to the payer.

**23. How much of the product is real?**
A 70-item gap audit: 49 working, 11 simulated and labelled, 1 partial, 0 missing, 9 out of scope. The partial item is romanised Telugu-English offline, which the AI assist covers. Real: HBP 2022 codes and rates for 13 demo packages, and the NHA/IRDAI deadlines. Simulated: TMS, NHCX, BIS, HIS and payer decisions.

*Jury angle, Microsoft partner GM:* questions 15, 20, 23. Expect questions on architecture, fallbacks, model choice and enterprise integration (see 28).
*Jury angle, Scaler CPO:* questions 21–22 on product correctness and workflow design.

---

## D. Risks (25%)

**24. What about hallucination and clinical safety?**
The rules own the checklist and package ranking, and AI output is checked against the words said. Every draft is confirmed by a person; signing needs the doctor's PIN; nothing goes to the payer without the desk. ClaimVoice gives no clinical advice: abnormal vitals only raise an alert for the treating doctor, and the thresholds are shown in the app.
*If pressed:* demo login and PIN are demo-grade, not Aadhaar eSign or hospital SSO.

**25. How do you handle DPDP and data privacy?**
Under the DPDP Act 2023 the hospital is the data fiduciary and ClaimVoice is a processor; core obligations commence 13 May 2027. Design: doctor-initiated dictation only, no ambient recording by default, minimise stored audio, encrypt at rest, host in India, keep an audit log and use consent notices.
*If pressed:* the demo stores data locally in SQLite and uses invented patients; production security controls are planned, not built.

**26. How will you integrate with hospital IT and HMS?**
Today the HIS feed is simulated by a CSV paste, and TMS/NHCX submission is simulated; exports follow the published TMS manual and NHCX specs (NHCX-style FHIR bundles). The plan is to work with HMIS vendors as integration partners and to keep onboarding light.
*If pressed:* live NHCX integration is phase 3 of the roadmap.

**27. What if doctors mix languages or dictate messily?**
Speech clean-up handles numbers as words, self-corrections and common typos; the AI assist covers Telugu and Hindi gaps. Accuracy may be lower for regional accents, so evals should be reported per language mix and low-confidence fields kept for human review.

**28. What if the payer rules differ by state?**
The demo uses Telangana-style rules and HP base rates; rates and limits vary by state, tier and NABH status and are meant to be configurable per state. Only 13 packages and 10 demo implants are loaded; a real deployment loads the state's full master.

**29. What are the biggest risks overall?**
Accuracy on real ward speech, adoption by busy doctors, integration with hospital systems, privacy, and dependence on simulated payer flows until access is granted. Each has a guard on deck slide 12, and the app's *What's simulated* page lists what the demo hides.

**30. Liability: what if a wrong package is suggested?**
The desk always confirms the package from the top-3 with reasons, the diagnosis-vs-package check warns before sending, and every change is in the audit trail.

*Jury angle, VCs:* questions 25, 26 and 29, framed as what must be true before scaling.
*Jury angle, Microsoft partner GM:* questions 25–26 on compliance and integration.

---

## E. Team, why you, and what's next

**31. Why can a solo builder do this?**
I built and ran it end to end: product, rules engine, evals, robustness and the demo. My background is product management at MiQ and sole PM on a multi-agent AI product at Arintra, a YC-backed, Series B healthcare AI company, where automation rose from 88% to 95%. That is where I learned to put rules and human review around AI in healthcare workflows.
*If pressed:* being solo is also a limit; pilots and integrations will need a team.

**32. What did you build, and how do we know it works?**
One six-step workflow for desk, doctor and nurse, with a journey bar and *Waiting on me* on every role. Evidence: the evals page, `docs/ROBUSTNESS.md`, `docs/GAP_AUDIT.md`, 115 passing tests, and a fresh-clone check with `./start.sh`. Please try to break it.

**33. What's next?**
Pilots first: intros to 3 PM-JAY hospitals, a 2-week pilot on 30 to 50 claims measuring time to approval and query rate. Then private TPAs, then live NHCX. On the product side: real ward speech in evals, shift hand-over and order integration for nurses, and hospital SSO.
*Note:* the deck marks the exact ask as pending confirmation; confirm it before the pitch.

**34. What would you build in the 5-hour sprint on the day?**
Whatever the mentors' off-script testing shows is weakest, starting from real ward-style dictations and nurse hand-over, rather than adding new surface area.

**35. Why should Wispr Flow care?**
ClaimVoice shows dictation turning into finished back-office work in Indian hospitals, in code-mixed speech, with the claims workflow on top of Flow.

---

## Quick number card (say only these)

| Fact | Value | Source |
|---|---|---|
| Voice coverage | 34/44 = 77% (doctor 13/15, nurse 8/10, desk 13/19) | README |
| Held-out v2 package top-1 | 100 / 100 / 100 (rules / AI / hybrid) | README evals |
| Held-out v2 fields | 95.8 / 100 / 100 | README evals |
| Telugu & Hindi fields | 54.8 / 100 / 97.6 | README evals |
| Missing-info recall (synthetic) | 97.4 / 81.8 / 97.4 | README evals |
| Messy dictations | 66/66 dev, 16/16 held-out | ROBUSTNESS.md |
| Nurse dictations | 24/24 dev, 12/12 held-out (first run 19/24, 9/12), rules path only | ROBUSTNESS.md |
| Fuzz | 482 problems in 2,401 → 0 in 2,568 | ROBUSTNESS.md |
| Tests | 115 | README |
| Gap audit | 49 working, 11 simulated, 1 partial, 0 missing (of 70) | GAP_AUDIT.md |
| PM-JAY hospitals | 37,413 (30 Jun 2026) | Lok Sabha answer |
| Disallowed by insurers | ₹18,521 crore, FY 2024-25 | IRDAI |

## Why south first? (added 13 Dec 2026)

Five southern states hold 17% of Ayushman cards but 53% of PM-JAY patients, and about 70% of AP scheme patients were treated in private hospitals (Indian Express, 9 Mar 2024). Karnataka has the most PM-JAY admissions, 153 lakh by 30 Jun 2026 (Lok Sabha Q2111), and Aarogyasri began in AP in 2007. The founder is a Telugu speaker with roots in Andhra, based in Bengaluru, so she can sit with these hospitals and hear the ward as it speaks; the app reads Telugu-English (romanised). The Hindi belt is phase 2: Hinglish already works, and the Bihar CAG audit found 60% of pre-auth rejections avoidable. (We do not claim UP has a lower private share.)

## Did you talk to real users?

I interviewed a doctor at Manipal Hospital, Bengaluru: about 5 minutes of a ~20-minute visit goes on typing notes that must be grammatically correct, with no keyword help or autofill, and he said scribes help. Published voices from FAIMA, TPAs and Telangana's hospital association back it; I haven't yet sat with an Arogyamitra, and that's my first pilot step.

## Why you?

At Arintra, a Y Combinator-backed startup that makes US insurance claims accurate, I was the sole PM for the AI that reads doctors' notes and assigns the procedure codes a claim needs to get paid; I took it to production and raised automation from 88% to 95%. If the documentation is right, the claim gets paid; if not, it's denied. ClaimVoice brings that to PM-JAY hospitals, by voice, at the bedside.

## Languages

English, Hinglish and Telugu-English (romanised, as Wispr Flow types it). Telugu script has a known miss: held-out v3 t06, a STEMI written in Telugu script, was read as "Urinary tract infection" by the rules; the package was still right and the diagnosis-vs-package check warns the desk.
