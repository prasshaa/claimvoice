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
  document.querySelectorAll(".toast").forEach((x) => x.remove());
  const t = document.createElement("div"); t.className = "toast"; t.textContent = msg;
  document.body.appendChild(t); setTimeout(() => t.remove(), 2600);
}
const I = {
  mic: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 17v4"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>',
  chev: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 18 6-6-6-6"/></svg>',
  back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m15 18-6-6 6-6"/></svg>',
  alert: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/></svg>',
  spark: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/></svg>',
  shield: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/><path d="m9 12 2 2 4-4"/></svg>',
  doc: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M8 13h8M8 17h5"/></svg>',
  print: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9V2h12v7M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/></svg>',
};
const payerBadge = (p) => `<span class="pill ${p === "PM-JAY" ? "p-pmjay" : p === "Star Health" ? "p-star" : "p-hdfc"}">${esc(p)}</span>`;
const STATUS_WORDS = { "Not started": "New", "Needs info": "Needs attention", "Ready for desk": "Ready to approve", "Pre-auth sent": "Sent to insurer", "Query reply ready": "Reply ready", "Discharge summary ready": "Discharge ready" };
const statusChip = (s) => {
  const cls = /sent|Discharge|Reply/.test(s) ? "s-done" : /Ready/.test(s) ? "s-ready" : /Needs/.test(s) ? "s-warn" : "s-new";
  return `<span class="status ${cls}"><i></i>${esc(STATUS_WORDS[s] || s)}</span>`;
};
const initials = (n) => n.split(" ").map((x) => x[0]).slice(0, 2).join("");
const MIC_SVG = I.mic;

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
  const need = pts.filter((p) => !/sent|Discharge|Reply/.test(p.status)).length;
  app.innerHTML = `
    <div class="pagehead">
      <div><h1>Today's patients</h1><p class="sub">Speak once. ClaimVoice writes the insurance claim.</p></div>
      <span class="pill soft">${need} need a claim</span>
    </div>
    <div class="plist card">${pts.map((p) => `
      <a class="prow" href="#/patient/${p.id}" aria-label="Open ${esc(p.name)}">
        <span class="avatar">${esc(initials(p.name))}</span>
        <span class="pmain"><strong>${esc(p.name)}</strong><small>${p.age} ${p.sex === "F" ? "F" : "M"} · ${esc(p.bed)}</small></span>
        <span class="pcomp">${esc(p.complaint)}</span>
        <span class="pins">${payerBadge(p.payer)}</span>
        <span class="pstat">${statusChip(p.status)}</span>
        <span class="chev">${I.chev}</span>
      </a>`).join("")}
    </div>
    <div class="journey-mini">
      <span><b>1</b> Pre-auth</span><span class="ln"></span><span><b>2</b> Insurer questions</span><span class="ln"></span><span><b>3</b> Discharge</span>
    </div>`;
}

/* ---------------- Patient screen ---------------- */
const STAGES = {
  preauth: { n: 1, tab: "Pre-auth", title: "Describe the patient", go: "Create claim",
    explain: (p) => `Approval request at admission, sent to ${p.payer === "PM-JAY" ? "PM-JAY" : esc(p.payer)}.`,
    placeholder: "Click here, hold Fn and speak…  e.g. \"54 saal ki female, sugar bahut high, GRBS 486…\"" },
  query: { n: 2, tab: "Insurer questions", title: "Answer the insurer", go: "Create reply",
    explain: (p) => `When ${p.payer === "PM-JAY" ? "PM-JAY" : "the insurer"} asks for more, or you need extra days or ICU.`,
    placeholder: "Click here, hold Fn and answer…  e.g. \"ICU needed because patient drowsy, ketones positive…\"" },
  discharge: { n: 3, tab: "Discharge", title: "Summarise the stay", go: "Create discharge summary",
    explain: () => `Goes with the final bill to settle the claim.`,
    placeholder: "Click here, hold Fn and speak the course, medicines and follow-up…" },
};
const view = { mode: "preauth", item: null };
let guideTimer = null;
let currentPatient = null;

