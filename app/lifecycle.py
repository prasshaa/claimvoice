"""Everything that happens off the happy path: cancellations, resubmission, SHA exception, add-on implants, staged surgeries,
DRG lines, arbitration and the private-insurance reimbursement pack.

Rules come from the TMS provider manual v12 (2.2 registration cancel, 2.4 pre-auth cancel, 2.6 resubmission, 2.8 multiple procedures,
2.10 DRG) and HBP 2022 (2.2). The payer side is SIMULATED, as everywhere else in ClaimVoice: decisions carry SIM- references.
"""
from __future__ import annotations

import copy
import datetime as dt

from . import db, drafts, engine
from . import packages as P
from .engine import Blocked, move, package_total
from .scheme import PMJAY

PRE_AUTH_STAGES = ("registered", "eligible", "preauth_ready")
PAST_CLAIM = ("claim_submitted", "claim_query", "claim_approved", "deducted", "claim_rejected", "review_submitted", "paid", "closed", "cancelled")


def _reason(text: str, what: str, n: int = 6) -> str:
    t = (text or "").strip()
    if len(t) < n:
        raise Blocked(f"Give a reason for {what} (it is kept in the audit trail).")
    return t[:400]


def _sim(case: dict, action: str, outcome: str, detail: str, role: str, actor: str, workflow: str = "12") -> dict:
    from .simulate import _log
    return _log(case, action, outcome, detail, role, actor, workflow)


# ---------------------------------------------------------------------------
# Cancellations (TMS 2.2 and 2.4) and the 48 h auto-cancel
# ---------------------------------------------------------------------------

def cancel_registration(case: dict, reason: str, role: str, actor: str) -> dict:
    if case["stage"] not in PRE_AUTH_STAGES:
        raise Blocked("Registration can be cancelled only before pre-auth is initiated (TMS manual 2.2). "
                      "After that, use 'Cancel pre-auth' (until discharge is updated).")
    case["cancel"] = {"kind": "registration", "reason": _reason(reason, "cancelling the registration"), "at": db.iso(), "by": actor, "role": role}
    move(case, "cancelled", role, actor, f"Registration cancelled: {case['cancel']['reason']}")
    return case["cancel"]


def cancel_preauth(case: dict, reason: str, role: str, actor: str) -> dict:
    private = case["payer"] != "PM-JAY"
    what = "cancelling the cashless request" if private else "cancelling the pre-auth"
    if case["stage"] in PRE_AUTH_STAGES:
        raise Blocked("Nothing has been sent yet: use 'Cancel registration' instead.")
    if case["stage"] not in ("preauth_submitted", "preauth_query", "in_treatment"):
        raise Blocked("Pre-auth can be cancelled only until discharge is updated (TMS manual 2.4). This case is past that point.")
    reason = _reason(reason, what)
    for e in case.get("enhancements", []):
        if e["status"] in ("draft", "submitted"):
            e["status"] = "withdrawn"
    for r in case.get("resubmissions", []):
        if r["status"] in ("draft", "submitted"):
            r["status"] = "withdrawn"
    for q in case.get("queries", []):
        if q["status"] == "open":
            q["status"] = "withdrawn"
    kind = "cashless" if private else "preauth"
    case["cancel"] = {"kind": kind, "reason": reason, "at": db.iso(), "by": actor, "role": role, "from_stage": case["stage"]}
    ref = _sim(case, "Cancel cashless request" if private else "Pre-auth cancellation", "Cancelled", reason, role, actor, "private" if private else "12")
    case["cancel"]["ref"] = ref["ref"]
    move(case, "cancelled", role, actor, f"{'Cashless request' if private else 'Pre-auth'} cancelled: {reason}")
    return case["cancel"]


