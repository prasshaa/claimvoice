"""Case state machine, deadline timers, document checklists, mismatch checks and package suggestions.

Everything here is deterministic and offline. The rules come from app/scheme.py and app/packages.py.
"""
from __future__ import annotations

import datetime as dt
import difflib
import re

from . import bis, db, nursing
from . import packages as P
from .scheme import PMJAY, PRIVATE, scheme_for

STAGES = [
    ("registered", "Registered", "Pre-auth"),
    ("eligible", "Beneficiary verified", "Pre-auth"),
    ("preauth_ready", "Pre-auth ready to send", "Pre-auth"),
    ("preauth_submitted", "Pre-auth sent · waiting", "Waiting on payer"),
    ("preauth_query", "Pre-auth query", "Query to answer"),
    ("in_treatment", "Approved · in treatment", "In treatment"),
    ("preauth_rejected", "Pre-auth rejected", "Review"),
    ("discharged", "Discharged · claim to submit", "Discharge & claim"),
    ("claim_submitted", "Claim sent · waiting", "Waiting on payer"),
    ("claim_query", "Claim query", "Query to answer"),
    ("claim_approved", "Claim approved · payment due", "Payment"),
    ("deducted", "Part-paid · review window", "Review"),
    ("claim_rejected", "Claim rejected · review window", "Review"),
    ("review_submitted", "Review requested · waiting", "Waiting on payer"),
    ("review_upheld", "Review upheld · arbitration possible", "Review"),
    ("arbitration", "Arbitration filed · waiting", "Waiting on payer"),
    ("reimbursement", "Reimbursement pack with the patient", "Review"),
    ("paid", "Paid", "Done"),
    ("closed", "Closed · decision stands", "Done"),
    ("cancelled", "Cancelled", "Done"),
]
HIDDEN_STAGES = ("cancelled", "review_upheld", "arbitration", "reimbursement", "closed")
STAGE_LABEL = {k: l for k, l, _ in STAGES}
PRIVATE_LABEL = {"preauth_ready": "Cashless request ready to send", "preauth_submitted": "Cashless request sent · insurer decides in 1 h",
                 "preauth_query": "TPA query to answer", "in_treatment": "Cashless approved · in treatment", "discharged": "Discharge ready · send final bill",
                 "claim_submitted": "Final bill sent · discharge authorisation (3 h)", "claim_approved": "Discharge authorised · collect patient share",
                 "preauth_rejected": "Cashless denied · patient pays, can claim reimbursement", "paid": "Settled by insurer"}


def stage_label(case: dict) -> str:
    if case["stage"] == "cancelled" and case.get("cancel"):
        return {"registration": "Registration cancelled", "preauth": "Pre-auth cancelled", "cashless": "Cashless request cancelled",
                "auto": "Registration auto-cancelled (48 h)"}.get(case["cancel"]["kind"], "Cancelled")
    return (PRIVATE_LABEL.get(case["stage"]) if case["payer"] != "PM-JAY" else None) or STAGE_LABEL[case["stage"]]
STAGE_GROUP = {k: g for k, _, g in STAGES}
ORDER = [k for k, _, _ in STAGES]

TRANSITIONS = {
    "registered": {"eligible", "cancelled"},
    "eligible": {"preauth_ready", "cancelled"},
    "preauth_ready": {"preauth_submitted", "eligible", "cancelled"},
    "preauth_submitted": {"in_treatment", "preauth_query", "preauth_rejected", "cancelled"},
    "preauth_query": {"preauth_submitted", "preauth_rejected", "cancelled"},
    "in_treatment": {"discharged", "in_treatment", "cancelled"},
    "preauth_rejected": {"review_submitted", "paid", "reimbursement", "closed"},
    "discharged": {"claim_submitted"},
    "claim_submitted": {"claim_approved", "claim_query", "deducted", "claim_rejected"},
    "claim_query": {"claim_submitted", "claim_rejected"},
    "claim_approved": {"paid"},
    "deducted": {"review_submitted", "paid", "closed"},
    "claim_rejected": {"review_submitted", "closed"},
    "review_submitted": {"paid", "claim_approved", "review_upheld"},
    "review_upheld": {"arbitration", "closed"},
    "arbitration": {"claim_approved", "closed"},
    "reimbursement": {"paid", "closed"},
    "closed": set(),
    "paid": set(),
    "cancelled": set(),
}


class Blocked(Exception):
    """A rule stops this action. The message is shown to the user as is."""


