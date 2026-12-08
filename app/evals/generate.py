"""Synthetic dictation set for ClaimVoice evals (SYNTHETIC: written to mimic ward speech, no real patients).

Each single-patient case is built from clauses keyed by what the payer needs said, so "incomplete"
variants drop known clauses and the ground truth knows exactly what is missing.
Run: python -m app.evals.generate  → app/evals/dataset.json (deterministic, seed 13)
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

OUT = Path(__file__).parent / "dataset.json"

# clause key -> (English, Hinglish). Slots: {age} {sex} {d} {bp} {pulse} {spo2} {n1} {n2}
SPECS = {
    "MG059A": {"bed": "hdu", "sex": None, "dx_kw": ["ketoacidosis"], "clauses": {
        "history": ("known diabetic on metformin, vomiting since {d} days and drowsy", "known diabetic hai metformin pe, {d} din se ulti aur drowsy hai"),
        "vitals": ("BP {bp}, pulse {pulse}, SpO2 {spo2}", "BP {bp}, pulse {pulse}, SpO2 {spo2}"),
        "labs.blood_sugar": ("GRBS {sugar}", "GRBS {sugar} aaya"),
        "labs.ketones": ("urine ketones positive", "urine ketones positive hai"),
        "labs.abg": ("ABG pH 7.1{n1}, bicarbonate {n2}", "ABG mein pH 7.1{n1}, bicarbonate {n2}"),
        "diagnosis": ("diagnosis diabetic ketoacidosis", "diagnosis DKA, diabetic ketoacidosis"),
        "plan": ("plan insulin infusion and IV fluids", "insulin infusion aur IV fluids start karo"),
        "room_type": ("keep in HDU because drowsy with severe acidosis", "HDU mein rakho kyunki drowsy hai, severe acidosis"),
        "los_days": ("3 days", "3 din")}},
    "SG017B": {"bed": None, "sex": None, "dx_kw": ["appendicitis"], "clauses": {
        "history": ("pain right lower abdomen since {d} days with vomiting", "{d} din se right lower pet mein dard aur ulti"),
        "vitals": ("BP {bp}, pulse {pulse}, temperature 100 F", "BP {bp}, pulse {pulse}, temperature 100 F"),
        "labs.usg": ("USG shows inflamed appendix", "USG mein appendix inflamed hai"),
        "labs.wbc": ("WBC {wbc}", "WBC {wbc}"),
        "diagnosis": ("diagnosis acute appendicitis", "diagnosis acute appendicitis"),
        "plan": ("plan laparoscopic appendicectomy", "laparoscopic appendicectomy plan kiya hai"),
        "los_days": ("2 days", "2 din")}},
    "MC011A2": {"bed": None, "sex": None, "dx_kw": ["myocardial infarction", "stemi"], "clauses": {
        "history": ("chest pain since {d} hours, sweating", "{d} ghante se seene mein dard, pasina"),
        "vitals": ("BP {bp}, pulse {pulse}, SpO2 {spo2}", "BP {bp}, pulse {pulse}, SpO2 {spo2}"),
        "labs.ecg": ("ECG shows ST elevation in V1 to V4", "ECG mein ST elevation V1 se V4"),
        "labs.troponin": ("troponin positive", "troponin positive hai"),
        "labs.echo": ("2D echo EF 40 percent", "echo mein EF 40 percent"),
        "labs.cag": ("CAG shows 9{n1} percent LAD block", "CAG mein 9{n1} percent LAD block"),
        "diagnosis": ("diagnosis acute anterior wall STEMI", "diagnosis anterior wall MI, STEMI"),
        "plan": ("plan PTCA with drug eluting stent to LAD", "PTCA with drug eluting stent LAD mein"),
        "los_days": ("3 days", "3 din")}},
    "MC011A1": {"bed": None, "sex": None, "dx_kw": ["myocardial infarction", "stemi"], "clauses": {
        "history": ("chest pain since {d} hours", "{d} ghante se chest pain"),
        "vitals": ("BP {bp}, pulse {pulse}", "BP {bp}, pulse {pulse}"),
        "labs.ecg": ("ECG shows ST elevation inferior leads", "ECG mein inferior leads ST elevation"),
        "labs.troponin": ("troponin positive", "troponin positive"),
        "diagnosis": ("diagnosis inferior wall STEMI", "diagnosis inferior wall STEMI"),
        "plan": ("plan PTCA with bare metal stent", "PTCA bare metal stent ke saath")}},
    "MC020A": {"bed": None, "sex": None, "dx_kw": ["myocardial infarction", "stemi"], "clauses": {
        "history": ("chest pain since {d} hours, came late to us", "{d} ghante se chest pain"),
        "vitals": ("BP {bp}, pulse {pulse}", "BP {bp}, pulse {pulse}"),
        "labs.ecg": ("ECG shows ST elevation", "ECG mein ST elevation"),
        "labs.troponin": ("troponin positive", "troponin positive"),
        "diagnosis": ("diagnosis acute STEMI", "diagnosis acute STEMI"),
        "plan": ("plan thrombolysis with tenecteplase, cath lab not available", "tenecteplase se thrombolysis karenge")}},
    "SG039C": {"bed": None, "sex": None, "dx_kw": ["cholecystitis", "cholelithiasis", "gall"], "clauses": {
        "history": ("recurrent right upper abdominal pain since {d} months after fatty food", "{d} mahine se right upper pet mein dard, khana khane ke baad"),
        "labs.usg": ("USG shows multiple gall stones with thick wall gallbladder", "USG mein multiple gall stones"),
        "diagnosis": ("diagnosis chronic calculous cholecystitis", "diagnosis cholelithiasis with cholecystitis"),
        "plan": ("plan lap cholecystectomy", "lap chole plan hai"),
        "los_days": ("2 days", "2 din")}},
    "SO010A": {"bed": None, "sex": "F", "dx_kw": ["fibroid", "leiomyoma"], "clauses": {
        "history": ("heavy menstrual bleeding since {d} months, Hb 8", "{d} mahine se heavy bleeding, Hb 8"),
        "labs.usg": ("USG shows bulky uterus with multiple fibroids", "USG mein bulky uterus, multiple fibroids"),
        "diagnosis": ("diagnosis fibroid uterus with menorrhagia", "diagnosis fibroid uterus"),
        "plan": ("plan total abdominal hysterectomy", "abdominal hysterectomy karenge")}},
    "MG004A": {"bed": "ward", "sex": None, "dx_kw": ["dengue"], "clauses": {
        "history": ("fever since {d} days with body pain", "{d} din se bukhar aur body pain"),
        "vitals": ("BP {bp}, pulse {pulse}, temperature 102 F", "BP {bp}, pulse {pulse}, temperature 102 F"),
        "labs.ns1": ("NS1 positive", "NS1 positive aaya"),
        "labs.platelets": ("platelets {plt}", "platelets {plt}"),
        "diagnosis": ("diagnosis dengue fever with thrombocytopenia", "diagnosis dengue fever"),
        "plan": ("plan IV fluids and platelet monitoring", "IV fluids aur platelet monitoring"),
        "room_type": ("general ward", "general ward mein"),
        "los_days": ("4 days", "4 din")}},
    "MG017A": {"bed": "hdu", "sex": None, "dx_kw": ["pneumonia"], "clauses": {
        "history": ("cough and breathlessness since {d} days with fever", "{d} din se khansi, saans phoolna aur bukhar"),
        "vitals": ("SpO2 8{n1} percent on room air, BP {bp}, pulse {pulse}", "SpO2 8{n1} percent room air pe, BP {bp}, pulse {pulse}"),
        "labs.xray": ("chest x ray shows right lower lobe consolidation", "chest x ray mein right lower lobe consolidation"),
        "diagnosis": ("diagnosis severe pneumonia", "diagnosis severe pneumonia"),
        "plan": ("plan IV antibiotics and oxygen support", "IV antibiotics aur oxygen support"),
        "room_type": ("HDU because SpO2 is low", "HDU mein rakho, SpO2 low hai"),
        "los_days": ("4 days", "4 din")}},
    "MG016A": {"bed": "ward", "sex": None, "dx_kw": ["pneumonia"], "clauses": {
        "history": ("cough with fever since {d} days", "{d} din se khansi aur bukhar"),
        "vitals": ("SpO2 95, BP {bp}, pulse {pulse}", "SpO2 95, BP {bp}, pulse {pulse}"),
        "labs.xray": ("chest x ray shows left lower zone consolidation", "x ray mein left lower zone consolidation"),
        "diagnosis": ("diagnosis community acquired pneumonia", "diagnosis pneumonia"),
        "plan": ("plan oral and IV antibiotics", "antibiotics start karo"),
        "room_type": ("general ward", "general ward"),
        "los_days": ("3 days", "3 din")}},
    "MG006A": {"bed": "ward", "sex": None, "dx_kw": ["enteric", "typhoid"], "clauses": {
        "history": ("fever since {d} days with abdominal pain", "{d} din se bukhar aur pet dard"),
        "vitals": ("BP {bp}, pulse {pulse}, temperature 103 F", "BP {bp}, pulse {pulse}, temperature 103 F"),
        "labs.widal": ("widal positive", "widal positive hai"),
        "diagnosis": ("diagnosis enteric fever", "diagnosis typhoid, enteric fever"),
        "plan": ("plan IV ceftriaxone", "IV ceftriaxone shuru"),
        "room_type": ("general ward", "general ward"),
        "los_days": ("3 days", "3 din")}},
    "MG009A": {"bed": "ward", "sex": None, "dx_kw": ["gastroenteritis"], "clauses": {
        "history": ("loose motions and vomiting since {d} days", "{d} din se loose motions aur ulti"),
        "vitals": ("BP {bp}, pulse {pulse}", "BP {bp}, pulse {pulse}"),
        "labs.electrolytes": ("sodium 13{n1}, potassium 3.2", "sodium 13{n1}, potassium 3.2"),
        "diagnosis": ("diagnosis acute gastroenteritis with moderate dehydration", "diagnosis acute gastroenteritis, moderate dehydration"),
        "plan": ("plan IV fluids and ondansetron", "IV fluids aur ondansetron"),
        "room_type": ("general ward", "general ward"),
        "los_days": ("2 days", "2 din")}},
    "MG001A": {"bed": "ward", "sex": None, "dx_kw": ["febrile", "fever"], "clauses": {
        "history": ("high grade fever since {d} days with chills, malaria and dengue negative", "{d} din se tez bukhar, malaria dengue negative"),
        "vitals": ("BP {bp}, pulse {pulse}, temperature 103 F", "BP {bp}, pulse {pulse}, temperature 103 F"),
        "diagnosis": ("diagnosis acute febrile illness", "diagnosis acute febrile illness"),
        "plan": ("plan IV fluids and antipyretics", "IV fluids aur paracetamol"),
        "room_type": ("general ward", "general ward"),
        "los_days": ("2 days", "2 din")}},
}
INTRO = ("{age} year old {sexw}", "{age} saal ka {sexw} patient")
FILLERS = ["uh", "umm", "you know", "basically", "matlab", "haan", "so"]
ASR = [("ketones", "key tones"), ("SpO2", "sat"), ("appendicitis", "appendisitis"), ("diagnosis", "diagnosis is"), ("pulse", "pulse rate"),
       ("platelets", "platelet count"), ("consolidation", "consolidations"), ("cholecystitis", "colecystitis"), ("thrombocytopenia", "thrombocytopaenia")]
NAMES = ["Lakshmi Devi", "Venkat Rao", "Ramesh Kumar", "Suresh Babu", "Syed Imran", "Kavitha Reddy", "Padma Kumari", "Mohammed Rafi",
         "Anjali Sharma", "Ravi Teja", "Sunita Bai", "Arjun Naidu", "Fatima Begum", "Gopal Krishna", "Meena Kumari", "Prakash Rao"]


def slots(rng: random.Random, spec: dict) -> dict:
    sex = spec["sex"] or rng.choice("MF")
    return {"age": rng.randint(22, 78), "sex": sex, "sexw": "female" if sex == "F" else "male", "d": rng.randint(2, 6),
            "bp": f"{rng.randint(96, 150)}/{rng.randint(60, 92)}", "pulse": rng.randint(78, 124), "spo2": rng.randint(94, 99),
            "n1": rng.randint(0, 9), "n2": rng.randint(6, 14), "sugar": rng.randint(320, 560), "wbc": rng.randint(12000, 18500),
            "plt": rng.randint(28, 90) * 1000}


def build_single(code: str, lang: int, s: dict, drop: list[str]) -> str:
    spec = SPECS[code]
    parts = [INTRO[lang].format(**s)]
    order = ["history", "vitals"] + [k for k in spec["clauses"] if k.startswith("labs.")] + ["diagnosis", "plan", "room_type", "los_days"]
    for k in order:
        if k in spec["clauses"] and k not in drop:
            parts.append(spec["clauses"][k][lang].format(**s))
    return ". ".join(p[0].upper() + p[1:] for p in parts) + "."


def noisy(rng: random.Random, text: str) -> str:
    for a, b in ASR:
        if a in text and rng.random() < 0.5:
            text = text.replace(a, b, 1)
    words = text.split(" ")
    out = []
    for w in words:
        out.append(w)
        if rng.random() < 0.12:
            out.append(rng.choice(FILLERS))
        if rng.random() < 0.04:
            out.append(w)  # stutter / repeat
    t = " ".join(out)
    if rng.random() < 0.5:
        t = re.sub(r"\.(\s|$)", r"\1", t.lower())  # no sentence punctuation, as raw ASR often is
    return t


def truth(code: str, s: dict, drop: list[str], lang: int) -> dict:
    spec = SPECS[code]
    from app import packages as P
    say = P.PACKAGES[code]["say"]
    kept = set(spec["clauses"]) - set(drop)
    t = {"package": code, "age": s["age"], "sex": s["sex"], "dx_kw": spec["dx_kw"] if "diagnosis" in kept else None,
         "missing": sorted(k for k in say if k not in kept), "dropped": drop}
    if "vitals" in kept and "{bp}" in spec["clauses"]["vitals"][lang]:
        t["bp"] = s["bp"]
    if "vitals" in kept and "{spo2}" in spec["clauses"]["vitals"][lang]:
        t["spo2"] = s["spo2"]
    if "los_days" in kept:
        t["los_days"] = int(spec["clauses"]["los_days"][0].split()[0])
    if "room_type" in kept and spec["bed"]:
        t["bed"] = spec["bed"]
    return t


def generate(seed: int = 13) -> list[dict]:
    rng = random.Random(seed)
    cases = []
    n = 0
    for code, spec in SPECS.items():
        droppable = [k for k in spec["clauses"] if k != "diagnosis"]
        for rep in range(2):
            for variant in ("english", "hinglish", "noisy", "incomplete_en", "incomplete_hi"):
                s = slots(rng, spec)
                lang = 1 if variant in ("hinglish", "incomplete_hi") or (variant == "noisy" and rep == 1) else 0
                drop = rng.sample(droppable, k=min(len(droppable), rng.randint(1, 2))) if variant.startswith("incomplete") else []
                text = build_single(code, lang, s, drop)
                if variant == "noisy":
                    text = noisy(rng, text)
                n += 1
                cases.append({"id": f"s{n:03d}", "set": variant.split("_")[0] if variant.startswith("incomplete") else variant,
                              "lang": "hinglish" if lang else "english", "text": text, "truth": truth(code, s, drop, lang)})
    # multi-patient rounds: 2-4 patients, mixed ways of naming them
    for r in range(32):
        k = rng.randint(2, 4)
        names = rng.sample(NAMES, k)
        beds = rng.sample(range(1, 30), k)
        codes = rng.sample(list(SPECS), k)
        style = rng.choice(["bed_and_name", "bed_only", "name_only", "next_words", "mixed"])
        patients, chunks = [], []
        for i in range(k):
            s = slots(rng, SPECS[codes[i]])
            body = build_single(codes[i], rng.randint(0, 1), s, [])
            st = style if style != "mixed" else rng.choice(["bed_and_name", "bed_only", "name_only", "next_words"])
            lead = {"bed_and_name": f"Bed {beds[i]}, {names[i]}.", "bed_only": f"Bed {beds[i]}.", "name_only": f"{names[i]}.",
                    "next_words": ("" if i == 0 else "Next patient, ") + f"bed number {beds[i]} {names[i]}."}[st]
            chunks.append(f"{lead} {body}")
            patients.append({"id": f"r{r}p{i}", "name": names[i], "bed": f"Ward A / Bed {beds[i]}", "package": codes[i]})
        text = " ".join(chunks)
        if rng.random() < 0.3:
            text = noisy(rng, text)
            style += "+noisy"
        # the ward also has two patients who were not seen on this round (distractors)
        others = [x for x in NAMES if x not in names][:2]
        ward = patients + [{"id": f"r{r}x{j}", "name": nm, "bed": f"Ward B / Bed {40 + j}", "package": None} for j, nm in enumerate(others)]
        n += 1
        cases.append({"id": f"m{r:03d}", "set": "multi", "lang": "mixed", "style": style, "text": text,
                      "ward": ward, "truth": {"order": [p["id"] for p in patients], "packages": codes}})
    return cases


if __name__ == "__main__":
    data = generate()
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    from collections import Counter
    print(len(data), "cases", Counter(c["set"] for c in data))
