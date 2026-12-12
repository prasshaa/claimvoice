"""Role walkthrough videos (one per person) following the story patient Suresh Babu (Ward A / Bed 2, PM-JAY).

    # fresh server, AI off (deterministic), then:
    CHROME=/usr/bin/google-chrome python scripts/walkthrough_videos.py http://localhost:3500 docs/walkthroughs [desk|doctor|nurse|desk2|admin ...]

Each video starts from a reset ward. Steps that belong to an earlier video are fast-forwarded OFF CAMERA in a separate browser
context (same clicks, not recorded). Silent, big captions; every payer reply shown is SIMULATED. Output: MP4 (H.264, 1280x800).
"""
import asyncio, base64, os, shutil, subprocess, sys, tempfile
from playwright.async_api import async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3500"
OUT = sys.argv[2] if len(sys.argv) > 2 else "docs/walkthroughs"
WHICH = sys.argv[3:] or ["desk", "doctor", "nurse", "desk2"]
IMG = "/tmp/claimvoice_demo_photo.png"
REG = "TSMC/2011/04471"
W, H = 1280, 800
ADM = ("Suresh Babu, 33 year old male, pain in the right lower abdomen for 2 days with vomiting and fever. BP 120/80, pulse 92, temperature 100.4. "
       "USG abdomen shows an inflamed appendix 9 mm with a faecolith. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy tomorrow, stay 3 days, general ward.")
NURSE = ("Bed 2 Suresh Babu, temp 101.4, pulse 104, no wait 102, BP 118/76, SpO2 97; inj ceftriaxone 1 gram IV given, patient comfortable. "
         "Bed 4 Ramesh, pulse 84, sugar 142, took diet well.")
NOTE = "Post-op day 2, afebrile after the nurse's alert was reviewed, pain 2 out of 10, wound clean, tolerating oral diet. Plan discharge today."
DIS = ("Post-op day 2, laparoscopic appendicectomy done, wound healthy, afebrile, tolerating diet. Condition at discharge stable. "
       "Discharge on paracetamol and pantoprazole. Follow up after 1 week for suture removal.")


# ---------------------------------------------------------------- helpers
class Vid:
    def __init__(self, pg, tag):
        self.pg, self.tag = pg, tag

    async def cap(self, text, hl=None, wait=None, scroll=True):
        pg = self.pg
        await pg.evaluate("""([t, tag]) => {
          let s = document.getElementById('cv_style'); if (!s) { s = document.createElement('style'); s.id = 'cv_style';
            s.textContent = '.cv-hl{outline:4px solid #f59e0b!important;outline-offset:3px;border-radius:8px;position:relative;z-index:50}'; document.head.appendChild(s); }
          let d = document.getElementById('cv_cap'); if (!d) { d = document.createElement('div'); d.id = 'cv_cap';
            d.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:99999;background:rgba(15,23,42,.93);color:#fff;font:600 24px/1.35 Inter,system-ui,sans-serif;padding:16px 36px 18px;text-align:center;min-height:84px;pointer-events:none;display:flex;align-items:center;justify-content:center';
            document.body.appendChild(d); }
          d.textContent = t;
          let b = document.getElementById('cv_tag'); if (!b) { b = document.createElement('div'); b.id = 'cv_tag';
            b.style.cssText = 'position:fixed;right:14px;top:62px;z-index:99998;background:#0f766e;color:#fff;font:700 15px Inter,system-ui,sans-serif;padding:6px 12px;border-radius:999px;box-shadow:0 2px 8px rgba(0,0,0,.25)';
            document.body.appendChild(b); }
          b.textContent = tag;
          document.querySelectorAll('.cv-hl').forEach(e => e.classList.remove('cv-hl')); }""", [text, self.tag])
        if hl:
            loc = pg.locator(hl).first
            try:
                await loc.wait_for(state="attached", timeout=4000)
                if scroll:
                    await loc.evaluate("e => e.scrollIntoView({block:'center', behavior:'instant'})")
                await loc.evaluate("e => e.classList.add('cv-hl')")
            except Exception as e:  # keep recording even if a highlight target is missing
                print("   (no highlight for", hl, ")")
        await pg.wait_for_timeout(wait or min(5200, 1700 + 34 * len(text)))

    async def top(self):
        await self.pg.evaluate("window.scrollTo(0,0)"); await self.pg.wait_for_timeout(500)


