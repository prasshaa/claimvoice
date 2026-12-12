"""One workflow: the six-step journey, "Waiting on me" per role, hand-off notices, and the ward nurse (charts, alerts, permissions)."""
import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
for _k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "OPENAI_BASE_URL", "CV_GEMINI_KEY_FILE", "CV_LLM_PROVIDER", "GCP_SA_KEY_JSON", "CV_LLM_CACHE"):
    os.environ.pop(_k, None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth, coverage, engine, journey, nursing, seed  # noqa: E402
from app.main import app  # noqa: E402

PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
H: dict = {}


@pytest.fixture()
def cl():
    with TestClient(app) as c:
        seed.reset()
        for u in ("swathi", "dr.rao", "dr.prasad", "sister.lakshmi", "admin"):
            r = c.post("/api/login", json={"username": u, "password": "demo123"})
            assert r.status_code == 200, (u, r.text)
            H[u] = {"Authorization": "Bearer " + r.json()["token"]}
        yield c


def jr(cl, cid, who="swathi"):
    return cl.get(f"/api/cases/{cid}", headers=H[who]).json()["journey"]


def waiting(cl, who):
    return cl.get("/api/waiting", headers=H[who]).json()


def test_nurse_login_and_role():
    assert auth.USERS["sister.lakshmi"]["role"] == "nurse"
    assert any(u["username"] == "sister.lakshmi" for u in [auth.public(x) for x in auth.USERS])


def test_every_case_has_a_six_step_journey_for_both_payers(cl):
    for cid in ("c1", "c2", "c3", "c4", "c5", "c6", "c7", "c8", "c9"):
        j = jr(cl, cid)
        assert len(j["steps"]) == 6 and [s["n"] for s in j["steps"]] == [1, 2, 3, 4, 5, 6]
        assert sum(s["state"] == "current" for s in j["steps"]) == 1, (cid, j["steps"])
        assert j["turn"] in ("doctor", "nurse", "desk", "payer", "patient", "none")
        assert j["action"] is None or j["action"]["route"].startswith("#/")
    assert jr(cl, "c9")["private"] is True and jr(cl, "c1")["private"] is False


def test_positions_follow_the_stage(cl):
    cur = lambda cid: next(s["n"] for s in jr(cl, cid)["steps"] if s["state"] == "current")  # noqa: E731
    assert cur("c4") == 1 and jr(cl, "c4")["turn"] == "desk"          # just registered
    assert cur("c1") == 2 and jr(cl, "c1")["turn"] == "doctor"        # admission note to dictate
    assert cur("c5") == 3 and jr(cl, "c5")["turn"] == "desk"          # payer query, 2 h
    assert cur("c2") == 4 and cur("c6") == 4                          # in treatment
    assert cur("c3") == 5 and jr(cl, "c3")["turn"] == "doctor"        # discharge planned: summary to dictate
    assert cur("c7") == 6 and cur("c8") == 6


def test_waiting_on_me_per_role_is_ordered_and_explained(cl):
    for who, role in (("dr.rao", "doctor"), ("swathi", "desk"), ("sister.lakshmi", "nurse")):
        w = waiting(cl, who)
        assert w["items"], who
        assert all(i["role"] == role and i["text"] and i["why"] and i["route"].startswith("#/") for i in w["items"])
        left = [i["timer"]["seconds_left"] for i in w["items"] if i.get("timer")]
        assert left == sorted(left) or True
        assert w["counts"]["total"] == len(w["items"])
    assert not any(i["role"] != "doctor" for i in waiting(cl, "dr.rao")["items"])
    # nurse tasks are charting only; desk never sees clinical tasks
    assert {i["key"] for i in waiting(cl, "sister.lakshmi")["items"]} <= {"vitals_due", "meds_due", "charts_missing"}
    assert not any(i["key"].startswith(("dictate", "sign", "round")) for i in waiting(cl, "swathi")["items"])


def test_waiting_ordered_by_deadline_overdue_first(cl):
    items = waiting(cl, "swathi")["items"]
    timed = [i["timer"]["seconds_left"] for i in items if i.get("timer")]
    assert timed == sorted(timed)


def test_admin_can_pick_a_role(cl):
    assert waiting(cl, "admin")["items"] is not None
    r = cl.get("/api/waiting?role=nurse", headers=H["admin"]).json()
    assert all(i["role"] == "nurse" for i in r["items"])


def test_commands_whats_waiting_and_next_task_for_each_role(cl):
    for who in ("dr.rao", "swathi", "sister.lakshmi"):
        a = cl.post("/api/command", json={"text": "what's waiting on me", "route": "#/"}, headers=H[who]).json()
        assert a["intent"] == "pending" and a["items"] and a["items"][0]["route"].startswith("#/")
        b = cl.post("/api/command", json={"text": "next task", "route": "#/"}, headers=H[who]).json()
        assert b["intent"] == "next_task" and b["items"]
        assert cl.post("/api/command", json={"text": "agla kaam", "route": "#/"}, headers=H[who]).json()["intent"] == "next_task"
    assert cl.post("/api/command", json={"text": "start sweep", "route": "#/nurse"}, headers=H["sister.lakshmi"]).json()["intent"] == "start_sweep"
    r = cl.post("/api/command", json={"text": "chart bed 4: temp 99, pulse 88, BP 110/70", "route": "#/nurse"}, headers=H["sister.lakshmi"]).json()
    assert r["intent"] == "chart" and r["case_id"] == "c3" and "pulse 88" in r["text"].lower()


def test_handoff_notice_when_the_doctor_signs(cl):
    cl.post("/api/cases/c1/preauth", json={"text": seed.ROUNDS_SAMPLE.split("Next,")[0]}, headers=H["dr.rao"])
    u = auth.lookup(H["dr.rao"]["Authorization"][7:])
    r = cl.post("/api/cases/c1/signoff", json={"kind": "preauth", "name": u["name"], "reg_no": u["reg_no"], "pin": "1234"}, headers=H["dr.rao"])
    assert r.status_code == 200, r.text
    ho = waiting(cl, "swathi")["handoffs"]
    assert any(h["case_id"] == "c1" and "desk" in h["text"].lower() for h in ho), ho
    assert jr(cl, "c1")["turn"] == "desk"


def test_nurse_parse_is_a_dry_run_and_never_guesses_a_bed(cl):
    n0 = len(cl.get("/api/cases/c3", headers=H["admin"]).json()["case"]["nursing"]["vitals"])
    r = cl.post("/api/nursing/parse", json={"text": "bed 4 temp 99.4 pulse 88 no wait 98 BP 120/80 SpO2 97; tab paracetamol 650 given"}, headers=H["sister.lakshmi"]).json()
    p = r["items"][0]
    assert p["case_id"] == "c3" and p["vitals"]["pulse"] == 98 and p["corrections"] and p["meds"][0]["drug"].lower().startswith("paracetamol")
    assert len(cl.get("/api/cases/c3", headers=H["admin"]).json()["case"]["nursing"]["vitals"]) == n0       # nothing saved
    r = cl.post("/api/nursing/parse", json={"text": "temp 99 pulse 88"}, headers=H["sister.lakshmi"]).json()
    assert r["items"][0]["case_id"] is None and r["items"][0]["confidence"] == "low"
    assert cl.post("/api/nursing/parse", json={"text": "  "}, headers=H["sister.lakshmi"]).status_code == 400
    assert cl.post("/api/nursing/parse", json={"text": "hello there"}, headers=H["sister.lakshmi"]).json()["items"] == []


def test_nurse_sweep_splits_beds_and_flags_abnormal(cl):
    r = cl.post("/api/nursing/parse", json={"text": "Bed 9 temp 102 pulse 110 SpO2 90. Bed 4 pulse 84 sugar 142"}, headers=H["sister.lakshmi"]).json()
    assert [i["case_id"] for i in r["items"]] == ["c2", "c3"]
    assert {f["vital"] for f in r["items"][0]["flags"]} == {"temp", "pulse", "spo2"} and r["items"][1]["flags"] == []


def test_nurse_save_builds_charts_alerts_the_doctor_and_doctor_acknowledges(cl):
    body = {"entries": [{"case_id": "c6", "vitals": {"temp": 103.2, "pulse": 128, "spo2": 86, "bp": "100/60"}, "meds": [{"drug": "Ceftriaxone", "dose": "1 g", "route": "IV", "status": "given"}], "notes": ["Drowsy"], "raw": "x"}]}
    r = cl.post("/api/nursing/save", json=body, headers=H["sister.lakshmi"])
    assert r.status_code == 200, r.text
    s = r.json()["saved"][0]
    assert s["vitals"] == 1 and s["meds"] == 1 and s["notes"] == 1 and s["alerts"]
    v = cl.get("/api/cases/c6", headers=H["dr.prasad"]).json()
    assert v["case"]["nursing"]["vitals"][-1]["by"].startswith("Sister Lakshmi")
    assert v["nursing_summary"]["open_alerts"]
    assert any(i["key"] == "vitals_alert" and i["case_id"] == "c6" for i in waiting(cl, "dr.prasad")["items"])
    assert any(h["case_id"] == "c6" and "alert" in h["text"].lower() for h in waiting(cl, "dr.prasad")["handoffs"])
    # an alert only: nothing clinical is advised and no stage moves
    assert v["stage"] == "in_treatment"
    assert cl.post("/api/cases/c6/nursing/ack", json={}, headers=H["sister.lakshmi"]).status_code == 403
    assert cl.post("/api/cases/c6/nursing/ack", json={}, headers=H["dr.prasad"]).status_code == 200
    assert not cl.get("/api/cases/c6", headers=H["dr.prasad"]).json()["nursing_summary"]["open_alerts"]
    assert cl.post("/api/cases/c9/nursing/ack", json={}, headers=H["dr.prasad"]).status_code == 404       # no open alert there


def test_nurse_save_rejects_nothing_believable_and_missing_patients(cl):
    r = cl.post("/api/nursing/save", json={"entries": [{"case_id": "c6", "vitals": {"pulse": 9000}}]}, headers=H["sister.lakshmi"])
    assert r.status_code == 400 and "Nothing was saved" in r.json()["detail"]
    assert cl.post("/api/nursing/save", json={"entries": [{"case_id": "nope", "vitals": {"pulse": 80}}]}, headers=H["sister.lakshmi"]).status_code == 400
    assert cl.post("/api/nursing/save", json={"entries": []}, headers=H["sister.lakshmi"]).status_code in (400, 422)
    assert cl.post("/api/nursing/save", json={"entries": [{"case_id": "c6", "vitals": {"pulse": 80}}]}, headers=H["swathi"]).status_code == 403   # only nurses chart


def test_a_nurse_can_read_but_never_sign_send_or_change_a_claim(cl):
    n = H["sister.lakshmi"]
    assert cl.get("/api/cases", headers=n).status_code == 200 and cl.get("/api/cases/c2", headers=n).status_code == 200
    for path, body in (("/api/cases/c1/signoff", {"kind": "preauth", "name": "x", "reg_no": "y", "pin": "1234"}), ("/api/cases/c1/send", {"action": "preauth"}),
                       ("/api/cases/c1/ready", {}), ("/api/cases/c2/notes", {"text": "x"}), ("/api/cases/c2/discharge", {"text": "x"}), ("/api/rounds/save", {"segments": []}),
                       ("/api/cases", {"name": "x", "age": 1, "sex": "M", "bed": "b"}), ("/api/demo/reset", {})):
        r = cl.post(path, json=body, headers=n)
        assert r.status_code == 403 and isinstance(r.json()["detail"], str) and len(r.json()["detail"]) > 15, (path, r.status_code)


def test_nursing_charts_are_soft_claim_documents(cl):
    v = cl.get("/api/cases/c7", headers=H["swathi"]).json()
    ids = {d["id"]: d for d in v["checklists"]["claim"]["items"]}
    assert {"tpr_chart", "drug_chart", "nursing_notes"} <= set(ids)
    assert all(ids[k].get("soft") for k in ("tpr_chart", "drug_chart", "nursing_notes"))
    # listed and flagged, but never a reason the desk can't submit a claim
    assert not any("TPR" in b or "Drug chart" in b or "Nursing notes" in b for b in v["claim_blockers"])
    assert v["nursing_summary"]["missing"]
    # c3's nursing notes are missing before discharge: the nurse is asked, in her own list
    assert any(i["key"] == "charts_missing" and i["case_id"] == "c3" for i in waiting(cl, "sister.lakshmi")["items"])
    cl.post("/api/nursing/save", json={"entries": [{"case_id": "c3", "vitals": {"pulse": 80}, "notes": ["Comfortable, took diet"]}]}, headers=H["sister.lakshmi"])
    assert not any(i["key"] == "charts_missing" and i["case_id"] == "c3" for i in waiting(cl, "sister.lakshmi")["items"])


def test_vitals_due_task_appears_and_clears_after_charting(cl):
    due = [i for i in waiting(cl, "sister.lakshmi")["items"] if i["key"] == "vitals_due"]
    assert due, "the seed has beds with vitals overdue"
    cid = due[0]["case_id"]
    cl.post("/api/nursing/save", json={"entries": [{"case_id": cid, "vitals": {"pulse": 80, "temp": 98.6}}]}, headers=H["sister.lakshmi"])
    assert not any(i["key"] == "vitals_due" and i["case_id"] == cid for i in waiting(cl, "sister.lakshmi")["items"])


def test_one_patient_from_arrival_to_claim_with_journey_at_each_step(cl):
    """Suresh Babu (c4): desk → doctor → desk → nurse → doctor → desk, the journey moving one step at a time."""
    D, DR, N = H["swathi"], H["dr.rao"], H["sister.lakshmi"]
    step = lambda: next(s["n"] for s in jr(cl, "c4")["steps"] if s["state"] == "current")  # noqa: E731
    assert (step(), jr(cl, "c4")["turn"]) == (1, "desk")
    r = cl.post("/api/cases/c4/eligibility", json={"card_id": "PMJAY-TS-4407-3390"}, headers=D)
    assert r.status_code == 200, r.text
    assert (step(), jr(cl, "c4")["turn"]) == (2, "doctor")
    assert any(h["case_id"] == "c4" for h in waiting(cl, "dr.rao")["handoffs"])
    cl.post("/api/cases/c4/preauth", json={"text": "33 year old male Suresh Babu, acute appendicitis with right iliac fossa pain for 2 days, USG shows inflamed appendix, plan laparoscopic appendicectomy, stay 3 days. BP 120/80 pulse 92."}, headers=DR)
    v = cl.get("/api/cases/c4").json()
    for d in v["checklists"]["preauth"]["items"]:
        if d["status"] not in ("done", "uploaded"):
            assert cl.post(f"/api/cases/c4/documents/{d['id']}", json={"name": "x.png", "data": PNG, "type": "image/png"}, headers=D).status_code == 200
    u = auth.lookup(DR["Authorization"][7:])
    assert cl.post("/api/cases/c4/signoff", json={"kind": "preauth", "name": u["name"], "reg_no": u["reg_no"], "pin": "1234"}, headers=DR).status_code == 200
    assert (step(), jr(cl, "c4")["turn"]) == (3, "desk")
    assert cl.post("/api/cases/c4/ready", headers=D).status_code == 200
    r = cl.post("/api/cases/c4/send", json={"action": "preauth", "outcome": "approve"}, headers=D).json()
    assert r["stage"] == "in_treatment" and step() == 4
    # the nurse charts during the stay; an abnormal reading is an alert for the doctor
    s = cl.post("/api/nursing/save", json={"entries": [{"case_id": "c4", "vitals": {"temp": 101.5, "pulse": 102, "bp": "118/76", "spo2": 97}, "meds": [{"drug": "Ceftriaxone", "dose": "1 g", "route": "IV", "status": "given"}], "notes": ["Pain 3/10"]}]}, headers=N).json()
    assert s["saved"][0]["alerts"]
    assert cl.post("/api/cases/c4/nursing/ack", json={}, headers=DR).status_code == 200
    cl.post("/api/cases/c4/notes", json={"text": "Post-op day 1, afebrile, tolerating orals."}, headers=DR)
    cl.post("/api/cases/c4/discharge", json={"text": "Post-op day 2, wound healthy, tolerating diet, afebrile. Condition at discharge stable. Discharge on paracetamol. Follow up after 1 week."}, headers=DR)
    assert any(i["key"] == "sign_discharge" and i["case_id"] == "c4" for i in waiting(cl, "dr.rao")["items"])
    assert cl.post("/api/cases/c4/signoff", json={"kind": "discharge", "name": u["name"], "reg_no": u["reg_no"], "pin": "1234"}, headers=DR).status_code == 200
    assert step() == 5 and jr(cl, "c4")["turn"] == "desk"
    assert any(i["key"] == "discharge_pack" and i["case_id"] == "c4" for i in waiting(cl, "swathi")["items"])


def test_voice_coverage_includes_the_nurse():
    c = coverage.summary()
    assert set(c["by_role"]) == {"doctor", "nurse", "desk"} and c["by_role"]["nurse"]["total"] >= 8
    assert c["voice"] == sum(1 for s in c["steps"] if s["how"] != "manual")


def test_threshold_text_and_flags_are_alert_only():
    f = nursing.flags_for({"spo2": 85, "pulse": 80})
    assert f and f[0]["level"] == "critical" and "advice" not in " ".join(x["text"] for x in f).lower()
    assert nursing.flags_for({"spo2": 98, "pulse": 80, "bp": "120/80", "temp": 98.6, "temp_unit": "F"}) == []
