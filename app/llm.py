"""Optional LLM structuring via any OpenAI-compatible Chat Completions API.

Used only when OPENAI_API_KEY is set. Strict JSON schema, temperature 0.
The same deterministic checks (missing items, impossible values,
contradictions) run on the LLM output afterwards.
"""
from __future__ import annotations

import json
import os

import httpx

LAB_KEYS = ["blood_sugar", "ketones", "platelets", "hb", "wbc", "creatinine", "crp", "hba1c", "ns1",
            "troponin", "ecg", "usg", "xray", "widal", "malaria"]
CONF = {"type": "string", "enum": ["high", "medium", "low"]}


def _f(value_schema):
    return {"type": "object", "additionalProperties": False, "required": ["value", "confidence", "source"],
            "properties": {"value": value_schema, "confidence": CONF, "source": {"type": "string"}}}


NS = {"type": ["string", "null"]}
NN = {"type": ["number", "null"]}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["diagnosis", "icd10", "vitals", "labs", "procedure", "room_type", "los_days", "estimated_cost",
                 "justification", "history", "medications", "suggestions"],
    "properties": {
        "diagnosis": _f(NS), "icd10": _f(NS),
        "vitals": _f({"type": "object", "additionalProperties": False, "required": ["bp", "pulse", "spo2", "temp", "rr"],
                      "properties": {"bp": NS, "pulse": NN, "spo2": NN, "temp": NS, "rr": NN}}),
        "labs": _f({"type": "object", "additionalProperties": False, "required": LAB_KEYS,
                    "properties": {k: NS for k in LAB_KEYS}}),
        "procedure": _f(NS),
        "room_type": _f({"type": ["string", "null"], "enum": ["General ward", "Semi-private room", "Private room", "HDU", "ICU", None]}),
        "los_days": _f({"type": ["integer", "null"]}),
        "estimated_cost": _f({"type": ["integer", "null"]}),
        "justification": _f(NS), "history": _f(NS),
        "medications": _f({"type": "array", "items": {"type": "string"}}),
        "suggestions": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                    "required": ["original", "suggestion"],
                                                    "properties": {"original": {"type": "string"}, "suggestion": {"type": "string"}}}},
    },
}

SYSTEM = (
    "You structure an Indian doctor's spoken dictation (English, Hindi, Telugu or code-mixed) into a cashless "
    "pre-authorisation draft. Extract ONLY what was said. Never invent findings, values or costs; use null when absent. "
    "Translate Hinglish/Telugu symptoms to clinical English (e.g. 'bukhar'/'jwaram' = fever, 'sugar bahut high' = hyperglycaemia). "
    "icd10 is the most specific ICD-10 code for the stated diagnosis (confidence medium). "
    "Vitals: bp as 'sys/dia', temp with unit like '102 F'. Labs as short strings with units. Costs in rupees as integers "
    "(e.g. '2.5 lakh' = 250000). justification: the doctor's stated reason for admission, else null. "
    "If a drug name looks misheard (e.g. 'metaformin'), add it to suggestions with the likely correct name. "
    "confidence: high = stated explicitly, medium = inferred, low = absent or unclear. source = the words you used."
)


def enabled() -> bool:
    return bool(os.getenv("OPENAI_API_KEY", "").strip())


def structure(text: str) -> dict:
    base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    body = {
        "model": model, "temperature": 0,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}],
        "response_format": {"type": "json_schema", "json_schema": {"name": "preauth", "strict": True, "schema": SCHEMA}},
    }
    r = httpx.post(f"{base}/chat/completions", json=body, timeout=20,
                   headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"})
    r.raise_for_status()
    data = json.loads(r.json()["choices"][0]["message"]["content"])
    suggestions = data.pop("suggestions", [])
    fields = {}
    for k, v in data.items():
        val = v["value"]
        if isinstance(val, dict):
            val = {a: b for a, b in val.items() if b not in (None, "")} or None
        if val == []:
            val = None
        fields[k] = {"value": val, "confidence": v["confidence"] if val is not None else "low", "source": v.get("source", "")}
    flags = [{"type": "suggestion", "field": "medications", "original": s["original"], "suggestion": s["suggestion"],
              "message": f"Heard '{s['original']}'. Did you mean {s['suggestion']}?"} for s in suggestions]
    return {"fields": fields, "flags": flags}
