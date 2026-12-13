"""Voiced full-workflow walkthrough (one continuous recording, paced to narration).

    python scripts/walkthrough_voiced.py http://localhost:3600 OUT_DIR lines.json durations.json [--shots]

lines.json: [{id, cap}], durations.json: {id: seconds of narration}. Writes OUT_DIR/full_raw.mp4 and OUT_DIR/timeline.json
({id: start second in the video}). Server must be fresh with AI off (./start.sh --reset --no-ai). Payer/TMS replies are SIMULATED.
"""
import asyncio, base64, json, os, shutil, subprocess, sys, tempfile, time
from playwright.async_api import async_playwright

BASE, OUT, LINES, DURS = sys.argv[1:5]
SHOTS = "--shots" in sys.argv
CAP = {l["id"]: l["cap"] for l in json.load(open(LINES))}
DUR = json.load(open(DURS))
IMG = "/tmp/claimvoice_demo_photo.png"
REG = "TSMC/2011/04471"
W, H = 1280, 800
GAP = 0.45
ADM = ("Suresh Babu, 33 year old male, pain in the right lower abdomen for 2 days with vomiting and fever. BP 120/80, pulse 92, temperature 100.4. "
       "USG abdomen shows an inflamed appendix 9 mm with a faecolith. Diagnosis acute appendicitis. Plan laparoscopic appendicectomy tomorrow, stay 3 days, general ward.")
NURSE = ("Bed 2 Suresh Babu, temp 101.4, pulse 104, no wait 102, BP 118/76, SpO2 97; inj ceftriaxone 1 gram IV given, patient comfortable. "
         "Bed 4 Ramesh, pulse 84, sugar 142, took diet well.")
NOTE = "Post-op day 2, afebrile after the nurse's alert was reviewed, pain 2 out of 10, wound clean, tolerating oral diet. Plan discharge today."
DIS = ("Post-op day 2, laparoscopic appendicectomy done, wound healthy, afebrile, tolerating diet. Condition at discharge stable. "
       "Discharge on paracetamol and pantoprazole. Follow up after 1 week for suture removal.")
HING = ("54 saal ki female, known diabetic, metformin pe hai 10 saal se. Sugar bahut high hai, GRBS 486, do din se vomiting. BP 100 by 70, pulse 112, SpO2 97. "
        "Diagnosis diabetic ketoacidosis. Insulin infusion aur IV fluids, ICU monitoring chahiye 3 din. Estimate 65 thousand.")

PAINT = """([cap, tag, card]) => {
  let s = document.getElementById('cv_style'); if (!s) { s = document.createElement('style'); s.id = 'cv_style';
    s.textContent = '.cv-hl{outline:4px solid #f59e0b!important;outline-offset:3px;border-radius:8px;position:relative;z-index:50}'; document.head.appendChild(s); }
  let d = document.getElementById('cv_cap'); if (!d) { d = document.createElement('div'); d.id = 'cv_cap';
    d.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:99999;background:rgba(15,23,42,.92);color:#fff;font:500 21px/1.38 Inter,system-ui,sans-serif;padding:12px 40px 14px;text-align:center;min-height:74px;pointer-events:none;display:flex;align-items:center;justify-content:center';
    document.body.appendChild(d); }
  d.textContent = cap || ''; d.style.display = cap ? 'flex' : 'none';
  let b = document.getElementById('cv_tag'); if (!b) { b = document.createElement('div'); b.id = 'cv_tag';
    b.style.cssText = 'position:fixed;right:14px;top:62px;z-index:99998;background:#b45309;color:#fff;font:700 16px Inter,system-ui,sans-serif;padding:7px 14px;border-radius:999px;box-shadow:0 2px 10px rgba(0,0,0,.3)';
    document.body.appendChild(b); }
  b.textContent = tag || ''; b.style.display = tag ? 'block' : 'none';
  let c = document.getElementById('cv_card'); if (!c) { c = document.createElement('div'); c.id = 'cv_card';
    c.style.cssText = 'position:fixed;inset:0;z-index:99990;background:#faf7f0;color:#1c1917;display:flex;flex-direction:column;align-items:center;justify-content:center;font-family:Inter,system-ui,sans-serif;text-align:center;padding:40px 80px 120px;pointer-events:none';
    document.body.appendChild(c); }
  if (card) { c.innerHTML = card; c.style.display = 'flex'; } else { c.style.display = 'none'; }
}"""