async def toast(pg, wait=900):
    try:
        await pg.locator("#toast").wait_for(state="visible", timeout=8000)
    except Exception:
        pass
    await pg.wait_for_timeout(wait)


async def login(pg, user):
    await pg.goto(BASE + "/"); await pg.wait_for_selector("#lf")
    await pg.click(f"[data-u='{user}']"); await pg.wait_for_selector("#who:not([hidden])"); await pg.wait_for_timeout(700)


async def logout(pg):
    await pg.click("#logout"); await pg.wait_for_selector("#lf"); await pg.wait_for_timeout(400)


async def dictate(pg, sel, text, delay=7):
    """Types text into a box like Wispr Flow would (fast, visible)."""
    await pg.click(sel); await pg.fill(sel, ""); await pg.type(sel, text, delay=delay)
    await pg.wait_for_timeout(400)


async def upload_all(pg, scope, wait_sel):
    for _ in range(14):
        inp = pg.locator(scope).locator(".doc:has(.chip.bad) input[data-up], .doc:has(.chip.warn) input[data-up]")
        if await inp.count() == 0: break
        await inp.first.set_input_files(IMG); await toast(pg, 300); await pg.wait_for_selector(wait_sel)


async def reset(p):
    rq = await p.request.new_context(base_url=BASE)
    tok = (await (await rq.post("/api/login", data={"username": "admin", "password": "demo123"})).json())["token"]
    await rq.post("/api/demo/reset", headers={"Authorization": "Bearer " + tok}, data={})


# ------------------------------------------------- off-camera fast-forward (same clicks as the e2e journey, not recorded)
async def ff(b, upto):
    order = ["verify", "admission", "preauth", "nurse", "discharge"]
    ctx = await b.new_context(viewport={"width": W, "height": H}); pg = await ctx.new_page()
    async def T(): await toast(pg, 200)
    await login(pg, "swathi")
    await pg.goto(BASE + "/#/case/c4/overview"); await pg.wait_for_selector("[data-card]"); await pg.click("[data-card]"); await T()
    if order.index(upto) >= 1:
        await logout(pg); await login(pg, "dr.rao"); await pg.goto(BASE + "/#/p/c4"); await pg.wait_for_selector("#adm")
        await pg.fill("#adm", ADM); await pg.click("#adm_go"); await T(); await pg.wait_for_selector("#so_preauth")
        await pg.locator("#so_preauth .so_reg").fill(REG); await pg.locator("#so_preauth .so_pin").fill("1234")
        await pg.locator("#so_preauth [data-sign=preauth]").click(); await T()
    if order.index(upto) >= 2:
        await logout(pg); await login(pg, "swathi")
        await pg.goto(BASE + "/#/case/c4/documents"); await pg.wait_for_selector(".doc"); await upload_all(pg, "#tab .card >> nth=0", ".doc")
        await pg.goto(BASE + "/#/case/c4/preauth"); await pg.wait_for_selector("#pk_go"); await pg.click("#pk_go"); await T()
        await pg.wait_for_selector("#ready"); await pg.click("#ready"); await T(); await pg.wait_for_selector("#pa_send")
        await pg.select_option("#pa_out", "approve"); await pg.click("#pa_send"); await T()
    if order.index(upto) >= 3:
        await logout(pg); await login(pg, "sister.lakshmi"); await pg.goto(BASE + "/#/sweep"); await pg.wait_for_selector("#sweep_text")
        await pg.fill("#sweep_text", NURSE); await pg.click("#sw_go"); await pg.wait_for_selector(".part"); await pg.click("#n_save"); await T()
    if order.index(upto) >= 4:
        await logout(pg); await login(pg, "dr.rao")
        await pg.goto(BASE + "/#/p/c4/note"); await pg.wait_for_selector(".alertbar"); await pg.click("#ack_alert"); await T()
        await pg.wait_for_selector("#note"); await pg.fill("#note", NOTE); await pg.click("#note_go"); await T()
        await pg.goto(BASE + "/#/p/c4/discharge"); await pg.wait_for_selector("#dis"); await pg.fill("#dis", DIS); await pg.fill("#dis_surg", "2026-12-11")
        await pg.click("#dis_go"); await T(); await pg.wait_for_selector("#so_discharge")
        await pg.locator("#so_discharge .so_reg").fill(REG); await pg.locator("#so_discharge .so_pin").fill("1234")
        await pg.locator("#so_discharge [data-sign=discharge]").click(); await T()
    await ctx.close()


