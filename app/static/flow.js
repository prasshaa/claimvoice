/* ClaimVoice · one workflow for every role: the six-step journey bar, "Waiting on me", and the ward nurse's pages.
   Loaded after app.js; everything it shows comes from /api/waiting, case.journey and /api/nursing/*. Nurse alerts are alerts only. */
"use strict";
const TURN = { doctor: "Doctor", nurse: "Nurse", desk: "Desk", payer: "Payer (simulated)", patient: "Patient", none: "Nobody" };
const turnChip = (t, label) => `<span class="chip turn t-${esc(t)}">${esc(label || TURN[t] || t)}${["doctor", "nurse", "desk"].includes(t) ? "'s turn" : ""}</span>`;
const homeHash = () => ({ doctor: "#/patients", nurse: "#/nurse" }[S.role] || "#/queue");
const canGo = (role) => S.admin || S.role === role;
const roleCase = (role, id) => ({ doctor: `#/p/${id}`, nurse: `#/n/${id}` }[role] || `#/case/${id}/overview`);
const dayTime = (iso) => { try { return new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }); } catch { return iso; } };

/* ---------- journey bar (same on every case, PM-JAY and private) ---------- */
function journeyBar(j) {
  if (!j) return "";
  const a = j.action;
  const steps = j.steps.map((s) => `<li class="${s.state}" title="${esc(s.who)}"><span class="jn">${s.state === "done" ? "✓" : s.n}</span><span class="jl"><b>${esc(s.label)}</b><small>${esc(s.who)}</small></span></li>`).join("");
  let now;
  if (a) {
    const go = canGo(a.role) ? `<a class="btn pri jgo" href="${esc(a.route)}" data-jgo="${esc(a.key)}">Go →</a>` : `<span class="chip">Waiting for the ${esc((TURN[a.role] || a.role).toLowerCase())}</span>`;
    now = `<div class="jnow ${esc(a.state)}">${turnChip(j.turn)}<div class="jtext"><b>${esc(a.text)}</b><small>${esc(a.why || "")}</small></div><div class="jright">${a.timer ? timerChip(a.timer, false) : ""}${go}</div></div>`;
  } else if (j.done) now = `<div class="jnow ok"><span class="chip ok">Done</span><div class="jtext"><b>This case is complete</b><small>Nothing is waiting on anyone.</small></div></div>`;
  else if (j.cancelled) now = `<div class="jnow"><span class="chip">Cancelled</span><div class="jtext"><b>This case was cancelled</b></div></div>`;
  else now = `<div class="jnow">${turnChip(j.turn)}<div class="jtext"><b>${j.turn === "payer" ? "Waiting for the payer (SIMULATED)" : "Nothing for the hospital to do right now"}</b><small>The payer's reply is simulated in this demo; use the Send / outcome controls on the desk.</small></div></div>`;
  const also = (j.also || []).length ? `<div class="jalso"><small>Also waiting:</small> ${j.also.map((x) => (canGo(x.role) ? `<a class="chip ${esc(x.state)}" href="${esc(x.route)}">` : `<span class="chip ${esc(x.state)}">`) + `<b>${esc(TURN[x.role] || x.role)}</b> · ${esc(x.text)}` + (canGo(x.role) ? "</a>" : "</span>")).join(" ")}</div>` : "";
  const nt = (j.notices || []).slice(-4).reverse();
  const notes = nt.length ? `<details class="jnotes"><summary>Hand-offs on this case (${nt.length})</summary><ul>${nt.map((n) => `<li><small>${esc(dayTime(n.at))} IST</small> <span class="chip t-${esc(n.from)}">${esc(TURN[n.from] || n.from)}</span> → <span class="chip t-${esc(n.to)}">${esc(TURN[n.to] || n.to)}</span> ${esc(n.text)}</li>`).join("")}</ul></details>` : "";
  const cs = j.steps.find((x) => x.state === "current") || j.steps[j.steps.length - 1];
  return `<div class="journey${j.private ? " private" : ""}"><ol class="jsteps">${steps}</ol><div class="jcur">Step ${cs.n} of 6 · ${esc(cs.label)} · ${esc(cs.who)}</div>${now}${also}${notes}</div>`;
}
const miniJourney = (j) => j ? `<span class="mini" title="${esc(j.action || "")}">${j.steps.map((s) => `<i class="${s}"></i>`).join("")}</span>` : "";
const turnTag = (j) => j && j.turn && j.turn !== "none" ? `<span class="chip turn t-${esc(j.turn)}">${esc(TURN[j.turn] || j.turn)}</span>` : "";

