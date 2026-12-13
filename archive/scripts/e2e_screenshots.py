"""Clicks through the full demo story in a real browser (demo logins); saves screenshots.

Run against a server started with CV_AI_OFF=1 (or a working key) and a fresh DATA_DIR.
"""
import sys, asyncio, os, base64
from playwright.async_api import async_playwright
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3111"
OUT = sys.argv[2] if len(sys.argv) > 2 else "docs/screenshots"
os.makedirs(OUT, exist_ok=True)
IMG = "/tmp/claimvoice_demo_photo.png"
errs = []

async def shot(pg, name, full=True):
    await pg.wait_for_timeout(400)
    await pg.evaluate("document.getElementById('toast').hidden=true")
    if full:
        await pg.add_style_tag(content=".top,.bottom{position:static!important} body.doctor main{padding-bottom:12px}")
    await pg.screenshot(path=f"{OUT}/{name}.png", full_page=full)
    print("shot", name)

async def ok_toast(pg, label):
    t = pg.locator("#toast")
    await t.wait_for(state="visible", timeout=int(os.getenv("CV_SHOT_TIMEOUT", "8000")))  # AI on with a free-tier throttle: use 90000
    txt = await t.inner_text()
    bad = "bad" in (await t.get_attribute("class") or "")
    print(f"  [{label}] toast: {txt}{' (ERROR)' if bad else ''}")
    if bad: errs.append(f"{label}: {txt}")
    await pg.evaluate("document.querySelector('#toast').hidden=true")
    return txt

REG = {"dr.rao": "TSMC/2011/04471", "dr.srinivas": "TSMC/2006/02218", "dr.prasad": "TSMC/2009/03390"}


async def login(pg, user, shot_name=None):
    await pg.goto(BASE + "/"); await pg.wait_for_selector("#lf")
    if shot_name:
        await shot(pg, shot_name, False)
    await pg.click(f"[data-u='{user}']")
    await pg.wait_for_selector("#who:not([hidden])")
    await pg.wait_for_timeout(500)


async def logout(pg):
    await pg.click("#logout"); await pg.wait_for_selector("#lf")


async def sign(pg, kind, user):
    box = pg.locator(f"#so_{kind}")
    await box.scroll_into_view_if_needed()
    await box.locator(".so_reg").fill(REG[user]); await box.locator(".so_pin").fill("1234")
    await box.locator(f"[data-sign={kind}]").click(); await ok_toast(pg, f"sign {kind}")


async def api_as(p, user):
    rq = await p.request.new_context(base_url=BASE)
    r = await rq.post("/api/login", data={"username": user, "password": "demo123"})
    tok = (await r.json())["token"]
    return rq, {"Authorization": "Bearer " + tok}


