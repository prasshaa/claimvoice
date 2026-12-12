"""Real-click check of the voice layer in a browser: command bar, "Doctor said" corrections, approve-and-sign with PIN,
pending list, desk dictation confirm, action note, Try-it panel, AI status chip (off, and offline with an unreachable AI).

    python scripts/e2e_voice_screenshots.py http://localhost:3113 docs/screenshots [http://localhost:3114]
The optional third URL is a server whose AI endpoint is unreachable (OPENAI_API_KEY=dummy OPENAI_BASE_URL=http://127.0.0.1:9).
"""
import asyncio, os, sys
import requests
from playwright.async_api import async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3113"
OUT = sys.argv[2] if len(sys.argv) > 2 else "docs/screenshots"
DOWN = sys.argv[3] if len(sys.argv) > 3 else None
os.makedirs(OUT, exist_ok=True)
errs = []


async def shot(pg, name, full=True):
    await pg.wait_for_timeout(450)
    if full:   # sticky bars would be drawn mid-page in a full-page capture
        await pg.add_style_tag(content=".top,.bottom,.cmdout{position:static!important}")
    await pg.screenshot(path=f"{OUT}/{name}.png", full_page=full)
    print("shot", name)


async def login(pg, base, user):
    await pg.goto(base + "/"); await pg.wait_for_selector("#lf")
    await pg.click(f"[data-u='{user}']"); await pg.wait_for_selector("#cmdbar:not([hidden])")
    await pg.wait_for_timeout(500)


async def cmd(pg, text):
    await pg.keyboard.press("Control+k")
    await pg.fill("#cmd", text); await pg.keyboard.press("Enter")
    await pg.wait_for_timeout(900)