async def record(p, b, name, tag, fn, ffto=None, user_first=None):
    await reset(p)
    if ffto: await ff(b, ffto)
    vdir = tempfile.mkdtemp()
    ctx = await b.new_context(viewport={"width": W, "height": H}, record_video_dir=vdir, record_video_size={"width": W, "height": H})
    pg = await ctx.new_page(); v = Vid(pg, tag)
    errs = []
    pg.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
    try:
        await fn(pg, v, b)
    finally:
        await ctx.close()
    webm = [f for f in os.listdir(vdir) if f.endswith(".webm")][0]
    out = os.path.join(OUT, name)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", os.path.join(vdir, webm), "-vf", "fps=25,format=yuv420p", "-c:v", "libx264", "-preset", "slow",
                    "-crf", "26", "-movflags", "+faststart", out], check=True)
    shutil.rmtree(vdir, ignore_errors=True)
    dur = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out]).decode().strip()
    print(f"== {name}: {float(dur):.0f} s, {os.path.getsize(out)/1e6:.1f} MB; page errors: {errs or 'none'}")


# =============================================================== 01 DESK · registration → pre-auth
async def v_desk(pg, v, b):
    await pg.goto(BASE + "/"); await pg.wait_for_selector("#lf")
    await v.cap("VIDEO 1 of 4 · The INSURANCE DESK (Arogya Mitra). One patient: Suresh Babu, Ward A / Bed 2, PM-JAY. Payer replies are SIMULATED.", None, 5200)
    await v.cap("Who logs in as what: desk = swathi, doctor = dr.rao, nurse = sister.lakshmi. Password demo123. The desk logs in as Swathi.", ".stack", 5000)
    await pg.click("[data-u='swathi']"); await pg.wait_for_selector(".waiting"); await pg.wait_for_timeout(700)
    await v.cap("The green line at the top of every screen says what the screen is for and who uses it.", ".purpose")
    await v.cap("“Waiting on me”: the desk's to-do list across ALL patients. Nearest deadline first, with the reason.", ".waiting")
    await v.cap("Every patient is a row: journey (6 dots), package, documents done, checks, deadline, next step.", "table.resp")
    await v.cap("Suresh Babu: Registered 41 hours ago. Pre-auth must start within 48 hours. Open his case.", "tr.click:has-text('Suresh Babu')")
    await pg.click("tr.click:has-text('Suresh Babu')"); await pg.wait_for_selector(".journey"); await pg.wait_for_timeout(600)
    await v.cap("The JOURNEY BAR is on every case: 6 steps, from Arrival to Claim. The ring marks the current step.", ".jsteps")
    await v.cap("Under it: whose turn it is (Desk), what to do next, the deadline timer, and a Go button that jumps there.", ".jnow")
    await v.cap("Tabs hold the desk's work: Overview, Pre-auth, Documents, Queries, Discharge & claim, Hand-offs.", ".tabs", 3200)
    await v.cap("Step 1 · Eligibility: is this patient's PM-JAY card valid? The card number comes from the registration.", "#tab .card >> nth=0")
    await pg.click("[data-card]"); await toast(pg, 1200)
    task = asyncio.create_task(ff_admission_only(b))   # the doctor's part (video 2) runs off camera while we explain the hand-off
    await v.cap("Verified (the Aadhaar/BIS check is simulated in this demo). The case is handed to the doctor.", None)
    await v.top(); await v.cap("The journey bar now says: Doctor's turn. The doctor dictates and signs the admission note (video 2); we skip ahead.", ".journey", 4500)
    await task
    await pg.goto(BASE + "/#/queue"); await pg.wait_for_selector(".waiting"); await pg.wait_for_timeout(500)
    await v.cap("The hand-off appears in “Waiting on me”: pre-auth pack ready from the doctor. 48-hour clock running.", ".waiting")
    await pg.goto(BASE + "/#/case/c4/preauth"); await pg.wait_for_selector("#pk_go"); await pg.wait_for_timeout(600)
    await v.cap("Step 3 · Pre-auth tab. Left: the pre-auth form in TMS layout, filled from the doctor's words. Missing items are flagged.", "#tab .card >> nth=0")
    await v.cap("PDF packet: “Download PDF” gives the pages in TMS order. The desk copies these into TMS and uploads the files. (TMS is SIMULATED here.)", "a[href*='preauth.pdf']")
    await v.cap("Right side: the suggested PM-JAY package with reasons, and what the payer needs said. Confirm the package.", "#pk_go")
    await pg.click("#pk_go"); await toast(pg, 700)
    await pg.goto(BASE + "/#/case/c4/documents"); await pg.wait_for_selector(".doc"); await pg.wait_for_timeout(500)
    await v.cap("Documents tab: the papers PM-JAY needs. Red = missing, green = uploaded. Upload each one.", ".doc >> nth=0")
    await upload_all(pg, "#tab .card >> nth=0", ".doc")
    await pg.goto(BASE + "/#/case/c4/preauth"); await pg.wait_for_selector("#ready"); await pg.wait_for_timeout(500)
    await v.cap("“Mark ready to send” is enabled only when nothing is missing. Then pick the simulated payer reply and send.", "#ready")
    await pg.click("#ready"); await toast(pg, 700); await pg.wait_for_selector("#pa_send")
    await pg.select_option("#pa_out", "approve")
    await v.cap("The desk chooses the SIMULATED payer reply (here: Approve) so we can show each outcome. Send to TMS.", "#pa_out")
    await pg.click("#pa_send"); await toast(pg, 1200); await v.top()
    await v.cap("Pre-auth approved (SIM- reference). Journey: step 4, Treatment. The turn passes to the nurse and doctor.", ".journey")
    await pg.goto(BASE + "/#/case/c4/handoffs"); await pg.wait_for_timeout(900)
    await v.cap("Hand-offs tab: who passed this case to whom, and the PDF packets for TMS. Next: video 2, the doctor.", "#tab")


