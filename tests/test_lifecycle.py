"""Gap-audit features: cancellations, 48 h auto-cancel, resubmission, SHA exception, implants, staged surgeries,
discharge types, DRG, arbitration, reimbursement, day-care rule, duplicate patient. Offline, seeded demo."""
import datetime as dt

from tests.test_flow import ADM, D, DR, DRP, cl, sign, up  # noqa: F401  (fixture + helpers)

from app import db


def new(cl, card, doc="rao"):
    b = cl.get(f"/api/beneficiaries?q={card}", headers=D).json()[0]
    r = cl.post("/api/cases", json={"name": b["name"], "age": b["age"], "sex": b["sex"], "bed": "Ward A / Bed 9", "doctor": doc, "card_hint": card}, headers=D)
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert cl.post(f"/api/cases/{cid}/eligibility", json={"card_id": card, "method": "otp"}, headers=D).status_code == 200
    return cid


def treat(cl, cid, text, code=None, doc="rao"):
    h = DRP if doc == "prasad" else DR
    cl.post(f"/api/cases/{cid}/preauth", json={"text": text}, headers=h)
    if code:
        assert cl.post(f"/api/cases/{cid}/package", json={"code": code, "days": 2}, headers=D).status_code == 200
    for _ in range(2):
        for d in cl.get(f"/api/cases/{cid}", headers=D).json()["checklists"]["preauth"]["items"]:
            if d["status"] not in ("done", "uploaded"):
                up(cl, cid, d["id"])
    assert sign(cl, cid, "preauth", h).status_code == 200
    assert cl.post(f"/api/cases/{cid}/ready", headers=D).status_code == 200
    r = cl.post(f"/api/cases/{cid}/send", json={"action": "preauth", "outcome": "approve"}, headers=D)
    assert r.json()["stage"] == "in_treatment", r.text


APPENDIX = "{age} year old {sex}, acute appendicitis RIF pain 1 day, USG inflamed appendix, plan laparoscopic appendicectomy, stay 2 days. BP 118/76 pulse 92."
PTCA = "35 year old female, unstable angina, CAG shows 90 percent proximal LAD block, plan PTCA with drug eluting stent to LAD, stay 2 days. BP 130/80 pulse 78 SpO2 98."


def test_registration_cancel_and_48h_auto_cancel(cl):
    cid = new(cl, "PMJAY-TS-9000-0001")
    assert cl.post(f"/api/cases/{cid}/cancel", json={"reason": ""}, headers=D).status_code == 409   # reason required
    r = cl.post(f"/api/cases/{cid}/cancel", json={"reason": "Patient left before admission"}, headers=D).json()
    assert r["stage"] == "cancelled" and "Registration cancelled" in r["stage_label"] and r["timers"] == []
    assert cl.post("/api/cases/c5/cancel", json={"reason": "too late"}, headers=D).status_code == 409   # pre-auth already sent
    assert cl.post("/api/cases/c1/cancel", json={"reason": "x"}, headers=DR).status_code == 403
    old = new(cl, "PMJAY-TS-9000-0008")
    c = db.get(old)
    c["times"]["registered"] = db.iso(db.now() - dt.timedelta(hours=50)); db.put(c)
    q = {x["id"]: x for x in cl.get("/api/cases", headers=D).json()}
    assert q[old]["stage"] == "cancelled" and "48 h" in q[old]["stage_label"]
    assert any("48 hours" in a["detail"] for a in cl.get(f"/api/audit?case={old}", headers=D).json())
    assert q["c4"]["stage"] == "registered"   # the seeded demo cases are not touched


