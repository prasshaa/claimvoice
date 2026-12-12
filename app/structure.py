"""Dry-run structuring for desk-side dictation boxes (reasons, justifications, grounds, notes, query replies, enhancements,
discharge words). Nothing is saved: the UI shows the result and the user confirms (or keeps their own words) before the action.
Rules only, offline, instant."""
from __future__ import annotations

import re

from . import parser, speech
from .drafts import classify_query, infer_stage, labs_text, vitals_text, STAGE_LABELS
from .scheme import ENHANCEMENT_REASONS

CANCEL_CATS = [
    ("Patient transferred / referred", r"transfer|refer|shifted to|another hospital|higher cent"),
    ("Patient died", r"died|expired|death|passed away"),
    ("Left against advice (LAMA/DAMA)", r"lama|dama|against (?:medical )?advice|left|absconded|went home"),
    ("Wrong or duplicate registration", r"wrong|duplicate|twice|mistake|incorrect|galat"),
    ("Not eligible / card problem", r"not eligible|inactive|card|wallet|not covered|exhaust"),
    ("Patient chose to pay / go private", r"pay (?:himself|herself|cash)|private|cash patient|opted"),
    ("Admission not needed", r"not needed|opd|day care|observation only|no admission|discharged from casualty"),
]
FILLER = re.compile(r"(?i)\b(?:uh+|um+|hmm+|okay so|so basically|basically|you know|like|matlab|haan|accha)\b[,]?\s*")


def _tidy(t: str) -> str:
    t = FILLER.sub("", t)
    t = re.sub(r"\s+", " ", t).strip(" ,.;")
    t = re.sub(r"(?i)\b(\w+)(\s+\1\b)+", r"\1", t)
    return (t[:1].upper() + t[1:] + ("" if t.endswith((".", "?", "!")) else ".")) if t else ""


def structure(kind: str, text: str) -> dict:
    raw = (text or "").strip()
    if not raw:
        return {"kind": kind, "text": "", "items": [], "warnings": ["Nothing dictated yet. Tap the box and speak (or type)."], "corrections": []}
    clean, corr = speech.clean(raw)
    tidy = _tidy(clean)
    p = parser.parse(raw)
    f = p["fields"]
    items, warnings = [], []
    dx = (f.get("diagnosis") or {}).get("value")
    vit, lab = vitals_text(f), labs_text(f)
    low = clean.lower()
    if kind in ("reason", "cancel", "close"):
        cat = next((c for c, rx in CANCEL_CATS if re.search(rx, low)), None)
        items.append(["Reason type", cat or "Other (kept in your words)"])
        if len(tidy) < 12:
            warnings.append("Very short. Say what happened in a few words; it goes into the audit trail.")
    elif kind in ("justification", "grounds", "late", "resubmission"):
        if dx: items.append(["Diagnosis heard", dx])
        if vit: items.append(["Vitals", vit])
        if lab: items.append(["Reports", lab])
        if (f.get("procedure") or {}).get("value"): items.append(["Procedure / plan", f["procedure"]["value"]])
        if kind == "late":
            m = re.search(r"(?:because|due to|as|since)\s+(.{5,80})", low)
            items.append(["Cause of delay", m.group(1).strip(" .") if m else "not stated"])
            if not m: warnings.append("Say why the claim is late (e.g. “because the final bill was delayed by pharmacy reconciliation”).")
        if len(tidy) < 25:
            warnings.append("Payers reject one-liners. Add the clinical reason: findings, reports, why it can't wait.")
        if not (dx or vit or lab) and kind != "late":
            warnings.append("No clinical finding heard (diagnosis, vitals or report values). Add one if you can.")
    elif kind == "note":
        if vit: items.append(["Vitals", vit])
        if lab: items.append(["Reports", lab])
        if dx: items.append(["Diagnosis heard", dx])
    elif kind == "query":
        qs = classify_query(clean)
        items.append(["Matches standard query", ", ".join(f"{q['id']} {q['label']}" for q in qs)])
        docs = re.findall(r"\b(ecg|echo|x ?ray|cxr|usg|ultrasound|ct|mri|troponin|trop i|cag|abg|cbc|lft|rft|photo|report|op notes|discharge summary)\b", low)
        if docs: items.append(["Attachments mentioned", ", ".join(dict.fromkeys(d.upper() if len(d) <= 4 else d for d in docs))])
        if vit or lab: items.append(["Values", "; ".join(x for x in (vit, lab) if x)])
    elif kind == "enhancement":
        m = re.search(r"\b(\d+)\s+(?:more|extra|additional|aur)\s+(?:days?|din)\b", low) or re.search(r"\b(\d+)\s+(?:days?|din)\s+(?:more|aur|extra)\b", low)
        items.append(["Extra days", m.group(1) if m else "not said"])
        b = re.search(r"\b(icu|hdu|ventilator)\b", low)
        if b: items.append(["Bed", b.group(1).upper()])
        r = next((x for x in ENHANCEMENT_REASONS if re.search(x["kw"], low)), ENHANCEMENT_REASONS[3])
        items.append(["Reason (TMS list)", r["label"]])
        if vit or lab: items.append(["Today's findings", "; ".join(x for x in (vit, lab) if x)])
        if not m and not b: warnings.append("Say what changes: “2 more days”, “shift to ICU” or the added procedure.")
    elif kind == "discharge":
        typ = "Death" if re.search(r"died|expired|death", low) else "LAMA/DAMA" if re.search(r"lama|dama|against (?:medical )?advice", low) else \
            "Referred" if re.search(r"refer|transfer", low) else "Normal"
        items.append(["Discharge type heard", typ])
        st = infer_stage(clean)
        if st: items.append(["Stage", STAGE_LABELS.get(st, st)])
        meds = (f.get("medications") or {}).get("value")
        if meds: items.append(["Medicines", ", ".join(meds) if isinstance(meds, list) else str(meds)])
        fu = re.search(r"follow ?up[^.,;]{0,40}", low)
        if fu: items.append(["Follow-up", fu.group(0)])
        if vit or lab: items.append(["Condition / values", "; ".join(x for x in (vit, lab) if x)])
    for c in corr:
        items.insert(0, ["Doctor said", f"“{c['said']}” → used {c['to']} (not {c['from']})"])
    return {"kind": kind, "text": tidy, "items": items, "warnings": warnings, "corrections": corr, "original": raw}
