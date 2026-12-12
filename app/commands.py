"""Voice command bar: dictated commands (English, Hinglish, Telugu-English) -> an intent the UI carries out.

Rules first (instant, offline); the AI is asked only when no rule matches and the AI is available, and its answer is
validated against the same intent list and the ward (it can never invent a patient). Anything that changes a claim
(sign-off, discharge, undo, send) comes back with confirm=True: the UI asks before doing it, and sign-off asks for the PIN.
"""
from __future__ import annotations

import difflib
import logging
import re

from . import ask, db, engine, journey, llm, speech

log = logging.getLogger("claimvoice")

INTENTS = {
    "open_case": "Open a patient (by bed or name)",
    "start_rounds": "Start rounds",
    "next_patient": "Next patient", "prev_patient": "Previous patient",
    "reply_query": "Reply to the open query (then dictate the reply)",
    "mark_discharged": "Discharge: dictate (doctor) or update discharge (desk)",
    "approve_sign": "Approve and sign (asks for the PIN)",
    "pending": "What's waiting on me (your tasks, most urgent first)",
    "ask": "Ask the ward (read-only): how many patients, any fever/alerts, which claims are due, how many claims pending",
    "next_task": "Take me to my next task",
    "chart": "Nurse: chart vitals / medicines for a bed",
    "start_sweep": "Nurse: start a bedside sweep (several beds in one dictation)",
    "undo": "Undo the last rounds save",
    "add_note": "Add a daily note",
    "extend_stay": "Extend stay / enhancement",
    "send": "Send (pre-auth, query reply, enhancement, discharge, claim, review, final bill) after a confirm",
    "mark_ready": "Mark the pre-auth ready",
    "go": "Go to a page or tab",
    "help": "What can I say?",
    "logout": "Log out",
}
EXAMPLES = [
    ("open bed 4", "bed 4 kholo · bed 4 open cheyyi"), ("show Ramesh's case", "Ramesh ka case dikhao · Ramesh case chupinchu"),
    ("start rounds", "rounds shuru karo · rounds start cheyyi"), ("next patient", "agla patient · taruvata patient"),
    ("reply to query: ECG attached, troponin positive", "query ka jawab do · query ki reply ivvu"),
    ("mark discharged", "discharge kar do · discharge cheyyi"), ("approve and sign", "sign kar do · sign cheyyi"),
    ("what's waiting on me", "aaj kya pending hai · ivala pending enti · meri list"), ("next task", "agla kaam · taruvata pani"),
    ("undo", "undo karo · venakki"),
    ("how many patients are under me", "mere kitne patient hain · kitne patients hain"), ("any fever or alerts", "koi alert hai · kisi ko bukhar hai kya"),
    ("which claims are due today", "claims ke deadlines · aaj kaun se claim due hain"), ("how many claims are pending", "kitne claims pending hain"),
    ("chart bed 4: temp 99, pulse 88, BP 110/70, SpO2 97 (nurse)", "bed 4 ka bukhar 101, nadi 98 · inj pan 40 diya"), ("start sweep (nurse)", "vitals round shuru karo"),
    ("note for bed 9: SpO2 94 on 2 litres", "bed 9 ke liye note ..."), ("send pre-auth", "pre-auth bhejo · claim pampu (asks first)"),
    ("mark ready", "ready kar do"), ("extend stay for bed 9 by 2 days", "bed 9 do din aur"),
    ("open documents", "documents dikhao · pre-auth kholo · go to queue"),
]
TABS = {"overview": r"overview|summary", "preauth": r"pre[- ]?auth|preauth|admission", "documents": r"documents?|docs|upload|kagaz|patralu",
        "queries": r"quer(?:y|ies)", "treatment": r"treatment|enhancement|notes?", "discharge": r"discharge|claim", "review": r"review",
        "special": r"more actions|cancel|exception|implants?|arbitration|reimbursement", "handoffs": r"hand[- ]?offs?|pdf|fhir|packet",
        "audit": r"audit", "cashless": r"cashless|tpa|insurer|final bill"}
PAGES = {"sweep": r"sweep|nursing round|vitals round|bedside round", "waiting": r"waiting on me|my tasks|my list|home", "queue": r"queue|desk|home|list", "patients": r"my patients|patients|patient list", "rounds": r"rounds", "evals": r"evals?|evaluation",
         "about": r"what'?s simulated|about|simulated", "admin": r"admit|import|admin|register", "try": r"try it|guide|how to|tour"}
OPEN = r"(?:open|show|go to|goto|take me to|pull up|display|see|kholo|khol do|dikhao|dikha do|chalo|teru|terichu|chupinchu|chupinchandi|choopinchu|open cheyyi|open karo)"


