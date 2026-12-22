"""ClaimVoice API + static web app (port 3000)."""
from __future__ import annotations

import base64
import csv
import io
import json
import logging
import os
import asyncio
import datetime as dt
import hashlib
import re
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from pydantic import Field
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, bis, db, drafts, engine, exports, journey, lifecycle, llm, nursing, rounds, seed, simulate, tpa, voice_agent
from . import packages as P
from .checks import say_items
from .engine import Blocked
from .scheme import DISCHARGE_TYPES, ENHANCEMENT_REASONS, PMJAY, PRIVATE, STANDARD_QUERIES

log = logging.getLogger("claimvoice")
app = FastAPI(title="ClaimVoice", version="2.0.0")
STATIC = Path(__file__).parent / "static"
EVALS = Path(__file__).parent / "evals" / "results.json"


@app.on_event("startup")
def _startup() -> None:
    seed.ensure()


@app.exception_handler(Blocked)
def _blocked(_: Request, e: Blocked):
    return JSONResponse({"detail": str(e)}, status_code=409)


OPEN_API = {"/api/login", "/api/logout", "/api/session", "/api/demo-users"}
NURSE_POST_OK = ("/api/nursing/", "/api/command", "/api/structure")   # everything else a nurse may only read
FIELD_NAMES = {"text": "the dictation", "age": "age", "days": "days", "extra_days": "extra days", "bill_amount": "bill amount", "qty": "quantity",
               "unit_price": "price", "copay_pct": "co-pay %", "room_rate": "room rate", "sum_insured": "sum insured", "balance_si": "balance",
               "room_limit": "room-rent limit", "stay_hours": "stay hours", "codes": "packages", "segments": "rounds parts", "items": "items"}


@app.exception_handler(RequestValidationError)
def _invalid(_: Request, e: RequestValidationError):
    """Form errors as one plain sentence (the UI shows it as is), never a JSON list."""
    parts = []
    for err in e.errors()[:4]:
        loc = [str(x) for x in err.get("loc", []) if x not in ("body",)]
        name = FIELD_NAMES.get(loc[-1], loc[-1].replace("_", " ")) if loc and not loc[-1].isdigit() else "the form"
        t = err.get("type", "")
        if t in ("missing",):
            parts.append(f"{name} is missing")
        elif "int" in t or "float" in t or "number" in t:
            parts.append(f"{name} must be a number")
        elif "greater" in t or "less" in t:
            parts.append(f"{name} is out of range ({err.get('msg', '').lower().replace('input should be ', '')})")
        elif "too_long" in t:
            parts.append(f"{name} is too long")
        elif "json" in t or name == "the form":
            parts.append("the form could not be read")
        else:
            parts.append(f"{name}: {err.get('msg', 'not understood').lower()}")
    return JSONResponse({"detail": "Couldn't use this: " + "; ".join(dict.fromkeys(parts)) + ". Nothing was saved."}, status_code=422)


# Double-click guard: the same POST from the same user with the same body within a few seconds is answered once.
# The second request waits for the first and gets the same answer (marked X-Replayed), so nothing is done twice.
_NO_DEDUPE = ("/guide", "/rounds/split", "/api/command", "/api/login", "/api/logout", "/api/structure", "/api/demo/reset", "/api/voice/")
_recent: dict[str, tuple[float, int, bytes]] = {}
_inflight: dict[str, asyncio.Event] = {}
DEDUPE_S = 4.0


@app.middleware("http")
async def _session(request: Request, call_next):
    tok = request.cookies.get(auth.COOKIE)
    h = request.headers.get("authorization", "")
    if h.lower().startswith("bearer "):
        tok = h[7:].strip()
    request.state.user = auth.lookup(tok)
    request.state.token = tok
    path = request.url.path
    if path.startswith("/api/") and path not in OPEN_API and not path.startswith("/api/voice/") and not request.state.user:
        return JSONResponse({"detail": "Please log in."}, status_code=401)
    u = request.state.user
    db.ACTOR.set({"name": u["name"], "role": u["role"]} if u else None)
    if u and u["role"] == "nurse" and request.method not in ("GET", "HEAD") and path.startswith("/api/") and path not in OPEN_API and not path.startswith("/api/voice/") \
            and not path.startswith(NURSE_POST_OK):
        return JSONResponse({"detail": "Nurses can chart vitals and medicines and read every case, but can't sign off, send anything to the payer or change a claim. "
                                       "Ask the doctor or the desk for this step."}, status_code=403)
    key = None
    if request.method in ("POST", "DELETE") and path.startswith("/api/") and not path.endswith(_NO_DEDUPE) and not any(x in path for x in _NO_DEDUPE):
        body = await request.body()
        key = hashlib.sha256(f"{tok}|{request.method}|{path}|".encode() + body).hexdigest()
        now = time.time()
        for k in [k for k, v in _recent.items() if now - v[0] > DEDUPE_S]:
            _recent.pop(k, None)
        if key in _inflight:
            await _inflight[key].wait()
        if key in _recent:
            _, st, content = _recent[key]
            return Response(content, status_code=st, media_type="application/json", headers={"X-Replayed": "1"})
        _inflight[key] = asyncio.Event()
    try:
        resp = await call_next(request)
        if key and resp.headers.get("content-type", "").startswith("application/json"):
            content = b"".join([chunk async for chunk in resp.body_iterator])
            if resp.status_code < 300:   # only a success is replayed; after an error the user may fix something and retry
                _recent[key] = (time.time(), resp.status_code, content)
            hdrs = {k: v for k, v in resp.headers.items() if k.lower() not in ("content-length",)}
            resp = Response(content, status_code=resp.status_code, headers=hdrs, media_type="application/json")
        return resp
    except Exception as e:  # noqa: BLE001  never a bare 500 page: a sentence and a way forward
        log.exception("Unhandled error on %s %s", request.method, path)
        return JSONResponse({"detail": f"Something went wrong on our side ({type(e).__name__}). This step was not saved; the rest of the app "
                                       "keeps working. Try again, or do this step by hand."}, status_code=500)
    finally:
        if key and key in _inflight:
            _inflight.pop(key).set()


def _date(v: str | None, label: str) -> str | None:
    """A date/time from a form (YYYY-MM-DD or ISO date-time), or None; a plain 400 if it isn't one."""
    if v is None or not str(v).strip():
        return None
    try:
        dt.datetime.fromisoformat(str(v).strip())
        return str(v).strip()
    except ValueError:
        raise HTTPException(400, f"The {label} isn't a date. Use the date picker (for example 2026-12-13).") from None


def who(request: Request, *roles: str) -> tuple[str, str]:
    """(role, display name) of the logged-in user; 403 if their role isn't allowed here."""
    u = request.state.user
    if roles and u["role"] not in roles and u["role"] != "admin":
        names = {"doctor": "a doctor", "desk": "the Arogya Mitra desk", "admin": "an admin", "nurse": "a nurse"}
        raise HTTPException(403, f"Only {' or '.join(names[r] for r in roles)} can do this. You're logged in as {u['name']}.")
    return u["role"], u["name"]


def load(cid: str) -> dict:
    c = db.get(cid)
    if not c:
        raise HTTPException(404, "Case not found")
    if lifecycle.sweep(c):   # 48 h rule: PM-JAY registration with no pre-auth is cancelled automatically
        db.put(c)
    return c


def full(c: dict) -> dict:
    v = engine.view(c)
    v["tms_form"] = drafts.tms_preauth(c) if c.get("preauth") else None
    v["ai"] = llm.enabled()
    v["ai_status"] = llm.status()
    v["journey"] = journey.journey(c)
    v["nursing_summary"] = {"counts": nursing.counts(c), "missing": nursing.charts_missing(c), "open_alerts": nursing.open_alerts(c),
                            "last_vitals": nursing.last(c, "vitals"), "thresholds": nursing.THRESHOLDS_TEXT}
    return v


def save(c: dict) -> dict:
    db.put(c)
    return full(c)


# ---------------------------------------------------------------------------
# Config, queue, cases
# ---------------------------------------------------------------------------

