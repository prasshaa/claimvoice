"""Deterministic, offline clinical dictation parser.

Turns a doctor's dictation (English, Hinglish, or romanised / native-script
Telugu and Hindi keywords) into a structured pre-authorisation draft.
No network, no API key. Every field carries a confidence level and the
snippet of dictation it came from, so the desk can verify it.
"""
from __future__ import annotations

import difflib
import re
from typing import Any

# --- Normalisation -----------------------------------------------------------

DIGIT_MAP = str.maketrans("०१२३४५६७८९౦౧౨౩౪౫౬౭౮౯", "01234567890123456789")

# Native-script words the browser may return for hi-IN / te-IN, mapped to the
# romanised tokens the rules below understand.
SCRIPT_WORDS = {
    # Hindi (Devanagari)
    "शुगर": "sugar", "बुखार": "bukhar", "बुख़ार": "bukhar", "दर्द": "dard", "पेट": "pet", "सीने": "seene",
    "छाती": "chest", "उल्टी": "ulti", "दस्त": "dast", "खांसी": "khansi", "खाँसी": "khansi", "सांस": "saans",
    "साँस": "saans", "चक्कर": "chakkar", "बहुत": "bahut", "ज़्यादा": "zyada", "ज्यादा": "zyada", "हाई": "high",
    "बीपी": "bp", "पल्स": "pulse", "दिन": "din", "हज़ार": "hazaar", "हजार": "hazaar", "लाख": "lakh",
    "आईसीयू": "icu", "वार्ड": "ward", "प्लेटलेट": "platelet", "प्लेटलेट्स": "platelets", "डेंगू": "dengue",
    "मलेरिया": "malaria", "टाइफाइड": "typhoid", "निमोनिया": "pneumonia", "इंसुलिन": "insulin",
    "डायग्नोसिस": "diagnosis", "डायबिटिक": "diabetic", "डायबिटीज़": "diabetes", "डायबिटीज": "diabetes",
    "कीटोएसिडोसिस": "ketoacidosis", "कीटोन": "ketones", "कीटोन्स": "ketones", "पॉजिटिव": "positive", "पॉज़िटिव": "positive",
    "नेगेटिव": "negative", "मेटफॉर्मिन": "metformin", "ट्रोपोनिन": "troponin", "ईसीजी": "ecg", "अपेंडिसाइटिस": "appendicitis",
    "हार्ट अटैक": "heart attack", "जनरल": "general", "एडमिट": "admit", "एस्टीमेट": "estimate", "रुपये": "rupees",
    "प्लान": "plan", "ऑक्सीजन": "oxygen", "सैचुरेशन": "saturation", "ब्लड प्रेशर": "blood pressure",
    # Telugu
    "జ్వరం": "jwaram", "జ్వరము": "jwaram", "నొప్పి": "noppi", "కడుపు": "kadupu", "దగ్గు": "daggu",
    "వాంతులు": "vanthulu", "ఆయాసం": "aayasam", "షుగర్": "sugar", "రోజులు": "rojulu", "వేలు": "velu",
    "నుండి": "nundi", "నుంచి": "nundi", "రెండు": "rendu", "మూడు": "moodu", "నాలుగు": "naalugu", "ఐదు": "aidu",
    "एक": "ek", "दो": "do", "तीन": "teen", "चार": "char", "पांच": "paanch", "पाँच": "paanch", "से": "se",
    "డయాగ్నోసిస్": "diagnosis", "డెంగ్యూ": "dengue", "ప్లేట్లెట్స్": "platelets", "పాజిటివ్": "positive",
    "ఇన్సులిన్": "insulin", "న్యుమోనియా": "pneumonia", "అడ్మిట్": "admit", "జనరల్": "general",
    "లక్ష": "lakh", "లక్షలు": "lakh", "ఐసీయూ": "icu", "వార్డు": "ward", "ఛాతి": "chest", "ఛాతీ": "chest",
}

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "che": 6, "saat": 7,
    "aath": 8, "nau": 9, "das": 10,
    "okati": 1, "rendu": 2, "moodu": 3, "mudu": 3, "naalugu": 4, "nalugu": 4, "aidu": 5, "aaru": 6, "edu": 7,
    "enimidi": 8, "tommidi": 9, "padi": 10,
}