def card_html(kicker, title, sub="", extra=""):
    return (f"<div style='font:700 18px Inter;letter-spacing:.14em;text-transform:uppercase;color:#b45309;margin-bottom:18px'>{kicker}</div>"
            f"<div style='font:400 58px/1.1 Georgia,serif;max-width:1000px'>{title}</div>"
            f"<div style='font:400 23px/1.5 Inter;color:#57534e;margin-top:22px;max-width:900px'>{sub}</div>{extra}")


class Show:
    def __init__(self, pg):
        self.pg, self.t0, self.tl, self.tag, self.capt, self.card, self.n = pg, None, {}, "", "", None, 0

    async def paint(self):
        try:
            await self.pg.evaluate(PAINT, [self.capt, self.tag, self.card])
        except Exception as e:
            print("   paint failed", e)

    async def hl(self, sel):
        pg = self.pg
        await pg.evaluate("() => document.querySelectorAll('.cv-hl').forEach(e => e.classList.remove('cv-hl'))")
        if not sel: return
        loc = pg.locator(sel).first
        try:
            await loc.wait_for(state="attached", timeout=4000)
            await loc.evaluate("e => e.scrollIntoView({block:'center', behavior:'instant'})")
            await loc.evaluate("e => e.classList.add('cv-hl')")
        except Exception:
            print("   (no highlight for", sel, ")")

    async def say(self, lid, hl=None, action=None, card=None, post=None, hl_after=None):
        """Narration line lid starts now: caption on, optional highlight, run action meanwhile, hold for the line's length."""
        t = time.monotonic() - self.t0
        self.tl[lid] = round(t, 3)
        self.capt = CAP[lid]
        if card is not None: self.card = card
        await self.paint()
        if hl: await self.hl(hl)
        if action:
            await action()
            await self.paint()
            if hl_after: await self.hl(hl_after)
        end = self.t0 + t + DUR[lid] + GAP
        rest = end - time.monotonic()
        if rest > 0: await self.pg.wait_for_timeout(int(rest * 1000))
        else: print(f"   {lid}: action overran narration by {-rest:.1f}s")
        if SHOTS:
            self.n += 1; await self.pg.screenshot(path=os.path.join(OUT, "shots", f"{self.n:02d}_{lid}.png"))
        if post: await post(); await self.paint()

    async def nocard(self):
        self.card = None; await self.paint()


async def toast(pg, wait=700):
    try: await pg.locator("#toast").wait_for(state="visible", timeout=8000)
    except Exception: pass
    await pg.wait_for_timeout(wait)


async def login(pg, user):
    if not await pg.locator("#lf").is_visible():
        await pg.goto(BASE + "/")
    try:
        await pg.wait_for_selector("#lf", timeout=8000)
    except Exception:
        await pg.screenshot(path="/tmp/cv_login_fail.png"); print("   login: #lf not visible, url", pg.url); raise
    await pg.click(f"[data-u='{user}']"); await pg.wait_for_selector("#who:not([hidden])"); await pg.wait_for_timeout(500)


async def logout(pg):
    try:
        await pg.click("#logout", timeout=3000); await pg.wait_for_selector("#lf"); await pg.wait_for_timeout(300)
    except Exception:
        await pg.goto(BASE + "/")


async def switch(pg, user):
    await logout(pg); await login(pg, user)


async def dictate(pg, sel, text, delay=12):
    await pg.click(sel); await pg.fill(sel, ""); await pg.type(sel, text, delay=delay); await pg.wait_for_timeout(300)


async def upload_all(pg, scope, wait_sel):
    for _ in range(14):
        inp = pg.locator(scope).locator(".doc:has(.chip.bad) input[data-up], .doc:has(.chip.warn) input[data-up]")
        if await inp.count() == 0: break
        await inp.first.set_input_files(IMG); await toast(pg, 250); await pg.wait_for_selector(wait_sel)


async def ask(pg, q):
    await pg.keyboard.press("Escape"); await pg.wait_for_timeout(200)
    await pg.keyboard.press("Control+k"); await pg.fill("#cmd", ""); await pg.type("#cmd", q, delay=22)
    await pg.keyboard.press("Enter"); await pg.wait_for_timeout(900)
    ok = await pg.evaluate("() => { const o = document.getElementById('cmdout'); return !!(o && !o.hidden && o.innerText.trim()) }")
    if not ok:
        print("   ask fallback for", q)
        await pg.keyboard.press("Control+k"); await pg.fill("#cmd", q); await pg.keyboard.press("Enter"); await pg.wait_for_timeout(900)
    await pg.evaluate("window.scrollTo(0,0)")


