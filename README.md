# ClaimVoice: say it once, the claim writes itself

**A voice-first PM-JAY claim co-pilot for Indian hospitals.** The doctor dictates on rounds (with **Wispr Flow**, in English or Hinglish). ClaimVoice splits a whole round into per-patient notes, drafts the pre-auth, enhancement, query reply, discharge summary and review request in the shape the payer reads, and gives the insurance desk one queue with every deadline running. Hand-offs to TMS and NHCX are produced as files and **clearly labelled as simulated**.

Built for the **India Runs on Voice** finale (Scaler × Wispr Flow), healthcare track. Scope: **PM-JAY first** (Telangana/HBP 2022 packages), with a private insurer (Star Health) shown on the same workflow.

| Doctor on rounds (mobile) | Insurance desk (desktop) |
|---|---|
| ![Rounds: one dictation split into patients](docs/screenshots/m03_rounds_split.png) | ![Desk queue with live deadlines](docs/screenshots/d01_queue.png) |

## Run it (one command)

```bash
docker compose up --build        # → http://localhost:3000
```

- Works fully **offline**: the built-in parser structures every dictation; no API key needed.
- Optional AI path: `OPENAI_API_KEY=sk-... docker compose up --build`. If the AI call fails or times out, ClaimVoice falls back to the offline parser and says so on screen.
- Data (SQLite + uploaded documents) lives in the `claimvoice-data` volume and survives restarts. **Admit / import → Reset demo** puts the 8 demo patients back.

Without Docker:

```bash
python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
uvicorn app.main:app --port 3000      # tests: pip install pytest && pytest -q
```

## The demo ward (one coherent story)

Eight invented patients at Sri Sai Multispeciality Hospital (demo), each at a different point of the PM-JAY journey so every stage and every deadline is on screen:

| Patient | Where they are | What it shows |
|---|---|---|
| Lakshmi Devi (card says *Laxmi*) | Admitted last night, verified, no admission note yet | Rounds dictation → pre-auth; name-mismatch fix; top-3 package + bed rules |
| Venkat Rao | Severe pneumonia in HDU, day 4 of 4 approved | Enhancement from a rounds sentence ("2 more days in HDU"), photo reminder |
| Ramesh Kumar | Star Health cashless, dengue, recovering | Private insurer on the same flow (1 h / 3 h timers); discharge planned on rounds |
| Suresh Babu | Registered 41 h ago, not verified | 48 h pre-auth clock turning amber |
| Syed Imran | PTCA (MC011A2), payer query 70 min ago | 2-hour query reply, mapped to the standard query list |
| Kavitha Reddy | Lap appendicectomy yesterday | Discharge summary in NHA format + discharge pack (photo, feedback form, consent) |
| Padma Kumari | Discharged 12 days ago, no bill | Claim by day 15 (hard stop day 45) |
| Mohammed Rafi | ₹3,600 deducted (36%) | Review request drafted and routed to the CRC |

## What it does, step by step

**Doctor (mobile-first, `Doctor` role)**
1. **My patients**: each card says the one thing needed from the doctor ("Dictate the admission note", "Answer payer query · 2 h limit", "Day 4 of 4 approved · extend stay or discharge").
2. **Rounds mode**: dictate every patient in one go ("Bed 12, Lakshmi Devi … Next, bed 9 …"). ClaimVoice splits by bed number, name or "next", matches each part to a patient with a confidence and reason, and guesses what to do (admission note, daily note, enhancement, discharge plan, query reply). The doctor fixes the patient or the action, then **Save all**.
3. **Admission note** with a live **"what the payer needs said"** checklist that ticks off while speaking; any gap can be filled by voice on its own.
4. **Extend stay**: extra days, HDU/ICU move or an added procedure; ClaimVoice computes the amount, writes the justification, reminds about the mandatory patient photo, allows one open enhancement at a time and **blocks it after discharge**.
5. **Answer query**: the reply is drafted from the doctor's words, mapped to the standard query list, attachments listed, uncovered points flagged.
6. **Discharge**: NHA-format summary (condition, medicines with the 15-day PM-JAY supply, follow-up), missing items flagged; the desk is told to add the discharge photo, feedback form and consent.