async def ff_admission_only(b):
    ctx = await b.new_context(viewport={"width": W, "height": H}); pg = await ctx.new_page()
    await login(pg, "dr.rao"); await pg.goto(BASE + "/#/p/c4"); await pg.wait_for_selector("#adm")
    await pg.fill("#adm", ADM); await pg.click("#adm_go"); await toast(pg, 200); await pg.wait_for_selector("#so_preauth")
    await pg.locator("#so_preauth .so_reg").fill(REG); await pg.locator("#so_preauth .so_pin").fill("1234")
    await pg.locator("#so_preauth [data-sign=preauth]").click(); await toast(pg, 200); await ctx.close()


async def login_again_if_needed(pg):
    pass


# =============================================================== 02 DOCTOR
async def v_doctor(pg, v, b):
    await pg.goto(BASE + "/"); await pg.wait_for_selector("#lf")
    await v.cap("VIDEO 2 of 4 · The DOCTOR (dr.rao). Dictates notes at the bedside and signs. Wispr Flow types; ClaimVoice never records audio.", None, 5400)
    await pg.click("[data-u='dr.rao']"); await pg.wait_for_selector(".waiting"); await pg.wait_for_timeout(700)
    await v.cap("Doctor home: “Waiting on me” lists what only a doctor can do: dictate, sign, review nurse alerts.", ".waiting")
    await v.cap("Under it, every patient in the ward with the ONE thing needed from you.", ".pcard >> nth=0")
    await pg.keyboard.press("Control+k"); await pg.fill("#cmd", ""); await pg.type("#cmd", "how many patients are under me", delay=40)
    await v.cap("The command bar answers ward questions. Type or dictate: “how many patients are under me”.", "#cmd", 3600)
    await pg.keyboard.press("Enter"); await pg.wait_for_selector(".askpts a"); await pg.wait_for_timeout(500)
    await v.cap("Answer comes from the saved cases only (never invented). Tap a name to open that patient. Also: “any fever or alerts”.", "#cmdout", 5000)
    await pg.click("#ask_x"); await pg.wait_for_timeout(300)
    await v.cap("“Start rounds” (below) lets you dictate all patients in one go. First: Suresh Babu, who the desk just verified.", "a[href='#/rounds']")
    await pg.click(".pcard:has-text('Suresh Babu')"); await pg.wait_for_selector("#adm"); await pg.wait_for_timeout(500)
    await v.cap("Case page: the same JOURNEY BAR. Step 2, Doctor's turn: dictate the admission note. 48-hour clock shown.", ".journey")
    await v.cap("Click the box and speak with Wispr Flow (or type). Here the text is pasted as if Wispr Flow typed it.", "#adm")
    await dictate(pg, "#adm", ADM)
    await v.cap("While you speak, the checklist ticks off what the PM-JAY payer needs said: age, complaint, vitals, USG, diagnosis, plan...", "#adm_guide")
    await v.cap("“Structure & check” (desk screens) is NOT a recorder: it only tidies text that Wispr Flow already typed. Doctors see this live checklist.", "#adm_guide", 5600)
    await pg.click("#adm_go"); await toast(pg, 1500)
    await v.cap("Saved. Package suggested from the diagnosis (SG017B lap appendicectomy) and how many payer items are covered.", ".note.ok")
    await v.cap("Chips show items still MISSING. Speak just that item in “Fill a gap by voice” and press Add.", "#fix_item", 4500)
    await pg.wait_for_selector("#so_preauth")
    await v.cap("Sign-off: the doctor types name, registration number and PIN (demo PIN 1234). Nothing goes to the desk unsigned.", "#so_preauth")
    await pg.locator("#so_preauth .so_reg").fill(REG); await pg.locator("#so_preauth .so_pin").fill("1234"); await pg.wait_for_timeout(800)
    await pg.locator("#so_preauth [data-sign=preauth]").click(); await toast(pg, 1500); await v.top()
    await v.cap("Signed: “Pre-auth pack ready, sent to desk”. The journey bar now says it is the desk's turn.", ".journey")
    await pg.goto(BASE + "/#/rounds"); await pg.wait_for_selector("#rounds"); await pg.wait_for_timeout(500)
    await v.cap("ROUNDS: dictate every patient in one go. Say bed or name and the findings, in any order, English/Hinglish/Telugu-English.", "#rounds")
    await pg.click("[data-sample=rounds]"); await pg.wait_for_timeout(900)
    await v.cap("(Sample round text, as if Wispr Flow typed it.) Press “Split by patient”.", "#split")
    await pg.click("#split"); await pg.wait_for_selector(".seg"); await pg.wait_for_timeout(700)
    await v.cap("It splits the text per patient, matches bed and name, and shows a confidence for each part.", ".seg >> nth=0")
    await v.cap("Unsure parts stay “Unassigned” until you pick the patient. Nothing is saved until you press Save all.", ".seg.low >> nth=0", 4800)
    await pg.click("#saveall"); await toast(pg, 1500)
    await v.cap("Saved as notes and drafts for each patient; the desk sees them at once. Undo is one click. Next: video 3, the nurse.", "#saved")