def sweep(case: dict) -> bool:
    """PM-JAY: a registration whose pre-auth is not started within 48 h is cancelled automatically (TMS 2.2). Returns True if it changed."""
    if case["payer"] != "PM-JAY" or case["stage"] not in PRE_AUTH_STAGES:
        return False
    t0 = db.parse(case["times"].get("registered"))
    if not t0 or db.now() - t0 < dt.timedelta(seconds=PMJAY["deadlines"]["preauth_initiate"]["seconds"]):
        return False
    case["cancel"] = {"kind": "auto", "reason": "Pre-auth not initiated within 48 hours of registration", "at": db.iso(), "by": "ClaimVoice (rule)", "role": "system"}
    move(case, "cancelled", "system", "ClaimVoice (rule)", case["cancel"]["reason"])
    return True


def sweep_all() -> None:
    for c in db.all_cases():
        if sweep(c):
            db.put(c)


# ---------------------------------------------------------------------------
# Resubmission while under treatment (TMS 2.6)
# ---------------------------------------------------------------------------

def resubmit_draft(case: dict, reason: str, codes: list[str], bed: str | None, days: int | None, role: str, actor: str) -> dict:
    if case["payer"] != "PM-JAY":
        raise Blocked("Resubmission is a PM-JAY (TMS) step. For a private insurer send a revised estimate through an enhancement.")
    if case["stage"] != "in_treatment":
        raise Blocked("Pre-auth can be resubmitted only while the patient is under treatment (TMS manual 2.6).")
    if engine.open_enhancement(case) or engine.open_resubmission(case):
        raise Blocked("Close the open enhancement / resubmission first: only one request is open at a time.")
    reason = _reason(reason, "the resubmission", 10)
    codes = [c for c in codes if c]
    if not codes:
        raise Blocked("Choose the package(s) to resubmit with.")
    trial = copy.deepcopy(case)
    pk = drafts.set_package(trial, codes[0], bed, days, codes[1:])
    cur = case.get("package") or {}
    same = [x["code"] for x in pk.get("lines", [{"code": pk["code"]}])] == [x["code"] for x in cur.get("lines", [{"code": cur.get("code")}])] and pk.get("bed") == cur.get("bed") and (not (P.get(pk["code"]) or {}).get("per_day") or pk.get("days") == cur.get("days"))
    if same:
        raise Blocked("This is the same package, bed and days as the approved pre-auth. Nothing to resubmit.")
    n = len(case.get("resubmissions", [])) + 1
    r = {"id": f"RS{n}", "reason": reason, "proposed": pk, "from": {k: cur.get(k) for k in ("code", "bed", "days", "amount", "basis", "lines")},
         "delta": int(pk["amount"]) - int(cur.get("amount") or 0), "status": "draft", "drafted_at": db.iso(), "by": actor}
    case.setdefault("resubmissions", []).append(r)
    db.audit(case["id"], role, actor, f"Resubmission {r['id']} drafted", f"{cur.get('code')} → {pk['code']} · ₹{int(cur.get('amount') or 0):,} → ₹{pk['amount']:,} · {reason}")
    return r


def resubmit_send(case: dict, outcome: str, role: str, actor: str) -> dict:
    r = engine.open_resubmission(case)
    if not r or r["status"] != "draft":
        raise Blocked("There is no resubmission draft to send.")
    if not engine.signed(case, "resubmission"):
        raise Blocked("The doctor has to sign off the resubmission (name, registration no., PIN) before it is sent.")
    if case["stage"] != "in_treatment":
        raise Blocked("Resubmission is possible only while the patient is under treatment.")
    r["status"], r["sent_at"] = "submitted", db.iso()
    if outcome in ("auto", "approve"):
        case.setdefault("package_history", []).append({**(case.get("package") or {}), "replaced_at": db.iso(), "by_resubmission": r["id"]})
        case["package"] = {**r["proposed"], "confirmed": True}
        case["approved_amount"] = package_total(case)
        r["status"] = "approved"
        e = _sim(case, "Pre-auth resubmission", "Approved", f"{r['id']}: {r['from'].get('code')} → {r['proposed']['code']} (₹{r['proposed']['amount']:,})", role, actor)
    else:
        r["status"] = "rejected"
        e = _sim(case, "Pre-auth resubmission", "Rejected", f"{r['id']}: the earlier approval stands", role, actor)
    r["ref"] = e["ref"]
    return e


# ---------------------------------------------------------------------------
# SHA exception: medical + surgical package together (HBP 2.2)
# ---------------------------------------------------------------------------

