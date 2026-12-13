"""DEMO data: one ward at Sri Sai Multispeciality Hospital, Hyderabad (invented).

Eight patients at different points of the PM-JAY journey, so the desk queue shows every
stage and every deadline. Names, IDs, HPR numbers and documents are all invented.
Timestamps are set relative to "now" so the countdowns are live whenever the demo starts.
"""
from __future__ import annotations

import datetime as dt

from . import bis, db, drafts, journey
from . import packages as P

DOCTORS = {
    "rao": {"doctor": "Dr. Ananya Rao (General Medicine)", "doctor_hpr": "71-4471-0090-2231 (demo)", "doctor_reg": "TSMC/2011/04471 (demo)"},
    "srinivas": {"doctor": "Dr. K. Srinivas (Cardiology)", "doctor_hpr": "71-3310-7782-1045 (demo)", "doctor_reg": "TSMC/2006/02218 (demo)"},
    "prasad": {"doctor": "Dr. M. Prasad (General Surgery)", "doctor_hpr": "71-5520-1193-6602 (demo)", "doctor_reg": "TSMC/2009/03390 (demo)"},
}

ROUNDS_SAMPLE = (
    "Bed 12, Lakshmi Devi. 54 year old female, known diabetic on metformin for 10 years, admitted last night with vomiting since 2 days "
    "and drowsiness. GRBS 486, urine ketones positive, ABG pH 7.12 bicarbonate 9. BP 100/70, pulse 112, SpO2 97. "
    "Diagnosis diabetic ketoacidosis. Plan insulin infusion and IV fluids, keep in HDU because drowsy with severe acidosis, 3 days. "
    "Next, bed 9, Venkat Rao. Still on 2 litres oxygen, SpO2 92, crepts persist, CRP 64 down from 96. Needs 2 more days in HDU, "
    "continue IV antibiotics. "
    "Bed 4 Ramesh Kumar. Afebrile since yesterday, platelets 85000 rising, eating well. Plan discharge tomorrow. "
    "Bed 2 Suresh Babu. 33 year old male, loose motions and vomiting since 1 day, moderate dehydration, sodium 131, CBC WBC 11200. "
    "Diagnosis acute gastroenteritis with moderate dehydration. IV fluids and ondansetron, general ward 2 days."
)

DISCHARGE_SAMPLE = (
    "Underwent laparoscopic appendicectomy yesterday under GA, uneventful. Post op afebrile, tolerating oral diet, wound healthy. "
    "Condition at discharge stable. Discharge on cefuroxime 500 twice daily and paracetamol as needed. Follow up after 7 days for suture removal, HPE awaited."
)

QUERY_REPLY_SAMPLE = (
    "CAG done on admission shows 95 percent proximal LAD block, stills uploaded. 2D echo EF 40 percent with anterior wall hypokinesia, report uploaded. "
    "PTCA with drug eluting stent to LAD is indicated for acute anterior wall STEMI."
)

ENHANCEMENT_SAMPLE = "SpO2 92 on 2 litres oxygen, crepts persist, CRP 64. Needs 2 more days in HDU, continue IV antibiotics, not yet fit for ward."

REVIEW_SAMPLE = (
    "Patient was in HDU for 3 days with BP 86/60 and altered sensorium on admission, needing close monitoring. "
    "HDU vitals chart and ICU photo are now uploaded. Please reconsider the HDU days."
)


def _ago(**kw) -> str:
    return db.iso(db.now() - dt.timedelta(**kw))


def _doc(name: str, at: str, size: int = 182_000, typ: str = "application/pdf") -> dict:
    return {"status": "uploaded", "name": name, "size": size, "type": typ, "at": at, "demo": True}


def _case(cid, name, age, sex, bed, doc, card_id, payer="PM-JAY", registered=None, policy=None) -> dict:
    return {"id": cid, "payer": payer, "stage": "registered",
            "patient": {"name": name, "age": age, "sex": sex, "bed": bed, **DOCTORS[doc], "doctor_key": doc, "policy": policy or card_id},
            "card_hint": card_id, "times": {"registered": registered or db.iso()}, "admitted_at": registered or db.iso(),
            "admission_type": "Emergency", "dictations": [], "documents": {}, "queries": [], "notes": [], "enhancements": [], "tms": [], "history": []}


