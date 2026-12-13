"""Nurse charting: bedside vitals (TPR, BP, SpO2, sugar) and medication administration, dictated for one bed or a whole sweep.

English, Hinglish and Telugu-English ("bukhar 101", "nadi 88", "inj ceftriaxone 1 g iv ichanu"). Rules first (speech.clean handles number words,
"no wait" corrections and typos); the AI only assists when the rules find nothing at all. Nothing is saved until the nurse confirms.

ALERTS ARE NOT ADVICE: an abnormal value gets a visible flag for the doctor and nothing else (demo thresholds below, shown to the user).
"""
from __future__ import annotations

import datetime as dt
import logging
import re

from . import db, llm, speech

log = logging.getLogger("claimvoice")

BED_STAGES = ("registered", "eligible", "preauth_ready", "preauth_submitted", "preauth_query", "in_treatment")
VITALS_EVERY_S = 4 * 3600     # default: TPR / BP / SpO2 charted every 4 hours
MEDS_EVERY_S = 8 * 3600       # default: a medicine round at least every 8 hours
MIN_TPR_ENTRIES = 2           # default for the claim document "TPR chart"

# value ranges that can exist; anything outside is a typo or a mishearing and is dropped with a warning (never saved)
RANGES = {"temp_f": (90, 110), "temp_c": (32, 43), "pulse": (20, 250), "resp": (4, 60), "sys": (50, 260), "dia": (20, 160), "spo2": (50, 100), "sugar": (20, 800)}
# demo alert thresholds (alert only; a hospital would set its own early-warning protocol)
THRESHOLDS_TEXT = ("Temperature ≥ 100.4 °F (38 °C) or ≤ 96.8 °F (36 °C) · pulse > 100 or < 50 · breathing > 24 or < 10 · "
                   "BP systolic ≥ 160 or diastolic ≥ 100, or systolic < 90 or diastolic < 50 · SpO2 < 92 % · sugar > 250 or < 70. "
                   "Critical: SpO2 < 88, systolic < 80 or > 200, pulse > 130 or < 40, temperature ≥ 103 °F, sugar > 400 or < 54, breathing > 30.")

DRUG_ALIASES = {"pcm": "Paracetamol", "dolo": "Paracetamol", "crocin": "Paracetamol", "pan": "Pantoprazole", "pantop": "Pantoprazole", "pan 40": "Pantoprazole",
                "ondem": "Ondansetron", "emeset": "Ondansetron", "augmentin": "Amoxicillin-clavulanate", "lasix": "Furosemide", "clexane": "Enoxaparin",
                "ns": "Normal saline", "rl": "Ringer lactate", "dns": "DNS", "actrapid": "Insulin (Actrapid)", "mixtard": "Insulin (Mixtard)",
                "taxim": "Cefotaxime", "monocef": "Ceftriaxone", "zofer": "Ondansetron", "dexa": "Dexamethasone", "hydrocort": "Hydrocortisone", "kcl": "Potassium chloride",
                "pip taz": "Piperacillin-tazobactam", "piptaz": "Piperacillin-tazobactam", "gtn": "GTN", "duolin": "Duolin (neb)", "levolin": "Levolin (neb)"}
LEXICON = ("paracetamol|pcm|dolo|crocin|pantoprazole|pantop|pan|ondansetron|ondem|emeset|zofer|ceftriaxone|monocef|cefotaxime|taxim|cefixime|cefuroxime|amoxicillin|augmentin|"
           "metronidazole|azithromycin|doxycycline|ciprofloxacin|levofloxacin|meropenem|piperacillin|piptaz|pip taz|vancomycin|insulin|actrapid|mixtard|metformin|amlodipine|"
           "enoxaparin|clexane|heparin|furosemide|lasix|salbutamol|ipratropium|duolin|levolin|budesonide|hydrocortisone|hydrocort|dexamethasone|dexa|atorvastatin|aspirin|clopidogrel|"
           "ticagrelor|tramadol|diclofenac|ranitidine|labetalol|noradrenaline|norepinephrine|nitroglycerin|gtn|atropine|adrenaline|midazolam|phenytoin|levetiracetam|"
           "thiamine|folic acid|potassium chloride|kcl|mannitol|ors|zinc|oxytocin|normal saline|ringer lactate|ns|rl|dns|dextrose|d5|d10|platelets|prbc|albumin")
