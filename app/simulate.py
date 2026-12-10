"""SIMULATED payer side. ClaimVoice has no live TMS or NHCX connection.

Outcomes follow the rules a reviewer applies (missing ICU evidence draws a query,
a stay beyond approved days draws a deduction, the 2-query limit leads to rejection),
and the desk can force a specific outcome to rehearse each path.
Reference numbers start with SIM- so nobody mistakes them for real TMS IDs.
"""
from __future__ import annotations

import re

from . import db, engine
from . import packages as P
from .engine import Blocked, checklist, claim_blockers, fields, mismatches, move, open_enhancement, open_query, preauth_blockers, severity_evidence
from .scheme import CLAIM_REJECTION_REASONS, DEDUCTION_REASONS, PMJAY, PREAUTH_REJECTION_REASONS, STANDARD_QUERIES


def _ref(case: dict, kind: str) -> str:
    return f"SIM-{kind}-{case['id'].upper()}-{len(case.get('tms', [])) + 1:02d}"


def _log(case: dict, action: str, outcome: str, detail: str, role: str, actor: str, workflow: str) -> dict:
    e = {"at": db.iso(), "action": action, "outcome": outcome, "detail": detail, "ref": _ref(case, "TPA" if workflow == "private" else workflow), "workflow": workflow}
    case.setdefault("tms", []).append(e)
    db.audit(case["id"], role, actor, f"Simulated {'insurer/TPA' if workflow == 'private' else 'TMS'}: {action} → {outcome}", f"{e['ref']} · {detail}")
    return e


def _new_query(case: dict, stage: str, text: str) -> dict:
    n = sum(1 for q in case.get("queries", []) if q["stage"] == stage) + 1
    from .drafts import classify_query
    q = {"id": f"{'PQ' if stage == 'preauth' else 'CQ'}{n}", "stage": stage, "n": n,
         "max": PMJAY["max_preauth_queries"] if stage == "preauth" else PMJAY["max_claim_queries"],
         "text": text, "at": db.iso(), "status": "open", "matched": classify_query(text)}
    case.setdefault("queries", []).append(q)
    return q


def _auto_preauth(case: dict) -> tuple[str, str]:
    pk = case.get("package") or {}
    f = fields(case)
    text = (case.get("preauth") or {}).get("text", "").lower()
    n = sum(1 for q in case.get("queries", []) if q["stage"] == "preauth")
    if pk.get("bed") in ("icu", "icu_vent", "hdu") and not severity_evidence(f, text) and n == 0:
        return "query", "Justify the ICU/HDU bed category: share ICU chart and the findings that need intensive care."
    if any(m["code"] == "pkg_dx" for m in mismatches(case)) and n == 0:
        return "query", "Justification for the selected package: diagnosis and package do not match."
    return "approve", ""


def submit_preauth(case: dict, outcome: str, role: str, actor: str) -> dict:
    if case["stage"] not in ("preauth_ready", "preauth_query"):
        raise Blocked("Send pre-auth when the case is marked ready.")
    b = preauth_blockers(case)
    if b:
        raise Blocked("Not ready: " + b[0])
    if case["stage"] == "preauth_ready":
        if case["payer"] != "PM-JAY":   # freeze the estimate that went with the cashless request
            from . import tpa
            tpa.terms(case)["estimate"] = tpa.estimate(case)
        move(case, "preauth_submitted", role, actor, "Pre-auth submitted (simulated)")
    return decide_preauth(case, outcome, role, actor)


def decide_preauth(case: dict, outcome: str, role: str, actor: str, query_text: str = "") -> dict:
    if outcome == "auto":
        outcome, query_text = _auto_preauth(case)
    n = sum(1 for q in case.get("queries", []) if q["stage"] == "preauth")
    if outcome == "query" and n >= PMJAY["max_preauth_queries"]:
        outcome = "reject"
    if outcome == "approve":
        pk = case["package"]
        if case["payer"] != "PM-JAY":  # cashless: initial approval against the cost estimate
            from . import tpa
            amt = int(tpa.estimate(case)["_total"] * 0.8)
            t = tpa.terms(case)
            t.setdefault("approvals", []).append({"at": db.iso(), "amount": amt, "kind": "Initial approval", "ref": _ref(case, "LOA")})
            move(case, "in_treatment", "payer", f"Simulated {case['payer']}", f"Initial approval ₹{amt:,}")
            case["approved_amount"] = amt
            return _log(case, "Cashless request decision", f"Initial approval ₹{amt:,}", "Balance on final bill and discharge summary", role, actor, "private")
        move(case, "in_treatment", "payer", "Simulated PPD", f"Approved ₹{pk['amount']:,}")
        case["approved_amount"] = pk["amount"]
        return _log(case, "Pre-auth decision", "Approved", f"Approved ₹{pk['amount']:,} for {pk['code']}", role, actor, "12")
    if outcome == "query":
        text = query_text or next((q["label"] for q in STANDARD_QUERIES if q["id"] == "Q2"), "")
        q = _new_query(case, "preauth", text)
        move(case, "preauth_query", "payer", "Simulated PPD", text)
        return _log(case, "Pre-auth decision", f"Query {q['n']} of {q['max']}", text, role, actor, "12")
    reason = PREAUTH_REJECTION_REASONS[1] if n >= PMJAY["max_preauth_queries"] else PREAUTH_REJECTION_REASONS[0]
    move(case, "preauth_rejected", "payer", "Simulated PPD", reason)
    case.setdefault("claim", {})["reason"] = reason
    return _log(case, "Pre-auth decision", "Rejected", reason, role, actor, "12")