# =============================================================== 03 NURSE
async def v_nurse(pg, v, b):
    await pg.goto(BASE + "/"); await pg.wait_for_selector("#lf")
    await v.cap("VIDEO 3 of 4 · The WARD NURSE (sister.lakshmi). Charts vitals and medicines at the bedside. Suresh is now in treatment.", None, 5200)
    await pg.click("[data-u='sister.lakshmi']"); await pg.wait_for_selector(".waiting"); await pg.wait_for_timeout(700)
    await v.cap("Nurse home. “Waiting on me”: vitals and medicine rounds that are due, and charts still missing for the claim.", ".waiting")
    await v.cap("“My ward”: each patient's last vitals, what is due next, chart status and any alert with the doctor.", "table.resp")
    await v.cap("Nurses can chart and read every case. They cannot sign off or send anything to the payer (we try it at the end).", ".purpose")
    await pg.click("a[href='#/sweep']"); await pg.wait_for_selector("#sweep_text"); await pg.wait_for_timeout(500)
    await v.cap("Bedside sweep: dictate one bed or many. Say the bed or name first. English, Hinglish or Telugu-English.", "#sweep_text")
    await dictate(pg, "#sweep_text", NURSE)
    await v.cap("The text above is exactly what the nurse says, typed by Wispr Flow. Note the self-correction: “pulse 104, no wait 102”.", "#sweep_text")
    await pg.click("#sw_go"); await pg.wait_for_selector(".part"); await pg.wait_for_timeout(800)
    await v.cap("Preview, one card per bed, matched to the patient. NOTHING is saved yet; the nurse checks every value.", ".part >> nth=0")
    await v.cap("“You said: no wait 102 → used 102”. The correction was understood.", ".note.info >> nth=0")
    await v.cap("Abnormal values are flagged: the DOCTOR will be alerted. It is an alert only; ClaimVoice gives no clinical advice.", ".note.bad >> nth=0")
    await v.cap("Medicines: drug, dose, route and given / held / refused. Bed 4 (Ramesh) is its own card below.", ".medrow >> nth=0")
    await pg.locator("#n_save").evaluate("e => e.scrollIntoView({block:'center'})"); await pg.wait_for_timeout(600)
    await v.cap("Save to the chart (two beds). Only now is anything stored.", "#n_save", 3200)
    await pg.click("#n_save"); await toast(pg, 1500)
    await v.cap("Saved to 2 charts. 1 alert sent to the doctor. Hand-off: “Nurse alert” appears on the doctor's list.", ".ok-card")
    await pg.goto(BASE + "/#/n/c4"); await pg.wait_for_selector(".chart"); await pg.wait_for_timeout(600)
    await v.cap("Suresh's charts: TPR chart (temp, pulse, BP, SpO2, sugar), drug chart and nursing notes, built from the dictation.", ".chart >> nth=0")
    await v.cap("These three are PM-JAY CLAIM DOCUMENTS. If one is missing before discharge, the nurse is reminded; it never blocks the claim.", ".purpose")
    await pg.keyboard.press("Control+k"); await pg.fill("#cmd", ""); await pg.type("#cmd", "send pre-auth for bed 2", delay=35)
    await v.cap("Try something a nurse must NOT do: type “send pre-auth for bed 2” in the command bar.", "#cmd", 3800)
    await pg.keyboard.press("Enter"); await pg.wait_for_timeout(1500)
    await v.cap("Refused in plain words: nurses cannot sign off or submit to the payer. Ask the doctor or the desk. Next: video 4.", "#cmdout", 5000)


