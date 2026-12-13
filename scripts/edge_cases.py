"""Live-demo edge cases against a running app (rules-only or AI-down). Prints one line per case: status + the message the user sees.
Usage: python scripts/edge_cases.py http://localhost:3601
Pass = no 5xx, no traceback/stack text, and a plain-sentence message (or a clean result) for every case."""
import json, re, sys
import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3601"
cl = httpx.Client(base_url=BASE, timeout=30)
bad = []


def tok(u):
    return {"Authorization": "Bearer " + cl.post("/api/login", json={"username": u, "password": "demo123"}).json()["token"]}


H = {u: tok(u) for u in ("swathi", "dr.rao", "sister.lakshmi", "admin")}


def show(name, r, want=None):
    try:
        j = r.json()
    except Exception:
        j = r.text
    msg = j.get("detail") or j.get("message") or j.get("say") if isinstance(j, dict) else str(j)[:120]
    if isinstance(msg, list):
        msg = str(msg)[:140]
    ok = r.status_code < 500 and not re.search(r"Traceback|Internal Server|KeyError|TypeError|Exception", r.text)
    if want and r.status_code not in want:
        ok = False
    print(("PASS " if ok else "FAIL ") + f"{name:46s} {r.status_code}  {str(msg)[:110]}")
    if not ok:
        bad.append(name)
    return j


cl.post("/api/demo/reset", headers=H["admin"])
cases = cl.get("/api/cases", headers=H["swathi"]).json()
cases = cases["cases"] if isinstance(cases, dict) else cases
by = {c["patient"]["name"]: c for c in cases}
sb = next(c for n, c in by.items() if n.startswith("Suresh"))["id"]

# 1 empty / very short dictation
show("empty admission dictation", cl.post(f"/api/cases/{sb}/preauth", json={"text": "   "}, headers=H["dr.rao"]), (400,))
show("empty rounds", cl.post("/api/rounds/split", json={"text": "", "doctor": "dr.rao"}, headers=H["dr.rao"]), (400,))
show("empty nurse sweep", cl.post("/api/nursing/parse", json={"text": ""}, headers=H["sister.lakshmi"]), (400,))
show("empty command", cl.post("/api/command", json={"text": ""}, headers=H["dr.rao"]))
show("empty structure", cl.post("/api/structure", json={"kind": "note", "text": ""}, headers=H["swathi"]))
j = show("one-word nurse sweep 'ok'", cl.post("/api/nursing/parse", json={"text": "ok"}, headers=H["sister.lakshmi"]), (200,))
show("1-char admission 'a'", cl.post(f"/api/cases/{sb}/preauth", json={"text": "a"}, headers=H["dr.rao"]))
show("short rounds 'ok'", cl.post("/api/rounds/split", json={"text": "ok", "doctor": "dr.rao"}, headers=H["dr.rao"]), (200, 400))
cl.post("/api/demo/reset", headers=H["admin"])

# 2 Hinglish only
t = "mareez ko pet mein dard hai bukhar hai, appendix ka operation karna hai kal subah, ultrasound mein appendix soojan dikhi, TLC badha hua"
j = show("Hinglish-only admission note", cl.post(f"/api/cases/{sb}/preauth", json={"text": t}, headers=H["dr.rao"]), (200,))
if isinstance(j, dict):
    print("     package:", (j.get("package") or {}).get("code"), "| missing-info chips:", len(j.get("checklist") or j.get("missing") or []))
cl.post("/api/demo/reset", headers=H["admin"])
j = show("Hinglish-only nurse line", cl.post("/api/nursing/parse", json={"text": "bed 2 ka bukhar 101, nabz 104, BP 118/76, injection ceftriaxone diya, mareez theek hai"}, headers=H["sister.lakshmi"]), (200,))
if isinstance(j, dict):
    print("     items:", [(i.get("patient"), bool(i.get("vitals")), len(i.get("meds") or [])) for i in j.get("items", [])])

# 3 wrong patient / bed
for h, txt in (("dr.rao", "open bed 9"), ("dr.rao", "open Ramu Kumar"), ("sister.lakshmi", "chart bed 9: temp 99"), ("swathi", "reply to query for bed 9")):
    j = show(f"command '{txt}' as {h}", cl.post("/api/command", json={"text": txt}, headers=H[h]))
j = show("nurse sweep wrong bed 'Bed 9 Raju temp 99'", cl.post("/api/nursing/parse", json={"text": "Bed 9 Raju temp 99 pulse 80"}, headers=H["sister.lakshmi"]), (200,))
if isinstance(j, dict):
    print("     message:", j.get("message"), "| items:", [(i.get("case_id"), i.get("has_data")) for i in j.get("items", [])])
show("rounds with unknown name", cl.post("/api/rounds/split", json={"text": "Bed 9 Raju fever settled, plan discharge", "doctor": "dr.rao"}, headers=H["dr.rao"]), (200,))
show("case that doesn't exist", cl.get("/api/cases/nope", headers=H["swathi"]), (404,))

# 4 nurse can't send
show("nurse POST /send", cl.post(f"/api/cases/{sb}/send", json={}, headers=H["sister.lakshmi"]), (403,))
show("nurse POST /ready", cl.post(f"/api/cases/{sb}/ready", json={}, headers=H["sister.lakshmi"]), (403,))
j = show("nurse command 'send pre-auth for bed 2'", cl.post("/api/command", json={"text": "send pre-auth for bed 2"}, headers=H["sister.lakshmi"]))
print("     intent:", j.get("intent"), "| say:", str(j.get("say"))[:110] if isinstance(j, dict) else "")

# 5 duplicate submit
a = cl.post(f"/api/cases/{sb}/preauth", json={"text": "Suresh Babu, 33M, acute appendicitis, USG shows inflamed appendix, TLC 14000, lap appendectomy planned"}, headers=H["dr.rao"])
b = cl.post(f"/api/cases/{sb}/preauth", json={"text": "Suresh Babu, 33M, acute appendicitis, USG shows inflamed appendix, TLC 14000, lap appendectomy planned"}, headers=H["dr.rao"])
show("duplicate admission submit (1st)", a, (200,)); show("duplicate admission submit (2nd)", b, (200,))
x = cl.post("/api/nursing/save", json={"entries": [{"case_id": sb, "vitals": {"temp": 99.1, "pulse": 80}, "raw": "t"}]}, headers=H["sister.lakshmi"])
y = cl.post("/api/nursing/save", json={"entries": [{"case_id": sb, "vitals": {"temp": 99.1, "pulse": 80}, "raw": "t"}]}, headers=H["sister.lakshmi"])
show("duplicate nurse save (1st)", x); show("duplicate nurse save (2nd)", y)
cs = cl.get(f"/api/cases/{sb}", headers=H["swathi"]).json()
nv = len([v for v in (cs.get("nursing", {}) or {}).get("vitals", [])]) if isinstance(cs.get("nursing"), dict) else "?"
print("     vitals rows on chart after 2 identical saves:", nv)

# 6 reset between runs
r = cl.post("/api/demo/reset", headers=H["admin"]); show("reset between runs", r, (200,))
r = cl.post("/api/demo/reset", headers=H["swathi"]); show("reset as desk (should be refused politely)", r)
print("\nFAILED:" if bad else "\nALL OK", bad)
sys.exit(1 if bad else 0)
