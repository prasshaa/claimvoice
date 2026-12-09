# ClaimVoice: say it once, the claim writes itself

**A voice-first PM-JAY claim co-pilot for Indian hospitals.** The doctor dictates on rounds (with **Wispr Flow**, in English, Hinglish, Telugu-English or ward shorthand). ClaimVoice splits a whole round into per-patient notes, drafts the pre-auth, enhancement, query reply, discharge summary and review request in the shape the payer reads, and gives the insurance desk one queue with every deadline running. Hand-offs to TMS and NHCX are produced as files and **clearly labelled as simulated**.

Built for the **India Runs on Voice** finale (Scaler × Wispr Flow), healthcare track. Scope: **PM-JAY first** (Telangana/HBP 2022 packages), plus a **private insurer / TPA cashless** flow (Star Health, HDFC ERGO) on the same workflow.

| Doctor on rounds (mobile) | Insurance desk (desktop) |
|---|---|
| ![Rounds: one dictation split into patients](docs/screenshots/m03_rounds_split.png) | ![Desk queue with live deadlines](docs/screenshots/d01_queue.png) |

## Run it (one command)

```bash
docker compose up --build        # → http://localhost:3000
```

- Works fully **offline**: the built-in parser structures every dictation and splits rounds; no API key needed.
- Data (SQLite + uploaded documents) lives in the `claimvoice-data` volume and survives restarts. Log in as **admin → Admit / import → Reset demo** to put the 9 demo patients back.

### Demo logins (demo-grade, not production auth)

Open http://localhost:3000 and tap a quick-login button, or type:

| Username | Role | Password | Sign-off PIN |
|---|---|---|---|
| `dr.rao` | Doctor (General Medicine), reg. TSMC/2011/04471 | `demo123` | `1234` |
| `dr.srinivas` | Doctor (Cardiology), reg. TSMC/2006/02218 | `demo123` | `1234` |
| `dr.prasad` | Doctor (General Surgery), reg. TSMC/2009/03390 | `demo123` | `1234` |
| `swathi` | Arogya Mitra / insurance desk | `demo123` | — |
| `admin` | Admin (desk screens + demo reset) | `demo123` | — |

The role comes from the login (session cookie). Doctors dictate and sign off; only the desk sends to the payer; only admin resets the demo. All demo-only: fixed passwords, no lockout, no password reset, not Aadhaar eSign.

### Optional AI (Gemini, OpenAI-compatible API)

```bash
GEMINI_API_KEY=... docker compose up --build     # uses gemini-2.5-flash via
                                                 # https://generativelanguage.googleapis.com/v1beta/openai/
# or any OpenAI-compatible provider: OPENAI_API_KEY=... [OPENAI_BASE_URL=...] [OPENAI_MODEL=...]
```

- **Vertex AI** (billed to a Google Cloud project, e.g. free-trial credit): `CV_LLM_PROVIDER=vertex` plus a service-account key in `GCP_SA_KEY_JSON` (or the file named by `GOOGLE_APPLICATION_CREDENTIALS`); optional `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` (default `global`) and `CV_VERTEX_MODEL` (default `gemini-3.1-flash-lite`; if that model returns 404 it tries `CV_VERTEX_FALLBACK_MODELS`, default `gemini-3.5-flash-lite`). On 9 Dec 2026 `gemini-2.5-flash-lite` and `gemini-2.0-flash-lite` returned 404 ("not found or your project does not have access") for this project in every region tried, so the default moved to `gemini-3.1-flash-lite`, the cheapest model that answered. No `thinkingConfig` is sent: with `thinkingBudget: 0` the same 403 billing error came back. The project needs the Vertex AI API enabled and the service account the *Vertex AI User* role. Works in the app and in the evals; on any error the app falls back to the offline parser.
- `GEMINI_MODEL=gemini-2.5-flash-lite` for the cheaper model. The key is read from the environment only; it is never logged or written to disk.
- The AI structures notes and **splits rounds with the ward list as context** (names said after the findings, no "next", pronouns, going back to a patient). JSON mode, temperature 0, thinking off, 20 s timeout.
- Every response is cached on disk (`DATA_DIR/llm_cache.json`; evals use `app/evals/llm_cache.json`), so identical prompts never call twice. `CV_AI_OFF=1` forces the offline path; `CV_LLM_CACHE_ONLY=1` never calls the API.
- If the AI call fails (no credit, quota, timeout, bad JSON), ClaimVoice falls back to the offline parser and says so on screen.