async function renderPatient(pid) {
  const p = await api(`/api/patients/${pid}`);
  currentPatient = p;
  view.mode = "preauth"; view.item = null;
  app.innerHTML = `
    <a class="back noprint" href="#/">${I.back} Patients</a>
    <section class="card phead">
      <span class="avatar lg">${esc(initials(p.name))}</span>
      <div class="phinfo">
        <h1>${esc(p.name)}</h1>
        <div class="chips">
          <span class="pill soft">${p.age} yrs · ${p.sex === "F" ? "Female" : "Male"}</span>
          ${payerBadge(p.payer)}
          ${p.suspected_label ? `<span class="pill soft">${esc(p.suspected_label.replace("Suspected ", ""))}?</span>` : ""}
          <span class="pill soft">${esc(p.bed)}</span>
        </div>
      </div>
      <div class="phright"><div id="status">${statusChip(p.case.status)}</div><small class="muted">${esc(p.doctor)}</small></div>
    </section>

    <nav class="stepper noprint" aria-label="Claim journey">
      ${Object.entries(STAGES).map(([k, s], i) => `${i ? '<span class="sline"></span>' : ""}<button class="step ${k === "preauth" ? "on" : ""}" data-mode="${k}"><i>${s.n}</i><span>${s.tab}</span></button>`).join("")}
    </nav>

    <section class="work">
      <div class="card dictate">
        <div class="dhead">
          <span class="dicon">${I.mic}</span>
          <div><h2 id="dtitle">${STAGES.preauth.title}</h2><p class="muted" id="explain">${STAGES.preauth.explain(p)}</p></div>
        </div>
        <div id="itembar"></div>
        <div class="wispr"><span class="kbd">Fn</span> Hold Fn to dictate with <b>Wispr Flow</b> · Hinglish &amp; Telugu-English welcome</div>
        <textarea id="dict" aria-label="Dictation" placeholder="${esc(STAGES.preauth.placeholder)}"></textarea>
        <div class="interim" id="interim"></div>
        <div class="dactions">
          <button class="btn primary big" id="go">${I.spark}<span>${STAGES.preauth.go}</span></button>
          <button class="btn ghost" id="sample">Try a sample</button>
          <button class="btn ghost" id="clear">Clear</button>
        </div>
        <details class="more fallback">
          <summary>No Wispr Flow? Use the browser mic</summary>
          <div class="fbrow">
            <button class="mic small" id="mic" aria-label="Start browser mic">${I.mic}</button>
            <div class="seg" role="group" aria-label="Mic language">
              ${LANGS.map((l) => `<button class="lang ${l.code === speech.lang ? "on" : ""}" data-lang="${l.code}">${l.label}</button>`).join("")}
            </div>
          </div>
          <p class="muted tiny" id="micstate">${SR ? "Hears one language at a time. For mixed speech, use Wispr Flow." : "Needs Chrome or Edge. Use Wispr Flow instead."}</p>
        </details>
      </div>
      <aside class="card guide" id="guide" aria-live="polite"></aside>
    </section>
    <section id="out"></section>`;

  const ta = $("#dict"), mic = $("#mic");
  speech.target = ta;
  speech.onInterim = (t) => { const el = $("#interim"); if (el) el.textContent = t; };
  const idleNote = $("#micstate").textContent;
  speech.onState = (on) => {
    mic.classList.toggle("live", on);
    $("#micstate").textContent = on ? `Listening (${LANGS.find((l) => l.code === speech.lang).label})… tap to stop` : idleNote;
  };
  mic.onclick = () => (speech.on ? stopMic() : startMic());
  app.querySelectorAll(".lang").forEach((b) => (b.onclick = () => {
    speech.lang = b.dataset.lang; localStorage.setItem("cv-mic-lang", speech.lang);
    app.querySelectorAll(".lang").forEach((x) => x.classList.toggle("on", x === b));
    if (speech.on) { stopMic(); startMic(); }
  }));
  app.querySelectorAll(".step").forEach((b) => (b.onclick = () => setMode(p, b.dataset.mode)));
  ta.addEventListener("input", () => { clearTimeout(guideTimer); guideTimer = setTimeout(() => refreshGuide(p), 350); });
  $("#sample").onclick = () => {
    ta.value = view.mode === "preauth" ? p.sample : view.mode === "query" ? (p.query_reply_sample || "Admission needed because symptoms are not settling with oral treatment. Reports attached. Requesting 1 more day.")
      : (p.discharge_sample || "Patient improved and stable. Treated with IV fluids. Discharge on paracetamol 650 as needed. Follow up after 5 days in OPD.");
    ta.dispatchEvent(new Event("input"));
  };
  $("#clear").onclick = () => { ta.value = ""; ta.dispatchEvent(new Event("input")); };
  $("#go").onclick = async () => {
    const text = ta.value.trim();
    if (!text) { toast("Speak into the box first."); ta.focus(); return; }
    stopMic();
    const btn = $("#go"); btn.disabled = true; const old = btn.innerHTML; btn.innerHTML = '<span class="spinner"></span><span>Working…</span>';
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
      $("#out").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) { toast(e.message); }
    finally { btn.disabled = false; btn.innerHTML = old; }
  };
  refreshGuide(p);
  renderOut(p);
}

