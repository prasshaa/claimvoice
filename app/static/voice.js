(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);

  // Tiny 44-byte silent WAV used to unlock HTMLAudioElement inside a user tap gesture on iOS Safari
  const SILENT_WAV = "data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA";

  const SAMPLES = {
    doctor: [
      {
        label: "EN: Appendicitis (missing WBC)",
        text: "Suresh Babu, 42 male, bed 3. Right lower abdominal pain for 2 days with fever. BP 120/80, pulse 92, SpO2 98. USG abdomen shows inflamed appendix. Diagnosis acute appendicitis, plan laparoscopic appendicectomy, expected stay 2 days.",
      },
      {
        label: "Hinglish: Appendicitis",
        text: "Suresh Babu, 42 male, bed 3. Do din se right side pet me dard aur bukhar hai. BP 120/80, pulse 92, SpO2 98. USG me inflamed appendix dikha. Diagnosis acute appendicitis, plan lap appendicectomy, 2 din ka stay.",
      },
      { label: "Fill WBC: 14,500", text: "WBC count 14500 hai." },
      { label: "Confirm: Yes", text: "Haan, theek hai, finalize kar do." },
    ],
    nurse: [
      {
        label: "Hinglish: Multi-bed sweep",
        text: "Bed 1 Lakshmi Devi ka temp 102.2 hai, pulse 104, nahi 102, SpO2 97. Bed 4 Anita ka SpO2 92 ho gaya hai, BP 118/76.",
      },
      { label: "Telugu: Who has fever?", text: "Evariki jwaram undi?" },
      { label: "Hindi: Patient count", text: "Mere under kitne patients hain?" },
    ],
  };

  let mode = "doctor"; // "doctor" | "nurse"
  let orbState = "idle"; // "idle" | "listening" | "thinking" | "speaking"
  let appState = { doctor: null, nurse: null, ai_ready: true };
  let mediaRecorder = null;
  let mediaStream = null;
  let recordedChunks = [];
  let chosenMime = "";
  let audioCtx = null;
  let levelRaf = null;

  // Single reusable Audio element unlocked on tap for iOS Safari autoplay reliability
  const player = new Audio();
  player.playsInline = true;
  player.preload = "auto";

  // Cache base64 audio clips by message key for Replay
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
    const candidates = [
      "audio/webm;codecs=opus",
      "audio/webm",
      "audio/mp4",
      "audio/aac",
      "audio/ogg;codecs=opus",
    ];
    for (const m of candidates) {
      if (MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(m)) return m;
    }
    return "";
  }

  function setError(msg) {
    const el = $("error-banner");
    if (!msg) {
      el.hidden = true;
      el.textContent = "";
    } else {
      el.hidden = false;
      el.textContent = msg;
    }
  }

  function setOrbState(next) {
    orbState = next;
    const wrap = $("orb-wrap");
    wrap.className = "orb-wrap state-" + next;
    const title = $("orb-title");
    const sub = $("orb-sub");
    const orb = $("voice-orb");

    if (next === "idle") {
      title.textContent = "Tap to speak";
      sub.textContent =
        mode === "doctor"
          ? "Speak a patient case, answer a gap, or say yes to confirm"
          : "Speak a multi-bed vitals sweep or ask a ward question";
      orb.setAttribute("aria-label", "Tap to speak");
    } else if (next === "listening") {
      title.textContent = "Listening… Tap to stop";
      sub.textContent = "English · Hindi · Hinglish · Telugu";
      orb.setAttribute("aria-label", "Stop recording");
    } else if (next === "thinking") {
      title.textContent = mode === "doctor" ? "Checking PM-JAY rules…" : "Updating ward…";
      sub.textContent = "Understanding speech & preparing voice reply";
      orb.setAttribute("aria-label", "Processing");
    } else if (next === "speaking") {
      title.textContent = "ClaimVoice is speaking…";
      sub.textContent = "Tap the orb to interrupt and speak";
      orb.setAttribute("aria-label", "Interrupt and speak");
    }
  }

  function stopAudioPlayback() {
    try {
      player.pause();
      player.currentTime = 0;
    } catch (_) {}
    if ("speechSynthesis" in window) {
      try { window.speechSynthesis.cancel(); } catch (_) {}
    }
    if (orbState === "speaking") setOrbState("idle");
  }

  function speakFallbackTTS(text, lang) {
    if (!("speechSynthesis" in window) || !text) {
      setOrbState("idle");
      return;
    }
    try {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = lang === "telugu" || lang === "tenglish" ? "te-IN" : lang === "hindi" || lang === "hinglish" ? "hi-IN" : "en-IN";
      u.onstart = () => setOrbState("speaking");
      u.onend = () => setOrbState("idle");
      u.onerror = () => setOrbState("idle");
      setOrbState("speaking");
      window.speechSynthesis.speak(u);
    } catch (_) {
      setOrbState("idle");
    }
  }

  function playReplyAudio(audioB64, audioMime, text, lang) {
    lastReply = { audio_b64: audioB64, audio_mime: audioMime, text, lang };
    $("audio-controls").hidden = !text;

    if (!audioB64) {
      speakFallbackTTS(text, lang);
      return;
    }

    stopAudioPlayback();
    player.src = "data:" + (audioMime || "audio/wav") + ";base64," + audioB64;
    player.onplay = () => setOrbState("speaking");
    player.onended = () => setOrbState("idle");
    player.onerror = () => speakFallbackTTS(text, lang);

    const playPromise = player.play();
    if (playPromise && typeof playPromise.catch === "function") {
      playPromise.catch(() => {
        // Mobile autoplay fallback: stay idle with Replay button clearly visible
        setOrbState("idle");
      });
    }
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
        if (orbState !== "listening") {
          if (ring1) ring1.style.transform = "";
          return;
        }
        analyser.getByteFrequencyData(data);
        let sum = 0;
        for (let i = 0; i < data.length; i++) sum += data[i];
        const avg = sum / data.length;
        const scale = 1 + Math.min(0.28, avg / 260);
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
    if (audioCtx) {
      try { audioCtx.close(); } catch (_) {}
      audioCtx = null;
    }
  }

  async function startRecording() {
    setError("");
    stopAudioPlayback();
    unlockAudio();

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setError("Microphone is not available in this browser. On a phone, open ClaimVoice over HTTPS (or use the Fallback drawer below).");
      return;
    }
    try {
      mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      setError("Microphone permission was denied. Allow mic access in browser settings, or use the Fallback drawer below.");
      return;
    }

    chosenMime = pickRecorderMime();
    recordedChunks = [];
    try {
      mediaRecorder = chosenMime
        ? new MediaRecorder(mediaStream, { mimeType: chosenMime })
        : new MediaRecorder(mediaStream);
    } catch (_) {
      mediaRecorder = new MediaRecorder(mediaStream);
    }

    mediaRecorder.ondataavailable = (e) => {
      if (e.data && e.data.size > 0) recordedChunks.push(e.data);
    };

    mediaRecorder.onstop = async () => {
      stopLevelMeter();
      if (mediaStream) {
        mediaStream.getTracks().forEach((t) => t.stop());
        mediaStream = null;
      }
      const mime = (mediaRecorder && mediaRecorder.mimeType) || chosenMime || "audio/webm";
      const blob = new Blob(recordedChunks, { type: mime });
      if (blob.size < 400) {
        setOrbState("idle");
        setError("Recording was too short. Tap the orb, speak clearly, then tap to stop.");
        return;
      }
      const b64 = await blobToBase64(blob);
      await sendVoiceTurn({ audio_b64: b64, mime_type: mime });
    };

    mediaRecorder.start();
    setOrbState("listening");
    startLevelMeter(mediaStream);
  }

  function stopRecording() {
    unlockAudio();
    if (mediaRecorder && mediaRecorder.state === "recording") {
      setOrbState("thinking");
      mediaRecorder.stop();
    }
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

  async function sendVoiceTurn(payload) {
    setError("");
    setOrbState("thinking");
    const endpoint = mode === "doctor" ? "/api/voice/doctor" : "/api/voice/nurse";
    try {
      const resp = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.detail || "Voice request failed");
      }

      if (mode === "doctor") appState.doctor = data.state;
      else appState.nurse = data.state;

      if (data.audio_b64 && data.state && data.state.messages && data.state.messages.length) {
        const lastMsg = data.state.messages[data.state.messages.length - 1];
        audioCache.set(lastMsg.at + "|" + lastMsg.text, {
          b64: data.audio_b64,
          mime: data.audio_mime || "audio/wav",
          lang: data.detected_language || "english",
        });
      }

      renderAll();
      playReplyAudio(data.audio_b64, data.audio_mime, data.reply, data.detected_language);
    } catch (err) {
      setOrbState("idle");
      setError(err.message || "Couldn't reach Voice AI. Please try again.");
    }
  }

  // ---------------------------------------------------------------------------
  // Rendering
  // ---------------------------------------------------------------------------

  const LANG_BADGE = {
    english: "English",
    hindi: "Hindi",
    hinglish: "Hinglish",
    telugu: "Telugu",
    tenglish: "Tenglish",
  };

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderSamples() {
    const box = $("sample-chips");
    const list = SAMPLES[mode] || [];
    box.innerHTML = "";
    list.forEach((s) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "sample-chip";
      btn.textContent = s.label;
      btn.addEventListener("click", () => {
        unlockAudio();
        sendVoiceTurn({ text: s.text });
      });
      box.appendChild(btn);
    });
  }

  function renderConversation(messages) {
    const log = $("convo-log");
    if (!messages || !messages.length) {
      log.innerHTML =
        mode === "doctor"
          ? '<div class="convo-empty"><strong>Try saying:</strong> "Suresh Babu, 42 male, right side abdominal pain for 2 days, BP 120/80, USG shows inflamed appendix, plan lap appendicectomy, 2 days."<br/>Or speak naturally in <strong>Hindi, Hinglish, or Telugu</strong>.</div>'
          : '<div class="convo-empty"><strong>Try saying:</strong> "Bed 1 Lakshmi ko 102 fever hai, pulse 104 nahi 102" — or ask <strong>"Evariki jwaram undi?"</strong> / <strong>"Kisko bukhar hai?"</strong></div>';
      return;
    }

    log.innerHTML = "";
    messages.forEach((m) => {
      const div = document.createElement("div");
      div.className = "bubble " + (m.role === "user" ? "user" : "agent");
      const langLabel = LANG_BADGE[m.language] || m.language || "";
      const key = m.at + "|" + m.text;
      const cached = audioCache.get(key);

      const meta = document.createElement("div");
      meta.className = "bubble-meta";
      meta.innerHTML =
        "<span>" +
        (m.role === "user" ? "You" : "ClaimVoice") +
        "</span>" +
        (langLabel ? '<span class="lang-pill">' + esc(langLabel) + "</span>" : "");

      if (m.role === "agent") {
        const playBtn = document.createElement("button");
        playBtn.type = "button";
        playBtn.className = "bubble-play";
        playBtn.textContent = "Play";
        playBtn.addEventListener("click", () => {
          unlockAudio();
          if (cached) playReplyAudio(cached.b64, cached.mime, m.text, cached.lang);
          else speakFallbackTTS(m.text, m.language || "english");
        });
        meta.appendChild(playBtn);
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
    if (val && String(val).trim()) {
      el.textContent = String(val);
      el.classList.remove("empty");
    } else {
      el.textContent = "—";
      el.classList.add("empty");
    }
  }

  function renderDoctor(doc) {
    if (!doc) return;
    const pill = $("doc-status-pill");
    const missingCount = (doc.missing || []).length;
    const statusText = {
      idle: "Listening",
      missing_items: missingCount === 1 ? "Missing 1 item" : "Missing " + missingCount + " items",
      awaiting_confirmation: "Awaiting voice confirmation",
      finalized: "Finalized",
    };
    pill.textContent = statusText[doc.status] || "Listening";
    pill.className = "status-pill status-" + (doc.status || "idle");

    const pt = doc.patient || {};
    const nameEl = $("doc-patient-name");
    if (pt.name) {
      nameEl.textContent = pt.name;
      nameEl.classList.remove("empty");
      const metaBits = [];
      if (pt.age) metaBits.push(pt.age + (pt.sex ? pt.sex : " yrs"));
      else if (pt.sex) metaBits.push(pt.sex);
      if (pt.bed) metaBits.push("Bed " + String(pt.bed).replace(/^beds*/i, ""));
      metaBits.push(pt.card_id || "PM-JAY");
      $("doc-patient-meta").textContent = metaBits.join(" · ");
    } else {
      nameEl.textContent = "Speak a patient note to begin";
      nameEl.classList.add("empty");
      $("doc-patient-meta").textContent = "Ayushman Bharat PM-JAY · Cashless";
    }

    const pkgCard = $("doc-pkg-card");
    if (doc.package) {
      pkgCard.classList.remove("empty");
      $("doc-pkg-name").textContent = doc.package.code + " · " + doc.package.name;
      $("doc-pkg-rate").textContent = "₹" + Number(doc.package.amount || 0).toLocaleString("en-IN");
    } else {
      pkgCard.classList.add("empty");
      $("doc-pkg-name").textContent = "Pending diagnosis";
      $("doc-pkg-rate").textContent = "—";
    }

    const flagsBox = $("doc-flags");
    if (doc.flags && doc.flags.length) {
      flagsBox.hidden = false;
      flagsBox.textContent = doc.flags.map((f) => f.message).join(" ");
    } else {
      flagsBox.hidden = true;
    }

    const f = doc.fields || {};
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
      const bits = Object.entries(labs)
        .filter(([, lv]) => lv)
        .map(([lk, lv]) => lk.toUpperCase().replace("_", " ") + ": " + lv);
      setKV("kv-labs", bits.join(" · "));
    } else {
      setKV("kv-labs", "");
    }

    const los = val("los_days");
    setKV("kv-stay", los ? los + (Number(los) === 1 ? " day" : " days") : "");

    const list = doc.checklist || [];
    const done = list.filter((i) => i.done).length;
    $("checklist-count").textContent = done + " / " + list.length;
    $("checklist-bar").style.width = list.length ? Math.round((done / list.length) * 100) + "%" : "0%";

    const ul = $("doc-checklist");
    if (!list.length) {
      ul.innerHTML = '<li class="check-item"><span>Speak a clinical note to load the PM-JAY checklist</span></li>';
    } else {
      ul.innerHTML = list
        .map(
          (i) =>
            '<li class="check-item ' +
            (i.done ? "done" : "missing") +
            '"><span>' +
            esc(i.label) +
            '</span><span class="check-badge">' +
            (i.done ? "✓ Done" : "Missing") +
            "</span></li>"
        )
        .join("");
    }

    $("doc-finalized-bar").hidden = doc.status !== "finalized";
  }

  function renderNurse(nurse) {
    if (!nurse) return;
    const beds = nurse.beds || [];
    const hi = new Set(nurse.highlighted_beds || []);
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
    grid.innerHTML = beds
      .map((b) => {
        const v = b.vitals || {};
        const alerts = b.alerts || [];
        const hasFever = alerts.some((a) => a.kind === "fever");
        const hasLowSpo2 = alerts.some((a) => a.kind === "low_spo2");
        const hasHighPulse = alerts.some((a) => a.kind === "high_pulse");
        const hasBpAlert = alerts.some((a) => a.kind === "low_bp" || a.kind === "high_bp");
        const cls = ["bed-card", alerts.length ? "has-alert" : "", hi.has(b.bed) ? "highlighted" : ""].filter(Boolean).join(" ");

        return (
          '<article class="' +
          cls +
          '">' +
          '<div class="bed-top"><span class="bed-tag">Bed ' +
          b.bed +
          '</span><span class="patient-meta">' +
          b.age +
          b.sex +
          "</span></div>" +
          '<div class="bed-name">' +
          esc(b.patient_name) +
          "</div>" +
          '<div class="bed-dx">' +
          esc(b.diagnosis) +
          "</div>" +
          '<div class="vitals-row">' +
          '<div class="vital-pill ' + (hasBpAlert ? "bad" : "") + '"><span class="vital-k">BP</span><span class="vital-v">' + esc(v.bp || "—") + "</span></div>" +
          '<div class="vital-pill ' + (hasHighPulse ? "bad" : "") + '"><span class="vital-k">Pulse</span><span class="vital-v">' + esc(v.pulse ?? "—") + "</span></div>" +
          '<div class="vital-pill ' + (hasFever ? "bad" : "") + '"><span class="vital-k">Temp</span><span class="vital-v">' + esc(v.temp_f != null ? v.temp_f + "°" : "—") + "</span></div>" +
          '<div class="vital-pill ' + (hasLowSpo2 ? "bad" : "") + '"><span class="vital-k">SpO2</span><span class="vital-v">' + esc(v.spo2 != null ? v.spo2 + "%" : "—") + "</span></div>" +
          "</div>" +
          (alerts.length
            ? '<div class="alert-row">' +
              alerts.map((a) => '<span class="alert-badge ' + (a.severity === "warn" ? "warn" : "") + '">' + esc(a.label) + "</span>").join("") +
              "</div>"
            : "") +
          '<div class="bed-note">' +
          esc(b.note || "") +
          "</div>" +
          "</article>"
        );
      })
      .join("");
  }

  function renderAll() {
    const aiPill = $("ai-pill");
    if (appState.ai_ready) {
      aiPill.className = "ai-pill ready";
      $("ai-pill-text").textContent = "Voice AI Ready";
    } else {
      aiPill.className = "ai-pill offline";
      $("ai-pill-text").textContent = "Voice AI Offline (no key)";
    }

    $("view-doctor").hidden = mode !== "doctor";
    $("view-nurse").hidden = mode !== "nurse";
    $("tab-doctor").classList.toggle("active", mode === "doctor");
    $("tab-doctor").setAttribute("aria-selected", String(mode === "doctor"));
    $("tab-nurse").classList.toggle("active", mode === "nurse");
    $("tab-nurse").setAttribute("aria-selected", String(mode === "nurse"));

    renderSamples();
    if (mode === "doctor") {
      renderDoctor(appState.doctor);
      renderConversation(appState.doctor ? appState.doctor.messages : []);
    } else {
      renderNurse(appState.nurse);
      renderConversation(appState.nurse ? appState.nurse.messages : []);
    }
  }

  async function loadInitialState() {
    try {
      const resp = await fetch("/api/voice/state");
      if (resp.ok) {
        appState = await resp.json();
        renderAll();
      }
    } catch (_) {
      setError("Could not connect to ClaimVoice server.");
    }
  }

  // Events
  $("voice-orb").addEventListener("click", () => {
    if (orbState === "thinking") return;
    if (orbState === "listening") {
      stopRecording();
    } else {
      startRecording();
    }
  });

  $("tab-doctor").addEventListener("click", () => {
    if (mode === "doctor") return;
    stopAudioPlayback();
    mode = "doctor";
    setError("");
    setOrbState("idle");
    renderAll();
  });

  $("tab-nurse").addEventListener("click", () => {
    if (mode === "nurse") return;
    stopAudioPlayback();
    mode = "nurse";
    setError("");
    setOrbState("idle");
    renderAll();
  });

  $("btn-reset").addEventListener("click", async () => {
    stopAudioPlayback();
    setError("");
    audioCache.clear();
    $("audio-controls").hidden = true;
    try {
      const resp = await fetch("/api/voice/reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: "all" }),
      });
      if (resp.ok) {
        appState = await resp.json();
        setOrbState("idle");
        renderAll();
      }
    } catch (_) {
      setError("Could not reset demo.");
    }
  });

  $("btn-replay").addEventListener("click", () => {
    unlockAudio();
    if (lastReply.text) {
      playReplyAudio(lastReply.audio_b64, lastReply.audio_mime, lastReply.text, lastReply.lang);
    }
  });

  $("btn-stop-audio").addEventListener("click", () => stopAudioPlayback());

  $("fallback-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const inp = $("fallback-input");
    const txt = inp.value.trim();
    if (!txt || orbState === "thinking") return;
    unlockAudio();
    inp.value = "";
    sendVoiceTurn({ text: txt });
  });

  setOrbState("idle");
  loadInitialState();
})();
