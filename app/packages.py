"""M1 scope lock: the PM-JAY HBP 2022 packages ClaimVoice models.

Package codes, names, rates and the mandatory document lists for pre-auth and
claim come from the HBP 2022 package master (Himachal Pradesh SHA copy, which
lists both "Mandatory Documents (Pre Authorization)" and "(Claim Processing)"):
https://www.hpsbys.in/Application/uploadDocuments/content/HBP2022_PMJAY_and_HIMCARE.pdf

Rates are that copy's base rates. Real rates vary by state, city tier and NABH
status, so the hospital must confirm them in its own state's package master.
Some document cells are clipped in the source PDF; we kept the readable items.

Three packages are fully modelled end to end (the demo story):
  MG059  Diabetic ketoacidosis (medical, per day by bed type)
  SG017B Lap appendicectomy (surgical, fixed rate)
  MC011A PTCA with drug-eluting stent (cardiac, fixed rate + stent barcode)
The others exist so package suggestions have real alternatives to rank.
"""
from __future__ import annotations

SOURCE_HBP = "https://www.hpsbys.in/Application/uploadDocuments/content/HBP2022_PMJAY_and_HIMCARE.pdf"
SOURCE_CAM = "https://sha.kerala.gov.in/wp-content/uploads/2022/08/Claims-Adjudication-Manual-2_0-final.pdf"
SOURCE_FLOW = "https://cdnbbsr.s3waas.gov.in/s3169779d3852b32ce8b1a1724dbf5217d/uploads/2022/05/2022051041.pdf"
SOURCE_TMS = "https://cdnbbsr.s3waas.gov.in/s3169779d3852b32ce8b1a1724dbf5217d/uploads/2025/02/202502241901320024.pdf"

# Per-day bed categories for medical (M) packages in HBP 2022 (HP base rates, ₹/day).
BED_RATES = {"ward": 2100, "hdu": 3300, "icu": 8500, "icu_vent": 9000}
BED_LABELS = {"ward": "Routine ward", "hdu": "HDU", "icu": "ICU without ventilator", "icu_vent": "ICU with ventilator"}


def D(id: str, label: str, kind: str, say: str | None = None, src: str = "HBP 2022") -> dict:
    """A required document. kind: report | notes | photo | form | invoice | auto.
    say: regex that means the doctor mentioned the result in a dictation (said, not yet uploaded)."""
    return {"id": id, "label": label, "kind": kind, "say": say, "source": src}


# Clinical-notes items are satisfied by ClaimVoice's own drafts (kind="auto").
NOTES_HISTORY = D("notes_history", "Clinical notes: history, admission vitals and examination findings", "auto")
NOTES_PLAN = D("notes_plan", "Clinical notes: evaluation, indication and planned line of management", "auto")
DISCHARGE_SUMMARY = D("discharge_summary", "Detailed discharge summary", "auto")
ICPS = D("icps", "Detailed indoor case papers (ICPs) with daily notes", "auto")
TREATMENT = D("treatment_details", "Treatment details", "auto")
ALL_INV = D("all_investigations", "All investigation reports", "report")