function setMode(p, mode) {
  view.mode = mode; view.item = null; stopMic();
  app.querySelectorAll(".step").forEach((x) => x.classList.toggle("on", x.dataset.mode === mode));
  $("#dtitle").textContent = STAGES[mode].title;
  $("#explain").innerHTML = STAGES[mode].explain(p);
  $("#go").innerHTML = `${I.spark}<span>${STAGES[mode].go}</span>`;
  $("#dict").placeholder = STAGES[mode].placeholder;
  $("#dict").value = ""; renderItemBar(); refreshGuide(p); renderOut(p);
}

async function refreshGuide(p) {
  const el = $("#guide"); if (!el) return;
  if (view.item) { el.innerHTML = `<div class="ghead"><h3>Say just this</h3></div><p class="say1">${esc(view.item.label)}</p><p class="muted">e.g. “${esc(exampleFor(view.item.key))}”</p>`; return; }
  const typed = $("#dict")?.value || "";
  const c = p.case || {};
  const base = view.mode === "preauth" ? c.draft?.text : view.mode === "query" ? c.query?.text : c.discharge?.text;
  const text = [base, typed].filter(Boolean).join(" ");
  let g;
  try { g = await api(`/api/patients/${p.id}/guide`, { method: "POST", body: { text, stage: view.mode } }); } catch (_) { return; }
  const pct = g.total ? Math.round((g.covered / g.total) * 100) : 0;
  const full = g.covered === g.total;
  el.innerHTML = `
    <div class="ghead"><h3>Say these</h3><span class="count ${full ? "full" : ""}">${g.covered}/${g.total}</span></div>
    <div class="gbar"><span style="width:${pct}%"></span></div>
    <ul class="gl">${g.items.map((i) => `
      <li class="${i.done ? "done" : ""}" title="${i.example ? `e.g. ${esc(i.example)}` : ""}">
        <span class="tick">${i.done ? I.check : ""}</span>
        <span class="glabel">${esc(i.label.replace(" (GRBS/RBS)", "").replace("Urine/serum ketones result", "Ketones result"))}${i.required ? "" : ' <em>optional</em>'}</span>
      </li>`).join("")}</ul>
    <p class="muted tiny">${full ? "All covered." : "Ticks itself as you speak."}</p>`;
}

function renderItemBar() {
  const el = $("#itembar"); if (!el) return;
  if (!view.item) { el.innerHTML = ""; return; }
  el.innerHTML = `<div class="itembar"><span>${I.mic} Just say: <b>${esc(view.item.label)}</b></span><button class="btn ghost sm" id="cancelItem">Cancel</button></div>`;
  $("#cancelItem").onclick = () => { view.item = null; renderItemBar(); if (currentPatient) refreshGuide(currentPatient); };
}