async def story(pg, S):
    async def go(url, sel=None):
        await pg.goto(BASE + url)
        if sel: await pg.wait_for_selector(sel)
        await pg.wait_for_timeout(400)

    # ---------------- what ClaimVoice is
    await pg.goto(BASE + "/"); await pg.wait_for_selector("#lf")
    await S.say("i1", card=card_html("Scaler × Wispr Flow · Builder #0578", "ClaimVoice",
                "Voice-first clinical documentation for insured inpatients, that comes out claim-ready."))
    await S.say("sv1", card=card_html("What ClaimVoice solves", "Say it once. Get complete, claim-ready documentation.",
                "Doctor and nurse dictate with Wispr Flow · the desk gets filled forms, checklists and packets"))
    await S.say("i2", card=card_html("Who uses it", "Desk · Doctor · Nurse",
                "A web app on the hospital's own computer. One patient's story: Suresh Babu · PM-JAY · Ward A, Bed 2"))

    # ---------------- Step 1 desk
    S.tag = "Step 1 · Desk · swathi"
    async def a1act():
        await pg.wait_for_timeout(2500); await S.nocard(); await login(pg, "swathi")
    await S.say("a1", card=card_html("Step 1", "Insurance desk · swathi", "Verification happens in the government portal (TMS). Then the case opens in ClaimVoice."),
                action=a1act, hl_after=".waiting")
    async def open_suresh():
        await pg.click("tr.click:has-text('Suresh Babu')"); await pg.wait_for_selector(".journey"); await pg.wait_for_timeout(300)
    await S.say("a4", action=open_suresh, hl_after=".journey")
    async def verify():
        await pg.wait_for_timeout(1300); await pg.click("[data-card]"); await toast(pg, 500)
    await S.say("a5", hl="#tab .card >> nth=0", action=verify)

    # ---------------- Step 2 doctor
    S.tag = "Step 2 · Doctor · dr.rao"
    async def d1act():
        await switch(pg, "dr.rao"); await S.nocard()
    await S.say("d1", card=card_html("Step 2", "Doctor · dr.rao", "Admission note by voice, then sign-off."), action=d1act, hl_after=".waiting")
    async def adm():
        await pg.click(".pcard:has-text('Suresh Babu')"); await pg.wait_for_selector("#adm"); await pg.wait_for_timeout(200)
        await S.hl("#adm"); await dictate(pg, "#adm", ADM, 9)
    await S.say("d2", action=adm)
    await S.say("d3", hl="#adm_guide")
    async def save_adm():
        await pg.click("#adm_go"); await toast(pg, 400)
    await S.say("d4", action=save_adm, hl_after=".note.ok")
    async def sign_pre():
        await pg.wait_for_selector("#so_preauth"); await S.hl("#so_preauth"); await pg.wait_for_timeout(900)
        await pg.locator("#so_preauth .so_reg").fill(REG); await pg.locator("#so_preauth .so_pin").fill("1234")
        await pg.wait_for_timeout(1200); await pg.locator("#so_preauth [data-sign=preauth]").click(); await toast(pg, 500)
        await pg.evaluate("window.scrollTo(0,0)")
    await S.say("d5", action=sign_pre, hl_after=".journey")

    # ---------------- Step 3 desk pre-auth
    S.tag = "Step 3 · Desk · swathi"
    async def p1act():
        await switch(pg, "swathi"); await S.nocard()
    await S.say("p1", card=card_html("Step 3", "Desk · swathi", "Pre-auth: package, documents, send (payer reply simulated)."), action=p1act, hl_after=".waiting")
    await S.say("p2", action=lambda: go("/#/case/c4/preauth", "#pk_go"), hl_after="#tab .card >> nth=0")
    async def docs():
        await S.hl("#pk_go"); await pg.wait_for_timeout(900); await pg.click("#pk_go"); await toast(pg, 400)
        await go("/#/case/c4/documents", ".doc"); await S.hl(".doc >> nth=0"); await pg.wait_for_timeout(900)
        await upload_all(pg, "#tab .card >> nth=0", ".doc")
    await S.say("p3", action=docs)
    async def send():
        await go("/#/case/c4/preauth", "#ready"); await S.hl("#ready"); await pg.wait_for_timeout(1500)
        await pg.click("#ready"); await toast(pg, 400); await pg.wait_for_selector("#pa_send")
        await pg.select_option("#pa_out", "approve"); await S.hl("#pa_out"); await pg.wait_for_timeout(1800)
        await pg.click("#pa_send"); await toast(pg, 400); await pg.evaluate("window.scrollTo(0,0)"); await S.hl(".journey")
    await S.say("p4", action=send)

    # ---------------- Step 4 nurse
    S.tag = "Step 4 · Nurse · sister.lakshmi"
    async def n1act():
        await switch(pg, "sister.lakshmi"); await S.nocard()
    await S.say("n1", card=card_html("Step 4", "Ward nurse · sister.lakshmi", "Bedside sweep by voice: vitals, medicines, alerts."), action=n1act, hl_after=".waiting")
    async def sweep():
        await pg.click("a[href='#/sweep']"); await pg.wait_for_selector("#sweep_text"); await S.hl("#sweep_text")
        await dictate(pg, "#sweep_text", NURSE, 12)
    await S.say("n2", action=sweep)
    async def split():
        await pg.click("#sw_go"); await pg.wait_for_selector(".part"); await pg.wait_for_timeout(200)
    await S.say("n3", action=split, hl_after=".note.info >> nth=0")
    await S.say("n4", hl=".note.bad >> nth=0")
    async def nsave():
        await pg.locator("#n_save").evaluate("e => e.scrollIntoView({block:'center'})"); await S.hl("#n_save"); await pg.wait_for_timeout(700)
        await pg.click("#n_save"); await toast(pg, 700)
    await S.say("n5", hl=".medrow >> nth=0", post=nsave)
    await S.say("n6", action=lambda: go("/#/n/c4", ".chart"), hl_after=".chart >> nth=0")

    # ---------------- Step 5 doctor
    S.tag = "Step 5 · Doctor · dr.rao"
    async def r1act():
        await switch(pg, "dr.rao"); await S.nocard(); await pg.wait_for_timeout(600)
        await ask(pg, "what's waiting on me"); await S.hl("#cmdout")
    await S.say("r1", card=card_html("Step 5", "Doctor · dr.rao", "Nurse alert, round note, discharge summary."), action=r1act)
    async def rounds():
        try:
            await pg.click("#ask_x", timeout=1500)
        except Exception:
            await pg.keyboard.press("Escape")
        await go("/#/p/c4/note", ".alertbar"); await S.hl(".alertbar"); await pg.wait_for_timeout(1200)
        await pg.click("#ack_alert"); await toast(pg, 300)
        await pg.wait_for_selector("#note"); await S.hl("#note"); await dictate(pg, "#note", NOTE, 4); await pg.click("#note_go"); await toast(pg, 300)
        await go("/#/p/c4/discharge", "#dis"); await S.hl("#dis"); await dictate(pg, "#dis", DIS, 4); await pg.fill("#dis_surg", "2026-12-11")
        await pg.click("#dis_go"); await toast(pg, 300); await pg.wait_for_selector("#so_discharge"); await S.hl("#so_discharge")
        await pg.locator("#so_discharge .so_reg").fill(REG); await pg.locator("#so_discharge .so_pin").fill("1234"); await pg.wait_for_timeout(500)
        await pg.locator("#so_discharge [data-sign=discharge]").click(); await toast(pg, 400)
    await S.say("r3", action=rounds)

    # ---------------- Step 6 desk claim
    S.tag = "Step 6 · Desk · swathi"
    async def to_desk():
        await switch(pg, "swathi"); await go("/#/case/c4/discharge", "#dis_send"); await S.nocard()
    await S.say("c1", card=card_html("Step 6", "Desk · swathi", "Discharge, claim packet, deadline, filing (payer simulated)."), action=to_desk, hl_after="#tab .card >> nth=0")
    async def dsend():
        await upload_all(pg, "#tab .card >> nth=0", "#dis_send"); await S.hl("#dis_send"); await pg.wait_for_timeout(700)
        await pg.click("#dis_send"); await toast(pg, 500)
    async def bill():
        await pg.fill("#b_no", "SSM/IP/26-3107"); await pg.fill("#b_date", "2026-12-12"); await pg.fill("#b_amt", "28000")
        await pg.click("#cl_save"); await toast(pg, 300); await pg.wait_for_selector("#b_no")
        await upload_all(pg, "#tab .card >> nth=1", "#b_no")
    await S.say("c2", hl=".doc >> nth=0", action=dsend, post=bill)
    async def top():
        await pg.evaluate("window.scrollTo(0,0)")
    await S.say("c4", action=top, hl_after=".journey .jnow")
    await S.say("c5", action=lambda: go("/#/case/c5/queries"), hl_after="#tab .card >> nth=0")
    async def file():
        await go("/#/case/c4/discharge", "#cl_send"); await S.hl("#cl_send"); await pg.wait_for_timeout(1200)
        await pg.select_option("#cl_out", "approve"); await pg.wait_for_timeout(600); await pg.click("#cl_send"); await toast(pg, 500)
        await pg.evaluate("window.scrollTo(0,0)"); await S.hl(".journey")
    await S.say("c6", action=file)

    # ---------------- Other ways in
    S.tag = "Other ways in · Doctor · dr.rao"
    async def rnd():
        await switch(pg, "dr.rao"); await S.nocard()
        await go("/#/rounds", "#rounds"); await pg.click("[data-sample=rounds]"); await pg.wait_for_timeout(900)
        await pg.click("#split"); await pg.wait_for_selector(".seg"); await pg.wait_for_timeout(200)
    await S.say("o1", card=card_html("Other ways in", "The starting point can differ", "Rounds first · Emergency first · Private insurance"), action=rnd, hl_after=".seg >> nth=0")
    async def hing():
        await go("/#/p/c1", "#adm"); await S.hl("#adm"); await dictate(pg, "#adm", HING, 8)
    await S.say("b1", action=hing)
    async def bsave():
        await pg.click("#adm_go"); await toast(pg, 300)
        try:
            await pg.wait_for_selector("#so_preauth", timeout=4000)
            await pg.locator("#so_preauth .so_reg").fill(REG); await pg.locator("#so_preauth .so_pin").fill("1234")
            await pg.locator("#so_preauth [data-sign=preauth]").click(); await toast(pg, 300)
        except Exception as e:
            print("   B sign skipped", e)
    await S.say("b3", hl="#adm_guide", action=bsave)
    S.tag = "Other ways in · Desk · swathi"
    async def tpa():
        await switch(pg, "swathi"); await go("/#/case/c9/cashless")
    await S.say("o3", action=tpa, hl_after="#tab .card >> nth=0")

    # ---------------- close
    S.tag = "Admin · admin"
    async def about():
        await switch(pg, "admin"); await go("/#/about")
    await S.say("m2", action=about, hl_after=".purpose")
    S.tag = ""
    road = ("<div style='display:grid;grid-template-columns:1fr 1fr;gap:14px 40px;margin-top:30px;text-align:left;font:500 21px/1.4 Inter;color:#292524'>"
            "<div>① Wispr API integration + medical vocabulary <span style='color:#a8a29e'>(planned)</span></div><div>② A ward record for every patient</div>"
            "<div>③ Hands-free capture: wearable or phone</div><div>④ One-click payer link</div></div>")
    await S.say("z3", card=card_html("Roadmap", "Today: dictation → complete claims", "", road))
    await S.say("z4", card=card_html("Thank you", "ClaimVoice", "Say it once, and the claim is ready.<br><span style='font-size:18px;color:#a8a29e'>Prathyusha Vedula · github.com/prasshaa/claimvoice</span>"))


