"""Rounds mode: one dictation covering several patients, split per patient.

AI first (when a key is configured): the model splits using the ward list, so names said after the
findings, no "next", pronouns and returning to an earlier patient are handled. Rules fallback
otherwise (or if the AI fails). Either way the confidence is computed here, the same way:

  high   = the bed number and the name heard in that part point to the same patient
  medium = only one of them was heard
  low    = neither was heard, they conflict, or the patient already has an earlier part

A part that names nobody is NEVER attached to the previous patient by the rules: it is returned
unassigned (case_id None, low) and the doctor must pick the patient before saving.
"""
from __future__ import annotations

import difflib
import logging
import re

from . import llm, parser
from .drafts import note_from_text

log = logging.getLogger("claimvoice")
PRE = ("registered", "eligible", "preauth_ready")
COMMON = {"devi", "rao", "kumar", "babu", "reddy", "bai", "begum", "sharma", "naidu", "garu", "bhai"}
NEXT_RX = r"\b(?:next(?: patient| one)?|agla patient|agle patient|aglaa patient|taruvata patient|taruvata)\b[,:.]?"
BED_RX = r"\b(?:bed|bay|bed no\.?|bed number)\s*(?:no\.?|number)?\s*(\d{1,3})\b"
IDENTITY_CUE = r"(?:this is|that is|that was|this was|he is|she is|patient is|ye|yeh|ee|idi|for)\s+(?:mr\.?|mrs\.?|ms\.?)?\s*$"
RETURN_WORDS = r"(?:going back to|back to|returning to|wapas)"
RETURN_CUE = RETURN_WORDS + r"\s*$"


def _name_tokens(name: str) -> list[str]:
    toks = re.findall(r"[a-z]+", name.lower())
    return [t for t in toks if len(t) > 2 and t not in COMMON] or toks


def _sim(a: str, b: str) -> bool:
    return a == b or (len(b) > 4 and len(a) > 3 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.8)


def _ward_tokens(cases: list[dict]) -> dict[str, list[str]]:
    """Name tokens that identify one patient only (drops surnames shared on the ward, e.g. two Kumaris)."""
    allt = {c["id"]: re.findall(r"[a-z]+", c["patient"]["name"].lower()) for c in cases}
    out = {}
    for c in cases:
        mine = _name_tokens(c["patient"]["name"])
        uniq = [t for t in mine if not any(_sim(t, o) or _sim(o, t) for cid, ts in allt.items() if cid != c["id"] for o in ts)]
        out[c["id"]] = uniq or mine
    return out


def _bed_no(bed: str) -> str | None:
    m = re.search(r"(\d+)\s*$", bed or "")
    return m.group(1) if m else None


def _strip_lead(chunk: str, match: dict | None) -> str:
    """Drop the spoken lead-in ("Next, bed 9, Venkat Rao.") so the saved note is clinical text only."""
    t = re.sub(r"(?i)^\s*(?:" + NEXT_RX + r"\s*)?(?:(?:bed|bay)(?: no\.?| number)?\s*\d{1,3}[,.:]?\s*)?", "", chunk)
    if match:
        for tok in sorted([match["patient"]["name"]] + match["patient"]["name"].split(), key=len, reverse=True):
            m = re.match(r"(?i)\s*" + re.escape(tok) + r"\b[,.:]?\s*", t)
            if m:
                t = t[m.end():]
                break
        t = re.sub(r"(?i)^(?:(?:bed|bay)(?: no\.?| number)?\s*\d{1,3}[,.:]?\s*)", "", t)
    t = t.strip(" ,.;")
    return (t[0].upper() + t[1:]) if t else chunk


def _bed_cases(cases: list[dict], word: str, num: str) -> list[str]:
    """Cases at bed number `num`; "bay 2" prefers a bay (CCU / Bay 2), "bed 2" prefers a ward bed, whichever is the only match otherwise."""
    hit = [c for c in cases if _bed_no(c["patient"].get("bed", "")) == num]
    same = [c for c in hit if ("bay" in c["patient"].get("bed", "").lower()) == (word.lower().startswith("bay"))]
    return [c["id"] for c in (same or hit)]