def _verify(c: dict, at: str, method: str = "aadhaar_bio") -> None:
    card = bis.find(c["card_hint"])
    labels = {"aadhaar_bio": "Aadhaar biometric (fingerprint) · simulated", "otp": "Aadhaar OTP · simulated", "declaration": "MS declaration + consent form"}
    c["eligibility"] = {"status": "verified", "card": card, "method": method, "method_label": labels[method], "at": at}
    c["stage"] = "eligible"; c["times"]["eligible"] = at
    c["documents"]["id_card"] = {"status": "uploaded", "name": "pmjay_card.jpg", "size": 95_000, "type": "image/jpeg", "at": at, "demo": True}


def _preauth(c: dict, text: str, at: str, code: str, bed: str | None, days: int | None) -> None:
    c["dictations"].append({"at": at, "kind": "admission", "text": text, "role": "doctor"})
    drafts.preauth_dictate(c, text)
    drafts.set_package(c, code, bed, days)
    c["preauth"]["updated"] = at


def _audit(c: dict, at: str, role: str, actor: str, action: str, detail: str = "") -> None:
    db.audit(c["id"], role, actor, action, detail, at=at)


def build() -> list[dict]:
    out = []
    # 1 · Lakshmi Devi: admitted last night, verified (card spells "Laxmi"), waiting for the doctor's admission dictation on rounds.
    c = _case("c1", "Lakshmi Devi", 54, "F", "Ward B / Bed 12", "rao", "PMJAY-TS-7781-0042", registered=_ago(hours=20))
    _verify(c, _ago(hours=19, minutes=40))
    c["documents"]["bed_photo"] = _doc("bed_photo_lakshmi.jpg", _ago(hours=19), 640_000, "image/jpeg")
    c["documents"]["rbs"] = _doc("grbs_486.pdf", _ago(hours=18))
    _audit(c, c["times"]["registered"], "desk", "Arogya Mitra (Swathi)", "Registered from HIS", "Ward B / Bed 12, emergency admission")
    _audit(c, c["times"]["eligible"], "desk", "Arogya Mitra (Swathi)", "Beneficiary verified", "Aadhaar biometric · card PMJAY-TS-7781-0042")
    out.append(c)

    # 2 · Venkat Rao: severe pneumonia in HDU, approved for 4 days on day 3 → needs an enhancement today.
    c = _case("c2", "Venkat Rao", 70, "M", "Ward A / Bed 9", "rao", "PMJAY-TS-5521-8812", registered=_ago(days=3, hours=2))
    _verify(c, _ago(days=3, hours=1, minutes=45))
    _preauth(c, "70 year old male, daggu and saans phoolna since 5 days, jwaram. SpO2 86 percent on room air, respiratory rate 30, pulse 108, BP 130/80. "
                "Chest x ray shows right lower lobe consolidation, WBC 16200, CRP 96. Diagnosis severe pneumonia. Plan IV ceftriaxone and azithromycin, "
                "oxygen support. HDU because SpO2 86 percent, 4 days.", _ago(days=3, hours=1, minutes=30), "MG017A", "hdu", 4)
    for d, n in (("bed_photo", "bed_photo_venkat.jpg"), ("xray", "cxr_rll.jpg"), ("investigations", "cbc_crp.pdf"), ("icu_photo", "hdu_chart_venkat.jpg")):
        c["documents"][d] = _doc(n, _ago(days=3, hours=1))
    c["stage"] = "in_treatment"; c["times"]["preauth_submitted"] = _ago(days=3, hours=1); c["times"]["in_treatment"] = _ago(days=3)
    c["approved_amount"] = c["package"]["amount"]
    c["tms"].append({"at": _ago(days=3), "action": "Pre-auth decision", "outcome": "Approved", "detail": f"Approved ₹{c['package']['amount']:,} for MG017A", "ref": "SIM-12-C2-01", "workflow": "12"})
    c["notes"] = [{"at": _ago(days=2, hours=20), "text": "SpO2 89 on 4 litres, febrile 101, continue antibiotics.", "vitals": "SpO2 89%", "labs": "", "plan": "", "intents": []},
                  {"at": _ago(days=1, hours=20), "text": "SpO2 91 on 3 litres, afebrile, crepts persist.", "vitals": "SpO2 91%", "labs": "", "plan": "", "intents": []}]
    _audit(c, c["times"]["in_treatment"], "payer", "Simulated PPD", "Stage → Approved · in treatment", "Approved MG017A HDU × 4 days")
    out.append(c)

    # 3 · Ramesh Kumar: private insurance (Star Health) cashless, dengue, recovering.
    c = _case("c3", "Ramesh Kumar", 38, "M", "Ward A / Bed 4", "rao", "STAR-FHO-2291-0045", payer="Star Health", registered=_ago(days=2, hours=5))
    c["eligibility"] = {"status": "verified", "card": {"card_id": "STAR-FHO-2291-0045", "name": "Ramesh Kumar", "age": 38, "sex": "M", "active": True, "wallet": 300000, "abha": ""},
                        "method": "policy", "method_label": "Policy card + photo ID checked at TPA desk", "at": _ago(days=2, hours=5)}
    c["documents"]["id_card"] = _doc("star_health_card.jpg", _ago(days=2, hours=5))
    _preauth(c, "38 year old male, bukhar since 4 days with body pain. NS1 positive, platelets 42000, Hb 14.2. BP 110/70, pulse 98, temperature 102 F. "
                "Diagnosis dengue fever with thrombocytopenia. Plan IV fluids and platelet monitoring. Requires admission because platelets are falling. "
                "General ward, 4 days, estimate 45000 rupees.", _ago(days=2, hours=4, minutes=40), "MG004A", "ward", 4)
    c["stage"] = "in_treatment"; c["times"]["eligible"] = _ago(days=2, hours=5); c["times"]["preauth_submitted"] = _ago(days=2, hours=4, minutes=30)
    c["times"]["in_treatment"] = _ago(days=2, hours=3, minutes=50)
    c["approved_amount"] = 30000
    c["tms"].append({"at": _ago(days=2, hours=3, minutes=50), "action": "Cashless request (TPA portal)", "outcome": "Initial approval ₹30,000",
                     "detail": "Balance on final bill and discharge summary", "ref": "SIM-LOA-C3-01", "workflow": "private"})
    c["notes"] = [{"at": _ago(days=1, hours=20), "text": "Platelets 38000, no bleeding, continue fluids.", "vitals": "", "labs": "Platelets: 38,000 /cumm", "plan": "", "intents": []}]
    c["tpa"] = {"insurer": "Star Health", "tpa_name": "Star Health claims (in-house)", "policy_no": "P/141100/01/2026/004512", "sum_insured": 300000,
                "balance_si": 300000, "room_limit": 3000, "room_type": "General ward", "room_rate": 2500, "copay_pct": 10, "email": "cashless@starhealth.example",
                "request_ref": "SIM-LOA-C3-01", "approvals": [{"at": _ago(days=2, hours=3, minutes=50), "amount": 30000, "kind": "Initial approval", "ref": "SIM-LOA-C3-01"}]}
    out.append(c)

    # 4 · Suresh Babu: pushed from HIS 41 h ago, never verified → 7 h before auto-cancel.
    c = _case("c4", "Suresh Babu", 33, "M", "Ward A / Bed 2", "rao", "PMJAY-TS-4407-3390", registered=_ago(hours=41))
    _audit(c, c["times"]["registered"], "system", "HIS import", "Registered from HIS", "Ward A / Bed 2")
    c["documents"]["usg_abdomen"] = _doc("usg_abdomen_uploaded_by_lab.pdf", _ago(hours=2))  # demo: the lab already uploaded the USG report
    out.append(c)

    # 5 · Syed Imran: STEMI, PTCA pre-auth sent; the payer raised a query 70 minutes ago (2 h to reply).
    c = _case("c5", "Syed Imran", 61, "M", "CCU / Bay 2", "srinivas", "PMJAY-TS-3321-7710", registered=_ago(hours=6))
    _verify(c, _ago(hours=5, minutes=50))
    _preauth(c, "61 year old male, seene mein dard since 2 hours with sweating. ECG shows ST elevation in V1 to V4, troponin positive. "
                "BP 150/90, pulse 104, SpO2 95. Diagnosis acute anterior wall STEMI. Plan coronary angiography and PTCA with drug eluting stent. "
                "ICU for 2 days, total stay 5 days. Estimated cost 2.5 lakh.", _ago(hours=5, minutes=30), "MC011A2", None, 5)
    for d, n in (("bed_photo", "bed_photo_imran.jpg"), ("ecg", "ecg_v1v4.pdf"), ("trop", "trop_i.pdf"), ("cag_report", "cag_report.pdf")):
        c["documents"][d] = _doc(n, _ago(hours=5, minutes=10))
    c["stage"] = "preauth_query"; c["times"]["preauth_ready"] = _ago(hours=5); c["times"]["preauth_submitted"] = _ago(hours=4, minutes=50)
    q = {"id": "PQ1", "stage": "preauth", "n": 1, "max": 2, "at": _ago(minutes=70), "status": "open",
         "text": "Upload coronary angiography stills showing the blockage and the 2D ECHO report with patient name and date."}
    q["matched"] = drafts.classify_query(q["text"])
    c["queries"].append(q); c["times"]["preauth_query"] = q["at"]
    c["tms"].append({"at": q["at"], "action": "Pre-auth decision", "outcome": "Query 1 of 2", "detail": q["text"], "ref": "SIM-12-C5-01", "workflow": "12"})
    _audit(c, q["at"], "payer", "Simulated PPD", "Stage → Pre-auth query", q["text"])
    out.append(c)

    # 6 · Kavitha Reddy: lap appendicectomy done yesterday; discharge today (pack incomplete).
    c = _case("c6", "Kavitha Reddy", 29, "F", "Ward C / Bed 7", "prasad", "PMJAY-TS-1180-2290", registered=_ago(days=2, hours=3))
    _verify(c, _ago(days=2, hours=2, minutes=50))
    _preauth(c, "29 year old female with pet dard right side since 1 day, vomiting. USG abdomen shows inflamed appendix. WBC 14500. Temperature 100.4. "
                "BP 118/76, pulse 96. Diagnosis acute appendicitis. Plan laparoscopic appendectomy. 3 days.", _ago(days=2, hours=2, minutes=30), "SG017B", None, 3)
    for d, n in (("bed_photo", "bed_photo_kavitha.jpg"), ("usg_abdomen", "usg_abdomen.pdf"), ("op_notes", "op_notes_lap_appx.pdf"), ("intraop_photo", "appendix_stills.jpg")):
        c["documents"][d] = _doc(n, _ago(days=1, hours=2))
    c["stage"] = "in_treatment"; c["times"]["preauth_submitted"] = _ago(days=2, hours=2); c["times"]["in_treatment"] = _ago(days=2, hours=1)
    c["surgery_at"] = _ago(days=1, hours=4)
    c["notes"] = [{"at": _ago(days=1, hours=1), "text": "POD 0, vitals stable, pain controlled.", "vitals": "", "labs": "", "plan": "", "intents": []}]
    c["tms"].append({"at": _ago(days=2, hours=1), "action": "Pre-auth decision", "outcome": "Approved", "detail": "Approved ₹20,000 for SG017B", "ref": "SIM-12-C6-01", "workflow": "12"})
    out.append(c)

    # 7 · Padma Kumari: lap cholecystectomy, discharged 12 days ago, claim not filed → 3 days to day 15.
    c = _case("c7", "Padma Kumari", 46, "F", "Ward C / Bed 3", "prasad", "PMJAY-TS-6610-4432", registered=_ago(days=16))
    _verify(c, _ago(days=16))
    _preauth(c, "46 year old female, pain right upper abdomen since 3 months, USG shows multiple gall stones with thick wall gallbladder, LFT normal. "
                "BP 124/80, pulse 82. Diagnosis cholelithiasis. Plan laparoscopic cholecystectomy, 3 days.", _ago(days=16), "SG039C", None, 3)
    for d, n in (("bed_photo", "bed_photo_padma.jpg"), ("usg_abdomen", "usg_gb.pdf"), ("lft", "lft.pdf"), ("op_notes", "op_notes_lap_chole.pdf"),
                 ("intraop_photo", "gb_intraop.jpg"), ("discharge_photo", "discharge_photo_padma.jpg"), ("mangalkamna", "mangalkamna_signed.jpg"),
                 ("discharge_consent", "discharge_biometric.pdf")):
        c["documents"][d] = _doc(n, _ago(days=12, hours=2))
    c["notes"] = [{"at": _ago(days=14), "text": "POD 1 stable, drain removed.", "vitals": "", "labs": "", "plan": "", "intents": []}]
    c["surgery_at"] = _ago(days=14, hours=3)
    c["stage"] = "in_treatment"; c["times"]["in_treatment"] = _ago(days=15, hours=20)
    drafts.discharge_dictate(c, "Underwent laparoscopic cholecystectomy, uneventful. Condition at discharge stable. Discharge on pantoprazole and paracetamol. Follow up after 1 week.",
                             "normal", _ago(days=12))
    c["stage"] = "discharged"; c["times"]["discharged"] = _ago(days=12)
    c["tms"].append({"at": _ago(days=12), "action": "Discharge update", "outcome": "Recorded", "detail": "Normal discharge", "ref": "SIM-15-C7-01", "workflow": "15"})
    out.append(c)

    # 8 · Mohammed Rafi: enteric fever, HDU 3 days, claim part-paid 9 days ago (HDU days cut) → 6 days left to ask for review (>20% → CRC).
    c = _case("c8", "Mohammed Rafi", 58, "M", "Ward B / Bed 5", "rao", "PMJAY-TS-9902-1175", registered=_ago(days=24))
    _verify(c, _ago(days=24))
    _preauth(c, "58 year old male, fever since 8 days, widal positive, BP 86/60, altered sensorium, pulse 118. Diagnosis enteric fever. "
                "Plan IV ceftriaxone and fluids, HDU 3 days because hypotension.", _ago(days=24), "MG006A", "hdu", 3)
    for d, n in (("bed_photo", "bed_photo_rafi.jpg"), ("cbc", "cbc_widal.pdf"), ("discharge_photo", "discharge_photo_rafi.jpg"),
                 ("mangalkamna", "mangalkamna_rafi.jpg"), ("discharge_consent", "consent_rafi.pdf"), ("all_investigations", "all_reports_rafi.pdf"),
                 ("hospital_bill", "bill_rafi.pdf")):
        c["documents"][d] = _doc(n, _ago(days=20))
    c["notes"] = [{"at": _ago(days=23), "text": "BP 100/70 after fluids, sensorium better.", "vitals": "", "labs": "", "plan": "", "intents": []}]
    c["stage"] = "in_treatment"; c["times"]["in_treatment"] = _ago(days=24)
    drafts.discharge_dictate(c, "Treated with IV ceftriaxone, afebrile for 48 hours. Condition at discharge improved. Discharge on cefixime for 7 days. Follow up after 1 week.",
                             "normal", _ago(days=21))
    c["claim"] = {"bill_no": "SSM/IP/24-1187", "bill_date": _ago(days=21)[:10], "bill_amount": 9900, "claimed": 9900, "approved": 6300,
                  "reason": "ICU / HDU days not supported by ICU chart or severity findings; paid at ward rate"}
    c["stage"] = "deducted"; c["times"]["discharged"] = _ago(days=21); c["times"]["claim_submitted"] = _ago(days=20); c["times"]["deducted"] = _ago(days=9)
    c["tms"].append({"at": _ago(days=9), "action": "Claim decision", "outcome": "Part-approved (−₹3,600)", "detail": c["claim"]["reason"], "ref": "SIM-15-C8-02", "workflow": "15"})
    _audit(c, _ago(days=9), "payer", "Simulated CPD", "Stage → Part-paid · review window", "Deducted ₹3,600 (36.4%)")
    out.append(c)

    # 9 · Anjali Sharma: private (HDFC ERGO) cashless for lap cholecystectomy in a private room above the policy's room-rent limit;
    #     the TPA queried the request 25 minutes ago (insurer's 1-hour clock restarts when we reply).
    c = _case("c9", "Anjali Sharma", 41, "F", "Private room 204", "prasad", "HDFC-ERGO-7720-1193", payer="HDFC ERGO", registered=_ago(hours=5))
    c["admission_type"] = "Planned"
    c["eligibility"] = {"status": "verified", "card": {"card_id": "HDFC-ERGO-7720-1193", "name": "Anjali Sharma", "age": 41, "sex": "F", "active": True, "wallet": 500000, "abha": ""},
                        "method": "policy", "method_label": "Policy card + photo ID checked at TPA desk", "at": _ago(hours=4, minutes=50)}
    c["documents"]["id_card"] = _doc("hdfc_ergo_card.jpg", _ago(hours=4, minutes=50))
    c["documents"]["usg_abdomen"] = _doc("usg_gb_anjali.pdf", _ago(hours=4, minutes=45))
    _preauth(c, "41 year old female, pain right upper abdomen on and off since 4 months, worse after fatty food, 2 episodes of vomiting. "
                "USG shows multiple gall stones, wall thickness 4 mm. LFT normal. BP 122/78, pulse 84. Diagnosis symptomatic cholelithiasis. "
                "Plan laparoscopic cholecystectomy. Private room, 2 days, estimate 85000 rupees.", _ago(hours=4, minutes=30), "SG039C", None, 2)
    c["stage"] = "preauth_query"; c["times"]["eligible"] = _ago(hours=4, minutes=50); c["times"]["preauth_ready"] = _ago(hours=4, minutes=20)
    c["times"]["preauth_submitted"] = _ago(hours=1, minutes=20)
    q = {"id": "PQ1", "stage": "preauth", "n": 1, "max": 2, "at": _ago(minutes=25), "status": "open",
         "text": "Please share the USG report with date, duration of symptoms and past history of gall stones. Justify the private room: policy room-rent limit is Rs 5,000 per day."}
    q["matched"] = drafts.classify_query(q["text"])
    c["queries"].append(q); c["times"]["preauth_query"] = q["at"]
    c["tms"].append({"at": q["at"], "action": "Cashless request decision", "outcome": "Query", "detail": q["text"], "ref": "SIM-TPA-C9-01", "workflow": "private"})
    c["tpa"] = {"insurer": "HDFC ERGO", "tpa_name": "HDFC ERGO health claims (in-house)", "policy_no": "2856 2041 7720 1193 000", "sum_insured": 500000,
                "balance_si": 500000, "room_limit": 5000, "room_type": "Private room", "room_rate": 7500, "copay_pct": 0, "email": "cashless@hdfcergo.example",
                "request_ref": "SIM-TPA-C9-01"}
    _audit(c, q["at"], "payer", "Simulated HDFC ERGO", "Stage → TPA query", q["text"])
    out.append(c)
    for c in out:
        _seed_signoffs(c)
    _seed_nursing_and_notices(out)
    return out


