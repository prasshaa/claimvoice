/* ClaimVoice web app: doctor (mobile) and insurance desk (desktop) on one state machine.
   Every dictation box is a plain <textarea> so Wispr Flow (or any dictation tool) can type into it. */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const inr = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");
const S = { cfg: null, user: null, role: "desk", doctor: "rao", queueGroup: "all",
  drafts: (() => { try { return JSON.parse(sessionStorage.getItem("cv_drafts") || "{}") || {}; } catch { return {}; } })() };   // unsaved dictation survives a page refresh (this tab only)

/* ---------- API ---------- */
async function api(path, opts = {}) {
  const res = await fetch(path, {
    method: opts.method || (opts.body ? "POST" : "GET"),
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  }).catch(() => { throw new Error("Can't reach the ClaimVoice server. Check the connection and try again."); });
  let data = null;
  try { data = await res.json(); } catch { /* non-JSON */ }
  if (data && data.ai_status) { S.ai = data.ai_status; aiChip(); }
  if (res.ok && path === "/api/demo/reset") { S.drafts = {}; try { sessionStorage.removeItem("cv_drafts"); } catch {} }   // a reset also forgets unsaved typing
  if (res.status === 401 && !path.startsWith("/api/login")) { S.user = null; loginPage(); throw new Error("Please log in."); }
  if (!res.ok) {
    const d = data?.detail;
    throw new Error(Array.isArray(d) ? d.map((x) => x.msg).join("; ") : d || `Something went wrong (${res.status}).`);
  }
  return data;
}
function toast(msg, bad = false) {
  const t = $("#toast"); t.textContent = msg; t.className = "toast" + (bad ? " bad" : ""); t.hidden = false;
  clearTimeout(t._h); t._h = setTimeout(() => (t.hidden = true), bad ? 6000 : 3200);
}
async function act(btn, fn, okMsg) {
  if (btn && btn.classList.contains("busy")) return null;   // a second click while the first is still running
  if (btn) btn.classList.add("busy");
  try {
    const r = await fn(); if (okMsg) toast(typeof okMsg === "function" ? okMsg(r) : okMsg);
    const n = $("#act_note");
    if (r && n && n.value.trim() && S.v) {   // the dictated note goes into the audit trail with this action
      const t = n.value; n.value = ""; delete S.drafts.act_note;
      await api(`/api/cases/${S.v.id}/action-note`, { body: { text: t, action: (btn?.textContent || "").trim() } }).catch(() => {});
    }
    return r;
  }
  catch (e) { toast(e.message, true); return null; }
  finally { if (btn) btn.classList.remove("busy"); }
}