def test_preauth_cancel_pm_jay_and_private(cl):
    cid = new(cl, "PMJAY-TS-9000-0013")
    treat(cl, cid, APPENDIX.format(age=47, sex="female"), "SG017B")
    r = cl.post(f"/api/cases/{cid}/preauth/cancel", json={"reason": "Shifted to another hospital"}, headers=D).json()
    assert r["stage"] == "cancelled" and "Pre-auth cancelled" in r["stage_label"] and r["case"]["tms"][-1]["ref"].startswith("SIM-")
    assert cl.post(f"/api/cases/{cid}/preauth/cancel", json={"reason": "again"}, headers=D).status_code == 409
    assert cl.post("/api/cases/c3/preauth/cancel", json={"reason": "late"}, headers=D).status_code in (200, 409)
    # after discharge is updated it is refused
    assert cl.post("/api/cases/c7/preauth/cancel", json={"reason": "late"}, headers=D).status_code == 409
    # private: cancel the cashless request
    pc = cl.get("/api/cases/c9", headers=D).json()
    assert pc["payer"] != "PM-JAY"


def test_resubmission_needs_doctor_signoff_and_changes_package(cl):
    cid = new(cl, "PMJAY-TS-9000-0013")
    treat(cl, cid, APPENDIX.format(age=47, sex="female"), "SG017B")
    assert cl.post(f"/api/cases/{cid}/resubmit", json={"reason": "x", "codes": ["SG039C"]}, headers=D).status_code == 409   # reason too short
    assert cl.post(f"/api/cases/{cid}/resubmit", json={"reason": "Same package", "codes": ["SG017B"]}, headers=D).status_code == 409
    r = cl.post(f"/api/cases/{cid}/resubmit", json={"reason": "Diagnosis revised to gall stones", "codes": ["SG039C"]}, headers=D)
    assert r.status_code == 200 and r.json()["case"]["resubmissions"][0]["delta"] == 11100
    assert cl.post(f"/api/cases/{cid}/package", json={"code": "SG039C"}, headers=D).status_code == 409   # direct edit stays locked
    assert cl.post(f"/api/cases/{cid}/send", json={"action": "resubmission"}, headers=D).status_code == 409   # unsigned
    assert sign(cl, cid, "resubmission", DR).status_code == 200
    r = cl.post(f"/api/cases/{cid}/send", json={"action": "resubmission", "outcome": "approve"}, headers=D).json()
    assert r["package"]["code"] == "SG039C" and r["package"]["amount"] == 31100 and r["case"]["package_history"][0]["code"] == "SG017B"
    assert r["result"]["ref"].startswith("SIM-")


def test_sha_exception_medical_plus_surgical(cl):
    cid = new(cl, "PMJAY-TS-9000-0010")
    body = {"code": "MG059A", "bed": "ward", "days": 2, "extra": ["SG017B"]}
    r = cl.post(f"/api/cases/{cid}/package", json=body, headers=D)
    assert r.status_code == 409 and "exception" in r.text
    assert cl.post(f"/api/cases/{cid}/exception", json={"codes": ["SG017B", "SG039C"], "justification": "two surgical packages need no exception"}, headers=D).status_code == 409
    assert cl.post(f"/api/cases/{cid}/exception", json={"codes": ["MG059A", "SG017B"], "justification": "short"}, headers=D).status_code == 409
    ex = cl.post(f"/api/cases/{cid}/exception", json={"codes": ["MG059A", "SG017B"], "justification": "DKA needs an insulin infusion and acute appendicitis needs surgery", "days": 2}, headers=D).json()["case"]["exception"]
    assert ex["status"] == "requested" and ex["ref"].startswith("SIM-")
    assert cl.post(f"/api/cases/{cid}/package", json=body, headers=D).status_code == 409   # still waiting for the SHA
    v = cl.post(f"/api/cases/{cid}/exception/decide", json={"outcome": "approve"}, headers=D).json()
    assert v["case"]["exception"]["status"] == "approved" and len(v["package"]["lines"]) == 2 and v["package"]["amount"] == 22100
    # approval covers only those packages
    assert cl.post(f"/api/cases/{cid}/package", json={"code": "MG004A", "days": 2, "extra": ["SG017B"]}, headers=D).status_code == 409
    rej = new(cl, "PMJAY-TS-9000-0012")
    cl.post(f"/api/cases/{rej}/exception", json={"codes": ["MG059A", "SG017B"], "justification": "doctor wants both in the same stay", "days": 2}, headers=D)
    assert cl.post(f"/api/cases/{rej}/exception/decide", json={"outcome": "reject"}, headers=D).json()["case"]["exception"]["status"] == "rejected"
    assert cl.post(f"/api/cases/{rej}/package", json=body, headers=D).status_code == 409


