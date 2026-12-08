"""Rounds mode: one dictation covering several patients, split per patient.

Markers: bed numbers ("bed 12"), patient names (first name or full, spelling variants
like Laxmi/Lakshmi), and "next patient". Each segment is matched to an open case on
the doctor's list; the doctor confirms or fixes the match before anything is saved.
"""
from __future__ import annotations

import difflib
import re

from . import parser
from .drafts import note_from_text

PRE = ("registered", "eligible", "preauth_ready")


def _name_tokens(name: str) -> list[str]:
    return [t for t in re.findall(r"[a-z]+", name.lower()) if len(t) > 2 and t not in ("devi", "rao", "kumar", "babu")] or re.findall(r"[a-z]+", name.lower())


def _bed_no(bed: str) -> str | None:
    m = re.search(r"(\d+)\s*$", bed or "")
    return m.group(1) if m else None


def _strip_lead(chunk: str, match: dict | None) -> str:
    """Drop the spoken lead-in ("Next, bed 9, Venkat Rao.") so the saved note is clinical text only."""
    t = re.sub(r"(?i)^\s*(?:next(?: patient)?[,:.]?\s*)?(?:(?:bed|bay)(?: no\.?| number)?\s*\d{1,3}[,.:]?\s*)?", "", chunk)
    if match:
        for tok in sorted([match["patient"]["name"]] + match["patient"]["name"].split(), key=len, reverse=True):
            m = re.match(r"(?i)\s*" + re.escape(tok) + r"\b[,.:]?\s*", t)
            if m:
                t = t[m.end():]
                break
        t = re.sub(r"(?i)^(?:(?:bed|bay)(?: no\.?| number)?\s*\d{1,3}[,.:]?\s*)", "", t)
    t = t.strip(" ,.;")
    return (t[0].upper() + t[1:]) if t else chunk


def split(text: str, cases: list[dict]) -> list[dict]:
    norm = parser.normalise(text)
    low = norm.lower()
    markers: list[tuple[int, str, str]] = []  # (pos, kind, value)
    for m in re.finditer(r"\b(?:bed|bed no\.?|bed number|bay)\s*(?:no\.?\s*)?(\d{1,3})\b", low):
        markers.append((m.start(), "bed", m.group(1)))
    for m in re.finditer(r"\bnext(?: patient)?\b[,:.]?", low):
        markers.append((m.start(), "next", ""))
    words = list(re.finditer(r"[a-z]+", low))
    for c in cases:
        toks = _name_tokens(c["patient"]["name"])
        for w in words:
            if any(w.group(0) == t or (len(t) > 4 and difflib.SequenceMatcher(None, w.group(0), t).ratio() >= 0.8) for t in toks):
                markers.append((w.start(), "name", c["id"]))
    markers.sort()
    # collapse markers that sit close together (e.g. "next, bed 9, Venkat Rao")
    starts: list[int] = []
    for pos, kind, val in markers:
        if not starts or pos - starts[-1] > 45:
            starts.append(pos)
    if not starts or starts[0] > 0 and low[:starts[0]].strip(" ,.;"):
        starts = [0] + starts
    segs = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else len(norm)
        chunk = norm[s:e].strip(" ,.;\n")
        if len(chunk) < 3:
            continue
        segs.append({"start": s, "end": e, "text": chunk})
    out = []
    for seg in segs:
        mk = [m for m in markers if seg["start"] <= m[0] < seg["end"]]
        bed = next((v for _, k, v in mk if k == "bed"), None)
        by_bed = [c for c in cases if bed and _bed_no(c["patient"].get("bed", "")) == bed]
        name_ids = [v for _, k, v in mk if k == "name"]
        by_name = [c for c in cases if c["id"] in name_ids[:1]]
        match, conf, why = None, "low", "No bed number or name heard"
        if by_bed and by_name and by_bed[0]["id"] == by_name[0]["id"]:
            match, conf, why = by_bed[0], "high", f"Bed {bed} and name match"
        elif by_bed and by_name:
            match, conf, why = by_name[0], "low", f"Bed {bed} belongs to {by_bed[0]['patient']['name']} but the name heard is {by_name[0]['patient']['name']}"
        elif by_bed:
            match, conf, why = by_bed[0], "medium", f"Bed {bed} matched; name not heard"
        elif by_name:
            match, conf, why = by_name[0], "medium", "Name matched; bed not heard"
        seg["text"] = _strip_lead(seg["text"], match)
        note = note_from_text(seg["text"])
        intent = "note"
        if match and match["stage"] in PRE:
            intent = "admission"
        elif "enhancement" in note["intents"]:
            intent = "enhancement"
        elif "discharge" in note["intents"]:
            intent = "discharge"
        elif match and match["stage"] in ("preauth_query", "claim_query") and re.search(r"query|reply|asked", seg["text"].lower()):
            intent = "query_reply"
        out.append({"text": seg["text"], "case_id": match["id"] if match else None,
                    "patient": match["patient"]["name"] if match else None, "bed": match["patient"].get("bed") if match else None,
                    "confidence": conf, "why": why, "intent": intent, "summary": {"vitals": note["vitals"], "labs": note["labs"]}})
    # flag the same patient matched twice
    seen: dict[str, int] = {}
    for i, s in enumerate(out):
        if s["case_id"] in seen:
            s["confidence"] = "low"; s["why"] += " · same patient as an earlier segment (merge or reassign)"
        elif s["case_id"]:
            seen[s["case_id"]] = i
    return out