def _heard(text: str, cases: list[dict]) -> tuple[list[str], list[str]]:
    """Patients whose bed number / name is heard in this text (in order of first mention)."""
    low = parser.normalise(text).lower()
    beds, names = [], []
    for m in re.finditer(BED_RX, low):
        for cid in _bed_cases(cases, m.group(0), m.group(1)):
            if cid not in beds:
                beds.append(cid)
    words = re.findall(r"[a-z]+", low)
    wt = _ward_tokens(cases)
    for c in cases:
        if any(_sim(w, t) for t in wt[c["id"]] for w in words):
            names.append(c["id"])
    return beds, names


def _score(text: str, cases: list[dict], proposed: str | None, engine: str) -> tuple[str | None, str, str]:
    """(case_id, confidence, why) from what is actually heard in the part."""
    beds, names = _heard(text, cases)
    nm = {c["id"]: c["patient"]["name"] for c in cases}
    b, n = (beds[0] if beds else None), (names[0] if len(names) == 1 else (proposed if proposed in names else (names[0] if names else None)))
    if len(set(beds) | set(names)) > 1 and b and n and b == n:
        others = ", ".join(nm[x] for x in dict.fromkeys(beds + names) if x != b)
        return b, "low", f"Also heard {others} in this part: split it if it covers two patients"
    if b and n and b == n:
        return b, "high", "Bed and name both point to this patient"
    if b and n:
        pick = proposed if proposed in (b, n) else n
        return pick, "low", f"Conflict: bed belongs to {nm[b]}, name heard is {nm[n]}"
    if b or n:
        x = b or n
        if proposed and proposed != x and engine == "ai":
            return x, "low", f"AI suggested {nm.get(proposed, proposed)} but {'bed' if b else 'name'} heard is {nm[x]}"
        return x, "medium", "Only the bed number heard" if b else "Only the name heard"
    if proposed and engine == "ai" and proposed in nm:
        return proposed, "low", "No bed or name heard; AI linked it from context (check)"
    return None, "low", "No bed or name heard: pick the patient"


def _rules_parts(text: str, cases: list[dict]) -> list[str]:
    norm = parser.normalise(text)
    low = norm.lower()
    markers: list[tuple[int, int, str, str | None]] = []   # (start, end, kind, case id)
    for m in re.finditer(BED_RX, low):
        cid = next(iter(_bed_cases(cases, m.group(0), m.group(1))), None)
        markers.append((m.start(), m.end(), "bed", cid))
    for m in re.finditer(NEXT_RX, low):
        markers.append((m.start(), m.end(), "next", None))
    words = list(re.finditer(r"[a-z]+", low))
    wt = _ward_tokens(cases)
    for c in cases:
        hits = [w for w in words if any(_sim(w.group(0), t) for t in wt[c["id"]])]
        for w in hits:
            if not any(abs(w.start() - m[0]) < 12 and m[3] == c["id"] and m[2] == "name" for m in markers):
                markers.append((w.start(), w.end(), "name", c["id"]))
    markers.sort()
    starts: list[int] = []
    last_end = -999
    last_kind = ""
    seg_ids: set = set()   # patients named in the current part
    for pos, end, kind, cid in markers:
        before = low[max(0, pos - 25):pos]
        gap = low[last_end:pos] if last_end >= 0 else ""
        if kind == "next":
            if starts and last_kind == "next" and pos - last_end <= 3:
                continue   # "next patient" matched twice
            starts.append(pos); last_end, seg_ids, last_kind = end, set(), "next"
            continue
        last_kind = kind
        close = starts and 0 <= pos - last_end <= 45
        if starts and not seg_ids and (close or re.search(IDENTITY_CUE, before)):
            seg_ids.add(cid); last_end = end      # "Next, bed 9 ..." or "... this is Ramesh": names the current part
            continue
        if starts and cid in seg_ids:
            last_end = end; continue              # same patient again ("bed 9, Venkat Rao")
        gapw = re.sub(r"\b(?:uh|um|so|ok|okay|the|patient|mr|mrs|ms|is|this|ji|garu|bed|number|no)\b", "", gap).strip(" ,.:-")
        if close and not re.search(r"[.;!?]", gap) and not gapw:
            seg_ids.add(cid); last_end = end      # adjacent bed + name that disagree: keep together, scored as a conflict
            continue
        start = pos
        m = re.search(RETURN_CUE, before)          # "going back to Lakshmi": keep the cue out of the previous part
        if m:
            start = pos - (len(before) - m.start())
        starts.append(start); last_end, seg_ids = end, {cid}
    if starts and 0 < starts[0] and re.fullmatch(r"[\s,.:]*(?:(?:bed|bay|number|no|so|uh|um|umm|haan|ok|okay|first|patient|right|\d{1,3})[\s,.:]*)*", low[:starts[0]]):
        starts[0] = 0   # a short spoken lead-in ("bed number so 12") belongs to the first patient
    if not starts or (starts[0] > 0 and low[:starts[0]].strip(" ,.;")):
        starts = [0] + starts
    parts = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else len(norm)
        chunk = norm[s:e].strip(" ,.;\n")
        if len(chunk) >= 3:
            parts.append(chunk)
    return parts