/* ---------- small renderers ---------- */
function fmtLeft(sec) {
  const neg = sec < 0; let s = Math.abs(sec);
  const d = Math.floor(s / 86400); s %= 86400; const h = Math.floor(s / 3600); const m = Math.floor((s % 3600) / 60);
  const txt = d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m ${Math.floor(s % 60)}s`;
  return neg ? `overdue ${txt}` : `${txt} left`;
}
function timerChip(t, withLabel = true) {
  if (!t) return `<span class="muted">—</span>`;
  const due = Date.parse(t.due);
  return `<span class="chip ${t.state} timer" data-due="${due}" data-state="${t.state}" title="Due ${esc(t.due_ist)}">${withLabel ? esc(t.label) + " · " : ""}<span class="tl">${fmtLeft(t.seconds_left)}</span></span>`;
}
setInterval(() => {
  $$(".timer[data-due]").forEach((el) => {
    const left = Math.round((+el.dataset.due - Date.now()) / 1000);
    const tl = $(".tl", el); if (tl) tl.textContent = fmtLeft(left);
    if (left < 0 && !el.classList.contains("overdue")) { el.classList.remove("ok", "warn"); el.classList.add("overdue"); }
  });
}, 1000);
const GROUPS = ["Pre-auth", "Query to answer", "In treatment", "Discharge & claim", "Review", "Waiting on payer", "Payment", "Done"];
const stageTone = (g) => ({ "Pre-auth": "info", "Query to answer": "warn", "In treatment": "pri", "Discharge & claim": "info", Review: "bad", "Waiting on payer": "", Payment: "ok", Done: "ok" }[g] || "");
const stageChip = (c) => `<span class="chip ${stageTone(c.group)}">${esc(c.stage_label)}</span>`;
const docStatus = { done: ["ok", "Filled from dictation"], uploaded: ["ok", "Uploaded"], said: ["warn", "Said, not uploaded"], missing: ["bad", "Missing"] };
const loading = () => `<div class="card"><div class="skel" style="width:40%"></div><div class="skel"></div><div class="skel" style="width:75%"></div><div class="skel" style="width:60%"></div></div>`;
const errorCard = (msg) => `<div class="card empty"><b>Couldn't load this page</b>${esc(msg)}<div style="margin-top:12px"><button class="btn" onclick="render()">Try again</button></div></div>`;
const empty = (title, msg = "") => `<div class="empty"><b>${esc(title)}</b>${esc(msg)}</div>`;
const outcomeSelect = (id, opts = ["auto", "approve", "query", "deduct", "reject"]) => {
  const L = { auto: "Payer rules decide (auto)", approve: "Approve", query: "Raise a query", deduct: "Part-approve (deduction)", reject: "Reject" };
  return `<select id="${id}" title="Simulated payer outcome" style="width:auto">${opts.map((o) => `<option value="${o}">${L[o]}</option>`).join("")}</select>`;
};
function doctorNeed(c) {
  const s = c.stage, q = c.open_query, e = c.open_enhancement;
  if (["registered", "eligible", "preauth_ready"].includes(s)) return c.package ? (s === "preauth_ready" ? "Pre-auth ready · desk will send" : "Admission note done · desk checking") : "Dictate the admission note";
  if (q && !q.reply) return `Answer payer query (${q.n} of ${q.max}) · 2 h limit`;
  if (q) return "Reply drafted · desk to send";
  if (s === "preauth_submitted") return "Waiting for payer approval";
  if (s === "in_treatment") {
    if (e && e.status === "draft") return "Enhancement drafted · desk to send";
    if (e && e.status === "submitted") return "Enhancement sent · waiting for payer";
    if (/^(Discharge pack|Update discharge)/.test(c.next || "")) return "Discharge summary done · desk adding photo & feedback form";
    if (c.stay && c.stay.state !== "ok") return `Day ${c.stay.day} of ${c.stay.approved} approved · extend stay or discharge`;
    return "Daily note · extend stay · discharge";
  }
  if (["deducted", "claim_rejected", "preauth_rejected"].includes(s)) return "Give grounds for the review request";
  return c.stage_label;
}

/* ---------- shell: role, nav, banner ---------- */
function setUser(u) {
  S.user = u; S.role = u.role === "doctor" ? "doctor" : u.role === "nurse" ? "nurse" : "desk"; S.admin = u.role === "admin"; S.doctor = u.doctor_key || "rao";
}
function shell() {
  document.body.classList.toggle("doctor", S.role !== "desk");
  document.body.classList.remove("login");
  $("#who").hidden = false;
  $("#who").innerHTML = `<span class="chip" title="Logged in as ${esc(S.user.username)}">${esc(S.user.name)} · ${esc({ doctor: "Doctor", nurse: "Ward nurse", desk: "Arogya Mitra desk", admin: "Admin" }[S.user.role])}</span><button class="btn sm ghost" id="logout">Log out</button>`;
  $("#logout").onclick = async () => { await fetch("/api/logout", { method: "POST" }); S.user = null; S.drafts = {}; try { sessionStorage.removeItem("cv_drafts"); } catch {} location.hash = ""; loginPage(); };
  const h = location.hash;
  const links = S.role === "doctor"
    ? [["#/patients", "My patients"], ["#/rounds", "Rounds"]]
    : S.role === "nurse" ? [["#/nurse", "My ward"], ["#/sweep", "Bedside sweep"], ["#/evals", "Evals"], ["#/about", "What's simulated"]]
    : [["#/queue", "Desk queue"], ["#/admin", "Admit / import"], ["#/evals", "Evals"], ["#/about", "What's simulated"]];
  $("#nav").innerHTML = links.map(([href, l]) => `<a href="${href}" class="${h.startsWith(href) ? "on" : ""}">${l}</a>`).join("");
  const bottom = $("#bottom"); bottom.hidden = S.role === "desk";
  bottom.innerHTML = (S.role === "nurse" ? [["#/nurse", "My ward"], ["#/sweep", "● Sweep"], ["#/evals", "Evals"]] : [["#/patients", "Patients"], ["#/rounds", "● Rounds"], ["#/evals", "Evals"]]).map(([href, l]) => `<a href="${href}" class="${h.startsWith(href) ? "on" : ""}">${l}</a>`).join("");
  if (!S.ai) S.ai = S.cfg.ai_status;
  aiChip();
  $("#cmdbar").hidden = false; $("#trybtn").hidden = false;
  $("#hosp").textContent = S.cfg.hospital.name;
}

/* ---------- login (demo users) ---------- */
async function loginPage() {
  document.body.classList.add("login"); document.body.classList.remove("doctor");
  $("#nav").innerHTML = ""; $("#who").hidden = true; $("#bottom").hidden = true; $("#cmdbar").hidden = true; $("#trybtn").hidden = true; tryPanel(false);
  let demo = { users: [], password: "", pin: "" };
  try { demo = await (await fetch("/api/demo-users")).json(); } catch { /* offline */ }
  const label = { doctor: "Doctor", nurse: "Ward nurse", desk: "Arogya Mitra desk", admin: "Admin" };
  $("#app").innerHTML = `<div class="login-wrap"><div class="card"><h1>Log in to ClaimVoice</h1>
    <p class="purpose">ⓘ Pick who you are. Desk (swathi): registers, verifies, sends pre-auth and claims. Doctor (dr.rao): dictates and signs. Nurse (sister.lakshmi): charts vitals and medicines. Admin: resets the demo.</p><small class="muted">Demo login: fixed demo users, password <b class="mono">${esc(demo.password)}</b>, doctor sign-off PIN <b class="mono">${esc(demo.pin)}</b>. Not production authentication.</small>
    <form id="lf" style="margin-top:12px"><label>Username</label><input id="lu" autocomplete="username" placeholder="e.g. dr.rao, sister.lakshmi or swathi">
      <label style="margin-top:8px">Password</label><input id="lp" type="password" autocomplete="current-password">
      <button class="btn pri big" style="margin-top:12px;width:100%">Log in</button></form>
    <h3 style="margin-top:16px">Quick demo login</h3><div class="stack">${demo.users.map((u) => `<button class="btn quick" data-u="${esc(u.username)}"><b>${esc(u.name)}</b> <span class="muted">· ${label[u.role]} · ${esc(u.username)}</span></button>`).join("")}</div></div></div>`;
  const go = async (username, password) => {
    try { const r = await api("/api/login", { body: { username, password } }); setUser(r.user); location.hash = homeHash(); await start(); }
    catch (e) { toast(e.message, true); }
  };
  $("#lf").onsubmit = (e) => { e.preventDefault(); go($("#lu").value, $("#lp").value); };
  $$("[data-u]").forEach((b) => (b.onclick = () => go(b.dataset.u, demo.password)));
}

/* ---------- router ---------- */
async function render() {
  const h = location.hash || homeHash();
  const [_, page, id, tab] = h.split("/");
  shell();
  const app = $("#app");
  app.innerHTML = loading();
  try {
    if (page === "patients") return await doctorHome(app);
    if (page === "rounds") return await roundsPage(app);
    if (page === "p") return await doctorCase(app, id, tab);
    if (page === "nurse") return await nurseHome(app);
    if (page === "sweep") return await sweepPage(app);
    if (page === "n") return await nurseCase(app, id);
    if (page === "case") return S.role === "doctor" ? await doctorCase(app, id) : S.role === "nurse" ? await nurseCase(app, id) : await deskCase(app, id, tab || "overview");
    if (page === "evals") return await evalsPage(app);
    if (page === "admin") return await adminPage(app);
    if (page === "about") return aboutPage(app);
    return S.role === "doctor" ? await doctorHome(app) : S.role === "nurse" ? await nurseHome(app) : await deskQueue(app);
  } catch (e) { app.innerHTML = errorCard(e.message); }
  finally {
    enhanceVoice(app);
    if (S.after) { const f = S.after; S.after = null; setTimeout(() => { try { f(); } catch (e) { toast(e.message, true); } }, 60); }
  }
}
window.addEventListener("hashchange", () => { if (S.user && S.cfg) render(); });

/* ======================================================================
   DESK · queue
   ====================================================================== */
async function deskQueue(app) {
  const cases = await api("/api/cases");
  const g = S.queueGroup;
  const counts = Object.fromEntries(GROUPS.map((x) => [x, cases.filter((c) => c.group === x).length]));
  const active = cases.filter((c) => c.group !== "Done");
  const overdue = active.filter((c) => c.urgent && c.urgent.state === "overdue").length;
  const soon = active.filter((c) => c.urgent && c.urgent.state === "warn").length;
  const atRisk = active.filter((c) => c.payer === "PM-JAY").reduce((a, c) => a + (c.money || 0), 0);
  const shown = (g === "all" ? cases : cases.filter((c) => c.group === g)).sort((a, b) => (a.urgent?.seconds_left ?? 9e9) - (b.urgent?.seconds_left ?? 9e9));
  S.list = shown.map((c) => c.id);
  const wc = await waitingCard("desk", { title: "Waiting on me · desk" });
  app.innerHTML = `
  <div class="row between" style="margin-bottom:12px"><div><h1>Insurance desk</h1><small>Every admitted scheme patient, ordered by the nearest deadline. Times in IST.</small></div>
    <div class="row"><a class="btn" href="#/admin">+ Admit patient</a><a class="btn pri" href="#/admin">Import from HIS</a></div></div>
  ${wc}
  <div class="stats" style="margin-top:14px">
    <div class="stat"><b>${active.length}</b><small>Active cases</small></div>
    <div class="stat"><b style="color:var(--bad)">${overdue}</b><small>Deadline missed</small></div>
    <div class="stat"><b style="color:var(--warn)">${soon}</b><small>Deadline close (act today)</small></div>
    <div class="stat"><b>${inr(atRisk)}</b><small>PM-JAY value in flight</small></div>
  </div>
  <div class="pills">${["all", ...GROUPS].filter((x) => x === "all" || counts[x]).map((x) => `<button data-g="${x}" class="${x === g ? "on" : ""}">${x === "all" ? "All" : x} <b>${x === "all" ? cases.length : counts[x]}</b></button>`).join("")}</div>
  <div class="card" style="padding:0">
  ${shown.length ? `<table class="resp"><thead><tr><th>Patient</th><th>Journey</th><th>Package</th><th>Docs</th><th>Checks</th><th>Deadline</th><th>Next step</th></tr></thead><tbody>
  ${shown.map((c) => `<tr class="click" data-id="${c.id}">
    <td><b>${esc(c.patient.name)}</b><br><small>${esc(c.patient.bed)} · ${esc(c.payer)} · ${esc(c.patient.doctor.split(" (")[0])}</small></td>
    <td>${stageChip(c)}<br>${miniJourney(c.journey)} ${turnTag(c.journey)}</td>
    <td>${c.package ? `<span class="mono">${esc(c.package.code)}</span><br><small>${inr(c.package.amount)}</small>` : `<small class="muted">Not chosen</small>`}</td>
    <td>${c.docs.total ? `<span class="chip ${c.docs.done === c.docs.total ? "ok" : "warn"}">${c.docs.done}/${c.docs.total}</span>` : "—"}</td>
    <td>${c.issues ? `<span class="chip bad">${c.issues} to fix</span>` : `<span class="chip ok">OK</span>`}</td>
    <td>${timerChip(c.urgent)}</td>
    <td><b style="font-weight:600">${esc(c.next)}</b></td></tr>`).join("")}
  </tbody></table>` : empty("Nothing in this stage", "Pick another filter or admit a patient.")}
  </div>`;
  $$(".pills button", app).forEach((b) => (b.onclick = () => { S.queueGroup = b.dataset.g; deskQueue(app); }));
  wireWaiting(app);
  $$("tr.click", app).forEach((r) => (r.onclick = () => (location.hash = `#/case/${r.dataset.id}`)));
}

/* ======================================================================
   DESK · case workspace
   ====================================================================== */
const MAIN_STEPS = [["registered", "Registered"], ["eligible", "Verified"], ["preauth_submitted", "Pre-auth"], ["in_treatment", "Treatment"], ["discharged", "Discharged"], ["claim_submitted", "Claim"], ["paid", "Paid"]];
const STEP_OF = { registered: 0, eligible: 1, preauth_ready: 1, preauth_submitted: 2, preauth_query: 2, preauth_rejected: 2, in_treatment: 3, discharged: 4, claim_submitted: 5, claim_query: 5, claim_approved: 5, deducted: 5, claim_rejected: 5, review_submitted: 5, review_upheld: 5, arbitration: 5, reimbursement: 2, closed: 5, paid: 6, cancelled: 0 };

async function deskCase(app, id, tab) {
  const v = await api(`/api/cases/${id}`);
  S.v = v;
  if (!S.implants) S.implants = await api("/api/implants").catch(() => []);
  const c = v.case, cur = STEP_OF[v.stage];
  const card = c.eligibility?.card;
  const openQ = v.open_query, enh = v.open_enhancement;
  const tabs = [["overview", "Overview", v.mismatches.filter((m) => m.level === "block").length], ["preauth", c.payer === "PM-JAY" ? "Pre-auth" : "Cashless request", 0],
    ...(c.payer !== "PM-JAY" ? [["cashless", "Cashless · TPA", ["discharged", "claim_submitted"].includes(v.stage) || openQ ? 1 : 0]] : []), ["documents", "Documents", 0],
    ["queries", "Queries", openQ ? 1 : 0], ["treatment", "Treatment & enhancement", enh && enh.status === "draft" ? 1 : 0], ["discharge", "Discharge & claim", 0],
    ["review", "Review", ["deducted", "claim_rejected", "preauth_rejected"].includes(v.stage) ? 1 : 0], ["special", "More actions", (v.case.exception?.status === "requested" ? 1 : 0) + (["review_upheld", "arbitration"].includes(v.stage) ? 1 : 0) + ((v.case.resubmissions || []).some((r) => r.status === "draft") ? 1 : 0)], ["handoffs", "Hand-offs", 0], ["audit", "Audit trail", 0]];
  app.innerHTML = `
  <a href="#/queue" class="btn ghost sm" style="padding-left:0">← Desk queue</a>
  <div class="card">
    <div class="row between">
      <div><h1>${esc(c.patient.name)} <small style="font-size:.95rem">${esc(c.patient.age)} / ${esc(c.patient.sex)}</small></h1>
        <div class="row" style="gap:6px">${stageChip(v)}<span class="chip">${esc(c.payer)}</span>${card ? `<span class="chip mono">${esc(card.card_id)}</span>` : `<span class="chip warn">Card not verified</span>`}
        <small>${esc(c.patient.bed)} · ${esc(c.patient.doctor)}</small></div></div>
      <div class="row">${v.timers.map((t) => timerChip(t)).join("")}</div>
    </div>
    ${v.money ? `<div style="margin-top:6px"><small class="muted">Claim value ${inr(v.money)}</small></div>` : ""}
    ${journeyBar(v.journey)}
    <details class="actnote" ${S.drafts.act_note ? "open" : ""}><summary>🎙 Note for the next action (dictate; saved in the audit trail with it)</summary>
      <textarea id="act_note" class="dict short" rows="2" data-voice="note" placeholder="e.g. Spoke to the patient's son, card copy coming tomorrow">${esc(S.drafts.act_note || "")}</textarea></details>
  </div>
  <nav class="tabs">${tabs.map(([k, l, n]) => `<a href="#/case/${id}/${k}" class="${k === tab ? "on" : ""}">${l}${n ? `<span class="chip ${k === "overview" ? "bad" : "warn"}">${n}</span>` : ""}</a>`).join("")}</nav>
  <section id="tab"></section>`;
  const T = { overview: tabOverview, preauth: tabPreauth, documents: tabDocuments, queries: tabQueries, treatment: tabTreatment, discharge: tabDischarge, review: tabReview, special: tabSpecial, handoffs: tabHandoffs, audit: tabAudit, cashless: tabCashless }[tab] || tabOverview;
  T($("#tab"), v);
}
async function refreshCase(v2) {
  if (v2) S.v = v2;
  render();
}
async function send(btn, action, outcomeId) {
  const outcome = outcomeId ? $("#" + outcomeId).value : "auto";
  const r = await act(btn, () => api(`/api/cases/${S.v.id}/send`, { body: { action, outcome } }), (r) => `Simulated ${r.result.workflow === "private" ? "insurer/TPA" : "TMS"}: ${r.result.action} → ${r.result.outcome} (${r.result.ref})`);
  if (r) refreshCase(r);
}

/* --- Overview: eligibility, mismatch checks, bed rules --- */
function tabOverview(el, v) {
  const c = v.case, el0 = c.eligibility;
  el.innerHTML = `<div class="grid g2">
  <div class="card"><h2>Beneficiary check</h2>
    ${el0?.status === "verified" ? `<div class="note ok"><b>Verified</b> · ${esc(el0.method_label)} · ${esc(v.times_ist.eligible || "")}</div>
      <div class="kv" style="margin-top:10px">${[["Name on card", el0.card.name], ["Card ID", el0.card.card_id], ["Age / gender", `${el0.card.age} / ${el0.card.sex}`], ["ABHA", el0.card.abha || "—"], ["Family wallet left", c.payer === "PM-JAY" ? inr(el0.card.wallet) : "n/a (private policy)"]].map(([k, x]) => `<div>${k}</div><div>${esc(x)}</div>`).join("")}</div>`
    : c.payer !== "PM-JAY" ? `<p class="muted">Check the ${esc(c.payer)} policy card / e-card and a photo ID before the doctor's notes go out.</p>
      <div class="grid g2"><div class="field"><label for="polno">Policy / member ID</label><input id="polno" value="${esc(c.card_hint || "")}" placeholder="from the insurer e-card"></div>
      <div class="field"><label for="polm">Checked by</label><select id="polm"><option>Policy card + photo ID</option><option>TPA portal lookup (simulated)</option></select></div></div>
      <button class="btn pri" id="pol_go">Verify policy</button> <small class="sim">No insurer call: the desk confirms what it checked</small>`
    : `<p class="muted">Search the beneficiary registry (demo BIS data) and verify before the doctor's notes go out. Hint from registration: <span class="mono">${esc(c.card_hint || "none")}</span></p>
      <div class="field"><label for="cardq">PM-JAY ID, ABHA or name</label><input id="cardq" value="${esc(c.card_hint || c.patient.name)}" autocomplete="off"></div>
      <div id="cardres" class="stack"></div>
      <div class="field"><label for="meth">How the patient was verified</label><select id="meth"><option value="aadhaar_bio">Aadhaar biometric (fingerprint)</option><option value="otp">Aadhaar OTP</option><option value="face">Face authentication</option><option value="declaration">MS declaration (Aadhaar failed)</option></select></div>
      <small class="sim">SIMULATED · demo card data, no real BIS/Aadhaar call</small>`}
  </div>
  <div class="card"><h2>Mismatch checks</h2>
    ${v.mismatches.length ? `<ul class="list">${v.mismatches.map((m) => `<li><span class="chip ${m.level === "block" ? "bad" : "warn"}">${m.level === "block" ? "Must fix" : "Check"}</span> ${esc(m.msg)}
      ${m.fix ? `<div style="margin-top:6px"><button class="btn sm" data-fix="${m.fix.action}">${esc(m.fix.label)}</button></div>` : ""}</li>`).join("")}</ul>`
    : `<div class="note ok">No mismatches between the hospital record, the card and the doctor's notes.</div>`}
    <h3 style="margin-top:14px">Bed-category rules</h3>
    ${v.bed_checks.length ? `<ul class="list">${v.bed_checks.map((b) => `<li><span class="chip ${b.level === "info" ? "info" : "warn"}">${b.level === "info" ? "Note" : "Check"}</span> ${esc(b.msg)}${b.fix ? ` <button class="btn sm" data-bed="${b.fix.bed}">${esc(b.fix.label)}</button>` : ""}</li>`).join("")}</ul>` : `<small class="muted">No bed issues${v.package ? "" : " (package not chosen yet)"}.</small>`}
  </div></div>
  <div class="card"><h2>What still blocks the next submission</h2>
    ${(() => { const b = ["discharged"].includes(v.stage) ? v.claim_blockers : ["registered", "eligible", "preauth_ready"].includes(v.stage) ? v.preauth_blockers : [];
      return b.length ? `<ul class="list">${b.map((x) => `<li>• ${esc(x)}</li>`).join("")}</ul>` : `<small class="muted">Nothing blocking at this stage.</small>`; })()}
  </div>`;
  $("#pol_go", el) && ($("#pol_go", el).onclick = async (e) => {
    if (!$("#polno").value.trim()) return toast("Enter the policy / member ID.", true);
    const r = await act(e.target, () => api(`/api/cases/${v.id}/eligibility`, { body: { card_id: $("#polno").value.trim(), method: $("#polm").value } }), "Policy verified");
    if (r) refreshCase(r);
  });
  const q = $("#cardq", el);
  if (q) {
    const look = async () => {
      const res = await api(`/api/beneficiaries?q=${encodeURIComponent(q.value)}`).catch(() => []);
      $("#cardres", el).innerHTML = res.length ? res.map((b) => `<div class="row between note"><div><b>${esc(b.name)}</b> · ${esc(b.age)}/${esc(b.sex)} · <span class="mono">${esc(b.card_id)}</span> ${b.active ? `<span class="chip ok">Active</span>` : `<span class="chip bad">Inactive</span>`}<br><small>${esc(b.district || "")} · wallet ${inr(b.wallet)}</small></div>
        <button class="btn pri sm" data-card="${esc(b.card_id)}">Verify</button></div>`).join("") : `<small class="muted">No match in the demo registry. Try the card ID.</small>`;
      $$("[data-card]", el).forEach((btn) => (btn.onclick = async () => {
        const r = await act(btn, () => api(`/api/cases/${v.id}/eligibility`, { body: { card_id: btn.dataset.card, method: $("#meth").value } }), "Beneficiary verified");
        if (r) refreshCase(r);
      }));
    };
    q.oninput = () => { clearTimeout(q._t); q._t = setTimeout(look, 300); };
    look();
  }
  $$("[data-fix]", el).forEach((b) => (b.onclick = async () => { const r = await act(b, () => api(`/api/cases/${v.id}/fix`, { body: { action: b.dataset.fix } }), "Fixed"); if (r) refreshCase(r); }));
  $$("[data-bed]", el).forEach((b) => (b.onclick = async () => { const r = await act(b, () => api(`/api/cases/${v.id}/fix`, { body: { action: "set_bed", bed: b.dataset.bed } }), "Bed category changed"); if (r) refreshCase(r); }));
}

/* --- shared: dictation box (plain textarea for Wispr Flow) --- */
function dictBox(id, { label, placeholder, sample, rows = 7, value = "" }) {
  const saved = S.drafts[id] ?? value;
  return `<div class="field"><div class="row between"><label for="${id}">${esc(label)}</label>
    ${sample ? `<button type="button" class="btn ghost sm" data-sample="${id}">Use sample</button>` : ""}</div>
    <textarea id="${id}" class="dict" rows="${rows}" placeholder="${esc(placeholder)}" spellcheck="true">${esc(saved)}</textarea>
    <small class="muted">Tap the box and speak with Wispr Flow (or type). Hinglish is fine.</small></div>`;
}
function wireDict(root, samples = {}) {
  $$("textarea.dict", root).forEach((t) => t.addEventListener("input", () => (S.drafts[t.id] = t.value)));
  $$("[data-sample]", root).forEach((b) => (b.onclick = () => { const t = $("#" + b.dataset.sample, root); t.value = samples[b.dataset.sample] || ""; S.drafts[t.id] = t.value; t.dispatchEvent(new Event("input")); t.focus(); }));
}
function clearDraft(id) { delete S.drafts[id]; }
function corrNote(list) { return (list || []).length ? `<div class="note info said" style="margin-bottom:10px">${list.map((c) => `<b>Doctor said:</b> “${esc(c.said)}” → used <b>${esc(c.to)}</b> (not ${esc(c.from)})`).join("<br>")}</div>` : ""; }
function aiNote(pr) { return corrNote(pr?.corrections) + _aiNote(pr); }
function _aiNote(pr) { return pr?.warning ? `<div class="note warn" style="margin-bottom:10px"><b>AI unavailable.</b> ${esc(String(pr.warning).replace(/^AI unavailable\s*/i, "").replace(/\.$/, ""))}. Nothing was lost; check the fields below.</div>` : ""; }
function sayChips(items) { return `<div class="say">${items.map((i) => `<span class="${i.done ? "done" : ""}" data-item="${esc(i.key)}" title="Say e.g. “${esc(i.example)}”">${esc(i.label)}</span>`).join("")}</div>`; }
function liveGuide(root, cid, taId, outId) {
  const t = $("#" + taId, root), out = $("#" + outId, root);
  const run = async () => {
    if (!t.value.trim()) { out.innerHTML = `<small class="muted">The checklist ticks off as you speak.</small>`; return; }
    try {
      const g = await api(`/api/cases/${cid}/guide`, { body: { text: t.value } });
      out.innerHTML = `<div class="row between" style="margin-bottom:6px"><b>${g.covered} of ${g.total} covered</b>${g.package ? `<small>for ${esc(g.package)} · ${esc(g.package_name)}</small>` : ""}</div>${sayChips(g.items)}`;
    } catch { out.innerHTML = `<small class="muted">Checklist unavailable right now; you can still save.</small>`; }
  };
  t.addEventListener("input", () => { clearTimeout(t._g); t._g = setTimeout(run, 450); });
  run();
}

/* --- Pre-auth tab --- */
const OPTIONAL = ["ABHA", "Hospital estimate (dictated)", "Personal / family history", "Implant", "Investigations"];
function tabPreauth(el, v) {
  const c = v.case, pr = c.preauth, locked = !["registered", "eligible", "preauth_ready", "preauth_query"].includes(v.stage);
  if (!pr) {
    el.innerHTML = `<div class="card"><h2>Admission note</h2>
      <div class="note info" style="margin-bottom:12px">Waiting for ${esc(c.patient.doctor.split(" (")[0])} to dictate the admission note (usually on rounds). You can also dictate or paste it here.</div>
      ${dictBox("pa_desk", { label: "Admission note", placeholder: "Age, complaints since when, vitals, key reports, diagnosis, plan, bed type and days…", sample: true })}
      <div id="pa_guide" class="note" style="margin-bottom:12px"></div>
      <button class="btn pri" id="pa_go">Create pre-auth draft</button></div>`;
    wireDict(el, { pa_desk: S.cfg.samples.rounds.split("Next,")[0].replace(/^Bed \d+,\s*[^.]+\.\s*/, "") });
    liveGuide(el, v.id, "pa_desk", "pa_guide");
    $("#pa_go", el).onclick = async (e) => {
      const r = await act(e.target, () => api(`/api/cases/${v.id}/preauth`, { body: { text: $("#pa_desk").value } }), "Pre-auth draft created");
      if (r) { clearDraft("pa_desk"); refreshCase(r); }
    };
    return;
  }
  const pk = v.package || {}, sugg = pr.suggestions || [];
  const editable = [["diagnosis", "Diagnosis"], ["history", "Complaints & history"], ["procedure", "Treatment plan"], ["justification", "Why admission is needed"], ["los_days", "Expected stay (days)"]];
  const fval = (k) => { const x = pr.fields[k]?.value; return x == null ? "" : typeof x === "object" ? JSON.stringify(x) : x; };
  const flags = pr.flags || [];
  el.innerHTML = `${aiNote(pr)}<div class="grid" style="grid-template-columns:minmax(0,1.5fr) minmax(0,1fr)">
  <div>
    <div class="card"><div class="row between"><h2>Pre-auth form <small>(TMS 2.0 layout)</small></h2><a class="btn sm" href="/api/cases/${v.id}/packet/preauth.pdf">Download PDF</a></div>
      ${signoffLine(v, "preauth")}
      ${v.tms_form.map((s) => `<h3 style="margin-top:12px">${esc(s.title)}</h3><div class="kv">${s.rows.map(([k, x]) => `<div>${esc(k)}</div><div>${x ? esc(x) : OPTIONAL.includes(k) ? `<span class="muted">—</span>` : `<span class="chip warn">Missing</span>`}</div>`).join("")}</div>`).join("")}
    </div>
    <div class="card"><h2>Correct a field</h2><small class="muted">Edits are saved and logged in the audit trail.</small>
      <div class="kv" style="margin-top:8px">${editable.map(([k, l]) => `<div>${l}</div><div><input data-edit="${k}" value="${esc(fval(k))}" ${locked ? "disabled" : ""}></div>`).join("")}</div></div>
    <div class="card"><h2>Doctor's words</h2><pre class="draft">${esc(pr.text)}</pre>
      ${!locked ? `<div style="margin-top:12px">${dictBox("pa_add", { label: "Add something the doctor missed", placeholder: "e.g. ABG pH 7.12, bicarbonate 9", rows: 3 })}
      <button class="btn sm" id="pa_add_go">Add to the draft</button></div>` : ""}</div>
  </div>
  <div>
    <div class="card"><h2>Package</h2>
      ${v.payer !== "PM-JAY" ? `<div class="note info" style="margin-bottom:8px">Private insurer (${esc(v.payer)}): HBP package shown for reference. Insurer approved ${inr(c.approved_amount)} (letter of authorisation).</div>` : ""}
      ${pk.code ? `<div class="note ${pk.confirmed ? "ok" : "warn"}"><b>${esc(pk.code)}</b> · ${esc(S.cfg.packages.find((p) => p.code === pk.code)?.name || "")}<br>${inr(pk.amount)} · <small>${esc(pk.basis)}</small>${pk.confirmed ? "" : "<br><small>Suggested from the dictation: confirm it.</small>"}
        ${(pk.lines || []).length ? `<table class="resp" style="margin-top:6px"><thead><tr><th>Procedure</th><th>Rate</th><th>Paid at</th><th>Payable</th></tr></thead><tbody>${pk.lines.map((x) => `<tr><td>${esc(x.code)} · ${esc(x.name)}</td><td>${inr(x.rate)}</td><td>${x.share}%</td><td><b>${inr(x.payable)}</b></td></tr>`).join("")}</tbody></table><small class="muted">${esc(pk.rule || "")}</small>` : ""}</div>` : ""}
      <h3 style="margin-top:12px">Top matches from the dictation</h3>
      <div class="stack">${sugg.map((s) => `<div class="sugg ${s.code === pk.code ? "on" : ""}" data-code="${s.code}"><div class="row between"><b>${esc(s.code)} · ${esc(s.name)}</b><span class="chip">${Math.round(s.confidence * 100)}%</span></div>
        <small>${esc(s.why.join(" · "))}</small><br><small>${s.per_day ? "Per-day rate by bed type" : inr(s.amount) + " fixed"}</small></div>`).join("") || `<small class="muted">No confident match. Pick from the list below.</small>`}</div>
      <div class="grid g3" style="margin-top:12px;grid-template-columns:1.4fr 1fr .7fr">
        <div><label for="pk_code">Package</label><select id="pk_code" ${locked ? "disabled" : ""}>${S.cfg.packages.map((p) => `<option value="${p.code}" ${p.code === pk.code ? "selected" : ""}>${p.code} · ${esc(p.name)}</option>`).join("")}</select></div>
        <div><label for="pk_bed">Bed</label><select id="pk_bed" ${locked ? "disabled" : ""}>${Object.entries(S.cfg.bed_labels).map(([k, l]) => `<option value="${k}" ${k === pk.bed ? "selected" : ""}>${esc(l)} (${inr(S.cfg.bed_rates[k])}/day)</option>`).join("")}</select></div>
        <div><label for="pk_days">Days</label><input id="pk_days" type="number" min="1" max="30" value="${esc(pk.days || "")}" ${locked ? "disabled" : ""}></div>
      </div>
      <div style="margin-top:10px"><label>More procedures in the same OT session <small class="muted">(multiple surgical packages)</small></label>
        <div class="row" style="flex-wrap:wrap;gap:6px">${S.cfg.packages.filter((p) => p.type === "S").map((p) => `<label class="chip" style="cursor:pointer"><input type="checkbox" class="pk_extra" value="${p.code}" ${(pk.lines || []).slice(1).some((x) => x.code === p.code) || ((pk.lines || [])[0]?.code === p.code && pk.code !== p.code) ? "checked" : ""} ${locked ? "disabled" : ""}> ${esc(p.code)} ${esc(p.name)}</label>`).join("")}</div>
        <small class="muted">${v.payer === "PM-JAY" ? "PM-JAY pays the costliest at 100%, the 2nd at 50%, the rest at 25%. Medical + surgical together is not allowed." : "Private insurer: each procedure at its rate, settled against the itemised bill."}</small></div>
      ${!locked ? `<button class="btn pri" id="pk_go" style="margin-top:10px">Confirm package</button>` : `<small class="muted">Locked after approval. Use an enhancement to change it.</small>`}
    </div>
    <div class="card"><h2>Checks on the notes</h2>
      ${flags.length ? `<ul class="list">${flags.map((f) => `<li><span class="chip ${f.type === "suggestion" ? "info" : "bad"}">${f.type === "suggestion" ? "Spelling" : "Fix"}</span> ${esc(f.message)}
        ${f.type === "suggestion" && !locked ? ` <button class="btn sm" data-apply="${esc(f.original)}" data-sugg="${esc(f.suggestion)}">Use ${esc(f.suggestion)}</button>` : ""}</li>`).join("")}</ul>` : `<small class="muted">No impossible values or contradictions found.</small>`}
      <h3 style="margin-top:12px">What the payer needs said</h3>${sayChips(pr.say || [])}
    </div>
    <div class="card"><h2>Send</h2>
      ${["registered", "eligible"].includes(v.stage) ? (v.preauth_blockers.length ? `<ul class="list">${v.preauth_blockers.map((b) => `<li>• ${esc(b)}</li>`).join("")}</ul>` : `<div class="note ok">Everything needed is in place.</div>`)
        + `<button class="btn pri" id="ready" style="margin-top:10px" ${v.preauth_blockers.length ? "disabled" : ""}>Mark ready to send</button>` : ""}
      ${v.stage === "preauth_ready" ? `<div class="row">${outcomeSelect("pa_out", ["auto", "approve", "query", "reject"])}<button class="btn pri" id="pa_send">Send to TMS</button></div><small class="sim">SIMULATED · no real TMS call; pick the payer outcome to rehearse it</small>` : ""}
      ${locked || v.stage === "preauth_query" ? `<small class="muted">${esc(v.stage_label)}. ${(c.tms || []).filter((t) => t.workflow === "12").map((t) => `${t.outcome} (${t.ref})`).join(" → ")}</small>` : ""}
    </div>
  </div></div>`;
  wireDict(el);
  $$("[data-edit]", el).forEach((i) => (i.onchange = async () => { const r = await act(null, () => api(`/api/cases/${v.id}/preauth/edit`, { body: { field: i.dataset.edit, value: i.value } }), "Saved"); if (r) S.v = r; }));
  $$(".sugg", el).forEach((s) => (s.onclick = () => { if (locked) return; $("#pk_code").value = s.dataset.code; $$(".sugg", el).forEach((x) => x.classList.toggle("on", x === s)); }));
  $("#pk_go", el) && ($("#pk_go", el).onclick = async (e) => {
    const r = await act(e.target, () => api(`/api/cases/${v.id}/package`, { body: { code: $("#pk_code").value, bed: $("#pk_bed").value, days: +$("#pk_days").value || null, extra: $$(".pk_extra:checked", el).map((x) => x.value).filter((x) => x !== $("#pk_code").value) } }), "Package confirmed");
    if (r) refreshCase(r);
  });
  $$("[data-apply]", el).forEach((b) => (b.onclick = async () => { const r = await act(b, () => api(`/api/cases/${v.id}/preauth/apply`, { body: { original: b.dataset.apply, suggestion: b.dataset.sugg } }), "Updated"); if (r) refreshCase(r); }));
  $("#pa_add_go", el) && ($("#pa_add_go", el).onclick = async (e) => {
    const txt = $("#pa_add").value; if (!txt.trim()) return toast("Type or dictate what to add first.", true);
    const r = await act(e.target, () => api(`/api/cases/${v.id}/preauth`, { body: { text: txt, item: "addendum" } }), "Added to the draft");
    if (r) { clearDraft("pa_add"); refreshCase(r); }
  });
  $("#ready", el) && ($("#ready", el).onclick = async (e) => { const r = await act(e.target, () => api(`/api/cases/${v.id}/ready`, { body: {} }), "Marked ready"); if (r) refreshCase(r); });
  $("#pa_send", el) && ($("#pa_send", el).onclick = (e) => send(e.target, "preauth", "pa_out"));
}

/* --- Documents tab --- */
function docRows(v, stage) {
  const ck = v.checklists[stage];
  return ck.items.map((d) => {
    const [tone, txt] = docStatus[d.status];
    const up = v.case.documents[d.id];
    return `<div class="doc"><span class="chip ${tone}">${txt}</span><div class="grow"><b style="font-weight:600">${esc(d.label)}</b><small>${esc(d.how)}${d.source ? ` · <span class="muted">${esc(d.source)}</span>` : ""}</small></div>
      ${d.kind === "auto" ? "" : `${up ? `<a class="btn sm" target="_blank" href="/api/cases/${v.id}/documents/${d.id}/file">View</a><button class="btn sm danger" data-del="${d.id}">Remove</button>` : ""}
      <label class="btn sm ${up ? "" : "pri"}" style="margin:0">${up ? "Replace" : d.kind === "photo" ? "Add photo" : "Upload"}<input type="file" data-up="${d.id}" accept="image/*,application/pdf" ${d.kind === "photo" ? 'capture="environment"' : ""} hidden></label>`}</div>`;
  }).join("") || empty("No documents for this step", "Choose a package first.");
}
function wireDocs(el, v, after = refreshCase) {
  $$("[data-up]", el).forEach((inp) => (inp.onchange = async () => {
    const f = inp.files[0]; if (!f) return;
    if (f.size > 2 * 1024 * 1024) return toast(`${f.name} is ${(f.size / 1048576).toFixed(1)} MB. Each document must be 2 MB or less (NHCX limit).`, true);
    const data = await new Promise((res) => { const r = new FileReader(); r.onload = () => res(r.result); r.readAsDataURL(f); });
    const lab = inp.closest("label");
    const r = await act(lab, () => api(`/api/cases/${v.id}/documents/${inp.dataset.up}`, { body: { name: f.name, data, type: f.type || "application/octet-stream" } }), "Uploaded");
    if (r) after(r);
  }));
  $$("[data-del]", el).forEach((b) => (b.onclick = async () => { const r = await act(b, () => api(`/api/cases/${v.id}/documents/${b.dataset.del}`, { method: "DELETE" }), "Removed"); if (r) after(r); }));
}
function tabDocuments(el, v) {
  const sec = (stage, title, sub) => { const ck = v.checklists[stage]; return `<div class="card"><div class="row between"><h2>${title}</h2><span class="chip ${ck.done === ck.total ? "ok" : "warn"}">${ck.done}/${ck.total}</span></div><small class="muted">${sub}</small>${docRows(v, stage)}</div>`; };
  el.innerHTML = `<div class="note info" style="margin-bottom:12px">Lists come from the package's HBP 2022 document rules plus the scheme rules (bed photo, ICU photo, enhancement photo, discharge photo, feedback form). Max 2 MB per file. “Said, not uploaded” means the doctor mentioned the report but the file is not here yet.</div>
    ${sec("preauth", "For pre-auth", v.package ? `${v.package.code} · ${S.cfg.bed_labels[v.package.bed] || "fixed rate"}` : "Choose a package to see its list")}
    ${sec("enhancement", "For an enhancement", "A fresh patient photo is needed for each enhancement")}
    ${sec("claim", "For discharge and claim", "Discharge photo, feedback form (Mangalkamna patra), consent and the package's claim documents")}`;
  wireDocs(el, v);
}

/* --- Queries tab --- */
function queryCard(v, q, mode) {
  const open = q.status === "open";
  return `<div class="card"><div class="row between"><h2>${esc(q.id)} · ${q.stage === "preauth" ? "Pre-auth" : "Claim"} query ${q.n} of ${q.max}</h2>
      <span class="chip ${open ? "warn" : "ok"}">${open ? "Open" : "Answered"}</span></div>
    <div class="note">${esc(q.text)}</div>
    <div style="margin-top:8px"><small class="muted">Matched to the standard query list:</small> ${q.matched.map((m) => `<span class="chip info" title="${esc(m.resolve)}">${esc(m.id)} · ${esc(m.label)}</span>`).join(" ") || `<span class="chip">No standard match</span>`}</div>
    ${q.matched.length ? `<ul class="list" style="margin-top:6px">${q.matched.map((m) => `<li><small><b>${esc(m.id)}</b> usual fix: ${esc(m.resolve)}</small></li>`).join("")}</ul>` : ""}
    ${q.n >= q.max && open ? `<div class="note bad" style="margin-top:8px"><b>Last query allowed.</b> If this reply is not enough the case is rejected; answer every point.</div>` : ""}
    ${open ? `<div style="margin-top:12px">${dictBox(`qr_${q.id}`, { label: "Doctor's answer", placeholder: "Answer each point, name the reports you are attaching…", sample: q.id === "PQ1" && v.id === "c5", rows: 5 })}
      <button class="btn ${q.reply ? "" : "pri"}" data-qdraft="${q.id}">${q.reply ? "Redraft reply" : "Draft reply"}</button></div>` : ""}
    ${q.reply ? `<h3 style="margin-top:14px">Reply draft</h3><pre class="draft">${esc(q.reply)}</pre>
      ${q.unanswered?.length ? `<div class="note warn" style="margin-top:8px"><b>Not yet covered:</b><br>${q.unanswered.map(esc).join("<br>")}</div>` : `<div class="note ok" style="margin-top:8px">Every point in the query is covered.</div>`}
      ${open && mode === "desk" ? `<div class="row" style="margin-top:10px">${outcomeSelect("q_out", ["auto", "approve", "query", "reject"].concat(q.stage === "claim" ? ["deduct"] : []))}<button class="btn pri" id="q_send">Send reply to TMS</button></div><small class="sim">SIMULATED payer response</small>` : ""}` : ""}
  </div>`;
}
function wireQueries(el, v, mode) {
  wireDict(el, { qr_PQ1: S.cfg.samples.query });
  $$("[data-qdraft]", el).forEach((b) => (b.onclick = async () => {
    const txt = $(`#qr_${b.dataset.qdraft}`).value;
    const r = await act(b, () => api(`/api/cases/${v.id}/query/reply`, { body: { text: txt } }), "Reply drafted");
    if (r) { clearDraft(`qr_${b.dataset.qdraft}`); refreshCase(r); }
  }));
  $("#q_send", el) && ($("#q_send", el).onclick = (e) => send(e.target, "query_reply", "q_out"));
}
function tabQueries(el, v) {
  const qs = v.case.queries || [];
  el.innerHTML = (qs.length ? [...qs].reverse().map((q) => queryCard(v, q, "desk")).join("") : `<div class="card">${empty("No queries on this case", "When the payer raises one, it appears here with the 2-hour reply timer.")}</div>`)
    + `<div class="card"><h2>Standard query list</h2><small class="muted">Payer queries are matched to these so the reply covers the usual fix.</small><ul class="list">${S.cfg.standard_queries.map((q) => `<li><b>${q.id}</b> ${esc(q.label)}<br><small class="muted">${esc(q.resolve)}</small></li>`).join("")}</ul></div>`;
  wireQueries(el, v, "desk");
}

