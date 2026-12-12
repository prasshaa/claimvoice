"""End-to-end API tests on the seeded demo (offline parser, no API key)."""
import base64
import os
import tempfile

os.environ["DATA_DIR"] = tempfile.mkdtemp()
for _k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "OPENAI_BASE_URL", "CV_GEMINI_KEY_FILE", "CV_LLM_PROVIDER", "GCP_SA_KEY_JSON", "CV_LLM_CACHE"):  # tests never call a real AI
    os.environ.pop(_k, None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import seed  # noqa: E402
from app.main import app  # noqa: E402

D: dict = {}    # Authorization headers, filled per test by logging in (demo users)
DR: dict = {}
DRP: dict = {}
ADM: dict = {}
PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG demo bytes").decode()


@pytest.fixture()
def cl():
    with TestClient(app) as c:
        seed.reset()
        for h, u in ((D, "swathi"), (DR, "dr.rao"), (DRP, "dr.prasad"), (ADM, "admin")):
            r = c.post("/api/login", json={"username": u, "password": "demo123"})
            assert r.status_code == 200, r.text
            h.clear(); h["Authorization"] = "Bearer " + r.json()["token"]
        yield c


def sign(cl, cid, kind, hdr=None, pin="1234"):
    from app import auth
    u = auth.lookup((hdr or DR)["Authorization"][7:])
    return cl.post(f"/api/cases/{cid}/signoff", json={"kind": kind, "name": u["name"], "reg_no": u["reg_no"], "pin": pin}, headers=hdr or DR)


def up(cl, cid, did):
    r = cl.post(f"/api/cases/{cid}/documents/{did}", json={"name": f"{did}.png", "data": PNG, "type": "image/png"}, headers=D)
    assert r.status_code == 200, r.text
    return r.json()


def test_queue_and_config(cl):
    q = cl.get("/api/cases").json()
    assert len(q) == 9
    assert {c["id"] for c in q} == {f"c{i}" for i in range(1, 10)}
    cfg = cl.get("/api/config").json()
    assert cfg["ai"] is False and any(p["code"] == "MG059A" for p in cfg["packages"])
    assert cl.get("/healthz").json()["ok"]


def test_rounds_split_four_patients(cl):
    r = cl.post("/api/rounds/split", json={"text": seed.ROUNDS_SAMPLE, "doctor": "rao"}).json()
    segs = r["segments"]
    assert [s["case_id"] for s in segs] == ["c1", "c2", "c3", "c4"], [(s["case_id"], s["why"]) for s in segs]
    intents = {s["case_id"]: s["intent"] for s in segs}
    assert intents["c1"] == "admission" and intents["c2"] == "enhancement" and intents["c3"] == "discharge"
    out = cl.post("/api/rounds/save", json={"segments": [{"case_id": s["case_id"], "text": s["text"], "intent": s["intent"]} for s in segs]}, headers=DR).json()
    assert all(x["ok"] for x in out["results"] if x["case_id"] != "c4"), out
    c1 = cl.get("/api/cases/c1").json()
    assert c1["package"]["code"] == "MG059A"


def test_full_pmjay_path_c1(cl):
    cl.post("/api/cases/c1/preauth", json={"text": seed.ROUNDS_SAMPLE.split("Next,")[0]}, headers=DR)
    c = cl.get("/api/cases/c1").json()
    assert any(m["code"] == "name" for m in c["mismatches"])
    r = cl.post("/api/cases/c1/ready", headers=D)
    assert r.status_code == 409  # name mismatch / documents block
    cl.post("/api/cases/c1/fix", json={"action": "use_card_name"}, headers=D)
    c = cl.get("/api/cases/c1").json()
    for d in c["checklists"]["preauth"]["items"]:
        if d["status"] not in ("done", "uploaded"):
            up(cl, "c1", d["id"])
    r = cl.post("/api/cases/c1/ready", headers=D)
    assert r.status_code == 409 and "sign-off" in r.json()["detail"]
    assert sign(cl, "c1", "preauth", pin="0000").status_code == 403
    assert sign(cl, "c1", "preauth", DRP).status_code == 403          # not the treating doctor
    assert sign(cl, "c1", "preauth").status_code == 200
    r = cl.post("/api/cases/c1/ready", headers=D)
    assert r.status_code == 200, r.text
    r = cl.post("/api/cases/c1/send", json={"action": "preauth", "outcome": "approve"}, headers=D).json()
    assert r["stage"] == "in_treatment"
    # pdf + fhir
    pdf = cl.get("/api/cases/c1/packet/preauth.pdf").content
    assert pdf[:4] == b"%PDF"
    assert any(a["action"] == "Signed off: pre-auth request" for a in cl.get("/api/audit?case=c1").json())
    b = cl.get("/api/cases/c1/fhir/preauth.json").json()
    assert b["protocol_headers"]["x-hcx-workflow_id"].startswith("12") or "12" in str(b["protocol_headers"])


def test_query_reply_c5(cl):
    r = cl.post("/api/cases/c5/query/reply", json={"text": seed.QUERY_REPLY_SAMPLE}, headers=DR).json()
    q = [q for q in r["case"]["queries"] if q["status"] == "open"][0]
    assert q.get("reply")
    up(cl, "c5", "cag_stills"); up(cl, "c5", "echo")
    r = cl.post("/api/cases/c5/send", json={"action": "query_reply", "outcome": "approve"}, headers=D).json()
    assert r["stage"] == "in_treatment"


def test_enhancement_c2(cl):
    r = cl.post("/api/cases/c2/enhancement", json={"text": seed.ENHANCEMENT_SAMPLE}, headers=DR).json()
    e = r["case"]["enhancements"][-1]
    assert e["extra_days"] == 2
    bad = cl.post("/api/cases/c2/send", json={"action": "enhancement", "outcome": "approve"}, headers=D)
    assert bad.status_code == 409  # needs enhancement photo
    up(cl, "c2", "enh_photo")
    assert cl.post("/api/cases/c2/send", json={"action": "enhancement", "outcome": "approve"}, headers=D).status_code == 409  # not signed
    assert sign(cl, "c2", "enhancement").status_code == 200
    r = cl.post("/api/cases/c2/send", json={"action": "enhancement", "outcome": "approve"}, headers=D).json()
    assert r["package"]["days"] == 6


def test_enhancement_blocked_after_discharge(cl):
    r = cl.post("/api/cases/c7/enhancement", json={"text": "2 more days ICU"}, headers=DR)
    assert r.status_code == 409


def test_discharge_and_claim_c6(cl):
    r = cl.post("/api/cases/c6/discharge", json={"text": seed.DISCHARGE_SAMPLE}, headers=DR).json()
    assert r["case"]["discharge"]["summary"]
    for d in ("discharge_photo", "mangalkamna", "discharge_consent"):
        up(cl, "c6", d)
    r = cl.post("/api/cases/c6/send", json={"action": "discharge"}, headers=D)
    assert r.status_code == 409 and "sign off" in r.json()["detail"]
    assert sign(cl, "c6", "discharge", DRP).status_code == 200
    r = cl.post("/api/cases/c6/send", json={"action": "discharge"}, headers=D)
    assert r.status_code == 200, r.text
    c = r.json()
    for d in c["checklists"]["claim"]["items"]:
        if d["status"] not in ("done", "uploaded"):
            up(cl, "c6", d["id"])
    cl.post("/api/cases/c6/claim", json={"bill_no": "B-1", "bill_date": "2026-12-09", "bill_amount": 20000}, headers=D)
    r = cl.post("/api/cases/c6/send", json={"action": "claim", "outcome": "deduct"}, headers=D)
    assert r.status_code == 200, r.text
    assert r.json()["stage"] == "deducted"
    assert cl.get("/api/cases/c6/packet/claim.pdf").content[:4] == b"%PDF"


def test_review_c8(cl):
    r = cl.post("/api/cases/c8/review", json={"text": seed.REVIEW_SAMPLE}, headers=D).json()
    assert r["case"]["review"]["route"].startswith("CRC")
    r = cl.post("/api/cases/c8/send", json={"action": "review", "outcome": "approve"}, headers=D).json()
    assert r["stage"] in ("claim_approved", "paid")


def test_upload_limit(cl):
    big = base64.b64encode(b"0" * (2 * 1024 * 1024 + 10)).decode()
    r = cl.post("/api/cases/c1/documents/xray", json={"name": "big.jpg", "data": big}, headers=D)
    assert r.status_code == 409 and "2 MB" in r.json()["detail"]


def test_register_and_eligibility(cl):
    r = cl.post("/api/cases", json={"name": "Test Patient", "age": 40, "sex": "M", "bed": "Bed 30"}, headers=D).json()
    cid = r["id"]
    bad = cl.post(f"/api/cases/{cid}/eligibility", json={"card_id": "NOPE"}, headers=D)
    assert bad.status_code == 404
    imp = cl.post("/api/his/import", json={"csv": "name,age,sex,bed,doctor,payer,card\nA B,30,F,Bed 1,rao,PM-JAY,\n"}, headers=D).json()
    assert len(imp["created"]) == 1


def test_audit(cl):
    cl.post("/api/cases/c2/notes", json={"text": "SpO2 93, afebrile"}, headers=DR)
    a = cl.get("/api/audit?case=c2").json()
    assert a[0]["action"] == "Daily note dictated" and a[0]["actor"] == "Dr. Ananya Rao"


def test_evals_endpoint(cl):
    r = cl.get("/api/evals").json()
    assert r["n"] >= 150 and r["metrics"] and r["failure_modes"] and r["heldout"]["n"] == 16


def test_ai_down_falls_back_to_offline(cl, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-invalid")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:9")  # nothing listens here
    monkeypatch.setenv("CV_LLM_CACHE", os.path.join(os.environ["DATA_DIR"], "nocache.json"))
    r = cl.post("/api/cases/c1/preauth", json={"text": seed.ROUNDS_SAMPLE.split("Next,")[0]}, headers=DR).json()
    pr = r["case"]["preauth"]
    assert pr["engine"] == "offline" and pr["warning"] and "AI unavailable" in pr["warning"]
    assert r["package"]["code"] == "MG059A"


def test_rounds_never_attach_unnamed(cl):
    txt = "Bed 12, Lakshmi Devi, sugar 320, ketones positive. Next. Sugar 300 again, vomiting twice, continue insulin."
    segs = cl.post("/api/rounds/split", json={"text": txt, "doctor": "rao"}).json()["segments"]
    assert [s["case_id"] for s in segs] == ["c1", None], segs
    assert segs[1]["confidence"] == "low" and "pick" in segs[1]["why"].lower()


def test_rounds_name_after_findings_and_return(cl):
    txt = ("Next patient, platelets 40000, no bleeding, this is Ramesh Kumar. "
           "Bed 9 Venkat Rao, stepped down to ward. Going back to Ramesh, NS1 positive.")
    segs = cl.post("/api/rounds/split", json={"text": txt, "doctor": "rao"}).json()["segments"]
    assert [s["case_id"] for s in segs] == ["c3", "c2", "c3"], [(s["case_id"], s["text"]) for s in segs]
    assert segs[2]["confidence"] == "low"  # duplicate patient: flagged, doctor decides merge or keep


def test_rounds_ai_path_scored_deterministically(cl, monkeypatch):
    from app import llm
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    fake = {"parts": [{"text": "Sugar 300, ketones positive, this is Lakshmi in bed 12", "patient_id": "c1"},
                      {"text": "His platelets are 40000", "patient_id": "c3"}]}
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: fake)
    segs = cl.post("/api/rounds/split", json={"text": "x", "doctor": "rao"}).json()["segments"]
    assert segs[0]["engine"] == "ai" and segs[0]["case_id"] == "c1" and segs[0]["confidence"] == "high"
    assert segs[1]["case_id"] == "c3" and segs[1]["confidence"] == "low"  # pronoun only: pre-filled but flagged


