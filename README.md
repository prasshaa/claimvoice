# ClaimVoice: say it once, the claim writes itself

**A voice-first pre-authorisation co-pilot for Indian hospitals.** The treating doctor speaks the clinical picture at the bedside, in English, Hindi, Telugu or the code-mixed way doctors actually talk. ClaimVoice turns it into the cashless pre-auth draft the insurer or PM-JAY expects, shows how sure it is about every field, and flags what the insurer will query **before** the form is sent. The insurance desk reviews and approves.

Built for the **India Runs on Voice** hackathon (Scaler × Wispr Flow), theme: healthcare access.

![Ward list](docs/ward.png)

## The problem

Cashless hospital claims in India stall on paperwork:

- In FY 2024-25 insurers paid **87.5% of health claims by count but only 71.14% of the rupees claimed**. 29.51 lakh claims worth ₹11,412 crore were rejected and ₹18,521 crore was deducted. (IRDAI Annual Report 2024-25)
- **6 in 10** claimants in a LocalCircles survey waited **6 to 48 hours** for discharge approval, though IRDAI's master circular (May 2024) expects pre-auth decisions within **1 hour** and discharge authorisation within **3 hours**.
- The loop repeats every day: the insurer raises a query, the desk chases a busy doctor, and the doctor types a justification hours later at a shared PC.

The clinical reasoning already exists. Doctors say it out loud on rounds. Nobody writes it down in the shape the insurer reads.

## What the prototype does (one core flow, end to end)

1. **Ward list**: 5 seeded demo patients across **PM-JAY**, **Star Health** and **HDFC ERGO**.
2. **Speak**: a big mic button uses the browser **Web Speech API** for live transcription, with a language toggle: **English (India) `en-IN`, Hindi `hi-IN`, Telugu `te-IN`**. A plain text box sits under it so **Wispr Flow** (or any system dictation) works too.
3. **Structure it**: produces the pre-auth draft: provisional diagnosis, ICD-10, duration and history, vitals, key investigations, planned procedure, room type, expected length of stay, estimated cost, medical-necessity justification, medicines mentioned.
   - Every field has a **confidence colour**: green = heard clearly, amber = inferred, red = missing or a problem, plus the words it was heard from.
   - The **original dictation** is shown alongside as the audit trail.
4. **Catch what the insurer will query**:
   - **Missing items** checklist from a hard-coded payer requirements map (`app/data.py`) plus diagnosis-specific evidence (e.g. DKA needs ketones and blood sugar; dengue needs platelets and NS1).
   - **Did you mean…?** chips for misheard drug names (e.g. "metaformin" → *Metformin*).
   - **Impossible values** flagged red (SpO2 140%, BP 80/120, platelets in the wrong unit).
   - **Contradictions** (dictation says ICU care but room type is General ward; SpO2 below 90% in a general ward).
5. **Fix by voice**: tap **🎤 Dictate** on a missing item (or **Re-dictate** on a red flag) and speak only that item; it is merged into the draft.
6. **Desk approves**: approval unlocks only when nothing is missing and there are no red flags. The case is marked *Pre-auth sent* with an audit trail, and it can be printed or saved as a PDF.
7. **Discharge summary** (bonus): dictate the hospital course and get a structured discharge summary.

![Pre-auth draft](docs/preauth.png)

## Try it in 60 seconds

```bash
git clone https://github.com/prasshaa/claimvoice && cd claimvoice
docker compose up --build
# open http://localhost:3000   (use Chrome or Edge for the live mic)
```

No `.env` and no keys are needed. The app runs fully offline with the rule-based parser and shows the banner *"AI key not set, using offline parser"*.

### Demo steps

1. Open **Lakshmi Devi (PM-JAY)**.
2. Tap the mic (English, Hindi or Telugu) and say the sample below, or tap **Load sample dictation**.
3. Tap **Structure it**. You'll see the *Did you mean Metformin?* chip, a red **ICU vs General ward** contradiction, and **Urine/serum ketones result** under Missing items.
4. Tap **Yes, Metformin**. Tap **🎤 Dictate** next to the ketones item and say *"urine ketones positive"*. Tap **Re-dictate** on the contradiction and say *"admit in ICU"*.
5. The approve button unlocks. Tap **Desk: approve and send pre-auth**.
6. Optional: open the **Discharge summary** tab, load the sample and draft it.

