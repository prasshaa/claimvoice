"""ClaimVoice v3 — Full Multi-Patient PM-JAY Workflow + Voice-First AI Agent.

Backed by the real SQLite cases database (app/db.py + app/seed.py) and real deterministic
PM-JAY rules (app/engine.py, app/packages.py, app/checks.py, app/exports.py).

Pipeline for every voice turn:
  A. Audio understanding (gemini-3.1-flash-lite): transcribes verbatim, detects language/style
     (english | hindi | hinglish | telugu | tenglish), classifies intent, extracts structured facts.
  B. Deterministic PM-JAY / ward rules: matches package, computes payer checklist, updates SQLite
     patient record across Pre-Auth -> Admitted -> Discharge & Final Claim, or updates linked ward beds.
  C. Language-matched reply (gemini-3.1-flash-lite): short, natural spoken reply in the exact
     language and style the speaker used.
  D. Spoken audio (gemini-3.8-flash-lite-tts with free-tier fallback): playable WAV audio.

Zero-cost setup: uses .secrets/gemini_free.key (or GEMINI_API_KEY). The key is never logged or printed.
"""
from __future__ import annotations

import base64
import copy
import json
import os
import re
import struct
import threading
import time
import uuid
from pathlib import Path

import httpx

from . import checks, db, engine, exports, nursing, seed
from . import packages as P

GEMINI_API = "https://generativelanguage.googleapis.com/v1beta/models"
VOICE_MODEL = os.getenv("CV_VOICE_MODEL", "gemini-3.1-flash-lite")
VOICE_FALLBACK_MODEL = os.getenv("CV_VOICE_FALLBACK_MODEL", "gemini-3.5-flash-lite")
TTS_MODEL = os.getenv("CV_TTS_MODEL", "gemini-3.8-flash-tts")
TTS_FALLBACK_MODEL = os.getenv("CV_TTS_FALLBACK_MODEL", "gemini-3.1-flash-tts-preview")
TTS_VOICE = os.getenv("CV_TTS_VOICE", "Kore")

_LOCK = threading.Lock()
_ROOT = Path(__file__).resolve().parent.parent

VALID_LANGS = ("english", "hindi", "hinglish", "telugu", "tenglish")
LANG_LABELS = {
    "english": "English",
    "hindi": "Hindi",
    "hinglish": "Hinglish",
    "telugu": "Telugu",
    "tenglish": "Tenglish",
}


# ---------------------------------------------------------------------------
# Key, MIME, language refinement & Gemini REST helpers (key is never logged)
# ---------------------------------------------------------------------------

def _refine_language(detected: str, transcript: str) -> str:
    """Ensure pure Devanagari speech is 'hindi' and pure Telugu script is 'telugu'."""
    lang = (detected or "english").lower().strip()
    if lang not in VALID_LANGS:
        lang = "english"
    if not transcript:
        return lang
    dev = len(re.findall(r"[\u0900-\u097F]", transcript))
    tel = len(re.findall(r"[\u0C00-\u0C7F]", transcript))
    lat = len(re.findall(r"[A-Za-z]", transcript))
    if dev >= 10 and lat <= 6:
        return "hindi"
    if tel >= 6 and lat <= 6:
        return "telugu"
    return lang


def _gemini_key() -> str:
    if os.getenv("CV_AI_OFF", "").strip().lower() in ("1", "true", "yes"):
        return ""
    for candidate in (
        os.getenv("CV_GEMINI_KEY_FILE", "").strip(),
        str(_ROOT / ".secrets" / "gemini_free.key"),
        str(_ROOT / ".secrets" / "gemini.key"),
    ):
        if candidate and Path(candidate).is_file():
            val = Path(candidate).read_text(encoding="utf-8").strip()
            if val:
                return val
    return os.getenv("GEMINI_API_KEY", "").strip()


def ai_ready() -> bool:
    return bool(_gemini_key())


def voice_status() -> dict:
    ready = ai_ready()
    return {
        "voice_ai_ready": ready,
        "ai_ready": ready,
        "voice_model": VOICE_MODEL,
        "tts_model": TTS_MODEL,
    }


def _clean_spoken_text(text: str) -> str:
    """Strip markdown, bullets, and raw field keys so TTS and UI sound warm and natural."""
    if not text:
        return ""
    s = str(text).strip()
    s = re.sub(r"[*_\x60#]+", "", s)
    s = re.sub(r"(?m)^\s*[-•\d]+[.)]\s*", "", s)
    replacements = {
        "labs.wbc": "WBC count",
        "labs.usg": "USG scan",
        "labs.blood_sugar": "blood sugar",
        "labs.platelets": "platelet count",
        "labs.troponin": "troponin",
        "labs.ecg": "ECG",
        "labs.echo": "2D echo",
        "labs.cag": "angiography",
        "labs.ns1": "dengue NS1",
        "labs.xray": "chest X-ray",
        "labs.abg": "ABG",
        "vitals.bp": "BP",
        "vitals.pulse": "pulse",
        "vitals.spo2": "SpO2",
        "vitals.temp": "temperature",
        "room_type": "ward type",
        "los_days": "length of stay",
    }
    for k, v in replacements.items():
        s = re.sub(re.escape(k), v, s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def normalize_mime(mime: str | None) -> str:
    """Strip codec parameters (e.g. 'audio/webm;codecs=opus' -> 'audio/webm') for Gemini compatibility."""
    raw = (mime or "audio/webm").split(";")[0].strip().lower()
    aliases = {
        "audio/x-m4a": "audio/mp4",
        "audio/m4a": "audio/mp4",
        "video/mp4": "audio/mp4",
        "video/webm": "audio/webm",
        "audio/x-wav": "audio/wav",
        "audio/wave": "audio/wav",
    }
    cleaned = aliases.get(raw, raw)
    if cleaned not in ("audio/webm", "audio/mp4", "audio/wav", "audio/ogg", "audio/mpeg", "audio/aac", "audio/flac"):
        return "audio/webm"
    return cleaned


def _pcm_to_wav(pcm: bytes, rate: int = 24000, ch: int = 1, bits: int = 16) -> bytes:
    byte_rate = rate * ch * bits // 8
    block_align = ch * bits // 8
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF", 36 + len(pcm), b"WAVE",
        b"fmt ", 16, 1, ch, rate, byte_rate, block_align, bits,
        b"data", len(pcm),
    )
    return header + pcm


def _post_gemini(url: str, key: str, body: dict, timeout: float) -> dict:
    urls = [url]
    if f"/{VOICE_MODEL}:" in url and VOICE_FALLBACK_MODEL and VOICE_FALLBACK_MODEL != VOICE_MODEL:
        urls.append(url.replace(f"/{VOICE_MODEL}:", f"/{VOICE_FALLBACK_MODEL}:"))
    last_err: Exception | None = None
    for idx, target_url in enumerate(urls):
        try:
            with httpx.Client(timeout=min(timeout, 16.0) if idx == 0 else timeout) as cli:
                r = cli.post(target_url, params={"key": key}, json=body)
                if r.status_code in (404, 429, 500, 502, 503, 504) and idx + 1 < len(urls):
                    continue
                if r.status_code >= 400:
                    raise RuntimeError(f"Gemini HTTP {r.status_code}")
                return r.json()
        except httpx.TimeoutException as e:
            last_err = e
            if idx + 1 < len(urls):
                continue
            raise
    raise last_err or RuntimeError("Gemini request failed")


def _gemini_json(parts: list[dict], *, system: str, timeout: float = 35.0) -> dict:
    key = _gemini_key()
    if not key:
        raise RuntimeError("Gemini key not configured")
    url = f"{GEMINI_API}/{VOICE_MODEL}:generateContent"
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
    }
    data = _post_gemini(url, key, body, timeout)
    text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    fence = chr(96) * 3
    if text.startswith(fence):
        text = re.sub(r"^" + fence + r"(?:json)?\s*|\s*" + fence + r"$", "", text, flags=re.S)
    return json.loads(text)


def _gemini_text(prompt: str, *, system: str, timeout: float = 30.0) -> str:
    key = _gemini_key()
    if not key:
        raise RuntimeError("Gemini key not configured")
    url = f"{GEMINI_API}/{VOICE_MODEL}:generateContent"
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 240},
    }
    data = _post_gemini(url, key, body, timeout)
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()


def synthesize_tts_bytes(text: str, *, timeout: float = 20.0, compress: bool = True) -> tuple[bytes | None, str | None]:
    """Return raw (audio_bytes, mime_type). Compresses WAV -> OGG/Opus via ffmpeg when available (~15x smaller)."""
    b64, mime = synthesize_tts(text, timeout=timeout)
    if not b64:
        return None, None
    raw = base64.b64decode(b64)
    if compress and mime == "audio/wav":
        import shutil, subprocess
        if shutil.which("ffmpeg"):
            try:
                proc = subprocess.run(
                    ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "wav", "-i", "pipe:0",
                     "-c:a", "libopus", "-b:a", "32k", "-f", "ogg", "pipe:1"],
                    input=raw, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5,
                )
                if proc.returncode == 0 and len(proc.stdout) > 200:
                    return proc.stdout, "audio/ogg"
            except Exception:
                pass
    return raw, mime or "audio/wav"