/* ---------- "Waiting on me": the role's home ---------- */
async function waitingCard(role, { limit = 6, title = "Waiting on me" } = {}) {
  const w = await api("/api/waiting" + (S.admin ? `?role=${role}` : "")).catch(() => null);
  if (!w) return "";
  S.waiting = w.items;
  const items = w.items;
  const row = (t, i) => `<a class="wt ${esc(t.state)}${i >= limit ? " more" : ""}" href="${esc(t.route)}" data-wt="${esc(t.key)}" ${i >= limit ? "hidden" : ""}>
      <span class="wn">${i + 1}</span>
      <span class="wbody"><b>${esc(t.text)}</b><small>${esc(t.patient)} · ${esc(t.bed || "")} · step ${t.step_n}: ${esc(t.step_label)}</small><small class="why">${esc(t.why || "")}</small></span>
      <span class="wr">${t.timer ? timerChip(t.timer, false) : `<span class="chip ${t.state === "overdue" ? "bad" : t.state === "warn" ? "warn" : ""}">${t.state === "overdue" ? "Do now" : "Today"}</span>`}</span></a>`;
  const ho = (w.handoffs || []).slice(0, 4);
  return `<div class="card waiting"><div class="row between"><h2 style="margin:0">${esc(title)}</h2>
      <small>${items.length ? `${items.length} task${items.length === 1 ? "" : "s"}${w.counts?.urgent ? ` · <b style="color:var(--bad)">${w.counts.urgent} urgent</b>` : ""} · ordered by deadline · say “next task”` : ""}</small></div>
    ${items.length ? `<div class="wlist">${items.map(row).join("")}</div>${items.length > limit ? `<button class="btn ghost sm" id="wt_more" type="button">Show all ${items.length}</button>` : ""}` : `<div class="empty"><b>All clear</b>Nothing is waiting on you right now.</div>`}
    ${ho.length ? `<div class="handoffs"><small class="muted">Handed to you recently</small>${ho.map((h) => `<a href="${roleCase(role, h.case_id)}" class="ho"><small>${esc(h.at_ist || "")}</small> <b>${esc(h.patient)}</b> · ${esc(h.text)}</a>`).join("")}</div>` : ""}</div>`;
}
function wireWaiting(root) {
  const b = $("#wt_more", root); if (b) b.onclick = () => { $$(".wt.more", root).forEach((x) => (x.hidden = false)); b.remove(); };
}

/* ---------- nursing charts: read-only for doctor/desk, editable (by dictation) for the nurse ---------- */
const VIT = [["temp", "Temp"], ["pulse", "Pulse"], ["resp", "Resp"], ["bp", "BP"], ["spo2", "SpO₂"], ["sugar", "Sugar"]];
const vitCell = (e, k) => {
  if (e[k] === undefined || e[k] === null || e[k] === "") return `<td class="muted">–</td>`;
  const bad = (e.flags || []).some((f) => f.vital === k);
  return `<td class="${bad ? "flag" : ""}">${esc(e[k])}${k === "temp" ? "°" + esc(e.temp_unit || "F") : k === "spo2" ? "%" : ""}</td>`;
};
function chartTables(n, max = 10) {
  n = n || {};
  const V = [...(n.vitals || [])].reverse().slice(0, max), M = [...(n.meds || [])].reverse().slice(0, max), N = [...(n.notes || [])].reverse().slice(0, 6);
  return `<h3>TPR / vitals chart</h3>${V.length ? `<div class="scroll"><table class="chart"><thead><tr><th>When (IST)</th>${VIT.map(([, l]) => `<th>${l}</th>`).join("")}<th>By</th></tr></thead><tbody>${V.map((e) => `<tr><td><small>${esc(dayTime(e.at))}</small></td>${VIT.map(([k]) => vitCell(e, k)).join("")}<td><small>${esc((e.by || "").split(" (")[0])}</small></td></tr>`).join("")}</tbody></table></div>` : `<small class="muted">No vitals charted yet.</small>`}
    <h3 style="margin-top:12px">Drug chart</h3>${M.length ? `<div class="scroll"><table class="chart"><thead><tr><th>When (IST)</th><th>Medicine</th><th>Dose</th><th>Route</th><th>Status</th><th>By</th></tr></thead><tbody>${M.map((e) => `<tr><td><small>${esc(dayTime(e.at))}</small></td><td>${esc(e.drug)}</td><td>${esc(e.dose || "–")}</td><td>${esc(e.route || "–")}</td><td><span class="chip ${e.status === "given" ? "ok" : "warn"}">${esc(e.status)}</span></td><td><small>${esc((e.by || "").split(" (")[0])}</small></td></tr>`).join("")}</tbody></table></div>` : `<small class="muted">No medicines charted yet.</small>`}
    <h3 style="margin-top:12px">Nursing notes</h3>${N.length ? `<ul class="list">${N.map((e) => `<li><small class="muted">${esc(dayTime(e.at))} IST · ${esc((e.by || "").split(" (")[0])}</small><br>${esc(e.text)}</li>`).join("")}</ul>` : `<small class="muted">No nursing notes yet.</small>`}`;
}
function nursingCard(v, mode) {   // mode: "doctor" (can acknowledge) | "desk" (read-only)
  const ns = v.nursing_summary; if (!ns) return "";
  const cur = v.journey ? v.journey.current : 0;
  if (cur < 4 && !(ns.open_alerts || []).length) return "";   // nothing to show before the stay
  const open = ns.open_alerts || [];
  const alerts = open.length ? `<div class="note bad alertbar"><b>Nurse alert${open.length > 1 ? "s" : ""} · for your review</b>
    <ul>${open.map((a) => `<li>${esc(dayTime(a.at))} IST · ${esc(a.text)}</li>`).join("")}</ul>
    <small>Alert only: ClaimVoice does not give clinical advice.</small><details><summary><small>When is a value flagged?</small></summary><small>${esc(ns.thresholds)}</small></details>
    ${mode === "doctor" ? `<div style="margin-top:8px"><button class="btn sm" id="ack_alert" type="button">Seen · acknowledge</button></div>` : ""}</div>` : "";
  const miss = (ns.missing || []).length && cur >= 4 ? `<div class="note warn" style="margin-top:8px"><b>Charts missing for the claim:</b> ${esc(ns.missing.join("; "))}${mode === "desk" ? " · the nurse has been asked to complete them." : ""}</div>` : "";
  return `${alerts}<div class="card nursing"><div class="row between"><h2 style="margin:0">Nursing charts</h2><small>${ns.counts.vitals} vitals · ${ns.counts.meds} medicines · ${ns.counts.notes} notes · claim documents for PM-JAY</small></div>${miss}
    <details style="margin-top:8px" ${open.length ? "open" : ""}><summary>View the charts</summary><div style="margin-top:8px">${chartTables(v.case.nursing, 6)}</div></details></div>`;
}
function wireNursing(root, v) {
  const b = $("#ack_alert", root); if (!b) return;
  b.onclick = async () => { const r = await act(b, () => api(`/api/cases/${v.id}/nursing/ack`, { body: {} }), "Alert acknowledged"); if (r) render(); };
}