def _ward(role: str, doctor_key: str | None) -> list[dict]:
    out = []
    for c in db.all_cases():
        if role == "doctor" and c["patient"].get("doctor_key") != doctor_key:
            continue
        out.append(c)
    return out


def _bed_no(bed: str) -> str | None:
    m = re.search(r"(\d+)\s*$", bed or "")
    return m.group(1) if m else None


def _find_patient(low: str, cases: list[dict]) -> tuple[dict | None, str]:
    m = re.search(r"\b(?:bed|bay|bed number|bed no\.?)\s*(\d{1,3})\b", low)
    if m:
        hits = [c for c in cases if _bed_no(c["patient"].get("bed", "")) == m.group(1)]
        live = [c for c in hits if c["stage"] not in ("paid", "closed", "cancelled")] or hits
        if re.search(r"\bbay\b", low):   # "bay 2" / "bed 2 bay" means the CCU bay, not Ward bed 2
            live = [c for c in live if "bay" in c["patient"].get("bed", "").lower()] or live
        if len(live) > 1 and re.search(r"quer|jawab|reply|answer", low):   # same number twice: the one with an open query
            live = [c for c in live if engine.open_query(c)] or live
        if live:
            return live[0], f"bed {m.group(1)}"
        return None, f"bed {m.group(1)}"
    words = re.findall(r"[a-z]+", low)
    best, score = None, 0.0
    for c in cases:
        for t in re.findall(r"[a-z]+", c["patient"]["name"].lower()):
            if len(t) < 3 or t in ("devi", "rao", "kumar", "babu", "reddy", "sharma"):
                continue
            for w in words:
                w2 = re.sub(r"(?:'s|s)$", "", w) if w.endswith(("'s",)) else w
                r = difflib.SequenceMatcher(None, w2, t).ratio()
                if r > score and r >= 0.8:
                    best, score = c, r
    if not best:   # surnames when nothing else matched ("Rao", "Reddy")
        for c in cases:
            full = c["patient"]["name"].lower()
            if full in low or any(re.search(r"\b" + re.escape(t) + r"\b", low) for t in full.split() if len(t) > 3):
                return c, c["patient"]["name"]
    return best, (best["patient"]["name"] if best else "")


def _pending(role: str, doctor_key: str | None) -> list[dict]:
    """What is waiting on this role (same list as the 'Waiting on me' home screen), most urgent first."""
    r = role if role in ("doctor", "nurse") else "desk"
    rows = []
    for it in journey.waiting(r, doctor_key if r == "doctor" else None):
        t = it.get("timer")
        rows.append({"case_id": it["case_id"], "patient": it["patient"], "bed": it["bed"], "what": it["text"], "why": it["why"], "route": it["route"], "step_label": it["step_label"],
                     "due": (f"{t['label']} by {t['due_ist']}" if t else None), "left_s": (t or {}).get("seconds_left"), "urgent": it["state"] in ("overdue", "warn")})
    return rows


