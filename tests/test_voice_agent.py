"""Tests for ClaimVoice v2 Voice AI Agent (deterministic rules, MIME normalization, API & PDF)."""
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


def test_voice_routes_open_without_login(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    cli = TestClient(main.app)

    r = cli.get("/api/voice/state")
    assert r.status_code == 200
    d = r.json()
    assert d["doctor"]["status"] == "idle"
    assert len(d["nurse"]["beds"]) == 4

    r2 = cli.get("/manifest.json")
    assert r2.status_code == 200
    assert r2.json()["short_name"] == "ClaimVoice"

    r3 = cli.get("/")
    assert r3.status_code == 200
    assert "ClaimVoice" in r3.text
    assert "apple-mobile-web-app-capable" in r3.text


def test_doctor_flow_deterministic_rules_and_pdf(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-unit-test")

    turns = iter([
        {
            "transcript": "Suresh Babu, 42 male, bed 3. Abdominal pain for 2 days. BP 120/80, pulse 90, SpO2 98. USG shows inflamed appendix. Acute appendicitis, plan lap appendicectomy, 2 days.",
            "detected_language": "english",
            "intent": "clinical_note",
            "extracted": {
                "patient_name": "Suresh Babu",
                "patient_age": 42,
                "patient_sex": "M",
                "patient_bed": "3",
                "diagnosis": "Acute appendicitis",
                "history": "Right lower abdominal pain for 2 days",
                "procedure": "Laparoscopic appendicectomy",
                "los_days": 2,
                "vitals": {"bp": "120/80", "pulse": 90, "spo2": 98},
                "labs": {"usg": "Inflamed appendix"},
            },
        },
        {
            "transcript": "WBC count is 14500",
            "detected_language": "english",
            "intent": "fill_gap",
            "extracted": {"labs": {"wbc": "14500"}},
        },
        {
            "transcript": "Yes, finalize it",
            "detected_language": "english",
            "intent": "confirm_yes",
            "extracted": {},
        },
    ])

    monkeypatch.setattr(voice_agent, "_gemini_json", lambda parts, system, timeout=25.0: next(turns))
    monkeypatch.setattr(voice_agent, "_gemini_text", lambda prompt, system, timeout=20.0: "Mocked spoken reply.")
    monkeypatch.setattr(voice_agent, "synthesize_tts", lambda text, timeout=25.0: (base64.b64encode(b"RIFFdemo").decode(), "audio/wav"))

    cli = TestClient(main.app)
    cli.post("/api/voice/reset", json={"mode": "all"})

    # Turn 1: initial note missing WBC
    t1 = cli.post("/api/voice/doctor", json={"text": "initial note"}).json()
    assert t1["state"]["package"]["code"] == "SG017B"
    assert t1["state"]["package"]["amount"] == 20000
    assert t1["state"]["status"] == "missing_items"
    assert [m["key"] for m in t1["state"]["missing"]] == ["labs.wbc"]

    # Turn 2: fill WBC -> awaiting_confirmation
    t2 = cli.post("/api/voice/doctor", json={"text": "WBC 14500"}).json()
    assert t2["state"]["status"] == "awaiting_confirmation"
    assert t2["state"]["missing"] == []

    # Turn 3: confirm yes -> finalized
    t3 = cli.post("/api/voice/doctor", json={"text": "yes"}).json()
    assert t3["state"]["status"] == "finalized"
    assert t3["audio_b64"] is not None

    # Pre-Auth PDF downloads cleanly
    pdf_resp = cli.get("/api/voice/doctor/preauth.pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")


def test_nurse_sweep_alerts_and_question(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-unit-test")

    turns = iter([
        {
            "transcript": "Bed 1 Lakshmi ko fever hai 102.2, pulse 104 nahi 102. Bed 4 SpO2 92.",
            "detected_language": "hinglish",
            "intent": "ward_update",
            "bed_updates": [
                {"bed": 1, "temp_f": 102.2, "pulse": 102},
                {"bed": 4, "spo2": 92},
            ],
            "question_focus": None,
            "target_bed": None,
        },
        {
            "transcript": "Evariki jwaram undi?",
            "detected_language": "telugu",
            "intent": "ward_question",
            "bed_updates": [],
            "question_focus": "fever",
            "target_bed": None,
        },
    ])

    monkeypatch.setattr(voice_agent, "_gemini_json", lambda parts, system, timeout=25.0: next(turns))
    monkeypatch.setattr(voice_agent, "_gemini_text", lambda prompt, system, timeout=20.0: "Mocked ward reply.")
    monkeypatch.setattr(voice_agent, "synthesize_tts", lambda text, timeout=25.0: (base64.b64encode(b"RIFFdemo").decode(), "audio/wav"))

    cli = TestClient(main.app)
    cli.post("/api/voice/reset", json={"mode": "all"})

    u1 = cli.post("/api/voice/nurse", json={"text": "sweep"}).json()
    assert u1["detected_language"] == "hinglish"
    assert set(u1["highlighted_beds"]) == {1, 4}
    bed1 = next(b for b in u1["state"]["beds"] if b["bed"] == 1)
    bed4 = next(b for b in u1["state"]["beds"] if b["bed"] == 4)
    assert bed1["vitals"]["pulse"] == 102
    assert any(a["kind"] == "fever" for a in bed1["alerts"])
    assert any(a["kind"] == "low_spo2" for a in bed4["alerts"])

    u2 = cli.post("/api/voice/nurse", json={"text": "Evariki jwaram undi?"}).json()
    assert u2["detected_language"] == "telugu"
    assert u2["highlighted_beds"] == [1]