def request_exception(case: dict, codes: list[str], justification: str, bed: str | None, days: int | None, role: str, actor: str) -> dict:
    if case["payer"] != "PM-JAY":
        raise Blocked("The exception request goes to the State Health Agency (SHA) for PM-JAY cases.")
    if case["stage"] not in (*PRE_AUTH_STAGES, "in_treatment", "preauth_query"):
        raise Blocked("An SHA exception is requested before pre-auth is decided, or mid-stay while the patient is under treatment.")
    codes = list(dict.fromkeys(c for c in codes if c))
    for c in codes:
        if c not in P.PACKAGES:
            raise Blocked(f"Unknown package code {c}")
    types = {P.PACKAGES[c]["type"] for c in codes}
    if len(codes) < 2 or types != {"M", "S"}:
        raise Blocked("An exception is needed only to book one medical and one surgical package together. Pick at least one of each.")
    if len(codes) > 3:
        raise Blocked("Request at most three packages in one exception.")
    just = _reason(justification, "the exception (clinical need for both packages)", 20)
    ex = case.get("exception")
    if ex and ex["status"] == "requested":
        raise Blocked("An exception request is already waiting for the SHA.")
    case["exception"] = {"id": f"EX{(int(ex['id'][2:]) + 1) if ex else 1}", "kind": "medical_surgical", "codes": codes, "justification": just, "bed": bed, "days": days,
                         "status": "requested", "requested_at": db.iso(), "by": actor}
    e = _sim(case, "SHA exception request", "Sent to State Health Agency", f"{', '.join(codes)} together: {just}", role, actor, "SHA")
    case["exception"]["ref"] = e["ref"]
    return case["exception"]


def decide_exception(case: dict, outcome: str, note: str, role: str, actor: str) -> dict:
    ex = case.get("exception")
    if not ex or ex["status"] != "requested":
        raise Blocked("There is no exception request waiting for the SHA.")
    if outcome in ("auto", "approve"):
        ex["status"] = "approved"
        ex["decision_note"] = note or "Approved (simulated). Terms follow the HBP multiple-procedure ladder: costliest package 100%, next 50%, then 25%."
        if case["stage"] in (*PRE_AUTH_STAGES, "preauth_query"):
            drafts.set_package(case, ex["codes"][0], ex.get("bed"), ex.get("days") or 3, ex["codes"][1:])
            if case["stage"] == "preauth_ready":
                case["stage"] = "eligible"
        out = "Approved"
    else:
        ex["status"] = "rejected"
        ex["decision_note"] = note or "Rejected (simulated): book the surgical package only."
        out = "Rejected"
    ex["decided_at"] = db.iso()
    _sim(case, "SHA exception decision", out, ex["decision_note"], role, actor, "SHA")
    return ex


# ---------------------------------------------------------------------------
# Add-on implants (priced at 100%, outside the 100/50/25 ladder)
# ---------------------------------------------------------------------------

# DEMO catalogue: ceilings are placeholders for the HBP implant packages, not official rates.
IMPLANTS = [
    {"id": "IMP-DES", "name": "Drug-eluting coronary stent", "ceiling": 30000},
    {"id": "IMP-BMS", "name": "Bare-metal coronary stent", "ceiling": 9000},
    {"id": "IMP-NAIL", "name": "Intramedullary interlocking nail", "ceiling": 18000},
    {"id": "IMP-PLATE", "name": "Plate and screws (orthopaedic)", "ceiling": 12000},
    {"id": "IMP-THR", "name": "Total hip prosthesis (cemented)", "ceiling": 60000},
    {"id": "IMP-TKR", "name": "Total knee prosthesis", "ceiling": 70000},
    {"id": "IMP-MESH", "name": "Hernia mesh", "ceiling": 6000},
    {"id": "IMP-IOL", "name": "Intra-ocular lens (foldable)", "ceiling": 5000},
    {"id": "IMP-PPM", "name": "Pacemaker, single chamber", "ceiling": 65000},
    {"id": "IMP-VALVE", "name": "Mechanical heart valve", "ceiling": 80000},
]
IMPLANT = {i["id"]: i for i in IMPLANTS}


