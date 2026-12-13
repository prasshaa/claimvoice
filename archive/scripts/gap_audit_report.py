"""Merge the 'before' and 'after' audit runs into docs/gap_audit.json and docs/GAP_AUDIT.md.

    python scripts/gap_audit_report.py docs/gap_audit_before.json /tmp/aud/after.json
'''before' = the same probes run against the app at commit 6de388b (before the audit build), with four probe corrections
(A1: identity duplicates were never checked; Q1 and V2 re-judged with stricter criteria; T2 had no day-care flag at all)."""
import json, sys
from collections import Counter

before = {r["id"]: r for r in json.load(open(sys.argv[1]))}
after = json.load(open(sys.argv[2]))
ORDER = ["Working", "Simulated", "Partial", "Missing", "Out of scope"]
SIMULATED_LABEL = {"Simulated": "Simulated (labelled)"}
rows = []
for r in after:
    b = before.get(r["id"], {})
    rows.append({**r, "before": b.get("status", "-"), "before_evidence": b.get("evidence", "")})
json.dump(rows, open("docs/gap_audit.json", "w"), indent=1, ensure_ascii=False)
cb, ca = Counter(r["before"] for r in rows), Counter(r["status"] for r in rows)
L = ["# ClaimVoice gap audit", "",
     "Independent audit run on 10-11 Dec 2026 against the running app (real HTTP calls through the same API the UI uses; clock shifts for the deadline cases). "
     "`python scripts/gap_audit.py` reproduces the *after* column on a throw-away data dir; `scripts/e2e_gap_screenshots.py` clicks the new screens in a browser.", "",
     "| Status | Before | After |", "|---|---|---|"]
L += [f"| {SIMULATED_LABEL.get(s, s)} | {cb.get(s, 0)} | {ca.get(s, 0)} |" for s in ORDER]
L += ["", f"{len(rows)} items. **Simulated (labelled)** means the workflow is built and audited but the payer/State Health Agency/insurer side is a clearly labelled simulation (SIM- references).", "",
      "| ID | Area | Item | Role | Payer | Before | After | Evidence (what the probe did and saw) |", "|---|---|---|---|---|---|---|---|"]
for r in rows:
    L.append(f"| {r['id']} | {r['area']} | {r['item']} | {r['role']} | {r['payer']} | {r['before']} | **{SIMULATED_LABEL.get(r['status'], r['status'])}** | {r['evidence'].replace('|', '/')} |")
open("docs/GAP_AUDIT.md", "w").write("\n".join(L) + "\n")
print(cb, ca)