PACKAGES: dict[str, dict] = {
    "MG059A": {
        "code": "MG059A", "hbp": "MG059", "name": "Diabetic ketoacidosis", "specialty": "General Medicine",
        "type": "M", "per_day": True, "amount": None, "icd": ["E10.1", "E11.1", "E11.10"],
        "keywords": ["diabetic ketoacidosis", "dka", "ketoacidosis", "ketones positive", "ketone"],
        "preauth_docs": [
            D("abg", "Arterial blood gas (ABG) report", "report", r"\babg\b|arterial blood gas|\bph\s*(?:is|of)?\s*\d|bicarb"),
            D("rbs", "Blood glucose (RBS) report", "report", r"\b(?:grbs|rbs|cbg|blood sugar|glucose|sugar)\D{0,12}\d{2,4}"),
            D("investigations", "Other investigations done (e.g. urine ketones, electrolytes)", "report", r"keton|electrolyte|sodium|potassium|creatinine|cbc"),
            NOTES_HISTORY, NOTES_PLAN,
        ],
        "claim_docs": [ALL_INV, DISCHARGE_SUMMARY, ICPS, TREATMENT],
        "say": ["diagnosis", "history", "vitals", "labs.blood_sugar", "labs.ketones", "labs.abg", "plan", "room_type", "los_days"],
    },
    "SG017B": {
        "code": "SG017B", "hbp": "SG017", "name": "Lap appendicectomy", "specialty": "General Surgery",
        "type": "S", "per_day": False, "amount": 20000, "icd": ["K35.80", "K35.8", "K37"],
        "keywords": ["appendicitis", "appendix", "appendicectomy", "appendectomy", "laparoscopic appendectomy", "lap appendectomy"],
        "preauth_docs": [
            D("usg_abdomen", "USG abdomen report", "report", r"\b(?:usg|ultrasound)\b"),
            NOTES_HISTORY, NOTES_PLAN,
        ],
        "claim_docs": [
            DISCHARGE_SUMMARY,
            D("op_notes", "Detailed operative notes", "notes", r"operative notes|op notes|surgery (?:done|performed)|underwent"),
            D("intraop_photo", "Intra-operative photograph / stills of appendix", "photo"),
            D("hpe", "Histopathology report of the specimen (can follow within 7 days of discharge)", "report", r"\bhpe\b|histopath"),
            ICPS,
        ],
        "say": ["diagnosis", "history", "vitals", "labs.usg", "labs.wbc", "plan", "los_days"],
    },
    "MC011A2": {
        "code": "MC011A2", "hbp": "MC011", "name": "PTCA incl. diagnostic angiogram (drug-eluting stent)", "specialty": "Cardiology",
        "type": "S", "per_day": False, "amount": 84928, "icd": ["I21.9", "I21.0", "I21.4", "I25.1"],
        "implant": "Drug-eluting stent (barcode required)",
        "keywords": ["ptca", "angioplasty", "stent", "stenting", "drug eluting", "des", "myocardial infarction", "stemi", "heart attack"],
        "preauth_docs": [
            D("ecg", "ECG", "report", r"\becg\b|electrocardiogram"),
            D("trop", "Cardiac enzymes (Troponin T/I, else CPK-MB)", "report", r"troponin|trop\b|cpk"),
            D("echo", "2D ECHO report", "report", r"\becho\b|2d echo|ejection fraction|\bef\b"),
            D("cag_report", "Coronary angiography report showing the blockage", "report", r"angiograph|\bcag\b|block(?:age)?|occlu|stenosis|lad|rca\b|lcx"),
            D("cag_stills", "Coronary angiography stills showing the blockage", "photo"),
            NOTES_HISTORY,
        ],
        "claim_docs": [
            D("post_angio", "Angiogram report and stills showing stent and post-stent flow", "report", r"post (?:stent|ptca)|timi"),
            D("stent_barcode", "Barcode / invoice of the stent(s) used", "invoice", r"barcode|invoice"),
            D("post_trop", "Cardiac enzymes after the procedure", "report"),
            D("op_notes", "Procedure / operative notes", "notes", r"procedure notes|operative notes|ptca done|stent (?:placed|deployed)"),
            DISCHARGE_SUMMARY,
        ],
        "say": ["diagnosis", "history", "vitals", "labs.ecg", "labs.troponin", "labs.echo", "labs.cag", "plan", "los_days"],
    },
    # --- alternatives used for ranking (real HBP rows, lighter modelling) ---
    "MC011A1": {
        "code": "MC011A1", "hbp": "MC011", "name": "PTCA incl. diagnostic angiogram (bare-metal stent)", "specialty": "Cardiology",
        "type": "S", "per_day": False, "amount": 60173, "icd": ["I21.9", "I25.1"], "implant": "Bare-metal stent (barcode required)",
        "keywords": ["ptca", "angioplasty", "bare metal", "bms", "stent"],
        "preauth_docs": [D("ecg", "ECG", "report", r"\becg\b"), D("trop", "Cardiac enzymes (Troponin T/I, else CPK-MB)", "report", r"troponin|cpk"),
                         D("echo", "2D ECHO report", "report", r"\becho\b"), D("cag_report", "Coronary angiography report showing the blockage", "report", r"angiograph|\bcag\b|block"),
                         D("cag_stills", "Coronary angiography stills showing the blockage", "photo"), NOTES_HISTORY],
        "claim_docs": [D("post_angio", "Angiogram report and stills showing stent and post-stent flow", "report"),
                       D("stent_barcode", "Barcode / invoice of the stent(s) used", "invoice"), DISCHARGE_SUMMARY],
        "say": ["diagnosis", "vitals", "labs.ecg", "labs.troponin", "plan"],
    },
    "MC020A": {
        "code": "MC020A", "hbp": "MC020", "name": "Systemic thrombolysis (for MI)", "specialty": "Cardiology",
        "type": "S", "per_day": False, "amount": 22400, "icd": ["I21.9", "I21.0"],
        "keywords": ["thrombolysis", "streptokinase", "tenecteplase", "myocardial infarction", "stemi", "heart attack"],
        "preauth_docs": [D("ecg", "ECG", "report", r"\becg\b"), D("trop", "Cardiac markers (CPK-MB, Trop I or Trop T)", "report", r"troponin|cpk"),
                         D("echo", "2D ECHO report", "report", r"\becho\b"), D("biochem", "Routine biochemistry (haemogram, urea, creatinine, electrolytes, sugar)", "report", r"creatinine|urea|electrolyte"), NOTES_HISTORY],
        "claim_docs": [D("post_trop", "Cardiac enzymes after the procedure", "report"), D("serial_ecg", "Serial ECGs after the procedure", "report"),
                       D("thrombolytic_invoice", "Invoice / barcode of the thrombolytic agent", "invoice"), DISCHARGE_SUMMARY],
        "say": ["diagnosis", "vitals", "labs.ecg", "labs.troponin", "plan"],
    },
    "SG039C": {
        "code": "SG039C", "hbp": "SG039", "name": "Cholecystectomy without CBD exploration (lap)", "specialty": "General Surgery",
        "type": "S", "per_day": False, "amount": 31100, "icd": ["K80.20", "K80.10", "K81.0"],
        "keywords": ["cholecystectomy", "lap chole", "gallstone", "gall stone", "cholelithiasis", "cholecystitis"],
        "preauth_docs": [D("usg_abdomen", "USG upper abdomen report", "report", r"\b(?:usg|ultrasound)\b"),
                         D("lft", "Liver function test (LFT)", "report", r"\blft\b|liver function|bilirubin"), NOTES_HISTORY, NOTES_PLAN],
        "claim_docs": [DISCHARGE_SUMMARY, D("op_notes", "Detailed operative notes", "notes"), D("intraop_photo", "Intra-operative photograph", "photo"),
                       D("specimen_photo", "Picture of gross specimen removed", "photo"),
                       D("hpe", "Histopathology report (can follow within 7 days of discharge)", "report"), ICPS],
        "say": ["diagnosis", "history", "labs.usg", "plan", "los_days"],
    },
    "SO010A": {
        "code": "SO010A", "hbp": "SO010", "name": "Abdominal hysterectomy", "specialty": "Obstetrics & Gynaecology",
        "type": "S", "per_day": False, "amount": 20000, "icd": ["D25.9", "N85.0"], "gender": "F",
        "keywords": ["hysterectomy", "fibroid", "uterus", "menorrhagia"],
        "preauth_docs": [D("usg_pelvis", "USG / CECT / MRI pelvis", "report", r"\b(?:usg|ultrasound|mri|cect)\b"),
                         D("pap", "Pap smear", "report", r"pap smear|\bpap\b"), NOTES_HISTORY, NOTES_PLAN],
        "claim_docs": [DISCHARGE_SUMMARY, D("op_notes", "Procedure / operative notes", "notes"),
                       D("specimen_photo", "Gross specimen of the organ removed", "photo"), D("hpe", "Histopathology (HPE) report", "report")],
        "say": ["diagnosis", "history", "labs.usg", "plan"],
    },
    "MG004A": {
        "code": "MG004A", "hbp": "MG004", "name": "Dengue fever", "specialty": "General Medicine",
        "type": "M", "per_day": True, "amount": None, "icd": ["A90", "A97.0"],
        "keywords": ["dengue", "ns1", "platelet", "thrombocytopenia"],
        "preauth_docs": [D("cbc", "Complete blood count (CBC)", "report", r"\bcbc\b|platelet|haemoglobin|\bhb\b|wbc"),
                         D("ns1", "NS1 antigen report", "report", r"\bns ?1\b|dengue igm"),
                         D("smear", "Peripheral blood film", "report", r"peripheral (?:blood )?(?:film|smear)"), NOTES_HISTORY, NOTES_PLAN],
        "claim_docs": [ALL_INV, D("cbc_serial", "Complete blood count (serial)", "report"), DISCHARGE_SUMMARY, ICPS,
                       D("vitals_chart", "Indoor case papers incl. monitoring of vitals", "auto"), TREATMENT],
        "say": ["diagnosis", "history", "vitals", "labs.ns1", "labs.platelets", "plan", "room_type", "los_days"],
    },
    "MG016A": {
        "code": "MG016A", "hbp": "MG016", "name": "Pneumonia", "specialty": "General Medicine",
        "type": "M", "per_day": True, "amount": None, "icd": ["J18.9", "J15.9"],
        "keywords": ["pneumonia", "consolidation", "crepts", "chest x ray"],
        "preauth_docs": [D("xray", "X-ray / CT chest", "report", r"x ?ray|\bcxr\b|ct chest"), NOTES_HISTORY,
                         D("investigations", "Other investigations done", "report", r"\bcbc\b|wbc|crp|culture")],
        "claim_docs": [ALL_INV, D("cbc", "Complete blood count", "report"), D("lft", "Liver function test", "report"),
                       D("xray_followup", "X-ray / CT chest", "report"), DISCHARGE_SUMMARY, ICPS, TREATMENT],
        "say": ["diagnosis", "history", "vitals", "labs.xray", "plan", "room_type", "los_days"],
    },
    "MG017A": {
        "code": "MG017A", "hbp": "MG017", "name": "Severe pneumonia", "specialty": "General Medicine",
        "type": "M", "per_day": True, "amount": None, "icd": ["J18.9", "J15.9"],
        "keywords": ["severe pneumonia", "pneumonia", "consolidation", "hypoxia", "oxygen support"],
        "preauth_docs": [D("xray", "X-ray / CT chest", "report", r"x ?ray|\bcxr\b|ct chest"), NOTES_HISTORY,
                         D("investigations", "Other investigations done", "report", r"\bcbc\b|wbc|crp|culture|abg")],
        "claim_docs": [ALL_INV, D("cbc", "Complete blood count", "report"), D("lft", "Liver function test", "report"),
                       D("xray_followup", "X-ray / CT chest", "report"), DISCHARGE_SUMMARY, ICPS, TREATMENT],
        "say": ["diagnosis", "history", "vitals", "labs.xray", "plan", "room_type", "los_days"],
    },
    "MG006A": {
        "code": "MG006A", "hbp": "MG006", "name": "Enteric fever", "specialty": "General Medicine",
        "type": "M", "per_day": True, "amount": None, "icd": ["A01.0", "A01.00"],
        "keywords": ["enteric fever", "typhoid", "widal", "salmonella"],
        "preauth_docs": [D("cbc", "CBC, ESR, peripheral smear, LFT report", "report", r"\bcbc\b|esr|lft|widal|culture"), NOTES_HISTORY, NOTES_PLAN],
        "claim_docs": [ALL_INV, DISCHARGE_SUMMARY, ICPS, TREATMENT],
        "say": ["diagnosis", "history", "vitals", "labs.widal", "plan", "room_type", "los_days"],
    },
    "MG009A": {
        "code": "MG009A", "hbp": "MG009", "name": "Acute gastroenteritis with moderate dehydration", "specialty": "General Medicine",
        "type": "M", "per_day": True, "amount": None, "icd": ["A09", "K52.9"],
        "keywords": ["gastroenteritis", "loose motions", "diarrhoea", "diarrhea", "dehydration", "dast", "vomiting"],
        "preauth_docs": [D("cbc", "CBC report", "report", r"\bcbc\b|wbc|\bhb\b"), D("electrolytes", "Serum electrolyte report", "report", r"electrolyte|sodium|potassium"),
                         NOTES_HISTORY, NOTES_PLAN],
        "claim_docs": [ALL_INV, DISCHARGE_SUMMARY, ICPS, TREATMENT],
        "say": ["diagnosis", "history", "vitals", "labs.electrolytes", "plan", "room_type", "los_days"],
    },
    "MG001A": {
        "code": "MG001A", "hbp": "MG001", "name": "Acute febrile illness", "specialty": "General Medicine",
        "type": "M", "per_day": True, "amount": None, "icd": ["R50.9"],
        "keywords": ["fever", "febrile", "bukhar", "jwaram"],
        "preauth_docs": [D("cbc", "CBC, ESR, peripheral smear, LFT report", "report", r"\bcbc\b|esr|lft|smear"), NOTES_HISTORY, NOTES_PLAN],
        "claim_docs": [ALL_INV, DISCHARGE_SUMMARY, ICPS, TREATMENT],
        "say": ["diagnosis", "history", "vitals", "plan", "room_type", "los_days"],
    },
}