async def main():
    open(IMG, "wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))
    os.makedirs(OUT, exist_ok=True)
    if SHOTS: os.makedirs(os.path.join(OUT, "shots"), exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch(**({"executable_path": os.environ["CHROME"]} if os.getenv("CHROME") else {}))
        rq = await p.request.new_context(base_url=BASE)
        tok = (await (await rq.post("/api/login", data={"username": "admin", "password": "demo123"})).json())["token"]
        await rq.post("/api/demo/reset", headers={"Authorization": "Bearer " + tok}, data={})
        vdir = tempfile.mkdtemp()
        ctx = await b.new_context(viewport={"width": W, "height": H}, record_video_dir=vdir, record_video_size={"width": W, "height": H})
        pg = await ctx.new_page()
        S = Show(pg); S.t0 = time.monotonic()
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        try:
            await story(pg, S)
            await pg.wait_for_timeout(800)
        finally:
            total = time.monotonic() - S.t0
            await ctx.close()
        webm = [f for f in os.listdir(vdir) if f.endswith(".webm")][0]
        shutil.move(os.path.join(vdir, webm), os.path.join(OUT, "full_raw.webm"))
        json.dump({"timeline": S.tl, "wall": total}, open(os.path.join(OUT, "timeline.json"), "w"), indent=1)
        print("wall", round(total, 1), "page errors:", errs or "none")
        await b.close()

asyncio.run(main())
