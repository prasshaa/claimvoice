"""Real-click check of the gap-audit features in a browser (demo logins). Server: CV_AI_OFF=1 and a fresh DATA_DIR.

    python scripts/e2e_gap_screenshots.py http://localhost:3112 docs/screenshots
Cases are prepared over the API (as the earlier steps of the story); every feature itself is clicked in the UI.
"""
import asyncio, base64, datetime as dt, os, sys
import requests
from playwright.async_api import async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3112"
OUT = sys.argv[2] if len(sys.argv) > 2 else "docs/screenshots"
os.makedirs(OUT, exist_ok=True)
PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG demo bytes").decode()
REG = {"dr.rao": "TSMC/2011/04471", "dr.prasad": "TSMC/2009/03390"}
errs = []


def tok(u):
    return {"Authorization": "Bearer " + requests.post(BASE + "/api/login", json={"username": u, "password": "demo123"}).json()["token"]}


D, R, P = tok("swathi"), tok("dr.rao"), tok("dr.prasad")
post = lambda p, j=None, h=D: requests.post(BASE + p, json=j or {}, headers=h)
case = lambda c: requests.get(f"{BASE}/api/cases/{c}", headers=D).json()


def sign(cid, kind, who="dr.rao"):
    h, name = {"dr.rao": (R, "Dr. Ananya Rao"), "dr.prasad": (P, "Dr. M. Prasad")}[who]
    return post(f"/api/cases/{cid}/signoff", {"kind": kind, "name": name, "reg_no": REG[who], "pin": "1234"}, h)


def new(card, doc="rao"):
    b = requests.get(f"{BASE}/api/beneficiaries?q={card}", headers=D).json()[0]
    cid = post("/api/cases", {"name": b["name"], "age": b["age"], "sex": b["sex"], "bed": "Ward A / Bed 9", "doctor": doc, "card_hint": card}).json()["id"]
    post(f"/api/cases/{cid}/eligibility", {"card_id": card, "method": "otp"})
    return cid


def to_treatment(cid, text, code, doc="rao"):
    h = {"rao": R, "prasad": P}[doc]
    post(f"/api/cases/{cid}/preauth", {"text": text}, h)
    post(f"/api/cases/{cid}/package", {"code": code, "days": 2})
    for _ in range(2):
        for d in case(cid)["checklists"]["preauth"]["items"]:
            if d["status"] not in ("done", "uploaded"):
                post(f"/api/cases/{cid}/documents/{d['id']}", {"name": f"{d['id']}.png", "data": PNG, "type": "image/png"})
    sign(cid, "preauth", "dr." + doc)
    post(f"/api/cases/{cid}/ready")
    post(f"/api/cases/{cid}/send", {"action": "preauth", "outcome": "approve"})
    assert case(cid)["stage"] == "in_treatment", case(cid)["preauth_blockers"]


async def shot(pg, name):
    await pg.wait_for_timeout(500)
    await pg.evaluate("document.getElementById('toast').hidden=true")
    await pg.add_style_tag(content=".top,.bottom{position:static!important} body.doctor main{padding-bottom:12px}")
    await pg.screenshot(path=f"{OUT}/{name}.png", full_page=True)
    print("shot", name)


async def toast(pg, label):
    t = pg.locator("#toast")
    await t.wait_for(state="visible", timeout=8000)
    txt = await t.inner_text(); bad = "bad" in (await t.get_attribute("class") or "")
    print(f"  [{label}] {txt}{' (ERROR)' if bad else ''}")
    if bad: errs.append(f"{label}: {txt}")
    await pg.evaluate("document.querySelector('#toast').hidden=true")


async def login(pg, user):
    await pg.goto(BASE + "/"); await pg.wait_for_selector("#lf")
    await pg.click(f"[data-u='{user}']"); await pg.wait_for_selector("#who:not([hidden])"); await pg.wait_for_timeout(400)


