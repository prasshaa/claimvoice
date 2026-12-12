"""Off-script robustness run: the adversarial dictation set + endpoint fuzz + double-clicks, against a running app.

Usage (start the app on a throw-away DATA_DIR first; CV_AI_OFF=1 measures the rules path):
    python scripts/robustness.py http://localhost:3400 out.json [--heldout] [--no-fuzz]
Counts as a failure: any 5xx, a request over 8 s ("hang"), a 4xx whose message isn't a plain sentence ("confusing"),
or a dictation whose structured result misses what the doctor meant (expectations in app/evals/adversarial*.json).
"""
from __future__ import annotations

import json
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].startswith("http") else "http://localhost:3400"
OUT = next((a for a in sys.argv[2:] if a.endswith(".json")), None)
HELD = "--heldout" in sys.argv
FUZZ = "--no-fuzz" not in sys.argv
ROOT = Path(__file__).resolve().parent.parent
HANG_S = 8.0
cl = httpx.Client(base_url=BASE, timeout=30)


def tok(u):
    return {"Authorization": "Bearer " + cl.post("/api/login", json={"username": u, "password": "demo123"}).json()["token"]}


A, DK, DR = tok("admin"), tok("swathi"), tok("dr.rao")


def reset():
    r = cl.post("/api/demo/reset", headers=A, json={})
    assert r.status_code == 200, r.text


def call(method, path, h=A, **kw):
    t0 = time.time()
    try:
        r = cl.request(method, path, headers=h, **kw)
        dt = time.time() - t0
        try:
            j = r.json()
        except Exception:
            j = None
        return r.status_code, j, dt, None
    except Exception as e:  # noqa: BLE001  (timeout / connection drop = hang/crash)
        return None, None, time.time() - t0, type(e).__name__


def plain(j):
    return isinstance(j, dict) and isinstance(j.get("detail"), str) and len(j["detail"]) > 8


def fv(f, k):
    return (f.get(k) or {}).get("value")


def check_item(it):
    e, kind, text = it["expect"], it["kind"], it["text"]
    if kind in ("enhancement", "query", "discharge", "note"):
        reset()
    if kind == "rounds":
        st, j, dt, err = call("POST", "/api/rounds/split", DR, json={"text": text, "doctor": "rao"})
    else:
        path = {"preauth": "preauth", "enhancement": "enhancement", "query": "query/reply", "discharge": "discharge", "note": "notes"}[kind]
        st, j, dt, err = call("POST", f"/api/cases/{it['case']}/{path}", A, json={"text": text})
    fails = []
    if err or st is None:
        fails.append(f"crash/hang: {err}")
    elif st >= 500:
        fails.append(f"HTTP {st}")
    if dt > HANG_S:
        fails.append(f"slow {dt:.1f}s")
    if fails:
        return fails, st, dt
    if "status" in e:
        if st not in e["status"]:
            fails.append(f"expected {e['status']}, got {st}")
        elif st >= 400 and not plain(j):
            fails.append("unclear error message")
        return fails, st, dt
    if st >= 400:
        if e.get("graceful") and plain(j):
            return fails, st, dt
        return [f"HTTP {st}: {(j or {}).get('detail') if isinstance(j, dict) else j}"], st, dt
    if kind == "preauth":
        f = j["case"]["preauth"]["fields"]
        v = fv(f, "vitals") or {}
        dx = (fv(f, "diagnosis") or "").lower()
        if "age" in e and fv(f, "age") != e["age"]: fails.append(f"age {fv(f, 'age')}≠{e['age']}")
        if "sex" in e and fv(f, "sex") != e["sex"]: fails.append(f"sex {fv(f, 'sex')}≠{e['sex']}")
        if "dx" in e and e["dx"] not in dx: fails.append(f"dx '{dx}'∌{e['dx']}")
        if e.get("no_dx") and dx: fails.append(f"invented dx '{dx}'")
        if "pkg" in e and (j.get("package") or {}).get("code") not in e["pkg"]: fails.append(f"pkg {(j.get('package') or {}).get('code')}∉{e['pkg']}")
        if "los" in e and fv(f, "los_days") != e["los"]: fails.append(f"los {fv(f, 'los_days')}≠{e['los']}")
        if "room" in e and e["room"] not in (fv(f, "room_type") or "").lower(): fails.append(f"room {fv(f, 'room_type')}∌{e['room']}")
        if "bp" in e and v.get("bp") != e["bp"]: fails.append(f"bp {v.get('bp')}≠{e['bp']}")
        if "pulse" in e and v.get("pulse") != e["pulse"]: fails.append(f"pulse {v.get('pulse')}≠{e['pulse']}")
        if "spo2" in e and v.get("spo2") != e["spo2"]: fails.append(f"spo2 {v.get('spo2')}≠{e['spo2']}")
    elif kind == "rounds":
        segs = j["segments"]
        got = [s["case_id"] for s in segs if s["case_id"]]
        if "cases" in e and got != e["cases"]: fails.append(f"assigned {got}≠{e['cases']}")
        if "n" in e and len(segs) != e["n"]: fails.append(f"{len(segs)} parts≠{e['n']}")
        if "assigned" in e and len(got) != e["assigned"]: fails.append(f"assigned {len(got)}≠{e['assigned']}")
    elif kind == "enhancement":
        en = j["case"]["enhancements"][-1]
        if "days" in e and en["extra_days"] != e["days"]: fails.append(f"days {en['extra_days']}≠{e['days']}")
    elif kind == "note":
        n = j["case"]["notes"][-1]
        if "note_has" in e and e["note_has"] not in (n.get("vitals", "") + n.get("labs", "")): fails.append(f"note vitals '{n.get('vitals')}'")
    return fails, st, dt


