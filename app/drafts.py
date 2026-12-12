"""Turns dictation into the documents the desk sends: pre-auth (TMS sections), daily notes,
enhancement requests, query replies, the NHA-format discharge summary and review requests.

Offline and template-based, so every sentence can be traced to the doctor's words or the record.
"""
from __future__ import annotations

import logging
import re

from . import speech, db, llm, parser
from . import packages as P
from .checks import FIELD_LABELS, run_checks, say_items
from .engine import Blocked, bed_from_room, fields, fv, open_enhancement, package_total, severity_evidence, suggest
from .scheme import DISCHARGE_TYPES, ENHANCEMENT_REASONS, PMJAY, STANDARD_QUERIES

log = logging.getLogger("claimvoice")


EMPTY = (None, "", [], {})
# Items on the "what to say" checklist: these always come from the rules parser. The AI may only fill one
# the rules left empty when the dictation itself supports it (see _supported); it can never mark an item
# present that the rules found missing on its own say-so.
CHECKLIST_KEYS = ("history", "vitals", "plan", "room_type", "los_days", "procedure", "labs")
ROOM_WORDS = ("icu", "hdu", "ccu", "iccu", "ward", "intensive", "high dependency", "private room", "semi private", "general")


def _nums(x) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", str(x)))


def _supported(key: str, value, text: str) -> bool:
    """Is an AI-proposed value for a checklist item actually backed by the words in the dictation?"""
    low = text.lower()
    if key == "room_type":
        return any(w in low for w in ROOM_WORDS) and any(w in str(value).lower() for w in ROOM_WORDS)
    if key in ("vitals",):
        return isinstance(value, dict) and all(_nums(v) and _nums(v) <= _nums(text) for v in value.values() if v not in EMPTY)
    if key == "labs.one":  # a single lab value
        n = _nums(value)
        if n:
            return n <= _nums(text)
        return any(w in low for w in str(value).lower().split() if len(w) > 3)
    return False  # history, plan, los_days, procedure: rules only (AI tends to write these from the findings)


def hybrid(text: str, base: dict, ai: dict) -> tuple[dict, list]:
    """Merge rules + AI into one set of fields. Rules first; AI assists with diagnosis wording, age/sex
    (Hindi/Telugu kin words) and values the rules missed but the text supports. Returns (fields, notes)."""
    f = {k: dict(v) for k, v in base.items()}
    notes = []

    def take(k, v, why):
        f[k] = {**v, "source": f"AI ({why})"}
        notes.append(f"{k}: AI ({why})")

    # Diagnosis: use the AI wording when the rules found none, or when the rules' diagnosis matches no package.
    rd, ad = fv(base, "diagnosis"), fv(ai, "diagnosis")
    if ad not in EMPTY:
        rules_pkgs = suggest(base, text, fv(base, "sex")) if rd not in EMPTY else []
        if rd in EMPTY or not rules_pkgs:
            take("diagnosis", ai["diagnosis"], "rules heard no diagnosis" if rd in EMPTY else "rules diagnosis matched no package")
            if fv(ai, "icd10") not in EMPTY:
                f["icd10"] = {**ai["icd10"], "source": "AI"}
    for k in ("age", "sex"):
        if fv(base, k) in EMPTY and fv(ai, k) not in EMPTY:
            if k == "age" and not (_nums(fv(ai, k)) <= _nums(text)):
                continue
            take(k, ai[k], "rules missed it")
    for k in ("icd10", "medications", "justification", "estimated_cost"):
        if fv(base, k) in EMPTY and fv(ai, k) not in EMPTY and k not in f.get("_locked", ()):
            if k == "estimated_cost" and not (_nums(fv(ai, k)) & _nums(text)):
                continue
            f[k] = {**ai[k], "source": "AI"}
    # Checklist items: rules value stands; AI fills an empty one only when the words are in the dictation.
    for k in ("vitals", "room_type"):
        if fv(base, k) in EMPTY and fv(ai, k) not in EMPTY and _supported(k, fv(ai, k), text):
            take(k, ai[k], "rules missed it; values are in the dictation")
    rl, al = fv(base, "labs") or {}, fv(ai, "labs") or {}
    if isinstance(al, dict):
        extra = {k: v for k, v in al.items() if v not in EMPTY and k not in rl and _supported("labs.one", v, text)}
        if extra:
            f["labs"] = {**(base.get("labs") or {}), "value": {**rl, **extra}}
            notes.append("labs: AI added " + ", ".join(sorted(extra)) + " (values are in the dictation)")
    return f, notes