Without Docker:

```bash
python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
uvicorn app.main:app --port 3000      # tests: pip install pytest && pytest -q
```

## The demo ward (one coherent story)

Nine invented patients at Sri Sai Multispeciality Hospital (demo), each at a different point of the PM-JAY or cashless journey so every stage and every deadline is on screen:

| Patient | Where they are | What it shows |
|---|---|---|
| Lakshmi Devi (card says *Laxmi*) | Admitted last night, verified, no admission note yet | Rounds dictation → pre-auth; name-mismatch fix; top-3 package + bed rules |
| Venkat Rao | Severe pneumonia in HDU, day 4 of 4 approved | Enhancement from a rounds sentence ("2 more days in HDU"), photo reminder |
| Ramesh Kumar | Star Health cashless, dengue, recovering; initial approval ₹30,000 | Final bill → deductions (non-payables, proportionate room rent, 10% co-pay) → patient share; 3 h discharge authorisation |
| Suresh Babu | Registered 41 h ago, not verified | 48 h pre-auth clock turning amber |
| Syed Imran | PTCA (MC011A2), payer query 70 min ago | 2-hour query reply, mapped to the standard query list |
| Kavitha Reddy | Lap appendicectomy yesterday | Discharge summary in NHA format + discharge pack (photo, feedback form, consent) |
| Padma Kumari | Discharged 12 days ago, no bill | Claim by day 15 (hard stop day 45) |
| Mohammed Rafi | ₹3,600 deducted (36%) | Review request drafted and routed to the CRC |
| Anjali Sharma | HDFC ERGO cashless, lap cholecystectomy, private room above the room-rent limit; TPA query 25 min ago | IRDAI-format cashless request PDF, email-ready reply to the TPA query (copy/download only), 1 h insurer clock |

## What it does, step by step

**Doctor (mobile-first, doctor login)**
1. **My patients**: each card says the one thing needed from the doctor ("Dictate the admission note", "Answer payer query · 2 h limit", "Day 4 of 4 approved · extend stay or discharge").
2. **Rounds mode**: dictate every patient in one go, in any order and any of the supported languages. With a key, the **AI splits the round using the ward list**; without one (or if it fails) the rules split it. Either way each part gets a confidence from what was actually heard: **high** = bed and name agree, **medium** = only one heard, **low** = none heard, a conflict, or a patient who already has a part. Findings that name nobody are **never attached to the previous patient**: they come back *Unassigned* and can't be saved until the doctor picks the patient. The check screen has **Move to patient**, **Merge with previous** and **Split here**; after saving, **Undo last save** reverts that save's notes, drafts and stage changes (refused if someone changed the case since) and is written to the audit trail.
3. **Admission note** with a live **"what the payer needs said"** checklist that ticks off while speaking; any gap can be filled by voice on its own.
4. **Extend stay**: extra days, HDU/ICU move or an added procedure; ClaimVoice computes the amount, writes the justification, reminds about the mandatory patient photo, allows one open enhancement at a time and **blocks it after discharge**.
5. **Answer query**: the reply is drafted from the doctor's words, mapped to the standard query list, attachments listed, uncovered points flagged.
6. **Discharge**: NHA-format summary (condition, medicines with the 15-day PM-JAY supply, follow-up), missing items flagged; the desk is told to add the discharge photo, feedback form and consent.
7. **Sign-off**: the treating doctor signs the pre-auth, each enhancement and the discharge summary with typed name, registration number and PIN. The desk can't mark the pre-auth ready, send the enhancement or update discharge without it; re-dictating or editing clears it. Sign-offs (name, reg. no., time) print on the PDFs and go into the audit trail.

