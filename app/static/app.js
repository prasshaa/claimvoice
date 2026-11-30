/* ClaimVoice front end: vanilla JS, no build step. */
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const app = $("#app");
let CONFIG = null;

const LANGS = [
  { code: "en-IN", label: "English (India)" },
  { code: "hi-IN", label: "हिन्दी" },
  { code: "te-IN", label: "తెలుగు" },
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
const speech = { rec: null, on: false, lang: localStorage.getItem("cv-lang") || "en-IN", target: null, onInterim: null, onState: null };
function startMic() {
  if (!SR) { toast("Live mic needs Chrome or Edge. Or click the text box and dictate with Wispr Flow."); return; }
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
      <div class="step"><b>1. Speak</b>Doctor dictates at the bedside in English, Hindi or Telugu.</div>
      <div class="step"><b>2. Structure</b>Pre-auth fields filled, each with a confidence colour.</div>
      <div class="step"><b>3. Fix gaps</b>Missing items and red flags caught before the insurer sees them.</div>
      <div class="step"><b>4. Approve</b>Insurance desk reviews and sends.</div>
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
const view = { mode: "preauth", item: null };
async function renderPatient(pid) {
  const p = await api(`/api/patients/${pid}`);
  view.mode = "preauth"; view.item = null;
  app.innerHTML = `
    <a class="back noprint" href="#/">← Ward list</a>
    <div class="ptbar">
      <div><h1>${esc(p.name)} <span class="muted" style="font-weight:400">${p.age}${p.sex}</span></h1>
        <div class="row muted">${payerBadge(p.payer)} <span>${esc(p.policy)}</span> · <span>${esc(p.bed)}</span> · <span>${esc(p.doctor)}</span></div></div>
      <div id="status">${statusChip(p.case.status)}</div>
    </div>
    <div class="layout">
      <section class="card dictate" aria-label="Dictation">
        <div class="tabs" role="tablist">
          <button class="tab on" data-mode="preauth">Pre-auth</button>
          <button class="tab" data-mode="discharge">Discharge summary</button>
        </div>
        <div id="itembar"></div>
        <div class="langs" role="group" aria-label="Speech language">
          ${LANGS.map((l) => `<button class="lang ${l.code === speech.lang ? "on" : ""}" data-lang="${l.code}">${l.label}</button>`).join("")}
        </div>
        <div class="micwrap">
          <button class="mic" id="mic" aria-label="Start dictation">${MIC_SVG}</button>
          <div class="micstate" id="micstate">${SR ? "Tap to speak" : "Live mic needs Chrome/Edge. Use the box below (Wispr Flow works there)."}</div>
        </div>
        <div class="interim" id="interim"></div>
        <label for="dict" class="muted">Dictation (live transcript, or dictate here with Wispr Flow)</label>
        <textarea id="dict" placeholder="e.g. 54 year old female, sugar bahut high, GRBS 486, vomiting since 2 days..."></textarea>
        <div class="hint" id="hint">Speak naturally: Hinglish and Telugu-English are fine. Say vitals, labs, diagnosis, plan, room, days and estimate.</div>
        <div class="row">
          <button class="btn primary big" id="go">Structure it</button>
        </div>
        <div class="row" style="margin-top:8px">
          <button class="btn ghost" id="sample">Load sample dictation</button>
          <button class="btn ghost" id="clear">Clear</button>
        </div>
      </section>
      <section id="out"></section>
    </div>`;

  const ta = $("#dict"), mic = $("#mic");
  speech.target = ta;
  speech.onInterim = (t) => { const el = $("#interim"); if (el) el.textContent = t; };
  speech.onState = (on) => {
    mic.classList.toggle("live", on);
    mic.setAttribute("aria-label", on ? "Stop dictation" : "Start dictation");
    $("#micstate").textContent = on ? `Listening (${LANGS.find((l) => l.code === speech.lang).label})… tap to stop` : "Tap to speak";
  };
  mic.onclick = () => (speech.on ? stopMic() : startMic());
  app.querySelectorAll(".lang").forEach((b) => (b.onclick = () => {
    speech.lang = b.dataset.lang; localStorage.setItem("cv-lang", speech.lang);
    app.querySelectorAll(".lang").forEach((x) => x.classList.toggle("on", x === b));
    if (speech.on) { stopMic(); startMic(); }
  }));
  app.querySelectorAll(".tab").forEach((b) => (b.onclick = () => {
    view.mode = b.dataset.mode; view.item = null;
    app.querySelectorAll(".tab").forEach((x) => x.classList.toggle("on", x === b));
    $("#go").textContent = view.mode === "preauth" ? "Structure it" : "Draft discharge summary";
    ta.value = ""; renderItemBar(); renderOut(p);
  }));
  $("#sample").onclick = () => { ta.value = view.mode === "preauth" ? p.sample : (p.discharge_sample || "Patient improved and stable. Treated with IV fluids. Discharge on paracetamol 650 as needed. Follow up after 5 days in OPD."); };
  $("#clear").onclick = () => { ta.value = ""; };
  $("#go").onclick = async () => {
    const text = ta.value.trim();
    if (!text) { toast("Speak or type the dictation first."); return; }
    stopMic();
    const btn = $("#go"); const label = btn.textContent; btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Structuring…';
    try {
      if (view.mode === "discharge") p.case = await api(`/api/patients/${pid}/discharge`, { method: "POST", body: { text } });
      else {
        p.case = await api(`/api/patients/${pid}/structure`, { method: "POST", body: { text, lang: speech.lang, item: view.item?.key || null } });
        if (view.item) toast(`Added: ${view.item.label}`);
        view.item = null; renderItemBar();
      }
      ta.value = "";
      renderOut(p);
    } catch (e) { toast(e.message); }
    finally { btn.disabled = false; btn.textContent = label; }
  };
  renderOut(p);
}

function renderItemBar() {
  const el = $("#itembar"); if (!el) return;
  if (!view.item) { el.innerHTML = ""; $("#hint").textContent = "Speak naturally: Hinglish and Telugu-English are fine. Say vitals, labs, diagnosis, plan, room, days and estimate."; return; }
  el.innerHTML = `<div class="itembar"><span>🎤 Dictating only: <strong>${esc(view.item.label)}</strong></span><button class="chip" id="cancelItem">Cancel</button></div>`;
  $("#hint").textContent = `Say just this item, e.g. "${exampleFor(view.item.key)}". It will be merged into the draft.`;
  $("#cancelItem").onclick = () => { view.item = null; renderItemBar(); };
}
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
  const d = c.draft;
  if (!d) {
    out.innerHTML = `<div class="card empty">${MIC_SVG}<h2>No draft yet</h2><p>Tap the mic and describe the case the way you would on rounds. ClaimVoice fills the ${esc(p.payer)} pre-auth and tells you what's missing.</p></div>`;
    return;
  }
  const labels = CONFIG.field_labels;
  const badPaths = new Set(d.flags.filter((f) => f.type === "impossible").map((f) => f.field));
  const badTop = new Set([...badPaths].map((x) => x.split(".")[0]));
  const sent = /sent|Discharge/.test(c.status);
  out.innerHTML = `
    <div class="card">
      <div class="row between"><h2>Pre-authorisation draft · ${esc(CONFIG.payers[p.payer].label)}</h2>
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
    view.item = d.missing[+b.dataset.miss]; renderItemBar();
    $("#dict").value = ""; $("#dict").focus();
    if (window.innerWidth < 860) $(".dictate").scrollIntoView({ behavior: "smooth" });
    if (SR && !speech.on) startMic();
  }));
  out.querySelectorAll("[data-fix]").forEach((b) => (b.onclick = () => {
    const f = d.flags[+b.dataset.fix];
    const key = f.field;
    view.item = { key, label: (labels[key] || ({ "vitals.spo2": "SpO2", "vitals.bp": "Blood pressure", "vitals.pulse": "Pulse", "vitals.temp": "Temperature", "vitals.rr": "Respiratory rate", "labs.platelets": "Platelet count", "labs.blood_sugar": "Blood sugar", "labs.hb": "Hb" })[key] || key) };
    renderItemBar(); $("#dict").value = ""; $("#dict").focus();
    if (window.innerWidth < 860) $(".dictate").scrollIntoView({ behavior: "smooth" });
    if (SR && !speech.on) startMic();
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
  if (!ds) { out.innerHTML = `<div class="card empty">${MIC_SVG}<h2>Discharge summary</h2><p>Dictate the hospital course, condition, discharge medicines and follow-up. ClaimVoice drafts the summary the insurer needs for final settlement.</p></div>`; return; }
  const row = (l, v) => `<div class="f"><span class="dot c-${v ? "high" : "low"}"></span><span class="flabel">${l}</span><span class="fval">${v ? esc(v) : '<span class="none">Not dictated</span>'}</span><span></span></div>`;
  out.innerHTML = `<div class="card">
    <div class="row between"><h2>Discharge summary draft</h2><span class="muted">${esc(ds.at)}</span></div>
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