FULLY_MODELLED = ["MG059A", "SG017B", "MC011A2"]

# Documents every PM-JAY case needs regardless of package (NHA process flow, TMS manual, Claims Adjudication Manual 2.0).
SCHEME_DOCS = {
    "preauth": [
        D("id_card", "Beneficiary ID (PM-JAY card / Aadhaar) verified", "auto", src="NHA process flow"),
        D("bed_photo", "Photo of the patient on the hospital bed", "photo", src="NHA process flow"),
    ],
    "icu": [D("icu_photo", "ICU photo / ICU chart (justifies ICU or HDU bed category)", "photo", src="Claims Adjudication Manual 2.0 standard query")],
    "enhancement": [D("enh_photo", "Current patient photo (mandatory for enhancement)", "photo", src="TMS manual v12")],
    "discharge": [
        D("discharge_photo", "Post-treatment photo of the patient with doctor / Arogya Mitra", "photo", src="TMS manual v12"),
        D("mangalkamna", "Feedback form (Mangalkamna Patra) signed by the beneficiary", "form", src="TMS manual v12"),
        D("discharge_consent", "Biometric verification at discharge, or the discharge consent form", "form", src="TMS manual v12"),
    ],
    "claim": [D("hospital_bill", "Final hospital bill (number, date, amount)", "invoice", src="TMS manual v12")],
}
# Nursing charts built by the nurse's dictation. Required in a PM-JAY claim file (TPR chart, treatment / drug chart, nursing notes), but shown as a
# flag to the nurse rather than a hard stop for the desk (demo default): "soft" items are listed in the checklist and never block a claim.
NURSING_DOCS = [
    {**D("tpr_chart", "TPR / vitals chart (nursing)", "auto", src="HBP 2022 / TMS claim file: nursing records"), "soft": True},
    {**D("drug_chart", "Drug administration chart (nursing)", "auto", src="HBP 2022 / TMS claim file: treatment chart"), "soft": True},
    {**D("nursing_notes", "Nursing notes", "auto", src="HBP 2022 / TMS claim file: nursing records"), "soft": True},
]
SCHEME_DOCS["claim"] = SCHEME_DOCS["claim"] + NURSING_DOCS


