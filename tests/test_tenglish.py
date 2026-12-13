"""Telugu-English (romanised) demo lines: nurse sweep with a "kaadu / kadu / ledu" correction, doctor admission note, ward questions. Rules only, no AI."""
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
        for u in ("swathi", "dr.rao", "sister.lakshmi", "admin"):
            H[u] = {"Authorization": "Bearer " + c.post("/api/login", json={"username": u, "password": "demo123"}).json()["token"]}
        yield c


NURSE = [
    "Bed 2 Suresh Babu ki jwaram 101.4, pulse 104, kaadu 102, BP 118/76, SpO2 97. Injection ceftriaxone 1 gram IV ichanu, patient baagunnaru. Bed 4 Ramesh pulse 84, sugar 142, bhojanam baaga tinnaru.",
    "Bed 2 Suresh ki jvaram 101.4, pulse 104, kadu 102, BP 118/76, SpO2 97; injection ceftriaxone 1 gram IV vesaanu, patient bagunnaru. Bed 4 Ramesh pulse 84, sugar 142, annam baaga tinnaru.",
    "Bed 2 Suresh Babu ki jwaram 101.4, pulse 104, ledu 102, BP 118/76, SpO2 97. Injection ceftriaxone 1 gram IV icchanu, patient manchiga unnaru. Bed 4 Ramesh pulse 84, sugar 142, bhojanam tinnaru.",
    "Bed 2 Suresh Babu ki jwaram 101.4, pulse 104, kaadu kaadu 102, BP 118/76, SpO2 97. Inj ceftriaxone 1 gram IV ichaanu, patient baaga unnaru. Bed 4 Ramesh pulse 84, sugar 142, bhojanam baagaa tinnaaru.",
]


@pytest.mark.parametrize("text", NURSE)
def test_tenglish_nurse_sweep(cl, text):
    items = cl.post("/api/nursing/parse", headers=H["sister.lakshmi"], json={"text": text}).json()["items"]
    assert len(items) == 2
    a, b = items
    assert a["case_id"] == "c4" and b["case_id"] == "c3"
    assert float(a["vitals"]["temp"]) == 101.4 and int(a["vitals"]["pulse"]) == 102      # "kaadu 102": the corrected value, not 104
    assert a["vitals"]["bp"] == "118/76" and int(a["vitals"]["spo2"]) == 97
    assert a["corrections"] and a["corrections"][0]["to"] == "102"
    assert a["meds"] and "ceftriaxone" in a["meds"][0]["drug"].lower() and a["meds"][0]["status"] == "given"
    assert a["notes"] and b["notes"]                                                     # "baagunnaru" = comfortable, "bhojanam tinnaru" = took diet
    assert int(b["vitals"]["pulse"]) == 84 and int(b["vitals"]["sugar"]) == 142


def test_ledu_without_a_new_value_is_not_a_correction(cl):
    _, corr = speech.apply_corrections("BP ledu, pulse 84")
    assert corr == []


DOCS = [
    "Suresh Babu, 33 years male, 2 rojulu nundi kudi vaipu kadupu noppi, vanthulu, jwaram. BP 120/80, pulse 92, temperature 100.4. USG lo appendix inflamed 9 mm faecolith undi. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy repu, 3 rojulu stay, general ward.",
    "Suresh Babu, 33 years male, rendu rojulu nundi kudi vaipu kadupu noppi, vanthulu, jvaram. BP 120/80, pulse 92, temperature 100.4. USG lo appendix inflamed 9 mm faecolith undi. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy repu, moodu rojulu stay, general ward.",
    "Suresh Babu, 33 yrs male, 2 rojula nunchi kudi vaipu kadupu noppi, vanthulu, jwaram. BP 120/80, pulse 92, temperature 100.4. USG lo appendix inflamed 9 mm, faecolith undi. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy repu, 3 rojulu stay, general ward.",
    "Suresh Babu, 33 years male, 2 rojulu nundi kudi vaipu kadupu noppi, vanthulu mariyu jwaram. BP 120/80, pulse 92, temperature 100.4. USG lo inflamed appendix 9 mm faecolith undi. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy repu, 3 rojulu stay, general ward.",
]


