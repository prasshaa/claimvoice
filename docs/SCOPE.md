# ClaimVoice MVP scope (locked 9 Dec 2026)

PM-JAY first (state rules configured for a Telangana demo hospital), with private TPA cashless as a variant.
Every rule below comes from a public source; values marked DEMO are configurable placeholders.

## Packages (HBP 2022)

| Code | Package | Type | Amount (HP base rate) | Pre-auth documents | Claim documents |
|---|---|---|---|---|---|
| MG059A | Diabetic ketoacidosis | Medical, per day | Ward ₹2,100 · HDU ₹3,300 · ICU ₹8,500 · ICU+ventilator ₹9,000 per day | ABG report; blood glucose (RBS) report; other investigations; clinical notes (history, vitals, examination); clinical notes (evaluation, indication, plan) | All investigation reports; detailed discharge summary; detailed ICPs; treatment details |
| SG017B | Lap appendicectomy | Surgical, fixed | ₹20,000 | USG abdomen; clinical notes | Detailed discharge summary; operative notes; intra-op photo of appendix; histopathology (may follow within 7 days of discharge); indoor case papers |
| MC011A2 | PTCA incl. diagnostic angiogram, drug-eluting stent | Cardiac, fixed + implant | ₹84,928 | ECG; troponin T/I (else CPK-MB); 2D ECHO; CAG report and stills showing the blockage; clinical notes | Angiogram report/stills with stent and post-stent flow; stent barcode/invoice; post-procedure cardiac enzymes; procedure notes; discharge summary |

Alternatives used for ranking suggestions: MC011A1 (PTCA, bare-metal), MC020A (thrombolysis for MI), SG039C (lap cholecystectomy), SO010A (abdominal hysterectomy, female only), MG004A (dengue), MG016A / MG017A (pneumonia / severe pneumonia), MG006A (enteric fever), MG009A (gastroenteritis), MG001A (acute febrile illness).

Source: HBP 2022 package master, HP SHA copy — https://www.hpsbys.in/Application/uploadDocuments/content/HBP2022_PMJAY_and_HIMCARE.pdf . Rates vary by state, tier and NABH status.

## Bed-type rules

- Medical packages are paid per day by bed category (ward / HDU / ICU / ICU with ventilator).
- ICU or HDU needs severity evidence in the notes and an ICU photo/chart; the ICU photo is a standard query (Claims Adjudication Manual 2.0).
- Surgical and cardiac packages have a fixed rate; the bed type does not change the amount.
- Multiple procedures pay 100% / 50% / 25% (TMS manual v12).

## Scheme rules enforced

| Rule | Value | Source |
|---|---|---|
| Start pre-auth after registration | 48 h (reminder at 24 h, auto-cancel at 48 h) | NHA order 1 Jun 2026 (CG SNA letter) |
| Payer pre-auth decision | 6 h, else forced approval | same |
| Pre-auth query reply | 2 h, at most 2 queries | same |
| Claim submission | by day 15; 16–45 needs justification; never after day 45 | same |
| Claim query reply | 15 days, at most 2 queries | same |
| Review request | once, within 15 days; >20% deduction or rejection → CRC, otherwise CPD | same |
| Payment | 15 days in-state | same |
| Enhancement | justification + patient photo; not after discharge is updated; one open at a time; max days per enhancement set by state (DEMO: 3) | TMS manual v12, NHCX use cases |
| Discharge | summary, photo with doctor/PMAM, Mangalkamna Patra, biometric or consent; 15 days of post-discharge medicines | TMS manual v12, NHA process flow |
| Private cashless | 1 h decision, 3 h final discharge authorisation | IRDAI master circular 29 May 2024 |