PREFIX = r"(?:inj(?:ection)?|tab(?:let)?|cap(?:sule)?|syp|syrup|neb(?:uli[sz]ation)?|drip|infusion|susp(?:ension)?|ointment|drops?)"
NOT_DRUG = {"given", "done", "at", "iv", "im", "sc", "po", "stat", "now", "and", "then", "the", "was", "is", "one", "two", "for", "to", "of", "in", "on", "a", "dose", "course", "next", "bed", "patient"}
GIVEN = r"(?:given|gave|give|administered|admin|done|diya|de diya|dia|ichanu|ichaanu|icchanu|isaanu|ichamu|vesanu|started|running|completed|finished|dosed)"
HELD = r"(?:held|hold|withheld|not given|skipped|omitted|nahi diya|nahin diya|nai diya|ivvaledu|ivvaledhu|ivvalede|vomited out|not taken)"
REFUSED = r"(?:refused|refuses|declined|patient refused|nahi liya|teesukoledu|teeskoledu)"
OBS = (r"drowsy|sleepy|restless|vomit\w*|nausea\w*|loose motion\w*|diarrh\w*|pain\w*|comfortable|sleeping|slept|took (?:diet|food|feeds?|orally)|taking (?:diet|oral|feeds?)|\bate\b|eating|"
       r"bleed\w*|swelling|bedsore|pressure sore|catheter|urine output|\buop\b|passed urine|passed stool|stool|dressing|wound|afebrile|febrile|cough\w*|breathless\w*|giddiness|dizz\w*|"
       r"seizure\w*|fall\b|fell\b|fainted|ambulat\w*|walked|mobili[sz]\w*|sat up|cannula|iv site|phlebitis|rash|itching|palpitation\w*|chest pain|conscious|oriented|agitated|"
       r"neend|dard|ulti|motions?|khana|khaya|nidra|noppi|vanthi|tinnadu|tinnaru|tinnaru|baagunna\w*|bagunna\w*|manchiga unna\w*|baaga unna\w*|bhojanam|bhojanamu|annam")
NUM = r"(\d{2,3}(?:\.\d)?)(?!\s*(?:days?|din|dino|rojulu|roju|hours?|hrs?|weeks?|years?|yrs?|months?))"
LAB = r"\s*(?:is|of|was|:|-|=)?\s*"