def synthesize_tts(text: str, *, timeout: float = 20.0) -> tuple[str | None, str | None]:
    """Return (audio_b64, audio_mime) using gemini-3.8-flash-lite-tts (with free-tier fallback)."""
    key = _gemini_key()
    if not key or not text.strip():
        return None, None
    body = {
        "contents": [{"parts": [{"text": text.strip()}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": TTS_VOICE}}},
        },
    }
    models_to_try = list(dict.fromkeys([TTS_MODEL, TTS_FALLBACK_MODEL, "gemini-3.8-flash-lite-tts"]))
    for model in models_to_try:
        url = f"{GEMINI_API}/{model}:generateContent"
        try:
            with httpx.Client(timeout=timeout) as cli:
                r = cli.post(url, params={"key": key}, json=body)
                if r.status_code >= 400:
                    continue
                data = r.json()
            parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
            part = next((p["inlineData"] for p in parts if isinstance(p, dict) and p.get("inlineData")), None)
            if not part or not part.get("data"):
                continue
            mime = (part.get("mimeType") or "audio/wav").lower()
            raw = base64.b64decode(part["data"])
            if "pcm" in mime or "l16" in mime:
                rate_m = re.search(r"rate=(\d+)", mime)
                rate = int(rate_m.group(1)) if rate_m else 24000
                raw = _pcm_to_wav(raw, rate=rate)
                mime = "audio/wav"
            elif "wav" in mime:
                mime = "audio/wav"
            return base64.b64encode(raw).decode("ascii"), mime
        except Exception:
            continue
    return None, None


# ---------------------------------------------------------------------------
# Deterministic Alerts & Case Normalization over SQLite (app/db.py)
# ---------------------------------------------------------------------------

def _parse_temp_f(raw) -> float | None:
    if raw is None or raw == "":
        return None
    s = str(raw).strip()
    m = re.search(r"(\d+(?:\.\d+)?)", s)
    if not m:
        return None
    val = float(m.group(1))
    if "c" in s.lower() or val < 45:
        return round(val * 9.0 / 5.0 + 32.0, 1)
    return round(val, 1)


def compute_vitals_alerts(vitals: dict) -> list[dict]:
    v = vitals or {}
    alerts = []
    temp = _parse_temp_f(v.get("temp_f") if v.get("temp_f") is not None else v.get("temp"))
    if temp is not None and temp >= 100.4:
        alerts.append({"kind": "fever", "label": f"Fever {temp}°F", "severity": "high"})
    spo2 = v.get("spo2")
    if spo2 is not None and int(spo2) < 94:
        alerts.append({"kind": "low_spo2", "label": f"Low SpO2 {int(spo2)}%", "severity": "high"})
    pulse = v.get("pulse")
    if pulse is not None and int(pulse) > 110:
        alerts.append({"kind": "high_pulse", "label": f"High pulse {int(pulse)}", "severity": "warn"})
    bp = str(v.get("bp") or "")
    m = re.match(r"(\d+)\s*/\s*(\d+)", bp)
    if m:
        sys_bp, dia_bp = int(m.group(1)), int(m.group(2))
        if sys_bp < 90:
            alerts.append({"kind": "low_bp", "label": f"Low BP {bp}", "severity": "high"})
        elif sys_bp >= 160 or dia_bp >= 100:
            alerts.append({"kind": "high_bp", "label": f"High BP {bp}", "severity": "warn"})
    return alerts


def _extract_case_vitals(case: dict) -> dict:
    """Return unified vitals dict {bp, pulse, temp_f, spo2, note, updated_at} from SQLite case."""
    vv = case.get("voice_vitals")
    if isinstance(vv, dict) and any(vv.get(k) is not None for k in ("bp", "pulse", "temp_f", "spo2")):
        return {
            "bp": vv.get("bp") or "120/80",
            "pulse": vv.get("pulse"),
            "temp_f": vv.get("temp_f"),
            "spo2": vv.get("spo2"),
            "note": vv.get("note") or "",
            "updated_at": vv.get("updated_at"),
        }
    # Check existing nursing vitals or preauth fields
    last_n = nursing.last(case, "vitals") or {}
    nv = last_n.get("values") or {}
    pf = ((case.get("preauth") or {}).get("fields") or {}).get("vitals") or {}
    pv = pf.get("value") if isinstance(pf.get("value"), dict) else {}

    bp = None
    if nv.get("sys") and nv.get("dia"):
        bp = f"{nv['sys']}/{nv['dia']}"
    elif pv.get("bp"):
        bp = str(pv["bp"])

    pulse = nv.get("pulse") if nv.get("pulse") is not None else pv.get("pulse")
    spo2 = nv.get("spo2") if nv.get("spo2") is not None else pv.get("spo2")
    temp_f = _parse_temp_f(nv.get("temp_f") if nv.get("temp_f") is not None else pv.get("temp"))
    return {
        "bp": bp or "120/80",
        "pulse": int(pulse) if pulse is not None else 84,
        "temp_f": temp_f if temp_f is not None else 98.6,
        "spo2": int(spo2) if spo2 is not None else 98,
        "note": last_n.get("note") or "",
        "updated_at": last_n.get("at"),
    }


def _recompute_case_rules(case: dict) -> dict:
    """Run deterministic PM-JAY package + checklist rules on a SQLite case (mutates case in place)."""
    pr = case.setdefault("preauth", {"fields": {}, "text": "", "missing": [], "flags": [], "updated": db.iso()})
    fields = pr.setdefault("fields", {})

    # Match package if not locked or if diagnosis/procedure changed during pre-auth stage
    text_parts = []
    for k in ("diagnosis", "procedure", "history"):
        v = (fields.get(k) or {}).get("value")
        if v:
            text_parts.append(str(v))
    labs = (fields.get("labs") or {}).get("value") or {}
    if isinstance(labs, dict):
        for lk, lv in labs.items():
            if lv:
                text_parts.append(f"{lk} {lv}")
    combined_text = " ".join(text_parts)

    pkg = case.get("package")
    if combined_text.strip() and (not pkg or case.get("stage") in ("registered", "eligible", "preauth_query")):
        sugg = engine.suggest(fields, combined_text, (case.get("patient") or {}).get("sex"))
        if sugg:
            top = sugg[0]
            p = P.get(top["code"])
            if p:
                room = str((fields.get("room_type") or {}).get("value") or "ward").lower()
                bed_key = "icu_vent" if "vent" in room else "icu" if "icu" in room else "hdu" if "hdu" in room else "ward"
                days_val = (fields.get("los_days") or {}).get("value")
                days = int(days_val) if isinstance(days_val, (int, float)) and days_val >= 1 else 2
                amt = P.amount_for(p["code"], bed_key, days)
                pkg = {
                    "code": p["code"],
                    "name": p["name"],
                    "specialty": p["specialty"],
                    "amount": amt["total"],
                    "basis": amt["basis"],
                    "bed": bed_key if p.get("per_day") else None,
                    "days": amt["days"],
                }
                case["package"] = pkg

    pkg_def = P.get((pkg or {}).get("code"))
    pkg_say = pkg_def.get("say") if pkg_def else None
    checklist = checks.say_items(fields, pkg_say)
    missing = [i for i in checklist if not i["done"]]
    flags = checks.value_flags(fields)
    pr["missing"] = missing
    pr["flags"] = flags
    pr["updated"] = db.iso()
    return {"checklist": checklist, "missing": missing, "flags": flags}


def _stage_meta(case: dict, checklist: list[dict], missing: list[dict]) -> dict:
    st = case.get("stage") or "eligible"
    fields = (case.get("preauth") or {}).get("fields") or {}
    if st in ("claim_submitted", "claim_approved", "paid"):
        return {"step": 3, "badge": "Claim finalized", "tone": "finalized", "voice_status": "claim_finalized"}
    if st in ("deducted", "claim_query", "claim_rejected", "review_submitted"):
        return {"step": 3, "badge": "Claim review", "tone": "missing_items", "voice_status": "claim_review"}
    if st == "discharged":
        return {"step": 3, "badge": "Discharge ready", "tone": "awaiting_confirmation", "voice_status": "discharge_ready"}
    if st == "in_treatment":
        return {"step": 2, "badge": "Admitted", "tone": "admitted", "voice_status": "admitted"}
    if st in ("preauth_ready", "preauth_submitted"):
        return {"step": 1, "badge": "Pre-auth ready", "tone": "finalized", "voice_status": "preauth_ready"}
    # Still in Pre-Auth drafting (registered / eligible / preauth_query)
    if not fields:
        return {"step": 1, "badge": "New", "tone": "idle", "voice_status": "idle"}
    if missing:
        n = len(missing)
        return {"step": 1, "badge": f"Missing {n} item" if n == 1 else f"Missing {n} items", "tone": "missing_items", "voice_status": "missing_items"}
    return {"step": 1, "badge": "Awaiting confirmation", "tone": "awaiting_confirmation", "voice_status": "awaiting_confirmation"}


def _proof_slots(case: dict, step: int) -> list[dict]:
    proofs = case.get("voice_proofs") or []
    docs = case.get("documents") or {}
    by_type: dict[str, dict] = {}
    for pf in proofs:
        dt = str(pf.get("doc_type") or "other").lower()
        by_type[dt] = pf

    slots = [
        {"key": "id_card", "label": "PM-JAY Card", "done": bool(by_type.get("id_card") or (docs.get("id_card") or {}).get("status") == "uploaded"),
         "title": (by_type.get("id_card") or {}).get("title") or ("Verified card" if docs.get("id_card") else None)},
        {"key": "lab", "label": "Lab Report", "done": "lab" in by_type, "title": (by_type.get("lab") or {}).get("title")},
        {"key": "scan", "label": "Scan Report", "done": "scan" in by_type, "title": (by_type.get("scan") or {}).get("title")},
    ]
    if step >= 3:
        slots.append({"key": "bill", "label": "Itemized Bill", "done": "bill" in by_type, "title": (by_type.get("bill") or {}).get("title")})
    return slots


def _build_tms_fields(pt: dict, card: dict, fields: dict, pkg: dict | None, dis: dict, cl: dict) -> list[dict]:
    def fv(k: str) -> str:
        v = (fields.get(k) or {}).get("value")
        return str(v).strip() if v not in (None, "", [], {}) else ""

    vitals_obj = (fields.get("vitals") or {}).get("value") or {}
    vitals_str = " · ".join(
        x for x in [
            f"BP {vitals_obj['bp']}" if isinstance(vitals_obj, dict) and vitals_obj.get("bp") else "",
            f"Pulse {vitals_obj['pulse']}" if isinstance(vitals_obj, dict) and vitals_obj.get("pulse") is not None else "",
            f"SpO2 {vitals_obj['spo2']}%" if isinstance(vitals_obj, dict) and vitals_obj.get("spo2") is not None else "",
            f"Temp {vitals_obj['temp']}" if isinstance(vitals_obj, dict) and vitals_obj.get("temp") else "",
        ] if x
    )
    labs_obj = (fields.get("labs") or {}).get("value") or {}
    labs_str = " · ".join(
        f"{lk.upper().replace('_', ' ')}: {lv}"
        for lk, lv in (labs_obj.items() if isinstance(labs_obj, dict) else [])
        if lv
    )
    pkg_amt = int((pkg or {}).get("amount") or 0)
    bill_amt = int(cl.get("bill_amount") or cl.get("claimed") or pkg_amt)
    los = fv("los_days")
    stay_bill = " · ".join(x for x in [f"{los} days" if los else "", f"₹{bill_amt:,}" if bill_amt else ""] if x)

    return [
        {"label": "PM-JAY ID", "value": card.get("card_id") or pt.get("policy") or "—"},
        {"label": "Patient", "value": f"{pt.get('name') or '—'} · {pt.get('age') or ''}{pt.get('sex') or ''}".strip(" ·")},
        {"label": "Diagnosis", "value": fv("diagnosis") or "—"},
        {"label": "Package", "value": f"{pkg['code']} · {pkg.get('name', '')}" if pkg and pkg.get("code") else "—"},
        {"label": "Package Rate", "value": f"₹{pkg_amt:,}" if pkg_amt else "—"},
        {"label": "Planned Treatment", "value": fv("procedure") or "—"},
        {"label": "Vitals", "value": vitals_str or "—"},
        {"label": "Labs & Scans", "value": labs_str or "—"},
        {"label": "Stay / Final Bill", "value": stay_bill or "—"},
    ]


def serialize_case(case: dict) -> dict:
    """Serialize a real SQLite case dict into the clean Voice-First Case Workspace payload."""
    pt = case.get("patient") or {}
    card = (case.get("eligibility") or {}).get("card") or {}
    pr = case.get("preauth") or {}
    fields = pr.get("fields") or {}
    pkg = case.get("package")
    pkg_def = P.get((pkg or {}).get("code"))
    checklist = checks.say_items(fields, pkg_def.get("say") if pkg_def else None) if (fields or pkg_def) else []
    missing = [i for i in checklist if not i["done"]]
    flags = checks.value_flags(fields) if fields else []
    sm = _stage_meta(case, checklist, missing)

    vitals = _extract_case_vitals(case)
    alerts = compute_vitals_alerts(vitals)

    dis = case.get("discharge") or {}
    cl = case.get("claim") or {}
    pkg_amount = int((pkg or {}).get("amount") or 0)
    bill_amount = int(cl.get("bill_amount") or cl.get("claimed") or pkg_amount)

    signed = bool((case.get("signoffs") or {}).get("preauth") or (case.get("signoffs") or {}).get("discharge"))
    stage = case.get("stage", "eligible")
    core_count = sum(1 for k in ("diagnosis", "history", "vitals", "procedure") if (fields.get(k) or {}).get("value"))
    if stage in ("preauth_submitted", "preauth_approved", "in_treatment", "discharged", "claim_submitted", "claim_approved", "paid", "deducted", "claim_query") or signed:
        guided_step = 4
    elif (not pkg) or (core_count < 2):
        guided_step = 1
    elif missing or flags:
        guided_step = 2
    else:
        guided_step = 3

    if stage in ("claim_submitted", "claim_approved", "paid"):
        action_pill = {"label": "Claim ready", "tone": "green"}
    elif stage == "discharged":
        action_pill = {"label": "Discharge ready", "tone": "teal"}
    elif stage == "in_treatment":
        action_pill = {"label": "Admitted", "tone": "teal"}
    elif guided_step == 4:
        action_pill = {"label": "Ready for TMS", "tone": "green"}
    elif guided_step == 3:
        action_pill = {"label": "Ready to confirm", "tone": "teal"}
    elif guided_step == 2:
        n_miss = len(missing)
        first_lbl = (missing[0]["label"].lower() if missing else "item")
        if n_miss == 1 and any(w in first_lbl for w in ("wbc", "cbc", "lab", "platelet", "sugar", "troponin", "ns1", "abg", "electrolyte")):
            pill_lbl = "Missing 1 lab"
        elif n_miss == 1 and any(w in first_lbl for w in ("usg", "scan", "ecg", "echo", "x-ray", "xray", "cag")):
            pill_lbl = "Missing 1 scan"
        elif n_miss == 1:
            pill_lbl = "Missing 1 item"
        else:
            pill_lbl = f"Missing {n_miss} items"
        action_pill = {"label": pill_lbl, "tone": "amber"}
    else:
        action_pill = {"label": "Needs doctor note", "tone": "amber"}

    return {
        "id": case["id"],
        "payer": case.get("payer", "PM-JAY"),
        "stage": stage,
        "stage_step": sm["step"],
        "stage_badge": sm["badge"],
        "stage_tone": sm["tone"],
        "guided_step": guided_step,
        "action_pill": action_pill,
        "needs_action": guided_step < 4 or stage in ("discharged", "claim_query"),
        "voice_status": sm["voice_status"],
        "patient": {
            "name": pt.get("name") or "Unnamed Patient",
            "age": pt.get("age"),
            "sex": pt.get("sex") or "",
            "bed": pt.get("bed") or "",
            "card_id": card.get("card_id") or pt.get("policy") or "",
            "doctor": pt.get("doctor") or "Dr. Ananya Rao",
        },
        "fields": fields,
        "package": (
            {
                "code": pkg["code"],
                "name": pkg.get("name") or (pkg_def or {}).get("name", ""),
                "specialty": pkg.get("specialty") or (pkg_def or {}).get("specialty", ""),
                "amount": pkg_amount,
                "basis": pkg.get("basis") or f"Fixed package rate ₹{pkg_amount:,}",
                "per_day": bool((pkg_def or {}).get("per_day")),
                "days": pkg.get("days"),
            }
            if pkg and pkg.get("code")
            else None
        ),
        "checklist": checklist,
        "checklist_done": sum(1 for i in checklist if i["done"]),
        "checklist_total": len(checklist),
        "missing": missing,
        "flags": flags,
        "vitals": vitals,
        "alerts": alerts,
        "discharge": {
            "summary": dis.get("summary") or {},
            "text": dis.get("text") or "",
            "drg": dis.get("drg") or [],
            "at": dis.get("at") or (case.get("times") or {}).get("discharged"),
            "bill_amount": bill_amount,
            "bill_no": cl.get("bill_no") or f"BILL-{case['id'].upper()}",
        },
        "exports": {
            "preauth_pdf": f"/api/voice/patients/{case['id']}/pdf/preauth",
            "discharge_pdf": f"/api/voice/patients/{case['id']}/pdf/discharge",
            "claim_pdf": f"/api/voice/patients/{case['id']}/pdf/claim",
            "nhcx_preauth": f"/api/voice/patients/{case['id']}/nhcx/preauth",
            "nhcx_claim": f"/api/voice/patients/{case['id']}/nhcx/claim",
            "preauth_ready": bool(fields or pkg),
            "discharge_ready": case.get("stage") in ("discharged", "claim_submitted", "claim_approved", "paid", "deducted", "claim_query"),
            "claim_ready": case.get("stage") in ("discharged", "claim_submitted", "claim_approved", "paid", "deducted", "claim_query"),
        },
        "proofs": [
            {k: pf.get(k) for k in ("id", "doc_type", "title", "summary", "at")}
            for pf in (case.get("voice_proofs") or [])
        ],
        "proof_slots": _proof_slots(case, sm["step"]),
        "signoff": {
            "doctor": pt.get("doctor") or "Dr. Ananya Rao",
            "reg_no": pt.get("doctor_reg") or "TSMC/2011/04471 (demo)",
            "signed": bool((case.get("signoffs") or {}).get("preauth") or (case.get("signoffs") or {}).get("discharge")),
            "label": "Signed by voice" if ((case.get("signoffs") or {}).get("preauth") or (case.get("signoffs") or {}).get("discharge")) else "Pending voice OK",
        },
        "tms_fields": _build_tms_fields(pt, card, fields, pkg, dis, cl),
        "payer_queries": (case.get("payer_queries") or [])[-6:],
        "messages": case.get("voice_messages") or [],
        "updated_at": pr.get("updated") or (case.get("times") or {}).get("registered"),
    }


def list_patients() -> list[dict]:
    seed.ensure()
    cases = [c for c in db.all_cases() if c.get("payer") == "PM-JAY"]
    order_weight = {
        "registered": 0, "eligible": 1, "preauth_query": 2, "preauth_ready": 3,
        "preauth_submitted": 4, "in_treatment": 5, "discharged": 6,
        "claim_submitted": 7, "claim_approved": 8, "deducted": 9, "paid": 10,
    }
    # Show newest custom voice patients first, then active pre-auth / admitted / discharged
    cases.sort(key=lambda c: (0 if str(c["id"]).startswith("v") else 1, order_weight.get(c.get("stage", ""), 99), c["id"]))
    return [serialize_case(c) for c in cases]


def get_patient(cid: str) -> dict | None:
    seed.ensure()
    c = db.get(cid)
    return serialize_case(c) if c else None


def create_patient(*, name: str, age: int | None = None, sex: str = "M", card_id: str = "", bed: str = "") -> dict:
    seed.ensure()
    now_iso = db.iso()
    cid = "v" + uuid.uuid4().hex[:6]
    clean_name = (name or "").strip() or "New PM-JAY Patient"
    clean_sex = "F" if str(sex or "").strip().upper().startswith("F") else "M"
    clean_age = int(age) if age and 0 < int(age) < 120 else 40
    clean_card = (card_id or "").strip() or f"PMJAY-AP-2026-{uuid.uuid4().hex[:4].upper()}"
    clean_bed = (bed or "").strip() or "Ward A / New"

    case = {
        "id": cid,
        "payer": "PM-JAY",
        "stage": "eligible",
        "patient": {
            "name": clean_name,
            "age": clean_age,
            "sex": clean_sex,
            "bed": clean_bed,
            **seed.DOCTORS["rao"],
            "doctor_key": "rao",
            "policy": clean_card,
        },
        "card_hint": clean_card,
        "eligibility": {
            "status": "verified",
            "card": {
                "card_id": clean_card,
                "name": clean_name,
                "age": clean_age,
                "sex": clean_sex,
                "scheme": "Ayushman Bharat PM-JAY",
                "wallet": 500000,
            },
            "method": "aadhaar_bio",
            "method_label": "Aadhaar biometric · simulated",
            "at": now_iso,
        },
        "times": {"registered": now_iso, "eligible": now_iso},
        "admitted_at": now_iso,
        "admission_type": "Emergency",
        "dictations": [],
        "documents": {},
        "queries": [],
        "notes": [],
        "enhancements": [],
        "tms": [],
        "history": [],
        "signoffs": {},
        "voice_messages": [],
    }
    db.put(case)
    db.audit(cid, "doctor", "Voice AI", "New patient registered", f"{clean_name} ({clean_age}{clean_sex}) · {clean_card}")
    return serialize_case(case)


def reset_demo() -> dict:
    with _LOCK:
        seed.reset()
        db.meta_del("voice_ward_messages")
        db.meta_del("voice_ward_highlighted")
    return {"patients": list_patients(), "ward": get_ward_state(), "ai_ready": ai_ready()}


# ---------------------------------------------------------------------------
# Case Mutation Helpers (Voice Extraction -> SQLite Case)
# ---------------------------------------------------------------------------

def _merge_doctor_extracted(case: dict, ext: dict) -> None:
    if not isinstance(ext, dict):
        return
    pt = case.setdefault("patient", {})
    card = (case.setdefault("eligibility", {}).setdefault("card", {}))
    nested_pt = ext.get("patient") if isinstance(ext.get("patient"), dict) else {}

    for pk in ("name", "sex", "bed"):
        val = ext.get(f"patient_{pk}") or nested_pt.get(pk)
        if val and str(val).strip():
            clean = str(val).strip()
            if pk == "sex":
                clean = "F" if clean.upper().startswith("F") else "M"
            pt[pk] = clean
            if pk in ("name", "sex") and card:
                card[pk] = clean

    age_val = ext.get("patient_age") if ext.get("patient_age") is not None else nested_pt.get("age")
    if age_val is not None:
        try:
            age_i = int(float(str(age_val)))
            if 0 < age_i < 120:
                pt["age"] = age_i
                if card:
                    card["age"] = age_i
        except ValueError:
            pass

    pr = case.setdefault("preauth", {"fields": {}, "text": "", "missing": [], "flags": [], "updated": db.iso()})
    fields = pr.setdefault("fields", {})

    for key in ("diagnosis", "procedure", "room_type"):
        val = ext.get(key)
        if val and str(val).strip():
            fields[key] = {"value": str(val).strip(), "confidence": "high", "source": "voice"}

    if ext.get("history") and str(ext["history"]).strip():
        fields["history"] = {"value": str(ext["history"]).strip(), "confidence": "high", "source": "voice"}

    if ext.get("los_days") is not None:
        try:
            d = int(float(str(ext["los_days"])))
            if 1 <= d <= 90:
                fields["los_days"] = {"value": d, "confidence": "high", "source": "voice"}
        except ValueError:
            pass

    ext_v = ext.get("vitals")
    if isinstance(ext_v, dict) and any(v is not None and str(v).strip() != "" for v in ext_v.values()):
        cur_v = dict((fields.get("vitals") or {}).get("value") or {})
        if ext_v.get("bp"):
            cur_v["bp"] = str(ext_v["bp"]).strip()
        for nk in ("pulse", "spo2", "rr"):
            if ext_v.get(nk) is not None and str(ext_v[nk]).strip() != "":
                try:
                    cur_v[nk] = int(round(float(re.sub(r"[^\d.]", "", str(ext_v[nk])))))
                except ValueError:
                    pass
        if ext_v.get("temp"):
            t_str = str(ext_v["temp"]).strip()
            if not re.search(r"[FCfc]$", t_str):
                try:
                    tf = float(re.sub(r"[^\d.]", "", t_str))
                    t_str = f"{tf} C" if tf < 45 else f"{tf} F"
                except ValueError:
                    pass
            cur_v["temp"] = t_str.upper()
        if cur_v:
            fields["vitals"] = {"value": cur_v, "confidence": "high", "source": "voice"}
            # Keep voice_vitals in sync too
            vv = _extract_case_vitals(case)
            if cur_v.get("bp"):
                vv["bp"] = cur_v["bp"]
            if cur_v.get("pulse") is not None:
                vv["pulse"] = cur_v["pulse"]
            if cur_v.get("spo2") is not None:
                vv["spo2"] = cur_v["spo2"]
            if cur_v.get("temp"):
                tf = _parse_temp_f(cur_v["temp"])
                if tf is not None:
                    vv["temp_f"] = tf
            vv["updated_at"] = db.iso()
            case["voice_vitals"] = vv

    ext_l = ext.get("labs")
    if isinstance(ext_l, dict) and any(v is not None and str(v).strip() != "" for v in ext_l.values()):
        cur_l = dict((fields.get("labs") or {}).get("value") or {})
        allowed_labs = {
            "wbc", "usg", "blood_sugar", "ketones", "abg", "ecg", "troponin",
            "echo", "cag", "ns1", "platelets", "xray", "widal", "electrolytes",
        }
        for lk, lv in ext_l.items():
            if lk in allowed_labs and lv is not None and str(lv).strip() != "":
                cur_l[lk] = str(lv).strip()
        if cur_l:
            fields["labs"] = {"value": cur_l, "confidence": "high", "source": "voice"}

    # Discharge / Final Bill fields
    dis_ext = ext.get("discharge") if isinstance(ext.get("discharge"), dict) else {}
    bill_amt = ext.get("bill_amount") if ext.get("bill_amount") is not None else dis_ext.get("bill_amount")
    dis_note = ext.get("discharge_summary") or dis_ext.get("summary") or dis_ext.get("condition")
    follow_up = ext.get("follow_up") or dis_ext.get("follow_up")
    if dis_note or follow_up or bill_amt is not None:
        now_iso = db.iso()
        dis = case.setdefault("discharge", {"summary": {}, "drg": [], "at": now_iso})
        summ = dis.setdefault("summary", {})
        if (fields.get("diagnosis") or {}).get("value"):
            summ["Diagnosis"] = (fields["diagnosis"]).get("value")
        if (fields.get("procedure") or {}).get("value"):
            summ["Treatment given"] = (fields["procedure"]).get("value")
        if dis_note:
            summ["Condition at discharge"] = str(dis_note).strip()
            dis["text"] = str(dis_note).strip()
        if follow_up:
            summ["Follow-up advice"] = str(follow_up).strip()
        if ext.get("los_days"):
            summ["Length of stay"] = f"{ext['los_days']} days"
        dis["at"] = now_iso

        if bill_amt is not None:
            try:
                ba = int(round(float(re.sub(r"[^\d.]", "", str(bill_amt)))))
                if ba > 0:
                    cl = case.setdefault("claim", {})
                    cl["bill_amount"] = ba
                    cl["claimed"] = int((case.get("package") or {}).get("amount") or ba)
                    cl.setdefault("bill_no", f"BILL-{case['id'].upper()}")
                    cl.setdefault("bill_date", now_iso[:10])
            except ValueError:
                pass


def update_stage(cid: str, action: str, *, bill_amount: int | None = None, days: int | None = None, summary: str | None = None) -> dict:
    seed.ensure()
    case = db.get(cid)
    if not case:
        raise KeyError("Patient not found")
    now_iso = db.iso()
    times = case.setdefault("times", {})

    if action == "admit":
        case["stage"] = "in_treatment"
        times["in_treatment"] = now_iso
        db.audit(cid, "doctor", "Voice UI", "Patient admitted", "Moved to Admitted (in_treatment)")
    elif action == "start_discharge":
        case["stage"] = "discharged"
        times["discharged"] = now_iso
        dis = case.setdefault("discharge", {"summary": {}, "drg": [], "at": now_iso})
        summ = dis.setdefault("summary", {})
        fields = (case.get("preauth") or {}).get("fields") or {}
        if (fields.get("diagnosis") or {}).get("value"):
            summ.setdefault("Diagnosis", fields["diagnosis"]["value"])
        if (fields.get("procedure") or {}).get("value"):
            summ.setdefault("Treatment given", fields["procedure"]["value"])
        if summary and summary.strip():
            summ["Condition at discharge"] = summary.strip()
            dis["text"] = summary.strip()
        else:
            summ.setdefault("Condition at discharge", "Clinically stable at discharge")
        if days and days >= 1:
            summ["Length of stay"] = f"{days} days"
        dis["at"] = now_iso
        pkg_amt = int((case.get("package") or {}).get("amount") or 0)
        cl = case.setdefault("claim", {})
        cl["bill_amount"] = int(bill_amount) if bill_amount and bill_amount > 0 else (cl.get("bill_amount") or pkg_amt)
        cl["claimed"] = pkg_amt or cl["bill_amount"]
        cl.setdefault("bill_no", f"BILL-{cid.upper()}")
        cl.setdefault("bill_date", now_iso[:10])
        db.audit(cid, "doctor", "Voice UI", "Discharge prepared", f"Bill ₹{cl['bill_amount']:,}")
    elif action == "finalize_claim":
        if case.get("stage") != "discharged":
            times.setdefault("discharged", now_iso)
        case["stage"] = "claim_submitted"
        times["claim_submitted"] = now_iso
        case.setdefault("signoffs", {})["discharge"] = {
            "name": (case.get("patient") or {}).get("doctor") or "Treating Doctor (Voice Confirmed)",
            "reg_no": "Voice AI Confirmation",
            "at": now_iso,
        }
        pkg_amt = int((case.get("package") or {}).get("amount") or 0)
        cl = case.setdefault("claim", {})
        if bill_amount and bill_amount > 0:
            cl["bill_amount"] = int(bill_amount)
        cl.setdefault("bill_amount", pkg_amt)
        cl.setdefault("claimed", pkg_amt or cl["bill_amount"])
        cl.setdefault("bill_no", f"BILL-{cid.upper()}")
        cl.setdefault("bill_date", now_iso[:10])
        db.audit(cid, "doctor", "Voice UI", "Final claim finalized", f"Claim ₹{cl['claimed']:,}")
    else:
        raise ValueError(f"Unknown stage action: {action}")

    db.put(case)
    return serialize_case(case)


def export_patient_pdf(cid: str, kind: str) -> bytes:
    seed.ensure()
    case = db.get(cid)
    if not case:
        raise KeyError("Patient not found")
    if kind not in ("preauth", "discharge", "claim"):
        raise ValueError("Unsupported PDF kind")
    # Ensure eligibility card has age/sex/wallet so exports.packet_pdf never KeyErrors
    pt = case.get("patient") or {}
    card = (case.setdefault("eligibility", {}).setdefault("card", {}))
    card.setdefault("card_id", pt.get("policy") or "PMJAY-DEMO")
    card.setdefault("name", pt.get("name") or "Patient")
    card.setdefault("age", pt.get("age") or 40)
    card.setdefault("sex", pt.get("sex") or "M")
    card.setdefault("wallet", 500000)
    case.setdefault("times", {"registered": db.iso()})
    case.setdefault("preauth", {"fields": {}, "text": "", "missing": [], "flags": [], "updated": db.iso()})
    if kind in ("discharge", "claim") and not case.get("discharge"):
        case["discharge"] = {"summary": {"Status": "Draft discharge summary"}, "drg": [], "at": db.iso()}
    return exports.packet_pdf(case, kind)


def export_patient_nhcx(cid: str, kind: str) -> dict:
    seed.ensure()
    case = db.get(cid)
    if not case:
        raise KeyError("Patient not found")
    if kind not in ("preauth", "claim"):
        raise ValueError("Unsupported NHCX bundle kind")
    return exports.fhir_bundle(case, kind)


# ---------------------------------------------------------------------------
# Voice Prompts (Steps A & C)
# ---------------------------------------------------------------------------

DOCTOR_EXTRACT_SYSTEM = """You are ClaimVoice, a clinical voice AI assistant for Indian PM-JAY hospital doctors.
Listen carefully to the doctor's voice recording (or text) in English, Hindi, Hinglish, Telugu, or Tenglish.

Return STRICT JSON with this exact shape:
{
  "transcript": "exact verbatim words spoken",
  "detected_language": "english" | "hindi" | "hinglish" | "telugu" | "tenglish",
  "intent": "clinical_note" | "fill_gap" | "confirm_yes" | "correction" | "admit" | "discharge_note" | "payer_query",
  "extracted": {
    "patient_name": string | null,
    "patient_age": number | null,
    "patient_sex": "M" | "F" | null,
    "patient_bed": string | null,
    "diagnosis": string | null,
    "history": string | null,
    "procedure": string | null,
    "room_type": string | null,
    "los_days": number | null,
    "bill_amount": number | null,
    "discharge_summary": string | null,
    "follow_up": string | null,
    "vitals": {
      "bp": string | null,
      "pulse": number | null,
      "spo2": number | null,
      "temp": string | null,
      "rr": number | null
    },
    "labs": {
      "wbc": string | null,
      "usg": string | null,
      "blood_sugar": string | null,
      "ketones": string | null,
      "abg": string | null,
      "ecg": string | null,
      "troponin": string | null,
      "echo": string | null,
      "cag": string | null,
      "ns1": string | null,
      "platelets": string | null,
      "xray": string | null,
      "widal": string | null,
      "electrolytes": string | null
    }
  }
}

CRITICAL RULES:
1. Language detection (be accurate):
   - "hindi": mostly Hindi sentences (pure Hindi speech, Devanagari script).
   - "hinglish": Hindi grammar/words mixed with English words or medical terms (Roman script).
   - "telugu": mostly Telugu sentences (Telugu script).
   - "tenglish": Telugu grammar/words mixed with English medical terms.
   - "english": English sentences.
2. Self-corrections: extract ONLY the final corrected value (e.g. "pulse 104, nahi 102" -> 102).
3. STRICT ANTI-HALLUCINATION RULE: Extract ONLY facts EXPLICITLY spoken in THIS audio clip or text. If a field (diagnosis, history, vitals, labs, procedure, room_type, los_days) was NOT explicitly spoken here, you MUST output null. NEVER guess, infer, assume defaults (like room_type="B" or los_days=2), or copy example values.
4. Intent rules:
   - "payer_query": if the user mentions a TMS / insurer / payer query or asks to reply to / justify a query (e.g. "TMS asked to justify the 3-day stay and attach CBC", "TMS ne query bheji hai").
   - "discharge_note": if the doctor talks about discharging the patient, recovery/condition at discharge, final bill amount, or follow-up medicines/advice.
   - "admit": if the doctor explicitly asks to admit the patient or move them to the ward.
   - "confirm_yes": if the case is awaiting confirmation (Pre-Auth or Discharge/Claim) and the doctor says yes / confirm / finalize / submit / haan / theek hai / kar do / avunu / sare.
   - "correction": if the doctor fixes an earlier number or detail.
   - "fill_gap": if the doctor answers a follow-up question for a missing item (e.g. WBC count).
   - Otherwise -> "clinical_note".
5. Write history including complaint AND duration when mentioned. Write procedure for planned surgery or treatment.
"""

REPLY_SYSTEM = """You are ClaimVoice, a warm, calm, bedside voice assistant for Indian hospital doctors and nurses.
Write ONLY the spoken reply: 1 to 2 short, natural sentences (about 15 to 30 words total).
No markdown, no asterisks, no bullet points, no emojis, no raw field names (never say labs.wbc or vitals.bp — say WBC count, BP, USG scan).

STRICT LANGUAGE MATCHING RULE (mandatory):
- If target_language is "english": warm, natural Indian clinical English.
- If target_language is "hindi": natural, polite Hindi in Devanagari script.
- If target_language is "hinglish": natural conversational Hinglish in Roman script, the way Indian doctors and nurses actually speak (e.g. "SG017B ₹20,000 match ho gaya. Bas WBC count missing hai — bol dijiye ya CBC report ki photo le lijiye.").
- If target_language is "telugu": natural, polite Telugu in Telugu script.
- If target_language is "tenglish": natural Telugu-English mix using Telugu script with medical terms (BP, WBC, SpO2, USG, package) in English.

Always end with ONE clear, gentle next step. Never invent facts not in the JSON."""


def _format_bedside_reply(view: dict, lang: str, action: str) -> str:
    """Fast, warm, 100% accurate multilingual bedside reply (0 ms vs ~0.5-1.5s extra LLM call)."""
    pt = view["patient"]["name"]
    pkg = view.get("package")
    pkg_code = pkg["code"] if pkg else ""
    pkg_amt = f"₹{int(pkg['amount']):,}" if pkg and pkg.get("amount") else ""
    missing = [m["label"].split("(")[0].strip() for m in (view.get("missing") or [])]
    first_miss = missing[0] if missing else ""
    flags = [f["message"] for f in (view.get("flags") or [])]

    if action == "ask_flags" and flags:
        if lang == "hinglish":
            return f"Ek vital value galat lag rahi hai ({flags[0]}). Please ek baar phir bol dijiye."
        if lang == "hindi":
            return f"एक वाइटल वैल्यू सही नहीं लग रही ({flags[0]})। कृपया दोबारा बता दीजिए।"
        if lang in ("telugu", "tenglish"):
            return f"ఒక వైటల్ వాల్యూ సరిగా లేదు ({flags[0]}). దయచేసి మళ్ళీ చెప్పండి."
        return f"One vital value looks unusual ({flags[0]}). Could you repeat that?"

    if action == "need_more":
        if lang == "hinglish":
            return "Main case details theek se sun nahi paaya. Diagnosis, symptoms, vitals aur surgery bata dijiye."
        if lang == "hindi":
            return "मैं केस की जानकारी ठीक से सुन नहीं पाया। कृपया डायग्नोसिस, लक्षण, वाइटल्स और सर्जरी बता दीजिए।"
        if lang in ("telugu", "tenglish"):
            return "కేసు వివరాలు సరిగా వినిపించలేదు. దయచేసి డయాగ్నోసిస్, లక్షణాలు, వైటల్స్ మరియు సర్జరీ చెప్పండి."
        return "I didn't catch the case details. Please tell me the diagnosis, symptoms, vitals, and planned surgery."

    if action == "ask_missing":
        # If package isn't matched yet, guide them to give remaining core details
        if not pkg:
            top_m = ", ".join(missing[:2]) if missing else "vitals and planned surgery"
            if lang == "hinglish":
                return f"{pt} ka note save ho gaya. Package match karne ke liye {top_m} bhi bata dijiye."
            if lang == "hindi":
                return f"{pt} का नोट सेव हो गया है। पैकेज मैच करने के लिए {top_m} भी बता दीजिए।"
            if lang in ("telugu", "tenglish"):
                return f"{pt} నోట్ సేవ్ అయింది. ప్యాకేజీ మ్యాచ్ చేయడానికి {top_m} కూడా చెప్పండి."
            return f"Noted for {pt}. Please also tell me {top_m} so I can match the PM-JAY package."

        is_lab_or_scan = any(w in first_miss.lower() for w in ("wbc", "cbc", "usg", "scan", "ecg", "echo", "xray", "x-ray", "platelet", "sugar", "troponin", "ns1", "widal", "abg", "cag"))
        n_miss = len(missing)
        if lang == "hinglish":
            if n_miss == 1:
                tail = f"Bas {first_miss} missing hai — bol dijiye ya report ki photo le lijiye." if is_lab_or_scan else f"Bas {first_miss} missing hai — bol dijiye."
            else:
                tail = f"{n_miss} cheezein baaki hain — pehle {first_miss} bata dijiye ya photo le lijiye." if is_lab_or_scan else f"{n_miss} cheezein baaki hain — pehle {first_miss} bata dijiye."
            return f"{pkg_code} {pkg_amt} match ho gaya. {tail}"
        if lang == "hindi":
            if n_miss == 1:
                tail = f"बस {first_miss} बाकी है — बोल दीजिए या रिपोर्ट की फोटो ले लीजिए।" if is_lab_or_scan else f"बस {first_miss} बाकी है — बता दीजिए।"
            else:
                tail = f"{n_miss} चीज़ें बाकी हैं — पहले {first_miss} बता दीजिए या फोटो ले लीजिए।" if is_lab_or_scan else f"{n_miss} चीज़ें बाकी हैं — पहले {first_miss} बता दीजिए।"
            return f"{pkg_code} {pkg_amt} मैच हो गया है। {tail}"
        if lang in ("telugu", "tenglish"):
            if n_miss == 1:
                tail = f"ఇంకా {first_miss} మాత్రమే మిస్ అయింది — చెప్పండి లేదా ఫోటో తీయండి." if is_lab_or_scan else f"ఇంకా {first_miss} మాత్రమే మిస్ అయింది — చెప్పండి."
            else:
                tail = f"ఇంకా {n_miss} వివరాలు మిస్ అయ్యాయి — ముందుగా {first_miss} చెప్పండి లేదా ఫోటో తీయండి." if is_lab_or_scan else f"ఇంకా {n_miss} వివరాలు మిస్ అయ్యాయి — ముందుగా {first_miss} చెప్పండి."
            return f"{pkg_code} {pkg_amt} మ్యాచ్ అయింది. {tail}"
        if n_miss == 1:
            tail = f"Only {first_miss} is missing — speak it or snap the report photo." if is_lab_or_scan else f"Only {first_miss} is missing — please tell me."
        else:
            tail = f"{n_miss} items are still needed — next, tell me {first_miss} or snap the report photo." if is_lab_or_scan else f"{n_miss} items are still needed — next, please tell me {first_miss}."
        return f"Matched {pkg_code} for {pkg_amt}. {tail}"

    if action == "ask_confirm_preauth":
        if lang == "hinglish":
            return f"{pt} ke liye {pkg_code} {pkg_amt} sab check ho gaya. Finalize karne ke liye 'Haan, confirm' boliye."
        if lang == "hindi":
            return f"{pt} के लिए {pkg_code} {pkg_amt} सब चेक हो गया है। फाइनल करने के लिए 'हाँ, कन्फर्म' बोलिए।"
        if lang in ("telugu", "tenglish"):
            return f"{pt} కోసం {pkg_code} {pkg_amt} అన్నీ చెక్ అయ్యాయి. ఫైనలైజ్ చేయడానికి 'Yes, confirm' చెప్పండి."
        return f"All checks are complete for {pt} under {pkg_code} ({pkg_amt}). Say 'Yes, confirm' to finalize."

    if action == "preauth_finalized":
        if lang == "hinglish":
            return f"{pt} ka Pre-Auth confirm ho gaya hai. Insurance desk ke liye PDF ready hai."
        if lang == "hindi":
            return f"{pt} का प्री-ऑथ कन्फर्म हो गया है। इंश्योरेंस डेस्क के लिए पीडीएफ तैयार है।"
        if lang in ("telugu", "tenglish"):
            return f"{pt} ప్రీ-ఆథ్ కన్ఫర్మ్ అయింది. ఇన్సూరెన్స్ డెస్క్ కోసం PDF సిద్ధంగా ఉంది."
        return f"Pre-auth is confirmed for {pt}. The PDF is ready for the insurance desk."

    if action == "admitted":
        if lang == "hinglish":
            return f"{pt} ko Admitted mark kar diya hai aur Nurse Ward mein active hain."
        if lang == "hindi":
            return f"{pt} को एडमिट मार्क कर दिया गया है और वे नर्स वार्ड में एक्टिव हैं।"
        if lang in ("telugu", "tenglish"):
            return f"{pt} ని అడ్మిట్ చేసాము, ఇప్పుడు నర్స్ వార్డ్‌లో ఉన్నారు."
        return f"{pt} is marked Admitted and active in the Nurse Ward."

    if action == "discharge_ready":
        if lang == "hinglish":
            return f"{pt} ka discharge note save ho gaya. Final claim finalize karne ke liye 'Haan, confirm' boliye."
        if lang == "hindi":
            return f"{pt} का डिस्चार्ज नोट सेव हो गया है। फाइनल क्लेम के लिए 'हाँ, कन्फर्म' बोलिए।"
        if lang in ("telugu", "tenglish"):
            return f"{pt} డిశ్చార్జ్ నోట్ సేవ్ అయింది. ఫైనల్ క్లెయిమ్ కోసం 'Yes, confirm' చెప్పండి."
        return f"Discharge note saved for {pt}. Say 'Yes, confirm' to finalize the claim."

    if action == "claim_finalized":
        if lang == "hinglish":
            return f"{pt} ka final PM-JAY claim ready hai. Aap PDF download kar sakte hain."
        if lang == "hindi":
            return f"{pt} का फाइनल पीएम-जय क्लेम तैयार है। आप पीडीएफ डाउनलोड कर सकते हैं।"
        if lang in ("telugu", "tenglish"):
            return f"{pt} ఫైనల్ PM-JAY క్లెయిమ్ సిద్ధంగా ఉంది. మీరు PDF డౌన్‌లోడ్ చేసుకోవచ్చు."
        return f"The final PM-JAY claim for {pt} is ready to download."

    return ""


def _generate_case_reply(view: dict, lang: str, action: str) -> str:
    fast = _format_bedside_reply(view, lang, action)
    if fast:
        return _clean_spoken_text(fast)
    summary = {
        "target_language": lang,
        "action": action,
        "patient": view["patient"]["name"],
        "stage_badge": view["stage_badge"],
        "diagnosis": (view["fields"].get("diagnosis") or {}).get("value"),
        "procedure": (view["fields"].get("procedure") or {}).get("value"),
        "vitals": (view["fields"].get("vitals") or {}).get("value"),
        "labs": (view["fields"].get("labs") or {}).get("value"),
        "package": (
            {"code": view["package"]["code"], "name": view["package"]["name"], "amount_inr": view["package"]["amount"]}
            if view["package"]
            else None
        ),
        "missing_items": [m["label"] for m in view["missing"]],
        "impossible_flags": [f["message"] for f in view["flags"]],
        "discharge": view["discharge"],
    }
    instructions = {
        "ask_flags": "Gently point out the impossible vital value in one short sentence and ask the doctor to repeat it.",
        "ask_missing": "In 1-2 short sentences: state the matched PM-JAY package code and rupee amount if matched, then ask for ONLY the first missing item (or top 2 if very short) by plain name and mention they can speak it or snap the report photo.",
        "ask_confirm_preauth": "In 1-2 short sentences: say everything is checked (mention package code/amount or key fact briefly) and ask the doctor to say 'Yes, confirm' (or 'Haan, confirm' in Hinglish/Hindi) to finalize.",
        "preauth_finalized": "In 1 short warm sentence: confirm the pre-auth is finalized and the PDF is ready for the insurance desk.",
        "admitted": "In 1 short sentence: confirm the patient is marked Admitted and active in Nurse Ward.",
        "discharge_ready": "In 1-2 short sentences: confirm the discharge note is saved and ask them to say 'Yes, confirm' to finalize the final claim.",
        "claim_finalized": "In 1 short warm sentence: confirm the final PM-JAY claim is ready and the PDF can be downloaded.",
        "need_more": "In 1 gentle sentence: say you didn't catch the case details and invite them to tell the diagnosis, symptoms, vitals, and planned surgery.",
    }
    prompt = f"Instruction: {instructions.get(action, action)}\nFacts JSON:\n{json.dumps(summary, ensure_ascii=False)}"
    return _clean_spoken_text(_gemini_text(prompt, system=REPLY_SYSTEM))


TMS_QUERY_SYSTEM = """You are ClaimVoice, helping an Indian PM-JAY hospital doctor or insurance desk respond to a TMS / payer query.
Return STRICT JSON:
{
  "tms_reply": "Concise, polite, copy-ready English reply for the TMS portal (2 to 4 short lines, citing ONLY verified facts and attached proofs from the JSON. If a requested proof is NOT attached yet, explicitly note 'Pending attachment: <name>' honestly — NEVER claim an unattached document is attached.)",
  "spoken_summary": "1 to 2 short, natural spoken sentences summarizing the drafted reply in the exact target_language (english | hindi | hinglish | telugu | tenglish) with no markdown or bullets."
}"""


def _generate_tms_query_reply(view: dict, query_text: str, lang: str) -> tuple[str, str]:
    facts = {
        "target_language": lang,
        "payer_query": query_text,
        "patient": view["patient"],
        "stage": view["stage_badge"],
        "package": view["package"],
        "fields": {k: v.get("value") for k, v in (view.get("fields") or {}).items()},
        "attached_proofs": [{"type": p["doc_type"], "title": p["title"], "summary": p["summary"]} for p in (view.get("proofs") or [])],
        "missing_proofs": [s["label"] for s in (view.get("proof_slots") or []) if not s["done"]],
        "discharge": view.get("discharge"),
    }
    res = _gemini_json(
        [{"text": f"Draft the TMS query reply and spoken summary from these verified patient facts:\n{json.dumps(facts, ensure_ascii=False)}"}],
        system=TMS_QUERY_SYSTEM,
    )
    tms_reply = str(res.get("tms_reply") or "").strip()
    spoken = _clean_spoken_text(str(res.get("spoken_summary") or tms_reply))
    return tms_reply, spoken


PROOF_EXTRACT_SYSTEM = """You are ClaimVoice, reading a photo of a hospital document (lab report, scan/USG report, PM-JAY ID card, or itemized hospital bill).
Return STRICT JSON:
{
  "doc_type": "lab" | "scan" | "id_card" | "bill" | "other",
  "title": "short 2-4 word title, e.g. CBC Lab Report, USG Abdomen, PM-JAY Card, Hospital Bill",
  "summary": "crisp 1-line summary of the key visible facts (max 18 words)",
  "extracted": {
    "card_id": string | null,
    "bill_amount": number | null,
    "diagnosis": string | null,
    "labs": {
      "wbc": string | null,
      "usg": string | null,
      "blood_sugar": string | null,
      "ketones": string | null,
      "abg": string | null,
      "ecg": string | null,
      "troponin": string | null,
      "echo": string | null,
      "cag": string | null,
      "ns1": string | null,
      "platelets": string | null,
      "xray": string | null,
      "widal": string | null,
      "electrolytes": string | null
    }
  }
}
CRITICAL: Extract ONLY values clearly visible in the image. Never guess or invent any value."""


def _save_proof_image(cid: str, proof_id: str, raw_bytes: bytes, mime_type: str) -> tuple[str, str, str]:
    """Normalize/resize large phone photos cleanly and save under DATA_DIR/proofs/."""
    data_dir = Path(os.getenv("DATA_DIR", str(_ROOT / "data")))
    proof_dir = data_dir / "proofs"
    proof_dir.mkdir(parents=True, exist_ok=True)
    clean_mime = (mime_type or "image/jpeg").split(";")[0].strip().lower()
    if clean_mime not in ("image/jpeg", "image/png", "image/webp"):
        clean_mime = "image/jpeg"
    ext = "png" if clean_mime == "image/png" else "jpg"
    out_bytes = raw_bytes
    try:
        from PIL import Image as PILImage
        import io as _io
        with PILImage.open(_io.BytesIO(raw_bytes)) as im:
            im.load()
            if max(im.size) > 1400:
                im.thumbnail((1400, 1400))
            buf = _io.BytesIO()
            if ext == "png":
                im.save(buf, format="PNG", optimize=True)
            else:
                im.convert("RGB").save(buf, format="JPEG", quality=85, optimize=True)
                clean_mime = "image/jpeg"
            out_bytes = buf.getvalue()
    except Exception:
        pass
    out_path = proof_dir / f"{cid}_{proof_id}.{ext}"
    out_path.write_bytes(out_bytes)
    return str(out_path), clean_mime, base64.b64encode(out_bytes).decode("ascii")


def handle_patient_proof(
    cid: str,
    *,
    image_b64: str,
    mime_type: str | None = None,
    doc_type_hint: str | None = None,
    language: str | None = None,
    skip_tts: bool = False,
) -> dict:
    t0 = time.time()
    seed.ensure()
    case = db.get(cid)
    if not case:
        raise KeyError("Patient not found")
    if not ai_ready():
        return {
            "error": "ai_unavailable",
            "reply": "Voice AI is offline (no Gemini key found). Add .secrets/gemini_free.key to read report photos.",
            "detected_language": "english",
            "audio_b64": None,
            "audio_mime": None,
            "tts_fallback": True,
            "case": serialize_case(case),
        }

    raw_bytes = base64.b64decode(image_b64)
    proof_id = "p" + uuid.uuid4().hex[:6]
    saved_path, clean_mime, norm_b64 = _save_proof_image(cid, proof_id, raw_bytes, mime_type or "image/jpeg")

    # Determine active language from last patient message if not explicitly supplied
    lang = (language or "").lower().strip()
    if lang not in VALID_LANGS:
        last_msgs = case.get("voice_messages") or []
        lang = (last_msgs[-1].get("language") if last_msgs else None) or "english"
        if lang not in VALID_LANGS:
            lang = "english"

    hint_txt = f"Expected document type hint: {doc_type_hint}." if doc_type_hint else ""
    parsed = _gemini_json(
        [
            {"text": f"Read this attached hospital document for patient {(case.get('patient') or {}).get('name', '')}. {hint_txt}"},
            {"inlineData": {"mimeType": clean_mime, "data": norm_b64}},
        ],
        system=PROOF_EXTRACT_SYSTEM,
    )

    doc_type = str(parsed.get("doc_type") or doc_type_hint or "other").lower().strip()
    if doc_type not in ("lab", "scan", "id_card", "bill", "other"):
        doc_type = doc_type_hint if doc_type_hint in ("lab", "scan", "id_card", "bill") else "other"
    title = str(parsed.get("title") or doc_type.replace("_", " ").title()).strip()[:60]
    summary = str(parsed.get("summary") or "").strip()[:180]
    ext = parsed.get("extracted") or {}

    if isinstance(ext, dict):
        if ext.get("card_id"):
            card = case.setdefault("eligibility", {}).setdefault("card", {})
            card["card_id"] = str(ext["card_id"]).strip()
            case.setdefault("patient", {})["policy"] = str(ext["card_id"]).strip()
        _merge_doctor_extracted(case, ext)

    now_iso = db.iso()
    proof_entry = {
        "id": proof_id,
        "doc_type": doc_type,
        "title": title,
        "summary": summary,
        "path": saved_path,
        "at": now_iso,
    }
    case.setdefault("voice_proofs", []).append(proof_entry)
    _recompute_case_rules(case)

    view = serialize_case(case)
    confirm_prompt = (
        f"Instruction: Write ONE short, natural spoken sentence confirming that the proof photo was attached, mentioning any extracted fact (like WBC or USG) and updated checklist count ({view['checklist_done']} of {view['checklist_total']}).\n"
        f"Facts JSON:\n{json.dumps({'target_language': lang, 'title': title, 'summary': summary, 'checklist_done': view['checklist_done'], 'checklist_total': view['checklist_total'], 'missing': [m['label'] for m in view['missing']]}, ensure_ascii=False)}"
    )
    reply = _clean_spoken_text(_gemini_text(confirm_prompt, system=REPLY_SYSTEM))
    audio_b64, audio_mime = (None, None) if skip_tts else synthesize_tts(reply)

    msgs = case.setdefault("voice_messages", [])
    msgs.append({"role": "user", "text": f"Attached photo: {title}", "language": lang, "at": now_iso})
    msgs.append({"role": "agent", "text": reply, "language": lang, "at": now_iso})
    case["voice_messages"] = msgs[-30:]

    db.put(case)
    db.audit(cid, "doctor", "Voice AI Vision", f"Attached proof ({doc_type})", f"{title} · {summary}")

    return {
        "case_id": cid,
        "proof": {k: proof_entry[k] for k in ("id", "doc_type", "title", "summary", "at")},
        "detected_language": lang,
        "language_label": LANG_LABELS.get(lang, lang.title()),
        "reply": reply,
        "audio_b64": audio_b64,
        "audio_mime": audio_mime,
        "tts_fallback": audio_b64 is None,
        "latency_ms": int((time.time() - t0) * 1000),
        "case": serialize_case(case),
    }


def handle_patient_voice(cid: str, *, audio_b64: str | None = None, mime_type: str | None = None, text: str | None = None, skip_tts: bool = False) -> dict:
    t0 = time.time()
    seed.ensure()
    case = db.get(cid)
    if not case:
        raise KeyError("Patient not found")

    if not ai_ready():
        return {
            "error": "ai_unavailable",
            "reply": "Voice AI is currently offline (no Gemini key found). Add your free key in .secrets/gemini_free.key to enable live voice.",
            "detected_language": "english",
            "language_label": "English",
            "transcript": text or "",
            "intent": "offline",
            "audio_b64": None,
            "audio_mime": None,
            "tts_fallback": True,
            "latency_ms": int((time.time() - t0) * 1000),
            "case": serialize_case(case),
        }

    before_view = serialize_case(case)
    ctx = {
        "patient": before_view["patient"],
        "current_stage": before_view["stage"],
        "voice_status": before_view["voice_status"],
        "missing_items": [m["label"] for m in before_view["missing"]],
        "known_fields": {k: v.get("value") for k, v in before_view["fields"].items()},
        "package": before_view["package"],
    }
    parts: list[dict] = [
        {"text": f"Current patient case context:\n{json.dumps(ctx, ensure_ascii=False)}\nExtract from the doctor's input below."}
    ]
    if audio_b64:
        parts.append({"inlineData": {"mimeType": normalize_mime(mime_type), "data": audio_b64}})
    elif text and text.strip():
        parts.append({"text": f"Doctor said: {text.strip()}"})
    else:
        raise ValueError("Provide audio_b64 or text")

    parsed = _gemini_json(parts, system=DOCTOR_EXTRACT_SYSTEM)
    transcript = str(parsed.get("transcript") or text or "").strip()
    lang = _refine_language(str(parsed.get("detected_language") or "english"), transcript)
    intent = str(parsed.get("intent") or "clinical_note").lower().strip()
    extracted = parsed.get("extracted") or {}

    now_iso = db.iso()
    prev_status = before_view["voice_status"]
    _merge_doctor_extracted(case, extracted)
    rule_out = _recompute_case_rules(case)

    if transcript:
        pr = case.setdefault("preauth", {})
        pr["text"] = (pr.get("text", "") + " " + transcript).strip()
        case.setdefault("dictations", []).append({"at": now_iso, "kind": intent, "text": transcript, "role": "doctor"})

    # Voice-First TMS Query Responder (uses the same Hero Voice Orb!)
    if intent == "payer_query":
        cur_view = serialize_case(case)
        tms_reply, spoken_reply = _generate_tms_query_reply(cur_view, transcript, lang)
        q_entry = {"id": "q" + uuid.uuid4().hex[:5], "question": transcript, "reply": tms_reply, "language": lang, "at": now_iso}
        case.setdefault("payer_queries", []).append(q_entry)
        reply_audio_b64, reply_audio_mime = synthesize_tts(spoken_reply)
        msgs = case.setdefault("voice_messages", [])
        if transcript:
            msgs.append({"role": "user", "text": transcript, "language": lang, "at": now_iso})
        msgs.append({"role": "agent", "text": spoken_reply, "language": lang, "at": now_iso, "copy_text": tms_reply})
        case["voice_messages"] = msgs[-30:]
        db.put(case)
        db.audit(cid, "doctor", "Voice AI", "Drafted TMS query reply", transcript[:100])
        final_view = serialize_case(case)
        return {
            "case_id": cid,
            "transcript": transcript,
            "detected_language": lang,
            "language_label": LANG_LABELS.get(lang, lang.title()),
            "intent": "payer_query",
            "reply": spoken_reply,
            "tms_reply": tms_reply,
            "audio_b64": reply_audio_b64,
            "audio_mime": reply_audio_mime,
            "tts_fallback": reply_audio_b64 is None,
            "latency_ms": int((time.time() - t0) * 1000),
            "case": final_view,
            "state": final_view,
        }

    # State machine across Pre-Auth -> Admitted -> Discharge & Claim
    if rule_out["flags"]:
        action = "ask_flags"
    elif intent == "discharge_note":
        case["stage"] = "discharged"
        case.setdefault("times", {})["discharged"] = now_iso
        pkg_amt = int((case.get("package") or {}).get("amount") or 0)
        cl = case.setdefault("claim", {})
        cl.setdefault("bill_amount", pkg_amt)
        cl.setdefault("claimed", pkg_amt or cl["bill_amount"])
        cl.setdefault("bill_no", f"BILL-{cid.upper()}")
        cl.setdefault("bill_date", now_iso[:10])
        action = "discharge_ready"
    elif intent == "admit":
        case["stage"] = "in_treatment"
        case.setdefault("times", {})["in_treatment"] = now_iso
        action = "admitted"
    elif intent == "confirm_yes" and prev_status == "discharge_ready":
        case["stage"] = "claim_submitted"
        case.setdefault("times", {})["claim_submitted"] = now_iso
        case.setdefault("signoffs", {})["discharge"] = {
            "name": (case.get("patient") or {}).get("doctor") or "Treating Doctor (Voice Confirmed)",
            "reg_no": "Voice AI Confirmation",
            "at": now_iso,
        }
        action = "claim_finalized"
    elif intent == "confirm_yes" and case.get("package") and not rule_out["missing"] and prev_status in ("awaiting_confirmation", "preauth_ready"):
        case["stage"] = "preauth_ready"
        case.setdefault("times", {})["preauth_ready"] = now_iso
        case.setdefault("signoffs", {})["preauth"] = {
            "name": (case.get("patient") or {}).get("doctor") or "Treating Doctor (Voice Confirmed)",
            "reg_no": "Voice AI Confirmation",
            "at": now_iso,
        }
        action = "preauth_finalized"
    elif not ((case.get("preauth") or {}).get("fields")):
        action = "need_more"
    elif rule_out["missing"]:
        action = "ask_missing"
    elif case.get("stage") in ("in_treatment",):
        action = "admitted"
    elif case.get("stage") in ("discharged",):
        action = "discharge_ready"
    elif case.get("stage") in ("claim_submitted", "claim_approved", "paid"):
        action = "claim_finalized"
    else:
        action = "ask_confirm_preauth"

    updated_view = serialize_case(case)
    reply = _generate_case_reply(updated_view, lang, action)
    reply_audio_b64, reply_audio_mime = (None, None) if skip_tts else synthesize_tts(reply)

    msgs = case.setdefault("voice_messages", [])
    if transcript:
        msgs.append({"role": "user", "text": transcript, "language": lang, "at": now_iso})
    msgs.append({"role": "agent", "text": reply, "language": lang, "at": now_iso})
    case["voice_messages"] = msgs[-30:]

    db.put(case)
    db.audit(cid, "doctor", "Voice AI", f"Voice turn ({intent})", f"{lang} · {action}")

    final_view = serialize_case(case)
    return {
        "case_id": cid,
        "transcript": transcript,
        "detected_language": lang,
        "language_label": LANG_LABELS.get(lang, lang.title()),
        "intent": intent,
        "reply": reply,
        "audio_b64": reply_audio_b64,
        "audio_mime": reply_audio_mime,
        "tts_fallback": reply_audio_b64 is None,
        "latency_ms": int((time.time() - t0) * 1000),
        "case": final_view,
        "state": final_view,  # backward-compatible alias
    }


def handle_voice_new_patient(*, audio_b64: str | None = None, mime_type: str | None = None, text: str | None = None, skip_tts: bool = False) -> dict:
    """Create a new PM-JAY patient in SQLite directly from a voice recording and process their clinical note."""
    created = create_patient(name="New Patient", age=40, sex="M")
    return handle_patient_voice(created["id"], audio_b64=audio_b64, mime_type=mime_type, text=text, skip_tts=skip_tts)


# ---------------------------------------------------------------------------
# Nurse Ward (Linked Directly to Real SQLite Patients!)
# ---------------------------------------------------------------------------

def _ward_cases() -> list[dict]:
    seed.ensure()
    active_stages = {"registered", "eligible", "preauth_ready", "preauth_submitted", "preauth_query", "in_treatment"}
    cases = [c for c in db.all_cases() if c.get("payer") == "PM-JAY" and c.get("stage") in active_stages]
    cases.sort(key=lambda c: (0 if str(c["id"]).startswith("v") else 1, c["id"]))
    return cases[:8]


def _bed_label_num(bed_str: str, fallback_idx: int) -> str:
    m = re.search(r"(\d+)", str(bed_str or ""))
    return m.group(1) if m else str(fallback_idx)


def _serialize_ward_bed(case: dict, idx: int) -> dict:
    pt = case.get("patient") or {}
    vitals = _extract_case_vitals(case)
    alerts = compute_vitals_alerts(vitals)
    dx = (((case.get("preauth") or {}).get("fields") or {}).get("diagnosis") or {}).get("value")
    if not dx and case.get("package"):
        dx = (case["package"].get("name") or "")
    return {
        "case_id": case["id"],
        "bed": idx,
        "bed_label": pt.get("bed") or f"Bed {idx}",
        "bed_number": _bed_label_num(pt.get("bed") or "", idx),
        "patient_name": pt.get("name") or "Patient",
        "age": pt.get("age") or 40,
        "sex": pt.get("sex") or "M",
        "diagnosis": dx or "PM-JAY admission",
        "stage_badge": engine.STAGE_LABEL.get(case.get("stage", ""), case.get("stage", "")),
        "vitals": vitals,
        "note": vitals.get("note") or "",
        "alerts": alerts,
        "updated_at": vitals.get("updated_at"),
    }


def _load_ward_messages() -> list[dict]:
    raw = db.meta("voice_ward_messages")
    if raw:
        try:
            return json.loads(raw)
        except Exception:
            pass
    return []


def _save_ward_messages(msgs: list[dict]) -> None:
    db.meta("voice_ward_messages", json.dumps(msgs[-24:], ensure_ascii=False))


def _load_ward_highlighted() -> list[str]:
    raw = db.meta("voice_ward_highlighted")
    if raw:
        try:
            return json.loads(raw)
        except Exception:
            pass
    return []


def _save_ward_highlighted(ids: list[str]) -> None:
    db.meta("voice_ward_highlighted", json.dumps(ids))


def get_ward_state() -> dict:
    cases = _ward_cases()
    beds = [_serialize_ward_bed(c, i + 1) for i, c in enumerate(cases)]
    return {
        "beds": beds,
        "highlighted_ids": _load_ward_highlighted(),
        "messages": _load_ward_messages(),
    }


NURSE_EXTRACT_SYSTEM = """You are ClaimVoice, a voice AI assistant for Indian hospital ward nurses.
Listen carefully to the nurse's voice recording (or text) in English, Hindi, Hinglish, Telugu, or Tenglish.

Return STRICT JSON with this exact shape:
{
  "transcript": "exact verbatim words spoken",
  "detected_language": "english" | "hindi" | "hinglish" | "telugu" | "tenglish",
  "intent": "ward_update" | "ward_question",
  "bed_updates": [
    {
      "case_id": string,
      "bp": string | null,
      "pulse": number | null,
      "temp_f": number | null,
      "spo2": number | null,
      "note": string | null
    }
  ],
  "question_focus": "fever" | "low_spo2" | "alerts" | "count" | "specific_bed" | "summary" | null,
  "target_case_id": string | null
}

CRITICAL RULES:
1. Language detection:
   - "hindi": mostly Hindi sentences (pure Hindi, Devanagari).
   - "hinglish": Hindi mixed with English words (Roman script).
   - "telugu": mostly Telugu sentences (Telugu script).
   - "tenglish": Telugu mixed with English medical terms.
   - "english": English sentences.
2. Multi-bed sweeps: match each bed update to the exact "case_id" from the Current ward patients list (matching by patient name OR bed number, e.g. "Bed 12" or "Bed 2" or "Lakshmi Devi" or "Suresh Babu").
3. Self-corrections: extract ONLY the final corrected value (e.g. "pulse 104, nahi 102" -> 102).
4. Temperature: convert Celsius to Fahrenheit if given in C (e.g. 39C -> 102.2).
5. Questions: if the nurse asks who has fever / low oxygen / alerts / how many patients / about a specific patient or bed, set intent = "ward_question" and set question_focus & target_case_id accordingly.
6. NEVER invent vitals that were not spoken.
"""


def _answer_ward_question(beds: list[dict], focus: str | None, target_cid: str | None) -> tuple[dict, list[str]]:
    if focus == "fever":
        hits = [b for b in beds if any(a["kind"] == "fever" for a in b["alerts"])]
        return {"question": "fever", "matching_beds": [{"bed": b["bed_label"], "name": b["patient_name"], "temp_f": b["vitals"].get("temp_f")} for b in hits]}, [b["case_id"] for b in hits]
    if focus == "low_spo2":
        hits = [b for b in beds if any(a["kind"] == "low_spo2" for a in b["alerts"])]
        return {"question": "low_spo2", "matching_beds": [{"bed": b["bed_label"], "name": b["patient_name"], "spo2": b["vitals"].get("spo2")} for b in hits]}, [b["case_id"] for b in hits]
    if focus == "count":
        return {"question": "patient_count", "total_patients": len(beds), "patients": [{"bed": b["bed_label"], "name": b["patient_name"]} for b in beds]}, [b["case_id"] for b in beds]
    if focus == "specific_bed" and target_cid:
        b = next((x for x in beds if x["case_id"] == target_cid), None)
        if b:
            return {"question": "specific_bed", "bed": b["bed_label"], "name": b["patient_name"], "vitals": b["vitals"], "alerts": [a["label"] for a in b["alerts"]], "note": b["note"]}, [b["case_id"]]
    alerted = [b for b in beds if b["alerts"]]
    return {
        "question": focus or "alerts",
        "total_patients": len(beds),
        "alerted_beds": [{"bed": b["bed_label"], "name": b["patient_name"], "alerts": [a["label"] for a in b["alerts"]]} for b in alerted],
    }, [b["case_id"] for b in alerted]


def handle_ward_voice(*, audio_b64: str | None = None, mime_type: str | None = None, text: str | None = None, skip_tts: bool = False) -> dict:
    t0 = time.time()
    if not ai_ready():
        return {
            "error": "ai_unavailable",
            "reply": "Voice AI is currently offline (no Gemini key found). Add your free key in .secrets/gemini_free.key to enable live voice.",
            "detected_language": "english",
            "language_label": "English",
            "transcript": text or "",
            "intent": "offline",
            "audio_b64": None,
            "audio_mime": None,
            "tts_fallback": True,
            "highlighted_ids": [],
            "latency_ms": int((time.time() - t0) * 1000),
            "ward": get_ward_state(),
        }

    ward = get_ward_state()
    beds = ward["beds"]
    ward_ctx = [
        {
            "case_id": b["case_id"],
            "bed_label": b["bed_label"],
            "bed_number": b["bed_number"],
            "patient_name": b["patient_name"],
            "diagnosis": b["diagnosis"],
            "vitals": b["vitals"],
            "alerts": [a["label"] for a in b["alerts"]],
        }
        for b in beds
    ]
    parts: list[dict] = [
        {"text": f"Current ward patients:\n{json.dumps(ward_ctx, ensure_ascii=False)}\nProcess the nurse's input below."}
    ]
    if audio_b64:
        parts.append({"inlineData": {"mimeType": normalize_mime(mime_type), "data": audio_b64}})
    elif text and text.strip():
        parts.append({"text": f"Nurse said: {text.strip()}"})
    else:
        raise ValueError("Provide audio_b64 or text")

    parsed = _gemini_json(parts, system=NURSE_EXTRACT_SYSTEM)
    transcript = str(parsed.get("transcript") or text or "").strip()
    lang = _refine_language(str(parsed.get("detected_language") or "english"), transcript)
    intent = str(parsed.get("intent") or "ward_update").lower().strip()

    now_iso = db.iso()
    highlighted_ids: list[str] = []

    if intent == "ward_update" and isinstance(parsed.get("bed_updates"), list) and parsed["bed_updates"]:
        updated_summary = []
        for upd in parsed["bed_updates"]:
            if not isinstance(upd, dict):
                continue
            cid = str(upd.get("case_id") or "").strip()
            case = db.get(cid) if cid else None
            if not case:
                continue
            vv = _extract_case_vitals(case)
            if upd.get("bp"):
                vv["bp"] = str(upd["bp"]).strip()
            if upd.get("pulse") is not None:
                try:
                    vv["pulse"] = int(round(float(upd["pulse"])))
                except ValueError:
                    pass
            if upd.get("spo2") is not None:
                try:
                    vv["spo2"] = int(round(float(upd["spo2"])))
                except ValueError:
                    pass
            if upd.get("temp_f") is not None:
                try:
                    tf = float(upd["temp_f"])
                    if tf < 45:
                        tf = round(tf * 9 / 5 + 32, 1)
                    vv["temp_f"] = round(tf, 1)
                except ValueError:
                    pass
            if upd.get("note"):
                vv["note"] = str(upd["note"]).strip()
            vv["updated_at"] = now_iso
            case["voice_vitals"] = vv

            # Also sync into preauth vitals so the Case Workspace shows the latest vitals!
            pr = case.setdefault("preauth", {"fields": {}, "text": "", "missing": [], "flags": [], "updated": now_iso})
            fields = pr.setdefault("fields", {})
            pv = dict((fields.get("vitals") or {}).get("value") or {})
            if vv.get("bp"):
                pv["bp"] = vv["bp"]
            if vv.get("pulse") is not None:
                pv["pulse"] = vv["pulse"]
            if vv.get("spo2") is not None:
                pv["spo2"] = vv["spo2"]
            if vv.get("temp_f") is not None:
                pv["temp"] = f"{vv['temp_f']} F"
            fields["vitals"] = {"value": pv, "confidence": "high", "source": "nurse_voice"}

            db.put(case)
            alerts = compute_vitals_alerts(vv)
            db.audit(cid, "nurse", "Voice Ward", "Ward vitals updated by voice", f"BP {vv.get('bp')}, P {vv.get('pulse')}, T {vv.get('temp_f')}F, SpO2 {vv.get('spo2')}%")
            highlighted_ids.append(cid)
            updated_summary.append({
                "bed": (case.get("patient") or {}).get("bed"),
                "name": (case.get("patient") or {}).get("name"),
                "vitals": vv,
                "alerts": [a["label"] for a in alerts],
            })

        prompt = (
            f"Instruction: Confirm the ward update briefly (how many patients updated) and clearly call out any alerts (fever, low SpO2, high pulse, abnormal BP). If all vitals are normal, say all updated beds look stable.\n"
            f"Facts JSON:\n{json.dumps({'target_language': lang, 'updated_beds': updated_summary}, ensure_ascii=False)}"
        )
    else:
        intent = "ward_question"
        fresh_beds = get_ward_state()["beds"]
        answer_data, highlighted_ids = _answer_ward_question(
            fresh_beds, parsed.get("question_focus"), parsed.get("target_case_id")
        )
        prompt = (
            f"Instruction: Answer the nurse's ward question directly and concisely using ONLY the facts below.\n"
            f"Nurse asked: {transcript}\n"
            f"Facts JSON:\n{json.dumps({'target_language': lang, **answer_data}, ensure_ascii=False)}"
        )

    reply = _clean_spoken_text(_gemini_text(prompt, system=REPLY_SYSTEM))
    reply_audio_b64, reply_audio_mime = (None, None) if skip_tts else synthesize_tts(reply)

    msgs = _load_ward_messages()
    if transcript:
        msgs.append({"role": "user", "text": transcript, "language": lang, "at": now_iso})
    msgs.append({"role": "agent", "text": reply, "language": lang, "at": now_iso})
    _save_ward_messages(msgs)
    _save_ward_highlighted(highlighted_ids)

    fresh_ward = get_ward_state()
    return {
        "transcript": transcript,
        "detected_language": lang,
        "language_label": LANG_LABELS.get(lang, lang.title()),
        "intent": intent,
        "reply": reply,
        "audio_b64": reply_audio_b64,
        "audio_mime": reply_audio_mime,
        "tts_fallback": reply_audio_b64 is None,
        "highlighted_ids": highlighted_ids,
        "latency_ms": int((time.time() - t0) * 1000),
        "ward": fresh_ward,
        "state": fresh_ward,
    }


# ---------------------------------------------------------------------------
# Backward-compatible aliases for v2 routes
# ---------------------------------------------------------------------------

def get_state() -> dict:
    patients = list_patients()
    return {
        "patients": patients,
        "doctor": patients[0] if patients else None,
        "nurse": get_ward_state(),
        "ai_ready": ai_ready(),
        "models": {"voice": VOICE_MODEL, "tts": TTS_MODEL},
    }


NAVIGATE_SYSTEM = """You are ClaimVoice's quick voice router on the Patients home screen.
Listen to the short voice command (or text) and match it to one of the active patients, or to Nurse Ward, or to creating a new patient.
Return STRICT JSON:
{
  "transcript": "exact verbatim words spoken",
  "detected_language": "english" | "hindi" | "hinglish" | "telugu" | "tenglish",
  "action": "open_patient" | "new_patient" | "open_ward" | "unknown",
  "case_id": string | null
}"""


def handle_voice_navigate(*, audio_b64: str | None = None, mime_type: str | None = None, text: str | None = None) -> dict:
    """Handle Home screen quick voice command like 'Open Suresh Babu', 'Nurse ward', or 'New patient ...'."""
    t0 = time.time()
    patients = list_patients()
    if text and text.strip() and not audio_b64:
        low = text.strip().lower()
        if any(k in low for k in ("nurse", "ward", "fever", "jwaram", "bukhar")):
            return {"action": "open_ward", "transcript": text.strip(), "latency_ms": int((time.time() - t0) * 1000)}
        for p in patients:
            nm = (p["patient"]["name"] or "").lower()
            bed = (p["patient"]["bed"] or "").lower()
            if (nm and nm in low) or (nm and any(tok in low for tok in nm.split() if len(tok) >= 4)) or (bed and bed in low):
                return {
                    "action": "open_patient",
                    "case_id": p["id"],
                    "patient_name": p["patient"]["name"],
                    "transcript": text.strip(),
                    "latency_ms": int((time.time() - t0) * 1000),
                }
        if any(k in low for k in ("new patient", "add patient", "naya patient", "kotha patient")):
            return {"action": "new_patient", "transcript": text.strip(), "latency_ms": int((time.time() - t0) * 1000)}

    if not ai_ready():
        return {"action": "unknown", "transcript": text or "", "reply": "Voice AI is offline.", "latency_ms": int((time.time() - t0) * 1000)}

    ctx = [{"case_id": p["id"], "name": p["patient"]["name"], "bed": p["patient"]["bed"]} for p in patients]
    parts: list[dict] = [{"text": f"Active patients:\n{json.dumps(ctx, ensure_ascii=False)}"}]
    if audio_b64:
        parts.append({"inlineData": {"mimeType": normalize_mime(mime_type), "data": audio_b64}})
    elif text and text.strip():
        parts.append({"text": f"User said: {text.strip()}"})
    else:
        raise ValueError("Provide audio_b64 or text")

    parsed = _gemini_json(parts, system=NAVIGATE_SYSTEM)
    action = str(parsed.get("action") or "unknown").lower().strip()
    transcript = str(parsed.get("transcript") or text or "").strip()
    cid = parsed.get("case_id")
    if action == "open_patient" and cid and any(p["id"] == cid for p in patients):
        p = next(p for p in patients if p["id"] == cid)
        return {
            "action": "open_patient",
            "case_id": cid,
            "patient_name": p["patient"]["name"],
            "transcript": transcript,
            "latency_ms": int((time.time() - t0) * 1000),
        }
    if action == "open_ward":
        return {"action": "open_ward", "transcript": transcript, "latency_ms": int((time.time() - t0) * 1000)}
    if action == "new_patient":
        return {"action": "new_patient", "transcript": transcript, "latency_ms": int((time.time() - t0) * 1000)}
    return {
        "action": "unknown",
        "transcript": transcript,
        "reply": "I couldn't match that patient name. Try saying 'Open Suresh Babu' or tap a patient card.",
        "latency_ms": int((time.time() - t0) * 1000),
    }