def _is_surgical(case: dict) -> bool:
    pk = case.get("package") or {}
    codes = [x["code"] for x in pk.get("lines", [])] or [pk.get("code")]
    return any((P.get(c) or {}).get("type") == "S" for c in codes if c)


def add_implant(case: dict, item_id: str, qty: int, unit_price: int | None, barcode: str, invoice_no: str, role: str, actor: str) -> dict:
    if case["payer"] != "PM-JAY":
        raise Blocked("For a private insurer enter implants on the itemised final bill (Cashless tab).")
    cat = IMPLANT.get(item_id)
    if not cat:
        raise Blocked("Unknown implant. Pick one from the list.")
    if case["stage"] in PAST_CLAIM or case["stage"] in ("preauth_rejected",):
        raise Blocked("Implants are added before the claim is submitted.")
    if not (case.get("package") or {}).get("code"):
        raise Blocked("Choose the surgical package first: implants are add-ons to a surgical package.")
    if not _is_surgical(case):
        raise Blocked("Implants are billed with a surgical package. This case has a medical package.")
    qty = int(qty or 1)
    if not 1 <= qty <= 4:
        raise Blocked("Quantity must be between 1 and 4.")
    price = int(unit_price or cat["ceiling"])
    capped = price > cat["ceiling"]
    price = min(price, cat["ceiling"])
    n = len(case.get("implants", [])) + 1
    im = {"id": f"IM{n}", "item_id": item_id, "name": cat["name"], "qty": qty, "unit_price": price, "amount": price * qty, "capped": capped,
          "barcode": barcode.strip()[:60], "invoice_no": invoice_no.strip()[:40], "added_at": db.iso(), "by": actor,
          "status": "in pre-auth" if case["stage"] in (*PRE_AUTH_STAGES, "preauth_query", "preauth_submitted") else "added in treatment · payer approval simulated"}
    case.setdefault("implants", []).append(im)
    if case["stage"] == "in_treatment":
        case["approved_amount"] = package_total(case)
        _sim(case, "Implant add-on", "Approved", f"{im['name']} × {qty} = ₹{im['amount']:,}", role, actor)
    db.audit(case["id"], role, actor, "Implant added", f"{im['name']} × {qty} = ₹{im['amount']:,} (100%, outside the ladder)" + (" · capped at the ceiling" if capped else ""))
    return im


def remove_implant(case: dict, iid: str, role: str, actor: str) -> None:
    if case["stage"] in PAST_CLAIM:
        raise Blocked("Implants can't be removed after the claim is submitted.")
    im = next((x for x in case.get("implants", []) if x["id"] == iid), None)
    if not im:
        raise Blocked("Implant not found.")
    case["implants"].remove(im)
    case["approved_amount"] = package_total(case) if case["stage"] == "in_treatment" else case.get("approved_amount")
    db.audit(case["id"], role, actor, "Implant removed", im["name"])


# ---------------------------------------------------------------------------
# Multiple procedures in separate surgeries (staged OT sessions)
# ---------------------------------------------------------------------------