/* ---------- nurse: ward home ---------- */
async function nurseHome(app) {
  const [wc, ward] = await Promise.all([waitingCard("nurse", { title: "Waiting on me · ward" }), api("/api/nursing/ward")]);
  S.list = ward.patients.map((p) => p.case_id);
  const lv = (e) => e ? `<small>${esc(dayTime(e.at))}</small><br>${VIT.filter(([k]) => e[k] !== undefined && e[k] !== null).map(([k, l]) => `<span class="${(e.flags || []).some((f) => f.vital === k) ? "flagtxt" : ""}">${l} ${esc(e[k])}${k === "temp" ? "°" + esc(e.temp_unit || "F") : ""}</span>`).join(" · ")}` : `<small class="muted">none yet</small>`;
  app.innerHTML = `<div class="row between" style="margin-bottom:12px"><div><h1>Good day, ${esc(S.user.name.split(" (")[0])}</h1><small>Ward nurse · vitals and medicines for ${ward.patients.length} patients. Dictate by bed; nothing is saved until you confirm.</small></div>
      <a class="btn pri big" href="#/sweep">● Bedside sweep · dictate several beds</a></div>
    ${wc}
    <div class="card" style="padding:0;margin-top:14px"><div style="padding:14px 16px 0"><h2>My ward</h2></div>
    ${ward.patients.length ? `<table class="resp"><thead><tr><th>Patient</th><th>Last vitals</th><th>Vitals due</th><th>Medicines due</th><th>Charts</th><th>Alerts</th></tr></thead><tbody>
    ${ward.patients.map((p) => `<tr class="click" data-id="${esc(p.case_id)}"><td><b>${esc(p.patient)}</b><br><small>${esc(p.bed)} · ${esc(p.payer)} · ${esc(p.doctor.split(" (")[0])}</small></td>
      <td>${lv(p.last_vitals)}</td><td>${p.vitals_due ? timerChip(p.vitals_due, false) : `<span class="chip ok">OK</span>`}</td><td>${p.meds_due ? timerChip(p.meds_due, false) : `<span class="chip ok">OK</span>`}</td>
      <td><small>${p.counts.vitals} V · ${p.counts.meds} M · ${p.counts.notes} N</small>${p.missing.length ? `<br><span class="chip warn" title="${esc(p.missing.join("; "))}">${p.missing.length} missing</span>` : ""}</td>
      <td>${p.alerts.length ? `<span class="chip bad">${p.alerts.length} open</span>` : `<span class="chip ok">none</span>`}</td></tr>`).join("")}</tbody></table>` : empty("No patients in a bed", "Patients appear here once the desk registers them.")}
    </div>
    <details class="card" style="margin-top:14px"><summary><b>When does ClaimVoice flag a vital?</b> (an alert for the doctor only, not clinical advice)</summary><p style="margin-top:8px"><small>${esc(ward.thresholds || "")}</small></p></details>`;
  wireWaiting(app);
  $$("tr.click", app).forEach((r) => (r.onclick = () => (location.hash = `#/n/${r.dataset.id}`)));
}

