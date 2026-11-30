/* ClaimVoice front end: vanilla JS, no build step. */
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const app = $("#app");
let CONFIG = null;

const LANGS = [
  { code: "en-IN", label: "English (India)" },
  { code: "hi-IN", label: "Hindi + English" },
  { code: "te-IN", label: "Telugu + English" },
];
const MIC_SVG = '<svg viewBox="0 0 24 24"><path fill="currentColor" d="M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3Zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2Z"/></svg>';
const ORDER = ["diagnosis", "icd10", "history", "vitals", "labs", "procedure", "room_type", "los_days", "estimated_cost", "justification", "medications"];
const VLABEL = { bp: "BP", pulse: "Pulse", spo2: "SpO2", temp: "Temp", rr: "RR" };
const LLABEL = { blood_sugar: "Blood sugar", ketones: "Ketones", platelets: "Platelets", hb: "Hb", wbc: "WBC", creatinine: "Creatinine", crp: "CRP", hba1c: "HbA1c", ns1: "NS1/IgM", troponin: "Troponin", ecg: "ECG", usg: "USG", xray: "Chest X-ray", widal: "Widal", malaria: "Malaria test" };

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts, body: opts.body ? JSON.stringify(opts.body) : undefined });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `Request failed (${r.status})`);
  return data;
}
function toast(msg) {
  const t = document.createElement("div"); t.className = "toast"; t.textContent = msg;
  document.body.appendChild(t); setTimeout(() => t.remove(), 2600);
}
const payerBadge = (p) => `<span class="badge ${p === "PM-JAY" ? "b-pmjay" : p === "Star Health" ? "b-star" : "b-hdfc"}">${esc(p)}</span>`;
const statusChip = (s) => {
  const cls = /sent|Discharge/.test(s) ? "sent" : /Ready/.test(s) ? "ready" : /Needs/.test(s) ? "need" : "";
  return `<span class="st ${cls}">${esc(s)}</span>`;
};

/* ---------------- Speech (Web Speech API) ---------------- */
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const speech = { rec: null, on: false, lang: localStorage.getItem("cv-mic-lang") || "hi-IN", target: null, onInterim: null, onState: null };
function startMic() {
  if (!SR) { toast("Browser mic needs Chrome or Edge. Dictate into the box with Wispr Flow instead."); return; }
  speech.rec = new SR();
  speech.rec.lang = speech.lang; speech.rec.continuous = true; speech.rec.interimResults = true;
  speech.rec.onresult = (e) => {
    let interim = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const res = e.results[i];
      if (res.isFinal) {
        const ta = speech.target; if (!ta) continue;
        const t = res[0].transcript.trim();
        ta.value = (ta.value && !/\s$/.test(ta.value) ? ta.value + " " : ta.value) + t;
        ta.dispatchEvent(new Event("input"));
      } else interim += res[0].transcript;
    }
    speech.onInterim && speech.onInterim(interim);
  };
  speech.rec.onerror = (e) => {
    if (e.error === "not-allowed") { toast("Microphone permission was blocked."); stopMic(); }
    else if (e.error !== "no-speech" && e.error !== "aborted") toast(`Speech error: ${e.error}`);
  };
  speech.rec.onend = () => { if (speech.on) { try { speech.rec.start(); } catch (_) {} } else speech.onState && speech.onState(false); };
  speech.on = true; speech.rec.start(); speech.onState && speech.onState(true);
}
function stopMic() { speech.on = false; try { speech.rec && speech.rec.stop(); } catch (_) {} speech.onInterim && speech.onInterim(""); speech.onState && speech.onState(false); }

