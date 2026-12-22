# ClaimVoice

**Guided Voice AI for Indian PM-JAY hospital claims — from bedside to insurance desk.**

ClaimVoice lets doctors and ward nurses speak patient notes, lab updates, and insurer questions in **English, Hinglish, Hindi, Telugu, or Tenglish**. It listens directly, shows your words live as you speak, checks fixed PM-JAY package rules, asks aloud for anything missing in the same language, reads report photos, and hands the insurance desk a complete Pre-Auth or Final Claim PDF with proofs attached.

<p align="center">
  <img src="docs/screenshots/home.png" width="210" alt="Today's Patients" />
  <img src="docs/screenshots/guided_case.png" width="210" alt="Guided Voice Capture" />
  <img src="docs/screenshots/ready_for_tms.png" width="210" alt="Ready for TMS" />
  <img src="docs/screenshots/nurse_ward.png" width="210" alt="Nurse Ward Rounds" />
</p>

## How it works

1. **Today's Patients** — See which PM-JAY patients need a doctor note, are missing a lab/scan, or are ready for the insurance desk. Tap **+ New Patient** (by voice or quick form), tap any card, or just say *"Open Suresh Babu"*.
2. **Step 1 · Guided Listening** — ClaimVoice tells the doctor what to cover (*diagnosis, symptoms, vitals, planned surgery*), shows words live as they speak, and ticks off each item in real time.
3. **Step 2 · Fill What's Missing** — Fixed PM-JAY rules match the package and spot missing items (like a WBC count). ClaimVoice asks aloud in the speaker's language — answer by voice or tap **Snap Report Photo** to let Gemini Vision read a lab/scan report directly.
4. **Step 3 · Spoken Read-Back & Confirm** — ClaimVoice shows a concise 4-row claim summary and reads back the key details for a spoken *"Yes, confirm"* (or *"Haan, confirm"*).
5. **Step 4 · Ready for TMS** — The insurance desk gets clinical & proof readiness checks, doctor sign-off, one-click **Download Pre-Auth / Final Claim PDF (with attached proof photos)**, one-tap **Copy TMS Fields** in portal order, and **Answer a TMS Query by Voice**.
6. **Nurse Ward Rounds** — Nurses speak multi-bed updates or ask *"who has fever?"* / *"Evariki jwaram undi?"* and hear the answer spoken aloud from live ward records.

## Architecture

- **AI layer (Google Gemini free tier):** Understands mixed-language speech directly, reads uploaded report photos, drafts concise natural replies in the speaker's language, and speaks them aloud via Gemini TTS.
- **Fixed rules layer (Python + SQLite):** Matches PM-JAY packages, checks required clinical items and impossible vital values, tracks workflow stages, and generates Pre-Auth, Discharge, Final Claim PDFs and NHCX bundles. The AI never guesses payer rules.
- **Mobile-first PWA:** Works cleanly on iPhone Safari, Android Chrome, and desktop browsers with no login wall for demos.

## Quick start

```bash
git clone https://github.com/prasshaa/claimvoice.git
cd claimvoice
./start.sh
```

Open `http://localhost:3000`.

### Enable live Voice AI (free Gemini key)

Save your Google AI Studio Gemini API key to `.secrets/gemini_free.key` (ignored by git) or export `GEMINI_API_KEY`, then run `./start.sh`. The green **Voice AI ready** indicator turns on automatically.

### Test on your phone (HTTPS microphone link)

Phone browsers require HTTPS for microphone access. Install `cloudflared` once (`brew install cloudflared` on macOS) and run:

```bash
./start.sh --phone
```

Open the temporary `https://....trycloudflare.com` URL on your phone, and optionally tap **Add to Home Screen**.

## Running tests

```bash
PYTHONPATH=. pytest -q
```

## Disclaimer

All sample patients, hospital names, doctor registration numbers, and PM-JAY IDs in this repository are fictional demo data. ClaimVoice is a portfolio prototype and does not connect to the live government TMS portal.
