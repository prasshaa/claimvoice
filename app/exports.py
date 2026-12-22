"""Hand-offs to systems ClaimVoice does not build. All exports are labelled SIMULATED.

- PDF packets laid out in the TMS 2.0 section order, for the Arogya Mitra to key in or upload.
- An NHCX-style FHIR R4 bundle (JSON) shaped after the ABDM NHCX PM-JAY use cases:
  workflow codes 12 (pre-auth), 13 (enhancement), 15 (claim), 19 (query response);
  2 MB per document and 20 MB per bundle. Profile URLs follow the NRCeS naming but the
  bundle has NOT been validated against the NHCX implementation guide.
"""
from __future__ import annotations

import io
import json
import uuid

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import db
from . import packages as P
from .drafts import labs_text, tms_preauth
from .engine import STAGE_LABEL, checklist, fields, fv, mismatches, package_total
from .engine import discharge_pack_ids as engine_pack_ids

HOSPITAL = {"name": "Sri Sai Multispeciality Hospital (demo)", "hfr": "IN3610000000 (demo HFR ID)", "city": "Hyderabad, Telangana"}
BANNER = "SIMULATED HAND-OFF · Prepared by ClaimVoice for entry into PM-JAY TMS 2.0 · Not an official NHA form · Demo data"


def _styles():
    ss = getSampleStyleSheet()
    return {
        "h": ParagraphStyle("h", parent=ss["Heading1"], fontSize=15, spaceAfter=4, textColor=colors.HexColor("#0f172a")),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], fontSize=11.5, spaceBefore=8, spaceAfter=3, textColor=colors.HexColor("#0f766e")),
        "b": ParagraphStyle("b", parent=ss["BodyText"], fontSize=9, leading=12),
        "small": ParagraphStyle("s", parent=ss["BodyText"], fontSize=7.5, leading=10, textColor=colors.HexColor("#64748b")),
        "banner": ParagraphStyle("bn", parent=ss["BodyText"], fontSize=8, leading=10, textColor=colors.white, backColor=colors.HexColor("#b45309"), borderPadding=4),
    }


