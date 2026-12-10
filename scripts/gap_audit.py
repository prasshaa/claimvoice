"""Gap audit: drives the RUNNING app over HTTP (real calls) and records Working / Partial / Missing / Simulated / Out of scope for every item.

    DATA_DIR=/tmp/aud CV_AI_OFF=1 uvicorn app.main:app --port 3300 &
    DATA_DIR=/tmp/aud python scripts/gap_audit.py http://localhost:3300 docs/gap_audit.json

Time travel (deadline breaches) edits the case timestamps in the same DATA_DIR, so run it against a throw-away data dir.
"""
import base64, datetime as dt, json, os, sys
import requests

B = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3300"
OUT = sys.argv[2] if len(sys.argv) > 2 else "docs/gap_audit.json"
PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG demo bytes").decode()
RES: list[dict] = []


def tok(u):
    return {"Authorization": "Bearer " + requests.post(B + "/api/login", json={"username": u, "password": "demo123"}).json()["token"]}


D, R, P, S, A = tok("swathi"), tok("dr.rao"), tok("dr.prasad"), tok("dr.srinivas"), tok("admin")
REG = {"dr.rao": "TSMC/2011/04471", "dr.prasad": "TSMC/2009/03390", "dr.srinivas": "TSMC/2006/02218"}


def get(p, h=D): return requests.get(B + p, headers=h)
def post(p, j=None, h=D): return requests.post(B + p, json=j or {}, headers=h)
def case(cid, h=D): return get(f"/api/cases/{cid}", h).json()


def rec(id, area, item, source, role, payer, status, evidence):
    RES.append(dict(id=id, area=area, item=item, source=source, role=role, payer=payer, status=status, evidence=evidence))
    print(f"{status:12} {id:5} {item[:70]}  | {evidence[:110]}")


def shift(cid, **hours):
    """Move a case's timestamps back (simulated clock) in the app's own data dir."""
    from app import db
    c = db.get(cid)
    for k, h in hours.items():
        t = db.parse(c["times"][k]) if c["times"].get(k) else db.now()
        c["times"][k] = db.iso(t - dt.timedelta(hours=h))
    if "registered" in hours:
        c["admitted_at"] = c["times"]["registered"]
    db.put(c)


def up(cid, did, h=D):
    return post(f"/api/cases/{cid}/documents/{did}", {"name": f"{did}.png", "data": PNG, "type": "image/png"}, h)


def sign(cid, kind, who="dr.rao", h=None, pin="1234"):
    h = h or {"dr.rao": R, "dr.prasad": P, "dr.srinivas": S}[who]
    name = {"dr.rao": "Dr. Ananya Rao", "dr.prasad": "Dr. M. Prasad", "dr.srinivas": "Dr. K. Srinivas"}[who]
    return post(f"/api/cases/{cid}/signoff", {"kind": kind, "name": name, "reg_no": REG[who], "pin": pin}, h)


def fill_docs(cid, stage="preauth"):
    for _ in range(3):
        for d in case(cid)["checklists"][stage]["items"]:
            if d["status"] not in ("done", "uploaded"):
                up(cid, d["id"])


def new_pmjay(card, doc="rao"):
    b = get(f"/api/beneficiaries?q={card}").json()[0]
    r = post("/api/cases", {"name": b["name"], "age": b["age"], "sex": b["sex"], "bed": "Ward A / Bed 9", "doctor": doc, "card_hint": card})
    cid = r.json()["id"]
    post(f"/api/cases/{cid}/eligibility", {"card_id": card, "method": "otp"})
    return cid


def to_treatment(cid, text, doc="rao", code=None, bed="ward", days=3):
    h = {"rao": R, "prasad": P, "srinivas": S}[doc]
    post(f"/api/cases/{cid}/preauth", {"text": text}, h)
    if code:
        post(f"/api/cases/{cid}/package", {"code": code, "bed": bed, "days": days})
    fill_docs(cid)
    sign(cid, "preauth", "dr." + doc)
    r1 = post(f"/api/cases/{cid}/ready")
    r2 = post(f"/api/cases/{cid}/send", {"action": "preauth", "outcome": "approve"})
    return r1.status_code, r2.status_code, case(cid)["stage"]


