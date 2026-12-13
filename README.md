# ClaimVoice: say it once, the claim writes itself

**Doctors and nurses dictate in plain English, Hinglish or Telugu-English (romanised Telugu mixed with English, as Wispr Flow types it); ClaimVoice turns it into the PM-JAY / insurer pre-auth, daily notes, query replies and discharge claim, and tells the insurance desk exactly what is still missing and by when.**

Built for the **India Runs on Voice** finale (Scaler × Wispr Flow), healthcare track. PM-JAY first (Telangana / HBP 2022 packages), plus a private insurer / TPA cashless flow on the same workflow.

| Doctor on rounds (phone): one dictation split per patient | Insurance desk: "Waiting on me", journey and turn per case |
|---|---|
| ![Rounds: one dictation split into patients](docs/screenshots/m03_rounds_split.png) | ![Desk home: Waiting on me, journey and turn per case](docs/screenshots/j01_desk_home_waiting_on_me.png) |

| Ward nurse: bedside sweep preview, nothing saved until confirmed | Doctor sees the nurse's alert |
|---|---|
| ![Nurse sweep preview](docs/screenshots/j12_nurse_sweep_preview.png) | ![Doctor sees a nurse alert](docs/screenshots/j16_doctor_sees_nurse_alert.png) |

## The problem

Hospital claims fail on paperwork, not on medicine. All numbers below are quoted from public sources (each link opens the source; caveats are stated):