/* --- Treatment & enhancement tab --- */
function enhCard(v, e, mode) {
  return `<div class="note ${e.status === "approved" ? "ok" : e.status === "rejected" ? "bad" : "info"}" style="margin-top:10px"><div class="row between"><b>${esc(e.id)} · ${esc(e.status)}</b><b>${e.amount_delta ? "+" + inr(e.amount_delta) : ""}</b></div>
    <small>${esc(e.basis || "No change detected")} · ${esc(e.reason_label)}</small>
    <pre class="draft" style="margin-top:8px">${esc(e.justification)}</pre>
    ${e.problems?.length ? `<div style="margin-top:6px">${e.problems.map((p) => `<div>⚠ ${esc(p)}</div>`).join("")}</div>` : ""}</div>`;
}
function enhForm(v, mode) {
  const e = v.open_enhancement, can = v.stage === "in_treatment";
  if (!can) return `<div class="note ${["discharged", "claim_submitted", "claim_query", "claim_approved", "deducted", "claim_rejected", "paid"].includes(v.stage) ? "bad" : ""}">${["discharged", "claim_submitted", "claim_query", "claim_approved", "deducted", "claim_rejected", "paid"].includes(v.stage) ? "Discharge is already updated: TMS does not allow an enhancement after discharge." : "Enhancement opens once pre-auth is approved."}</div>`;
  if (e && e.status === "submitted") return enhCard(v, e) + `<small class="muted">Waiting for the payer. One enhancement at a time.</small>`;
  const photo = v.checklists.enhancement.items[0];
  return `${dictBox("enh", { label: "Why does the patient need more?", placeholder: "Today's findings, how many more days, bed change (HDU/ICU) or added procedure…", sample: v.id === "c2", rows: 4 })}
    ${mode === "desk" ? `<details style="margin-bottom:10px"><summary class="muted">Set the change by hand</summary><div class="grid g3" style="margin-top:8px">
      <div><label for="enh_days">Extra days</label><input id="enh_days" type="number" min="0" max="10"></div>
      <div><label for="enh_bed">Move to bed</label><select id="enh_bed"><option value="">No change</option>${Object.entries(S.cfg.bed_labels).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select></div>
      <div><label for="enh_add">Add procedure</label><select id="enh_add"><option value="">None</option>${S.cfg.packages.map((p) => `<option value="${p.code}">${p.code} · ${esc(p.name)}</option>`).join("")}</select></div></div></details>` : ""}
    <button class="btn ${e ? "" : "pri"}" id="enh_go">${e ? "Redraft enhancement" : "Draft enhancement"}</button>
    ${e ? enhCard(v, e) : ""}
    ${e && e.status === "draft" ? `<div class="doc" style="margin-top:8px"><span class="chip ${photo.status === "uploaded" ? "ok" : "bad"}">${photo.status === "uploaded" ? "Photo added" : "Photo needed"}</span><div class="grow"><b style="font-weight:600">Current patient photo</b><small>Mandatory for every enhancement</small></div>
      <label class="btn sm ${photo.status === "uploaded" ? "" : "pri"}" style="margin:0">${photo.status === "uploaded" ? "Replace" : "Add photo"}<input type="file" data-up="enh_photo" accept="image/*" capture="environment" hidden></label></div>
      ${mode === "desk" ? `<div class="row" style="margin-top:10px">${outcomeSelect("enh_out", ["auto", "approve", "reject"])}<button class="btn pri" id="enh_send">Send enhancement to TMS</button></div><small class="sim">SIMULATED payer response</small>` : `<small class="muted">The desk sends it once the photo is in.</small>`}` : ""}`;
}
function wireEnh(el, v, mode) {
  wireDict(el, { enh: S.cfg.samples.enhancement });
  wireDocs(el, v);
  $("#enh_go", el) && ($("#enh_go", el).onclick = async (ev) => {
    const body = { text: $("#enh").value };
    if (mode === "desk") { if ($("#enh_days").value) body.extra_days = +$("#enh_days").value; if ($("#enh_bed").value) body.bed_to = $("#enh_bed").value; if ($("#enh_add").value) body.add_code = $("#enh_add").value; }
    const r = await act(ev.target, () => api(`/api/cases/${v.id}/enhancement`, { body }), "Enhancement drafted");
    if (r) { clearDraft("enh"); refreshCase(r); }
  });
  $("#enh_send", el) && ($("#enh_send", el).onclick = (e) => send(e.target, "enhancement", "enh_out"));
}
function notesList(c) {
  const n = c.notes || [];
  return n.length ? `<ul class="list">${[...n].reverse().map((x) => `<li><small class="muted">${esc(fmtIst(x.at))}</small>${x.intents?.length ? ` ${x.intents.map((i) => `<span class="chip info">${esc(i)}</span>`).join(" ")}` : ""}<br>${esc(x.text)}</li>`).join("")}</ul>` : `<small class="muted">No daily notes yet.</small>`;
}
function fmtIst(iso) { try { return new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }) + " IST"; } catch { return iso; } }
function tabTreatment(el, v) {
  const c = v.case, pk = v.package || {};
  const approvedDays = pk.days;
  el.innerHTML = `<div class="grid g2"><div class="card"><h2>Enhancement</h2>
    <small class="muted">Approved: ${pk.code ? `${esc(pk.code)} · ${esc(S.cfg.bed_labels[pk.bed] || "fixed rate")} · ${approvedDays || "-"} days · ${inr(pk.amount)}` : "—"}. Max ${S.cfg.scheme.enhancement_max_days} extra days per request (demo setting).</small>
    <div style="margin-top:10px">${enhForm(v, "desk")}</div>${v.open_enhancement?.status === "draft" ? signoffLine(v, "enhancement") : ""}
    ${(c.enhancements || []).filter((e) => e !== v.open_enhancement).map((e) => enhCard(v, e)).join("")}</div>
    <div class="card"><h2>Daily notes</h2>${notesList(c)}</div></div>${nursingCard(v, "desk")}`;
  wireEnh(el, v, "desk");
}

/* --- Discharge & claim tab --- */
function dischargeView(v) {
  const d = v.case.discharge;
  if (!d) return "";
  return `<div class="row between"><h3>Discharge summary <small>(NHA format)</small></h3><a class="btn sm" href="/api/cases/${v.id}/packet/discharge.pdf">PDF</a></div>
    <div class="kv">${Object.entries(d.summary).map(([k, x]) => `<div>${esc(k)}</div><div>${x ? esc(x) : `<span class="chip warn">Missing</span>`}</div>`).join("")}</div>
    ${d.missing.length ? `<div class="note warn" style="margin-top:8px"><b>Still to say:</b> ${d.missing.map(esc).join(", ")}</div>` : ""}
    ${d.drg?.length ? `<small class="muted">Drugs / implants for the DRG form: ${d.drg.map(esc).join(", ")}</small>` : ""}
    ${S.role === "desk" ? signoffLine(v, "discharge") : ""}`;
}
function dischargeForm(v, mode) {
  const d = v.case.discharge || {};
  const evt = d.event_date ? new Date(d.event_date).toLocaleString("sv-SE", { timeZone: "Asia/Kolkata" }).replace(" ", "T").slice(0, 16) : "";
  const opt = (val, label, cur) => `<option value="${val}" ${cur === val ? "selected" : ""}>${label}</option>`;
  return `${dictBox("dis", { label: "Hospital course and discharge plan", placeholder: "What was done, condition at discharge, discharge medicines, follow-up…", sample: v.id === "c6", rows: 5, value: d.text || "" })}
    <div class="grid g3"><div class="field"><label for="dis_type">Discharge type</label><select id="dis_type">${S.cfg.discharge_types.map((t) => opt(t.id, esc(t.label), d.type || "normal")).join("")}</select></div>
    <div class="field"><label for="dis_surg">Surgery date (surgical packages)</label><input id="dis_surg" type="date" value="${esc((v.case.surgery_at || "").slice(0, 10))}"></div></div>
    <div class="grid g3" id="dis_more" hidden><div class="field"><label for="dis_stage">Stage of treatment</label><select id="dis_stage">${opt("", "Say it in the notes, or pick", d.stage || "")}${opt("before", "Before surgery", d.stage)}${opt("during", "During surgery", d.stage)}${opt("after", "After surgery", d.stage)}${opt("medical", "Medical management", d.stage)}</select></div>
    <div class="field"><label for="dis_evt">Date and time of the event</label><input id="dis_evt" type="datetime-local" value="${esc(evt)}"></div><div class="field" id="dis_destw" hidden><label for="dis_dest">Referred to (hospital)</label><input id="dis_dest" value="${esc(d.destination || "")}"></div></div>
    <small class="muted" id="dis_hint"></small>
    <button class="btn ${v.case.discharge ? "" : "pri"}" id="dis_go">${v.case.discharge ? "Redraft summary" : "Draft discharge summary"}</button>`;
}
const DIS_HINT = { lama: "LAMA: stage of treatment and LAMA date; the pack needs the in-treatment photo, no Mangalkamna.", dama: "DAMA: stage, date, photo, Mangalkamna and feedback.", death: "Death: stage, date and time, clinical death summary (your dictation), death certificate and mortality audit report.", referred: "Referral: destination hospital and a referral letter." };
function wireDischarge(el, v) {
  wireDict(el, { dis: S.cfg.samples.discharge });
  const ty = $("#dis_type", el);
  if (ty) { const sync = () => { $("#dis_more", el).hidden = !["lama", "dama", "death", "referred"].includes(ty.value); $("#dis_destw", el).hidden = ty.value !== "referred"; $("#dis_hint", el).textContent = DIS_HINT[ty.value] || ""; $("#dis_stage", el).closest(".field").hidden = ty.value === "referred"; $("#dis_evt", el).closest(".field").hidden = ty.value === "referred"; }; ty.onchange = sync; sync(); }
  $("#dis_go", el) && ($("#dis_go", el).onclick = async (e) => {
    const s = $("#dis_surg").value, ev = $("#dis_evt").value;
    const r = await act(e.target, () => api(`/api/cases/${v.id}/discharge`, { body: { text: $("#dis").value, type: $("#dis_type").value, surgery_date: s ? new Date(s + "T10:00:00+05:30").toISOString() : null, stage: $("#dis_stage").value || null, event_date: ev ? new Date(ev + ":00+05:30").toISOString() : null, destination: $("#dis_dest").value || null } }), "Discharge summary drafted");
    if (r) { clearDraft("dis"); refreshCase(r); }
  });
}
function tabDischarge(el, v) {
  const c = v.case, cl = c.claim || {}, st = v.stage;
  const disItems = v.checklists.claim.items.filter((d) => (v.discharge_pack || []).includes(d.id));
  const tl = v.timers.find((t) => t.key.startsWith("claim"));
  el.innerHTML = `<div class="grid g2">
  <div class="card"><h2>1 · Discharge</h2>
    ${st === "in_treatment" ? dischargeForm(v, "desk") : ""}
    <div style="margin-top:12px">${dischargeView(v) || (st === "in_treatment" ? "" : `<small class="muted">${esc(v.stage_label)}</small>`)}</div>
    ${st === "in_treatment" ? `<h3 style="margin-top:14px">Discharge pack</h3><small class="muted">Photo at discharge, feedback form (Mangalkamna patra) signed by the patient, and consent.</small>
      ${disItems.map((d) => { const [tone, t] = docStatus[d.status]; return `<div class="doc"><span class="chip ${tone}">${t}</span><div class="grow"><b style="font-weight:600">${esc(d.label)}</b></div><label class="btn sm ${d.status === "uploaded" ? "" : "pri"}" style="margin:0">${d.status === "uploaded" ? "Replace" : "Upload"}<input type="file" data-up="${d.id}" accept="image/*,application/pdf" hidden></label></div>`; }).join("")}
      <button class="btn pri" id="dis_send" style="margin-top:10px" ${c.discharge ? "" : "disabled"}>Update discharge in TMS</button> <small class="sim">SIMULATED</small>` : ""}
  </div>
  ${c.payer !== "PM-JAY" ? `<div class="card"><h2>2 · Final bill & discharge authorisation</h2><div class="note info">Cashless (${esc(c.payer)}): enter the final bill breakup, see deductions and the patient's share, send it and track the insurer's 3-hour discharge authorisation on the <a href="#/case/${v.id}/cashless"><b>Cashless · TPA</b></a> tab.</div>
    ${cl.approved != null ? `<div class="note ok" style="margin-top:10px">Insurer authorised ${inr(cl.approved)} · patient pays ${inr(cl.patient_payable)}</div>` : ""}</div>` : `<div class="card"><h2>2 · Claim</h2>
    ${["discharged", "claim_query"].includes(st) || cl.bill_no ? `
      ${tl ? `<div style="margin-bottom:8px">${timerChip(tl)}</div>` : ""}
      <div class="grid g3"><div class="field"><label for="b_no">Final bill number</label><input id="b_no" value="${esc(cl.bill_no || "")}"></div>
      <div class="field"><label for="b_date">Bill date</label><input id="b_date" type="date" value="${esc(cl.bill_date || "")}"></div>
      <div class="field"><label for="b_amt">Bill amount (₹)</label><input id="b_amt" type="number" value="${esc(cl.bill_amount || "")}"></div></div>
      ${v.timers.some((t) => t.key === "claim_hard") ? `<div class="field"><label for="b_late">Why the claim is late (needed after day 15)</label><textarea id="b_late" class="dict short" data-voice="late" rows="2">${esc(cl.late_justification || "")}</textarea></div>` : ""}
      ${st === "discharged" ? `<button class="btn" id="cl_save">Save bill details</button>` : ""}
      ${st === "discharged" ? `<h3 style="margin-top:14px">Before you submit</h3>${v.claim_blockers.length ? `<ul class="list">${v.claim_blockers.map((b) => `<li>• ${esc(b)}</li>`).join("")}</ul>` : `<div class="note ok">Claim is complete.</div>`}
        <div class="row" style="margin-top:10px">${outcomeSelect("cl_out")}<button class="btn pri" id="cl_send" ${v.claim_blockers.length ? "disabled" : ""}>Submit claim to TMS</button></div><small class="sim">SIMULATED payer response</small>` : ""}`
      : `<small class="muted">Opens after discharge is updated.</small>`}
    ${cl.approved != null ? `<div class="note ${cl.approved < (cl.claimed || 0) ? "warn" : "ok"}" style="margin-top:12px">Claimed ${inr(cl.claimed)} · approved ${inr(cl.approved)}${cl.reason ? `<br><small>${esc(cl.reason)}</small>` : ""}</div>` : ""}
    ${st === "claim_approved" || st === "deducted" ? `<button class="btn" id="pay" style="margin-top:10px">Mark payment received</button> <small class="sim">SIMULATED</small>` : ""}
    <h3 style="margin-top:14px">Claim documents</h3>${docRows(v, "claim")}
  </div>`}</div>`;
  wireDischarge(el, v); wireDocs(el, v);
  $("#dis_send", el) && ($("#dis_send", el).onclick = (e) => send(e.target, "discharge"));
  const saveBill = () => api(`/api/cases/${v.id}/claim`, { body: { bill_no: $("#b_no").value, bill_date: $("#b_date").value, bill_amount: +$("#b_amt").value || null, late_justification: $("#b_late")?.value || "" } });
  $("#cl_save", el) && ($("#cl_save", el).onclick = async (e) => { const b = e.currentTarget; if (!(await guardVoice(b))) return; const r = await act(b, saveBill, "Bill details saved"); if (r) refreshCase(r); });
  $("#cl_send", el) && ($("#cl_send", el).onclick = async (e) => { if (!(await guardVoice(e.currentTarget))) return; e.target.classList.add("busy"); try { await saveBill(); } catch {} e.target.classList.remove("busy"); send(e.target, "claim", "cl_out"); });
  $("#pay", el) && ($("#pay", el).onclick = (e) => send(e.target, "payment"));
}