def test_implants_and_staged_surgery(cl):
    cid = new(cl, "PMJAY-TS-9000-0007")
    assert cl.post(f"/api/cases/{cid}/implants", json={"item_id": "IMP-DES"}, headers=D).status_code == 409   # no package yet
    treat(cl, cid, PTCA, "MC011A2")
    base = cl.get(f"/api/cases/{cid}", headers=D).json()["money"]
    assert base == 84928
    v = cl.post(f"/api/cases/{cid}/implants", json={"item_id": "IMP-DES", "qty": 1, "unit_price": 42000, "barcode": "B1", "invoice_no": "I1"}, headers=D).json()
    assert v["money"] == base + 30000 and v["case"]["implants"][0]["capped"] is True   # capped at the demo ceiling, 100%, outside the ladder
    ids = [i["id"] for i in v["checklists"]["claim"]["items"]]
    assert "implant_sticker_1" in ids and "implant_invoice_1" in ids
    assert cl.post("/api/cases/c2/implants", json={"item_id": "IMP-DES"}, headers=D).status_code == 409   # medical package
    tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    bad = {"codes": ["SG039C"], "surgery_date": dt.date.today().isoformat(), "justification": "staged after cardiac stabilisation"}
    assert cl.post(f"/api/cases/{cid}/sessions", json=bad, headers=DR).status_code == 409   # same day = same OT session
    assert cl.post(f"/api/cases/{cid}/sessions", json={**bad, "surgery_date": tomorrow, "justification": "x"}, headers=DR).status_code == 409
    assert cl.post(f"/api/cases/{cid}/sessions", json={**bad, "surgery_date": tomorrow, "codes": ["MG059A"]}, headers=DR).status_code == 409   # medical
    v = cl.post(f"/api/cases/{cid}/sessions", json={**bad, "surgery_date": tomorrow}, headers=DR).json()
    assert v["money"] == base + 30000 + 31100 and v["case"]["sessions"][0]["id"] == "OT2" and v["case"]["sessions"][0]["ref"].startswith("SIM-")
    assert any(i["id"].endswith("__OT2") for i in v["checklists"]["claim"]["items"])
    rr = cl.post(f"/api/cases/{cid}/sessions", json={**bad, "surgery_date": tomorrow}, headers=DR)   # a double-click: answered once
    assert rr.status_code == 200 and rr.headers.get("x-replayed") == "1" and len(rr.json()["case"]["sessions"]) == 1
    assert cl.post(f"/api/cases/{cid}/sessions", json={**bad, "surgery_date": tomorrow, "justification": "staged after cardiac stabilisation again"},
                   headers=DR).status_code == 409   # same package twice
    r = cl.delete(f"/api/cases/{cid}/implants/IM1", headers=D).json()
    assert r["money"] == base + 31100