**Insurance desk (desktop, `swathi` login)**
1. **Queue** grouped by stage with live countdowns: start pre-auth 48 h, query reply 2 h (max 2 queries), claim by day 15 with a hard stop at day 45, review within 15 days, payer decision windows; private insurer 1 h / 3 h.
2. **Beneficiary check** against a demo card registry (Aadhaar method recorded; inactive card blocked).
3. **Mismatch checks**: name vs card (one-click fix), age/gender vs card and vs dictation, inactive card, wallet balance, package gender, duplicate card, diagnosis vs package, date order, stay beyond approved days.
4. **Package**: top-3 suggestions with reasons and confidence, bed category with the per-day rate, days, amount; bed rules (ICU/HDU without a severity finding, ventilator not dictated, fixed-rate surgical packages).
5. **Documents**: per-package checklist (HBP 2022 + scheme photos and forms) with status *Uploaded / Filled from dictation / Said, not uploaded / Missing*, 2 MB per file.
6. **Pre-auth form** in TMS 2.0 section order, field edits logged, "Mark ready" blocked until everything is in.
7. **Send to TMS (simulated)** with the outcome picked by the desk or by built-in payer rules: approve, query, partial deduction, reject.
8. **Claim**: bill details, late-claim justification after day 15, claim blockers, outcome; **Review** request drafted and routed to CPD or CRC.
9. **Hand-offs**: pre-auth / discharge / claim **PDF packets** and **NHCX FHIR bundles** (workflow 12/13/15) per case; simulated TMS log.
10. **Private insurer / TPA cashless**: IRDAI-format *Request for cashless hospitalisation* PDF filled from the dictation (cost breakup, chronic-illness history, doctor and patient declarations); insurer 1 h decision and 3 h discharge-authorisation timers; approved amount vs final bill; final-bill breakup with **non-payables, proportionate room-rent deduction and co-pay**, and the **amount the patient pays at discharge**; an **email-ready reply** to TPA queries (To, Subject, body) to copy or download. ClaimVoice never sends email.
11. **Audit trail** of every login, dictation, sign-off, edit, upload, submission and undo with role and person.

### Screenshots (taken from the running app with `scripts/e2e_screenshots.py`, 9 Dec 2026)

| Doctor (mobile) | |
|---|---|
| Login ![](docs/screenshots/m00_login_mobile.png) | Doctor home ![](docs/screenshots/m01_doctor_home.png) |
| Rounds dictation ![](docs/screenshots/m02_rounds_dictation.png) | Split check with confidence legend ![](docs/screenshots/m03_rounds_split.png) |
| Unnamed findings left unassigned ![](docs/screenshots/m03b_rounds_unassigned.png) | Saved, with Undo last save ![](docs/screenshots/m04_rounds_saved.png) |
| Admission note + sign-off ![](docs/screenshots/m05_admission_saved.png) | Signed off ![](docs/screenshots/m05b_signed_off.png) |
| Enhancement (signed) ![](docs/screenshots/m06_enhancement.png) | Query reply ![](docs/screenshots/m07_query_reply.png) |
| Discharge summary (signed) ![](docs/screenshots/m08_discharge.png) | |

