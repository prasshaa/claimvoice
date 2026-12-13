"""Live-demo edge cases: empty / one-word / Hinglish-only dictation, wrong bed or name, nurse trying to send, duplicate submit,
AI failure and timeout (rules answer, status chip says rules only), reset. Offline, no API key."""
import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
for _k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "OPENAI_BASE_URL", "CV_GEMINI_KEY_FILE", "CV_LLM_PROVIDER", "GCP_SA_KEY_JSON", "CV_LLM_CACHE"):
    os.environ.pop(_k, None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import llm, seed  # noqa: E402
from app.main import app  # noqa: E402

H: dict = {}


@pytest.fixture()
def cl():
    with TestClient(app) as c:
        seed.reset()
        for u in ("swathi", "dr.rao", "sister.lakshmi", "admin"):
            r = c.post("/api/login", json={"username": u, "password": "demo123"})
            H[u] = {"Authorization": "Bearer " + r.json()["token"]}
        yield c


def test_empty_dictations_give_plain_sentences(cl):
    for url, body, who in (("/api/cases/c4/preauth", {"text": "  "}, "dr.rao"), ("/api/rounds/split", {"text": "", "doctor": "dr.rao"}, "dr.rao"),
                           ("/api/nursing/parse", {"text": ""}, "sister.lakshmi")):
        r = cl.post(url, headers=H[who], json=body)
        assert r.status_code == 400 and r.json()["detail"].strip() and "Traceback" not in r.text


def test_one_word_and_hinglish_only_do_not_crash(cl):
    r = cl.post("/api/nursing/parse", headers=H["sister.lakshmi"], json={"text": "ok"})
    assert r.status_code == 200 and r.json()["message"]
    r = cl.post("/api/cases/c4/preauth", headers=H["dr.rao"], json={"text": "a"})
    assert r.status_code == 200
    seed.reset()
    r = cl.post("/api/cases/c4/preauth", headers=H["dr.rao"], json={"text": "mareez ko pet mein dard hai bukhar hai, appendix ka operation karna hai, ultrasound mein appendix soojan dikhi"})
    assert r.status_code == 200 and r.json()["package"]["code"] == "SG017B"


def test_wrong_bed_or_name_is_never_a_crash_and_nothing_is_saved_by_parse(cl):
    for who, text in (("dr.rao", "open bed 99"), ("dr.rao", "open Ramu Kumar"), ("sister.lakshmi", "chart bed 99: temp 99"), ("swathi", "reply to query for bed 99")):
        r = cl.post("/api/command", headers=H[who], json={"text": text})
        assert r.status_code == 200 and r.json().get("say")
    before = cl.get("/api/cases/c2", headers=H["swathi"]).json()["nursing_summary"]
    r = cl.post("/api/nursing/parse", headers=H["sister.lakshmi"], json={"text": "Bed 9 Raju temp 99 pulse 80"})
    assert r.status_code == 200 and r.json()["items"][0]["confidence"] != "high"   # bed heard, name not: shown as medium, the nurse confirms
    assert cl.get("/api/cases/c2", headers=H["swathi"]).json()["nursing_summary"] == before


def test_nurse_cannot_send_or_sign(cl):
    for path in ("send", "ready"):
        r = cl.post(f"/api/cases/c4/{path}", headers=H["sister.lakshmi"], json={})
        assert r.status_code == 403 and "can't sign off" in r.json()["detail"]


def test_duplicate_admission_submit_is_safe(cl):
    t = "Suresh Babu 33M acute appendicitis, USG shows inflamed appendix, TLC 14000, lap appendectomy planned"
    a = cl.post("/api/cases/c4/preauth", headers=H["dr.rao"], json={"text": t})
    b = cl.post("/api/cases/c4/preauth", headers=H["dr.rao"], json={"text": t})
    assert a.status_code == 200 and b.status_code == 200 and b.json()["package"]["code"] == a.json()["package"]["code"]


def test_ai_failure_and_timeout_fall_back_to_rules_with_a_clear_chip(cl, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    monkeypatch.setenv("CV_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("CV_LLM_CACHE", os.path.join(os.environ["DATA_DIR"], "edge_cache.json"))
    for err in ("HTTPStatusError 400: API key not valid", "ConnectTimeout"):
        llm.HEALTH["down_until"] = 0
        def boom(*a, **k):
            raise RuntimeError(err)
        monkeypatch.setattr(llm, "_chat_json", boom)
        r = cl.post("/api/command", headers=H["dr.rao"], json={"text": "bhaiya woh pet dard wale uncle ka case kholo"})
        assert r.status_code == 200 and r.json()["intent"] == "unknown" and r.json()["chips"]
        r = cl.post("/api/cases/c4/preauth", headers=H["dr.rao"], json={"text": "stomach pain, USG appendicitis, plan lap appendectomy tomorrow"})
        assert r.status_code == 200 and r.json()["package"]["code"] == "SG017B"
        st = cl.get("/api/ai/status", headers=H["dr.rao"]).json()
        assert st["state"] == "offline" and "rules only" in st["label"]
        seed.reset()


def test_reset_between_runs(cl):
    cl.post("/api/cases/c4/preauth", headers=H["dr.rao"], json={"text": "appendicitis lap appendectomy"})
    assert cl.post("/api/demo/reset", headers=H["admin"], json={}).status_code == 200
    assert cl.get("/api/cases/c4", headers=H["swathi"]).json()["stage"] == "registered"
    assert cl.post("/api/demo/reset", headers=H["swathi"], json={}).status_code == 403
