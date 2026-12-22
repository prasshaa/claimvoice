(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);

  // Tiny silent WAV to unlock HTMLAudioElement inside user tap gesture on iOS Safari
  const SILENT_WAV = "data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA";

  let screen = "patients"; // "patients" | "case" | "ward"
  let activeCaseId = null;
  let activeCase = null;
  let activeSubtab = "overview"; // "overview" | "packages" | "pdfs"
  let patientsList = [];
  let wardState = null;
  let aiReady = true;

  let orbState = "idle"; // "idle" | "listening" | "thinking" | "speaking"
  let mediaRecorder = null;
  let mediaStream = null;
  let recordedChunks = [];
  let chosenMime = "";
  let recordingTarget = "main"; // "main" | "modal_new"
  let pendingProofDocType = null;
  let audioCtx = null;
  let levelRaf = null;

  const player = new Audio();
  player.playsInline = true;
  player.preload = "auto";
  const audioCache = new Map();
  let lastReply = { audio_b64: null, audio_mime: null, text: "", lang: "english" };

  function unlockAudio() {
    try {
      if (player.paused && !player.src) {
        player.src = SILENT_WAV;
        const p = player.play();
        if (p && typeof p.then === "function") {
          p.then(() => { player.pause(); player.currentTime = 0; }).catch(() => {});
        }
      }
    } catch (_) {}
  }

  function pickRecorderMime() {
    if (typeof MediaRecorder === "undefined") return "";
    for (const m of ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/aac", "audio/ogg;codecs=opus"]) {
      if (MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(m)) return m;
    }
    return "";
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function setError(msg) {
    const el = $("error-banner");
    el.hidden = !msg;
    el.textContent = msg || "";
  }

  function setOrbState(next) {
    orbState = next;
    $("orb-wrap").className = "orb-wrap state-" + next;
    const title = $("orb-title");
    const sub = $("orb-sub");

    if (next === "idle") {
      title.textContent = "Tap to speak";
      if (screen === "ward") {
        sub.textContent = "Speak a multi-bed vitals sweep or ask a ward question";
      } else if (activeCase && activeCase.stage_step === 2) {
        sub.textContent = "Speak a progress note or dictate discharge & final bill";
      } else if (activeCase && activeCase.stage_step === 3) {
        sub.textContent = "Dictate discharge updates or say yes to finalize claim";
      } else {
        sub.textContent = "Speak clinical notes, fill missing gaps, or say yes to confirm";
      }
    } else if (next === "listening") {
      title.textContent = "Listening… Tap to stop";
      sub.textContent = "English · Hindi · Hinglish · Telugu";
    } else if (next === "thinking") {
      title.textContent = screen === "ward" ? "Updating SQLite ward…" : "Checking PM-JAY rules…";
      sub.textContent = "Understanding speech & preparing voice reply";
    } else if (next === "speaking") {
      title.textContent = "ClaimVoice is speaking…";
      sub.textContent = "Tap the orb to interrupt and speak";
    }
  }

  function stopAudioPlayback() {
    try { player.pause(); player.currentTime = 0; } catch (_) {}
    if ("speechSynthesis" in window) { try { window.speechSynthesis.cancel(); } catch (_) {} }
    if (orbState === "speaking") setOrbState("idle");
  }

  function speakFallbackTTS(text, lang) {
    if (!("speechSynthesis" in window) || !text) { setOrbState("idle"); return; }
    try {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = (lang === "telugu" || lang === "tenglish") ? "te-IN" : (lang === "hindi" || lang === "hinglish") ? "hi-IN" : "en-IN";
      u.onstart = () => setOrbState("speaking");
      u.onend = () => setOrbState("idle");
      u.onerror = () => setOrbState("idle");
      setOrbState("speaking");
      window.speechSynthesis.speak(u);
    } catch (_) { setOrbState("idle"); }
  }

  function playReplyAudio(audioB64, audioMime, text, lang) {
    lastReply = { audio_b64: audioB64, audio_mime: audioMime, text, lang };
    $("audio-controls").hidden = !text;
    if (!audioB64) { speakFallbackTTS(text, lang); return; }
    stopAudioPlayback();
    player.src = "data:" + (audioMime || "audio/wav") + ";base64," + audioB64;
    player.onplay = () => setOrbState("speaking");
    player.onended = () => setOrbState("idle");
    player.onerror = () => speakFallbackTTS(text, lang);
    const p = player.play();
    if (p && typeof p.catch === "function") p.catch(() => setOrbState("idle"));
  }

  function startLevelMeter(stream) {
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      audioCtx = new AC();
      const src = audioCtx.createMediaStreamSource(stream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      src.connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);
      const ring1 = document.querySelector(".ring-1");
      const tick = () => {
        if (orbState !== "listening") { if (ring1) ring1.style.transform = ""; return; }
        analyser.getByteFrequencyData(data);
        let sum = 0; for (let i = 0; i < data.length; i++) sum += data[i];
        const scale = 1 + Math.min(0.28, (sum / data.length) / 260);
        if (ring1) ring1.style.transform = "scale(" + scale.toFixed(3) + ")";
        levelRaf = requestAnimationFrame(tick);
      };
      tick();
    } catch (_) {}
  }

  function stopLevelMeter() {
    if (levelRaf) cancelAnimationFrame(levelRaf);
    levelRaf = null;
    const ring1 = document.querySelector(".ring-1");
    if (ring1) ring1.style.transform = "";
    if (audioCtx) { try { audioCtx.close(); } catch (_) {} audioCtx = null; }
  }

  function blobToBase64(blob) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onloadend = () => {
        const res = String(reader.result || "");
        const idx = res.indexOf(",");
        resolve(idx >= 0 ? res.slice(idx + 1) : res);
      };
      reader.onerror = reject;
      reader.readAsDataURL(blob);
    });
  }

  async function startRecording(target = "main") {
    recordingTarget = target;
    setError("");
    $("modal-voice-err").hidden = true;
    stopAudioPlayback();
    unlockAudio();

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      const msg = "Microphone unavailable. On a phone, open ClaimVoice over HTTPS (./start.sh --phone), or use the form/Fallback drawer.";
      if (target === "modal_new") { $("modal-voice-err").textContent = msg; $("modal-voice-err").hidden = false; }
      else setError(msg);
      return;
    }
    try {
      mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (_) {
      const msg = "Microphone permission was denied. Allow mic access in browser settings.";
      if (target === "modal_new") { $("modal-voice-err").textContent = msg; $("modal-voice-err").hidden = false; }
      else setError(msg);
      return;
    }

    chosenMime = pickRecorderMime();
    recordedChunks = [];
    try {
      mediaRecorder = chosenMime ? new MediaRecorder(mediaStream, { mimeType: chosenMime }) : new MediaRecorder(mediaStream);
    } catch (_) {
      mediaRecorder = new MediaRecorder(mediaStream);
    }

    mediaRecorder.ondataavailable = (e) => { if (e.data && e.data.size > 0) recordedChunks.push(e.data); };
    mediaRecorder.onstop = async () => {
      stopLevelMeter();
      if (mediaStream) { mediaStream.getTracks().forEach((t) => t.stop()); mediaStream = null; }
      const mime = (mediaRecorder && mediaRecorder.mimeType) || chosenMime || "audio/webm";
      const blob = new Blob(recordedChunks, { type: mime });
      if (blob.size < 400) {
        if (recordingTarget === "modal_new") {
          $("btn-modal-voice").classList.remove("recording");
          $("modal-voice-label").textContent = "Tap to speak new patient";
        } else {
          setOrbState("idle");
          setError("Recording was too short. Tap, speak clearly, then tap to stop.");
        }
        return;
      }
      const b64 = await blobToBase64(blob);
      if (recordingTarget === "modal_new") {
        await submitVoiceNewPatient({ audio_b64: b64, mime_type: mime });
      } else {
        await sendVoiceTurn({ audio_b64: b64, mime_type: mime });
      }
    };

    mediaRecorder.start();
    if (target === "modal_new") {
      $("btn-modal-voice").classList.add("recording");
      $("modal-voice-label").textContent = "Listening… Tap to stop & create";
    } else {
      setOrbState("listening");
      startLevelMeter(mediaStream);
    }
  }

  function stopRecording() {
    unlockAudio();
    if (mediaRecorder && mediaRecorder.state === "recording") {
      if (recordingTarget === "modal_new") {
        $("btn-modal-voice").classList.remove("recording");
        $("modal-voice-label").textContent = "Creating patient & checking PM-JAY…";
      } else {
        setOrbState("thinking");
      }
      mediaRecorder.stop();
    }
  }

  // ---------------------------------------------------------------------------
  // API Calls
  // ---------------------------------------------------------------------------

  async function loadPatients() {
    const r = await fetch("/api/voice/patients");
    const d = await r.json();
    patientsList = d.patients || [];
    aiReady = !!d.ai_ready;
    renderPatientsList();
    renderAIPills();
  }

  async function openCase(cid) {
    stopAudioPlayback();
    setError("");
    const r = await fetch("/api/voice/patients/" + encodeURIComponent(cid));
    if (!r.ok) { setError("Could not load patient case."); return; }
    const d = await r.json();
    activeCaseId = cid;
    activeCase = d.case;
    aiReady = !!d.ai_ready;
    screen = "case";
    activeSubtab = "overview";
    $("audio-controls").hidden = true;
    setOrbState("idle");
    renderScreen();
  }

  async function openWard() {
    stopAudioPlayback();
    setError("");
    const r = await fetch("/api/voice/ward");
    const d = await r.json();
    wardState = d.ward;
    aiReady = !!d.ai_ready;
    screen = "ward";
    $("audio-controls").hidden = true;
    setOrbState("idle");
    renderScreen();
  }

  async function submitVoiceNewPatient(payload) {
    try {
      const r = await fetch("/api/voice/patients/voice-new", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || "Could not register patient by voice");
      closeModal();
      activeCaseId = d.case.id;
      activeCase = d.case;
      screen = "case";
      activeSubtab = "overview";
      cacheLastAudio(d.case.messages, d);
      renderScreen();
      playReplyAudio(d.audio_b64, d.audio_mime, d.reply, d.detected_language);
    } catch (err) {
      $("btn-modal-voice").classList.remove("recording");
      $("modal-voice-label").textContent = "Tap to speak new patient";
      $("modal-voice-err").textContent = err.message || "Voice registration failed.";
      $("modal-voice-err").hidden = false;
    }
  }

  function cacheLastAudio(messages, resp) {
    if (resp.audio_b64 && messages && messages.length) {
      const m = messages[messages.length - 1];
      audioCache.set(m.at + "|" + m.text, { b64: resp.audio_b64, mime: resp.audio_mime || "audio/wav", lang: resp.detected_language || "english" });
    }
  }

  async function sendVoiceTurn(payload) {
    setError("");
    setOrbState("thinking");
    const endpoint = screen === "ward"
      ? "/api/voice/ward/voice"
      : "/api/voice/patients/" + encodeURIComponent(activeCaseId) + "/voice";
    try {
      const r = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || "Voice request failed");

      if (screen === "ward") {
        wardState = d.ward;
        cacheLastAudio(wardState.messages, d);
      } else {
        activeCase = d.case;
        cacheLastAudio(activeCase.messages, d);
      }
      renderScreen();
      playReplyAudio(d.audio_b64, d.audio_mime, d.reply, d.detected_language);
    } catch (err) {
      setOrbState("idle");
      setError(err.message || "Couldn't reach Voice AI.");
    }
  }

  async function runStageAction(action) {
    if (!activeCaseId) return;
    setError("");
    try {
      const r = await fetch("/api/voice/patients/" + encodeURIComponent(activeCaseId) + "/stage", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || "Stage update failed");
      activeCase = d.case;
      renderScreen();
    } catch (err) {
      setError(err.message || "Stage update failed.");
    }
  }

  function copyWithFeedback(btn, text) {
    const done = () => {
      const orig = btn.textContent;
      btn.textContent = "Copied ✓";
      btn.classList.add("copied");
      setTimeout(() => { btn.textContent = orig; btn.classList.remove("copied"); }, 1600);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(() => {
        const ta = document.createElement("textarea");
        ta.value = text; document.body.appendChild(ta); ta.select();
        try { document.execCommand("copy"); } catch (_) {}
        document.body.removeChild(ta); done();
      });
    } else {
      done();
    }
  }

  async function uploadProofFile(file, docTypeHint) {
    if (!file || !activeCaseId) return;
    setError("");
    unlockAudio();
    setOrbState("thinking");
    $("orb-title").textContent = "Reading report photo…";
    $("orb-sub").textContent = "Extracting visible facts & updating PM-JAY checklist";
    try {
      const b64 = await blobToBase64(file);
      const r = await fetch("/api/voice/patients/" + encodeURIComponent(activeCaseId) + "/proof", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image_b64: b64,
          mime_type: file.type || "image/jpeg",
          doc_type: docTypeHint || null,
        }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || "Could not read report photo");
      activeCase = d.case;
      cacheLastAudio(activeCase.messages, d);
      renderScreen();
      playReplyAudio(d.audio_b64, d.audio_mime, d.reply, d.detected_language);
    } catch (err) {
      setOrbState("idle");
      setError(err.message || "Couldn't read that photo.");
    } finally {
      pendingProofDocType = null;
      $("proof-file-input").value = "";
    }
  }

  // ---------------------------------------------------------------------------
  // Rendering
  // ---------------------------------------------------------------------------

  const LANG_BADGE = { english: "English", hindi: "Hindi", hinglish: "Hinglish", telugu: "Telugu", tenglish: "Tenglish" };

  function renderAIPills() {
    for (const [pillId, txtId] of [["home-ai-pill", "home-ai-text"], ["ai-pill", "ai-pill-text"]]) {
      const p = $(pillId), t = $(txtId);
      if (!p || !t) continue;
      p.className = "ai-pill " + (aiReady ? "ready" : "offline");
      t.textContent = aiReady ? "Voice AI Ready" : "Voice AI Offline";
    }
  }

  function renderScreen() {
    renderAIPills();
    $("nav-patients").classList.toggle("active", screen !== "ward");
    $("nav-ward").classList.toggle("active", screen === "ward");

    $("screen-patients").hidden = screen !== "patients";
    $("screen-workspace").hidden = screen === "patients";

    if (screen === "patients") {
      renderPatientsList();
      return;
    }

    $("case-bar").hidden = screen !== "case";
    $("view-case").hidden = screen !== "case";
    $("view-ward").hidden = screen !== "ward";
    $("orb-proof-row").hidden = screen !== "case";

    renderSamples();
    if (screen === "case" && activeCase) {
      renderCaseWorkspace(activeCase);
      renderConversation(activeCase.messages);
    } else if (screen === "ward" && wardState) {
      renderWard(wardState);
      renderConversation(wardState.messages);
    }
  }

  function renderPatientsList() {
    const grid = $("patients-grid");
    if (!patientsList.length) {
      grid.innerHTML = '<div class="convo-empty">No PM-JAY patients yet. Tap <strong>+ New Patient</strong> to start.</div>';
      return;
    }
    grid.innerHTML = patientsList.map((c) => {
      const pt = c.patient || {};
      const pkg = c.package;
      const checkCls = c.checklist_total > 0 ? (c.missing.length === 0 ? "ok" : "warn") : "";
      const checkTxt = c.checklist_total > 0
        ? (c.missing.length === 0 ? c.checklist_done + "/" + c.checklist_total + " complete" : c.checklist_done + "/" + c.checklist_total + " · Missing " + c.missing.length)
        : "No clinical note yet";
      const alertHtml = (c.alerts || []).map((a) => '<span class="alert-badge">' + esc(a.label) + "</span>").join("");

      return (
        '<button type="button" class="pt-card" data-cid="' + esc(c.id) + '">' +
        '<div class="pt-card-top">' +
        '<div><div class="pt-name">' + esc(pt.name) + '</div>' +
        '<div class="pt-meta">' + esc((pt.age || "") + (pt.sex || "")) + (pt.bed ? " · " + esc(pt.bed) : "") + " · " + esc(pt.card_id || "PM-JAY") + "</div></div>" +
        '<span class="status-pill status-' + esc(c.stage_tone) + '">' + esc(c.stage_badge) + "</span>" +
        "</div>" +
        '<div class="pt-card-mid">' +
        '<span class="pt-pkg">' + (pkg ? esc(pkg.code + " · " + pkg.name) : "Package pending diagnosis") + "</span>" +
        '<span class="pt-rate">' + (pkg ? "₹" + Number(pkg.amount || 0).toLocaleString("en-IN") : "—") + "</span>" +
        "</div>" +
        '<div class="pt-card-foot">' +
        '<span class="pt-check-pill ' + checkCls + '">' + esc(checkTxt) + "</span>" +
        (alertHtml ? '<div class="alert-row" style="margin:0">' + alertHtml + "</div>" : "<span>Open voice case →</span>") +
        "</div>" +
        "</button>"
      );
    }).join("");

    grid.querySelectorAll(".pt-card").forEach((el) => {
      el.addEventListener("click", () => openCase(el.getAttribute("data-cid")));
    });
  }

  function renderSamples() {
    const box = $("sample-chips");
    let list = [];
    if (screen === "ward") {
      list = [
        { label: "Hinglish: Multi-bed sweep", text: "Bed 12 Lakshmi Devi ka temperature 102.2 hai, pulse 104, nahi 102, SpO2 97. Bed 2 Suresh Babu ka SpO2 92 ho gaya hai." },
        { label: "Telugu: Who has fever?", text: "వార్డులో ఎవరికి జ్వరం ఉంది?" },
        { label: "Hindi: Patient count", text: "Mere under kitne patients hain?" },
      ];
    } else if (activeCase && activeCase.stage_step >= 2) {
      list = [
        { label: "EN: Dictate discharge & bill", text: "Discharge " + activeCase.patient.name + " today, 3 days stay, recovered well, stable on oral meds, final bill 20000." },
        { label: "Confirm final claim", text: "Yes, finalize the claim." },
      ];
    } else {
      list = [
        { label: "Hinglish: Appendicitis note", text: "Do din se right side pet mein dard aur bukhar hai. BP 120/80, pulse 92, SpO2 98. USG mein inflamed appendix dikha. Diagnosis acute appendicitis hai, lap appendicectomy plan hai, 2 din ka stay." },
        { label: "Fill WBC: 14,500", text: "WBC count 14500 hai." },
        { label: "Confirm Pre-Auth", text: "Haan, theek hai, finalize kar do." },
        { label: "Hinglish: TMS Query", text: "TMS ne query bheji hai, WBC report aur 2 din stay ka reason maang rahe hain." },
      ];
    }
    box.innerHTML = "";
    list.forEach((s) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "sample-chip";
      btn.textContent = s.label;
      btn.addEventListener("click", () => { unlockAudio(); sendVoiceTurn({ text: s.text }); });
      box.appendChild(btn);
    });
  }

  function renderConversation(messages) {
    const log = $("convo-log");
    if (!messages || !messages.length) {
      log.innerHTML = screen === "ward"
        ? '<div class="convo-empty"><strong>Try saying:</strong> "Bed 12 Lakshmi Devi ka temp 102.2 hai, pulse 104 nahi 102" — or ask <strong>"Evariki jwaram undi?"</strong></div>'
        : '<div class="convo-empty"><strong>Try speaking:</strong> Clinical notes, missing labs (like WBC count), "yes" to confirm, or <strong>"Discharge today, 3 days stay, recovered well, final bill 20,000"</strong>.</div>';
      return;
    }
    log.innerHTML = "";
    messages.forEach((m) => {
      const div = document.createElement("div");
      div.className = "bubble " + (m.role === "user" ? "user" : "agent");
      const langLabel = LANG_BADGE[m.language] || m.language || "";
      const cached = audioCache.get(m.at + "|" + m.text);
      const meta = document.createElement("div");
      meta.className = "bubble-meta";
      meta.innerHTML = "<span>" + (m.role === "user" ? "You" : "ClaimVoice") + "</span>" + (langLabel ? '<span class="lang-pill">' + esc(langLabel) + "</span>" : "");
      if (m.role === "agent") {
        const acts = document.createElement("span");
        acts.className = "bubble-actions";
        if (m.copy_text) {
          const cpBtn = document.createElement("button");
          cpBtn.type = "button";
          cpBtn.className = "bubble-copy";
          cpBtn.textContent = "Copy Reply";
          cpBtn.addEventListener("click", () => copyWithFeedback(cpBtn, m.copy_text));
          acts.appendChild(cpBtn);
        }
        const playBtn = document.createElement("button");
        playBtn.type = "button";
        playBtn.className = "bubble-play";
        playBtn.textContent = "Play";
        playBtn.addEventListener("click", () => {
          unlockAudio();
          if (cached) playReplyAudio(cached.b64, cached.mime, m.text, cached.lang);
          else speakFallbackTTS(m.text, m.language || "english");
        });
        acts.appendChild(playBtn);
        meta.appendChild(acts);
      }
      const body = document.createElement("div");
      body.textContent = m.text;
      div.appendChild(meta);
      div.appendChild(body);
      log.appendChild(div);
    });
    log.scrollTop = log.scrollHeight;
  }

  function setKV(id, val) {
    const el = $(id);
    if (val && String(val).trim()) { el.textContent = String(val); el.classList.remove("empty"); }
    else { el.textContent = "—"; el.classList.add("empty"); }
  }

  function renderCaseWorkspace(c) {
    const pt = c.patient || {};
    $("cb-name").textContent = pt.name || "Patient";
    $("cb-meta").textContent = [pt.age ? pt.age + (pt.sex || "") : "", pt.bed, pt.card_id].filter(Boolean).join(" · ");

    [1, 2, 3].forEach((n) => {
      const el = $("step-" + n);
      el.className = "step-pill" + (c.stage_step > n ? " done" : c.stage_step === n ? " current" : "");
    });

    const sp = $("case-status-pill");
    sp.textContent = c.stage_badge;
    sp.className = "status-pill status-" + c.stage_tone;

    // Subtab visibility
    document.querySelectorAll(".subtab").forEach((b) => b.classList.toggle("active", b.getAttribute("data-subtab") === activeSubtab));
    $("subtab-overview").hidden = activeSubtab !== "overview";
    $("subtab-packages").hidden = activeSubtab !== "packages";
    $("subtab-pdfs").hidden = activeSubtab !== "pdfs";

    // Tab 1: Overview & Checklist
    $("doc-patient-name").textContent = pt.name;
    const vit = c.vitals || {};
    $("doc-patient-meta").textContent =
      "BP " + (vit.bp || "—") + " · Pulse " + (vit.pulse ?? "—") + " · Temp " + (vit.temp_f != null ? vit.temp_f + "°F" : "—") + " · SpO2 " + (vit.spo2 != null ? vit.spo2 + "%" : "—");
    const alertBox = $("doc-ward-alerts");
    if (c.alerts && c.alerts.length) {
      alertBox.hidden = false;
      alertBox.innerHTML = c.alerts.map((a) => '<span class="alert-badge">' + esc(a.label) + "</span>").join("");
    } else {
      alertBox.hidden = true;
    }

    const pkgCard = $("doc-pkg-card");
    if (c.package) {
      pkgCard.classList.remove("empty");
      $("doc-pkg-name").textContent = c.package.code + " · " + c.package.name;
      $("doc-pkg-rate").textContent = "₹" + Number(c.package.amount || 0).toLocaleString("en-IN");
    } else {
      pkgCard.classList.add("empty");
      $("doc-pkg-name").textContent = "Pending diagnosis";
      $("doc-pkg-rate").textContent = "—";
    }

    const flagsBox = $("doc-flags");
    if (c.flags && c.flags.length) { flagsBox.hidden = false; flagsBox.textContent = c.flags.map((f) => f.message).join(" "); }
    else { flagsBox.hidden = true; }

    const f = c.fields || {};
    const val = (k) => (f[k] && f[k].value != null ? f[k].value : "");
    setKV("kv-diagnosis", val("diagnosis"));
    setKV("kv-procedure", val("procedure"));
    setKV("kv-history", val("history"));

    const v = val("vitals");
    if (v && typeof v === "object") {
      const bits = [];
      if (v.bp) bits.push("BP " + v.bp);
      if (v.pulse != null) bits.push("Pulse " + v.pulse);
      if (v.spo2 != null) bits.push("SpO2 " + v.spo2 + "%");
      if (v.temp) bits.push("Temp " + v.temp);
      setKV("kv-vitals", bits.join(" · "));
    } else {
      setKV("kv-vitals", "");
    }

    const labs = val("labs");
    if (labs && typeof labs === "object") {
      setKV("kv-labs", Object.entries(labs).filter(([, lv]) => lv).map(([lk, lv]) => lk.toUpperCase().replace("_", " ") + ": " + lv).join(" · "));
    } else {
      setKV("kv-labs", "");
    }
    const los = val("los_days");
    setKV("kv-stay", los ? los + (Number(los) === 1 ? " day" : " days") : "");

    const list = c.checklist || [];
    $("checklist-count").textContent = c.checklist_done + " / " + c.checklist_total;
    $("checklist-bar").style.width = list.length ? Math.round((c.checklist_done / list.length) * 100) + "%" : "0%";
    $("doc-checklist").innerHTML = list.length
      ? list.map((i) => '<li class="check-item ' + (i.done ? "done" : "missing") + '"><span>' + esc(i.label) + '</span><span class="check-badge">' + (i.done ? "✓ Done" : "Missing") + "</span></li>").join("")
      : '<li class="check-item"><span>Speak a clinical note to load the PM-JAY checklist</span></li>';

    // Tab 2: Packages & Discharge
    $("pkg-detail-box").innerHTML = c.package
      ? '<div class="detail-row"><span>Package Code</span><b>' + esc(c.package.code) + "</b></div>" +
        '<div class="detail-row"><span>Package Name</span><b>' + esc(c.package.name) + "</b></div>" +
        '<div class="detail-row"><span>Specialty</span><b>' + esc(c.package.specialty || "General") + "</b></div>" +
        '<div class="detail-row"><span>HBP 2022 Rate Basis</span><b>' + esc(c.package.basis) + "</b></div>" +
        '<div class="detail-row"><span>Approved Package Amount</span><b>₹' + Number(c.package.amount || 0).toLocaleString("en-IN") + "</b></div>"
      : '<div style="color:var(--muted)">No PM-JAY package matched yet. Speak the diagnosis and planned procedure to match automatically.</div>';

    const dis = c.discharge || {};
    const summEntries = Object.entries(dis.summary || {});
    $("discharge-detail-box").innerHTML =
      '<div class="detail-row"><span>Current Stage</span><b>' + esc(c.stage_badge) + "</b></div>" +
      '<div class="detail-row"><span>Final Bill / Claim</span><b>₹' + Number(dis.bill_amount || 0).toLocaleString("en-IN") + "</b></div>" +
      (summEntries.length
        ? summEntries.map(([k, v]) => '<div class="detail-row"><span>' + esc(k) + "</span><b>" + esc(v) + "</b></div>").join("")
        : '<div style="color:var(--muted);padding-top:8px">Not discharged yet. Say: "Discharge today, 3 days stay, recovered well, final bill 20,000".</div>');

    const actRow = $("stage-actions-row");
    actRow.innerHTML = "";
    if (c.stage_step === 1) {
      const b = document.createElement("button");
      b.className = "action-btn solid";
      b.textContent = "Admit Patient to Ward";
      b.addEventListener("click", () => runStageAction("admit"));
      actRow.appendChild(b);
    }
    if (c.stage_step <= 2) {
      const b = document.createElement("button");
      b.className = "action-btn";
      b.textContent = "Start Discharge & Final Claim";
      b.addEventListener("click", () => runStageAction("start_discharge"));
      actRow.appendChild(b);
    }
    if (c.stage === "discharged") {
      const b = document.createElement("button");
      b.className = "action-btn solid";
      b.textContent = "Finalize Final Claim";
      b.addEventListener("click", () => runStageAction("finalize_claim"));
      actRow.appendChild(b);
    }
    if (!actRow.children.length) {
      actRow.innerHTML = '<span style="font-size:0.84rem;color:var(--ok);font-weight:700">✓ Final PM-JAY claim finalized — ready for hand-off.</span>';
    }

    // Tab 3: Hand-offs & PDFs (Clean, Minimal-Text Submission View)
    const ex = c.exports || {};
    const slots = c.proof_slots || [];
    const proofsDone = slots.filter((s) => s.done).length;
    const clinOk = c.checklist_total > 0 && c.missing.length === 0;
    const proofOk = slots.length > 0 && proofsDone === slots.length;

    $("readiness-bar").innerHTML =
      '<span class="ready-pill ' + (clinOk ? "ok" : "warn") + '">Clinical: ' + c.checklist_done + "/" + c.checklist_total + (clinOk ? " ✓" : "") + "</span>" +
      '<span class="ready-pill ' + (proofOk ? "ok" : "warn") + '">Proofs: ' + proofsDone + "/" + slots.length + (proofOk ? " ✓" : "") + "</span>";

    const chipsRow = $("proof-chips-row");
    chipsRow.innerHTML = "";
    slots.forEach((s) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "proof-chip" + (s.done ? " done" : "");
      btn.textContent = (s.done ? "✓ " : "+ ") + (s.title || s.label);
      btn.title = s.done ? "Attached (tap to replace or add another)" : "Tap to attach " + s.label;
      btn.addEventListener("click", () => {
        pendingProofDocType = s.key;
        $("proof-file-input").click();
      });
      chipsRow.appendChild(btn);
    });

    const so = c.signoff || {};
    $("signoff-strip").innerHTML =
      '<div><span class="signoff-who">' + esc(so.doctor || "Dr. Ananya Rao") + '</span> <span class="signoff-reg">· ' + esc(so.reg_no || "") + "</span></div>" +
      '<span class="status-pill ' + (so.signed ? "status-finalized" : "status-idle") + '">' + esc(so.label || "Pending voice OK") + "</span>";

    const proofCount = (c.proofs || []).length;
    const preauthLabel = proofCount > 0 ? "Download Pre-Auth PDF (" + proofCount + (proofCount === 1 ? " proof)" : " proofs)") : "Download Pre-Auth PDF";
    $("downloads-row").innerHTML =
      '<a class="pdf-btn primary-dl" href="' + esc(ex.preauth_pdf) + '" target="_blank" rel="noopener">' + esc(preauthLabel) + "</a>" +
      '<a class="pdf-btn secondary" href="' + esc(ex.discharge_pdf) + '" target="_blank" rel="noopener">Discharge PDF</a>' +
      '<a class="pdf-btn secondary" href="' + esc(ex.claim_pdf) + '" target="_blank" rel="noopener">Final Claim PDF</a>' +
      '<a class="pdf-btn secondary" href="' + esc(ex.claim_ready ? ex.nhcx_claim : ex.nhcx_preauth) + '" target="_blank" rel="noopener">NHCX JSON</a>';

    const queries = c.payer_queries || [];
    const qBox = $("tms-query-box");
    if (queries.length) {
      const latest = queries[queries.length - 1];
      qBox.hidden = false;
      qBox.innerHTML =
        '<div class="tms-query-head"><span class="card-kicker" style="margin:0">TMS Query Reply</span><button id="btn-copy-query" type="button" class="copy-mini">Copy Reply</button></div>' +
        '<div class="tms-query-text">' + esc(latest.reply) + "</div>";
      $("btn-copy-query").addEventListener("click", (ev) => copyWithFeedback(ev.currentTarget, latest.reply));
    } else {
      qBox.hidden = true;
    }

    const tmsList = $("tms-fields-list");
    tmsList.innerHTML = "";
    (c.tms_fields || []).forEach((row) => {
      const div = document.createElement("div");
      div.className = "tms-row";
      div.innerHTML = '<span class="tms-k">' + esc(row.label) + '</span><span class="tms-v">' + esc(row.value) + "</span>";
      const cp = document.createElement("button");
      cp.type = "button";
      cp.className = "copy-mini";
      cp.textContent = "Copy";
      cp.addEventListener("click", () => copyWithFeedback(cp, row.value));
      div.appendChild(cp);
      tmsList.appendChild(div);
    });
  }

  function renderWard(ward) {
    const beds = ward.beds || [];
    const hi = new Set(ward.highlighted_ids || []);
    const totalAlerts = beds.reduce((acc, b) => acc + (b.alerts || []).length, 0);
    const pill = $("nurse-alert-pill");
    if (totalAlerts > 0) {
      pill.textContent = totalAlerts === 1 ? "1 alert" : totalAlerts + " alerts";
      pill.className = "status-pill status-alert";
    } else {
      pill.textContent = "All stable";
      pill.className = "status-pill status-ok";
    }

    const grid = $("ward-grid");
    grid.innerHTML = beds.map((b) => {
      const v = b.vitals || {};
      const alerts = b.alerts || [];
      const hasFever = alerts.some((a) => a.kind === "fever");
      const hasLowSpo2 = alerts.some((a) => a.kind === "low_spo2");
      const hasHighPulse = alerts.some((a) => a.kind === "high_pulse");
      const hasBp = alerts.some((a) => a.kind === "low_bp" || a.kind === "high_bp");
      const cls = ["bed-card", alerts.length ? "has-alert" : "", hi.has(b.case_id) ? "highlighted" : ""].filter(Boolean).join(" ");
      return (
        '<article class="' + cls + '">' +
        '<div class="bed-top"><span class="bed-tag">' + esc(b.bed_label) + '</span><span class="patient-meta">' + b.age + b.sex + "</span></div>" +
        '<div class="bed-name">' + esc(b.patient_name) + "</div>" +
        '<div class="bed-dx">' + esc(b.diagnosis) + "</div>" +
        '<div class="vitals-row">' +
        '<div class="vital-pill ' + (hasBp ? "bad" : "") + '"><span class="vital-k">BP</span><span class="vital-v">' + esc(v.bp || "—") + "</span></div>" +
        '<div class="vital-pill ' + (hasHighPulse ? "bad" : "") + '"><span class="vital-k">Pulse</span><span class="vital-v">' + esc(v.pulse ?? "—") + "</span></div>" +
        '<div class="vital-pill ' + (hasFever ? "bad" : "") + '"><span class="vital-k">Temp</span><span class="vital-v">' + esc(v.temp_f != null ? v.temp_f + "°" : "—") + "</span></div>" +
        '<div class="vital-pill ' + (hasLowSpo2 ? "bad" : "") + '"><span class="vital-k">SpO2</span><span class="vital-v">' + esc(v.spo2 != null ? v.spo2 + "%" : "—") + "</span></div>" +
        "</div>" +
        (alerts.length ? '<div class="alert-row">' + alerts.map((a) => '<span class="alert-badge ' + (a.severity === "warn" ? "warn" : "") + '">' + esc(a.label) + "</span>").join("") + "</div>" : "") +
        '<div class="bed-foot"><span class="bed-note">' + esc(b.note || b.stage_badge) + '</span><button type="button" class="open-case-link" data-cid="' + esc(b.case_id) + '">Open case →</button></div>' +
        "</article>"
      );
    }).join("");

    grid.querySelectorAll(".open-case-link").forEach((btn) => {
      btn.addEventListener("click", () => openCase(btn.getAttribute("data-cid")));
    });
  }

  // Modal helpers
  function openModal() {
    $("modal-voice-err").hidden = true;
    $("btn-modal-voice").classList.remove("recording");
    $("modal-voice-label").textContent = "Tap to speak new patient";
    $("new-patient-modal").hidden = false;
  }
  function closeModal() {
    if (mediaRecorder && mediaRecorder.state === "recording" && recordingTarget === "modal_new") {
      try { mediaRecorder.stop(); } catch (_) {}
    }
    $("new-patient-modal").hidden = true;
  }

  // Event bindings
  $("brand-home").addEventListener("click", async () => { screen = "patients"; await loadPatients(); renderScreen(); });
  $("nav-patients").addEventListener("click", async () => { screen = "patients"; await loadPatients(); renderScreen(); });
  $("nav-ward").addEventListener("click", () => openWard());
  $("btn-back-patients").addEventListener("click", async () => { screen = "patients"; await loadPatients(); renderScreen(); });

  $("btn-new-patient").addEventListener("click", openModal);
  $("modal-close").addEventListener("click", closeModal);
  $("new-patient-modal").addEventListener("click", (e) => { if (e.target === $("new-patient-modal")) closeModal(); });

  $("btn-modal-voice").addEventListener("click", () => {
    if (mediaRecorder && mediaRecorder.state === "recording" && recordingTarget === "modal_new") stopRecording();
    else startRecording("modal_new");
  });

  $("new-patient-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = $("np-name").value.trim();
    if (!name) return;
    const r = await fetch("/api/voice/patients", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name,
        age: Number($("np-age").value) || 40,
        sex: $("np-sex").value || "M",
        card_id: $("np-card").value.trim(),
        bed: $("np-bed").value.trim(),
      }),
    });
    const d = await r.json();
    if (r.ok && d.case) {
      $("new-patient-form").reset();
      closeModal();
      await openCase(d.case.id);
    }
  });

  $("voice-orb").addEventListener("click", () => {
    if (orbState === "thinking") return;
    if (orbState === "listening") stopRecording();
    else startRecording("main");
  });

  document.querySelectorAll(".subtab").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeSubtab = btn.getAttribute("data-subtab");
      if (activeCase) renderCaseWorkspace(activeCase);
    });
  });

  $("btn-reset").addEventListener("click", async () => {
    stopAudioPlayback();
    setError("");
    audioCache.clear();
    const r = await fetch("/api/voice/reset", { method: "POST" });
    if (r.ok) {
      const d = await r.json();
      patientsList = d.patients || [];
      wardState = d.ward;
      screen = "patients";
      activeCaseId = null;
      activeCase = null;
      renderScreen();
    }
  });

  $("btn-replay").addEventListener("click", () => {
    unlockAudio();
    if (lastReply.text) playReplyAudio(lastReply.audio_b64, lastReply.audio_mime, lastReply.text, lastReply.lang);
  });
  $("btn-stop-audio").addEventListener("click", stopAudioPlayback);

  $("fallback-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const txt = $("fallback-input").value.trim();
    if (!txt || orbState === "thinking") return;
    unlockAudio();
    $("fallback-input").value = "";
    sendVoiceTurn({ text: txt });
  });

  // Boot
  loadPatients().then(renderScreen);

  if ($("btn-attach-proof")) {
    $("btn-attach-proof").addEventListener("click", () => {
      if (state.screen === "case" && state.activeCaseId) triggerProofPicker();
    });
  }
  if ($("proof-file-input")) {
    $("proof-file-input").addEventListener("change", (ev) => {
      const f = ev.target && ev.target.files && ev.target.files[0];
      if (f) handleProofFile(f);
      ev.target.value = "";
    });
  }

})();
