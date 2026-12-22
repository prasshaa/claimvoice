"""Tests for ClaimVoice v3 Multi-Patient SQLite Workflow + Voice AI Agent."""
from __future__ import annotations

import base64
from fastapi.testclient import TestClient

from app import main, voice_agent


def test_normalize_mime():
    assert voice_agent.normalize_mime("audio/webm;codecs=opus") == "audio/webm"
    assert voice_agent.normalize_mime("audio/mp4;codecs=mp4a.40.2") == "audio/mp4"
    assert voice_agent.normalize_mime("audio/x-m4a") == "audio/mp4"
    assert voice_agent.normalize_mime("audio/wav") == "audio/wav"
    assert voice_agent.normalize_mime(None) == "audio/webm"


def test_voice_patients_list_and_pwa_open_without_login(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    cli = TestClient(main.app)

    r = cli.get("/api/voice/patients")
    assert r.status_code == 200
    pts = r.json()["patients"]
    assert len(pts) >= 5
    names = {p["patient"]["name"] for p in pts}
    assert "Lakshmi Devi" in names
    assert "Suresh Babu" in names

    r2 = cli.get("/manifest.json")
    assert r2.status_code == 200
    assert r2.json()["short_name"] == "ClaimVoice"

    r3 = cli.get("/")
    assert r3.status_code == 200
    assert "PM-JAY Patients" in r3.text
    assert "apple-mobile-web-app-capable" in r3.text


def test_new_patient_preauth_discharge_and_exports(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-unit-test")

    turns = iter([
        {
            "transcript": "Ravi Kumar, 45 male. Abdominal pain for 2 days. BP 120/80, pulse 90, SpO2 98. USG shows inflamed appendix. Acute appendicitis, plan lap appendicectomy, 2 days.",
            "detected_language": "hinglish",
            "intent": "clinical_note",
            "extracted": {
                "patient_name": "Ravi Kumar",
                "patient_age": 45,
                "patient_sex": "M",
                "diagnosis": "Acute appendicitis",
                "history": "Right lower abdominal pain for 2 days",
                "procedure": "Laparoscopic appendicectomy",
                "los_days": 2,
                "vitals": {"bp": "120/80", "pulse": 90, "spo2": 98},
                "labs": {"usg": "Inflamed appendix"},
            },
        },
        {
            "transcript": "WBC count 14500 hai",
            "detected_language": "hinglish",
            "intent": "fill_gap",
            "extracted": {"labs": {"wbc": "14500"}},
        },
        {
            "transcript": "Haan, confirm kar do",
            "detected_language": "hinglish",
            "intent": "confirm_yes",
            "extracted": {},
        },
        {
            "transcript": "Discharge Ravi Kumar today, 3 days stay, recovered well, final bill 20000",
            "detected_language": "english",
            "intent": "discharge_note",
            "extracted": {
                "los_days": 3,
                "bill_amount": 20000,
                "discharge_summary": "Recovered well, stable on oral meds",
            },
        },
        {
            "transcript": "Yes, finalize the claim",
            "detected_language": "english",
            "intent": "confirm_yes",
            "extracted": {},
        },
    ])

    monkeypatch.setattr(voice_agent, "_gemini_json", lambda parts, system, timeout=35.0: next(turns))
    monkeypatch.setattr(voice_agent, "_gemini_text", lambda prompt, system, timeout=30.0: "Mocked spoken reply.")
    monkeypatch.setattr(voice_agent, "synthesize_tts", lambda text, timeout=25.0: (base64.b64encode(b"RIFFdemo").decode(), "audio/wav"))

    cli = TestClient(main.app)

    # Create new patient via form API
    created = cli.post("/api/voice/patients", json={"name": "Ravi Kumar", "age": 45, "sex": "M"}).json()["case"]
    cid = created["id"]
    assert created["stage_badge"] == "New"

    # Turn 1: clinical note missing WBC
    t1 = cli.post(f"/api/voice/patients/{cid}/voice", json={"text": "note"}).json()
    assert t1["case"]["package"]["code"] == "SG017B"
    assert t1["case"]["package"]["amount"] == 20000
    assert [m["key"] for m in t1["case"]["missing"]] == ["labs.wbc"]

    # Turn 2: fill WBC -> awaiting_confirmation
    t2 = cli.post(f"/api/voice/patients/{cid}/voice", json={"text": "WBC 14500"}).json()
    assert t2["case"]["voice_status"] == "awaiting_confirmation"
    assert t2["case"]["missing"] == []

    # Turn 3: confirm Pre-Auth -> Pre-auth ready
    t3 = cli.post(f"/api/voice/patients/{cid}/voice", json={"text": "haan"}).json()
    assert t3["case"]["stage"] == "preauth_ready"
    assert t3["case"]["stage_badge"] == "Pre-auth ready"

    # Admit via stage button
    adm = cli.post(f"/api/voice/patients/{cid}/stage", json={"action": "admit"}).json()["case"]
    assert adm["stage"] == "in_treatment"
    assert adm["stage_step"] == 2

    # Turn 4: discharge dictation -> Discharge ready
    t4 = cli.post(f"/api/voice/patients/{cid}/voice", json={"text": "discharge"}).json()
    assert t4["case"]["stage"] == "discharged"
    assert t4["case"]["discharge"]["bill_amount"] == 20000

    # Turn 5: confirm final claim -> Claim finalized
    t5 = cli.post(f"/api/voice/patients/{cid}/voice", json={"text": "yes"}).json()
    assert t5["case"]["stage"] == "claim_submitted"
    assert t5["case"]["stage_badge"] == "Claim finalized"

    # Real PDFs + NHCX JSON download cleanly
    for kind in ("preauth", "discharge", "claim"):
        pr = cli.get(f"/api/voice/patients/{cid}/pdf/{kind}")
        assert pr.status_code == 200
        assert pr.content.startswith(b"%PDF")

    nr = cli.get(f"/api/voice/patients/{cid}/nhcx/claim")
    assert nr.status_code == 200
    body = nr.json()
    assert "resourceType" in str(body) and "Bundle" in str(body)


def test_linked_nurse_ward_updates_sqlite_patient(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-unit-test")

    turns = iter([
        {
            "transcript": "Bed 12 Lakshmi Devi ka temperature 102.2 hai, pulse 104 nahi 102. Bed 2 Suresh Babu ka SpO2 92.",
            "detected_language": "hinglish",
            "intent": "ward_update",
            "bed_updates": [
                {"case_id": "c1", "temp_f": 102.2, "pulse": 102},
                {"case_id": "c4", "spo2": 92},
            ],
            "question_focus": None,
            "target_case_id": None,
        },
        {
            "transcript": "Evariki jwaram undi?",
            "detected_language": "telugu",
            "intent": "ward_question",
            "bed_updates": [],
            "question_focus": "fever",
            "target_case_id": None,
        },
    ])

    monkeypatch.setattr(voice_agent, "_gemini_json", lambda parts, system, timeout=35.0: next(turns))
    monkeypatch.setattr(voice_agent, "_gemini_text", lambda prompt, system, timeout=30.0: "Mocked ward reply.")
    monkeypatch.setattr(voice_agent, "synthesize_tts", lambda text, timeout=25.0: (base64.b64encode(b"RIFFdemo").decode(), "audio/wav"))

    cli = TestClient(main.app)
    u1 = cli.post("/api/voice/ward/voice", json={"text": "sweep"}).json()
    assert set(u1["highlighted_ids"]) == {"c1", "c4"}

    # Verify the SAME patient opened from Patients list reflects the nurse's SQLite update!
    c1_case = cli.get("/api/voice/patients/c1").json()["case"]
    assert c1_case["vitals"]["temp_f"] == 102.2
    assert c1_case["vitals"]["pulse"] == 102
    assert any(a["kind"] == "fever" for a in c1_case["alerts"])

    # Telugu ward question finds c1 from SQLite
    u2 = cli.post("/api/voice/ward/voice", json={"text": "Evariki jwaram undi?"}).json()
    assert u2["detected_language"] == "telugu"
    assert "c1" in u2["highlighted_ids"]
