"""Records a silent walkthrough that follows ONE patient (Suresh Babu, PM-JAY) through all six journey steps with four logins (Playwright video → MP4 with ffmpeg).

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
STEPS = "Arrival · Admission note · Pre-auth · Treatment · Discharge · Claim"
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


async def logout(pg):
    await pg.click("#logout"); await pg.wait_for_selector("#lf"); await pg.wait_for_timeout(500)


async def upload_all(pg, scope, wait_sel):
    for _ in range(14):
        inp = pg.locator(scope).locator(".doc:has(.chip.bad) input[data-up], .doc:has(.chip.warn) input[data-up]")
        if await inp.count() == 0: break
        await inp.first.set_input_files(IMG); await toast(pg); await pg.wait_for_selector(wait_sel)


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
        await cap(pg, "ClaimVoice · one workflow for PM-JAY and private claims: desk, doctor and nurse (demo data; payer side SIMULATED)", 3400)
        await cap(pg, "We follow ONE patient, Suresh Babu, through six steps: " + STEPS, 3400)
        # ---- 1 desk
        await login(pg, "swathi"); await pg.wait_for_selector(".waiting")
        await cap(pg, "Desk home = 'Waiting on me': every task across all cases, nearest deadline first, with the reason. Each case row shows whose turn it is", 4200)
        await pg.goto(BASE + "/#/case/c4/overview"); await pg.wait_for_selector(".journey")
        await cap(pg, "STEP 1 of 6 · Arrival & registration. The journey bar is on every case: current step, done steps, whose turn, next action and its deadline", 4200)
        await pg.wait_for_selector("[data-card]"); await pg.click("[data-card]"); await toast(pg)
        await cap(pg, "Beneficiary verified (Aadhaar check is simulated) → the case is handed to the doctor", 3000)
        # ---- 2 doctor
        await logout(pg); await login(pg, "dr.rao"); await pg.wait_for_selector(".waiting")
        await cap(pg, "Doctor home = 'Waiting on me': notes to dictate, sign-offs, rounds, nurse alerts, discharges. Hand-off: 'Registered and verified'", 4200)
        await pg.goto(BASE + "/#/p/c4"); await pg.wait_for_selector("#adm")
        await cap(pg, "STEP 2 of 6 · Doctor's turn: dictate the admission note (Hinglish and Telugu-English work). The 48 h timer is running", 3600)
        await pg.fill("#adm", "Suresh Babu, 33 year old male, pain in the right lower abdomen for 2 days with vomiting and fever. BP 120/80, pulse 92, temperature 100.4. "
                              "USG abdomen shows an inflamed appendix 9 mm with a faecolith. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy tomorrow, stay 3 days, general ward.")
        await pg.wait_for_timeout(1200); await pg.click("#adm_go"); await toast(pg); await pg.wait_for_selector("#so_preauth")
        await cap(pg, "The note becomes a pre-auth draft with a checklist of what is still missing", 3000)
        await scroll(pg, "#so_preauth")
        await pg.locator("#so_preauth .so_reg").fill(REG["dr.rao"]); await pg.locator("#so_preauth .so_pin").fill("1234")
        await pg.locator("#so_preauth [data-sign=preauth]").click(); await toast(pg)
        await pg.evaluate("window.scrollTo(0,0)")
        await cap(pg, "Signed with name, registration no. and PIN (demo grade) → 'Pre-auth pack ready, sent to desk'. The turn moves to the desk", 4200)
        # ---- 3 desk
        await logout(pg); await login(pg, "swathi"); await pg.wait_for_selector(".waiting")
        await cap(pg, "STEP 3 of 6 · back on the desk: the hand-off is in 'Waiting on me'. Pre-auth must go within 48 h; a payer query must be answered in 2 h", 4400)
        await pg.goto(BASE + "/#/case/c4/documents"); await pg.wait_for_selector(".doc")
        await upload_all(pg, "#tab .card >> nth=0", ".doc")
        await pg.goto(BASE + "/#/case/c4/preauth"); await pg.wait_for_selector("#pk_go"); await pg.click("#pk_go"); await toast(pg)
        await pg.wait_for_selector("#ready"); await pg.click("#ready"); await toast(pg); await pg.wait_for_selector("#pa_send")
        await cap(pg, "Documents in, package confirmed, marked ready. Sending is the desk's job", 3000)
        await pg.select_option("#pa_out", "approve"); await pg.click("#pa_send"); await toast(pg)
        await pg.evaluate("window.scrollTo(0,0)")
        await cap(pg, "Pre-auth approved (SIMULATED TMS reply) → STEP 4 of 6: treatment. Now it is the nurse's turn", 4200)
        # ---- 4 nurse
        await logout(pg); await login(pg, "sister.lakshmi"); await pg.wait_for_selector(".waiting")
        await cap(pg, "Nurse home = 'Waiting on me': vitals and medicine rounds due, charts missing for the claim", 3800)
        await pg.goto(BASE + "/#/sweep"); await pg.wait_for_selector("#sweep_text")
        await pg.click("[data-sample=sweep_text]")
        await pg.fill("#sweep_text", "Bed 2 Suresh Babu, temp 101.4, pulse 104, no wait 102, BP 118/76, SpO2 97; inj ceftriaxone 1 gram IV given, tab paracetamol 650 given. "
                                     "Bed 4 Ramesh, temperature 99, pulse 84, sugar 142, took diet well.")
        await cap(pg, "Bedside sweep: the nurse dictates several beds in one go (English, Hinglish or Telugu-English)", 3600)
        await pg.click("#sw_go"); await pg.wait_for_selector(".part")
        await cap(pg, "Split per bed with a confidence; 'no wait 102' was understood; the abnormal reading is flagged for the doctor (an alert only, no advice)", 4600)
        await scroll(pg, "#n_save"); await pg.click("#n_save"); await toast(pg)
        await cap(pg, "Confirmed → TPR chart, drug chart and nursing notes are built. They also count as PM-JAY claim documents", 4000)
        # ---- 5 doctor
        await logout(pg); await login(pg, "dr.rao"); await pg.wait_for_selector(".waiting")
        await cap(pg, "The doctor's 'Waiting on me' now leads with the nurse's alert: 'Hand-off: nurse alert'", 3600)
        await pg.goto(BASE + "/#/p/c4/note"); await pg.wait_for_selector(".alertbar")
        await cap(pg, "Alert on the case, with the thresholds. The doctor acknowledges it; ClaimVoice never suggests treatment", 3800)
        await pg.click("#ack_alert"); await toast(pg)
        await pg.wait_for_selector("#note")
        await pg.fill("#note", "Post-op day 2, afebrile after the nurse's alert was reviewed, pain 2 out of 10, wound clean, tolerating oral diet. Plan discharge today.")
        await pg.click("#note_go"); await toast(pg)
        await cap(pg, "Daily round note dictated and saved (the claim file needs the daily notes)", 3000)
        await pg.goto(BASE + "/#/p/c4/discharge"); await pg.wait_for_selector("#dis")
        await pg.fill("#dis", "Post-op day 2, laparoscopic appendicectomy done, wound healthy, afebrile, tolerating diet. Condition at discharge stable. "
                              "Discharge on paracetamol and pantoprazole. Follow up after 1 week for suture removal.")
        await pg.fill("#dis_surg", "2026-12-11"); await pg.click("#dis_go"); await toast(pg); await pg.wait_for_selector("#so_discharge")
        await cap(pg, "STEP 5 of 6 · Discharge: the doctor dictates the summary first, then signs", 3200)
        await scroll(pg, "#so_discharge")
        await pg.locator("#so_discharge .so_reg").fill(REG["dr.rao"]); await pg.locator("#so_discharge .so_pin").fill("1234")
        await pg.locator("#so_discharge [data-sign=discharge]").click(); await toast(pg)
        await pg.evaluate("window.scrollTo(0,0)")
        await cap(pg, "Signed → 'Discharge pack: summary signed, sent to desk'", 3200)
        # ---- 5/6 desk
        await logout(pg); await login(pg, "swathi"); await pg.wait_for_selector(".waiting")
        await pg.goto(BASE + "/#/case/c4/discharge"); await pg.wait_for_selector("#dis_send")
        await cap(pg, "The desk builds the discharge pack (photo, feedback form, consent) and updates TMS (simulated)", 3600)
        await upload_all(pg, "#tab .card >> nth=0", "#dis_send")
        await pg.click("#dis_send"); await toast(pg); await pg.wait_for_selector("#b_no")
        await pg.fill("#b_no", "SSM/IP/26-3107"); await pg.fill("#b_date", "2026-12-12"); await pg.fill("#b_amt", "28000")
        await pg.click("#cl_save"); await toast(pg); await pg.wait_for_selector("#b_no")
        await upload_all(pg, "#tab .card >> nth=1", "#b_no")
        await pg.evaluate("window.scrollTo(0,0)")
        await cap(pg, "STEP 6 of 6 · Claim by day 15: the nurse's charts appear in the claim documents; the desk checks the blockers", 4200)
        await scroll(pg, "#cl_send")
        await pg.select_option("#cl_out", "approve"); await pg.click("#cl_send"); await toast(pg)
        await pg.evaluate("window.scrollTo(0,0)")
        await cap(pg, "Claim submitted; the payer's decision is SIMULATED. Settlement, queries, deductions and resubmissions follow the same bar", 4200)
        # ---- tail
        await pg.goto(BASE + "/#/case/c9/overview"); await pg.wait_for_selector(".journey.private")
        await cap(pg, "A private TPA patient follows the same six steps: cashless request, 3 h discharge authorisation, settlement", 4200)
        await pg.keyboard.press("Control+k"); await pg.fill("#cmd", "")
        await pg.type("#cmd", "what's waiting on me", delay=35); await pg.keyboard.press("Enter"); await pg.wait_for_selector("#dlg[open]")
        await cap(pg, "By voice: 'what's waiting on me' lists the tasks; 'next task' jumps to the next one", 4200)
        await pg.click("#dlg [data-v=close]")
        await pg.goto(BASE + "/#/evals"); await pg.wait_for_timeout(1200)
        await cap(pg, "Evals: voice coverage now includes the nurse, plus rules vs AI vs hybrid on held-out sets", 3600)
        await pg.goto(BASE + "/#/about"); await pg.wait_for_timeout(800)
        await cap(pg, "Everything simulated is listed here. No real TMS, NHCX or insurer connection.", 3200)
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