async def more(pg, cid):
    await pg.goto(f"{BASE}/#/case/{cid}/special"); await pg.wait_for_selector(".tabs a.on"); await pg.wait_for_timeout(500)


async def click(pg, sel, label):
    await pg.locator(sel).scroll_into_view_if_needed(); await pg.click(sel)
    await pg.wait_for_timeout(400)
    if await pg.locator("#dlg[open] [data-v=use]").count():   # dictated text: structure-and-confirm step
        await pg.click("#dlg [data-v=use]")
    await toast(pg, label); await pg.wait_for_timeout(500)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(**({"executable_path": os.environ["CHROME"]} if os.getenv("CHROME") else {}))
        pg = await (await b.new_context(viewport={"width": 1280, "height": 900})).new_page()
        pg.on("pageerror", lambda e: errs.append(f"JS error: {e}"))
        await login(pg, "swathi")
        # 1 · cancel registration (TMS 2.2)
        c1 = new("PMJAY-TS-9000-0001")
        await more(pg, c1)
        await pg.fill("#sp_cr", "Patient left before admission"); await click(pg, "#sp_cancel_reg", "cancel registration")
        await shot(pg, "g01_cancel_registration")
        # 2 · SHA exception medical + surgical
        c2 = new("PMJAY-TS-9000-0010")
        await more(pg, c2)
        await pg.select_option("#sp_xm", "MG059A"); await pg.select_option("#sp_xs", "SG017B")
        await pg.fill("#sp_xj", "DKA needing an insulin infusion and acute appendicitis needing surgery in the same stay")
        await click(pg, "#sp_xreq", "exception request"); await shot(pg, "g02_exception_requested")
        await click(pg, "#sp_xdec", "exception decision"); await shot(pg, "g03_exception_approved")
        # 3 · implants, staged surgery, DRG on a PTCA case
        c3 = new("PMJAY-TS-9000-0007")
        to_treatment(c3, "35 year old female, unstable angina, CAG shows 90 percent proximal LAD block, plan PTCA with drug eluting stent to LAD, stay 2 days. BP 130/80 pulse 78 SpO2 98.", "MC011A2")
        await more(pg, c3)
        await pg.select_option("#sp_im", "IMP-DES"); await pg.fill("#sp_ip", "42000"); await pg.fill("#sp_ib", "DES-4471"); await pg.fill("#sp_ii", "INV-9921")
        await click(pg, "#sp_imadd", "implant")
        await pg.select_option("#sp_s1", "SG039C"); await pg.fill("#sp_sd", (dt.date.today() + dt.timedelta(days=2)).isoformat())
        await pg.fill("#sp_sj", "Staged lap cholecystectomy after cardiac stabilisation"); await click(pg, "#sp_sadd", "staged surgery")
        await pg.locator("#sp_drg input").nth(0).fill("Guide wire"); await pg.locator("#sp_drg input").nth(2).fill("3000")
        await click(pg, "#sp_drgsave", "drg"); await shot(pg, "g04_implants_staged_drg")
        # 4 · resubmission: desk drafts, doctor signs in the UI, desk sends
        c4 = new("PMJAY-TS-9000-0013")
        to_treatment(c4, "47 year old female, acute appendicitis RIF pain 1 day, USG inflamed appendix, plan laparoscopic appendicectomy, stay 2 days. BP 118/76 pulse 92.", "SG017B")
        await more(pg, c4)
        await pg.select_option("#sp_r1", "SG039C"); await pg.fill("#sp_rr", "Diagnosis revised to gall stones on repeat USG")
        await click(pg, "#sp_rgo", "resubmission draft"); await shot(pg, "g05_resubmission_waiting_signature")
        await pg.click("#logout"); await pg.wait_for_selector("#lf"); await login(pg, "dr.rao")
        await pg.goto(f"{BASE}/#/p/{c4}/resub"); await pg.wait_for_selector("#so_resubmission")
        box = pg.locator("#so_resubmission"); await box.locator(".so_reg").fill(REG["dr.rao"]); await box.locator(".so_pin").fill("1234")
        await box.locator("[data-sign=resubmission]").click(); await toast(pg, "doctor signs resubmission"); await shot(pg, "g06_doctor_signs_resubmission")
        # 5 · doctor discharges as death (stage + date + certificate list)
        c5 = new("PMJAY-TS-9000-0014")
        to_treatment(c5, "53 year old male, acute appendicitis RIF pain 1 day, USG inflamed appendix, plan laparoscopic appendicectomy, stay 2 days. BP 118/76 pulse 92.", "SG017B")
        await pg.goto(f"{BASE}/#/p/{c5}/discharge"); await pg.wait_for_selector("#dis_type")
        await pg.fill("#dis", "Septic shock after surgery, cardiac arrest, resuscitation failed."); await pg.select_option("#dis_type", "death")
        await pg.select_option("#dis_stage", "after"); await pg.fill("#dis_evt", "2026-12-11T02:10"); await pg.fill("#dis_surg", dt.date.today().isoformat())
        await click(pg, "#dis_go", "death summary"); await shot(pg, "g07_discharge_death")
        await pg.click("#logout"); await pg.wait_for_selector("#lf"); await login(pg, "swathi")
        await pg.goto(f"{BASE}/#/case/{c4}/special"); await pg.wait_for_selector("#sp_rsend:not([disabled])")
        await click(pg, "#sp_rsend", "send resubmission"); await shot(pg, "g08_resubmission_approved")
        # 6 · cancel pre-auth on an approved case (UI)
        await more(pg, c3)
        # 7 · private: day-care rule, then cashless denied -> reimbursement pack
        pc = post("/api/cases", {"name": "Priv Day", "age": 35, "sex": "M", "bed": "Day care 2", "doctor": "prasad", "payer": "Star Health", "card_hint": "STAR-1"}).json()["id"]
        post(f"/api/cases/{pc}/eligibility", {"card_id": "STAR-1", "method": "Policy card + photo ID"})
        await pg.goto(f"{BASE}/#/case/{pc}/cashless"); await pg.wait_for_selector("#tm_sh")
        await pg.fill("#tm_sh", "6"); await click(pg, "#tm_dcsave", "stay hours")
        await pg.goto(f"{BASE}/#/case/{pc}/overview"); await pg.wait_for_timeout(700); await shot(pg, "g09_private_24h_rule")
        pd = post("/api/cases", {"name": "Denied Priv", "age": 40, "sex": "M", "bed": "Ward 3", "doctor": "rao", "payer": "Star Health", "card_hint": "STAR-2"}).json()["id"]
        post(f"/api/cases/{pd}/eligibility", {"card_id": "STAR-2", "method": "Policy card + photo ID"})
        post(f"/api/cases/{pd}/preauth", {"text": "40 year old male, acute gastroenteritis with moderate dehydration, vomiting 2 days, BP 100/70 pulse 110. IV fluids, ward 2 days."}, R)
        post(f"/api/cases/{pd}/package", {"code": "MG009A", "bed": "ward", "days": 2}); sign(pd, "preauth")
        post(f"/api/cases/{pd}/ready"); post(f"/api/cases/{pd}/send", {"action": "preauth", "outcome": "reject"})
        await more(pg, pd); await click(pg, "#sp_reimb", "reimbursement pack"); await shot(pg, "g10_reimbursement_pack")
        # 8 · arbitration after review upheld
        post("/api/cases/c8/review", {"text": "HDU chart and ICU photo are now uploaded; please reconsider the HDU days."}, R)
        post("/api/cases/c8/send", {"action": "review", "outcome": "reject"})
        await more(pg, "c8")
        await pg.fill("#sp_ag", "HDU stay supported by BP 86/60 and altered sensorium on admission; review did not consider the HDU chart.")
        await click(pg, "#sp_arb", "arbitration"); await shot(pg, "g11_arbitration_filed")
        await b.close()
    print("ERRORS:", errs)

asyncio.run(main())
