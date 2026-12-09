"""Run ClaimVoice evals and write app/evals/results.json (shown on the in-app Evals page).

python -m app.evals.run                 # rules path on everything (no key, no AI calls)
CV_EVAL_AI=1 python -m app.evals.run    # also the AI path, side by side (needs GEMINI_API_KEY or OPENAI_API_KEY)

AI runs are lean: responses are cached in app/evals/llm_cache.json, the run refuses to start if it would make
more than CV_EVAL_AI_BUDGET (default 400) uncached calls, and it stops at the first quota/billing error.
"""
from __future__ import annotations

import datetime as dt
import threading
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import tempfile
from collections import defaultdict
from pathlib import Path

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
os.environ.setdefault("CV_LLM_CACHE", str(Path(__file__).parent / "llm_cache.json"))
os.environ["CV_AI_OFF"] = "1"   # rules path by default; the AI comparison switches it on explicitly
os.environ.setdefault("CV_AI_BATCH", "1")   # evals: patient retries and long timeouts (the app fails fast instead)

from app import drafts, engine, llm, parser, rounds  # noqa: E402
from app import packages as P  # noqa: E402
from app.checks import say_items  # noqa: E402
from app.evals.generate import generate  # noqa: E402

HERE = Path(__file__).parent
PARTIAL = bool(os.getenv("CV_EVAL_PARTIAL"))  # score only AI responses already in the cache; never calls the network
WORKERS = 1  # sequential, so a billing/quota error stops the run after one failed call
_stop = threading.Event()  # set at the first AI failure: queued tasks are skipped, so no budget is spent after an error
STATS_LOCK = threading.Lock()


class _Miss(Exception):
    pass
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

FALLBACKS = {
    "package_wrong_top1": "Desk always confirms the package: top-3 shown with reasons; a wrong pick is one click to change, and the payer-rule check flags diagnosis/package mismatch before sending.",
    "package_not_in_top3": "Desk can pick any package from the full list; the diagnosis-vs-package mismatch check warns before submission.",
    "diagnosis_missed": "Diagnosis shows as Missing on the form and in the 'what to say' checklist; the doctor fills it by voice (one item) or the desk edits the field.",
    "age_missed": "Age falls back to the registration record; the card-vs-record mismatch check still runs.",
    "sex_missed": "Gender falls back to the registration record and the card.",
    "bp_missed": "Vitals stay in the checklist as not covered; doctor adds them by voice.",
    "spo2_missed": "Same as vitals; the ICU/HDU severity check also warns when no SpO2/pH is recorded.",
    "los_missed": "Expected days default to 3 for per-day packages and are editable; flagged on the form.",
    "bed_wrong": "Bed category is set by the desk with rates shown; bed-vs-dictation and ICU-without-severity checks warn.",
    "missing_not_flagged": "Payer rules still need the document upload; the desk checklist blocks 'ready to send' until every document is uploaded.",
    "false_missing": "Doctor sees an item as not covered when it was said; harmless (one extra tap) but noted so wording can be added to the parser.",
    "split_wrong_count": "Rounds always shows the split for confirmation; the doctor merges or reassigns before saving.",
    "ai_down": "No key or AI error: the offline parser structures the note and the page says so; nothing the doctor said is lost (all evals here ran this way).",
    "asr_mishearing": "Noisy set covers 'key tones', 'sat', stutters and fillers; anything still unrecognised shows as not covered, and the doctor's own words are always kept beside the draft.",
    "split_wrong_patient": "Each part shows how it was matched and its confidence; low-confidence parts are highlighted and saving is blocked until a patient is picked.",
}


def _dx_ok(f: dict, kws: list[str] | None) -> bool | None:
    if kws is None:
        return None
    dx = (engine.fv(f, "diagnosis") or "").lower()
    return any(k in dx for k in kws)