def test_rounds_undo_last_save(cl):
    before = cl.get("/api/cases/c2").json()["case"]
    out = cl.post("/api/rounds/save", json={"segments": [{"case_id": "c2", "text": "Stable, plan discharge tomorrow.", "intent": "discharge"}]}, headers=DR).json()
    assert out["undo"]["available"]
    assert len(cl.get("/api/cases/c2").json()["case"]["notes"]) == len(before["notes"]) + 1
    r = cl.post("/api/rounds/undo", headers=DR)
    assert r.status_code == 200, r.text
    after = cl.get("/api/cases/c2").json()["case"]
    assert len(after["notes"]) == len(before["notes"]) and after.get("discharge_planned") == before.get("discharge_planned")
    assert any(a["action"] == "Rounds save undone" for a in cl.get("/api/audit?case=c2").json())
    assert cl.post("/api/rounds/undo", json={"again": True}, headers=DR).status_code == 404   # a deliberate second undo (not a double-click)


def test_login_roles(cl):
    from fastapi.testclient import TestClient as TC
    with TC(app) as anon:
        assert anon.get("/api/cases").status_code == 401
        assert anon.post("/api/login", json={"username": "swathi", "password": "nope"}).status_code == 401
        assert anon.get("/api/demo-users").status_code == 200
    assert cl.get("/api/session", headers=DR).json()["user"]["role"] == "doctor"
    assert cl.post("/api/cases/c1/send", json={"action": "preauth"}, headers=DR).status_code == 403   # doctors don't submit
    assert cl.post("/api/cases/c1/signoff", json={"kind": "preauth", "name": "x", "reg_no": "y", "pin": "1"}, headers=D).status_code == 403
    assert cl.post("/api/demo/reset", headers=D).status_code == 403
    assert cl.post("/api/demo/reset", headers=ADM).status_code == 200


