"""Speech clean-up before the rules parser: what dictation tools (Wispr Flow etc.) actually type.

1. Numbers said as words -> digits ("thirty three" -> 33, "one ten by seventy" -> 110 by 70, "one lakh twenty thousand").
2. Self-corrections: "pulse 88, no wait, 118" / "bed 4, sorry I mean bed 2" / "38 kaadu 33" / "age 30 nahi nahi 33".
   The later value replaces the earlier one, and the correction is returned so the UI can show "Doctor said: ...".
3. Typos and homophones from speech-to-text ("dengu", "pnemonia", "tyfoid", "keto acidosis", "33 year old mail").

All three are deterministic rules (no AI) and conservative: a correction is applied only when the words after the cue
are the same kind of value as something said just before it; a word is re-spelt only when it is close to a clinical term.
"""
from __future__ import annotations

import difflib
import re

UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
TEENS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
         "eighteen": 18, "nineteen": 19}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
SCALES = {"hundred": 100, "thousand": 1000, "lakh": 100000, "lakhs": 100000, "lac": 100000}
NUMW = set(UNITS) | set(TEENS) | set(TENS) | set(SCALES)
# a lone "one" stays a word unless a unit or a vital sign is next to it ("no one", "next one", "this one")
UNIT_AFTER = r"(?:days?|weeks?|months?|years?|yrs?|hours?|hrs?|litres?|liters?|l|units?|mg|ml|percent|time|times|tablet|tab|more|extra|lakh|thousand|hundred)"
CUE_BEFORE = r"(?:bed|bay|pulse|spo2|sats?|bp|sugar|grbs|rbs|platelets?|age|aged|sodium|potassium|crp|hb|wbc|temperature|temp|rr|day|pod|number|no\.?|by|over|upon)"


def _value(words: list[str]) -> float | None:
    total, cur = 0, 0
    for w in words:
        if w == "and":
            continue
        if w in UNITS: cur += UNITS[w]
        elif w in TEENS: cur += TEENS[w]
        elif w in TENS: cur += TENS[w]
        elif w == "hundred": cur = (cur or 1) * 100
        elif w in SCALES: total += (cur or 1) * SCALES[w]; cur = 0
    return total + cur


def words_to_numbers(text: str) -> str:
    toks = re.split(r"(\b[A-Za-z]+\b)", text or "")
    out, i = [], 0
    # toks alternates [sep, word, sep, word, ...]
    while i < len(toks):
        t = toks[i]
        if i % 2 == 0 or t.lower() not in NUMW:
            out.append(t); i += 1; continue
        run, j = [t.lower()], i
        while j + 2 < len(toks) and re.fullmatch(r"[ -]*", toks[j + 1]):
            nxt = toks[j + 2].lower()
            prev = run[-1]
            if nxt == "and" and j + 4 < len(toks) and toks[j + 4].lower() in NUMW and prev in ("hundred", "thousand", "lakh", "lakhs"):
                run.append("and"); j += 2; continue
            if nxt not in NUMW:
                break
            if prev in UNITS and nxt in UNITS:       # "one two three" = three numbers
                break
            if prev in TENS and nxt in TENS | TEENS.keys():
                break
            if prev in TEENS and nxt in TEENS.keys() | TENS.keys() | UNITS.keys():
                break
            run.append(nxt); j += 2
        words = run
        after = toks[j + 1] + (toks[j + 2] if j + 2 < len(toks) else "")
        before = "".join(out)[-14:].lower()
        if words == ["one"] and not re.match(r"\s*" + UNIT_AFTER + r"\b", after.lower()) and not re.search(CUE_BEFORE + r"\W*$", before):
            out.append(t); i += 1; continue
        # colloquial "one ten" / "two twenty" (110, 220): a unit followed by a teen or tens word, no "hundred"
        if len(words) >= 2 and words[0] in UNITS and words[1] in TEENS.keys() | TENS.keys():
            val = UNITS[words[0]] * 100 + _value(words[1:])
        else:
            val = _value(words)
        # "seven point one" -> 7.1
        m = re.match(r"(\s+point\s+)([a-z]+)\b", "".join(toks[j + 1:j + 5]).lower())
        if m and m.group(2) in UNITS:
            out.append(f"{int(val)}.{UNITS[m.group(2)]}")
            i = j + 5
            continue
        out.append(str(int(val)))
        i = j + 1
    s = "".join(out)
    s = re.sub(r"\b(\d{2,3})\s+(?:by|over|upon)\s+(\d{2,3})\b", r"\1/\2", s)   # BP "110 by 70"
    return s