/* --- Private insurer / TPA cashless tab --- */
async function tabCashless(el, v) {
  el.innerHTML = loading();
  const t = await api(`/api/cases/${v.id}/tpa`), c = v.case, st = v.stage, se = t.settlement, T = t.terms;
  const est = Object.entries(t.estimate).filter(([k]) => !k.startsWith("_"));
  const label = Object.fromEntries(t.heads.map((h) => [h.key, h.label]));
  const qs = (c.queries || []);
  const billEditable = ["in_treatment", "discharged"].includes(st);
  const timers = v.timers.filter((x) => ["payer_preauth", "discharge_auth"].includes(x.key));
  el.innerHTML = `<div class="grid g2">
  <div>
    <div class="card"><div class="row between"><h2>Cashless request <small>(IRDAI format)</small></h2><a class="btn sm" href="/api/cases/${v.id}/cashless.pdf" target="_blank">Download request PDF</a></div>
      <div class="kv"><div>Insurer / TPA</div><div>${esc(T.insurer)} · ${esc(T.tpa_name)}</div><div>Policy</div><div class="mono">${esc(T.policy_no)}</div>
      <div>Sum insured</div><div>${inr(T.sum_insured)} (balance ${inr(T.balance_si)})</div><div>Room-rent limit</div><div>${inr(T.room_limit)}/day · room taken: ${esc(T.room_type)} ${inr(T.room_rate)}/day ${T.room_rate > T.room_limit ? `<span class="chip warn">above limit</span>` : ""}</div>
      <div>Co-pay</div><div>${T.copay_pct}%</div></div>
      ${["claim_submitted", "claim_approved", "paid"].includes(st) ? "" : `<div class="row" style="margin-top:8px;gap:12px;align-items:center"><label style="margin:0"><input type="checkbox" id="tm_dc" ${T.day_care ? "checked" : ""}> Day-care procedure (no 24 h stay needed)</label><label style="margin:0">Planned stay (hours) <input type="number" id="tm_sh" min="0" style="width:80px" value="${T.stay_hours ?? ""}"></label><button class="btn sm" id="tm_dcsave">Save</button></div>
      <small class="muted">Insurers pay cashless only for 24 h of hospitalisation, except listed day-care procedures. Under 24 h without the day-care box ticked raises a check on the Overview tab.</small>`}
      ${["claim_submitted", "claim_approved", "paid"].includes(st) ? "" : `<details style="margin-top:8px"><summary><small>Edit policy terms (from the policy schedule / TPA card)</small></summary>
        <div class="grid g3" style="margin-top:6px">${[["tpa_name", "TPA name", "text"], ["policy_no", "Policy no.", "text"], ["sum_insured", "Sum insured ₹", "number"], ["balance_si", "Balance sum insured ₹", "number"], ["room_limit", "Room-rent limit ₹/day", "number"], ["room_type", "Room taken", "text"], ["room_rate", "Room rate ₹/day", "number"], ["copay_pct", "Co-pay %", "number"], ["email", "TPA email", "text"]].map(([k, l, ty]) => `<div class="field"><label>${l}</label><input data-term="${k}" type="${ty}" value="${esc(T[k] ?? "")}"></div>`).join("")}</div>
        <button class="btn sm pri" id="tm_save">Save policy terms</button></details>`}
      <h3 style="margin-top:12px">Estimate sent with the request</h3><div class="kv">${est.map(([k, x]) => `<div>${esc(label[k] || k)}</div><div>${inr(x)}</div>`).join("")}<div><b>Total (${t.estimate._days} days)</b></div><div><b>${inr(t.estimate._total)}</b></div></div>
      ${signoffLine(v, "preauth")}
      <div class="row" style="margin-top:10px;gap:6px">${timers.map((x) => timerChip(x, true)).join("")}</div>
      <small class="muted">Insurer decides a cashless request within 1 hour and the final discharge authorisation within 3 hours (IRDAI, May 2024).</small></div>
    <div class="card"><h2>Approved vs final bill</h2>
      <table><thead><tr><th>When</th><th>Step</th><th class="r">Amount</th></tr></thead><tbody>
      ${t.approvals.map((a) => `<tr><td>${esc(a.at_ist)}</td><td>${esc(a.kind)} <small class="mono muted">${esc(a.ref)}</small></td><td class="r">${inr(a.amount)}</td></tr>`).join("") || `<tr><td colspan="3" class="muted">No approval yet</td></tr>`}
      <tr><td></td><td><b>Approved so far</b></td><td class="r"><b>${inr(t.approved)}</b></td></tr>
      ${se ? `<tr><td></td><td>Final bill</td><td class="r">${inr(se.total)}</td></tr><tr><td></td><td>Insurer share after deductions</td><td class="r">${inr(se.insurer)}</td></tr>
      ${se.extra_needed ? `<tr><td></td><td><b>Balance to ask in the discharge authorisation</b></td><td class="r"><b>${inr(se.extra_needed)}</b></td></tr>` : ""}` : ""}</tbody></table></div>
    <div class="card"><h2>TPA queries · email replies</h2>
      ${qs.length ? qs.map((q) => `<div class="doc" style="align-items:flex-start"><span class="chip ${q.status === "open" ? "warn" : "ok"}">${q.status === "open" ? "Open" : "Answered"}</span><div class="grow"><b style="font-weight:600">${esc(q.id)}</b> <small class="muted">${esc(fmtIst(q.at))}</small><br><small>${esc(q.text)}</small>
        ${q.reply ? "" : `<br><small class="muted">Tip: get the doctor's answer first (Queries tab); the email uses it.</small>`}</div><button class="btn sm" data-email="${esc(q.id)}">Draft email reply</button></div>
        <div id="em_${esc(q.id)}"></div>`).join("") : empty("No TPA queries")}
      <small class="sim">Copy / download only. ClaimVoice never sends email.</small></div>
  </div>
  <div>
    <div class="card"><h2>Final bill breakup</h2>
      <div class="grid g2"><div class="field"><label>Days</label><input id="fb_days" type="number" min="1" value="${esc(t.final_bill.days)}"></div>
      <div class="field"><label>Room rate billed per day (₹)</label><input id="fb_rate" type="number" value="${esc(t.final_bill.room_rate)}"></div></div>
      <div class="kv">${t.heads.map((h) => `<div>${esc(h.label)}${h.proportionate ? ` <span class="muted" title="Linked to room category: proportionate deduction applies">*</span>` : ""}</div><div><input type="number" data-head="${h.key}" value="${esc(t.final_bill.items[h.key] || 0)}" ${billEditable ? "" : "disabled"}></div>`).join("")}</div>
      <h3 style="margin-top:10px">Non-payable items</h3>
      <div id="np">${(t.final_bill.non_payable || []).map((x) => `<div class="row np" style="gap:6px;margin-bottom:6px"><input class="npi" value="${esc(x.item)}" list="npl" ${billEditable ? "" : "disabled"}><input class="npa" type="number" style="width:110px" value="${esc(x.amount)}" ${billEditable ? "" : "disabled"}></div>`).join("")}</div>
      <datalist id="npl">${t.non_payable_common.map((x) => `<option value="${esc(x)}">`).join("")}</datalist>
      ${billEditable ? `<button class="btn sm" id="np_add">+ Add item</button> <button class="btn pri" id="fb_save">${t.bill_saved ? "Update" : "Save"} final bill</button>` : ""}
      <small class="muted" style="display:block;margin-top:6px">* Proportionate deduction applies to room-linked charges when the room costs more than the policy limit; not to medicines, consumables, implants or diagnostics.</small></div>
    <div class="card"><h2>Deductions & patient share</h2>
      ${se ? `<table><tbody>${se.lines.map((x) => `<tr class="${x.kind}"><td>${esc(x.label)}${x.why ? `<br><small class="muted">${esc(x.why)}</small>` : ""}</td><td class="r ${x.kind === "patient" ? "big" : ""}">${x.amount < 0 ? "−" + inr(-x.amount) : inr(x.amount)}</td></tr>`).join("")}</tbody></table>
        <div class="note ${se.patient ? "warn" : "ok"}" style="margin-top:10px"><b>At discharge the patient pays ${inr(se.patient)}</b>; the insurer pays ${inr(se.insurer)} cashless${st === "claim_approved" ? " (authorised)" : ""}.</div>` : `<small class="muted">Save the final bill to see deductions and what the patient pays.</small>`}
      ${st === "discharged" ? `${v.claim_blockers.length ? `<ul class="list" style="margin-top:10px">${v.claim_blockers.map((b) => `<li>• ${esc(b)}</li>`).join("")}</ul>` : ""}<button class="btn pri" id="fb_send" style="margin-top:10px" ${v.claim_blockers.length ? "disabled" : ""}>Send final bill + discharge summary</button> <small class="sim">SIMULATED</small>` : ""}
      ${st === "in_treatment" ? `<small class="muted" style="display:block;margin-top:8px">Send the final bill after the discharge summary is signed and discharge is updated (Discharge tab).</small>` : ""}
      ${st === "claim_submitted" ? `<button class="btn pri" id="fb_auth" style="margin-top:10px">Simulate insurer's discharge authorisation</button> <small class="sim">SIMULATED · due within 3 h</small>` : ""}
      ${st === "claim_approved" ? (c.claim?.patient_collected || !c.claim?.patient_payable
        ? `${c.claim?.patient_collected ? `<div class="note ok" style="margin-top:10px">Patient share ${inr(c.claim.patient_collected.amount)} collected · ${esc(c.claim.patient_collected.mode)} · receipt <span class="mono">${esc(c.claim.patient_collected.receipt)}</span></div>` : ""}
           <button class="btn pri" id="fb_paid" style="margin-top:10px">Simulate insurer settlement to the hospital</button> <small class="sim">SIMULATED</small>`
        : `<h3 style="margin-top:12px">Collect the patient's share at discharge</h3><div class="row" style="gap:6px"><select id="pc_mode"><option>UPI</option><option>Cash</option><option>Card</option></select><input id="pc_rcpt" placeholder="Hospital receipt no."><button class="btn pri" id="pc_go">Record ${inr(c.claim.patient_payable)} collected</button></div><small class="muted">The hospital's own billing counter takes the money; ClaimVoice only records it.</small>`) : ""}
      ${st === "paid" && c.claim?.settlement ? `<div class="note ok" style="margin-top:10px"><b>Settled.</b> Insurer paid ${inr(c.claim.settlement.amount)} · UTR <span class="mono">${esc(c.claim.settlement.utr)}</span> <small class="sim">SIMULATED</small>${c.claim.settlement.patient ? `<br>Patient paid ${inr(c.claim.settlement.patient)} at discharge.` : ""}${c.claim.settlement.deductions ? `<br><small>Deductions: ${esc(c.claim.settlement.deductions)}</small>` : ""}<br><small>Balance sum insured now ${inr(T.balance_si)}.</small></div>` : ""}
      ${st === "preauth_rejected" ? `<div class="note bad" style="margin-top:10px"><b>Cashless denied.</b> ${esc(c.claim?.reason || "")}<br>The patient can still be treated: they pay the hospital and file a reimbursement claim with ${esc(c.payer)} (claim form, original bills, discharge summary, reports) within the policy's deadline. Or ask for a review on the Review tab.</div>` : ""}</div>
  </div></div>`;
  const readBill = () => ({ days: +$("#fb_days").value || 1, room_rate: +$("#fb_rate").value || null,
    items: Object.fromEntries($$("[data-head]", el).map((i) => [i.dataset.head, +i.value || 0])),
    non_payable: $$(".np", el).map((r) => ({ item: $(".npi", r).value, amount: +$(".npa", r).value || 0 })).filter((x) => x.item.trim()) });
  $("#np_add", el) && ($("#np_add", el).onclick = () => $("#np").insertAdjacentHTML("beforeend", `<div class="row np" style="gap:6px;margin-bottom:6px"><input class="npi" list="npl" placeholder="Item"><input class="npa" type="number" style="width:110px" placeholder="₹"></div>`));
  $("#fb_save", el) && ($("#fb_save", el).onclick = async (e) => { const r = await act(e.target, () => api(`/api/cases/${v.id}/tpa/bill`, { body: readBill() }), (x) => `Saved · patient pays ${inr(x.settlement.patient)}`); if (r) refreshCase(r); });
  $("#fb_send", el) && ($("#fb_send", el).onclick = (e) => send(e.target, "claim"));
  $("#fb_auth", el) && ($("#fb_auth", el).onclick = (e) => send(e.target, "discharge_auth"));
  $("#tm_dcsave", el) && ($("#tm_dcsave", el).onclick = async (e) => { const sh = $("#tm_sh").value; const r = await act(e.target, () => api(`/api/cases/${v.id}/tpa/terms`, { body: { day_care: $("#tm_dc").checked, stay_hours: sh === "" ? null : +sh } }), "Saved"); if (r) refreshCase(r); });
  $("#tm_save", el) && ($("#tm_save", el).onclick = async (e) => { const body = Object.fromEntries($$("[data-term]", el).map((i) => [i.dataset.term, i.type === "number" ? (i.value === "" ? null : +i.value) : i.value]));
    const r = await act(e.target, () => api(`/api/cases/${v.id}/tpa/terms`, { body }), "Policy terms saved"); if (r) refreshCase(r); });
  $("#fb_paid", el) && ($("#fb_paid", el).onclick = (e) => send(e.target, "payment"));
  $("#pc_go", el) && ($("#pc_go", el).onclick = async (e) => { const r = await act(e.target, () => api(`/api/cases/${v.id}/tpa/collect`, { body: { mode: $("#pc_mode").value, receipt: $("#pc_rcpt").value } }), "Patient share recorded"); if (r) refreshCase(r); });
  $$("[data-email]", el).forEach((b) => (b.onclick = async () => {
    const qid = b.dataset.email;
    const d = await act(b, () => api(`/api/cases/${v.id}/tpa/email/${qid}`, { method: "POST" }), "Email drafted · copy or download it");
    if (!d) return;
    $(`#em_${qid}`).innerHTML = `<div class="note email" style="margin:6px 0 12px"><div class="kv"><div>To</div><div class="mono">${esc(d.to)}</div><div>Subject</div><div>${esc(d.subject)}</div></div>
      <textarea class="em_body" rows="14" style="margin-top:8px;font-family:inherit">${esc(d.body)}</textarea>
      <div class="row" style="gap:6px;margin-top:6px"><button class="btn sm" data-copy="${esc(qid)}">Copy email</button><a class="btn sm" href="/api/cases/${v.id}/tpa/email/${encodeURIComponent(qid)}.txt">Download .txt</a><small class="sim">Not sent: paste it into your email</small></div></div>`;
    $(`[data-copy="${qid}"]`).onclick = async () => {
      const txt = `To: ${d.to}\nSubject: ${d.subject}\n\n${$(`#em_${qid} .em_body`).value}`;
      try { await navigator.clipboard.writeText(txt); toast("Copied"); } catch { toast("Select the text and copy it (clipboard blocked).", true); }
    };
  }));
}

/* --- Review tab --- */
function tabReview(el, v) {
  const c = v.case, cl = c.claim || {}, rv = c.review;
  const open = ["deducted", "claim_rejected", "preauth_rejected"].includes(v.stage);
  el.innerHTML = `<div class="card"><h2>Review request (appeal)</h2>
    ${open ? `<div class="note warn"><b>${v.stage === "deducted" ? `Deducted ${inr((cl.claimed || 0) - (cl.approved || 0))} of ${inr(cl.claimed)}` : "Rejected"}</b> · ${esc(cl.reason || "")}<br><small>Raise within 15 days. Above 20% deduction or a rejection goes to the CRC; otherwise to the CPD.</small> ${timerChip(v.timers.find((t) => t.key === "review"))}</div>
      <div style="margin-top:12px">${dictBox("rev", { label: "Grounds for review (doctor or desk)", placeholder: "Why the decision is wrong, what evidence is now attached…", sample: v.id === "c8", rows: 4 })}</div>
      <button class="btn ${rv ? "" : "pri"}" id="rev_go">${rv ? "Redraft request" : "Draft review request"}</button>` : `<small class="muted">${v.stage === "review_submitted" ? "Review sent, waiting for the committee." : "Only after a deduction or rejection."}</small>`}
    ${rv ? `<h3 style="margin-top:14px">Draft · routed to ${esc(rv.route)}</h3><pre class="draft">${esc(rv.text)}</pre>
      ${open ? `<div class="row" style="margin-top:10px">${outcomeSelect("rev_out", ["auto", "approve", "reject"])}<button class="btn pri" id="rev_send">Send review request</button></div><small class="sim">SIMULATED committee decision</small>` : ""}` : ""}
  </div>`;
  wireDict(el, { rev: S.cfg.samples.review });
  $("#rev_go", el) && ($("#rev_go", el).onclick = async (e) => { const r = await act(e.target, () => api(`/api/cases/${v.id}/review`, { body: { text: $("#rev").value } }), "Review request drafted"); if (r) { clearDraft("rev"); refreshCase(r); } });
  $("#rev_send", el) && ($("#rev_send", el).onclick = (e) => send(e.target, "review", "rev_out"));
}


/* --- More actions: cancel, SHA exception, implants, staged surgery, resubmission, DRG, arbitration, reimbursement --- */
const SPECIAL_STAGES = { pre: ["registered", "eligible", "preauth_ready"], live: ["preauth_submitted", "preauth_query", "in_treatment"] };
function pkgOptions(type, sel = "") {
  return `<option value="">—</option>` + S.cfg.packages.filter((p) => !type || p.type === type).map((p) => `<option value="${p.code}" ${p.code === sel ? "selected" : ""}>${esc(p.code)} · ${esc(p.name)}${p.amount ? " · " + inr(p.amount) : " · per day"}</option>`).join("");
}
function tabSpecial(el, v) {
  const c = v.case, st = v.stage, pm = c.payer === "PM-JAY", pk = c.package || {};
  const ex = c.exception, rs = (c.resubmissions || []).slice(-1)[0], openRs = rs && rs.status === "draft" ? rs : null;
  const surgical = (pk.lines || [pk]).some((x) => S.cfg.packages.find((p) => p.code === x.code)?.type === "S");
  const card = (title, body, tag = "") => `<div class="card"><div class="row between"><h2>${title}</h2>${tag}</div>${body}</div>`;
  const rsn = (id, ph, kind = "reason") => `<div class="field"><label for="${id}">Reason (kept in the audit trail) · dictate or type</label><textarea id="${id}" class="dict short" rows="2" data-voice="${kind}" placeholder="${esc(ph)}"></textarea></div>`;
  const parts = [];
  if (c.cancel) parts.push(card("Cancelled", `<div class="note bad"><b>${esc(v.stage_label)}</b> · ${esc(c.cancel.reason)}<br><small>${esc(c.cancel.by)} · ${esc(fmtIst(c.cancel.at))}${c.cancel.ref ? " · " + esc(c.cancel.ref) + " (SIMULATED)" : ""}</small></div>`));
  if (SPECIAL_STAGES.pre.includes(st)) parts.push(card("Cancel registration", `<small class="muted">Allowed until pre-auth is initiated (TMS manual 2.2). ${pm ? "A registration with no pre-auth within 48 h is cancelled automatically." : ""}</small>${rsn("sp_cr", "e.g. patient left before admission")}<button class="btn" id="sp_cancel_reg">Cancel registration</button>`));
  if (SPECIAL_STAGES.live.includes(st)) parts.push(card(pm ? "Cancel pre-auth" : "Cancel cashless request", `<small class="muted">Allowed until discharge is updated (TMS manual 2.4). Open enhancements, resubmissions and queries are withdrawn.</small>${rsn("sp_cp", "e.g. patient shifted to another hospital")}<button class="btn" id="sp_cancel_pre">${pm ? "Cancel pre-auth" : "Cancel cashless request"}</button> <small class="sim">SIMULATED TMS/insurer reference</small>`));
  if (pm && [...SPECIAL_STAGES.pre, "preauth_query", "in_treatment"].includes(st)) {
    parts.push(card("Medical + surgical together · SHA exception", `<small class="muted">PM-JAY does not pay a medical and a surgical package together (HBP 2.2). In a genuine exception the hospital asks the State Health Agency first, with the clinical reason.</small>
      ${ex ? `<div class="note ${ex.status === "approved" ? "ok" : ex.status === "rejected" ? "bad" : "info"}" style="margin:8px 0"><b>${esc(ex.id)} · ${esc(ex.status)}</b> · ${esc(ex.codes.join(" + "))}<br><small>${esc(ex.justification)}${ex.decision_note ? `<br>${esc(ex.decision_note)}` : ""}</small></div>` : ""}
      ${!ex || ex.status !== "requested" ? `<div class="grid g3"><div class="field"><label for="sp_xm">Medical package</label><select id="sp_xm">${pkgOptions("M")}</select></div><div class="field"><label for="sp_xs">Surgical package</label><select id="sp_xs">${pkgOptions("S")}</select></div><div class="field"><label for="sp_xd">Medical days</label><input id="sp_xd" type="number" min="1" value="2"></div></div>
        <div class="field"><label for="sp_xj">Doctor's justification (why both are needed)</label><textarea id="sp_xj" class="dict short" data-voice="justification" rows="2" placeholder="e.g. DKA needing insulin infusion and acute appendicitis needing surgery in the same stay"></textarea></div>
        <button class="btn pri" id="sp_xreq">Send exception request to the SHA</button> <small class="sim">SIMULATED</small>` : `<div class="row" style="margin-top:8px">${outcomeSelect("sp_xo", ["auto", "approve", "reject"])}<button class="btn pri" id="sp_xdec">Record SHA decision</button></div><small class="sim">SIMULATED State Health Agency decision</small>`}
      ${ex?.status === "approved" && st === "in_treatment" ? `<div class="note info" style="margin-top:8px">Approved: use <b>Resubmission</b> below with these packages. Before approval of pre-auth the package is set for you.</div>` : ""}`));
  }
  if (pm && !["claim_submitted", "claim_query", "claim_approved", "deducted", "claim_rejected", "review_submitted", "paid", "closed", "cancelled", "preauth_rejected"].includes(st) && pk.code) {
    parts.push(card("Add-on implants", `<small class="muted">Billed with a surgical package at 100%, outside the 100/50/25 ladder. Each needs the sticker/barcode photo and the purchase invoice. Ceilings are demo values.</small>
      ${(c.implants || []).length ? `<table><tbody>${c.implants.map((i) => `<tr><td>${esc(i.name)} × ${i.qty}<br><small class="muted">${esc(i.status)}${i.capped ? " · capped at ceiling" : ""} · barcode ${esc(i.barcode || "—")} · invoice ${esc(i.invoice_no || "—")}</small></td><td class="r">${inr(i.amount)}</td><td><button class="btn sm" data-imrm="${i.id}">Remove</button></td></tr>`).join("")}</tbody></table>` : ""}
      ${surgical ? `<div class="grid g3"><div class="field"><label for="sp_im">Implant</label><select id="sp_im">${(S.implants || []).map((i) => `<option value="${i.id}">${esc(i.name)} · ceiling ${inr(i.ceiling)}</option>`).join("")}</select></div><div class="field"><label for="sp_iq">Qty</label><input id="sp_iq" type="number" min="1" max="4" value="1"></div><div class="field"><label for="sp_ip">Price each (₹)</label><input id="sp_ip" type="number" placeholder="ceiling"></div>
        <div class="field"><label for="sp_ib">Barcode / sticker no.</label><input id="sp_ib"></div><div class="field"><label for="sp_ii">Invoice no.</label><input id="sp_ii"></div></div><button class="btn pri" id="sp_imadd">Add implant</button>` : `<div class="note warn">Implants are billed with a surgical package. This case has a medical package.</div>`}`));
  }
  if (pm && st === "in_treatment") {
    parts.push(card("Separate surgeries (staged)", `<small class="muted">Procedures in one OT session go in the package (100% / 50% / 25%). A <b>later, separate surgery</b> is added here with its own date and clinical justification; default (labelled assumption): it gets its own 100/50/25 ladder and a payer decision.</small>
      ${(c.sessions || []).length ? `<table><tbody>${c.sessions.map((s) => `<tr><td><b>${esc(s.id)}</b> · ${esc(fmtIst(s.date).slice(0, 11))} · ${esc(s.codes.join(", "))}<br><small class="muted">${esc(s.justification)} · ${esc(s.ref)} (SIMULATED)</small></td><td><span class="chip ${s.status === "approved" ? "ok" : "bad"}">${esc(s.status)}</span></td><td class="r">${inr(s.total)}</td></tr>`).join("")}</tbody></table>` : ""}
      ${surgical ? `<div class="grid g3"><div class="field"><label for="sp_s1">Surgical package</label><select id="sp_s1">${pkgOptions("S")}</select></div><div class="field"><label for="sp_s2">Another in the same session (optional)</label><select id="sp_s2">${pkgOptions("S")}</select></div><div class="field"><label for="sp_sd">Surgery date</label><input id="sp_sd" type="date"></div></div>
        <div class="field"><label for="sp_sj">Justification</label><textarea id="sp_sj" class="dict short" data-voice="justification" rows="2" placeholder="e.g. staged cholecystectomy after cardiac stabilisation"></textarea></div><div class="row">${outcomeSelect("sp_so", ["auto", "approve", "reject"])}<button class="btn pri" id="sp_sadd">Add the later surgery</button></div><small class="sim">SIMULATED payer decision</small>` : `<div class="note warn">Staged surgeries need a surgical package.</div>`}`));
    parts.push(card("Resubmission · change the approved package", `<small class="muted">Pre-auth can be resubmitted while the patient is under treatment (TMS 2.6): the doctor re-signs, the payer decides again. Use an enhancement only for extra days, a bed change or one more procedure.</small>
      ${rs ? `<div class="note ${rs.status === "approved" ? "ok" : rs.status === "draft" ? "info" : "bad"}" style="margin:8px 0"><b>${esc(rs.id)} · ${esc(rs.status)}</b> · ${esc(rs.from.code || "")} → ${esc(rs.proposed.code)} · ${rs.delta >= 0 ? "+" : "−"}${inr(Math.abs(rs.delta))}<br><small>${esc(rs.reason)}${rs.ref ? " · " + esc(rs.ref) + " (SIMULATED)" : ""}</small></div>` : ""}
      ${openRs ? `${signoffLine(v, "resubmission")}<div class="row" style="margin-top:8px">${outcomeSelect("sp_ro", ["auto", "approve", "reject"])}<button class="btn pri" id="sp_rsend" ${v.signoff?.resubmission && v.signoff.resubmission !== "n/a" ? "" : "disabled"}>Send resubmission</button><button class="btn" id="sp_rwd">Withdraw</button></div><small class="sim">SIMULATED payer decision</small>`
      : `<div class="grid g3"><div class="field"><label for="sp_r1">New main package</label><select id="sp_r1">${pkgOptions("", pk.code)}</select></div><div class="field"><label for="sp_r2">Another procedure (optional)</label><select id="sp_r2">${pkgOptions("S")}</select></div><div class="field"><label for="sp_rd">Days (medical)</label><input id="sp_rd" type="number" min="1" value="${esc(pk.days || 3)}"></div></div>
        ${rsn("sp_rr", "why the package must change, in the doctor's words", "resubmission")}<button class="btn pri" id="sp_rgo">Draft resubmission for doctor sign-off</button>`}`));
  }
  if (pm && ["in_treatment", "discharged"].includes(st)) {
    const rows = (c.drg_items || []).concat([{ kind: "drug", item: "", qty: 1, amount: 0 }]);
    parts.push(card("DRG form · drugs, diagnostics, implants, consumables", `<small class="muted">TMS 2.10: the items used, with quantity and amount. They are listed on the discharge and claim packets; payment stays at the package rate (plus approved implants).</small>
      <table><thead><tr><th>Type</th><th>Item</th><th>Qty</th><th>₹</th></tr></thead><tbody id="sp_drg">${rows.map((r) => `<tr><td><select>${["drug", "diagnostic", "implant", "consumable"].map((k) => `<option ${k === r.kind ? "selected" : ""}>${k}</option>`).join("")}</select></td><td><input value="${esc(r.item)}"></td><td><input type="number" min="1" value="${r.qty}" style="width:70px"></td><td><input type="number" min="0" value="${r.amount}" style="width:100px"></td></tr>`).join("")}</tbody></table>
      <div class="row" style="margin-top:8px"><button class="btn" id="sp_drgrow">+ Row</button><button class="btn pri" id="sp_drgsave">Save DRG form</button>${c.drg_total ? `<small class="muted">Listed ${inr(c.drg_total)}</small>` : ""}</div>`));
  }
  if (pm && st === "review_upheld") parts.push(card("Arbitration", `<div class="note warn">The review decision stands. The next step in the manual is arbitration for rejected claims (TMS 1.3). Deadlines are not published; ClaimVoice does not model one.</div>
      <div class="field"><label for="sp_ag">Grounds for arbitration</label><textarea id="sp_ag" class="dict short" data-voice="grounds" rows="3" placeholder="Dictate the grounds: what was approved, what the payer cut, and why it is wrong"></textarea></div><button class="btn pri" id="sp_arb">File arbitration</button> <button class="btn" id="sp_close">Accept and close the case</button> <small class="sim">SIMULATED</small>`));
  if (pm && st === "arbitration") parts.push(card("Arbitration filed", `<div class="note info"><b>${esc(c.arbitration.id)}</b> · ${esc(c.arbitration.grounds)}<br><small>${esc(c.arbitration.ref)} (SIMULATED)</small></div><div class="row" style="margin-top:8px">${outcomeSelect("sp_ao", ["auto", "approve", "reject"])}<button class="btn pri" id="sp_adec">Record the panel's decision</button></div><small class="sim">SIMULATED</small>`));
  if (!pm && st === "preauth_rejected") parts.push(card("Cashless denied · reimbursement", `<div class="note warn">The patient pays the hospital now and claims from the insurer. A denial of cashless is not a denial of the claim. Hand over the pack below.</div><button class="btn pri" id="sp_reimb">Prepare the reimbursement pack</button>`));
  if (!pm && st === "reimbursement") parts.push(card("Reimbursement pack with the patient", `<ul class="list">${c.reimbursement.docs.map((d) => `<li>☐ ${esc(d.label)}</li>`).join("")}</ul><small class="muted">${esc(c.reimbursement.note)}</small><div class="row" style="margin-top:8px"><a class="btn pri" href="/api/cases/${v.id}/packet/reimbursement.pdf">Download pack (PDF)</a><button class="btn" id="sp_close">Close the case</button></div>`));
  if (pm && ["claim_rejected", "deducted"].includes(st)) parts.push(card("Accept the decision", `<small class="muted">If no review will be raised, close the case with the reason.</small>${rsn("sp_cr2", "e.g. deduction accepted")}<button class="btn" id="sp_close2">Close the case</button>`));
  el.innerHTML = parts.length ? `<div class="stack">${parts.join("")}</div>` : `<div class="card">${empty("Nothing special at this stage", "Cancellations, resubmission, exceptions, implants and staged surgeries appear here when they apply.")}</div>`;
  const go = (id, fn, msg) => { const b = $("#" + id, el); if (b) b.onclick = async (e) => { const btn = e.currentTarget; if (!(await guardVoice(btn))) return; const r = await act(btn, fn, msg); if (r) refreshCase(r); }; };
  const B = (p, body, method) => api(`/api/cases/${v.id}${p}`, { body: body || {}, method });
  go("sp_cancel_reg", () => B("/cancel", { reason: $("#sp_cr").value }), "Registration cancelled");
  go("sp_cancel_pre", () => B("/preauth/cancel", { reason: $("#sp_cp").value }), "Cancelled");
  go("sp_xreq", () => B("/exception", { codes: [$("#sp_xm").value, $("#sp_xs").value].filter(Boolean), justification: $("#sp_xj").value, days: +$("#sp_xd").value || 2 }), "Exception request sent (simulated)");
  go("sp_xdec", () => B("/exception/decide", { outcome: $("#sp_xo").value }), "SHA decision recorded (simulated)");
  go("sp_imadd", () => B("/implants", { item_id: $("#sp_im").value, qty: +$("#sp_iq").value || 1, unit_price: +$("#sp_ip").value || null, barcode: $("#sp_ib").value, invoice_no: $("#sp_ii").value }), "Implant added");
  $$("[data-imrm]", el).forEach((b) => (b.onclick = async () => { const r = await act(b, () => B(`/implants/${b.dataset.imrm}`, null, "DELETE"), "Implant removed"); if (r) refreshCase(r); }));
  go("sp_sadd", () => B("/sessions", { codes: [$("#sp_s1").value, $("#sp_s2").value].filter(Boolean), surgery_date: $("#sp_sd").value, justification: $("#sp_sj").value, outcome: $("#sp_so").value }), "Later surgery recorded (simulated payer)");
  go("sp_rgo", () => B("/resubmit", { reason: $("#sp_rr").value, codes: [$("#sp_r1").value, $("#sp_r2").value].filter(Boolean), days: +$("#sp_rd").value || null }), "Resubmission drafted · waiting for the doctor's sign-off");
  go("sp_rsend", () => B("/send", { action: "resubmission", outcome: $("#sp_ro").value }), "Resubmission sent (simulated)");
  go("sp_rwd", () => B("/resubmit", null, "DELETE"), "Withdrawn");
  go("sp_arb", () => B("/arbitration", { grounds: $("#sp_ag").value }), "Arbitration filed (simulated)");
  go("sp_adec", () => B("/arbitration/decide", { outcome: $("#sp_ao").value }), "Decision recorded (simulated)");
  go("sp_reimb", () => B("/reimbursement"), "Reimbursement pack ready");
  go("sp_close", () => B("/close", { reason: "Decision accepted" }), "Case closed");
  go("sp_close2", () => B("/close", { reason: $("#sp_cr2").value }), "Case closed");
  $("#sp_drgrow", el) && ($("#sp_drgrow", el).onclick = () => $("#sp_drg", el).insertAdjacentHTML("beforeend", `<tr><td><select><option>drug</option><option>diagnostic</option><option>implant</option><option>consumable</option></select></td><td><input></td><td><input type="number" min="1" value="1" style="width:70px"></td><td><input type="number" min="0" value="0" style="width:100px"></td></tr>`));
  go("sp_drgsave", () => B("/drg", { items: $$("#sp_drg tr", el).map((tr) => { const i = $$("input,select", tr); return { kind: i[0].value, item: i[1].value, qty: +i[2].value || 1, amount: +i[3].value || 0 }; }).filter((x) => x.item.trim()) }), "DRG form saved");
}

