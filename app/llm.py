"""Optional LLM path via any OpenAI-compatible Chat Completions API (OpenAI, or Google Gemini's
OpenAI-compatible endpoint).

Config: CV_LLM_PROVIDER=vertex|gemini|openai picks one explicitly; otherwise first match wins:
  CV_LLM_PROVIDER=vertex  Vertex AI (billed to the Google Cloud project): service-account JSON in GCP_SA_KEY_JSON or the file at
                  GOOGLE_APPLICATION_CREDENTIALS; GOOGLE_CLOUD_PROJECT (default: the key's project), GOOGLE_CLOUD_LOCATION
                  (default global), CV_VERTEX_MODEL (default gemini-3.1-flash-lite; on 404 tries CV_VERTEX_FALLBACK_MODELS,
                  default gemini-3.5-flash-lite)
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
import re
import threading
import time
from pathlib import Path

import httpx

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai/"
_lock = threading.Lock()
STATS = {"calls": 0, "cache_hits": 0, "errors": 0, "rate_limited": 0, "retries": 0, "latency_s": 0.0}
_last_call = {"t": 0.0}


def _throttle() -> None:
    """Keep at least CV_AI_MIN_INTERVAL seconds (default 0) between network calls, to stay under free-tier rate limits."""
    gap = float(os.getenv("CV_AI_MIN_INTERVAL", "0") or 0)
    wait = _last_call["t"] + gap - time.time()
    if wait > 0:
        time.sleep(wait)
    _last_call["t"] = time.time()


def _gemini_key() -> str:
    f = os.getenv("CV_GEMINI_KEY_FILE", "").strip()
    if f and Path(f).is_file():
        return Path(f).read_text().strip()
    return os.getenv("GEMINI_API_KEY", "").strip()
USED: dict = {}  # model + location that actually answered (for the eval report)
LLM_ERR: dict = {}  # last provider error message (never contains credentials)


def _sa_info() -> dict | None:
    """Service-account key from env JSON (also tolerates a copy without the outer braces) or a key file. Never logged."""
    raw = os.getenv("GCP_SA_KEY_JSON", "").strip()
    try:
        if raw:
            return json.loads(raw if raw.startswith("{") else "{" + raw.strip(",") + "}", strict=False)
        path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "")
        if path and Path(path).is_file():
            return json.loads(Path(path).read_text())
    except (ValueError, OSError):
        return None
    return None


_tok = {"v": None, "exp": 0.0, "sig": None}


def _vertex_token(info: dict) -> str:
    sig = info.get("client_email")
    if _tok["v"] and _tok["sig"] == sig and time.time() < _tok["exp"] - 120:
        return _tok["v"]
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account
    cr = service_account.Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/cloud-platform"])
    cr.refresh(Request())
    _tok.update(v=cr.token, exp=cr.expiry.timestamp() if cr.expiry else time.time() + 1800, sig=sig)
    return cr.token


def _vertex_config() -> dict | None:
    info = _sa_info()
    if not info or not info.get("private_key"):
        return None
    return {"info": info, "project": os.getenv("GOOGLE_CLOUD_PROJECT") or info.get("project_id"),
            "location": os.getenv("GOOGLE_CLOUD_LOCATION", "global"), "provider": "vertex",
            # Dec 2026: gemini-2.5-flash-lite returns 404 (no access) on this project; 3.1 Flash-Lite is the cheapest model that answers.
            "model": os.getenv("CV_VERTEX_MODEL", "gemini-3.1-flash-lite"),
            "fallback_models": [m for m in os.getenv("CV_VERTEX_FALLBACK_MODELS", "gemini-3.5-flash-lite").split(",") if m]}


_FORCE_OFF = threading.local()


class offline:
    """`with llm.offline():` runs the block on the rules only (used to build the demo ward: same data with or without a key, no AI calls)."""
    def __enter__(self):
        _FORCE_OFF.on = getattr(_FORCE_OFF, "on", 0) + 1

    def __exit__(self, *exc):
        _FORCE_OFF.on -= 1


def config() -> dict | None:
    if os.getenv("CV_AI_OFF") or getattr(_FORCE_OFF, "on", 0):
        return None
    prov = os.getenv("CV_LLM_PROVIDER", "").lower()
    if prov == "vertex":
        return _vertex_config()
    if prov == "gemini":
        k = _gemini_key()
        return {"key": k, "base": os.getenv("GEMINI_BASE_URL", GEMINI_BASE), "model": os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite"),
                "provider": "gemini"} if k else None
    if os.getenv("OPENAI_API_KEY", "").strip():
        return {"key": os.environ["OPENAI_API_KEY"].strip(), "base": os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
                "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"), "provider": "openai-compatible"}
    if _gemini_key():
        return {"key": _gemini_key(), "base": os.getenv("GEMINI_BASE_URL", GEMINI_BASE),
                "model": os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite"), "provider": "gemini"}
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


def _vertex_call(cfg: dict, system: str, user: str, max_tokens: int) -> dict:
    """Vertex AI generateContent (JSON mime type, thinking off). Raises RuntimeError(type + status) only."""
    loc, proj = cfg["location"], cfg["project"]
    host = "aiplatform.googleapis.com" if loc == "global" else f"{loc}-aiplatform.googleapis.com"
    body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": max_tokens, "responseMimeType": "application/json"}}
    models = [cfg["model"]] + [m for m in cfg.get("fallback_models", []) if m != cfg["model"]]
    status = None
    for i, model in enumerate(models):
        STATS["calls"] += 1
        try:
            r = httpx.post(f"https://{host}/v1/projects/{proj}/locations/{loc}/publishers/google/models/{model}:generateContent",
                           json=body, timeout=float(os.getenv("CV_AI_TIMEOUT", "60" if os.getenv("CV_AI_BATCH") else "8")),
                           headers={"Authorization": f"Bearer {_vertex_token(cfg['info'])}"})
            if r.status_code == 404 and i + 1 < len(models):
                continue  # model not available in this project/region: try the next one
            r.raise_for_status()
            j = r.json()
            cand = j["candidates"][0]
            um = j.get("usageMetadata") or {}
            STATS["in_tokens"] = STATS.get("in_tokens", 0) + int(um.get("promptTokenCount") or 0)
            STATS["out_tokens"] = STATS.get("out_tokens", 0) + int(um.get("candidatesTokenCount") or 0) + int(um.get("thoughtsTokenCount") or 0)
            txt = "".join(p.get("text", "") for p in cand["content"]["parts"] if not p.get("thought")).strip()
            if txt.startswith("```"):
                txt = txt.strip("`").removeprefix("json").strip()
            USED["model"], USED["location"] = model, loc
            return json.loads(txt)
        except Exception as e:  # never leak the key
            STATS["errors"] += 1
            resp = getattr(e, "response", None)
            status = getattr(resp, "status_code", None)
            reason = None
            try:
                reason = ((resp.json() or {}).get("error") or {}).get("message") if resp is not None else None
            except Exception:  # noqa: BLE001
                reason = None
            if reason:
                LLM_ERR["reason"] = str(reason)[:300]
            raise RuntimeError(f"{type(e).__name__}{f' {status}' if status else ''}{f': {LLM_ERR['reason']}' if reason else ''}") from None
    raise RuntimeError(f"AI failed {status}")


HEALTH: dict = {"last_ok": 0.0, "last_err": "", "last_err_at": 0.0, "down_until": 0.0, "ok": 0, "fail": 0}
COOLDOWN_S = float(os.getenv("CV_AI_COOLDOWN", "45"))


def available() -> bool:
    """Configured and not in a cool-down after a failure (then the rules answer instantly instead of waiting on a dead network)."""
    return enabled() and (bool(os.getenv("CV_AI_BATCH")) or time.time() >= HEALTH["down_until"])


def status() -> dict:
    """For the header chip: on | offline | off. Never contains the key."""
    cfg = config()
    if not cfg:
        return {"state": "off", "label": "AI off · rules only", "model": None,
                "why": "No AI key on this computer (or CV_AI_OFF is set). The offline rules do everything."}
    now = time.time()
    if now < HEALTH["down_until"] or (HEALTH["last_err_at"] > HEALTH["last_ok"] and now - HEALTH["last_err_at"] < 300):
        return {"state": "offline", "label": "AI offline · rules only", "model": cfg["model"],
                "why": f"Last AI call failed ({HEALTH['last_err'] or 'no answer'}). The offline rules answered; AI is retried automatically.",
                "retry_in_s": max(0, int(HEALTH["down_until"] - now))}
    return {"state": "on", "label": "AI assist on", "model": cfg["model"],
            "why": f"Hybrid: rules first, {cfg['model']} assists; any AI failure falls back to the rules in a few seconds.",
            "ok_calls": HEALTH["ok"], "failed_calls": HEALTH["fail"]}


def chat_json(system: str, user: str, max_tokens: int = 1800) -> dict:
    """chat_json with health tracking: a failure starts a short cool-down so the next requests go straight to the rules."""
    if not os.getenv("CV_AI_BATCH") and time.time() < HEALTH["down_until"]:
        raise RuntimeError(f"AI offline (retry in {int(HEALTH['down_until'] - time.time())} s)")
    try:
        out = _chat_json(system, user, max_tokens)
    except Exception as e:
        HEALTH.update(last_err=str(e)[:120], last_err_at=time.time(), fail=HEALTH["fail"] + 1)
        if not os.getenv("CV_AI_BATCH"):
            HEALTH["down_until"] = time.time() + COOLDOWN_S
        raise
    HEALTH.update(last_ok=time.time(), down_until=0.0, ok=HEALTH["ok"] + 1)
    return out


def _chat_json(system: str, user: str, max_tokens: int = 1800) -> dict:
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
    if cfg["provider"] == "vertex":
        data = _vertex_call(cfg, system, user, max_tokens)
        with _lock:
            cache = _cache_load(); cache[key] = data; _cache_save(cache)
        return data
    if cfg["provider"] == "gemini":
        data = _gemini_native(cfg, system, user, max_tokens)
        with _lock:
            cache = _cache_load(); cache[key] = data; _cache_save(cache)
        return data
    body = {"model": cfg["model"], "temperature": 0, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"}}
    last = None
    for attempt in range(4):
        STATS["calls"] += 1
        try:
            r = httpx.post(cfg["base"].rstrip("/") + "/chat/completions", json=body, timeout=float(os.getenv("CV_AI_TIMEOUT", "60" if os.getenv("CV_AI_BATCH") else "6")),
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


class QuotaExhausted(RuntimeError):
    """Daily free-tier quota used up (as opposed to a per-minute rate limit)."""


def _gemini_native(cfg: dict, system: str, user: str, max_tokens: int) -> dict:
    """Gemini API (AI Studio key, including the new 'AQ.' keys) via generateContent, auth header x-goog-api-key.
    Throttles (CV_AI_MIN_INTERVAL), retries 429 per-minute limits with backoff, raises QuotaExhausted on a daily quota."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{cfg['model']}:generateContent"
    body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": max_tokens, "responseMimeType": "application/json"}}
    # Batch (evals): patient retries. Interactive (the app): a doctor is waiting, so fail fast and let the rules answer.
    batch = bool(os.getenv("CV_AI_BATCH"))
    tries = int(os.getenv("CV_AI_429_RETRIES", "5" if batch else "1"))
    net_retries, srv_retries = (2, 3) if batch else (1, 1)
    timeout = float(os.getenv("CV_AI_TIMEOUT", "60" if batch else "6"))   # interactive: fail fast, the rules answer
    for attempt in range(tries + 1):
        _throttle()
        STATS["calls"] += 1
        t0 = time.time()
        try:
            r = httpx.post(url, json=body, headers={"x-goog-api-key": cfg["key"]}, timeout=timeout)
        except Exception as e:  # network / timeout: retry, then give up on this call
            STATS["net_errors"] = STATS.get("net_errors", 0) + 1
            if attempt < net_retries and (batch or not isinstance(e, httpx.TimeoutException)):   # interactive: a timeout goes straight to the rules
                STATS["retries"] += 1
                time.sleep(10 if batch else 1)
                continue
            STATS["errors"] += 1
            raise RuntimeError(type(e).__name__) from None
        if r.status_code in (500, 502, 503, 504) and attempt < srv_retries:
            STATS["retries"] += 1
            time.sleep(15 * (attempt + 1) if batch else 2)
            continue
        if r.status_code == 429:
            STATS["rate_limited"] += 1
            txt = r.text
            daily = "PerDay" in txt or "per day" in txt.lower()
            if daily or attempt >= tries:
                STATS["errors"] += 1
                if daily:
                    raise QuotaExhausted("HTTPStatusError 429: daily free-tier quota exhausted")
                raise RuntimeError("HTTPStatusError 429: rate limited, retries exhausted")
            delay = min(90.0, 15.0 * (2 ** attempt)) if batch else 3.0
            m = re.search(r'"retryDelay":\s*"(\d+)', txt)
            if m:
                delay = max(delay, float(m.group(1)) + 1)
            if not batch and delay > 10:   # interactive: don't keep the doctor waiting; rules answer instead
                STATS["errors"] += 1
                raise RuntimeError("HTTPStatusError 429: rate limited")
            STATS["retries"] += 1
            time.sleep(delay)
            continue
        if r.status_code >= 400:
            STATS["errors"] += 1
            msg = ""
            try:
                msg = (r.json().get("error") or {}).get("message", "")
            except Exception:  # noqa: BLE001
                pass
            raise RuntimeError(f"HTTPStatusError {r.status_code}{': ' + msg[:200] if msg else ''}")
        STATS["latency_s"] += time.time() - t0
        STATS["ok"] = STATS.get("ok", 0) + 1
        j = r.json()
        um = j.get("usageMetadata") or {}
        STATS["in_tokens"] = STATS.get("in_tokens", 0) + int(um.get("promptTokenCount") or 0)
        STATS["out_tokens"] = STATS.get("out_tokens", 0) + int(um.get("candidatesTokenCount") or 0) + int(um.get("thoughtsTokenCount") or 0)
        cand = j["candidates"][0]
        txt = "".join(p.get("text", "") for p in cand["content"]["parts"] if not p.get("thought")).strip()
        if txt.startswith("```"):
            txt = txt.strip("`").removeprefix("json").strip()
        USED["model"] = cfg["model"]
        return json.loads(txt)
    raise RuntimeError("AI failed")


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