def dictation_set():
    data = json.loads((ROOT / "app/evals" / ("adversarial_heldout.json" if HELD else "adversarial.json")).read_text())["items"]
    reset()
    res = []
    for it in data:
        fails, st, dt = check_item(it)
        res.append({"id": it["id"], "cat": it["cat"], "kind": it["kind"], "ok": not fails, "fails": fails, "status": st, "s": round(dt, 2)})
        print(("PASS " if not fails else "FAIL ") + it["id"], it["cat"], it["kind"], st, f"{dt:.2f}s", "; ".join(fails)[:160])
    return res


# --------------------------------------------------------------------------- fuzz
ODD_STR = ["", " ", "x" * 20000, "<script>alert(1)</script>", "😀🙏 నమస్తే नमस्ते", "' OR 1=1 --", "\u0000\n\t", "null"]
ODD_NUM = [-1, 0, 10 ** 12, "abc", None, 3.7]


def _resolve(schema, comps):
    if "$ref" in schema:
        return comps[schema["$ref"].split("/")[-1]]
    return schema


def _ftype(prop):
    if "anyOf" in prop:
        ts = [p.get("type") for p in prop["anyOf"] if p.get("type") != "null"]
        return ts[0] if ts else "string"
    return prop.get("type", "string")


def fuzz():
    spec = cl.get("/openapi.json").json()
    comps = spec.get("components", {}).get("schemas", {})
    probs, n = [], 0
    for path, ops in spec["paths"].items():
        if not path.startswith("/api/") or path in ("/api/demo/reset", "/api/logout"):
            continue
        for method, op in ops.items():
            if method not in ("post", "delete", "get"):
                continue
            ids = ["c2", "nope", "c9"] if "{cid}" in path else [None]
            for cid in ids:
                p = path.replace("{cid}", cid or "")
                for k in ("{did}", "{qid}", "{iid}", "{kind}"):
                    p = p.replace(k, "zz")
                bodies = [None]
                rb = (((op.get("requestBody") or {}).get("content") or {}).get("application/json") or {}).get("schema")
                if rb:
                    sch = _resolve(rb, comps)
                    props = sch.get("properties", {})
                    bodies = [{}, [], "notjson"]
                    for fname, prop in props.items():
                        t = _ftype(prop)
                        vals = ODD_NUM if t in ("integer", "number") else ([[], [{}], "x"] if t == "array" else ([1, "yes"] if t == "boolean" else ODD_STR))
                        for v in vals:
                            bodies.append({fname: v, **{k: {"string": "hello", "integer": 40, "number": 1, "boolean": True, "array": []}.get(_ftype(pp)) for k, pp in props.items() if k != fname and k in sch.get("required", [])}})
                for b in bodies:
                    n += 1
                    kw = {} if b is None else ({"content": b} if isinstance(b, str) else {"json": b})
                    st, j, dt, err = call(method.upper(), p, A, **kw)
                    bad = None
                    if err or st is None: bad = f"crash {err}"
                    elif st >= 500: bad = f"HTTP {st}"
                    elif dt > HANG_S: bad = f"slow {dt:.1f}s"
                    elif 400 <= st < 500 and not plain(j): bad = f"unclear {st}: {str(j)[:80]}"
                    if bad:
                        probs.append({"route": f"{method.upper()} {path}", "cid": cid, "body": str(b)[:80], "problem": bad})
            if method == "post" and ("{cid}" in path):
                reset()   # keep the demo state sane for the next route
    return n, probs