def split(text: str, cases: list[dict], use_ai: bool | None = None) -> list[dict]:
    from . import speech
    names = sorted({t for c in cases for t in re.findall(r"[A-Za-z]+", c["patient"]["name"]) if len(t) > 2})
    text, corrections = speech.clean(text, names)
    engine, warning, raw = "rules", None, None
    if (use_ai if use_ai is not None else llm.available()):
        try:
            ward = [{"id": c["id"], "name": c["patient"]["name"], "bed": c["patient"].get("bed", "")} for c in cases]
            raw = [(str(p["text"]), p.get("patient_id")) for p in llm.split_rounds(text, ward)]
            engine = "ai"
        except Exception as e:
            log.warning("AI rounds split failed, using rules: %s", e)
            warning = f"AI unavailable ({e}); split by rules"
    if raw is None:
        raw = [(p, None) for p in _rules_parts(text, cases)]
    out, seen = [], {}
    for txt, proposed in raw:
        cid, conf, why = _score(txt, cases, proposed if any(c["id"] == proposed for c in cases) else None, engine)
        match = next((c for c in cases if c["id"] == cid), None)
        clean = _strip_lead(txt, match)
        note = note_from_text(clean)
        intent = "note"
        if match and match["stage"] in PRE:
            intent = "admission"
        elif "enhancement" in note["intents"]:
            intent = "enhancement"
        elif "discharge" in note["intents"]:
            intent = "discharge"
        elif match and match["stage"] in ("preauth_query", "claim_query") and re.search(r"query|reply|asked", clean.lower()):
            intent = "query_reply"
        if cid and cid in seen:
            conf = "low"
            why += " · this patient already has an earlier part (merge, or keep if you returned to them)"
        if cid:
            seen.setdefault(cid, len(out))
        out.append({"text": clean, "case_id": cid, "patient": match["patient"]["name"] if match else None,
                    "bed": match["patient"].get("bed") if match else None, "confidence": conf, "why": why, "intent": intent,
                    "engine": engine, "summary": {"vitals": note["vitals"], "labs": note["labs"]}})
    if warning and out:
        out[0]["warning"] = warning
    for cr in corrections:   # "Doctor said: no wait, bed 2" is shown on the part it changed
        seg = next((o for o in out if cr["to"].lower() in o["text"].lower()), out[0] if out else None)
        if seg is not None:
            seg.setdefault("corrections", []).append(cr)
    return out
