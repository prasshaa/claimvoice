"""Read-only ward questions for the command bar ("how many patients are under me", "any fever", "which claims are due today").

Every answer is computed from the saved cases only (never written by the AI, never invented). The AI may help the command bar
map odd phrasing to one of these kinds; the answer itself always comes from here. Role-aware: a doctor sees their own patients,
the nurse the ward, the desk the whole queue.
"""
from __future__ import annotations

import re

from . import db, engine, nursing

KINDS = {
    "count_patients": "How many patients (under me / in the ward / in the queue)",
    "alerts": "Any fever, alerts or abnormal vitals charted by the nurse",
    "claims_due": "Which claims are due today (deadlines running out)",
    "deadlines": "What deadlines are close",
    "claims_pending": "How many claims are pending",
}
CLAIM_STAGES = ("discharged", "claim_submitted", "claim_query", "claim_approved", "deducted", "claim_rejected", "review_submitted")
DONE = ("paid", "closed", "cancelled")
AFTER_WARD = CLAIM_STAGES + ("review_upheld", "arbitration", "reimbursement")

# ---- phrasing (English, Hinglish, Telugu-English) -> kind. Order matters: claims before the generic patient count.
_RX = [
    ("claims_pending", r"how many (?:claims?|files?)|(?:claims?|files?)\b.{0,16}\b(?:pending|baaki|remaining|waiting|outstanding|open|unpaid)\b|\bpending claims?\b|\bkitne claims?\b|\bclaims? kitne\b|\bclaims? entha\b|\bentha claims?\b|claims? enta\b|\benta claims?\b|number of claims?"),
    ("claims_due", r"\bclaims?\b.{0,28}\b(?:due|deadline|today|aaj|ivala|late|overdue|expir\w*|last date)\b|\b(?:due|deadline|overdue)\b.{0,20}\bclaims?\b|\bkaun se claims?\b|\bwhich claims?\b"),
    ("deadlines", r"\bdeadlines?\b|\bwhat(?:'s| is| are)? (?:overdue|running out)\b|\bwhich .{0,24}(?:due|overdue)\b|\boverdue\b|\btimers? running\b|\bclocks? running\b|\bdue soon\b|\bdeadline kya\b"),
    ("alerts", r"\b(?:any|are there|is there|koi|emaina|ఏమైనా)\b.{0,24}\b(?:fever|alerts?|abnormal|critical|red flags?|bukhar|jwaram|jvaram|high temp\w*|low spo2|sugar high)\b|\babnormal (?:vitals?|readings?|values?)\b|\b(?:who|which patients?|kisko|kis patient ko|evariki)\b.{0,24}\b(?:fever|bukhar|jwaram|jvaram|alerts?|abnormal)\b|\b(?:nurse|vitals?) alerts?\b|\bred flags?\b|\bkoi alert\b|\balerts? (?:hain?|hai|unnaya|unnaya\?)\b|\bany alerts?\b|\bshow (?:me )?(?:the )?alerts?\b|\bfever (?:wale|patients?|cases?)\b|\bbukhar (?:wale|wala|hai kya|hai)\b"),
    ("count_patients", r"how many (?:patients?|people|admissions?|beds?)|\b(?:number|count|total) of (?:my )?patients?\b|\bpatients?\b.{0,18}\b(?:count|number)\b|\bwho (?:are|is) (?:under me|my patients)|\bwhich patients? (?:do i have|are (?:under|with) me)\b|\b(?:mere |meri |mera |hamare )?kitne (?:patients?|mareez|mariz|marij|bemar)\b|\bpatients? kitne\b|\bwards? mein kitne\b|\b(?:entha|enta|yentha|yenta) mandi\b|\bpatients? (?:entha|enta) mandi\b|\bnaa patients?\b.{0,12}\bentha\b|\bwho(?:'s| is) admitted\b"),
]


_SCRIPT_Q = {
    # Telugu script (Wispr often types Telugu in Telugu script)
    "ఎవరికి": "evariki", "ఎవరికీ": "evariki", "జ్వరం": "jwaram", "జ్వరము": "jwaram", "ఉంది": "undi", "ఉన్నది": "undi",
    "ఎంత మంది": "entha mandi", "ఎంతమంది": "entha mandi", "పేషెంట్లు": "patients", "పేషంట్లు": "patients",
    "ఉన్నారు": "unnaru", "నా కింద": "naa kinda", "అలర్ట్స్": "alerts", "అలర్ట్": "alert", "ఏమైనా": "emaina",
    # Hindi (Devanagari)
    "किसको": "kisko", "किस को": "kisko", "बुखार": "bukhar", "बुख़ार": "bukhar", "है": "hai", "हैं": "hain",
    "कितने": "kitne", "मरीज़": "mareez", "मरीज": "mareez", "पेशेंट": "patients", "कोई": "koi", "अलर्ट": "alert",
}


def _latin(text: str) -> str:
    t = text or ""
    for k, v in _SCRIPT_Q.items():
        t = t.replace(k, f" {v} ")
    return re.sub(r"\s+", " ", t).strip()


