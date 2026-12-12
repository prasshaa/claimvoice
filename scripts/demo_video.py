"""Records a short silent walkthrough of the current UI (Playwright video → MP4 with ffmpeg).

Usage: start the app on a fresh DATA_DIR (CV_AI_OFF=1 is fine), then
    python scripts/demo_video.py http://localhost:3111 docs/claimvoice_walkthrough.mp4
Captions on screen say what each step is; every payer response in it is SIMULATED.
"""
import asyncio, base64, os, shutil, subprocess, sys, tempfile
from playwright.async_api import async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3111"
OUT = sys.argv[2] if len(sys.argv) > 2 else "docs/claimvoice_walkthrough.mp4"
IMG = "/tmp/claimvoice_demo_photo.png"
REG = {"dr.rao": "TSMC/2011/04471", "dr.prasad": "TSMC/2009/03390"}
W, H = 1280, 800


async def cap(pg, text, wait=2600):
    await pg.evaluate("""t => { let d = document.getElementById('cv_cap'); if (!d) { d = document.createElement('div'); d.id = 'cv_cap';
      d.style.cssText = 'position:fixed;left:50%;bottom:22px;transform:translateX(-50%);z-index:99999;background:rgba(17,24,39,.88);color:#fff;'
        + 'font:600 17px/1.35 Inter,system-ui,sans-serif;padding:10px 18px;border-radius:10px;max-width:86%;text-align:center;box-shadow:0 6px 24px rgba(0,0,0,.25)';
      document.body.appendChild(d); } d.textContent = t; }""", text)
    await pg.wait_for_timeout(wait)


async def toast(pg):
    try:
        await pg.locator("#toast").wait_for(state="visible", timeout=8000)
    except Exception:
        pass
    await pg.wait_for_timeout(900)


async def scroll(pg, sel):
    await pg.wait_for_timeout(600)   # let the tab re-render after an action
    await pg.locator(sel).first.scroll_into_view_if_needed()
    await pg.wait_for_timeout(700)


async def login(pg, user):
    await pg.goto(BASE + "/"); await pg.wait_for_selector("#lf")
    await pg.click(f"[data-u='{user}']"); await pg.wait_for_selector("#who:not([hidden])"); await pg.wait_for_timeout(600)


async def say(pg, text):
    await pg.keyboard.press("Control+k"); await pg.fill("#cmd", "")
    await pg.type("#cmd", text, delay=28); await pg.wait_for_timeout(300); await pg.keyboard.press("Enter"); await pg.wait_for_timeout(1100)