async def main():
    tok = requests.post(BASE + "/api/login", json={"username": "admin", "password": "demo123"}).json()["token"]
    requests.post(BASE + "/api/demo/reset", headers={"Authorization": "Bearer " + tok}, json={})
    async with async_playwright() as p:
        b = await p.chromium.launch(**({"executable_path": os.environ["CHROME"]} if os.getenv("CHROME") else {}))
        ctx = await b.new_context(viewport={"width": 1280, "height": 860})
        pg = await ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
        pg.on("response", lambda r: errs.append(f"{r.status} {r.url}") if r.status >= 400 and "/api/session" not in r.url else None)
        # ---- doctor
        await login(pg, BASE, "dr.rao")
        await pg.click("#trybtn"); await pg.wait_for_selector("#trypanel:not([hidden])")
        await shot(pg, "v01_doctor_cmdbar_try_panel", full=False)
        await pg.click("#try_x")
        await cmd(pg, "aaj kya pending hai"); await pg.wait_for_selector("#dlg[open]")
        await shot(pg, "v02_pending_today", full=False)
        await pg.click("#dlg [data-v=close]")
        await cmd(pg, "open bed twelve"); await pg.wait_for_selector("#adm")
        assert "/p/c1" in pg.url, pg.url
        await pg.fill("#adm", "Lakshmi Devi, 54 year old female, known diabetic on metformin, vomiting since 2 days, drowsy. Sugar 486, ketones positive, "
                              "ABG pH 7.12 bicarbonate 9. BP 100/70, pulse 88, no wait, 118, SpO2 97. Diagnosis diabetic ketoacidosis. Insulin infusion, "
                              "keep in general ward, sorry, HDU, 3 days.")
        await pg.click("#adm_go") if await pg.locator("#adm_go").count() else await pg.click("text=Create pre-auth draft")
        await pg.wait_for_selector(".note.said")
        await shot(pg, "v03_doctor_said_correction")
        await cmd(pg, "approve and sign"); await pg.wait_for_selector("#vs_pin")
        await pg.fill("#vs_pin", "1234")
        await shot(pg, "v04_approve_and_sign_pin", full=False)
        await pg.click("#dlg [data-v=ok]"); await pg.wait_for_selector(".note.ok.signoff")
        await cmd(pg, "start rounds"); await pg.wait_for_selector("#rounds")
        await pg.fill("#rounds", "Bed 4, no wait, bed 2, Suresh. Loose motions settled, tolerating orally, sodium 128, sorry, 138. "
                                 "Next, bed 9 Venkat Rao, SpO2 ninety four on two litres, CRP falling.")
        await pg.click("#split"); await pg.wait_for_selector(".seg")
        await shot(pg, "v05_rounds_correction")
        await cmd(pg, "bed 9 do din aur"); await pg.wait_for_selector("#mode textarea.dict")
        v = await pg.input_value("#mode textarea.dict")
        assert v.startswith("2 more days"), v
        await pg.type("#mode textarea.dict", "SpO2 still 92 on 2 litres, CRP 96, needs IV antibiotics")
        await shot(pg, "v05b_extend_stay_by_voice", full=False)
        await pg.click("#logout"); await pg.wait_for_selector("#lf")
        # ---- desk
        await login(pg, BASE, "swathi")
        await cmd(pg, "reply to query for Syed Imran: ECG attached, troponin I positive, CAG report attached")
        await pg.wait_for_selector("textarea[id^=qr_]")
        v = await pg.input_value("textarea[id^=qr_]")
        assert "ECG attached" in v, v
        await shot(pg, "v06_desk_reply_query_by_voice")
        await cmd(pg, "open more actions for bed 2"); await pg.wait_for_selector("#sp_cr")
        await pg.fill("#sp_cr", "uh patient patient went home before the pre-auth, family wants to take him to their village hospital")
        await pg.click("#sp_cancel_reg"); await pg.wait_for_selector("#vc_text")
        await shot(pg, "v07_desk_reason_structure_confirm", full=False)
        await pg.click("#dlg [data-v=use]"); await pg.wait_for_selector("text=Cancelled")
        await cmd(pg, "open bed 12"); await pg.wait_for_selector(".actnote")
        await pg.click(".actnote summary"); await pg.fill("#act_note", "Spoke to the daughter, Aadhaar copy coming tomorrow morning")
        await pg.click("[data-fix=use_card_name]"); await pg.wait_for_timeout(1200)
        await cmd(pg, "open audit for bed 12"); await pg.wait_for_selector("text=Aadhaar copy coming")
        await shot(pg, "v08_action_note_in_audit")
        await cmd(pg, "help"); await pg.wait_for_selector("#dlg[open]")
        await shot(pg, "v09_voice_commands_help", full=False)
        await pg.click("#dlg [data-v=ok]")
        await cmd(pg, "open evals"); await pg.wait_for_selector("text=Voice coverage")
        await pg.locator("text=Voice coverage").scroll_into_view_if_needed()
        await shot(pg, "v10_evals_voice_coverage_robustness")
        await cmd(pg, "asdf qwerty"); await pg.wait_for_selector("#cmdout:not([hidden])")
        await shot(pg, "v11_unknown_command_message", full=False)
        if DOWN:
            pg2 = await ctx.new_page()
            pg2.on("pageerror", lambda e: errs.append(f"pageerror(down): {e}"))
            await login(pg2, DOWN, "dr.rao")
            await pg2.goto(DOWN + "/#/p/c4"); await pg2.wait_for_selector("#adm")
            await pg2.fill("#adm", "33 year old male, loose motions and vomiting since 1 day, BP 100/60, pulse 110, gastroenteritis, ward 2 days")
            await pg2.click("#adm_go") if await pg2.locator("#adm_go").count() else await pg2.click("text=Create pre-auth draft")
            await pg2.wait_for_selector("text=AI unavailable"); await pg2.wait_for_timeout(600)
            chip = await pg2.inner_text("#ai")
            assert "offline" in chip.lower(), chip
            await shot(pg2, "v12_ai_offline_rules_fallback")
        await b.close()
    print("ERRORS:", errs)


asyncio.run(main())
