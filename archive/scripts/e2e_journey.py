"""One patient through all six journey steps with four demo logins (desk → doctor → desk → nurse → doctor → desk), real clicks, screenshots.
Suresh Babu (c4, Ward A / Bed 2, PM-JAY). Also saves each role's home and a private-insurer journey bar.

    CHROME=/usr/bin/google-chrome python scripts/e2e_journey.py http://localhost:3120 docs/screenshots
Start the server first on a fresh DATA_DIR with CV_AI_OFF=1. Every payer reply is SIMULATED.
"""
import asyncio, base64, os, sys
from playwright.async_api import async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3120"
OUT = sys.argv[2] if len(sys.argv) > 2 else "docs/screenshots"
os.makedirs(OUT, exist_ok=True)
IMG = "/tmp/claimvoice_demo_photo.png"
errs = []
REG = {"dr.rao": "TSMC/2011/04471"}
STEP = lambda n: f"#app .journey .jsteps li:nth-child({n}).current"  # noqa: E731


async def shot(pg, name, full=True, sel=None):
    await pg.wait_for_timeout(500)
    await pg.evaluate("document.getElementById('toast').hidden=true")
    if sel:
        await pg.locator(sel).first.screenshot(path=f"{OUT}/{name}.png"); print("shot", name); return
    if full:
        await pg.add_style_tag(content=".top,.bottom,.cmdout{position:static!important} body.doctor main{padding-bottom:12px}")
    await pg.screenshot(path=f"{OUT}/{name}.png", full_page=full)
    print("shot", name)


async def ok_toast(pg, label):
    t = pg.locator("#toast"); await t.wait_for(state="visible", timeout=10000)
    txt = await t.inner_text(); bad = "bad" in (await t.get_attribute("class") or "")
    print(f"  [{label}] {txt}{' (ERROR)' if bad else ''}")
    if bad: errs.append(f"{label}: {txt}")
    await pg.evaluate("document.querySelector('#toast').hidden=true")
    return txt


async def login(pg, user):
    await pg.goto(BASE + "/"); await pg.wait_for_selector("#lf")
    await pg.click(f"[data-u='{user}']"); await pg.wait_for_selector("#who:not([hidden])"); await pg.wait_for_timeout(600)


async def logout(pg):
    await pg.click("#logout"); await pg.wait_for_selector("#lf")


async def upload_all(pg, scope, wait_sel):
    for _ in range(14):
        inp = pg.locator(scope).locator(".doc:has(.chip.bad) input[data-up], .doc:has(.chip.warn) input[data-up]")
        if await inp.count() == 0: break
        await inp.first.set_input_files(IMG); await ok_toast(pg, "upload"); await pg.wait_for_selector(wait_sel)


