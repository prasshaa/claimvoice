"""Optional LLM path via any OpenAI-compatible Chat Completions API (OpenAI, or Google Gemini's
OpenAI-compatible endpoint).

Config (first match wins):
  OPENAI_API_KEY  [+ OPENAI_BASE_URL, OPENAI_MODEL]          any OpenAI-compatible provider
  GEMINI_API_KEY  [+ GEMINI_MODEL, default gemini-2.5-flash] Gemini via
                  https://generativelanguage.googleapis.com/v1beta/openai/

Lean by design: JSON mode, temperature 0, thinking off, 20 s timeout, an on-disk response cache
(identical prompts never call twice) and a call counter. Any error raises; callers fall back to the
offline rules, so the app never depends on the AI being up. The key is never logged.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path

import httpx

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai/"
_lock = threading.Lock()
STATS = {"calls": 0, "cache_hits": 0, "errors": 0}


def config() -> dict | None:
    if os.getenv("CV_AI_OFF"):
        return None
    if os.getenv("OPENAI_API_KEY", "").strip():
        return {"key": os.environ["OPENAI_API_KEY"].strip(), "base": os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
                "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"), "provider": "openai-compatible"}
    if os.getenv("GEMINI_API_KEY", "").strip():
        return {"key": os.environ["GEMINI_API_KEY"].strip(), "base": os.getenv("GEMINI_BASE_URL", GEMINI_BASE),
                "model": os.getenv("GEMINI_MODEL", "gemini-2.5-flash"), "provider": "gemini"}
    return None


def enabled() -> bool:
    return config() is not None


def model_name() -> str | None:
    c = config()
    return c["model"] if c else None


def _cache_path() -> Path:
    p = os.getenv("CV_LLM_CACHE")
    if p:
        return Path(p)
    return Path(os.getenv("DATA_DIR", Path(__file__).resolve().parent.parent / "data")) / "llm_cache.json"


def _cache_load() -> dict:
    try:
        return json.loads(_cache_path().read_text())
    except (OSError, ValueError):
        return {}


def _cache_save(c: dict) -> None:
    p = _cache_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(c, ensure_ascii=False))
    tmp.replace(p)


def chat_json(system: str, user: str, max_tokens: int = 1800) -> dict:
    """One JSON-mode completion, cached by (model, system, user). Raises on any failure."""
    cfg = config()
    if not cfg:
        raise RuntimeError("AI not configured")
    key = hashlib.sha256(f"{cfg['model']}\n{system}\n{user}".encode()).hexdigest()
    with _lock:
        cache = _cache_load()
        if key in cache:
            STATS["cache_hits"] += 1
            return cache[key]
    if os.getenv("CV_LLM_CACHE_ONLY"):
        raise RuntimeError("cache miss (cache-only mode)")
    body = {"model": cfg["model"], "temperature": 0, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"}}
    if cfg["provider"] == "gemini":
        body["reasoning_effort"] = "none"  # 2.5 Flash: thinking off, fewer tokens, faster
    last = None
    for attempt in range(4):
        STATS["calls"] += 1
        try:
            r = httpx.post(cfg["base"].rstrip("/") + "/chat/completions", json=body, timeout=float(os.getenv("CV_AI_TIMEOUT", "20")),
                           headers={"Authorization": f"Bearer {cfg['key']}"})
            if r.status_code == 429 and attempt < 3 and os.getenv("CV_AI_RETRY_429"):
                time.sleep(20 * (attempt + 1)); continue
            r.raise_for_status()
            txt = r.json()["choices"][0]["message"]["content"].strip()
            if txt.startswith("```"):
                txt = txt.strip("`").removeprefix("json").strip()
            data = json.loads(txt)
            with _lock:
                cache = _cache_load(); cache[key] = data; _cache_save(cache)
            return data
        except Exception as e:  # never leak the key: report type + status only
            STATS["errors"] += 1
            last = e
            status = getattr(getattr(e, "response", None), "status_code", None)
            raise RuntimeError(f"{type(e).__name__}{f' {status}' if status else ''}") from None
    raise RuntimeError(f"AI failed: {type(last).__name__}")


# ---------------------------------------------------------------------------
# Dictation → structured pre-auth fields
# ---------------------------------------------------------------------------

LAB_KEYS = ["blood_sugar", "ketones", "abg", "platelets", "hb", "wbc", "creatinine", "crp", "hba1c", "ns1", "troponin", "ecg",
            "usg", "xray", "echo", "cag", "widal", "malaria", "electrolytes", "lft", "hpe"]

SYSTEM = """You structure an Indian doctor's spoken ward dictation into a cashless pre-authorisation draft.
The text comes from speech-to-text and may be English, Hinglish (Hindi-English) or Telugu-English, with fillers,
repeats and clinical shorthand. Extract ONLY what was said; use null when absent. Never invent values.

Understand:
- Shorthand: 58M / 34F / 58 yo M = age + sex; k/c/o = known case of; h/o = history of; c/o = complaining of;
  x2d = for 2 days; RA = room air; POD2 = post-op day 2; RBS/GRBS = random blood sugar; VBG/ABG pH; STE = ST elevation;
  trop = troponin; +ve/-ve; TLC = WBC; RIF = right iliac fossa; s/o = suggestive of; CAP = community-acquired pneumonia;
  PCI/PTCA = angioplasty; DES = drug-eluting stent; abx = antibiotics.