async def main():
    open(IMG, "wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))
    vdir = tempfile.mkdtemp()
    async with async_playwright() as p:
        b = await p.chromium.launch(**({"executable_path": os.environ["CHROME"]} if os.getenv("CHROME") else {}))
        rq = await p.request.new_context(base_url=BASE)
        tok = (await (await rq.post("/api/login", data={"username": "admin", "password": "demo123"})).json())["token"]
        await rq.post("/api/demo/reset", headers={"Authorization": "Bearer " + tok}, data={})
        ctx = await b.new_context(viewport={"width": W, "height": H}, record_video_dir=vdir, record_video_size={"width": W, "height": H})
        pg = await ctx.new_page()
        await pg.goto(BASE + "/"); await pg.wait_for_selector("#lf")
        await cap(pg, "ClaimVoice · voice-first PM-JAY and private-insurance claims co-pilot (demo data; payer side simulated)", 3200)
        # doctor
        await login(pg, "dr.rao")
        await pg.goto(BASE + "/#/patients"); await pg.wait_for_selector(".pcard")
        await cap(pg, "Doctor on rounds: her patients, with what each claim still needs")
        await pg.goto(BASE + "/#/p/c4"); await pg.wait_for_selector("#adm")
        await pg.type("#adm", "33 year old male, loose motions since 2 days, pulse 88, no wait, 112, BP 100/60, gastroenteritis, ward 2 days", delay=12)
        await pg.click("#adm_go"); await pg.wait_for_selector(".note.said")
        await cap(pg, "Self-corrections are understood: “pulse 88, no wait, 112” uses 112 and shows what the doctor said", 3000)
        await pg.goto(BASE + "/#/patients"); await pg.wait_for_selector(".pcard")
        await pg.click("text=Start rounds"); await pg.wait_for_selector("#rounds")
        await pg.click("[data-sample=rounds]")
        await cap(pg, "One dictation for the whole round (Wispr Flow does speech-to-text; Hinglish and Telugu-English are fine)", 3200)
        await pg.click("#split"); await pg.wait_for_selector(".seg")
        await cap(pg, "Split per patient: admission, enhancement, discharge, each matched to the right bed", 2400)
        await scroll(pg, ".seg >> nth=2"); await pg.wait_for_timeout(1200)
        await pg.click("#saveall"); await toast(pg)
        await cap(pg, "Saved as drafts on each case", 1800)
        await pg.goto(BASE + "/#/p/c1"); await pg.wait_for_selector("#so_preauth")
        await cap(pg, "Pre-auth drafted from the words; the checklist shows what she didn't say", 2600)
        box = pg.locator("#so_preauth"); await box.scroll_into_view_if_needed()
        await box.locator(".so_reg").fill(REG["dr.rao"]); await box.locator(".so_pin").fill("1234")
        await cap(pg, "Doctor signs off with registration number and PIN", 1600)
        await box.locator("[data-sign=preauth]").click(); await toast(pg)
        await cap(pg, "Voice commands work everywhere: the bar on top (Ctrl+K) takes Wispr Flow text in English, Hinglish or Telugu-English", 2600)
        await say(pg, "aaj kya pending hai"); await pg.wait_for_selector("#dlg[open]")
        await cap(pg, "“aaj kya pending hai” → today's deadlines, most urgent first", 2400)
        await pg.click("#dlg [data-v=close]")
        await say(pg, "bed 9 do din aur"); await pg.wait_for_selector("#mode textarea.dict")
        await pg.type("#mode textarea.dict", "SpO2 still 92 on 2 litres, CRP 96", delay=20)
        await cap(pg, "“bed 9 do din aur” → enhancement for Venkat Rao with 2 days filled in; she just says why", 2800)
        await pg.click("#logout"); await pg.wait_for_selector("#lf")
        # desk
        await login(pg, "swathi")
        await pg.goto(BASE + "/#/queue"); await pg.wait_for_selector("tr.click")
        await cap(pg, "Insurance desk: one queue, every payer deadline running", 3000)
        await say(pg, "reply to query for Syed Imran: ECG attached, troponin I positive, CAG report attached")
        await pg.wait_for_selector("textarea[id^=qr_]")
        await cap(pg, "“reply to query for Syed Imran: …” opens the 2-hour query with her words already in the reply", 3000)
        await pg.goto(BASE + "/#/case/c1/overview"); await pg.wait_for_selector("[data-fix]")
        await cap(pg, "Name on the card differs from the dictation: a listed rejection reason, fixed in one click", 2600)
        await pg.click("[data-fix=use_card_name]"); await toast(pg)
        await pg.goto(BASE + "/#/case/c1/documents"); await pg.wait_for_selector(".doc")
        for _ in range(12):
            inp = pg.locator("#tab .card").first.locator(".doc:has(.chip.bad) input[data-up], .doc:has(.chip.warn) input[data-up]")
            if await inp.count() == 0: break
            await inp.first.set_input_files(IMG); await toast(pg)
            await pg.wait_for_selector(".doc")
        await cap(pg, "Mandatory documents uploaded", 1500)
        await pg.goto(BASE + "/#/case/c1/preauth"); await pg.wait_for_selector("#pk_go")
        await pg.click("#pk_go"); await toast(pg)
        await pg.wait_for_selector("#ready"); await pg.click("#ready"); await toast(pg)
        await pg.wait_for_selector("#pa_send"); await pg.select_option("#pa_out", "approve")
        await cap(pg, "Send pre-auth: the TMS response here is SIMULATED", 1800)
        await pg.click("#pa_send"); await toast(pg)
        # multi-procedure
        dk = {"Authorization": "Bearer " + (await (await rq.post("/api/login", data={"username": "swathi", "password": "demo123"})).json())["token"]}
        dp = {"Authorization": "Bearer " + (await (await rq.post("/api/login", data={"username": "dr.prasad", "password": "demo123"})).json())["token"]}
        mid = (await (await rq.post("/api/cases", headers=dk, data={"name": "Ramulu Goud", "age": 50, "sex": "M", "bed": "Ward C / Bed 6", "doctor": "prasad",
                                                                    "card_hint": "PMJAY-TS-2208-6671"})).json())["id"]
        await rq.post(f"/api/cases/{mid}/eligibility", headers=dk, data={"card_id": "PMJAY-TS-2208-6671", "method": "otp"})
        await rq.post(f"/api/cases/{mid}/preauth", headers=dp, data={"text": "Ramulu Goud, 50 year old male, gall stones with recurrent biliary colic 3 months, USG multiple calculi, "
                      "USG also shows a thickened appendix with chronic right iliac fossa pain. Plan laparoscopic cholecystectomy with appendicectomy in the same sitting, stay 3 days. BP 128/80, pulse 82."})
        await pg.goto(BASE + f"/#/case/{mid}/preauth"); await pg.wait_for_selector("#pk_go")
        await scroll(pg, "#pk_code")
        await cap(pg, "Two procedures in one OT session: PM-JAY pays the costliest at 100%, the next at 50%", 2400)
        await pg.select_option("#pk_code", "SG039C"); await pg.locator(".pk_extra[value=SG017B]").check()
        await pg.click("#pk_go"); await toast(pg)
        await pg.wait_for_selector("table.resp"); await scroll(pg, "table.resp")
        await cap(pg, "Lines, shares and the rule go into the pre-auth form, the PDF and the NHCX-shaped export", 3000)
        # private TPA
        await pg.goto(BASE + "/#/case/c3/cashless"); await pg.wait_for_selector("#fb_save")
        await cap(pg, "Private insurer (cashless): policy terms, estimate, approvals", 2600)
        await pg.fill("[data-head=room]", "16000"); await pg.fill("#fb_rate", "4000"); await pg.fill("#fb_days", "4")
        await pg.click("#fb_save"); await toast(pg)
        await pg.wait_for_selector("tr.patient"); await scroll(pg, "tr.patient")
        await cap(pg, "Final bill → non-payables, proportionate deduction, co-pay → what the patient pays", 3000)
        dr = {"Authorization": "Bearer " + (await (await rq.post("/api/login", data={"username": "dr.rao", "password": "demo123"})).json())["token"]}
        await rq.post("/api/cases/c3/discharge", headers=dr, data={"text": "Platelets recovered to 1.2 lakh, afebrile 48 hours. Condition at discharge stable. Discharge on paracetamol. Follow up after 1 week."})
        await rq.post("/api/cases/c3/signoff", headers=dr, data={"kind": "discharge", "name": "Dr. Ananya Rao", "reg_no": REG["dr.rao"], "pin": "1234"})
        await pg.goto(BASE + "/#/case/c3/discharge"); await pg.wait_for_selector("#dis_send")
        await pg.click("#dis_send"); await toast(pg)
        await pg.goto(BASE + "/#/case/c3/cashless"); await pg.wait_for_selector("#fb_send")
        await scroll(pg, "#fb_send"); await pg.click("#fb_send"); await toast(pg)
        await pg.wait_for_selector("#fb_auth"); await scroll(pg, "#fb_auth")
        await cap(pg, "Final bill sent. The insurer has 3 hours for the discharge authorisation (IRDAI); simulated here", 2600)
        await pg.click("#fb_auth"); await toast(pg)
        await pg.wait_for_selector("#pc_go"); await scroll(pg, "#pc_go")
        await cap(pg, "Authorised. The desk records the patient's share collected at discharge", 2200)
        await pg.fill("#pc_rcpt", "SSM/RC/26-0915"); await pg.click("#pc_go"); await toast(pg)
        await pg.wait_for_selector("#fb_paid"); await pg.click("#fb_paid"); await toast(pg)
        await pg.wait_for_selector("text=Settled."); await scroll(pg, "text=Settled.")
        await cap(pg, "Patient share collected, insurer settlement recorded (SIMULATED UTR)", 2800)
        # beyond the happy path (audit additions): implants, staged surgery, exception, resubmission, cancel
        import datetime as dt
        png = "data:image/png;base64," + base64.b64encode(b"\x89PNG demo bytes").decode()
        dr_ = {"Authorization": "Bearer " + (await (await rq.post("/api/login", data={"username": "dr.rao", "password": "demo123"})).json())["token"]}
        pid = (await (await rq.post("/api/cases", headers=dk, data={"name": "Hema Latha", "age": 35, "sex": "F", "bed": "Ward A / Bed 9", "doctor": "rao", "card_hint": "PMJAY-TS-9000-0007"})).json())["id"]
        await rq.post(f"/api/cases/{pid}/eligibility", headers=dk, data={"card_id": "PMJAY-TS-9000-0007", "method": "otp"})
        await rq.post(f"/api/cases/{pid}/preauth", headers=dr_, data={"text": "35 year old female, unstable angina, CAG shows 90 percent proximal LAD block, plan PTCA with drug eluting stent to LAD, stay 2 days. BP 130/80 pulse 78 SpO2 98."})
        await rq.post(f"/api/cases/{pid}/package", headers=dk, data={"code": "MC011A2", "days": 2})
        for _ in range(2):
            for d in (await (await rq.get(f"/api/cases/{pid}", headers=dk)).json())["checklists"]["preauth"]["items"]:
                if d["status"] not in ("done", "uploaded"):
                    await rq.post(f"/api/cases/{pid}/documents/{d['id']}", headers=dk, data={"name": d["id"] + ".png", "data": png, "type": "image/png"})
        await rq.post(f"/api/cases/{pid}/signoff", headers=dr_, data={"kind": "preauth", "name": "Dr. Ananya Rao", "reg_no": REG["dr.rao"], "pin": "1234"})
        await rq.post(f"/api/cases/{pid}/ready", headers=dk); await rq.post(f"/api/cases/{pid}/send", headers=dk, data={"action": "preauth", "outcome": "approve"})
        await pg.goto(BASE + f"/#/case/{pid}/special"); await pg.wait_for_selector("#sp_imadd")
        await cap(pg, "Beyond the happy path: everything a real stay throws up lives under 'More actions'", 2600)
        await scroll(pg, "#sp_xreq")
        await cap(pg, "Medical + surgical together needs an exception request to the State Health Agency (decision simulated)", 3000)
        await scroll(pg, "#sp_imadd")
        await pg.select_option("#sp_im", "IMP-DES"); await pg.fill("#sp_ib", "DES-4471"); await pg.fill("#sp_ii", "INV-9921")
        await pg.click("#sp_imadd"); await toast(pg)
        await cap(pg, "Add-on implant: priced at 100% outside the 100/50/25 ladder, sticker and invoice added to the claim documents", 3200)
        await scroll(pg, "#sp_sadd")
        await pg.select_option("#sp_s1", "SG039C"); await pg.fill("#sp_sd", (dt.date.today() + dt.timedelta(days=2)).isoformat())
        await pg.fill("#sp_sj", "Staged lap cholecystectomy after cardiac stabilisation"); await pg.click("#sp_sadd"); await toast(pg)
        await cap(pg, "A later, separate surgery: own date, justification and ladder; payer decision simulated", 3200)
        await scroll(pg, "#sp_rgo")
        await cap(pg, "Resubmission while under treatment: the doctor re-signs before it can be sent", 2800)
        await pg.goto(BASE + "/#/case/c4/special"); await pg.wait_for_selector("#sp_cancel_reg")
        await cap(pg, "Cancel registration with a reason (TMS 2.2); unstarted pre-auth is cancelled automatically after 48 h", 3200)
        await pg.goto(BASE + "/#/evals"); await pg.wait_for_timeout(1200)
        await cap(pg, "Evals: rules vs AI vs hybrid, held-out sets first (including Telugu and Hindi)", 3400)
        await pg.goto(BASE + "/#/about"); await pg.wait_for_timeout(800)
        await cap(pg, "Everything simulated is listed here. No real TMS, NHCX or insurer connection.", 3000)
        vid = await pg.video.path()
        await ctx.close(); await b.close(); await rq.dispose()
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    if shutil.which("ffmpeg"):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", vid, "-c:v", "libx264", "-preset", "slow", "-crf", "30", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", "-an", OUT], check=True)
    else:
        OUT2 = os.path.splitext(OUT)[0] + ".webm"; shutil.copy(vid, OUT2); print("ffmpeg not found; saved", OUT2)
    print("video:", OUT, os.path.getsize(OUT) if os.path.exists(OUT) else "")

asyncio.run(main())