def structure(text: str) -> tuple[dict, list, str, str | None]:
    """One path: the rules parser always runs (and is the offline fallback). With a key, the AI assists
    (hybrid): diagnosis wording, Hindi/Telugu words, values the rules missed that the text supports."""
    base = parser.parse(text)
    text = speech.clean(text)[0]   # the AI sees the corrected words too ("no wait, 5 days" -> "5 days")
    if llm.available():
        try:
            r = llm.structure(text)
            f, _notes = hybrid(text, base["fields"], r["fields"])
            flags = base["flags"] + [x for x in r["flags"] if x["original"] not in {y["original"] for y in base["flags"]}]
            return f, flags, "hybrid", None
        except Exception as e:  # network, quota, bad JSON: never break the flow
            log.warning("AI assist failed, using the offline parser: %s", e)
            return base["fields"], base["flags"], "offline", f"AI unavailable ({e}); used the offline parser"
    return base["fields"], base["flags"], "offline", None


def labs_text(f: dict) -> str:
    labs = fv(f, "labs") or {}
    names = {"blood_sugar": "Blood sugar", "ketones": "Urine ketones", "abg": "ABG", "platelets": "Platelets", "hb": "Hb", "wbc": "WBC",
             "creatinine": "Creatinine", "crp": "CRP", "ns1": "NS1", "troponin": "Troponin", "ecg": "ECG", "usg": "USG", "xray": "X-ray",
             "echo": "2D ECHO", "cag": "CAG", "lft": "LFT", "electrolytes": "Electrolytes", "hpe": "HPE", "widal": "Widal", "hba1c": "HbA1c",
             "malaria": "Malaria test"}
    return "; ".join(f"{names.get(k, k)}: {v}" for k, v in labs.items())


def vitals_text(f: dict) -> str:
    v = fv(f, "vitals") or {}
    names = {"bp": "BP", "pulse": "Pulse", "spo2": "SpO2", "temp": "Temp", "rr": "RR"}
    return ", ".join(f"{names.get(k, k)} {v[k]}{'%' if k == 'spo2' else ''}" for k in v)


# ---------------------------------------------------------------------------
# Pre-auth
# ---------------------------------------------------------------------------

def _unsign(case: dict, key: str) -> None:
    """Any change to a signed document needs a fresh doctor sign-off."""
    if (case.get("signoffs") or {}).pop(key, None):
        case.setdefault("signoff_cleared", []).append({"key": key, "at": db.iso()})


def preauth_dictate(case: dict, text: str, item: str | None = None) -> dict:
    _unsign(case, "preauth")
    f, flags, engine, warning = structure(text)
    prev = case.get("preauth")
    if prev and item:  # targeted fix: merge one item into the existing draft
        top = item.split(".")[0]
        if item == "addendum":  # free addition: merge every field it mentions
            patch = {k: v for k, v in f.items() if (v or {}).get("value") not in (None, "", [], {})}
        else:
            patch = {k: v for k, v in f.items() if k == top}
        if top in ("justification", "history", "plan") and not (patch.get(top) or {}).get("value"):
            key = "justification" if top == "plan" else top
            patch[key] = {"value": text.strip(), "confidence": "high", "source": "item dictation"}
        merged = parser.merge(prev["fields"], patch)
        if top == "diagnosis" and (f.get("icd10") or {}).get("value"):
            merged["icd10"] = f["icd10"]
        full = prev["text"] + f"\n[{FIELD_LABELS.get(item, item)}] " + text.strip()
        keep = [x for x in prev["flags"] if x["type"] == "suggestion"] + [x for x in flags if x["type"] == "suggestion"]
        f, flags = merged, keep
    else:
        full = text.strip()
    sex = (case.get("eligibility") or {}).get("card", {}).get("sex") or case["patient"].get("sex")
    sugg = suggest(f, full, sex)
    pk = case.get("package") or {}
    if not pk.get("confirmed") and sugg:
        code = sugg[0]["code"]
        bed = bed_from_room(fv(f, "room_type"), full.lower()) if P.PACKAGES[code]["per_day"] else None
        days = fv(f, "los_days") or (3 if P.PACKAGES[code]["per_day"] else None)
        amt = P.amount_for(code, bed, days)
        case["package"] = {"code": code, "bed": bed, "days": days, "amount": amt["total"], "basis": amt["basis"], "confirmed": False}
    psay = (P.get((case.get("package") or {}).get("code")) or {}).get("say")
    res = run_checks(f, psay, full, flags)
    case["preauth"] = {**res, "text": full, "engine": engine, "warning": warning, "suggestions": sugg,
                       "corrections": speech.clean(text)[1],
                       "say": say_items(res["fields"], psay), "updated": db.iso()}
    return case["preauth"]