# --------------------------------------------------------------------------- corrections
CUE = (r"(?:no wait|no,? no|no sorry|sorry,? i mean|sorry|i mean|i meant|correction|scratch that|wait|actually|"
       r"nahi nahi|nahin nahin|nahi|galat|kaadu kaadu|kaadu|kadu|kaadhu|ledu|ledhu)")
CUE_RX = re.compile(r"[,.;]?\s*\b" + CUE + r"\b[,.:]?\s*(?:(?:make|change) (?:that|it)(?: to)?\s*|it'?s\s+|it is\s+)?", re.I)
MAKE_RX = re.compile(r"[,.;]?\s*\b(?:make|change) (?:that|it)(?: to)?\b[,:]?\s*", re.I)
VITAL = r"(?:bp|blood pressure|pulse rate|pulse|heart rate|hr|spo2|sats?|sugar|grbs|rbs|platelets?|sodium|potassium|crp|hb|wbc|temperature|temp|respiratory rate|resp|rr|creatinine)"
SLOTS = [
    ("bed", r"(?:bed|bay)\s*(?:no\.?|number)?\s*\d{1,3}\b"),
    ("vital", VITAL + r"\s*(?:is|of|was)?\s*\d{2,3}(?:/\d{2,3}|\.\d+)?\b"),
    ("bp", r"\d{2,3}/\d{2,3}\b"),
    ("age", r"\d{1,3}\s*(?:years?|yrs?|yo|saal|sal|endlu|yendlu|ella)(?:\s*old)?\b"),
    ("stay", r"\d{1,3}\s*(?:more\s+|extra\s+|additional\s+|aur\s+)?(?:days?|din|rojulu|roju|hours?|hrs?|litres?|liters?)\b"),
    ("room", r"(?:general ward|semi[- ]private(?: room)?|private room|ward|hdu|icu|iccu|ccu)\b"),
    ("sex", r"(?:male|female|man|woman|boy|girl)\b"),
    ("num", r"\d+(?:\.\d+)?\b"),
]


def _unit(s: str) -> str:
    m = re.search(r"(days?|din|rojulu|roju|hours?|hrs?|litres?|liters?)", s)
    u = m.group(1) if m else ""
    return {"din": "day", "rojulu": "day", "roju": "day", "days": "day", "hrs": "hour", "hours": "hour", "hr": "hour",
            "litres": "litre", "liters": "litre", "liter": "litre"}.get(u, u)


def apply_corrections(text: str, names: list[str] | None = None) -> tuple[str, list[dict]]:
    """Returns (text with the earlier value replaced, [{said, from, to}])."""
    corrections: list[dict] = []
    s = text or ""
    name_rx = None
    if names:
        name_rx = r"(?:" + "|".join(sorted({re.escape(n) for n in names if len(n) > 2}, key=len, reverse=True)) + r")\b"
    guard = 0
    pos = 0
    while guard < 12:
        guard += 1
        m = CUE_RX.search(s, pos)
        if not m:
            break
        after = s[m.end():]
        slots = ([("name", name_rx)] if name_rx else []) + SLOTS
        kind, y = None, None
        for k, rx in slots:
            mm = re.match(rx, after, re.I)
            if mm:
                kind, y = k, mm.group(0)
                break
        if not kind:
            pos = m.end(); continue
        before = s[:m.start()]
        window_start = max(0, len(before) - 90)
        win = before[window_start:]
        x = None
        if kind == "vital":
            label = re.match(VITAL, y, re.I).group(0).lower()
            cands = [c for c in re.finditer(VITAL + r"\s*(?:is|of|was)?\s*\d{2,3}(?:/\d{2,3}|\.\d+)?\b", win, re.I) if c.group(0).lower().startswith(label[:3])]
            x = cands[-1] if cands else None
        elif kind == "stay":
            u = _unit(y.lower())
            cands = [c for c in re.finditer(SLOTS[4][1], win, re.I) if _unit(c.group(0).lower()) == u]
            x = cands[-1] if cands else None
        elif kind in ("name", "bed", "bp", "age", "room", "sex"):
            rx = name_rx if kind == "name" else dict(SLOTS)[kind]
            cands = list(re.finditer(rx, win, re.I))
            x = cands[-1] if cands else None
            if kind == "age" and not x:
                cands = list(re.finditer(r"\b\d{1,3}\b", win[-25:]))
                if cands:
                    off = len(win) - 25 if len(win) > 25 else 0
                    x = cands[-1]; win, off2 = win, off
                    a, b = x.start() + off, x.end() + off
                    s = s[:window_start + a] + y + s[window_start + b:m.start()] + s[m.end() + len(y):]
                    corrections.append({"said": (m.group(0) + y).strip(" ,.;"), "from": x.group(0), "to": y})
                    pos = window_start + a + len(y)
                    continue
        if kind == "num" or (kind in ("vital",) and not x):
            tail = win[-40:]
            off = len(win) - len(tail)
            yn = re.search(r"\d+(?:\.\d+)?(?:/\d+)?", y).group(0)
            cands = list(re.finditer(r"\d+(?:\.\d+)?(?:/\d+)?", tail))
            if cands:
                c = cands[-1]
                a, b = window_start + off + c.start(), window_start + off + c.end()
                s = s[:a] + yn + s[b:m.start()] + s[m.end() + len(y):]
                corrections.append({"said": (m.group(0) + y).strip(" ,.;"), "from": c.group(0), "to": yn})
                pos = a + len(yn)
                continue
            pos = m.end(); continue
        if not x:
            pos = m.end(); continue
        a, b = window_start + x.start(), window_start + x.end()
        s = s[:a] + y + s[b:m.start()] + s[m.end() + len(y):]
        corrections.append({"said": (m.group(0) + y).strip(" ,.;"), "from": x.group(0), "to": y})
        pos = a + len(y)
    # a leftover "make that 5 days" with no cue word before it
    return re.sub(r"\s{2,}", " ", s), corrections


