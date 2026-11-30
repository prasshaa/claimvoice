"""ClaimVoice API + static web app (port 3000)."""
from __future__ import annotations

import copy
import datetime as dt
import logging
import os
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import guide, llm, parser
from .checks import run_checks
from .data import (DISCHARGE_SAMPLES, FIELD_LABELS, PATIENTS, PAYER_RULES, QUERY_REPLY_SAMPLES, SAMPLE_DICTATIONS,
                   SAMPLE_QUERIES, SUSPECTED_LABELS)

log = logging.getLogger("claimvoice")
app = FastAPI(title="ClaimVoice", version="0.1.0")
STATIC = Path(__file__).parent / "static"
CASES: dict[str, dict] = {}


def _patient(pid: str) -> dict:
    for p in PATIENTS:
        if p["id"] == pid:
            return p
    raise HTTPException(404, "Patient not found")


def _case(pid: str) -> dict:
    return CASES.setdefault(pid, {"status": "Not started", "dictations": [], "draft": None, "audit": []})


IST = dt.timezone(dt.timedelta(hours=5, minutes=30), "IST")


def _now() -> str:
    """Timestamps in Indian Standard Time, whatever the server's clock zone."""
    return dt.datetime.now(IST).strftime("%d %b %Y, %H:%M IST")


class StructureIn(BaseModel):
    text: str
    lang: str = "en-IN"
    item: str | None = None  # dictate only this missing item, merge into the existing draft


class EditIn(BaseModel):
    field: str
    value: str


class ApplyIn(BaseModel):
    original: str
    suggestion: str


class DischargeIn(BaseModel):
    text: str


class GuideIn(BaseModel):
    text: str = ""
    stage: str = "preauth"  # preauth | query | discharge


class QueryIn(BaseModel):
    query: str
    text: str


@app.get("/api/config")
def config():
    return {"llm": llm.enabled(), "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini") if llm.enabled() else None,
            "banner": None if llm.enabled() else "AI key not set, using offline parser",
            "field_labels": FIELD_LABELS, "payers": PAYER_RULES}


@app.get("/api/patients")
def patients():
    out = []
    for p in PATIENTS:
        c = _case(p["id"])
        d = c["draft"] or {}
        out.append({**p, "status": c["status"], "missing": len(d.get("missing", [])) if d else None})
    return out


@app.get("/api/patients/{pid}")
def patient(pid: str):
    p = _patient(pid)
    return {**p, "case": _case(pid), "sample": SAMPLE_DICTATIONS.get(pid, ""),
            "suspected_label": SUSPECTED_LABELS.get(p.get("suspected", ""), ""),
            "sample_query": SAMPLE_QUERIES.get(pid, ""), "query_reply_sample": QUERY_REPLY_SAMPLES.get(pid, ""),
            "discharge_sample": DISCHARGE_SAMPLES.get(pid, "")}


@app.post("/api/patients/{pid}/guide")
def say_these(pid: str, body: GuideIn):
    """Live 'Say these' checklist: what is covered so far in the dictation text."""
    p = _patient(pid)
    if body.stage == "query":
        return guide.query_guide(body.text)
    if body.stage == "discharge":
        return guide.discharge_guide(body.text)
    return guide.preauth_guide(body.text, p["payer"], p.get("suspected"))