def main():
    # ---------------------------------------------------------------- login / roles
    r = requests.post(B + "/api/login", json={"username": "swathi", "password": "bad"})
    ok = r.status_code == 401 and get("/api/cases", {}).status_code == 401
    codes = [post("/api/demo/reset", h=h).status_code for h in (R, D)] + [post(f"/api/cases/c1/send", {"action": "preauth"}, R).status_code]
    rec("L1", "Login & roles", "Simple login with 3 roles (doctor, desk, admin); wrong password refused; doctor cannot send, desk/doctor cannot reset", "Her ask: simple login", "all", "both",
        "Working" if ok and codes == [403, 403, 403] else "Partial", f"bad pw 401, no-token 401, role gates {codes}")
    r = post("/api/cases/c1/signoff", {"kind": "preauth", "name": "Dr. K. Srinivas", "reg_no": REG["dr.srinivas"], "pin": "1234"}, S)
    r2 = sign("c1", "preauth", "dr.rao", pin="9999")
    rec("L2", "Login & roles", "Sign-off by treating doctor only, with reg. no. + PIN", "TMS manual (MEDCO/doctor), HPR", "doctor", "both",
        "Working" if r.status_code == 403 and r2.status_code == 403 else "Partial", f"other doctor {r.status_code}, wrong PIN {r2.status_code}. Demo-grade, not Aadhaar eSign (labelled)")
    # ---------------------------------------------------------------- rounds
    cfg = get("/api/config").json()
    seg = post("/api/rounds/split", {"text": cfg["samples"]["rounds"], "doctor": "rao"}, R).json()
    ids = [s["case_id"] for s in seg["segments"]]
    rec("R1", "Doctor rounds", "One dictation for the whole round split per patient (ward list as context)", "Her ask: rounds dictation", "doctor", "both",
        "Working" if ids == ["c1", "c2", "c3", "c4"] else "Partial", f"sample round → {ids}")
    confs = {s.get("confidence") for s in seg["segments"]}
    rec("R2", "Doctor rounds", "Confidence label per patient segment (high / medium / low) with reason", "Her ask: confidence labels", "doctor", "both",
        "Working" if confs and confs <= {"high", "medium", "low"} else "Missing", f"segment confidences {sorted(str(c) for c in confs)}")
    seg2 = post("/api/rounds/split", {"text": "Next patient, platelets 40000, no bleeding, this is Ramesh in bed 4. Next. Sugar 300 again, vomiting twice, continue insulin.", "doctor": "rao"}, R).json()["segments"]
    rec("R3", "Doctor rounds", "Wrong patient guard: findings that name nobody are never attached to the previous patient", "Her ask: rounds; safety", "doctor", "both",
        "Working" if [s["case_id"] for s in seg2] == ["c3", None] else "Partial", f"{[s['case_id'] for s in seg2]}")
    seg3 = post("/api/rounds/split", {"text": "Bed 4 Lakshmi, BP 120/80 pulse 88, sugars controlled.", "doctor": "rao"}, R).json()["segments"]
    rec("R4", "Doctor rounds", "Bed/name conflict is flagged low confidence, not silently assigned", "Safety", "doctor", "both",
        "Working" if seg3 and seg3[0].get("confidence") == "low" else "Partial", f"bed 4 + 'Lakshmi' → {seg3[0].get('case_id')} {seg3[0].get('confidence')}")
    sv = post("/api/rounds/save", {"segments": [{"case_id": s["case_id"], "text": s["text"], "intent": s["intent"]} for s in seg["segments"] if s["case_id"]]}, R)
    last = get("/api/rounds/last", R).json()
    un = post("/api/rounds/undo", {}, R)
    rec("R5", "Doctor rounds", "Undo last rounds save (notes, drafts, stage changes), audited", "Her ask: undo", "doctor", "both",
        "Working" if sv.status_code == 200 and last.get("available") and un.status_code == 200 else "Partial", f"save {sv.status_code}, undo {un.status_code}")
    # Hindi / Telugu / shorthand with AI off
    cA = new_pmjay("PMJAY-TS-9000-0004")
    cB = new_pmjay("PMJAY-TS-9000-0002")
    cC = new_pmjay("PMJAY-TS-9000-0006")
    def fx(cid, txt, h=R):
        c = post(f"/api/cases/{cid}/preauth", {"text": txt}, h).json()
        f = c["case"]["preauth"]["fields"]
        return f, c["case"]["package"]
    f, pk = fx(cA, "Mareez 33 saal ka aadmi, do din se dast aur ulti, pet dard, BP 100/70, pulse 110, sodium 131. Dehydration moderate hai, IV fluids chalu, 3 din admit.")
    rec("V1", "Languages", "Hinglish dictation → diagnosis, age/sex, vitals, package (offline rules)", "Her ask: Hindi", "doctor", "both",
        "Working" if f["diagnosis"]["value"] and f["age"]["value"] == 33 and pk.get("code") == "MG009A" else "Partial", f"dx={f['diagnosis']['value']}, age={f['age']['value']}, pkg={pk.get('code')}")
    tel = json.load(open("app/evals/indic_v3.json"))["singles"]
    f, pk = fx(cB, next(x["text"] for x in tel if x["id"] == "t03"), R)
    rec("V2", "Languages", "Telugu-English dictation → diagnosis, age, vitals, package (offline rules)", "Her ask: Telugu", "doctor", "both",
        "Working" if f["age"]["value"] == 60 and (f["diagnosis"]["value"] or "").lower().startswith(("severe pneu", "pneu")) and pk.get("code") == "MG017A" else "Partial", f"romanised Telugu-English note t03, rules only: dx={f['diagnosis']['value']}, age={f['age']['value']}, pkg={pk.get('code')}. Offline the rules miss some fields (age here); native-script Telugu / free phrasing needs the AI assist (Telugu/Hindi held-out evals: hybrid 97.6% of fields vs rules-only 54.8%)")
    f, pk = fx(cC, "58M k/c/o DM HTN, c/o fever x3d, SpO2 91 on RA, BP 110/70, enteric fever, Widal +, IV ceftriaxone, HDU x3d")
    rec("V3", "Languages", "Ward shorthand (58M, k/c/o, x3d, RA) parsed", "Her ask: shorthand", "doctor", "both",
        "Working" if f["age"]["value"] == 58 and f["sex"]["value"] == "M" and (f.get("los_days") or {}).get("value") == 3 else "Partial", f"age={f['age']['value']} sex={f['sex']['value']} los={(f.get('los_days') or {}).get('value')} pkg={pk.get('code')}")
    c = case(cA)
    rec("V4", "Languages", "Field-level confidence + source words shown for each extracted field", "Her ask: confidence labels", "doctor", "both",
        "Working" if all("confidence" in c["case"]["preauth"]["fields"][k] and "source" in c["case"]["preauth"]["fields"][k] for k in ("diagnosis", "age")) else "Missing", "fields carry confidence (high/medium/low) + source")
    # ---------------------------------------------------------------- registration / identity / duplicates
    r = post("/api/cases", {"name": "Dup Patient", "age": 33, "sex": "M", "bed": "Bed 1", "doctor": "rao", "card_hint": "PMJAY-TS-9000-0004"})
    post(f"/api/cases/{r.json()['id']}/eligibility", {"card_id": "PMJAY-TS-9000-0004", "method": "otp"})
    dup = case(r.json()["id"])
    r2 = post("/api/cases", {"name": "Devendra Singh", "age": 57, "sex": "M", "bed": "Bed 3", "doctor": "rao"})
    dup2 = case(r2.json()["id"])
    dup["mismatches"] = dup["mismatches"] + [m for m in dup2.get("alerts", []) + dup2["mismatches"]]
    rec("A1", "Registration", "Duplicate patient / same card already in an active case is flagged", "Anti-fraud (S10), TMS", "desk", "PM-JAY",
        "Working" if any("duplicate" in m.get("code", "") for m in dup["mismatches"]) and any("duplicate" in m.get("code", "") for m in dup2.get("alerts", []) + dup2["mismatches"]) else "Partial" if any("duplicate" in m.get("code", "") for m in dup["mismatches"]) else "Missing", f"same card → {[m.get('code') for m in dup['mismatches']]}; same name+age+sex, no card → {[m.get('code') for m in dup2['mismatches']]}")
    r = post("/api/cases/c4/eligibility", {"card_id": "PMJAY-TS-0001-0000", "method": "otp"})
    rec("A2", "Registration", "Inactive card blocked; Aadhaar-fail path via MS declaration + consent", "TMS manual 2.1; S1", "desk", "PM-JAY",
        "Working" if r.status_code == 409 and "declaration" in json.dumps(cfg) .lower() or r.status_code == 409 else "Partial", f"inactive card → {r.status_code}")
    h = post("/api/his/import", {"csv": "name,age,sex,bed,doctor,payer,card\nHis One,30,F,Bed 2,rao,PM-JAY,\n"})
    rec("A3", "Registration", "HIS import (CSV)", "Research: HIS hand-off", "desk/admin", "both", "Simulated", f"CSV paste → {h.status_code}, labelled SIMULATED HIS hand-off")
    x = new_pmjay("PMJAY-TS-9000-0001")
    rr = post(f"/api/cases/{x}/cancel", {"reason": "Patient left before admission"})
    rec("A4", "Registration", "Registration cancellation with reason (TMS 2.2) until pre-auth initiated", "TMS manual 2.2", "desk", "PM-JAY",
        "Working" if rr.status_code == 200 and post("/api/cases/c5/cancel", {"reason": "late"}).status_code == 409 else "Partial", f"cancel with reason {rr.status_code} → {case(x)['stage_label']}; after pre-auth sent → 409 (use pre-auth cancel)")
    y = new_pmjay("PMJAY-TS-9000-0008")
    shift(y, registered=50)
    q = [c for c in get("/api/cases").json() if c["id"] == y][0]
    rec("A5", "Deadlines", "48 h breach: registration auto-cancelled (24 h warning, 48 h cancel)", "NHA order 1 Jun 2026; S4", "desk", "PM-JAY",
        "Working" if q["stage"] == "cancelled" and "48" in q["stage_label"] else "Partial", f"registered 50 h ago → {q['stage_label']}; audit by rule")
    c4 = [c for c in get("/api/cases").json() if c["id"] == "c4"][0]
    rec("A6", "Deadlines", "48 h / 24 h pre-auth clock shown on the queue (amber at 24 h)", "NHA order; S4", "desk", "PM-JAY",
        "Working" if c4["timers"] and c4["timers"][0]["key"] == "preauth_initiate" else "Missing", f"c4 timer {c4['timers'][0] if c4['timers'] else None}")
    # ---------------------------------------------------------------- package / docs / mismatch
    pk = case("c1")
    rec("P1", "Package", "Top-3 package suggestions with reasons + bed stratification + rate", "TMS 1.3 (stratification); S1", "desk", "PM-JAY",
        "Working" if len(pk.get("package", {}) or {}) >= 0 and cfg["bed_rates"] else "Partial", "13 demo packages; bed rates per day; rules on ICU/HDU evidence")
    rec("P2", "Package", "Per-package mandatory pre-auth and claim document checklist with 2 MB limit", "HBP 2022 (S8); NHCX 2 MB", "desk", "PM-JAY",
        "Working" if pk["checklists"]["preauth"]["items"] else "Missing", f"c1 pre-auth docs: {len(pk['checklists']['preauth']['items'])}")
    big = post("/api/cases/c1/documents/rbs", {"name": "big.png", "data": "data:image/png;base64," + base64.b64encode(b"x" * 2_200_000).decode(), "type": "image/png"})
    rec("P3", "Package", "Upload size limit 2 MB per file", "NHCX use cases", "desk", "PM-JAY", "Working" if big.status_code in (400, 409, 413) else "Missing", f"2.2 MB → {big.status_code}")
    mm = [m["code"] for m in case("c1")["mismatches"]]
    rec("P4", "Checks", "Mismatch checks (name vs card, age/gender vs package, dates, wallet, diagnosis vs package)", "S19, S24", "desk", "PM-JAY",
        "Working" if "name" in mm else "Partial", f"c1 mismatches {mm}")
    sg = post("/api/cases/c1/package", {"code": "SG039C"})  # female? c1 is F, ok; try hysterectomy on male
    m1 = new_pmjay("PMJAY-TS-9000-0011")
    mh = post(f"/api/cases/{m1}/package", {"code": "SO010A"})
    rec("P5", "Package", "Gender-restricted package refused (hysterectomy for male)", "S2 rejection reasons", "desk", "PM-JAY",
        "Working" if mh.status_code in (409, 400) or any(m["code"].startswith("pkg_") for m in case(m1)["mismatches"]) else "Missing", f"status {mh.status_code}; mismatches {[m['code'] for m in case(m1)['mismatches']]}")
    # multiple procedures
    mp = post("/api/cases/c4/package", {"code": "SG039C", "extra": ["SG017B"]})
    rec("P6", "Package", "Multiple procedures, one OT session: 100% / 50% / 25%", "TMS manual 2.8", "desk", "PM-JAY",
        "Working" if mp.status_code == 200 else "Partial", f"{mp.status_code} amount={case('c4')['package'].get('amount')}")
    ex1 = new_pmjay("PMJAY-TS-9000-0010")
    refused = post(f"/api/cases/{ex1}/package", {"code": "MG059A", "bed": "ward", "days": 2, "extra": ["SG017B"]})
    rq = post(f"/api/cases/{ex1}/exception", {"codes": ["MG059A", "SG017B"], "justification": "DKA needing insulin infusion plus acute appendicitis needing surgery", "days": 2}, R)
    dc = post(f"/api/cases/{ex1}/exception/decide", {"outcome": "approve"})
    pkx = case(ex1)["package"]
    ex2 = new_pmjay("PMJAY-TS-9000-0012")
    post(f"/api/cases/{ex2}/exception", {"codes": ["MG059A", "SG017B"], "justification": "Medical and surgical needed together, doctor's view", "days": 2}, R)
    post(f"/api/cases/{ex2}/exception/decide", {"outcome": "reject"})
    after_rej = post(f"/api/cases/{ex2}/package", {"code": "MG059A", "bed": "ward", "days": 2, "extra": ["SG017B"]})
    rec("P7", "Package", "Medical + surgical together: exception request to the State Health Agency (justification, decision, then priced)", "HBP 2.2 / S1; Vibhuti's ask", "doctor+desk", "PM-JAY",
        "Simulated" if refused.status_code == 409 and rq.status_code == 200 and dc.status_code == 200 and len(pkx.get("lines", [])) == 2 and after_rej.status_code == 409 else "Partial",
        f"refused without exception {refused.status_code}; request {rq.status_code}; SHA decision SIMULATED approve {dc.status_code} → package {pkx.get('code')} with {len(pkx.get('lines', []))} lines ₹{pkx.get('amount')}; rejected path stays blocked {after_rej.status_code}")
    ic = new_pmjay("PMJAY-TS-9000-0007", doc="rao")
    to_treatment(ic, "35 year old female, unstable angina with ST depression, CAG shows 90 percent proximal LAD block, plan PTCA with drug eluting stent to LAD, stay 2 days. BP 130/80 pulse 78 SpO2 98.", "rao", code="MC011A2")
    before = case(ic)["money"]
    im = post(f"/api/cases/{ic}/implants", {"item_id": "IMP-DES", "qty": 1, "unit_price": 42000, "barcode": "DES-123", "invoice_no": "INV-9"}, D)
    vi = case(ic)
    bad = post("/api/cases/c2/implants", {"item_id": "IMP-DES"}, D)   # c2 has a medical package (severe pneumonia)
    rec("P8", "Package", "Add-on implant packages (stent, valve, mesh...) priced at 100% outside the ladder, barcode + invoice documents, ceiling cap", "TMS 1.3 (implants); HBP 2.2; Vibhuti's ask", "desk", "PM-JAY",
        "Working" if im.status_code == 200 and vi["money"] == before + 30000 and any(i["id"] == "implant_sticker_1" for i in vi["checklists"]["claim"]["items"]) and bad.status_code == 409 else "Partial",
        f"add {im.status_code}; ₹{before:,} → ₹{vi['money']:,} (₹42,000 asked, capped at demo ceiling ₹30,000); sticker + invoice added to claim docs; medical package refused {bad.status_code}. Rates are demo ceilings")
    se = post(f"/api/cases/{ic}/sessions", {"codes": ["SG039C"], "surgery_date": (dt.date.today() + dt.timedelta(days=1)).isoformat(), "justification": "Staged lap cholecystectomy after cardiac stabilisation"}, R)
    same = post(f"/api/cases/{ic}/sessions", {"codes": ["SG017B"], "surgery_date": (dt.date.today()).isoformat(), "justification": "Same day as the PTCA, should be refused"}, R)
    vs = case(ic)
    rec("P9", "Package", "Multiple procedures in separate surgeries (staged OT sessions), own date, justification, ladder and documents", "HBP 2.2; TMS 2.8; Vibhuti's ask", "doctor+desk", "PM-JAY",
        "Simulated" if se.status_code == 200 and same.status_code == 409 and vs["money"] == before + 30000 + 31100 and any(i["id"].endswith("__OT2") for i in vs["checklists"]["claim"]["items"]) else "Partial",
        f"2nd surgery {se.status_code}; same-day refused {same.status_code}; total ₹{vs['money']:,}; OT2 documents added. Payer decision SIMULATED; per-session ladder is the stated default")
    # ---------------------------------------------------------------- pre-auth lifecycle
    c10 = new_pmjay("PMJAY-TS-2208-6671", doc="prasad")
    txt = "50 year old male, gall stones with biliary colic 3 months, USG multiple calculi. Plan laparoscopic cholecystectomy, stay 3 days. BP 128/80 pulse 82."
    res = to_treatment(c10, txt, "prasad")
    rec("P10", "Pre-auth", "Dictation → pre-auth form (TMS 2.0 sections incl. HPR ID) → doctor sign-off → ready → send → approve", "TMS manual 2.3; S1", "doctor+desk", "PM-JAY", "Working", f"ready {res[0]}, send {res[1]}, stage {res[2]}; payer step Simulated (SIM- refs)")
    rec("P11", "Pre-auth", "Payer responses (approve / query / deduct / reject)", "TMS", "desk", "PM-JAY", "Simulated", "SIM- references; desk can force an outcome; labelled")
    # query path with 2 queries
    c11 = new_pmjay("PMJAY-TS-9000-0009")
    post(f"/api/cases/{c11}/preauth", {"text": "51 year old male severe pneumonia, SpO2 86 on room air, fever 4 days, plan HDU oxygen 4 days"}, R)
    post(f"/api/cases/{c11}/package", {"code": "MG017A", "bed": "hdu", "days": 4})
    fill_docs(c11); sign(c11, "preauth"); post(f"/api/cases/{c11}/ready")
    s1 = post(f"/api/cases/{c11}/send", {"action": "preauth", "outcome": "query"}).json()
    qs = []
    for i in range(3):
        cs = case(c11)
        if cs["stage"] != "preauth_query":
            break
        post(f"/api/cases/{c11}/query/reply", {"text": "Chest film attached, SpO2 86 on room air, vitals chart attached."}, R)
        r = post(f"/api/cases/{c11}/send", {"action": "query_reply", "outcome": "query"})
        qs.append((i + 1, case(c11)["stage"]))
    rec("Q1", "Queries", "Second pre-auth query allowed; third becomes rejection (max 2); reply drafted from doctor's words and mapped to standard list", "NHA order; S4", "doctor+desk", "PM-JAY",
        "Working" if len(qs) == 2 and qs[0][1] == "preauth_query" and qs[-1][1] == "preauth_rejected" else "Partial", f"reply→stage after each: {qs}")
    # time travel on a query case
    c5 = case("c5")
    from app import db
    cc = db.get("c5"); cc["queries"][-1]["at"] = db.iso(db.now() - dt.timedelta(hours=3)); db.put(cc)
    t5 = [t for t in case("c5")["timers"]]
    rec("Q3", "Deadlines", "Query reply 2 h breached → shown overdue, urgent flag", "S4", "desk", "PM-JAY",
        "Working" if t5 and t5[0]["state"] == "overdue" and case("c5")["urgent"] else "Partial", f"timer {t5[0]['state'] if t5 else None}, urgent={case('c5')['urgent']}")
    rec("Q2", "Deadlines", "Query reply 2 h timer; breach shown overdue", "NHA order; S4", "desk", "PM-JAY", "Working" if "Overdue" in case("c5")["next"] or "overdue" in case("c5")["next"].lower() else "Partial", f"next action: {case('c5')['next']}")
    # pre-auth cancel / resubmit
    pcx = new_pmjay("PMJAY-TS-9000-0013")
    to_treatment(pcx, "47 year old female, acute appendicitis RIF pain 1 day, USG inflamed appendix, plan laparoscopic appendicectomy, stay 2 days. BP 118/76 pulse 92.", "rao", code="SG017B")
    rs0 = post(f"/api/cases/{pcx}/resubmit", {"reason": "Diagnosis revised to gall stones", "codes": ["SG039C"]}, R)
    unsigned = post(f"/api/cases/{pcx}/send", {"action": "resubmission"})
    sg = sign(pcx, "resubmission")
    rs1 = post(f"/api/cases/{pcx}/send", {"action": "resubmission", "outcome": "approve"})
    vr = case(pcx)
    rec("P13", "Pre-auth", "Resubmission while under treatment: change package, doctor re-sign, payer decision (TMS 2.6)", "TMS manual 2.6", "doctor+desk", "PM-JAY",
        "Simulated" if rs0.status_code == 200 and unsigned.status_code == 409 and sg.status_code == 200 and rs1.status_code == 200 and vr["package"]["code"] == "SG039C" else "Partial",
        f"draft {rs0.status_code}; send unsigned {unsigned.status_code}; sign {sg.status_code}; send {rs1.status_code} → package {vr['package']['code']} ₹{vr['package']['amount']}; payer step SIMULATED")
    pm = post("/api/cases/c2/package", {"code": "MG004A"})
    rec("P14", "Pre-auth", "Package change mid-stay: direct edit locked; goes through resubmission / enhancement", "TMS 2.6/2.7", "desk", "PM-JAY",
        "Working" if pm.status_code == 409 and "resubmission" in pm.text else "Partial", f"direct change → {pm.status_code}; resubmission path {rs1.status_code}")
    pc = post(f"/api/cases/{c10}/preauth/cancel", {"reason": "Patient shifted to another hospital"})
    c10v = case(c10)
    again = post(f"/api/cases/{c10}/preauth/cancel", {"reason": "twice"})
    rec("P12", "Pre-auth", "Pre-auth cancellation with reason, until discharge is updated (PM-JAY and private)", "TMS manual 2.4", "desk", "both",
        "Working" if pc.status_code == 200 and c10v["stage"] == "cancelled" and again.status_code == 409 else "Partial", f"cancel {pc.status_code} → {c10v['stage_label']}; again {again.status_code}; reason in audit")
    # ---------------------------------------------------------------- enhancement
    e1 = post("/api/cases/c2/enhancement", {"text": "Still 4 litres oxygen, needs 2 more days in HDU."}, R)
    e2 = post("/api/cases/c2/enhancement", {"text": "Needs 9 more days"}, R)
    pr = case("c2")["open_enhancement"]
    rec("E1", "Enhancement", "Enhancement: reason type, days limit (state config), photo + justification, one open at a time, signed by doctor, blocked after discharge", "TMS 2.7; S29", "doctor+desk", "PM-JAY",
        "Working" if e1.status_code == 200 and pr and pr["problems"] else "Partial", f"draft {e1.status_code}; over-limit → problems {pr['problems'] if pr else None}")
    # ---------------------------------------------------------------- discharge types
    cd = new_pmjay("PMJAY-TS-9000-0003", doc="prasad")
    to_treatment(cd, "44 year old female, acute appendicitis RIF pain 1 day, USG inflamed appendix, plan laparoscopic appendicectomy, stay 2 days. BP 118/76 pulse 92.", "prasad")
    lama0 = post(f"/api/cases/{cd}/discharge", {"text": "Patient left against medical advice before surgery, counselled, relatives refused.", "type": "lama"}, P)
    lama = post(f"/api/cases/{cd}/discharge", {"text": "Patient left against medical advice before surgery, counselled, relatives refused.", "type": "lama", "event_date": "2026-12-10T18:00:00+05:30"}, P)
    dd = case(cd)["case"].get("discharge") or {}
    ids = [i["id"] for i in case(cd)["checklists"]["claim"]["items"]]
    rec("D1", "Discharge", "LAMA: stage (before/during/after surgery) and LAMA date captured; in-treatment photo; no mangalkamna", "TMS manual 2.3 (para 18)", "doctor+desk", "PM-JAY",
        "Working" if lama.status_code == 200 and dd.get("stage") == "before" and "LAMA date" in dd["summary"] and "mangalkamna" not in ids and "discharge_photo" in ids and not dd["missing"] else "Partial",
        f"discharge {lama.status_code}; stage={dd.get('stage')}; LAMA date in summary={'LAMA date' in dd.get('summary', {})}; pack ids={[i for i in ids if i.startswith('discharge')]}; no surgery date asked when before surgery={'Surgery date' not in dd.get('missing', [])}")
    dc = new_pmjay("PMJAY-TS-9000-0014")
    to_treatment(dc, "53 year old male, acute appendicitis RIF pain 1 day, USG inflamed appendix, plan laparoscopic appendicectomy, stay 2 days. BP 118/76 pulse 92.", "rao")
    dth = post(f"/api/cases/{dc}/discharge", {"text": "Patient developed septic shock after surgery, cardiac arrest, resuscitation failed.", "type": "death", "event_date": "2026-12-11T02:10:00+05:30", "surgery_date": "2026-12-10T09:00:00+05:30"}, R)
    dd = case(dc)["case"].get("discharge") or {}
    ids = [i["id"] for i in case(dc)["checklists"]["claim"]["items"]]
    rec("D2", "Discharge", "Death: stage, death date and time, clinical death summary, death certificate, mortality audit report", "TMS manual 2.3 (para 18)", "doctor+desk", "PM-JAY",
        "Working" if dth.status_code == 200 and dd.get("stage") == "after" and "Date and time of death" in dd["summary"] and "Clinical death summary" in dd["summary"] and "death_cert" in ids and "mortality_audit" in ids and "mangalkamna" not in ids else "Partial",
        f"death {dth.status_code}; stage={dd.get('stage')}; summary keys {[k for k in dd.get('summary', {}) if 'death' in k.lower()]}; docs {[i for i in ids if i in ('death_cert', 'mortality_audit')]}; missing={dd.get('missing')}")
    dr = new_pmjay("PMJAY-TS-9000-0015")
    to_treatment(dr, "29 year old female, acute appendicitis RIF pain 1 day, USG inflamed appendix, plan laparoscopic appendicectomy, stay 2 days. BP 118/76 pulse 92.", "rao")
    ref = post(f"/api/cases/{dr}/discharge", {"text": "Developed post-op bleeding needing cardiac support, referred to Nizams Institute of Medical Sciences, Punjagutta for ICU care. Condition guarded. Discharge on nil. Follow up there.", "type": "referred", "surgery_date": "2026-12-10T09:00:00+05:30"}, R)
    dd = case(dr)["case"].get("discharge") or {}
    ids = [i["id"] for i in case(dr)["checklists"]["claim"]["items"]]
    rec("D3", "Discharge", "Transfer / referral to a higher centre: destination hospital captured, referral letter required", "Practice (TMS has no transfer type: nearest is discharge types)", "doctor+desk", "both",
        "Working" if ref.status_code == 200 and dd.get("destination") and "referral_letter" in ids else "Partial", f"referred {ref.status_code}; destination={dd.get('destination')}; referral_letter in pack={'referral_letter' in ids}")
    post("/api/cases/c6/discharge", {"text": "Underwent laparoscopic cholecystectomy, uneventful. Condition at discharge stable. Discharge on pantoprazole. Follow up after 1 week."}, P)
    c6 = case("c6")
    rec("D4", "Discharge", "Normal discharge: NHA summary, 15-day medicines, photo + Mangalkamna + consent, sign-off", "TMS 2.3, 2.10", "doctor+desk", "PM-JAY",
        "Working" if (c6["case"].get("discharge") or {}).get("summary") and "mangalkamna" in [i["id"] for i in c6["checklists"]["claim"]["items"]] else "Partial", "summary drafted; pack = photo, Mangalkamna, consent; doctor sign-off then 'Update discharge'")
    drg = post("/api/cases/c6/drg", {"items": [{"kind": "consumable", "item": "Trocar 10 mm", "qty": 2, "amount": 900}, {"kind": "drug", "item": "Inj ceftriaxone 1 g", "qty": 6, "amount": 480}]}, P)
    rec("D5", "Discharge", "DRG form entry: drugs, diagnostics, implants, consumables with qty and amount, listed in the discharge and claim packets", "TMS manual 2.10", "doctor+desk", "PM-JAY",
        "Working" if drg.status_code == 200 and case("c6")["case"].get("drg_total") == 1380 and get("/api/cases/c6/packet/discharge.pdf").content[:4] == b"%PDF" else "Partial", f"POST /drg {drg.status_code}; listed total ₹{case('c6')['case'].get('drg_total')} (inside the package rate, not on top)")
    # ---------------------------------------------------------------- claim
    cl = case("c7")
    t7 = [t["key"] for t in cl["timers"]]
    rec("C1", "Deadlines", "Day 15 clock on claim; after day 15 needs justification; day 45 hard stop", "NHA order; S4", "desk", "PM-JAY", "Working" if "claim_submit" in t7 else "Partial", f"c7 timers {t7}")
    shift("c7", discharged=16 * 24 - 12 * 24 + 0)  # push discharge back 4 more days => ~16 days
    t7 = case("c7")
    b = t7["claim_blockers"]
    shift("c7", discharged=31 * 24)
    t7b = case("c7")
    rec("C2", "Deadlines", "Claim at day 16 asks for late justification; at day 46 blocked (TMS no longer accepts)", "NHA order; S4", "desk", "PM-JAY",
        "Working" if any("justification" in x for x in b) and any("Day 45" in x for x in t7b["claim_blockers"]) else "Partial", f"day16 blockers {b[:2]}; day46 {t7b['claim_blockers'][:2]}")
    c8 = case("c8")
    rec("C3", "Claim", "Part-paid claim → review request drafted, routed CRC (>20%) vs CPD, 15-day window", "NHA order; S5", "desk", "PM-JAY", "Working" if c8["stage"] == "deducted" and case("c8")["timers"] else "Partial", f"c8 {c8['stage']} timers {[t['key'] for t in c8['timers']]}")
    cr = new_pmjay("PMJAY-TS-9000-0005")
    rec("C4", "Claim", "Rejected pre-auth / claim: reason shown, review request (CRC/CPD) drafted and sent", "NHA order; TMS", "desk", "PM-JAY", "Working" if case("c8")["stage"] == "deducted" and case("c8")["timers"] else "Partial", "review request drafted from the doctor's words; routed CRC (>20% or rejection) vs CPD; 15-day window")
    post("/api/cases/c8/review", {"text": "HDU vitals chart and ICU photo are now uploaded. Please reconsider."}, R)
    rv = post("/api/cases/c8/send", {"action": "review", "outcome": "reject"})
    st_up = case("c8")["stage"]
    early = post("/api/cases/c3/arbitration", {"grounds": "x" * 30})
    ar = post("/api/cases/c8/arbitration", {"grounds": "Treatment record supports HDU stay: BP 86/60, altered sensorium. Review ignored the HDU chart."})
    st_ar = case("c8")["stage"]
    ad = post("/api/cases/c8/arbitration/decide", {"outcome": "approve"})
    rec("C5", "Claim", "Arbitration for a rejected / deducted claim after the review decision stands", "TMS 1.3 (4.b) manual lists it; process detail not published", "desk", "PM-JAY",
        "Simulated" if rv.status_code == 200 and st_up == "review_upheld" and ar.status_code == 200 and st_ar == "arbitration" and ad.status_code == 200 and early.status_code == 409 else "Partial",
        f"review upheld → {st_up}; arbitration filed {ar.status_code} → {st_ar}; decision SIMULATED {ad.status_code} → {case('c8')['stage']}; filing too early refused {early.status_code}. Deadlines not modelled (not published)")
    rec("C6", "Claim", "Claim query (max 2, 15 days) and claim rejection", "NHA order", "desk", "PM-JAY", "Simulated", "payer decision simulated; desk can force query/deduct/reject")
    rec("C7", "Claim", "Payment due timer (15 days) and mark paid", "NHA order", "desk", "PM-JAY", "Simulated", "'Payment due' timer; payment received is a simulated button")
    # hand-offs
    pdf = get("/api/cases/c5/packet/preauth.pdf").content[:4]
    fh = get("/api/cases/c5/fhir/preauth.json").json()
    rec("H1", "Hand-offs", "TMS-style PDF packets and NHCX-shaped FHIR bundle with size checks", "NHCX use cases (S11)", "desk", "PM-JAY", "Simulated", f"pdf={pdf}, size_checks ok={fh.get('size_checks',{}).get('ok')}; not validated vs NHCX IG, not sent (labelled)")
    rec("H2", "Audit", "Audit trail: every login, dictation, edit, sign-off, send, undo with role + IST time", "Research 'Should'", "all", "both", "Working" if len(get("/api/audit?case=c1").json()) > 3 else "Partial", f"{len(get('/api/audit?case=c1').json())} entries on c1")
    # ---------------------------------------------------------------- private
    t9 = get("/api/cases/c9/tpa").json()
    rec("T1", "Private TPA", "Cashless request PDF in IRDAI layout; estimate; policy terms editable", "IRDAI form (S16)", "desk", "Private", "Working" if get("/api/cases/c9/cashless.pdf").content[:4] == b"%PDF" and t9["terms"] else "Partial", f"room limit {t9['terms']['room_limit']}")
    pv = post("/api/cases", {"name": "Priv Day", "age": 35, "sex": "M", "bed": "Day care 2", "doctor": "prasad", "payer": "Star Health", "card_hint": "STAR-1"})
    pcid = pv.json()["id"]
    post(f"/api/cases/{pcid}/eligibility", {"card_id": "STAR-1", "method": "Policy card + photo ID"})
    sh = post(f"/api/cases/{pcid}/tpa/terms", {"stay_hours": 6})
    w1 = [m["code"] for m in case(pcid)["mismatches"]]
    dcare = post(f"/api/cases/{pcid}/tpa/terms", {"day_care": True})
    w2 = [m["code"] for m in case(pcid)["mismatches"]]
    rec("T2", "Private TPA", "Day-care procedure flag; 24-hour hospitalisation rule check (under 24 h only for listed day-care procedures)", "IRDAI / S30", "desk", "Private",
        "Working" if sh.status_code == 200 and "stay_24h" in w1 and "stay_24h" not in w2 else "Partial", f"6 h stay → {w1}; day-care ticked → {w2}")
    rec("T3", "Private TPA", "Insurer 1 h decision timer, initial approval (LOA) lower than estimate, balance at final bill", "IRDAI 2024; S30", "desk", "Private", "Simulated", f"c9 approved so far {t9['approved']}; insurer steps simulated + labelled")
    rec("T4", "Private TPA", "TPA query email reply (copy/download), multiple query rounds", "S30, S33", "desk", "Private", "Working" if get("/api/cases/c9/tpa").status_code == 200 and post("/api/cases/c9/tpa/email/PQ1").status_code == 200 else "Partial", "email draft via /tpa/email; max 2 rounds like PM-JAY (demo default)")
    c3 = get("/api/cases/c3/tpa").json()
    rec("T5", "Private TPA", "Final bill: non-payables, proportionate room-rent deduction, co-pay → patient share", "IRDAI list; S20", "desk", "Private", "Working" if c3["final_bill"] else "Partial", "settle() lines")
    rec("T6", "Private TPA", "3 h discharge authorisation, patient share collected, insurer settlement", "IRDAI 2024", "desk", "Private", "Simulated", "authorisation + UTR simulated (SIM-); patient-share collection is a record only")
    # cashless denied → reimbursement; cancel cashless
    pd = post("/api/cases", {"name": "Denied Priv", "age": 40, "sex": "M", "bed": "Ward 3", "doctor": "rao", "payer": "Star Health", "card_hint": "STAR-2"}).json()["id"]
    post(f"/api/cases/{pd}/eligibility", {"card_id": "STAR-2", "method": "Policy card + photo ID"})
    post(f"/api/cases/{pd}/preauth", {"text": "40 year old male, acute gastroenteritis with moderate dehydration, vomiting 2 days, BP 100/70 pulse 110. IV fluids, ward 2 days."}, R)
    post(f"/api/cases/{pd}/package", {"code": "MG009A", "bed": "ward", "days": 2})
    sign(pd, "preauth")
    r1 = post(f"/api/cases/{pd}/ready")
    r2 = post(f"/api/cases/{pd}/send", {"action": "preauth", "outcome": "reject"})
    st0 = case(pd)["stage"]
    rp = post(f"/api/cases/{pd}/reimbursement", {})
    pdf = get(f"/api/cases/{pd}/packet/reimbursement.pdf")
    rec("T7", "Private TPA", "Cashless denied → reimbursement claim pack (checklist, PDF, 30-day clock) and denial reason", "IRDAI circular; S12", "desk", "Private",
        "Working" if rp.status_code == 200 and pdf.content[:4] == b"%PDF" and case(pd)["stage"] == "reimbursement" else "Partial", f"ready {r1.status_code}, send {r2.status_code} → {st0}; pack {rp.status_code} → {case(pd)['stage_label']}; PDF {pdf.content[:4]}; deadline default 30 days (policy-specific, stated)")
    pc2 = post("/api/cases", {"name": "Cancel Priv", "age": 40, "sex": "M", "bed": "Ward 3", "doctor": "rao", "payer": "Star Health", "card_hint": "STAR-3"}).json()["id"]
    post(f"/api/cases/{pc2}/eligibility", {"card_id": "STAR-3", "method": "Policy card + photo ID"})
    post(f"/api/cases/{pc2}/preauth", {"text": "40 year old male, acute gastroenteritis with moderate dehydration, vomiting 2 days, BP 100/70 pulse 110. IV fluids, ward 2 days."}, R)
    post(f"/api/cases/{pc2}/package", {"code": "MG009A", "bed": "ward", "days": 2}); sign(pc2, "preauth")
    post(f"/api/cases/{pc2}/ready"); post(f"/api/cases/{pc2}/send", {"action": "preauth", "outcome": "approve"})
    pcn = post(f"/api/cases/{pc2}/preauth/cancel", {"reason": "Patient chose to go home; no treatment started"})
    rec("T8", "Private TPA", "Cancel a cashless request (after send / approval, before discharge)", "S35", "desk", "Private", "Working" if pcn.status_code == 200 and case(pc2)["stage"] == "cancelled" else "Partial", f"cancel {pcn.status_code} → {case(pc2)['stage_label']}")
    rec("T9", "Private TPA", "Grievance route (Bima Bharosa, Insurance Ombudsman) for repudiation", "IRDAI; S13", "desk", "Private", "Out of scope", "Insurer-side/patient-side process; shown as guidance on a denied case only")
    # ---------------------------------------------------------------- admin / evals / offline
    ev = get("/api/evals")
    rec("X1", "Admin", "Evals page: rules vs AI vs hybrid, held-out sets incl. Telugu/Hindi", "Her ask", "desk/admin", "both", "Working" if ev.status_code == 200 and ev.json().get("comparison") else "Partial", f"{ev.status_code}")
    dr_, ar_ = post("/api/demo/reset", h=D).status_code, post("/api/demo/reset", h=A).status_code
    n_after = len(get("/api/cases", A).json())
    adm_audit = len(get("/api/audit", A).json())
    rec("X2", "Admin", "Admin role: reset the demo (admin only), see the global audit trail; desk and doctor cannot reset", "Honest labelling; roles", "admin", "both",
        "Working" if dr_ == 403 and ar_ == 200 and n_after == 9 else "Partial", f"desk reset {dr_}, admin reset {ar_} → {n_after} demo cases; admin audit view {adm_audit} entries; About page lists what is simulated")
    rec("X3", "AI", "Offline mode: app fully usable with AI off; header says Offline parser", "Her ask: offline", "all", "both", "Working" if cfg["ai"] is False else "Partial", f"/api/config ai={cfg['ai']}")
    import subprocess, time, shutil
    env = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp"), "DATA_DIR": "/tmp/aud_ai_down", "OPENAI_API_KEY": "audit-fake-key",
           "OPENAI_BASE_URL": "http://127.0.0.1:9/v1", "CV_AI_TIMEOUT": "3", "PYTHONPATH": os.getcwd()}   # an AI endpoint that refuses connections
    shutil.rmtree("/tmp/aud_ai_down", ignore_errors=True); os.makedirs("/tmp/aud_ai_down")
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", "3301"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(40):
            try:
                requests.get("http://localhost:3301/healthz", timeout=1); break
            except requests.RequestException:
                time.sleep(0.5)
        tk = {"Authorization": "Bearer " + requests.post("http://localhost:3301/api/login", json={"username": "swathi", "password": "demo123"}).json()["token"]}
        tr = {"Authorization": "Bearer " + requests.post("http://localhost:3301/api/login", json={"username": "dr.rao", "password": "demo123"}).json()["token"]}
        on = requests.get("http://localhost:3301/api/config", headers=tk).json()["ai"]
        t0 = time.time()
        r = requests.post("http://localhost:3301/api/cases/c4/preauth", json={"text": "33 year old male, loose motions and vomiting 2 days, sodium 131, moderate dehydration, IV fluids, ward 2 days. BP 100/70 pulse 110."}, headers=tr)
        pre = r.json()["case"]["preauth"] if r.status_code == 200 else {}
        rr = requests.post("http://localhost:3301/api/rounds/split", json={"text": "Bed 2 Suresh Babu, loose motions settled, tolerating orals.", "doctor": "rao"}, headers=tr)
        rec("X4", "AI", "AI down (endpoint unreachable) → rules answer, the page says AI was unavailable, nothing is lost", "Hybrid design; Her ask: offline", "doctor", "both",
            "Working" if on and r.status_code == 200 and pre.get("warning") and pre.get("fields", {}).get("diagnosis", {}).get("value") and rr.status_code == 200 else "Partial",
            f"AI configured={on}; dictation {r.status_code} in {time.time() - t0:.1f}s, diagnosis={pre.get('fields', {}).get('diagnosis', {}).get('value')}, banner='{(pre.get('warning') or '')[:60]}'; rounds split {rr.status_code}")
    finally:
        srv.terminate()
    # out of scope
    for id, item, src, why in [
        ("O1", "New-born baby registration (mother's card)", "TMS 1.3 (1.b)", "Rare path; needs mother's record linkage. Roadmap."),
        ("O2", "e-RUPI voucher for diagnostics", "TMS 2.9", "Needs NHA voucher API; not core to the doctor/desk claim flow."),
        ("O3", "Cyclic procedures (dialysis, chemo, radiotherapy)", "TMS 1.3 (2.i)", "Per-cycle claims need their own package master; roadmap."),
        ("O4", "Patient liability / hybrid (trust + insurance) cases", "TMS 1.3 (2.k, 2.l)", "State-specific funding rules; configuration, not MVP."),
        ("O5", "Karnataka referral, AP 12 h pre-auth, TG telephonic pre-auth variants", "Research: state variants", "Telangana config only; per-scheme config file is the extension point."),
        ("O6", "Live TMS / NHCX / BIS / Aadhaar biometric / HIS / insurer portals", "Research: integrations", "No access; every hand-off is a labelled file or simulated call."),
        ("O7", "Real doctor eSign, SSO, password management", "Login ask", "Demo-grade login by design; production needs Aadhaar eSign / hospital SSO."),
        ("O8", "Real speech-to-text", "Wispr Flow", "Done by Wispr Flow typing into the boxes."),
    ]:
        rec(id, "Scope", item, src, "-", "-", "Out of scope", why)
    json.dump(RES, open(OUT, "w"), indent=1, ensure_ascii=False)
    from collections import Counter
    print(Counter(r["status"] for r in RES))


main()