**Insurance desk (desktop, `Desk` role)**
1. **Queue** grouped by stage with live countdowns: start pre-auth 48 h, query reply 2 h (max 2 queries), claim by day 15 with a hard stop at day 45, review within 15 days, payer decision windows; private insurer 1 h / 3 h.
2. **Beneficiary check** against a demo card registry (Aadhaar method recorded; inactive card blocked).
3. **Mismatch checks**: name vs card (one-click fix), age/gender vs card and vs dictation, inactive card, wallet balance, package gender, duplicate card, diagnosis vs package, date order, stay beyond approved days.
4. **Package**: top-3 suggestions with reasons and confidence, bed category with the per-day rate, days, amount; bed rules (ICU/HDU without a severity finding, ventilator not dictated, fixed-rate surgical packages).
5. **Documents**: per-package checklist (HBP 2022 + scheme photos and forms) with status *Uploaded / Filled from dictation / Said, not uploaded / Missing*, 2 MB per file.
6. **Pre-auth form** in TMS 2.0 section order, field edits logged, "Mark ready" blocked until everything is in.
7. **Send to TMS (simulated)** with the outcome picked by the desk or by built-in payer rules: approve, query, partial deduction, reject.
8. **Claim**: bill details, late-claim justification after day 15, claim blockers, outcome; **Review** request drafted and routed to CPD or CRC.
9. **Hand-offs**: pre-auth / discharge / claim **PDF packets** and **NHCX FHIR bundles** (workflow 12/13/15) per case; simulated TMS log.
10. **Audit trail** of every dictation, edit, upload and submission with role and person.

### Screenshots (taken from the running app with `scripts/e2e_screenshots.py`)

| | |
|---|---|
| Doctor home ![](docs/screenshots/m01_doctor_home.png) | Rounds dictation ![](docs/screenshots/m02_rounds_dictation.png) |
| Rounds saved ![](docs/screenshots/m04_rounds_saved.png) | Admission note checklist ![](docs/screenshots/m05_admission_saved.png) |
| Enhancement ![](docs/screenshots/m06_enhancement.png) | Query reply ![](docs/screenshots/m07_query_reply.png) |
| Discharge summary ![](docs/screenshots/m08_discharge.png) | |

| Desk | |
|---|---|
| Mismatch check ![](docs/screenshots/d02_mismatch.png) | Documents ![](docs/screenshots/d03_documents_before.png) |
| Pre-auth + package ![](docs/screenshots/d04_preauth.png) | Query ![](docs/screenshots/d05_query.png) |
| Enhancement ![](docs/screenshots/d06_enhancement.png) | Claim ![](docs/screenshots/d07_claim.png) |
| Review request ![](docs/screenshots/d08_review.png) | Hand-offs ![](docs/screenshots/d09_handoffs.png) |
| Audit trail ![](docs/screenshots/d10_audit.png) | Evals ![](docs/screenshots/d12_evals.png) |

## What's real and what's simulated

| Part | Status |
|---|---|
| HBP 2022 packages, rates, document lists | **Real** codes and rates for 13 packages (MG059A, SG017B, MC011A2 fully modelled; 10 alternatives). See `docs/SCOPE.md`. A real deployment loads the state's full master. |
| Deadlines and limits | **Real** NHA / IRDAI rules (sources in `docs/SCOPE.md`). The enhancement day limit (3) is a **demo setting**. |
| Beneficiary check (BIS / Aadhaar) | **Simulated**: demo card registry; no Aadhaar or BIS call. |
| Send to TMS, payer decisions, payments | **Simulated**: desk picks the outcome or built-in payer rules decide; references start with `SIM-`. |
| NHCX FHIR bundles | **Simulated**: NHCX profile names, workflow codes and size checks; not validated against the implementation guide, not signed, not sent. |
| PDF packets | Laid out like TMS 2.0 for copy-entry; **not** official NHA forms; every page carries a "SIMULATED HAND-OFF" banner. |
| HIS feed | **Simulated** by a CSV paste on *Admit / import*. |
| Patients, doctors, HPR/registration numbers, documents | **Invented** demo data. |
| Speech to text | Done by **Wispr Flow** (or any dictation tool) typing into the boxes. Every dictation box is a plain `<textarea>`. |
| AI structuring | Optional (OpenAI-compatible API). Off by default; offline parser always available as fallback. |

## Evals (synthetic, honest)

`python -m app.evals.generate && python -m app.evals.run` → `app/evals/results.json`, shown on the in-app **Evals** page.

- **162 generated dictations** (seed 13): clean English, Hinglish, noisy (fillers, stutters, ASR mis-hearings like "key tones", no punctuation), incomplete (1–2 required items dropped on purpose) and 32 multi-patient rounds (2–4 patients, distractor patients in the ward).
- **16 hand-written held-out notes** in different wording (abbreviations like "58M", Hindi kinship words, CT/typhidot, "CAP"), never used to tune the parser.
- They test the structuring logic, not speech recognition. **No real patient data.**