def discharge_docs(dtype: str) -> list[dict]:
    """Discharge pack per discharge type (TMS manual 2.3: normal / LAMA / DAMA / death; transfer is a referral letter + photo)."""
    base = {d["id"]: d for d in SCHEME_DOCS["discharge"]}
    photo, mk, cons = base["discharge_photo"], base["mangalkamna"], base["discharge_consent"]
    if dtype == "lama":
        return [{**photo, "label": "Photo of the patient under treatment, with doctor / Arogya Mitra (LAMA)"}, cons]
    if dtype == "dama":
        return [photo, mk, cons]
    if dtype == "death":
        return [D("death_cert", "Death certificate", "form", src="TMS manual v12 (death)"),
                D("mortality_audit", "Mortality audit report (clinical death summary is in the discharge summary)", "report", src="TMS manual v12 (death)")]
    if dtype == "referred":
        return [photo, D("referral_letter", "Referral letter to the higher centre (destination hospital, reason)", "form", src="Practice: no separate TMS type"), cons]
    return SCHEME_DOCS["discharge"]


def get(code: str | None) -> dict | None:
    return PACKAGES.get(code or "")


def amount_for(code: str, bed: str | None, days: int | None) -> dict:
    """Package amount: fixed for surgical packages; per-day by bed category for medical ones."""
    p = PACKAGES[code]
    if p["per_day"]:
        rate = BED_RATES.get(bed or "ward", BED_RATES["ward"])
        d = max(1, int(days or 1))
        return {"rate": rate, "days": d, "total": rate * d, "basis": f"{BED_LABELS.get(bed or 'ward')} ₹{rate:,}/day × {d} days"}
    return {"rate": p["amount"], "days": None, "total": p["amount"], "basis": f"Fixed package rate ₹{p['amount']:,}"}