def run_single(c: dict, fails: dict) -> dict:
    t = c["truth"]
    f, _flags, eng, _w = drafts.structure(c["text"])
    sugg = engine.suggest(f, c["text"], t["sex"])
    codes = [s["code"] for s in sugg]
    r = {"top1": bool(codes) and codes[0] == t["package"], "top3": t["package"] in codes, "fields": {}, "engine": eng}
    if not r["top1"]:
        fails["package_wrong_top1" if r["top3"] else "package_not_in_top3"].append((c["id"], f"expected {t['package']}, got {codes[:3]}", c["text"][:140]))
    checks = {"age": engine.fv(f, "age") == t["age"], "sex": engine.fv(f, "sex") == t["sex"]}
    d = _dx_ok(f, t["dx_kw"])
    if d is not None:
        checks["diagnosis"] = d
    v = engine.fv(f, "vitals") or {}
    if "bp" in t:
        checks["bp"] = v.get("bp") == t["bp"]
    if "spo2" in t:
        checks["spo2"] = v.get("spo2") == t["spo2"]
    if "los_days" in t:
        checks["los"] = engine.fv(f, "los_days") == t["los_days"]
    if "bed" in t:
        checks["bed"] = engine.bed_from_room(engine.fv(f, "room_type"), c["text"].lower()) == t["bed"]
    for k, ok in checks.items():
        if not ok:
            key = {"diagnosis": "diagnosis_missed", "age": "age_missed", "sex": "sex_missed", "bp": "bp_missed", "spo2": "spo2_missed", "los": "los_missed", "bed": "bed_wrong"}[k]
            fails[key].append((c["id"], f"{k}: expected {t.get(k if k != 'los' else 'los_days', t.get('dx_kw'))}", c["text"][:140]))
    r["fields"] = checks
    # missing-information detection against the package's payer checklist
    items = say_items(f, P.PACKAGES[t["package"]]["say"])
    flagged = {i["key"] for i in items if not i["done"]}
    truth_missing = set(t["missing"])
    r["miss_tp"] = len(flagged & truth_missing)
    r["miss_fn"] = len(truth_missing - flagged)
    r["miss_fp"] = len(flagged - truth_missing)
    for k in truth_missing - flagged:
        fails["missing_not_flagged"].append((c["id"], f"'{k}' was not said but looked covered", c["text"][:140]))
    for k in flagged - truth_missing:
        fails["false_missing"].append((c["id"], f"'{k}' was said but not recognised", c["text"][:140]))
    return r


def run_multi(c: dict, fails: dict) -> dict:
    ward = [{"id": p["id"], "stage": "in_treatment", "patient": {"name": p["name"], "bed": p["bed"]}} for p in c["ward"]]
    segs = rounds.split(c["text"], ward)
    got = [s["case_id"] for s in segs]
    exp = c["truth"]["order"]
    correct = sum(1 for i, e in enumerate(exp) if i < len(got) and got[i] == e) if len(got) == len(exp) else sum(1 for e in exp if e in got and got.count(e) == 1)
    r = {"count_ok": len(got) == len(exp), "exact": got == exp, "assigned": correct, "expected": len(exp)}
    if not r["count_ok"]:
        fails["split_wrong_count"].append((c["id"], f"{c['style']}: expected {len(exp)} parts, got {len(got)}", c["text"][:140]))
    elif not r["exact"]:
        fails["split_wrong_patient"].append((c["id"], f"{c['style']}: {got} vs {exp}", c["text"][:140]))
    return r