R_TEMP = re.compile(r"\b(?:temp(?:erature)?|fever|bukhar|jwaram|jvaram)\b" + LAB + NUM + r"\s*(?:°|degrees?|deg)?\s*(f|c|fahrenheit|celsius|centigrade)?\b", re.I)
R_TEMP2 = re.compile(r"\b(\d{2,3}(?:\.\d)?)\s*(?:°|degrees?|deg)?\s*(fahrenheit|celsius|centigrade|f\b|°c)", re.I)
R_TPR = re.compile(r"\btpr\b\W{0,3}(\d{2,3}(?:\.\d)?)\W+(\d{2,3})\W+(\d{1,2})\b", re.I)
R_PULSE = re.compile(r"\b(?:pulse(?: rate)?|pr|hr|heart rate|nadi|naadi|nabz|dhadkan)\b" + LAB + r"(\d{2,3})\b(?!\s*/)", re.I)
R_RESP = re.compile(r"\b(?:resp(?:iratory|iration)?(?:\s*rate)?|rr|breathing|saans)\b" + LAB + r"(\d{1,2})\b(?!\s*/)", re.I)
R_BP = re.compile(r"(?:\b(?:bp|b\.p\.?|blood pressure)\b" + LAB + r")?\b(\d{2,3})\s*(?:/|by|over)\s*(\d{2,3})\b", re.I)
R_SPO2 = re.compile(r"\b(?:spo2|spo 2|sp o2|sat|sats|saturation|o2 sat|oxygen saturation|saturating)\b" + LAB + r"(\d{2,3})\s*(?:%|percent|per cent)?", re.I)
R_SPO2B = re.compile(r"\b(\d{2,3})\s*(?:%|percent|per cent)\s*(?:on|in)\s*(?:room air|ra|oxygen|o2|\d)", re.I)
R_SUGAR = re.compile(r"\b(?:sugar|grbs|rbs|glucose|blood sugar|fbs|ppbs|hgt|dextro)\b" + LAB + r"(\d{2,3})\b", re.I)
R_O2 = re.compile(r"\b(room air|\bRA\b)|(?:on|at)\s+(?:oxygen\s+)?(?:at\s+)?(\d{1,2}(?:\.\d)?)\s*(?:l|lit(?:er|re)?s?|lpm|l/min)\b|(\d{1,2}(?:\.\d)?)\s*(?:lit(?:er|re)?s?|lpm|l/min)\s*(?:of\s*)?(?:o2|oxygen)", re.I)
R_DOSE = re.compile(r"(\d+(?:\.\d+)?)\s*(mg|mcg|gm|grams?|g|ml|iu|units?|u|l|litres?|liters?|mmol|meq)\b", re.I)
R_ROUTE = re.compile(r"\b(iv|im|sc|sq|po|oral|orally|sl|inh|neb|nebulised|nebulized|topical|per rectal|pr)\b", re.I)
R_TIME = re.compile(r"\b(?:at|@)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje)\b|\b(?:at|@)\s*(\d{1,2}):(\d{2})\b", re.I)
R_DRUG_PREFIX = re.compile(r"\b" + PREFIX + r"\.?\s+([a-z][a-z\-]{2,}(?:[ \-](?:clav\w*|tazobactam|sulbactam|plus|actrapid|forte))?)", re.I)
R_DRUG_LEX = re.compile(r"\b(" + LEXICON + r")\b", re.I)


