"""Clicks through the full demo story in a real browser; saves screenshots."""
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
    await t.wait_for(state="visible", timeout=8000)
    txt = await t.inner_text()
    bad = "bad" in (await t.get_attribute("class") or "")
    print(f"  [{label}] toast: {txt}{' (ERROR)' if bad else ''}")
    if bad: errs.append(f"{label}: {txt}")
    await pg.evaluate("document.querySelector('#toast').hidden=true")
    return txt

async def main():
    open(IMG, "wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))
    async with async_playwright() as p:
        b = await p.chromium.launch(**({"executable_path": os.environ["CHROME"]} if os.getenv("CHROME") else {}))
        # ---------------- doctor on mobile ----------------
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        await ctx.add_init_script("localStorage.setItem('cv.role','doctor');localStorage.setItem('cv.doctor','rao')")
        pg = await ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.request.post(BASE + "/api/demo/reset", data={})
        await pg.goto(BASE + "/#/patients"); await pg.wait_for_selector(".pcard")
        await shot(pg, "m01_doctor_home", False)
        await pg.click("text=Start rounds"); await pg.wait_for_selector("#rounds")
        await pg.click("[data-sample=rounds]")
        await shot(pg, "m02_rounds_dictation", False)
        await pg.click("#split"); await pg.wait_for_selector(".seg")
        await pg.locator(".seg").first.scroll_into_view_if_needed()
        await shot(pg, "m03_rounds_split", True)
        await pg.click("#saveall"); await ok_toast(pg, "rounds save")
        await pg.locator("#saved").scroll_into_view_if_needed()
        await shot(pg, "m04_rounds_saved", False)
        await pg.goto(BASE + "/#/p/c1"); await pg.wait_for_selector("#mode .card")
        await shot(pg, "m05_admission_saved", True)
        # enhancement for Venkat (drafted by rounds) -> add photo
        await pg.goto(BASE + "/#/p/c2/enhancement"); await pg.wait_for_selector("#mode .card")
        await pg.set_input_files("input[data-up=enh_photo]", IMG); await ok_toast(pg, "enh photo")
        await pg.wait_for_selector("#mode .card")
        await shot(pg, "m06_enhancement", True)
        # query reply for Syed Imran (Dr. Srinivas)
        await pg.select_option("#doctorPick", "srinivas"); await pg.wait_for_timeout(500)
        await pg.goto(BASE + "/#/p/c5"); await pg.wait_for_selector("[data-qdraft]")
        await pg.click("[data-sample^=qr_]"); await pg.click("[data-qdraft]"); await ok_toast(pg, "query draft")
        await pg.wait_for_selector("pre.draft")
        await shot(pg, "m07_query_reply", True)
        # discharge for Kavitha (Dr. Prasad)
        await pg.select_option("#doctorPick", "prasad"); await pg.wait_for_timeout(500)
        await pg.goto(BASE + "/#/p/c6/discharge"); await pg.wait_for_selector("#dis")
        await pg.click("[data-sample=dis]"); await pg.click("#dis_go"); await ok_toast(pg, "discharge draft")
        await pg.wait_for_selector(".kv")
        await shot(pg, "m08_discharge", True)
        await ctx.close()

        # ---------------- desk on desktop ----------------
        ctx = await b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        await ctx.add_init_script("localStorage.setItem('cv.role','desk')")
        pg = await ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(str(e)))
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
        await pg.goto(BASE + "/#/case/c1/handoffs"); await pg.wait_for_selector(".doc")
        await shot(pg, "d09_handoffs", True)
        await pg.goto(BASE + "/#/case/c1/audit"); await pg.wait_for_selector("table")
        await shot(pg, "d10_audit", False)
        await pg.goto(BASE + "/#/queue"); await pg.wait_for_selector("tr.click")
        await shot(pg, "d11_queue_after", False)
        await pg.goto(BASE + "/#/evals"); await pg.wait_for_timeout(800)
        await shot(pg, "d12_evals", True)
        await ctx.close(); await b.close()
    print("ERRORS:", errs)
asyncio.run(main())