def double_clicks():
    """Two identical requests at the same moment (a double-click). Must not 500 or create duplicates."""
    reset()
    probs = []
    png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    scen = [
        ("rounds save", "POST", "/api/rounds/save", DR, {"segments": [{"case_id": "c2", "text": "SpO2 94 on 2 litres", "intent": "note"}]},
         lambda: len(cl.get("/api/cases/c2", headers=A).json()["case"]["notes"])),
        ("enhancement", "POST", "/api/cases/c2/enhancement", DR, {"text": "2 more days HDU, SpO2 90"},
         lambda: len(cl.get("/api/cases/c2", headers=A).json()["case"]["enhancements"])),
        ("note", "POST", "/api/cases/c2/notes", DR, {"text": "afebrile, SpO2 95"},
         lambda: len(cl.get("/api/cases/c2", headers=A).json()["case"]["notes"])),
        ("send query reply", "POST", "/api/cases/c5/send", DK, {"action": "query_reply", "outcome": "approve"}, None),
        ("upload", "POST", "/api/cases/c1/documents/bed_photo", DK, {"name": "a.png", "data": png, "type": "image/png"}, None),
        ("register", "POST", "/api/cases", DK, {"name": "Double Click", "age": 40, "sex": "M", "bed": "Ward A / Bed 30", "doctor": "rao"},
         lambda: sum(c["patient"]["name"] == "Double Click" for c in cl.get("/api/cases", headers=A).json())),
        ("sign-off", "POST", "/api/cases/c1/signoff", DR, {"kind": "preauth", "name": "Dr. Ananya Rao", "reg_no": "TSMC/2011/04471", "pin": "1234"}, None),
        ("cancel registration", "POST", "/api/cases/c4/cancel", DK, {"reason": "patient left before pre-auth"}, None),
        ("undo", "POST", "/api/rounds/undo", DR, {}, None),
        ("reset", "POST", "/api/demo/reset", A, {}, lambda: len(cl.get("/api/cases", headers=A).json())),
    ]
    for name, m, p, h, body, count in scen:
        before = count() if count else None
        out = [None, None]
        def go(i):
            out[i] = call(m, p, h, json=body)
        ts = [threading.Thread(target=go, args=(i,)) for i in range(2)]
        [t.start() for t in ts]; [t.join() for t in ts]
        sts = [o[0] for o in out]
        bad = []
        if any(s is None or s >= 500 for s in sts): bad.append(f"statuses {sts}")
        if any(o[2] > HANG_S for o in out): bad.append("slow")
        if any(s and 400 <= s < 500 and not plain(o[1]) for s, o in zip(sts, out)): bad.append(f"unclear {[str(o[1])[:60] for o in out]}")
        if count:
            after = count()
            want = before if name == "reset" else before + 1
            if name == "reset":
                want = 9 + 0  # the demo ward
                if after != want: bad.append(f"{after} cases after reset")
            elif after != want and not (name in ("note", "rounds save") and after == before + 1):
                bad.append(f"count {before}→{after} (duplicate)")
        probs.append({"scenario": name, "statuses": sts, "ok": not bad, "problems": bad})
        print(("PASS " if not bad else "FAIL ") + "double-click " + name, sts, bad)
    return probs