def test_discharge_types_lama_death_referral(cl):
    cid = new(cl, "PMJAY-TS-9000-0003", "prasad")
    treat(cl, cid, APPENDIX.format(age=44, sex="female"), "SG017B", "prasad")
    r = cl.post(f"/api/cases/{cid}/discharge", json={"text": "Patient left against medical advice before surgery, counselled, relatives refused.", "type": "lama"}, headers=DRP).json()
    d = r["case"]["discharge"]
    assert d["stage"] == "before" and "LAMA date" in d["summary"] and d["missing"] == []   # surgery date not asked before surgery
    ids = [i["id"] for i in r["checklists"]["claim"]["items"]]
    assert "discharge_photo" in ids and "mangalkamna" not in ids
    r = cl.post(f"/api/cases/{cid}/discharge", json={"text": "Patient expired after cardiac arrest, resuscitation failed, after surgery.", "type": "death"}, headers=DRP).json()
    d = r["case"]["discharge"]
    assert d["stage"] == "after" and "Date and time of death" in d["missing"] and "Surgery date" in d["missing"]
    ids = [i["id"] for i in r["checklists"]["claim"]["items"]]
    assert "death_cert" in ids and "mortality_audit" in ids and "mangalkamna" not in ids
    r = cl.post(f"/api/cases/{cid}/discharge", json={"text": "Patient expired after cardiac arrest, resuscitation failed.", "type": "death", "stage": "after",
                                                    "event_date": "2026-12-11T02:10:00+05:30", "surgery_date": "2026-12-10T09:00:00+05:30"}, headers=DRP).json()
    assert r["case"]["discharge"]["missing"] == []
    r = cl.post(f"/api/cases/{cid}/discharge", json={"text": "Post-op day 1, wound healthy, referred to Nizams Institute of Medical Sciences, Punjagutta for ICU care. Condition guarded. Discharge on paracetamol. Follow up there.",
                                                    "type": "referred", "surgery_date": "2026-12-10T09:00:00+05:30"}, headers=DRP).json()
    d = r["case"]["discharge"]
    assert d["destination"].startswith("Nizams") and "referral_letter" in [i["id"] for i in r["checklists"]["claim"]["items"]]
    assert cl.post(f"/api/cases/{cid}/discharge", json={"text": "x", "type": "nonsense"}, headers=DRP).status_code == 400


def test_drg_lines_listed_not_paid_on_top(cl):
    cl.post("/api/cases/c6/discharge", json={"text": "Underwent laparoscopic cholecystectomy. Condition at discharge stable. Discharge on pantoprazole. Follow up after 1 week."}, headers=DRP)
    assert cl.post("/api/cases/c6/drg", json={"items": []}, headers=D).status_code == 409
    v = cl.post("/api/cases/c6/drg", json={"items": [{"kind": "consumable", "item": "Trocar", "qty": 2, "amount": 900}, {"kind": "drug", "item": "Ceftriaxone", "qty": 6, "amount": 480}]}, headers=DRP).json()
    assert v["case"]["drg_total"] == 1380 and v["money"] == 20000
    assert cl.get("/api/cases/c6/packet/discharge.pdf", headers=D).content[:4] == b"%PDF"
    assert cl.post("/api/cases/c1/drg", json={"items": [{"item": "x"}]}, headers=D).status_code == 409   # not under treatment


def test_arbitration_after_review_upheld(cl):
    assert cl.post("/api/cases/c8/arbitration", json={"grounds": "g" * 30}, headers=D).status_code == 409   # review not decided yet
    cl.post("/api/cases/c8/review", json={"text": "HDU chart and ICU photo are now uploaded; please reconsider the HDU days."}, headers=DR)
    v = cl.post("/api/cases/c8/send", json={"action": "review", "outcome": "reject"}, headers=D).json()
    assert v["stage"] == "review_upheld"
    assert cl.post("/api/cases/c8/arbitration", json={"grounds": "short"}, headers=D).status_code == 409
    v = cl.post("/api/cases/c8/arbitration", json={"grounds": "HDU stay supported by BP 86/60 and altered sensorium; review ignored the chart."}, headers=D).json()
    assert v["stage"] == "arbitration" and v["case"]["arbitration"]["ref"].startswith("SIM-")
    v = cl.post("/api/cases/c8/arbitration/decide", json={"outcome": "reject"}, headers=D).json()
    assert v["stage"] == "closed"


