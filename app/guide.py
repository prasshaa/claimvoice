"""'Say these' guide: what the doctor should cover for this patient's payer,
suspected diagnosis and claim stage, ticked off live from the dictation text."""
from __future__ import annotations

import re

from .data import DIAGNOSIS_EVIDENCE, PAYER_RULES, SUSPECTED_LABELS
from .parser import parse


def _v(f, k):
    return (f.get(k) or {}).get("value")


def preauth_guide(text: str, payer: str, suspected: str | None) -> dict:
    r = parse(text or "")
    f = r["fields"]
    code = _v(f, "icd10") or suspected
    vit = _v(f, "vitals") or {}
    labs = _v(f, "labs") or {}
    rules = PAYER_RULES.get(payer, PAYER_RULES["PM-JAY"])
    items = [
        {"key": "diagnosis", "label": "Diagnosis", "example": "Diagnosis diabetic ketoacidosis", "done": bool(_v(f, "diagnosis"))},
        {"key": "history", "label": "Since when + past history", "example": "vomiting since 2 days, diabetic 10 years",
         "done": bool(_v(f, "history")), "required": "history" in rules["required"]},
        {"key": "vitals", "label": "Vitals: BP, pulse, SpO2", "example": "BP 100/70, pulse 112, SpO2 97",
         "done": "bp" in vit and ("pulse" in vit or "spo2" in vit),
         "partial": f"{len([k for k in ('bp', 'pulse', 'spo2') if k in vit])}/3"},
    ]
    for path, label in DIAGNOSIS_EVIDENCE.get(code or "", []):
        top, sub = path.split(".")
        have = (labs if top == "labs" else vit).get(sub) is not None
        items.append({"key": path, "label": label, "example": "", "done": have, "evidence": True})
    if not DIAGNOSIS_EVIDENCE.get(code or ""):
        items.append({"key": "labs", "label": "Key lab / scan results", "example": "Hb 11, WBC 14000", "done": bool(labs)})
    items += [
        {"key": "procedure", "label": "Planned treatment / procedure", "example": "insulin infusion and IV fluids", "done": bool(_v(f, "procedure"))},
        {"key": "medications", "label": "Medicines", "example": "on metformin, insulin", "done": bool(_v(f, "medications")), "required": False},
        {"key": "room_type", "label": "Room: ward / ICU", "example": "admit in ICU", "done": bool(_v(f, "room_type"))},
        {"key": "justification", "label": "Why admission / why this room", "example": "needs ICU because drowsy, on insulin drip",
         "done": (f.get("justification") or {}).get("confidence") == "high"},
        {"key": "los_days", "label": "Expected days", "example": "3 days", "done": bool(_v(f, "los_days"))},
        {"key": "estimated_cost", "label": "Estimated cost", "example": "estimate 65 thousand", "done": bool(_v(f, "estimated_cost"))},
    ]
    for it in items:
        it.setdefault("required", True)
    req = [i for i in items if i["required"]]
    return {"title": f"Say these for {rules['label']}", "subtitle": SUSPECTED_LABELS.get(suspected or "", ""),
            "items": items, "covered": sum(i["done"] for i in req), "total": len(req)}


def query_guide(text: str) -> dict:
    r = parse(text or "")
    f = r["fields"]
    t = (text or "").lower()
    items = [
        {"key": "answer", "label": "Answer the exact question asked", "example": "ICU needed because…",
         "done": bool(re.search(r"because|due to|kyunki|as the|since the|needed|required", t)), "required": True},
        {"key": "evidence", "label": "Supporting value or report", "example": "ketones positive, report attached",
         "done": bool(_v(f, "labs") or _v(f, "vitals") or "attached" in t), "required": True},
        {"key": "los", "label": "Extra days (if enhancement)", "example": "2 more days", "done": bool(_v(f, "los_days")), "required": False},
        {"key": "cost", "label": "Revised estimate (if enhancement)", "example": "revised estimate 85 thousand",
         "done": bool(_v(f, "estimated_cost")), "required": False},
    ]
    req = [i for i in items if i["required"]]
    return {"title": "Say these in your reply", "subtitle": "", "items": items,
            "covered": sum(i["done"] for i in req), "total": len(req)}


def discharge_guide(text: str) -> dict:
    r = parse(text or "")
    f = r["fields"]
    t = (text or "").lower()
    items = [
        {"key": "condition", "label": "Condition at discharge", "example": "improved, stable",
         "done": bool(re.search(r"improved|stable|recovered|better|afebrile", t))},
        {"key": "treatment", "label": "Treatment given", "example": "treated with insulin infusion",
         "done": bool(_v(f, "procedure") or "treated with" in t)},
        {"key": "labs", "label": "Results at discharge", "example": "ketones negative", "done": bool(_v(f, "labs"))},
        {"key": "meds", "label": "Discharge medicines", "example": "discharge on glargine 14 units",
         "done": bool(re.search(r"discharge(?:d)? on", t) or _v(f, "medications"))},
        {"key": "follow", "label": "Follow-up", "example": "follow up after 1 week", "done": "follow" in t},
    ]
    for it in items:
        it["required"] = True
    return {"title": "Say these for the discharge summary", "subtitle": "", "items": items,
            "covered": sum(i["done"] for i in items), "total": len(items)}