function exampleFor(k) {
  return ({ "labs.ketones": "urine ketones positive", "vitals.bp": "BP 110 by 70", "estimated_cost": "estimate 60 thousand", "los_days": "4 days",
    room_type: "admit in ICU", justification: "needs ICU because pH is low and patient is drowsy", procedure: "plan insulin infusion", icd10: "diagnosis diabetic ketoacidosis",
    diagnosis: "diagnosis dengue fever", history: "since 3 days, known diabetic for 10 years", vitals: "BP 120/80 pulse 90 SpO2 98", "labs.platelets": "platelets 45000",
    "labs.ns1": "NS1 positive", "labs.ecg": "ECG shows ST elevation", "labs.troponin": "troponin positive", "labs.usg": "USG abdomen shows inflamed appendix",
    "labs.wbc": "WBC 14000", "vitals.pulse": "pulse 96", "vitals.temp": "temperature 101", "vitals.rr": "respiratory rate 24", "labs.hb": "Hb 11.5",
    "labs.xray": "chest x ray shows consolidation", "vitals.spo2": "SpO2 92", "labs.blood_sugar": "GRBS 420" })[k] || "…";
}

const PLAIN = { diagnosis: "Diagnosis", icd10: "Diagnosis code", history: "History", vitals: "Vitals", labs: "Test results", procedure: "Treatment plan",
  room_type: "Room", los_days: "Days in hospital", estimated_cost: "Estimated cost", justification: "Why admission is needed", medications: "Medicines" };

