"""Checks that run on any structured draft, whichever engine produced it:
missing items (payer map + diagnosis evidence), impossible values, contradictions."""
from __future__ import annotations

import re

from .data import DIAGNOSIS_EVIDENCE, FIELD_LABELS, PAYER_RULES
from .parser import ICU_WORDS, platelet_value


def _get(fields: dict, path: str):
    if "." in path:
        top, sub = path.split(".", 1)
        val = (fields.get(top) or {}).get("value") or {}
        return val.get(sub) if isinstance(val, dict) else None
    return (fields.get(path) or {}).get("value")


def missing_items(fields: dict, payer: str) -> list[dict]:
    rules = PAYER_RULES.get(payer, PAYER_RULES["PM-JAY"])
    out = []
    for key in rules["required"]:
        val = _get(fields, key)
        if val in (None, "", [], {}):
            out.append({"key": key, "label": FIELD_LABELS.get(key, key), "why": f"Required by {rules['label']}"})
    code = _get(fields, "icd10")
    for path, label in DIAGNOSIS_EVIDENCE.get(code or "", []):
        if _get(fields, path) in (None, ""):
            out.append({"key": path, "label": label, "why": f"Supporting evidence for {code}"})
    if _get(fields, "vitals") and not _get(fields, "vitals.bp"):
        out.append({"key": "vitals.bp", "label": "Blood pressure", "why": "Vitals incomplete"})
    return out


def _f(s):
    try:
        return float(re.sub(r"[^\d.]", "", str(s)))
    except ValueError:
        return None


def value_flags(fields: dict) -> list[dict]:
    flags = []
    v = _get(fields, "vitals") or {}

    def bad(field, msg):
        flags.append({"type": "impossible", "field": field, "message": msg})

    if "spo2" in v and (v["spo2"] > 100 or v["spo2"] < 40):
        bad("vitals.spo2", f"SpO2 {v['spo2']}% is not physiologically possible. Re-dictate.")
    if "pulse" in v and (v["pulse"] > 250 or v["pulse"] < 20):
        bad("vitals.pulse", f"Pulse {v['pulse']} looks wrong. Re-dictate.")
    if "rr" in v and (v["rr"] > 70 or v["rr"] < 4):
        bad("vitals.rr", f"Respiratory rate {v['rr']} looks wrong.")
    if "temp" in v:
        t = _f(v["temp"]); unit = v["temp"].split()[-1]
        if t is not None and ((unit == "F" and (t > 110 or t < 90)) or (unit == "C" and (t > 44 or t < 32))):
            bad("vitals.temp", f"Temperature {v['temp']} is outside a survivable range.")
    if "bp" in v:
        s, d = (int(x) for x in v["bp"].split("/"))
        if s > 300 or s < 50 or d >= s or d < 20:
            bad("vitals.bp", f"BP {v['bp']} is impossible (check systolic/diastolic).")
    labs = _get(fields, "labs") or {}
    if "blood_sugar" in labs and (_f(labs["blood_sugar"]) or 0) > 2000:
        bad("labs.blood_sugar", f"Blood sugar {labs['blood_sugar']} is implausible.")
    if "platelets" in labs:
        p = platelet_value(labs["platelets"])
        if p is not None and (p > 2000000 or p < 1000):
            bad("labs.platelets", f"Platelets {labs['platelets']} looks wrong (check lakh vs thousand).")
    if "hb" in labs and ((_f(labs["hb"]) or 0) > 25 or (_f(labs["hb"]) or 99) < 2):
        bad("labs.hb", f"Hb {labs['hb']} is implausible.")
    los = _get(fields, "los_days")
    if isinstance(los, (int, float)) and (los > 90 or los < 1):
        bad("los_days", f"Length of stay {los} days looks wrong.")
    cost = _get(fields, "estimated_cost")
    if isinstance(cost, (int, float)) and (cost < 1000 or cost > 5000000):
        bad("estimated_cost", f"Estimated cost ₹{cost:,} looks wrong (check thousand vs lakh).")
    return flags


def contradiction_flags(fields: dict, text: str) -> list[dict]:
    flags = []
    low = (text or "").lower()
    room = _get(fields, "room_type") or ""
    mentions_icu = any(w in low for w in ICU_WORDS)
    if room == "General ward" and mentions_icu:
        flags.append({"type": "contradiction", "field": "room_type",
                      "message": "Dictation mentions ICU/HDU-level care but room type is General ward. Insurers query this mismatch."})
    v = _get(fields, "vitals") or {}
    if room == "General ward" and v.get("spo2") is not None and v["spo2"] < 90:
        flags.append({"type": "contradiction", "field": "room_type",
                      "message": f"SpO2 {v['spo2']}% with General ward. Justify ward care or change to HDU/ICU."})
    proc = (_get(fields, "procedure") or "").lower()
    if room in ("ICU", "HDU") and not mentions_icu and not any(w in proc for w in ("ventilation", "ptca", "insulin")):
        flags.append({"type": "contradiction", "field": "justification",
                      "message": f"{room} requested without an ICU-level reason in the dictation. Add why."})
    return flags


def run_checks(fields: dict, payer: str, text: str, extra_flags: list | None = None) -> dict:
    flags = list(extra_flags or []) + value_flags(fields) + contradiction_flags(fields, text)
    # downgrade confidence of fields with problems
    for f in flags:
        if f["type"] in ("impossible", "contradiction"):
            top = f["field"].split(".")[0]
            if top in fields:
                fields[top]["confidence"] = "low"
    miss = missing_items(fields, payer)
    blocking = [f for f in flags if f["type"] in ("impossible", "contradiction")]
    return {"fields": fields, "flags": flags, "missing": miss,
            "ready": not miss and not blocking}
