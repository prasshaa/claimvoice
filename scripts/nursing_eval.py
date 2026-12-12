"""Ward-nurse robustness: dictation set (dev/held-out), "what's waiting on me" / "next task" commands per role, and a nurse-role fuzz.
Usage: start the app on a throw-away DATA_DIR with CV_AI_OFF=1 (rules path = the floor), then
    python scripts/nursing_eval.py http://localhost:3400 out.json [--heldout]
A failure = a 5xx, a request over 8 s, an unclear error, a nurse action that should be refused but isn't, or a dictation that misses what the nurse meant."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].startswith("http") else "http://localhost:3400"
OUT = next((a for a in sys.argv[2:] if a.endswith(".json")), None)
HELD = "--heldout" in sys.argv
ROOT = Path(__file__).resolve().parent.parent
cl = httpx.Client(base_url=BASE, timeout=30)
tok = lambda u: {"Authorization": "Bearer " + cl.post("/api/login", json={"username": u, "password": "demo123"}).json()["token"]}  # noqa: E731
NU, DR, DK, AD = tok("sister.lakshmi"), tok("dr.rao"), tok("swathi"), tok("admin")
plain = lambda j: isinstance(j, dict) and isinstance(j.get("detail"), str) and len(j["detail"]) > 8  # noqa: E731


def check(it):
    body = {"text": it["text"]}
    if it.get("page_case"):
        body["case_id"] = it["page_case"]
    t0 = time.time()
    r = cl.post("/api/nursing/parse", headers=NU, json=body)
    dt = time.time() - t0
    e, fails = it["expect"], []
    if r.status_code >= 500:
        return [f"HTTP {r.status_code}"], dt
    if dt > 8:
        fails.append(f"slow {dt:.1f}s")
    if e == "status400":
        if r.status_code != 400 or not plain(r.json()):
            fails.append(f"expected a plain 400, got {r.status_code}")
        return fails, dt
    if r.status_code != 200:
        return [f"HTTP {r.status_code}: {r.text[:100]}"], dt
    items = r.json()["items"]
    if len(items) != len(e):
        return [f"{len(items)} parts≠{len(e)}"], dt
    for k, (got, want) in enumerate(zip(items, e), 1):
        p = f"part{k}: " if len(e) > 1 else ""
        if got["case_id"] != want["case"]:
            fails.append(f"{p}patient {got['case_id']}≠{want['case']}")
        for key, val in (want.get("vitals") or {}).items():
            if got["vitals"].get(key) != val:
                fails.append(f"{p}{key} {got['vitals'].get(key)}≠{val}")
        for key in want.get("no_vitals", []):
            if key in got["vitals"]:
                fails.append(f"{p}{key} should have been dropped, got {got['vitals'][key]}")
        names = " ".join(m["drug"].lower() for m in got["meds"])
        for m in want.get("meds", []):
            if m not in names:
                fails.append(f"{p}medicine '{m}' missing (got {names or 'none'})")
        for m, st in (want.get("med_status") or {}).items():
            if not any(m in x["drug"].lower() and x["status"] == st for x in got["meds"]):
                fails.append(f"{p}{m} not {st}")
        if want.get("notes") and not got["notes"]:
            fails.append(f"{p}note missing")
        if "flags" in want and sorted({f["vital"] for f in got["flags"]}) != sorted(want["flags"]):
            fails.append(f"{p}flags {sorted({f['vital'] for f in got['flags']})}≠{sorted(want['flags'])}")
        if want.get("critical") and not any(f["level"] == "critical" for f in got["flags"]):
            fails.append(f"{p}not marked critical")
        if want.get("corrections") and not got["corrections"]:
            fails.append(f"{p}correction not shown")
        if want.get("has_o2") and not got["vitals"].get("o2"):
            fails.append(f"{p}oxygen not captured")
        if want["case"] is None and got["confidence"] != "low":
            fails.append(f"{p}no patient heard but confidence {got['confidence']}")
    return fails, dt


def dictations():
    data = json.loads((ROOT / "app/evals" / ("nursing_heldout.json" if HELD else "nursing.json")).read_text())["items"]
    res = []
    for it in data:
        f, dt = check(it)
        res.append({"id": it["id"], "cat": it["cat"], "text": it["text"], "ok": not f, "fails": f, "s": round(dt, 2)})
        print(("PASS " if not f else "FAIL ") + it["id"], it["cat"], f"{dt:.2f}s", "; ".join(f)[:170])
    return res


CMDS = [  # (phrase, expected intent)
    ("what's waiting on me", "pending"), ("whats waiting on me", "pending"), ("what is waiting on me", "pending"), ("what do I have to do today", "pending"),
    ("what's pending today", "pending"), ("aaj kya pending hai", "pending"), ("mere liye kya baaki hai", "pending"), ("show my tasks", "pending"),
    ("next task", "next_task"), ("my next task", "next_task"), ("what should I do next", "next_task"), ("agla kaam", "next_task"), ("next job please", "next_task"),
]


def commands():
    res = []
    for role, h in (("doctor", DR), ("desk", DK), ("nurse", NU)):
        for phrase, want in CMDS:
            r = cl.post("/api/command", headers=h, json={"text": phrase, "route": "#/"})
            j = r.json() if r.status_code == 200 else {}
            ok = r.status_code == 200 and j.get("intent") == want and bool(j.get("items"))
            res.append({"role": role, "text": phrase, "want": want, "got": j.get("intent"), "items": len(j.get("items") or []), "ok": ok})
            if not ok:
                print("FAIL command", role, phrase, "→", j.get("intent"), len(j.get("items") or []))
    return res


ODD = ["", " ", "x" * 20000, "<script>alert(1)</script>", "😀🙏 నమస్తే नमस्ते", "' OR 1=1 --", "\u0000\n\t", "null", "temp 98.6 " * 400]


def fuzz():
    """Nurse token against every POST: charting endpoints must never 5xx; everything else must refuse in a plain sentence and change nothing."""
    spec = cl.get("/openapi.json").json()
    probs, n = [], 0
    for path, ops in spec["paths"].items():
        if "post" not in ops or path in ("/api/login", "/api/logout", "/api/demo/reset"):
            continue
        p = path.replace("{cid}", "c2").replace("{id}", "c2")
        allowed = p.startswith(("/api/nursing/", "/api/command", "/api/structure"))
        bodies = [{"text": s, "case_id": "c2", "entries": [{"case_id": "c2", "vitals": {"pulse": s}, "notes": [s]}], "kind": "note"} for s in ODD] + [{}, {"entries": []}, {"entries": [{"case_id": "zz"}]}, {"text": 5}]
        for b in bodies:
            r = cl.post(p, headers=NU, json=b); n += 1
            try:
                j = r.json()
            except Exception:
                j = None
            if r.status_code >= 500:
                probs.append(f"{p} → HTTP {r.status_code}")
            elif not allowed and r.status_code != 403 and r.status_code != 422 and r.status_code != 404:
                probs.append(f"{p} → nurse got {r.status_code} (should be refused)")
            elif not allowed and r.status_code == 403 and not plain(j):
                probs.append(f"{p} → refusal not a plain sentence")
    return n, sorted(set(probs))


if __name__ == "__main__":
    d = dictations()
    out = {"dictations": d, "ok": sum(x["ok"] for x in d), "n": len(d)}
    print(f"\ndictations: {out['ok']}/{out['n']}")
    if not HELD:
        c = commands(); out["commands"] = c; print(f"commands: {sum(x['ok'] for x in c)}/{len(c)}")
        n, probs = fuzz(); out["fuzz"] = {"requests": n, "problems": probs}; print(f"nurse fuzz: {n} requests, {len(probs)} problems", *probs[:10], sep="\n  ")
    if OUT:
        Path(OUT).write_text(json.dumps(out, indent=1, ensure_ascii=False))