| Desk (desktop) | |
|---|---|
| Login ![](docs/screenshots/d00_login.png) | Queue ![](docs/screenshots/d01_queue.png) |
| Mismatch check ![](docs/screenshots/d02_mismatch.png) | Documents ![](docs/screenshots/d03_documents_before.png) |
| Pre-auth + package + sign-off ![](docs/screenshots/d04_preauth.png) | Query ![](docs/screenshots/d05_query.png) |
| Enhancement ![](docs/screenshots/d06_enhancement.png) | Claim ![](docs/screenshots/d07_claim.png) |
| Review request ![](docs/screenshots/d08_review.png) | Hand-offs ![](docs/screenshots/d09_handoffs.png) |
| TPA query → email reply ![](docs/screenshots/d13_tpa_query_email.png) | Final bill, deductions, patient share ![](docs/screenshots/d14_tpa_final_bill.png) |
| 3 h discharge authorisation ![](docs/screenshots/d15_tpa_discharge_auth_timer.png) | Audit trail ![](docs/screenshots/d10_audit.png) |
| Evals: rules vs AI ![](docs/screenshots/d12_evals.png) | Queue after the story ![](docs/screenshots/d11_queue_after.png) |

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
| AI structuring and rounds split | Optional (Gemini or any OpenAI-compatible API). Off without a key; offline parser always available as fallback. |
| Login, roles, sign-off | **Demo-grade**: fixed demo users, cookie sessions, PIN-confirmed sign-off. Not Aadhaar eSign or hospital SSO. |
| Private insurer / TPA | **Simulated** insurer decisions and authorisations. The IRDAI-format cashless request PDF and the email reply drafts are real files to download or copy; **nothing is sent**. Policy terms (sum insured, room-rent limit, co-pay) are invented demo values. |

## Evals (honest)

`python -m app.evals.generate && python -m app.evals.run` → `app/evals/results.json`, shown on the in-app **Evals** page. Add `CV_EVAL_AI=1` (with a key) for the AI column: it refuses to start above 300 uncached calls, caches every response, and stops at the first billing/quota error.

**Rules vs AI, held-out first** (cells: rules / AI):

| Data | Package top-1 | Package top-3 | Field extraction | Missing-info recall | Patient split (exact) | Patient assignment |
|---|---|---|---|---|---|---|
| Held-out v2 (new, never tuned on) (24 notes, 8 rounds) | 100.0% / not run | 100.0% / not run | 95.8% / not run | — / not run | 100.0% / not run | 100.0% / not run |
| Held-out v1 (16 notes; used for tuning in the previous pass) (16 notes) | 93.8% / not run | 93.8% / not run | 89.4% / not run | — / not run | — / not run | — / not run |
| Synthetic (generated; parser tuned on it) (169 notes, 32 rounds) | 99.4% / not run | 100.0% / not run | 100.0% / not run | 97.4% / not run | 100.0% / not run | 100.0% / not run |

**AI column:** empty. The Vertex AI API is now enabled and the service account has *Agent Platform User*, but every Gemini call on Vertex AI for project `gen-lang-client-0940266428` now returns **403 "Access requires an eligible paid billing account in a supported region"** (free-trial billing account). A few calls did succeed at about 10:00 IST on 9 Dec 2026 (one app structuring call on `gemini-3.1-flash-lite`, global), then the 403 started and kept coming back on retries across models and regions. The Gemini API key route still returns 402 (AI Studio prepayment credits depleted). The eval run stopped at the first 403: 1 call, rejected, nothing billed. Estimated cost of a full run (249 calls, ~1.2k input + ~0.4k output tokens each) on `gemini-3.1-flash-lite` at $0.25 / $1.50 per 1M tokens (third-party price trackers, Dec 2026): about US$0.22, roughly ₹20 at ₹90/$. To unblock: the billing account needs to be a paid (non-trial) account eligible for these models, which is an upgrade and was **not** done; or use another provider key with credit.

- Held-out v2 (24 single-patient notes + 8 rounds in ward shorthand, Hinglish and Telugu-English) was written on 9 Dec 2026 before this pass's parser changes and is never used to tune the parser. Caveat: the same team wrote it and the parser, and the rounds styles follow the brief (name said after the findings, no 'next', pronouns, returning to a patient, unnamed findings, bed/name conflict), so it is easier than real ward speech. On its first run 7 of 8 rounds were right; the bed/name-conflict case passes after a later general fix to the rounds rules. The single-patient notes were first scored in the run shown here.
- Held-out v1 (16 notes) was held out in the first build, then its misses were used to fix the parser, so it is no longer a clean held-out set.
- Synthetic notes come from app/evals/generate.py and the parser was tuned on them, so scores near 100% there say little about real use.
- No real patient data or audio anywhere. These evals test structuring, not speech recognition (Wispr Flow does the speech-to-text).