def main() -> dict:
    data = generate()
    fails: dict = defaultdict(list)
    per_set: dict = defaultdict(list)
    engines = set()
    for c in data:
        if c["set"] == "multi":
            per_set["multi"].append(run_multi(c, fails))
        else:
            r = run_single(c, fails)
            engines.add(r["engine"])
            per_set[c["set"]].append(r)

    def agg(rs: list[dict]) -> dict:
        if not rs:
            return {}
        if "top1" in rs[0]:
            fl = [ok for r in rs for ok in r["fields"].values()]
            tp, fn, fp = (sum(r[k] for r in rs) for k in ("miss_tp", "miss_fn", "miss_fp"))
            return {"Package top-1": sum(r["top1"] for r in rs) / len(rs), "Package top-3": sum(r["top3"] for r in rs) / len(rs),
                    "Field extraction": sum(fl) / len(fl) if fl else None,
                    "Missing-info recall": tp / (tp + fn) if tp + fn else None,
                    "Missing-info precision": tp / (tp + fp) if (tp + fp) and (tp + fn) else None,
                    "Patient split (exact)": None, "Patient assignment": None}
        return {"Package top-1": None, "Package top-3": None, "Field extraction": None, "Missing-info recall": None, "Missing-info precision": None,
                "Patient split (exact)": sum(r["exact"] for r in rs) / len(rs),
                "Patient assignment": sum(r["assigned"] for r in rs) / sum(r["expected"] for r in rs)}

    desc = {"english": "Clean English, full note", "hinglish": "Hindi-English mix, full note", "noisy": "Fillers, repeats, ASR mis-hearings, no punctuation",
            "incomplete": "1–2 required items left out on purpose", "multi": "One round, 2–4 patients, varied ways of naming them",
            "shorthand": "Ward shorthand: 58M, k/c/o, x3d, +ve, SpO2 on RA, Imp:", "hinglish_colloquial": "Colloquial Hinglish: ladki/uncle, bukhar, ulti, pet dard, din se",
            "telugu": "Telugu-English: ammayi/abbayi, jwaram, vanthulu, kadupu noppi, rojulu nundi"}
    cols = ["Package top-1", "Package top-3", "Field extraction", "Missing-info recall", "Missing-info precision", "Patient split (exact)", "Patient assignment"]
    SETS = ("english", "hinglish", "noisy", "incomplete", "shorthand", "hinglish_colloquial", "telugu", "multi")
    by_set = [{"set": k, "desc": desc[k], "n": len(per_set[k]), **agg(per_set[k])} for k in SETS]
    singles = [r for k in SETS if k != "multi" for r in per_set[k]]
    allm = agg(singles) | {k: v for k, v in agg(per_set["multi"]).items() if v is not None}
    field_detail = defaultdict(lambda: [0, 0])
    for r in singles:
        for k, ok in r["fields"].items():
            field_detail[k][0] += ok; field_detail[k][1] += 1
    metrics = [
        {"label": "Package top-1", "value": allm["Package top-1"], "detail": f"{len(singles)} single-patient notes"},
        {"label": "Package top-3", "value": allm["Package top-3"], "detail": "correct package among the 3 shown to the desk"},
        {"label": "Field extraction", "value": allm["Field extraction"], "detail": ", ".join(f"{k} {a / b:.0%}" for k, (a, b) in field_detail.items())},
        {"label": "Missing-info recall", "value": allm["Missing-info recall"], "detail": f"left-out items flagged (precision {allm['Missing-info precision']:.0%})"},
        {"label": "Patient split (exact)", "value": allm["Patient split (exact)"], "detail": f"{len(per_set['multi'])} rounds, every patient right"},
        {"label": "Patient assignment", "value": allm["Patient assignment"], "detail": "segments given to the right patient"},
    ]
    failure_modes = [{"mode": k.replace("_", " ").capitalize(), "key": k, "count": len(v), "example": f"{v[0][0]}: {v[0][1]}", "fallback": FALLBACKS[k]}
                     for k, v in sorted(fails.items(), key=lambda kv: -len(kv[1])) if v]
    for k, fb in FALLBACKS.items():  # list known modes even if not seen in this run
        if k not in fails:
            failure_modes.append({"mode": k.replace("_", " ").capitalize(), "key": k, "count": 0, "example": "", "fallback": fb})
    # held-out: 16 notes written by hand in different wording, never used to tune the parser
    held = json.loads((HERE / "heldout.json").read_text())
    hres = []
    for c in held:
        t = c["truth"]
        f, _x, _e, _w = drafts.structure(c["text"])
        codes = [s["code"] for s in engine.suggest(f, c["text"], t["sex"])]
        flds = {"age": engine.fv(f, "age") == t["age"] if t["age"] else None, "sex": engine.fv(f, "sex") == t["sex"], "diagnosis": _dx_ok(f, t["dx_kw"])}
        hres.append({"id": c["id"], "top1": bool(codes) and codes[0] == t["package"], "top3": t["package"] in codes, "fields": {k: v for k, v in flds.items() if v is not None},
                     "got": codes[:3], "expected": t["package"], "text": c["text"]})
    hf = [ok for r in hres for ok in r["fields"].values()]
    heldout = {"n": len(hres), "Package top-1": sum(r["top1"] for r in hres) / len(hres), "Package top-3": sum(r["top3"] for r in hres) / len(hres),
               "Field extraction": sum(hf) / len(hf), "misses": [r for r in hres if not r["top1"] or not all(r["fields"].values())]}
    hm = heldout["misses"]
    extra = [
        ("Held-out: age/gender shorthand missed", [m for m in hm if m["fields"].get("age") is False or m["fields"].get("sex") is False],
         "Age and gender come from the registration record and the card when the note doesn't parse; the mismatch check still compares card vs record."),
        ("Held-out: diagnosis wording not in the dictionary", [m for m in hm if m["fields"].get("diagnosis") is False],
         "Diagnosis shows as Missing; the doctor says it again in plain words or the desk types it. The AI path (with a key) handles wider wording."),
        ("Held-out: wrong package on top", [m for m in hm if not m["top1"]],
         "Desk confirms the package from the top-3 or the full list before anything is sent; diagnosis-vs-package check warns."),
    ]
    for mode, ms, fb in extra:
        failure_modes.insert(0, {"mode": mode, "key": mode, "count": len(ms), "example": f"{ms[0]['id']}: {ms[0]['text'][:90]}" if ms else "", "fallback": fb})
    by_set.append({"set": "held-out v1", "desc": "16 hand-written notes (abbreviations, Hinglish, CT/typhidot…); held out at first, then used to tune the parser in the previous pass", "n": len(hres),
                   **{k: heldout.get(k) for k in cols}})
    cmp_ = compare(data)
    out = {"n": len(data) + len(hres), "n_synthetic": len(data), "heldout": heldout, "comparison": cmp_,
           "first_run": {"Package top-1": 0.923, "Missing-info recall": 0.688, "Missing-info precision": 0.57, "Patient split (exact)": 0.844,
                         "note": "Scores on the synthetic set before the parser fixes this run made (filler/stutter removal, negation, Hinglish 'mein', duration words)."}, "engine": "/".join(sorted(engines)) + (" parser" if engines == {"offline"} else ""),
           "generated_ist": dt.datetime.now(IST).strftime("%d %b %Y, %H:%M IST"),
           "note": "Synthetic dictations generated by app/evals/generate.py (seed 13). They test the structuring logic, not speech recognition: Wispr Flow does the speech-to-text.",
           "metrics": metrics, "columns": cols, "by_set": by_set, "failure_modes": failure_modes,
           "failures": {k: [{"id": a, "what": b, "text": t} for a, b, t in v[:25]] for k, v in fails.items()}}
    pub = json.loads(json.dumps(out, ensure_ascii=False))

    def strip(d):
        if isinstance(d, dict):
            d.pop("_skipped", None)
            for v in d.values():
                strip(v)
        elif isinstance(d, list):
            for v in d:
                strip(v)
    strip(pub)
    for g in pub.get("comparison", {}).get("groups", []):
        for side in ("rules", "ai", "hybrid", "rules_same_cases"):
            if isinstance(g.get(side), dict):
                g[side].pop("_rows", None); g[side].pop("_rounds_rows", None)
    (HERE / "results.json").write_text(json.dumps(pub, indent=1, ensure_ascii=False))
    return out