def move(case: dict, to: str, role: str, actor: str, detail: str = "") -> None:
    cur = case["stage"]
    if to != cur and to not in TRANSITIONS.get(cur, set()):
        raise Blocked(f"Can't move from '{STAGE_LABEL[cur]}' to '{STAGE_LABEL[to]}'.")
    case["stage"] = to
    case["times"][to] = db.iso()
    case.setdefault("history", []).append({"at": db.iso(), "from": cur, "to": to, "by": actor})
    db.audit(case["id"], role, actor, f"Stage → {STAGE_LABEL[to]}", detail)


# ---------------------------------------------------------------------------
# Timers
# ---------------------------------------------------------------------------

def _timer(key: str, label: str, start: str | None, seconds: int, who: str, warn_after: int | None = None) -> dict | None:
    t0 = db.parse(start)
    if not t0:
        return None
    due = t0 + dt.timedelta(seconds=seconds)
    left = int((due - db.now()).total_seconds())
    elapsed = seconds - left
    if left <= 0:
        state = "overdue"
    elif (warn_after is not None and elapsed >= warn_after) or left < seconds * 0.25:
        state = "warn"
    else:
        state = "ok"
    return {"key": key, "label": label, "due": db.iso(due), "due_ist": db.ist(db.iso(due)), "seconds_left": left,
            "state": state, "who": who}


def timers(case: dict) -> list[dict]:
    st, t = case["stage"], case["times"]
    out: list[dict | None] = []
    if case["payer"] == "PM-JAY":
        d = PMJAY["deadlines"]
        if st in ("registered", "eligible", "preauth_ready"):
            x = d["preauth_initiate"]
            out.append(_timer("preauth_initiate", "Start pre-auth", t.get("registered"), x["seconds"], "hospital", x["warn"]))
        if st == "preauth_submitted":
            out.append(_timer("payer_preauth", "Payer decision", t.get("preauth_submitted"), d["payer_preauth_decision"]["seconds"], "payer"))
        if st in ("preauth_query", "claim_query"):
            q = open_query(case)
            if q:
                k = "preauth_query_reply" if st == "preauth_query" else "claim_query_reply"
                out.append(_timer(k, "Reply to query", q["at"], d[k]["seconds"], "hospital"))
        if st == "in_treatment":
            e = open_enhancement(case)
            if e and e["status"] == "submitted":
                out.append(_timer("payer_enh", "Payer decision on enhancement", e["submitted_at"], d["payer_preauth_decision"]["seconds"], "payer"))
        if st == "discharged":
            soft = _timer("claim_submit", "Submit claim (day 15)", t.get("discharged"), d["claim_submit_soft"]["seconds"], "hospital")
            if soft and soft["state"] == "overdue":
                hard = _timer("claim_hard", "Last day for claim (day 45)", t.get("discharged"), d["claim_submit_hard"]["seconds"], "hospital")
                out.append(hard)
            else:
                out.append(soft)
        if st in ("claim_submitted", "claim_approved"):
            out.append(_timer("payment", "Payment due", t.get("claim_submitted"), d["payment"]["seconds"], "payer"))
        if st in ("deducted", "claim_rejected", "preauth_rejected"):
            out.append(_timer("review", "Review request window", t.get(st), d["review_request"]["seconds"], "hospital"))
    else:
        if st == "reimbursement":
            out.append(_timer("reimbursement_file", "Patient files the reimbursement claim (30 days, policy-specific)", t.get("reimbursement"), 30 * 24 * 3600, "patient"))
        d = PRIVATE["deadlines"]
        if st == "preauth_submitted":
            out.append(_timer("payer_preauth", "Insurer decision (1 h)", t.get("preauth_submitted"), d["payer_preauth_decision"]["seconds"], "payer"))
        if st == "claim_submitted":
            out.append(_timer("discharge_auth", "Final discharge authorisation (3 h)", t.get("claim_submitted"), d["discharge_authorisation"]["seconds"], "payer"))
        if st in ("registered", "eligible", "preauth_ready"):
            out.append(_timer("preauth_initiate", "Send cashless request", t.get("registered"), 24 * 3600, "hospital", 12 * 3600))
    return [x for x in out if x]


def open_query(case: dict) -> dict | None:
    return next((q for q in reversed(case.get("queries", [])) if q["status"] == "open"), None)


def open_enhancement(case: dict) -> dict | None:
    return next((e for e in case.get("enhancements", []) if e["status"] in ("draft", "submitted")), None)


def discharge_pack_ids(case: dict) -> tuple[str, ...]:
    return tuple(d["id"] for d in P.discharge_docs((case.get("discharge") or {}).get("type", "normal")))


def open_resubmission(case: dict) -> dict | None:
    return next((r for r in case.get("resubmissions", []) if r["status"] in ("draft", "submitted")), None)