def _f(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def temp_f(v: float | None, unit: str | None) -> float | None:
    if v is None:
        return None
    return v * 9 / 5 + 32 if (unit or "").upper().startswith("C") else v


def _fmt(x: float | int | None) -> str:
    return "" if x is None else (str(int(x)) if float(x).is_integer() else str(x))


def flags_for(v: dict) -> list[dict]:
    """Abnormal-value flags for the doctor (alert only). level: alert | critical."""
    out: list[dict] = []

    def add(vital, text, level="alert"):
        out.append({"vital": vital, "level": level, "text": text})
    tf = temp_f(_f(v.get("temp")), v.get("temp_unit"))
    if tf is not None:
        t = f"{_fmt(v['temp'])} °{(v.get('temp_unit') or 'F')[:1].upper()}"
        if tf >= 103:
            add("temp", f"Temperature {t} is very high", "critical")
        elif tf >= 100.4:
            add("temp", f"Temperature {t} is high")
        elif tf <= 96.8:
            add("temp", f"Temperature {t} is low")
    p = _f(v.get("pulse"))
    if p is not None:
        if p > 130 or p < 40:
            add("pulse", f"Pulse {_fmt(p)} is {'very high' if p > 130 else 'very low'}", "critical")
        elif p > 100 or p < 50:
            add("pulse", f"Pulse {_fmt(p)} is {'high' if p > 100 else 'low'}")
    r = _f(v.get("resp"))
    if r is not None:
        if r > 30:
            add("resp", f"Breathing rate {_fmt(r)} is very high", "critical")
        elif r > 24 or r < 10:
            add("resp", f"Breathing rate {_fmt(r)} is {'high' if r > 24 else 'low'}")
    if v.get("bp"):
        try:
            s, d = (int(x) for x in str(v["bp"]).split("/"))
        except ValueError:
            s = d = None
        if s is not None:
            if s < 80 or s > 200:
                add("bp", f"BP {s}/{d} is {'very low' if s < 80 else 'very high'}", "critical")
            elif s >= 160 or d >= 100:
                add("bp", f"BP {s}/{d} is high")
            elif s < 90 or d < 50:
                add("bp", f"BP {s}/{d} is low")
    o = _f(v.get("spo2"))
    if o is not None:
        if o < 88:
            add("spo2", f"SpO2 {_fmt(o)}% is very low", "critical")
        elif o < 92:
            add("spo2", f"SpO2 {_fmt(o)}% is low")
    g = _f(v.get("sugar"))
    if g is not None:
        if g > 400 or g < 54:
            add("sugar", f"Sugar {_fmt(g)} is {'very high' if g > 400 else 'very low'}", "critical")
        elif g > 250 or g < 70:
            add("sugar", f"Sugar {_fmt(g)} is {'high' if g > 250 else 'low'}")
    return out


def clean_vitals(v: dict | None) -> tuple[dict, list[str]]:
    """Keep only believable values (also used to validate what the browser sends back); returns (vitals, warnings)."""
    out: dict = {}
    warn: list[str] = []
    v = v or {}

    def rng(key, label, val, lo, hi, cast=float):
        x = _f(val)
        if x is None:
            return
        if lo <= x <= hi:
            out[key] = cast(x) if cast is int else x
            if cast is int:
                out[key] = int(round(x))
        else:
            warn.append(f"{label} {_fmt(x)} isn't a believable value, so it was left out. Say it again or type it.")
    if v.get("temp") not in (None, ""):
        x = _f(v["temp"])
        unit = str(v.get("temp_unit") or "").upper()[:1] or ("C" if x is not None and x <= 45 else "F")
        lo, hi = RANGES["temp_c" if unit == "C" else "temp_f"]
        if x is not None and lo <= x <= hi:
            out["temp"], out["temp_unit"] = x, unit
        else:
            warn.append(f"Temperature {_fmt(x) or v['temp']} isn't a body temperature, so it was left out. Say it again or type it.")
    rng("pulse", "Pulse", v.get("pulse"), *RANGES["pulse"], cast=int)
    rng("resp", "Breathing rate", v.get("resp"), *RANGES["resp"], cast=int)
    rng("spo2", "SpO2", v.get("spo2"), *RANGES["spo2"], cast=int)
    rng("sugar", "Sugar", v.get("sugar"), *RANGES["sugar"], cast=int)
    if v.get("bp") not in (None, ""):
        m = re.fullmatch(r"\s*(\d{2,3})\s*/\s*(\d{2,3})\s*", str(v["bp"]))
        if m and RANGES["sys"][0] <= int(m.group(1)) <= RANGES["sys"][1] and RANGES["dia"][0] <= int(m.group(2)) <= RANGES["dia"][1] and int(m.group(2)) < int(m.group(1)):
            out["bp"] = f"{int(m.group(1))}/{int(m.group(2))}"
        else:
            warn.append(f"BP {str(v['bp'])[:12]} isn't a believable blood pressure, so it was left out. Say it again or type it.")
    if v.get("o2"):
        out["o2"] = str(v["o2"])[:20]
    return out, warn


def _time_from(text: str) -> str | None:
    m = R_TIME.search(text)
    if not m:
        return None
    if m.group(3):
        h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3).lower()
        if ap == "pm" and h < 12:
            h += 12
        if ap == "am" and h == 12:
            h = 0
    else:
        h, mi = int(m.group(4)), int(m.group(5))
    if not (0 <= h < 24 and 0 <= mi < 60):
        return None
    now = db.now().astimezone(db.IST)
    t = now.replace(hour=h, minute=mi, second=0, microsecond=0)
    if t > now + dt.timedelta(minutes=30):
        t -= dt.timedelta(days=1)
    return db.iso(t)


def _drug_name(raw: str) -> str:
    k = re.sub(r"\s+", " ", raw.strip().lower())
    if k in DRUG_ALIASES:
        return DRUG_ALIASES[k]
    return " ".join(w.capitalize() if len(w) > 3 else w.upper() if w in ("ors", "kcl") else w.capitalize() for w in k.split())


