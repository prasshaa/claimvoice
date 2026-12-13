# ClaimVoice gap audit

Independent audit run on 10-11 Dec 2026 against the running app (real HTTP calls through the same API the UI uses; clock shifts for the deadline cases). `python scripts/gap_audit.py` reproduces the *after* column on a throw-away data dir; `archive/scripts/e2e_gap_screenshots.py` clicks the new screens in a browser.

| Status | Before | After |
|---|---|---|
| Working | 33 | 49 |
| Simulated (labelled) | 7 | 11 |
| Partial | 11 | 1 |
| Missing | 10 | 0 |
| Out of scope | 9 | 9 |

70 items. **Simulated (labelled)** means the workflow is built and audited but the payer/State Health Agency/insurer side is a clearly labelled simulation (SIM- references).

| ID | Area | Item | Role | Payer | Before | After | Evidence (what the probe did and saw) |
|---|---|---|---|---|---|---|---|
| L1 | Login & roles | Simple login with 3 roles (doctor, desk, admin); wrong password refused; doctor cannot send, desk/doctor cannot reset | all | both | Working | **Working** | bad pw 401, no-token 401, role gates [403, 403, 403] |
| L2 | Login & roles | Sign-off by treating doctor only, with reg. no. + PIN | doctor | both | Working | **Working** | other doctor 403, wrong PIN 403. Demo-grade, not Aadhaar eSign (labelled) |
| R1 | Doctor rounds | One dictation for the whole round split per patient (ward list as context) | doctor | both | Working | **Working** | sample round → ['c1', 'c2', 'c3', 'c4'] |
| R2 | Doctor rounds | Confidence label per patient segment (high / medium / low) with reason | doctor | both | Working | **Working** | segment confidences ['high'] |
| R3 | Doctor rounds | Wrong patient guard: findings that name nobody are never attached to the previous patient | doctor | both | Working | **Working** | ['c3', None] |
| R4 | Doctor rounds | Bed/name conflict is flagged low confidence, not silently assigned | doctor | both | Working | **Working** | bed 4 + 'Lakshmi' → c1 low |
| R5 | Doctor rounds | Undo last rounds save (notes, drafts, stage changes), audited | doctor | both | Working | **Working** | save 200, undo 200 |
| V1 | Languages | Hinglish dictation → diagnosis, age/sex, vitals, package (offline rules) | doctor | both | Working | **Working** | dx=Gastroenteritis / infectious diarrhoea, age=33, pkg=MG009A |
| V2 | Languages | Telugu-English dictation → diagnosis, age, vitals, package (offline rules) | doctor | both | Partial | **Partial** | romanised Telugu-English note t03, rules only: dx=Severe pneumonia, age=None, pkg=MG017A. Offline the rules miss some fields (age here); native-script Telugu / free phrasing needs the AI assist (Telugu/Hindi held-out evals: hybrid 97.6% of fields vs rules-only 54.8%) |
| V3 | Languages | Ward shorthand (58M, k/c/o, x3d, RA) parsed | doctor | both | Partial | **Working** | age=58 sex=M los=3 pkg=MG006A |
| V4 | Languages | Field-level confidence + source words shown for each extracted field | doctor | both | Working | **Working** | fields carry confidence (high/medium/low) + source |
| A1 | Registration | Duplicate patient / same card already in an active case is flagged | desk | PM-JAY | Partial | **Working** | same card → ['name', 'age_record', 'duplicate', 'duplicate']; same name+age+sex, no card → ['duplicate'] |
| A2 | Registration | Inactive card blocked; Aadhaar-fail path via MS declaration + consent | desk | PM-JAY | Working | **Working** | inactive card → 409 |
| A3 | Registration | HIS import (CSV) | desk/admin | both | Simulated | **Simulated (labelled)** | CSV paste → 200, labelled SIMULATED HIS hand-off |
| A4 | Registration | Registration cancellation with reason (TMS 2.2) until pre-auth initiated | desk | PM-JAY | Missing | **Working** | cancel with reason 200 → Registration cancelled; after pre-auth sent → 409 (use pre-auth cancel) |
| A5 | Deadlines | 48 h breach: registration auto-cancelled (24 h warning, 48 h cancel) | desk | PM-JAY | Partial | **Working** | registered 50 h ago → Registration auto-cancelled (48 h); audit by rule |
| A6 | Deadlines | 48 h / 24 h pre-auth clock shown on the queue (amber at 24 h) | desk | PM-JAY | Working | **Working** | c4 timer {'key': 'preauth_initiate', 'label': 'Start pre-auth', 'due': '2026-12-11T01:42:27+00:00', 'due_ist': '11 Dec 2026, 07:12 IST', 'seconds_left': 25196, 'state': 'warn', 'who': 'hospital'} |
| P1 | Package | Top-3 package suggestions with reasons + bed stratification + rate | desk | PM-JAY | Working | **Working** | 13 demo packages; bed rates per day; rules on ICU/HDU evidence |
| P2 | Package | Per-package mandatory pre-auth and claim document checklist with 2 MB limit | desk | PM-JAY | Working | **Working** | c1 pre-auth docs: 2 |
| P3 | Package | Upload size limit 2 MB per file | desk | PM-JAY | Working | **Working** | 2.2 MB → 409 |
| P4 | Checks | Mismatch checks (name vs card, age/gender vs package, dates, wallet, diagnosis vs package) | desk | PM-JAY | Working | **Working** | c1 mismatches ['name'] |
| P5 | Package | Gender-restricted package refused (hysterectomy for male) | desk | PM-JAY | Working | **Working** | status 200; mismatches ['pkg_gender'] |
| P6 | Package | Multiple procedures, one OT session: 100% / 50% / 25% | desk | PM-JAY | Working | **Working** | 200 amount=41100 |
| P7 | Package | Medical + surgical together: exception request to the State Health Agency (justification, decision, then priced) | doctor+desk | PM-JAY | Partial | **Simulated (labelled)** | refused without exception 409; request 200; SHA decision SIMULATED approve 200 → package SG017B with 2 lines ₹22100; rejected path stays blocked 409 |
| P8 | Package | Add-on implant packages (stent, valve, mesh...) priced at 100% outside the ladder, barcode + invoice documents, ceiling cap | desk | PM-JAY | Missing | **Working** | add 200; ₹84,928 → ₹114,928 (₹42,000 asked, capped at demo ceiling ₹30,000); sticker + invoice added to claim docs; medical package refused 409. Rates are demo ceilings |
| P9 | Package | Multiple procedures in separate surgeries (staged OT sessions), own date, justification, ladder and documents | doctor+desk | PM-JAY | Missing | **Simulated (labelled)** | 2nd surgery 200; same-day refused 409; total ₹146,028; OT2 documents added. Payer decision SIMULATED; per-session ladder is the stated default |
| P10 | Pre-auth | Dictation → pre-auth form (TMS 2.0 sections incl. HPR ID) → doctor sign-off → ready → send → approve | doctor+desk | PM-JAY | Working | **Working** | ready 200, send 200, stage in_treatment; payer step Simulated (SIM- refs) |
| P11 | Pre-auth | Payer responses (approve / query / deduct / reject) | desk | PM-JAY | Simulated | **Simulated (labelled)** | SIM- references; desk can force an outcome; labelled |
| Q1 | Queries | Second pre-auth query allowed; third becomes rejection (max 2); reply drafted from doctor's words and mapped to standard list | doctor+desk | PM-JAY | Working | **Working** | reply→stage after each: [(1, 'preauth_query'), (2, 'preauth_rejected')] |
| Q3 | Deadlines | Query reply 2 h breached → shown overdue, urgent flag | desk | PM-JAY | Working | **Working** | timer overdue, urgent={'key': 'preauth_query_reply', 'label': 'Reply to query', 'due': '2026-12-10T17:42:31+00:00', 'due_ist': '10 Dec 2026, 23:12 IST', 'seconds_left': -3600, 'state': 'overdue', 'who': 'hospital'} |
| Q2 | Deadlines | Query reply 2 h timer; breach shown overdue | desk | PM-JAY | Partial | **Working** | next action: Reply to query (1 of 2) · OVERDUE: the payer can reject for no / late reply |
| P13 | Pre-auth | Resubmission while under treatment: change package, doctor re-sign, payer decision (TMS 2.6) | doctor+desk | PM-JAY | Missing | **Simulated (labelled)** | draft 200; send unsigned 409; sign 200; send 200 → package SG039C ₹31100; payer step SIMULATED |
| P14 | Pre-auth | Package change mid-stay: direct edit locked; goes through resubmission / enhancement | desk | PM-JAY | Partial | **Working** | direct change → 409; resubmission path 200 |
| P12 | Pre-auth | Pre-auth cancellation with reason, until discharge is updated (PM-JAY and private) | desk | both | Missing | **Working** | cancel 200 → Pre-auth cancelled; again 409; reason in audit |
| E1 | Enhancement | Enhancement: reason type, days limit (state config), photo + justification, one open at a time, signed by doctor, blocked after discharge | doctor+desk | PM-JAY | Working | **Working** | draft 200; over-limit → problems ['9 days asked; this state allows at most 3 days per enhancement (demo setting). Split into two requests.'] |
| D1 | Discharge | LAMA: stage (before/during/after surgery) and LAMA date captured; in-treatment photo; no mangalkamna | doctor+desk | PM-JAY | Partial | **Working** | discharge 200; stage=before; LAMA date in summary=True; pack ids=['discharge_summary', 'discharge_photo', 'discharge_consent']; no surgery date asked when before surgery=True |
| D2 | Discharge | Death: stage, death date and time, clinical death summary, death certificate, mortality audit report | doctor+desk | PM-JAY | Missing | **Working** | death 200; stage=after; summary keys ['Date and time of death', 'Clinical death summary']; docs ['death_cert', 'mortality_audit']; missing=[] |
| D3 | Discharge | Transfer / referral to a higher centre: destination hospital captured, referral letter required | doctor+desk | both | Partial | **Working** | referred 200; destination=Nizams Institute of Medical Sciences; referral_letter in pack=True |
| D4 | Discharge | Normal discharge: NHA summary, 15-day medicines, photo + Mangalkamna + consent, sign-off | doctor+desk | PM-JAY | Working | **Working** | summary drafted; pack = photo, Mangalkamna, consent; doctor sign-off then 'Update discharge' |
| D5 | Discharge | DRG form entry: drugs, diagnostics, implants, consumables with qty and amount, listed in the discharge and claim packets | doctor+desk | PM-JAY | Partial | **Working** | POST /drg 200; listed total ₹1380 (inside the package rate, not on top) |
| C1 | Deadlines | Day 15 clock on claim; after day 15 needs justification; day 45 hard stop | desk | PM-JAY | Working | **Working** | c7 timers ['claim_submit'] |
| C2 | Deadlines | Claim at day 16 asks for late justification; at day 46 blocked (TMS no longer accepts) | desk | PM-JAY | Working | **Working** | day16 blockers ['Enter the final bill number and amount', 'Document: Picture of gross specimen removed']; day46 ['Enter the final bill number and amount', 'Document: Picture of gross specimen removed'] |
| C3 | Claim | Part-paid claim → review request drafted, routed CRC (>20%) vs CPD, 15-day window | desk | PM-JAY | Working | **Working** | c8 deducted timers ['review'] |
| C4 | Claim | Rejected pre-auth / claim: reason shown, review request (CRC/CPD) drafted and sent | desk | PM-JAY | Partial | **Working** | review request drafted from the doctor's words; routed CRC (>20% or rejection) vs CPD; 15-day window |
| C5 | Claim | Arbitration for a rejected / deducted claim after the review decision stands | desk | PM-JAY | Missing | **Simulated (labelled)** | review upheld → review_upheld; arbitration filed 200 → arbitration; decision SIMULATED 200 → claim_approved; filing too early refused 409. Deadlines not modelled (not published) |
| C6 | Claim | Claim query (max 2, 15 days) and claim rejection | desk | PM-JAY | Simulated | **Simulated (labelled)** | payer decision simulated; desk can force query/deduct/reject |
| C7 | Claim | Payment due timer (15 days) and mark paid | desk | PM-JAY | Simulated | **Simulated (labelled)** | 'Payment due' timer; payment received is a simulated button |
| H1 | Hand-offs | TMS-style PDF packets and NHCX-shaped FHIR bundle with size checks | desk | PM-JAY | Simulated | **Simulated (labelled)** | pdf=b'%PDF', size_checks ok=True; not validated vs NHCX IG, not sent (labelled) |
| H2 | Audit | Audit trail: every login, dictation, edit, sign-off, send, undo with role + IST time | all | both | Working | **Working** | 7 entries on c1 |
| T1 | Private TPA | Cashless request PDF in IRDAI layout; estimate; policy terms editable | desk | Private | Working | **Working** | room limit 5000 |
| T2 | Private TPA | Day-care procedure flag; 24-hour hospitalisation rule check (under 24 h only for listed day-care procedures) | desk | Private | Missing | **Working** | 6 h stay → ['stay_24h']; day-care ticked → [] |
| T3 | Private TPA | Insurer 1 h decision timer, initial approval (LOA) lower than estimate, balance at final bill | desk | Private | Simulated | **Simulated (labelled)** | c9 approved so far 0; insurer steps simulated + labelled |
| T4 | Private TPA | TPA query email reply (copy/download), multiple query rounds | desk | Private | Working | **Working** | email draft via /tpa/email; max 2 rounds like PM-JAY (demo default) |
| T5 | Private TPA | Final bill: non-payables, proportionate room-rent deduction, co-pay → patient share | desk | Private | Working | **Working** | settle() lines |
| T6 | Private TPA | 3 h discharge authorisation, patient share collected, insurer settlement | desk | Private | Simulated | **Simulated (labelled)** | authorisation + UTR simulated (SIM-); patient-share collection is a record only |
| T7 | Private TPA | Cashless denied → reimbursement claim pack (checklist, PDF, 30-day clock) and denial reason | desk | Private | Missing | **Working** | ready 200, send 200 → preauth_rejected; pack 200 → Reimbursement pack with the patient; PDF b'%PDF'; deadline default 30 days (policy-specific, stated) |
| T8 | Private TPA | Cancel a cashless request (after send / approval, before discharge) | desk | Private | Missing | **Working** | cancel 200 → Cashless request cancelled |
| T9 | Private TPA | Grievance route (Bima Bharosa, Insurance Ombudsman) for repudiation | desk | Private | Out of scope | **Out of scope** | Insurer-side/patient-side process; shown as guidance on a denied case only |
| X1 | Admin | Evals page: rules vs AI vs hybrid, held-out sets incl. Telugu/Hindi | desk/admin | both | Working | **Working** | 200 |
| X2 | Admin | Admin role: reset the demo (admin only), see the global audit trail; desk and doctor cannot reset | admin | both | Working | **Working** | desk reset 403, admin reset 200 → 9 demo cases; admin audit view 18 entries; About page lists what is simulated |
| X3 | AI | Offline mode: app fully usable with AI off; header says Offline parser | all | both | Working | **Working** | /api/config ai=False |
| X4 | AI | AI down (endpoint unreachable) → rules answer, the page says AI was unavailable, nothing is lost | doctor | both | Working | **Working** | AI configured=True; dictation 200 in 0.0s, diagnosis=Gastroenteritis / infectious diarrhoea, banner='AI unavailable (ConnectError); used the offline parser'; rounds split 200 |
| O1 | Scope | New-born baby registration (mother's card) | - | - | Out of scope | **Out of scope** | Rare path; needs mother's record linkage. Roadmap. |
| O2 | Scope | e-RUPI voucher for diagnostics | - | - | Out of scope | **Out of scope** | Needs NHA voucher API; not core to the doctor/desk claim flow. |
| O3 | Scope | Cyclic procedures (dialysis, chemo, radiotherapy) | - | - | Out of scope | **Out of scope** | Per-cycle claims need their own package master; roadmap. |
| O4 | Scope | Patient liability / hybrid (trust + insurance) cases | - | - | Out of scope | **Out of scope** | State-specific funding rules; configuration, not MVP. |
| O5 | Scope | Karnataka referral, AP 12 h pre-auth, TG telephonic pre-auth variants | - | - | Out of scope | **Out of scope** | Telangana config only; per-scheme config file is the extension point. |
| O6 | Scope | Live TMS / NHCX / BIS / Aadhaar biometric / HIS / insurer portals | - | - | Out of scope | **Out of scope** | No access; every hand-off is a labelled file or simulated call. |
| O7 | Scope | Real doctor eSign, SSO, password management | - | - | Out of scope | **Out of scope** | Demo-grade login by design; production needs Aadhaar eSign / hospital SSO. |
| O8 | Scope | Real speech-to-text | - | - | Out of scope | **Out of scope** | Done by Wispr Flow typing into the boxes. |