def add_session(case: dict, codes: list[str], surgery_date: str, justification: str, outcome: str, role: str, actor: str) -> dict:
    """DEFAULT (assumption, labelled): a later, separate surgery is raised like an enhancement, with a clinical justification and a payer
    decision, and gets its own 100/50/25 ladder: the HBP ladder applies per OT session."""
    if case["payer"] != "PM-JAY":
        raise Blocked("For a private insurer a staged surgery is added to the estimate (enhancement) and itemised on the final bill.")
    if case["stage"] != "in_treatment":
        raise Blocked("A second surgery is added while the patient is under treatment, before discharge is updated.")
    if engine.open_enhancement(case) or engine.open_resubmission(case):
        raise Blocked("Close the open enhancement / resubmission first.")
    if not _is_surgical(case):
        raise Blocked("Staged surgeries are for surgical packages. For a medical package use an enhancement.")
    codes = list(dict.fromkeys(c for c in codes if c))
    if not codes:
        raise Blocked("Choose the surgical package(s) for the later surgery.")
    taken = {x["code"] for x in (case.get("package") or {}).get("lines", [{"code": (case.get("package") or {}).get("code")}])}
    taken |= {c for s in case.get("sessions", []) if s["status"] == "approved" for c in s["codes"]}
    for c in codes:
        if c not in P.PACKAGES or P.PACKAGES[c]["type"] != "S":
            raise Blocked(f"{c} is not a surgical package.")
        if c in taken:
            raise Blocked(f"{c} is already booked in this admission. The same package is not paid twice.")
    just = _reason(justification, "the second surgery (why it is a separate, staged procedure)", 15)
    # first surgery: its recorded date, else the day treatment started (pre-auth approval), so "same day" is still caught
    first_at = db.parse(case.get("surgery_at")) or db.parse((case.get("times") or {}).get("in_treatment"))
    prev = [db.parse(s["date"]) for s in case.get("sessions", []) if s["status"] == "approved"] + [first_at]
    prev = [x for x in prev if x]
    try:
        d = dt.datetime.fromisoformat(surgery_date)
    except (TypeError, ValueError):
        raise Blocked("Enter the date of the second surgery.") from None
    d = d.replace(tzinfo=db.IST) if d.tzinfo is None else d
    adm = db.parse(case.get("admitted_at") or case["times"].get("registered"))
    if adm and d.astimezone(db.IST).date() < adm.astimezone(db.IST).date():
        raise Blocked("The surgery date is before the admission date.")
    if prev and d.astimezone(db.IST).date() <= max(prev).astimezone(db.IST).date():
        raise Blocked("A separate surgery must be on a later day than the earlier one. Same-day procedures go in the same OT session (100% / 50% / 25%).")
    first = P.PACKAGES[codes[0]]
    try:
        combo = P.combine({"code": codes[0], "amount": first["amount"], "basis": f"Fixed package rate ₹{first['amount']:,}"}, codes[1:], "PM-JAY")
    except ValueError as e:
        raise Blocked(str(e)) from None
    n = len(case.get("sessions", [])) + 2   # session 1 is the original pre-auth
    s = {"id": f"OT{n}", "n": n, "date": db.iso(d), "codes": [x["code"] for x in combo["lines"]], "lines": combo["lines"], "total": combo["total"],
         "justification": just, "rule": combo["rule"] or "Single procedure at 100%", "requested_at": db.iso(), "by": actor}
    ok = outcome in ("auto", "approve")
    s["status"] = "approved" if ok else "rejected"
    e = _sim(case, "Staged surgery request", "Approved" if ok else "Rejected", f"{s['id']}: {', '.join(s['codes'])} on {db.ist(s['date'])[:11]} · ₹{s['total']:,} · {just}", role, actor, "13")
    s["ref"] = e["ref"]
    case.setdefault("sessions", []).append(s)
    if ok:
        case["approved_amount"] = package_total(case)
        if not case.get("surgery_at") or db.parse(s["date"]) > (db.parse(case["surgery_at"]) or d):
            pass   # the surgery_at on the case stays the first surgery; each session carries its own date
    return s


# ---------------------------------------------------------------------------
# DRG form lines (TMS 2.10)
# ---------------------------------------------------------------------------

DRG_KINDS = {"drug": "Drug", "diagnostic": "Diagnostic", "implant": "Implant", "consumable": "Consumable"}


def set_drg(case: dict, items: list[dict], role: str, actor: str) -> list[dict]:
    if case["stage"] not in ("in_treatment", "discharged"):
        raise Blocked("The DRG form is filled while the patient is under treatment or at discharge, before the claim is sent.")
    out = []
    for i, x in enumerate(items, 1):
        kind = x.get("kind") if x.get("kind") in DRG_KINDS else "consumable"
        name = str(x.get("item", "")).strip()[:80]
        if not name:
            continue
        qty, amt = max(1, int(x.get("qty") or 1)), max(0, int(x.get("amount") or 0))
        out.append({"kind": kind, "item": name, "qty": qty, "amount": amt})
    if not out:
        raise Blocked("Add at least one drug, diagnostic, implant or consumable line.")
    case["drg_items"] = out
    case["drg_total"] = sum(x["amount"] for x in out)
    db.audit(case["id"], role, actor, "DRG form saved", f"{len(out)} lines · ₹{case['drg_total']:,} listed (paid within the package, not on top)")
    return out