NURSE = "Sister Lakshmi (Ward nurse)"


def _chart(c: dict, vitals=(), meds=(), notes=()) -> None:
    """Nursing chart entries for the demo; (hours_ago, ...) tuples. Abnormal vitals raise an open alert for the doctor, like a real save."""
    from . import nursing
    for h, v in vitals:
        nursing.apply(c, {"vitals": v, "raw": "demo entry"}, NURSE)
        n = nursing.chart(c)
        n["vitals"][-1]["at"] = _ago(hours=h)
        if n["alerts"] and n["alerts"][-1]["entry"] == n["vitals"][-1]["id"]:
            n["alerts"][-1]["at"] = _ago(hours=h)
    for h, drug, dose, route, status in meds:
        nursing.apply(c, {"meds": [{"drug": drug, "dose": dose, "route": route, "status": status}]}, NURSE)
        nursing.chart(c)["meds"][-1]["at"] = _ago(hours=h)
    for h, text in notes:
        nursing.apply(c, {"notes": [text]}, NURSE)
        nursing.chart(c)["notes"][-1]["at"] = _ago(hours=h)


def _notice(c: dict, to: str, text: str, by: str, role: str, **ago) -> None:
    c.setdefault("notices", []).append({"at": _ago(**ago), "to": to, "text": text, "by": by, "from": role})