def test_redictation_clears_signoff(cl):
    cl.post("/api/cases/c1/preauth", json={"text": seed.ROUNDS_SAMPLE.split("Next,")[0]}, headers=DR)
    assert sign(cl, "c1", "preauth").status_code == 200
    assert cl.get("/api/cases/c1").json()["case"]["signoffs"].get("preauth")
    cl.post("/api/cases/c1/preauth", json={"text": seed.ROUNDS_SAMPLE.split("Next,")[0] + " Estimate 60000."}, headers=DR)
    assert not cl.get("/api/cases/c1").json()["case"]["signoffs"].get("preauth")


def test_tpa_cashless_c9_query_email_and_form(cl):
    t = cl.get("/api/cases/c9/tpa").json()
    assert t["terms"]["room_limit"] == 5000 and t["estimate"]["_total"] > 0
    assert cl.get("/api/cases/c9/cashless.pdf").content[:4] == b"%PDF"
    cl.post("/api/cases/c9/query/reply", json={"text": "USG dated today shows multiple gall stones; symptoms 4 months; no past surgery. Patient chose a private room and accepted proportionate deduction."}, headers=DRP)
    d = cl.post("/api/cases/c9/tpa/email/PQ1", headers=D).json()
    assert d["to"].endswith(".example") and "PQ1" in d["subject"] and "room-rent limit" in d["body"]
    assert "attachment" in cl.get("/api/cases/c9/tpa/email/PQ1.txt").headers["content-disposition"]
    r = cl.post("/api/cases/c9/send", json={"action": "query_reply", "outcome": "approve"}, headers=D).json()
    assert r["stage"] == "in_treatment" and cl.get("/api/cases/c9/tpa").json()["approved"] > 0