# ---------------------------------------------------------------------------
# Arbitration, closing, reimbursement
# ---------------------------------------------------------------------------

def file_arbitration(case: dict, grounds: str, role: str, actor: str) -> dict:
    if case["payer"] != "PM-JAY" or case["stage"] != "review_upheld":
        raise Blocked("Arbitration can be filed for a PM-JAY rejected claim once the review has been decided and the decision stands.")
    grounds = _reason(grounds, "arbitration (grounds)", 20)
    case["arbitration"] = {"id": "AR1", "grounds": grounds, "status": "filed", "filed_at": db.iso(), "by": actor}
    e = _sim(case, "Arbitration", "Filed", grounds, role, actor, "15")
    case["arbitration"]["ref"] = e["ref"]
    move(case, "arbitration", role, actor, "Arbitration filed (simulated)")
    return case["arbitration"]


def decide_arbitration(case: dict, outcome: str, role: str, actor: str) -> dict:
    if case["stage"] != "arbitration":
        raise Blocked("No arbitration is waiting for a decision.")
    ar = case["arbitration"]
    cl = case.setdefault("claim", {})
    if outcome in ("auto", "approve"):
        ar["status"] = "allowed"
        cl["approved"] = int(cl.get("claimed") or package_total(case))
        move(case, "claim_approved", "payer", "Simulated arbitration panel", "Arbitration allowed")
        _sim(case, "Arbitration decision", "Allowed", f"₹{cl['approved']:,} released", role, actor, "15")
    else:
        ar["status"] = "dismissed"
        move(case, "closed", "payer", "Simulated arbitration panel", "Arbitration dismissed")
        _sim(case, "Arbitration decision", "Dismissed", "The decision stands", role, actor, "15")
    ar["decided_at"] = db.iso()
    return ar


def close_case(case: dict, reason: str, role: str, actor: str) -> None:
    if case["stage"] not in ("review_upheld", "claim_rejected", "deducted", "preauth_rejected", "reimbursement"):
        raise Blocked("Only a case with a standing rejection / deduction can be closed this way.")
    case["closed"] = {"reason": _reason(reason, "closing the case"), "at": db.iso(), "by": actor}
    move(case, "closed", role, actor, f"Closed: {case['closed']['reason']}")


REIMBURSEMENT_DOCS = [
    ("claim_form", "Insurer's reimbursement claim form, filled and signed by the patient (Part A) and the hospital (Part B)"),
    ("final_bill", "Original final hospital bill with itemised breakup and payment receipts"),
    ("discharge_summary", "Discharge summary (signed by the treating doctor)"),
    ("investigations", "Investigation reports, prescriptions and pharmacy bills"),
    ("denial_letter", "Cashless denial / query letter from the insurer or TPA"),
    ("policy_id", "Policy copy / e-card and photo ID of the patient"),
    ("bank", "Cancelled cheque or bank details for the reimbursement"),
]


def reimbursement_pack(case: dict, role: str, actor: str) -> dict:
    if case["payer"] == "PM-JAY" or case["stage"] != "preauth_rejected":
        raise Blocked("The reimbursement pack is for a private-insurance case where the cashless request was denied: the patient pays the hospital and claims from the insurer.")
    t0 = db.iso()
    case["reimbursement"] = {"at": t0, "file_within_days": 30, "docs": [{"id": i, "label": l} for i, l in REIMBURSEMENT_DOCS],
                             "reason": (case.get("claim") or {}).get("reason", ""), "by": actor,
                             "note": "Most policies ask for the reimbursement claim within 15-30 days of discharge (policy-specific; demo default 30). A denial of cashless is not a denial of the claim."}
    case["times"]["reimbursement"] = t0
    move(case, "reimbursement", role, actor, "Cashless denied: reimbursement pack prepared for the patient")
    return case["reimbursement"]