@app.post("/api/patients/{pid}/query")
def query_reply(pid: str, body: QueryIn):
    """Stage 2: turn the doctor's spoken reply into a query / enhancement response for the insurer or TPA."""
    p = _patient(pid); c = _case(pid)
    if not body.text.strip():
        raise HTTPException(400, "Dictation is empty")
    r = parser.parse(body.text)
    f = r["fields"]
    pre = (c["draft"] or {}).get("fields", {})
    dx = (pre.get("diagnosis") or {}).get("value") or f["diagnosis"]["value"]
    evidence = []
    for k in ("vitals", "labs"):
        v = f[k]["value"]
        if v:
            evidence += [f"{a}: {b}" for a, b in v.items()]
    enh = {}
    if f["los_days"]["value"]:
        enh["additional_days"] = f["los_days"]["value"]
    if f["estimated_cost"]["value"]:
        enh["revised_estimate"] = f["estimated_cost"]["value"]
    c["query"] = {
        "at": _now(), "query": body.query.strip(), "text": body.text.strip(),
        "to": "PM-JAY reviewer (via scheme portal)" if p["payer"] == "PM-JAY" else f"{p['payer']} / TPA medical team",
        "subject": f"Reply to query: {p['name']}, {p['policy']}" + (" (enhancement request)" if enh else ""),
        "diagnosis": dx, "reply": body.text.strip(), "evidence": evidence, "enhancement": enh or None,
        "flags": r["flags"], "doctor": p["doctor"],
    }
    c["status"] = "Query reply ready"
    c["audit"].append({"at": _now(), "event": "Query / enhancement reply drafted from dictation"})
    return c


def _structure(text: str) -> tuple[dict, list, str, str | None]:
    if llm.enabled():
        try:
            r = llm.structure(text)
            return r["fields"], r["flags"], "llm", None
        except Exception as e:  # network, quota, schema: never break the demo
            log.warning("LLM failed, falling back: %s", e)
            r = parser.parse(text)
            return r["fields"], r["flags"], "offline", f"AI call failed ({type(e).__name__}), used offline parser"
    r = parser.parse(text)
    return r["fields"], r["flags"], "offline", None


@app.post("/api/patients/{pid}/structure")
def structure(pid: str, body: StructureIn):
    p = _patient(pid)
    if not body.text.strip():
        raise HTTPException(400, "Dictation is empty")
    c = _case(pid)
    fields, flags, engine, warning = _structure(body.text)
    if body.item and c["draft"]:
        prev = c["draft"]
        # keep only the dictated item's field(s) from the fragment
        top = body.item.split(".")[0]
        patch = {k: v for k, v in fields.items() if k == top or (top == "labs" and k == "labs") or (top == "vitals" and k == "vitals")}
        if top in ("justification", "history") and not patch.get(top, {}).get("value"):
            patch[top] = {"value": body.text.strip(), "confidence": "high", "source": "item dictation"}
        if top == "procedure" and not patch.get(top, {}).get("value"):
            patch[top] = {"value": body.text.strip(), "confidence": "medium", "source": "item dictation"}
        merged = parser.merge(prev["fields"], patch)
        if top == "diagnosis" and fields.get("icd10", {}).get("value"):
            merged["icd10"] = fields["icd10"]
        full_text = prev["text"] + f"\n[{FIELD_LABELS.get(body.item, body.item)}] " + body.text.strip()
        keep_suggestions = [f for f in prev["flags"] if f["type"] == "suggestion"] + [f for f in flags if f["type"] == "suggestion"]
        res = run_checks(merged, p["payer"], full_text, keep_suggestions)
    else:
        full_text = body.text.strip()
        res = run_checks(copy.deepcopy(fields), p["payer"], full_text, flags)
    c["dictations"].append({"at": _now(), "lang": body.lang, "item": body.item, "text": body.text.strip()})
    c["draft"] = {**res, "text": full_text, "engine": engine, "warning": warning, "updated": _now()}
    c["status"] = "Ready for desk" if res["ready"] else "Needs info"
    c["audit"].append({"at": _now(), "event": f"Structured ({engine})" + (f" item: {body.item}" if body.item else "")})
    return c