function fmtValue(key, v, badPaths) {
  if (v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length)) return '<span class="none">Not mentioned</span>';
  if (key === "vitals" || key === "labs") {
    const L = key === "vitals" ? VLABEL : LLABEL;
    return `<div class="kv">${Object.entries(v).map(([k, x]) => `<span class="${badPaths.has(`${key}.${k}`) ? "badv" : ""}">${esc(L[k] || k)} <b>${esc(k === "spo2" ? x + "%" : x)}</b></span>`).join("")}</div>`;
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
  if (!d) { out.innerHTML = ""; return; }
  const badPaths = new Set(d.flags.filter((f) => f.type === "impossible").map((f) => f.field));
  const badTop = new Set([...badPaths].map((x) => x.split(".")[0]));
  const sent = /sent|Discharge|Reply/.test(c.status);
  const attention = d.flags.length + d.missing.length;
  out.innerHTML = `
    <div class="card claim">
      <div class="chead">
        <div class="row"><span class="dicon soft">${I.doc}</span><div><h2>Claim draft</h2><p class="muted">${esc(CONFIG.payers[p.payer]?.label || p.payer)} · pre-auth</p></div></div>
        ${sent ? statusChip(c.status) : d.ready ? '<span class="status s-ready"><i></i>Ready to approve</span>' : `<span class="status s-warn"><i></i>${attention} to fix</span>`}
      </div>
      ${d.warning ? `<p class="muted tiny">${esc(d.warning)}</p>` : ""}
      ${attention ? `<div class="attn">
        <h3>${I.alert} Needs your attention</h3>
        ${d.flags.map((f, i) => `<div class="aitem ${f.type === "suggestion" ? "soft" : ""}">
            <span>${f.type === "suggestion" ? `Did you mean <b>${esc(f.suggestion)}</b>?` : esc(f.message.replace(/ Insurers query this mismatch\.| Re-dictate\./g, ""))}</span>
            ${f.type === "suggestion" ? `<button class="btn sm" data-sug="${i}">Use ${esc(f.suggestion)}</button>` : `<button class="btn sm" data-fix="${i}">${I.mic} Say it again</button>`}
          </div>`).join("")}
        ${d.missing.map((m, i) => `<div class="aitem"><span>Missing: <b>${esc(m.label)}</b></span><button class="btn sm" data-miss="${i}">${I.mic} Say it</button></div>`).join("")}
      </div>` : `<div class="allgood">${I.shield} Nothing missing. Ready for the insurance desk.</div>`}
      <div class="fgrid">
        ${ORDER.filter((k) => d.fields[k] && k !== "icd10").map((k) => {
          const f = d.fields[k];
          const code = k === "diagnosis" && d.fields.icd10?.value ? ` <span class="code">${esc(d.fields.icd10.value)}</span>` : "";
          return `<div class="fcell ${badTop.has(k) ? "bad" : ""} ${["justification", "history", "labs", "vitals", "diagnosis", "medications"].includes(k) ? "wide" : ""}">
            <div class="flabel"><span class="dot c-${f.confidence}" title="${f.confidence === "high" ? "Heard clearly" : f.confidence === "medium" ? "Inferred, please check" : "Missing or needs a fix"}"></span>${esc(PLAIN[k] || k)}
              ${["vitals", "labs", "medications"].includes(k) ? "" : `<button class="edit noprint" data-edit="${k}" title="Edit">Edit</button>`}</div>
            <div class="fval" data-val="${k}">${fmtValue(k, f.value, badPaths)}${code}</div>
          </div>`;
        }).join("")}
      </div>
      <div class="cfoot noprint">
        ${sent ? `<div class="sentbox">${I.check} Approved ${esc(c.approved_at)} · sent to ${esc(p.payer)}</div><button class="btn" onclick="window.print()">${I.print} Print</button>`
          : `<button class="btn primary big" id="approve" ${d.ready ? "" : "disabled"}>${I.shield}<span>Approve &amp; send to insurer</span></button>
             <span class="muted tiny">${d.ready ? "Insurance desk step." : "Fix the items above first."}</span>`}
      </div>
      <details class="more">
        <summary>Details</summary>
        <div class="dgrid">
          <div><h4>What the dots mean</h4><p class="tiny"><span class="dot c-high"></span> heard clearly &nbsp; <span class="dot c-medium"></span> inferred, please check &nbsp; <span class="dot c-low"></span> missing or needs a fix</p>
            <h4>Where each answer came from</h4><ul class="src">${ORDER.filter((k) => d.fields[k]?.source).map((k) => `<li><b>${esc(PLAIN[k] || k)}:</b> “${esc(d.fields[k].source)}”</li>`).join("")}</ul></div>
          <div><h4>What the doctor said</h4><div class="orig">${esc(d.text)}</div>
            <h4>History</h4><ol class="audit">${c.audit.map((a) => `<li>${esc(a.at)}: ${esc(a.event)}</li>`).join("")}</ol>
            <p class="tiny muted">Made with the ${d.engine === "llm" ? "AI" : "offline"} parser.</p></div>
        </div>
      </details>
    </div>`;

  const startItem = (item) => {
    view.item = item; renderItemBar(); refreshGuide(p);
    $("#dict").value = ""; $(".dictate").scrollIntoView({ behavior: "smooth", block: "center" }); setTimeout(() => $("#dict").focus(), 300);
  };
  out.querySelectorAll("[data-miss]").forEach((b) => (b.onclick = () => startItem(d.missing[+b.dataset.miss])));
  out.querySelectorAll("[data-fix]").forEach((b) => (b.onclick = () => {
    const f = d.flags[+b.dataset.fix];
    startItem({ key: f.field, label: (PLAIN[f.field] || ({ "vitals.spo2": "SpO2", "vitals.bp": "Blood pressure", "vitals.pulse": "Pulse", "vitals.temp": "Temperature", "vitals.rr": "Breathing rate", "labs.platelets": "Platelet count", "labs.blood_sugar": "Blood sugar", "labs.hb": "Hb" })[f.field] || f.field) });
  }));
  out.querySelectorAll("[data-sug]").forEach((b) => (b.onclick = async () => {
    const f = d.flags[+b.dataset.sug];
    p.case = await api(`/api/patients/${p.id}/apply-suggestion`, { method: "POST", body: { original: f.original, suggestion: f.suggestion } });
    toast(`Changed to ${f.suggestion}`); renderOut(p);
  }));
  out.querySelectorAll("[data-edit]").forEach((b) => (b.onclick = () => {
    const k = b.dataset.edit; const cell = out.querySelector(`[data-val="${k}"]`);
    const cur = d.fields[k].value ?? "";
    cell.innerHTML = `<input class="edit-in" value="${esc(cur)}" /><div class="row" style="margin-top:6px"><button class="btn primary sm">Save</button><button class="btn ghost sm">Cancel</button></div>`;
    const inp = cell.querySelector("input"); inp.focus();
    const [save, cancel] = cell.querySelectorAll("button");
    cancel.onclick = () => renderOut(p);
    const doSave = async () => { p.case = await api(`/api/patients/${p.id}/edit`, { method: "POST", body: { field: k, value: inp.value } }); renderOut(p); };
    save.onclick = doSave; inp.onkeydown = (e) => e.key === "Enter" && doSave();
  }));
  const ap = $("#approve");
  if (ap) ap.onclick = async () => {
    try { p.case = await api(`/api/patients/${p.id}/approve`, { method: "POST" }); toast("Approved and sent"); renderOut(p); }
    catch (e) { toast(e.message); }
  };
}