def send_query_reply(case: dict, outcome: str, role: str, actor: str) -> dict:
    q = open_query(case)
    if not q or not q.get("reply"):
        raise Blocked("Draft the reply first.")
    q["status"] = "answered"; q["replied_at"] = db.iso()
    if q["stage"] == "preauth":
        move(case, "preauth_submitted", role, actor, f"Query {q['id']} answered")
        _log(case, "Query reply", "Sent", q["reply"][:200], role, actor, "19")
        return decide_preauth(case, "approve" if outcome == "auto" and not q.get("unanswered") else ("query" if outcome == "auto" else outcome), role, actor,
                              "Documents still not legible / not provided: " + "; ".join(q.get("unanswered", [])) if q.get("unanswered") else "")
    move(case, "claim_submitted", role, actor, f"Claim query {q['id']} answered")
    _log(case, "Claim query reply", "Sent", q["reply"][:200], role, actor, "19")
    return decide_claim(case, "approve" if outcome == "auto" else outcome, role, actor)


def submit_enhancement(case: dict, outcome: str, role: str, actor: str) -> dict:
    e = open_enhancement(case)
    if not e or e["status"] != "draft":
        raise Blocked("No enhancement draft to send.")
    if e["problems"]:
        raise Blocked("Fix first: " + e["problems"][0])
    ck = checklist(case, "enhancement")
    if ck["missing"]:
        raise Blocked("Upload the current patient photo: it is mandatory for enhancement.")
    if not engine.signed(case, "enhancement"):
        raise Blocked("The doctor has to sign off the enhancement request (name, registration no., PIN) before it is sent.")
    e["status"] = "submitted"; e["submitted_at"] = db.iso()
    db.audit(case["id"], role, actor, f"Enhancement {e['id']} sent (simulated)", e["basis"])
    if outcome == "auto":
        outcome = "approve"
    if outcome == "approve":
        e["status"] = "approved"; e["decided_at"] = db.iso()
        pk = case["package"]
        if e["extra_days"]:
            pk["days"] = int(pk.get("days") or 0) + e["extra_days"]
        if e["bed_to"] and P.PACKAGES[pk["code"]]["per_day"]:
            pk["bed"] = e["bed_to"]
        pk["amount"] = int(pk.get("amount") or 0) + int(e["amount_delta"])
        pk["basis"] = (pk.get("basis") or "") + f" + enhancement {e['id']} ({e['basis']})"
        if case["payer"] != "PM-JAY":  # cashless: the insurer raises the authorised amount (interim enhancement)
            from . import tpa
            tpa.terms(case).setdefault("approvals", []).append({"at": db.iso(), "amount": int(e["amount_delta"]),
                                                                 "kind": f"Enhancement {e['id']} approved", "ref": _ref(case, "ENH")})
            case["approved_amount"] = tpa.approved(case)
        for k in ("enh_photo",):  # photo is per enhancement
            case.get("documents", {}).pop(k, None)
        return _log(case, f"Enhancement {e['id']}", "Approved", f"+₹{e['amount_delta']:,}: {e['basis']}", role, actor, "13")
    e["status"] = "rejected"; e["decided_at"] = db.iso()
    return _log(case, f"Enhancement {e['id']}", "Rejected", "Enhancement not justified by the notes", role, actor, "13")


