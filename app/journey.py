"""One workflow for every case: a six-step journey, whose turn it is, and what each role is waiting to do.

  1 Arrival & registration (desk) · 2 Admission note dictated and signed (doctor) · 3 Pre-auth within 48 h, query replies in 2 h (desk)
  4 Treatment & daily rounds (doctor, plus nurse vitals/meds) · 5 Discharge (doctor dictates, desk builds the pack; private: final bill + 3 h authorisation)
  6 Claim by day 15, queries, settlement / rejection / resubmission (desk)

The same six steps run for PM-JAY and private TPA cases; only the labels differ. `tasks(case)` is the single source for the case's journey bar,
every role's "Waiting on me" list, the voice commands ("what's waiting on me", "next task") and the hand-off notices.
"""
from __future__ import annotations

import logging

from . import db, engine, nursing

log = logging.getLogger("claimvoice")

STEP_LABELS = {
    1: ("Arrival & registration", "Desk"), 2: ("Admission note", "Doctor"), 3: ("Pre-auth", "Desk"),
    4: ("Treatment & rounds", "Doctor + nurse"), 5: ("Discharge", "Doctor, then desk"), 6: ("Claim & settlement", "Desk"),
}
PRIVATE_STEP_LABELS = {3: ("Cashless request", "Desk"), 5: ("Discharge + final bill", "Doctor, then desk"), 6: ("Settlement", "Desk")}
ROLE_LABEL = {"doctor": "Doctor", "nurse": "Nurse", "desk": "Desk", "payer": "Payer (simulated)", "patient": "Patient", "none": "—"}
STEP_OWNER = {1: "desk", 2: "doctor", 3: "desk", 4: "doctor", 5: "doctor", 6: "desk"}
DONE = ("paid", "closed")
NO_TIMER_BASE = 10 ** 9


def position(case: dict) -> int:
    """Current step 1..6; 7 = all done; 0 = cancelled."""
    st, private = case["stage"], case["payer"] != "PM-JAY"
    if st == "cancelled":
        return 0
    if st in DONE:
        return 7
    if st in ("registered", "eligible", "preauth_ready"):
        if (case.get("eligibility") or {}).get("status") != "verified":
            return 1
        if not case.get("preauth") or not engine.signed(case, "preauth"):
            return 2
        return 3
    if st in ("preauth_submitted", "preauth_query", "preauth_rejected"):
        return 3
    if st == "in_treatment":
        return 5 if (case.get("discharge_planned") or case.get("discharge")) else 4
    if st in ("discharged", "claim_submitted"):
        return 5 if private else 6
    return 6


def _tmap(case: dict) -> dict:
    return {x["key"]: x for x in engine.timers(case)}


def _ist_date(iso: str | None):
    t = db.parse(iso)
    return t.astimezone(db.IST).date() if t else None