# =============================================================== 04 DESK · discharge → claim
async def v_desk2(pg, v, b):
    await pg.goto(BASE + "/"); await pg.wait_for_selector("#lf")
    await v.cap("VIDEO 4 of 4 · The DESK again. The doctor signed the discharge summary; now the desk builds the claim. (Payer SIMULATED.)", None, 5200)
    await pg.click("[data-u='swathi']"); await pg.wait_for_selector(".waiting"); await pg.wait_for_timeout(700)
    await v.cap("“Waiting on me”: the discharge hand-off from the doctor is at the top, plus a 2-hour payer query for Syed Imran.", ".waiting")
    await pg.goto(BASE + "/#/case/c4/discharge"); await pg.wait_for_selector("#dis_send"); await pg.wait_for_timeout(700)
    await v.cap("Step 5 · Discharge & claim. Left: the discharge summary the doctor signed (NHA format). It was NOT re-typed by the desk.", "#tab .card >> nth=0")
    await v.cap("Upload the discharge pack documents (photo, feedback form, consent), then update discharge in TMS (SIMULATED).", ".doc >> nth=0")
    await upload_all(pg, "#tab .card >> nth=0", "#dis_send")
    await pg.click("#dis_send"); await toast(pg, 1200)
    await v.cap("Discharge updated (SIM- reference). Now the bill details: bill number, date and amount.", "#b_no")
    await pg.fill("#b_no", "SSM/IP/26-3107"); await pg.fill("#b_date", "2026-12-12"); await pg.fill("#b_amt", "28000")
    await pg.click("#cl_save"); await toast(pg, 1000); await pg.wait_for_selector("#b_no")
    await upload_all(pg, "#tab .card >> nth=1", "#b_no")
    await v.cap("Claim documents list: includes the nurse's TPR chart, drug chart and nursing notes, filled from the nurse's dictation.", "text=Claim documents")
    await v.cap("DEADLINES: the green chip shows time left to file (due by day 15, hard stop day 45). Journey bar: step 6.", ".journey .jnow")
    await pg.goto(BASE + "/#/case/c4/handoffs"); await pg.wait_for_timeout(800)
    await v.cap("Claim packet (PDF): bill, documents and checks, in TMS order. The desk copies it into TMS. SIMULATED here.", "a[href*='claim.pdf']")
    await pg.goto(BASE + "/#/case/c5/queries"); await pg.wait_for_timeout(1000)
    await v.cap("QUERY REPLY (Syed Imran): the payer asked a question. Pre-auth queries must be answered within 2 hours, at most 2 queries.", "#tab .card >> nth=0")
    await v.cap("Type or dictate the doctor's answer and send it. The box here is where Wispr Flow text goes.", "#tab textarea >> nth=0")
    await pg.goto(BASE + "/#/case/c4/discharge"); await pg.wait_for_selector("#cl_send"); await pg.wait_for_timeout(700)
    await v.cap("Back to Suresh. “Claim is complete”: all documents are in. Choose the simulated payer reply and submit.", "#cl_send")
    await pg.select_option("#cl_out", "approve"); await pg.click("#cl_send"); await toast(pg, 1500); await v.top()
    await v.cap("Claim filed (SIM- reference) before day 15. The bar shows step 6. A query or deduction would stay on this same bar.", ".journey")
    await v.cap("That is one patient, six steps, three people. Every screen says whose turn it is.", ".jsteps", 4200)