/* ---------- nurse: dictation → editable preview → confirm ---------- */
const SAMPLE_SWEEP = "Bed 9 Venkat Rao, temp 100.2, pulse 98, BP 128/80, SpO2 91 on 3 litres; inj ceftriaxone 1 gram IV given. Bed 4 Ramesh, temperature 99, pulse 84, BP 118/76, sugar 142, tab paracetamol 650 given, took diet well. Bed 2 Suresh pulse 96 BP 104/66 SpO2 98.";
function partCard(it, i, ward, fixed) {
  const v = it.vitals || {};
  const pick = fixed ? `<b>${esc(it.patient || "")}</b> <small>${esc(it.bed || "")}</small><input type="hidden" data-f="case_id" value="${esc(it.case_id)}">`
    : `<select data-f="case_id" aria-label="Patient"><option value="">Pick the patient…</option>${ward.map((p) => `<option value="${esc(p.case_id)}" ${p.case_id === it.case_id ? "selected" : ""}>${esc(p.bed)} · ${esc(p.patient)}</option>`).join("")}</select>`;
  const meds = (it.meds || []).map((m) => medRow(m)).join("");
  return `<div class="part card" data-i="${i}" data-unit="${esc(v.temp_unit || "")}" data-raw="${esc(it.text || "")}">
    <div class="row between"><div class="row" style="gap:8px">${pick}<span class="chip ${it.confidence === "high" ? "ok" : it.confidence === "medium" ? "warn" : "bad"}">${esc(it.confidence || "manual")}</span>${it.engine === "ai" ? `<span class="chip info">AI assist</span>` : ""}</div>
      ${fixed ? "" : `<button class="btn ghost sm" type="button" data-rm="${i}">Remove</button>`}</div>
    ${it.why ? `<small class="muted">${esc(it.why)}</small>` : ""}${it.text ? `<div><small class="muted">Heard: “${esc(it.text)}”</small></div>` : ""}
    ${(it.corrections || []).length ? `<div class="note info said" style="margin-top:8px">${it.corrections.map((c) => `<b>You said:</b> “${esc(c.said)}” → used <b>${esc(c.to)}</b> (not ${esc(c.from)})`).join("<br>")}</div>` : ""}
    ${(it.warnings || []).map((w) => `<div class="note warn" style="margin-top:8px">${esc(w)}</div>`).join("")}
    ${(it.flags || []).length ? `<div class="note bad" style="margin-top:8px"><b>Abnormal, the doctor will be alerted:</b> ${it.flags.map((f) => esc(f.text)).join("; ")}</div>` : ""}
    <div class="vgrid">${[...VIT, ["o2", "O₂"]].map(([k, l]) => `<label>${l}<input data-v="${k}" value="${esc(v[k] ?? "")}" inputmode="${k === "bp" || k === "o2" ? "text" : "decimal"}"></label>`).join("")}</div>
    <div class="meds"><small class="muted">Medicines</small>${meds}</div><button class="btn ghost sm" type="button" data-addmed>+ Add a medicine</button>
    <label style="margin-top:8px">Nursing note<textarea data-f="notes" rows="2">${esc((it.notes || []).join("\n"))}</textarea></label></div>`;
}
const medRow = (m = {}) => `<div class="medrow"><input data-m="drug" placeholder="Medicine" value="${esc(m.drug || "")}"><input data-m="dose" placeholder="Dose" value="${esc(m.dose || "")}"><input data-m="route" placeholder="Route" value="${esc(m.route || "")}"><select data-m="status">${["given", "held", "refused"].map((s) => `<option ${m.status === s ? "selected" : ""}>${s}</option>`).join("")}</select><button class="btn ghost sm" type="button" data-rmm>✕</button></div>`;
function readParts(root) {
  return $$(".part", root).map((p) => {
    const vit = {}; $$("[data-v]", p).forEach((i) => { if (i.value.trim() !== "") vit[i.dataset.v] = i.value.trim(); });
    if (p.dataset.unit && vit.temp) vit.temp_unit = p.dataset.unit;
    const meds = $$(".medrow", p).map((r) => Object.fromEntries($$("[data-m]", r).map((i) => [i.dataset.m, i.value.trim()]))).filter((m) => m.drug);
    const notes = $("[data-f=notes]", p).value.split("\n").map((x) => x.trim()).filter(Boolean);
    return { case_id: $("[data-f=case_id]", p).value, vitals: vit, meds, notes, raw: p.dataset.raw || "", _el: p };
  });
}
function mountParts(box, items, ward, { fixed = false, onSaved }) {
  box.innerHTML = items.length ? `<div class="parts">${items.map((it, i) => partCard(it, i, ward, fixed)).join("")}</div>
    <div class="row" style="margin-top:12px;justify-content:flex-end"><small class="muted" style="flex:1">Check every value. Nothing is saved until you press Save. Abnormal vitals send an alert to the doctor (no advice).</small><button class="btn pri big" id="n_save" type="button">Save to the chart${items.length > 1 ? ` (${items.length} beds)` : ""}</button></div>` : "";
  const wire = () => {
    $$("[data-rm]", box).forEach((b) => (b.onclick = () => { b.closest(".part").remove(); if (!$$(".part", box).length) box.innerHTML = ""; }));
    $$("[data-addmed]", box).forEach((b) => (b.onclick = () => { b.previousElementSibling.insertAdjacentHTML("beforeend", medRow()); wire(); }));
    $$("[data-rmm]", box).forEach((b) => (b.onclick = () => b.closest(".medrow").remove()));
  };
  wire();
  const save = $("#n_save", box); if (!save) return;
  save.onclick = async () => {
    const parts = readParts(box);
    const miss = parts.findIndex((p) => !p.case_id);
    if (miss >= 0) { toast(`Pick the patient for part ${miss + 1}: ClaimVoice never guesses a bed.`, true); return; }
    const seen = new Set(parts.map((p) => p.case_id)); if (seen.size < parts.length) { toast("Two parts are for the same patient. Merge them or remove one.", true); return; }
    const r = await act(save, () => api("/api/nursing/save", { body: { entries: parts.map(({ _el, ...e }) => e) } }));
    if (!r) return;
    const al = r.saved.reduce((n, s) => n + s.alerts.length, 0);
    toast(`Saved to ${r.saved.length} chart${r.saved.length > 1 ? "s" : ""}${al ? ` · ${al} alert${al > 1 ? "s" : ""} sent to the doctor` : ""}${r.skipped.length ? ` · skipped: ${r.skipped.map((x) => x.why).join("; ")}` : ""}`, !!r.skipped.length);
    box.innerHTML = `<div class="card ok-card"><b>Saved</b><ul>${r.saved.map((s) => `<li>${esc(s.patient)} (${esc(s.bed)}): ${[s.vitals ? `${s.vitals} vitals` : "", s.meds ? `${s.meds} medicine(s)` : "", s.notes ? `${s.notes} note(s)` : ""].filter(Boolean).join(", ")}${s.alerts.length ? ` · <span class="chip bad">alert to doctor: ${esc(s.alerts.map((a) => a.text).join("; "))}</span>` : ""}</li>`).join("")}</ul></div>`;
    S.drafts = {}; if (onSaved) onSaved(r);
  };
}
async function nurseParse(text, caseId) { return api("/api/nursing/parse", { body: { text, ...(caseId ? { case_id: caseId } : {}) } }); }

