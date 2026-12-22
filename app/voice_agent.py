"""ClaimVoice v2 — Voice-First AI Agent (Doctor Claim + Nurse Ward).

Pipeline for every voice turn:
  A. Audio understanding (gemini-3.1-flash-lite): transcribes verbatim, detects language/style
     (english | hindi | hinglish | telugu | tenglish), classifies intent, extracts structured facts.
  B. Deterministic rules (app/packages.py + app/checks.py + ward thresholds): matches PM-JAY package,
     computes exact payer checklist, spots missing items or impossible values, computes ward alerts.
  C. Language-matched reply (gemini-3.1-flash-lite): writes a short, natural spoken reply in the
     EXACT language and style the speaker used.
  D. Spoken audio (gemini-3.8-flash-lite-tts): converts reply text to playable WAV audio.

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
from pathlib import Path

import httpx

from . import checks, db, engine, exports
from . import packages as P

GEMINI_API = "https://generativelanguage.googleapis.com/v1beta/models"
VOICE_MODEL = os.getenv("CV_VOICE_MODEL", "gemini-3.1-flash-lite")
TTS_MODEL = os.getenv("CV_TTS_MODEL", "gemini-3.8-flash-lite-tts")
TTS_VOICE = os.getenv("CV_TTS_VOICE", "Kore")

_STATE_LOCK = threading.Lock()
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
# Key & Gemini REST helpers (key is never logged)
# ---------------------------------------------------------------------------

def _refine_language(detected: str, transcript: str) -> str:
    """Ensure pure Devanagari speech is 'hindi' (not 'hinglish') and pure Telugu script is 'telugu'."""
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


VOICE_FALLBACK_MODEL = os.getenv("CV_VOICE_FALLBACK_MODEL", "gemini-3.5-flash-lite")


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
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.1,
        },
    }
    data = _post_gemini(url, key, body, timeout)
    text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    fence = chr(96) * 3
    if text.startswith(fence):
        text = re.sub(r"^" + fence + r"(?:json)?s*|s*" + fence + r"$", "", text, flags=re.S)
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


TTS_FALLBACK_MODEL = os.getenv("CV_TTS_FALLBACK_MODEL", "gemini-2.5-flash-preview-tts")


def synthesize_tts(text: str, *, timeout: float = 25.0) -> tuple[str | None, str | None]:
    """Return (audio_b64, audio_mime) using gemini-3.8-flash-lite-tts (with fallback), or (None, None)."""
    key = _gemini_key()
    if not key or not text.strip():
        return None, None
    body = {
        "contents": [{"parts": [{"text": text.strip()}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": TTS_VOICE}
                }
            },
        },
    }
    models_to_try = list(dict.fromkeys([TTS_MODEL, TTS_FALLBACK_MODEL, "gemini-3.8-flash-tts", "gemini-3.1-flash-tts-preview"]))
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
# Default demo state & persistence
# ---------------------------------------------------------------------------

def _default_doctor_state() -> dict:
    return {
        "status": "idle",  # idle | missing_items | awaiting_confirmation | finalized
        "patient": {
            "name": "",
            "age": None,
            "sex": "",
            "bed": "",
            "card_id": "PMJAY-AP-2026-0419",
        },
        "fields": {},
        "package": None,
        "checklist": [],
        "missing": [],
        "flags": [],
        "finalized_at": None,
        "messages": [],
    }


def _default_nurse_state() -> dict:
    beds = [
        {
            "bed": 1,
            "patient_name": "Lakshmi Devi",
            "age": 58,
            "sex": "F",
            "diagnosis": "Diabetic ketoacidosis",
            "vitals": {"bp": "118/74", "pulse": 88, "temp_f": 98.6, "spo2": 98},
            "note": "Stable on IV fluids",
            "alerts": [],
            "updated_at": None,
        },
        {
            "bed": 2,
            "patient_name": "Ramesh Kumar",
            "age": 46,
            "sex": "M",
            "diagnosis": "Post-op Lap appendicectomy",
            "vitals": {"bp": "122/78", "pulse": 82, "temp_f": 98.4, "spo2": 99},
            "note": "Comfortable, tolerating sips",
            "alerts": [],
            "updated_at": None,
        },
        {
            "bed": 3,
            "patient_name": "Suresh Babu",
            "age": 42,
            "sex": "M",
            "diagnosis": "Acute appendicitis",
            "vitals": {"bp": "120/80", "pulse": 86, "temp_f": 98.8, "spo2": 98},
            "note": "Awaiting pre-auth clearance",
            "alerts": [],
            "updated_at": None,
        },
        {
            "bed": 4,
            "patient_name": "Anita Sharma",
            "age": 64,
            "sex": "F",
            "diagnosis": "Post-PTCA observation",
            "vitals": {"bp": "126/82", "pulse": 78, "temp_f": 98.2, "spo2": 97},
            "note": "Chest pain free",
            "alerts": [],
            "updated_at": None,
        },
    ]
    return {
        "beds": beds,
        "highlighted_beds": [],
        "messages": [],
    }


def _state_path() -> Path:
    data_dir = Path(os.getenv("DATA_DIR", str(_ROOT / "data")))
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "voice_agent_state.json"


def _load_state() -> dict:
    p = _state_path()
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if "doctor" in data and "nurse" in data:
                return data
        except Exception:
            pass
    return {"doctor": _default_doctor_state(), "nurse": _default_nurse_state()}


def _save_state(state: dict) -> None:
    p = _state_path()
    p.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def get_state() -> dict:
    with _STATE_LOCK:
        st = _load_state()
    return {
        "doctor": st["doctor"],
        "nurse": st["nurse"],
        "ai_ready": ai_ready(),
        "models": {"voice": VOICE_MODEL, "tts": TTS_MODEL},
    }


def reset_state(mode: str = "all") -> dict:
    with _STATE_LOCK:
        st = _load_state()
        if mode in ("all", "doctor"):
            st["doctor"] = _default_doctor_state()
        if mode in ("all", "nurse"):
            st["nurse"] = _default_nurse_state()
        _save_state(st)
    return get_state()


# ---------------------------------------------------------------------------
# Deterministic PM-JAY rules for Doctor Claim
# ---------------------------------------------------------------------------

def _recompute_doctor_rules(doc: dict) -> None:
    fields = doc["fields"]
    text_parts = []
    for k in ("diagnosis", "procedure", "history"):
        v = (fields.get(k) or {}).get("value")
        if v:
            text_parts.append(str(v))
    labs = (fields.get("labs") or {}).get("value") or {}
    for lk, lv in labs.items():
        if lv:
            text_parts.append(f"{lk} {lv}")
    combined_text = " ".join(text_parts)

    pkg_obj = None
    if combined_text.strip():
        sugg = engine.suggest(fields, combined_text, doc["patient"].get("sex"))
        if sugg:
            top = sugg[0]
            p = P.get(top["code"])
            if p:
                room = str((fields.get("room_type") or {}).get("value") or "ward").lower()
                bed_key = "icu_vent" if "vent" in room else "icu" if "icu" in room else "hdu" if "hdu" in room else "ward"
                days_val = (fields.get("los_days") or {}).get("value")
                days = int(days_val) if isinstance(days_val, (int, float)) and days_val >= 1 else 2
                amt = P.amount_for(p["code"], bed_key, days)
                pkg_obj = {
                    "code": p["code"],
                    "name": p["name"],
                    "specialty": p["specialty"],
                    "amount": amt["total"],
                    "basis": amt["basis"],
                    "say": p.get("say") or checks.GENERIC_SAY,
                }
    doc["package"] = pkg_obj
    pkg_say = pkg_obj["say"] if pkg_obj else None
    doc["checklist"] = checks.say_items(fields, pkg_say)
    doc["missing"] = [i for i in doc["checklist"] if not i["done"]]
    doc["flags"] = checks.value_flags(fields)


def _merge_doctor_extracted(doc: dict, ext: dict) -> None:
    if not isinstance(ext, dict):
        return
    pt = doc["patient"]
    nested_pt = ext.get("patient") if isinstance(ext.get("patient"), dict) else {}
    for pk in ("name", "sex", "bed"):
        val = ext.get(f"patient_{pk}") or nested_pt.get(pk)
        if val and str(val).strip():
            pt[pk] = str(val).strip()
    age_val = ext.get("patient_age") if ext.get("patient_age") is not None else nested_pt.get("age")
    if age_val is not None:
        try:
            age_i = int(float(str(age_val)))
            if 0 < age_i < 120:
                pt["age"] = age_i
        except ValueError:
            pass

    fields = doc["fields"]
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

    # Vitals
    ext_v = ext.get("vitals")
    if isinstance(ext_v, dict) and any(v is not None and str(v).strip() != "" for v in ext_v.values()):
        cur_v = dict((fields.get("vitals") or {}).get("value") or {})
        if ext_v.get("bp"):
            cur_v["bp"] = str(ext_v["bp"]).strip()
        for nk in ("pulse", "spo2", "rr"):
            if ext_v.get(nk) is not None and str(ext_v[nk]).strip() != "":
                try:
                    cur_v[nk] = int(round(float(re.sub(r"[^d.]", "", str(ext_v[nk])))))
                except ValueError:
                    pass
        if ext_v.get("temp"):
            t_str = str(ext_v["temp"]).strip()
            if not re.search(r"[FCfc]$", t_str):
                try:
                    tf = float(re.sub(r"[^d.]", "", t_str))
                    t_str = f"{tf} C" if tf < 45 else f"{tf} F"
                except ValueError:
                    pass
            cur_v["temp"] = t_str.upper()
        if cur_v:
            fields["vitals"] = {"value": cur_v, "confidence": "high", "source": "voice"}

    # Labs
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


def build_preauth_pdf() -> bytes:
    """Build a real PM-JAY Pre-Auth PDF from the current voice doctor claim using app/exports.py."""
    with _STATE_LOCK:
        st = _load_state()
        doc = copy.deepcopy(st["doctor"])
    pt = doc["patient"]
    fields = doc["fields"]
    pkg = doc["package"] or {"code": "SG017B", "name": "PM-JAY Package", "amount": 0, "basis": "Pending package match"}
    now_iso = db.iso()
    case = {
        "id": "CV-VOICE-01",
        "payer": "PM-JAY",
        "admitted_at": now_iso,
        "admission_type": "Emergency",
        "times": {"registered": now_iso, "eligible": now_iso},
        "stage": "preauth_ready" if doc["status"] == "finalized" else "eligible",
        "patient": {
            "name": pt.get("name") or "Demo Patient",
            "age": pt.get("age") or 40,
            "sex": pt.get("sex") or "M",
            "bed": pt.get("bed") or "Ward",
            "doctor": "Dr. Treating Physician",
            "reg_no": "KMC-VOICE-DEMO",
            "policy": pt.get("card_id") or "PMJAY-DEMO",
        },
        "eligibility": {
            "status": "verified",
            "card": {
                "card_id": pt.get("card_id") or "PMJAY-AP-2026-0419",
                "name": pt.get("name") or "Demo Patient",
                "age": pt.get("age") or 40,
                "sex": pt.get("sex") or "M",
                "scheme": "Ayushman Bharat PM-JAY",
                "wallet": 500000,
            },
        },
        "package": {
            "code": pkg["code"],
            "name": pkg["name"],
            "amount": pkg["amount"],
            "basis": pkg["basis"],
        },
        "preauth": {
            "fields": fields,
            "text": " ".join(m["text"] for m in doc["messages"] if m["role"] == "user"),
            "missing": doc["missing"],
            "flags": doc["flags"],
            "updated": now_iso,
        },
        "documents": {},
        "dictations": [{"at": now_iso, "kind": "admission", "text": "Voice AI claim", "role": "doctor"}],
        "signoffs": (
            {
                "preauth": {
                    "name": "Treating Doctor (Voice Confirmed)",
                    "reg_no": "Voice AI Confirmation",
                    "at": doc.get("finalized_at") or now_iso,
                }
            }
            if doc["status"] == "finalized"
            else {}
        ),
    }
    return exports.packet_pdf(case, "preauth")


# ---------------------------------------------------------------------------
# Prompts for Doctor Claim (Steps A & C)
# ---------------------------------------------------------------------------

DOCTOR_EXTRACT_SYSTEM = """You are ClaimVoice, a clinical voice AI assistant for Indian PM-JAY hospital doctors.
Listen carefully to the doctor's voice recording (or text) in English, Hindi, Hinglish, Telugu, or Tenglish.