@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/config")
def config():
    return {"ai": llm.enabled(), "model": llm.model_name(), "ai_status": llm.status(),
            "scheme": {k: PMJAY[k] for k in ("name", "state", "max_preauth_queries", "max_claim_queries", "enhancement_max_days", "post_discharge_med_days", "review_threshold_pct")}
            | {"deadlines": {k: v["label"] for k, v in PMJAY["deadlines"].items()}, "private": {k: v["label"] for k, v in PRIVATE["deadlines"].items()}},
            "packages": P.public_list(), "bed_labels": P.BED_LABELS, "bed_rates": P.BED_RATES, "standard_queries": STANDARD_QUERIES,
            "enhancement_reasons": ENHANCEMENT_REASONS, "discharge_types": DISCHARGE_TYPES, "stages": [{"key": k, "label": l, "group": g} for k, l, g in engine.STAGES],
            "doctors": seed.DOCTORS, "samples": {"rounds": seed.ROUNDS_SAMPLE, "discharge": seed.DISCHARGE_SAMPLE, "query": seed.QUERY_REPLY_SAMPLE,
                                                  "enhancement": seed.ENHANCEMENT_SAMPLE, "review": seed.REVIEW_SAMPLE},
            "hospital": exports.HOSPITAL}


class CommandIn(BaseModel):
    text: str = Field(default="", max_length=5000)
    route: str = ""
    case_id: str | None = None


@app.post("/api/command")
def command(body: CommandIn, request: Request):
    """Voice command bar: rules first, AI only when no rule matches (and the AI is up). The UI asks before anything that changes a claim."""
    from . import commands
    u = request.state.user
    role = u["role"] if u["role"] in ("doctor", "nurse") else "desk"
    return commands.interpret(body.text, role, u.get("doctor_key"), {"route": body.route, "case_id": body.case_id})


class StructIn(BaseModel):
    kind: str = "note"
    text: str = Field(default="", max_length=60000)


@app.post("/api/structure")
def structure_preview(body: StructIn):
    """Desk dictation boxes: structure the words (dry run, nothing saved) so the user confirms before the action."""
    from . import structure
    return structure.structure(body.kind, body.text)


class ActionNoteIn(BaseModel):
    text: str = Field(default="", max_length=20000)
    action: str = Field(default="", max_length=200)


@app.post("/api/cases/{cid}/action-note")
def action_note(cid: str, body: ActionNoteIn, request: Request):
    """A dictated note attached to the action just taken (kept in the audit trail)."""
    role, user = who(request)
    c = load(cid)
    if not body.text.strip():
        raise HTTPException(400, "The note is empty.")
    from . import structure
    t = structure.structure("note", body.text)["text"]
    db.audit(cid, role, user, "Note" + (f" on: {body.action[:80]}" if body.action else ""), t[:2000])
    return full(c)


@app.get("/api/robustness")
def robustness():
    f = Path(__file__).parent / "evals" / "robustness.json"
    if not f.exists():
        raise HTTPException(404, "No robustness run yet. Run scripts/robustness.py.")
    return json.loads(f.read_text())


@app.get("/api/voice-coverage")
def voice_coverage():
    from . import coverage
    return coverage.summary()


@app.get("/api/commands")
def command_help():
    from . import commands
    return {"intents": commands.INTENTS, "examples": commands.EXAMPLES}


@app.get("/api/ai/status")
def ai_status():
    return llm.status()


@app.get("/api/cases")
def cases(doctor: str | None = None):
    lifecycle.sweep_all()
    out = []
    for c in db.all_cases():
        if doctor and c["patient"].get("doctor_key") != doctor:
            continue
        v = engine.view(c, full=False)
        v["journey"] = journey.brief(c)
        out.append(v)
    return out



# ---------------------------------------------------------------------------
# One workflow: "Waiting on me" per role, and nurse charting
# ---------------------------------------------------------------------------

@app.get("/api/waiting")
def waiting(request: Request, role: str | None = None):
    """Prioritised list of what is waiting on the logged-in role across cases (admin can look at any role with ?role=)."""
    u = request.state.user
    r = u["role"]
    if r == "admin":
        r = role if role in ("doctor", "nurse", "desk") else "desk"
    lifecycle.sweep_all()
    cs = db.all_cases()
    dk = u.get("doctor_key") if r == "doctor" else None
    items = journey.waiting(r, dk, cs)
    return {"role": r, "role_label": journey.ROLE_LABEL[r], "items": items, "handoffs": journey.handoffs_for(r, dk, cases=cs),
            "counts": {"total": len(items), "urgent": sum(1 for i in items if i["state"] in ("overdue", "warn"))}}


@app.get("/api/nursing/ward")
def nursing_ward(request: Request):
    """The nurse's home: every patient still in a bed, with the last vitals, what is due and what is missing from the charts."""
    out = []
    for c in db.all_cases():
        if c["stage"] not in nursing.BED_STAGES:
            continue
        vd, md = journey._nurse_due(c)
        lv = nursing.last(c, "vitals")
        out.append({"case_id": c["id"], "patient": c["patient"]["name"], "bed": c["patient"].get("bed", ""), "age": c["patient"].get("age"), "sex": c["patient"].get("sex"),
                    "payer": c["payer"], "stage_label": engine.stage_label(c), "last_vitals": lv, "last_meds": nursing.last(c, "meds"),
                    "vitals_due": vd["timer"] if vd else None, "meds_due": md["timer"] if md else None, "counts": nursing.counts(c),
                    "missing": nursing.charts_missing(c) if (c.get("discharge_planned") or c.get("discharge")) else [], "alerts": nursing.open_alerts(c),
                    "doctor": c["patient"].get("doctor", "").split(" (")[0]})
    out.sort(key=lambda x: min([t["seconds_left"] for t in (x["vitals_due"], x["meds_due"]) if t] or [10 ** 9]))
    return {"patients": out, "thresholds": nursing.THRESHOLDS_TEXT}


class NurseParseIn(BaseModel):
    text: str = Field(default="", max_length=20000)
    case_id: str | None = None


@app.post("/api/nursing/parse")
def nursing_parse(body: NurseParseIn, request: Request):
    """Dry run: split a bedside dictation (one bed or a sweep) into per-patient vitals / medicines / notes. Nothing is saved."""
    who(request, "nurse")
    if not body.text.strip():
        raise HTTPException(400, "Say or type the vitals and medicines first, for example “bed 4 temp 99, pulse 88, BP 110/70, SpO2 97, inj pantoprazole 40 mg given”.")
    cases_ = [c for c in db.all_cases() if c["stage"] in nursing.BED_STAGES]
    if body.case_id and not any(c["id"] == body.case_id for c in cases_):
        raise HTTPException(404, "That patient isn't in a bed any more, so nothing can be charted.")
    items = nursing.sweep(body.text, cases_, only=body.case_id)
    for it in items:
        it["has_data"] = bool(it["vitals"] or it["meds"] or it["notes"])
    msg = None if any(i["has_data"] for i in items) else ("Didn't hear any vitals or medicines. Try “temp 99, pulse 88, BP 110/70, SpO2 97” or “inj ceftriaxone 1 g IV given”, "
                                                          "or fill the chart by hand below.")
    return {"items": items, "message": msg, "engine": items[0]["engine"] if items else "rules", "thresholds": nursing.THRESHOLDS_TEXT}


class NurseEntryIn(BaseModel):
    case_id: str = Field(max_length=40)
    vitals: dict | None = None
    meds: list[dict] = Field(default_factory=list, max_length=20)
    notes: list[str] = Field(default_factory=list, max_length=10)
    raw: str = Field(default="", max_length=2000)


class NurseSaveIn(BaseModel):
    entries: list[NurseEntryIn] = Field(min_length=1, max_length=40)


@app.post("/api/nursing/save")
def nursing_save(body: NurseSaveIn, request: Request):
    """Confirmed entries go onto each patient's TPR chart, drug chart and nursing notes. Abnormal vitals raise an alert for the doctor."""
    role, user = who(request, "nurse")
    saved, skipped = [], []
    for e in body.entries:
        c = db.get(e.case_id)
        if not c:
            skipped.append({"case_id": e.case_id, "why": "Patient not found"}); continue
        if c["stage"] not in nursing.BED_STAGES:
            skipped.append({"case_id": e.case_id, "why": f"{c['patient']['name']} is no longer in a bed ({engine.stage_label(c)})"}); continue
        added = nursing.apply(c, e.model_dump(), user, role)
        if not (added["vitals"] or added["meds"] or added["notes"]):
            skipped.append({"case_id": e.case_id, "why": "Nothing believable to save for " + c["patient"]["name"]}); continue
        bits = [x for x in (f"{added['vitals']} vitals" if added["vitals"] else "", f"{added['meds']} medicine(s)" if added["meds"] else "", f"{added['notes']} note(s)" if added["notes"] else "") if x]
        db.audit(c["id"], role, user, "Nursing chart: " + ", ".join(bits), "; ".join([a["text"] for a in added["alerts"]] or [(e.raw or "")[:300]])[:1500])
        for a in added["alerts"]:
            journey.alert_notice(c, f"{a['text']} ({c['patient']['name']}, {c['patient'].get('bed', '')})", user)
        db.put(c)
        saved.append({"case_id": c["id"], "patient": c["patient"]["name"], "bed": c["patient"].get("bed", ""), **{k: added[k] for k in ("vitals", "meds", "notes")}, "alerts": added["alerts"]})
    if not saved:
        raise HTTPException(400, "Nothing was saved: " + ("; ".join(x["why"] for x in skipped) or "no believable values") + ".")
    return {"saved": saved, "skipped": skipped}