MULTI_RULE = ("PM-JAY / HBP 2.2: in one OT session the costliest surgical package is paid at 100%, the 2nd at 50%, the 3rd and later at 25%. "
              "Medical and surgical packages cannot be booked together (except HBP add-on procedures; exceptional cases need SHA approval), "
              "and one medical package is booked per admission.")


def combine(primary: dict, extra_codes: list[str], payer: str = "PM-JAY", allow_mixed: bool = False, days: int | None = None, bed: str | None = None) -> dict:
    """Primary package (already priced) plus extra procedures. Returns {lines, total, rule}; raises ValueError on a rule break."""
    codes = [primary["code"]] + [c for c in extra_codes if c and c != primary["code"]]
    if len(codes) != len(set(codes)):
        raise ValueError("The same package is listed twice.")
    for c in codes:
        if c not in PACKAGES:
            raise ValueError(f"Unknown package code {c}")
    types = {PACKAGES[c]["type"] for c in codes}
    if len(codes) > 1 and types == {"M", "S"} and not allow_mixed:
        raise ValueError("PM-JAY does not allow medical and surgical packages together (HBP 2.2). Book the surgical package(s) only; "
                         "for an exceptional combination raise an exception request to the State Health Agency (Package tab) and wait for its decision.")
    if len(codes) > 1 and types == {"M"} and not allow_mixed:
        raise ValueError("One medical package per admission under PM-JAY: pick the main condition and mention the others in the notes.")
    lines = [{"code": primary["code"], "name": PACKAGES[primary["code"]]["name"], "rate": primary["amount"], "basis": primary["basis"]}]
    for c in codes[1:]:
        if PACKAGES[c]["per_day"]:   # a medical package booked next to a surgical one (SHA exception): priced per day in the ward
            a = amount_for(c, bed if bed in BED_RATES else "ward", days)
            lines.append({"code": c, "name": PACKAGES[c]["name"], "rate": a["total"], "basis": a["basis"]})
        else:
            lines.append({"code": c, "name": PACKAGES[c]["name"], "rate": PACKAGES[c]["amount"], "basis": f"Fixed package rate ₹{PACKAGES[c]['amount']:,}"})
    if payer == "PM-JAY" and len(lines) > 1:
        lines.sort(key=lambda x: -x["rate"])
        for i, ln in enumerate(lines):
            ln["share"] = 100 if i == 0 else 50 if i == 1 else 25
            ln["payable"] = ln["rate"] * ln["share"] // 100
        rule = "100% / 50% / 25% (HBP 2.2 multiple surgical procedures)"
    else:
        for ln in lines:
            ln["share"], ln["payable"] = 100, ln["rate"]
        rule = "Each procedure at its rate; the private insurer pays against the itemised bill, subject to the policy" if len(lines) > 1 else ""
    return {"lines": lines, "total": sum(x["payable"] for x in lines), "rule": rule}


def public_list() -> list[dict]:
    return [{k: v for k, v in p.items() if k != "say"} | {"fully_modelled": c in FULLY_MODELLED} for c, p in PACKAGES.items()]