def _seed_nursing_and_notices(out: list[dict]) -> None:
    """Each role's 'Waiting on me' gets realistic items at different steps of the six-step journey (times are relative to now)."""
    by = {c["id"]: c for c in out}
    desk, dr = "Arogya Mitra (Swathi)", "Dr. Ananya Rao"
    # step 1 (c4: desk verifies) and step 2 (c1: doctor dictates)
    _chart(by["c1"], vitals=[(2.5, {"temp": 99.0, "pulse": 112, "resp": 24, "bp": "100/70", "spo2": 97, "sugar": 486})], meds=[(2.5, "Insulin (Actrapid)", "6 units", "IV", "given")])
    _notice(by["c1"], "doctor", "Registered and verified · handed to the doctor: dictate the admission note", desk, "desk", hours=19)
    _chart(by["c4"], vitals=[(3.0, {"temp": 98.6, "pulse": 96, "resp": 18, "bp": "104/66", "spo2": 98})])
    # step 3 (c5: payer query, desk has 2 h)
    _chart(by["c5"], vitals=[(0.5, {"temp": 98.4, "pulse": 104, "resp": 20, "bp": "150/90", "spo2": 95})], meds=[(1.0, "Aspirin", "300 mg", "PO", "given"), (1.0, "Clopidogrel", "300 mg", "PO", "given")],
           notes=[(1.0, "Chest pain better, on monitor, ECG repeated")])
    _notice(by["c5"], "desk", "Payer raised a query · the desk has 2 hours to reply", "Simulated PPD", "payer", minutes=70)
    _chart(by["c9"], vitals=[(1.2, {"temp": 98.2, "pulse": 80, "resp": 16, "bp": "124/78", "spo2": 99})])
    # step 4 (c2: SpO2 alert for the doctor, medicine round overdue; c6: vitals overdue)
    _chart(by["c2"], vitals=[(7.0, {"temp": 100.6, "pulse": 104, "resp": 26, "bp": "130/80", "spo2": 91, "o2": "3 L/min"}), (3.6, {"temp": 99.8, "pulse": 98, "resp": 24, "bp": "128/80", "spo2": 90, "o2": "3 L/min"})],
           meds=[(9.5, "Ceftriaxone", "1 g", "IV", "given"), (9.5, "Azithromycin", "500 mg", "IV", "given")],
           notes=[(3.5, "Breathless on mild exertion, taking oral feeds")])
    _notice(by["c2"], "doctor", "Nurse alert · SpO2 90% is low (Venkat Rao, Ward A / Bed 9)", NURSE, "nurse", hours=3.5)
    _notice(by["c2"], "doctor", "Pre-auth approved · patient is in treatment: doctor rounds, nurse vitals and medicines", "Simulated PPD", "payer", days=3)
    _chart(by["c6"], vitals=[(5.2, {"temp": 99.2, "pulse": 92, "resp": 18, "bp": "116/74", "spo2": 98}), (1.0 + 4.4, {"temp": 99.0, "pulse": 90, "resp": 18, "bp": "118/76", "spo2": 98})],
           meds=[(2.0, "Paracetamol", "1 g", "IV", "given"), (2.0, "Pantoprazole", "40 mg", "IV", "given")], notes=[(5.0, "POD 1, passed flatus, drain 30 ml serous")])
    _notice(by["c6"], "nurse", "Pre-auth approved · patient is in treatment: chart vitals and medicines", "Simulated PPD", "payer", days=2)
    # step 5 (c3: discharge planned; the drug chart is still empty, so the nurse is flagged)
    c3 = by["c3"]
    c3["discharge_planned"] = _ago(hours=2)
    _chart(c3, vitals=[(2.0, {"temp": 98.6, "pulse": 80, "resp": 16, "bp": "114/72", "spo2": 98}), (7.0, {"temp": 99.4, "pulse": 88, "resp": 18, "bp": "110/70", "spo2": 98})],
           meds=[(5.0, "Normal saline", "500 ml", "IV", "given"), (5.0, "Paracetamol", "650 mg", "PO", "given")])
    _notice(c3, "doctor", "Discharge planned · doctor: dictate the summary", dr, "doctor", hours=2)
    _notice(c3, "nurse", "Charts are incomplete before discharge or claim · nurse: complete them", "ClaimVoice", "system", hours=2)
    # step 6 (c7: discharged, claim due; nursing charts incomplete; c8: review window)
    _chart(by["c7"], vitals=[(24 * 14, {"temp": 98.6, "pulse": 80, "resp": 16, "bp": "122/80", "spo2": 99}), (24 * 13.5, {"temp": 99.0, "pulse": 84, "resp": 16, "bp": "120/78", "spo2": 99}),
                             (24 * 13, {"temp": 98.4, "pulse": 78, "resp": 16, "bp": "118/76", "spo2": 99})])
    _notice(by["c7"], "desk", "Discharged · claim handed to the desk", "Dr. M. Prasad", "doctor", days=12)
    _chart(by["c8"], vitals=[(24 * 23, {"temp": 101.5, "pulse": 118, "resp": 22, "bp": "86/60", "spo2": 95}), (24 * 22, {"temp": 100.0, "pulse": 100, "resp": 20, "bp": "100/70", "spo2": 96}),
                             (24 * 21.5, {"temp": 98.8, "pulse": 88, "resp": 18, "bp": "112/74", "spo2": 98})],
           meds=[(24 * 23, "Ceftriaxone", "2 g", "IV", "given")], notes=[(24 * 22, "Afebrile for 24 hours, taking oral diet")])
    for c in out:   # remember each case's tasks now, so the first real save after the seed makes the right hand-off notice
        journey.sync(c)
    for c in out:   # old demo entries are history, not open alerts
        if c["id"] in ("c7", "c8"):
            for a in (c.get("nursing") or {}).get("alerts", []):
                a["ack"] = {"by": dr, "at": a["at"]}