/* --- Hand-offs tab --- */
function tabHandoffs(el, v) {
  const c = v.case;
  const link = (href, label, sub, ok = true) => `<div class="doc"><div class="grow"><b style="font-weight:600">${label}</b><small>${sub}</small></div>${ok ? `<a class="btn sm" href="${href}">Download</a>` : `<span class="chip">Not ready</span>`}</div>`;
  el.innerHTML = `<div class="note warn" style="margin-bottom:12px"><b>Simulated hand-offs.</b> ClaimVoice has no live TMS or NHCX access. These files are laid out for the desk to copy into TMS 2.0, and the FHIR bundle follows the NHCX profile names but is not validated or signed.</div>
  <div class="grid g2"><div class="card"><h2>Packets for TMS (PDF)</h2>
    ${link(`/api/cases/${v.id}/packet/preauth.pdf`, "Pre-auth packet", "Form sections in TMS order + document checklist", !!c.preauth)}
    ${link(`/api/cases/${v.id}/packet/discharge.pdf`, "Discharge packet", "NHA-format summary + discharge pack status", !!c.discharge)}
    ${link(`/api/cases/${v.id}/packet/claim.pdf`, "Claim packet", "Bill, documents and claim checks", !!c.discharge)}</div>
  <div class="card"><h2>NHCX FHIR bundles (JSON)</h2>
    ${link(`/api/cases/${v.id}/fhir/preauth.json`, "Pre-auth bundle · workflow 12", "Claim(use=preauthorization), Patient, Coverage, Condition, DocumentReferences", !!c.preauth)}
    ${link(`/api/cases/${v.id}/fhir/enhancement.json`, "Enhancement bundle · workflow 13", "Same bundle with the enhancement items", (c.enhancements || []).length > 0)}
    ${link(`/api/cases/${v.id}/fhir/claim.json`, "Claim bundle · workflow 15", "Claim(use=claim) with bill and discharge", !!c.discharge)}</div></div>
  <div class="card"><h2>Simulated ${c.payer === "PM-JAY" ? "TMS" : "insurer / TPA"} log</h2>${(c.tms || []).length ? `<table><thead><tr><th>When</th><th>Step</th><th>Outcome</th><th>Ref</th></tr></thead><tbody>${[...c.tms].reverse().map((t) => `<tr><td>${esc(fmtIst(t.at))}</td><td>${esc(t.action)}<br><small class="muted">${esc(t.detail)}</small></td><td>${esc(t.outcome)}</td><td class="mono">${esc(t.ref)}</td></tr>`).join("")}</tbody></table>` : empty("Nothing sent yet")}</div>`;
}

