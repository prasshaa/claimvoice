"""Private insurer / TPA cashless flow (demo).

IRDAI Master Circular on Health Insurance (29 May 2024): insurer decides a cashless request within 1 hour and the
final discharge authorisation within 3 hours of the hospital's request. Settlement maths follows common policy terms:
non-payable items (IRDAI list of excluded items), proportionate deduction when the room taken costs more than the
policy's room-rent limit (not applied to medicines, consumables, implants or diagnostics), then co-pay.
Everything sent to an insurer here is SIMULATED; email drafts are copy/download only.
"""
from __future__ import annotations

import re

from . import db
from . import packages as P
from .engine import fields, fv

BILL_HEADS = [
    ("room", "Room rent (per day × days)", True), ("nursing", "Nursing & service charges", True), ("icu", "ICU charges", True),
    ("ot", "OT charges", True), ("surgeon", "Surgeon & anaesthetist fees", True), ("consult", "Consultant visits", True),
    ("investigations", "Investigations & diagnostics", False), ("medicines", "Medicines & consumables", False),
    ("implants", "Implants", False), ("misc", "Other hospital expenses", False),
]
HEAD_LABEL = {k: l for k, l, _ in BILL_HEADS}
PROPORTIONATE = {k for k, _, p in BILL_HEADS if p}
COMMON_NON_PAYABLE = ["Admission kit", "Registration charges", "Gloves / masks (non-payable list)", "Toiletries", "Attendant food", "Telephone / TV"]


def terms(case: dict) -> dict:
    t = case.setdefault("tpa", {})
    t.setdefault("insurer", case["payer"])
    t.setdefault("tpa_name", "In-house claims team")
    t.setdefault("policy_no", case["patient"].get("policy", ""))
    t.setdefault("sum_insured", 300000)
    t.setdefault("balance_si", t["sum_insured"])
    t.setdefault("room_limit", int(t["sum_insured"] * 0.01))   # 1% of sum insured per day, a common cap
    t.setdefault("room_type", "General ward")
    t.setdefault("room_rate", 2500)
    t.setdefault("copay_pct", 0)
    t.setdefault("email", f"cashless@{re.sub(r'[^a-z]', '', case['payer'].lower())}.example")
    return t


def estimate(case: dict) -> dict:
    """Cost breakup for the cashless request: from the doctor's estimate or the package, split by usual shares."""
    t = terms(case)
    if t.get("estimate"):
        return t["estimate"]
    f = fields(case)
    days = int(fv(f, "los_days") or (case.get("package") or {}).get("days") or 3)
    total = int(fv(f, "estimated_cost") or (case.get("package") or {}).get("amount") or 30000)
    pk = P.get((case.get("package") or {}).get("code")) or {}
    surgical = not pk.get("per_day", True)
    room = t["room_rate"] * days
    rest = max(total - room, 0)
    shares = {"nursing": 0.10, "ot": 0.18 if surgical else 0, "surgeon": 0.25 if surgical else 0, "consult": 0.07 if surgical else 0.15,
              "investigations": 0.15 if surgical else 0.25, "medicines": 0.25 if surgical else 0.45, "misc": 0.0}
    norm = sum(shares.values()) or 1
    est = {"room": room, **{k: int(rest * v / norm) for k, v in shares.items() if v}}
    est["_days"] = days
    est["_total"] = sum(v for k, v in est.items() if not k.startswith("_"))
    return est


def approved(case: dict) -> int:
    return sum(int(a["amount"]) for a in terms(case).get("approvals", []))