def test_tpa_final_bill_settlement_c3(cl):
    t = cl.get("/api/cases/c3/tpa").json()
    bill = {"items": {"room": 10000, "nursing": 3000, "consult": 4000, "investigations": 9000, "medicines": 14000}, "days": 4, "room_rate": 4000,
            "non_payable": [{"item": "Admission kit", "amount": 600}]}
    r = cl.post("/api/cases/c3/tpa/bill", json=bill, headers=D).json()
    se = r["settlement"]
    assert se["total"] == 40600 and se["non_payable"] == 600
    assert se["proportionate"] == round(17000 * (1 - 3000 / 4000))           # room-linked heads only
    assert se["copay"] == round((40000 - se["proportionate"]) * 0.10)
    assert se["insurer"] + se["patient"] == se["total"]
    cl.post("/api/cases/c3/discharge", json={"text": "Platelets recovered to 1.2 lakh, afebrile 48 hours. Condition at discharge stable. Discharge on paracetamol. Follow up after 1 week."}, headers=DR)
    assert sign(cl, "c3", "discharge").status_code == 200
    assert cl.post("/api/cases/c3/send", json={"action": "discharge"}, headers=D).status_code == 200
    r = cl.post("/api/cases/c3/send", json={"action": "claim"}, headers=D).json()
    assert r["stage"] == "claim_submitted" and any(x["key"] == "discharge_auth" for x in r["timers"])
    r = cl.post("/api/cases/c3/send", json={"action": "discharge_auth"}, headers=D).json()
    assert r["stage"] == "claim_approved" and r["case"]["claim"]["patient_payable"] == se["patient"]
    assert cl.get("/api/cases/c3/packet/claim.pdf").content[:4] == b"%PDF"