- Hindi/Hinglish: ladka/abbayi = boy (male), ladki/ammayi = girl (female), aurat/mahila/amma/aunty = woman, uncle = man,
  saal/ella/years = years old, din/rojulu = days, mahine/nelalu = months, ghante = hours, se/nundi = since,
  bukhar/jwaram = fever, ulti/vanthulu = vomiting, dast/loose motions = diarrhoea, pet dard/kadupu noppi = abdominal pain,
  saans phoolna/aayasam = breathlessness, khansi/daggu = cough, behoshi/drowsy ga = altered sensorium, chakkar = giddiness.
- Negations: "dengue negative", "malaria -ve" mean NOT that disease.

Return one JSON object with exactly these keys:
{"diagnosis": str|null (clinical English, e.g. "Diabetic ketoacidosis"), "icd10": str|null,
 "age": int|null, "sex": "M"|"F"|null,
 "vitals": {"bp": "120/80"|null, "pulse": int|null, "spo2": int|null, "temp": "102 F"|null, "rr": int|null},
 "labs": {""" + ", ".join(f'"{k}": str|null' for k in LAB_KEYS) + """},
 "procedure": str|null (planned treatment/procedure in clinical English),
 "room_type": "General ward"|"HDU"|"ICU"|"ICU with ventilator"|null,
 "los_days": int|null (expected stay), "estimated_cost": int|null (rupees),
 "history": str|null (complaints WITH duration, past history), "justification": str|null (doctor's stated reason for admission/bed),
 "medications": [str], "suggestions": [{"original": str, "suggestion": str}] (misheard drug names only),
 "confidence": {"diagnosis": "high"|"medium"|"low", "history": ..., "procedure": ..., "room_type": ...}}
high = stated explicitly, medium = inferred, low = unclear."""


def structure(text: str) -> dict:
    data = chat_json(SYSTEM, text)
    conf = data.get("confidence") or {}
    fields = {}
    for k in ("diagnosis", "icd10", "procedure", "room_type", "los_days", "estimated_cost", "history", "justification", "age", "sex"):
        v = data.get(k)
        if isinstance(v, str) and not v.strip():
            v = None
        if k in ("los_days", "estimated_cost", "age") and v is not None:
            try:
                v = int(v)
            except (TypeError, ValueError):
                v = None
        if k == "sex" and v not in ("M", "F"):
            v = None
        c = conf.get(k, "high" if k not in ("icd10",) else "medium") if v is not None else "low"
        fields[k] = {"value": v, "confidence": c, "source": "AI"}
    for k in ("vitals", "labs"):
        val = {a: b for a, b in (data.get(k) or {}).items() if b not in (None, "", "null")} or None
        if val and k == "vitals":
            for n in ("pulse", "spo2", "rr"):
                if n in val:
                    try:
                        val[n] = int(float(str(val[n]).split()[0]))
                    except ValueError:
                        val.pop(n)
        fields[k] = {"value": val, "confidence": "high" if val else "low", "source": "AI"}
    meds = [m for m in data.get("medications") or [] if isinstance(m, str)]
    fields["medications"] = {"value": meds or None, "confidence": "high" if meds else "low", "source": "AI"}
    flags = [{"type": "suggestion", "field": "medications", "original": s["original"], "suggestion": s["suggestion"],
              "message": f"Heard '{s['original']}'. Did you mean {s['suggestion']}?"}
             for s in data.get("suggestions") or [] if isinstance(s, dict) and s.get("original") and s.get("suggestion")]
    return {"fields": fields, "flags": flags}


# ---------------------------------------------------------------------------
# Rounds: one dictation → parts per patient, using the ward list
# ---------------------------------------------------------------------------

ROUNDS_SYSTEM = """You split a doctor's ward-round dictation into parts, one per patient visit, using the ward list.
The text is speech-to-text (English, Hinglish or Telugu-English) and may have no punctuation.
Rules:
- A new part starts when the doctor moves to another patient: a bed number, a name, "next", "agla patient", "taruvata", or a clear change of patient.
- The patient's name or bed may come AFTER the findings ("Next patient, sugar 300 ... this is Ramesh in bed 4"): attach those findings to that patient.
- Pronouns (his/her/uska/aame) refer to the patient currently being discussed.
- The doctor may return to an earlier patient ("going back to Lakshmi"): make a NEW part for that patient.
- If a part names no patient and cannot be tied to one from the text itself, set patient_id to null. NEVER guess or attach it to the previous patient.
- Copy each part's words verbatim (do not translate or summarise), dropping only the lead-in like "next patient".
- bed_heard: the bed/bay number said in that part, or null. name_heard: the name (or part of it) said in that part, or null.
Return JSON: {"parts": [{"text": str, "patient_id": str|null, "bed_heard": str|null, "name_heard": str|null, "reason": str (max 12 words)}]}"""


def split_rounds(text: str, ward: list[dict]) -> list[dict]:
    wl = "\n".join(f"- id={p['id']} | name={p['name']} | bed={p['bed']}" for p in ward)
    data = chat_json(ROUNDS_SYSTEM, f"Ward list:\n{wl}\n\nDictation:\n{text}", max_tokens=2500)
    parts = data.get("parts")
    if not isinstance(parts, list):
        raise ValueError("bad rounds JSON")
    return [p for p in parts if isinstance(p, dict) and str(p.get("text", "")).strip()]