- **Insurers paid only 71% of the amount claimed** in FY 2024-25; ₹18,521 cr (14%) was disallowed and ₹11,412 cr (8.6%) repudiated. Source: [IRDAI Annual Report 2024-25, Table I.29](https://irdai.gov.in/documents/37343/366637/%E0%A4%86%E0%A4%88%E0%A4%86%E0%A4%B0%E0%A4%A1%E0%A5%80%E0%A4%8F%E0%A4%86%E0%A4%88+%E0%A4%B5%E0%A4%BE%E0%A4%B0%E0%A5%8D%E0%A4%B7%E0%A4%BF%E0%A4%95+%E0%A4%B0%E0%A4%BF%E0%A4%AA%E0%A5%8B%E0%A4%B0%E0%A5%8D%E0%A4%9F+_+IRDAI+Annual+Report+2024-25.pdf/06f02832-66a3-6308-a16f-f46a6640fc93). ("Disallowed" is mostly policy-term cuts, not all hospital loss.)
- **60% of rejected PM-JAY pre-authorisations in Bihar were avoidable** (wrong package 24%, pre-auth started late 22%, queries ignored 13%), and **46% of rejected claims** failed on the hospital's own lapses (unanswered queries 14%, missing documents 9%, wrong package 6%, and others). Source: [CAG Report No. 4 of 2025 (Bihar), Tables 1.6 and 1.7](https://cag.gov.in/en/audit-report/download/124205). Bihar is one state's audit and mostly public hospitals; there is no published national PM-JAY rejection rate.
- **The scale:** 12.69 crore PM-JAY admissions worth ₹1.92 lakh crore through 37,413 hospitals (30 Jun 2026). Source: [PIB / MoHFW, 4 Aug 2026](https://www.pib.gov.in/newsite/erelcontent.aspx?relid=292673&reg=3&lang=1).

**Languages:** English, Hinglish and Telugu-English (romanised). Telugu **script** has a known miss: in held-out v3 (t06) a STEMI written in Telugu script was read as "Urinary tract infection" by the rules; the package was still right and a check warns the desk. First hospitals: AP, Telangana and Karnataka, 7,478 PM-JAY hospitals in total (Rajya Sabha Q2035, 1 Mar 2025).

## The user

A **20–150-bed private hospital** that treats PM-JAY or insurance patients. Three people share one case:

| Who | Their pain today | What ClaimVoice does for them |
|---|---|---|
| **Doctor** (on rounds, phone) | Writes the same admission note, package justification and discharge summary again for the payer | Dictates once (Wispr Flow types into the box); the pre-auth, notes and discharge summary are drafted; one PIN sign-off |
| **Ward nurse** | Vitals and medicines on paper, claim documents (TPR chart, drug chart) found missing at discharge | Dictates a bedside sweep for several beds; charts build themselves; abnormal values alert the doctor |
| **Insurance desk (Arogya Mitra)** | Chases missing items, tracks 48 h / 2 h / day-15 deadlines in a notebook | One "Waiting on me" list across all cases, nearest deadline first, with the missing-item checklist per package |

New to the screens? Each one now opens with a one-line "what this is for / who uses it" note, and there are short walkthrough videos per role in [`docs/walkthroughs/`](docs/walkthroughs/README.md).

## What we built ourselves on top of the APIs

The AI and the speech tool are small, replaceable parts. The product is the logic around them (about 7,600 lines of Python plus the web app and 115 automated tests, all written for this event):

- **Rules engine for every dictation**: ICD / package matching, speech clean-up (numbers said as words, "no wait / nahi / kaadu" self-corrections, dictation typos), field extraction and a per-package **"what the payer needs said" checklist**.
- **PM-JAY package and checklist logic**: HBP 2022 package rates and document lists, the 100/50/25% multiple-procedure ladder, bed-rate maths, implants, 48 h pre-auth / 2 h query / day-15 claim deadlines, LAMA / DAMA / death packs, arbitration, and a private TPA flow.
- **Role model**: doctor, nurse, desk and admin; the nurse can chart but cannot sign or send; doctors sign with name, registration number and PIN; one task list per role ("Waiting on me") and hand-off notices.
- **Nurse ward-round parser**: one bedside dictation for several beds, split per patient; temperature, pulse, BP, SpO2, sugar and medicines with "no wait" corrections; editable preview, abnormal-vitals alert (an alert only, never clinical advice).
- **Rounds splitter**: one doctor dictation into per-patient notes using the ward list.
- **Command bar** (Ctrl/⌘+K, English / Hinglish / Telugu-English): open a patient, start rounds, add a note, send, approve and sign, undo, plus **read-only ward questions** ("how many patients are under me", "any fever or alerts", "which claims are due today") answered from saved data only.
- **PDF and FHIR generation**: TMS-order pre-auth, enhancement and claim packets as PDFs; NHCX-style FHIR bundles.
- **Evals and fuzz harness**: generated and held-out dictation sets, rules vs AI vs hybrid scoring, endpoint fuzzing and double-click tests (`app/evals/`, `scripts/robustness.py`, `scripts/edge_cases.py`).
- **Offline fallback**: the whole product works with no key and no internet.

**What comes from others:** **Wispr Flow** turns speech into text on the user's own device and types it into ClaimVoice's text boxes (ClaimVoice never records audio). **Gemini** (`gemini-3.1-flash-lite`) is an optional assist: it can word a diagnosis, read Hindi/Telugu words and split a round, but every AI answer is checked against the dictated words and the checklist always comes from our rules.

## How it works by voice, end to end

1. **Desk** registers the patient and checks PM-JAY eligibility (simulated registry).
2. **Doctor** opens the case and dictates the admission note with Wispr Flow; ClaimVoice structures it, suggests the package with reasons, and shows the **missing-item chips** (what the payer reads for). The doctor fills the gaps by voice and signs with a PIN. The pre-auth goes to the desk.
3. **Desk** reviews and sends the pre-auth (the TMS reply is simulated); a 48 h timer runs.
4. **Nurse** dictates the bedside sweep ("Bed 2 Suresh Babu, temp 101.4, pulse 104, no wait 102 …"); previews and confirms; charts build; a high temperature alerts the doctor.
5. **Doctor** dictates rounds for the whole ward in one go and, at discharge, the discharge summary; signs.
6. **Desk** gets the discharge pack, the claim packet and deadline timers, answers any payer query by dictation, and files by day 15 (simulated).

Every step is also reachable by typing. Nothing is saved from a dictation until the person confirms it.

## If voice or AI fails

- **Wispr Flow or the microphone fails:** every dictation box is a plain text box. Type or paste the same words and the same flow runs.
- **No AI key, no internet, or Gemini is slow or down:** **rules-only mode** does everything: structuring, package suggestion, checklists, rounds, nurse parsing, commands and ward questions. The AI call times out after **6 s** and the app then stays on the rules for a **45 s** cool-down instead of making every click wait. The header chip says **AI offline · rules only**; no error screen appears.
- **Refresh in the middle of typing:** you stay logged in on the same screen and unsaved dictation text is kept for the tab. A reset forgets it.
- **Wrong patient, bed or an unclear sentence:** a plain-language message, a "didn't catch that" card with tappable examples, or a preview where the person fixes the patient before anything is saved.
- **Reset between demo runs:** admin, or `./start.sh --reset`.

Tested: see `scripts/edge_cases.py` (empty and one-word dictations, Hinglish-only, wrong bed or name, double submits, nurse trying to send, AI failure and timeout, reset).

## What is simulated (honest list)

- **TMS / payer decisions, NHCX, insurer and TPA portals:** simulated; references start with `SIM-`. We produce the files a desk would copy into TMS; nothing is sent.
- **Beneficiary check (BIS / Aadhaar), hospital system (HIS) import:** a small demo registry and a CSV paste.
- **Login and sign-off:** demo-grade (fixed users, PIN). Not Aadhaar eSign or hospital SSO.
- **Package master:** 13 real HBP 2022 packages and 10 demo implants, not the full list.
- **Nurse features:** vitals and medicine intervals (4 h / 8 h) and flag thresholds are demo defaults, not clinical protocol; no real nurse has used them yet.
- **Speech-to-text:** done by Wispr Flow outside ClaimVoice; we have not built a recorder.
- **Not yet tried with real users;** all measurements below are on synthetic dictations written for the evals.

The in-app **What's simulated** page lists the same.

## Quick start (3 commands)

```bash
git clone https://github.com/prasshaa/claimvoice && cd claimvoice
./start.sh --reset --no-ai          # macOS / Linux; Windows: start.bat. Needs Python 3.10+
# open http://localhost:3000 and tap a quick-login button (password demo123, sign-off PIN 1234)
```

Logins: `swathi` (desk), `dr.rao` (doctor), `sister.lakshmi` (nurse), `admin`. Remove `--no-ai` and add a Gemini key only if you want the AI assist.

## Test results (rules only, AI off, measured 13 Dec 2026 on a fresh clone)

| Check | Result |
|---|---|
| Automated tests (`pytest tests`) | **115 passed** |
| Messy dictations: dev set / held-out | **66/66** / **16/16** |
| Command bar: dev / held-out | **42/42** / **15/15** |
| Fuzz: every endpoint with odd inputs | **0 problems in 2,568 requests** |
| Double-click on 10 actions | **0 duplicates** |
| Reset demo / slowest reply (rules path) | 0.07 s / 0.06 s |
| Rules vs AI on held-out Telugu/Hindi field extraction | rules 54.8%, hybrid 97.6% (the AI earns its place here; details below) |

Details, sets and caveats: `docs/ROBUSTNESS.md`, `docs/GAP_AUDIT.md`, and the **Evals** page in the app.

---

# Details

## One workflow, three people (12 Dec 2026, evening)

Every case follows the same six steps, for PM-JAY and private TPA alike, and every screen says **whose turn it is**:

| Step | What happens | Who |
|---|---|---|
| 1 | Arrival & registration | Desk |
| 2 | Admission note dictated and signed | Doctor |
| 3 | Pre-auth within 48 h; query replies in 2 h | Desk |
| 4 | Treatment & daily rounds; vitals and medicines | Doctor + **nurse** |
| 5 | Discharge: the doctor dictates and signs, then the desk builds the pack (private: final bill + 3 h authorisation) | Doctor, then desk |
| 6 | Claim by day 15; queries, settlement, rejection, resubmission | Desk |

* **Journey bar on every case**: the six steps (done / current), whose turn it is (Doctor, Nurse, Desk, Payer simulated), the next action with its deadline timer and a **Go →** jump, what else is waiting, and the hand-off notices for that case.
* **Waiting on me** is each role's home: a prioritised list across all cases, ordered by deadline, saying exactly what to do and why. Doctor: notes to dictate, sign-offs, rounds, discharges, nurse alerts. Nurse: vitals and medicines due, charts missing. Desk: registration, pre-auth, queries, packs, claims.
* **Hand-off notices** appear when a case moves to another role (“Pre-auth pack ready, sent to desk”, “Nurse alert: …”, “Discharge pack: summary signed, sent to desk”).
* **Ward nurse** (`sister.lakshmi`): dictates bedside vitals (TPR, BP, SpO2, sugar) and medicines for one bed or a **bedside sweep** across beds, in English, Hinglish or Telugu-English, with “no wait” corrections; the preview is editable and nothing is saved until confirmed. Entries build the **TPR chart, drug chart and nursing notes** on the case; they are listed as claim documents (HBP 2022 / TMS file) and flagged when missing before discharge or claim, but never block a claim. Abnormal vitals raise a visible **alert for the doctor (an alert only, ClaimVoice gives no clinical advice)**. A nurse can't sign off, send to the payer or change a claim.
* Voice: “what's waiting on me”, “next task”, and for the nurse “chart bed 4: temp 99 pulse 88”, “start sweep”.

Defaults taken while building (all easy to change): vitals due every 4 h and medicine rounds every 8 h (a nurse task appears within 1 h of due); flag thresholds are shown in the app; nursing documents are *soft* claim documents (flagged, never blocking); only the treating doctor acknowledges an alert; nurses can read every case; one task list per role (admin can look at any role).

## Finale criteria → what to look at

| Criterion (weight) | Features | Evidence |
|---|---|---|
| **Build depth** (50%): logic, data and fallbacks beyond the APIs | Rules parser for every dictation (ICD/package match, HBP 2022 checklists, 100/50/25 ladder, bed-rate maths, PM-JAY/TPA deadlines, LAMA/DAMA/death packs, arbitration); speech clean-up (numbers as words, "no wait / nahi / kaadu" self-corrections, dictation typos); rounds splitter; AI only assists, validated against the text | `docs/GAP_AUDIT.md` (70 items: 49 working, 11 simulated, 1 partial), Evals page (held-out field accuracy, rules vs AI vs hybrid), 115 tests |
| **Live reliability** (20%) | Plain-sentence errors, nothing half-saved, double-click replay, catch-all for the unexpected, 6 s AI timeout + 45 s cool-down + rules fallback, AI status chip, one-command start, reset in under 0.1 s | `docs/ROBUSTNESS.md`: fuzz 482 problems in 2,401 requests → 0 in 2,568; double-click duplicates 2 → 0; messy dictations 41/66 → 66/66 (held-out 12/16 → 16/16) |
| **Voice-first flow** (15%) | Command bar on every screen (Ctrl/⌘+K) in English, Hinglish, Telugu-English: open, rounds, next, reply to query, approve and sign (PIN), discharge, extend, note, send, pending, undo, help; dictation + "Structure & check" + confirm on every desk free-text field | Voice coverage **77%** of the 44 core steps (doctor 87%, nurse 80%, desk 68%) on About/Evals; commands 42/42 dev, 14/15 held-out first run; `docs/screenshots/v*.png` |
| **User fit for voice** (15%) | Doctor on rounds dictates one round for the whole ward; desk works mostly by typing but every reason/justification/reply is dictation-first; "Doctor said: …" shows how a correction was read | Walkthrough video, `MENTOR_GUIDE.md`, Try-it-yourself panel |
| Round 2 (investor jury): problem and market, edge and moat, technical depth, risks | Problem and payer rules in the sections below; moat = payer-rule engine + dictation→claim data; risks and what's simulated listed in the app | Sections below, *What's simulated* page |
| Best UX / Best Use of Voice | Command bar + confirm-before-save, phone-first doctor screens, deadlines first | Screenshots `v01`–`v12`, video |

## Run it (one command)

```bash
./start.sh                       # macOS / Linux: venv, install, seed the demo, open the browser → http://localhost:3000
start.bat                        # Windows
docker compose up --build        # or Docker → http://localhost:3000
```

`./start.sh --reset` gives a fresh demo ward, `--no-ai` forces rules only, `--no-browser` skips opening a tab, `PORT=3005` picks another port (it also moves to the next free port by itself). If `.secrets/gemini_free.key` (or `.secrets/gemini.key`) exists, the AI assist turns on automatically (key never printed); otherwise it runs the offline rules path. Needs Python 3.10+ (`brew install python@3.12` on a Mac with only the system Python). Mentors: see **[MENTOR_GUIDE.md](MENTOR_GUIDE.md)** or the **Try it yourself** button in the app.

- Works fully **offline**: the built-in parser structures every dictation and splits rounds; no API key needed.
- Data (SQLite + uploaded documents) lives in the `claimvoice-data` volume and survives restarts. Log in as **admin → Admit / import → Reset demo** to put the 9 demo patients back.

### Demo logins (demo-grade, not production auth)

Open http://localhost:3000 and tap a quick-login button, or type:

| Username | Role | Password | Sign-off PIN |
|---|---|---|---|
| `dr.rao` | Doctor (General Medicine), reg. TSMC/2011/04471 | `demo123` | `1234` |
| `dr.srinivas` | Doctor (Cardiology), reg. TSMC/2006/02218 | `demo123` | `1234` |
| `dr.prasad` | Doctor (General Surgery), reg. TSMC/2009/03390 | `demo123` | `1234` |
| `sister.lakshmi` | Ward nurse (vitals, medicines, nursing charts; can't sign or send) | `demo123` | — |
| `swathi` | Arogya Mitra / insurance desk | `demo123` | — |
| `admin` | Admin (desk screens + demo reset) | `demo123` | — |

The role comes from the login (session cookie). Doctors dictate and sign off; nurses chart vitals and medicines; only the desk sends to the payer; only admin resets the demo. All demo-only: fixed passwords, no lockout, no password reset, not Aadhaar eSign.

### Optional AI (Gemini, OpenAI-compatible API)

```bash
GEMINI_API_KEY=... docker compose up --build     # Gemini API key (free-tier "AQ." keys work): rules + AI assist,
                                                 # model gemini-3.1-flash-lite, native generateContent
# or any OpenAI-compatible provider: OPENAI_API_KEY=... [OPENAI_BASE_URL=...] [OPENAI_MODEL=...]
```

- **Vertex AI** (billed to a Google Cloud project, e.g. free-trial credit): `CV_LLM_PROVIDER=vertex` plus a service-account key in `GCP_SA_KEY_JSON` (or the file named by `GOOGLE_APPLICATION_CREDENTIALS`); optional `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` (default `global`) and `CV_VERTEX_MODEL` (default `gemini-3.1-flash-lite`; if that model returns 404 it tries `CV_VERTEX_FALLBACK_MODELS`, default `gemini-3.5-flash-lite`). On 9 Dec 2026 `gemini-2.5-flash-lite` and `gemini-2.0-flash-lite` returned 404 ("not found or your project does not have access") for this project in every region tried, so the default moved to `gemini-3.1-flash-lite`, the cheapest model that answered. No `thinkingConfig` is sent: with `thinkingBudget: 0` the same 403 billing error came back. The project needs the Vertex AI API enabled and the service account the *Vertex AI User* role. Works in the app and in the evals; on any error the app falls back to the offline parser.
- **Gemini API key, including the new `AQ.` keys** (e.g. a free-tier key): `CV_LLM_PROVIDER=gemini` and either `GEMINI_API_KEY=...` or `CV_GEMINI_KEY_FILE=/path/to/key` (a file with the key on one line). It calls the native `generateContent` endpoint with the `x-goog-api-key` header (the `?key=` parameter also works; `Authorization: Bearer` does not for `AQ.` keys). Default model `gemini-3.1-flash-lite`. `CV_AI_MIN_INTERVAL` (seconds between calls) and `CV_AI_429_RETRIES` keep it under free-tier limits (about 15 requests/minute, 500/day for flash-lite); a per-minute 429 is retried with backoff, a daily-quota 429 stops. Keys are read from the environment or the key file only; `.secrets/` is gitignored and keys are never logged.
- `GEMINI_MODEL=gemini-2.5-flash-lite` only works where that model is available; on these projects it returned 404.
- **Hybrid, one path.** With a key the app runs *rules first, AI as an assist*: the rules parser structures every note; the AI only supplies (a) the diagnosis wording when the rules found no diagnosis or theirs matches no package, (b) age/sex the rules missed (the age must appear in the text), (c) vitals, labs and room type the rules missed, only when those numbers/words are in the dictation. History, plan, stay and procedure stay with the rules. **The "what the payer needs said" checklist always comes from the rules**, so the AI can never mark an item present that the rules found missing. The AI also **splits rounds with the ward list as context** (names said after the findings, no "next", pronouns, going back to a patient), with the rules split as fallback. JSON mode, temperature 0, thinking off. In the app a call that is slow or rate-limited fails fast (6 s timeout, no retry after a timeout, one short retry after a connection error or 5xx) and the rules answer; after a failure the app stays on rules for 45 s (`CV_AI_COOLDOWN`) instead of making every click wait; the evals use patient retries instead (`CV_AI_BATCH=1`). The demo ward is always built by the rules (Reset demo makes no AI calls). The header chip says **AI assist on**, **AI offline · rules only** (the last call failed; it retries after the cool-down) or **AI off · rules only** (no key), and refreshes every 20 s.
- Every response is cached on disk (`DATA_DIR/llm_cache.json`; evals use `app/evals/llm_cache.json`), so identical prompts never call twice. `CV_AI_OFF=1` forces the offline path; `CV_LLM_CACHE_ONLY=1` never calls the API.
- If the AI call fails (no credit, quota, timeout, bad JSON), ClaimVoice falls back to the offline parser and says so on screen.

Without Docker:

```bash
python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
uvicorn app.main:app --port 3000      # tests: pip install pytest && pytest -q
```

With the AI assist and a key file (never commit it; `.secrets/` is gitignored):

```bash
mkdir -p .secrets && printf '%s' 'YOUR_KEY' > .secrets/gemini.key
CV_LLM_PROVIDER=gemini CV_GEMINI_KEY_FILE=.secrets/gemini.key CV_AI_MIN_INTERVAL=4.5 uvicorn app.main:app --port 3000
```

### Test it yourself (about 15 minutes, any order)

Reset first: log in as `admin` → **Admit / import → Reset demo**.

0. **One patient, all six steps** (desk `swathi` → doctor `dr.rao` → desk → nurse `sister.lakshmi` → doctor → desk): follow the numbered walk in `MENTOR_GUIDE.md` (or the *Try it yourself* panel), using Suresh Babu in Bed 2.
1. **Doctor on rounds** (`dr.rao`, phone-sized window): *Start rounds* → *Use sample* → **Split** → check the four parts and their confidence → **Save all** → open Lakshmi Devi → sign off with reg. `TSMC/2011/04471`, PIN `1234`. Try the unnamed-findings case: paste `Next patient, platelets 40000, no bleeding, this is Ramesh in bed 4. Next. Sugar 300 again, vomiting twice, continue insulin.` → the second part stays *Unassigned* until you pick a patient.
2. **Desk, PM-JAY** (`swathi`): Queue → Lakshmi Devi → *Overview* fix the name → *Documents* upload the missing ones (any image) → *Pre-auth* confirm the package → **Mark ready** → pick *Approve* → **Send** (simulated). Then Syed Imran (query reply), Venkat Rao (enhancement), Kavitha Reddy (discharge pack + claim), Mohammed Rafi (review request).
3. **Multiple procedures** (`swathi`, then `dr.prasad`): *Admit / import* → register *Ramulu Goud, 50, M*, treating doctor *Dr. M. Prasad*, card `PMJAY-TS-2208-6671` → verify. As `dr.prasad` dictate on the pre-auth: `50 year old male, gall stones with biliary colic 3 months, USG multiple calculi and a thickened appendix. Plan laparoscopic cholecystectomy with appendicectomy in the same sitting, stay 3 days.` As `swathi` on *Pre-auth*: package `SG039C`, tick `SG017B` → **Confirm** → lines show ₹31,100 × 100% + ₹20,000 × 50% = ₹41,100. To see the refusal, pick package `MG059A` (a medical package) with `SG017B` ticked → *medical and surgical packages cannot be booked together*.
4. **Desk, private TPA** (`swathi`): Anjali Sharma → *Cashless · TPA* → **Draft email reply** to the TPA query → *Queries* → send the reply (approve). Ramesh Kumar → *Cashless · TPA* → edit the final bill → **Save** (deductions and patient share) → *Discharge & claim* (as `dr.rao` sign the discharge summary first) → update discharge → **Send final bill** → **Simulate discharge authorisation** → record the patient's share (mode + receipt) → **Simulate insurer settlement**. Policy terms can be edited on the same tab before the final bill goes out.
5. **Admin** (`admin`): *Admit / import* (single patient or HIS CSV), *Evals* (rules vs AI vs hybrid), *What's simulated*, *Reset demo*.

6. **Off the happy path** (`swathi`, *More actions* tab on any case; the new demo cards `PMJAY-TS-9000-0001…0016` give you 16 more beneficiaries): cancel a registration (before pre-auth) or a pre-auth (until discharge); request an **SHA exception** for a medical + surgical pair (simulated decision, approval covers only the requested codes); add an **implant** (sticker + invoice added to the claim documents, capped at the demo ceiling) or a **separate, later surgery**; **resubmit** a changed package while the patient is in treatment (the doctor re-signs with the PIN); on a discharge pick *LAMA / DAMA / death / referred* (each needs its own stage, date and documents); after a claim rejection or upheld review file **arbitration**; on a private case denied cashless, build the **reimbursement pack** (private TPA). Leave a registered PM-JAY case untouched for 48 h (or shift the clock as `scripts/gap_audit.py` does) and it is auto-cancelled with an audit entry.

Automated: `pip install pytest && pytest -q` (115 API tests, offline); `python scripts/robustness.py http://localhost:3400 out.json [--heldout]` runs the off-script set (messy dictations, commands, OpenAPI fuzz, double-clicks; server with `CV_AI_OFF=1`), `python scripts/robustness_report.py …` regenerates `docs/ROBUSTNESS.md`; `python scripts/nursing_eval.py http://localhost:3400 out.json [--heldout]` runs the ward-nurse set; `python scripts/e2e_journey.py http://localhost:3400 docs/screenshots` clicks ONE patient through all six steps with four logins (`CHROME=/usr/bin/google-chrome`); `python scripts/e2e_voice_screenshots.py http://localhost:3113 docs/screenshots [ai-down-url]` clicks the voice layer; `python scripts/gap_audit.py` re-runs the 70-item audit against throw-away servers (`DATA_DIR=/tmp/aud CV_AI_OFF=1 PYTHONPATH=.`, then `python scripts/gap_audit_report.py docs/gap_audit_before.json <after.json>` regenerates `docs/GAP_AUDIT.md`); `python scripts/e2e_screenshots.py http://localhost:3000` and `python scripts/e2e_gap_screenshots.py http://localhost:3000` click the whole story in a browser (Playwright; on this box set `CHROME=/usr/bin/google-chrome`) and save the screenshots; `python scripts/demo_video.py http://localhost:3000 docs/claimvoice_walkthrough.mp4` records the walkthrough (one patient, six steps, four logins).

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
4. **Package**: top-3 suggestions with reasons and confidence, bed category with the per-day rate, days, amount; bed rules (ICU/HDU without a severity finding, ventilator not dictated, fixed-rate surgical packages). **More than one procedure in the same OT session**: tick the extra surgical packages; PM-JAY pays the costliest at 100%, the 2nd at 50%, the 3rd and later at 25% (HBP 2.2 multiple-procedure rule). Medical + surgical together is refused (exceptional cases need an SHA request outside ClaimVoice), and so is a second medical package (one per admission). The per-line rate, share and payable amount print on the pre-auth form, the PDF and the FHIR line items, and every extra package's documents join the checklist. For a private insurer each procedure is listed at its rate and settled against the itemised bill.
5. **Documents**: per-package checklist (HBP 2022 + scheme photos and forms) with status *Uploaded / Filled from dictation / Said, not uploaded / Missing*, 2 MB per file.
6. **Pre-auth form** in TMS 2.0 section order, field edits logged, "Mark ready" blocked until everything is in.
7. **Send to TMS (simulated)** with the outcome picked by the desk or by built-in payer rules: approve, query, partial deduction, reject.
8. **Claim**: bill details, late-claim justification after day 15, claim blockers, outcome; **Review** request drafted and routed to CPD or CRC.
9. **Hand-offs**: pre-auth / discharge / claim **PDF packets** and **NHCX FHIR bundles** (workflow 12/13/15) per case; simulated TMS log.
10. **Private insurer / TPA cashless, end to end**: register with the policy card → policy check → **policy terms** from the schedule (TPA, sum insured, balance, room-rent limit, room taken, co-pay) → IRDAI-format *Request for cashless hospitalisation* PDF filled from the dictation (the estimate is frozen when sent) → insurer decision within 1 h (initial approval / query / denial) → **email-ready reply** to TPA queries (copy or download; ClaimVoice never sends email) → **interim enhancement** raises the authorised amount → discharge → final-bill breakup with **non-payables, proportionate room-rent deduction and co-pay**, and the **amount the patient pays at discharge** → final bill sent, insurer's **3 h discharge authorisation** → desk records the **patient's share collected** (mode + receipt) → **insurer settlement** to the hospital (simulated UTR; balance sum insured reduced). A denied cashless request shows the reimbursement route. Every insurer step is simulated and labelled.
11. **Off the happy path** (*More actions* tab): cancel registration / pre-auth (TMS 2.2 / 2.4) and the 48 h auto-cancel; resubmission during treatment (doctor re-signs); SHA exception for medical + surgical; add-on implants; separate staged surgeries; DRG items listed; LAMA / DAMA / death / referred discharge packs; arbitration after an upheld review; private cashless: day-care flag, 24-hour stay rule, reimbursement pack after a denial. All payer, SHA and arbitration decisions are **simulated** and labelled.
12. **Audit trail** of every login, dictation, sign-off, edit, upload, submission and undo with role and person.

### Screenshots: one patient, six steps (`scripts/e2e_journey.py`, 12 Dec 2026)

| Step | Screenshot |
|---|---|
| Desk home: Waiting on me, journey and turn per case | ![](docs/screenshots/j01_desk_home_waiting_on_me.png) |
| 1 · Desk's turn (journey bar on the case) | ![](docs/screenshots/j02_step1_desk_turn.png) |
| 2 · Doctor home, then the doctor's turn | ![](docs/screenshots/j04_doctor_home_waiting_on_me.png) ![](docs/screenshots/j05_step2_doctor_turn.png) |
| 3 · Pre-auth, 48 h | ![](docs/screenshots/j08_step3_preauth_48h.png) |
| 4 · Nurse home, sweep dictation, split preview, patient charts | ![](docs/screenshots/j10_nurse_home_waiting_on_me.png) ![](docs/screenshots/j12_nurse_sweep_preview.png) ![](docs/screenshots/j14_nurse_patient_charts.png) |
| 4/5 · Doctor sees the nurse's alert | ![](docs/screenshots/j15_doctor_home_with_nurse_alert.png) ![](docs/screenshots/j16_doctor_sees_nurse_alert.png) |
| 5/6 · Desk builds the pack; claim with the nursing documents | ![](docs/screenshots/j18_step5_desk_builds_pack.png) ![](docs/screenshots/j19_step6_claim_with_nursing_docs.png) |
| Private TPA: same six steps | ![](docs/screenshots/j21_private_tpa_journey.png) |
| Voice: “what's waiting on me”; Try-it panel with the story | ![](docs/screenshots/j24_voice_whats_waiting_on_me.png) ![](docs/screenshots/j25_try_panel_one_patient_story.png) |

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
| 3 h discharge authorisation ![](docs/screenshots/d15_tpa_discharge_auth_timer.png) | Patient share collected, insurer settled ![](docs/screenshots/d16_tpa_settled.png) |
| Two procedures, one OT session (100% + 50%) ![](docs/screenshots/d04b_multi_package.png) | Audit trail ![](docs/screenshots/d10_audit.png) |
| Evals: rules vs AI vs hybrid ![](docs/screenshots/d12_evals.png) | Queue after the story ![](docs/screenshots/d11_queue_after.png) |

| Admin (desktop) | |
|---|---|
| Admit / HIS import / reset demo ![](docs/screenshots/a01_admin_admit_import.png) | What's simulated ![](docs/screenshots/a02_whats_simulated.png) |

| Gap-audit additions (desk, `scripts/e2e_gap_screenshots.py`) | |
|---|---|
| Cancel registration ![](docs/screenshots/g01_cancel_registration.png) | SHA exception requested ![](docs/screenshots/g02_exception_requested.png) |
| Exception approved (simulated) ![](docs/screenshots/g03_exception_approved.png) | Implants, staged surgery, DRG ![](docs/screenshots/g04_implants_staged_drg.png) |
| Resubmission waiting for the doctor ![](docs/screenshots/g05_resubmission_waiting_signature.png) | Doctor signs the resubmission ![](docs/screenshots/g06_doctor_signs_resubmission.png) |
| Death discharge: stage, date, documents ![](docs/screenshots/g07_discharge_death.png) | Resubmission approved (simulated) ![](docs/screenshots/g08_resubmission_approved.png) |
| Private: 24-hour stay rule ![](docs/screenshots/g09_private_24h_rule.png) | Reimbursement pack after denial ![](docs/screenshots/g10_reimbursement_pack.png) |
| Arbitration filed ![](docs/screenshots/g11_arbitration_filed.png) | |

**Walkthrough video (145 s, silent with captions, current UI):** [docs/claimvoice_walkthrough.mp4](docs/claimvoice_walkthrough.mp4), recorded from the running app with `scripts/demo_video.py` (offline parser; every payer response in it is simulated).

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
| AI structuring and rounds split | Optional hybrid assist (Gemini or any OpenAI-compatible API). Off without a key; the rules parser runs first either way and is the fallback; the missing-info checklist always comes from the rules. |
| Login, roles, sign-off | **Demo-grade**: fixed demo users, cookie sessions, PIN-confirmed sign-off. Not Aadhaar eSign or hospital SSO. |
| Private insurer / TPA | **Simulated** insurer decisions, enhancement approvals, discharge authorisations and settlements (UTR numbers start with `SIM-`). The IRDAI-format cashless request PDF and the email reply drafts are real files to download or copy; **nothing is sent**. Policy terms are typed by the desk or default to invented demo values. Patient-share collection is a record only; ClaimVoice takes no money. |
| Multiple packages | **Real rules** (HBP 2.2 / TMS 2.8: 100/50/25% for surgical packages in one OT session; no medical + surgical unless the SHA approves an exception; one medical package; add-on implants at 100% outside the ladder). Only the 13 demo packages and 10 demo implants (ceilings are demo values). The **SHA exception decision, staged-surgery approvals, resubmission decisions and arbitration** are **simulated**. Each separate surgery getting its own 100/50/25 ladder is a labelled assumption. |

## Voice commands and off-script robustness (12 Dec 2026)

**Command bar** (top of every screen, `Ctrl/⌘+K` or `/`; Wispr Flow types into it). Rules first, AI fallback only when the rules find nothing (and only patients from the ward list). Commands that change a claim ask first; signing asks for the PIN.

| Intent | Examples (English · Hinglish · Telugu-English) |
|---|---|
| Open a patient | “open bed 4”, “show Ramesh's case”, “bed 4 kholo”, “Ramesh case chupinchu” |
| Rounds / walk the list | “start rounds”, “next patient”, “agla patient”, “previous” |
| Reply to a query | “reply to query for Syed Imran: ECG attached, troponin positive” (opens it with the words filled in) |
| Sign | “approve and sign bed 12” → PIN |
| Discharge / extend / note | “mark discharged”, “bed 9 do din aur”, “extend stay for bed 9 by 2 days”, “note for bed 9: SpO2 94” |
| Send / mark ready | “send pre-auth”, “claim pampu”, “ready kar do” (confirm first) |
| What's waiting on me / next task | “what's waiting on me”, “what's pending today”, “aaj kya pending hai”, “next task”, “agla kaam” |
| Nurse | “chart bed 4: temp 99 pulse 88 BP 110/70”, “start sweep” |
| Ward questions (read-only, answered from the saved cases, role-aware) | “how many patients are under me”, “mere kitne patient hain”, “any fever”, “koi alert hai”, “which claims are due today”, “deadlines”, “how many claims are pending”, “kitne claims pending hain”. The answer card lists tappable patient links. |
| Not understood | An info card (not an error): “I can open patients, answer ward questions, add notes, start rounds… Try:” with 3–4 tappable examples for your role. |
| Go to a tab / page | “open documents”, “go to evals”, “queue” |
| Undo / help / log out | “undo”, “venakki”, “help” |

**Desk dictation.** Query replies, enhancement and exception justifications, discharge summaries, cancel and late reasons, resubmission grounds, and a note on any action are dictation boxes with **🎙 Structure & check**: the words are tidied, key facts pulled out (cancel category, days, bed, findings, medicines, follow-up), gaps flagged, corrections shown as “Doctor said: …”, and nothing is saved until you pick *Use this*, *Keep my words* or *Cancel*.

**Voice coverage: 34 of 44 core steps (77%)** can be done by voice (doctor 13/15, nurse 8/10, desk 13/19). Still manual: picking a patient for an unassigned rounds part, registering a patient, the beneficiary check, the name fix, uploads, the package confirm, TPA final-bill amounts. Before this work about 12/33 (36%) had a structured dictation step and there were no commands.

**Robustness** (`docs/ROBUSTNESS.md`, rules path with AI off, fresh demo per run):

| Measure | Before | After |
|---|---|---|
| Messy dictations, dev (66) | 41/66 | **66/66** |
| Messy dictations, held-out (16, written before the fixes) | 12/16 | **16/16** |
| Command bar, dev (42) / held-out (15) | no command bar | **42/42** / **15/15** (14/15 on the first run) |
| Fuzz, every endpoint with odd inputs | 482 problems in 2,401 requests (28 HTTP 500, 28 dropped connections, 426 unreadable errors) | **0 in 2,568** |
| Double-clicks on 10 actions | 2 duplicates (rounds save, register) | **0** |
| Slowest reply / Reset demo | 0.04 s / 0.04 s | 0.06 s / 0.06 s |
| **Ward nurse** dictations, dev (24) / held-out (12) | n/a | **24/24** / **12/12** (first run 19/24 and 9/12; see `docs/ROBUSTNESS.md`) |
| Nurse "what's waiting" / "next task" commands (13 phrasings × 3 roles) | n/a | **39/39** (33/39 first run) |
| Nurse-role fuzz (every POST, odd inputs) | n/a | **0 problems in 572 requests**; every non-charting action refused with a plain sentence |

## Gap audit (10-11 Dec 2026)

An independent audit of 70 items (doctor, desk, admin; PM-JAY and private TPA; deadlines, rejection, resubmission, second query, transfer / death / LAMA, package change, enhancement, day-care, duplicate patient, wrong patient on rounds, offline / AI down) was run against the running app. Full table with evidence: [docs/GAP_AUDIT.md](docs/GAP_AUDIT.md) (`docs/gap_audit.json`).

| Status | Before | After |
|---|---|---|
| Working | 33 | 49 |
| Simulated (labelled) | 7 | 11 |
| Partial | 11 | 1 |
| Missing | 10 | 0 |
| Out of scope | 9 | 9 |

The one Partial: romanised Telugu-English notes offline (rules only) still miss some fields such as age; the AI assist covers them (hybrid 97.6% of fields vs rules 54.8% on the held-out set). I did not tune the parser on held-out data.

## Evals (honest)

`python -m app.evals.generate && python -m app.evals.run` → `app/evals/results.json`, shown on the in-app **Evals** page. Add `CV_EVAL_AI=1` (with a key) for the AI column: it refuses to start above 300 uncached calls, caches every response, and stops at the first billing/quota error.

**Rules vs AI vs hybrid, held-out first** (9 Dec 2026, Gemini API free-tier key, `gemini-3.1-flash-lite`; hybrid is the app's path with a key and is scored from the cached AI answers, no extra calls):

| Data | Package top-1 R / AI / **H** | Package top-3 R / AI / **H** | Field extraction R / AI / **H** | Missing-info recall R / AI / **H** | Missing-info precision R / AI / **H** | Rounds split (exact) R / AI / **H** |
|---|---|---|---|---|---|---|
| Held-out v2 (24 notes, 8 rounds; never tuned on) | 100 / 100 / **100** | 100 / 100 / **100** | 95.8 / 100 / **100** | — | — | 100 / 100 / **100** |
| Held-out v3: Telugu & Hindi (14 notes, 4 in Telugu / Devanagari script; never tuned on) | 100 / 92.9 / **100** | 100 / 100 / **100** | 54.8 / 100 / **97.6** | — | — | — |
| Held-out v1 (16 notes; used for tuning earlier) | 93.8 / 93.8 / **100** | 93.8 / 100 / **100** | 89.4 / 100 / **100** | — | — | — |
| Synthetic (169 notes, 32 rounds; rules tuned on it) | 99.4 / 99.4 / **99.4** | 100 / 100 / **100** | 100 / 100 / **100** | 97.4 / 81.8 / **97.4** | 92.6 / 96.9 / **92.6** | 100 / 100 / **100** |

Patient assignment in rounds is 100% for all three wherever rounds exist. All AI eval runs so far: 265 calls (257 successful, 8 retried after timeouts), 0 HTTP 429, 0 failures, 0 fallbacks to rules, average latency 5.0 s per call (4.5 s throttle between calls), 231,799 input + 107,477 output tokens. Free tier: ₹0 charged (at list prices it would be about US$0.22).

What the numbers say:
- **Hybrid is never worse than rules on any metric here and is the best or tied-best everywhere except missing-info precision.** It keeps the rules' missing-info recall (97.4%) instead of the AI's 81.8%, on purpose: a missed item costs a payer query, a false flag costs the doctor one extra sentence.
- **Telugu / Hindi is where the AI earns its place**: the rules read age and sex from romanised Telugu/Hindi and native script badly (field extraction 54.8%); AI and hybrid get 100% / 97.6%. Package choice was already right with rules (100%).
- AI wins carried into hybrid: diagnosis wording and kin terms the rules dictionary misses (held-out v2 v03, v11, v24; held-out v1 h08, where the rules suggested no package).
- AI losses that hybrid avoids: AI writes a history or room type the doctor never said (s004, s020, s065, s009, s094), dropping missing-info recall; AI ranks dengue MG004A above acute febrile illness MG001A for "viral fever" notes (held-out v1 h12, held-out v3 h03). Hybrid keeps the rules' package ranking because the rules' diagnosis matched a package.
- Hybrid's one miss: held-out v3 t06 (STEMI dictated in Telugu script): the rules read the diagnosis as "Urinary tract infection" and, because that matches a package, hybrid keeps it instead of the AI's correct STEMI. The package top-1 is still right (MC011A2) and the diagnosis-vs-package check warns the desk. Not tuned away, because v3 is a held-out set.

- Held-out v2 (24 single-patient notes + 8 rounds in ward shorthand, Hinglish and Telugu-English) was written on 9 Dec 2026 before this pass's parser changes and is never used to tune the parser. Caveat: the same team wrote it and the parser, and the rounds styles follow the brief (name said after the findings, no 'next', pronouns, returning to a patient, unnamed findings, bed/name conflict), so it is easier than real ward speech. On its first run 7 of 8 rounds were right; the bed/name-conflict case passes after a later general fix to the rounds rules. The single-patient notes were first scored in the run shown here.
- Held-out v3 (14 Telugu-English, Telugu-script, Hindi and Devanagari notes) was written on 9 Dec 2026 before any tuning and has not been used to change the parser or the hybrid rules. Same caveat: written by the same team, so easier than real ward speech.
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
  speech.py      speech clean-up before the rules: numbers as words, "no wait / nahi / kaadu" corrections, dictation typos
  commands.py    voice command bar (rules first, AI fallback limited to the ward list)
  structure.py   "Structure & check" dry run for desk free text (reasons, justifications, replies, summaries)
  coverage.py    voice coverage metric (33 core steps)
  simulate.py    simulated TMS submissions and payer decisions
  exports.py     TMS-style PDF packets, NHCX-style FHIR bundles
  packages.py    HBP 2022 packages, documents, bed rates     scheme.py  PM-JAY + private rules, standard queries
  journey.py     six-step journey, per-role task lists, hand-offs
  nursing.py     nurse dictation parser, TPR/drug charts, alert flags
  bis.py         demo beneficiary registry                   seed.py    the demo ward
  evals/         generator, held-out notes, runner, results
  static/        index.html, app.js, styles.css (no build step)
```

State machine: registered → verified → pre-auth ready → pre-auth sent → (query ↔ reply, max 2) → approved / in treatment (enhancements) → discharged → claim sent → (query) → approved / part-paid / rejected → review → paid.

## Not done yet

- Nurse and journey: the nurse features were built in one evening and are tested by the API tests, the nurse dictation set and one scripted browser run only; no real nurse has used them, there is no shift hand-over, no barcode or order integration, and the vitals/medicine intervals (4 h / 8 h) and flag thresholds are demo defaults, not clinical protocol.
- No live integrations (TMS, NHCX gateway, BIS, HIS, insurer/TPA portals): all hand-offs are files or simulated calls.
- Only 13 packages and 10 demo implants; Telangana-style rules; no package-master import UI. Out of scope: new-born registration, eRUPI vouchers, cyclic procedures, patient-liability / hybrid cases, other states' variants, real speech-to-text.
- Login and sign-off are demo-grade (fixed users, PIN); no hospital SSO, Aadhaar eSign or password management.
- AI evals ran on a free-tier Gemini API key (`gemini-3.1-flash-lite`). Vertex AI is still refused with 403 (paid billing account required); nothing was upgraded.
- TPA flow: insurer-specific forms beyond the IRDAI standard layout and the actual insurer reimbursement settlement are not built (the reimbursement document pack and its timer are; the grievance / Ombudsman route is guidance only).
- Earlier prototype video (old UI): https://youtu.be/FY8UTGbQN-k