/* ---------------- Router ---------------- */
window.addEventListener("hashchange", route);
async function route() {
  stopMic();
  const m = location.hash.match(/^#\/patient\/(\w+)/);
  try { if (m) await renderPatient(m[1]); else await renderWard(); }
  catch (e) { app.innerHTML = `<div class="card empty">Something went wrong: ${esc(e.message)}</div>`; }
  window.scrollTo(0, 0);
}

/* ---------------- Ward list ---------------- */
async function renderWard() {
  const pts = await api("/api/patients");
  app.innerHTML = `
    <h1>Today's admissions</h1>
    <p class="sub">Pick a patient, speak the clinical picture once, and ClaimVoice drafts the cashless pre-auth with everything the insurer will ask for.</p>
    <div class="steps">
      <div class="step"><b>Speak once</b>Doctor dictates with Wispr Flow in Hinglish or Telugu-English, guided by a "Say these" checklist. Browser mic as a one-language fallback.</div>
      <div class="step"><b>1 · Pre-auth</b>Approval request at admission: fields filled with confidence colours, gaps and red flags caught, desk approves.</div>
      <div class="step"><b>2 · Query / enhancement</b>Spoken reply when the insurer asks for more, or more days, ICU or cost are needed.</div>
      <div class="step"><b>3 · Discharge + final bill</b>Discharge summary that goes with the final bill to settle the claim.</div>
    </div>
    <div class="grid">${pts.map((p) => `
      <a class="card pt" href="#/patient/${p.id}" aria-label="Open ${esc(p.name)}">
        <div class="row between"><strong>${esc(p.name)}</strong>${payerBadge(p.payer)}</div>
        <div class="muted">${p.age}${p.sex} · ${esc(p.bed)}</div>
        <div>${esc(p.complaint)}</div>
        <div class="row between"><span class="muted">${esc(p.doctor)}</span>${statusChip(p.status)}</div>
      </a>`).join("")}
    </div>`;
}

/* ---------------- Patient screen ---------------- */
const STAGES = {
  preauth: { n: 1, tab: "Pre-auth", go: "Structure it",
    explain: (p) => `<b>Stage 1 · Pre-authorisation.</b> The approval request sent at admission to ${p.payer === "PM-JAY" ? "the PM-JAY reviewer (via the Arogyamitra desk and scheme portal)" : `${esc(p.payer)} or its TPA`}. Your dictation fills it.`,
    placeholder: "Click here, hold Fn (Wispr Flow) and speak the case, e.g. \"54 saal ki female, sugar bahut high, GRBS 486, vomiting since 2 days…\"" },
  query: { n: 2, tab: "Query / enhancement", go: "Draft reply",
    explain: (p) => `<b>Stage 2 · Query or enhancement.</b> When the ${p.payer === "PM-JAY" ? "PM-JAY reviewer" : "insurer or TPA"} asks for more information, or the stay needs more days, ICU or a higher estimate. Your spoken reply goes back to them.`,
    placeholder: "Click here, hold Fn and answer the query, e.g. \"ICU needed because patient drowsy, ketones positive, report attached…\"" },
  discharge: { n: 3, tab: "Discharge + final bill", go: "Draft discharge summary",
    explain: (p) => `<b>Stage 3 · Discharge summary + final bill.</b> Needed to settle the claim: the ${p.payer === "PM-JAY" ? "PM-JAY scheme" : "insurer or TPA"} receives this summary with the hospital's final bill (the bill comes from your billing system).`,
    placeholder: "Click here, hold Fn and speak the hospital course, condition, discharge medicines and follow-up…" },
};
const view = { mode: "preauth", item: null };
let guideTimer = null;

async function renderPatient(pid) {
  const p = await api(`/api/patients/${pid}`);
  currentPatient = p;
  view.mode = "preauth"; view.item = null;
  app.innerHTML = `
    <a class="back noprint" href="#/">← Ward list</a>
    <div class="ptbar">
      <div><h1>${esc(p.name)} <span class="muted" style="font-weight:400">${p.age}${p.sex}</span></h1>
        <div class="row muted">${payerBadge(p.payer)} <span>${esc(p.policy)}</span> · <span>${esc(p.bed)}</span> · <span>${esc(p.doctor)}</span>${p.suspected_label ? ` · <span>${esc(p.suspected_label)}</span>` : ""}</div></div>
      <div id="status">${statusChip(p.case.status)}</div>
    </div>
    <div class="journey noprint" role="tablist" aria-label="Claim journey">
      <span class="jlabel">Claim journey</span>
      ${Object.entries(STAGES).map(([k, s]) => `<button class="stage ${k === "preauth" ? "on" : ""}" data-mode="${k}" role="tab"><i>${s.n}</i>${s.tab}</button>`).join('<span class="arrow">→</span>')}
    </div>
    <div class="layout">
      <section class="dictate-col">
        <div class="card dictate" aria-label="Dictation">
          <div class="explain" id="explain">${STAGES.preauth.explain(p)}</div>
          <div id="itembar"></div>
          <label for="dict" class="wlabel"><span class="wbadge">Wispr Flow</span> Dictate here: Hinglish and Telugu-English supported</label>
          <textarea id="dict" placeholder="${esc(STAGES.preauth.placeholder)}"></textarea>
          <div class="interim" id="interim"></div>
          <button class="btn primary big" id="go">Structure it</button>
          <div class="row" style="margin-top:6px">
            <button class="btn ghost" id="sample">Load sample dictation</button>
            <button class="btn ghost" id="clear">Clear</button>
          </div>
          <div class="fallback">
            <div class="row between"><strong>No Wispr Flow? Use the browser mic</strong>
              <button class="mic small" id="mic" aria-label="Start browser mic">${MIC_SVG}</button></div>
            <div class="langs" role="group" aria-label="Mic language"><span class="muted">Mic language:</span>
              ${LANGS.map((l) => `<button class="lang ${l.code === speech.lang ? "on" : ""}" data-lang="${l.code}">${l.label}</button>`).join("")}
            </div>
            <div class="micstate" id="micstate">${SR ? "The browser mic hears one language at a time. Hindi + English and Telugu + English modes usually still catch English medical words. For true mixed speech, use Wispr Flow." : "Browser mic needs Chrome or Edge. Use Wispr Flow in the box above."}</div>
          </div>
        </div>
      </section>
      <section class="out-col">
        <div class="card guide" id="guide" aria-live="polite"></div>
        <div id="out"></div>
      </section>
    </div>`;

  const ta = $("#dict"), mic = $("#mic");
  speech.target = ta;
  speech.onInterim = (t) => { const el = $("#interim"); if (el) el.textContent = t; };
  const idleNote = $("#micstate").textContent;
  speech.onState = (on) => {
    mic.classList.toggle("live", on);
    $("#micstate").textContent = on ? `Listening in ${LANGS.find((l) => l.code === speech.lang).label}… tap the mic to stop` : idleNote;
  };
  mic.onclick = () => (speech.on ? stopMic() : startMic());
  app.querySelectorAll(".lang").forEach((b) => (b.onclick = () => {
    speech.lang = b.dataset.lang; localStorage.setItem("cv-mic-lang", speech.lang);
    app.querySelectorAll(".lang").forEach((x) => x.classList.toggle("on", x === b));
    if (speech.on) { stopMic(); startMic(); }
  }));
  app.querySelectorAll(".stage").forEach((b) => (b.onclick = () => setMode(p, b.dataset.mode)));
  ta.addEventListener("input", () => { clearTimeout(guideTimer); guideTimer = setTimeout(() => refreshGuide(p), 350); });
  $("#sample").onclick = () => {
    ta.value = view.mode === "preauth" ? p.sample : view.mode === "query" ? (p.query_reply_sample || "Admission needed because symptoms are not settling with oral treatment. Reports attached. Requesting 1 more day.")
      : (p.discharge_sample || "Patient improved and stable. Treated with IV fluids. Discharge on paracetamol 650 as needed. Follow up after 5 days in OPD.");
    ta.dispatchEvent(new Event("input"));
  };
  $("#clear").onclick = () => { ta.value = ""; ta.dispatchEvent(new Event("input")); };
  $("#go").onclick = async () => {
    const text = ta.value.trim();
    if (!text) { toast("Dictate into the box first (Wispr Flow or the browser mic)."); return; }
    stopMic();
    const btn = $("#go"); const label = btn.textContent; btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Working…';
    try {
      if (view.mode === "discharge") p.case = await api(`/api/patients/${p.id}/discharge`, { method: "POST", body: { text } });
      else if (view.mode === "query") p.case = await api(`/api/patients/${p.id}/query`, { method: "POST", body: { text, query: $("#qtext")?.value || p.sample_query } });
      else {
        p.case = await api(`/api/patients/${p.id}/structure`, { method: "POST", body: { text, lang: speech.lang, item: view.item?.key || null } });
        if (view.item) toast(`Added: ${view.item.label}`);
        view.item = null; renderItemBar();
      }
      ta.value = ""; refreshGuide(p);
      renderOut(p);
    } catch (e) { toast(e.message); }
    finally { btn.disabled = false; btn.textContent = label; }
  };
  refreshGuide(p);
  renderOut(p);
}

function setMode(p, mode) {
  view.mode = mode; view.item = null; stopMic();
  app.querySelectorAll(".stage").forEach((x) => x.classList.toggle("on", x.dataset.mode === mode));
  $("#explain").innerHTML = STAGES[mode].explain(p);
  $("#go").textContent = STAGES[mode].go;
  $("#dict").placeholder = STAGES[mode].placeholder;
  $("#dict").value = ""; renderItemBar(); refreshGuide(p); renderOut(p);
}

async function refreshGuide(p) {
  const el = $("#guide"); if (!el) return;
  if (view.item) { el.innerHTML = `<h3>Say just this</h3><p class="muted">${esc(view.item.label)}, e.g. "${esc(exampleFor(view.item.key))}"</p>`; return; }
  const typed = $("#dict")?.value || "";
  const c = p.case || {};
  const base = view.mode === "preauth" ? c.draft?.text : view.mode === "query" ? c.query?.text : c.discharge?.text;
  const text = [base, typed].filter(Boolean).join(" ");
  let g;
  try { g = await api(`/api/patients/${p.id}/guide`, { method: "POST", body: { text, stage: view.mode } }); } catch (_) { return; }
  const pct = g.total ? Math.round((g.covered / g.total) * 100) : 0;
  const compact = base && !typed.trim();
  el.innerHTML = compact ? `<details><summary class="row between" style="cursor:pointer"><strong>${esc(g.title)}</strong><span class="gcount ${g.covered === g.total ? "full" : ""}">${g.covered}/${g.total} covered</span></summary><ul class="gl" style="margin-top:8px">${g.items.map((i) => `<li class="${i.done ? "done" : ""}"><span class="tick">${i.done ? "✓" : ""}</span><span><b>${esc(i.label)}</b></span></li>`).join("")}</ul></details>` : `
    <div class="row between"><h3 style="margin:0">${esc(g.title)}</h3><span class="gcount ${g.covered === g.total ? "full" : ""}">${g.covered}/${g.total}</span></div>
    ${g.subtitle ? `<div class="muted" style="margin:2px 0 6px">${esc(g.subtitle)}: what the reviewer will look for</div>` : ""}
    <div class="gbar"><span style="width:${pct}%"></span></div>
    <ul class="gl">${g.items.map((i) => `
      <li class="${i.done ? "done" : ""} ${i.required ? "" : "opt"}">
        <span class="tick" aria-hidden="true">${i.done ? "✓" : ""}</span>
        <span><b>${esc(i.label)}</b>${i.evidence ? ' <em class="ev">evidence</em>' : ""}${i.required ? "" : ' <em class="ev">if relevant</em>'}${!i.done && i.example ? `<small>e.g. "${esc(i.example)}"</small>` : ""}</span>
      </li>`).join("")}</ul>
    <div class="hint" style="margin:6px 0 0">Ticks update as you speak. After "${esc(STAGES[view.mode].go)}", anything still missing is listed again.</div>`;
}

function renderItemBar() {
  const el = $("#itembar"); if (!el) return;
  if (!view.item) { el.innerHTML = ""; return; }
  el.innerHTML = `<div class="itembar"><span>🎤 Dictating only: <strong>${esc(view.item.label)}</strong>, e.g. "${esc(exampleFor(view.item.key))}"</span><button class="chip" id="cancelItem">Cancel</button></div>`;
  $("#cancelItem").onclick = () => { view.item = null; renderItemBar(); const p = currentPatient; if (p) refreshGuide(p); };
}
let currentPatient = null;

function exampleFor(k) {
  return ({ "labs.ketones": "urine ketones positive", "vitals.bp": "BP 110 by 70", "estimated_cost": "estimate 60 thousand", "los_days": "4 days",
    room_type: "admit in ICU", justification: "needs ICU because pH is low and patient is drowsy", procedure: "plan insulin infusion", icd10: "diagnosis diabetic ketoacidosis",
    diagnosis: "diagnosis dengue fever", history: "since 3 days, known diabetic for 10 years", vitals: "BP 120/80 pulse 90 SpO2 98", "labs.platelets": "platelets 45000",
    "labs.ns1": "NS1 positive", "labs.ecg": "ECG shows ST elevation", "labs.troponin": "troponin positive", "labs.usg": "USG abdomen shows inflamed appendix",
    "labs.wbc": "WBC 14000", "vitals.pulse": "pulse 96", "vitals.temp": "temperature 101", "vitals.rr": "respiratory rate 24", "labs.hb": "Hb 11.5", "labs.xray": "chest x ray shows consolidation", "vitals.spo2": "SpO2 92", "labs.blood_sugar": "GRBS 420" })[k] || "…";
}

function fmtValue(key, v, badPaths) {
  if (v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length)) return '<span class="none">Not dictated</span>';
  if (key === "vitals" || key === "labs") {
    const L = key === "vitals" ? VLABEL : LLABEL;
    return `<div class="kv">${Object.entries(v).map(([k, x]) => `<span class="${badPaths.has(`${key}.${k}`) ? "badv" : ""}">${esc(L[k] || k)}: ${esc(k === "spo2" ? x + "%" : k === "pulse" ? x + "/min" : k === "rr" ? x + "/min" : x)}</span>`).join("")}</div>`;
  }
  if (key === "estimated_cost") return `₹${Number(v).toLocaleString("en-IN")}`;
  if (key === "los_days") return `${v} day${v == 1 ? "" : "s"}`;
  if (Array.isArray(v)) return esc(v.join(", "));
  return esc(v);
}