def test_rounds_next_right_after_identity(cl):
    txt = "Next patient, platelets 40000, no bleeding, this is Ramesh in bed 4. Next. Sugar 300 again, vomiting twice, continue insulin."
    segs = cl.post("/api/rounds/split", json={"text": txt, "doctor": "rao"}).json()["segments"]
    assert [s["case_id"] for s in segs] == ["c3", None], [(s["case_id"], s["text"]) for s in segs]


def test_vertex_provider_request_and_fallback(cl, monkeypatch):
    """Vertex path: JSON-mode generateContent, token never in errors, 404 on the main model falls back to the second model."""
    import json as _j
    from app import llm
    monkeypatch.setenv("CV_LLM_PROVIDER", "vertex")
    monkeypatch.setenv("GCP_SA_KEY_JSON", '"type": "service_account", "project_id": "p-test", "private_key": "SECRET-KEY-MATERIAL", "client_email": "a@b.c"')
    monkeypatch.setenv("CV_LLM_CACHE", os.path.join(os.environ["DATA_DIR"], "vx.json"))
    monkeypatch.setattr(llm, "_vertex_token", lambda info: "TOKEN-XYZ")
    assert llm.enabled() and llm.model_name() == "gemini-3.1-flash-lite" and llm.config()["project"] == "p-test"
    seen = []

    class R:
        def __init__(self, code): self.status_code = code
        def raise_for_status(self):
            if self.status_code >= 400:
                import httpx
                raise httpx.HTTPStatusError("x", request=None, response=self)
        def json(self): return {"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}], "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 3}}

    def fake_post(url, json=None, headers=None, timeout=None):
        seen.append((url, json))
        assert headers["Authorization"] == "Bearer TOKEN-XYZ"
        return R(404 if "gemini-3.1-flash-lite" in url else 200)
    monkeypatch.setattr(llm.httpx, "post", fake_post)
    assert llm.chat_json("sys", "usr") == {"ok": True}
    assert "aiplatform.googleapis.com/v1/projects/p-test/locations/global/publishers/google/models/gemini-3.1-flash-lite:generateContent" in seen[0][0]
    assert "gemini-3.5-flash-lite" in seen[1][0] and "thinkingConfig" not in seen[1][1]["generationConfig"]
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: R(403))
    try:
        llm.chat_json("sys", "other")
        assert False
    except RuntimeError as e:
        assert "403" in str(e) and "TOKEN" not in str(e) and "SECRET" not in str(e)