# =============================================================== 05 ADMIN
async def v_admin(pg, v, b):
    await pg.goto(BASE + "/"); await pg.wait_for_selector("#lf")
    await v.cap("VIDEO 5 (optional) · ADMIN. Not part of the clinical workflow: sets up and resets the demo ward.", None, 4800)
    await pg.click("[data-u='admin']"); await pg.wait_for_selector("#who:not([hidden])"); await pg.wait_for_timeout(900)
    await pg.goto(BASE + "/#/admin"); await pg.wait_for_selector("#r_name"); await pg.wait_for_timeout(600)
    await v.cap("“Admit / import”: register one patient by hand (name, bed, age, payer, card), as the desk would at arrival.", "#r_name")
    await v.cap("Or import the day's admissions from the hospital system (HIS). Here it is a CSV paste; the live HIS link is simulated.", "textarea >> nth=0")
    await v.cap("“Reset demo” puts all nine demo patients back at their starting points in under a second.", "text=Reset demo >> nth=0")
    await pg.goto(BASE + "/#/evals"); await pg.wait_for_timeout(1300)
    await v.cap("“Evals”: measured accuracy of the rules and the AI on test dictations (synthetic data) plus robustness checks.", ".purpose")
    await pg.goto(BASE + "/#/about"); await pg.wait_for_timeout(1300)
    await v.cap("“What's simulated”: which parts are real and which are stand-ins (payer replies, Aadhaar check, NHCX). Honest list.", ".purpose")
    await v.cap("Voice coverage: 34 of 44 core steps can be done by voice (doctor 13/15, nurse 8/10, desk 13/19).", "text=Voice coverage >> nth=0", 4200)


VIDEOS = {
    "desk": ("01_desk_admission.mp4", "① DESK · swathi", v_desk, "verify_only"),
    "doctor": ("02_doctor.mp4", "② DOCTOR · dr.rao", v_doctor, "verify"),
    "nurse": ("03_nurse.mp4", "③ NURSE · sister.lakshmi", v_nurse, "preauth"),
    "desk2": ("04_desk_discharge_claim.mp4", "④ DESK · swathi", v_desk2, "discharge"),
    "admin": ("05_admin.mp4", "⑤ ADMIN · admin", v_admin, None),
}


async def main():
    open(IMG, "wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))
    os.makedirs(OUT, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch(**({"executable_path": os.environ["CHROME"]} if os.getenv("CHROME") else {}))
        for k in WHICH:
            name, tag, fn, pre = VIDEOS[k]
            print("recording", name)
            # "verify_only" = nothing before the camera; the desk video verifies the card itself
            await record(p, b, name, tag, fn, ffto=None if pre in (None, "verify_only") else pre)
        await b.close()

asyncio.run(main())