class AckIn(BaseModel):
    alert_id: str | None = None


@app.post("/api/cases/{cid}/nursing/ack")
def nursing_ack(cid: str, body: AckIn, request: Request):
    role, user = who(request, "doctor")
    c = load(cid)
    n = nursing.acknowledge(c, user, body.alert_id)
    if not n:
        raise HTTPException(404, "There is no open nurse alert on this patient.")
    db.audit(cid, role, user, "Nurse alert acknowledged", f"{n} alert(s) seen by the doctor")
    return save(c)

@app.get("/api/cases/{cid}")
def case(cid: str):
    return full(load(cid))


class RegisterIn(BaseModel):
    name: str = Field(max_length=120)
    age: int = Field(ge=0, le=120)
    sex: str = Field(max_length=10)
    bed: str = ""
    doctor: str = "rao"
    payer: str = "PM-JAY"
    card_hint: str = ""
    admission_type: str = "Emergency"


def _register(body: RegisterIn, role: str, user: str, source: str) -> dict:
    ids = [int(re.sub(r"\D", "", c["id"]) or 0) for c in db.all_cases()]
    cid = f"c{max(ids + [0]) + 1}"
    doc = body.doctor if body.doctor in seed.DOCTORS else "rao"
    c = seed._case(cid, body.name.strip(), body.age, body.sex.upper()[:1], body.bed, doc, body.card_hint.strip(), payer=body.payer)
    c["admission_type"] = body.admission_type
    db.put(c)
    db.audit(cid, role, user, f"Registered ({source})", f"{body.name}, {body.age}/{body.sex}, {body.bed}")
    return c


@app.post("/api/cases")
def register(body: RegisterIn, request: Request):
    role, user = who(request, "desk")
    if not body.name.strip():
        raise HTTPException(400, "Name is required")
    return engine.view(_register(body, role, user, "manual"))


class ImportIn(BaseModel):
    csv: str


@app.post("/api/his/import")
def his_import(body: ImportIn, request: Request):
    """SIMULATED HIS hand-off: a CSV export of today's admissions (name, age, sex, bed, doctor, payer, card)."""
    role, user = who(request, "desk")
    rows = list(csv.DictReader(io.StringIO(body.csv.strip())))
    if not rows:
        raise HTTPException(400, "No rows found. Expected a header: name,age,sex,bed,doctor,payer,card")
    made, errors = [], []
    for i, r in enumerate(rows, start=2):
        try:
            made.append(_register(RegisterIn(name=r["name"], age=int(r["age"]), sex=r["sex"], bed=r.get("bed", ""), doctor=r.get("doctor", "rao"),
                                             payer=r.get("payer", "PM-JAY") or "PM-JAY", card_hint=r.get("card", "")), role, user, "HIS import")["id"])
        except (KeyError, ValueError) as e:
            errors.append(f"Row {i}: {e}")
    return {"created": made, "errors": errors}


@app.post("/api/demo/reset")
def reset(request: Request):
    role, user = who(request, "admin")
    seed.reset()
    db.audit(None, role, user, "Demo data reset", "")
    return {"ok": True}


# ---------------------------------------------------------------------------
# Login (demo-grade) and doctor sign-off
# ---------------------------------------------------------------------------