def tasks(case: dict) -> list[dict]:
    """Everything that is waiting on someone for this case, with what to do, why, the deadline and where to click."""
    st, private, cid = case["stage"], case["payer"] != "PM-JAY", case["id"]
    if st in ("cancelled", "paid", "closed"):
        return []
    tm = _tmap(case)
    out: list[dict] = []

    def T(role, key, step, text, why, timer=None, tier=5, tab=None, mode=None, level=None):
        route = {"doctor": f"#/p/{cid}" + (f"/{mode}" if mode else ""), "desk": f"#/case/{cid}/{tab or 'overview'}", "nurse": f"#/n/{cid}"}[role]
        left = timer["seconds_left"] if timer else None
        state = timer["state"] if timer else (level or "ok")
        out.append({"key": key, "role": role, "step": step, "text": text, "why": why, "timer": timer, "state": state, "route": route,
                    "sort": (left if left is not None else (-NO_TIMER_BASE + tier if tier < 0 else NO_TIMER_BASE + tier)), "case_id": cid})

    verified = (case.get("eligibility") or {}).get("status") == "verified"
    signed = bool(case.get("preauth") and engine.signed(case, "preauth"))
    ph = "cashless request" if private else "pre-auth"
    if st in ("registered", "eligible", "preauth_ready"):
        t0 = tm.get("preauth_initiate")
        lim = "within 24 h (hospital rule)" if private else "within 48 h of registration, or the registration is auto-cancelled"
        if not verified:
            T("desk", "verify", 1, "Verify the beneficiary against the card" if not private else "Check the policy and photo ID",
              f"The {ph} can't start until the card is checked; it must start {lim}.", t0, 2, "overview")
        if not case.get("preauth"):
            T("doctor", "dictate_admission", 2, "Dictate the admission note", f"The desk builds the {ph} from your words ({lim}).", t0, 2, mode="admission")
        elif not signed:
            T("doctor", "sign_preauth", 2, "Sign off the admission note", f"The {ph} can't be sent until you sign (name, registration no., PIN).", t0, 2, mode="admission")
        if verified and signed:
            if st == "preauth_ready":
                T("desk", "send_preauth", 3, f"Send the {ph}", "Everything is checked and signed; the payer's clock starts when it is sent.", t0, 3, "preauth")
            else:
                T("desk", "build_preauth", 3, engine.next_action(case), f"Admission note is signed; the {ph} pack must go {lim}.", t0, 3,
                  "documents" if "Upload" in engine.next_action(case) else "preauth")
    elif st == "preauth_query":
        q = engine.open_query(case)
        tq = tm.get("preauth_query_reply")
        n = f" ({q['n']} of {q['max']})" if q else ""
        why = "The payer can reject the request for a late or missing reply; the limit is 2 hours." if not private else "The insurer is waiting for the reply."
        if q and not q.get("reply"):
            T("doctor", "clinical_answer", 3, f"Give the clinical answer to the payer query{n}", "Dictate the reply or the findings; the desk can send it right away.", tq, 1, mode="query")
        T("desk", "reply_query", 3, ("Send the drafted reply" if q and q.get("reply") else "Reply to the payer query") + n, why, tq, 1, "queries")
    elif st == "preauth_rejected":
        T("desk", "review_request", 3, engine.next_action(case), "Rejection can be reviewed within the review window; the patient may have to pay otherwise.", tm.get("review"), 3, "review")
        if not case.get("review"):
            T("doctor", "review_grounds", 3, "Give the grounds for the review request", "The desk needs your clinical grounds to ask the payer to reconsider.", tm.get("review"), 3, mode="review")
    elif st == "in_treatment":
        e = engine.open_enhancement(case)
        if e and e["status"] == "draft":
            if engine.signoff_key(case, "enhancement") and not engine.signed(case, "enhancement"):
                T("doctor", "sign_enhancement", 4, "Sign the enhancement request", "The extra days can't be sent to the payer without your sign-off.", None, 1, mode="enhancement")
            else:
                T("desk", "send_enhancement", 4, "Send the enhancement", "Approved days are running out; the payer decides within 6 hours.", None, 2, "treatment")
        elif not e and not (case.get("discharge_planned") or case.get("discharge")):
            s = engine.stay(case)
            if s and s["state"] != "ok":
                T("doctor", "extend_or_discharge", 4, f"Day {s['day']} of {s['approved']} approved: extend the stay or plan discharge",
                  "Days beyond the approval are not paid unless an enhancement is approved first.", None, 1, mode="enhancement", level=s["state"])
        if not case.get("discharge_planned") and not case.get("discharge"):
            today = db.now().astimezone(db.IST).date()
            if not any(_ist_date(n.get("at")) == today for n in case.get("notes", [])):
                T("doctor", "round_note", 4, "Today's round note", "The payer's claim reviewers read the daily notes (ICPs); a day without one is a gap in the file.", None, 6, mode="note")
        dis = case.get("discharge") or {}
        if case.get("discharge_planned") and not dis.get("summary"):
            T("doctor", "discharge_summary", 5, "Dictate the discharge summary", "Discharge was planned on rounds; the desk can't build the discharge pack without your summary.", None, 2, mode="discharge")
        elif dis.get("summary") and engine.signoff_key(case, "discharge") and not engine.signed(case, "discharge"):
            T("doctor", "sign_discharge", 5, "Sign the discharge summary", "The discharge pack and the claim need your signed summary.", None, 2, mode="discharge")
        elif dis.get("summary"):
            T("desk", "discharge_pack", 5, engine.next_action(case), "The summary is signed; the pack (photo, feedback form, bill) must be in TMS before the patient leaves.", None, 3, "discharge")
        if case.get("discharge_planned") or dis:
            miss = nursing.charts_missing(case)
            if miss:
                T("nurse", "charts_missing", 5, "Complete the charts before discharge: " + "; ".join(m.split(" (")[0] for m in miss),
                  "TPR chart, drug chart and nursing notes go into the claim file.", None, 4)
        vd, md = _nurse_due(case)
        if vd:
            T("nurse", "vitals_due", 4, "Chart vitals (TPR, BP, SpO2, sugar)", vd["why"], vd["timer"], 4)
        if md:
            T("nurse", "meds_due", 4, "Chart the medicine round", md["why"], md["timer"], 4)
    elif st == "discharged":
        b = engine.claim_blockers(case)
        tl = tm.get("claim_submit") or tm.get("claim_hard")
        if engine.signoff_key(case, "discharge") and not engine.signed(case, "discharge"):
            T("doctor", "sign_discharge", 5, "Sign the discharge summary", "The claim can't be sent without your signed summary.", tl, 2, mode="discharge")
        txt = b[0] if b else ("Send the final bill and discharge summary to the insurer" if private else "Submit the claim")
        T("desk", "submit_claim", 5 if private else 6, txt, "The final bill goes to the insurer for the 3-hour discharge authorisation." if private else "The claim must be in TMS by day 15 (hard stop at day 45).",
          tl, 3, "cashless" if private else "discharge")
        miss = nursing.charts_missing(case)
        if miss and not private:
            T("nurse", "charts_missing", 6, "Complete the charts for the claim: " + "; ".join(m.split(" (")[0] for m in miss), "TPR chart, drug chart and nursing notes are claim documents.", tl, 4)
    elif st == "claim_query":
        T("desk", "reply_claim_query", 6, "Reply to the claim query", "The payer can reject the claim for a late or missing reply.", tm.get("claim_query_reply"), 1, "queries")
    elif st == "claim_approved":
        cl = case.get("claim") or {}
        if private and int(cl.get("patient_payable") or 0) > 0 and not cl.get("patient_collected"):
            T("desk", "collect_share", 6, engine.next_action(case), "The patient leaves after paying their share; record the mode and receipt.", None, 2, "cashless")
    elif st in ("deducted", "claim_rejected"):
        tr = tm.get("review")
        T("desk", "review_request", 6, engine.next_action(case), "Part-paid and rejected claims can be reviewed only within the review window.", tr, 3, "review")
        if not case.get("review"):
            T("doctor", "review_grounds", 6, "Give the grounds for the review request", "The desk needs your clinical grounds to ask the payer to reconsider.", tr, 3, mode="review")
    elif st == "review_upheld":
        T("desk", "arbitration", 6, engine.next_action(case), "The review was upheld; arbitration or closing the case is the desk's decision.", None, 4, "special")
    # abnormal vitals: an alert for the doctor, never advice (one task per patient, newest alert; step 0 = not part of the step flow)
    if st in nursing.BED_STAGES:
        al = nursing.open_alerts(case)
        if al:
            a = al[-1]
            more = f" (+{len(al) - 1} earlier)" if len(al) > 1 else ""
            T("doctor", "vitals_alert", 0, f"Review the abnormal vitals charted by {a['by'].split(' (')[0]}: {a['text']}{more}",
              "Nurse alert for your review (an alert only; ClaimVoice gives no clinical advice). Acknowledge once seen.", None, -1 if any(x["level"] == "critical" for x in al) else 0,
              mode="note", level="overdue" if any(x["level"] == "critical" for x in al) else "warn")
    return out