def _seed_signoffs(c: dict) -> None:
    """Cases already past a stage were signed by their doctor at the time (demo)."""
    d = DOCTORS[c["patient"]["doctor_key"]]
    who = {"name": d["doctor"].split(" (")[0], "reg_no": d["doctor_reg"].replace(" (demo)", ""), "username": "dr." + c["patient"]["doctor_key"]}
    so = c.setdefault("signoffs", {})
    t = c["times"]
    if c.get("preauth") and c["stage"] not in ("registered", "eligible", "preauth_ready"):
        so["preauth"] = {"kind": "preauth", **who, "at": t.get("preauth_ready") or t.get("preauth_submitted") or t.get("in_treatment")}
        _audit(c, so["preauth"]["at"], "doctor", who["name"], "Signed off: pre-auth request", f"{who['name']} · Reg. {who['reg_no']} · PIN confirmed")
    if (c.get("discharge") or {}).get("summary") and c["stage"] not in ("in_treatment",):
        so["discharge"] = {"kind": "discharge", **who, "at": t.get("discharged")}
        _audit(c, so["discharge"]["at"], "doctor", who["name"], "Signed off: discharge summary", f"{who['name']} · Reg. {who['reg_no']} · PIN confirmed")


def reset() -> None:
    from . import llm
    db.wipe()
    with llm.offline():   # the demo ward is built by the rules parser: identical with or without an AI key, and no AI calls
        cases = build()
    for c in cases:
        db.put(c)
    db.audit(None, "system", "ClaimVoice", "Demo data loaded", "9 demo patients")
    db.meta("seeded", db.iso())


def ensure() -> None:
    if not db.meta("seeded"):
        reset()