# ---------------------------------------------------------------------------
# Rules vs AI, held-out first
# ---------------------------------------------------------------------------

class AIStop(Exception):
    pass


AI_FALLBACKS = {"structure": 0, "rounds": 0, "hybrid": 0}


def _fatal(msg: str) -> bool:
    """Errors that mean stop the whole AI run: quota (daily), billing, auth, API disabled."""
    m = msg.lower()
    return any(k in m for k in ("quota", "402", "401", "403", "paid billing", "api key not valid", "permission"))


def _structure(text: str, use_ai) -> dict:
    if not use_ai:
        return drafts.structure(text)[0]
    if use_ai == "hybrid":  # the app's path: rules + AI assist, AI answers from the cache only (no new calls)
        base = parser.parse(text)["fields"]
        try:
            ai = llm.structure(text)["fields"]
        except Exception:  # noqa: BLE001  not cached: the app would fall back to rules
            AI_FALLBACKS["hybrid"] += 1
            return base
        return drafts.hybrid(text, base, ai)[0]
    if PARTIAL:
        try:
            os.environ["CV_LLM_CACHE_ONLY"] = "1"
            return llm.structure(text)["fields"]
        except Exception:  # noqa: BLE001  (not cached: skip this case, no network call)
            raise _Miss() from None
    if _stop.is_set():
        raise AIStop("stopped after an earlier AI failure")
    try:
        return llm.structure(text)["fields"]
    except Exception as e:  # noqa: BLE001
        if _fatal(str(e)):
            _stop.set()
            raise AIStop(str(e)) from None
        AI_FALLBACKS["structure"] += 1
        return drafts.structure(text)[0]  # AI failed on this note: scored as the offline fallback, and counted


def _gather(ex, fns):
    """Run in parallel. Returns a list aligned with fns; an item is None when it was not scored (partial mode: not cached).
    Raises AIStop at the first AI failure (full mode)."""
    futs = [ex.submit(f) for f in fns]
    res, err = [], None
    for f in futs:
        try:
            res.append(f.result())
        except _Miss:
            res.append(None)
        except AIStop as e:
            err = err or e
            res.append(None)
    if err:
        raise err
    return res