**Rules path by kind of dictation:**

| Set | Cases | Package top-1 | Package top-3 | Field extraction | Missing-info recall | Missing-info precision | Patient split (exact) | Patient assignment |
|---|---|---|---|---|---|---|---|---|
| english | 26 | 100.0% | 100.0% | 100.0% | — | — | — | — |
| hinglish | 26 | 100.0% | 100.0% | 100.0% | — | — | — | — |
| noisy | 26 | 100.0% | 100.0% | 99.3% | — | — | — | — |
| incomplete | 52 | 98.1% | 100.0% | 100.0% | 97.4% | 97.4% | — | — |
| shorthand | 13 | 100.0% | 100.0% | 100.0% | — | — | — | — |
| hinglish_colloquial | 13 | 100.0% | 100.0% | 100.0% | — | — | — | — |
| telugu | 13 | 100.0% | 100.0% | 100.0% | — | — | — | — |
| multi | 32 | — | — | — | — | — | 100.0% | 100.0% |
| held-out v1 | 16 | 93.8% | 93.8% | 89.4% | — | — | — | — |

| Failure mode | Seen | What the product does |
|---|---|---|
| Held-out: wrong package on top | 1 | Desk confirms the package from the top-3 or the full list before anything is sent; diagnosis-vs-package check warns. |
| Held-out: diagnosis wording not in the dictionary | 4 | Diagnosis shows as Missing; the doctor says it again in plain words or the desk types it. The AI path (with a key) handles wider wording. |
| Held-out: age/gender shorthand missed | 1 | Age and gender come from the registration record and the card when the note doesn't parse; the mismatch check still compares card vs record. |
| False missing | 6 | Doctor sees an item as not covered when it was said; harmless (one extra tap) but noted so wording can be added to the parser. |
| Missing not flagged | 2 | Payer rules still need the document upload; the desk checklist blocks 'ready to send' until every document is uploaded. |
| Package wrong top1 | 1 | Desk always confirms the package: top-3 shown with reasons; a wrong pick is one click to change, and the payer-rule check flags diagnosis/package mismatch before sending. |
| Los missed | 1 | Expected days default to 3 for per-day packages and are editable; flagged on the form. |

## Architecture

```
app/
  main.py        FastAPI API + static web app (port 3000)
  db.py          SQLite case store, audit log, uploads (DATA_DIR)
  engine.py      state machine, timers, package suggestions, bed rules, checklists, mismatch checks
  parser.py      offline structuring (English / Hinglish / Telugu-English words, numbers)
  llm.py         optional AI (Gemini / OpenAI-compatible): structuring + rounds split, cached, falls back to parser
  auth.py        demo logins, sessions, doctor sign-off check      tpa.py  cashless estimate, settlement, email drafts
  drafts.py      pre-auth, enhancement, query reply, discharge summary, review request
  rounds.py      multi-patient round splitter (AI first, rules fallback, deterministic confidence)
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
- Login and sign-off are demo-grade (fixed users, PIN); no hospital SSO, Aadhaar eSign or password management.
- The AI comparison column is empty. Vertex AI: API enabled and role granted, but calls return 403 "Access requires an eligible paid billing account in a supported region" (free-trial account). Gemini API key: 402 (AI Studio prepayment credits depleted). Nothing was upgraded. When a provider answers, run `CV_EVAL_AI=1 CV_LLM_PROVIDER=vertex python -m app.evals.run` (249 calls, cached, budget 300).
- TPA flow covers one query round, final bill and discharge authorisation; no reimbursement claims, no insurer-specific forms beyond the IRDAI standard layout.
- Earlier prototype video (old UI): https://youtu.be/FY8UTGbQN-k