@pytest.mark.parametrize("text", DOCS)
def test_tenglish_doctor_admission_note(cl, text):
    r = cl.post("/api/cases/c4/preauth", headers=H["dr.rao"], json={"text": text})
    assert r.status_code == 200 and r.json()["package"]["code"] == "SG017B"
    g = cl.post("/api/cases/c4/guide", headers=H["dr.rao"], json={"text": text}).json()
    assert "USG findings" not in [i.get("label") for i in g["items"] if not i["done"]]   # "USG lo ..." counts as the USG finding


ASK = [
    ("dr.rao", "naa kinda entha mandi patients unnaru", "patient(s) in the ward under you"),
    ("dr.rao", "nenu entha mandi patients ni chustunnanu", "patient(s) in the ward under you"),
    ("dr.rao", "naa kinda enta mandi patients unnaaru", "patient(s) in the ward under you"),
    ("dr.rao", "evariki jwaram undi", "fever alert"),
    ("dr.rao", "evariki jvaram undi", "fever alert"),
    ("dr.rao", "emaina alerts unnaya", "open alert"),
    ("dr.rao", "emaina alert unda", "open alert"),
    ("sister.lakshmi", "naa ward lo entha mandi patients unnaru", "in your ward"),
    ("sister.lakshmi", "evariki jwaram undi", "fever alert"),
    ("swathi", "ee roju claims emaina due unnaya", "due"),
    ("swathi", "ee roju claims yemi due unnaya", "due"),
    ("swathi", "eeroju claims emaina due unnaaya", "due"),
    ("swathi", "entha mandi claims pending unnayi", "pending"),
    ("dr.rao", "ఎవరికి జ్వరం ఉంది?", "fever alert"),
    ("dr.rao", "నా కింద ఎంత మంది పేషెంట్లు ఉన్నారు?", "patient(s) in the ward under you"),
    ("dr.rao", "किसको बुखार है?", "fever alert"),
]


@pytest.mark.parametrize("who,q,want", ASK)
def test_tenglish_ward_questions(cl, who, q, want):
    r = cl.post("/api/command", headers=H[who], json={"text": q}).json()
    assert r["intent"] == "ask" and want in r["answer"]["headline"]


MIXED = "Bed 2 Suresh Babu ki jwaram 101.4, pulse 104, nahi 102, BP 118/76, SpO2 97. Injection ceftriaxone 1 gram IV diya, patient baagunnaru. Bed 4 Ramesh pulse 84, sugar 142, khana kha liya."
DOC = ("Suresh Babu, 33 male, right lower abdominal pain since 2 days with vomiting and fever. BP 120/80, pulse 92, temperature 100.4. "
       "USG shows inflamed appendix 9 mm. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy, 3 days stay.")


def test_finale_mixed_nurse_line_and_short_doctor_note(cl):
    items = cl.post("/api/nursing/parse", headers=H["sister.lakshmi"], json={"text": MIXED}).json()["items"]
    assert len(items) == 2 and int(items[0]["vitals"]["pulse"]) == 102 and items[0]["corrections"]
    assert any(f["level"] == "alert" for f in items[0]["flags"])
    c = cl.get("/api/cases/c4", headers=H["swathi"]).json()
    usg = [i for i in c["checklists"]["preauth"]["items"] if i["id"] == "usg_abdomen"] if "checklists" in c else []
    cl.post("/api/cases/c4/eligibility", headers=H["swathi"], json={"card_id": "PMJAY-TS-4407-3390"})
    r = cl.post("/api/cases/c4/preauth", headers=H["dr.rao"], json={"text": DOC}).json()
    say = r["case"]["preauth"]["say"]
    assert r["package"]["code"] == "SG017B"
    assert [s["label"] for s in say if not s["done"]] == ["WBC count"] and sum(s["done"] for s in say) == 6
    r = cl.post("/api/cases/c4/preauth", headers=H["dr.rao"], json={"text": "WBC 14500", "item": "labs.wbc"}).json()
    assert all(s["done"] for s in r["case"]["preauth"]["say"])
    docs = {i["id"]: i["status"] for i in r["checklists"]["preauth"]["items"]}
    assert docs["usg_abdomen"] == "uploaded" and docs["bed_photo"] == "missing"          # the lab already uploaded the USG; only the bed photo is left
