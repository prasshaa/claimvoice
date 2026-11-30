from fastapi.testclient import TestClient

from app.data import SAMPLE_DICTATIONS
from app.main import app

c = TestClient(app)


def setup_function():
    c.post("/api/reset")


def test_config_offline_banner(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    r = c.get("/api/config").json()
    assert r["llm"] is False and r["banner"] == "AI key not set, using offline parser"


def test_main_screen_served():
    assert "ClaimVoice" in c.get("/").text
    assert len(c.get("/api/patients").json()) == 5


def test_full_preauth_flow_lakshmi(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    d = c.post("/api/patients/p1/structure", json={"text": SAMPLE_DICTATIONS["p1"]}).json()["draft"]
    assert d["fields"]["icd10"]["value"] == "E11.10"
    assert any(f["type"] == "suggestion" and f["suggestion"] == "Metformin" for f in d["flags"])
    assert any(f["type"] == "contradiction" for f in d["flags"])
    assert any(m["key"] == "labs.ketones" for m in d["missing"])
    assert not d["ready"]
    d = c.post("/api/patients/p1/structure", json={"text": "urine ketones positive", "item": "labs.ketones"}).json()["draft"]
    assert d["fields"]["labs"]["value"]["ketones"] == "positive"
    d = c.post("/api/patients/p1/structure", json={"text": "admit in ICU", "item": "room_type"}).json()["draft"]
    assert d["ready"], d
    assert c.post("/api/patients/p1/approve").json()["status"] == "Pre-auth sent"


def test_impossible_value_blocks_approval():
    d = c.post("/api/patients/p2/structure", json={"text": "dengue, platelets 42000, NS1 positive, BP 110/70 pulse 98 SpO2 140, IV fluids, general ward, 4 days, estimate 45000, since 4 days"}).json()["draft"]
    assert any(f["type"] == "impossible" and f["field"] == "vitals.spo2" for f in d["flags"])
    assert c.post("/api/patients/p2/approve").status_code == 409


def test_hinglish_and_telugu_terms():
    from app.parser import parse
    r = parse("jwaram 3 rojulu nundi, sugar bahut high, pet dard")
    assert {"fever", "hyperglycaemia", "abdominal pain"} <= set(r["symptoms"])
    r = parse("मरीज़ को बुखार, बीपी 110/70, 45 हज़ार")
    assert r["fields"]["vitals"]["value"]["bp"] == "110/70" and r["fields"]["estimated_cost"]["value"] == 45000