### Sample dictation (Hinglish)

> 54 year old female, known diabetic on metaformin for 10 years. Sugar bahut high, GRBS 486, vomiting since 2 days. BP 100/70, pulse 112, SpO2 97 percent, temperature 98.6. Diagnosis diabetic ketoacidosis. Plan insulin infusion and IV fluids, needs ICU monitoring for 3 days. Admit in general ward. Estimated cost 65 thousand.

More to try: *"bukhar since 4 days, NS1 positive, platelets 42000…"* (dengue), *"daggu, jwaram, SpO2 88 percent…"* (pneumonia, Telugu terms), or speak in Hindi with the हिन्दी toggle: *"मरीज़ को ४ दिन से बुखार है, प्लेटलेट्स 42000, बीपी 110/70…"*.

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
  ├─ Web Speech API (en-IN / hi-IN / te-IN)  ─┐
  └─ Text box (Wispr Flow / any dictation)  ──┴─► POST /api/patients/{id}/structure
FastAPI (Python 3.12, port 3000)
  ├─ Structuring engine
  │    ├─ LLM path: OpenAI-compatible Chat Completions, json_schema strict, temperature 0
  │    └─ Offline path: app/parser.py, regex + medical dictionary
  │         (Hinglish: "sugar bahut high", "bukhar", "pet dard"; Telugu: "jwaram", "daggu", "kadupu noppi";
  │          Devanagari and Telugu script and numerals; lakh/thousand/hazaar/velu amounts)
  ├─ Checks (run on BOTH paths): app/checks.py
  │    missing items (payer map + diagnosis evidence) · impossible values · contradictions
  └─ In-memory case store + audit trail (demo; no database, no real patient data)
```

| Endpoint | What it does |
|---|---|
| `GET /api/config` | Whether AI is on, plus the offline banner text |
| `GET /api/patients` · `GET /api/patients/{id}` | Ward list and case |
| `POST /api/patients/{id}/structure` | `{text, lang, item?}`: full dictation, or one missing item merged into the draft |
| `POST /api/patients/{id}/apply-suggestion` | Accept a "Did you mean…?" correction |
| `POST /api/patients/{id}/edit` | Desk corrects a field by hand |
| `POST /api/patients/{id}/approve` | Desk approval (409 until missing items and red flags are cleared) |
| `POST /api/patients/{id}/discharge` | Discharge summary from dictation |

If the LLM call fails (network, quota), the app falls back to the offline parser and says so on screen, so the demo never breaks.

## Where Wispr Flow fits

Wispr Flow is system-wide dictation: it types wherever the cursor is. ClaimVoice's dictation box is a plain `<textarea>`, so a doctor running Flow on a laptop or phone can click it and speak in Hinglish or Telugu-English. Flow handles the speech-to-text, and ClaimVoice does the claim structuring and checks. The built-in Web Speech mic is there for devices without Flow. Wispr's developer API is invite-only today; with access, Flow could become the default speech layer inside the app.

## Honest limits

- The payer requirements map is **illustrative**: it encodes typical pre-auth needs, not an official checklist from PM-JAY, Star Health or HDFC ERGO. A pilot would load each payer's actual forms.
- The offline parser handles the demo vocabulary (about 17 diagnoses, common vitals and labs, about 25 drugs). It is a safety net, not a medical NLP system.
- Chrome's Web Speech API streams audio to Google's servers and is not available in Firefox. Production would use an India-hosted ASR.
- The output is a draft for the doctor and desk to review. ClaimVoice never invents findings and never sends anything on its own.
- Demo data only. No real patient information.

## Built by

**Vedula Prathyusha**, product manager. She took a multi-agent AI product to production at Arintra (healthcare revenue-cycle automation, raising the automation rate from 80% to 91%) and was a PM at MiQ.

MIT licensed.