function renderOut(p) {
  const out = $("#out"); const c = p.case;
  $("#status").innerHTML = statusChip(c.status);
  if (view.mode === "discharge") return renderDischarge(p);
  if (view.mode === "query") return renderQuery(p);
  const d = c.draft;
  if (!d) {
    out.innerHTML = `<div class="card empty slim"><h2>No pre-auth draft yet</h2><p>Click the box, hold Fn for Wispr Flow, and describe the case the way you would on rounds, in Hinglish or Telugu-English. The list above ticks off as you speak. Then press Structure it: ClaimVoice fills the ${esc(p.payer)} pre-auth and lists anything still missing.</p></div>`;
    return;
  }
  const labels = CONFIG.field_labels;
  const badPaths = new Set(d.flags.filter((f) => f.type === "impossible").map((f) => f.field));
  const badTop = new Set([...badPaths].map((x) => x.split(".")[0]));
  const sent = /sent|Discharge/.test(c.status);
  out.innerHTML = `
    <div class="card">
      <div class="row between"><h2>Stage 1 · Pre-auth draft · ${esc(CONFIG.payers[p.payer].label)}</h2>
        <span class="muted">${d.engine === "llm" ? "AI structured" : "Offline parser"} · ${esc(d.updated)}</span></div>
      ${d.warning ? `<div class="flag suggestion">${esc(d.warning)}</div>` : ""}
      <div class="legend noprint"><span><i class="c-high"></i>Heard clearly</span><span><i class="c-medium"></i>Inferred, please check</span><span><i class="c-low"></i>Missing or problem</span><span>Tap ✎ to correct</span></div>
      ${d.flags.length ? `<div class="sec">${d.flags.map((f, i) => `
        <div class="flag ${f.type}">
          <span>${f.type === "suggestion" ? "🔎" : f.type === "impossible" ? "⛔" : "⚠️"} ${esc(f.message)}</span>
          ${f.type === "suggestion" ? `<button class="chip" data-sug="${i}">Yes, ${esc(f.suggestion)}</button>` : `<button class="chip noprint" data-fix="${i}">🎤 Re-dictate</button>`}
        </div>`).join("")}</div>` : ""}
      <div class="sec">
        <h3>Missing items (${d.missing.length})</h3>
        ${d.missing.length ? `<ul class="miss">${d.missing.map((m, i) => `
          <li><span><strong>${esc(m.label)}</strong><small>${esc(m.why)}</small></span>
          <button class="btn" data-miss="${i}">🎤 Dictate</button></li>`).join("")}</ul>` : `<div class="allgood">✓ Nothing missing for ${esc(p.payer)}.</div>`}
      </div>
      <div class="sec fields">
        ${ORDER.filter((k) => d.fields[k]).map((k) => {
          const f = d.fields[k];
          return `<div class="f ${badTop.has(k) ? "bad" : ""}">
            <span class="dot c-${f.confidence}" title="Confidence: ${f.confidence}"></span>
            <span class="flabel">${esc(labels[k] || k)}</span>
            <span class="fval" data-val="${k}">${fmtValue(k, f.value, badPaths)}${f.source ? `<span class="src">heard: "${esc(f.source)}"</span>` : ""}</span>
            ${["vitals", "labs", "medications"].includes(k) ? "<span></span>" : `<button class="btn ghost noprint" data-edit="${k}" aria-label="Edit ${esc(labels[k])}">✎</button>`}
          </div>`;
        }).join("")}
      </div>
      <div class="sec">
        <h3>Original dictation</h3>
        <div class="orig">${esc(d.text)}</div>
      </div>
      <div class="sec noprint">
        ${sent ? `<div class="sent">✓ Approved by insurance desk at ${esc(c.approved_at)}. Pre-auth marked as sent to ${esc(p.payer)}.</div>
          <div class="row" style="margin-top:8px"><button class="btn" onclick="window.print()">Print / save PDF</button></div>`
        : `<button class="btn primary big" id="approve" ${d.ready ? "" : "disabled"}>Desk: approve and send pre-auth</button>
          <div class="hint">${d.ready ? "All required items present, no red flags." : "Approval unlocks when missing items and red flags are cleared."}</div>`}
      </div>
      <details class="sec"><summary class="muted">Audit trail (${c.audit.length})</summary>
        <ol class="audit">${c.audit.map((a) => `<li>${esc(a.at)}: ${esc(a.event)}</li>`).join("")}</ol></details>
    </div>`;

  out.querySelectorAll("[data-miss]").forEach((b) => (b.onclick = () => {
    view.item = d.missing[+b.dataset.miss]; renderItemBar(); refreshGuide(p);
    $("#dict").value = ""; $("#dict").focus();
    if (window.innerWidth < 860) $(".dictate").scrollIntoView({ behavior: "smooth" });
  }));
  out.querySelectorAll("[data-fix]").forEach((b) => (b.onclick = () => {
    const f = d.flags[+b.dataset.fix];
    const key = f.field;
    view.item = { key, label: (labels[key] || ({ "vitals.spo2": "SpO2", "vitals.bp": "Blood pressure", "vitals.pulse": "Pulse", "vitals.temp": "Temperature", "vitals.rr": "Respiratory rate", "labs.platelets": "Platelet count", "labs.blood_sugar": "Blood sugar", "labs.hb": "Hb" })[key] || key) };
    renderItemBar(); refreshGuide(p); $("#dict").value = ""; $("#dict").focus();
    if (window.innerWidth < 860) $(".dictate").scrollIntoView({ behavior: "smooth" });
  }));
  out.querySelectorAll("[data-sug]").forEach((b) => (b.onclick = async () => {
    const f = d.flags[+b.dataset.sug];
    p.case = await api(`/api/patients/${p.id}/apply-suggestion`, { method: "POST", body: { original: f.original, suggestion: f.suggestion } });
    toast(`Corrected to ${f.suggestion}`); renderOut(p);
  }));
  out.querySelectorAll("[data-edit]").forEach((b) => (b.onclick = () => {
    const k = b.dataset.edit; const cell = out.querySelector(`[data-val="${k}"]`);
    const cur = d.fields[k].value ?? "";
    cell.innerHTML = `<input class="edit-in" value="${esc(cur)}" /> <div class="row" style="margin-top:6px"><button class="btn primary">Save</button><button class="btn ghost">Cancel</button></div>`;
    const inp = cell.querySelector("input"); inp.focus();
    const [save, cancel] = cell.querySelectorAll("button");
    cancel.onclick = () => renderOut(p);
    const doSave = async () => { p.case = await api(`/api/patients/${p.id}/edit`, { method: "POST", body: { field: k, value: inp.value } }); renderOut(p); };
    save.onclick = doSave; inp.onkeydown = (e) => e.key === "Enter" && doSave();
  }));
  const ap = $("#approve");
  if (ap) ap.onclick = async () => {
    try { p.case = await api(`/api/patients/${p.id}/approve`, { method: "POST" }); toast("Pre-auth approved and sent"); renderOut(p); }
    catch (e) { toast(e.message); }
  };
}

