"""Voice coverage: which core workflow steps can be done by dictation (Wispr Flow typing into a box) or by a dictated command.

Each step is marked from what the app actually supports (and is exercised by tests/e2e): "dictation" = the step's content is
dictated and structured; "command" = the step is started/finished by a dictated command (sign-off still needs the typed PIN by
design); "manual" = needs clicks/typing of values (file uploads, OTP, package pick). Share = voice steps / all steps."""
from __future__ import annotations

STEPS = [
    # (role, step, how, evidence)
    ("doctor", "Open a patient", "command", "“open bed 4”, “Ramesh ka case dikhao”"),
    ("doctor", "Admission note → pre-auth draft", "dictation", "Admission box; rules + AI assist; checklist of what's missing"),
    ("doctor", "Fix one missing item", "dictation", "Say just that item; merged into the draft"),
    ("doctor", "Correct a value mid-sentence", "dictation", "“pulse 88, no wait, 118” → 118 (shown as Doctor said …)"),
    ("doctor", "Rounds: one dictation for the whole ward", "dictation", "Split per patient with confidence"),
    ("doctor", "Rounds: fix a part with no name heard", "manual", "Pick the patient from a list (by design: never guessed)"),
    ("doctor", "Daily note", "dictation", "“note for bed 9: …” or the note box"),
    ("doctor", "Enhancement / extend stay", "dictation", "“2 more days in HDU …” → days, bed, reason, amount"),
    ("doctor", "Answer a payer query", "dictation", "Reply drafted, mapped to the standard query list"),
    ("doctor", "Discharge summary (normal/LAMA/DAMA/death/referred)", "dictation", "Stage and type inferred from the words"),
    ("doctor", "Review grounds after a deduction", "dictation", "Review box"),
    ("doctor", "Sign off", "command", "“approve and sign” → PIN only (PIN typed by design)"),
    ("doctor", "Undo the last rounds save", "command", "“undo”"),
    ("doctor", "What's waiting on me / next task", "command", "“what's waiting on me”, “next task”, “aaj kya pending hai”"),
    ("doctor", "Acknowledge a nurse's vitals alert", "manual", "One click on the alert (it is a sign that the doctor has seen it)"),
    ("desk", "Find / open a case, switch tabs", "command", "“open documents for bed 12”"),
    ("desk", "What's waiting on me / next task (deadlines)", "command", "“what's waiting on me”, “next task”"),
    ("desk", "Register a patient", "manual", "Form (name, age, bed, card)"),
    ("desk", "Beneficiary / policy check", "manual", "Card search + OTP/biometric (simulated)"),
    ("desk", "Fix a name mismatch", "manual", "One click"),
    ("desk", "Upload documents and photos", "manual", "Files (inherently manual)"),
    ("desk", "Confirm the package", "manual", "Suggested from the dictation; confirm by click"),
    ("desk", "Mark the pre-auth ready", "command", "“mark ready” (asks first)"),
    ("desk", "Send pre-auth / reply / enhancement / discharge / claim", "command", "“send pre-auth” (asks first; payer simulated)"),
    ("desk", "Query reply text", "dictation", "Desk dictation box → draft → confirm → send"),
    ("desk", "Enhancement justification", "dictation", "Dictation box → draft → send"),
    ("desk", "Discharge summary", "dictation", "Dictation box → draft → update"),
    ("desk", "Late-claim justification", "dictation", "Dictate → structure → confirm"),
    ("desk", "Cancel / close reasons", "dictation", "Dictate → reason type → confirm"),
    ("desk", "SHA exception / staged surgery / resubmission justification", "dictation", "Dictate → findings → confirm"),
    ("desk", "Arbitration grounds", "dictation", "Dictate → confirm"),
    ("desk", "Note on any action (audit trail)", "dictation", "“Note for the next action” box on every case"),
    ("desk", "TPA query email reply", "dictation", "Drafted from the doctor's words"),
    ("desk", "Final bill amounts (private)", "manual", "Numbers typed per bill head"),
    ("nurse", "Open a bed / patient", "command", "“open bed 4”"),
    ("nurse", "Dictate vitals (TPR, BP, SpO2, sugar) for one bed", "dictation", "“bed 4 temp 99 pulse 88 BP 110/70”; Hinglish and Telugu-English words work"),
    ("nurse", "Dictate medicines given / held / refused", "dictation", "“inj ceftriaxone 1 g IV given”"),
    ("nurse", "Bedside sweep: several beds in one dictation", "dictation", "Split by bed with a confidence per part"),
    ("nurse", "Correct a value mid-sentence", "dictation", "“pulse 88, no wait, 98” → 98 (shown as You said …)"),
    ("nurse", "Chart from the command bar", "command", "“chart bed 4: temp 99 pulse 88” opens the preview"),
    ("nurse", "Nursing note", "dictation", "“took diet well, ambulant” goes onto the nursing notes"),
    ("nurse", "What's waiting on me / next task (vitals and meds due)", "command", "“what's waiting on me”, “next task”"),
    ("nurse", "Pick the patient when no bed was heard", "manual", "Pick from the ward list (by design: never guessed)"),
    ("nurse", "Confirm and save the chart", "manual", "One click after checking the values (nothing is saved unconfirmed)"),
]


def summary() -> dict:
    voice = [s for s in STEPS if s[2] != "manual"]
    by_role = {}
    for role in ("doctor", "nurse", "desk"):
        rs = [s for s in STEPS if s[0] == role]
        by_role[role] = {"voice": sum(s[2] != "manual" for s in rs), "total": len(rs), "pct": round(100 * sum(s[2] != "manual" for s in rs) / len(rs))}
    return {"voice": len(voice), "total": len(STEPS), "pct": round(100 * len(voice) / len(STEPS)), "by_role": by_role,
            "steps": [{"role": r, "step": st, "how": h, "evidence": e} for r, st, h, e in STEPS],
            "method": "Share of core workflow steps that can be done by dictation or a dictated command. Manual steps are listed honestly."}