async function sweepPage(app) {
  const ward = (await api("/api/nursing/ward")).patients;
  app.innerHTML = `<a href="#/nurse" class="btn ghost sm" style="padding-left:0">← My ward</a>
    <div class="card"><h1>Bedside sweep</h1><small>Dictate vitals and medicines for one bed or the whole ward, bed by bed (English, Hinglish or Telugu-English). Say the bed number or name before each patient.</small>
    ${dictBox("sweep_text", { label: "Dictate the sweep", placeholder: "e.g. bed 9 temp 100.2 pulse 98 BP 128/80 SpO2 91, inj ceftriaxone 1 g IV given. Bed 4 pulse 84 sugar 142 …", sample: true, rows: 6 })}
    <div class="row"><button class="btn pri" id="sw_go" type="button">Split by bed and read</button><button class="btn" id="sw_manual" type="button">Add a bed by hand</button></div></div>
    <div id="sw_out" style="margin-top:14px"></div>`;
  wireDict(app, { sweep_text: SAMPLE_SWEEP });
  const out = $("#sw_out"), done = () => { S.drafts.sweep_text = ""; };
  $("#sw_go").onclick = async (e) => {
    const t = $("#sweep_text").value.trim(); if (!t) { toast("Dictate or type something first. Tap “Use sample” to see how it works.", true); return; }
    const r = await act(e.target, () => nurseParse(t));
    if (!r) return;
    if (!r.items.length) { out.innerHTML = `<div class="note warn">${esc(r.message || "Nothing believable was heard.")}</div>`; return; }
    if (r.message) toast(r.message, true);
    mountParts(out, r.items, ward, { onSaved: done });
  };
  $("#sw_manual").onclick = () => mountParts(out, [...$$(".part", out).length ? readParts(out).map((p) => ({ case_id: p.case_id, vitals: p.vitals, meds: p.meds, notes: p.notes, text: p.raw })) : [], { case_id: "", vitals: {}, meds: [], notes: [], confidence: "manual", why: "Typed by hand", text: "" }], ward, { onSaved: done });
}