| Set | Cases | Package top-1 | Package top-3 | Field extraction | Missing-info recall | Missing-info precision | Patient split (exact) | Patient assignment |
|---|---|---|---|---|---|---|---|---|
| english | 26 | 100.0% | 100.0% | 100.0% | — | — | — | — |
| hinglish | 26 | 100.0% | 100.0% | 100.0% | — | — | — | — |
| noisy | 26 | 100.0% | 100.0% | 99.3% | — | — | — | — |
| incomplete | 52 | 98.1% | 100.0% | 100.0% | 98.7% | 97.4% | — | — |
| multi | 32 | — | — | — | — | — | 96.9% | 100.0% |
| held-out | 16 | 87.5% | 93.8% | 68.1% | — | — | — | — |

| Failure mode | Seen | What the product does |
|---|---|---|
| Held-out: wrong package on top | 2 | Desk confirms the package from the top-3 or the full list before anything is sent; diagnosis-vs-package check warns. |
| Held-out: diagnosis wording not in the dictionary | 5 | Diagnosis shows as Missing; the doctor says it again in plain words or the desk types it. The AI path (with a key) handles wider wording. |
| Held-out: age/gender shorthand missed | 7 | Age and gender come from the registration record and the card when the note doesn't parse; the mismatch check still compares card vs record. |
| False missing | 6 | Doctor sees an item as not covered when it was said; harmless (one extra tap) but noted so wording can be added to the parser. |
| Package wrong top1 | 1 | Desk always confirms the package: top-3 shown with reasons; a wrong pick is one click to change, and the payer-rule check flags diagnosis/package mismatch before sending. |
| Missing not flagged | 1 | Payer rules still need the document upload; the desk checklist blocks 'ready to send' until every document is uploaded. |
| Los missed | 1 | Expected days default to 3 for per-day packages and are editable; flagged on the form. |
| Split wrong count | 1 | Rounds always shows the split for confirmation; the doctor merges or reassigns before saving. |
| Ai down | 0 | No key or AI error: the offline parser structures the note and the page says so; nothing the doctor said is lost (all evals here ran this way). |
| Asr mishearing | 0 | Noisy set covers 'key tones', 'sat', stutters and fillers; anything still unrecognised shows as not covered, and the doctor's own words are always kept beside the draft. |

**Read this honestly:** the synthetic set shares templates with what the parser was tuned on during this build (before the fixes it scored top-1 92.3%, missing-info recall 68.8%, rounds split 84.4%). The **held-out row is the better guide** to real ward speech: compact notation and wider wording are where the offline parser is weakest, which is what the AI path and the desk's confirm step cover.

## Architecture

```
app/
  main.py        FastAPI API + static web app (port 3000)
  db.py          SQLite case store, audit log, uploads (DATA_DIR)
  engine.py      state machine, timers, package suggestions, bed rules, checklists, mismatch checks
  parser.py      offline structuring (English / Hinglish / Telugu-English words, numbers)
  llm.py         optional AI structuring (JSON schema), falls back to parser
  drafts.py      pre-auth, enhancement, query reply, discharge summary, review request
  rounds.py      multi-patient round splitter
  simulate.py    simulated TMS submissions and payer decisions
  exports.py     TMS-style PDF packets, NHCX-style FHIR bundles
  packages.py    HBP 2022 packages, documents, bed rates     scheme.py  PM-JAY + private rules, standard queries
  bis.py         demo beneficiary registry                   seed.py    the demo ward
  evals/         generator, held-out notes, runner, results
  static/        index.html, app.js, styles.css (no build step)
```

State machine: registered → verified → pre-auth ready → pre-auth sent → (query ↔ reply, max 2) → approved / in treatment (enhancements) → discharged → claim sent → (query) → approved / part-paid / rejected → review → paid.

## Not done yet

- No live integrations (TMS, NHCX gateway, BIS, HIS): all hand-offs are files or simulated calls.
- Only 13 packages; Telangana-style rules; no package-master import UI.
- No login or per-user permissions beyond the Doctor/Desk role switch (actor names are recorded in the audit trail).
- Telugu-English is supported at the word level in the parser but not in the eval set.
- Earlier prototype video (old UI): https://youtu.be/FY8UTGbQN-k