def _rules(low: str, cases: list[dict], ctx: dict, role: str = "desk") -> dict | None:
    t = low.strip(" .!?")
    if not t:
        return None
    if re.fullmatch(r"(?:help|madad|sahayam|what can i (?:say|do)|commands?|kya bol sakte hain|emi cheppali)", t):
        return {"intent": "help"}
    if re.fullmatch(r"(?:log ?out|sign out|logout karo|bahar nikalo)", t):
        return {"intent": "logout"}
    if re.search(r"\bundo\b|\bvenakki\b|\bwapas (?:karo|lo)\b|\bpeeche karo\b|\brevert\b", t):
        return {"intent": "undo", "confirm": True}
    if re.search(r"\b(?:start|begin|shuru)\b.{0,12}\brounds?\b|\brounds?\b.{0,14}\b(?:start|shuru|begin|cheyyi|chalu|karo|kar do|mode)\b|^rounds$", t):
        return {"intent": "start_rounds"}
    if re.fullmatch(r"(?:(?:go to |take me to |show |what'?s |give me )?(?:my )?next (?:task|job|item|work)(?: please)?|what (?:should i|do i|to) do next|agla kaam|next kaam|agla task|taruvata pani|taruvata task|next task please)", t):
        return {"intent": "next_task"}
    if not re.search(r"^(?:please\s+)?(?:send|submit|mark|sign|approve|reply|answer|note|add|discharge|extend|chart|open|go to|bhejo|pampu)\b|\bbed\s*\d", t):
        k = ask.kind_of(t)
        if k:
            return {"intent": "ask", "kind": k, "text": t}
    if re.search(r"pending|due today|what'?s due|aaj kya|kya baaki|baaki hai|ivala|enti pending|to ?do|what do i have|waiting (?:on|for) me|who needs me|kaun intezaar|my tasks?|my list|meri list|naa pani|what should i do", t):
        return {"intent": "pending"}
    if role == "nurse" and re.search(r"\b(?:start|begin|shuru)\b.{0,14}\b(?:sweep|vitals round|nursing round|round)\b|\b(?:sweep|vitals round|nursing round)\b.{0,12}\b(?:start|shuru|cheyyi|karo|chalu)\b|^(?:sweep|vitals round|nursing round)$", t):
        return {"intent": "start_sweep"}
    if re.fullmatch(r"(?:next|next patient|next one|agla|agla patient|agle patient|taruvata|taruvata patient|tarvata patient)(?: please| karo| chalo)?", t):
        return {"intent": "next_patient"}
    if re.fullmatch(r"(?:previous|previous patient|prev|back|pichla|pichla patient|pichhla patient|mundu patient|mundu)(?: please)?", t):
        return {"intent": "prev_patient"}
    pat, heard = _find_patient(t, cases)
    if role == "nurse" and (re.search(r"\b(?:chart|record|enter|log|vitals?|tpr)\b", t) or re.search(r"\b(?:temp(?:erature)?|pulse|bp|spo2|sugar|grbs|bukhar|nadi|jwaram)\b\s*(?:is|:)?\s*\d", t)
                       or re.search(r"\b(?:inj|injection|tab|tablet|syp|neb)\b\.?\s+[a-z]", t)):
        body = re.sub(r"^(?:please\s+)?(?:chart|record|enter|log)\s+(?:the\s+)?(?:vitals?|tpr|medicines?|meds?)?\s*(?:for|of|on)?\s*", "", t).strip(" :,-")
        return {"intent": "chart", "case": pat, "text": body or t}
    m = re.search(r"\b(?:reply|answer|respond|jawab|javab|reply ivvu|samadhanam)\b.{0,20}\b(?:query|queries|quary|kweri)\b|\b(?:query|queries)\b.{0,20}\b(?:reply|answer|jawab|javab|ivvu)\b", t)
    if m:
        rest = re.split(r"[:,-]\s*|\bsaying\b|\bthat\b|\bki\b\s", t[m.end():], maxsplit=1)
        text = rest[1].strip() if len(rest) > 1 else t[m.end():].strip(" :,")
        text = re.sub(r"^(?:do|karo|kar do|ivvu|cheyyi|to|for)\b\s*", "", text).strip()
        return {"intent": "reply_query", "case": pat, "text": text if len(text) > 3 else ""}
    if re.search(r"\bmark (?:it |as |the pre-?auth )?ready\b|\bready (?:karo|kar do|cheyyi)\b", t):
        return {"intent": "mark_ready", "case": pat, "confirm": True}
    if re.search(r"\b(?:send|submit|bhejo|bhej do|pampu|pampinchu|pampandi)\b", t):
        target = next((k for k, rx in (("resubmission", r"resubmi"), ("query", r"quer|reply|jawab"), ("enhancement", r"enhanc|extension|extend"),
                                       ("discharge", r"discharg"), ("final_bill", r"final bill|bill"), ("claim", r"claim"), ("review", r"review"),
                                       ("preauth", r"pre-?auth|preauth|cashless|request")) if re.search(rx, t)), None)
        return {"intent": "send", "target": target, "case": pat, "confirm": True}
    if re.search(r"\b(?:approve|sign|e-?sign|signature)\b|sign kar|sign cheyyi|sign karo|manzoor", t):
        return {"intent": "approve_sign", "case": pat, "confirm": True}
    if re.search(r"\bdischarg|chhutti|chutti|intiki pampu|ghar bhejo", t) and not re.search(r"\b(?:open|show|go to|tab|dikhao)\b", t):
        return {"intent": "mark_discharged", "case": pat, "confirm": True}
    m = re.search(r"\b(?:extend|extension|enhancement|more days|aur din|din aur|inka rojulu)\b", t)
    if m:
        hi = {"ek": "1", "do": "2", "teen": "3", "char": "4", "chaar": "4", "paanch": "5", "okati": "1", "oka": "1", "rendu": "2", "moodu": "3", "naalugu": "4"}
        t2 = re.sub(r"\b(" + "|".join(hi) + r")(?=\s+(?:more\s+)?(?:days?|din|dino|rojulu|roju)\b)", lambda x: hi[x.group(1)], t)
        d = re.search(r"\b(\d{1,2})\s*(?:more\s+)?(?:days?|din|dino|rojulu|roju)\b", t2)
        return {"intent": "extend_stay", "case": pat, "text": t, **({"days": int(d.group(1))} if d and 1 <= int(d.group(1)) <= 30 else {})}
    m = re.search(r"\b(?:note|add note|daily note|progress note)\b(?:\s+(?:for|on|ke liye|ki)\s+[^:,]*)?[:,-]?\s*(.*)$", t)
    if m and (m.group(1) or pat):
        body = m.group(1).strip()
        body = re.sub(r"^(?:for|on)?\s*(?:bed\s*\d{1,3}|[a-z]+)?\s*[:,-]\s*", "", body) if ":" in t or "," in t else body
        return {"intent": "add_note", "case": pat, "text": body}
    for tab, rx in TABS.items():
        if re.search(r"\b(?:" + rx + r")\b", t) and (re.search(OPEN, t) or len(t.split()) <= 3 or pat):
            return {"intent": "go", "tab": tab, "case": pat}
    for page, rx in PAGES.items():
        if re.search(r"\b(?:" + rx + r")\b", t) and (re.search(OPEN, t) or len(t.split()) <= 3):
            return {"intent": "go", "page": page}
    if pat and (re.search(OPEN, t) or re.search(r"\bcase\b|\bpatient\b|\bbed\b", t) or len(t.split()) <= 3):
        return {"intent": "open_case", "case": pat, "heard": heard}
    if heard.startswith("bed") and not pat:
        return {"intent": "open_case", "case": None, "heard": heard}
    return None