def settle(case: dict) -> dict | None:
    """Final bill → non-payables → proportionate deduction → co-pay → insurer pays (capped) → patient pays."""
    t = terms(case)
    bill = t.get("final_bill")
    if not bill:
        return None
    items = {k: int(v or 0) for k, v in bill.get("items", {}).items()}
    nonpay = [{"item": x["item"], "amount": int(x.get("amount") or 0)} for x in bill.get("non_payable", []) if int(x.get("amount") or 0)]
    total = sum(items.values()) + sum(x["amount"] for x in nonpay)
    days = int(bill.get("days") or 1)
    rate = int(bill.get("room_rate") or t["room_rate"])
    ratio = min(1.0, t["room_limit"] / rate) if rate else 1.0
    prop_base = sum(v for k, v in items.items() if k in PROPORTIONATE)
    prop_cut = int(round(prop_base * (1 - ratio)))
    admissible = sum(items.values()) - prop_cut
    copay = int(round(admissible * t["copay_pct"] / 100))
    eligible = admissible - copay
    cap = t["balance_si"]
    insurer = min(eligible, cap)
    lines = [{"label": "Final hospital bill", "amount": total, "kind": "total"}]
    for x in nonpay:
        lines.append({"label": f"Non-payable: {x['item']}", "amount": -x["amount"], "kind": "deduct", "why": "IRDAI list of non-payable items (Annexure)"})
    if prop_cut:
        lines.append({"label": f"Proportionate deduction ({int((1 - ratio) * 100)}% of room-linked charges)", "amount": -prop_cut, "kind": "deduct",
                      "why": f"Room taken costs ₹{rate:,}/day; policy limit ₹{t['room_limit']:,}/day. Applied to room, nursing, OT, surgeon and visits; "
                             "not to medicines, consumables, implants or diagnostics."})
    if copay:
        lines.append({"label": f"Co-pay {t['copay_pct']}%", "amount": -copay, "kind": "deduct", "why": "Policy co-payment clause"})
    if eligible > cap:
        lines.append({"label": "Above balance sum insured", "amount": -(eligible - cap), "kind": "deduct", "why": f"Balance sum insured ₹{cap:,}"})
    lines.append({"label": "Insurer pays (cashless)", "amount": insurer, "kind": "insurer"})
    lines.append({"label": "Patient pays at discharge", "amount": total - insurer, "kind": "patient"})
    appr = approved(case)
    return {"total": total, "non_payable": sum(x["amount"] for x in nonpay), "proportionate": prop_cut, "copay": copay, "insurer": insurer,
            "patient": total - insurer, "approved_so_far": appr, "extra_needed": max(insurer - appr, 0), "lines": lines,
            "ratio": ratio, "room_rate": rate, "days": days}


def default_bill(case: dict) -> dict:
    est = estimate(case)
    items = {k: v for k, v in est.items() if not k.startswith("_")}
    return {"items": items, "non_payable": [{"item": "Admission kit", "amount": 650}, {"item": "Gloves / masks (non-payable list)", "amount": 420}],
            "days": est["_days"], "room_rate": terms(case)["room_rate"]}


def email_draft(case: dict, q: dict) -> dict:
    """Email-ready reply to a TPA query: facts from the case, never sent by ClaimVoice."""
    t = terms(case)
    f = fields(case)
    pt = case["patient"]
    labs = fv(f, "labs") or {}
    vit = fv(f, "vitals") or {}
    facts = []
    if fv(f, "diagnosis"):
        facts.append(f"Diagnosis: {fv(f, 'diagnosis')} (ICD-10 {fv(f, 'icd10') or '-'})")
    if fv(f, "history"):
        facts.append(f"History: {fv(f, 'history')}")
    if vit:
        facts.append("Vitals at admission: " + ", ".join(f"{k.upper()} {v}" for k, v in vit.items()))
    if labs:
        facts.append("Key investigations: " + "; ".join(f"{k.replace('_', ' ')} {v}" for k, v in labs.items()))
    if fv(f, "procedure"):
        facts.append(f"Treatment / procedure: {fv(f, 'procedure')}")
    if fv(f, "justification"):
        facts.append(f"Why inpatient care is needed: {fv(f, 'justification')}")
    answer = (q.get("answer") or "").strip()
    room = ""
    if re.search(r"room|private|category", q["text"], re.I):
        room = (f"Room: the patient is in a {t['room_type'].lower()} at ₹{t['room_rate']:,}/day; the policy room-rent limit is ₹{t['room_limit']:,}/day. "
                "The patient has been counselled that proportionate deductions apply and has signed the room-category consent (attached).")
    docs = [d.get("name") for d in case.get("documents", {}).values() if d.get("status") == "uploaded"]
    sign = case.get("signoffs", {}).get("preauth") or {}
    body = "\n".join([
        f"Dear {t['tpa_name']} team,", "",
        f"Re: {q['id']} on cashless request {t.get('request_ref', '')} · {pt['name']}, {pt['age']}/{pt['sex']} · Policy {t['policy_no']}", "",
        f"Your query ({db.ist(q['at'])}): \"{q['text']}\"", "",
        "Our reply:",
        *( [answer, ""] if answer else [] ),
        *[f"- {x}" for x in facts],
        *( [f"- {room}"] if room else [] ), "",
        "Attached: " + (", ".join(docs) if docs else "(attach the reports you are sending)"), "",
        f"Treating doctor: {pt['doctor'].split(' (')[0]}, Reg. {pt.get('doctor_reg', '').replace(' (demo)', '')}" + (f" (signed off {db.ist(sign['at'])})" if sign else ""),
        "We request you to approve the cashless request at the earliest, within the IRDAI 1-hour timeline.", "",
        "Regards,", "TPA / Insurance desk, Sri Sai Multispeciality Hospital (demo)",
    ])
    return {"to": t["email"], "subject": f"Reply to query {q['id']}: {pt['name']} · policy {t['policy_no']}", "body": body}