def parse_meds(text: str) -> list[dict]:
    cands: list[tuple[int, int, str]] = []
    for m in R_DRUG_PREFIX.finditer(text):
        name = m.group(1).strip()
        if name.lower() in NOT_DRUG or name.lower().split()[0] in NOT_DRUG:
            continue
        cands.append((m.start(), m.end(), name))
    for m in R_DRUG_LEX.finditer(text):
        if any(s <= m.start() < e for s, e, _ in cands):
            continue
        cands.append((m.start(), m.end(), m.group(1)))
    cands.sort()
    meds = []
    for i, (s, e, name) in enumerate(cands):
        end = cands[i + 1][0] if i + 1 < len(cands) else len(text)
        span = text[e:end]
        # the verb often comes before the next drug starts ("... iv given, inj pan 40 ...") so stop at a comma that ends a status
        d = R_DOSE.search(span)
        r = R_ROUTE.search(text[s:end])
        status = "given"
        pre = re.split(r"[.;,]", text[max(0, s - 30):s])[-1]   # "patient refused tab X": the verb can come before the drug, in the same clause
        if re.search(r"\b" + REFUSED + r"\b", span, re.I) or re.search(r"\b" + REFUSED + r"\b", pre, re.I):
            status = "refused"
        elif re.search(r"\b" + HELD + r"\b", span, re.I) or re.search(r"\b" + HELD + r"\b", pre, re.I):
            status = "held"
        med = {"drug": _drug_name(name), "dose": f"{d.group(1)} {d.group(2).lower()}" if d else "", "route": (r.group(1).upper() if r else ""), "status": status}
        t = _time_from(span)
        if t:
            med["at"] = t
        meds.append(med)
    return meds


def _last(rx, t):
    ms = list(rx.finditer(t))
    return ms[-1] if ms else None


def parse_segment(text: str) -> dict:
    """Rules parse of one patient's dictation → {vitals, meds, notes, warnings}. Text should already be speech-cleaned."""
    t = text
    v: dict = {}
    m = R_TPR.search(t)
    if m:
        v.update(temp=m.group(1), pulse=m.group(2), resp=m.group(3))
    m = _last(R_TEMP, t) or _last(R_TEMP2, t)
    if m and "temp" not in v:
        v["temp"] = m.group(1)
        unit = (m.group(2) or "")[:1].upper()
        if unit:
            v["temp_unit"] = unit
    for key, rx in (("pulse", R_PULSE), ("resp", R_RESP), ("sugar", R_SUGAR)):
        m = _last(rx, t)   # the last reading said wins (a repeat is a correction)
        if m and key not in v:
            v[key] = m.group(1)
    m = _last(R_SPO2, t) or _last(R_SPO2B, t)
    if m:
        v["spo2"] = m.group(1)
    for m in reversed(list(R_BP.finditer(t))):
        if RANGES["sys"][0] <= int(m.group(1)) <= RANGES["sys"][1] or "bp" in m.group(0).lower() or "pressure" in m.group(0).lower():
            v["bp"] = f"{m.group(1)}/{m.group(2)}"
            break
    if "bp" not in v:   # "BP 110 70" (no slash heard)
        m = re.search(r"\b(?:bp|b\.p\.?|blood pressure)\b[\s:=-]*(?:is\s*)?(\d{2,3})\s+(\d{2,3})\b", t, re.I)
        if m:
            v["bp"] = f"{m.group(1)}/{m.group(2)}"
    m = R_O2.search(t)
    if m:
        v["o2"] = "Room air" if m.group(1) else f"{m.group(2) or m.group(3)} L/min"
    vit, warnings = clean_vitals(v)
    meds = parse_meds(t)
    notes: list[str] = []
    nm = re.search(r"\b(?:nursing note|note|remarks?)\b\s*[:,-]\s*(.+)$", t, re.I)
    if nm and len(nm.group(1).strip()) > 3:
        notes.append(nm.group(1).strip(" .,;"))
    else:
        for clause in re.split(r"(?<=[.;])\s+|,\s+(?=[a-z])|\band\b|\baur\b|\bmariyu\b", t):
            c = clause.strip(" .,;")
            if len(c) > 3 and re.search(OBS, c, re.I) and not (R_BP.search(c) or R_PULSE.search(c) or R_SPO2.search(c) or R_TEMP.search(c) or R_SUGAR.search(c)) \
                    and not R_DRUG_PREFIX.search(c) and not R_DRUG_LEX.search(c):
                notes.append(c[0].upper() + c[1:])
    return {"vitals": vit, "meds": meds, "notes": notes[:6], "warnings": warnings, "flags": flags_for(vit)}