AI_SYSTEM = """You map a hospital user's short dictated command (English, Hinglish or Telugu-English, from speech-to-text) to ONE intent.
Intents: open_case, start_sweep, next_task, chart, start_rounds, next_patient, prev_patient, reply_query, mark_discharged, approve_sign, pending, undo, add_note,
extend_stay, send, mark_ready, go, help, logout, ask, unknown. For ask also give "kind": count_patients (how many patients), alerts (fever, alerts, abnormal vitals), claims_due (claims due today), deadlines (what is due soon), claims_pending (how many claims pending); the answer is computed from saved data, never by you. For go also give "tab" (overview, preauth, documents, queries, treatment, discharge, review,
special, handoffs, audit, cashless) or "page" (queue, patients, rounds, evals, about, admin, try). If the command names a patient,
give "patient_id" ONLY from the ward list (by bed number or name); otherwise null. For reply_query / add_note give the dictated
"text" after the command words, else "". Answer JSON only: {"intent": "...", "patient_id": null, "tab": null, "page": null, "text": ""}"""


def _chips(role: str) -> list[str]:
    return {"doctor": ["how many patients are under me", "any fever or alerts", "what's waiting on me", "start rounds"],
            "nurse": ["how many patients in my ward", "any fever or alerts", "what's waiting on me", "start sweep"]}.get(
        role, ["what's waiting on me", "which claims are due today", "how many claims are pending", "open bed 4"])


