/* ClaimVoice v5 — Guided Voice AI Flow */
(() => {
  "use strict";

  const appEl = document.getElementById("app");
  const proofInput = document.getElementById("proofFileInput");
  const toastEl = document.getElementById("toast");

  // Application state
  const state = {
    view: "home", // "welcome" | "home" | "case" | "nurse"
    homeTab: "needs", // "needs" | "all"
    aiReady: true,
    patients: [],
    activeCase: null,
    activeStep: 1, // 1..4
    ward: { beds: [], messages: [], highlighted_ids: [] },
    tmsDrawerOpen: false,
    recordingTarget: null, // null | "case" | "nurse" | "home" | "new_patient" | "tms_query"
    thinking: false,
    liveText: "",
    liveLang: "English",
    lastAudio: null, // { b64, mime, text, lang }
    pendingProofType: null,
    tmsQueryResult: null,
    toastTimer: null,
  };

  // Audio recording + live speech preview + waveform
  let mediaRecorder = null;
  let audioChunks = [];
  let mediaStream = null;
  let speechRec = null;
  let audioCtx = null;
  let analyser = null;
  let waveRaf = null;
  let sharedPlayer = null;

  function unlockAudio() {
    try {
      if (!sharedPlayer) sharedPlayer = new Audio();
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx && !audioCtx) audioCtx = new AudioCtx();
      if (audioCtx && audioCtx.state === "suspended") audioCtx.resume().catch(() => {});
    } catch (_) {}
  }

  function showToast(msg, ms = 2800) {
    toastEl.textContent = msg;
    toastEl.hidden = false;
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => { toastEl.hidden = true; }, ms);
  }

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function initials(name) {
    const parts = String(name || "P").trim().split(/\s+/);
    return ((parts[0]?.[0] || "") + (parts[1]?.[0] || "")).toUpperCase() || "PT";
  }

  function formatToday() {
    try {
      return new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "short" });
    } catch (_) {
      return "Today";
    }
  }

  function pickRecorderMime() {
    if (typeof MediaRecorder === "undefined") return "";
    for (const m of ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"]) {
      try { if (MediaRecorder.isTypeSupported(m)) return m; } catch (_) {}
    }
    return "";
  }

  function blobToBase64(blob) {
    return new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onloadend = () => {
        const res = String(r.result || "");
        const idx = res.indexOf(",");
        resolve(idx >= 0 ? res.slice(idx + 1) : res);
      };
      r.onerror = reject;
      r.readAsDataURL(blob);
    });
  }

  let ttsReqSeq = 0;
  async function playReplyAudio(audioB64, audioMime, fallbackText, langLabel) {
    const seq = ++ttsReqSeq;
    if (fallbackText) {
      state.lastAudio = { b64: audioB64 || null, mime: audioMime || "audio/wav", text: fallbackText, lang: langLabel || "English", blobUrl: null };
    }
    if (audioB64) {
      try {
        if (!sharedPlayer) sharedPlayer = new Audio();
        sharedPlayer.pause();
        sharedPlayer.src = "data:" + (audioMime || "audio/wav") + ";base64," + audioB64;
        sharedPlayer.currentTime = 0;
        const p = sharedPlayer.play();
        if (p && typeof p.catch === "function") p.catch(() => {});
        return;
      } catch (_) {}
    }
    if (fallbackText) {
      try {
        const r = await fetch("/api/voice/tts", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: fallbackText }),
        });
        if (seq !== ttsReqSeq) return;
        if (r.ok) {
          const blob = await r.blob();
          const url = URL.createObjectURL(blob);
          if (state.lastAudio && state.lastAudio.text === fallbackText) state.lastAudio.blobUrl = url;
          if (!sharedPlayer) sharedPlayer = new Audio();
          sharedPlayer.pause();
          sharedPlayer.src = url;
          sharedPlayer.currentTime = 0;
          const p = sharedPlayer.play();
          if (p && typeof p.catch === "function") p.catch(() => {});
          return;
        }
      } catch (_) {}
    }
    if (fallbackText && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(fallbackText);
        const l = String(langLabel || "").toLowerCase();
        u.lang = l.includes("telugu") ? "te-IN" : l.includes("hindi") ? "hi-IN" : "en-IN";
        window.speechSynthesis.speak(u);
      } catch (_) {}
    }
  }

  // Detect pills: when idle (!isLive), ONLY trust structured backend c.fields (never loose regexes!).
  // When actively recording (isLive=true), also tick strictly matched clinical phrases in liveText.
  function computeLivePills(c, liveText, isLive = false) {
    const f = (c && c.fields) || {};
    const t = isLive ? String(liveText || "").toLowerCase() : "";
    const hasDiag = Boolean(
      (f.diagnosis && f.diagnosis.value) ||
      (isLive && /\b(appendicitis|dengue|stemi|pneumonia|gastroenteritis|ketoacidosis|dka|typhoid|hernia|cholecystitis|gallstone|kidney stone|fracture|sepsis|malaria|cholelithiasis)\b/.test(t))
    );
    const hasSym = Boolean(
      (f.history && f.history.value) ||
      (isLive && /\b(pain|dard|vomiting|vomit|nausea|cough|breathlessness|loose motions|diarrhea|swelling|chest pain|burning|weakness|bukhar|jwaram)\b/.test(t))
    );
    const hasVit = Boolean(
      (f.vitals && f.vitals.value && Object.keys(f.vitals.value).length) ||
      (isLive && /(\bbp\b|\b\d{2,3}\s*\/\s*\d{2,3}\b|\bpulse\s*\d+|\bspo2\s*\d+|\btemp(?:erature)?\s*\d+)/.test(t))
    );
    const hasSurg = Boolean(
      (f.procedure && f.procedure.value) ||
      (f.labs && f.labs.value && Object.keys(f.labs.value).length) ||
      (isLive && /\b(laparoscopic|appendicectomy|appendectomy|surgery|operation|cholecystectomy|angioplasty|ptca|stent|usg|ultrasound|scan|2d echo|angiography|ecg|x-?ray|ct scan)\b/.test(t))
    );
    return [
      { key: "diagnosis", label: "Diagnosis", done: hasDiag },
      { key: "symptoms", label: "Symptoms", done: hasSym },
      { key: "vitals", label: "Vitals", done: hasVit },
      { key: "surgery", label: "Surgery / Scan", done: hasSurg },
    ];
  }

  // API Helpers
  async function apiJson(url, opts = {}) {
    const r = await fetch(url, opts);
    if (!r.ok) {
      let msg = "Request failed (" + r.status + ")";
      try { const j = await r.json(); if (j.detail) msg = j.detail; } catch (_) {}
      throw new Error(msg);
    }
    return r.json();
  }

  async function refreshStatusAndPatients() {
    const [st, pt] = await Promise.all([
      apiJson("/api/voice/status").catch(() => ({ voice_ai_ready: false })),
      apiJson("/api/voice/patients"),
    ]);
    state.aiReady = Boolean(st.voice_ai_ready ?? pt.ai_ready);
    state.patients = pt.patients || [];
    render();
  }

  async function openPatient(cid, forceStep = null) {
    const data = await apiJson("/api/voice/patients/" + encodeURIComponent(cid));
    state.aiReady = Boolean(data.ai_ready ?? state.aiReady);
    state.activeCase = data.case;
    state.activeStep = forceStep || data.case.guided_step || 1;
    state.view = "case";
    state.tmsDrawerOpen = false;
    state.liveText = "";
    render();
  }

  async function openNurseWard() {
    const data = await apiJson("/api/voice/ward");
    state.aiReady = Boolean(data.ai_ready ?? state.aiReady);
    state.ward = data.ward || { beds: [], messages: [], highlighted_ids: [] };
    state.view = "nurse";
    state.liveText = "";
    render();
  }

  // Recording & Live Speech Recognition
  async function toggleRecording(target) {
    unlockAudio();
    if (state.thinking) return;
    if (state.recordingTarget === target) {
      stopRecording();
      return;
    }
    if (state.recordingTarget) {
      stopRecording(true);
    }

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showToast("Microphone requires HTTPS or localhost in your browser.");
      return;
    }

    try {
      mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
      showToast("Microphone permission denied. Please allow mic access.");
      return;
    }

    state.recordingTarget = target;
    state.liveText = "";
    audioChunks = [];

    const mime = pickRecorderMime();
    try {
      mediaRecorder = mime ? new MediaRecorder(mediaStream, { mimeType: mime }) : new MediaRecorder(mediaStream);
    } catch (_) {
      mediaRecorder = new MediaRecorder(mediaStream);
    }

    mediaRecorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) audioChunks.push(ev.data);
    };

    mediaRecorder.onstop = async () => {
      const actualMime = (mediaRecorder && mediaRecorder.mimeType) || mime || "audio/webm";
      const blob = new Blob(audioChunks, { type: actualMime });
      cleanupStream();
      if (blob.size < 300) {
        state.recordingTarget = null;
        render();
        return;
      }
      await submitRecordedAudio(target, blob, actualMime);
    };

    mediaRecorder.start();
    startLiveSpeechRecognition(target);
    startWaveform(mediaStream);
    render();
  }

  function startLiveSpeechRecognition(target) {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) return;
    try {
      speechRec = new SR();
      speechRec.continuous = true;
      speechRec.interimResults = true;
      speechRec.lang = "en-IN";
      speechRec.onresult = (ev) => {
        let combined = "";
        for (let i = 0; i < ev.results.length; i++) {
          combined += ev.results[i][0].transcript + " ";
        }
        state.liveText = combined.trim();
        updateLiveTextDom(target);
      };
      speechRec.onerror = () => {};
      speechRec.start();
    } catch (_) {
      speechRec = null;
    }
  }

  function updateLiveTextDom(target) {
    if (target === "new_patient") {
      const el = document.getElementById("npLiveWords");
      if (el) { el.textContent = state.liveText || "Listening…"; el.hidden = false; }
      return;
    }
    if (target === "tms_query") {
      const box = document.getElementById("qmLiveBox");
      const tx = document.getElementById("qmLiveText");
      if (box && tx) { box.hidden = false; tx.textContent = state.liveText || "Listening…"; }
      return;
    }
    const txEl = document.getElementById("liveTranscriptText");
    if (txEl) {
      txEl.classList.remove("placeholder");
      const liveRaw = state.liveText || "Listening…";
      txEl.innerHTML = (txEl.closest(".yousaid-card") ? "“" + esc(liveRaw) + "”" : esc(liveRaw)) + '<span class="cursor-bar"></span>';
    }
    if (target === "case" && state.activeStep === 1 && state.activeCase) {
      const pills = computeLivePills(state.activeCase, state.liveText, true);
      const wrap = document.getElementById("step1Pills");
      if (wrap) {
        wrap.innerHTML = pills.map(p =>
          '<span class="pill ' + (p.done ? 'green' : 'neutral') + '">' + (p.done ? '✓ ' : '○ ') + esc(p.label) + '</span>'
        ).join("");
      }
      const stillEl = document.getElementById("stillNeededText");
      if (stillEl) {
        const rem = pills.filter(p => !p.done).map(p => p.label.toLowerCase());
        stillEl.innerHTML = rem.length ? 'Still needed: <b>' + esc(rem.join(", ")) + '</b>' : '<b>All key facts heard — tap orb when done</b>';
      }
    }
  }

  function startWaveform(stream) {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      if (!audioCtx) audioCtx = new AudioCtx();
      const src = audioCtx.createMediaStreamSource(stream);
      analyser = audioCtx.createAnalyser();
      analyser.fftSize = 64;
      src.connect(analyser);
      const buf = new Uint8Array(analyser.frequencyBinCount);
      const tick = () => {
        if (!analyser || !state.recordingTarget) return;
        analyser.getByteFrequencyData(buf);
        const bars = document.querySelectorAll("#liveWaveBars i");
        bars.forEach((bar, idx) => {
          const val = buf[(idx * 2) % buf.length] || 0;
          const h = Math.max(4, Math.min(22, Math.round((val / 255) * 24)));
          bar.style.height = h + "px";
        });
        waveRaf = requestAnimationFrame(tick);
      };
      waveRaf = requestAnimationFrame(tick);
    } catch (_) {}
  }

  function cleanupStream() {
    if (waveRaf) { cancelAnimationFrame(waveRaf); waveRaf = null; }
    analyser = null;
    if (speechRec) { try { speechRec.stop(); } catch (_) {} speechRec = null; }
    if (mediaStream) {
      mediaStream.getTracks().forEach(t => { try { t.stop(); } catch (_) {} });
      mediaStream = null;
    }
  }

  function stopRecording(cancelOnly = false) {
    if (speechRec) { try { speechRec.stop(); } catch (_) {} speechRec = null; }
    if (mediaRecorder && mediaRecorder.state !== "inactive") {
      if (cancelOnly) mediaRecorder.onstop = () => { cleanupStream(); };
      try { mediaRecorder.stop(); } catch (_) { cleanupStream(); }
    } else {
      cleanupStream();
    }
    if (cancelOnly) {
      state.recordingTarget = null;
      render();
    }
  }

  async function submitRecordedAudio(target, blob, mime) {
    state.recordingTarget = null;
    state.thinking = true;
    render();
    try {
      const audio_b64 = await blobToBase64(blob);
      const payload = { audio_b64, mime_type: mime, skip_tts: true };

      if (target === "home") {
        const res = await apiJson("/api/voice/navigate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        state.thinking = false;
        if (res.action === "open_patient" && res.case_id) {
          showToast("Opening " + (res.patient_name || "patient") + "…");
          await openPatient(res.case_id);
        } else if (res.action === "open_ward") {
          await openNurseWard();
        } else if (res.action === "new_patient") {
          openNewPatientModal();
          render();
        } else {
          showToast(res.reply || "Try saying 'Open Suresh Babu' or tap a card.");
          render();
        }
        return;
      }

      if (target === "new_patient") {
        const res = await apiJson("/api/voice/patients/voice-new", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        state.thinking = false;
        closeNewPatientModal();
        if (res.case) {
          state.activeCase = res.case;
          state.activeStep = res.case.guided_step || 2;
          state.view = "case";
          state.liveText = res.transcript || "";
          state.liveLang = res.language_label || "English";
          playReplyAudio(res.audio_b64, res.audio_mime, res.reply, res.language_label);
        }
        await refreshStatusAndPatients();
        return;
      }

      if (target === "tms_query" && state.activeCase) {
        const res = await apiJson("/api/voice/patients/" + encodeURIComponent(state.activeCase.id) + "/voice", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        state.thinking = false;
        if (res.case) state.activeCase = res.case;
        state.tmsQueryResult = {
          spoken: res.reply || "",
          tms_reply: res.tms_reply || res.reply || "",
          lang: res.language_label || "English",
          audio_b64: res.audio_b64,
          audio_mime: res.audio_mime,
        };
        updateQueryModalDom();
        playReplyAudio(res.audio_b64, res.audio_mime, res.reply, res.language_label);
        render();
        return;
      }

      if (target === "nurse") {
        const res = await apiJson("/api/voice/ward/voice", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        state.thinking = false;
        if (res.ward) state.ward = res.ward;
        state.liveText = res.transcript || "";
        state.liveLang = res.language_label || "English";
        playReplyAudio(res.audio_b64, res.audio_mime, res.reply, res.language_label);
        render();
        return;
      }

      if (target === "case" && state.activeCase) {
        const res = await apiJson("/api/voice/patients/" + encodeURIComponent(state.activeCase.id) + "/voice", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        state.thinking = false;
        if (res.case) {
          state.activeCase = res.case;
          state.activeStep = res.case.guided_step || state.activeStep;
        }
        state.liveText = res.transcript || "";
        state.liveLang = res.language_label || "English";
        playReplyAudio(res.audio_b64, res.audio_mime, res.reply, res.language_label);
        render();
      }
    } catch (e) {
      state.thinking = false;
      showToast(e.message || "Couldn't process voice right now.");
      render();
    }
  }

  // Proof Photo Upload
  function triggerProofUpload(docType = null) {
    unlockAudio();
    state.pendingProofType = docType;
    proofInput.value = "";
    proofInput.click();
  }

  proofInput.addEventListener("change", async () => {
    const file = proofInput.files && proofInput.files[0];
    if (!file || !state.activeCase) return;
    state.thinking = true;
    showToast("Reading report photo…");
    render();
    try {
      const b64 = await blobToBase64(file);
      const res = await apiJson("/api/voice/patients/" + encodeURIComponent(state.activeCase.id) + "/proof", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image_b64: b64,
          mime_type: file.type || "image/jpeg",
          doc_type: state.pendingProofType,
          language: (state.liveLang || "english").toLowerCase(),
          skip_tts: true,
        }),
      });
      state.thinking = false;
      if (res.case) {
        state.activeCase = res.case;
        if (state.activeStep < 4) state.activeStep = res.case.guided_step || state.activeStep;
      }
      playReplyAudio(res.audio_b64, res.audio_mime, res.reply, res.language_label);
      showToast("Attached " + ((res.proof && res.proof.title) || "report photo"));
      render();
    } catch (e) {
      state.thinking = false;
      showToast(e.message || "Couldn't read that photo. Try a clearer shot.");
      render();
    }
  });

  // Stage transitions
  async function runStageAction(action) {
    if (!state.activeCase) return;
    state.thinking = true;
    render();
    try {
      const res = await apiJson("/api/voice/patients/" + encodeURIComponent(state.activeCase.id) + "/stage", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action }),
      });
      state.thinking = false;
      state.activeCase = res.case;
      if (action === "finalize_preauth" || action === "finalize_claim") {
        state.activeStep = 4;
        showToast("Confirmed — Ready for TMS!");
      } else if (action === "admit") {
        showToast("Moved to Admitted · Active in Nurse Ward");
      } else if (action === "discharge") {
        showToast("Discharge ready — speak or finalize Final Claim");
      }
      render();
    } catch (e) {
      state.thinking = false;
      showToast(e.message || "Action failed");
      render();
    }
  }

  // Modals
  function openNewPatientModal() {
    document.getElementById("newPatientModal").hidden = false;
    document.getElementById("npLiveWords").hidden = true;
    document.getElementById("npVoiceLabel").textContent = "Speak new patient";
  }
  function closeNewPatientModal() {
    if (state.recordingTarget === "new_patient") stopRecording(true);
    document.getElementById("newPatientModal").hidden = true;
  }

  function openQueryModal() {
    state.tmsQueryResult = null;
    document.getElementById("qmLiveBox").hidden = true;
    document.getElementById("qmResultBox").hidden = true;
    document.getElementById("qmOrbLabel").textContent = "Tap to speak insurer query";
    document.getElementById("queryModal").hidden = false;
  }
  function closeQueryModal() {
    if (state.recordingTarget === "tms_query") stopRecording(true);
    document.getElementById("queryModal").hidden = true;
  }

  function updateQueryModalDom() {
    const r = state.tmsQueryResult;
    if (!r) return;
    document.getElementById("qmLiveBox").hidden = true;
    document.getElementById("qmResultBox").hidden = false;
    document.getElementById("qmLang").textContent = r.lang || "English";
    document.getElementById("qmSpoken").textContent = r.spoken || "";
    document.getElementById("qmReplyText").textContent = r.tms_reply || "";
  }

  // Wire static modal controls
  document.getElementById("npClose").addEventListener("click", closeNewPatientModal);
  document.getElementById("qmClose").addEventListener("click", closeQueryModal);
  document.getElementById("npVoiceBtn").addEventListener("click", () => {
    toggleRecording("new_patient");
    document.getElementById("npVoiceLabel").textContent = state.recordingTarget === "new_patient" ? "Listening… Tap when done" : "Speak new patient";
  });
  document.getElementById("npForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = document.getElementById("npName").value.trim();
    if (!name) return;
    const age = parseInt(document.getElementById("npAge").value || "40", 10);
    const sex = document.getElementById("npSex").value || "M";
    const bed = document.getElementById("npBed").value.trim();
    try {
      const res = await apiJson("/api/voice/patients", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, age, sex, bed }),
      });
      closeNewPatientModal();
      document.getElementById("npName").value = "";
      document.getElementById("npBed").value = "";
      await refreshStatusAndPatients();
      if (res.case) await openPatient(res.case.id, 1);
    } catch (err) {
      showToast(err.message || "Could not create patient");
    }
  });
  document.getElementById("qmOrbBtn").addEventListener("click", () => {
    toggleRecording("tms_query");
    const isRec = state.recordingTarget === "tms_query";
    document.getElementById("qmOrbBtn").classList.toggle("listening", isRec);
    document.getElementById("qmOrbLabel").textContent = isRec ? "Listening… Tap when done" : "Tap to speak insurer query";
  });
  document.getElementById("qmPlay").addEventListener("click", () => {
    const r = state.tmsQueryResult;
    if (r) playReplyAudio(r.audio_b64, r.audio_mime, r.spoken, r.lang);
  });
  document.getElementById("qmCopyBtn").addEventListener("click", async () => {
    const r = state.tmsQueryResult;
    if (!r) return;
    try { await navigator.clipboard.writeText(r.tms_reply); showToast("Copied TMS reply"); } catch (_) { showToast("Select and copy reply"); }
  });

  // =========================================================================
  // RENDERERS
  // =========================================================================
  function renderBottomNav(active) {
    return `
      <nav class="bottom-nav" aria-label="Primary navigation">
        <button type="button" class="nav-item ${active === "patients" ? "active" : ""}" data-nav="home">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>
          <span>Patients</span>
        </button>
        <button type="button" class="nav-item ${active === "nurse" ? "active" : ""}" data-nav="nurse">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><line x1="4" x2="4" y1="22" y2="15"/></svg>
          <span>Nurse Ward</span>
        </button>
      </nav>
    `;
  }

  function renderHome() {
    const needsList = state.patients.filter(p => p.needs_action);
    const shown = state.homeTab === "needs" ? (needsList.length ? needsList : state.patients) : state.patients;
    const isListeningHome = state.recordingTarget === "home";
    const firstPatientName = (shown[0] && shown[0].patient && shown[0].patient.name) || "Suresh Babu";

    const cardsHtml = shown.map((p, idx) => {
      const pt = p.patient || {};
      const pill = p.action_pill || { label: p.stage_badge || "Needs note", tone: "amber" };
      const pillTone = pill.tone === "green" ? "green" : pill.tone === "teal" ? "tealsoft" : "amber";
      const avTone = pill.tone === "green" ? "green" : pill.tone === "teal" ? "teal" : "amber";
      const pkgText = p.package ? `${p.package.code} · ₹${Number(p.package.amount || 0).toLocaleString("en-IN")}` : "";
      const metaBits = [
        pt.age ? `${pt.age}${pt.sex || ""}` : "",
        pt.bed || "",
        pkgText,
      ].filter(Boolean).join(" · ");

      const isFeatured = idx === 0 && p.needs_action;
      return `
        <div class="card pt-card ${isFeatured ? "featured" : ""}" data-open-patient="${esc(p.id)}">
          <div class="pt-row">
            <div class="pt-av ${avTone}">${esc(initials(pt.name))}</div>
            <div class="pt-info">
              <div class="pt-top-line">
                <div class="pt-name">${esc(pt.name)}</div>
                ${isFeatured ? `<span class="pill ${pillTone}">${esc(pill.label)}</span>` : `<span class="pt-chevron">›</span>`}
              </div>
              <div class="pt-meta">${esc(metaBits || "PM-JAY case")}</div>
              ${!isFeatured ? `<div class="pt-pills-row"><span class="pill ${pillTone}">${esc(pill.label)}</span>${(p.alerts && p.alerts.length) ? `<span class="pill red">${esc(p.alerts[0].label)}</span>` : ""}</div>` : ""}
            </div>
          </div>
          ${isFeatured ? `
            <button type="button" class="btn-start-voice" data-open-patient="${esc(p.id)}">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" x2="12" y1="19" y2="22"/></svg>
              Start by voice →
            </button>
          ` : ""}
        </div>
      `;
    }).join("");

    appEl.innerHTML = `
      <header class="home-header">
        <div>
          <div class="brand-row">
            <div class="brand-logo">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round"><path d="M4 10v4M8 6v12M12 3v18M16 7v10M20 10v4"/></svg>
            </div>
            <span class="brand-name">ClaimVoice</span>
          </div>
          <div class="ai-status-row ${state.aiReady ? "" : "offline"}">
            <span class="status-dot"></span>
            <span>${state.aiReady ? "Voice AI ready" : "Voice AI offline"}</span>
          </div>
        </div>
        <div class="header-actions">
          <button type="button" class="icon-pill-btn" id="openIntroBtn" title="Show introduction" aria-label="Show introduction">?</button>
          <button type="button" class="icon-pill-btn" id="resetDemoBtn" title="Reset demo">↺</button>
          <button type="button" class="btn-new-patient" id="openNewPtBtn">+ New Patient</button>
        </div>
      </header>

      <div class="scroll-body">
        <div class="home-title-block">
          <h1 class="home-title">Today's patients</h1>
          <div class="home-sub">${esc(formatToday())} · ${state.patients.length} PM-JAY patients</div>
        </div>

        <div class="seg-tabs" role="tablist">
          <button type="button" class="seg-tab ${state.homeTab === "needs" ? "active" : ""}" data-home-tab="needs">Needs Action (${needsList.length})</button>
          <button type="button" class="seg-tab ${state.homeTab === "all" ? "active" : ""}" data-home-tab="all">All Patients</button>
          <button type="button" class="seg-tab" data-nav="nurse">Nurse Ward</button>
        </div>

        <div class="patient-list">${cardsHtml || '<div class="card pt-card">No patients yet. Tap + New Patient to start.</div>'}</div>

        <button type="button" class="quick-voice-bar ${isListeningHome ? "listening" : ""}" id="homeQuickVoiceBtn">
          <span class="qv-mic">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/></svg>
          </span>
          <span class="qv-text">${isListeningHome ? "Listening… say a patient name or 'Nurse Ward'" : `Or just say <b>“Open ${esc(firstPatientName)}”</b>`}</span>
        </button>
      </div>

      ${renderBottomNav("patients")}
    `;
  }

  function renderOrb(target, label, sublabel, isSmall = false) {
    const isRec = state.recordingTarget === target;
    const isThink = state.thinking;
    const iconHtml = isRec
      ? '<span class="orb-eq"><i></i><i></i><i></i><i></i><i></i></span>'
      : isThink
        ? '<span style="color:#fff;font-size:13px;font-weight:700">…</span>'
        : '<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" x2="12" y1="19" y2="22"/></svg>';

    return `
      <button type="button" class="orb-wrap ${isSmall ? "sm" : ""} ${isRec ? "listening" : ""} ${isThink ? "thinking" : ""}" data-orb="${target}" aria-label="${esc(label)}">
        <span class="halo1"></span>
        <span class="halo2"></span>
        <span class="orb ${isSmall ? "sm" : ""}">${iconHtml}</span>
      </button>
      <div class="orb-label">${isRec ? "Listening…" : isThink ? "ClaimVoice is thinking…" : esc(label)}</div>
      ${(isRec || sublabel) ? `<div class="orb-sub">${isRec ? "Tap when done" : esc(sublabel)}</div>` : ""}
    `;
  }

  function renderAiBubble(text, langLabel) {
    if (!text) return "";
    return `
      <div class="ai-bubble">
        <div class="ai-av"></div>
        <div class="ai-body">
          <div class="ai-meta">
            <span class="ai-nm">ClaimVoice</span>
            <span class="ai-lg">${esc(langLabel || "English")}</span>
            <button type="button" class="ai-play" id="replayAiBtn">▶ Play</button>
          </div>
          <div class="ai-tx">${esc(text)}</div>
        </div>
      </div>
    `;
  }

  function renderCaseHeader(c) {
    const pt = c.patient || {};
    const stepNames = {
      1: "Step 1 of 4 · Tell the case",
      2: "Step 2 of 4 · Fill what's missing",
      3: "Step 3 of 4 · Read-back & confirm",
      4: "Step 4 of 4 · Hand-off to insurance desk",
    };
    const dots = [1, 2, 3, 4].map(n => {
      const cls = n === state.activeStep ? "on" : n < state.activeStep ? "done" : "";
      return `<button type="button" class="step-dot ${cls}" data-goto-step="${n}" aria-label="Step ${n}"></button>`;
    }).join("");

    return `
      <header class="step-top">
        <button type="button" class="back-btn" data-nav="home">‹ Patients</button>
        <div class="who-title">${esc(pt.name)}${pt.bed ? " · " + esc(String(pt.bed).includes("/") ? String(pt.bed).split("/").pop().trim() : pt.bed) : ""}</div>
        <div class="step-dots">${dots}</div>
      </header>
      <div class="step-sublabel">${stepNames[state.activeStep]}</div>
    `;
  }


  function checklistValue(c, key) {
    const f = (c && c.fields) || {};
    const get = (k) => (f[k] && f[k].value);
    let v = "";
    if (key.startsWith("labs.")) {
      const labs = get("labs") || {};
      v = labs[key.slice(5)];
    } else if (key === "vitals") {
      const vt = get("vitals") || {};
      const bits = [];
      if (vt.bp) bits.push("BP " + vt.bp);
      if (vt.pulse) bits.push("Pulse " + vt.pulse);
      if (vt.spo2) bits.push("SpO2 " + vt.spo2 + "%");
      if (vt.temp) bits.push("Temp " + vt.temp);
      v = bits.join(", ");
    } else if (key === "plan") {
      v = get("procedure") || get("plan") || "";
    } else if (key === "los_days") {
      const d = get("los_days");
      v = d ? d + (Number(d) === 1 ? " day" : " days") : "";
    } else {
      v = get(key);
      if (v && typeof v === "object") v = Object.values(v).filter(Boolean).join(", ");
    }
    v = v === null || v === undefined ? "" : String(v).trim();
    if (v.length > 46) v = v.slice(0, 44).trim() + "…";
    if (v) v = v.charAt(0).toUpperCase() + v.slice(1);
    return v;
  }

  function missingPrompt(item) {
    const k = String(item.key || "");
    const lbl = String(item.label || "").toLowerCase();
    if (k === "labs.wbc") return "say the value or snap the CBC report photo";
    if (k.startsWith("labs.") && /usg|ecg|echo|xray|cag|scan/.test(k)) return "say the finding or snap the report photo";
    if (k.startsWith("labs.")) return "say the value or snap the lab report photo";
    if (k === "los_days") return 'say how many days, e.g. "2 days"';
    if (k === "room_type") return "say the bed type and why";
    if (k === "plan") return "say the planned treatment or surgery";
    if (k === "history") return "say the symptoms and since when";
    if (k === "vitals") return "say BP, pulse and SpO2";
    return "say " + lbl;
  }

  function renderYouSaidCard(isRec, saidText, compact) {
    const waveBars = Array.from({ length: compact ? 16 : 20 }, (_, i) => {
      const h = isRec ? 5 + ((i * 7) % 12) : 4;
      return `<i style="height:${h}px"></i>`;
    }).join("");
    const shown = isRec ? (state.liveText || "Listening…") : saidText;
    return `
      <div class="card yousaid-card ${isRec ? "active" : ""} ${compact ? "compact" : ""}">
        <div class="live-head">
          <div class="live-meta ${isRec ? "" : "idle said"}">
            ${isRec ? '<span class="live-dot"></span> Listening live' : "You said"}
          </div>
          ${isRec ? `<span class="pill neutral">${esc(state.liveLang || "Voice")}</span>` : ""}
        </div>
        <div class="live-text ${shown ? "" : "placeholder"}" id="liveTranscriptText">${shown ? "“" + esc(shown) + "”" + (isRec ? '<span class="cursor-bar"></span>' : "") : "Nothing heard yet — tap the mic to speak."}</div>
        ${isRec ? `<div class="wave-bars live" id="liveWaveBars">${waveBars}</div>` : ""}
      </div>
    `;
  }

  function renderCase() {
    const c = state.activeCase;
    if (!c) { renderHome(); return; }
    const step = state.activeStep;
    const msgs = c.messages || [];
    const lastAgent = [...msgs].reverse().find(m => m.role === "agent");
    const lastUser = [...msgs].reverse().find(m => m.role === "user");
    const isRec = state.recordingTarget === "case";

    let bodyHtml = "";

    // ---------------- STEP 1: Guided Listening ----------------
    if (step === 1) {
      const isDis = c.stage === "in_treatment" || c.stage === "discharged";
      const askQuote = isDis
        ? "“Tell me the discharge condition, medicines, follow-up and final bill.”"
        : "“Tell me the diagnosis, symptoms, vitals and planned surgery.”";
      const pills = computeLivePills(c, isRec ? state.liveText : "", isRec);
      const rem = pills.filter(p => !p.done).map(p => p.label.toLowerCase());
      const transcriptShown = isRec
        ? (state.liveText || "Listening… speak in English, Hinglish, Hindi or Telugu")
        : (state.liveText || (lastUser && lastUser.text) || "");

      const waveBars = Array.from({ length: 22 }, (_, i) => {
        const h = isRec ? 6 + ((i * 7) % 14) : 5;
        return `<i style="height:${h}px"></i>`;
      }).join("");

      bodyHtml = `
        <div class="asks-card">
          <div class="asks-eyebrow">✦ CLAIMVOICE ASKS</div>
          <div class="asks-quote">${askQuote}</div>
          <div class="asks-example">${isDis
            ? 'Example: “Recovered well after surgery, wound healthy, on oral antibiotics, follow-up in 7 days, bill ₹20,000”'
            : 'Example: “Acute appendicitis, right-side pain 2 days, BP 120/80, pulse 92, planned lap appendicectomy”'}</div>
        </div>

        <div class="check-pills-row" id="step1Pills">
          ${pills.map(p => `<span class="pill ${p.done ? "green" : "neutral"}">${p.done ? "✓ " : "○ "}${esc(p.label)}</span>`).join("")}
        </div>

        <div class="live-card ${isRec ? "active" : ""}">
          <div class="live-head">
            <div class="live-meta ${isRec ? "" : "idle"}">
              ${isRec ? '<span class="live-dot"></span> Listening live' : (transcriptShown ? 'Last heard' : 'Live transcript')}
            </div>
            <span class="pill neutral">${esc(state.liveLang || "English")}</span>
          </div>
          <div class="live-text ${transcriptShown ? "" : "placeholder"}" id="liveTranscriptText">
            ${transcriptShown ? esc(transcriptShown) + (isRec ? '<span class="cursor-bar"></span>' : '') : "Your words will appear here live as you speak…"}
          </div>
          <div class="wave-bars ${isRec ? "live" : ""}" id="liveWaveBars">${waveBars}</div>
        </div>

        <div class="still-needed-row">
          <span class="still-needed-pill" id="stillNeededText">
            ${rem.length ? `○ Still needed: <b>${esc(rem.join(", "))}</b>` : "✓ Ready — tap orb to update or move to Step 2"}
          </span>
        </div>

        <div class="orb-section">
          ${renderOrb("case", "Tap to speak", "English · Hinglish · Hindi · Telugu")}
        </div>
      `;
    }

    // ---------------- STEP 2: Guided Missing Gap ----------------
    else if (step === 2) {
      const pkg = c.package;
      const done = c.checklist_done || 0;
      const total = c.checklist_total || 1;
      const pct = Math.min(100, Math.round((done / total) * 100));
      const firstMiss = (c.missing && c.missing[0]) || null;
      const missShort = firstMiss ? firstMiss.label.split("(")[0].trim() : "missing details";
      const aiText = (lastAgent && lastAgent.text) || (firstMiss
        ? `Matched ${pkg ? pkg.code : "PM-JAY package"}. ${missShort} is still missing — speak it or snap the report photo.`
        : "Everything on the checklist looks complete.");

      const checkPills = (c.checklist || []).slice(0, 4);
      const snapLabel = /wbc|cbc|platelet|sugar|lab/i.test(missShort)
        ? "Snap CBC Report Photo"
        : /usg|scan|ecg|echo|x-?ray/i.test(missShort)
          ? "Snap Scan Report Photo"
          : "Snap Report Photo";

      bodyHtml = `
        <div class="card pkg-card">
          <div class="pkg-top">
            <div class="pkg-ico">🏷</div>
            <div>
              <div class="pkg-title">${pkg ? esc(pkg.code + " · " + pkg.name) : "Matching PM-JAY package…"}</div>
              <div class="pkg-sub">${pkg ? `Matched PM-JAY package · ₹${Number(pkg.amount || 0).toLocaleString("en-IN")}` : "Speak diagnosis & surgery to match"}</div>
            </div>
          </div>
          <div class="prog-row">
            <div class="prog-track"><div class="prog-fill ${pct >= 100 ? "complete" : ""}" style="width:${pct}%"></div></div>
            <div class="prog-lbl ${pct >= 100 ? "complete" : ""}">${done} of ${total} ready</div>
          </div>
        </div>

        ${renderYouSaidCard(isRec, state.liveText || (lastUser && lastUser.text) || "", false)}

        ${isRec ? "" : renderAiBubble(aiText, (lastAgent && lastAgent.language) ? (lastAgent.language[0].toUpperCase() + lastAgent.language.slice(1)) : state.liveLang)}

        ${(() => {
          const all = c.checklist || [];
          const miss = all.filter(i => !i.done);
          const got = all.filter(i => i.done);
          const rows = [
            ...miss.map(item => `
              <div class="cl-row missing">
                <span class="cl-ico amber">○</span>
                <div class="cl-body">
                  <div class="cl-label">${esc(item.label)}</div>
                  <div class="cl-hint">${esc(missingPrompt(item))}</div>
                </div>
              </div>`),
            ...got.map(item => {
              const val = checklistValue(c, item.key);
              return `
              <div class="cl-row done">
                <span class="cl-ico green">✓</span>
                <div class="cl-body cl-inline">
                  <span class="cl-label">${esc(item.label)}</span>${val ? `<span class="cl-val"> · ${esc(val)}</span>` : ""}
                </div>
              </div>`;
            }),
          ].join("");
          return `
        <div class="card checklist-card">
          <div class="checklist-head">
            <span>PM-JAY Checklist</span>
            <span class="checklist-count ${miss.length ? "" : "complete"}">${done} of ${total} captured</span>
          </div>
          ${rows}
        </div>`;
        })()}

        <div class="orb-section">
          ${renderOrb("case", "Tap to speak " + missShort.slice(0, 18), "", true)}
          <div class="or-divider"><span>or</span></div>
          <button type="button" class="btn-snap-photo" id="snapProofBtn">📷 ${esc(snapLabel)}</button>
        </div>
      `;
    }

    // ---------------- STEP 3: Spoken Read-Back & Confirm ----------------
    else if (step === 3) {
      const pkg = c.package;
      const f = c.fields || {};
      const diag = (f.diagnosis && f.diagnosis.value) || "Not recorded";
      const vit = (f.vitals && f.vitals.value) || {};
      const labs = (f.labs && f.labs.value) || {};
      const keyProofBits = [];
      if (vit.bp) keyProofBits.push("BP " + vit.bp);
      if (labs.usg) keyProofBits.push("USG " + labs.usg);
      if (labs.wbc) keyProofBits.push("WBC " + labs.wbc);
      if (labs.platelets) keyProofBits.push("Platelets " + labs.platelets);
      if (labs.troponin) keyProofBits.push("Troponin " + labs.troponin);
      const proofAttachedNote = (c.proofs && c.proofs.length) ? ` (${c.proofs.length} proof attached ✓)` : "";
      const done = c.checklist_done || 0;
      const total = c.checklist_total || 1;
      const aiText = (lastAgent && lastAgent.text) || `Everything is checked for ${c.patient.name}. Say "Yes, confirm" to finalize.`;
      const isFinalStage = c.stage === "discharged";

      bodyHtml = `
        <div class="card summary-card">
          <div class="summary-head">
            <span>Claim summary</span>
            <span class="pill tealsoft">${isFinalStage ? "Final Claim" : "Pre-Auth"}</span>
          </div>
          <div class="summary-row">
            <div class="summary-lbl">Package</div>
            <div class="summary-val">${pkg ? esc(pkg.code + " · " + pkg.name + " · ₹" + Number(pkg.amount || 0).toLocaleString("en-IN")) : "Pending package"}</div>
          </div>
          <div class="summary-row">
            <div class="summary-lbl">Diagnosis</div>
            <div class="summary-val">${esc(diag)}</div>
          </div>
          <div class="summary-row">
            <div class="summary-lbl">Key Proofs</div>
            <div class="summary-val">${esc(keyProofBits.join(" · ") || "Clinical notes captured")}${proofAttachedNote ? `<span style="color:#15803d">${esc(proofAttachedNote)}</span>` : ""}</div>
          </div>
          <div class="summary-row">
            <div class="summary-lbl">Checklist</div>
            <div class="summary-val green">${done} / ${total} Complete ✓</div>
            <div class="prog-track" style="margin-top:6px"><div class="prog-fill complete" style="width:100%"></div></div>
          </div>
        </div>

        ${renderAiBubble(aiText, (lastAgent && lastAgent.language) ? (lastAgent.language[0].toUpperCase() + lastAgent.language.slice(1)) : state.liveLang)}

        ${isRec ? renderYouSaidCard(true, "", true) : ""}

        <div class="orb-section">
          ${renderOrb("case", 'Say "Yes, confirm"', "or say what to fix", true)}
          <button type="button" class="link-btn" id="confirmByTapBtn">Confirm by tap</button>
        </div>
      `;
    }

    // ---------------- STEP 4: Ready for TMS ----------------
    else {
      const done = c.checklist_done || 0;
      const total = c.checklist_total || 1;
      const slots = c.proof_slots || [];
      const proofsDone = slots.filter(s => s.done).length;
      const tmsFields = c.tms_fields || [];
      const sign = c.signoff || { doctor: "Dr. Ananya Rao", reg_no: "TSMC/2011/04471", signed: true };
      const isFinal = c.stage === "discharged" || c.stage === "claim_submitted" || c.stage === "claim_approved" || c.stage === "paid";
      const pdfUrl = isFinal ? c.exports.claim_pdf : c.exports.preauth_pdf;
      const pdfLabel = isFinal ? "Download Final Claim PDF (with proofs)" : "Download Pre-Auth PDF (with proofs)";

      let nextStageBtn = "";
      if (!isFinal && c.stage !== "in_treatment") {
        nextStageBtn = `<button type="button" class="btn-outline-full margin-x" data-stage-action="admit">Move to Admitted / Discharge →</button>`;
      } else if (c.stage === "in_treatment") {
        nextStageBtn = `<button type="button" class="btn-outline-full margin-x" data-stage-action="discharge">Prepare Discharge &amp; Final Claim →</button>`;
      } else if (c.stage === "discharged") {
        nextStageBtn = `<button type="button" class="btn-outline-full margin-x" data-stage-action="finalize_claim">Finalize Final PM-JAY Claim →</button>`;
      }

      bodyHtml = `
        <div class="tms-hero">
          <div class="tms-check-circle">✓</div>
          <div>
            <div class="tms-title-row">
              <h2 class="tms-title">Ready for TMS</h2>
              <span class="pill green">${isFinal ? "Final Claim Ready ✓" : "Pre-Auth Ready ✓"}</span>
            </div>
            <div class="tms-sub">Confirmed by doctor · ${esc(c.stage_badge || "Ready")}</div>
          </div>
        </div>

        <div class="card readiness-card">
          <div class="pill-wrap">
            <span class="pill ${(total > 0 && done >= total) ? "green" : "amber"}">Clinical ${done}/${total}${(total > 0 && done >= total) ? " ✓" : ""}</span>
            <span class="pill ${proofsDone >= slots.length ? "green" : "amber"}">Proofs ${proofsDone}/${slots.length}</span>
            ${slots.map(s => `
              <button type="button" class="pill pill-btn ${s.done ? "green" : "tealsoft"}" data-attach-proof="${esc(s.type)}">
                ${s.done ? "✓ " : "+ "}${esc(s.label)}
              </button>
            `).join("")}
          </div>
        </div>

        <div class="card doctor-card">
          <div class="pt-av">${esc(initials(sign.doctor))}</div>
          <div style="flex:1;min-width:0">
            <div style="font-size:14px;font-weight:650">${esc(sign.doctor)}</div>
            <div style="font-size:12px;color:#6b7280">Reg. ${esc(sign.reg_no)}</div>
          </div>
          <span class="pill green">${sign.signed ? "Signed by voice ✓" : "Ready"}</span>
        </div>

        <a class="btn-pdf-green" href="${esc(pdfUrl)}" target="_blank" rel="noopener">
          ⬇ ${esc(pdfLabel)}
        </a>

        <button type="button" class="card action-row-card" id="toggleTmsFieldsBtn">
          <span class="action-row-ico">📋</span>
          <span style="flex:1">
            <div class="action-row-title">Copy TMS Fields (${tmsFields.length})</div>
            <div class="action-row-sub">In the order TMS asks for them</div>
          </span>
          <span style="color:#9ca3af">${state.tmsDrawerOpen ? "▾" : "›"}</span>
        </button>

        ${state.tmsDrawerOpen ? `
          <div class="card tms-fields-drawer">
            ${tmsFields.map((tf, i) => `
              <div class="tms-field-row">
                <div style="min-width:0">
                  <div class="tms-f-lbl">${esc(tf.label)}</div>
                  <div class="tms-f-val">${esc(tf.value)}</div>
                </div>
                <button type="button" class="copy-chip" data-copy-val="${esc(tf.value)}">Copy</button>
              </div>
            `).join("")}
          </div>
        ` : ""}

        <button type="button" class="card action-row-card" id="openQueryModalBtn">
          <span class="action-row-ico">🎙</span>
          <span style="flex:1">
            <div class="action-row-title">Answer a TMS Query by Voice</div>
            <div class="action-row-sub">Speak the insurer's question</div>
          </span>
          <span style="color:#9ca3af">›</span>
        </button>

        ${nextStageBtn}
      `;
    }

    appEl.innerHTML = `
      ${renderCaseHeader(c)}
      <div class="scroll-body" style="display:flex;flex-direction:column">${bodyHtml}</div>
    `;
  }

  function renderNurseWard() {
    const beds = state.ward.beds || [];
    const msgs = state.ward.messages || [];
    const highlighted = new Set(state.ward.highlighted_ids || []);
    const lastAgent = [...msgs].reverse().find(m => m.role === "agent");
    const isRec = state.recordingTarget === "nurse";
    const alertCount = beds.filter(b => b.alerts && b.alerts.length).length;

    const bedsHtml = beds.map(b => {
      const hasAlert = b.alerts && b.alerts.length > 0;
      const topAlert = hasAlert ? b.alerts[0] : null;
      const badgeTone = !hasAlert ? "green" : topAlert.severity === "high" ? "red" : "amber";
      const badgeText = topAlert ? topAlert.label : "Stable";
      const v = b.vitals || {};
      const vBits = [];
      if (v.bp) vBits.push("BP " + v.bp);
      if (v.pulse) vBits.push("Pulse " + v.pulse);
      if (v.spo2) vBits.push("SpO2 " + v.spo2 + "%");
      if (v.temp_f) vBits.push(v.temp_f + "°F");
      const vLine = vBits.slice(0, 2).join(" · ") || b.diagnosis || "No vitals yet";

      return `
        <div class="card bed-card ${hasAlert ? "alert" : ""} ${highlighted.has(b.case_id) ? "highlighted" : ""}" data-open-patient="${esc(b.case_id)}">
          <div class="bed-top">
            <span class="bed-num">BED ${esc(b.bed_number || b.bed)}</span>
            <span class="bed-badge ${badgeTone}">${esc(badgeText)}</span>
          </div>
          <div class="bed-name">${esc(b.patient_name || b.name || "Patient")}</div>
          <div class="bed-vitals">${esc(vLine)}</div>
        </div>
      `;
    }).join("");

    // Clean state transition: live box while listening, AI answer bubble when done (never overlapping)
    const statePanel = isRec
      ? `
        <div class="live-card active" style="min-height:84px">
          <div class="live-head">
            <div class="live-meta"><span class="live-dot"></span> Listening live</div>
            <span class="pill neutral">${esc(state.liveLang || "Voice")}</span>
          </div>
          <div class="live-text" id="liveTranscriptText">${esc(state.liveText || "Speak bed update or ward question…")}<span class="cursor-bar"></span></div>
          <div class="wave-bars live" id="liveWaveBars">${Array.from({ length: 18 }, () => '<i style="height:8px"></i>').join("")}</div>
        </div>
      `
      : (lastAgent ? renderAiBubble(lastAgent.text, lastAgent.language ? (lastAgent.language[0].toUpperCase() + lastAgent.language.slice(1)) : state.liveLang) : "");

    appEl.innerHTML = `
      <header class="step-top">
        <button type="button" class="back-btn" data-nav="home">‹ Patients</button>
        <div class="who-title">Nurse Ward · Ward A</div>
        <div class="step-dots">
          <button type="button" class="icon-pill-btn" id="refreshWardBtn" title="Refresh ward">↻</button>
        </div>
      </header>

      <div class="scroll-body" style="display:flex;flex-direction:column">
        <div class="asks-card">
          <div class="asks-eyebrow">✦ CLAIMVOICE ASKS</div>
          <div class="asks-quote">“Speak a bed update, or ask ‘who has fever?’”</div>
        </div>

        ${statePanel}

        <div class="ward-head-row">
          <span>${beds.length} beds · ward rounds</span>
          ${alertCount ? `<span class="ward-alert-cnt">${alertCount} ${alertCount === 1 ? "alert" : "alerts"}</span>` : '<span style="color:#15803d">All stable</span>'}
        </div>

        <div class="ward-grid">${bedsHtml}</div>

        <div class="orb-section">
          ${renderOrb("nurse", "Tap to speak", "Telugu · Hindi · Hinglish · English", true)}
        </div>
      </div>

      ${renderBottomNav("nurse")}
    `;
  }


  const INTRO_KEY = "claimvoice_intro_seen_v5";

  function introSeen() {
    try { return localStorage.getItem(INTRO_KEY) === "1"; } catch (_) { return false; }
  }
  function markIntroSeen() {
    try { localStorage.setItem(INTRO_KEY, "1"); } catch (_) {}
  }

  function findSuresh() {
    return state.patients.find(p => /suresh\s*babu/i.test((p.patient && p.patient.name) || ""));
  }

  function renderWelcome() {
    const steps = [
      { n: 1, title: "Speak the case", text: "Tap the mic and describe the patient in your own language.", icon: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" x2="12" y1="19" y2="22"/></svg>' },
      { n: 2, title: "Fill any gap", text: "ClaimVoice tells you what's missing; speak it or snap a report photo.", icon: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg>' },
      { n: 3, title: "Confirm &amp; hand off", text: 'Say "Yes, confirm" to generate the PM-JAY claim PDF and copyable TMS fields.', icon: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>' },
    ];
    const closeBtn = introSeen()
      ? '<button type="button" class="icon-pill-btn" id="welcomeCloseBtn" aria-label="Close introduction">✕</button>'
      : '<span></span>';

    appEl.innerHTML = `
      <header class="home-header">
        <div>
          <div class="brand-row">
            <div class="brand-logo">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round"><path d="M4 10v4M8 6v12M12 3v18M16 7v10M20 10v4"/></svg>
            </div>
            <span class="brand-name">ClaimVoice</span>
          </div>
          <div class="ai-status-row ${state.aiReady ? "" : "offline"}">
            <span class="status-dot"></span>
            <span>${state.aiReady ? "Voice AI ready" : "Voice AI offline"}</span>
          </div>
        </div>
        <div class="header-actions">${closeBtn}</div>
      </header>

      <div class="scroll-body welcome-body">
        <h1 class="welcome-title">Voice assistant for PM-JAY hospital claims</h1>
        <p class="welcome-text">Doctors and nurses speak patient notes in English, Hindi, Hinglish, or Telugu. ClaimVoice checks what PM-JAY needs, flags missing reports, and prepares the claim PDF for the insurance desk.</p>

        <div class="card welcome-steps">
          ${steps.map((s, i) => `
            <div class="welcome-step">
              <div class="welcome-step-ico">${s.icon}</div>
              <div class="welcome-step-txt">
                <div class="welcome-step-title"><span class="welcome-step-n">${s.n}</span>${s.title}</div>
                <div class="welcome-step-desc">${s.text}</div>
              </div>
            </div>
            ${i < steps.length - 1 ? '<div class="welcome-connector"></div>' : ""}
          `).join("")}
        </div>

        <div class="welcome-actions">
          <button type="button" class="btn-start-voice welcome-primary" id="welcomeDoctorBtn">Start as Doctor →</button>
          <button type="button" class="btn-outline-full welcome-secondary" id="welcomeNurseBtn">Open Nurse Ward Rounds →</button>
          <button type="button" class="welcome-demo-link" id="welcomeDemoBtn">Try guided demo with Suresh Babu →</button>
        </div>
      </div>
    `;
  }

  function render() {
    if (state.view === "welcome") renderWelcome();
    else if (state.view === "case") renderCase();
    else if (state.view === "nurse") renderNurseWard();
    else renderHome();
    bindDynamicEvents();
  }

  function bindDynamicEvents() {
    appEl.querySelectorAll("[data-nav='home']").forEach(el => el.addEventListener("click", () => {
      if (state.recordingTarget) stopRecording(true);
      state.view = "home";
      refreshStatusAndPatients();
    }));
    appEl.querySelectorAll("[data-nav='nurse']").forEach(el => el.addEventListener("click", () => {
      if (state.recordingTarget) stopRecording(true);
      openNurseWard();
    }));
    appEl.querySelectorAll("[data-home-tab]").forEach(el => el.addEventListener("click", () => {
      state.homeTab = el.getAttribute("data-home-tab");
      render();
    }));
    appEl.querySelectorAll("[data-open-patient]").forEach(el => el.addEventListener("click", (e) => {
      e.stopPropagation();
      unlockAudio();
      openPatient(el.getAttribute("data-open-patient"));
    }));
    appEl.querySelectorAll("[data-goto-step]").forEach(el => el.addEventListener("click", () => {
      state.activeStep = parseInt(el.getAttribute("data-goto-step"), 10);
      render();
    }));
    appEl.querySelectorAll("[data-orb]").forEach(el => el.addEventListener("click", () => {
      toggleRecording(el.getAttribute("data-orb"));
    }));
    appEl.querySelectorAll("[data-attach-proof]").forEach(el => el.addEventListener("click", () => {
      triggerProofUpload(el.getAttribute("data-attach-proof"));
    }));
    appEl.querySelectorAll("[data-stage-action]").forEach(el => el.addEventListener("click", () => {
      runStageAction(el.getAttribute("data-stage-action"));
    }));
    appEl.querySelectorAll("[data-copy-val]").forEach(el => el.addEventListener("click", async () => {
      const val = el.getAttribute("data-copy-val");
      try { await navigator.clipboard.writeText(val); showToast("Copied: " + val); } catch (_) { showToast("Copied"); }
    }));

    const newPtBtn = document.getElementById("openNewPtBtn");
    if (newPtBtn) newPtBtn.addEventListener("click", () => { unlockAudio(); openNewPatientModal(); });

    const introBtn = document.getElementById("openIntroBtn");
    if (introBtn) introBtn.addEventListener("click", () => {
      state.view = "welcome";
      render();
    });

    const welcomeClose = document.getElementById("welcomeCloseBtn");
    if (welcomeClose) welcomeClose.addEventListener("click", () => {
      state.view = "home";
      render();
    });

    const welcomeDoctor = document.getElementById("welcomeDoctorBtn");
    if (welcomeDoctor) welcomeDoctor.addEventListener("click", () => {
      markIntroSeen();
      state.view = "home";
      render();
    });

    const welcomeNurse = document.getElementById("welcomeNurseBtn");
    if (welcomeNurse) welcomeNurse.addEventListener("click", () => {
      markIntroSeen();
      openNurseWard();
    });

    const welcomeDemo = document.getElementById("welcomeDemoBtn");
    if (welcomeDemo) welcomeDemo.addEventListener("click", async () => {
      unlockAudio();
      markIntroSeen();
      const s = findSuresh();
      if (s) await openPatient(s.id, 1);
      else { state.view = "home"; render(); }
    });

    const resetBtn = document.getElementById("resetDemoBtn");
    if (resetBtn) resetBtn.addEventListener("click", async () => {
      try {
        await apiJson("/api/voice/reset", { method: "POST" });
        showToast("Demo reset to fresh ward");
        await refreshStatusAndPatients();
      } catch (e) { showToast("Reset failed"); }
    });

    const homeQv = document.getElementById("homeQuickVoiceBtn");
    if (homeQv) homeQv.addEventListener("click", () => toggleRecording("home"));

    const snapBtn = document.getElementById("snapProofBtn");
    if (snapBtn) snapBtn.addEventListener("click", () => triggerProofUpload("lab"));

    const confirmTap = document.getElementById("confirmByTapBtn");
    if (confirmTap) confirmTap.addEventListener("click", () => {
      const action = (state.activeCase && state.activeCase.stage === "discharged") ? "finalize_claim" : "finalize_preauth";
      runStageAction(action);
    });

    const toggleTms = document.getElementById("toggleTmsFieldsBtn");
    if (toggleTms) toggleTms.addEventListener("click", () => {
      state.tmsDrawerOpen = !state.tmsDrawerOpen;
      render();
    });

    const openQm = document.getElementById("openQueryModalBtn");
    if (openQm) openQm.addEventListener("click", () => { unlockAudio(); openQueryModal(); });

    const replayBtn = document.getElementById("replayAiBtn");
    if (replayBtn) replayBtn.addEventListener("click", () => {
      unlockAudio();
      if (state.lastAudio && state.lastAudio.blobUrl) {
        if (!sharedPlayer) sharedPlayer = new Audio();
        sharedPlayer.pause();
        sharedPlayer.src = state.lastAudio.blobUrl;
        sharedPlayer.currentTime = 0;
        sharedPlayer.play().catch(() => {});
      } else if (state.lastAudio) {
        playReplyAudio(state.lastAudio.b64, state.lastAudio.mime, state.lastAudio.text, state.lastAudio.lang);
      } else {
        const bubbleTx = appEl.querySelector(".ai-tx");
        if (bubbleTx) playReplyAudio(null, null, bubbleTx.textContent, state.liveLang);
      }
    });

    const refWard = document.getElementById("refreshWardBtn");
    if (refWard) refWard.addEventListener("click", () => openNurseWard());
  }

  // Boot: first-time visitors see the Welcome screen first
  if (!introSeen()) state.view = "welcome";
  refreshStatusAndPatients().catch(err => {
    appEl.innerHTML = '<div style="padding:24px;text-align:center">Could not connect to ClaimVoice server.</div>';
  });
})();