def update_discharge(case: dict, role: str, actor: str) -> dict:
    d = case.get("discharge")
    if not d or not d.get("summary"):
        raise Blocked("Draft the discharge summary first.")
    if d.get("missing"):
        raise Blocked("Discharge summary still needs: " + ", ".join(d["missing"]))
    if not engine.signed(case, "discharge"):
        raise Blocked("The doctor has to sign off the discharge summary (name, registration no., PIN) before discharge is updated.")
    miss = [i for i in checklist(case, "claim")["items"] if i["id"] in engine.discharge_pack_ids(case) and i["status"] != "uploaded"]
    if miss and case["payer"] == "PM-JAY":
        raise Blocked("Discharge pack incomplete: " + miss[0]["label"])
    oe = open_enhancement(case)
    if oe and oe["status"] == "draft":
        oe["status"] = "withdrawn"
    if engine.open_resubmission(case):
        raise Blocked("A pre-auth resubmission is still open. Send it or withdraw it before updating discharge.")
    move(case, "discharged", role, actor, f"Discharge updated ({d['type']})")
    return _log(case, "Discharge update", "Recorded", d["summary"].get("Discharge type", ""), role, actor, "15" if case["payer"] == "PM-JAY" else "private")


def submit_claim(case: dict, outcome: str, role: str, actor: str) -> dict:
    if case["stage"] != "discharged":
        raise Blocked("Claims are submitted after discharge is updated.")
    b = claim_blockers(case)
    if b:
        raise Blocked("Not ready: " + b[0])
    cl = case.setdefault("claim", {})
    if case["payer"] != "PM-JAY":  # cashless: send the final bill, insurer has 3 h for the discharge authorisation
        from . import tpa
        se = tpa.settle(case)
        cl["bill_amount"] = se["total"]; cl["claimed"] = se["insurer"]
        move(case, "claim_submitted", role, actor, f"Final bill ₹{se['total']:,} sent; asking insurer for ₹{se['insurer']:,} (simulated)")
        return _log(case, "Final bill + discharge summary", "Sent · waiting for discharge authorisation (3 h)",
                    f"Bill ₹{se['total']:,} · insurer share ₹{se['insurer']:,} · patient share ₹{se['patient']:,}", role, actor, "private")
    cl["claimed"] = engine.package_total(case) if case["payer"] == "PM-JAY" else int(cl["bill_amount"])
    cl["submitted_ref"] = _ref(case, "15")
    move(case, "claim_submitted", role, actor, f"Claim ₹{cl['claimed']:,} submitted (simulated)")
    _log(case, "Claim submission", "Received", f"₹{cl['claimed']:,}", role, actor, "15")
    return decide_claim(case, outcome, role, actor)


def _auto_claim(case: dict) -> tuple[str, str, int]:
    cl = case["claim"]
    if any(m["code"] == "stay_exceeds" for m in mismatches(case)):
        return "deduct", DEDUCTION_REASONS[1][1], int(cl["claimed"] * 0.25)
    pk = case["package"]
    if pk.get("bed") in ("icu", "icu_vent", "hdu") and (case.get("documents", {}).get("icu_photo") or {}).get("status") != "uploaded":
        days = int(pk.get("days") or 1)
        cut = (P.BED_RATES[pk["bed"]] - P.BED_RATES["ward"]) * days
        return "deduct", DEDUCTION_REASONS[0][1], min(cut, cl["claimed"])
    return "approve", "", 0


def decide_claim(case: dict, outcome: str, role: str, actor: str) -> dict:
    cl = case["claim"]
    reason, cut = "", 0
    if outcome == "auto":
        outcome, reason, cut = _auto_claim(case)
    n = sum(1 for q in case.get("queries", []) if q["stage"] == "claim")
    if outcome == "query" and n >= PMJAY["max_claim_queries"]:
        outcome = "reject"
    if outcome == "approve":
        cl["approved"] = cl["claimed"]
        move(case, "claim_approved", "payer", "Simulated CPD", f"Approved ₹{cl['approved']:,}")
        return _log(case, "Claim decision", "Approved", f"₹{cl['approved']:,}; payment due in 15 days", role, actor, "15")
    if outcome == "query":
        q = _new_query(case, "claim", "Detailed indoor case papers with vitals chart and treatment details for all days of stay.")
        move(case, "claim_query", "payer", "Simulated CPD", q["text"])
        return _log(case, "Claim decision", f"Query {q['n']} of {q['max']}", q["text"], role, actor, "15")
    if outcome == "deduct":
        if not cut:
            reason, cut = DEDUCTION_REASONS[2][1], int(cl["claimed"] * 0.15)
        cl["approved"] = cl["claimed"] - cut; cl["reason"] = reason
        move(case, "deducted", "payer", "Simulated CPD", f"Deducted ₹{cut:,}: {reason}")
        return _log(case, "Claim decision", f"Part-approved (−₹{cut:,})", reason, role, actor, "15")
    reason = CLAIM_REJECTION_REASONS[1]
    cl["approved"] = 0; cl["reason"] = reason
    move(case, "claim_rejected", "payer", "Simulated CPD", reason)
    return _log(case, "Claim decision", "Rejected", reason, role, actor, "15")


