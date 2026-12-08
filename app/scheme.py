"""Scheme rules ClaimVoice enforces: deadlines, query limits, enhancement and review rules.

Sources (see the research Page for links):
- NHA TAT order of 1 Jun 2026, via the Chhattisgarh SNA letter of 15 Jun 2026
  https://govthealth.cg.gov.in/sna/documents/NEWTATGUIDELINES.pdf
- NHA TMS Provider User Manual v12.0 (Jan 2025) for enhancement, discharge and claim steps
- NHA Claims Adjudication Manual 2.0 (Oct 2020) for the standard query and rejection lists
- IRDAI Master Circular, 29 May 2024, for private cashless (1 h / 3 h)
Values marked DEMO are configurable placeholders where no public figure was found.
"""
from __future__ import annotations

H = 3600

PMJAY = {
    "name": "PM-JAY",
    "state": "Telangana (demo configuration)",
    "deadlines": {
        "preauth_initiate": {"seconds": 48 * H, "warn": 24 * H, "label": "Start pre-auth within 48 h of registration (auto-cancels after)"},
        "payer_preauth_decision": {"seconds": 6 * H, "label": "Payer decides pre-auth within 6 h (else forced approval)"},
        "preauth_query_reply": {"seconds": 2 * H, "label": "Reply to a pre-auth query within 2 h"},
        "claim_submit_soft": {"seconds": 15 * 24 * H, "label": "Submit the claim by day 15 after discharge"},
        "claim_submit_hard": {"seconds": 45 * 24 * H, "label": "Claims after day 45 are not allowed"},
        "claim_query_reply": {"seconds": 15 * 24 * H, "label": "Reply to a claim query within 15 days"},
        "review_request": {"seconds": 15 * 24 * H, "label": "One review request within 15 days of the decision"},
        "payment": {"seconds": 15 * 24 * H, "label": "Payment due within 15 days of claim submission (in-state)"},
    },
    "max_preauth_queries": 2,
    "max_claim_queries": 2,
    "enhancement_max_days": 3,  # DEMO: TMS says the maximum days per enhancement is configured by each state
    "post_discharge_med_days": 15,  # NHA process flow (Telangana Aarogyasri uses 10)
    "review_threshold_pct": 20,  # >20% deduction or rejection -> CRC; <=20% -> CPD
    "multi_procedure_split": [1.0, 0.5, 0.25],
}

PRIVATE = {
    "name": "Private insurer / TPA",
    "deadlines": {
        "payer_preauth_decision": {"seconds": 1 * H, "label": "Insurer decides cashless request within 1 h (IRDAI 2024)"},
        "discharge_authorisation": {"seconds": 3 * H, "label": "Final discharge authorisation within 3 h (IRDAI 2024)"},
    },
}

# Standard pre-auth / claim queries (Claims Adjudication Manual 2.0), with the words that identify them
# in a payer's query text and the document or answer that resolves them.
STANDARD_QUERIES = [
    {"id": "Q1", "label": "Imaging films / ECG / ABG with patient name and date", "kw": r"film|x ?ray|ecg|abg|imaging|stills|ct\b|mri", "resolve": "Upload the films / tracings showing patient name and date"},
    {"id": "Q2", "label": "Investigation reports supporting the diagnosis", "kw": r"report|investigation|lab|troponin|ketone|platelet|ns1|usg|echo|angiogra", "resolve": "Upload the reports and state the key values in the reply"},
    {"id": "Q3", "label": "Biopsy / histopathology report", "kw": r"biopsy|hpe|histopath", "resolve": "Upload HPE; it may follow within 7 days of discharge for some packages"},
    {"id": "Q4", "label": "Vitals chart, treatment plan and progress notes", "kw": r"vital|progress|treatment (?:plan|chart)|case sheet|icp|indoor", "resolve": "Attach daily notes (ICPs) and the vitals chart"},
    {"id": "Q5", "label": "Updated case summary justifying enhancement", "kw": r"enhanc|extension|additional days|more days|extend", "resolve": "Updated clinical summary with today's findings"},
    {"id": "Q6", "label": "Clinical photograph of the patient", "kw": r"photo|photograph|picture|image of (?:the )?patient", "resolve": "Upload a current clinical photo"},
    {"id": "Q7", "label": "Legible re-upload of documents", "kw": r"legib|blur|unclear|not visible|re-?upload|illegible", "resolve": "Re-scan and re-upload clearly"},
    {"id": "Q8", "label": "Justification for the selected package", "kw": r"justif|why .*package|package selection|medical necessity|indication", "resolve": "Explain why this package fits the diagnosis"},
    {"id": "Q9", "label": "Doctor's prescription advising hospitalisation", "kw": r"prescription|advice for admission|advising (?:admission|hospital)", "resolve": "Attach the admission advice"},
    {"id": "Q10", "label": "ICU / ventilator photo and ICU justification", "kw": r"\bicu\b|\bhdu\b|ventilator|intensive", "resolve": "ICU photo plus severity findings (e.g. pH, SpO2, sensorium)"},
    {"id": "Q11", "label": "Post-operative scar / intra-op photo", "kw": r"scar|intra ?-?op|post ?-?op photo|specimen", "resolve": "Upload intra-op or scar photo"},
    {"id": "Q12", "label": "Referral letter / MLC or FIR", "kw": r"referral|mlc|fir\b|medico ?legal", "resolve": "Upload the referral or MLC copy"},
    {"id": "Q13", "label": "Implant barcode / invoice", "kw": r"barcode|invoice|stent|implant|sticker", "resolve": "Upload the implant barcode and invoice"},
]

ENHANCEMENT_REASONS = [
    {"id": "new_finding", "label": "Additional fact diagnosed during treatment", "kw": r"new|developed|found|detected|complicat|also has|additional|worsen|deteriorat"},
    {"id": "wrong_details", "label": "Details submitted at pre-auth were wrong", "kw": r"wrong|incorrect|mistake|correct(?:ion)?|typo"},
    {"id": "plan_changed", "label": "Treatment plan changed", "kw": r"convert|changed? (?:to|plan)|shift(?:ed)? to|instead|open surgery|surgical"},
    {"id": "optimised", "label": "Treatment optimised for a better outcome", "kw": r"better outcome|optimi|continue|not yet|still|more days|extend|persist|slow"},
]

DISCHARGE_TYPES = [
    {"id": "normal", "label": "Normal discharge"},
    {"id": "lama", "label": "Left against medical advice (LAMA)"},
    {"id": "dama", "label": "Discharged against medical advice (DAMA)"},
    {"id": "referred", "label": "Referred to higher centre"},
    {"id": "death", "label": "Death"},
]

PREAUTH_REJECTION_REASONS = [
    "Hospitalisation not justified", "Documents still missing after queries", "Package does not match diagnosis / age / gender",
    "Not covered / exclusion", "Hospital not empanelled for this specialty", "Delayed intimation",
]
CLAIM_REJECTION_REASONS = [
    "Delayed or no reply to query", "Incomplete documents after queries", "Unclear or overwritten documents",
    "Delayed claim submission", "Package mismatch with treatment given",
]
DEDUCTION_REASONS = [
    ("icu_days", "ICU / HDU days not supported by ICU chart or severity findings; paid at ward rate"),
    ("extra_days", "Stay beyond approved days without an approved enhancement"),
    ("doc_missing", "Post-procedure report not uploaded"),
]


def scheme_for(payer: str) -> dict:
    return PMJAY if payer == "PM-JAY" else PRIVATE