# ---------------------------------------------------------------------------
# Clinical helpers
# ---------------------------------------------------------------------------

def fields(case: dict) -> dict:
    return (case.get("preauth") or {}).get("fields") or {}


def fv(f: dict, key: str):
    top, _, sub = key.partition(".")
    v = (f.get(top) or {}).get("value")
    if sub:
        return (v or {}).get(sub) if isinstance(v, dict) else None
    return v


def all_text(case: dict) -> str:
    bits = [d["text"] for d in case.get("dictations", [])]
    bits += [n["text"] for n in case.get("notes", [])]
    return " \n".join(bits).lower()


SEVERITY_WORDS = r"drows|altered sensorium|unconscious|gcs|ventilat|intubat|shock|inotrope|kussmaul|severe dehydration|hypotension|respiratory distress|cardiogenic"


def severity_evidence(f: dict, text: str) -> list[str]:
    ev = []
    v = fv(f, "vitals") or {}
    if isinstance(v.get("spo2"), int) and v["spo2"] < 90:
        ev.append(f"SpO2 {v['spo2']}%")
    bp = v.get("bp")
    if bp and re.match(r"\d+", bp) and int(bp.split("/")[0]) < 90:
        ev.append(f"BP {bp}")
    abg = fv(f, "labs.abg") or ""
    m = re.search(r"(\d\.\d+)", abg)
    if m and float(m.group(1)) < 7.25:
        ev.append(f"pH {m.group(1)}")
    for w in re.findall(SEVERITY_WORDS, text):
        ev.append(w)
    return list(dict.fromkeys(ev))


def bed_from_room(room: str | None, text: str = "") -> str | None:
    if not room:
        return None
    r = room.lower()
    if "icu" in r:
        return "icu_vent" if re.search(r"ventilat|intubat", text) else "icu"
    if "hdu" in r:
        return "hdu"
    return "ward"


# ---------------------------------------------------------------------------
# Package suggestions (top 3) with bed-type checks
# ---------------------------------------------------------------------------

def suggest(f: dict, text: str, sex: str | None) -> list[dict]:
    low = f" {text.lower()} "
    dx = (fv(f, "diagnosis") or "").lower()
    icd = fv(f, "icd10") or ""
    proc = (fv(f, "procedure") or "").lower()
    scored = []
    for code, p in P.PACKAGES.items():
        s, why = 0.0, []
        if icd and any(icd.startswith(c) or c.startswith(icd) for c in p["icd"]):
            s += 3; why.append(f"ICD {icd} fits")
        for kw in p["keywords"]:
            if kw in dx or kw in proc:
                s += 2; why.append(f"'{kw}' in diagnosis/plan"); break
        hits = [kw for kw in p["keywords"] if re.search(r"\b" + re.escape(kw) + r"\b", low)]
        if hits:
            s += min(len(hits), 3) * 0.7
            if not why:
                why.append(f"heard '{hits[0]}'")
        if p.get("gender") and sex and p["gender"] != sex:
            s -= 10; why.append("package is for female patients only")
        # disambiguate within families
        if code == "MC011A2" and re.search(r"drug eluting|\bdes\b", low): s += 1.5; why.append("drug-eluting stent dictated")
        if code == "MC011A1" and re.search(r"bare metal|\bbms\b", low): s += 1.5; why.append("bare-metal stent dictated")
        if code in ("MC011A2", "MC011A1") and not re.search(r"ptca|angioplasty|stent", low): s -= 2
        if code == "MC020A" and re.search(r"ptca|angioplasty|stent", low) and not re.search(r"thromboly", low): s -= 1.5
        if code == "MC020A" and re.search(r"thromboly|tenecteplase|streptokinase", low): s += 2; why.append("thrombolysis dictated")
        if code == "MG017A" and re.search(r"pneumonia|consolidation", low) and (severity_evidence(f, low) or re.search(r"hdu|icu|severe", low)): s += 1.2; why.append("severity findings point to severe pneumonia")
        if code == "MG016A" and re.search(r"severe|hdu|icu", low): s -= 0.8
        if code == "SG017B" and re.search(r"\bopen\b", low) and not re.search(r"lap|laparoscop", low): s -= 0.5
        if code == "MG001A" and dx and "fever" not in dx: s -= 1.5
        if s > 0.5:
            scored.append({"code": code, "name": p["name"], "score": round(s, 2), "why": why[:3], "type": p["type"],
                           "amount": p["amount"], "per_day": p["per_day"]})
    scored.sort(key=lambda x: -x["score"])
    top = scored[:3]
    tot = sum(x["score"] for x in top) or 1
    for x in top:
        x["confidence"] = round(x["score"] / tot, 2)
    return top