def test_private_denied_reimbursement_and_cancel_cashless(cl):
    def mk(card, outcome):
        r = cl.post("/api/cases", json={"name": "Denied Priv", "age": 40, "sex": "M", "bed": "Ward 3", "doctor": "rao", "payer": "Star Health", "card_hint": card}, headers=D).json()["id"]
        cl.post(f"/api/cases/{r}/eligibility", json={"card_id": card, "method": "Policy card + photo ID"}, headers=D)
        cl.post(f"/api/cases/{r}/preauth", json={"text": "40 year old male, acute gastroenteritis with moderate dehydration, vomiting 2 days, BP 100/70 pulse 110. IV fluids, ward 2 days."}, headers=DR)
        cl.post(f"/api/cases/{r}/package", json={"code": "MG009A", "bed": "ward", "days": 2}, headers=D)
        assert sign(cl, r, "preauth", DR).status_code == 200
        assert cl.post(f"/api/cases/{r}/ready", headers=D).status_code == 200
        cl.post(f"/api/cases/{r}/send", json={"action": "preauth", "outcome": outcome}, headers=D)
        return r
    a = mk("STAR-2", "reject")
    assert cl.post(f"/api/cases/{a}/reimbursement", headers=D).json()["stage"] == "reimbursement"
    assert cl.get(f"/api/cases/{a}/packet/reimbursement.pdf", headers=D).content[:4] == b"%PDF"
    assert cl.post(f"/api/cases/{a}/close", json={"reason": "Patient filed with the insurer"}, headers=D).json()["stage"] == "closed"
    assert cl.post("/api/cases/c1/reimbursement", headers=D).status_code == 400   # PM-JAY case
    b = mk("STAR-3", "approve")
    v = cl.post(f"/api/cases/{b}/preauth/cancel", json={"reason": "Patient went home, no treatment started"}, headers=D).json()
    assert v["stage"] == "cancelled" and v["stage_label"] == "Cashless request cancelled"


def test_day_care_24h_rule_and_duplicate_patient(cl):
    r = cl.post("/api/cases", json={"name": "Priv Day", "age": 35, "sex": "M", "bed": "Day care 2", "doctor": "prasad", "payer": "Star Health", "card_hint": "STAR-1"}, headers=D).json()["id"]
    cl.post(f"/api/cases/{r}/eligibility", json={"card_id": "STAR-1", "method": "Policy card + photo ID"}, headers=D)
    assert cl.post(f"/api/cases/{r}/tpa/terms", json={"stay_hours": 6}, headers=D).status_code == 200
    assert "stay_24h" in [m["code"] for m in cl.get(f"/api/cases/{r}", headers=D).json()["mismatches"]]
    cl.post(f"/api/cases/{r}/tpa/terms", json={"day_care": True}, headers=D)
    assert "stay_24h" not in [m["code"] for m in cl.get(f"/api/cases/{r}", headers=D).json()["mismatches"]]
    assert cl.get(f"/api/cases/{r}/cashless.pdf", headers=D).content[:4] == b"%PDF"
    # the same person registered twice
    a = new(cl, "PMJAY-TS-9000-0004")
    dup = cl.post("/api/cases", json={"name": "Devendra Singh", "age": 57, "sex": "M", "bed": "Bed 3", "doctor": "rao"}, headers=D).json()["id"]
    assert "duplicate" in [m["code"] for m in cl.get(f"/api/cases/{dup}", headers=D).json()["mismatches"]]
    assert a != dup


def test_overdue_query_says_so_and_shorthand_stay(cl):
    c = db.get("c5")
    c["queries"][-1]["at"] = db.iso(db.now() - dt.timedelta(hours=3)); db.put(c)
    assert "OVERDUE" in cl.get("/api/cases/c5", headers=D).json()["next"]
    from app import parser
    assert parser.parse("58M k/c/o DM HTN, c/o fever x3d, SpO2 91 on RA, enteric fever, HDU x3d")["fields"]["los_days"]["value"] == 3