def _esc(s) -> str:
    return str(s if s is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>").replace("₹", "Rs. ")


def _kv(rows, st) -> Table:
    data = [[Paragraph(f"<b>{_esc(k)}</b>", st["b"]), Paragraph(_esc(v) or "—", st["b"])] for k, v in rows]
    t = Table(data, colWidths=[52 * mm, 120 * mm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1f5f9"))]))
    return t


def _docs_table(ck: dict, st) -> Table:
    mark = {"uploaded": "Uploaded", "done": "Included", "said": "Said · not uploaded", "missing": "MISSING"}
    data = [[Paragraph("<b>Document</b>", st["b"]), Paragraph("<b>Status</b>", st["b"]), Paragraph("<b>Source rule</b>", st["b"])]]
    for i in ck["items"]:
        data.append([Paragraph(_esc(i["label"]), st["b"]), Paragraph(mark[i["status"]], st["b"]), Paragraph(_esc(i["source"]), st["small"])])
    t = Table(data, colWidths=[100 * mm, 32 * mm, 40 * mm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


def _signoff_block(case: dict, key: str, label: str, st) -> list:
    so = (case.get("signoffs") or {}).get(key)
    if so:
        return [Paragraph(f"Doctor sign-off · {label}", st["h2"]),
                _kv([("Signed by", so["name"]), ("Registration no.", so["reg_no"]), ("Signed at", db.ist(so["at"])),
                     ("Method", "ClaimVoice login + PIN confirmation (demo-grade e-sign, not Aadhaar eSign)")], st)]
    return [Paragraph(f"Doctor sign-off · {label}", st["h2"]), Paragraph("<b>NOT SIGNED.</b> The treating doctor has not signed this yet; do not submit.", st["b"])]


def packet_pdf(case: dict, kind: str) -> bytes:
    st = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"ClaimVoice {kind} packet {case['id']}")
    pt = case["patient"]
    card = (case.get("eligibility") or {}).get("card") or {}
    titles = {"reimbursement": "Reimbursement claim pack (cashless denied)", "preauth": "Pre-authorisation packet", "discharge": "Discharge packet (NHA discharge summary format)", "claim": "Claim submission packet"}
    el = [Paragraph(BANNER, st["banner"]), Spacer(1, 6), Paragraph(titles.get(kind, kind), st["h"]),
          Paragraph(f"{HOSPITAL['name']} · {HOSPITAL['city']} · HFR {HOSPITAL['hfr']}", st["small"]),
          Paragraph(f"Case {case['id']} · {pt['name']} · {card.get('card_id', pt.get('policy', ''))} · Stage: {STAGE_LABEL[case['stage']]} · Generated {db.ist(db.iso())}", st["small"]),
          Spacer(1, 6)]
    if kind == "reimbursement":
        rb = case.get("reimbursement") or {}
        el += [Paragraph("For the patient to file with the insurer / TPA", st["h2"]),
               _kv([("Patient", f"{pt['name']}, {pt.get('age')}/{pt.get('sex')}"), ("Policy", pt.get("policy", "")), ("Insurer / TPA", (case.get("tpa") or {}).get("tpa_name", "")),
                    ("Treatment", f"{(case.get('package') or {}).get('code', '')} {(P.get((case.get('package') or {}).get('code')) or {}).get('name', '')}"),
                    ("Why cashless was denied", rb.get("reason") or "See the insurer's letter"), ("File within", f"{rb.get('file_within_days', 30)} days of discharge (check the policy wording)")], st),
               Paragraph("Documents to attach", st["h2"]), _kv([(d["label"], "☐") for d in rb.get("docs", [])], st),
               Paragraph(_esc(rb.get("note", "")), st["small"])]
    elif kind == "preauth":
        for sec in tms_preauth(case):
            el += [Paragraph(sec["title"], st["h2"]), _kv(sec["rows"], st)]
        el += [Paragraph("Mandatory documents (HBP 2022 + scheme)", st["h2"]), _docs_table(checklist(case, "preauth"), st)]
        enh = [e for e in case.get("enhancements", [])]
        if enh:
            el.append(Paragraph("Enhancement requests", st["h2"]))
            for e in enh:
                eso = (case.get("signoffs") or {}).get(f"enhancement:{e['id']}")
                el.append(_kv([("ID / status", f"{e['id']} · {e['status']}"), ("Reason type", e["reason_label"]), ("Change", e["basis"]),
                               ("Amount", f"+Rs. {int(e['amount_delta']):,}"), ("Justification", e["justification"]),
                               ("Doctor sign-off", f"{eso['name']} · Reg. {eso['reg_no']} · {db.ist(eso['at'])}" if eso else "Not signed")], st))
                el.append(Spacer(1, 4))
        qs = [q for q in case.get("queries", []) if q["stage"] == "preauth"]
        for q in qs:
            el += [Paragraph(f"Query {q['id']} ({q['status']})", st["h2"]), _kv([("Query", q["text"]), ("Reply", q.get("reply", ""))], st)]
        el += _signoff_block(case, "preauth", "pre-auth request", st)
    elif kind == "discharge":
        d = case.get("discharge") or {}
        el += [Paragraph("Discharge summary", st["h2"]), _kv(list((d.get("summary") or {}).items()), st)]
        el += [Paragraph("DRG form items (drugs, implants, consumables)", st["h2"]), Paragraph(_esc(", ".join(d.get("drg", [])) or "None recorded"), st["b"])]
        if case.get("drg_items"):
            el.append(_kv([(f"{x['item']} ({x['kind']})", f"× {x['qty']} · Rs. {x['amount']:,}") for x in case["drg_items"]] + [("Listed total (inside the package rate)", f"Rs. {case['drg_total']:,}")], st))
        ck = checklist(case, "claim")
        pack = {"items": [i for i in ck["items"] if i["id"] in engine_pack_ids(case) + ("discharge_summary",)]}
        el += [Paragraph("Discharge pack", st["h2"]), _docs_table(pack, st)]
        el += _signoff_block(case, "discharge", "discharge summary", st)
        el += [Spacer(1, 14), Paragraph("Beneficiary signature / thumb: ______________________", st["b"])]
    else:
        cl = case.get("claim") or {}
        pk = case.get("package") or {}
        el += [Paragraph("Finance", st["h2"]), _kv([
            ("Package", f"{pk.get('code', '')} {(P.get(pk.get('code')) or {}).get('name', '')}"), ("Basis", pk.get("basis", "")),
            *([("Procedures", "; ".join(f"{x['code']} Rs. {x['rate']:,} × {x['share']}% = Rs. {x['payable']:,}" for x in pk["lines"]))] if pk.get("lines") else []),
            *([("Add-on implants", "; ".join(f"{i['name']} × {i['qty']} = Rs. {i['amount']:,} (barcode {i['barcode'] or '-'}, invoice {i['invoice_no'] or '-'})" for i in case["implants"]))] if case.get("implants") else []),
            *([("Separate surgeries", "; ".join(f"{x['id']} {db.ist(x['date'])[:11]}: {', '.join(x['codes'])} = Rs. {x['total']:,} ({x['status']}, {x['ref']})" for x in case["sessions"]))] if case.get("sessions") else []),
            *([("SHA exception", f"{case['exception']['id']} {case['exception']['status']} ({case['exception'].get('ref', '')})")] if case.get("exception") else []),
            *([("DRG items listed", f"{len(case['drg_items'])} lines · Rs. {case['drg_total']:,}")] if case.get("drg_items") else []),
            ("Amount claimed", f"Rs. {int(cl.get('claimed') or package_total(case)):,}"), ("Hospital bill no. / date", f"{cl.get('bill_no', '')} / {cl.get('bill_date', '')}"),
            ("Hospital bill amount", f"Rs. {int(cl.get('bill_amount') or 0):,}"), ("Late submission justification", cl.get("late_justification", "")),
            ("Approved", f"Rs. {int(cl['approved']):,}" if cl.get("approved") is not None else "Pending"), ("Deduction reason", cl.get("reason", ""))], st)]
        if case["payer"] != "PM-JAY":
            from . import tpa
            se = tpa.settle(case)
            if se:
                el += [Paragraph("Final bill and settlement (cashless)", st["h2"]),
                       _kv([(x["label"], f"Rs. {x['amount']:,}" if x["amount"] >= 0 else f"−Rs. {-x['amount']:,}") for x in se["lines"]], st)]
        el += [Paragraph("Claim documents (HBP 2022 + scheme)", st["h2"]), _docs_table(checklist(case, "claim"), st)]
        if case.get("review"):
            el += [Paragraph("Review request", st["h2"]), Paragraph(_esc(case["review"]["text"]), st["b"])]
        if case.get("tms"):
            el.append(Paragraph("Simulated TMS log", st["h2"]))
            el.append(_kv([(f"{db.ist(e['at'])} · {e['ref']}", f"{e['action']} → {e['outcome']}: {e['detail']}") for e in case["tms"]], st))
    mm_ = mismatches(case)
    if mm_:
        el += [Paragraph("Open checks", st["h2"])] + [Paragraph("• " + _esc(m["msg"]), st["b"]) for m in mm_]
    el += [Spacer(1, 10), Paragraph("Rules: HBP 2022 package master (document lists), NHA TMS provider manual v12, NHA TAT order 1 Jun 2026. "
                                    "This packet is a ClaimVoice export for manual entry or upload; submission to TMS is simulated in this demo.", st["small"])]
    proofs = case.get("voice_proofs") or []
    if kind in ("preauth", "claim") and proofs:
        from pathlib import Path
        from PIL import Image as PILImage
        for idx, pf in enumerate(proofs, start=1):
            img_bytes = None
            p_path = pf.get("path")
            if p_path and Path(p_path).is_file():
                img_bytes = Path(p_path).read_bytes()
            elif pf.get("image_b64"):
                import base64 as _b64
                img_bytes = _b64.b64decode(pf["image_b64"])
            if not img_bytes:
                continue
            try:
                with PILImage.open(io.BytesIO(img_bytes)) as im:
                    iw, ih = im.size
                max_w, max_h = 170 * mm, 210 * mm
                scale = min(max_w / max(iw, 1), max_h / max(ih, 1), 1.0)
                w, h = iw * scale, ih * scale
                el.append(PageBreak())
                el.append(Paragraph(f"Attached Proof {idx}: {_esc(pf.get('title') or pf.get('doc_type') or 'Document')}", st["h2"]))
                if pf.get("summary"):
                    el.append(Paragraph(_esc(pf["summary"]), st["small"]))
                el.append(Spacer(1, 6))
                el.append(RLImage(io.BytesIO(img_bytes), width=w, height=h))
            except Exception:
                continue
    doc.build(el)
    return buf.getvalue()


def cashless_pdf(case: dict) -> bytes:
    """IRDAI-style 'Request for cashless hospitalisation' (standard Part C layout), filled from the case. Demo."""
    from . import tpa
    st = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
                            title=f"Cashless request {case['id']}")
    pt, t, f = case["patient"], tpa.terms(case), fields(case)
    est = tpa.estimate(case)
    pk = case.get("package") or {}
    hist = (fv(f, "history") or "").lower()
    tick = lambda b: "[x]" if b else "[ ]"  # noqa: E731
    yes = lambda *w: any(x in hist for x in w)  # noqa: E731
    proc = fv(f, "procedure") or ""
    surgical = any(x in proc.lower() for x in ("ectomy", "ptca", "surgery", "fixation", "otomy"))
    so = (case.get("signoffs") or {}).get("preauth")
    el = [Paragraph("SIMULATED · Demo data · ClaimVoice export in the IRDAI standard cashless request format (Part C) · not an insurer's official copy", st["banner"]),
          Spacer(1, 6), Paragraph("Request for cashless hospitalisation for health insurance policy", st["h"]),
          Paragraph(f"To: {t['insurer']} / {t['tpa_name']} · {t['email']} · From: {HOSPITAL['name']}, {HOSPITAL['city']} · Generated {db.ist(db.iso())}", st["small"]),
          Paragraph("Details of the insured patient", st["h2"]),
          _kv([("Name", pt["name"]), ("Gender / age", f"{pt['sex']} / {pt['age']} years"), ("Insurer ID card no.", (case.get("eligibility") or {}).get("card", {}).get("card_id", pt.get("policy", ""))),
               ("Policy number", t["policy_no"]), ("Sum insured / balance", f"Rs. {t['sum_insured']:,} / Rs. {t['balance_si']:,}"),
               ("Other health insurance", "None declared"), ("Contact", "On file at the TPA desk (demo)")], st),
          Paragraph("To be filled by the treating doctor", st["h2"]),
          _kv([("Treating doctor", pt["doctor"]), ("Nature of illness / presenting complaints", fv(f, "history") or ""),
               ("Relevant clinical findings", "; ".join(x for x in (", ".join(f"{k.upper()} {v}" for k, v in (fv(f, "vitals") or {}).items()), labs_text(f)) if x)),
               ("Provisional diagnosis / ICD-10", f"{fv(f, 'diagnosis') or ''} / {fv(f, 'icd10') or ''}"),
               ("Proposed line of treatment", f"{tick(not surgical)} Medical management   {tick(surgical)} Surgical management   {tick(pk.get('bed') in ('icu', 'icu_vent', 'hdu'))} Intensive care"),
               ("Name of surgery / treatment", proc), ("Reason for admission", fv(f, "justification") or "")], st),
          Paragraph("Details of the admission", st["h2"]),
          _kv([("Date / time of admission", db.ist(case.get("admitted_at") or case["times"].get("registered"))), ("Admission type", case.get("admission_type", "Emergency")),
               ("Expected days in hospital", str(est["_days"]) + (f" · planned stay {t['stay_hours']} h" if t.get("stay_hours") is not None else "")),
               ("Day-care procedure (no 24 h stay needed)", "Yes" if t.get("day_care") else "No"), ("Room type / rent per day", f"{t['room_type']} · Rs. {t['room_rate']:,} (policy limit Rs. {t['room_limit']:,})")], st),
          Paragraph("Estimated cost (Rs. )", st["h2"]),
          _kv([(tpa.HEAD_LABEL[k], f"Rs. {v:,}") for k, v in est.items() if not k.startswith("_")] + [("Sum total expected cost of hospitalisation", f"Rs. {est['_total']:,}")], st),
          Paragraph("Mandatory past history of chronic illness", st["h2"]),
          Paragraph("   ".join([f"{tick(yes('diabet', 'dm'))} Diabetes", f"{tick(yes('heart', 'cardiac'))} Heart disease", f"{tick(yes('hypertens', 'htn'))} Hypertension",
                                  f"{tick(yes('lipid'))} Hyperlipidaemia", f"{tick(yes('osteoarth'))} Osteoarthritis", f"{tick(yes('asthma', 'copd'))} Asthma / COPD",
                                  f"{tick(yes('cancer'))} Cancer", f"{tick(yes('alcohol'))} Alcohol / drug abuse", f"{tick(False)} HIV / STD"]), st["b"]),
          Paragraph("Declaration by the treating doctor", st["h2"]),
          _kv([("Signed by", so["name"] if so else "NOT SIGNED"), ("Registration no.", so["reg_no"] if so else ""), ("Signed at", db.ist(so["at"]) if so else ""),
               ("Method", "ClaimVoice login + PIN (demo-grade e-sign)" if so else "")], st),
          Paragraph("Declaration by the patient / insured", st["h2"]),
          Paragraph("I agree to allow the hospital to submit all original documents to the insurer / TPA, and to pay non-payable items, co-pay and any amount "
                    "above the authorised limit at discharge. Signature: ______________________", st["b"]),
          Spacer(1, 6), Paragraph("Timelines: insurer decides within 1 hour of this request and gives the final discharge authorisation within 3 hours "
                                  "(IRDAI Master Circular on Health Insurance, 29 May 2024). Submission is simulated in this demo.", st["small"])]
    doc.build(el)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# NHCX FHIR bundle
# ---------------------------------------------------------------------------

PROFILE = "https://nrces.in/ndhm/fhir/r4/StructureDefinition/"
WORKFLOW = {"preauth": ("12", "preauthorization"), "enhancement": ("13", "preauthorization"), "claim": ("15", "claim"), "query": ("19", "claim")}
MAX_DOC, MAX_BUNDLE = 2 * 1024 * 1024, 20 * 1024 * 1024


def fhir_bundle(case: dict, kind: str) -> dict:
    wf, use = WORKFLOW.get(kind, WORKFLOW["preauth"])
    pt, f = case["patient"], fields(case)
    card = (case.get("eligibility") or {}).get("card") or {}
    pk = case.get("package") or {}
    p = P.get(pk.get("code")) or {}
    ids = {k: str(uuid.uuid5(uuid.NAMESPACE_URL, f"claimvoice/{case['id']}/{k}")) for k in ("pat", "org", "prac", "cov", "cond", "enc", "claim")}
    entries = [
        {"fullUrl": f"urn:uuid:{ids['pat']}", "resource": {"resourceType": "Patient", "id": ids["pat"], "meta": {"profile": [PROFILE + "Patient"]},
         "identifier": [{"system": "https://pmjay.gov.in/beneficiary-id", "value": card.get("card_id", "")}, {"system": "https://healthid.ndhm.gov.in", "value": card.get("abha", "")}],
         "name": [{"text": card.get("name") or pt["name"]}], "gender": {"F": "female", "M": "male"}.get(card.get("sex") or pt.get("sex"), "unknown")}},
        {"fullUrl": f"urn:uuid:{ids['org']}", "resource": {"resourceType": "Organization", "id": ids["org"], "meta": {"profile": [PROFILE + "Organization"]},
         "identifier": [{"system": "https://facility.ndhm.gov.in", "value": HOSPITAL["hfr"]}], "name": HOSPITAL["name"]}},
        {"fullUrl": f"urn:uuid:{ids['prac']}", "resource": {"resourceType": "Practitioner", "id": ids["prac"], "meta": {"profile": [PROFILE + "Practitioner"]},
         "identifier": [{"system": "https://doctor.ndhm.gov.in", "value": pt.get("doctor_hpr", "")}], "name": [{"text": pt["doctor"]}]}},
        {"fullUrl": f"urn:uuid:{ids['cov']}", "resource": {"resourceType": "Coverage", "id": ids["cov"], "meta": {"profile": [PROFILE + "Coverage"]}, "status": "active",
         "subscriberId": card.get("card_id", ""), "beneficiary": {"reference": f"urn:uuid:{ids['pat']}"},
         "payor": [{"display": "State Health Agency, Telangana (simulated payer)"}]}},
        {"fullUrl": f"urn:uuid:{ids['cond']}", "resource": {"resourceType": "Condition", "id": ids["cond"], "subject": {"reference": f"urn:uuid:{ids['pat']}"},
         "code": {"coding": [{"system": "http://hl7.org/fhir/sid/icd-10", "code": fv(f, "icd10") or "", "display": fv(f, "diagnosis") or ""}]}}},
    ]
    docs, total = [], 0
    for did, d in case.get("documents", {}).items():
        if d.get("status") != "uploaded":
            continue
        size = int(d.get("size") or 0)
        total += size
        rid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"claimvoice/{case['id']}/doc/{did}"))
        entries.append({"fullUrl": f"urn:uuid:{rid}", "resource": {"resourceType": "DocumentReference", "id": rid, "status": "current",
                        "type": {"text": did}, "subject": {"reference": f"urn:uuid:{ids['pat']}"},
                        "content": [{"attachment": {"contentType": d.get("type", "application/octet-stream"), "title": d.get("name", did), "size": size,
                                     "url": f"/api/cases/{case['id']}/documents/{did}/file"}}]}})
        docs.append({"id": did, "size": size, "ok": size <= MAX_DOC})
    if pk.get("lines"):
        items = [{"sequence": i, "productOrService": {"coding": [{"system": "https://pmjay.gov.in/hbp-2022", "code": x["code"], "display": x["name"]}]},
                  "unitPrice": {"value": int(x["rate"]), "currency": "INR"}, "factor": x["share"] / 100,
                  "net": {"value": int(x["payable"]), "currency": "INR"}} for i, x in enumerate(pk["lines"], start=1)]
    else:
        items = [{"sequence": 1, "productOrService": {"coding": [{"system": "https://pmjay.gov.in/hbp-2022", "code": pk.get("code", ""), "display": p.get("name", "")}]},
                  "unitPrice": {"value": package_total(case), "currency": "INR"}}]
    if kind == "enhancement":
        for i, e in enumerate([e for e in case.get("enhancements", []) if e["status"] in ("draft", "submitted")], start=2):
            items.append({"sequence": i, "productOrService": {"text": f"Enhancement {e['id']}: {e['basis']}"}, "unitPrice": {"value": int(e["amount_delta"]), "currency": "INR"}})
    claim = {"resourceType": "Claim", "id": ids["claim"], "meta": {"profile": [PROFILE + "Claim"]}, "status": "active",
             "type": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/claim-type", "code": "institutional"}]}, "use": use,
             "patient": {"reference": f"urn:uuid:{ids['pat']}"}, "created": db.iso(), "provider": {"reference": f"urn:uuid:{ids['org']}"},
             "priority": {"coding": [{"code": "normal"}]}, "insurance": [{"sequence": 1, "focal": True, "coverage": {"reference": f"urn:uuid:{ids['cov']}"}}],
             "diagnosis": [{"sequence": 1, "diagnosisReference": {"reference": f"urn:uuid:{ids['cond']}"}}],
             "careTeam": [{"sequence": 1, "provider": {"reference": f"urn:uuid:{ids['prac']}"}}],
             "supportingInfo": [{"sequence": i + 1, "category": {"text": "attachment"}, "valueReference": {"reference": e["fullUrl"]}}
                                for i, e in enumerate(x for x in entries if x["resource"]["resourceType"] == "DocumentReference")],
             "item": items, "total": {"value": sum(i.get("net", i["unitPrice"])["value"] for i in items), "currency": "INR"}}
    if kind == "claim":
        claim["total"]["value"] = int((case.get("claim") or {}).get("claimed") or package_total(case))
    entries.insert(0, {"fullUrl": f"urn:uuid:{ids['claim']}", "resource": claim})
    bundle = {"resourceType": "Bundle", "id": str(uuid.uuid4()), "meta": {"profile": [PROFILE + "ClaimBundle"], "lastUpdated": db.iso()},
              "identifier": {"value": f"CV-{case['id']}-{kind}"}, "type": "collection", "timestamp": db.iso(), "entry": entries}
    envelope = {
        "_SIMULATED": "ClaimVoice export shaped after the ABDM NHCX PM-JAY use cases. Not sent to NHCX and not validated against the NHCX IG.",
        "protocol_headers": {"x-hcx-sender_code": "demo-provider@hcx", "x-hcx-recipient_code": "demo-sha-telangana@hcx",
                             "x-hcx-api_call_id": str(uuid.uuid4()), "x-hcx-correlation_id": str(uuid.uuid5(uuid.NAMESPACE_URL, case["id"])),
                             "x-hcx-workflow_id": f"pmjay-{wf}", "x-hcx-timestamp": db.iso()},
        "pmjay_workflow_code": wf,
        "size_checks": {"documents": docs, "bundle_bytes_estimate": total + len(json.dumps(bundle)), "max_document_bytes": MAX_DOC,
                        "max_bundle_bytes": MAX_BUNDLE, "ok": all(d["ok"] for d in docs) and total < MAX_BUNDLE},
        "bundle": bundle,
    }
    return envelope