async def main():
    open(IMG, "wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))
    async with async_playwright() as p:
        b = await p.chromium.launch(**({"executable_path": os.environ["CHROME"]} if os.getenv("CHROME") else {}))
        rq = await p.request.new_context(base_url=BASE)
        tok = (await (await rq.post("/api/login", data={"username": "admin", "password": "demo123"})).json())["token"]
        await rq.post("/api/demo/reset", headers={"Authorization": "Bearer " + tok}, data={})
        desk = await b.new_context(viewport={"width": 1440, "height": 900}); dp = await desk.new_page()
        mob = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2); mp = await mob.new_page()
        for pg in (dp, mp):
            pg.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
            pg.on("response", lambda r: errs.append(f"{r.status} {r.url}") if r.status >= 400 and "/api/session" not in r.url else None)
        # login page shows the nurse
        await mp.goto(BASE + "/"); await mp.wait_for_selector("#lf"); await shot(mp, "j00_login_with_nurse", True)
        # ---- 1 · desk: arrival & registration
        await login(dp, "swathi"); await dp.wait_for_selector(".waiting")
        await shot(dp, "j01_desk_home_waiting_on_me", True)
        await dp.goto(BASE + "/#/case/c4/overview"); await dp.wait_for_selector(".journey")
        assert await dp.locator(STEP(1)).count() == 1, "step 1 not current"
        await shot(dp, "j02_step1_desk_turn", False)
        await dp.wait_for_selector("[data-card]"); await dp.click("[data-card]"); await ok_toast(dp, "verify")
        await dp.wait_for_selector(".journey")
        await shot(dp, "j03_step1_verified_handed_to_doctor", False)
        # ---- 2 · doctor: admission note
        await login(mp, "dr.rao"); await mp.wait_for_selector(".waiting")
        await shot(mp, "j04_doctor_home_waiting_on_me", True)
        await mp.goto(BASE + "/#/p/c4"); await mp.wait_for_selector("#adm")
        await shot(mp, "j05_step2_doctor_turn", False)
        await mp.fill("#adm", "Suresh Babu, 33 year old male, pain in the right lower abdomen for 2 days with vomiting and fever. BP 120/80, pulse 92, temperature 100.4. "
                              "USG abdomen shows an inflamed appendix 9 mm with a faecolith. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy tomorrow, stay 3 days, general ward.")
        await mp.click("#adm_go"); await ok_toast(mp, "admission")
        await mp.wait_for_selector("#so_preauth")
        await mp.locator("#so_preauth .so_reg").fill(REG["dr.rao"]); await mp.locator("#so_preauth .so_pin").fill("1234")
        await mp.locator("#so_preauth [data-sign=preauth]").click(); await ok_toast(mp, "sign admission")
        await mp.wait_for_selector(".journey")
        await shot(mp, "j06_step2_signed_sent_to_desk", False)
        # ---- 3 · desk: pre-auth
        await dp.goto(BASE + "/#/queue"); await dp.wait_for_selector(".waiting")
        await shot(dp, "j07_desk_home_after_handoff", True)
        await dp.goto(BASE + "/#/case/c4/documents"); await dp.wait_for_selector(".doc")
        await upload_all(dp, "#tab .card >> nth=0", ".doc")
        await dp.goto(BASE + "/#/case/c4/preauth"); await dp.wait_for_selector("#pk_go")
        await dp.click("#pk_go"); await ok_toast(dp, "package")
        await dp.wait_for_selector("#ready"); await dp.click("#ready"); await ok_toast(dp, "ready")
        await dp.wait_for_selector("#pa_send"); await shot(dp, "j08_step3_preauth_48h", False)
        await dp.select_option("#pa_out", "approve"); await dp.click("#pa_send"); await ok_toast(dp, "send preauth (simulated)")
        await dp.wait_for_selector(".journey"); await dp.wait_for_timeout(600)
        assert await dp.locator(STEP(4)).count() == 1, "step 4 not current after approval"
        await shot(dp, "j09_step4_treatment_nurse_turn", False)
        # ---- 4 · nurse: vitals and medicines
        await logout(mp); await login(mp, "sister.lakshmi"); await mp.wait_for_selector(".waiting")
        await shot(mp, "j10_nurse_home_waiting_on_me", True)
        await mp.goto(BASE + "/#/sweep"); await mp.wait_for_selector("#sweep_text")
        await mp.fill("#sweep_text", "Bed 2 Suresh Babu, temp 101.4, pulse 104, no wait 102, BP 118/76, SpO2 97; inj ceftriaxone 1 gram IV given, tab paracetamol 650 given. "
                                     "Bed 4 Ramesh, temperature 99, pulse 84, sugar 142, took diet well.")
        await shot(mp, "j11_nurse_sweep_dictation", False)
        await mp.click("#sw_go"); await mp.wait_for_selector(".part")
        await shot(mp, "j12_nurse_sweep_preview", True)
        await mp.click("#n_save"); await ok_toast(mp, "nurse save"); await mp.wait_for_selector(".ok-card")
        await shot(mp, "j13_nurse_saved_alert_to_doctor", False)
        await mp.goto(BASE + "/#/n/c4"); await mp.wait_for_selector(".chart")
        await shot(mp, "j14_nurse_patient_charts", True)
        # ---- 5 · doctor: alert, round, discharge
        await logout(mp); await login(mp, "dr.rao"); await mp.wait_for_selector(".waiting")
        await shot(mp, "j15_doctor_home_with_nurse_alert", True)
        await mp.goto(BASE + "/#/p/c4/note"); await mp.wait_for_selector(".alertbar")
        await shot(mp, "j16_doctor_sees_nurse_alert", False)
        await mp.click("#ack_alert"); await ok_toast(mp, "ack")
        await mp.wait_for_selector("#note")   # today's round note (the claim file needs the daily notes)
        await mp.fill("#note", "Post-op day 2, afebrile after the nurse's alert was reviewed, pain 2 out of 10, wound clean, tolerating oral diet. Plan discharge today.")
        await mp.click("#note_go"); await ok_toast(mp, "round note")
        await mp.goto(BASE + "/#/p/c4/discharge"); await mp.wait_for_selector("#dis")
        await mp.fill("#dis", "Post-op day 2, laparoscopic appendicectomy done, wound healthy, afebrile, tolerating diet. Condition at discharge stable. "
                              "Discharge on paracetamol and pantoprazole. Follow up after 1 week for suture removal.")
        await mp.fill("#dis_surg", "2026-12-11")   # a surgical package needs the surgery date
        await mp.click("#dis_go"); await ok_toast(mp, "discharge draft"); await mp.wait_for_selector("#so_discharge")
        await mp.locator("#so_discharge .so_reg").fill(REG["dr.rao"]); await mp.locator("#so_discharge .so_pin").fill("1234")
        await mp.locator("#so_discharge [data-sign=discharge]").click(); await ok_toast(mp, "sign discharge")
        await mp.wait_for_selector(".journey"); await shot(mp, "j17_step5_discharge_signed_to_desk", False)
        # ---- 5/6 · desk: discharge pack, claim
        await dp.goto(BASE + "/#/case/c4/discharge"); await dp.wait_for_selector("#dis_send")
        await shot(dp, "j18_step5_desk_builds_pack", False)
        await upload_all(dp, "#tab .card >> nth=0", "#dis_send")
        await dp.click("#dis_send"); await ok_toast(dp, "update discharge (simulated)")
        await dp.wait_for_selector("#b_no")
        await dp.fill("#b_no", "SSM/IP/26-3107"); await dp.fill("#b_date", "2026-12-12"); await dp.fill("#b_amt", "28000")
        await dp.click("#cl_save"); await ok_toast(dp, "bill"); await dp.wait_for_selector("#b_no")
        await upload_all(dp, "#tab .card >> nth=1", "#b_no")
        await shot(dp, "j19_step6_claim_with_nursing_docs", True)
        await dp.select_option("#cl_out", "approve"); await dp.click("#cl_send"); await ok_toast(dp, "submit claim (simulated)")
        await dp.wait_for_selector(".journey"); await shot(dp, "j20_step6_claim_submitted", False)
        # ---- private TPA case: same six steps
        await dp.goto(BASE + "/#/case/c9/overview"); await dp.wait_for_selector(".journey.private")
        await shot(dp, "j21_private_tpa_journey", False)
        await dp.goto(BASE + "/#/queue"); await dp.wait_for_selector("tr.click")
        await shot(dp, "j22_desk_queue_with_journey_and_turn", False)
        await mp.goto(BASE + "/#/p/c2"); await mp.wait_for_selector(".alertbar")
        await shot(mp, "j23_doctor_case_with_alert_and_nursing_card", True)
        # nurse role guard: cannot sign
        await logout(mp); await login(mp, "sister.lakshmi")
        r = await mp.evaluate("fetch('/api/cases/c2/send',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'preauth'})}).then(async r=>[r.status,(await r.json()).detail])")
        print("nurse send →", r); assert r[0] == 403; errs[:] = [e for e in errs if "c2/send" not in e]   # the refusal is the point
        # command bar: what's waiting on me / next task
        await mp.goto(BASE + "/#/nurse"); await mp.wait_for_selector(".waiting")
        await mp.keyboard.press("Control+k"); await mp.fill("#cmd", "what's waiting on me"); await mp.keyboard.press("Enter")
        await mp.wait_for_selector("#dlg[open]"); await shot(mp, "j24_voice_whats_waiting_on_me", False)
        await mp.click("#dlg [data-v=close]")
        await mp.keyboard.press("Control+k"); await mp.fill("#cmd", "next task"); await mp.keyboard.press("Enter"); await mp.wait_for_timeout(1200)
        print("next task →", mp.url); assert "/#/n/" in mp.url
        await dp.click("#logout"); await dp.wait_for_selector("#lf"); await login(dp, "sister.lakshmi"); await dp.wait_for_selector(".waiting")
        await dp.click("#trybtn"); await dp.wait_for_selector("#trypanel:not([hidden])"); await shot(dp, "j25_try_panel_one_patient_story", False)
        await b.close()
    print("ERRORS:", errs if errs else "none")
    sys.exit(1 if errs else 0)

asyncio.run(main())