async function nurseCase(app, id) {
  const [v, wardR] = await Promise.all([api(`/api/cases/${id}`), api("/api/nursing/ward")]);
  S.v = v;
  const c = v.case, ns = v.nursing_summary, me = wardR.patients.find((p) => p.case_id === id);
  app.innerHTML = `<a href="#/nurse" class="btn ghost sm" style="padding-left:0">← My ward</a>
    <div class="card"><div class="row between"><h1 style="margin:0">${esc(c.patient.name)} <small style="font-size:.95rem">${esc(c.patient.age)} / ${esc(c.patient.sex)}</small></h1><small>${esc(c.patient.bed)}</small></div>
      <div class="row" style="gap:6px;margin-top:6px">${stageChip(v)}<span class="chip">${esc(c.payer)}</span><small>${esc(c.patient.doctor)}</small>${me?.vitals_due ? timerChip(me.vitals_due) : ""}${me?.meds_due ? timerChip(me.meds_due) : ""}</div></div>
    ${journeyBar(v.journey)}
    ${(ns.open_alerts || []).length ? `<div class="note bad" style="margin-top:12px"><b>Open alert with the doctor:</b> ${esc(ns.open_alerts.map((a) => a.text).join("; "))}</div>` : ""}
    ${(ns.missing || []).length ? `<div class="note warn" style="margin-top:12px"><b>Charts missing for the claim:</b> ${esc(ns.missing.join("; "))}. Dictate them below.</div>` : ""}
    <div class="card" style="margin-top:14px"><h2>Chart ${esc(c.patient.name.split(" ")[0])}</h2>
      ${dictBox("n_text", { label: "Dictate vitals, medicines and notes", placeholder: "e.g. temp 99.4, pulse 88, BP 120/80, SpO2 97, sugar 142; tab paracetamol 650 given; took diet well", sample: true, rows: 4 })}
      <div class="row"><button class="btn pri" id="n_parse" type="button">Read it</button><a class="btn" href="#/sweep">Chart other beds too</a></div>
      <div id="n_out" style="margin-top:12px"></div></div>
    <div class="card" style="margin-top:14px"><h2>Charts</h2>${chartTables(c.nursing, 12)}</div>`;
  wireDict(app, { n_text: `temp 99.4, pulse 88, BP 120/80, SpO2 97, sugar 142; tab paracetamol 650 given; took diet well` });
  $("#n_parse").onclick = async (e) => {
    const t = $("#n_text").value.trim(); if (!t) { toast("Dictate or type something first.", true); return; }
    const r = await act(e.target, () => nurseParse(t, id)); if (!r) return;
    if (!r.items.length) { $("#n_out").innerHTML = `<div class="note warn">${esc(r.message || "Nothing believable was heard.")}</div>`; return; }
    mountParts($("#n_out"), r.items.slice(0, 1).map((i) => ({ ...i, case_id: id, patient: c.patient.name, bed: c.patient.bed })), wardR.patients, { fixed: true, onSaved: () => { S.drafts.n_text = ""; setTimeout(render, 1400); } });
  };
}

/* ---------- commands: next task, what's waiting, sweep, chart ---------- */
function nextTaskNav(items) {
  if (!items || !items.length) return cmdSay("All clear. Nothing is waiting on you.");
  const base = (h) => h.split("/").slice(0, 3).join("/");
  const k = items.findIndex((i) => base(i.route) === base(location.hash));
  const t = items[(k + 1) % items.length];
  cmdSay(`<b>${esc(t.what)}</b> · ${esc(t.patient)} (${esc(t.bed || "")})<br><small>${esc(t.why || "")}</small>`);
  nav(t.route, () => focusDict("#mode textarea.dict, #tab textarea.dict, #n_text"));
}
async function showWaiting(items) {
  const rows = (items || []).map((i) => `<tr><td><a href="${esc(i.route)}" data-v="go">${esc(i.patient)}</a><br><small>${esc(i.bed || "")}</small></td><td><b>${esc(i.what)}</b><br><small>${esc(i.why || "")}</small></td><td><small>${esc(i.step_label || "")}</small></td><td>${i.urgent ? `<span class="chip bad">${esc(i.due || "now")}</span>` : `<small>${esc(i.due || "today")}</small>`}</td></tr>`).join("");
  return modal(`<h2>Waiting on me</h2>${rows ? `<table class="resp"><thead><tr><th>Patient</th><th>What to do and why</th><th>Journey step</th><th>Due</th></tr></thead><tbody>${rows}</tbody></table>` : empty("All clear", "Nothing is waiting on you.")}<div class="row" style="justify-content:flex-end;margin-top:10px"><button class="btn" data-v="close" autofocus>Close</button></div>`, { wide: true });
}