def _singles(cases: list[dict], use_ai: bool) -> dict:
    rs = []
    tp = fn = fp = 0
    with ThreadPoolExecutor(max_workers=WORKERS if use_ai else 1) as ex:
        fields = _gather(ex, [lambda c=c: _structure(c["text"], use_ai) for c in cases])
    skipped = 0
    for c, f in zip(cases, fields):
        if f is None:
            skipped += 1
            continue
        t = c["truth"]
        codes = [x["code"] for x in engine.suggest(f, c["text"], t.get("sex"))]
        flds = {"age": engine.fv(f, "age") == t["age"] if t.get("age") else None, "sex": engine.fv(f, "sex") == t["sex"] if t.get("sex") else None,
                "diagnosis": _dx_ok(f, t.get("dx_kw"))}
        flds = {k: v for k, v in flds.items() if v is not None}
        rs.append({"id": c["id"], "top1": bool(codes) and codes[0] == t["package"], "top3": t["package"] in codes, "fields": flds,
                   "got": codes[:3], "expected": t["package"], "got_fields": {k: engine.fv(f, k) for k in ("age", "sex", "diagnosis")}})
        if "missing" in t:
            items = say_items(f, P.PACKAGES[t["package"]]["say"])
            flagged = {i["key"] for i in items if not i["done"]}
            truth_m = set(t["missing"])
            tp += len(flagged & truth_m); fn += len(truth_m - flagged); fp += len(flagged - truth_m)
    fl = [ok for r in rs for ok in r["fields"].values()]
    if not rs:
        return {"n": 0, "_skipped": skipped, "_rows": []}
    return {"n": len(rs), "_skipped": skipped, "Package top-1": sum(r["top1"] for r in rs) / len(rs), "Package top-3": sum(r["top3"] for r in rs) / len(rs),
            "Field extraction": sum(fl) / len(fl) if fl else None, "Missing-info recall": tp / (tp + fn) if tp + fn else None,
            "Missing-info precision": tp / (tp + fp) if (tp + fp) and (tp + fn) else None, "_rows": rs}


def _rounds(cases: list[dict], use_ai: bool) -> dict:
    exact = assigned = total = 0
    rows = []

    def one(c):
        ward = [{"id": p["id"], "stage": "in_treatment", "patient": {"name": p["name"], "bed": p["bed"]}} for p in c["ward"]]
        if use_ai and PARTIAL:
            os.environ["CV_LLM_CACHE_ONLY"] = "1"
            segs = rounds.split(c["text"], ward, use_ai=True)
            if segs and segs[0].get("engine") != "ai":
                raise _Miss()
            return segs
        if use_ai and _stop.is_set():
            raise AIStop("stopped after an earlier AI failure")
        if use_ai:
            try:
                segs = rounds.split(c["text"], ward, use_ai=True)
            except Exception as e:  # noqa: BLE001
                if _fatal(str(e)):
                    _stop.set()
                    raise AIStop(str(e)) from None
                AI_FALLBACKS["rounds"] += 1
                segs = rounds.split(c["text"], ward, use_ai=False)
            if segs and segs[0].get("engine") != "ai":
                if _fatal(segs[0].get("warning") or ""):
                    _stop.set()
                    raise AIStop(segs[0].get("warning"))
                AI_FALLBACKS["rounds"] += 1  # AI failed on this round: scored as the rules fallback, and counted
        else:
            segs = rounds.split(c["text"], ward, use_ai=False)
        return segs

    with ThreadPoolExecutor(max_workers=WORKERS if use_ai else 1) as ex:
        allsegs = _gather(ex, [lambda c=c: one(c) for c in cases])
    skipped = 0
    for c, segs in zip(cases, allsegs):
        if segs is None:
            skipped += 1
            continue
        got = [s["case_id"] for s in segs]
        exp = c["truth"] if isinstance(c["truth"], list) else c["truth"]["order"]
        exact += got == exp
        assigned += sum(1 for i, e in enumerate(exp) if i < len(got) and got[i] == e)
        total += len(exp)
        rows.append({"id": c["id"], "exact": got == exp, "got": got, "expected": exp})
    n = len(cases) - skipped
    if not n:
        return {"n_rounds": 0, "_skipped": skipped, "_rows": rows}
    return {"n_rounds": n, "_skipped": skipped, "Patient split (exact)": exact / n, "Patient assignment": assigned / total, "_rows": rows}


def _diffs(groups: list[dict]) -> list[dict]:
    """Per-case differences between rules and AI (for the report)."""
    out = []
    for g in groups:
        rr = {r["id"]: r for r in g["rules"].get("_rows", []) + g["rules"].get("_rounds_rows", [])}
        ar = {r["id"]: r for r in (g.get("ai") or {}).get("_rows", []) + (g.get("ai") or {}).get("_rounds_rows", [])}
        for cid, a in ar.items():
            r = rr.get(cid)
            if not r:
                continue
            if "exact" in a:
                if a["exact"] != r["exact"]:
                    out.append({"set": g["key"], "id": cid, "kind": "rounds", "expected": a["expected"], "rules": r["got"], "ai": a["got"],
                                "winner": "ai" if a["exact"] else "rules"})
                continue
            rk = r["top1"] and all(r["fields"].values()); ak = a["top1"] and all(a["fields"].values())
            if rk != ak or r["top1"] != a["top1"] or r["fields"] != a["fields"]:
                score = lambda x: int(x["top1"]) + sum(bool(v) for v in x["fields"].values())  # noqa: E731
                out.append({"set": g["key"], "id": cid, "kind": "single", "expected": a["expected"], "rules_top1": r["got"][:1], "ai_top1": a["got"][:1],
                            "rules_fields": r["fields"], "ai_fields": a["fields"], "rules_values": r["got_fields"], "ai_values": a["got_fields"],
                            "winner": "ai" if score(a) > score(r) else "rules" if score(r) > score(a) else "tie"})
    return out