def submit_review(case: dict, outcome: str, role: str, actor: str) -> dict:
    rv = case.get("review")
    if not rv:
        raise Blocked("Draft the review request first.")
    if case["stage"] not in ("deducted", "claim_rejected", "preauth_rejected"):
        raise Blocked("No decision to review.")
    rv["status"] = "submitted"; rv["submitted_at"] = db.iso()
    move(case, "review_submitted", role, actor, f"Review to {rv['route']}")
    _log(case, "Review request", "Sent", rv["route"], role, actor, "15")
    if outcome in ("auto", "approve"):
        cl = case.setdefault("claim", {})
        cl["approved"] = int(cl.get("claimed") or engine.package_total(case))
        rv["status"] = "allowed"
        move(case, "claim_approved", "payer", "Simulated CRC/CPD", "Review allowed")
        return _log(case, "Review decision", "Allowed", f"₹{rv['amount']:,} released", role, actor, "15")
    rv["status"] = "upheld"
    move(case, "review_upheld", "payer", "Simulated CRC/CPD", "Original decision upheld")
    return _log(case, "Review decision", "Upheld", "Original decision stands", role, actor, "15")


def discharge_authorisation(case: dict, outcome: str, role: str, actor: str) -> dict:
    """Simulated insurer final authorisation for a cashless discharge (due within 3 h)."""
    from . import tpa
    if case["payer"] == "PM-JAY" or case["stage"] != "claim_submitted":
        raise Blocked("Discharge authorisation applies to a cashless (private) case after the final bill is sent.")
    se = tpa.settle(case)
    t = tpa.terms(case)
    extra = se["insurer"] - tpa.approved(case)
    t.setdefault("approvals", []).append({"at": db.iso(), "amount": extra, "kind": "Final authorisation (balance)", "ref": _ref(case, "FA")})
    cl = case["claim"]; cl["approved"] = se["insurer"]; cl["patient_payable"] = se["patient"]
    cl["reason"] = "; ".join(x["label"] for x in se["lines"] if x["kind"] == "deduct")
    move(case, "claim_approved", "payer", f"Simulated {case['payer']}", f"Discharge authorised: insurer ₹{se['insurer']:,}, patient ₹{se['patient']:,}")
    return _log(case, "Discharge authorisation", f"Authorised ₹{se['insurer']:,}", f"Patient pays ₹{se['patient']:,} at discharge ({cl['reason'] or 'no deductions'})",
                role, actor, "private")


def mark_paid(case: dict, role: str, actor: str) -> dict:
    if case["stage"] not in ("claim_approved", "deducted"):
        raise Blocked("Nothing to pay yet.")
    if case["payer"] != "PM-JAY":  # cashless settlement: patient share collected at discharge, insurer pays the hospital
        from . import tpa
        cl = case["claim"]
        if int(cl.get("patient_payable") or 0) > 0 and not cl.get("patient_collected"):
            raise Blocked(f"Record the patient's share (₹{int(cl['patient_payable']):,}) collected at discharge first.")
        amt = int(cl.get("approved") or 0)
        t = tpa.terms(case)
        t["balance_si"] = max(0, int(t["balance_si"]) - amt)
        cl["settlement"] = {"at": db.iso(), "utr": f"SIM-UTR-{case['id'].upper()}-{len(case.get('tms', [])) + 1:02d}", "amount": amt,
                            "patient": int(cl.get("patient_payable") or 0), "deductions": cl.get("reason", "")}
        move(case, "paid", "payer", f"Simulated {case['payer']}", f"Settled ₹{amt:,} to the hospital ({cl['settlement']['utr']})")
        return _log(case, "Settlement", "Paid to hospital", f"₹{amt:,} · {cl['settlement']['utr']} · balance sum insured now ₹{t['balance_si']:,}",
                    role, actor, "private")
    amt = int((case.get("claim") or {}).get("approved") or 0)
    move(case, "paid", "payer", "Simulated SHA", f"₹{amt:,} credited")
    return _log(case, "Payment", "Credited", f"₹{amt:,}", role, actor, "15")