def set_package(case: dict, code: str, bed: str | None, days: int | None, extra: list[str] | None = None, allow_mixed: bool | None = None) -> dict:
    p = P.get(code)
    if not p:
        raise Blocked("Unknown package code")
    if not p["per_day"]:
        bed = None
    elif bed not in P.BED_RATES:
        bed = "ward"
    amt = P.amount_for(code, bed, days)
    if extra is None:  # keep extra procedures already chosen unless the caller sends a new list
        extra = [x["code"] for x in (case.get("package") or {}).get("lines", [])[1:] if x["code"] != code] if (case.get("package") or {}).get("lines") else []
    primary = {"code": code, "amount": amt["total"], "basis": amt["basis"]}
    try:
        if allow_mixed is None:   # an SHA exception (approved) lets a medical and a surgical package be booked together
            ex = case.get("exception") or {}
            allow_mixed = ex.get("status") == "approved" and {code, *(extra or [])} <= set(ex.get("codes", []))
        combo = P.combine(primary, extra, case.get("payer", "PM-JAY"), allow_mixed, days, bed)
    except ValueError as e:
        raise Blocked(str(e)) from None
    case["package"] = {"code": code, "bed": bed, "days": int(days) if days else None, "amount": combo["total"], "basis": amt["basis"], "confirmed": True}
    if len(combo["lines"]) > 1:
        case["package"].update(lines=combo["lines"], rule=combo["rule"], primary_amount=amt["total"],
                               basis=f"{len(combo['lines'])} procedures · {combo['rule']}")
        case["package"]["code"] = combo["lines"][0]["code"] if case.get("payer", "PM-JAY") == "PM-JAY" else code
        if case["package"]["code"] != code:  # costliest procedure becomes the primary package
            case["package"]["bed"], case["package"]["days"] = None, int(days) if days else None
    if case.get("preauth"):
        pr = case["preauth"]
        say = P.get(case["package"]["code"])["say"]
        res = run_checks(pr["fields"], say, pr["text"], [x for x in pr["flags"] if x["type"] == "suggestion"])
        pr.update(res); pr["say"] = say_items(res["fields"], say)
    return case["package"]