def test_multiple_packages_pmjay_rules(cl):
    r = cl.post("/api/cases/c1/package", json={"code": "SG039C", "extra": ["SG017B", "SO010A"]}, headers=D)
    assert r.status_code == 200, r.text
    pk = cl.get("/api/cases/c1").json()["package"]
    assert [(x["code"], x["share"], x["payable"]) for x in pk["lines"]] == [("SG039C", 100, 31100), ("SG017B", 50, 10000), ("SO010A", 25, 5000)]
    assert pk["amount"] == 46100 and pk["code"] == "SG039C" and "100%" in pk["rule"]
    b = cl.get("/api/cases/c1/fhir/preauth.json").json()
    claim = next(e["resource"] for e in b["bundle"]["entry"] if e["resource"]["resourceType"] == "Claim") if "bundle" in b else None
    if claim:
        assert [i["net"]["value"] for i in claim["item"]] == [31100, 10000, 5000] and claim["total"]["value"] == 46100
    # keeping the extras when only the bed/days change
    assert cl.post("/api/cases/c1/package", json={"code": "SG039C"}, headers=D).status_code == 200
    assert len(cl.get("/api/cases/c1").json()["package"]["lines"]) == 3
    # medical + surgical, and two medical packages, are refused
    bad = cl.post("/api/cases/c1/package", json={"code": "MG059A", "bed": "hdu", "days": 3, "extra": ["SG017B"]}, headers=D)
    assert bad.status_code in (400, 409) and "medical and surgical" in bad.json()["detail"]
    bad = cl.post("/api/cases/c1/package", json={"code": "MG059A", "bed": "hdu", "days": 3, "extra": ["MG017A"]}, headers=D)
    assert bad.status_code in (400, 409) and "One medical package" in bad.json()["detail"]
    # clearing the extras goes back to a single package
    assert cl.post("/api/cases/c1/package", json={"code": "MG059A", "bed": "hdu", "days": 3, "extra": []}, headers=D).status_code == 200
    pk = cl.get("/api/cases/c1").json()["package"]
    assert not pk.get("lines") or len(pk["lines"]) == 1


def test_multiple_procedures_private_payer_full_rate():
    from app import packages as P
    out = P.combine({"code": "SG039C", "amount": 31100, "basis": "x"}, ["SG017B"], payer="HDFC ERGO")
    assert [x["share"] for x in out["lines"]] == [100, 100] and out["total"] == 51100