function renderDischarge(p) {
  const out = $("#out"); const ds = p.case.discharge;
  if (!ds) { out.innerHTML = `<div class="card empty slim"><h2>Discharge summary</h2><p>Dictate the hospital course, condition, discharge medicines and follow-up. ClaimVoice drafts the summary that goes to the insurer with the final bill to settle the claim.</p></div>`; return; }
  const row = (l, v) => `<div class="f"><span class="dot c-${v ? "high" : "low"}"></span><span class="flabel">${l}</span><span class="fval">${v ? esc(v) : '<span class="none">Not dictated</span>'}</span><span></span></div>`;
  out.innerHTML = `<div class="card">
    <div class="row between"><h2>Stage 3 · Discharge summary draft</h2><span class="muted">${esc(ds.at)}</span></div>
    ${ds.flags.map((f) => `<div class="flag suggestion">🔎 ${esc(f.message)}</div>`).join("")}
    <div class="fields sec">
      ${row("Final diagnosis", ds.diagnosis)}${row("ICD-10", ds.icd10)}${row("Treatment given", ds.treatment)}
      ${row("Condition at discharge", ds.condition)}${row("Discharge medication", ds.discharge_meds)}
      ${row("Investigations at discharge", ds.labs_at_discharge ? Object.entries(ds.labs_at_discharge).map(([k, v]) => `${LLABEL[k] || k}: ${v}`).join(", ") : null)}
      ${row("Follow-up", ds.follow_up)}
    </div>
    <div class="sec"><h3>Original dictation</h3><div class="orig">${esc(ds.text)}</div></div>
    <div class="row sec noprint"><button class="btn" onclick="window.print()">Print / save PDF</button></div>
  </div>`;
}