def command_set():
    data = json.loads((ROOT / "app/evals" / ("commands_heldout.json" if HELD else "commands.json")).read_text())["items"]
    reset()
    out = []
    for it in data:
        h = DR if it["role"] == "doctor" else DK
        st, j, dt, err = call("POST", "/api/command", h, json={"text": it["text"], "route": "#/"})
        fails = []
        if err or st is None or st >= 500: fails.append(f"crash {st} {err}")
        elif st == 404: fails.append("no command bar")
        elif st >= 400: fails.append(f"HTTP {st}")
        else:
            if j.get("intent") != it["intent"]: fails.append(f"intent {j.get('intent')}≠{it['intent']}")
            if "case" in it and j.get("case_id") != it["case"]: fails.append(f"case {j.get('case_id')}≠{it['case']}")
            if "tab" in it and j.get("tab") != it["tab"]: fails.append(f"tab {j.get('tab')}≠{it['tab']}")
            if "page" in it and j.get("page") != it["page"]: fails.append(f"page {j.get('page')}≠{it['page']}")
            if not j.get("say"): fails.append("no spoken/visible answer")
        if dt > HANG_S: fails.append("slow")
        out.append({"id": it["id"], "ok": not fails, "fails": fails, "engine": (j or {}).get("engine") if isinstance(j, dict) else None})
        print(("PASS " if not fails else "FAIL ") + it["id"], repr(it["text"])[:50], "; ".join(fails))
    return out


def main():
    t0 = time.time()
    res = dictation_set()
    out = {"base": BASE, "set": "heldout" if HELD else "dev", "dictation": res}
    out["dictation_pass"] = sum(r["ok"] for r in res)
    out["dictation_total"] = len(res)
    out["crashes"] = sum(any(f.startswith(("HTTP 5", "crash")) for f in r["fails"]) for r in res)
    out["by_cat"] = {c: f"{sum(r['ok'] for r in res if r['cat'] == c)}/{sum(r['cat'] == c for r in res)}" for c in sorted({r['cat'] for r in res})}
    rs = sorted(r["s"] for r in res)
    out["latency_p50_s"], out["latency_max_s"] = rs[len(rs) // 2], rs[-1]
    cmds = command_set()
    out["commands_pass"], out["commands_total"] = sum(c["ok"] for c in cmds), len(cmds)
    out["commands"] = cmds
    if FUZZ:
        n, probs = fuzz()
        out["fuzz_requests"], out["fuzz_problems"] = n, probs
        out["fuzz_by_kind"] = dict(Counter(p["problem"].split(" ")[0] for p in probs))
        out["double_clicks"] = double_clicks()
    reset()
    out["reset_s"] = round(min(call("POST", "/api/demo/reset", A, json={})[2] for _ in range(3)), 2)
    out["elapsed_s"] = round(time.time() - t0, 1)
    print(json.dumps({k: v for k, v in out.items() if k not in ("dictation", "fuzz_problems", "double_clicks", "commands")}, indent=1))
    if FUZZ:
        for p in out["fuzz_problems"][:60]:
            print("  FUZZ", p)
        print("  fuzz problems total", len(out["fuzz_problems"]))
    if OUT:
        Path(OUT).write_text(json.dumps(out, indent=1, ensure_ascii=False))


main()