class LoginIn(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(body: LoginIn, response: Response):
    r = auth.login(body.username, body.password)
    if not r:
        raise HTTPException(401, "Wrong username or password.")
    tok, user = r
    response.set_cookie(auth.COOKIE, tok, httponly=True, samesite="lax", max_age=12 * 3600)
    db.audit(None, user["role"], user["name"], "Logged in", user["username"])
    return {"user": user, "token": tok}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    auth.logout(request.state.token)
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.get("/api/session")
def session(request: Request):
    if not request.state.user:
        raise HTTPException(401, "Please log in.")
    return {"user": request.state.user}


@app.get("/api/demo-users")
def demo_users():
    return {"password": auth.DEMO_PASSWORD, "pin": auth.DEMO_PIN, "users": [auth.public(u) for u in auth.USERS]}


class SignoffIn(BaseModel):
    kind: str  # preauth | enhancement | discharge
    name: str
    reg_no: str
    pin: str


@app.post("/api/cases/{cid}/signoff")
def signoff(cid: str, body: SignoffIn, request: Request):
    role, user = who(request, "doctor")
    u = request.state.user
    c = load(cid)
    err = auth.check_signoff(u["username"], body.name, body.reg_no, body.pin)
    if not err and u.get("doctor_key") != c["patient"].get("doctor_key"):
        err = f"Only the treating doctor ({c['patient']['doctor'].split(' (')[0]}) can sign off this patient."
    if err:
        db.audit(cid, role, user, "Sign-off refused", f"{body.kind}: {err}")
        raise HTTPException(403 if ("PIN" in err or "Only" in err) else 400, err)
    key = engine.signoff_key(c, body.kind)
    if not key:
        raise Blocked({"preauth": "Dictate the admission note first.", "enhancement": "There is no enhancement draft to sign.",
                       "discharge": "Draft the discharge summary first.", "resubmission": "There is no resubmission draft to sign."}.get(body.kind, "Unknown sign-off type."))
    so = {"kind": body.kind, "name": body.name.strip(), "reg_no": body.reg_no.strip(), "at": db.iso(), "username": u["username"]}
    c.setdefault("signoffs", {})[key] = so
    db.audit(cid, role, user, f"Signed off: {engine.SIGNOFF_LABEL[body.kind]}", f"{so['name']} · Reg. {so['reg_no']} · PIN confirmed")
    return save(c)


@app.get("/api/audit")
def audit(case: str | None = None):
    return db.audit_for(case, 400)


# ---------------------------------------------------------------------------
# Eligibility (simulated BIS)
# ---------------------------------------------------------------------------

@app.get("/api/beneficiaries")
def beneficiaries(q: str = ""):
    return bis.search(q)


class EligIn(BaseModel):
    card_id: str
    method: str = "aadhaar_bio"


@app.post("/api/cases/{cid}/eligibility")
def eligibility(cid: str, body: EligIn, request: Request):
    role, user = who(request, "desk")
    c = load(cid)
    if c["payer"] != "PM-JAY":
        card = {"card_id": body.card_id, "name": c["patient"]["name"], "age": c["patient"]["age"], "sex": c["patient"]["sex"], "active": True, "wallet": 0, "abha": ""}
        if not body.card_id.strip():
            raise HTTPException(400, "Enter the policy / member ID")
        label = body.method if body.method in ("Policy card + photo ID", "TPA portal lookup (simulated)") else "Policy card + photo ID"
        c["eligibility"] = {"status": "verified", "card": card, "method": "policy", "method_label": label + " checked", "at": db.iso()}
        c["patient"]["policy"] = body.card_id.strip()
        tpa.terms(c)["policy_no"] = body.card_id.strip()
    else:
        card = bis.find(body.card_id)
        if not card:
            raise HTTPException(404, "No beneficiary with that PM-JAY ID or ABHA in the demo registry")
        labels = {"aadhaar_bio": "Aadhaar biometric (fingerprint) · simulated", "otp": "Aadhaar OTP · simulated", "face": "Face authentication · simulated",
                  "declaration": "MS declaration + consent form (Aadhaar failed)"}
        status = "verified" if card["active"] else "failed"
        c["eligibility"] = {"status": status, "card": card, "method": body.method, "method_label": labels.get(body.method, body.method), "at": db.iso()}
        if status == "failed":
            db.put(c); db.audit(cid, role, user, "Eligibility failed", f"{card['card_id']} is not active")
            raise Blocked(f"{card['card_id']} is not active in the beneficiary registry. Treat as non-scheme patient or check the card.")
    c["documents"]["id_card"] = {"status": "uploaded", "name": "card_verified.txt", "size": 1200, "type": "text/plain", "at": db.iso(), "demo": True}
    if c["stage"] == "registered":
        engine.move(c, "eligible", role, user, c["eligibility"]["method_label"])
    db.audit(cid, role, user, "Beneficiary verified", f"{card['card_id']} · {c['eligibility']['method_label']}")
    return save(c)


class FixIn(BaseModel):
    action: str
    bed: str | None = None


@app.post("/api/cases/{cid}/fix")
def fix(cid: str, body: FixIn, request: Request):
    role, user = who(request, "desk")
    c = load(cid)
    if body.action == "use_card_name":
        card = (c.get("eligibility") or {}).get("card") or {}
        old = c["patient"]["name"]; c["patient"]["name"] = card.get("name", old)
        db.audit(cid, role, user, "Name corrected to match card", f"'{old}' → '{c['patient']['name']}'")
    elif body.action == "set_bed" and body.bed:
        pk = c.get("package") or {}
        drafts.set_package(c, pk["code"], body.bed, pk.get("days"))
        db.audit(cid, role, user, "Bed category changed", P.BED_LABELS.get(body.bed, body.bed))
    else:
        raise HTTPException(400, "Unknown fix")
    return save(c)


# ---------------------------------------------------------------------------
# Pre-auth: dictation, live guide, package, edits, ready
# ---------------------------------------------------------------------------

class DictIn(BaseModel):
    text: str = Field(max_length=60000)
    item: str | None = None


@app.post("/api/cases/{cid}/guide")
def guide(cid: str, body: DictIn):
    c = load(cid)
    from . import parser
    f = parser.parse(body.text)["fields"]
    code = (c.get("package") or {}).get("code")
    sugg = engine.suggest(f, body.text, c["patient"].get("sex"))
    if not code and sugg:
        code = sugg[0]["code"]
    p = P.get(code)
    items = say_items(f, p["say"] if p else None)
    return {"items": items, "covered": sum(i["done"] for i in items), "total": len(items), "package": code,
            "package_name": p["name"] if p else None, "suggestions": sugg}


@app.post("/api/cases/{cid}/preauth")
def preauth(cid: str, body: DictIn, request: Request):
    role, user = who(request)
    if not body.text.strip():
        raise HTTPException(400, "The dictation is empty. Speak or type the admission note first.")
    c = load(cid)
    if c["stage"] not in ("registered", "eligible", "preauth_ready", "preauth_query"):
        raise Blocked("The pre-auth was already sent. Use a daily note, query reply or enhancement instead.")
    c["dictations"].append({"at": db.iso(), "kind": "admission" if not body.item else f"fix:{body.item}", "text": body.text.strip(), "role": role})
    pr = drafts.preauth_dictate(c, body.text, body.item)
    if c["stage"] == "preauth_ready":
        c["stage"] = "eligible"
    db.audit(cid, role, user, "Admission note dictated" if not body.item else f"Fixed by voice: {body.item}",
             f"{pr['engine']} · package {c['package']['code'] if c.get('package') else '-'}")
    return save(c)


class EditIn(BaseModel):
    field: str
    value: str


@app.post("/api/cases/{cid}/preauth/edit")
def preauth_edit(cid: str, body: EditIn, request: Request):
    role, user = who(request)
    c = load(cid)
    pr = c.get("preauth")
    if not pr:
        raise HTTPException(400, "Nothing to edit yet")
    val: object = body.value.strip()
    if body.field in ("los_days", "estimated_cost", "age"):
        d = re.sub(r"[^\d]", "", body.value)
        val = int(d) if d else None
    old = (pr["fields"].get(body.field) or {}).get("value")
    pr["fields"][body.field] = {"value": val, "confidence": "high", "source": f"edited by {user}"}
    p = P.get((c.get("package") or {}).get("code"))
    from .checks import run_checks
    res = run_checks(pr["fields"], p["say"] if p else None, pr["text"], [x for x in pr["flags"] if x["type"] == "suggestion"])
    pr.update(res); pr["say"] = say_items(res["fields"], p["say"] if p else None)
    if (c.get("signoffs") or {}).pop("preauth", None):
        db.audit(cid, role, user, "Sign-off cleared", "Pre-auth edited after the doctor signed: needs a fresh sign-off")
    db.audit(cid, role, user, f"Edited {body.field}", f"{old!r} → {val!r}")
    return save(c)


class ApplyIn(BaseModel):
    original: str
    suggestion: str


@app.post("/api/cases/{cid}/preauth/apply")
def preauth_apply(cid: str, body: ApplyIn, request: Request):
    role, user = who(request)
    c = load(cid)
    pr = c["preauth"]
    pr["text"] = re.sub(re.escape(body.original), body.suggestion, pr["text"], flags=re.I)
    pr["flags"] = [f for f in pr["flags"] if not (f["type"] == "suggestion" and f["original"] == body.original)]
    meds = (pr["fields"].get("medications") or {}).get("value") or []
    if body.suggestion not in meds:
        meds.append(body.suggestion)
    pr["fields"]["medications"] = {"value": meds, "confidence": "high", "source": "confirmed"}
    db.audit(cid, role, user, "Accepted spelling fix", f"{body.original} → {body.suggestion}")
    return save(c)


class PackageIn(BaseModel):
    code: str
    bed: str | None = None
    days: int | None = Field(default=None, ge=1, le=90)
    extra: list[str] | None = None  # more procedures in the same OT session (multiple surgical packages)


@app.post("/api/cases/{cid}/package")
def package(cid: str, body: PackageIn, request: Request):
    role, user = who(request, "desk")
    c = load(cid)
    if c["stage"] not in ("registered", "eligible", "preauth_ready", "preauth_query"):
        raise Blocked("The package is locked once pre-auth is approved. Use an enhancement (more days, bed, one more procedure) or a resubmission (change the package) instead.")
    pk = drafts.set_package(c, body.code, body.bed, body.days, body.extra)
    if c["stage"] == "preauth_ready":
        c["stage"] = "eligible"
    db.audit(cid, role, user, "Package confirmed", f"{pk['code']} · {pk['basis']}" +
             ("".join(f" | {x['code']} {x['share']}% = ₹{x['payable']:,}" for x in pk.get("lines", []))))
    return save(c)


@app.post("/api/cases/{cid}/ready")
def ready(cid: str, request: Request):
    role, user = who(request, "desk")
    c = load(cid)
    b = engine.preauth_blockers(c)
    if b:
        raise Blocked("Not ready yet: " + b[0])
    engine.move(c, "preauth_ready", role, user, "Desk checked: all documents and checks complete")
    return save(c)


# ---------------------------------------------------------------------------
# Documents (upload stores the file; 2 MB per document, as on NHCX)
# ---------------------------------------------------------------------------

class DocIn(BaseModel):
    name: str
    data: str  # base64 or data URL
    type: str = "application/octet-stream"


@app.post("/api/cases/{cid}/documents/{did}")
def upload(cid: str, did: str, body: DocIn, request: Request):
    role, user = who(request)
    c = load(cid)
    raw = body.data.split(",", 1)[1] if body.data.startswith("data:") else body.data
    try:
        blob = base64.b64decode(raw, validate=False)
    except Exception:
        raise HTTPException(400, "Could not read the file")
    if len(blob) > exports.MAX_DOC:
        raise Blocked(f"{body.name} is {len(blob) / 1048576:.1f} MB. Each document must be 2 MB or less (NHCX limit). Compress or re-scan it.")
    if not blob:
        raise HTTPException(400, "The file is empty")
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", f"{cid}_{did}_{body.name}")[:120]
    (db.UPLOADS / safe).write_bytes(blob)
    c["documents"][did] = {"status": "uploaded", "name": body.name, "size": len(blob), "type": body.type, "at": db.iso(), "file": safe}
    db.audit(cid, role, user, "Document uploaded", f"{did}: {body.name} ({len(blob) // 1024} KB)")
    return save(c)


@app.delete("/api/cases/{cid}/documents/{did}")
def remove_doc(cid: str, did: str, request: Request):
    role, user = who(request)
    c = load(cid)
    d = c["documents"].pop(did, None)
    if d and d.get("file"):
        try:
            (db.UPLOADS / d["file"]).unlink()
        except OSError:
            pass
    db.audit(cid, role, user, "Document removed", did)
    return save(c)


@app.get("/api/cases/{cid}/documents/{did}/file")
def doc_file(cid: str, did: str):
    c = load(cid)
    d = c["documents"].get(did)
    if not d:
        raise HTTPException(404, "No such document")
    if d.get("file") and (db.UPLOADS / d["file"]).exists():
        return FileResponse(db.UPLOADS / d["file"], media_type=d.get("type"), filename=d["name"])
    from reportlab.pdfgen import canvas
    buf = io.BytesIO(); cv = canvas.Canvas(buf)
    cv.setFont("Helvetica-Bold", 16); cv.drawString(60, 780, "DEMO DOCUMENT · placeholder")
    cv.setFont("Helvetica", 11); cv.drawString(60, 755, f"{d['name']} for case {cid} ({c['patient']['name']})"); cv.drawString(60, 738, "Seeded demo record. No real patient data.")
    cv.save()
    return Response(buf.getvalue(), media_type="application/pdf", headers={"Content-Disposition": f"inline; filename={did}_demo.pdf"})


# ---------------------------------------------------------------------------
# Treatment: daily notes, enhancement, discharge
# ---------------------------------------------------------------------------

@app.post("/api/cases/{cid}/notes")
def note(cid: str, body: DictIn, request: Request):
    role, user = who(request)
    if not body.text.strip():
        raise HTTPException(400, "The note is empty")
    c = load(cid)
    if c["stage"] not in ("in_treatment", "preauth_submitted", "preauth_query", "eligible", "preauth_ready"):
        raise Blocked("Daily notes are for patients still in hospital.")
    n = drafts.note_from_text(body.text)
    c["notes"].append(n)
    c["dictations"].append({"at": db.iso(), "kind": "daily_note", "text": body.text.strip(), "role": role})
    db.audit(cid, role, user, "Daily note dictated", ", ".join(n["intents"]) or "progress note")
    return save(c)


class EnhIn(BaseModel):
    text: str = Field(max_length=60000)
    extra_days: int | None = Field(default=None, ge=0, le=30)
    bed_to: str | None = None
    add_code: str | None = None


@app.post("/api/cases/{cid}/enhancement")
def enhancement(cid: str, body: EnhIn, request: Request):
    role, user = who(request)
    if not body.text.strip():
        raise HTTPException(400, "Say why the patient needs more days, a bed change or another procedure.")
    c = load(cid)
    bed_to = (body.bed_to or "").strip() or None
    add_code = (body.add_code or "").strip().upper() or None
    if bed_to and bed_to not in P.BED_RATES:
        raise HTTPException(400, f"Unknown bed category '{bed_to[:30]}'. Pick one of: {', '.join(P.BED_LABELS.values())}.")
    if add_code and add_code not in P.PACKAGES:
        raise HTTPException(400, f"Unknown package code '{add_code[:20]}'. Pick a package from the list.")
    e = drafts.enhancement_dictate(c, body.text, body.extra_days or None, bed_to, add_code)
    c["dictations"].append({"at": db.iso(), "kind": "enhancement", "text": body.text.strip(), "role": role})
    db.audit(cid, role, user, f"Enhancement {e['id']} drafted", e["basis"] or "no change detected")
    return save(c)


class DischargeIn(BaseModel):
    text: str = Field(max_length=60000)
    type: str = "normal"
    date: str | None = None
    surgery_date: str | None = None
    stage: str | None = None          # LAMA / DAMA / death: before | during | after surgery (or medical)
    event_date: str | None = None     # LAMA / DAMA / death date
    destination: str | None = None    # referral: higher centre


@app.post("/api/cases/{cid}/discharge")
def discharge(cid: str, body: DischargeIn, request: Request):
    role, user = who(request)
    if not body.text.strip():
        raise HTTPException(400, "Dictate the hospital course first.")
    c = load(cid)
    dtype = (body.type or "normal").strip().lower()
    if dtype not in {t["id"] for t in DISCHARGE_TYPES}:
        raise HTTPException(400, "Pick the discharge type from the list (normal, LAMA, DAMA, death, referred).")
    stage = (body.stage or "").strip().lower() or None
    if stage and stage not in drafts.STAGE_LABELS:
        raise HTTPException(400, "Pick the stage from the list (before / during / after surgery, or medical management).")
    dest = (body.destination or "").strip()[:200] or None
    d = drafts.discharge_dictate(c, body.text, dtype, _date(body.date, "discharge date"), _date(body.surgery_date, "surgery date"), stage,
                                 _date(body.event_date, "event date"), dest)
    c["dictations"].append({"at": db.iso(), "kind": "discharge", "text": body.text.strip(), "role": role})
    db.audit(cid, role, user, "Discharge summary drafted", f"{d['type']}; missing: {', '.join(d['missing']) or 'none'}")
    return save(c)


# ---------------------------------------------------------------------------
# Queries, claim, review
# ---------------------------------------------------------------------------

@app.post("/api/cases/{cid}/query/reply")
def query_reply(cid: str, body: DictIn, request: Request):
    role, user = who(request)
    if not body.text.strip():
        raise HTTPException(400, "Dictate the answer first.")
    c = load(cid)
    q = engine.open_query(c)
    if not q:
        raise Blocked("There is no open query on this case.")
    drafts.query_reply(c, q, body.text)
    c["dictations"].append({"at": db.iso(), "kind": "query_reply", "text": body.text.strip(), "role": role})
    db.audit(cid, role, user, f"Reply to {q['id']} drafted", ", ".join(m["id"] for m in q["matched"]))
    return save(c)


class ClaimIn(BaseModel):
    bill_no: str = ""
    bill_date: str = ""
    bill_amount: int | None = Field(default=None, ge=0, le=100_000_000)
    late_justification: str = ""


@app.post("/api/cases/{cid}/claim")
def claim(cid: str, body: ClaimIn, request: Request):
    role, user = who(request, "desk")
    c = load(cid)
    cl = c.setdefault("claim", {})
    for k, v in body.model_dump().items():
        if v not in (None, ""):
            cl[k] = v
    db.audit(cid, role, user, "Claim details saved", f"Bill {cl.get('bill_no', '')} ₹{cl.get('bill_amount') or 0:,}")
    return save(c)


@app.post("/api/cases/{cid}/review")
def review(cid: str, body: DictIn, request: Request):
    role, user = who(request)
    if not body.text.strip():
        raise HTTPException(400, "Dictate the grounds for review first.")
    c = load(cid)
    rv = drafts.review_dictate(c, body.text)
    c["dictations"].append({"at": db.iso(), "kind": "review", "text": body.text.strip(), "role": role})
    db.audit(cid, role, user, "Review request drafted", rv["route"])
    return save(c)


# ---------------------------------------------------------------------------
# Simulated TMS submissions
# ---------------------------------------------------------------------------

class SendIn(BaseModel):
    action: str  # preauth | query_reply | enhancement | discharge | claim | review | payment
    outcome: str = "auto"  # auto | approve | query | deduct | reject


@app.post("/api/cases/{cid}/send")
def send(cid: str, body: SendIn, request: Request):
    role, user = who(request, "desk")
    c = load(cid)
    fn = {"preauth": simulate.submit_preauth, "query_reply": simulate.send_query_reply, "enhancement": simulate.submit_enhancement,
          "claim": simulate.submit_claim, "review": simulate.submit_review}
    if body.action == "discharge":
        r = simulate.update_discharge(c, role, user)
    elif body.action == "payment":
        r = simulate.mark_paid(c, role, user)
    elif body.action == "resubmission":
        r = lifecycle.resubmit_send(c, body.outcome, role, user)
    elif body.action == "discharge_auth":
        r = simulate.discharge_authorisation(c, body.outcome, role, user)
    elif body.action in fn:
        r = fn[body.action](c, body.outcome, role, user)
    else:
        raise HTTPException(400, "Unknown action")
    v = save(c)
    v["result"] = r
    return v


# ---------------------------------------------------------------------------
# Private insurer / TPA cashless
# ---------------------------------------------------------------------------

def _private(cid: str) -> dict:
    c = load(cid)
    if c["payer"] == "PM-JAY":
        raise HTTPException(400, "This is a PM-JAY case; the cashless (TPA) flow is for private insurance.")
    return c


@app.get("/api/cases/{cid}/tpa")
def tpa_view(cid: str):
    c = _private(cid)
    t = tpa.terms(c)
    return {"terms": {k: v for k, v in t.items() if k not in ("final_bill", "approvals", "estimate", "emails")}, "estimate": tpa.estimate(c),
            "approvals": [{**a, "at_ist": db.ist(a["at"])} for a in t.get("approvals", [])], "approved": tpa.approved(c),
            "final_bill": t.get("final_bill") or tpa.default_bill(c), "bill_saved": bool(t.get("final_bill")), "settlement": tpa.settle(c),
            "heads": [{"key": k, "label": l, "proportionate": p} for k, l, p in tpa.BILL_HEADS], "non_payable_common": tpa.COMMON_NON_PAYABLE,
            "emails": t.get("emails", {})}


class BillIn(BaseModel):
    items: dict[str, int]
    non_payable: list[dict] = []
    days: int = Field(default=1, ge=1, le=365)
    room_rate: int | None = Field(default=None, ge=0, le=10_000_000)


class TermsIn(BaseModel):
    tpa_name: str | None = None
    policy_no: str | None = None
    sum_insured: int | None = Field(default=None, ge=0, le=1_000_000_000)
    balance_si: int | None = Field(default=None, ge=0, le=1_000_000_000)
    room_limit: int | None = Field(default=None, ge=0, le=10_000_000)
    room_type: str | None = None
    room_rate: int | None = Field(default=None, ge=0, le=10_000_000)
    copay_pct: int | None = Field(default=None, ge=0, le=100)
    email: str | None = None
    day_care: bool | None = None       # listed day-care procedure: the 24 h hospitalisation rule does not apply
    stay_hours: int | None = Field(default=None, ge=0, le=2000)      # planned stay in hours (checked against the 24 h rule)


@app.post("/api/cases/{cid}/tpa/terms")
def tpa_terms(cid: str, body: TermsIn, request: Request):
    """Desk enters the policy terms read from the policy schedule / TPA card (sum insured, room-rent limit, co-pay)."""
    role, user = who(request, "desk")
    c = _private(cid)
    if c["stage"] in ("claim_submitted", "claim_approved", "paid"):
        raise Blocked("Policy terms are locked once the final bill is sent.")
    t = tpa.terms(c)
    ch = {k: v for k, v in body.model_dump().items() if v is not None}
    for k in ("sum_insured", "balance_si", "room_limit", "room_rate"):
        if k in ch and ch[k] < 0:
            raise HTTPException(400, f"{k} cannot be negative")
    if "stay_hours" in ch and not 0 <= ch["stay_hours"] <= 24 * 60:
        raise HTTPException(400, "Planned stay must be between 0 and 1440 hours")
    if "copay_pct" in ch and not 0 <= ch["copay_pct"] <= 50:
        raise HTTPException(400, "Co-pay must be between 0 and 50%")
    if "sum_insured" in ch and "balance_si" not in ch and t["balance_si"] == t["sum_insured"]:
        ch["balance_si"] = ch["sum_insured"]
    t.update({k: (v.strip()[:80] if isinstance(v, str) else v) for k, v in ch.items()})
    if c["stage"] in ("registered", "eligible", "preauth_ready"):
        t.pop("estimate", None)    # estimate not sent yet: recompute with the new room rate
    db.audit(cid, role, user, "Policy terms updated", ", ".join(f"{k}={v}" for k, v in ch.items()))
    return save(c)


class CollectIn(BaseModel):
    receipt: str = ""
    mode: str = "UPI"   # Cash | UPI | Card


@app.post("/api/cases/{cid}/tpa/collect")
def tpa_collect(cid: str, body: CollectIn, request: Request):
    """Desk records the patient's share collected at discharge (hospital receipt; not a payment ClaimVoice takes)."""
    role, user = who(request, "desk")
    c = _private(cid)
    cl = c.get("claim") or {}
    if c["stage"] != "claim_approved" or cl.get("patient_payable") is None:
        raise Blocked("Record the patient's share after the insurer's discharge authorisation.")
    cl["patient_collected"] = {"at": db.iso(), "amount": int(cl["patient_payable"]), "receipt": body.receipt.strip()[:40] or f"RCPT-{cid.upper()}",
                               "mode": body.mode if body.mode in ("Cash", "UPI", "Card") else "UPI"}
    db.audit(cid, role, user, "Patient share collected", f"₹{int(cl['patient_payable']):,} by {cl['patient_collected']['mode']} · receipt {cl['patient_collected']['receipt']}")
    return save(c)


@app.post("/api/cases/{cid}/tpa/bill")
def tpa_bill(cid: str, body: BillIn, request: Request):
    role, user = who(request, "desk")
    c = _private(cid)
    if c["stage"] not in ("in_treatment", "discharged"):
        raise Blocked("The final bill is entered while the patient is in hospital or at discharge, before it is sent to the insurer.")
    items = {k: max(0, int(v)) for k, v in body.items.items() if k in tpa.HEAD_LABEL}
    nonpay = [{"item": str(x.get("item", ""))[:80], "amount": max(0, int(x.get("amount") or 0))} for x in body.non_payable if str(x.get("item", "")).strip()]
    t = tpa.terms(c)
    t.setdefault("estimate", tpa.estimate(c))   # keep the estimate as sent before the room rate changes
    t["final_bill"] = {"items": items, "non_payable": nonpay, "days": max(1, body.days), "room_rate": body.room_rate or t["room_rate"], "at": db.iso()}
    if body.room_rate:
        t["room_rate"] = body.room_rate             # the room actually billed
    se = tpa.settle(c)
    c.setdefault("claim", {})["bill_amount"] = se["total"]
    db.audit(cid, role, user, "Final bill entered", f"Bill ₹{se['total']:,} → insurer ₹{se['insurer']:,}, patient ₹{se['patient']:,}")
    v = save(c)
    v["settlement"] = se
    return v


@app.post("/api/cases/{cid}/tpa/email/{qid}")
def tpa_email(cid: str, qid: str, request: Request):
    role, user = who(request, "desk")
    c = _private(cid)
    q = next((x for x in c.get("queries", []) if x["id"] == qid), None)
    if not q:
        raise HTTPException(404, "Query not found")
    d = tpa.email_draft(c, {**q, "answer": q.get("reply", "")})
    tpa.terms(c).setdefault("emails", {})[qid] = {**d, "at": db.iso()}
    db.audit(cid, role, user, f"Email reply drafted for {qid}", "Copy / download only: ClaimVoice does not send email")
    db.put(c)
    return d


@app.get("/api/cases/{cid}/tpa/email/{qid}.txt")
def tpa_email_txt(cid: str, qid: str):
    c = _private(cid)
    d = tpa.terms(c).get("emails", {}).get(qid)
    if not d:
        raise HTTPException(404, "Draft the email first.")
    txt = f"To: {d['to']}\nSubject: {d['subject']}\n\n{d['body']}\n"
    return Response(txt, media_type="text/plain; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{cid}_{qid}_reply.txt"'})


@app.get("/api/cases/{cid}/cashless.pdf")
def cashless_pdf(cid: str):
    c = _private(cid)
    return Response(exports.cashless_pdf(c), media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{cid}_cashless_request.pdf"'})


# ---------------------------------------------------------------------------
# Rounds mode
# ---------------------------------------------------------------------------

class RoundsIn(BaseModel):
    text: str = Field(max_length=60000)
    doctor: str = "rao"


@app.post("/api/rounds/split")
def rounds_split(body: RoundsIn):
    if not body.text.strip():
        raise HTTPException(400, "Dictate your round first.")
    open_cases = [c for c in db.all_cases() if c["patient"].get("doctor_key") == body.doctor and c["stage"] not in ("discharged", "claim_submitted", "claim_query",
                                                                                                                   "claim_approved", "deducted", "claim_rejected", "review_submitted", "paid", "cancelled")]
    return {"segments": rounds.split(body.text, open_cases),
            "patients": [{"id": c["id"], "name": c["patient"]["name"], "bed": c["patient"].get("bed"), "stage": engine.STAGE_LABEL[c["stage"]]} for c in open_cases]}


class Segment(BaseModel):
    case_id: str
    text: str
    intent: str = "note"


class RoundsSaveIn(BaseModel):
    segments: list[Segment]


@app.post("/api/rounds/save")
def rounds_save(body: RoundsSaveIn, request: Request):
    role, user = who(request)
    if not body.segments:
        raise HTTPException(400, "Nothing to save.")
    results, before = [], {}
    for s in body.segments:
        c = db.get(s.case_id)
        if not c or not s.text.strip():
            continue
        before.setdefault(c["id"], json.loads(json.dumps(c)))  # snapshot for "Undo last save"
        try:
            c["dictations"].append({"at": db.iso(), "kind": f"rounds:{s.intent}", "text": s.text.strip(), "role": role})
            if s.intent == "admission":
                drafts.preauth_dictate(c, s.text)
                if c["stage"] == "preauth_ready":
                    c["stage"] = "eligible"
                done = "Pre-auth draft created"
            elif s.intent == "query_reply" and engine.open_query(c):
                drafts.query_reply(c, engine.open_query(c), s.text); done = "Query reply drafted"
            else:
                c["notes"].append(drafts.note_from_text(s.text)); done = "Daily note saved"
                if s.intent == "enhancement":
                    e = drafts.enhancement_dictate(c, s.text); done += f" · enhancement {e['id']} drafted"
                elif s.intent == "discharge":
                    c["discharge_planned"] = db.iso(); done += " · discharge planned (desk notified)"
            db.audit(c["id"], role, user, "Rounds dictation saved", f"{s.intent}: {done}")
            db.put(c)
            results.append({"case_id": c["id"], "patient": c["patient"]["name"], "ok": True, "done": done})
        except Blocked as e:
            db.put(c)
            results.append({"case_id": c["id"], "patient": c["patient"]["name"], "ok": False, "done": str(e)})
    revs = {cid: db.get(cid)["_rev"] for cid in before}
    db.meta("rounds:last_save", json.dumps({"at": db.iso(), "role": role, "user": user, "before": before, "revs": revs,
                                            "patients": [r["patient"] for r in results]}))
    return {"results": results, "undo": {"available": True, "patients": sorted({r["patient"] for r in results})}}


@app.get("/api/rounds/last")
def rounds_last():
    raw = db.meta("rounds:last_save")
    if not raw:
        return {"available": False}
    d = json.loads(raw)
    return {"available": True, "at_ist": db.ist(d["at"]), "user": d["user"], "patients": sorted(set(d["patients"]))}


@app.post("/api/rounds/undo")
def rounds_undo(request: Request):
    role, user = who(request)
    raw = db.meta("rounds:last_save")
    if not raw:
        raise HTTPException(404, "There is no rounds save to undo.")
    d = json.loads(raw)
    changed = [db.get(cid)["patient"]["name"] for cid, rev in d["revs"].items() if (db.get(cid) or {}).get("_rev") != rev]
    if changed:
        raise HTTPException(409, "Can't undo: " + ", ".join(changed) + " changed after the rounds save. Fix those by hand.")
    for cid, snap in d["before"].items():
        cur = db.get(cid)
        snap["_rev"] = cur["_rev"]
        db.put(snap)
        db.audit(cid, role, user, "Rounds save undone", f"Reverted notes, drafts and stage from the save at {db.ist(d['at'])} by {d['user']}")
    db.meta_del("rounds:last_save")
    return {"undone": sorted({s["patient"]["name"] for s in d["before"].values()})}



# ---------------------------------------------------------------------------
# Off the happy path: cancel, resubmit, SHA exception, implants, staged surgeries, DRG, arbitration, reimbursement
# ---------------------------------------------------------------------------

class ReasonIn(BaseModel):
    reason: str = ""


@app.post("/api/cases/{cid}/cancel")
def cancel(cid: str, body: ReasonIn, request: Request):
    role, user = who(request, "desk")
    c = load(cid)
    lifecycle.cancel_registration(c, body.reason, role, user)
    return save(c)


@app.post("/api/cases/{cid}/preauth/cancel")
def preauth_cancel(cid: str, body: ReasonIn, request: Request):
    role, user = who(request, "desk")
    c = load(cid)
    lifecycle.cancel_preauth(c, body.reason, role, user)
    return save(c)


class ResubmitIn(BaseModel):
    reason: str = ""
    codes: list[str] = []
    bed: str | None = None
    days: int | None = Field(default=None, ge=1, le=90)


@app.post("/api/cases/{cid}/resubmit")
def resubmit(cid: str, body: ResubmitIn, request: Request):
    role, user = who(request)
    c = load(cid)
    lifecycle.resubmit_draft(c, body.reason, body.codes, body.bed, body.days, role, user)
    return save(c)


@app.delete("/api/cases/{cid}/resubmit")
def resubmit_withdraw(cid: str, request: Request):
    role, user = who(request)
    c = load(cid)
    r = engine.open_resubmission(c)
    if not r:
        raise Blocked("There is no open resubmission.")
    r["status"] = "withdrawn"
    db.audit(cid, role, user, f"Resubmission {r['id']} withdrawn")
    return save(c)


class ExceptionIn(BaseModel):
    codes: list[str] = []
    justification: str = ""
    bed: str | None = None
    days: int | None = Field(default=None, ge=1, le=90)


@app.post("/api/cases/{cid}/exception")
def exception_request(cid: str, body: ExceptionIn, request: Request):
    role, user = who(request)
    c = load(cid)
    lifecycle.request_exception(c, body.codes, body.justification, body.bed, body.days, role, user)
    return save(c)


class DecideIn(BaseModel):
    outcome: str = "auto"   # auto | approve | reject
    note: str = ""


@app.post("/api/cases/{cid}/exception/decide")
def exception_decide(cid: str, body: DecideIn, request: Request):
    """SIMULATED State Health Agency decision (the desk rehearses either outcome)."""
    role, user = who(request, "desk")
    c = load(cid)
    lifecycle.decide_exception(c, body.outcome, body.note, role, user)
    return save(c)


class ImplantIn(BaseModel):
    item_id: str
    qty: int = Field(default=1, ge=1, le=4)
    unit_price: int | None = Field(default=None, ge=0, le=10_000_000)
    barcode: str = ""
    invoice_no: str = ""


@app.get("/api/implants")
def implants_catalog():
    return lifecycle.IMPLANTS


@app.post("/api/cases/{cid}/implants")
def implant_add(cid: str, body: ImplantIn, request: Request):
    role, user = who(request, "desk")
    c = load(cid)
    lifecycle.add_implant(c, body.item_id, body.qty, body.unit_price, body.barcode, body.invoice_no, role, user)
    return save(c)


@app.delete("/api/cases/{cid}/implants/{iid}")
def implant_remove(cid: str, iid: str, request: Request):
    role, user = who(request, "desk")
    c = load(cid)
    lifecycle.remove_implant(c, iid, role, user)
    return save(c)


class SessionIn(BaseModel):
    codes: list[str] = []
    surgery_date: str = ""
    justification: str = ""
    outcome: str = "auto"


@app.post("/api/cases/{cid}/sessions")
def session_add(cid: str, body: SessionIn, request: Request):
    role, user = who(request)
    c = load(cid)
    lifecycle.add_session(c, body.codes, body.surgery_date, body.justification, body.outcome, role, user)
    return save(c)


class DrgIn(BaseModel):
    items: list[dict] = []


@app.post("/api/cases/{cid}/drg")
def drg(cid: str, body: DrgIn, request: Request):
    role, user = who(request)
    c = load(cid)
    lifecycle.set_drg(c, body.items, role, user)
    return save(c)


class GroundsIn(BaseModel):
    grounds: str = ""
    outcome: str = "auto"


@app.post("/api/cases/{cid}/arbitration")
def arbitration(cid: str, body: GroundsIn, request: Request):
    role, user = who(request, "desk")
    c = load(cid)
    lifecycle.file_arbitration(c, body.grounds, role, user)
    return save(c)


@app.post("/api/cases/{cid}/arbitration/decide")
def arbitration_decide(cid: str, body: DecideIn, request: Request):
    """SIMULATED arbitration decision."""
    role, user = who(request, "desk")
    c = load(cid)
    lifecycle.decide_arbitration(c, body.outcome, role, user)
    return save(c)


@app.post("/api/cases/{cid}/close")
def close(cid: str, body: ReasonIn, request: Request):
    role, user = who(request, "desk")
    c = load(cid)
    lifecycle.close_case(c, body.reason, role, user)
    return save(c)


@app.post("/api/cases/{cid}/reimbursement")
def reimbursement(cid: str, request: Request):
    role, user = who(request, "desk")
    c = _private(cid)
    lifecycle.reimbursement_pack(c, role, user)
    return save(c)

# ---------------------------------------------------------------------------
# Hand-offs
# ---------------------------------------------------------------------------

@app.get("/api/cases/{cid}/packet/{kind}.pdf")
def packet(cid: str, kind: str):
    if kind not in ("preauth", "discharge", "claim", "reimbursement"):
        raise HTTPException(404, "Unknown packet")
    c = load(cid)
    pdf = exports.packet_pdf(c, kind)
    db.audit(cid, "desk", "Insurance desk", f"Downloaded {kind} packet (PDF)")
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="ClaimVoice_{cid}_{kind}_SIMULATED.pdf"'})


@app.get("/api/cases/{cid}/fhir/{kind}.json")
def fhir(cid: str, kind: str):
    if kind not in ("preauth", "enhancement", "claim"):
        raise HTTPException(404, "Unknown bundle")
    c = load(cid)
    b = exports.fhir_bundle(c, kind)
    db.audit(cid, "desk", "Insurance desk", f"Exported NHCX FHIR bundle ({kind}, simulated)")
    return Response(json.dumps(b, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="ClaimVoice_{cid}_{kind}_NHCX_SIMULATED.json"'})


@app.get("/api/evals")
def evals():
    if not EVALS.exists():
        raise HTTPException(404, "Eval results not generated yet. Run: python -m app.evals.run")
    return json.loads(EVALS.read_text())


# ---------------------------------------------------------------------------
# Voice AI Agent v3 (Multi-Patient SQLite Workflow + Linked Nurse Ward)
# ---------------------------------------------------------------------------

class VoiceTurnIn(BaseModel):
    audio_b64: str | None = Field(default=None, max_length=25_000_000)
    mime_type: str | None = Field(default="audio/webm", max_length=120)
    text: str | None = Field(default=None, max_length=4000)
    skip_tts: bool = False


class TtsIn(BaseModel):
    text: str = Field(min_length=1, max_length=1200)


class NewPatientIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    age: int | None = Field(default=40, ge=1, le=119)
    sex: str = Field(default="M", max_length=10)
    card_id: str = Field(default="", max_length=60)
    bed: str = Field(default="", max_length=60)


class StageActionIn(BaseModel):
    action: str  # admit | start_discharge | finalize_claim
    bill_amount: int | None = Field(default=None, ge=0, le=10_000_000)
    days: int | None = Field(default=None, ge=1, le=90)
    summary: str | None = Field(default=None, max_length=2000)


@app.get("/api/voice/status")
def voice_status():
    return voice_agent.voice_status()


@app.post("/api/voice/tts")
def voice_tts(body: TtsIn):
    audio_bytes, mime = voice_agent.synthesize_tts_bytes(body.text)
    if not audio_bytes:
        raise HTTPException(503, "TTS unavailable right now")
    return Response(audio_bytes, media_type=mime or "audio/wav")


@app.post("/api/voice/navigate")
def voice_navigate(body: VoiceTurnIn):
    if not body.audio_b64 and not (body.text and body.text.strip()):
        raise HTTPException(400, "Record a voice command or enter text first.")
    try:
        return voice_agent.handle_voice_navigate(audio_b64=body.audio_b64, mime_type=body.mime_type, text=body.text)
    except Exception as e:
        log.exception("Voice navigate failed")
        raise HTTPException(502, f"Voice AI couldn't process that right now ({type(e).__name__}).") from None


@app.get("/api/voice/state")
def voice_state():
    return voice_agent.get_state()


@app.get("/api/voice/patients")
def voice_list_patients():
    return {"patients": voice_agent.list_patients(), "ai_ready": voice_agent.ai_ready()}


@app.post("/api/voice/patients")
def voice_create_patient(body: NewPatientIn):
    return {"case": voice_agent.create_patient(name=body.name, age=body.age, sex=body.sex, card_id=body.card_id, bed=body.bed)}


@app.post("/api/voice/patients/voice-new")
def voice_create_patient_by_voice(body: VoiceTurnIn):
    if not body.audio_b64 and not (body.text and body.text.strip()):
        raise HTTPException(400, "Record a voice note or enter text first.")
    try:
        return voice_agent.handle_voice_new_patient(audio_b64=body.audio_b64, mime_type=body.mime_type, text=body.text, skip_tts=body.skip_tts)
    except Exception as e:
        log.exception("Voice new patient failed")
        raise HTTPException(502, f"Voice AI couldn't process that right now ({type(e).__name__}). Please try speaking again.") from None


@app.get("/api/voice/patients/{cid}")
def voice_get_patient(cid: str):
    c = voice_agent.get_patient(cid)
    if not c:
        raise HTTPException(404, "Patient not found")
    return {"case": c, "ai_ready": voice_agent.ai_ready()}


@app.post("/api/voice/patients/{cid}/voice")
def voice_patient_turn(cid: str, body: VoiceTurnIn):
    if not body.audio_b64 and not (body.text and body.text.strip()):
        raise HTTPException(400, "Record a voice note or enter text first.")
    try:
        return voice_agent.handle_patient_voice(cid, audio_b64=body.audio_b64, mime_type=body.mime_type, text=body.text, skip_tts=body.skip_tts)
    except KeyError:
        raise HTTPException(404, "Patient not found") from None
    except Exception as e:
        log.exception("Voice patient turn failed")
        raise HTTPException(502, f"Voice AI couldn't process that right now ({type(e).__name__}). Please try speaking again.") from None


class ProofUploadIn(BaseModel):
    image_b64: str = Field(min_length=20, max_length=25_000_000)
    mime_type: str | None = Field(default="image/jpeg", max_length=80)
    doc_type: str | None = Field(default=None, max_length=40)
    language: str | None = Field(default=None, max_length=30)
    skip_tts: bool = False


@app.post("/api/voice/patients/{cid}/proof")
def voice_patient_proof(cid: str, body: ProofUploadIn):
    try:
        return voice_agent.handle_patient_proof(
            cid,
            image_b64=body.image_b64,
            mime_type=body.mime_type,
            doc_type_hint=body.doc_type,
            language=body.language,
            skip_tts=body.skip_tts,
        )
    except KeyError:
        raise HTTPException(404, "Patient not found") from None
    except Exception as e:
        log.exception("Voice proof upload failed")
        raise HTTPException(502, f"Couldn't read that report photo right now ({type(e).__name__}). Try a clearer photo.") from None


@app.post("/api/voice/patients/{cid}/stage")
def voice_patient_stage(cid: str, body: StageActionIn):
    try:
        return {"case": voice_agent.update_stage(cid, body.action, bill_amount=body.bill_amount, days=body.days, summary=body.summary)}
    except KeyError:
        raise HTTPException(404, "Patient not found") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@app.get("/api/voice/patients/{cid}/pdf/{kind}")
def voice_patient_pdf(cid: str, kind: str):
    if kind not in ("preauth", "discharge", "claim"):
        raise HTTPException(404, "Unknown PDF kind")
    try:
        pdf = voice_agent.export_patient_pdf(cid, kind)
    except KeyError:
        raise HTTPException(404, "Patient not found") from None
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="ClaimVoice_{cid}_{kind}.pdf"'},
    )


@app.get("/api/voice/patients/{cid}/nhcx/{kind}")
def voice_patient_nhcx(cid: str, kind: str):
    if kind not in ("preauth", "claim"):
        raise HTTPException(404, "Unknown NHCX bundle kind")
    try:
        bundle = voice_agent.export_patient_nhcx(cid, kind)
    except KeyError:
        raise HTTPException(404, "Patient not found") from None
    return Response(
        json.dumps(bundle, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="ClaimVoice_{cid}_{kind}_NHCX.json"'},
    )


@app.get("/api/voice/ward")
def voice_ward():
    return {"ward": voice_agent.get_ward_state(), "ai_ready": voice_agent.ai_ready()}


@app.post("/api/voice/ward/voice")
@app.post("/api/voice/nurse")
def voice_ward_turn(body: VoiceTurnIn):
    if not body.audio_b64 and not (body.text and body.text.strip()):
        raise HTTPException(400, "Record a voice note or enter text first.")
    try:
        return voice_agent.handle_ward_voice(audio_b64=body.audio_b64, mime_type=body.mime_type, text=body.text, skip_tts=body.skip_tts)
    except Exception as e:
        log.exception("Voice ward turn failed")
        raise HTTPException(502, f"Voice AI couldn't process that right now ({type(e).__name__}). Please try speaking again.") from None


@app.post("/api/voice/reset")
def voice_reset():
    return voice_agent.reset_demo()


@app.get("/manifest.json")
def pwa_manifest():
    return FileResponse(STATIC / "manifest.json", media_type="application/manifest+json")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