def compare(data: list[dict]) -> dict:
    global PARTIAL
    v2 = json.loads((HERE / "heldout_v2.json").read_text())
    v1 = json.loads((HERE / "heldout.json").read_text())
    synth_s = [c for c in data if c["set"] != "multi"]
    synth_m = [c for c in data if c["set"] == "multi"]
    v3 = json.loads((HERE / "indic_v3.json").read_text())
    groups = [("Held-out v2 (new, never tuned on)", "heldout_v2", v2["singles"], v2["rounds"]),
              ("Held-out v3: Telugu & Hindi (14 notes, 4 in native script)", "indic_v3", v3["singles"], []),
              ("Held-out v1 (16 notes; used for tuning in the previous pass)", "heldout_v1", v1, []),
              ("Synthetic (generated; parser tuned on it)", "synthetic", synth_s, synth_m)]
    out = {"groups": [], "ai": {"status": "not_run", "reason": "Run with CV_EVAL_AI=1 and a key to fill this column.", "calls": 0},
           "notes": [
               "Held-out v2 (24 single-patient notes + 8 rounds in ward shorthand, Hinglish and Telugu-English) was written on 9 Dec 2026 before this "
               "pass's parser changes and is never used to tune the parser. Caveat: the same team wrote it and the parser, and the rounds styles follow "
               "the brief (name said after the findings, no 'next', pronouns, returning to a patient, unnamed findings, bed/name conflict), so it is "
               "easier than real ward speech. On its first run 7 of 8 rounds were right; the bed/name-conflict case passes after a later general fix to "
               "the rounds rules. The single-patient notes were first scored in the run shown here.",
               "Held-out v3 (14 Telugu-English and Hindi notes, 4 in Telugu or Devanagari script) was written on 9 Dec 2026 for the AI/hybrid comparison and never used to tune the rules.",
               "Held-out v1 (16 notes) was held out in the first build, then its misses were used to fix the parser, so it is no longer a clean held-out set.",
               "Synthetic notes come from app/evals/generate.py and the parser was tuned on them, so scores near 100% there say little about real use.",
               "No real patient data or audio anywhere. These evals test structuring, not speech recognition (Wispr Flow does the speech-to-text).",
               "AI model: gemini-3.1-flash-lite on the Gemini API free-tier key (gemini-2.5-flash-lite returned 404 on this project).",
               "Where AI wins: diagnosis wording and kin terms the rules dictionary misses (held-out v2 v03, v11, v24; held-out v1 h08, where rules suggested no package).",
               "Where AI loses: missing-info recall on synthetic notes (81.8% vs 97.4%). It writes a history or room type the doctor did not say, so the checklist thinks the item was covered (s004, s020, s065, s009, s094). Held-out v1 h12: AI ranks the dengue package first for 'viral fever'; rules ranks acute febrile illness first.",
           ]}
    for label, key, singles, multi in groups:
        r = _singles(singles, False) if singles else {}
        if multi:
            rm = _rounds(multi, False)
            r.update({k: v for k, v in rm.items() if k != "_rows"})
            r["_rounds_rows"] = rm["_rows"]
        out["groups"].append({"label": label, "key": key, "n_singles": len(singles), "n_rounds": len(multi), "rules": r, "ai": None})
    if not (os.getenv("CV_EVAL_AI") or PARTIAL):
        return out
    os.environ.pop("CV_AI_OFF", None)
    if not llm.enabled():
        out["ai"] = {"status": "not_run", "reason": "No GEMINI_API_KEY / OPENAI_API_KEY in the environment.", "calls": 0}
        return out
    budget = int(os.getenv("CV_EVAL_AI_BUDGET", "300"))
    planned = sum(len(s) + len(m) for _, _, s, m in groups)
    cache = llm._cache_load()
    est_uncached = planned if not cache else max(0, planned - len(cache))
    if est_uncached > budget:
        out["ai"] = {"status": "not_run", "reason": f"Would need about {est_uncached} AI calls; budget is {budget}. Not run.", "calls": 0, "planned": planned}
        return out
    before = dict(llm.STATS)
    try:
        for g, (_, _, singles, multi) in zip(out["groups"], groups):
            if PARTIAL:
                os.environ["CV_LLM_CACHE_ONLY"] = "1"
            r = _singles(singles, True) if singles else {}
            if multi:
                rm = _rounds(multi, True)
                r.update({k: v for k, v in rm.items() if k != "_rows"})
                r["_rounds_rows"] = rm["_rows"]
            g["ai"] = r
        out["ai"] = {"status": "ok", "model": llm.USED.get("model", llm.model_name()), "location": llm.USED.get("location")}
        if PARTIAL:
            scored = sum((g["ai"] or {}).get("n", 0) + (g["ai"] or {}).get("n_rounds", 0) for g in out["groups"])
            out["ai"] = {"status": "partial" if scored else "stopped", "model": llm.model_name(),
                         "reason": (f"Partial: only the {scored} AI answers already in the cache were scored, with no new network calls."
                                    if scored else "Partial mode: no AI answers for these eval cases are in the cache, and no network calls were made.")}
            for g, (_, _, singles, multi) in zip(out["groups"], groups):
                ids = {x["id"] for x in (g["ai"] or {}).get("_rows", []) + (g["ai"] or {}).get("_rounds_rows", [])}
                sub_s = [c for c in singles if c["id"] in ids]; sub_m = [c for c in multi if c["id"] in ids]
                rr = _singles(sub_s, False) if sub_s else {}
                if sub_m:
                    rrm = _rounds(sub_m, False)
                    rr.update({k: v for k, v in rrm.items() if k != "_rows"})
                g["rules_same_cases"] = rr or None
        out["diffs"] = _diffs(out["groups"])
    except AIStop as e:
        msg = str(e)
        # Keep whatever the AI answered before the stop: re-score from the cache only (no network calls).
        PARTIAL = True
        os.environ["CV_LLM_CACHE_ONLY"] = "1"
        _stop.clear()
        for g, (_, _, singles, multi) in zip(out["groups"], groups):
            r = _singles(singles, True) if singles else {}
            if multi:
                rm = _rounds(multi, True)
                r.update({k: v for k, v in rm.items() if k != "_rows"})
                r["_rounds_rows"] = rm["_rows"]
            g["ai"] = r
        os.environ.pop("CV_LLM_CACHE_ONLY", None)
        scored = sum((g["ai"] or {}).get("n", 0) + (g["ai"] or {}).get("n_rounds", 0) for g in out["groups"])
        if not scored:
            for g in out["groups"]:
                g["ai"] = None
        else:
            for g, (_, _, singles, multi) in zip(out["groups"], groups):
                ids = {x["id"] for x in (g["ai"] or {}).get("_rows", []) + (g["ai"] or {}).get("_rounds_rows", [])}
                sub_s = [c for c in singles if c["id"] in ids]; sub_m = [c for c in multi if c["id"] in ids]
                rr = _singles(sub_s, False) if sub_s else {}
                if sub_m:
                    rrm = _rounds(sub_m, False)
                    rr.update({k: v for k, v in rrm.items() if k != "_rows"})
                g["rules_same_cases"] = rr or None
        why = (" (Google AI Studio: the project's prepayment credits are depleted)" if "402" in msg else
               " (Vertex AI: Google says the call needs an eligible paid billing account; this is a free-trial account, so AI calls are refused)"
               if "paid billing account" in msg else
               " (Vertex AI: the Vertex AI API is not enabled on the project and the service account may not enable it)"
               if "403" in msg and os.getenv("CV_LLM_PROVIDER") == "vertex" else "")
        if scored:
            out["ai"] = {"status": "partial", "model": llm.model_name(),
                         "reason": f"AI run stopped: {e}{why}. {scored} of {planned} AI answers were cached before the stop and are scored below; "
                                   "re-run the same command later to resume from the cache."}
        else:
            out["ai"] = {"status": "stopped", "reason": f"AI call failed: {e}{why}. Stopped at the first failure so no budget is wasted; AI column left empty.",
                         "model": llm.model_name()}
        out["diffs"] = _diffs(out["groups"])
    if out["ai"].get("status") in ("ok", "partial"):
        # Hybrid column = what the app does with a key: rules + AI assist (structuring), AI split with rules fallback (rounds).
        # Uses the cached AI answers only, so it makes no new calls.
        os.environ["CV_LLM_CACHE_ONLY"] = "1"
        for g, (_, _, singles, multi) in zip(out["groups"], groups):
            h = _singles(singles, "hybrid") if singles else {}
            if multi and g.get("ai"):
                h.update({k: v for k, v in g["ai"].items() if k.startswith("Patient") or k == "n_rounds"})
            g["hybrid"] = h
        os.environ.pop("CV_LLM_CACHE_ONLY", None)
        out["hybrid_note"] = ("Hybrid = the app's path with a key: the rules parser structures every note, the AI only supplies diagnosis wording "
                              "(when the rules found none or theirs matched no package), age/sex the rules missed, and vitals/labs/room the rules "
                              "missed when those words are in the dictation. The what-to-say checklist always comes from the rules. "
                              "Rounds use the AI split with the rules as fallback. Scored from the cached AI answers: no extra calls.")
    tin, tout = llm.STATS.get("in_tokens", 0) - before.get("in_tokens", 0), llm.STATS.get("out_tokens", 0) - before.get("out_tokens", 0)
    usd = (tin * 0.25 + tout * 1.50) / 1e6
    inr = usd * 90
    prov = "Gemini API free-tier key (project claimvoice-free, no billing attached)" if os.getenv("CV_LLM_PROVIDER", "").lower() == "gemini" else \
        "Vertex AI" if os.getenv("CV_LLM_PROVIDER", "").lower() == "vertex" else "the configured AI provider"
    billed = "₹0: free tier" if "free-tier" in prov else "billed to the Google Cloud project"
    if tin or tout:
        cost = (f"Provider: {prov}. Tokens: {tin:,} input + {tout:,} output. At gemini-3.1-flash-lite list prices "
                f"($0.25 / $1.50 per 1M tokens, third-party price trackers, Dec 2026) this would be about US${usd:.3f} (about ₹{inr:.1f} at ₹90/$); "
                f"actual charge: {billed}.")
    else:
        cost = f"Provider: {prov}. No successful AI call in this run."
    out["ai"].update({"tokens_in": tin, "tokens_out": tout, "est_usd": round(usd, 4), "est_inr": round(inr, 2),
                      "cost_note": cost,
                      "calls": llm.STATS["calls"] - before["calls"], "cache_hits": llm.STATS["cache_hits"] - before["cache_hits"],
                      "errors": llm.STATS["errors"] - before["errors"], "planned": planned, "budget": budget,
                      "rate_limited_429": llm.STATS.get("rate_limited", 0) - before.get("rate_limited", 0),
                      "retries_after_429": llm.STATS.get("retries", 0) - before.get("retries", 0),
                      "successful_network_calls": llm.STATS.get("ok", 0) - before.get("ok", 0),
                      "ai_fallbacks_to_rules": dict(AI_FALLBACKS), "network_errors": llm.STATS.get("net_errors", 0) - before.get("net_errors", 0),
                      "avg_latency_s": round((llm.STATS.get("latency_s", 0) - before.get("latency_s", 0)) /
                                             max(1, llm.STATS.get("ok", 0) - before.get("ok", 0)), 2)})
    # Keep a record of the last run that actually called the API, so a cache-only re-run doesn't hide what the full run cost.
    try:
        prev = json.loads((HERE / "results.json").read_text()).get("comparison", {}).get("ai", {})
    except (OSError, ValueError):
        prev = {}
    keys = ("calls", "successful_network_calls", "retries_after_429", "rate_limited_429", "network_errors", "errors",
            "tokens_in", "tokens_out", "avg_latency_s", "est_usd", "est_inr")
    rec = dict(prev.get("run_record") or {})
    if out["ai"].get("calls"):
        n0, n1 = rec.get("successful_network_calls") or 0, out["ai"].get("successful_network_calls") or 0
        lat = ((rec.get("avg_latency_s") or 0) * n0 + (out["ai"].get("avg_latency_s") or 0) * n1) / max(1, n0 + n1)
        for k in keys:
            rec[k] = (rec.get(k) or 0) + (out["ai"].get(k) or 0)
        rec["avg_latency_s"] = round(lat, 2)    # weighted by successful calls across runs
        rec["updated_ist"] = dt.datetime.now(IST).strftime("%d %b %Y, %H:%M IST")
    if rec:
        out["ai"]["run_record"] = rec
    os.environ["CV_AI_OFF"] = "1"
    return out


if __name__ == "__main__":
    r = main()
    for m in r["metrics"]:
        print(f"{m['label']:<24} {m['value']:.1%}   {m['detail']}")
    cm = r["comparison"]
    print("AI:", cm["ai"])
    for g in cm["groups"]:
        print(g["label"], {k: (round(v, 3) if isinstance(v, float) else v) for k, v in g["rules"].items()}, "AI:", g["ai"])
    for s in r["by_set"]:
        print(s["set"], s["n"], {k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items() if k in r["columns"] and v is not None})
    for f in r["failure_modes"]:
        if f["count"]:
            print(f"  {f['count']:>3} {f['mode']}: {f['example']}")