def interpret(text: str, role: str, doctor_key: str | None, ctx: dict | None = None) -> dict:
    ctx = ctx or {}
    raw = (text or "").strip()
    if not raw:
        return {"intent": "none", "say": "Say a command, for example “open bed 4” or “what's pending today”.", "engine": "rules"}
    if len(raw) > 600:
        return {"intent": "none", "say": "That's a dictation, not a command. Put it in the dictation box of the patient (or say “note for bed 4: …”).",
                "engine": "rules"}
    cases = _ward(role, doctor_key)
    clean, corr = speech.clean(raw, sorted({t for c in cases for t in c["patient"]["name"].split() if len(t) > 2}))
    low = clean.lower()
    r = _rules(low, cases, ctx, role)
    engine_used = "rules"
    if r is None and llm.available():
        try:
            ward = "; ".join(f"{c['id']}: {c['patient']['name']}, {c['patient'].get('bed', '')}" for c in cases if c["stage"] not in ("paid", "closed", "cancelled"))
            a = llm.chat_json(AI_SYSTEM, f"Ward: {ward}\nCurrent page: {ctx.get('route', '')}\nCommand: {raw}", max_tokens=200)
            it = a.get("intent")
            if it in INTENTS:
                pid = a.get("patient_id")
                pat = next((c for c in cases if c["id"] == pid), None)
                r = {"intent": it, "case": pat, "tab": a.get("tab") if a.get("tab") in TABS else None,
                     "page": a.get("page") if a.get("page") in PAGES else None, "text": str(a.get("text") or "")[:2000], "kind": a.get("kind") if a.get("kind") in ask.KINDS else None,
                     "confirm": it in ("approve_sign", "mark_discharged", "undo", "send", "mark_ready")}
                if it == "go" and not (r["tab"] or r["page"]):
                    r = None
                if it == "ask" and not r["kind"]:
                    r = None
                engine_used = "ai" if r else "rules"
        except Exception as e:  # noqa: BLE001  AI down: the rules answer stands
            log.warning("AI command fallback failed: %s", e)
    if r is None:
        return {"intent": "unknown", "engine": "rules", "corrections": corr, "chips": _chips(role),
                "say": "I can open patients, answer ward questions, add notes, start rounds… Try:"}
    pat = r.pop("case", None)
    if r.get("text") and engine_used == "rules":   # keep the doctor's capitals ("ECG", "Trop I")
        i = low.find(r["text"])
        if i >= 0:
            r["text"] = clean[i:i + len(r["text"])]
    out = {"engine": engine_used, "corrections": corr, **r}
    if pat:
        out.update(case_id=pat["id"], patient=pat["patient"]["name"], bed=pat["patient"].get("bed"))
    elif r["intent"] in ("reply_query", "mark_discharged", "approve_sign", "add_note", "extend_stay", "send", "mark_ready", "go", "chart") and ctx.get("case_id"):
        c = next((c for c in cases if c["id"] == ctx["case_id"]), None)
        if c:
            out.update(case_id=c["id"], patient=c["patient"]["name"], bed=c["patient"].get("bed"))
    it = out["intent"]
    if it == "open_case" and not out.get("case_id"):
        out.update(intent="unknown", say=f"No patient at {out.get('heard') or 'that bed/name'} in {'your list' if role == 'doctor' else 'the queue'}.")
    elif it in ("reply_query", "mark_discharged", "approve_sign", "add_note", "extend_stay", "send", "mark_ready") and not out.get("case_id"):
        out["say"] = "Which patient? Open the patient first or say it with the bed, e.g. “" + {"reply_query": "reply to query for bed 2", "mark_discharged": "discharge bed 4",
                     "approve_sign": "sign bed 12", "add_note": "note for bed 9: SpO2 94", "extend_stay": "extend stay for bed 9 by 2 days",
                     "send": "send pre-auth for bed 12", "mark_ready": "mark ready bed 12"}[it] + "”."
        out["intent"] = "need_patient"
    elif it in ("pending", "next_task"):
        out["items"] = _pending(role, doctor_key)
        if it == "next_task":
            out["say"] = (f"Next: {out['items'][0]['patient']} · {out['items'][0]['what']}" if out["items"] else "Nothing is waiting on you. All clear.")
        else:
            out["say"] = f"{len(out['items'])} thing(s) waiting on you" + (f", {sum(i['urgent'] for i in out['items'])} urgent." if out["items"] else ". All clear.")
    elif it == "ask":
        out["answer"] = ask.answer(out.get("kind") or "", role, doctor_key, out.pop("text", "") or raw)
        out["say"] = out["answer"]["headline"]
    elif it == "help":
        out["examples"] = EXAMPLES
        out["say"] = "Here's what you can say."
    elif it == "reply_query" and out.get("case_id"):
        c = db.get(out["case_id"])
        if not engine.open_query(c):
            out.update(intent="unknown", say=f"{c['patient']['name']} has no open query.")
    if "say" not in out:
        who = f"{out['patient']} ({out.get('bed')})" if out.get("patient") else ""
        out["say"] = {"open_case": f"Opening {who}", "start_rounds": "Starting rounds", "next_patient": "Next patient", "prev_patient": "Previous patient",
                      "reply_query": f"Reply to the query for {who}" + (": text filled in, check and save" if out.get("text") else ": dictate the reply"),
                      "mark_discharged": f"Discharge for {who}", "approve_sign": f"Sign off for {who}: enter your PIN", "undo": "Undo the last rounds save?",
                      "add_note": f"Daily note for {who}", "send": f"Send {(out.get('target') or '').replace('_', ' ') or 'this step'} for {who}?",
                      "mark_ready": f"Mark the pre-auth ready for {who}?", "chart": f"Chart for {who or 'the bed'}: check the values, then save", "start_sweep": "Starting the bedside sweep", "extend_stay": f"Extend stay for {who}", "logout": "Logging out",
                      "go": f"Opening {out.get('tab') or out.get('page')}" + (f" for {who}" if who and out.get("tab") else "")}.get(it, "OK")
    return out