function renderQuery(p) {
  const out = $("#out"); const q = p.case.query;
  const row = (l, v) => `<div class="f"><span class="dot c-${v ? "high" : "low"}"></span><span class="flabel">${l}</span><span class="fval">${v ? esc(v) : '<span class="none">Not dictated</span>'}</span><span></span></div>`;
  out.innerHTML = `<div class="card">
    <h2>Stage 2 · Query / enhancement</h2>
    <label class="muted" for="qtext">Query received from the ${p.payer === "PM-JAY" ? "PM-JAY reviewer" : "insurer / TPA"} (demo, editable)</label>
    <textarea id="qtext" style="min-height:64px">${esc(q ? q.query : p.sample_query)}</textarea>
    ${q ? `<div class="sec">
      <div class="row between"><h3 style="margin:0">Reply draft</h3><span class="muted">${esc(q.at)}</span></div>
      ${q.flags.map((f) => `<div class="flag suggestion">🔎 ${esc(f.message)}</div>`).join("")}
      <div class="fields">
        ${row("To", q.to)}${row("Subject", q.subject)}${row("Diagnosis", q.diagnosis)}
        ${row("Doctor's reply", q.reply)}${row("Supporting findings", q.evidence.length ? q.evidence.join(", ") : null)}
        ${q.enhancement ? row("Enhancement requested", [q.enhancement.additional_days ? `${q.enhancement.additional_days} more day(s)` : "", q.enhancement.revised_estimate ? `revised estimate ₹${Number(q.enhancement.revised_estimate).toLocaleString("en-IN")}` : ""].filter(Boolean).join(", ")) : ""}
        ${row("Signed", q.doctor)}
      </div>
      <div class="row sec noprint"><button class="btn" onclick="window.print()">Print / save PDF</button></div>
    </div>` : `<p class="muted sec">Dictate your answer on the left. ClaimVoice turns it into a reply with the supporting findings and any extra days or revised estimate.</p>`}
  </div>`;
}

/* ---------------- Boot ---------------- */
(async function boot() {
  try {
    CONFIG = await api("/api/config");
    const b = $("#banner");
    if (CONFIG.banner) { b.textContent = `ⓘ ${CONFIG.banner}. Set OPENAI_API_KEY in .env to enable AI structuring.`; b.classList.remove("hidden"); }
    else { b.textContent = `AI structuring on (${CONFIG.model}). Same safety checks run on every draft.`; b.classList.add("ok"); b.classList.remove("hidden"); }
  } catch (e) { CONFIG = { field_labels: {}, payers: {} }; }
  route();
})();
