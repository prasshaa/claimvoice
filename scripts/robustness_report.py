"""Turn robustness runs into docs/ROBUSTNESS.md and app/evals/robustness.json (shown on the Evals page).

    python scripts/robustness_report.py docs/robustness/before_dev.json docs/robustness/after_dev.json \
        docs/robustness/before_held.json docs/robustness/after_held.json
"""
import json, sys
from pathlib import Path

bd, ad, bh, ah = (json.loads(Path(p).read_text()) for p in sys.argv[1:5])


def frac(d, k):
    return f"{d[k + '_pass']}/{d[k + '_total']}" if d.get(k + "_total") else "— (no command bar)"


def dbl(d):
    bad = [x["scenario"] for x in d.get("double_clicks", []) if not x["ok"]]
    return f"{len(bad)} duplicate bug(s)" + (f" ({', '.join(bad)})" if bad else "")


def fz(d):
    k = d.get("fuzz_by_kind") or {}
    return f"{len(d.get('fuzz_problems', []))} problems in {d.get('fuzz_requests', 0)} requests" + (
        " (" + ", ".join(f"{v} {n}" for n, v in [("unclear 422", k.get("unclear", 0)), ("HTTP 500", k.get("HTTP", 0)), ("crash/dropped", k.get("crash", 0))] if v) + ")" if k else "")


rows = [
    ["Messy dictations, dev set (66)", frac(bd, "dictation"), frac(ad, "dictation")],
    ["Messy dictations, held-out (16, written before the fixes)", frac(bh, "dictation"), frac(ah, "dictation")],
    ["Server crashes during the dictation sets", str(bd["crashes"]), str(ad["crashes"])],
    ["Command bar, dev (42)", frac(bd, "commands"), frac(ad, "commands")],
    ["Command bar, held-out (15, first run)", frac(bh, "commands"), frac(ah, "commands")],
    ["Fuzz: every POST/GET with odd inputs", fz(bd), fz(ad)],
    ["Double-clicks on 10 actions", dbl(bd), dbl(ad)],
    ["Slowest reply (rules path)", f"{bd['latency_max_s']} s", f"{ad['latency_max_s']} s"],
    ["Reset demo", f"{bd['reset_s']} s", f"{ad['reset_s']} s"],
]
cats = sorted(set(bd["by_cat"]) | set(ad["by_cat"]))
out = {"about": "Adversarial set: wrong order, Hindi/Telugu/English mix, abbreviations, half-sentences, corrections (\"no wait, make that bed 7\"), "
                 "fillers, numbers as words, dictation typos, empty, rambles, irrelevant text, two patients in one breath. Rules path (AI off), "
                 "fresh demo per run. Re-run: scripts/robustness.py.",
       "rows": rows, "by_category": [[c, bd["by_cat"].get(c, "—"), ad["by_cat"].get(c, "—")] for c in cats], "after": True}
Path("app/evals/robustness.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))

fails_before = [f"| {x['id']} | {x['cat']} | {'; '.join(x['fails'][:2])} |" for x in bd["dictation"] if not x["ok"]]
md = ["# Off-script robustness", "",
      "What a mentor can throw at ClaimVoice on the laptop, measured before and after the finale hardening (12 Dec 2026). "
      "Rules path with the AI off, so the numbers are the floor; with a key the AI only assists.", "",
      out["about"], "", "| Measure | Before | After |", "|---|---|---|", *[f"| {a} | {b} | {c} |" for a, b, c in rows], "",
      "Held-out command miss on first run: hk10 \"answer the query for bed 2 bay\" opened Ward bed 2 instead of CCU Bay 2. "
      "Fixed afterwards (\"bay\" prefers a bay; for a query reply the bed with the open query wins), so that set is no longer unseen.", "",
      "## By category (dev set)", "", "| Category | Before | After |", "|---|---|---|", *[f"| {a} | {b} | {c} |" for a, b, c in out["by_category"]], "",
      "## What failed before", "", "| Item | Category | Why |", "|---|---|---|", *fails_before, "",
      "Fuzz before: 28 HTTP 500s and 28 dropped connections came from a bad date saved on discharge/enhancement that poisoned the case for every later request, "
      "and from an unknown bed type / add-on package code (KeyError). 426 validation errors came back as raw JSON lists. All now get a plain sentence "
      "(\"Couldn't use this: … Nothing was saved.\"), a 400/422, and nothing is stored.", "",
      "Raw runs: `docs/robustness/*.json`. Sets: `app/evals/adversarial*.json`, `app/evals/commands*.json`."]
nd, nh = (json.loads(Path(f"docs/robustness/nursing_{k}.json").read_text()) for k in ("dev", "held")) if Path("docs/robustness/nursing_dev.json").exists() else (None, None)
if nd:
    md += ["", "## Ward nurse (added 12 Dec 2026, evening)", "",
           "Dictated vitals, medicines and notes for `/api/nursing/parse`, rules path with the AI off. Sets: `app/evals/nursing.json` (24, with messy ones: number words, typos, "
           "Hinglish and Telugu-English words, \"no wait\" corrections, no bed heard, garbage, prompt-injection text, impossible values) and `app/evals/nursing_heldout.json` (12, written "
           "before the first run on it). Runner: `scripts/nursing_eval.py`.", "",
           "| Measure | First run | After fixes |", "|---|---|---|",
           f"| Nurse dictations, dev set | 19/24 | {nd['ok']}/{nd['n']} |",
           f"| Nurse dictations, held-out | 9/12 | {nh['ok']}/{nh['n']} |",
           f"| \"What's waiting on me\" / \"next task\" in 13 phrasings × 3 roles | 33/39 | {sum(x['ok'] for x in nd['commands'])}/{len(nd['commands'])} |",
           f"| Nurse-role fuzz (every POST with odd strings and numbers) | n/a | {nd['fuzz']['requests']} requests, {len(nd['fuzz']['problems'])} problems |", "",
           "What the first runs missed, and what changed: a brand name was expected but the app (correctly) charts the generic (furosemide, my expectation was wrong); "
           "\"temprature\" and \"BP 110 70\" (no slash) weren't read; a name or a stray sentence with nothing to chart became an empty part (now dropped, with a plain message); "
           "\"bay 2\" attached to Ward Bed 2 instead of CCU Bay 2 (bed/bay are now told apart in rounds too); \"patient refused tab X\" (verb before the drug) was charted as given; "
           "\"what should I do next\" and \"next job please\" weren't recognised as next-task. In the held-out set one expectation was wrong (BP 150/95 is below the documented flag thresholds) and was corrected; "
           "the other two misses (verb-first refusal, impossible values giving an empty part) were fixed in the app, so the held-out set is no longer unseen.",
           "", "Raw: `docs/robustness/nursing_dev.json`, `docs/robustness/nursing_held.json`."]
Path("docs/ROBUSTNESS.md").write_text("\n".join(md) + "\n")
print("\n".join(f"{a}: {b} → {c}" for a, b, c in rows))