Return STRICT JSON with this exact shape:
{
  "transcript": "exact verbatim words spoken",
  "detected_language": "english" | "hindi" | "hinglish" | "telugu" | "tenglish",
  "intent": "clinical_note" | "fill_gap" | "confirm_yes" | "correction" | "reset",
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
1. Language detection (be very accurate!):
   - "hindi": mostly Hindi sentences (pure Hindi speech with minimal English).
   - "hinglish": Hindi grammar/words mixed with English words or medical terms (e.g. "Suresh Babu ka appendicitis case hai, BP 120/80, USG me inflamed appendix dikha", "haan, theek hai, finalize kar do").
   - "telugu": mostly Telugu sentences.
   - "tenglish": Telugu grammar/words mixed with English medical terms (e.g. "Suresh Babu ki appendicitis undi, BP 120/80").
   - "english": English sentences.
2. Self-corrections: if the doctor corrects themselves (e.g., "pulse 104, nahi 102" or "WBC 12000, sorry 14500"), extract ONLY the corrected final value.
3. NEVER invent or assume any clinical value that was not explicitly spoken. Leave unspoken fields null.
4. Intent rules:
   - If the claim is currently "awaiting_confirmation" and the doctor says yes / confirm / finalize / haan / theek hai / kar do / avunu / sare -> intent = "confirm_yes".
   - If the doctor is fixing a previously stated number or fact -> intent = "correction".
   - If the doctor is answering a follow-up question for a missing item (like giving WBC count) -> intent = "fill_gap".
   - Otherwise -> intent = "clinical_note".
5. Write history including the complaint AND duration when mentioned (e.g. "right lower abdominal pain for 2 days, fever since yesterday").
6. Write procedure for the planned surgery or treatment (e.g. "laparoscopic appendicectomy", "IV insulin infusion and fluids").
"""

REPLY_SYSTEM = """You are ClaimVoice, a calm, sharp, helpful voice assistant for Indian hospital doctors and nurses.
Write ONLY the spoken reply (1 to 3 short, natural sentences) with no markdown, no bullet points, no asterisks, and no emojis.

STRICT LANGUAGE MATCHING RULE (mandatory):
- If target_language is "english": speak clear, natural Indian English.
- If target_language is "hindi": speak natural Hindi in Devanagari script.
- If target_language is "hinglish": speak natural conversational Hinglish in Roman script, the way Indian doctors and nurses actually talk (e.g. "Suresh Babu ka appendicitis case note kar liya hai, ₹20,000 ka SG017B package match hua hai. Bas WBC count missing hai — woh kitna tha?").
- If target_language is "telugu": speak natural Telugu in Telugu script.
- If target_language is "tenglish": speak natural Telugu-English mix using Telugu script with English medical terms (like BP, WBC, SpO2, package, USG) kept in English.

Keep it concise, accurate to the exact facts provided, and warm. Never invent facts not given in the prompt."""


def _generate_doctor_reply(doc: dict, lang: str, action: str) -> str:
    pt = doc["patient"]
    pkg = doc["package"]
    fields = doc["fields"]
    missing_labels = [m["label"] for m in doc["missing"]]
    flags = [f["message"] for f in doc["flags"]]

    summary = {
        "target_language": lang,
        "action": action,
        "patient": {k: v for k, v in pt.items() if v and k != "card_id"},
        "diagnosis": (fields.get("diagnosis") or {}).get("value"),
        "procedure": (fields.get("procedure") or {}).get("value"),
        "vitals": (fields.get("vitals") or {}).get("value"),
        "labs": (fields.get("labs") or {}).get("value"),
        "los_days": (fields.get("los_days") or {}).get("value"),
        "package": (
            {"code": pkg["code"], "name": pkg["name"], "amount_inr": pkg["amount"]}
            if pkg
            else None
        ),
        "missing_items": missing_labels,
        "impossible_flags": flags,
        "checklist_done": sum(1 for i in doc["checklist"] if i["done"]),
        "checklist_total": len(doc["checklist"]),
    }

    action_instructions = {
        "ask_flags": "Politely flag the impossible vital value and ask the doctor to repeat it.",
        "ask_missing": "Briefly confirm what was captured (mention patient & matched PM-JAY package/amount if matched), then ask specifically for the missing checklist item(s) — keep it short (ask for up to 2-3 missing items naturally).",
        "ask_confirm": "All PM-JAY checklist items are complete! Briefly read back the key details (patient name, diagnosis, matched package code & rupee amount, and key lab/vital like WBC or BP) and ask for a quick spoken yes to finalize the pre-auth.",
        "finalized": "Confirm that the PM-JAY pre-auth claim is finalized and ready to download as a PDF.",
        "need_more": "Politely say you didn't catch the clinical details and invite the doctor to speak the patient's case.",
    }
    prompt = (
        f"Instruction: {action_instructions.get(action, action)}\n"
        f"Facts JSON:\n{json.dumps(summary, ensure_ascii=False)}"
    )
    return _gemini_text(prompt, system=REPLY_SYSTEM)


def handle_doctor_turn(*, audio_b64: str | None = None, mime_type: str | None = None, text: str | None = None) -> dict:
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
            "latency_ms": int((time.time() - t0) * 1000),
            "state": get_state()["doctor"],
        }

    with _STATE_LOCK:
        st = _load_state()
        doc = copy.deepcopy(st["doctor"])

    ctx = {
        "current_status": doc["status"],
        "patient": doc["patient"],
        "missing_items": [m["label"] for m in doc["missing"]],
        "known_fields": {k: v.get("value") for k, v in doc["fields"].items()},
    }
    parts: list[dict] = [
        {"text": f"Current claim context:\n{json.dumps(ctx, ensure_ascii=False)}\nExtract from the doctor's input below."}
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

    if intent == "reset":
        doc = _default_doctor_state()
        action = "need_more"
    else:
        prev_status = doc["status"]
        _merge_doctor_extracted(doc, extracted)
        _recompute_doctor_rules(doc)

        if doc["flags"]:
            doc["status"] = "missing_items"
            action = "ask_flags"
        elif not doc["fields"]:
            doc["status"] = "idle"
            action = "need_more"
        elif doc["missing"]:
            doc["status"] = "missing_items"
            action = "ask_missing"
        elif intent == "confirm_yes" and prev_status in ("awaiting_confirmation", "finalized"):
            doc["status"] = "finalized"
            doc["finalized_at"] = db.iso()
            action = "finalized"
        else:
            doc["status"] = "awaiting_confirmation"
            action = "ask_confirm"

    reply = _generate_doctor_reply(doc, lang, action)
    reply_audio_b64, reply_audio_mime = synthesize_tts(reply)

    now_iso = db.iso()
    if transcript:
        doc["messages"].append({"role": "user", "text": transcript, "language": lang, "at": now_iso})
    doc["messages"].append({"role": "agent", "text": reply, "language": lang, "at": now_iso})
    doc["messages"] = doc["messages"][-24:]

    with _STATE_LOCK:
        st = _load_state()
        st["doctor"] = doc
        _save_state(st)

    return {
        "transcript": transcript,
        "detected_language": lang,
        "language_label": LANG_LABELS.get(lang, lang.title()),
        "intent": intent,
        "reply": reply,
        "audio_b64": reply_audio_b64,
        "audio_mime": reply_audio_mime,
        "tts_fallback": reply_audio_b64 is None,
        "latency_ms": int((time.time() - t0) * 1000),
        "state": doc,
    }


# ---------------------------------------------------------------------------
# Deterministic Ward Alert Rules + Nurse Ward Voice Turn
# ---------------------------------------------------------------------------

def _compute_bed_alerts(bed: dict) -> list[dict]:
    v = bed.get("vitals") or {}
    alerts = []
    temp = v.get("temp_f")
    if temp is not None and float(temp) >= 100.4:
        alerts.append({"kind": "fever", "label": f"Fever {temp}°F", "severity": "high"})
    spo2 = v.get("spo2")
    if spo2 is not None and int(spo2) < 94:
        alerts.append({"kind": "low_spo2", "label": f"Low SpO2 {spo2}%", "severity": "high"})
    pulse = v.get("pulse")
    if pulse is not None and int(pulse) > 110:
        alerts.append({"kind": "high_pulse", "label": f"High pulse {pulse}", "severity": "warn"})
    bp = str(v.get("bp") or "")
    m = re.match(r"(d+)s*/s*(d+)", bp)
    if m:
        sys_bp, dia_bp = int(m.group(1)), int(m.group(2))
        if sys_bp < 90:
            alerts.append({"kind": "low_bp", "label": f"Low BP {bp}", "severity": "high"})
        elif sys_bp >= 160 or dia_bp >= 100:
            alerts.append({"kind": "high_bp", "label": f"High BP {bp}", "severity": "warn"})
    return alerts


NURSE_EXTRACT_SYSTEM = """You are ClaimVoice, a voice AI assistant for Indian hospital ward nurses.
Listen carefully to the nurse's voice recording (or text) in English, Hindi, Hinglish, Telugu, or Tenglish.

Return STRICT JSON with this exact shape:
{
  "transcript": "exact verbatim words spoken",
  "detected_language": "english" | "hindi" | "hinglish" | "telugu" | "tenglish",
  "intent": "ward_update" | "ward_question",
  "bed_updates": [
    {
      "bed": 1 | 2 | 3 | 4,
      "bp": string | null,
      "pulse": number | null,
      "temp_f": number | null,
      "spo2": number | null,
      "note": string | null
    }
  ],
  "question_focus": "fever" | "low_spo2" | "alerts" | "count" | "specific_bed" | "summary" | null,
  "target_bed": 1 | 2 | 3 | 4 | null
}

CRITICAL RULES:
1. Language detection:
   - "hindi": mostly Hindi sentences (e.g. Devanagari/pure Hindi speech with minimal English).
   - "hinglish": Hindi mixed with English words (e.g. "Bed 1 Lakshmi ko fever hai 102, pulse 104 nahi 102", "kisko fever hai?", "mere under kitne patients hain?").
   - "telugu": mostly Telugu sentences.
   - "tenglish": Telugu mixed with English medical terms (e.g. "Bed 1 Lakshmi ki 102 fever undi, SpO2 92").
   - "english": English sentences.
2. Multi-bed sweeps: a nurse often updates 2-4 beds in one recording. Match each update to the right bed number (1-4) using the ward list provided (by bed number OR patient name).
3. Self-corrections: if the nurse says "pulse 104, nahi 102" or "temp 101, sorry 102.4", extract ONLY the final corrected number.
4. Temperature: convert Celsius to Fahrenheit if given in C (e.g. 39C -> 102.2).
5. Questions: if the nurse asks who has fever / low oxygen / alerts / how many patients / about a specific bed, set intent = "ward_question" and set question_focus accordingly.
6. NEVER invent vitals that were not spoken.
"""


def _answer_ward_question(beds: list[dict], focus: str | None, target_bed: int | None) -> tuple[dict, list[int]]:
    if focus == "fever":
        hits = [b for b in beds if any(a["kind"] == "fever" for a in b["alerts"])]
        return {"question": "fever", "matching_beds": [{"bed": b["bed"], "name": b["patient_name"], "temp_f": b["vitals"].get("temp_f")} for b in hits]}, [b["bed"] for b in hits]
    if focus == "low_spo2":
        hits = [b for b in beds if any(a["kind"] == "low_spo2" for a in b["alerts"])]
        return {"question": "low_spo2", "matching_beds": [{"bed": b["bed"], "name": b["patient_name"], "spo2": b["vitals"].get("spo2")} for b in hits]}, [b["bed"] for b in hits]
    if focus == "count":
        return {"question": "patient_count", "total_patients": len(beds), "patients": [{"bed": b["bed"], "name": b["patient_name"]} for b in beds]}, [b["bed"] for b in beds]
    if focus == "specific_bed" and target_bed:
        b = next((x for x in beds if x["bed"] == target_bed), None)
        if b:
            return {"question": "specific_bed", "bed": b["bed"], "name": b["patient_name"], "vitals": b["vitals"], "alerts": [a["label"] for a in b["alerts"]], "note": b["note"]}, [b["bed"]]
    alerted = [b for b in beds if b["alerts"]]
    return {
        "question": focus or "alerts",
        "total_patients": len(beds),
        "alerted_beds": [{"bed": b["bed"], "name": b["patient_name"], "alerts": [a["label"] for a in b["alerts"]]} for b in alerted],
    }, [b["bed"] for b in alerted]


def handle_nurse_turn(*, audio_b64: str | None = None, mime_type: str | None = None, text: str | None = None) -> dict:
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
            "highlighted_beds": [],
            "latency_ms": int((time.time() - t0) * 1000),
            "state": get_state()["nurse"],
        }

    with _STATE_LOCK:
        st = _load_state()
        nurse = copy.deepcopy(st["nurse"])

    ward_ctx = [
        {"bed": b["bed"], "name": b["patient_name"], "diagnosis": b["diagnosis"], "vitals": b["vitals"], "alerts": [a["label"] for a in b["alerts"]]}
        for b in nurse["beds"]
    ]
    parts: list[dict] = [
        {"text": f"Current ward beds:\n{json.dumps(ward_ctx, ensure_ascii=False)}\nProcess the nurse's input below."}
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
    highlighted: list[int] = []

    if intent == "ward_update" and isinstance(parsed.get("bed_updates"), list) and parsed["bed_updates"]:
        updated_summary = []
        for upd in parsed["bed_updates"]:
            if not isinstance(upd, dict):
                continue
            bed_num = upd.get("bed")
            b = next((x for x in nurse["beds"] if x["bed"] == bed_num), None)
            if not b:
                continue
            v = b["vitals"]
            if upd.get("bp"):
                v["bp"] = str(upd["bp"]).strip()
            if upd.get("pulse") is not None:
                try:
                    v["pulse"] = int(round(float(upd["pulse"])))
                except ValueError:
                    pass
            if upd.get("spo2") is not None:
                try:
                    v["spo2"] = int(round(float(upd["spo2"])))
                except ValueError:
                    pass
            if upd.get("temp_f") is not None:
                try:
                    tf = float(upd["temp_f"])
                    if tf < 45:
                        tf = round(tf * 9 / 5 + 32, 1)
                    v["temp_f"] = round(tf, 1)
                except ValueError:
                    pass
            if upd.get("note"):
                b["note"] = str(upd["note"]).strip()
            b["alerts"] = _compute_bed_alerts(b)
            b["updated_at"] = now_iso
            highlighted.append(b["bed"])
            updated_summary.append({
                "bed": b["bed"],
                "name": b["patient_name"],
                "vitals": b["vitals"],
                "alerts": [a["label"] for a in b["alerts"]],
            })

        prompt = (
            f"Instruction: Confirm the ward update briefly (how many beds updated) and clearly call out any alerts (fever, low SpO2, high pulse, abnormal BP). If all vitals are normal, say all updated beds look stable.\n"
            f"Facts JSON:\n{json.dumps({'target_language': lang, 'updated_beds': updated_summary}, ensure_ascii=False)}"
        )
    else:
        intent = "ward_question"
        for b in nurse["beds"]:
            b["alerts"] = _compute_bed_alerts(b)
        answer_data, highlighted = _answer_ward_question(
            nurse["beds"], parsed.get("question_focus"), parsed.get("target_bed")
        )
        prompt = (
            f"Instruction: Answer the nurse's ward question directly and concisely using ONLY the facts below.\n"
            f"Nurse asked: {transcript}\n"
            f"Facts JSON:\n{json.dumps({'target_language': lang, **answer_data}, ensure_ascii=False)}"
        )

    reply = _gemini_text(prompt, system=REPLY_SYSTEM)
    reply_audio_b64, reply_audio_mime = synthesize_tts(reply)

    nurse["highlighted_beds"] = highlighted
    if transcript:
        nurse["messages"].append({"role": "user", "text": transcript, "language": lang, "at": now_iso})
    nurse["messages"].append({"role": "agent", "text": reply, "language": lang, "at": now_iso})
    nurse["messages"] = nurse["messages"][-24:]

    with _STATE_LOCK:
        st = _load_state()
        st["nurse"] = nurse
        _save_state(st)

    return {
        "transcript": transcript,
        "detected_language": lang,
        "language_label": LANG_LABELS.get(lang, lang.title()),
        "intent": intent,
        "reply": reply,
        "audio_b64": reply_audio_b64,
        "audio_mime": reply_audio_mime,
        "tts_fallback": reply_audio_b64 is None,
        "highlighted_beds": highlighted,
        "latency_ms": int((time.time() - t0) * 1000),
        "state": nurse,
    }