const simpleRow = (l, v) => `<div class="fcell wide"><div class="flabel"><span class="dot c-${v ? "high" : "low"}"></span>${l}</div><div class="fval">${v ? esc(v) : '<span class="none">Not mentioned</span>'}</div></div>`;

function renderDischarge(p) {
  const out = $("#out"); const ds = p.case.discharge;
  if (!ds) { out.innerHTML = ""; return; }
  out.innerHTML = `<div class="card claim">
    <div class="chead"><div class="row"><span class="dicon soft">${I.doc}</span><div><h2>Discharge summary</h2><p class="muted">Send with the final bill</p></div></div><button class="btn noprint" onclick="window.print()">${I.print} Print</button></div>
    ${ds.flags.length ? `<div class="attn">${ds.flags.map((f) => `<div class="aitem soft"><span>Did you mean <b>${esc(f.suggestion)}</b>?</span></div>`).join("")}</div>` : ""}
    <div class="fgrid">
      ${simpleRow("Diagnosis", ds.diagnosis + (ds.icd10 ? ` (${ds.icd10})` : ""))}${simpleRow("Treatment given", ds.treatment)}
      ${simpleRow("Condition at discharge", ds.condition)}${simpleRow("Medicines", ds.discharge_meds)}
      ${simpleRow("Results at discharge", ds.labs_at_discharge ? Object.entries(ds.labs_at_discharge).map(([k, v]) => `${LLABEL[k] || k}: ${v}`).join(", ") : null)}
      ${simpleRow("Follow-up", ds.follow_up)}
    </div>
    <details class="more"><summary>Details</summary><h4>What the doctor said</h4><div class="orig">${esc(ds.text)}</div></details>
  </div>`;
}

function renderQuery(p) {
  const out = $("#out"); const q = p.case.query;
  out.innerHTML = `<div class="card claim">
    <div class="chead"><div class="row"><span class="dicon soft">${I.doc}</span><div><h2>Insurer's question</h2><p class="muted">From ${p.payer === "PM-JAY" ? "the PM-JAY reviewer" : `${esc(p.payer)} / TPA`}</p></div></div>${q ? '<span class="status s-done"><i></i>Reply ready</span>' : ""}</div>
    <textarea id="qtext" class="qbox" aria-label="Insurer question">${esc(q ? q.query : p.sample_query)}</textarea>
    ${q ? `<div class="fgrid">
        ${simpleRow("Your reply", q.reply)}
        ${simpleRow("Supporting results", q.evidence.length ? q.evidence.join(", ") : null)}
        ${q.enhancement ? simpleRow("Extra requested", [q.enhancement.additional_days ? `${q.enhancement.additional_days} more day(s)` : "", q.enhancement.revised_estimate ? `new estimate ₹${Number(q.enhancement.revised_estimate).toLocaleString("en-IN")}` : ""].filter(Boolean).join(" · ")) : ""}
      </div>
      <details class="more"><summary>Details</summary><p class="tiny"><b>To:</b> ${esc(q.to)}<br><b>Subject:</b> ${esc(q.subject)}<br><b>Diagnosis:</b> ${esc(q.diagnosis || "")}<br><b>Signed:</b> ${esc(q.doctor)} · ${esc(q.at)}</p></details>
      <div class="cfoot noprint"><button class="btn" onclick="window.print()">${I.print} Print</button></div>` : `<p class="muted tiny">Answer it by speaking in the box above.</p>`}
  </div>`;
}

/* ---------------- Boot ---------------- */
(async function boot() {
  try {
    CONFIG = await api("/api/config");
    const b = $("#modechip");
    if (b) {
      b.textContent = CONFIG.llm ? "AI on" : "Offline mode · AI key not set";
      b.title = CONFIG.llm ? `AI structuring on (${CONFIG.model})` : `${CONFIG.banner}. Set OPENAI_API_KEY in .env to enable AI structuring.`;
      b.classList.remove("hidden");
    }
  } catch (e) { CONFIG = { field_labels: {}, payers: {} }; }
  route();
})();