@app.post("/api/patients/{pid}/edit")
def edit(pid: str, body: EditIn):
    p = _patient(pid); c = _case(pid)
    if not c["draft"]:
        raise HTTPException(400, "Nothing to edit")
    f = c["draft"]["fields"]
    val: object = body.value
    if body.field in ("los_days", "estimated_cost"):
        digits = re.sub(r"[^\d]", "", body.value)
        val = int(digits) if digits else None
    f[body.field] = {"value": val, "confidence": "high", "source": "edited by desk"}
    suggestions = [x for x in c["draft"]["flags"] if x["type"] == "suggestion"]
    res = run_checks(f, p["payer"], c["draft"]["text"], suggestions)
    c["draft"].update(res)
    c["status"] = "Ready for desk" if res["ready"] else "Needs info"
    c["audit"].append({"at": _now(), "event": f"Desk edited {body.field}"})
    return c


@app.post("/api/patients/{pid}/apply-suggestion")
def apply_suggestion(pid: str, body: ApplyIn):
    p = _patient(pid); c = _case(pid)
    if not c["draft"]:
        raise HTTPException(400, "No draft")
    d = c["draft"]
    d["text"] = re.sub(re.escape(body.original), body.suggestion, d["text"], flags=re.I)
    meds = d["fields"].get("medications", {}).get("value") or []
    if body.suggestion not in meds:
        meds.append(body.suggestion)
    d["fields"]["medications"] = {"value": meds, "confidence": "high", "source": "confirmed by doctor"}
    for k in ("history", "justification"):
        v = d["fields"].get(k, {}).get("value")
        if isinstance(v, str):
            d["fields"][k]["value"] = re.sub(re.escape(body.original), body.suggestion, v, flags=re.I)
    rest = [x for x in d["flags"] if x["type"] == "suggestion" and x["original"] != body.original]
    d.update(run_checks(d["fields"], p["payer"], d["text"], rest))
    c["audit"].append({"at": _now(), "event": f"Confirmed '{body.original}' -> {body.suggestion}"})
    return c


@app.post("/api/patients/{pid}/approve")
def approve(pid: str):
    _patient(pid); c = _case(pid)
    d = c["draft"]
    if not d:
        raise HTTPException(400, "No draft")
    if not d["ready"]:
        raise HTTPException(409, "Resolve missing items and red flags before approval")
    c["status"] = "Pre-auth sent"
    c["approved_at"] = _now()
    c["audit"].append({"at": _now(), "event": "Desk approved and marked pre-auth as sent"})
    return c


@app.post("/api/patients/{pid}/discharge")
def discharge(pid: str, body: DischargeIn):
    p = _patient(pid); c = _case(pid)
    r = parser.parse(body.text)
    f = r["fields"]
    low = body.text
    m = re.search(r"follow[- ]?up[^.]*", low, re.I)
    cond = re.search(r"(improved|stable|recovered|better|afebrile)[^.]*", low, re.I)
    meds_sentence = re.search(r"discharge(?:d)? on ([^.]*)", body.text, re.I)
    pre = (c["draft"] or {}).get("fields", {})
    c["discharge"] = {
        "at": _now(),
        "diagnosis": (pre.get("diagnosis") or {}).get("value") or f["diagnosis"]["value"],
        "icd10": (pre.get("icd10") or {}).get("value") or f["icd10"]["value"],
        "treatment": f["procedure"]["value"] or (pre.get("procedure") or {}).get("value"),
        "condition": cond.group(0).strip().capitalize() if cond else None,
        "discharge_meds": meds_sentence.group(1).strip() if meds_sentence else (", ".join(f["medications"]["value"]) if f["medications"]["value"] else None),
        "follow_up": m.group(0).strip().capitalize() if m else None,
        "labs_at_discharge": f["labs"]["value"],
        "flags": r["flags"],
        "text": body.text.strip(),
    }
    c["status"] = "Discharge summary ready"
    c["audit"].append({"at": _now(), "event": "Discharge summary drafted from dictation"})
    return c


@app.post("/api/reset")
def reset():
    CASES.clear()
    return {"ok": True}


@app.get("/healthz")
def healthz():
    return {"ok": True}


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