def bed_checks(case: dict) -> list[dict]:
    pk = case.get("package") or {}
    p = P.get(pk.get("code"))
    if not p:
        return []
    f, text = fields(case), all_text(case)
    out = []
    dictated = bed_from_room(fv(f, "room_type"), text)
    bed = pk.get("bed")
    sev = severity_evidence(f, text)
    if p["per_day"]:
        if dictated and bed and dictated != bed:
            out.append({"level": "warn", "code": "bed_mismatch",
                        "msg": f"Doctor dictated {P.BED_LABELS[dictated]} but the package is set to {P.BED_LABELS[bed]}.",
                        "fix": {"action": "set_bed", "bed": dictated, "label": f"Use {P.BED_LABELS[dictated]}"}})
        if bed in ("hdu", "icu", "icu_vent"):
            if not sev:
                out.append({"level": "warn", "code": "icu_no_severity",
                            "msg": f"{P.BED_LABELS[bed]} selected but no severity finding is recorded (e.g. pH, SpO2, sensorium). Payers query this or pay ward rate."})
            if bed == "icu_vent" and not re.search(r"ventilat|intubat", text):
                out.append({"level": "warn", "code": "vent_unsupported", "msg": "ICU with ventilator selected but ventilation is not dictated."})
    else:
        if dictated in ("icu", "icu_vent", "hdu"):
            out.append({"level": "info", "code": "fixed_rate",
                        "msg": "Surgical/cardiac packages have a fixed rate: the ICU stay does not change the amount."})
    return out


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------

def doc_list(case: dict, stage: str) -> list[dict]:
    p = P.get((case.get("package") or {}).get("code"))
    more = [P.get(x["code"]) for x in (case.get("package") or {}).get("lines", [])[1:]]
    items: list[dict] = []
    if stage == "preauth":
        items = list(P.SCHEME_DOCS["preauth"]) + (p["preauth_docs"] if p else []) + [d for q in more if q for d in q["preauth_docs"]]
        if (case.get("package") or {}).get("bed") in ("hdu", "icu", "icu_vent"):
            items += P.SCHEME_DOCS["icu"]
    elif stage == "claim":
        items = (p["claim_docs"] if p else []) + [d for q in more if q for d in q["claim_docs"]] + P.discharge_docs((case.get("discharge") or {}).get("type", "normal")) + P.SCHEME_DOCS["claim"]
        for ses in case.get("sessions", []):   # separate surgery: its own operative notes / photos / reports
            for c in ses["codes"]:
                for d in (P.get(c) or {})["claim_docs"]:
                    if d["kind"] != "auto" and d["id"] not in ("all_investigations",):
                        items.append({**d, "id": f"{d['id']}__{ses['id']}", "label": f"{d['label']} · {ses['id']} ({c})"})
        for i, im in enumerate(case.get("implants", []), 1):
            items += [P.D(f"implant_sticker_{i}", f"Implant sticker / barcode: {im['name']}", "photo", src="TMS manual v12 (implants)"),
                      P.D(f"implant_invoice_{i}", f"Implant purchase invoice: {im['name']}", "invoice", src="TMS manual v12 (implants)")]
    elif stage == "enhancement":
        items = list(P.SCHEME_DOCS["enhancement"])
    seen, out = set(), []
    for d in items:
        if d["id"] in seen:
            continue
        seen.add(d["id"])
        out.append(dict(d))
    return out


def _auto_done(case: dict, did: str) -> bool:
    f = fields(case)
    dis = case.get("discharge") or {}
    if did == "id_card":
        return (case.get("eligibility") or {}).get("status") == "verified"
    if did == "notes_history":
        return bool(fv(f, "history") or fv(f, "vitals"))
    if did == "notes_plan":
        return bool(fv(f, "procedure") or fv(f, "justification"))
    if did in ("discharge_summary", "treatment_details"):
        return bool(dis.get("summary"))
    if did in ("icps", "vitals_chart"):
        return len(case.get("notes", [])) >= 1
    if did in ("tpr_chart", "drug_chart", "nursing_notes"):
        c = nursing.counts(case)
        return {"tpr_chart": c["vitals"] >= nursing.MIN_TPR_ENTRIES, "drug_chart": c["meds"] >= 1, "nursing_notes": c["notes"] >= 1}[did]
    return False