AI_SYSTEM = """You extract nursing chart entries from ONE patient's dictated sentence (English, Hinglish or Telugu-English, from speech-to-text).
Return JSON only: {"vitals": {"temp": number|null, "temp_unit": "F"|"C"|null, "pulse": int|null, "resp": int|null, "bp": "sys/dia"|null, "spo2": int|null, "sugar": int|null},
"meds": [{"drug": str, "dose": str, "route": str, "status": "given"|"held"|"refused"}], "notes": [str]}.
Only include a value if its digits appear in the sentence. Never invent, never give clinical advice."""


def ai_assist(text: str) -> dict | None:
    """Only when the rules found nothing in a sentence that looks like a chart entry; every number must literally appear in the text."""
    if not llm.available() or not (8 <= len(text) <= 1500):
        return None
    try:
        a = llm.chat_json(AI_SYSTEM, text, max_tokens=400)
    except Exception as e:  # noqa: BLE001  rules answer stands
        log.warning("AI nursing assist failed: %s", e)
        return None
    digits = set(re.findall(r"\d+(?:\.\d+)?", text))
    v = {k: x for k, x in (a.get("vitals") or {}).items() if x not in (None, "") and (k in ("temp_unit",) or any(d in str(x) for d in digits) or any(d in str(x).replace("/", " ").split() for d in digits))}
    vit, warn = clean_vitals(v)
    meds = [{"drug": str(m.get("drug", ""))[:60], "dose": str(m.get("dose", ""))[:30], "route": str(m.get("route", ""))[:12].upper(),
             "status": m.get("status") if m.get("status") in ("given", "held", "refused") else "given"}
            for m in (a.get("meds") or [])[:8] if isinstance(m, dict) and str(m.get("drug", "")).strip() and str(m["drug"]).lower() in text.lower()]
    notes = [str(n)[:300] for n in (a.get("notes") or [])[:4] if str(n).strip()]
    if not (vit or meds or notes):
        return None
    return {"vitals": vit, "meds": meds, "notes": notes, "warnings": warn, "flags": flags_for(vit), "engine": "ai"}


def parse_text(text: str, names: list[str] | None = None) -> dict:
    """One patient's dictation (used when the nurse is already on that patient's page)."""
    clean, corrections = speech.clean(text or "", names or [])
    r = parse_segment(clean)
    engine = "rules"
    if not (r["vitals"] or r["meds"] or r["notes"]):
        a = ai_assist(clean)
        if a:
            r, engine = a, "ai"
    r["engine"] = engine
    r["corrections"] = corrections
    r["text"] = clean
    return r


def sweep(text: str, cases: list[dict], only: str | None = None) -> list[dict]:
    """One dictation for several beds, split per patient like rounds (names and bed numbers; never guessed). `only` = the patient's page."""
    from . import rounds
    if only:
        c = next((c for c in cases if c["id"] == only), None)
        r = parse_text(text, sorted({t for x in cases for t in re.findall(r"[A-Za-z]+", x["patient"]["name"]) if len(t) > 2}))
        return [{**r, "case_id": only, "patient": c["patient"]["name"] if c else None, "bed": c["patient"].get("bed") if c else None, "confidence": "high",
                 "why": "You are on this patient's page"}]
    segs = rounds.split(text, cases, use_ai=False)
    out = []
    for s in segs:
        r = parse_segment(s["text"])
        engine = "rules"
        if not (r["vitals"] or r["meds"] or r["notes"]):
            a = ai_assist(s["text"])
            if a:
                r, engine = a, "ai"
        if not (r["vitals"] or r["meds"] or r["notes"] or r["warnings"]):
            continue   # a name or a stray sentence with nothing to chart is not a part
        out.append({**r, "engine": engine, "text": s["text"], "case_id": s["case_id"], "patient": s["patient"], "bed": s["bed"], "confidence": s["confidence"], "why": s["why"],
                    "corrections": s.get("corrections", [])})
    return out


