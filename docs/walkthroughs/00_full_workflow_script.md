# ClaimVoice: full workflow walkthrough, presenter script

Local rehearsal video (kept on the presenter's machine, not in this repository). This is the script it follows.
Use it to rehearse: say each line at the timestamp shown. The on-screen action is in *italics*.

Logins (password `demo123`, doctor PIN `1234`): desk `swathi`, doctor `dr.rao`, nurse `sister.lakshmi`, admin `admin`. Start with `./start.sh --reset --no-ai`.
Payer and TMS replies in the app are **simulated** (SIM- references). The opening footage is **illustrative**.

## 0:00 · The problem today (illustrative footage)

- **0:00** The treatment is over. But the family is still waiting, for the insurance claim.
- **0:05** On rounds, the doctor says what he sees, mixing Hindi or Telugu with English. A nurse writes it on a paper case sheet.
- **0:14** Later, the desk reads that handwriting and types it into the portal, again.
- **0:19** Then the insurer sends a query. The desk calls the doctor, and waits.
- **0:24** At discharge, it is all typed again. Then come the cuts, or a rejection.

## 0:29 · Why it matters (sourced stats)

- **0:29** IRDAI reports ₹18,521 crore cut from claims in FY 2024-25.
- **0:39** In Bihar, the CAG found 46% of rejected claims were due to hospital-side lapses, like missing documents.
- **0:47** And there are 37,413 PM-JAY hospitals.

## 0:53 · What ClaimVoice is and solves

- **0:53** Hi, I'm Prathyusha. This is ClaimVoice. Voice-first clinical documentation for insured inpatients, that comes out claim-ready.
- **1:03** With ClaimVoice, staff say it once, and it comes out as complete, claim-ready documentation.
- **1:10** Three people use it: the insurance desk, the doctor and the ward nurse.

## 1:16 · Step 1 · Desk (swathi): case opens after TMS verification

- **1:16** *(desk logs in as swathi)* Step one. Suresh arrives for a planned surgery. The desk verifies him in the government portal, TMS, then opens his case here.
- **1:26** *(open Suresh Babu → journey bar)* She opens Suresh Babu. The journey bar shows six steps, whose turn it is, and the deadline clock.
- **1:33** *(Eligibility card → verify)* She confirms his PM-JAY card. Now the case is handed to the doctor.

## 1:37 · Step 2 · Doctor (dr.rao): admission note, checklist, package, sign-off

- **1:37** Step two. The doctor, Dr. Rao, logs in.
- **1:40** *(open Suresh → dictate admission note (Wispr Flow))* Doctors and nurses speak with Wispr Flow, which types what they say into any box.
- **1:46** *(live checklist)* As he speaks, the checklist ticks off what the PM-JAY payer needs to hear.
- **1:51** *(Save admission note → package SG017B, missing items)* He saves. ClaimVoice suggests the package, a laparoscopic appendicectomy. And it shows anything still missing, to fill by voice.
- **2:01** *(sign with reg. no. + PIN 1234)* He signs with his registration number and pin. Nothing reaches the desk unsigned.

## 2:06 · Step 3 · Desk (swathi): pre-auth form, documents, send (simulated)

- **2:06** Step three. Back to Swathi.
- **2:08** *(Pre-auth tab (TMS layout, PDF))* The pre-auth form is already filled in the TMS layout, from the doctor's own words.
- **2:14** *(Confirm package → Documents tab, upload)* She confirms the package and uploads the required documents. Red means missing, green means done.
- **2:21** *(Mark ready → simulated reply 'approve' → Send to TMS)* 'Ready to send' only unlocks when nothing is missing. The payer's reply is simulated in this demo, so I pick 'approve', and send.

## 2:31 · Step 4 · Nurse (sister.lakshmi): bedside sweep, 'no wait' correction, fever alert, charts

- **2:31** Step four. Suresh is now in the ward, so the nurse, Sister Lakshmi, logs in.
- **2:36** *(Bedside sweep → dictate two beds)* She opens the bedside sweep and dictates two beds in one go. Notice how she corrects herself. Pulse 104, no wait, 102.
- **2:45** *(Split by bed and read → 'no wait 102 → used 102')* ClaimVoice splits it by bed and shows a preview. It uses 102.
- **2:50** *(red alert card)* The fever, 101.4, is flagged for the doctor.
- **2:54** *(drug row → Save to the chart)* The ceftriaxone injection goes into the drug chart, with dose, route, and given.
- **3:02** *(Suresh's TPR / drug / nursing charts)* These temperature, drug and nursing charts are also PM-JAY claim documents, so the nurse's words feed the claim too.

## 3:10 · Step 5 · Doctor (dr.rao): alert, round note, discharge summary

- **3:10** *(command bar: what's waiting on me)* Step five. Dr. Rao now has the nurse's alert. He asks the command bar, what's waiting on me?
- **3:16** *(acknowledge alert → round note → discharge summary → sign)* He reviews the alert and dictates his round note. At discharge, he dictates the discharge summary, and signs it with his pin.

## 3:26 · Step 6 · Desk (swathi): discharge, claim packet, deadline, query reply, filing (simulated)

- **3:26** *(Discharge & claim tab)* Step six. Back to the desk for discharge and the claim. The doctor's discharge summary is already here, in the NHA format.
- **3:36** *(upload discharge docs → Update discharge (TMS, simulated) → bill)* Swathi uploads the discharge documents and updates the discharge in TMS. That hand-off is simulated here.
- **3:44** *(deadline chip on the journey bar)* The deadline chip shows the time left to file the claim, so nothing slips past the window.
- **3:51** *(Syed Imran → Queries tab)* If the payer raises a query, like this one for another patient, the desk answers it right here, with the doctor's words.
- **3:59** *(Submit claim (simulated reply))* Back to Suresh. Everything is complete, so she files the claim. Again, the payer's reply is simulated.

## 4:06 · Other ways in: rounds first, emergency first, private insurance

- **4:06** *(Rounds → sample → Split by patient)* Not every case starts at the desk. On rounds, the doctor can dictate several patients in one go. ClaimVoice splits it by patient, and keeps unsure parts aside.
- **4:17** *(Lakshmi Devi → Hinglish admission note)* In an emergency, treatment starts first, and the doctor dictates in Hinglish on his round.
- **4:23** *(save → sign; desk raises pre-auth)* The desk then raises the pre-auth from the same note.
- **4:26** *(Anjali Sharma (HDFC ERGO) → Cashless tab)* Private insurance works too. If cashless is denied, the desk hands the patient a reimbursement pack.

## 4:33 · Close: what's simulated, roadmap

- **4:33** *(admin → What's simulated)* And 'What's simulated' lists honestly what is real and what is a stand-in. The payer replies, the Aadhaar check, and the TMS hand-off.
- **4:44** Next, integrate Wispr's API, once it opens to partners, and improve medical vocabulary.
- **4:51** So that's ClaimVoice. Say it once, and the claim is ready. Thank you.

## Numbers used (only these)

- ₹18,521 crore cut from claims, FY 2024-25 (IRDAI). Say 'cut from claims'.
- 46% of rejected claims due to hospital-side lapses (CAG Report No. 4 of 2025, Bihar).
- 37,413 PM-JAY hospitals (PM-JAY / NHA, 30 Jun 2026).