def normalise(text: str) -> str:
    t = (text or "").translate(DIGIT_MAP)
    for k, v in SCRIPT_WORDS.items():
        t = t.replace(k, f" {v} ")
    t = t.replace("₹", " rs ").replace("%", " percent ")
    t = re.sub(r"(\d),(\d{3})", r"\1\2", t)  # 42,000 -> 42000
    t = re.sub(r"(\d),(\d{2}),(\d{3})", r"\1\2\3", t)
    t = re.sub(r"\s+", " ", t)
    # spoken fillers and stutters ("uh", "matlab", "metformin metformin") carry no clinical content
    t = re.sub(r"(?i)\b(?:uh+|um+|umm+|hmm+|matlab|basically|you know|haan|accha|achha)\b[,]?\s*", "", t)
    t = re.sub(r"(?i)\b(\w+)([,]?\s+\1\b)+", r"\1", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


# Ward shorthand and Hindi/Telugu words -> plain words the rules below understand.
# Applied in parse() only (rounds splitting keeps the doctor's words as spoken).
SHORTHAND = [
    (r"\b(\d{1,3})\s*(?:y/?o|yrs?|years?)?\s*/?\s*m\b(?![a-z/])", r"\1 year old male "),
    (r"\b(\d{1,3})\s*(?:y/?o|yrs?|years?)?\s*/?\s*f\b(?![a-z/])", r"\1 year old female "),
    (r"\bm\s*/\s*(\d{1,3})\b", r"\1 year old male "), (r"\bf\s*/\s*(\d{1,3})\b", r"\1 year old female "),
    (r"\b(\d{1,3})\s*y/?o\b", r"\1 year old"),
    (r"\bk/?c/?o\b", " known case of "), (r"\bh/o\b", " history of "), (r"\bc/o\b", " complaints of "),
    (r"\bs/o\b", " suggestive of "), (r"\bo/e\b", " on examination "), (r"\bp/a\b", " per abdomen "),
    (r"\b(hdu|icu|iccu|ccu|ward|admit(?:ted)?)\s*[x×]\s*(\d+)\s*d(?:ays?)?\b", r"\1 \2 days "),   # stay shorthand "HDU x3d" (before the symptom-duration rule)
    (r"\bx\s*(\d+)\s*(?:d|days?)\b", r" since \1 days "), (r"\bx\s*(\d+)\s*(?:hrs?|hours?|h)\b", r" since \1 hours "),
    (r"\b(\d+)\s*d\b(?!\.?\w)", r"\1 days "), (r"\b(\d+)\s*hrs?\b", r"\1 hours "),
    (r"\bpod\s*-?\s*(\d+)\b", r" post operative day \1 "),
    (r"\b(?:rbs|grbs|cbg|fbs|ppbs)\b", " blood sugar "), (r"\bon ra\b", " on room air "),
    (r"\+\s*ve\b", " positive "), (r"(?<![a-z0-9])-\s*ve\b", " negative "), (r"\b(?:ketones?)\s*(\d)\s*\+", r" ketones positive "),
    (r"\btrop(?:onin)?\s*-?\s*[it]\b", " troponin "), (r"\bste\b", " st elevation "),
    (r"\bt2dm\b|\bt2 dm\b|\bdm2\b", " type 2 diabetes "), (r"\bdm\b", " diabetes "), (r"\bhtn\b", " hypertension "),
    (r"\b(?:imp|dx|prov dx|p/d)\s*[:-]", " impression: "), (r"\badv\s*[:-]?", " advised "),
    (r"\bvbg\b", " abg "), (r"\bsob\b", " breathlessness "), (r"\bloc\b", " loss of consciousness "),
    # Hindi / Hinglish
    (r"\b(\d{1,3})\s*(?:saal|sal|baras|varsh)\s*(?:ki|ka|ke)?\b", r"\1 years "),
    (r"\b(?:ladki|beti|aurat|mahila|aunty|auntie|amma ji|maaji|didi)\b", " female "),
    (r"\b(?:ladka|beta|aadmi|purush|uncle|bhaiya|chacha|dada)\b", " male "),
    (r"\b(\d+)\s*(?:dino|dinon|din)\s*(?:se|say)\b", r"\1 days se "), (r"\b(\d+)\s*(?:ghante|ghanta)\s*(?:se)\b", r"\1 hours se "),
    (r"\bbukhaa?r\b|\btaap\b", " fever "), (r"\bulti(?:yan|yaan|yaa)?\b", " vomiting "),
    (r"\bsaans (?:phoolna|phool rahi|phoolti|phool|lene mein taklif)\b", " breathlessness "),
    (r"\bpet (?:mein |me )?dard\b", " abdominal pain "), (r"\b(?:seene|chhati|chhaati|chaati) (?:mein |me )?dard\b", " chest pain "),
    (r"\bsir ?dard\b", " headache "), (r"\bkamzori\b", " weakness "), (r"\bbehosh\b", " unconscious "), (r"\bpeeliya\b", " jaundice "),
    (r"\bkhaa?nsi\b", " cough "), (r"\b(?:dast|patle dast)\b", " loose motions "),
    # Telugu-English
    (r"\b(\d{1,3})\s*(?:samvatsaralu|samvathsaralu|endlu|yendlu|ella)\b", r"\1 years "),
    (r"\b(?:ammayi|ammai|aavida|aamey|amma garu)\b", " female "), (r"\b(?:abbayi|abbai|aayana|peddayana|thatha)\b", " male "),
    (r"\b(\d+)\s*(?:rojulu|roju|rojula)\s*(?:nundi|nunchi)\b", r" since \1 days "), (r"\b(\d+)\s*(?:rojulu|roju)\b", r" \1 days "),
    (r"\b(\d+)\s*(?:gantalu|gantala)\s*(?:nundi|nunchi)\b", r" since \1 hours "),
    (r"\bj(?:wa|va)ram(?:u)?\b", " fever "), (r"\bvanthulu\b|\bvaanthulu\b", " vomiting "), (r"\bkadupu ?noppi\b", " abdominal pain "),
    (r"\baayasam\b|\bayasam\b", " breathlessness "), (r"\b(?:gunde|chaathi|chathi) ?noppi\b|\bchest noppi\b", " chest pain "),
    (r"\btala ?noppi\b", " headache "), (r"\bdaggu\b", " cough "), (r"\bvirechanalu\b|\bmotions\b", " loose motions "),
    (r"\bneerasam\b|\bnirasam\b", " weakness "), (r"\bkaamerlu\b|\bkamerlu\b", " jaundice "),
]
NEG_AFTER = r"^\s*(?:nahi|nahin|nai|nahi hai|ledu|levu|no|absent|denied|negative)\b"


def expand_shorthand(low: str) -> str:
    for rx, rep in SHORTHAND:
        low = re.sub(rx, rep, low)
    return re.sub(r"\s+", " ", low)


# --- Dictionaries ------------------------------------------------------------

# (keywords, diagnosis, ICD-10). Order matters: more specific first.
DIAGNOSES = [
    (["diabetic ketoacidosis", "dka", "ketoacidosis"], "Diabetic ketoacidosis (type 2 diabetes)", "E11.10"),
    (["dengue haemorrhagic", "dengue hemorrhagic"], "Dengue haemorrhagic fever", "A91"),
    (["dengue"], "Dengue fever", "A90"),
    (["anterior wall mi", "anterior wall stemi", "awmi"], "Acute anterior wall myocardial infarction (STEMI)", "I21.0"),
    (["inferior wall mi", "inferior wall stemi", "iwmi"], "Acute inferior wall myocardial infarction (STEMI)", "I21.1"),
    (["myocardial infarction", "heart attack", "stemi", "nstemi", " mi "], "Acute myocardial infarction", "I21.9"),
    (["appendicitis"], "Acute appendicitis", "K35.80"),
    (["severe pneumonia"], "Severe pneumonia", "J18.9"),
    (["pneumonia"], "Pneumonia, unspecified organism", "J18.9"),
    (["typhoid", "enteric fever"], "Typhoid fever", "A01.00"),
    (["malaria"], "Malaria, unspecified", "B54"),
    (["gastroenteritis", "loose motions", "dast"], "Gastroenteritis / infectious diarrhoea", "A09"),
    (["urinary tract infection", "uti"], "Urinary tract infection", "N39.0"),
    (["copd"], "COPD with acute exacerbation", "J44.1"),
    (["sepsis"], "Sepsis, unspecified organism", "A41.9"),
    (["stroke", "cva", "paralysis"], "Cerebral infarction (stroke)", "I63.9"),
    (["heart failure", "ccf"], "Heart failure", "I50.9"),
    (["acute cholecystitis", "cholecystitis"], "Acute cholecystitis", "K81.0"),
    (["gall stone", "gallstone", "cholelithiasis"], "Cholelithiasis", "K80.20"),
    (["fibroid", "leiomyoma", "menorrhagia"], "Leiomyoma of uterus", "D25.9"),
    (["acute febrile illness", "pyrexia of unknown origin", "puo", "viral fever"], "Acute febrile illness", "R50.9"),
    (["cataract"], "Senile cataract", "H25.9"),
    (["fracture neck of femur", "neck of femur fracture", "hip fracture"], "Fracture of neck of femur", "S72.00"),
]

# Hinglish / Telugu symptom phrases -> clinical term (used in history & justification)
SYMPTOMS = [
    (["sugar bahut high", "sugar bahut zyada", "sugar high", "high sugar"], "hyperglycaemia"),
    (["bukhar", "jwaram", "fever", "temperature high"], "fever"),
    (["seene mein dard", "chest pain", "chest noppi", "chest dard"], "chest pain"),
    (["pet dard", "pet mein dard", "kadupu noppi", "abdominal pain", "abdomen pain"], "abdominal pain"),
    (["ulti", "vanthulu", "vomiting"], "vomiting"),
    (["dast", "loose motions", "diarrhoea", "diarrhea"], "diarrhoea"),
    (["khansi", "daggu", "cough"], "cough"),
    (["saans phool", "saans phoolna", "aayasam", "breathlessness", "shortness of breath"], "breathlessness"),
    (["chakkar", "giddiness", "dizziness"], "giddiness"),
    (["body pain", "body ache", "badan dard"], "myalgia"),
    (["drowsy", "neend", "altered sensorium"], "drowsiness"),
    (["headache"], "headache"), (["weakness"], "weakness"), (["jaundice"], "jaundice"), (["unconscious", "loss of consciousness"], "altered sensorium"),
    (["sweating", "pasina"], "sweating"),
]

PROCEDURES = [
    (["laparoscopic appendectomy", "lap appendectomy"], "Laparoscopic appendectomy"),
    (["open appendectomy", "appendectomy", "appendicectomy"], "Appendectomy"),
    (["drug eluting stent", "des "], "PTCA with drug-eluting stent"),
    (["ptca", "angioplasty", "stenting", "stent"], "Coronary angiography + PTCA with stenting"),
    (["thrombolysis", "tenecteplase", "streptokinase"], "Systemic thrombolysis"),
    (["hysterectomy"], "Abdominal hysterectomy"),
    (["coronary angiography", "angiography", "cag"], "Coronary angiography"),
    (["lap chole", "laparoscopic cholecystectomy", "cholecystectomy"], "Laparoscopic cholecystectomy"),
    (["phaco", "cataract surgery", "iol"], "Phacoemulsification with IOL"),
    (["orif", "hemiarthroplasty", "hip replacement"], "Fracture fixation / arthroplasty"),
    (["insulin infusion", "insulin drip"], "IV insulin infusion + IV fluids (medical management)"),
    (["dialysis"], "Haemodialysis"),
    (["ventilator", "ventilation", "intubation"], "Mechanical ventilation"),
    (["oxygen support", "oxygen", "o2 support"], "Oxygen therapy"),
    (["iv antibiotics", "ceftriaxone", "piperacillin", "meropenem"], "IV antibiotics"),
    (["platelet transfusion"], "Platelet transfusion"),
    (["iv fluids", "fluids", "drip"], "IV fluids (medical management)"),
]

DRUGS = ["metformin", "insulin", "glargine", "ceftriaxone", "paracetamol", "pantoprazole", "ondansetron",
         "amlodipine", "atorvastatin", "clopidogrel", "aspirin", "heparin", "enoxaparin", "piperacillin",
         "meropenem", "azithromycin", "doxycycline", "artesunate", "telmisartan", "glimepiride", "furosemide",
         "salbutamol", "budesonide", "tazobactam", "ticagrelor"]

ICU_WORDS = ["icu", "intensive care", "ventilator", "intubat", "hdu", "high dependency", "ccu", "iccu"]

# --- Helpers -----------------------------------------------------------------


def _snip(text: str, m: re.Match | None, pad: int = 25) -> str:
    if not m:
        return ""
    s, e = max(0, m.start() - pad), min(len(text), m.end() + pad)
    while s > 0 and text[s - 1].isalnum():
        s -= 1
    while e < len(text) and text[e].isalnum():
        e += 1
    return text[s:e].strip(" ,.")


def _field(value: Any, confidence: str, source: str = "") -> dict:
    return {"value": value, "confidence": confidence, "source": source}


def _find_phrase(low: str, phrases: list[str]) -> str | None:
    for p in phrases:
        if p.strip() and p in f" {low} ":
            return p
    return None


def _num(s: str) -> float | None:
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def parse_amount(low: str) -> tuple[int | None, str]:
    pats = [
        r"(?:estimate[ds]?|estimated cost|cost|budget|kharcha|amount|package)\D{0,25}?(?:rs\.?|rupees|inr)?\s*([\d.]+)\s*(lakh|lac|lakhs|thousand|hazaar|velu|k)?",
        r"(?:rs\.?|rupees|inr)\s*([\d.]+)\s*(lakh|lac|lakhs|thousand|hazaar|velu|k)?",
        r"([\d.]+)\s*(lakh|lac|lakhs|thousand|hazaar|velu)\b",
        r"([\d.]+)\s*(?:rs|rupees)\b",
    ]
    for p in pats:
        m = re.search(p, low)
        if m:
            n = _num(m.group(1))
            if n is None:
                continue
            unit = (m.group(2) or "").lower() if m.lastindex and m.lastindex >= 2 else ""
            if unit in ("lakh", "lac", "lakhs"):
                n *= 100000
            elif unit in ("thousand", "hazaar", "velu", "k"):
                n *= 1000
            return int(round(n)), _snip(low, m)
    return None, ""


def parse_los(low: str) -> tuple[int | None, str]:
    low = re.sub(r"\b(hdu|icu|iccu|ccu|ward|admit(?:ted)?|obs(?:ervation)?)\s*[x×]\s*(\d+)\s*d(?:ays?)?\b", r"\1 \2 days", low)   # ward shorthand "HDU x3d"
    low = re.sub(r"\b(\d+|[a-z]+)\s+(?:more|extra|additional|aur|inka)\s+(days|day|din|rojulu)", r"\1 \2", low)
    total = re.search(r"(?:total(?: stay)?|overall)\D{0,10}(\d+|[a-z]+)\s*(?:days|day|din|rojulu|roju)", low)
    m = total or re.search(r"\b(\d+|[a-z]+)\s*(?:days|day|din|rojulu|roju)\b", low)
    # avoid "since 2 days" (history), prefer stays
    cands = list(re.finditer(r"\b(\d+|[a-z]+)\s*(?:days|day|din|rojulu|roju)\b", low))
    if not total:
        m = None
        for c in cands:
            before = low[max(0, c.start() - 12):c.start()]
            after = low[c.end():c.end() + 8]
            if any(w in before for w in ("since", "from", "for the last", "past")) or re.match(r"\s*(se|nundi|ago|back)\b", after):
                continue
            if re.search(r"\bfor\s*$", before) and _duration_is_history(low, c.start()):
                continue
            m = c
        if m is None:
            return None, ""
    tok = m.group(1)
    n = int(tok) if tok.isdigit() else NUMBER_WORDS.get(tok)
    if n is None:
        return None, ""
    return n, _snip(low, m)


def parse_vitals(low: str) -> tuple[dict, list[str]]:
    v: dict[str, Any] = {}
    src: list[str] = []
    m = re.search(r"\b(?:bp|blood pressure)\D{0,8}(\d{2,3})\s*(?:/|by|upon|over)\s*(\d{2,3})", low)
    if m:
        v["bp"] = f"{m.group(1)}/{m.group(2)}"; src.append(m.group(0).strip())
    m = re.search(r"\b(?:pulse|heart rate|hr|pr)\D{0,8}(\d{2,3})", low)
    if m:
        v["pulse"] = int(m.group(1)); src.append(m.group(0).strip())
    m = re.search(r"\b(?:spo2|sp o2|spo 2|sp02|s p o 2|s p o2|saturation|sats?|oxygen saturation|o2 sat)\D{0,8}(\d{2,3})", low)
    if m:
        v["spo2"] = int(m.group(1)); src.append(m.group(0).strip())
    m = re.search(r"\b(?:temperature|temp)\D{0,8}(\d{2,3}(?:\.\d)?)\s*(f|c|degree)?", low) or \
        re.search(r"\b(\d{2,3}(?:\.\d)?)\s*(f|degree f|fahrenheit)\b", low)
    if m:
        val = float(m.group(1))
        unit = "C" if val < 50 else "F"
        v["temp"] = f"{val:g} {unit}"; src.append(m.group(0).strip())
    m = re.search(r"\b(?:respiratory rate|rr|resp rate)\D{0,8}(\d{1,3})", low)
    if m:
        v["rr"] = int(m.group(1)); src.append(m.group(0).strip())
    return v, src


def _finding(m: re.Match) -> str:
    """Free-text imaging finding: stop at the next spoken section (works without punctuation)."""
    t = re.split(r"\b(?:hai|diagnosis|plan|bp|pulse|spo2|sat|ecg|troponin|echo|wbc|temperature|and the|next)\b", m.group(1))[0]
    return t.strip(" ,")


def parse_labs(low: str) -> tuple[dict, list[str]]:
    labs: dict[str, Any] = {}
    src: list[str] = []

    def grab(key, pattern, fmt=lambda m: m.group(1)):
        m = re.search(pattern, low)
        if m:
            labs[key] = fmt(m); src.append(m.group(0).strip())

    grab("blood_sugar", r"\b(?:grbs|g r b s|grb s|rbs|cbg|blood sugar|sugar|glucose)\D{0,12}(\d{2,4})", lambda m: f"{m.group(1)} mg/dL")
    grab("ketones", r"\bketones?\D{0,10}(positive|negative|present|absent|\+{1,3})")
    grab("platelets", r"\bplatelets?(?: count)?\D{0,8}([\d.]+)\s*(lakh|thousand|k)?",
         lambda m: _fmt_platelets(m.group(1), m.group(2)))
    grab("hb", r"\b(?:hb|haemoglobin|hemoglobin)\D{0,6}(\d{1,2}(?:\.\d)?)", lambda m: f"{m.group(1)} g/dL")
    grab("wbc", r"\b(?:wbc|tlc|total count)\D{0,8}(\d{3,6})", lambda m: f"{m.group(1)} /cumm")
    grab("creatinine", r"\bcreatinine\D{0,6}(\d{1,2}(?:\.\d{1,2})?)", lambda m: f"{m.group(1)} mg/dL")
    grab("crp", r"\bcrp\D{0,6}(\d{1,3})", lambda m: f"{m.group(1)} mg/L")
    grab("hba1c", r"\bhba1c\D{0,6}(\d{1,2}(?:\.\d)?)", lambda m: f"{m.group(1)} %")
    grab("ns1", r"\b(?:ns1|ns 1|dengue igm|igm)\D{0,6}(positive|negative|reactive|non reactive)")
    grab("troponin", r"\btroponin\D{0,8}(positive|negative|raised|elevated|normal|[\d.]+)")
    grab("ecg", r"\becg\D{0,12}((?:shows )?[a-z ]{0,30}?(?:st elevation|st depression|normal|lbbb|t inversion))")
    grab("usg", r"\b(?:usg|ultrasound)[a-z ]{0,15}?(?:shows|showing|showed|reveals|mein|me|lo|suggestive of|s/o)\s+([a-z][a-z ]{2,44})", _finding)
    grab("xray", r"\b(?:chest x ?ray|cxr|x ?ray)[a-z ]{0,8}?(?:shows|showing|showed|reveals|mein|me)\s+([a-z][a-z ]{2,54})", _finding)
    grab("widal", r"\bwidal\D{0,8}(positive|negative|[\d:/]+)")
    grab("malaria", r"\b(?:malaria test|mp|rdt)\D{0,8}(positive|negative)")
    grab("abg", r"\b(?:abg|arterial blood gas)\D{0,10}((?:ph\s*)?\d\.\d{1,2}(?:[a-z ,]{0,20}?(?:bicarb(?:onate)?|hco3)\D{0,6}\d{1,2})?)", lambda m: ("pH " + m.group(1)) if m.group(1)[0].isdigit() else m.group(1))
    if "abg" not in labs:
        grab("abg", r"\bph\s*(?:is|of|was)?\s*(\d\.\d{1,2})", lambda m: f"pH {m.group(1)}")
    grab("echo", r"\b(?:2d echo|echo)\D{0,12}((?:ef|ejection fraction)\D{0,4}\d{2}\s*(?:percent)?|[a-z ]{3,40}?(?:hypokinesia|akinesia|normal|dysfunction))")
    grab("cag", r"\b(?:cag|coronary angiography|angiography|angiogram)[a-z ]{0,15}?(?:shows|showing|showed|reveals|done|mein|me)\s+([a-z0-9][a-z0-9 %]{2,54})", _finding)
    grab("lft", r"\b(?:lft|bilirubin)\D{0,10}((?:normal|deranged|raised|[\d.]+))")
    grab("electrolytes", r"\b(?:electrolytes?|sodium|na)\D{0,8}((?:normal|low|high|deranged|\d{3}))")
    grab("hpe", r"\b(?:hpe|histopathology)\D{0,12}((?:awaited|pending|sent|confirms? [a-z ]{3,30}|shows [a-z ]{3,30}))")
    return labs, src


def _fmt_platelets(num: str, unit: str | None) -> str:
    n = _num(num) or 0
    if unit == "lakh":
        n *= 100000
    elif unit in ("thousand", "k"):
        n *= 1000
    return f"{int(n):,} /cumm"


def platelet_value(s: str | None) -> int | None:
    if not s:
        return None
    d = re.sub(r"[^\d]", "", s.split("/")[0])
    return int(d) if d else None


def parse_room(low: str) -> tuple[str | None, str]:
    order = [("general ward", "General ward"), ("semi private", "Semi-private room"), ("semi-private", "Semi-private room"),
             ("private room", "Private room"), ("single room", "Private room"), ("hdu", "HDU"),
             ("iccu", "ICU"), ("icu", "ICU"), ("ward", "General ward")]
    # explicit admission statement wins
    m = re.search(r"\b(?:admit|admitted|shift|keep|room)\b[a-z ]{0,12}?\b(?:in|to|into)\s+(?:the\s+)?(general ward|semi[- ]private(?: room)?|private room|icu|hdu|ward)", low)
    if m:
        word = m.group(1)
        for k, label in order:
            if k in word:
                return label, _snip(low, m, 5)
    for k, label in order:
        mm = re.search(r"\b" + re.escape(k) + r"\b", low)
        if mm:
            return label, _snip(low, mm, 10)
    return None, ""


def parse_justification(text: str, low: str) -> tuple[str | None, str]:
    sentences = re.split(r"(?<=[.!?])\s+", text)
    keys = ("because", "requires", "required", "needs", "need ", "kyunki", "zaroorat", "due to", "monitoring",
            "falling", "not responding", "cannot be managed", "avasaram")
    picked = [s.strip() for s in sentences if any(k in s.lower() for k in keys)]
    if picked:
        return " ".join(picked), "high"
    return None, "low"


_SYMPTOM_FOR = r"(?:pain|ache|fever|vomiting|cough|breathlessness|swelling|bleeding|loose motions|diarrhoea|diarrhea|weakness|headache|jaundice|burning|discharge|giddiness|complaints?)"
_STAY_WORDS = ("stay", "admit", "admission", "ward", "observation", "keep", "hdu", "icu", "plan", "los")


def _duration_is_history(low: str, start: int) -> bool:
    """True when "for N days" / "past N days" / "N days ago" describes symptoms, not the planned stay."""
    before = low[max(0, start - 70):start]
    last = re.split(r"[.;]", before)[-1]
    if any(w in last for w in _STAY_WORDS):
        return False
    return bool(re.search(_SYMPTOM_FOR, last))


def parse_history(low: str) -> tuple[str | None, str]:
    bits = []
    for m in re.finditer(r"\b(\d+|[a-z]+)\s*(days|day|din|rojulu|roju|hours|ghante|ghanta|weeks|hafte|months|mahine|mahina)\s+(se|nundi)\b", low):
        bits.append(f"since {m.group(1)} {m.group(2)}")
    for m in re.finditer(r"\bsince\s+(\d+|[a-z]+)\s*(days|day|hours|hrs|weeks|months|years|din)\b", low):
        bits.append(m.group(0))
    for m in re.finditer(r"\b(?:for|from|past|for the (?:last|past))\s+(\d+|[a-z]+)\s*(days|day|hours|hrs|weeks|months|years)\b", low):
        if _duration_is_history(low, m.start()):
            bits.append(f"since {m.group(1)} {m.group(2)}")
    for m in re.finditer(r"\b(\d+|[a-z]+)\s*(days|day|hours|hrs|weeks|months)\s+(?:ago|back)\b", low):
        bits.append(f"since {m.group(1)} {m.group(2)}")
    for m in re.finditer(r"\b(?:known (?:case of |diabetic|hypertensive)[a-z ]{0,25}|k/c/o [a-z ]{0,20}|diabetic(?! ketoacidosis)|hypertensive)(?:[a-z ]{0,20}?\d+ years)?", low):
        bits.append(m.group(0).strip())
    if not bits:
        return None, ""
    seen, out = set(), []
    for b in bits:
        if any(b != o and b in o for o in bits):
            continue
        if b not in seen:
            seen.add(b); out.append(b)
    return "; ".join(out), out[0]


def detect_drug_suggestions(low: str) -> tuple[list[str], list[dict]]:
    found, flags = [], []
    words = re.findall(r"[a-z]+", low)
    grams = [(w, w) for w in words]
    grams += [(a + b, f"{a} {b}") for a, b in zip(words, words[1:])]
    grams += [(a + b + c, f"{a} {b} {c}") for a, b, c in zip(words, words[1:], words[2:])]
    covered: set[str] = set()
    # exact single-word drugs first, then words split by ASR ("met formin"), then fuzzy ("metaformin")
    for joined, spoken in grams:
        if joined in DRUGS and joined not in found:
            found.append(joined)
            if " " in spoken:
                flags.append({"type": "suggestion", "field": "medications", "original": spoken,
                              "suggestion": joined.capitalize(), "message": f"Heard '{spoken}'. Did you mean {joined.capitalize()}?"})
                covered.update(spoken.split())
    for joined, spoken in grams:
        if len(joined) < 6 or joined in DRUGS or any(w in covered for w in spoken.split()):
            continue
        if any(joined in d for d in found):
            continue
        match = difflib.get_close_matches(joined, DRUGS, n=1, cutoff=0.82)
        if match and match[0] not in words:
            flags.append({"type": "suggestion", "field": "medications", "original": spoken,
                          "suggestion": match[0].capitalize(),
                          "message": f"Heard '{spoken}'. Did you mean {match[0].capitalize()}?"})
            covered.update(spoken.split())
            if match[0] not in found:
                found.append(match[0])
    uniq, seen = [], set()
    for f in flags:
        if f["suggestion"] not in seen:
            seen.add(f["suggestion"]); uniq.append(f)
    return [d.capitalize() for d in found], uniq


# --- Main entry points -------------------------------------------------------


def parse(text: str) -> dict:
    """Parse a full dictation into structured fields (no checks)."""
    from . import speech
    text, corrections = speech.clean(text)
    norm = normalise(text)
    low = f" {expand_shorthand(norm.lower())} "
    low = re.sub(r"\s+", " ", low)
    fields: dict[str, dict] = {}

    dx = None
    # 1) what the doctor explicitly calls the diagnosis wins ("diagnosis acute febrile illness")
    mexp = re.search(r"\b(?:diagnosis|diagnosed|impression|provisional|working diagnosis)(?: is| as| of)?[:, ]*([^.]{0,80})", low)
    if mexp:
        for kws, name, code in DIAGNOSES:
            k = _find_phrase(mexp.group(1), kws)
            if k:
                dx = (name, code, "high", _snip(low, mexp))
                break
    # 2) otherwise the first diagnosis mentioned that is not negated ("dengue negative", "no pneumonia")
    if not dx:
        for kws, name, code in DIAGNOSES:
            k = _find_phrase(low, kws)
            if not k:
                continue
            m = re.search(re.escape(k.strip()), low)
            after, before = low[m.end():m.end() + 22], low[max(0, m.start() - 12):m.start()]
            if re.search(r"negative|ruled out|not likely|unlikely", after) or re.search(r"\bno\b|rule out|r/o", before):
                continue
            dx = (name, code, "medium", _snip(low, m))
            break
    if not dx and re.search(r"\bAGE\b(?!\s*(?:is|of|:|-)?\s*\d)", norm):
        dx = ("Gastroenteritis / infectious diarrhoea", "A09", "medium", "AGE (acute gastroenteritis)")
    if not dx:
        # DKA said without the word: known diabetic / high sugar + ketones (+ acidosis or drowsiness)
        sug = re.search(r"\b(?:sugar|glucose|blood sugar)\D{0,14}(\d{3})", low)
        if sug and int(sug.group(1)) >= 250 and re.search(r"\bketones?\b(?!\s*(?:negative|absent|nahi|ledu))", low) \
                and re.search(r"diabet|\bph\s*\d|acidosis|drowsy|unconscious|behosh|bicarb", low):
            dx = ("Diabetic ketoacidosis (type 2 diabetes)", "E11.10", "medium", "inferred: sugar " + sug.group(1) + " with ketones")
    if dx:
        fields["diagnosis"] = _field(dx[0], dx[2], dx[3])
        fields["icd10"] = _field(dx[1], "medium", "mapped from diagnosis")
    else:
        fields["diagnosis"] = _field(None, "low")
        fields["icd10"] = _field(None, "low")

    def _said(kws):  # heard and not negated ("ulti nahi", "vanthulu levu", "no vomiting")
        for k in kws:
            for m in re.finditer(re.escape(k.strip()), low):
                if not re.search(NEG_AFTER, low[m.end():m.end() + 12]) and not re.search(r"\b(?:no|denies|without)\s*$", low[max(0, m.start() - 9):m.start()]):
                    return True
        return False
    symptoms = [term for kws, term in SYMPTOMS if _said(kws)]

    vitals, vsrc = parse_vitals(low)
    fields["vitals"] = _field(vitals or None, "high" if len(vitals) >= 3 else ("medium" if vitals else "low"), "; ".join(vsrc))

    labs, lsrc = parse_labs(low)
    fields["labs"] = _field(labs or None, "high" if labs else "low", "; ".join(lsrc))

    proc = []
    for kws, name in PROCEDURES:
        if _find_phrase(low, kws) and name not in proc:
            proc.append(name)
    # drop generic duplicates when a specific one exists
    if "Laparoscopic appendectomy" in proc and "Appendectomy" in proc:
        proc.remove("Appendectomy")
    if any(x.startswith("IV insulin") for x in proc) and "IV fluids (medical management)" in proc:
        proc.remove("IV fluids (medical management)")
    if "Coronary angiography + PTCA with stenting" in proc and "Coronary angiography" in proc:
        proc.remove("Coronary angiography")
    fields["procedure"] = _field("; ".join(proc) if proc else None, "high" if proc else "low")

    room, rsrc = parse_room(low)
    fields["room_type"] = _field(room, "high" if room else "low", rsrc)

    los, lsrc2 = parse_los(low)
    fields["los_days"] = _field(los, "high" if los else "low", lsrc2)

    amt, asrc = parse_amount(low)
    fields["estimated_cost"] = _field(amt, "high" if amt else "low", asrc)

    just, jconf = parse_justification(norm, low)
    if not just and dx:
        reasons = ", ".join(symptoms) if symptoms else "clinical findings"
        just = f"Admission required for {dx[0].lower()} with {reasons}; needs inpatient monitoring and treatment."
        jconf = "medium"
    fields["justification"] = _field(just, jconf if just else "low", "auto-drafted from findings" if jconf == "medium" else "")

    hist, hsrc = parse_history(low)
    if symptoms:
        hist = (f"Presenting: {', '.join(symptoms)}" + (f"; {hist}" if hist else ""))
    fields["history"] = _field(hist, "high" if hsrc else ("medium" if hist else "low"), hsrc or "symptoms heard, no duration")

    m_age = re.search(r"\b(\d{1,3})\s*(?:year|yr|yrs|years|saal|sal|ella)s?(?:[- ]old)?\b", low) \
        or re.search(r"\b(?:age|aged)\s*(?:is|of|:)?\s*(\d{1,3})\b", low) \
        or re.search(r"\b(?:is|patient|he is|she is)\s+(\d{1,3})\s*[,.]?\s*(?=male|female|man|woman|boy|girl|years?)", low) \
        or re.search(r"(?<!bed )(?<!pulse )(?<!bp )(?<!spo2 )(?<!sugar )\b(\d{1,2}|1[01]\d)\s*,?\s*(?=male\b|female\b)", low)
    fields["age"] = _field(int(m_age.group(1)) if m_age else None, "high" if m_age else "low", _snip(low, m_age, 5) if m_age else "")
    m_sex = re.search(r"\b(female|woman|lady|mahila|male|man|gentleman|boy|girl)\b", low)
    sex = None
    if m_sex:
        sex = "F" if m_sex.group(1) in ("female", "woman", "lady", "mahila", "girl") else "M"
    fields["sex"] = _field(sex, "high" if sex else "low", m_sex.group(0) if m_sex else "")

    meds, med_flags = detect_drug_suggestions(low)
    fields["medications"] = _field(meds or None, "medium" if med_flags else ("high" if meds else "low"))

    return {"fields": fields, "flags": med_flags, "symptoms": symptoms, "normalised": norm, "corrections": corrections}


def merge(base: dict, patch: dict) -> dict:
    """Overlay non-empty fields from patch onto base (used for item-only dictation)."""
    out = {k: dict(v) for k, v in base.items()}
    for k, v in patch.items():
        if v.get("value") in (None, "", [], {}):
            continue
        if isinstance(v["value"], dict) and isinstance(out.get(k, {}).get("value"), dict):
            merged = dict(out[k]["value"]); merged.update(v["value"])
            conf = "high" if (k != "vitals" or len(merged) >= 3) else "medium"
            out[k] = {"value": merged, "confidence": conf, "source": v.get("source", "")}
        elif k in ("justification", "history") and out.get(k, {}).get("value") and out[k].get("confidence") != "medium":
            out[k] = {"value": f"{out[k]['value']} {v['value']}", "confidence": "high", "source": v.get("source", "")}
        else:
            out[k] = dict(v)
    return out