def tms_preauth(case: dict) -> list[dict]:
    """Pre-auth laid out in the TMS 2.0 section order (TMS provider manual v12)."""
    f, pt, pk = fields(case), case["patient"], case.get("package") or {}
    p = P.get(pk.get("code")) or {}
    card = (case.get("eligibility") or {}).get("card") or {}
    el = case.get("eligibility") or {}
    return [
        {"title": "Beneficiary", "rows": [
            ("Name (as on card)", card.get("name") or pt["name"]), ("PM-JAY ID" if case["payer"] == "PM-JAY" else "Policy", card.get("card_id") or pt.get("policy", "")),
            ("ABHA", card.get("abha", "")), ("Age / gender", f"{card.get('age', pt.get('age'))} / {card.get('sex', pt.get('sex'))}"),
            ("Verification", el.get("method_label", "Pending"))]},
        {"title": "Medical information", "rows": [
            ("Chief complaints & history", fv(f, "history") or ""), ("General findings (vitals)", vitals_text(f)),
            ("Personal / family history", "As dictated" if re.search(r"known|diabetic|hypertensive|smoker", (case.get("preauth") or {}).get("text", "").lower()) else "")]},
        {"title": "Admission information", "rows": [
            ("Admission date", db.ist(case.get("admitted_at") or case["times"].get("registered"))), ("Admission type", case.get("admission_type", "Emergency")),
            ("Consent", "Patient consent recorded" if el.get("status") == "verified" else "Pending"), ("Bed / ward", pt.get("bed", ""))]},
        {"title": "Treatment", "rows": [
            ("Provisional diagnosis", fv(f, "diagnosis") or ""), ("ICD-10", fv(f, "icd10") or ""),
            ("Specialty / package", f"{p.get('specialty', '')} · {pk.get('code', '')} {p.get('name', '')}".strip(" ·")),
            ("Stratification", P.BED_LABELS.get(pk.get("bed") or "", "Not applicable (fixed rate)") if p else ""),
            ("Implant", p.get("implant", "None")), ("Treatment plan", fv(f, "procedure") or ""),
            ("Investigations", labs_text(f)), ("Justification", fv(f, "justification") or ""),
            ("Care team", f"{pt['doctor']} · HPR ID {pt.get('doctor_hpr', '')} · Reg. {pt.get('doctor_reg', '')}")]},
        {"title": "Finance", "rows": [
            ("Package amount", f"₹{int(pk.get('amount') or 0):,}"), ("Basis", pk.get("basis", "")),
            *([("Procedures (multiple packages)", "; ".join(f"{x['code']} {x['name']}: ₹{x['rate']:,} × {x['share']}% = ₹{x['payable']:,}"
                                                            for x in pk["lines"]))] if pk.get("lines") else []),
            *([("Add-on implants (100%, outside the ladder)", "; ".join(f"{i['name']} × {i['qty']} = ₹{i['amount']:,}" for i in case["implants"]))] if case.get("implants") else []),
            *([("Separate surgeries", "; ".join(f"{x['id']} {db.ist(x['date'])[:11]}: {', '.join(x['codes'])} = ₹{x['total']:,} ({x['status']})" for x in case["sessions"]))] if case.get("sessions") else []),
            *([("SHA exception (medical + surgical)", f"{case['exception']['id']} {case['exception']['status']} · {', '.join(case['exception']['codes'])} · {case['exception']['justification']}")] if case.get("exception") else []),
            ("Total incl. add-ons", f"₹{package_total(case):,}"),
            ("Expected stay", f"{pk.get('days') or fv(f, 'los_days') or '-'} days"),
            ("Hospital estimate (dictated)", f"₹{fv(f, 'estimated_cost'):,}" if fv(f, "estimated_cost") else "")]},
    ]


# ---------------------------------------------------------------------------
# Daily notes (rounds)
# ---------------------------------------------------------------------------

ENH_INTENT = r"(?:\b(?:\d+|one|two|three|ek|do|teen)\s+(?:more|extra|additional|aur)\s+(?:days?|din)\b)|extend|extension|enhancement|shift(?:ed)? to (?:icu|hdu)|move to (?:icu|hdu)|upgrade to (?:icu|hdu)|convert(?:ed)? to open"
DIS_INTENT = r"discharge (?:today|tomorrow|kal|aaj|planned|plan)|fit for discharge|plan(?:ning)? discharge|can go home|discharge (?:him|her)\b|ready for discharge"


def note_from_text(text: str) -> dict:
    r = parser.parse(text)
    low = speech.clean(text)[0].lower()
    intents = []
    if re.search(ENH_INTENT, low):
        intents.append("enhancement")
    if re.search(DIS_INTENT, low):
        intents.append("discharge")
    return {"at": db.iso(), "text": text.strip(), "vitals": vitals_text(r["fields"]), "labs": labs_text(r["fields"]),
            "plan": fv(r["fields"], "procedure") or "", "intents": intents, "corrections": r.get("corrections") or []}


# ---------------------------------------------------------------------------
# Enhancement
# ---------------------------------------------------------------------------

