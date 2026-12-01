# ClaimVoice: say it once, the claim writes itself

**A voice-first claim co-pilot for Indian hospitals.** The treating doctor speaks the clinical picture at the bedside in the code-mixed way doctors actually talk (Hinglish, Telugu-English), using **Wispr Flow** dictation. A live **"Say these"** checklist shows what this insurer needs for this diagnosis. ClaimVoice turns the dictation into the cashless pre-auth draft the insurer or PM-JAY expects, shows how sure it is about every field, and flags what the insurer will query **before** the form is sent. The insurance desk reviews and approves. The same voice flow covers the insurer's queries and the discharge summary.

Built for the **India Runs on Voice** hackathon (Scaler × Wispr Flow), theme: healthcare access.

▶ **Demo video (2:45):** https://youtu.be/FY8UTGbQN-k

![Today's patients: the ward list with insurer and claim status](docs/ward.png)

## The problem

Cashless hospital claims in India stall on paperwork:

- In FY 2024-25 insurers paid **87.5% of health claims by count but only 71.14% of the rupees claimed**. 29.51 lakh claims worth ₹11,412 crore were rejected and ₹18,521 crore was deducted. (IRDAI Annual Report 2024-25)
- **6 in 10** claimants in a LocalCircles survey waited **6 to 48 hours** for discharge approval, though IRDAI's master circular (May 2024) expects pre-auth decisions within **1 hour** and discharge authorisation within **3 hours**.
- The loop repeats every day: the insurer raises a query, the desk chases a busy doctor, and the doctor types a justification hours later at a shared PC.

The clinical reasoning already exists. Doctors say it out loud on rounds. Nobody writes it down in the shape the insurer reads.

## One claim journey, three stages

| Stage | What it is | Who receives it |
|---|---|---|
| **1 · Pre-auth** | The approval request sent at admission. The doctor's dictation fills it. | PM-JAY reviewer (via the Arogyamitra desk and scheme portal) or the insurer / TPA |
| **2 · Insurer questions** (query / enhancement) | The reply when the payer asks for more information, or the stay needs more days, ICU or a higher estimate | Same payer |
| **3 · Discharge** (summary + final bill) | Needed to settle the claim. ClaimVoice drafts the summary; the final bill comes from the hospital's billing system. | Same payer, with the final bill |

## What the prototype does (one core flow, end to end)

1. **Today's patients**: 5 seeded demo patients across **PM-JAY**, **Star Health** and **HDFC ERGO**, each with a suspected diagnosis and a plain-language claim status (*New*, *Needs attention*, *Ready to approve*, *Sent to insurer*, *Reply ready*, *Discharge ready*).
2. **Speak**:
   - **Primary: Wispr Flow.** The dictate card says *"Hold Fn to dictate with Wispr Flow · Hinglish & Telugu-English welcome"*. Click the box, hold the Flow hotkey (Fn on Mac by default) and speak mixed-language naturally; Flow types it in.
   - **Fallback: browser mic** (Web Speech API, Chrome/Edge), tucked under *"No Wispr Flow? Use the browser mic"*. It hears **one language per session**: *English (India) / Hindi + English / Telugu + English* (default Hindi + English). The Hindi and Telugu modes usually still catch English medical words, but the browser mic does **not** handle free code-switching. Use Wispr Flow for that.
3. **"Say these" doctor guide**: beside the dictate box, a checklist for this patient's insurer and suspected diagnosis: diagnosis, history, vitals (BP, pulse, SpO2), diagnosis-specific evidence (e.g. GRBS and ketones for DKA, platelets and NS1 for dengue, ECG and troponin for MI), planned treatment, medicines, room and why, expected days and estimated cost. Items **tick off live** as the text arrives (a debounced check runs the same parser on the server), so the doctor doesn't have to remember the list.
4. **Create claim** produces the pre-auth draft (the claim draft): provisional diagnosis, ICD-10, duration and history, vitals, key investigations, planned procedure, room type, expected length of stay, estimated cost, medical-necessity justification and medicines mentioned.
   - Every field has plain labels and a small **confidence dot** (green = heard clearly, amber = inferred, red = missing or a problem).
   - Technical detail (the words each field came from, the original dictation, the history/audit trail and the dot legend) is folded into a collapsible **Details** section.
5. **Needs your attention: what the insurer will query**, listed at the top of the draft:
   - **Missing** items, from a checklist from a hard-coded payer requirements map (`app/data.py`) plus diagnosis evidence.
   - **Did you mean…?** for misheard drug names (e.g. "metaformin" → *Metformin*), fixed with one tap on **Use Metformin**.
   - **Impossible values** highlighted (SpO2 140%, BP 80/120, platelets in the wrong unit).
   - **Contradictions**: ICU care dictated but room type is General ward; SpO2 below 90% in a general ward.
6. **Fix by voice**: tap **Say it** on a missing item (or **Say it again** on a contradiction or impossible value). The dictate box shows *"Just say: …"*; speak only that item and tap **Create claim**; it is merged into the draft.
7. **Desk approves**: **Approve & send to insurer** unlocks only when nothing needs attention (*"Nothing missing. Ready for the insurance desk."*). The case is marked *Sent to insurer* with an audit trail (IST timestamps), and it can be printed or saved as a PDF.
8. **Step 2, Insurer questions** (query / enhancement): a sample payer query is shown (editable). The doctor dictates the answer, taps **Create reply**, and ClaimVoice drafts the reply with recipient, subject, supporting findings and any extra days or revised estimate.
9. **Step 3, Discharge**: dictate the hospital course, tap **Create discharge summary** and get a structured summary (diagnosis, treatment, condition, discharge medicines, follow-up) for the final claim.

![Patient page: Wispr Flow dictate box with the Say these checklist ticking off](docs/guide.png)

![Claim draft with Needs your attention: Use Metformin, ICU vs general ward, missing ketones](docs/preauth.png)

![All fixed by voice, approved and sent to the insurer](docs/approved.png)

| Step 2 · Insurer questions | Step 3 · Discharge | Mobile |
|---|---|---|
| ![Reply to the insurer's question drafted from the doctor's voice answer](docs/query.png) | ![Discharge summary](docs/discharge.png) | ![Patient page on a phone](docs/mobile.png) |

## Try it in 60 seconds

```bash
git clone https://github.com/prasshaa/claimvoice && cd claimvoice
docker compose up --build
# open http://localhost:3000   (use Chrome or Edge for the live mic)
```

No `.env` and no keys are needed. The app runs fully offline with the rule-based parser and shows a small *"Offline mode · AI key not set"* chip in the top bar (hover it for details).

### Demo steps

1. Open **Lakshmi Devi (PM-JAY)**. Note the three-step progress bar (**Pre-auth → Insurer questions → Discharge**) and the **Say these** list for suspected DKA.
2. Click the Wispr Flow box, hold Fn and say the sample below in Hinglish, or tap **Try a sample**. Watch the list tick off; *ketones* stays unticked.
3. Tap **Create claim**. Under **Needs your attention** you'll see *Did you mean Metformin?*, the **ICU vs general ward** contradiction, and *Missing: Urine/serum ketones result*.
4. Tap **Use Metformin**. Tap **Say it** next to the ketones item, say *"urine ketones positive"* and tap **Create claim**. Tap **Say it again** on the ICU item, say *"admit in ICU"* and tap **Create claim**.
5. *Nothing missing* appears and the button unlocks. Tap **Approve & send to insurer**.
6. Open step **2 · Insurer questions**, tap **Try a sample** and **Create reply**.
7. Open step **3 · Discharge**, tap **Try a sample** and **Create discharge summary**.

### Sample dictation (Hinglish)

> 54 year old female, known diabetic on metaformin for 10 years. Sugar bahut high, GRBS 486, vomiting since 2 days. BP 100/70, pulse 112, SpO2 97 percent, temperature 98.6. Diagnosis diabetic ketoacidosis. Plan insulin infusion and IV fluids, needs ICU monitoring for 3 days. Admit in general ward. Estimated cost 65 thousand.

More to try with Wispr Flow: *"bukhar since 4 days, NS1 positive, platelets 42000…"* (dengue) or *"daggu, jwaram, SpO2 88 percent…"* (pneumonia, Telugu terms). With the browser mic in **Hindi + English** mode, Chrome returns Devanagari, e.g. *"मरीज़ को ४ दिन से बुखार है, प्लेटलेट्स 42000, बीपी 110/70"*, and the parser maps common Hindi and Telugu-script medical words and numerals.

## Run without Docker

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --port 3000
pytest -q          # end-to-end API tests of the core flow
```

## Environment variables (all optional)

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | *(empty)* | When set, structuring uses an LLM with a strict JSON schema at temperature 0. When empty, the offline parser is used. |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Any OpenAI-compatible endpoint (e.g. Azure OpenAI or a self-hosted model in an Indian region). |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model name. |

Copy `.env.example` to `.env` to set them. Never commit `.env`.

## Architecture

```
Browser (vanilla JS, no build step)
  ├─ Text box ← Wispr Flow (primary: mixed Hinglish / Telugu-English) ─┐
  ├─ Web Speech API fallback (ONE language per session: en-IN / hi-IN / te-IN) ┤
  ├─ "Say these" guide ◄─ debounced POST /guide on every input          │
  └──────────────────────────────────────────────────────────────────────┴─► POST /structure · /query · /discharge
FastAPI (Python 3.12, port 3000)
  ├─ Structuring engine
  │    ├─ LLM path: OpenAI-compatible Chat Completions, json_schema strict, temperature 0
  │    └─ Offline path: app/parser.py, regex + medical dictionary
  │         (Hinglish: "sugar bahut high", "bukhar", "pet dard"; Telugu: "jwaram", "daggu", "kadupu noppi";
  │          Devanagari and Telugu script and numerals; lakh/thousand/hazaar/velu amounts)
  ├─ Doctor guide: app/guide.py (payer + suspected diagnosis + stage → "Say these" items, ticked by the parser)
  ├─ Checks (run on BOTH paths): app/checks.py
  │    missing items (payer map + diagnosis evidence) · impossible values · contradictions
  └─ In-memory case store + audit trail (demo; no database, no real patient data)
```

| Endpoint | What it does |
|---|---|
| `GET /api/config` | Whether AI is on, plus the offline-mode note |
| `GET /api/patients` · `GET /api/patients/{id}` | Ward list and case |
| `POST /api/patients/{id}/structure` | `{text, lang, item?}`: full dictation, or one missing item merged into the draft |
| `POST /api/patients/{id}/apply-suggestion` | Accept a "Did you mean…?" correction |
| `POST /api/patients/{id}/edit` | Desk corrects a field by hand |
| `POST /api/patients/{id}/approve` | Desk approval (409 until every *Needs your attention* item is cleared) |
| `POST /api/patients/{id}/guide` | `{text, stage}`: live "Say these" checklist coverage (preauth / query / discharge) |
| `POST /api/patients/{id}/query` | Stage 2: query / enhancement reply from dictation |
| `POST /api/patients/{id}/discharge` | Stage 3: discharge summary from dictation |

If the LLM call fails (network, quota), the app falls back to the offline parser and says so on screen, so the demo never breaks.

## Where Wispr Flow fits

Wispr Flow is the **mixed-language voice layer**. Indian doctors switch between English and Hindi or Telugu mid-sentence ("sugar bahut high, GRBS 486, needs ICU"). The browser's Web Speech API takes one language per session, so it cannot follow that. Flow can: it is system-wide dictation that types wherever the cursor is, so the doctor clicks ClaimVoice's dictation box, holds Fn and speaks. ClaimVoice then does the claim work: the Say-these guide, structuring and checks. The browser mic stays as a single-language fallback for devices without Flow. Wispr's developer API is invite-only today; with access, Flow could be embedded directly.

## Honest limits

- The payer requirements map is **illustrative**: it encodes typical pre-auth needs, not an official checklist from PM-JAY, Star Health or HDFC ERGO. A pilot would load each payer's actual forms.
- The offline parser handles the demo vocabulary (about 17 diagnoses, common vitals and labs, about 25 drugs). It is a safety net, not a medical NLP system.
- The browser mic (Web Speech API) hears one language per session and does not follow code-switching; it streams audio to Google's servers and is not available in Firefox. Mixed-language dictation relies on Wispr Flow. Production would add an India-hosted ASR.
- Stage 2 uses a sample payer query; real queries arrive on payer portals, and there is no live integration.
- The output is a draft for the doctor and desk to review. ClaimVoice never invents findings and never sends anything on its own.
- Demo data only. No real patient information.

## Built by

**Vedula Prathyusha**, product manager. She took a multi-agent AI product to production at Arintra, raising the automation rate from 80% to 91%, and was a PM at MiQ.

MIT licensed.