def checklist(case: dict, stage: str) -> dict:
    docs = case.get("documents", {})
    text = all_text(case)
    items = []
    for d in doc_list(case, stage):
        up = docs.get(d["id"])
        if d["kind"] == "auto":
            status = "done" if _auto_done(case, d["id"]) else "missing"
            how = "Filled by ClaimVoice from the dictation" if status == "done" else "Comes from the doctor's dictation"
            if d["id"] in ("tpr_chart", "drug_chart", "nursing_notes"):
                how = "Built from the nurse's dictated charts" if status == "done" else "Nurse: dictate the " + ("vitals" if d["id"] == "tpr_chart" else "medicines" if d["id"] == "drug_chart" else "nursing notes") + " (flagged on the nurse's list)"
        elif up and up.get("status") == "uploaded":
            status, how = "uploaded", f"{up.get('name', 'file')} · {db.ist(up.get('at'))}"
        elif d.get("say") and re.search(d["say"], text):
            status, how = "said", "Mentioned in dictation · upload the report itself"
        else:
            status, how = "missing", "Not uploaded"
        items.append({**d, "status": status, "how": how})
    done = sum(i["status"] in ("done", "uploaded") for i in items)
    return {"stage": stage, "items": items, "done": done, "total": len(items),
            "missing": [i for i in items if i["status"] not in ("done", "uploaded")]}


# ---------------------------------------------------------------------------
# Mismatch checks (identity, age/gender, package, dates, wallet, duplicates)
# ---------------------------------------------------------------------------