def enhancement_dictate(case: dict, text: str, extra_days: int | None = None, bed_to: str | None = None, add_code: str | None = None) -> dict:
    if case["stage"] != "in_treatment":
        if case["stage"] in ("discharged", "claim_submitted", "claim_query", "claim_approved", "deducted", "claim_rejected", "paid"):
            raise Blocked("Discharge is already updated: TMS does not allow enhancement after discharge.")
        raise Blocked("Enhancement is only possible after pre-auth approval, while the patient is under treatment.")
    oe = open_enhancement(case)
    if oe and oe["status"] == "submitted":
        raise Blocked("An enhancement is already waiting for the payer. Each enhancement must close before the next one.")
    low = speech.clean(text)[0].lower()
    r = parser.parse(text)
    if extra_days is None:
        m = re.search(r"\b(\d+|one|two|three|four|five|ek|do|teen)\s+(?:more|extra|additional|aur)\s+(?:days?|din)\b", low) \
            or re.search(r"\b(\d+|ek|do|teen|char|okati|rendu|moodu)\s+(?:days?|din|rojulu)\s+(?:more|aur|extra|inka|kaavali)\b", low) \
            or re.search(r"\b(?:extend|extension)\D{0,20}?(\d+)\s*(?:days?|din)\b", low)
        if m:
            tok = m.group(1)
            extra_days = int(tok) if tok.isdigit() else parser.NUMBER_WORDS.get(tok)
            if extra_days is not None and not (0 < extra_days <= 60):
                extra_days = None
    if bed_to is None:
        m = re.search(r"(?:shift(?:ed)?|move|upgrade|transfer)\w* to (icu|hdu)|\b(icu|hdu)\b", low)
        if m:
            w = m.group(1) or m.group(2)
            bed_to = "icu_vent" if w == "icu" and re.search(r"ventilat|intubat", low) else w
        if bed_to and bed_to == (case.get("package") or {}).get("bed"):
            bed_to = None  # continuing in the same bed category is not an upgrade
    if add_code is None:
        sugg = suggest(r["fields"], text, case["patient"].get("sex"))
        cur = (case.get("package") or {}).get("code")
        if re.search(r"convert|additional procedure|also (?:need|requires) (?:surgery|ptca)", low):
            add_code = next((s["code"] for s in sugg if s["code"] != cur), None)
    reason = next((x for x in ENHANCEMENT_REASONS if re.search(x["kw"], low)), ENHANCEMENT_REASONS[3])
    pk = case.get("package") or {}
    p = P.get(pk.get("code")) or {}
    delta, basis = 0, []
    if extra_days and p.get("per_day"):
        rate = P.BED_RATES.get(bed_to or pk.get("bed") or "ward")
        delta += rate * extra_days; basis.append(f"{extra_days} extra day(s) × ₹{rate:,}")
    if bed_to and p.get("per_day") and bed_to != pk.get("bed"):
        diff = P.BED_RATES[bed_to] - P.BED_RATES.get(pk.get("bed") or "ward", 0)
        if not extra_days:
            delta += diff; basis.append(f"bed upgrade to {P.BED_LABELS[bed_to]} (+₹{diff:,}/day from today)")
    if add_code:
        ap = P.PACKAGES[add_code]
        if ap["amount"]:
            add_amt = int(ap["amount"] * PMJAY["multi_procedure_split"][1])
            delta += add_amt; basis.append(f"added {add_code} at 50% (second procedure) ₹{add_amt:,}")
    problems = []
    maxd = PMJAY["enhancement_max_days"]
    if extra_days and extra_days > maxd:
        problems.append(f"{extra_days} days asked; this state allows at most {maxd} days per enhancement (demo setting). Split into two requests.")
    if not (extra_days or bed_to or add_code):
        problems.append("Say what changes: extra days, a bed change (HDU/ICU) or an added procedure.")
    sev = severity_evidence(r["fields"], low)
    if bed_to in ("icu", "icu_vent", "hdu") and not sev:
        problems.append("Bed upgrade without a severity finding (pH, SpO2, sensorium). Add one or expect a query.")
    just = (f"{case['patient']['name']} ({fv(fields(case), 'diagnosis') or 'admitted case'}) needs "
            + ", ".join(filter(None, [f"{extra_days} more day(s)" if extra_days else "", f"a move to {P.BED_LABELS[bed_to]}" if bed_to else "",
                                      f"an added procedure ({P.PACKAGES[add_code]['name']})" if add_code else ""]))
            + f". Reason: {reason['label'].lower()}. Today's findings: " + (labs_text(r["fields"]) or vitals_text(r["fields"]) or "as dictated")
            + (f". Severity: {', '.join(sev)}" if sev else "") + f". Doctor's words: \"{text.strip()}\"")
    e = {"id": f"E{len(case.get('enhancements', [])) + 1}", "at": db.iso(), "text": text.strip(), "reason": reason["id"],
         "reason_label": reason["label"], "extra_days": extra_days or 0, "bed_to": bed_to, "add_code": add_code,
         "amount_delta": delta, "basis": "; ".join(basis), "justification": just, "problems": problems, "status": "draft"}
    if oe and oe["status"] == "draft":
        case["enhancements"][case["enhancements"].index(oe)] = {**e, "id": oe["id"]}
        _unsign(case, f"enhancement:{oe['id']}")
        return {**e, "id": oe["id"]}
    case.setdefault("enhancements", []).append(e)
    _unsign(case, f"enhancement:{e['id']}")
    return e


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------

