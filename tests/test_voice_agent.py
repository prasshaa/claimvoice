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
    assert "ClaimVoice" in r3.text and "voice.js" in r3.text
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


def test_proof_photo_bundling_tms_fields_and_payer_query(monkeypatch, tmp_path):
    import io
    from PIL import Image, ImageDraw

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-unit-test")

    # Create a real synthetic CBC PNG image in memory
    img = Image.new("RGB", (500, 260), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.text((20, 20), "CBC Lab Report - Suresh Babu - WBC: 14,500 /uL", fill=(15, 23, 42))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    img_b64 = base64.b64encode(buf.getvalue()).decode()

    json_responses = iter([
        # 1. Initial clinical note (missing WBC)
        {
            "transcript": "Suresh Babu acute appendicitis, 2 days pain, BP 120/80, USG inflamed appendix, plan lap appendicectomy, 2 days.",
            "detected_language": "hinglish",
            "intent": "clinical_note",
            "extracted": {
                "patient_name": "Suresh Babu",
                "diagnosis": "Acute appendicitis",
                "history": "Right lower abdominal pain for 2 days",
                "procedure": "Laparoscopic appendicectomy",
                "los_days": 2,
                "vitals": {"bp": "120/80", "pulse": 90, "spo2": 98},
                "labs": {"usg": "Inflamed appendix"},
            },
        },
        # 2. Proof Vision extraction (reads WBC 14500)
        {
            "doc_type": "lab",
            "title": "CBC Lab Report",
            "summary": "WBC count 14,500 /uL",
            "extracted": {"labs": {"wbc": "14500"}},
        },
        # 3. Voice payer_query extraction
        {
            "transcript": "TMS ne query bheji hai, WBC report aur 2 din stay ka reason maang rahe hain.",
            "detected_language": "hinglish",
            "intent": "payer_query",
            "extracted": {},
        },
        # 4. TMS query reply generation
        {
            "tms_reply": "Patient Suresh Babu underwent laparoscopic appendicectomy (SG017B) for acute appendicitis.\nCBC Lab Report is attached showing WBC 14,500 /uL.\n2-day inpatient stay is clinically justified for post-operative monitoring.",
            "spoken_summary": "TMS query ka reply ready kar diya hai — WBC 14,500 aur 2 din ke stay ka reason add kar diya hai.",
        },
    ])

    monkeypatch.setattr(voice_agent, "_gemini_json", lambda parts, system, timeout=35.0: next(json_responses))
    monkeypatch.setattr(voice_agent, "_gemini_text", lambda prompt, system, timeout=30.0: "CBC Lab Report attached, WBC 14,500 added, checklist is now 7 of 7.")
    monkeypatch.setattr(voice_agent, "synthesize_tts", lambda text, timeout=25.0: (base64.b64encode(b"RIFFdemo").decode(), "audio/wav"))

    cli = TestClient(main.app)
    created = cli.post("/api/voice/patients", json={"name": "Suresh Babu", "age": 42, "sex": "M"}).json()["case"]
    cid = created["id"]

    # Step 1: Initial note (6/7, missing WBC)
    t1 = cli.post(f"/api/voice/patients/{cid}/voice", json={"text": "note"}).json()
    assert [m["key"] for m in t1["case"]["missing"]] == ["labs.wbc"]

    # Step 2: Upload CBC proof photo -> Vision reads WBC -> checklist becomes 7/7
    pr = cli.post(f"/api/voice/patients/{cid}/proof", json={"image_b64": img_b64, "mime_type": "image/png", "doc_type": "lab"}).json()
    assert pr["proof"]["doc_type"] == "lab"
    assert pr["case"]["checklist_done"] == 7
    assert pr["case"]["checklist_total"] == 7
    assert pr["case"]["missing"] == []
    assert any(s["key"] == "lab" and s["done"] for s in pr["case"]["proof_slots"])
    assert len(pr["case"]["tms_fields"]) == 9

    # Step 3: Downloaded Pre-Auth PDF bundles the proof image (multi-page PDF!)
    pdf_resp = cli.get(f"/api/voice/patients/{cid}/pdf/preauth")
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")
    assert pdf_resp.content.count(b"/Type /Page") >= 2

    # Step 4: Voice TMS query -> drafts concise reply + attaches copy_text to bubble
    qr = cli.post(f"/api/voice/patients/{cid}/voice", json={"text": "TMS query"}).json()
    assert qr["intent"] == "payer_query"
    assert "14,500" in qr["tms_reply"]
    assert len(qr["case"]["payer_queries"]) == 1
    assert qr["case"]["messages"][-1].get("copy_text") == qr["tms_reply"]


def test_voice_status_navigate_and_guided_steps(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    cli = TestClient(main.app)

    st = cli.get("/api/voice/status")
    assert st.status_code == 200
    body = st.json()
    assert "voice_ai_ready" in body and "ai_ready" in body

    pts = cli.get("/api/voice/patients").json()["patients"]
    assert all(p.get("guided_step") in (1, 2, 3, 4) for p in pts)
    assert all(isinstance(p.get("action_pill"), dict) and p["action_pill"].get("label") for p in pts)

    nav = cli.post("/api/voice/navigate", json={"text": "Open Suresh Babu"})
    assert nav.status_code == 200
    assert nav.json()["action"] == "open_patient"
    assert "Suresh" in nav.json()["patient_name"]

    nav_w = cli.post("/api/voice/navigate", json={"text": "Open Nurse Ward"})
    assert nav_w.status_code == 200
    assert nav_w.json()["action"] == "open_ward"

    cleaned = voice_agent._clean_spoken_text("**SG017B** matched. - labs.wbc is missing, check vitals.bp.")
    assert "*" not in cleaned
    assert "labs.wbc" not in cleaned
    assert "WBC count" in cleaned
    assert "BP" in cleaned


def test_partial_multiturn_does_not_tick_or_confirm_early(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    cli = TestClient(main.app)

    # Fresh Suresh Babu must start at Step 1 with zero doctor clinical fields
    cli.post("/api/voice/reset")
    pts = cli.get("/api/voice/patients").json()["patients"]
    sb = next(p for p in pts if p["patient"]["name"] == "Suresh Babu")
    assert sb["guided_step"] == 1
    assert sb["fields"] == {}
    assert sb["package"] is None

    # Turn 1: partial (diagnosis + symptoms only) -> must stay at Step 1 (no package yet), vitals/labs NOT set
    monkeypatch.setattr(voice_agent, "_gemini_json", lambda *a, **kw: {
        "transcript": "Suresh Babu has acute appendicitis, right side pain for 2 days.",
        "detected_language": "english",
        "intent": "clinical_note",
        "extracted": {
            "diagnosis": "acute appendicitis",
            "history": "right side pain for 2 days",
            "procedure": None,
            "room_type": None,
            "los_days": None,
            "vitals": {"bp": None, "pulse": None, "spo2": None, "temp": None, "rr": None},
            "labs": {"wbc": None, "usg": None},
        },
    })
    r1 = cli.post(f"/api/voice/patients/{sb['id']}/voice", json={"text": "partial 1", "skip_tts": True}).json()
    c1 = r1["case"]
    assert c1["fields"].get("diagnosis", {}).get("value") == "acute appendicitis"
    assert c1["fields"].get("history", {}).get("value") == "right side pain for 2 days"
    assert "vitals" not in c1["fields"]
    assert "procedure" not in c1["fields"]
    assert c1["guided_step"] in (1, 2)
    assert c1["guided_step"] < 3

    # Trying to say "confirm" while items are missing must NOT finalize or jump to Step 4
    monkeypatch.setattr(voice_agent, "_gemini_json", lambda *a, **kw: {
        "transcript": "Yes confirm",
        "detected_language": "english",
        "intent": "confirm_yes",
        "extracted": {},
    })
    r_premature = cli.post(f"/api/voice/patients/{sb['id']}/voice", json={"text": "yes confirm", "skip_tts": True}).json()
    assert r_premature["case"]["guided_step"] < 3
    assert r_premature["case"]["signoff"]["signed"] is False

    # Verify /api/voice/tts endpoint
    monkeypatch.setattr(voice_agent, "synthesize_tts_bytes", lambda txt: (b"OggSfake", "audio/ogg"))
    rt = cli.post("/api/voice/tts", json={"text": "Hello doctor"})
    assert rt.status_code == 200
    assert rt.headers["content-type"].startswith("audio/ogg")