# --------------------------------------------------------------------------- typos / homophones
HOMOPHONES = {"temprature": "temperature", "temperture": "temperature", "tempreture": "temperature", "temprature.": "temperature.", "mail": "male", "femail": "female", "fee male": "female", "die a betic": "diabetic", "pesheint": "patient", "pashent": "patient",
              "patience": "patient", "plate lets": "platelets", "keto acidosis": "ketoacidosis", "gastro enteritis": "gastroenteritis",
              "hyper tension": "hypertension", "lap chole": "lap chole", "appy": "appendicectomy", "lap appy": "lap appendectomy"}
VOCAB = sorted(set("""
diabetic diabetes ketoacidosis ketones dengue haemorrhagic hemorrhagic pneumonia typhoid enteric fever malaria gastroenteritis
appendicitis appendectomy appendicectomy cholecystitis cholecystectomy gallstone cholelithiasis hysterectomy fibroid menorrhagia
infarction myocardial thrombolysis angioplasty angiography stent stenting troponin platelets thrombocytopenia hypertension
hyperglycaemia dehydration diarrhoea diarrhea vomiting breathlessness consolidation crepitations crepts sepsis stroke paralysis
cataract fracture femur positive negative widal haemoglobin hemoglobin creatinine bilirubin electrolytes sodium potassium
ultrasound laparoscopic laparoscopy cholecystitis insulin infusion ondansetron ceftriaxone paracetamol pantoprazole metformin
amoxiclav azithromycin piperacillin meropenem antibiotics oxygen saturation discharge enhancement admission diagnosis
abdominal tenderness drowsy drowsiness unconscious headache jaundice cough weakness giddiness sweating ventilator intubation
""".split()))
_PH = [("ph", "f"), ("ck", "k"), ("y", "i"), ("ae", "e"), ("ou", "u")]


def _phon(w: str) -> str:
    w = w.lower()
    for a, b in _PH:
        w = w.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", w)


_PV = {_phon(v): v for v in VOCAB}


def fix_typos(text: str) -> str:
    s = text or ""
    for k, v in HOMOPHONES.items():
        s = re.sub(r"\b" + re.escape(k) + r"\b", v, s, flags=re.I)

    def fix(m: re.Match) -> str:
        w = m.group(0)
        lw = w.lower()
        if len(lw) < 5 or lw in VOCAB or not lw.isalpha():
            return w
        p = _phon(lw)
        if p in _PV:
            return _PV[p]
        best = difflib.get_close_matches(p, list(_PV), n=1, cutoff=0.86)
        return _PV[best[0]] if best else w
    return re.sub(r"\b[A-Za-z]{5,}\b", fix, s)


def clean(text: str, names: list[str] | None = None) -> tuple[str, list[dict]]:
    t = words_to_numbers(text or "")
    t, corr = apply_corrections(t, names)
    return fix_typos(t), corr