QUERY_DOCS = {"Q1": ["ecg", "abg", "xray", "cag_stills"], "Q2": ["abg", "rbs", "trop", "echo", "cag_report", "usg_abdomen", "cbc", "ns1", "investigations", "lft"],
              "Q3": ["hpe"], "Q4": ["icps"], "Q5": ["enh_photo"], "Q6": ["bed_photo", "enh_photo"], "Q10": ["icu_photo"], "Q11": ["intraop_photo"],
              "Q13": ["stent_barcode"]}


def classify_query(text: str) -> list[dict]:
    low = text.lower()
    return [q for q in STANDARD_QUERIES if re.search(q["kw"], low)] or [STANDARD_QUERIES[1]]


def query_reply(case: dict, q: dict, text: str) -> dict:
    r = parser.parse(text)
    f = fields(case)
    facts = [x for x in [labs_text(r["fields"]), vitals_text(r["fields"])] if x]
    rec = [x for x in [f"Diagnosis: {fv(f, 'diagnosis')}" if fv(f, "diagnosis") else "", f"Investigations on record: {labs_text(f)}" if labs_text(f) else ""] if x]
    attach = []
    present = {d for d, v in case.get("documents", {}).items() if v.get("status") == "uploaded"}
    for m in q["matched"]:
        for d in QUERY_DOCS.get(m["id"], []):
            if d in present and d not in attach:
                attach.append(d)
    pt = case["patient"]
    body = (f"Ref: {q['id']} for {pt['name']} ({(case.get('eligibility') or {}).get('card', {}).get('card_id', pt.get('policy', ''))}).\n"
            f"Query: {q['text']}\n\nReply: {text.strip()}\n"
            + (f"\nFindings stated by the treating doctor: {'; '.join(facts)}." if facts else "")
            + (f"\n{'. '.join(rec)}." if rec else "")
            + ("\nAttached: " + ", ".join(_label(case, a) for a in attach) + "." if attach else "")
            + f"\n\n{pt['doctor']} (Reg. {pt.get('doctor_reg', '')})")
    unanswered = []
    low = text.lower()
    for m in q["matched"]:
        needs_docs = [d for d in QUERY_DOCS.get(m["id"], []) if d in {x["id"] for x in _doc_ids(case)}]
        if needs_docs and not any(d in present for d in needs_docs) and not re.search(m["kw"], low):
            unanswered.append(f"{m['label']}: upload {needs_docs[0]} or address it in the reply")
    q.update({"reply": body, "reply_text": text.strip(), "attachments": attach, "unanswered": unanswered, "drafted_at": db.iso()})
    return q


def _label(case: dict, did: str) -> str:
    d = next((x for x in _doc_ids(case) if x["id"] == did), None)
    return d["label"].split(" (")[0] if d else did


def _doc_ids(case: dict) -> list[dict]:
    from .engine import doc_list
    return doc_list(case, "preauth") + doc_list(case, "claim") + doc_list(case, "enhancement")


# ---------------------------------------------------------------------------
# Discharge (NHA format sections)
# ---------------------------------------------------------------------------