def _nurse_due(case: dict):
    """(vitals task info, meds task info) when due within the hour or overdue; None otherwise."""
    if case["stage"] not in nursing.BED_STAGES:
        return None, None
    base = case["times"].get("in_treatment") or case["times"].get("registered")
    res = []
    for kind, every, label in (("vitals", nursing.VITALS_EVERY_S, "vitals"), ("meds", nursing.MEDS_EVERY_S, "medicine round")):
        last = nursing.last(case, kind)
        if kind == "meds" and not last and case["stage"] != "in_treatment":
            res.append(None)   # no treatment orders yet: no medicine round to chart
            continue
        start = last["at"] if last else base
        tm = engine._timer(f"nurse_{kind}", f"Chart {label}", start, every, "hospital", None)
        if tm and tm["seconds_left"] <= 3600:
            why = (f"Last {label} charted {db.ist(last['at'])}." if last else f"No {label} charted yet.") + f" Due every {every // 3600} h."
            res.append({"timer": {**tm, "state": "overdue" if tm["seconds_left"] <= 0 else "warn"}, "why": why})
        else:
            res.append(None)
    return res[0], res[1]


def journey(case: dict) -> dict:
    pos = position(case)
    private = case["payer"] != "PM-JAY"
    ts = tasks(case)
    ts.sort(key=lambda t: t["sort"])
    steps = []
    for n in range(1, 7):
        label, who = (PRIVATE_STEP_LABELS if private else {}).get(n) or STEP_LABELS[n]
        state = "cancelled" if pos == 0 else "done" if n < pos else "current" if n == pos else "todo"
        steps.append({"n": n, "label": label, "who": who, "state": state})
    owner = STEP_OWNER.get(pos)
    cur = sorted([t for t in ts if t["step"] == pos] or ts, key=lambda t: (t["sort"], t["role"] != owner))   # a tie goes to the step's owner
    prim = cur[0] if cur else None
    if prim:
        turn = prim["role"]
    elif case["stage"] in ("preauth_submitted", "claim_submitted", "review_submitted", "arbitration"):
        turn = "payer"
    elif case["stage"] == "reimbursement":
        turn = "patient"
    else:
        turn = "none"
    also = [{k: t[k] for k in ("role", "text", "route", "state")} for t in ts if prim and t is not prim and t["role"] != prim["role"]][:4]
    action = ({k: prim[k] for k in ("key", "role", "text", "why", "timer", "state", "route")} if prim
              else {"key": "wait", "role": turn, "text": engine.next_action(case), "why": "", "timer": next((x for x in engine.timers(case)), None), "state": "ok", "route": None})
    return {"steps": steps, "current": pos, "turn": turn, "turn_label": ROLE_LABEL[turn], "action": action, "also": also,
            "notices": (case.get("notices") or [])[-4:][::-1], "private": private,
            "done": pos == 7, "cancelled": pos == 0}


