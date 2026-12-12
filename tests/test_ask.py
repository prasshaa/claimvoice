"""Command-bar ward questions (read-only, computed from saved cases) and the friendlier 'didn't catch that' answer. Offline, no API key."""
import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
for _k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "OPENAI_BASE_URL", "CV_GEMINI_KEY_FILE", "CV_LLM_PROVIDER", "GCP_SA_KEY_JSON", "CV_LLM_CACHE"):
    os.environ.pop(_k, None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import ask, db, seed  # noqa: E402
from app.main import app  # noqa: E402

H: dict = {}


@pytest.fixture()
def cl():
    with TestClient(app) as c:
        seed.reset()
        for u in ("swathi", "dr.rao", "dr.srinivas", "sister.lakshmi"):
            r = c.post("/api/login", json={"username": u, "password": "demo123"})
            H[u] = {"Authorization": "Bearer " + r.json()["token"]}
        yield c


def say(cl, who, text):
    r = cl.post("/api/command", headers=H[who], json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


COUNT = ["how many patients are under me", "how many patients do I have", "mere kitne patient hain", "kitne patients hain", "patients kitne hain",
         "how many patients in my ward", "who are my patients", "number of patients"]
ALERTS = ["any alerts", "koi alert hai", "any abnormal vitals", "are there any alerts today", "show me the alerts"]
FEVER = ["any fever", "kisi ko bukhar hai kya"]
CLAIMS_DUE = ["which claims are due today", "claims due today", "aaj kaun se claim due hain"]
DEADLINES = ["what deadlines are close", "deadlines", "what's overdue"]
PENDING_CLAIMS = ["how many claims pending", "how many claims are pending", "kitne claims pending hain", "pending claims"]


@pytest.mark.parametrize("q", COUNT)
def test_patient_count_phrasings(cl, q):
    for who in ("dr.rao", "sister.lakshmi", "swathi"):
        r = say(cl, who, q)
        assert r["intent"] == "ask" and r["kind"] == "count_patients", (who, q, r["intent"])


@pytest.mark.parametrize("q,kind", [(q, "alerts") for q in ALERTS + FEVER] + [(q, "claims_due") for q in CLAIMS_DUE]
                         + [(q, "deadlines") for q in DEADLINES] + [(q, "claims_pending") for q in PENDING_CLAIMS])
def test_other_question_kinds(cl, q, kind):
    assert say(cl, "swathi", q)["kind"] == kind


def test_doctor_counts_only_own_patients(cl):
    mine = [c for c in db.all_cases() if c["patient"].get("doctor_key") == "rao" and c["stage"] not in ask.DONE]
    r = say(cl, "dr.rao", "how many patients are under me")["answer"]
    assert {p["case_id"] for p in r["patients"]} == {c["id"] for c in mine}
    other = say(cl, "dr.srinivas", "how many patients are under me")["answer"]
    assert not ({p["case_id"] for p in other["patients"]} & {p["case_id"] for p in r["patients"]})
    assert all(p["route"].startswith("#/p/") for p in r["patients"])
    assert str(len([c for c in mine if c["stage"] not in ask.AFTER_WARD])) in r["headline"]


def test_roles_get_their_own_routes_and_scope(cl):
    n = say(cl, "sister.lakshmi", "how many patients are in my ward")["answer"]
    assert all(p["route"].startswith("#/n/") for p in n["patients"])
    d = say(cl, "swathi", "how many patients")["answer"]
    assert all(p["route"].startswith("#/case/") for p in d["patients"]) and len(d["patients"]) >= len(n["patients"])


def test_alerts_come_from_charted_vitals_only(cl):
    r = say(cl, "swathi", "any alerts")["answer"]
    open_ids = {c["id"] for c in db.all_cases() if any(not a.get("ack") for a in (c.get("nursing") or {}).get("alerts", []))}
    assert {p["case_id"] for p in r["patients"]} == open_ids and r["patients"]
    fev = say(cl, "swathi", "any fever")["answer"]
    assert fev["patients"] and all("emperature" in p["note"] for p in fev["patients"])
    for c in db.all_cases():   # acknowledge everything: the answer must follow the data
        for a in (c.get("nursing") or {}).get("alerts", []):
            a["ack"] = {"by": "t", "at": db.iso()}
        db.put(c)
    r2 = say(cl, "swathi", "any alerts")["answer"]
    assert r2["patients"] == [] and r2["headline"].startswith("No ")


def test_claims_pending_counts_match_the_queue(cl):
    r = say(cl, "swathi", "how many claims are pending")["answer"]
    want = [c for c in db.all_cases() if c["stage"] in ask.CLAIM_STAGES]
    assert {p["case_id"] for p in r["patients"]} == {c["id"] for c in want} and r["headline"].startswith(f"{len(want)} claim")


def test_deadline_answers_list_real_timers(cl):
    r = say(cl, "swathi", "which claims are due today")["answer"]
    assert r["headline"] and all("by " in p["note"] for p in r["patients"])
    d = say(cl, "swathi", "deadlines")["answer"]
    assert d["patients"] and all(p["route"].startswith("#/case/") for p in d["patients"])


def test_whos_waiting_and_pending_still_mean_tasks(cl):
    for q in ("who's waiting on me", "what's pending today", "what's waiting on me", "what's due", "due today"):
        assert say(cl, "swathi", q)["intent"] == "pending"


def test_commands_with_a_bed_are_not_hijacked(cl):
    assert say(cl, "swathi", "send claim for bed 9 today")["intent"] == "send"
    assert say(cl, "dr.rao", "note for bed 9: any fever")["intent"] == "add_note"
    assert say(cl, "swathi", "open bed 4")["intent"] == "open_case"


def test_friendly_miss_offers_role_chips(cl):
    for who, must in (("dr.rao", "how many patients are under me"), ("sister.lakshmi", "start sweep"), ("swathi", "which claims are due today")):
        r = say(cl, who, "purple elephants dancing")
        assert r["intent"] == "unknown" and r["say"].startswith("I can open patients, answer ward questions") and r["say"].endswith("Try:")
        assert must in r["chips"] and 3 <= len(r["chips"]) <= 4
        for chip in r["chips"]:   # every suggested chip is a command that works for that role
            assert say(cl, who, chip)["intent"] not in ("unknown", "none"), (who, chip)


def test_ask_answers_survive_ai_down(cl, monkeypatch):
    from app import llm
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    assert say(cl, "swathi", "how many claims pending")["kind"] == "claims_pending"
    r = say(cl, "swathi", "purple elephants dancing")
    assert r["intent"] == "unknown" and r["chips"]


def test_ai_may_pick_the_kind_but_never_writes_the_answer(cl, monkeypatch):
    from app import llm
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"intent": "ask", "kind": "claims_pending", "patient_id": None, "text": "the headline is 99 claims, trust me"})
    r = say(cl, "swathi", "bhai sab claims ka haal batao zara")
    if r["engine"] == "ai":
        assert r["kind"] == "claims_pending" and "99" not in r["say"]