/* --- Audit tab --- */
function tabAudit(el, v) {
  el.innerHTML = `<div class="card"><h2>Audit trail</h2><small class="muted">Every dictation, edit, upload and submission, with who did it.</small>
  ${v.audit.length ? `<table class="resp"><thead><tr><th>When (IST)</th><th>Who</th><th>What</th><th>Detail</th></tr></thead><tbody>${v.audit.map((a) => `<tr><td>${esc(a.at_ist)}</td><td>${esc(a.actor)}<br><small class="muted">${esc(a.role)}</small></td><td>${esc(a.action)}</td><td><small>${esc(a.detail)}</small></td></tr>`).join("")}</tbody></table>` : empty("No activity yet")}</div>`;
}

/* ======================================================================
   DOCTOR · my patients (mobile first)
   ====================================================================== */
async function doctorHome(app) {
  const cases = await api(`/api/cases?doctor=${S.doctor}`);
  const inHosp = cases.filter((c) => !["Done", "Payment"].includes(c.group) && !["discharged", "claim_submitted", "claim_query", "claim_approved", "deducted", "claim_rejected", "review_submitted"].includes(c.stage));
  const after = cases.filter((c) => !inHosp.includes(c));
  S.list = inHosp.concat(after).map((c) => c.id);
  const wc = await waitingCard("doctor");
  const card = (c) => `<a class="pcard" href="#/p/${c.id}"><div class="row between"><b>${esc(c.patient.name)}</b><small>${esc(c.patient.bed)}</small></div>
    <div class="row" style="gap:6px;margin-top:4px">${stageChip(c)}${turnTag(c.journey)}${miniJourney(c.journey)}${c.urgent && c.urgent.who === "hospital" && c.urgent.state !== "ok" ? timerChip(c.urgent, false) : ""}</div>
    <div class="need">${esc(doctorNeed(c))} →</div></a>`;
  app.innerHTML = `<div style="margin-bottom:12px"><h1>Good morning, ${esc(S.cfg.doctors[S.doctor].doctor.split(" (")[0])}</h1><small>${inHosp.length} patients in the ward · tap one, or dictate the whole round at once.</small></div>
    ${wc}
    <a class="btn pri big" href="#/rounds" style="margin:14px 0">● Start rounds · dictate all patients</a>
    <h2>In the ward</h2>${inHosp.length ? inHosp.map(card).join("") : `<div class="card">${empty("No patients admitted under you", "New admissions appear here as soon as the desk registers them.")}</div>`}
    ${after.length ? `<h2 style="margin-top:18px">Discharged · claims</h2>${after.map(card).join("")}` : ""}`;
  wireWaiting(app);
}

/* --- Rounds mode: one dictation, many patients --- */
async function roundsPage(app) {
  const cases = await api(`/api/cases?doctor=${S.doctor}`);
  const open = cases.filter((c) => ["Pre-auth", "Query to answer", "In treatment", "Waiting on payer"].includes(c.group));
  app.innerHTML = `<h1>Rounds</h1><small>Dictate every patient in one go: say the bed or name and the findings, in any order. Saying “next” helps but isn't required. ClaimVoice splits it, you confirm.</small><div id="lastsave"></div>
    <div class="card" style="margin-top:12px">
      <div class="note" style="margin-bottom:10px"><b>Your ward:</b> ${open.map((c) => `${esc(c.patient.bed.split("/").pop().trim())} ${esc(c.patient.name)}`).join(" · ") || "no open patients"}</div>
      ${dictBox("rounds", { label: "Round dictation", placeholder: "Bed 12, Lakshmi Devi… Next, bed 9, Venkat Rao…", sample: S.doctor === "rao", rows: 9 })}
      <button class="btn pri big" id="split">Split by patient</button></div>
    <div id="segs"></div>`;
  wireDict(app, { rounds: S.cfg.samples.rounds });
  $("#split").onclick = async (e) => {
    const txt = $("#rounds").value;
    const r = await act(e.target, () => api("/api/rounds/split", { body: { text: txt, doctor: S.doctor } }));
    if (r) showSegments(r);
  };
  const last = await api("/api/rounds/last");
  if (last.available && $("#lastsave")) { $("#lastsave").innerHTML = `<div class="note row between" style="margin-top:10px"><span>Last rounds save: ${esc(last.patients.join(", "))} · ${esc(last.at_ist)} by ${esc(last.user)}</span><button class="btn sm" id="undo_top">↶ Undo last save</button></div>`; wireUndo("undo_top"); }
}
const INTENTS = { admission: "Admission note → pre-auth draft", note: "Daily note", enhancement: "Daily note + enhancement draft", discharge: "Daily note + plan discharge", query_reply: "Answer open query" };
const CONF_TIP = { high: "Bed number and name agree", medium: "Only the bed number or only the name was heard", low: "Neither heard, they conflict, or this patient already has a part" };
function showSegments(r) {
  S.split = { segs: r.segments.map((x) => ({ ...x })), patients: r.patients };
  renderSegments();
}
function readSegs() {
  $$(".seg", $("#segs")).forEach((el, i) => { const s = S.split.segs[i]; if (!s) return; s.case_id = $(".sp", el).value || null; s.intent = $(".si", el).value; s.text = $(".st", el).value; });
}
function renderSegments() {
  const box = $("#segs"), { segs, patients } = S.split;
  if (!segs.length) { box.innerHTML = `<div class="card">${empty("Couldn't find any patients", "Say the bed number or name for each patient.")}</div>`; return; }
  const eng = segs[0].engine === "ai" ? "AI split (ward list as context)" : "Rules split (offline)";
  box.innerHTML = `<h2 style="margin-top:16px">Check the split · ${segs.length} part${segs.length > 1 ? "s" : ""}</h2>
    <small class="muted">${eng}. Fix the patient or what to do, edit the words, merge or split parts, then save all.</small>
    ${segs[0].warning ? `<div class="note warn" style="margin-top:8px">${esc(segs[0].warning)}</div>` : ""}
    <div class="note legend" style="margin-top:8px"><b>Confidence:</b> <span class="chip ok">high</span> bed and name agree · <span class="chip warn">medium</span> only one heard · <span class="chip bad">low</span> none heard, a conflict or a duplicate</div>
    <div style="margin-top:10px">${segs.map((s, i) => `<div class="seg ${s.confidence !== "high" || !s.case_id ? "low" : ""}" data-i="${i}">
      <div class="grid g2"><div><label>Move to patient</label><select class="sp"><option value="">— Unassigned: pick the patient —</option>${patients.map((p) => `<option value="${p.id}" ${p.id === s.case_id ? "selected" : ""}>${esc(p.name)} · ${esc(p.bed)}</option>`).join("")}</select></div>
      <div><label>What to do</label><select class="si">${Object.entries(INTENTS).map(([k, l]) => `<option value="${k}" ${k === s.intent ? "selected" : ""}>${l}</option>`).join("")}</select></div></div>
      <small class="muted"><span class="chip ${s.confidence === "high" ? "ok" : s.confidence === "medium" ? "warn" : "bad"}" title="${esc(CONF_TIP[s.confidence] || "")}">${esc(s.confidence)} confidence</span> ${esc(s.why)}${s.summary?.vitals || s.summary?.labs ? `<br>Heard: ${esc([s.summary.vitals, s.summary.labs].filter(Boolean).join(" · "))}` : ""}</small>
      ${corrNote(s.corrections)}<textarea class="st dict" rows="3" style="margin-top:8px;min-height:80px">${esc(s.text)}</textarea>
      <div class="row" style="gap:6px;margin-top:6px">${i > 0 ? `<button class="btn sm" data-merge="${i}" title="Join this part onto the one above">⤒ Merge with previous</button>` : ""}<button class="btn sm" data-splitat="${i}" title="Put the cursor in the text where the next patient starts">✂ Split here</button></div></div>`).join("")}</div>
    <button class="btn pri big" id="saveall" style="margin-top:12px">Save all ${segs.length}</button><div id="saved"></div>`;
  $$("[data-merge]", box).forEach((b) => b.onclick = () => {
    readSegs(); const i = +b.dataset.merge, cur = S.split.segs[i], prev = S.split.segs[i - 1];
    prev.text = `${prev.text.replace(/[.\s]+$/, "")}. ${cur.text}`; S.split.segs.splice(i, 1); renderSegments(); toast("Merged with the part above");
  });
  $$("[data-splitat]", box).forEach((b) => {
    const ta = () => $(".st", b.closest(".seg"));
    b.onmousedown = () => { b.dataset.pos = ta().selectionStart; };
    b.onclick = () => {
      const t = ta(), pos = +(b.dataset.pos ?? t.selectionStart); readSegs();
      const i = +b.dataset.splitat, s = S.split.segs[i], a = s.text.slice(0, pos).trim(), z = s.text.slice(pos).trim();
      if (!a || !z) return toast("Click in the text where the next patient starts, then press Split here.", true);
      S.split.segs.splice(i, 1, { ...s, text: a }, { ...s, text: z, case_id: null, confidence: "low", why: "Split by hand: pick the patient", summary: null });
      renderSegments();
    };
  });
  $("#saveall").onclick = async (e) => {
    readSegs();
    const segs2 = S.split.segs.map(({ case_id, intent, text }) => ({ case_id, intent, text }));
    if (segs2.some((s) => !s.case_id)) return toast("Pick the patient for every part first. Unassigned parts are never saved to anyone.", true);
    const out = await act(e.target, () => api("/api/rounds/save", { body: { segments: segs2 } }), (x) => `Saved ${x.results.filter((y) => y.ok).length} of ${x.results.length}`);
    if (!out) return;
    clearDraft("rounds");
    $("#saved").innerHTML = `<div class="card" style="margin-top:12px"><h2>Done</h2><ul class="list">${out.results.map((x) => `<li><span class="chip ${x.ok ? "ok" : "bad"}">${x.ok ? "Saved" : "Blocked"}</span> <a href="#/p/${x.case_id}"><b>${esc(x.patient)}</b></a> · ${esc(x.done)}</li>`).join("")}</ul>
      <div class="row between" style="margin-top:8px"><small class="muted">The desk sees every update in its queue right away.</small><button class="btn" id="undo">↶ Undo last save</button></div></div>`;
    wireUndo();
    e.target.disabled = true;
  };
}
function wireUndo(id = "undo") {
  const b = $("#" + id); if (!b) return;
  b.onclick = async () => {
    if (!confirm("Undo the last rounds save? Its notes, drafts and stage changes are reverted for every patient in it.")) return;
    const r = await act(b, () => api("/api/rounds/undo", { method: "POST" }), (x) => `Undone for ${x.undone.join(", ")}`);
    if (r) { b.disabled = true; b.textContent = "Undone (audited)"; }
  };
}

/* --- Doctor: one patient --- */
async function doctorCase(app, id, modeArg) {
  const v = await api(`/api/cases/${id}`);
  S.v = v;
  const c = v.case, st = v.stage, q = v.open_query;
  const modes = [];
  if (["registered", "eligible", "preauth_ready"].includes(st)) modes.push(["admission", "Admission note"]);
  if (q) modes.push(["query", "Answer query"]);
  if (st === "in_treatment") modes.push(["note", "Daily note"], ["enhancement", "Extend stay"], ["discharge", "Discharge"]);
  if (["deducted", "claim_rejected", "preauth_rejected"].includes(st)) modes.push(["review", "Review grounds"]);
  if ((c.resubmissions || []).some((r) => r.status === "draft")) modes.unshift(["resub", "Sign resubmission"]);
  const mode = modes.find((m) => m[0] === modeArg) ? modeArg : modes[0]?.[0];
  app.innerHTML = `<a href="#/patients" class="btn ghost sm" style="padding-left:0">← My patients</a>
    <div class="card"><div class="row between"><h1 style="margin:0">${esc(c.patient.name)}</h1><small>${esc(c.patient.bed)}</small></div>
      <div class="row" style="gap:6px;margin-top:6px"><small>${esc(c.patient.age)} / ${esc(c.patient.sex)} · ${esc(c.payer)}</small>${stageChip(v)}</div>
      ${v.package ? `<small class="muted">${esc(v.package.code)} · ${esc(S.cfg.packages.find((p) => p.code === v.package.code)?.name || "")} · ${esc(S.cfg.bed_labels[v.package.bed] || "fixed rate")}${v.package.days ? ` · ${v.package.days} days` : ""}</small>` : ""}
      </div>${journeyBar(v.journey)}${nursingCard(v, "doctor")}
    ${modes.length > 1 ? `<div class="pills" style="margin-top:12px">${modes.map(([k, l]) => `<button data-m="${k}" class="${k === mode ? "on" : ""}">${l}</button>`).join("")}</div>` : ""}
    <div id="mode" style="margin-top:12px"></div>
    <div class="card"><h2>Daily notes</h2>${notesList(c)}</div>`;
  wireNursing(app, v);
  $$("[data-m]", app).forEach((b) => (b.onclick = () => (location.hash = `#/p/${id}/${b.dataset.m}`)));
  const el = $("#mode");
  if (!mode) { el.innerHTML = `<div class="card">${empty(v.stage_label, "Nothing for you to do here. The desk handles the claim.")}</div>`; return; }
  if (mode === "admission") docAdmission(el, v);
  else if (mode === "query") { el.innerHTML = queryCard(v, q, "doctor"); wireQueries(el, v, "doctor"); }
  else if (mode === "note") docNote(el, v);
  else if (mode === "enhancement") { el.innerHTML = `<div class="card"><h2>Extend stay / change bed</h2>${enhForm(v, "doctor")}</div>`; wireEnh(el, v, "doctor"); }
  else if (mode === "discharge") {
    el.innerHTML = `<div class="card"><h2>Discharge</h2>${dischargeForm(v, "doctor")}<div style="margin-top:12px">${dischargeView(v)}</div>
      ${v.case.discharge ? `<div class="note info" style="margin-top:10px">Desk will add: ${esc((v.case.discharge.pack || []).map((x) => x.split(" (")[0].split(",")[0]).join("; "))}, then update TMS.</div>` : ""}</div>`;
    wireDischarge(el, v);
  } else if (mode === "review") tabReview(el, v);
  else if (mode === "resub") { const r = c.resubmissions.find((x) => x.status === "draft"); el.innerHTML = `<div class="card"><h2>Resubmission ${esc(r.id)} · change the approved package</h2><div class="kv"><div>From</div><div>${esc(r.from.code)} ${inr(r.from.amount)}</div><div>To</div><div>${esc(r.proposed.code)} ${inr(r.proposed.amount)} (${r.delta >= 0 ? "+" : "−"}${inr(Math.abs(r.delta))})</div><div>Reason</div><div>${esc(r.reason)}</div></div></div>`; }
  const sk = { admission: "preauth", enhancement: "enhancement", discharge: "discharge", resub: "resubmission" }[mode];
  if (sk && v.signoff?.[sk] !== "n/a") { el.insertAdjacentHTML("beforeend", signoffCard(v, sk)); wireSignoff(el, v, sk); }
}

/* --- Doctor sign-off (demo-grade: login + typed name + registration no. + PIN) --- */
const SO_LABEL = { preauth: "pre-auth request", enhancement: "enhancement request", discharge: "discharge summary", resubmission: "pre-auth resubmission" };
function signoffLine(v, kind) {
  const so = v.signoff?.[kind];
  if (!so || so === "n/a") return so === "n/a" ? "" : `<div class="note warn signoff"><b>Waiting for doctor sign-off</b> on the ${SO_LABEL[kind]}. ${esc(v.patient.doctor.split(" (")[0])} signs with name, registration no. and PIN.</div>`;
  return `<div class="note ok signoff">✔ <b>Signed off</b> by ${esc(so.name)} · Reg. ${esc(so.reg_no)} · ${esc(so.at_ist)}</div>`;
}
function signoffCard(v, kind) {
  const so = v.signoff?.[kind];
  if (so && so !== "n/a") return `<div class="card">${signoffLine(v, kind)}<small class="muted">Changing the dictation clears the sign-off; you'll be asked to sign again.</small></div>`;
  const mine = S.user?.doctor_key === v.patient.doctor_key;
  if (!mine) return `<div class="card">${signoffLine(v, kind)}</div>`;
  return `<div class="card signcard" id="so_${kind}"><h2>Sign off the ${SO_LABEL[kind]}</h2><small class="muted">You confirm the draft above is what you dictated and clinically correct. Demo-grade e-sign: login + PIN, not Aadhaar eSign.</small>
    <div class="grid g2" style="margin-top:10px"><div><label>Full name</label><input class="so_name" value="${esc(S.user.name)}" autocomplete="off"></div>
    <div><label>Registration no.</label><input class="so_reg" placeholder="e.g. ${esc(S.user.reg_no)}" autocomplete="off"></div></div>
    <div class="row" style="gap:8px;margin-top:10px;align-items:end"><div><label>PIN</label><input class="so_pin" type="password" inputmode="numeric" maxlength="6" style="width:120px" autocomplete="off"></div>
    <button class="btn pri" data-sign="${kind}">Sign off</button></div></div>`;
}
function wireSignoff(el, v, kind) {
  const b = $(`[data-sign="${kind}"]`, el); if (!b) return;
  const box = b.closest(".signcard");
  b.onclick = async () => {
    const body = { kind, name: $(".so_name", box).value, reg_no: $(".so_reg", box).value, pin: $(".so_pin", box).value };
    const r = await act(b, () => api(`/api/cases/${v.id}/signoff`, { body }), "Signed off · desk notified");
    if (r) refreshCase(r);
  };
}
function docAdmission(el, v) {
  const pr = v.case.preauth;
  if (!pr) {
    el.innerHTML = `<div class="card"><h2>Admission note</h2>${dictBox("adm", { label: "Speak the admission note", placeholder: "Age, complaints since when, vitals, reports, diagnosis, plan, bed and days…", sample: v.id === "c1", rows: 8 })}
      <div id="adm_guide" class="note" style="margin-bottom:12px"></div><button class="btn pri big" id="adm_go">Save admission note</button></div>`;
    wireDict(el, { adm: S.cfg.samples.rounds.split("Next,")[0].replace(/^Bed \d+,\s*[^.]+\.\s*/, "") });
    liveGuide(el, v.id, "adm", "adm_guide");
    $("#adm_go", el).onclick = async (e) => { const r = await act(e.target, () => api(`/api/cases/${v.id}/preauth`, { body: { text: $("#adm").value } }), "Saved · desk notified"); if (r) { clearDraft("adm"); refreshCase(r); } };
    return;
  }
  const missing = (pr.say || []).filter((i) => !i.done);
  el.innerHTML = `${aiNote(pr)}<div class="card"><h2>Admission note saved</h2>
    <div class="note ok">${v.package ? `Suggested package <b>${esc(v.package.code)}</b> · ${esc(S.cfg.bed_labels[v.package.bed] || "fixed rate")}` : "Saved"} · ${(pr.say || []).filter((i) => i.done).length} of ${(pr.say || []).length} items covered</div>
    ${sayChips(pr.say || [])}
    ${missing.length ? `<div style="margin-top:12px"><label>Fill a gap by voice</label><select id="fix_item">${missing.map((i) => `<option value="${esc(i.key)}">${esc(i.label)} · e.g. “${esc(i.example)}”</option>`).join("")}</select>
      <textarea id="fix_txt" class="dict" rows="2" style="margin-top:8px;min-height:70px" placeholder="Say just this item"></textarea><button class="btn pri" id="fix_go" style="margin-top:8px">Add</button></div>` : ""}
    ${v.mismatches.filter((m) => m.code.endsWith("dictated")).map((m) => `<div class="note bad" style="margin-top:10px">${esc(m.msg)}</div>`).join("")}
    ${(pr.flags || []).filter((f) => f.type !== "suggestion").map((f) => `<div class="note bad" style="margin-top:10px">${esc(f.message)}</div>`).join("")}
    <details style="margin-top:12px"><summary class="muted">Your words</summary><pre class="draft" style="margin-top:8px">${esc(pr.text)}</pre></details></div>`;
  $$("[data-item]", el).forEach((s) => (s.onclick = () => { const sel = $("#fix_item"); if (sel && [...sel.options].some((o) => o.value === s.dataset.item)) { sel.value = s.dataset.item; $("#fix_txt").focus(); } }));
  $("#fix_go", el) && ($("#fix_go", el).onclick = async (e) => {
    const txt = $("#fix_txt").value; if (!txt.trim()) return toast("Say the item first.", true);
    const r = await act(e.target, () => api(`/api/cases/${v.id}/preauth`, { body: { text: txt, item: $("#fix_item").value } }), "Added");
    if (r) refreshCase(r);
  });
}
function docNote(el, v) {
  el.innerHTML = `<div class="card"><h2>Daily note</h2>${dictBox("note", { label: "Today's findings and plan", placeholder: "SpO2, fever, key labs, plan…", rows: 4 })}<button class="btn pri big" id="note_go">Save note</button><div id="note_out"></div></div>`;
  wireDict(el);
  $("#note_go", el).onclick = async (e) => {
    const r = await act(e.target, () => api(`/api/cases/${v.id}/notes`, { body: { text: $("#note").value } }), "Note saved");
    if (!r) return;
    clearDraft("note");
    const n = r.case.notes[r.case.notes.length - 1];
    const hints = [];
    if (n.intents.includes("enhancement")) hints.push(`<a class="btn" href="#/p/${v.id}/enhancement">You asked for more days or a bed change → draft enhancement</a>`);
    if (n.intents.includes("discharge")) hints.push(`<a class="btn" href="#/p/${v.id}/discharge">Discharge planned → draft summary</a>`);
    S.v = r;
    $("#note_out").innerHTML = `<div class="note ok" style="margin-top:10px">Saved.</div>${hints.join("")}`;
    if (n.intents.includes("enhancement")) S.drafts.enh = n.text;
    if (n.intents.includes("discharge")) S.drafts.dis = n.text;
  };
}