def brief(case: dict) -> dict:
    j = journey(case)
    return {"current": j["current"], "turn": j["turn"], "turn_label": j["turn_label"], "action": j["action"]["text"],
            "steps": [s["state"] for s in j["steps"]]}


def waiting(role: str, doctor_key: str | None = None, cases: list[dict] | None = None) -> list[dict]:
    """Prioritised 'Waiting on me' for one role across cases, ordered by deadline (alerts first)."""
    out = []
    for c in cases if cases is not None else db.all_cases():
        if role == "doctor" and doctor_key and c["patient"].get("doctor_key") != doctor_key:
            continue
        for t in tasks(c):
            if t["role"] != role:
                continue
            sn = t["step"] or max(1, min(position(c), 6))
            steplabel = (PRIVATE_STEP_LABELS if c["payer"] != "PM-JAY" else {}).get(sn) or STEP_LABELS[sn]
            out.append({**{k: t[k] for k in ("key", "role", "step", "text", "why", "timer", "state", "route", "sort", "case_id")},
                        "step_label": steplabel[0], "step_n": sn, "patient": c["patient"]["name"], "bed": c["patient"].get("bed", ""), "payer": c["payer"],
                        "stage_label": engine.stage_label(c)})
    out.sort(key=lambda x: x["sort"])
    return out


# ---------------------------------------------------------------------------
# Hand-off notices: written whenever saving a case gives another role a new task (or the case enters treatment)
# ---------------------------------------------------------------------------