STAGE_WORDS = [("before", r"before (?:the )?(?:surgery|operation|procedure)|pre[- ]?op(?:erative)?\b|prior to (?:the )?(?:surgery|operation)|surgery se pehle|before ot"),
               ("after", r"after (?:the )?(?:surgery|operation|procedure)|post[- ]?op(?:erative)?\b|surgery ke baad|following surgery"),
               ("during", r"during (?:the )?(?:surgery|operation|procedure)|intra[- ]?op(?:erative)?\b|on the table|in (?:the )?(?:ot|theatre|operation theatre)")]
STAGE_LABELS = {"before": "Before surgery", "during": "During surgery", "after": "After surgery", "medical": "Medical management (no surgery planned)"}


def infer_stage(text: str) -> str | None:
    low = text.lower()
    for k, rx in STAGE_WORDS:
        if re.search(rx, low):
            return k
    return None


def discharge_dictate(case: dict, text: str, dtype: str = "normal", date: str | None = None, surgery_date: str | None = None,
                      stage: str | None = None, event_date: str | None = None, destination: str | None = None) -> dict:
    if case["stage"] != "in_treatment":
        raise Blocked("Discharge is updated only for an approved case that is under treatment.")
    if dtype not in {d["id"] for d in DISCHARGE_TYPES}:
        raise Blocked("Unknown discharge type.")
    _unsign(case, "discharge")
    oe = open_enhancement(case)
    if oe and oe["status"] == "submitted":
        raise Blocked("An enhancement is still waiting for the payer. Wait for its decision before updating discharge.")
    r = parser.parse(text)
    f0 = fields(case)
    low = text.lower()
    cond = re.search(r"(improved|stable|recovered|better|afebrile|asymptomatic|haemodynamically stable)[^.]*", low)
    meds = re.search(r"discharge(?:d)? on ([^.]+)", low)
    fol = re.search(r"(follow[ -]?up[^.]*)", low)
    pk = case.get("package") or {}
    p = P.get(pk.get("code")) or {}
    surgical = p.get("type") == "S"
    meds_days = PMJAY["post_discharge_med_days"] if case["payer"] == "PM-JAY" and dtype in ("normal", "dama", "referred") else None
    leaving = dtype in ("lama", "dama", "death")   # TMS manual 2.3: these need the stage of treatment and the event date
    if leaving:
        stage = stage if stage in STAGE_LABELS else infer_stage(text)
        if not stage and not surgical:
            stage = "medical"
    if dtype == "referred" and not destination:
        m = re.search(r"(?:referred|shift(?:ed)?|transferred?|sent) to ([A-Z][\w .&'-]{3,60}?)(?:[,.;]| for | as | in view)", text)
        destination = m.group(1).strip() if m else None
    dlabel = next((d["label"] for d in DISCHARGE_TYPES if d["id"] == dtype), dtype)
    summary = {
        "Patient": f"{case['patient']['name']}, {case['patient'].get('age')} / {case['patient'].get('sex')}",
        "PM-JAY ID / policy": (case.get("eligibility") or {}).get("card", {}).get("card_id") or case["patient"].get("policy", ""),
        "Admission date": db.ist(case.get("admitted_at") or case["times"].get("registered")),
        "Discharge date": db.ist(date or db.iso()),
        "Discharge type": dlabel,
    }
    if leaving:
        summary["Stage of treatment"] = STAGE_LABELS.get(stage or "", "")
        summary[{"lama": "LAMA date", "dama": "DAMA date", "death": "Date and time of death"}[dtype]] = db.ist(event_date or date or db.iso()) if (event_date or dtype != "death") else ""
    if dtype == "referred":
        summary["Referred to"] = destination or ""
    summary.update({
        "Final diagnosis": fv(r["fields"], "diagnosis") or fv(f0, "diagnosis") or "",
        "Package": f"{pk.get('code', '')} {p.get('name', '')}".strip(),
        "Procedure / treatment given": fv(r["fields"], "procedure") or fv(f0, "procedure") or "",
        ("Clinical death summary" if dtype == "death" else "Course in hospital"): text.strip(),
        "Investigations": labs_text(r["fields"]) or labs_text(f0),
    })
    if dtype != "death":
        summary["Condition at discharge"] = cond.group(0).strip() if cond else ""
        summary["Discharge medicines"] = (meds.group(1).strip() if meds else "") + (f" · supplied for {meds_days} days after discharge (PM-JAY)" if meds_days else "")
        summary["Follow-up"] = fol.group(1).strip() if fol else ""
    summary["Treating doctor"] = f"{case['patient']['doctor']} · Reg. {case['patient'].get('doctor_reg', '')}"
    need = ["Final diagnosis"] if dtype in ("death", "lama") else ["Condition at discharge", "Discharge medicines", "Follow-up", "Final diagnosis"]
    missing = [k for k in need if not summary[k] or summary[k].startswith(" ·")]
    if leaving and not stage:
        missing.append("Stage of treatment (before / during / after surgery)")
    if dtype == "death" and not event_date:
        missing.append("Date and time of death")
    if dtype == "referred" and not destination:
        missing.append("Destination hospital")
    need_surgery_date = surgical and not (leaving and stage == "before") and not (dtype == "death" and stage == "before")
    if need_surgery_date and not (surgery_date or case.get("surgery_at")):
        missing.append("Surgery date")
    case["discharge"] = {"type": dtype, "date": date or db.iso(), "summary": summary, "missing": missing, "text": text.strip(),
                         "meds_days": meds_days, "drafted_at": db.iso(), "stage": stage, "event_date": event_date, "destination": destination,
                         "pack": [d["label"] for d in P.discharge_docs(dtype)]}
    if surgery_date:
        case["surgery_at"] = surgery_date
    # DRG form items (drugs, implants, consumables) from what was dictated / on record; the desk can add priced lines (POST /drg)
    drg = [m for m in (fv(r["fields"], "medications") or fv(f0, "medications") or [])]
    if p.get("implant"):
        drg.append(p["implant"])
    case["discharge"]["drg"] = drg
    return case["discharge"]