async def main():
    open(IMG, "wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))
    async with async_playwright() as p:
        b = await p.chromium.launch(**({"executable_path": os.environ["CHROME"]} if os.getenv("CHROME") else {}))
        adm, ah = await api_as(p, "admin")
        await adm.post("/api/demo/reset", headers=ah, data={})
        # ---------------- doctor on mobile ----------------
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        pg = await ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await login(pg, "dr.rao", "m00_login_mobile")
        await pg.goto(BASE + "/#/patients"); await pg.wait_for_selector(".pcard")
        await shot(pg, "m01_doctor_home", False)
        await pg.click("text=Start rounds"); await pg.wait_for_selector("#rounds")
        await pg.click("[data-sample=rounds]")
        await shot(pg, "m02_rounds_dictation", False)
        await pg.click("#split"); await pg.wait_for_selector(".seg")
        await pg.locator(".legend").scroll_into_view_if_needed()
        await shot(pg, "m03_rounds_split", True)
        await pg.click("#saveall"); await ok_toast(pg, "rounds save")
        await pg.locator("#saved").scroll_into_view_if_needed()
        await shot(pg, "m04_rounds_saved", False)
        # unnamed findings are never attached: show the flagged part
        await pg.goto(BASE + "/#/patients"); await pg.wait_for_selector(".pcard")
        await pg.goto(BASE + "/#/rounds"); await pg.wait_for_selector("#undo_top")
        await pg.fill("#rounds", "Next patient, platelets 40000, no bleeding, this is Ramesh in bed 4. Next. Sugar 300 again, vomiting twice, continue insulin.")
        await pg.click("#split"); await pg.wait_for_selector(".seg")
        await pg.locator(".legend").scroll_into_view_if_needed()
        await shot(pg, "m03b_rounds_unassigned", True)
        await pg.goto(BASE + "/#/p/c1"); await pg.wait_for_selector("#so_preauth")
        await shot(pg, "m05_admission_saved", True)
        await sign(pg, "preauth", "dr.rao")
        await pg.wait_for_selector(".note.signoff")
        await pg.locator(".note.signoff").scroll_into_view_if_needed()
        await shot(pg, "m05b_signed_off", False)
        # enhancement for Venkat (drafted by rounds) -> add photo, sign
        await pg.goto(BASE + "/#/p/c2/enhancement"); await pg.wait_for_selector("#mode .card")
        await pg.set_input_files("input[data-up=enh_photo]", IMG); await ok_toast(pg, "enh photo")
        await pg.wait_for_selector("#so_enhancement")
        await sign(pg, "enhancement", "dr.rao")
        await pg.wait_for_selector("#mode .card")
        await shot(pg, "m06_enhancement", True)
        # query reply for Syed Imran (Dr. Srinivas)
        await logout(pg); await login(pg, "dr.srinivas")
        await pg.goto(BASE + "/#/p/c5"); await pg.wait_for_selector("[data-qdraft]")
        await pg.click("[data-sample^=qr_]"); await pg.click("[data-qdraft]"); await ok_toast(pg, "query draft")
        await pg.wait_for_selector("pre.draft")
        await shot(pg, "m07_query_reply", True)
        # discharge for Kavitha (Dr. Prasad), sign; answer the TPA query on Anjali (c9)
        await logout(pg); await login(pg, "dr.prasad")
        await pg.goto(BASE + "/#/p/c6/discharge"); await pg.wait_for_selector("#dis")
        await pg.click("[data-sample=dis]"); await pg.click("#dis_go"); await ok_toast(pg, "discharge draft")
        await pg.wait_for_selector("#so_discharge")
        await sign(pg, "discharge", "dr.prasad")
        await pg.wait_for_selector(".kv")
        await shot(pg, "m08_discharge", True)
        await pg.goto(BASE + "/#/p/c9"); await pg.wait_for_selector("[data-qdraft]")
        ta = pg.locator("textarea.dict").first
        await ta.fill("USG dated 9 Dec shows multiple gall stones, wall 4 mm. Symptoms for 4 months, two episodes of biliary colic, no past surgery. "
                      "Patient chose a private room; counselled about proportionate deduction and signed the room consent.")
        await pg.click("[data-qdraft]"); await ok_toast(pg, "tpa query draft")
        await ctx.close()

        # ---------------- desk on desktop ----------------
        ctx = await b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        pg = await ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await login(pg, "swathi", "d00_login")
        await pg.goto(BASE + "/#/queue"); await pg.wait_for_selector("tr.click")
        await shot(pg, "d01_queue", False)
        # c1: fix name, upload missing docs, confirm package, ready, send
        await pg.goto(BASE + "/#/case/c1/overview"); await pg.wait_for_selector("[data-fix]")
        await shot(pg, "d02_mismatch", False)
        await pg.click("[data-fix=use_card_name]"); await ok_toast(pg, "fix name")
        await pg.goto(BASE + "/#/case/c1/documents"); await pg.wait_for_selector(".doc")
        await shot(pg, "d03_documents_before", True)
        for _ in range(12):
            inp = pg.locator("#tab .card").first.locator(".doc:has(.chip.bad) input[data-up], .doc:has(.chip.warn) input[data-up]")
            if await inp.count() == 0: break
            await inp.first.set_input_files(IMG); await ok_toast(pg, "upload")
            await pg.wait_for_selector(".doc")
        await pg.goto(BASE + "/#/case/c1/preauth"); await pg.wait_for_selector("#pk_go")
        await pg.click("#pk_go"); await ok_toast(pg, "package")
        await pg.wait_for_selector("#ready")
        await shot(pg, "d04_preauth", True)
        await pg.click("#ready"); await ok_toast(pg, "ready")
        await pg.wait_for_selector("#pa_send")
        await pg.select_option("#pa_out", "approve"); await pg.click("#pa_send"); await ok_toast(pg, "send preauth")
        # multi-procedure PM-JAY pre-auth: new patient, two procedures in one OT session (100% + 50%)
        dk, dkh = await api_as(p, "swathi")
        nc = await (await dk.post("/api/cases", headers=dkh, data={"name": "Ramulu Goud", "age": 50, "sex": "M", "bed": "Ward C / Bed 6", "doctor": "prasad",
                                                                    "card_hint": "PMJAY-TS-2208-6671"})).json()
        mid = nc["id"]
        await dk.post(f"/api/cases/{mid}/eligibility", headers=dkh, data={"card_id": "PMJAY-TS-2208-6671", "method": "otp"})
        dp, dph = await api_as(p, "dr.prasad")
        await dp.post(f"/api/cases/{mid}/preauth", headers=dph, data={"text": "Ramulu Goud, 50 year old male, gall stones with recurrent biliary colic 3 months, USG multiple calculi, "
                      "USG also shows a thickened appendix with chronic right iliac fossa pain. Plan laparoscopic cholecystectomy with appendicectomy in the same sitting, stay 3 days. BP 128/80, pulse 82."})
        await pg.goto(BASE + f"/#/case/{mid}/preauth"); await pg.wait_for_selector("#pk_go")
        await pg.select_option("#pk_code", "SG039C")
        await pg.locator(".pk_extra[value=SG017B]").check()
        await pg.click("#pk_go"); await ok_toast(pg, "multi package")
        await pg.wait_for_selector("table.resp")
        await shot(pg, "d04b_multi_package", True)
        await dk.dispose(); await dp.dispose()
        # c5 query reply send: upload stills + echo first
        await pg.goto(BASE + "/#/case/c5/documents"); await pg.wait_for_selector(".doc")
        for _ in range(6):
            inp = pg.locator("#tab .card").first.locator(".doc:has(.chip.bad) input[data-up], .doc:has(.chip.warn) input[data-up]")
            if await inp.count() == 0: break
            await inp.first.set_input_files(IMG); await ok_toast(pg, "upload c5")
            await pg.wait_for_selector(".doc")
        await pg.goto(BASE + "/#/case/c5/queries"); await pg.wait_for_selector("#q_send")
        await shot(pg, "d05_query", True)
        await pg.select_option("#q_out", "approve"); await pg.click("#q_send"); await ok_toast(pg, "send query reply")
        # c2 enhancement send
        await pg.goto(BASE + "/#/case/c2/treatment"); await pg.wait_for_selector("#enh_send")
        await shot(pg, "d06_enhancement", True)
        await pg.click("#enh_send"); await ok_toast(pg, "send enhancement")
        # c6 discharge pack + update + claim with deduction
        await pg.goto(BASE + "/#/case/c6/discharge"); await pg.wait_for_selector("#dis_send")
        for d in ("discharge_photo", "mangalkamna", "discharge_consent"):
            await pg.locator(f"#tab .card").first.locator(f"input[data-up={d}]").set_input_files(IMG); await ok_toast(pg, "upload " + d)
            await pg.wait_for_selector("#dis_send")
        await pg.click("#dis_send"); await ok_toast(pg, "update discharge")
        await pg.wait_for_selector("#b_no")
        await pg.fill("#b_no", "SSM/IP/26-2041"); await pg.fill("#b_date", "2026-12-09"); await pg.fill("#b_amt", "20000")
        await pg.click("#cl_save"); await ok_toast(pg, "bill")
        await pg.wait_for_selector("#b_no")
        for _ in range(6):
            inp = pg.locator("#tab .card").nth(1).locator(".doc:has(.chip.bad) input[data-up], .doc:has(.chip.warn) input[data-up]")
            n = await inp.count()
            if n == 0: break
            await inp.first.set_input_files(IMG); await ok_toast(pg, "claim doc")
            await pg.wait_for_selector("#b_no")
        await shot(pg, "d07_claim", True)
        await pg.select_option("#cl_out", "approve"); await pg.click("#cl_send"); await ok_toast(pg, "submit claim")
        # c8 review
        await pg.goto(BASE + "/#/case/c8/review"); await pg.wait_for_selector("#rev_go")
        await pg.click("[data-sample=rev]"); await pg.click("#rev_go"); await ok_toast(pg, "review draft")
        await pg.wait_for_selector("#rev_send")
        await shot(pg, "d08_review", True)
        # private insurer / TPA: c9 email reply to the query, then c3 final bill, deductions, 3 h authorisation
        await pg.goto(BASE + "/#/case/c9/cashless"); await pg.wait_for_selector("[data-email]")
        await pg.click("[data-email=PQ1]"); await ok_toast(pg, "email draft")
        await pg.wait_for_selector(".note.email")
        await shot(pg, "d13_tpa_query_email", True)
        await pg.goto(BASE + "/#/case/c9/queries"); await pg.wait_for_selector("#q_send")
        await pg.select_option("#q_out", "approve"); await pg.click("#q_send"); await ok_toast(pg, "send tpa reply")
        await pg.goto(BASE + "/#/case/c3/cashless"); await pg.wait_for_selector("#fb_save")
        await pg.fill("[data-head=room]", "16000"); await pg.fill("#fb_rate", "4000"); await pg.fill("#fb_days", "4")
        await pg.click("#fb_save"); await ok_toast(pg, "final bill")
        await pg.wait_for_selector("tr.patient")
        await shot(pg, "d14_tpa_final_bill", True)
        dr, dh = await api_as(p, "dr.rao")
        await dr.post("/api/cases/c3/discharge", headers=dh, data={"text": "Platelets recovered to 1.2 lakh, afebrile 48 hours. Condition at discharge stable. Discharge on paracetamol. Follow up after 1 week."})
        await dr.post("/api/cases/c3/signoff", headers=dh, data={"kind": "discharge", "name": "Dr. Ananya Rao", "reg_no": REG["dr.rao"], "pin": "1234"})
        await pg.goto(BASE + "/#/case/c3/discharge"); await pg.wait_for_selector("#dis_send")
        await pg.click("#dis_send"); await ok_toast(pg, "c3 discharge")
        await pg.goto(BASE + "/#/case/c3/cashless"); await pg.wait_for_selector("#fb_send")
        await pg.click("#fb_send"); await ok_toast(pg, "send final bill")
        await pg.wait_for_selector("#fb_auth")
        await shot(pg, "d15_tpa_discharge_auth_timer", False)
        await pg.click("#fb_auth"); await ok_toast(pg, "discharge auth")
        await pg.wait_for_selector("#pc_go")
        await pg.fill("#pc_rcpt", "SSM/RC/26-0915"); await pg.click("#pc_go"); await ok_toast(pg, "patient share")
        await pg.wait_for_selector("#fb_paid")
        await pg.click("#fb_paid"); await ok_toast(pg, "settlement")
        await pg.wait_for_selector("text=Settled.")
        await shot(pg, "d16_tpa_settled", True)
        await pg.goto(BASE + "/#/case/c9/cashless"); await pg.wait_for_selector("[data-email]")
        await pg.goto(BASE + "/#/case/c1/handoffs"); await pg.wait_for_selector(".doc")
        await shot(pg, "d09_handoffs", True)
        await pg.goto(BASE + "/#/case/c1/audit"); await pg.wait_for_selector("table")
        await shot(pg, "d10_audit", False)
        await pg.goto(BASE + "/#/queue"); await pg.wait_for_selector("tr.click")
        await shot(pg, "d11_queue_after", False)
        await pg.goto(BASE + "/#/evals"); await pg.wait_for_timeout(800)
        await shot(pg, "d12_evals", True)
        await ctx.close()
        # ---------------- admin ----------------
        ctx = await b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        pg = await ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await login(pg, "admin")
        await pg.goto(BASE + "/#/admin"); await pg.wait_for_timeout(800)
        await shot(pg, "a01_admin_admit_import", True)
        await pg.goto(BASE + "/#/about"); await pg.wait_for_timeout(600)
        await shot(pg, "a02_whats_simulated", True)
        await ctx.close(); await b.close()
        await adm.dispose()
    print("ERRORS:", errs)
asyncio.run(main())