HANDOFF = {
    "dictate_admission": ("Registered and verified · handed to the doctor: dictate the admission note", "doctor"),
    "sign_preauth": ("Admission note drafted · waiting for the doctor's sign-off", "doctor"),
    "build_preauth": ("Admission note signed · pre-auth pack sent to the desk", "desk"),
    "send_preauth": ("Pre-auth pack ready · sent to the desk to send", "desk"),
    "reply_query": ("Payer raised a query · the desk has 2 hours to reply", "desk"),
    "clinical_answer": ("Payer query needs the doctor's clinical answer", "doctor"),
    "sign_enhancement": ("Enhancement drafted · waiting for the doctor's sign-off", "doctor"),
    "send_enhancement": ("Enhancement signed · sent to the desk to send", "desk"),
    "discharge_summary": ("Discharge planned · doctor: dictate the summary", "doctor"),
    "sign_discharge": ("Discharge summary drafted · waiting for the doctor's sign-off", "doctor"),
    "discharge_pack": ("Discharge summary signed · pack handed to the desk", "desk"),
    "submit_claim": ("Discharged · claim handed to the desk", "desk"),
    "reply_claim_query": ("Claim query raised · the desk has 2 hours to reply", "desk"),
    "review_request": ("Payer decision received · desk: ask for a review within the window", "desk"),
    "review_grounds": ("A review request needs the doctor's clinical grounds", "doctor"),
    "collect_share": ("Discharge authorised · desk: collect the patient's share", "desk"),
    "charts_missing": ("Charts are incomplete before discharge or claim · nurse: complete them", "nurse"),
}
STAGE_NOTICE = {"eligible": [("Registered and verified · handed to the doctor: dictate the admission note", "doctor")],
                "discharged": [("Discharged · claim handed to the desk", "desk")],
                "in_treatment": [("Pre-auth approved · patient is in treatment: doctor rounds, nurse vitals and medicines", "doctor"),
                                 ("Pre-auth approved · patient is in treatment: chart vitals and medicines", "nurse")]}


def _notice(case: dict, to: str, text: str, by: str, role: str) -> None:
    ns = case.setdefault("notices", [])
    if ns and ns[-1]["text"] == text and ns[-1]["to"] == to:
        return
    ns.append({"at": db.iso(), "to": to, "text": text, "by": by, "from": role})
    del ns[:-30]


def sync(case: dict) -> None:
    """Called on every save: record hand-off notices for tasks that are new since the last save. Never breaks a save."""
    try:
        ts = tasks(case)
        keys = sorted({f"{t['role']}:{t['key']}" for t in ts})
        prev = case.get("_tkeys")
        prev_stage = case.get("_stage")
        case["_tkeys"], case["_stage"] = keys, case["stage"]
        if prev is None:
            return
        actor = db.ACTOR.get() or {}
        by, role = actor.get("name") or "ClaimVoice", actor.get("role") or "system"
        for t in ts:
            k = f"{t['role']}:{t['key']}"
            if k in prev or t["key"] not in HANDOFF:
                continue
            text, to = HANDOFF[t["key"]]
            if t["role"] != role:   # the one who just did the work doesn't need a notice about their own next task
                _notice(case, to, text, by, role)
        if prev_stage and prev_stage != case["stage"] and case["stage"] in STAGE_NOTICE:
            for text, to in STAGE_NOTICE[case["stage"]]:
                _notice(case, to, text, by, role)
    except Exception:  # noqa: BLE001
        log.exception("journey.sync failed (ignored)")


def alert_notice(case: dict, text: str, by: str) -> None:
    _notice(case, "doctor", f"Nurse alert · {text}", by, "nurse")


def handoffs_for(role: str, doctor_key: str | None = None, hours: int = 48, limit: int = 8, cases: list[dict] | None = None) -> list[dict]:
    cut = db.now().timestamp() - hours * 3600
    out = []
    for c in cases if cases is not None else db.all_cases():
        if role == "doctor" and doctor_key and c["patient"].get("doctor_key") != doctor_key:
            continue
        for n in c.get("notices", []):
            t = db.parse(n["at"])
            if n["to"] == role and t and t.timestamp() >= cut:
                out.append({**n, "case_id": c["id"], "patient": c["patient"]["name"], "bed": c["patient"].get("bed", ""), "at_ist": db.ist(n["at"])})
    out.sort(key=lambda x: x["at"], reverse=True)
    return out[:limit]