def mismatches(case: dict) -> list[dict]:
    out = []
    pt = case["patient"]
    card = (case.get("eligibility") or {}).get("card")
    f = fields(case)
    if card:
        if pt["name"].strip().lower() != card["name"].strip().lower():
            r = difflib.SequenceMatcher(None, pt["name"].lower(), card["name"].lower()).ratio()
            out.append({"level": "block", "code": "name", "msg": f"Name differs from the card: hospital record '{pt['name']}', card '{card['name']}'"
                        + (" (looks like a spelling variant)" if r > 0.75 else "") + ". Admission and claim papers must match the card.",
                        "fix": {"action": "use_card_name", "label": f"Use card name '{card['name']}'"}})
        if pt.get("age") and abs(int(pt["age"]) - int(card["age"])) > 1:
            out.append({"level": "block", "code": "age_record", "msg": f"Age on hospital record ({pt['age']}) differs from the card ({card['age']})."})
        if pt.get("sex") and pt["sex"] != card["sex"]:
            out.append({"level": "block", "code": "sex_record", "msg": f"Gender on hospital record ({pt['sex']}) differs from the card ({card['sex']})."})
        dage, dsex = fv(f, "age"), fv(f, "sex")
        if dage and abs(int(dage) - int(card["age"])) > 1:
            out.append({"level": "block", "code": "age_dictated", "msg": f"Doctor dictated age {dage}; the card says {card['age']}. Correct the notes or the record."})
        if dsex and dsex != card["sex"]:
            out.append({"level": "block", "code": "sex_dictated", "msg": f"Doctor dictated {'female' if dsex == 'F' else 'male'}; the card says {'female' if card['sex'] == 'F' else 'male'}."})
        if not card.get("active"):
            out.append({"level": "block", "code": "card_inactive", "msg": "Card is not active in the beneficiary registry."})
        pk = P.get((case.get("package") or {}).get("code"))
        if pk:
            amt = (case.get("package") or {}).get("amount") or 0
            if case["payer"] != "PM-JAY":   # private: no family wallet; warn if the estimate exceeds the balance sum insured
                bal = int((case.get("tpa") or {}).get("balance_si") or 300000)
                if amt > bal:
                    out.append({"level": "warn", "code": "si_low", "msg": f"Package / estimate ₹{amt:,} is above the balance sum insured ₹{bal:,}: the patient pays the excess."})
            elif card.get("wallet", 0) < amt:
                out.append({"level": "block", "code": "wallet", "msg": f"Family wallet balance ₹{card['wallet']:,} is below the package amount ₹{amt:,} (a listed rejection reason)."})
            if pk.get("gender") and pk["gender"] != card["sex"]:
                out.append({"level": "block", "code": "pkg_gender", "msg": f"Package {pk['code']} is for female patients; the card says male."})
        others = [c for c in db.all_cases() if c["id"] != case["id"] and (c.get("eligibility") or {}).get("card", {}).get("card_id") == card["card_id"]
                  and c["stage"] not in ("paid", "cancelled")]
        if others:
            out.append({"level": "warn", "code": "duplicate", "msg": f"Another open case uses the same card ({others[0]['id']}). Duplicate claims are a fraud trigger."})
    # same person registered twice: same name + age + gender in another open case (card or no card)
    if not any(m["code"] == "duplicate" for m in out):
        nm = " ".join(pt["name"].lower().split())
        twin = [c for c in db.all_cases() if c["id"] != case["id"] and c["stage"] not in ("paid", "cancelled", "closed")
                and " ".join(c["patient"]["name"].lower().split()) == nm and c["patient"].get("age") == pt.get("age") and c["patient"].get("sex") == pt.get("sex")]
        if twin:
            out.append({"level": "warn", "code": "duplicate", "msg": f"{pt['name']} ({pt.get('age')}/{pt.get('sex')}) is already registered in case {twin[0]['id']} ({STAGE_LABEL[twin[0]['stage']]}). "
                        "Use that case instead of a second registration, or cancel one of them."})
    if case["payer"] != "PM-JAY" and case["stage"] in ("registered", "eligible", "preauth_ready", "preauth_submitted", "preauth_query"):
        t = case.get("tpa") or {}
        hrs = t.get("stay_hours")
        if hrs is not None and int(hrs) < 24 and not t.get("day_care"):
            out.append({"level": "warn", "code": "stay_24h", "msg": f"Planned stay is {int(hrs)} h. Insurers pay cashless only for 24 h of hospitalisation, "
                        "except listed day-care procedures. Mark it as a day-care procedure or the claim can be repudiated."})
    # diagnosis vs package
    pk = P.get((case.get("package") or {}).get("code"))
    dx = (fv(f, "diagnosis") or "").lower()
    if pk and dx:
        icd = fv(f, "icd10") or ""
        ok = any(kw in dx for kw in pk["keywords"]) or (icd and any(icd.startswith(c) or c.startswith(icd) for c in pk["icd"]))
        if not ok:
            out.append({"level": "warn", "code": "pkg_dx", "msg": f"Diagnosis '{fv(f, 'diagnosis')}' doesn't obviously match package {pk['code']} ({pk['name']}). Package mismatch is a rejection reason."})
    # dates
    t = case["times"]
    adm = db.parse(case.get("admitted_at") or t.get("registered"))
    dis = db.parse((case.get("discharge") or {}).get("date"))
    sur = db.parse(case.get("surgery_at"))
    now = db.now()
    if adm and adm > now + dt.timedelta(hours=1):
        out.append({"level": "block", "code": "adm_future", "msg": "Admission date is in the future."})
    if adm and dis and dis < adm:
        out.append({"level": "block", "code": "dis_before_adm", "msg": f"Discharge date ({db.ist(db.iso(dis))[:11]}) is before admission ({db.ist(db.iso(adm))[:11]})."})
    if sur and adm and sur.astimezone(db.IST).date() < adm.astimezone(db.IST).date():   # same-day surgery is fine
        out.append({"level": "block", "code": "surgery_before_adm", "msg": "Surgery date is before the admission date."})
    if sur and dis and sur.astimezone(db.IST).date() > dis.astimezone(db.IST).date():
        out.append({"level": "block", "code": "surgery_after_dis", "msg": "Surgery date is after the discharge date."})
    if adm and dis and pk and pk["per_day"]:
        stay = max(1, (dis.date() - adm.date()).days)
        approved = int((case.get("package") or {}).get("days") or 0) + sum(e.get("extra_days", 0) for e in case.get("enhancements", []) if e["status"] == "approved")
        if approved and stay > approved:
            out.append({"level": "warn", "code": "stay_exceeds", "msg": f"Stay of {stay} days exceeds approved {approved} days. Raise an enhancement before discharge or expect a deduction."})
    return out


# ---------------------------------------------------------------------------
# Readiness and next action
# ---------------------------------------------------------------------------

SIGNOFF_LABEL = {"preauth": "pre-auth request", "enhancement": "enhancement request", "discharge": "discharge summary", "resubmission": "pre-auth resubmission"}


def signoff_key(case: dict, kind: str) -> str | None:
    """Where a sign-off for this document is stored; None if there is nothing to sign yet."""
    if kind == "preauth":
        return "preauth" if case.get("preauth") else None
    if kind == "enhancement":
        e = next((x for x in case.get("enhancements", []) if x["status"] == "draft"), None)
        return f"enhancement:{e['id']}" if e else None
    if kind == "discharge":
        return "discharge" if (case.get("discharge") or {}).get("summary") else None
    if kind == "resubmission":
        r = open_resubmission(case)
        return f"resubmission:{r['id']}" if r and r["status"] == "draft" else None
    return None


def signed(case: dict, kind: str) -> dict | None:
    k = signoff_key(case, kind)
    return (case.get("signoffs") or {}).get(k) if k else None