def kind_of(low: str) -> str | None:
    t = _latin(low).lower().strip(" .!?")
    for k, rx in _RX:
        if re.search(rx, t):
            return k
    return None


def _mine(role: str, doctor_key: str | None) -> list[dict]:
    out = []
    for c in db.all_cases():
        if role == "doctor" and c["patient"].get("doctor_key") != doctor_key:
            continue
        out.append(c)
    return out


def _route(role: str, cid: str) -> str:
    return {"doctor": f"#/p/{cid}", "nurse": f"#/n/{cid}"}.get(role, f"#/case/{cid}/overview")


def _pt(role: str, c: dict, note: str = "", urgent: bool = False) -> dict:
    return {"case_id": c["id"], "patient": c["patient"]["name"], "bed": c["patient"].get("bed", ""), "note": note, "urgent": urgent, "route": _route(role, c["id"])}


def _left(s: int) -> str:
    if s <= 0:
        return f"overdue by {abs(s) // 3600} h" if abs(s) < 48 * 3600 else f"overdue by {abs(s) // 86400} d"
    return f"{s // 3600} h left" if s < 48 * 3600 else f"{s // 86400} d left"


def answer(kind: str, role: str, doctor_key: str | None, text: str = "") -> dict:
    role = role if role in ("doctor", "nurse") else "desk"
    cases = [c for c in _mine(role, doctor_key) if c["stage"] not in ("cancelled",)]
    who = {"doctor": "under you", "nurse": "in your ward", "desk": "in the queue"}[role]
    if kind in ("claims_due", "deadlines", "claims_pending") and role == "nurse":
        who = "in the hospital"
    pts: list[dict] = []
    lines: list[str] = []
    if kind == "count_patients":
        if role == "nurse":
            ward = [c for c in cases if c["stage"] in nursing.BED_STAGES]
            head = f"{len(ward)} patient(s) in your ward."
            pts = [_pt(role, c, engine.stage_label(c)) for c in ward]
        else:
            active = [c for c in cases if c["stage"] not in DONE]
            ward = [c for c in active if c["stage"] not in AFTER_WARD]
            after = [c for c in active if c["stage"] in AFTER_WARD]
            head = (f"{len(ward)} patient(s) in the ward {who}" if role == "doctor" else f"{len(active)} active case(s) {who}") + \
                   (f", and {len(after)} discharged with claims in progress." if role == "doctor" else f" ({len(ward)} in hospital, {len(after)} at discharge or claim).")
            pts = [_pt(role, c, engine.stage_label(c)) for c in ward + after]
    elif kind == "alerts":
        fever = bool(re.search(r"fever|bukhar|jwaram|jvaram|temp", _latin(text).lower()))
        for c in cases:
            al = nursing.open_alerts(c)
            if fever:
                al = [a for a in al if re.search(r"temperature|fever", a.get("text", ""), re.I)]
            if al:
                pts.append(_pt(role, c, "; ".join(a["text"] for a in al), urgent=True))
        what = "fever alert" if fever else "open alert"
        art = "a" if fever else "an"
        head = (f"{len(pts)} patient(s) with {art} {what} {who}." if pts else f"No {what}s {who}. Nothing abnormal is waiting for review.")
        lines = ["Alerts come from the nurse's charted vitals; they are for review only, not advice."] if pts else []
    elif kind in ("claims_due", "deadlines"):
        rows = []
        for c in cases:
            for t in engine.timers(c):
                if t["who"] != "hospital":
                    continue
                if kind == "claims_due" and not (t["key"].startswith("claim") or t["key"] in ("review", "payment")):
                    continue
                rows.append((t["seconds_left"], c, t))
        rows.sort(key=lambda x: x[0])
        soon = [r for r in rows if r[0] <= 24 * 3600]
        shown = soon or rows[:3]
        pts = [_pt(role, c, f"{t['label']} · {_left(s)} (by {t['due_ist']})", urgent=s <= 24 * 3600) for s, c, t in shown]
        what = "claim deadline(s)" if kind == "claims_due" else "deadline(s)"
        if soon:
            head = f"{len(soon)} {what} due within 24 hours or overdue."
        elif rows:
            head = f"Nothing is due in the next 24 hours. The nearest {what[:-3] if what.endswith('(s)') else what}:"
        else:
            head = f"No {what} running {who}."
    elif kind == "claims_pending":
        cl = [c for c in cases if c["stage"] in CLAIM_STAGES]
        to_sub = [c for c in cl if c["stage"] == "discharged"]
        head = f"{len(cl)} claim(s) pending {who}: {len(to_sub)} still to submit, {len(cl) - len(to_sub)} with the payer or under review."
        pts = [_pt(role, c, engine.stage_label(c), urgent=c["stage"] == "discharged") for c in cl]
    else:
        return {"kind": kind, "headline": "I can't answer that one from the saved data.", "lines": [], "patients": []}
    return {"kind": kind, "role": role, "headline": head, "lines": lines, "patients": pts}