# ---------------------------------------------------------------------------
# The chart on the case
# ---------------------------------------------------------------------------

def chart(case: dict) -> dict:
    n = case.setdefault("nursing", {"vitals": [], "meds": [], "notes": [], "alerts": []})
    for k in ("vitals", "meds", "notes", "alerts"):
        n.setdefault(k, [])
    return n


def _next_id(items: list[dict], p: str) -> str:
    return f"{p}{len(items) + 1}"


def apply(case: dict, entry: dict, user: str, role: str = "nurse") -> dict:
    """Store one confirmed entry (vitals / meds / notes) on the case. Returns what was added, plus any new alert."""
    n = chart(case)
    now = db.iso()
    added = {"vitals": 0, "meds": 0, "notes": 0, "alerts": []}
    vit, _ = clean_vitals(entry.get("vitals"))
    if vit:
        flags = flags_for(vit)
        e = {"id": _next_id(n["vitals"], "V"), "at": entry.get("at") or now, "by": user, "role": role, **vit, "flags": flags, "raw": str(entry.get("raw") or "")[:600]}
        n["vitals"].append(e)
        added["vitals"] = 1
        if flags:
            a = {"id": _next_id(n["alerts"], "A"), "at": now, "by": user, "entry": e["id"], "level": "critical" if any(f["level"] == "critical" for f in flags) else "alert",
                 "text": "; ".join(f["text"] for f in flags), "ack": None}
            n["alerts"].append(a)
            added["alerts"].append(a)
    for m in (entry.get("meds") or [])[:20]:
        drug = str(m.get("drug") or "").strip()[:80]
        if not drug:
            continue
        status = m.get("status") if m.get("status") in ("given", "held", "refused") else "given"
        n["meds"].append({"id": _next_id(n["meds"], "M"), "at": m.get("at") or now, "by": user, "role": role, "drug": drug, "dose": str(m.get("dose") or "")[:40],
                          "route": str(m.get("route") or "")[:12].upper(), "status": status})
        added["meds"] += 1
    for t in (entry.get("notes") or [])[:10]:
        t = str(t).strip()[:600]
        if t:
            n["notes"].append({"id": _next_id(n["notes"], "N"), "at": now, "by": user, "role": role, "text": t})
            added["notes"] += 1
    return added


def acknowledge(case: dict, user: str, alert_id: str | None = None) -> int:
    k = 0
    for a in chart(case)["alerts"]:
        if not a.get("ack") and (alert_id is None or a["id"] == alert_id):
            a["ack"] = {"by": user, "at": db.iso()}
            k += 1
    return k


def open_alerts(case: dict) -> list[dict]:
    return [a for a in (case.get("nursing") or {}).get("alerts", []) if not a.get("ack")]


def last(case: dict, kind: str) -> dict | None:
    items = (case.get("nursing") or {}).get(kind, [])
    return max(items, key=lambda x: x.get("at") or "") if items else None


def counts(case: dict) -> dict:
    n = case.get("nursing") or {}
    return {"vitals": len(n.get("vitals", [])), "meds": len(n.get("meds", [])), "notes": len(n.get("notes", []))}


def charts_missing(case: dict) -> list[str]:
    c = counts(case)
    out = []
    if c["vitals"] < MIN_TPR_ENTRIES:
        out.append(f"TPR / vitals chart ({c['vitals']} of {MIN_TPR_ENTRIES} entries)")
    if c["meds"] < 1:
        out.append("Drug chart (no medicine charted)")
    if c["notes"] < 1:
        out.append("Nursing notes (none yet)")
    return out