def preauth_blockers(case: dict) -> list[str]:
    b = []
    if (case.get("eligibility") or {}).get("status") != "verified":
        b.append("Verify the beneficiary against the card")
    if not case.get("preauth"):
        b.append("Doctor's admission dictation is missing")
    if case.get("preauth") and not signed(case, "preauth"):
        b.append("Doctor sign-off on the pre-auth (name, registration no., PIN)")
    if not (case.get("package") or {}).get("code"):
        b.append("Choose the package")
    if case["payer"] == "PM-JAY":
        for d in checklist(case, "preauth")["missing"]:
            b.append(f"Document: {d['label']}" + (" (said, not uploaded)" if d["status"] == "said" else ""))
    for fl in (case.get("preauth") or {}).get("flags", []):
        if fl["type"] in ("impossible", "contradiction"):
            b.append(f"Fix: {fl['message']}")
    for m in mismatches(case):
        if m["level"] == "block":
            b.append(m["msg"])
    return b


def claim_blockers(case: dict) -> list[str]:
    b = []
    dis = case.get("discharge") or {}
    if not dis.get("summary"):
        b.append("Discharge summary not drafted")
    cl = case.get("claim") or {}
    if case["payer"] != "PM-JAY":
        if not (case.get("tpa") or {}).get("final_bill"):
            b.append("Enter the final bill breakup (Cashless tab)")
    elif not cl.get("bill_no") or not cl.get("bill_amount"):
        b.append("Enter the final bill number and amount")
    if case["payer"] == "PM-JAY":
        for d in checklist(case, "claim")["missing"]:
            if d["id"] == "hospital_bill" and cl.get("bill_no"):
                continue
            if d["id"] == "hpe" or d.get("soft"):
                continue  # HPE may follow within 7 days of discharge; nursing charts are flagged to the nurse, not a hard stop
            b.append(f"Document: {d['label']}" + (" (said, not uploaded)" if d["status"] == "said" else ""))
    tl = {x["key"]: x for x in timers(case)}
    if "claim_hard" in tl and tl["claim_hard"]["state"] == "overdue":
        b.append("Day 45 has passed: TMS no longer accepts this claim")
    elif "claim_hard" in tl and not cl.get("late_justification"):
        b.append("Past day 15: add a justification for late submission")
    for m in mismatches(case):
        if m["level"] == "block":
            b.append(m["msg"])
    return b


def next_action(case: dict, role: str = "desk") -> str:
    st = case["stage"]
    if st == "registered":
        return "Verify beneficiary against the card"
    if st == "eligible":
        if not case.get("preauth"):
            return "Doctor: dictate the admission note"
        if not (case.get("package") or {}).get("code"):
            return "Confirm the package"
        m = checklist(case, "preauth")["missing"]
        if m:
            return f"Upload {m[0]['label'].split(' (')[0]}"
        b = preauth_blockers(case)
        return ("Fix: " + b[0][:80]) if b else "Mark ready to send"
    if st == "preauth_ready":
        return "Send pre-auth to TMS"
    if st == "preauth_submitted":
        return "Waiting for payer decision"
    if st in ("preauth_query", "claim_query"):
        q = open_query(case)
        tq = next((x for x in timers(case) if x["key"].endswith("query_reply")), None)
        late = " · OVERDUE: the payer can reject for no / late reply" if tq and tq["state"] == "overdue" else ""
        return (f"Reply to query ({q['n']} of {q['max']})" if q else "Reply to query") + late
    if st == "in_treatment":
        e = open_enhancement(case)
        if e and e["status"] == "draft":
            return "Send enhancement"
        if e:
            return "Waiting for enhancement decision"
        if mismatches(case) and any(m["code"] == "stay_exceeds" for m in mismatches(case)):
            return "Raise enhancement before discharge"
        if case.get("discharge"):
            m = [d for d in checklist(case, "claim")["missing"] if d["id"] in discharge_pack_ids(case)]
            return f"Discharge pack: add {m[0]['label'].split(' (')[0].split(',')[0]}" if m else "Update discharge in TMS"
        if case.get("discharge_planned"):
            return "Doctor planned discharge: draft the summary"
        s = stay(case)
        if s and s["state"] != "ok":
            return f"Day {s['day']} of {s['approved']} approved: extend stay or plan discharge"
        return "Doctor: daily note or discharge"
    private = case["payer"] != "PM-JAY"
    if st == "discharged":
        b = claim_blockers(case)
        return b[0] if b else ("Send final bill + discharge summary to the insurer" if private else "Submit claim")
    if st == "claim_submitted":
        return "Waiting for the insurer's discharge authorisation (3 h)" if private else "Waiting for claim decision"
    if st == "claim_approved":
        cl = case.get("claim") or {}
        if private and int(cl.get("patient_payable") or 0) > 0 and not cl.get("patient_collected"):
            return f"Collect the patient's share ₹{int(cl['patient_payable']):,} at discharge"
        return "Waiting for the insurer's settlement" if private else "Waiting for payment"
    if st == "preauth_rejected" and private:
        return "Cashless denied: patient pays; prepare the reimbursement pack (or ask for review)"
    if st == "preauth_submitted" and private:
        return "Waiting for the insurer (1 h)"
    if st in ("deducted", "claim_rejected", "preauth_rejected"):
        return "Draft review request" if not case.get("review") else "Send review request"
    if st == "review_submitted":
        return "Waiting for review decision"
    if st == "review_upheld":
        return "Review upheld: file arbitration or close the case"
    if st == "arbitration":
        return "Waiting for the arbitration decision"
    if st == "reimbursement":
        return "Patient files the reimbursement claim with the insurer (pack handed over)"
    if st == "cancelled":
        return "Cancelled · no action"
    if st == "closed":
        return "Closed · no action"
    return "No action"