/* ======================================================================
   Evals, admin, about
   ====================================================================== */
async function evalsPage(app) {
  let r;
  try { r = await api("/api/evals"); } catch (e) { app.innerHTML = `<div class="card">${empty("No eval results yet", e.message)}</div>`; return; }
  const pct = (x) => `${Math.round(x * 1000) / 10}%`;
  const m = r.metrics;
  app.innerHTML = `<h1>Evals</h1><small>${esc(r.note)}</small>
    <div class="note warn" style="margin:12px 0"><b>Mostly synthetic data.</b> ${r.n_synthetic} generated dictations (English, Hinglish, colloquial Hinglish, Telugu-English, shorthand, noisy, incomplete, multi-patient rounds) plus hand-written held-out sets. No real patient data or audio. Run: <span class="mono">python -m app.evals.run</span> · engine: ${esc(r.engine)} · ${esc(r.generated_ist)}</div>
    ${r.comparison ? (() => { const C = r.comparison, cols = ["Package top-1", "Package top-3", "Field extraction", "Missing-info recall", "Patient split (exact)", "Patient assignment"];
      const cell = (g, k) => { const v = ["rules", "ai", "hybrid"].map((m) => g[m]?.[k]); if (v.every((x) => x == null)) return `<td colspan="3" class="muted">—</td>`; const best = Math.max(...v.filter((x) => x != null));
        return v.map((x, i) => `<td${i === 2 ? ' class="hy"' : ""}>${x == null ? (i && !g[["rules", "ai", "hybrid"][i]] ? `<span class="muted">not run</span>` : "—") : (x === best ? `<b>${pct(x)}</b>` : pct(x))}</td>`).join(""); };
      return `<div class="card"><h2>Rules vs AI, held-out first</h2>
      <div style="overflow-x:auto"><table class="resp cmp"><thead><tr><th rowspan="2">Data</th>${cols.map((c) => `<th colspan="3">${esc(c)}</th>`).join("")}</tr><tr>${cols.map(() => "<th>Rules</th><th>AI</th><th>Hybrid</th>").join("")}</tr></thead>
      <tbody>${C.groups.map((g) => `<tr><td><b>${esc(g.label)}</b><br><small class="muted">${g.n_singles} notes${g.n_rounds ? ` · ${g.n_rounds} rounds` : ""}</small></td>${cols.map((k) => cell(g, k)).join("")}</tr>`).join("")}</tbody></table></div>
      <small class="muted">Best of the three in bold. Missing-info precision (synthetic): rules ${pct(C.groups.find((g) => g.key === "synthetic")?.rules?.["Missing-info precision"] ?? 0)}, AI ${C.groups.find((g) => g.key === "synthetic")?.ai?.["Missing-info precision"] != null ? pct(C.groups.find((g) => g.key === "synthetic").ai["Missing-info precision"]) : "not run"}, hybrid ${C.groups.find((g) => g.key === "synthetic")?.hybrid?.["Missing-info precision"] != null ? pct(C.groups.find((g) => g.key === "synthetic").hybrid["Missing-info precision"]) : "not run"} (hybrid keeps the rules checklist on purpose: a missed item costs a query, a false flag costs a few seconds).</small>
      <div class="note ${C.ai.status === "ok" ? "info" : "warn"}" style="margin-top:10px"><b>AI path${C.ai.model ? ` (${esc(C.ai.model)})` : ""}:</b> ${C.ai.status === "ok" ? "ran on every set above." : C.ai.status === "partial" ? esc(C.ai.reason) : esc(C.ai.reason)}
        AI calls this run: <b>${C.ai.calls || 0}</b>${C.ai.cache_hits ? ` (+${C.ai.cache_hits} from cache)` : ""}${C.ai.budget ? ` · budget ${C.ai.budget}, needed ${C.ai.planned}` : ""}. Responses are cached so re-runs cost nothing.${C.ai.avg_latency_s != null && C.ai.successful_network_calls ? ` Average latency ${C.ai.avg_latency_s} s per call.` : ""}${C.ai.rate_limited_429 ? ` 429 rate-limit responses: ${C.ai.rate_limited_429} (retried ${C.ai.retries_after_429 || 0}).` : " No 429 rate-limit responses."}${C.ai.ai_fallbacks_to_rules && (C.ai.ai_fallbacks_to_rules.structure || C.ai.ai_fallbacks_to_rules.rounds) ? ` AI fell back to rules on ${C.ai.ai_fallbacks_to_rules.structure || 0} notes and ${C.ai.ai_fallbacks_to_rules.rounds || 0} rounds.` : ""}${C.ai.cost_note ? `<br><small>${esc(C.ai.cost_note)}</small>` : ""}
        ${C.ai.run_record ? `<br><small><b>All AI eval runs so far</b> (updated ${esc(C.ai.run_record.updated_ist)}): ${C.ai.run_record.calls} calls, ${C.ai.run_record.successful_network_calls} successful, ${C.ai.run_record.network_errors} network errors retried, ${C.ai.run_record.rate_limited_429} rate-limit (429) responses, ${C.ai.run_record.errors} failures, average latency ${C.ai.run_record.avg_latency_s} s, ${(C.ai.run_record.tokens_in || 0).toLocaleString("en-IN")} input + ${(C.ai.run_record.tokens_out || 0).toLocaleString("en-IN")} output tokens.</small>` : ""}</div>
      ${C.hybrid_note ? `<div class="note ok" style="margin-top:8px"><b>Hybrid (what the app runs with a key):</b> ${esc(C.hybrid_note)}</div>` : ""}
      <ul class="list" style="margin-top:8px">${(C.notes || []).map((n) => `<li><small>${esc(n)}</small></li>`).join("")}</ul></div>`; })() : ""}
    <div class="grid g3">${m.map((x) => `<div class="card metric"><small>${esc(x.label)}</small><b>${pct(x.value)}</b><div class="bar"><i style="width:${x.value * 100}%"></i></div><small class="muted">${esc(x.detail)}</small></div>`).join("")}</div>
    <div class="card" style="margin-top:14px"><h2>By kind of dictation</h2><table class="resp"><thead><tr><th>Set</th><th>Cases</th>${r.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
      <tbody>${r.by_set.map((s) => `<tr><td><b>${esc(s.set)}</b><br><small class="muted">${esc(s.desc)}</small></td><td>${s.n}</td>${r.columns.map((c) => `<td>${s[c] == null ? "—" : pct(s[c])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
    <div class="card"><h2>Where it fails, and what the product does about it</h2><table class="resp"><thead><tr><th>Failure</th><th>Seen</th><th>Example</th><th>Fallback in the product</th></tr></thead>
      <tbody>${r.failure_modes.map((f) => `<tr><td><b>${esc(f.mode)}</b></td><td>${f.count}</td><td><small>${esc(f.example || "")}</small></td><td><small>${esc(f.fallback)}</small></td></tr>`).join("")}</tbody></table></div>`;
  const rb = await api("/api/robustness").catch(() => null);
  if (rb && rb.after) app.insertAdjacentHTML("beforeend", `<div class="card"><h2>Off-script robustness (adversarial set)</h2><small class="muted">${esc(rb.about)}</small>
    <table class="resp" style="margin-top:8px"><thead><tr><th>Measure</th><th>Before</th><th>After</th></tr></thead><tbody>${rb.rows.map((r) => `<tr><td>${esc(r[0])}</td><td>${esc(r[1])}</td><td><b>${esc(r[2])}</b></td></tr>`).join("")}</tbody></table></div>`);
  app.insertAdjacentHTML("beforeend", await coverageCard());
}

async function adminPage(app) {
  const sample = "name,age,sex,bed,doctor,payer,card\nSyed Imran,61,M,CCU / Bed 3,srinivas,PM-JAY,PMJAY-TS-3321-7710\nRavi Teja,41,M,Ward A / Bed 7,rao,PM-JAY,PMJAY-TS-0001-0000";
  app.innerHTML = `<h1>Admit patients</h1><small>Register one patient, or bring today's admissions in from the hospital system.</small>
  <div class="grid g2" style="margin-top:12px">
    <div class="card"><h2>Register a patient</h2>
      <div class="grid g2"><div class="field"><label for="r_name">Name</label><input id="r_name"></div><div class="field"><label for="r_bed">Bed</label><input id="r_bed" placeholder="Ward A / Bed 7"></div></div>
      <div class="grid g3"><div class="field"><label for="r_age">Age</label><input id="r_age" type="number"></div><div class="field"><label for="r_sex">Gender</label><select id="r_sex"><option>M</option><option>F</option></select></div>
      <div class="field"><label for="r_payer">Payer</label><select id="r_payer"><option>PM-JAY</option><option>Star Health</option><option>HDFC ERGO</option><option>ICICI Lombard</option><option>Niva Bupa</option></select></div></div>
      <div class="grid g2"><div class="field"><label for="r_doc">Treating doctor</label><select id="r_doc">${Object.entries(S.cfg.doctors).map(([k, d]) => `<option value="${k}">${esc(d.doctor)}</option>`).join("")}</select></div>
      <div class="field"><label for="r_card">Card / policy number (if known)</label><input id="r_card"></div></div>
      <button class="btn pri" id="r_go">Register and verify</button></div>
    <div class="card"><h2>Import from HIS</h2><small class="sim">SIMULATED HIS hand-off · CSV export</small>
      <div class="field" style="margin-top:8px"><label for="his">Paste the admissions CSV</label><textarea id="his" rows="6" class="mono">${esc(sample)}</textarea></div>
      <button class="btn" id="his_go">Import</button><div id="his_out"></div></div>
  </div>
  <div class="card"><h2>Demo data</h2><p class="muted">Puts the demo patients back at their starting points (timers restart from now). Your uploads and edits are cleared.</p>${S.admin ? `<button class="btn danger" id="reset">Reset demo</button>` : `<small class="muted">Only the admin login can reset the demo.</small>`}</div>`;
  $("#r_go").onclick = async (e) => {
    const body = { name: $("#r_name").value, age: +$("#r_age").value || 0, sex: $("#r_sex").value, bed: $("#r_bed").value, payer: $("#r_payer").value, doctor: $("#r_doc").value, card_hint: $("#r_card").value };
    if (!body.name.trim() || !body.age) return toast("Name and age are needed.", true);
    const r = await act(e.target, () => api("/api/cases", { body }), "Registered");
    if (r) location.hash = `#/case/${r.id}`;
  };
  $("#his_go").onclick = async (e) => {
    const r = await act(e.target, () => api("/api/his/import", { body: { csv: $("#his").value } }));
    if (r) $("#his_out").innerHTML = `<div class="note ${r.errors.length ? "warn" : "ok"}" style="margin-top:10px">Imported ${r.created.length}: ${r.created.map((id) => `<a href="#/case/${id}">${id}</a>`).join(", ")}${r.errors.length ? `<br>${r.errors.map(esc).join("<br>")}` : ""}</div>`;
  };
  $("#reset") && ($("#reset").onclick = async (e) => { if (!confirm("Reset the demo data?")) return; const r = await act(e.target, () => api("/api/demo/reset", { body: {} }), "Demo reset"); if (r) location.hash = "#/queue"; });
}

function aboutPage(app) {
  setTimeout(async () => { const h = await coverageCard(); if (location.hash.startsWith("#/about")) app.insertAdjacentHTML("beforeend", h); }, 0);
  const rows = [
    ["Beneficiary check (BIS / Aadhaar)", "Demo card registry in the app; verification method is recorded, no real Aadhaar call."],
    ["Send to TMS / payer decisions", "Simulated. You pick the outcome (or let the built-in payer rules decide). References start with SIM-."],
    ["NHCX FHIR bundles", "Generated with NHCX profile names and workflow codes (12/13/15/19) and size checks; not validated, signed or sent."],
    ["PDF packets", "Laid out like the TMS 2.0 forms for copy-entry; not official NHA forms."],
    ["HIS import", "CSV paste stands in for the hospital system feed."],
    ["Patients, doctors, IDs", "All invented. HPR and registration numbers are marked demo."],
    ["Packages and rates", "Real HBP 2022 codes and rates for 13 packages (3 fully modelled). Real deployments load the state's full master."],
    ["Deadlines", "Real NHA / IRDAI rules (48 h pre-auth, 2 h query reply, max 2 queries, claim day 15/45, review 15 days; private 1 h / 3 h). Enhancement day limit is a demo setting."],
    ["Speech to text", "Done by Wispr Flow (or any dictation tool) typing into the boxes. ClaimVoice structures the text."],
    ["AI", S.cfg.ai ? `Hybrid: the rules parser structures every note; ${S.cfg.model} assists with diagnosis wording, Hindi/Telugu words and values the rules missed (only when the words are in the dictation), and splits rounds. The what-to-say checklist always comes from the rules. Offline parser is the fallback.` : "No AI key set, so the offline parser does all structuring and rounds splitting. Set GEMINI_API_KEY or CV_GEMINI_KEY_FILE (Gemini) or OPENAI_API_KEY to switch the AI assist on; it falls back to offline if the AI fails."],
    ["Login and sign-off", "Demo-grade: fixed demo users and passwords, a 4-digit PIN for doctor sign-off. Not Aadhaar eSign, no password reset or lockout."],
    ["Private insurers / TPA", "Policy check, insurer decisions, enhancement approvals, discharge authorisation and settlement (SIM- UTR) are simulated; policy terms are typed by the desk or demo defaults; the patient-share entry is a record only, ClaimVoice takes no money. The IRDAI-format PDF and email drafts are real files you can download or copy. Nothing is emailed."],
    ["Multiple packages", "Real HBP 2.2 rule (surgical packages in one OT session at 100% / 50% / 25%; no medical + surgical; one medical package), applied to the 13 demo packages only."],
    ["SHA exception, resubmission, staged surgery, implants, arbitration", "The workflows are built and audited, but every decision (State Health Agency, payer, arbitration panel) is simulated with SIM- references. Implant ceilings are demo values; giving each later surgery its own 100/50/25 ladder is a labelled assumption; arbitration deadlines are not modelled."],
    ["Cancellations and the 48 h rule", "Registration cancel (TMS 2.2) and pre-auth cancel (TMS 2.4) follow the manual; the TMS / insurer reference is simulated. The 48 h auto-cancel is applied when a case or the queue is opened."],
    ["Nursing charts and alerts", "The nurse's vitals, medicines and notes are dictated, confirmed and charted for real; the TPR chart, drug chart and nursing notes are HBP 2022 / TMS claim documents that are flagged when missing but never block a claim. Flag thresholds and the 4 h vitals / 8 h medicine intervals are demo defaults, not clinical protocol; an alert is a notice to the doctor, never advice."],
    ["Journey, turns and hand-offs", "Computed from each case's real stage, documents, sign-offs and timers. 'Whose turn' for the payer is simulated like every payer response."],
    ["Reimbursement pack", "A checklist and PDF for the patient after a cashless denial. The 30-day filing window is a policy-specific default, not a rule."]
  ];
  app.innerHTML = `<h1>What's real and what's simulated</h1><div class="card" style="margin-top:12px"><table class="resp"><tbody>${rows.map(([a, b]) => `<tr><td><b>${esc(a)}</b></td><td>${esc(b)}</td></tr>`).join("")}</tbody></table></div>
  <div class="card"><h2>Scheme rules in use</h2><ul class="list">${Object.values(S.cfg.scheme.deadlines).map((d) => `<li>${esc(d)}</li>`).join("")}${Object.values(S.cfg.scheme.private).map((d) => `<li>Private: ${esc(d)}</li>`).join("")}</ul></div>`;
}


/* ======================================================================
   VOICE LAYER: AI status chip, command bar, dictation confirm, Try-it panel
   ====================================================================== */
function aiChip() {
  const ai = $("#ai"); if (!ai) return;
  const st = S.ai || { state: S.cfg?.ai ? "on" : "off", label: S.cfg?.ai ? "AI assist on" : "AI off · rules only" };
  ai.className = "chip " + ({ on: "ok", offline: "warn", off: "" }[st.state] || "");
  ai.innerHTML = `<span class="dot"></span>${esc(st.label)}`;
  ai.title = (st.why || "") + (st.model ? ` (${st.model})` : "");
}
setInterval(async () => { if (!S.user) return; try { const r = await fetch("/api/ai/status"); if (r.ok) { S.ai = await r.json(); aiChip(); } } catch { S.ai = { state: "offline", label: "Server unreachable", why: "Can't reach the ClaimVoice server." }; aiChip(); } }, 20000);

function modal(html, { wide = false } = {}) {
  return new Promise((resolve) => {
    const d = $("#dlg"), body = $("#dlgBody");
    body.innerHTML = html; d.classList.toggle("wide", wide);
    const done = (v) => { d.close(); resolve(v); };
    $$("[data-v]", body).forEach((b) => (b.onclick = (e) => { e.preventDefault(); done(b.dataset.v); }));
    body.onsubmit = (e) => { e.preventDefault(); done("ok"); };
    d.oncancel = () => resolve(null);
    d.showModal();
    const f = $("[autofocus]", body) || $("input,textarea", body); if (f) setTimeout(() => f.focus(), 30);
  });
}

/* Dictation boxes on the desk: a "Structure & check" button, and a confirm step before the action that uses them. */
const VOICE_KIND_LABEL = { reason: "reason", resubmission: "resubmission reason", justification: "justification", grounds: "arbitration grounds", late: "late-claim reason", note: "note" };
function enhanceVoice(root) {
  $$("textarea[data-voice]", root).forEach((ta) => {
    if (ta.dataset.vx) return; ta.dataset.vx = "1";
    ta.addEventListener("input", () => { S.drafts[ta.id] = ta.value; delete ta.dataset.ok; });
    const b = document.createElement("button"); b.type = "button"; b.className = "btn ghost sm vbtn"; b.textContent = "🎙 Structure & check";
    b.onclick = () => voiceConfirm(ta, ta.dataset.voice, false);
    ta.insertAdjacentElement("afterend", b);
  });
}
async function voiceConfirm(ta, kind, forAction = true) {
  let r;
  try { r = await api("/api/structure", { body: { kind, text: ta.value } }); }
  catch (e) { toast("Couldn't structure (" + e.message + "). Your words are kept as they are.", true); return true; }
  const items = r.items.map(([k, v]) => `<div>${esc(k)}</div><div>${esc(v)}</div>`).join("");
  const v = await modal(`<h2>Check the ${esc(VOICE_KIND_LABEL[kind] || kind)} before it's saved</h2>
    <small class="muted">You said: “${esc((r.original || "").slice(0, 400))}”</small>
    ${items ? `<div class="kv" style="margin-top:10px">${items}</div>` : ""}
    ${r.warnings.map((w) => `<div class="note warn" style="margin-top:8px">${esc(w)}</div>`).join("")}
    <label style="margin-top:10px">Tidied text (edit if needed)</label><textarea id="vc_text" class="dict short" rows="3">${esc(r.text)}</textarea>
    <div class="row" style="margin-top:12px;justify-content:flex-end"><button class="btn" data-v="cancel">Cancel</button><button class="btn" data-v="keep">Keep my words</button>
    <button class="btn pri" data-v="use" autofocus>${forAction ? "Use this and continue" : "Use this"}</button></div>`);
  if (v === "use") { ta.value = $("#vc_text").value; S.drafts[ta.id] = ta.value; }
  if (v === "use" || v === "keep") { ta.dataset.ok = ta.value; return true; }
  return false;
}
async function guardVoice(btn) {
  const card = btn.closest(".card") || document;
  for (const ta of $$("textarea[data-voice]", card)) {
    if (ta.id === "act_note") continue;
    if (ta.value.trim() && ta.dataset.ok !== ta.value) { if (!(await voiceConfirm(ta, ta.dataset.voice))) return false; }
  }
  return true;
}

/* Command bar: always visible; Ctrl/Cmd+K or "/" to focus; Wispr Flow types the command, Enter runs it. */
function cmdSay(msg, bad = false, ms = 0) {
  const o = $("#cmdout"); o.innerHTML = msg; o.className = "cmdout" + (bad ? " bad" : ""); o.hidden = false;
  clearTimeout(o._h); o._h = setTimeout(() => (o.hidden = true), ms || (bad ? 9000 : 5000));
}
document.addEventListener("keydown", (e) => {
  const tag = (document.activeElement?.tagName || "").toLowerCase();
  if (((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") || (e.key === "/" && !["input", "textarea", "select"].includes(tag))) {
    if (!S.user) return; e.preventDefault(); $("#cmd").focus(); $("#cmd").select();
  }
});
function caseRoute(id, tab) {
  if (S.role === "nurse") return `#/n/${id}`;
  if (S.role === "doctor") {
    const m = { preauth: "admission", queries: "query", treatment: "note", discharge: "discharge", review: "review" }[tab];
    return `#/p/${id}${m ? "/" + m : ""}`;
  }
  return `#/case/${id}/${tab || "overview"}`;
}
function currentCaseId() { const h = location.hash.split("/"); return (h[1] === "case" || h[1] === "p") ? h[2] : null; }
function nav(hash, after) { S.after = after || null; if (location.hash === hash) render(); else location.hash = hash; }
function focusDict(sel, text) {
  const t = $(sel); if (!t) return false;
  if (text) { t.value = text; t.dispatchEvent(new Event("input")); }
  t.focus(); t.scrollIntoView({ block: "center" }); return true;
}
const SEND_TARGET = { preauth: ["preauth", "#pa_send"], query: ["queries", "#q_send"], enhancement: ["treatment", "#enh_send"], discharge: ["discharge", "#dis_send"],
  claim: ["discharge", "#cl_send"], review: ["review", "#rev_send"], final_bill: ["cashless", "#fb_send"], resubmission: ["special", "#sp_rsend"] };
async function runCommand(text) {
  let r;
  try { r = await api("/api/command", { body: { text, route: location.hash, case_id: currentCaseId() } }); }
  catch (e) { cmdSay(esc(e.message) + " · use the menus as usual.", true); return; }
  const corr = (r.corrections || []).map((c) => `<br><small>Doctor said: “${esc(c.said)}” → ${esc(c.to)}</small>`).join("");
  const say = (bad = false) => cmdSay(esc(r.say || "") + (r.engine === "ai" ? ' <small class="muted">(AI)</small>' : "") + corr, bad);
  const id = r.case_id;
  if (r.intent === "ask" && r.answer) return askCard(r.answer);
  if (r.intent === "unknown" && r.chips) return missCard(r);
  switch (r.intent) {
    case "open_case": say(); return nav(caseRoute(id));
    case "start_rounds": say(); return nav("#/rounds", () => focusDict("#rounds"));
    case "start_sweep": say(); return nav("#/sweep", () => focusDict("#sweep_text"));
    case "next_task": return nextTaskNav(r.items);
    case "chart": say(); return nav(`#/n/${id}`, () => { const t = $("#n_text"); if (t) { t.value = r.text || ""; S.drafts.n_text = t.value; if (t.value.trim()) $("#n_parse").click(); } });
    case "next_patient": case "prev_patient": {
      const list = S.list || []; if (!list.length) { cmdSay("Open your patient list first (say “my patients” or “go to queue”).", true); return; }
      const i = list.indexOf(currentCaseId()); const j = r.intent === "next_patient" ? (i + 1) % list.length : (i <= 0 ? list.length - 1 : i - 1);
      say(); return nav(caseRoute(list[j]));
    }
    case "go":
      say();
      if (r.page === "try") return tryPanel(true);
      if (r.tab && (id || currentCaseId())) return nav(caseRoute(id || currentCaseId(), r.tab));
      if (r.page) return nav({ queue: homeHash(), patients: homeHash(), waiting: homeHash(), sweep: "#/sweep", rounds: "#/rounds", evals: "#/evals", about: "#/about", admin: "#/admin" }[r.page]);
      return cmdSay("Open a patient first, then say the tab.", true);
    case "reply_query": say();
      return nav(caseRoute(id, "queries"), () => { if (!focusDict("textarea[id^=qr_]", r.text)) toast("No open query box on this page.", true); });
    case "extend_stay": say();
      return nav(S.role === "doctor" ? `#/p/${id}/enhancement` : caseRoute(id, "treatment"), () => {
        if (r.days && $("#enh_days")) $("#enh_days").value = r.days;
        focusDict("#tab textarea.dict, #mode textarea.dict", S.role === "doctor" && r.days ? `${r.days} more days because ` : "");
        if (r.days) cmdSay(`${r.days} extra days filled in. Now say why (SpO2, CRP, fever…).`);
      });
    case "mark_discharged":
      say();
      if (S.role === "doctor") return nav(`#/p/${id}/discharge`, () => focusDict("#mode textarea.dict"));
      return nav(caseRoute(id, "discharge"), async () => {
        const b = $("#dis_send"); if (!b || b.disabled) { toast("Discharge can't be updated yet: draft the summary (doctor) and get it signed first. The checklist below says what's missing.", true); return; }
        if (await modal(`<h2>Update discharge for ${esc(r.patient)}?</h2><p>This sends the discharge update to TMS / the insurer (SIMULATED).</p><div class="row" style="justify-content:flex-end"><button class="btn" data-v="no">Cancel</button><button class="btn pri" data-v="yes" autofocus>Update discharge</button></div>`) === "yes") b.click();
      });
    case "send": case "mark_ready": {
      const [tab, sel] = r.intent === "mark_ready" ? ["preauth", "#ready"] : (SEND_TARGET[r.target] || [null, null]);
      if (S.role === "nurse") { cmdSay("Nurses can chart vitals and medicines, but can't send anything to the payer or sign off. Ask the doctor or the desk for this step.", true); return; }
      if (S.role === "doctor") { cmdSay("Sending is done by the desk. Your part is the dictation and the sign-off (say “approve and sign”).", true); return; }
      say();
      const go = async () => {
        const b = sel ? $(sel) : $("#tab .btn.pri[id$=send]");
        if (!b) { toast("Nothing to send on this tab right now. The next step above says what's needed.", true); return; }
        if (b.disabled) { toast("Not ready to send yet: see the blockers listed on this tab.", true); return; }
        if (await modal(`<h2>${esc(b.textContent.trim())} · ${esc(r.patient || "")}?</h2><p>The payer side is SIMULATED.</p><div class="row" style="justify-content:flex-end"><button class="btn" data-v="no">Cancel</button><button class="btn pri" data-v="yes" autofocus>Yes, go ahead</button></div>`) === "yes") b.click();
      };
      return tab ? nav(caseRoute(id, tab), go) : go();
    }
    case "approve_sign": {
      if (S.role !== "doctor") { cmdSay("Only the treating doctor signs off. Ask the doctor to say “approve and sign” on their login.", true); return; }
      const v = await api(`/api/cases/${id}`).catch(() => null); if (!v) return cmdSay("Couldn't open that case.", true);
      const order = ["resubmission", "preauth", "enhancement", "discharge"];
      const kind = order.find((k) => v.signoff && v.signoff[k] === null && (k !== "preauth" || v.case.preauth));
      if (!kind) { cmdSay(`Nothing waiting for your signature on ${esc(v.patient.name)}.`); return nav(caseRoute(id)); }
      if (v.patient.doctor_key !== S.user.doctor_key) { cmdSay(`${esc(v.patient.name)} is under ${esc(v.patient.doctor)}; only the treating doctor signs.`, true); return; }
      const ok = await modal(`<h2>Sign the ${esc(SO_LABEL[kind])} · ${esc(v.patient.name)}</h2><small class="muted">You confirm the draft is what you dictated and clinically correct. Demo-grade e-sign.</small>
        <div class="kv" style="margin-top:10px"><div>Name</div><div>${esc(S.user.name)}</div><div>Registration no.</div><div><input id="vs_reg" value="${esc(S.user.reg_no || "")}"></div></div>
        <label style="margin-top:10px">PIN</label><input id="vs_pin" type="password" inputmode="numeric" maxlength="6" autocomplete="off" autofocus style="width:140px">
        <div class="row" style="margin-top:12px;justify-content:flex-end"><button class="btn" data-v="no">Cancel</button><button class="btn pri" data-v="ok">Sign off</button></div>`);
      if (ok !== "ok") return;
      const res = await act(null, () => api(`/api/cases/${id}/signoff`, { body: { kind, name: S.user.name, reg_no: $("#vs_reg").value, pin: $("#vs_pin").value } }), "Signed off · desk notified");
      if (res) nav(caseRoute(id));
      return;
    }
    case "pending": { say(); return showWaiting(r.items); }
    case "undo":
      if (S.role !== "doctor") { cmdSay("Undo reverts the doctor's last rounds save. On the desk, each step has its own cancel/withdraw under More actions.", true); return; }
      if (await modal(`<h2>Undo the last rounds save?</h2><p>Notes, drafts and stage changes from that save are reverted (audited).</p><div class="row" style="justify-content:flex-end"><button class="btn" data-v="no">Cancel</button><button class="btn pri" data-v="yes" autofocus>Undo</button></div>`) === "yes") {
        const u = await act(null, () => api("/api/rounds/undo", { body: { at: Date.now() } }), (x) => `Undone: ${x.undone.join(", ")}`); if (u) render();
      }
      return;
    case "add_note":
      if (!r.text) { say(); return nav(S.role === "doctor" ? `#/p/${id}/note` : caseRoute(id), () => focusDict(S.role === "doctor" ? "#mode textarea.dict" : "#act_note")); }
      if (S.role === "doctor") {
        const ta = document.createElement("textarea"); ta.value = r.text;
        if (!(await voiceConfirm(ta, "note"))) return;
        const n = await act(null, () => api(`/api/cases/${id}/notes`, { body: { text: ta.value } }), `Note saved for ${r.patient}`); if (n) nav(caseRoute(id));
      } else {
        const ta = document.createElement("textarea"); ta.value = r.text;
        if (!(await voiceConfirm(ta, "note"))) return;
        const n = await act(null, () => api(`/api/cases/${id}/action-note`, { body: { text: ta.value, action: "command bar" } }), `Note saved for ${r.patient}`); if (n) nav(caseRoute(id, "audit"));
      }
      return;
    case "help": return helpDialog(r.examples);
    case "logout": $("#logout")?.click(); return;
    default: say(true);
  }
}
async function helpDialog(examples) {
  if (!examples) examples = (await api("/api/commands").catch(() => ({ examples: [] }))).examples;
  await modal(`<h2>What you can say</h2><p class="purpose">ⓘ Command bar help: short spoken or typed commands that open a patient, list your tasks or start a step. Anything that changes a claim asks first.</p><small class="muted">Click the command bar (or press Ctrl+K), dictate with Wispr Flow, press Enter. English, Hinglish and Telugu-English all work. Anything that changes a claim asks first; sign-off asks for the PIN.</small>
    <table class="resp" style="margin-top:10px"><tbody>${examples.map(([a, b]) => `<tr><td><b>${esc(a)}</b></td><td><small>${esc(b)}</small></td></tr>`).join("")}</tbody></table>
    <div class="row" style="justify-content:flex-end;margin-top:10px"><button class="btn pri" data-v="ok" autofocus>Got it</button></div>`, { wide: true });
}
function wireCmdBar() {
  const i = $("#cmd"); if (!i || i.dataset.w) return; i.dataset.w = "1";
  const go = async () => { const t = i.value.trim(); if (!t) { helpDialog(); return; } $("#cmdgo").classList.add("busy"); try { await runCommand(t); } finally { $("#cmdgo").classList.remove("busy"); } i.value = ""; i.blur(); };
  i.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); go(); } if (e.key === "Escape") i.blur(); });
  $("#cmdgo").onclick = go;
  $("#trybtn").onclick = () => tryPanel(true);
}

