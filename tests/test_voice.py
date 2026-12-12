"""Voice layer: speech clean-up, "Doctor said" corrections, the command bar, dictation structuring, odd inputs,
double-click replay and the coverage metric (offline, no API key)."""
import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
for _k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "OPENAI_BASE_URL", "CV_GEMINI_KEY_FILE", "CV_LLM_PROVIDER", "GCP_SA_KEY_JSON", "CV_LLM_CACHE"):
    os.environ.pop(_k, None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import seed, speech  # noqa: E402
from app.main import app  # noqa: E402

H: dict = {}


@pytest.fixture()
def cl():
    with TestClient(app) as c:
        seed.reset()
        for u in ("swathi", "dr.rao", "admin"):
            r = c.post("/api/login", json={"username": u, "password": "demo123"})
            H[u] = {"Authorization": "Bearer " + r.json()["token"]}
        yield c


def test_numbers_typos_and_corrections():
    assert speech.words_to_numbers("BP one ten by seventy, pulse one hundred and four") == "BP 110/70, pulse 104"
    assert "7.1" in speech.words_to_numbers("pH seven point one")
    t, corr = speech.clean("pulse 88 no wait 118, keto acidosis, mail patient", [])
    assert "118" in t and "88" not in t and "ketoacidosis" in t and "male" in t
    assert corr and corr[0]["to"] == "118" and corr[0]["from"] == "88"
    t, corr = speech.clean("bed 4, sorry I mean bed 7, sugar 300", [])
    assert "bed 7" in t and "bed 4" not in t


def test_preauth_records_doctor_said(cl):
    r = cl.post("/api/cases/c1/preauth", headers=H["dr.rao"], json={"text": "54 year old female, diabetic, sugar 486, ketones positive, pH 7.1, "
                                                                     "pulse 88 nahi nahi 118, DKA, insulin infusion, HDU 3 days"})
    assert r.status_code == 200
    pr = r.json()["case"]["preauth"]
    assert pr["fields"]["vitals"]["value"]["pulse"] == 118 and any(c["to"] == "118" for c in pr["corrections"])


@pytest.mark.parametrize("text,role,intent,case", [
    ("open bed 4", "dr.rao", "open_case", "c3"), ("Ramesh ka case dikhao", "dr.rao", "open_case", "c3"),
    ("bed twelve open cheyyi", "dr.rao", "open_case", "c1"), ("start rounds", "dr.rao", "start_rounds", None),
    ("aaj kya pending hai", "swathi", "pending", None), ("undo", "swathi", "undo", None),
    ("reply to query for bay 2: ECG attached", "swathi", "reply_query", "c5"), ("approve and sign bed 12", "dr.rao", "approve_sign", "c1"),
    ("asdf qwerty", "swathi", "unknown", None), ("", "swathi", "none", None),
])
def test_command_bar(cl, text, role, intent, case):
    r = cl.post("/api/command", headers=H[role], json={"text": text})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["intent"] == intent, j
    if case:
        assert j["case_id"] == case
    assert j.get("say")


def test_structure_dry_run(cl):
    r = cl.post("/api/structure", headers=H["swathi"], json={"kind": "cancel", "text": "uh family took him to a private hospital"})
    j = r.json()
    assert r.status_code == 200 and j["text"][0].isupper() and j["original"]
    r = cl.post("/api/structure", headers=H["swathi"], json={"kind": "justification", "text": "needs more days"})
    assert r.json()["warnings"]


def test_odd_inputs_get_plain_messages(cl):
    r = cl.post("/api/cases", headers=H["swathi"], json={"name": "X", "age": 999, "sex": "M", "bed": "1", "doctor": "rao"})
    assert r.status_code == 422 and "Nothing was saved" in r.json()["detail"]
    r = cl.post("/api/cases/c3/enhancement", headers=H["dr.rao"], json={"extra_days": 2, "text": "SpO2 92", "bed_to": "spaceship"})
    assert r.status_code == 400
    r = cl.post("/api/cases/c1/preauth", headers=H["dr.rao"], json={"text": ""})
    assert r.status_code in (200, 400) and r.status_code != 500


def test_double_click_is_replayed(cl):
    body = {"segments": [{"case_id": "c2", "intent": "note", "text": "SpO2 95, CRP falling"}]}
    a = cl.post("/api/rounds/save", headers=H["dr.rao"], json=body)
    b = cl.post("/api/rounds/save", headers=H["dr.rao"], json=body)
    assert a.status_code == b.status_code == 200 and b.headers.get("X-Replayed") == "1"
    notes = cl.get("/api/cases/c2", headers=H["dr.rao"]).json()["case"]["notes"]
    assert sum("CRP falling" in str(n) for n in notes) == 1


def test_action_note_ai_status_and_coverage(cl):
    r = cl.post("/api/cases/c1/action-note", headers=H["swathi"], json={"text": "Daughter bringing Aadhaar tomorrow", "action": "Fix name"})
    assert r.status_code == 200
    assert any("Aadhaar tomorrow" in (a.get("detail") or "") for a in cl.get("/api/cases/c1", headers=H["swathi"]).json()["audit"])
    assert cl.get("/api/ai/status", headers=H["swathi"]).json()["state"] == "off"
    cov = cl.get("/api/voice-coverage", headers=H["swathi"]).json()
    assert cov["total"] >= 30 and 50 < cov["pct"] <= 100