def implants_total(case: dict) -> int:
    return sum(int(i["amount"]) for i in case.get("implants", []))


def sessions_total(case: dict) -> int:
    return sum(int(x["total"]) for x in case.get("sessions", []) if x["status"] == "approved")


def package_total(case: dict) -> int:
    """Package amount incl. add-on implants (100%, outside the 100/50/25 ladder) and approved later surgical sessions."""
    return int((case.get("package") or {}).get("amount") or 0) + implants_total(case) + sessions_total(case)


def money_at_risk(case: dict) -> int:
    pk = case.get("package") or {}
    amt = package_total(case) + sum(int(e.get("amount_delta") or 0) for e in case.get("enhancements", []) if e["status"] == "approved")
    if case["payer"] != "PM-JAY":
        amt = int((case.get("claim") or {}).get("bill_amount") or fv(fields(case), "estimated_cost") or 0)
    return amt


def stay(case: dict) -> dict | None:
    """Which hospital day the patient is on vs the approved days (drives the 'extend stay' prompt)."""
    adm = db.parse(case.get("admitted_at") or case["times"].get("registered"))
    pk = case.get("package") or {}
    if not adm or case["stage"] not in ("in_treatment", "preauth_submitted", "preauth_query") or not pk.get("days"):
        return None
    day = (db.now().astimezone(db.IST).date() - adm.astimezone(db.IST).date()).days + 1
    approved = int(pk["days"])
    return {"day": day, "approved": approved, "state": "overdue" if day > approved else "warn" if day >= approved - 1 else "ok"}


def view(case: dict, full: bool = True) -> dict:
    tl = timers(case)
    worst = None
    for x in tl:
        if x["who"] == "hospital" and (worst is None or x["seconds_left"] < worst["seconds_left"]):
            worst = x
    base = {
        "id": case["id"], "patient": case["patient"], "payer": case["payer"], "stage": case["stage"],
        "stage_label": stage_label(case), "group": STAGE_GROUP[case["stage"]], "timers": tl, "urgent": worst,
        "next": next_action(case), "package": case.get("package"), "money": money_at_risk(case),
        "eligibility": (case.get("eligibility") or {}).get("status", "pending"),
        "open_query": open_query(case), "open_enhancement": open_enhancement(case), "stay": stay(case),
    }
    if not full:
        ck = checklist(case, "claim" if ORDER.index(case["stage"]) >= ORDER.index("discharged") else "preauth")
        hard = [i for i in ck["items"] if not i.get("soft")]
        base["docs"] = {"done": sum(i["status"] in ("done", "uploaded") for i in hard), "total": len(hard)}
        base["issues"] = sum(1 for m in mismatches(case) if m["level"] == "block")
        return base
    base.update({
        "case": case, "mismatches": mismatches(case), "bed_checks": bed_checks(case),
        "checklists": {s: checklist(case, s) for s in ("preauth", "enhancement", "claim")},
        "preauth_blockers": preauth_blockers(case), "claim_blockers": claim_blockers(case),
        "stages": [{"key": k, "label": l} for k, l, _ in STAGES if k not in HIDDEN_STAGES],
        "times_ist": {k: db.ist(v) for k, v in case["times"].items()},
        "audit": db.audit_for(case["id"], 200),
        "signoff": {k: ({**so, "at_ist": db.ist(so["at"])} if (so := signed(case, k)) else None) if signoff_key(case, k) else "n/a"
                    for k in ("preauth", "enhancement", "discharge", "resubmission")},
        "discharge_pack": list(discharge_pack_ids(case)),
    })
    return base
