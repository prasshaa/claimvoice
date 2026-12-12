# Off-script robustness

What a mentor can throw at ClaimVoice on the laptop, measured before and after the finale hardening (12 Dec 2026). Rules path with the AI off, so the numbers are the floor; with a key the AI only assists.

Adversarial set: wrong order, Hindi/Telugu/English mix, abbreviations, half-sentences, corrections ("no wait, make that bed 7"), fillers, numbers as words, dictation typos, empty, rambles, irrelevant text, two patients in one breath. Rules path (AI off), fresh demo per run. Re-run: scripts/robustness.py.

| Measure | Before | After |
|---|---|---|
| Messy dictations, dev set (66) | 41/66 | 66/66 |
| Messy dictations, held-out (16, written before the fixes) | 12/16 | 16/16 |
| Server crashes during the dictation sets | 0 | 0 |
| Command bar, dev (42) | — (no command bar) | 42/42 |
| Command bar, held-out (15, first run) | — (no command bar) | 15/15 |
| Fuzz: every POST/GET with odd inputs | 482 problems in 2401 requests (426 unclear 422, 28 HTTP 500, 28 crash/dropped) | 0 problems in 2568 requests |
| Double-clicks on 10 actions | 2 duplicate bug(s) (rounds save, register) | 0 duplicate bug(s) |
| Slowest reply (rules path) | 0.04 s | 0.06 s |
| Reset demo | 0.04 s | 0.06 s |

Held-out command miss on first run: hk10 "answer the query for bed 2 bay" opened Ward bed 2 instead of CCU Bay 2. Fixed afterwards ("bay" prefers a bay; for a query reply the bed with the open query wins), so that set is no longer unseen.

## By category (dev set)

| Category | Before | After |
|---|---|---|
| abbrev | 3/4 | 4/4 |
| correction | 6/12 | 12/12 |
| empty | 8/8 | 8/8 |
| filler | 1/3 | 3/3 |
| half | 2/3 | 3/3 |
| irrelevant | 4/4 | 4/4 |
| long | 3/3 | 3/3 |
| mixed | 7/10 | 10/10 |
| numwords | 2/6 | 6/6 |
| order | 2/3 | 3/3 |
| two | 3/3 | 3/3 |
| typo | 0/7 | 7/7 |

## What failed before

| Item | Category | Why |
|---|---|---|
| a01 | order | age None≠33 |
| a04 | half | dx ''∌ketoacidosis; pkg None∉['MG059A'] |
| a07 | correction | age 45≠35 |
| a09 | correction | room General ward∌hdu |
| a10 | correction | bp 140/90≠110/70 |
| a11 | correction | pulse 88≠118 |
| a15 | mixed | dx ''∌ketoacidosis |
| a17 | mixed | age None≠33 |
| a22 | abbrev | dx ''∌gastroenteritis |
| a24 | filler | age None≠33 |
| a25 | numwords | age None≠33; bp None≠110/70 |
| a26 | numwords | age None≠54 |
| a27 | numwords | age None≠33; pulse None≠92 |
| a28 | typo | dx ''∌dengue |
| a29 | typo | sex None≠M; dx ''∌pneumonia |
| a30 | typo | dx ''∌ketoacidosis |
| a31 | typo | dx ''∌appendicitis; pkg MG004A∉['SG017B'] |
| a32 | typo | dx ''∌typhoid |
| a33 | typo | dx ''∌gastroenteritis |
| r03 | correction | assigned ['c1']≠['c3'] |
| r07 | filler | 2 parts≠1 |
| r09 | typo | assigned ['c1']≠['c1', 'c2'] |
| e01 | mixed | days 0≠2 |
| e03 | correction | days 2≠3 |
| n01 | numwords | note vitals '' |

Fuzz before: 28 HTTP 500s and 28 dropped connections came from a bad date saved on discharge/enhancement that poisoned the case for every later request, and from an unknown bed type / add-on package code (KeyError). 426 validation errors came back as raw JSON lists. All now get a plain sentence ("Couldn't use this: … Nothing was saved."), a 400/422, and nothing is stored.

Raw runs: `docs/robustness/*.json`. Sets: `app/evals/adversarial*.json`, `app/evals/commands*.json`.

## Ward nurse (added 12 Dec 2026, evening)

Dictated vitals, medicines and notes for `/api/nursing/parse`, rules path with the AI off. Sets: `app/evals/nursing.json` (24, with messy ones: number words, typos, Hinglish and Telugu-English words, "no wait" corrections, no bed heard, garbage, prompt-injection text, impossible values) and `app/evals/nursing_heldout.json` (12, written before the first run on it). Runner: `scripts/nursing_eval.py`.

| Measure | First run | After fixes |
|---|---|---|
| Nurse dictations, dev set | 19/24 | 24/24 |
| Nurse dictations, held-out | 9/12 | 12/12 |
| "What's waiting on me" / "next task" in 13 phrasings × 3 roles | 33/39 | 39/39 |
| Nurse-role fuzz (every POST with odd strings and numbers) | n/a | 572 requests, 0 problems |

What the first runs missed, and what changed: a brand name was expected but the app (correctly) charts the generic (furosemide, my expectation was wrong); "temprature" and "BP 110 70" (no slash) weren't read; a name or a stray sentence with nothing to chart became an empty part (now dropped, with a plain message); "bay 2" attached to Ward Bed 2 instead of CCU Bay 2 (bed/bay are now told apart in rounds too); "patient refused tab X" (verb before the drug) was charted as given; "what should I do next" and "next job please" weren't recognised as next-task. In the held-out set one expectation was wrong (BP 150/95 is below the documented flag thresholds) and was corrected; the other two misses (verb-first refusal, impossible values giving an empty part) were fixed in the app, so the held-out set is no longer unseen.

Raw: `docs/robustness/nursing_dev.json`, `docs/robustness/nursing_held.json`.