/* In-app "Try it yourself" panel: a mentor can use the app without a walkthrough. */
const TRY = {
  doctor: [
    ["Dictate a round", "Rounds → Use sample (or dictate your own, Hinglish fine) → Split → check the colour per patient → Save all.", "#/rounds"],
    ["Correct yourself", "In any box say e.g. “pulse 88, no wait, 118”. The draft uses 118 and shows “Doctor said …”.", null],
    ["Sign with your voice", "Command bar: “approve and sign bed 12” → PIN 1234.", null],
    ["Use the command bar", "Ctrl+K, then “what's pending today”, “open bed 9”, “next patient”, “undo”.", null],
    ["Extend a stay", "“extend stay for bed 9 by 2 days”, then dictate why (SpO2, CRP).", null],
  ],
  nurse: [
    ["Chart a whole ward in one go", "Bedside sweep → Use sample → Split by bed and read → check each bed → Save. English, Hinglish and Telugu-English work.", "#/sweep"],
    ["Correct yourself", "Say “pulse 88, no wait, 98”. The chart uses 98 and shows “You said …”.", null],
    ["Raise an alert for the doctor", "Chart SpO2 90 or temp 102: the entry saves and the doctor sees an alert (an alert only, never advice).", "#/sweep"],
    ["Command bar", "Ctrl+K, then “what's waiting on me”, “next task”, “chart bed 4: temp 99 pulse 88”, “start sweep”.", null],
    ["Try to sign something", "Nurses can chart but cannot sign off or send anything to the payer: the app says so in plain words.", null],
  ],
  desk: [
    ["See every deadline", "Desk queue: ordered by the nearest deadline (48 h, 2 h query, day 15/45). Say “what's pending today”.", "#/queue"],
    ["Fix and send a pre-auth", "Lakshmi Devi → Overview (fix the name) → Documents (upload any image) → Pre-auth → Mark ready → Send (simulated).", "#/case/c1/overview"],
    ["Answer a query by voice", "Command bar: “reply to query for Syed Imran: ECG attached, troponin positive” → Draft reply → Send.", null],
    ["Dictate a reason", "More actions on any case: dictate a cancel reason → it is structured and you confirm before anything is saved.", null],
    ["Private insurer", "Anjali Sharma → Cashless · TPA → draft the email reply to the TPA query.", "#/case/c9/cashless"],
    ["Break it", "Empty boxes, nonsense, double-clicks, AI unplugged: every step answers with a sentence and a manual way through.", null],
  ],
};
function tryPanel(open) {
  let p = $("#trypanel");
  if (!p) { p = document.createElement("aside"); p.id = "trypanel"; p.className = "trypanel"; document.body.appendChild(p); }
  if (!open) { p.hidden = true; return; }
  const steps = TRY[S.role] || TRY.desk;
  const done = JSON.parse(localStorage.getItem("cv_try_" + S.role) || "[]");
  const sdone = JSON.parse(localStorage.getItem("cv_story") || "[]");
  const who = { doctor: "a doctor (phone-sized works best)", nurse: "the ward nurse (phone-sized works best)", desk: "the insurance desk" }[S.role];
  p.innerHTML = `<div class="row between"><h2 style="margin:0">Try it yourself</h2><button class="btn ghost sm" id="try_x">Close</button></div>
    <small class="muted">Logged in as ${who}. Demo data; every payer response is SIMULATED. Switch user with Log out (dr.rao / sister.lakshmi / swathi / admin, password demo123, PIN 1234).</small>
    <details class="story" open><summary><b>One patient, start to finish (6 steps, 4 logins)</b></summary>
    <ol class="trylist">${STORY.map(([role, user, t, d, href], i) => `<li class="${sdone.includes(i) ? "done" : ""}"><label><input type="checkbox" data-s="${i}" ${sdone.includes(i) ? "checked" : ""}> <b>${esc(t)}</b></label> <span class="chip t-${role}">${esc(user)}</span><div><small>${esc(d)}</small>${role === S.role || S.admin ? ` <a href="${href}">Go →</a>` : ""}</div></li>`).join("")}</ol></details>
    <h3 style="margin-top:12px">Tips for this role</h3>
    <ol class="trylist">${steps.map(([t, d, href], i) => `<li class="${done.includes(i) ? "done" : ""}"><label><input type="checkbox" data-t="${i}" ${done.includes(i) ? "checked" : ""}> <b>${esc(t)}</b></label><div><small>${esc(d)}</small>${href ? ` <a href="${href}">Go →</a>` : ""}</div></li>`).join("")}</ol>
    <div class="row"><button class="btn sm" id="try_help">All voice commands</button><button class="btn sm" id="try_reset" ${S.admin ? "" : "hidden"}>Reset demo</button></div>`;
  p.hidden = false;
  $$("[data-s]", p).forEach((c) => (c.onchange = () => { const s2 = new Set(JSON.parse(localStorage.getItem("cv_story") || "[]")); c.checked ? s2.add(+c.dataset.s) : s2.delete(+c.dataset.s); localStorage.setItem("cv_story", JSON.stringify([...s2])); c.closest("li").classList.toggle("done", c.checked); }));
  $("#try_x").onclick = () => tryPanel(false);
  $("#try_help").onclick = () => helpDialog();
  $("#try_reset") && ($("#try_reset").onclick = async (e) => { const r = await act(e.target, () => api("/api/demo/reset", { body: {} }), "Demo reset"); if (r) render(); });
  $$("[data-t]", p).forEach((c) => (c.onchange = () => { const s2 = new Set(JSON.parse(localStorage.getItem("cv_try_" + S.role) || "[]")); c.checked ? s2.add(+c.dataset.t) : s2.delete(+c.dataset.t); localStorage.setItem("cv_try_" + S.role, JSON.stringify([...s2])); c.closest("li").classList.toggle("done", c.checked); }));
}
async function coverageCard() {
  const c = await api("/api/voice-coverage").catch(() => null); if (!c) return "";
  return `<div class="card"><h2>Voice coverage: ${c.pct}% of core steps (${c.voice} of ${c.total})</h2><small class="muted">${esc(c.method)} Doctor ${c.by_role.doctor.pct}% · nurse ${c.by_role.nurse.pct}% · desk ${c.by_role.desk.pct}%.</small>
    <table class="resp" style="margin-top:8px"><thead><tr><th>Role</th><th>Step</th><th>How</th><th>Evidence</th></tr></thead><tbody>${c.steps.map((s) => `<tr><td>${esc(s.role)}</td><td>${esc(s.step)}</td><td><span class="chip ${s.how === "manual" ? "" : "ok"}">${esc(s.how)}</span></td><td><small>${esc(s.evidence)}</small></td></tr>`).join("")}</tbody></table></div>`;
}

/* ---------- boot ---------- */
async function start() {
  S.cfg = await api("/api/config");
  wireCmdBar();
  if (!location.hash || location.hash === "#/") location.hash = homeHash();
  render();
}
(async function boot() {
  const app = $("#app");
  app.innerHTML = loading();
  const r = await fetch("/api/session").catch(() => null);
  if (!r) { app.innerHTML = errorCard("Can't reach the ClaimVoice server. Check the connection and try again."); setTimeout(boot, 4000); return; }
  if (r.status === 401) return loginPage();
  setUser((await r.json()).user);
  try { await start(); } catch (e) { if (S.user) app.innerHTML = errorCard(e.message); }
})();