/* ---------- Try it yourself: the one-patient story ---------- */
const STORY = [
  ["desk", "swathi", "Desk registers and checks", "Desk queue → Suresh Babu (Bed 2) is at step 1: Overview → verify the beneficiary card. Or “+ Admit patient” to register a new one. The journey bar shows “Desk's turn”.", "#/case/c4/overview"],
  ["doctor", "dr.rao", "Doctor dictates the admission note", "Home shows it first under Waiting on me. Open Suresh Babu → Use sample (or dictate) → Draft → sign (PIN 1234). The bar flips to the desk: “Pre-auth pack ready, sent to desk”.", "#/p/c4/admission"],
  ["desk", "swathi", "Desk sends the pre-auth (48 h)", "Waiting on me → documents → Pre-auth → Mark ready → Send (SIMULATED payer). The patient moves to step 4.", "#/case/c4/preauth"],
  ["nurse", "sister.lakshmi", "Nurse charts during the stay", "Bedside sweep → Use sample or dictate “bed 2 temp 101 pulse 110 …” → check → Save. Abnormal vitals raise an alert for the doctor.", "#/sweep"],
  ["doctor", "dr.rao", "Doctor sees the alert, does rounds, discharges", "Acknowledge the alert; say “note for bed 2: …”; Discharge → dictate the summary, set the surgery date → sign (PIN 1234).", "#/p/c4/discharge"],
  ["desk", "swathi", "Desk builds the pack and claims", "Discharge & claim: photo + feedback form → update discharge → submit the claim (day 15) → payer reply is SIMULATED.", "#/case/c4/discharge"],
];

/* ---------- "What this screen is for" notes ----------
   One plain-English line at the top of each screen, tab and doctor mode. Added after render by a tiny idempotent observer, so no page code changes.
   Text only: nothing here changes behaviour. */
const PURPOSE = {
  queue: "Insurance desk (Arogya Mitra): every insured patient and what is due next. Start with “Waiting on me”; click a patient to open the case.",
  deskcase: "One patient's whole claim. The bar shows the 6 steps, whose turn it is and the next action; the tabs below hold the desk's work.",
  tab: {
    overview: "Overview · desk: check the patient's insurance card (eligibility) and fix any mismatches before pre-auth.",
    preauth: "Pre-auth · desk: confirm the package, tick off what the payer needs, then send the request (payer reply is simulated).",
    cashless: "Cashless · desk: the private-insurer (TPA) bill, deductions, patient share and settlement (all simulated).",
    documents: "Documents · desk: upload the papers the payer asks for. Red = missing, green = done.",
    queries: "Queries · desk: the payer asked something. Reply inside the timer (2 h for pre-auth) using the doctor's words.",
    treatment: "Treatment & enhancement · desk: extend the stay or change bed if the doctor asks; shows what the payer approved.",
    discharge: "Discharge & claim · desk: after the doctor signs the discharge summary, build the pack, enter the bill and file the claim (due by day 15).",
    review: "Review · desk: ask the payer to look again after a deduction or rejection (once, within 15 days).",
    special: "More actions · desk: rare cases (cancel, package change, transfer, LAMA/death, arbitration). Most patients never need this.",
    handoffs: "Hand-offs · desk: who passed this case to whom, and when.",
    audit: "Audit trail · desk: every action on this case, who did it and when.",
  },
  doctor: "Doctor home: your patients and what each needs from you. Start with “Waiting on me”, or dictate the whole round at once.",
  rounds: "Doctor · rounds: dictate every patient in one go. ClaimVoice splits it by patient and you confirm; nothing is saved before that.",
  doccase: "Doctor · one patient: dictate, check the draft, then sign with your registration number and PIN. The bar shows the 6 steps.",
  mode: {
    admission: "Admission note: say or paste what you found and the plan. It drafts the pre-auth and lists what the payer still needs.",
    query: "Answer query: the payer asked for more information. Dictate your reply; the desk sends it.",
    note: "Daily note: today's findings and plan. It goes into the claim file and may flag a nurse alert for review.",
    enhancement: "Extend stay: ask for more days or a bed change. The desk sends it to the payer.",
    discharge: "Discharge: dictate the hospital course and plan, check the draft, then sign. Signing hands the pack to the desk.",
    review: "Review grounds: say why the payer's deduction or rejection is wrong. The desk files the review.",
    resub: "Resubmission: sign the changed package so the desk can send it again.",
  },
  nurse: "Ward nurse: vitals and medicines for your ward. Start with “Waiting on me”. You can chart and read, but not sign off or send to the payer.",
  sweep: "Ward nurse · bedside sweep: dictate vitals and medicines for one or many beds; you check the preview, then save. Abnormal values alert the doctor (alert only).",
  nursecase: "Ward nurse · one patient: their TPR chart, drug chart and nursing notes (these are PM-JAY claim documents).",
  admin: "Admin: admit a patient, import from the hospital system, or reset the demo ward. Not part of the clinical workflow.",
  evals: "Evals: measured accuracy of the rules and the AI on test dictations (synthetic data) and the robustness checks. For reviewers, not daily work.",
  about: "What's simulated: which parts are real and which are demo stand-ins (payer replies, Aadhaar check, NHCX). Also the voice-coverage score.",
};
function purposeText() {
  const [, page, id, tab] = (location.hash || "").split("/");
  if (!S.user) return {};
  const out = {};
  if (page === "patients") out.page = PURPOSE.doctor;
  else if (page === "rounds") out.page = PURPOSE.rounds;
  else if (page === "p") { out.page = PURPOSE.doccase; const m = document.querySelector("#app .pills [data-m].on")?.dataset.m || (tab || ""); out.mode = PURPOSE.mode[m] || (document.querySelector("#mode #adm") ? PURPOSE.mode.admission : document.querySelector("#mode #dis") ? PURPOSE.mode.discharge : document.querySelector("#mode #note") ? PURPOSE.mode.note : ""); }
  else if (page === "nurse") out.page = PURPOSE.nurse;
  else if (page === "sweep") out.page = PURPOSE.sweep;
  else if (page === "n") out.page = PURPOSE.nursecase;
  else if (page === "case" && S.role === "desk") { out.page = PURPOSE.deskcase; out.tab = PURPOSE.tab[tab || "overview"]; }
  else if (page === "case" && S.role === "doctor") out.page = PURPOSE.doccase;
  else if (page === "case" && S.role === "nurse") out.page = PURPOSE.nursecase;
  else if (page === "evals") out.page = PURPOSE.evals;
  else if (page === "admin") out.page = PURPOSE.admin;
  else if (page === "about") out.page = PURPOSE.about;
  else out.page = S.role === "doctor" ? PURPOSE.doctor : S.role === "nurse" ? PURPOSE.nurse : PURPOSE.queue;
  return out;
}
function putPurpose(host, key, text) {
  if (!host) return;
  let el = host.querySelector(`:scope > .purpose[data-k="${key}"]`);
  if (!text) { if (el) el.remove(); return; }
  if (el && el.textContent === "ⓘ " + text) return;
  if (!el) { el = document.createElement("p"); el.className = "purpose"; el.dataset.k = key; host.prepend(el); }
  el.textContent = "ⓘ " + text;
}
let _purposeBusy = false;
function refreshPurpose() {
  if (_purposeBusy) return; _purposeBusy = true;
  try {
    const p = purposeText(), app = document.getElementById("app");
    putPurpose(app, "page", p.page);
    putPurpose(app.querySelector("#tab"), "tab", p.tab);
    putPurpose(app.querySelector("#mode"), "mode", p.mode);
  } finally { _purposeBusy = false; }
}
new MutationObserver(() => requestAnimationFrame(refreshPurpose)).observe(document.getElementById("app"), { childList: true, subtree: true });
window.addEventListener("hashchange", () => setTimeout(refreshPurpose, 0));