# ---------------------------------------------------------------------------
# Review request (deduction / rejection appeal)
# ---------------------------------------------------------------------------

def review_dictate(case: dict, text: str) -> dict:
    cl = case.get("claim") or {}
    if case["stage"] not in ("deducted", "claim_rejected", "preauth_rejected"):
        raise Blocked("A review request is possible only after a deduction or rejection.")
    claimed = int(cl.get("claimed") or package_total(case))
    approved = int(cl.get("approved") or 0)
    rejected = case["stage"] in ("claim_rejected", "preauth_rejected")
    pct = 100 if rejected else (round((claimed - approved) * 100 / claimed, 1) if claimed else 0)
    route = "CRC (Claims Review Committee)" if rejected or pct > PMJAY["review_threshold_pct"] else "CPD (claim panel doctor)"
    f = fields(case)
    present = [d for d, v in case.get("documents", {}).items() if v.get("status") == "uploaded"]
    notes = case.get("notes", [])
    body = (f"Review request: {case['patient']['name']}, {(case.get('eligibility') or {}).get('card', {}).get('card_id', '')}, "
            f"package {(case.get('package') or {}).get('code', '')}.\n"
            f"Decision under review: {'rejection' if rejected else f'deduction of ₹{claimed - approved:,} ({pct}%)'} — {cl.get('reason', '')}.\n"
            f"Routed to: {route} (deductions above {PMJAY['review_threshold_pct']}% and rejections go to the CRC).\n\n"
            f"Grounds (treating doctor): {text.strip()}\n\n"
            f"Supporting record: diagnosis {fv(f, 'diagnosis') or ''}; investigations {labs_text(f) or 'on file'}; "
            f"{len(notes)} daily note(s) in the indoor case papers"
            + (f"; severity findings {', '.join(severity_evidence(f, (case.get('preauth') or {}).get('text', '').lower()))}" if severity_evidence(f, (case.get('preauth') or {}).get('text', '').lower()) else "")
            + (f"; documents uploaded: {', '.join(_label(case, d) for d in present)}" if present else "") + ".\n"
            f"Request: reconsider and release ₹{claimed - approved:,}.\n\n{case['patient']['doctor']} · Reg. {case['patient'].get('doctor_reg', '')}")
    case["review"] = {"route": route, "pct": pct, "text": body, "dictation": text.strip(), "drafted_at": db.iso(), "status": "draft",
                      "amount": claimed - approved}
    return case["review"]