def test_private_tpa_end_to_end_new_patient(cl):
    """Fresh private patient: register → policy check → terms → cashless request → approval → enhancement → discharge →
    final bill → discharge authorisation → patient share collected → insurer settlement (all payer steps simulated)."""
    cid = cl.post("/api/cases", json={"name": "Kiran Reddy", "age": 45, "sex": "M", "bed": "Room 310", "doctor": "prasad", "payer": "Star Health",
                                      "card_hint": "STAR-FHO-5555-0001"}, headers=D).json()["id"]
    assert cl.post(f"/api/cases/{cid}/eligibility", json={"card_id": "STAR-FHO-5555-0001"}, headers=D).status_code == 200
    r = cl.post(f"/api/cases/{cid}/tpa/terms", json={"sum_insured": 500000, "room_limit": 5000, "room_type": "Private room", "room_rate": 6000,
                                                      "copay_pct": 10, "tpa_name": "Medi Assist (demo)"}, headers=D)
    assert r.status_code == 200, r.text
    t = cl.get(f"/api/cases/{cid}/tpa").json()["terms"]
    assert t["balance_si"] == 500000 and t["copay_pct"] == 10
    assert cl.post(f"/api/cases/{cid}/tpa/terms", json={"copay_pct": 80}, headers=D).status_code == 400
    cl.post(f"/api/cases/{cid}/preauth", json={"text": "45 year old male, Kiran Reddy, gall stones with recurrent biliary colic for 3 months, USG shows multiple calculi, "
                                                       "plan laparoscopic cholecystectomy tomorrow, stay 3 days, estimated cost 90000 rupees. BP 130/80, pulse 84."}, headers=DRP)
    c = cl.get(f"/api/cases/{cid}").json()
    assert c["package"]["code"] == "SG039C", c["package"]
    for d in c["checklists"]["preauth"]["items"]:
        if d["status"] not in ("done", "uploaded"):
            up(cl, cid, d["id"])
    assert sign(cl, cid, "preauth", DRP).status_code == 200
    r = cl.post(f"/api/cases/{cid}/ready", headers=D)
    assert r.status_code == 200, r.text
    r = cl.post(f"/api/cases/{cid}/send", json={"action": "preauth", "outcome": "approve"}, headers=D).json()
    assert r["stage"] == "in_treatment" and "Cashless approved" in r["stage_label"]
    first = cl.get(f"/api/cases/{cid}/tpa").json()["approved"]
    assert first > 0
    # discharge, final bill, discharge authorisation
    cl.post(f"/api/cases/{cid}/discharge", json={"text": "Post-op day 2, wound healthy, tolerating diet, afebrile. Condition at discharge stable. "
                                                         "Discharge on paracetamol and pantoprazole. Follow up after 1 week for suture removal.",
                                                "surgery_date": __import__("app.db", fromlist=["x"]).now().astimezone(__import__("app.db", fromlist=["x"]).IST).date().isoformat()}, headers=DRP)
    assert sign(cl, cid, "discharge", DRP).status_code == 200
    bill = {"items": {"room": 18000, "nursing": 4000, "ot": 20000, "surgeon": 25000, "consult": 3000, "investigations": 8000, "medicines": 12000},
            "days": 3, "room_rate": 6000, "non_payable": [{"item": "Admission kit", "amount": 500}]}
    se = cl.post(f"/api/cases/{cid}/tpa/bill", json=bill, headers=D).json()["settlement"]
    assert se["total"] == 90500 and se["proportionate"] == round(70000 * (1 - 5000 / 6000))
    assert se["insurer"] + se["patient"] == se["total"]
    r = cl.post(f"/api/cases/{cid}/send", json={"action": "discharge"}, headers=D)
    assert r.status_code == 200, r.text
    rr = cl.post(f"/api/cases/{cid}/send", json={"action": "claim"}, headers=D)
    assert rr.json().get("stage") == "claim_submitted", rr.text
    assert cl.post(f"/api/cases/{cid}/tpa/terms", json={"copay_pct": 0}, headers=D).status_code == 409
    r = cl.post(f"/api/cases/{cid}/send", json={"action": "discharge_auth"}, headers=D).json()
    assert r["stage"] == "claim_approved" and r["case"]["claim"]["patient_payable"] == se["patient"]
    # settlement needs the patient share first
    assert cl.post(f"/api/cases/{cid}/send", json={"action": "payment"}, headers=D).status_code == 409
    assert cl.post(f"/api/cases/{cid}/tpa/collect", json={"mode": "UPI", "receipt": "R-1001"}, headers=D).status_code == 200
    r = cl.post(f"/api/cases/{cid}/send", json={"action": "payment"}, headers=D).json()
    assert r["stage"] == "paid" and r["case"]["claim"]["settlement"]["utr"].startswith("SIM-UTR-")
    assert cl.get(f"/api/cases/{cid}/tpa").json()["terms"]["balance_si"] == 500000 - se["insurer"]
    acts = [a["action"] for a in cl.get(f"/api/audit?case={cid}").json()]
    assert "Patient share collected" in acts and any("Settlement" in a for a in acts)


def test_private_enhancement_raises_authorised_amount(cl):
    c = cl.get("/api/cases/c3").json()
    before = cl.get("/api/cases/c3/tpa").json()["approved"]
    r = cl.post("/api/cases/c3/enhancement", json={"text": "Platelets dropped to 18000, needs 2 more days and platelet transfusion."}, headers=DR)
    assert r.status_code == 200, r.text
    up(cl, "c3", "enh_photo")
    assert sign(cl, "c3", "enhancement").status_code == 200
    r = cl.post("/api/cases/c3/send", json={"action": "enhancement", "outcome": "approve"}, headers=D)
    assert r.status_code == 200, r.text
    t = cl.get("/api/cases/c3/tpa").json()
    assert t["approved"] > before and any(a["kind"].startswith("Enhancement") for a in t["approvals"])


def test_demo_reset_makes_no_ai_calls_even_with_a_key(cl, monkeypatch):
    from app import llm
    monkeypatch.setenv("GEMINI_API_KEY", "test-not-a-real-key"); monkeypatch.setenv("CV_LLM_PROVIDER", "gemini")
    monkeypatch.delenv("CV_AI_OFF", raising=False)
    assert llm.enabled()
    def boom(*a, **k):
        raise AssertionError("seed must not call the AI")
    monkeypatch.setattr(llm, "_gemini_native", boom)
    seed.reset()
    assert len(cl.get("/api/cases", headers=D).json()) == 9 and llm.enabled()