/* ---------- command bar: ward answers and the friendlier "didn't catch that" card ---------- */
function runChip(text) { const i = document.getElementById("cmd"); if (i) i.value = text; runCommand(text); }
function askCard(a) {
  const pts = (a.patients || []).map((p) => `<a class="chip ${p.urgent ? "warn" : "pri"}" href="${esc(p.route)}" title="${esc(p.note || "")}"><b>${esc(p.patient)}</b> · ${esc((p.bed || "").split("/").pop().trim())}</a>` + (p.note ? ` <small>${esc(p.note)}</small>` : "")).join("<br>");
  cmdSay(`<b>${esc(a.headline)}</b>${pts ? `<div class="askpts">${pts}</div>` : ""}${(a.lines || []).map((l) => `<br><small>${esc(l)}</small>`).join("")}<br><small class="muted">Answered from the saved cases only. Tap a name to open the patient.</small> <button class="btn ghost sm" id="ask_x" type="button">Close</button>`, false, 45000);
  const x = document.getElementById("ask_x"); if (x) x.onclick = () => (document.getElementById("cmdout").hidden = true);
}
function missCard(r) {
  cmdSay(`${esc(r.say)}<div class="askpts">${(r.chips || []).map((c) => `<button class="chip pri chipbtn" type="button" data-say="${esc(c)}">${esc(c)}</button>`).join(" ")}</div>`, false, 30000);
  document.querySelectorAll("#cmdout [data-say]").forEach((b) => (b.onclick = () => runChip(b.dataset.say)));
}

/* ---------- unsaved dictation survives a refresh: mirror the drafts to this tab's sessionStorage ---------- */
setInterval(() => { try { sessionStorage.setItem("cv_drafts", JSON.stringify(S.drafts || {})); } catch { /* private mode: skip */ } }, 1000);
