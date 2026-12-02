"use strict";
// English Daily Trainer — vanilla JS frontend. All AI/STT/TTS happens on the backend.
const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const state = { status: null, session: null, qIndex: 0, rec: null, blob: null, busy: false };

async function api(path, opts = {}) {
  let res;
  try { res = await fetch("/api" + path, opts); }
  catch (e) { throw { code: "network", message: "Cannot reach the server. Check that the backend is running." }; }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw { status: res.status, ...(body.detail && typeof body.detail === "object" ? body.detail : { message: body.detail || res.statusText }) };
  return body;
}
const post = (p, b) => api(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b ?? {}) });
const put = (p, b) => api(p, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });

function banner(msg, kind = "error") {
  const b = $("#banner");
  if (!msg) { b.hidden = true; return; }
  b.textContent = msg; b.className = "banner " + kind; b.hidden = false;
}
const fail = (e) => banner(e.message || String(e));

// ---------------------------------------------------------------- navigation
function show(page) {
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("active", b.dataset.page === page));
  document.querySelectorAll(".page").forEach((p) => (p.hidden = p.id !== "page-" + page));
  banner(null);
  if (page === "dashboard") renderDashboard();
  if (page === "room") renderRoom();
  if (page === "mistakes") renderMistakes();
}
document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => show(b.dataset.page)));

async function loadSession() {
  const id = localStorage.getItem("sessionId");
  let s = null;
  try {
    s = id ? await api("/sessions/" + id) : await api("/sessions/active");
    if (!s.id) s = null;
  } catch (e) { s = null; }
  state.session = s;
  if (s) {
    localStorage.setItem("sessionId", s.id);
    const first = s.questions.findIndex((q) => q.status === "pending");
    state.qIndex = first === -1 ? s.questions.length - 1 : first;
  }
}

// ---------------------------------------------------------------- dashboard
async function renderDashboard() {
  const el = $("#page-dashboard");
  let prog = {};
  try { prog = await api("/progress"); } catch (e) { fail(e); }
  const s = state.session;
  const ai = state.status?.ai;
  el.innerHTML = `
    <div class="card"><h1>30 minutes today</h1>
      <p class="muted">Listen, speak, write, get corrected — then retry until it is right.</p>
      ${ai && !ai.llm ? `<p class="fail">AI integration unavailable: ${esc(ai.reason)}. Lessons can be opened but listening playback uses the browser voice and evaluation is disabled.</p>` : ""}
      ${s && s.status === "active" ? `
        <h3>${esc(s.scenario.topic)} <span class="tag">${esc(s.category)}</span><span class="tag">${s.scenario_source === "ai" ? "AI-generated" : "bundled"}</span></h3>
        <p class="muted small">You: ${esc(s.scenario.learner_role)} · Partner: ${esc(s.scenario.role)}</p>
        <div class="bar"><i style="width:${(100 * s.done) / s.questions.length}%"></i></div>
        <p class="small muted">${s.done} of ${s.questions.length} questions done</p>
        <div class="row"><button class="primary" id="continue">Continue learning</button></div>
      ` : `
        <div class="row">
          <select id="cat"><option value="technical">Technical meeting</option><option value="business">Business meeting</option><option value="daily">Daily conversation</option></select>
          <label class="small"><input type="checkbox" id="gen" ${ai?.llm ? "" : "disabled"}> Generate new scenario with AI</label>
          <button class="primary" id="start">Start lesson</button>
        </div>`}
    </div>
    <div class="grid">
      <div class="stat"><b>${prog.practice_days ?? 0}</b>practice days</div>
      <div class="stat"><b>${prog.finished_sessions ?? 0}</b>lessons finished</div>
      <div class="stat"><b>${prog.avg_listening ?? "–"}</b>avg listening</div>
      <div class="stat"><b>${prog.avg_grammar ?? "–"}</b>avg grammar</div>
      <div class="stat"><b>${prog.avg_attempt_number ?? "–"}</b>avg attempts</div>
      <div class="stat"><b>${prog.total_mistakes ?? 0}</b>mistakes logged</div>
    </div>
    <p class="muted small">${esc(prog.note || "")}</p>`;
  $("#continue")?.addEventListener("click", () => show("room"));
  $("#start")?.addEventListener("click", async () => {
    try {
      const s = await post("/sessions", { category: $("#cat").value, generate: $("#gen").checked });
      localStorage.setItem("sessionId", s.id); state.session = s; state.qIndex = 0; show("room");
    } catch (e) { fail(e); }
  });
}

// --------------------------------------------------------------- learning room
const curQ = () => state.session?.questions[state.qIndex];
const curA = () => { const q = curQ(); return q?.attempts[q.attempts.length - 1]; };

function taskStep(q, a) {
  if (!a || !a.listening) return 1;
  if (!a.has_audio || !a.transcript) return 2;
  if (!a.written_text) return 3;
  if (!a.evaluation) return 4;
  return 5; // feedback / retry
}

async function renderRoom() {
  const el = $("#page-room");
  const s = state.session;
  if (!s) { el.innerHTML = `<div class="card"><p>No active lesson. Start one from the Dashboard.</p></div>`; return; }
  if (s.status === "finished") return renderReport(await api(`/sessions/${s.id}/report`));
  const q = curQ(), a = curA(), step = taskStep(q, a);
  const names = ["1 · Listen & type", "2 · Speak", "3 · Type it", "Evaluate"];
  el.innerHTML = `
    <div class="card">
      <div class="row" style="justify-content:space-between"><div><h2>${esc(s.scenario.topic)}</h2>
      <div class="muted small">${esc(s.scenario.role)} · ${esc(s.scenario.context)}</div></div>
      <div class="small muted">Question ${state.qIndex + 1}/${s.questions.length} · attempt ${q.attempts.length || 1}/${q.max_attempts}</div></div>
      <div class="bar" style="margin-top:10px"><i style="width:${(100 * s.done) / s.questions.length}%"></i></div>
    </div>
    <div class="card" id="task">
      <div class="steps">${names.map((n, i) => `<div class="step ${step === i + 1 ? "cur" : step > i + 1 ? "done" : ""}">${n}</div>`).join("")}</div>
      <div id="stage"></div>
    </div>`;
  const stage = $("#stage");
  if (q.status !== "pending" && !(a && a.evaluation && step === 5)) { /* closed question handled below */ }
  if (step === 1) stage1(stage, q);
  else if (step === 2) stage2(stage, q, a);
  else if (step === 3) stage3(stage, q, a);
  else if (step === 4) stage4(stage, q, a);
  else stage5(stage, q, a);
}

// Task 1 -----------------------------------------------------------
function stage1(el, q) {
  el.innerHTML = `
    <h3>Task 1 — Listen and type the question</h3>
    <div class="hidden-q">● ● ● question hidden — listen carefully ● ● ●</div>
    <div class="row" style="margin:12px 0">
      <button class="primary" id="play">▶ Play question</button>
      <select id="speed"><option value="0.75">0.75×</option><option value="1" selected>1×</option><option value="1.25">1.25×</option></select>
      <span id="audioNote" class="small muted"></span>
    </div>
    <label class="small muted">YOUR TRANSCRIPTION</label>
    <textarea id="typed" placeholder="Type what you heard…"></textarea>
    <div class="row" style="margin-top:12px"><button class="primary" id="go">Evaluate listening accuracy</button></div>`;
  let audio;
  $("#play").onclick = async () => {
    const rate = parseFloat($("#speed").value);
    try {
      if (!audio) {
        const res = await fetch(`/api/questions/${q.id}/audio`);
        if (!res.ok) throw new Error("tts");
        audio = new Audio(URL.createObjectURL(await res.blob()));
      }
      audio.playbackRate = rate; audio.currentTime = 0; await audio.play();
      $("#audioNote").textContent = "";
    } catch (e) {
      // Browser TTS is a labelled fallback only; it needs the question text from the server.
      const t = await api(`/questions/${q.id}/fallback-text`).catch(() => null);
      $("#audioNote").textContent = "High-quality TTS unavailable (" + (state.status?.ai?.reason || "server error") + "). Browser voice fallback not possible without server text.";
      if (t?.text && "speechSynthesis" in window) {
        const u = new SpeechSynthesisUtterance(t.text); u.lang = "en-US"; u.rate = rate; speechSynthesis.speak(u);
        $("#audioNote").textContent = "Using browser voice (fallback — quality and accent vary).";
      }
    }
  };
  $("#go").onclick = async () => {
    const typed = $("#typed").value.trim();
    if (!typed) return banner("Type what you heard first.");
    try {
      const r = await post(`/questions/${q.id}/listening`, { typed });
      await refresh();
      const l = r.listening;
      banner(`Listening accuracy ${l.score}%.` + (l.missing_words.length ? ` Missing: ${l.missing_words.join(", ")}.` : "") +
        (l.incorrect_words.length ? ` Different: ${l.incorrect_words.join(", ")}.` : "") + ` The question was: “${r.question}”`, "info");
    } catch (e) { fail(e); }
  };
}

// Task 2 -----------------------------------------------------------
function pickMime() {
  const c = ["audio/webm;codecs=opus", "audio/mp4", "audio/webm", "audio/ogg"];
  return c.find((m) => window.MediaRecorder && MediaRecorder.isTypeSupported(m)) || "";
}
function stage2(el, q, a) {
  const hasSavedAudio = a.has_audio && !a.transcript;
  el.innerHTML = `
    <h3>Task 2 — Answer out loud</h3>
    <div class="qtext">“${esc(q.text)}”</div>
    <p class="muted small">Speak naturally and explain your reasoning. Don't read a script. ${q.attempts.length > 1 ? "Record your corrected answer." : ""}</p>
    <div class="rec"><button class="recbtn" id="rec">● Rec</button><canvas id="wave" width="360" height="48"></canvas><span id="timer" class="muted">0:00</span></div>
    <audio id="preview" controls hidden style="width:100%;margin-top:10px"></audio>
    <div class="row" style="margin-top:12px">
      <button class="primary" id="send" disabled>Upload &amp; transcribe</button>
      ${hasSavedAudio ? `<button class="secondary" id="retx">Retry transcription of saved recording</button>` : ""}
    </div>`;
  const btn = $("#rec"), send = $("#send");
  let stream, mr, chunks, t0, tick, raf, ctx;
  state.blob = null;
  const stopAll = () => { clearInterval(tick); cancelAnimationFrame(raf); stream?.getTracks().forEach((t) => t.stop()); ctx?.close(); };
  btn.onclick = async () => {
    if (mr && mr.state === "recording") { mr.stop(); return; }
    if (!window.MediaRecorder || !navigator.mediaDevices) return banner("This browser cannot record audio (needs HTTPS or localhost and MediaRecorder).");
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch (e) { return banner("Microphone access was denied or no microphone was found. Allow microphone permission in the browser and try again."); }
    chunks = []; const mime = pickMime();
    mr = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    mr.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    mr.onerror = () => { stopAll(); banner("Recording was interrupted. Please record again."); btn.classList.remove("on"); };
    mr.onstop = () => {
      stopAll(); btn.classList.remove("on"); btn.textContent = "● Rec";
      if (!chunks.length) return banner("Nothing was recorded. Please try again.");
      state.blob = new Blob(chunks, { type: mr.mimeType || "audio/webm" });
      const p = $("#preview"); p.src = URL.createObjectURL(state.blob); p.hidden = false; send.disabled = false;
    };
    mr.start(1000); t0 = Date.now(); btn.classList.add("on"); btn.textContent = "■ Stop"; banner(null); send.disabled = true;
    tick = setInterval(() => { const s = Math.floor((Date.now() - t0) / 1000); $("#timer").textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; }, 250);
    try { // simple live level meter
      ctx = new (window.AudioContext || window.webkitAudioContext)(); const an = ctx.createAnalyser(); an.fftSize = 256;
      ctx.createMediaStreamSource(stream).connect(an); const d = new Uint8Array(an.frequencyBinCount), cv = $("#wave"), g = cv.getContext("2d");
      const draw = () => { an.getByteFrequencyData(d); g.clearRect(0, 0, cv.width, cv.height); g.fillStyle = "#1f6f6b";
        for (let i = 0; i < 60; i++) { const h = (d[i] / 255) * cv.height; g.fillRect(i * 6, (cv.height - h) / 2, 4, Math.max(2, h)); } raf = requestAnimationFrame(draw); };
      draw();
    } catch (e) { /* meter is optional */ }
  };
  send.onclick = async () => {
    if (!state.blob) return;
    send.disabled = true; send.textContent = "Transcribing…";
    const ext = state.blob.type.includes("mp4") ? "m4a" : state.blob.type.includes("ogg") ? "ogg" : "webm";
    const fd = new FormData(); fd.append("audio", state.blob, `answer.${ext}`);
    try { await api(`/attempts/${a.id}/audio`, { method: "POST", body: fd }); await refresh(); }
    catch (e) {
      if (e.audio_saved) { banner(e.message + " Your recording is saved — use “Retry transcription”."); await refresh(); }
      else { fail(e); send.disabled = false; send.textContent = "Upload & transcribe"; }
    }
  };
  $("#retx")?.addEventListener("click", async () => {
    try { await post(`/attempts/${a.id}/transcribe`); await refresh(); } catch (e) { fail(e); }
  });
}

// Task 3 -----------------------------------------------------------
function stage3(el, q, a) {
  el.innerHTML = `
    <h3>Task 3 — Type what you just said</h3>
    <p class="muted small">Write your spoken answer from memory. The transcript is not shown, so this checks what you actually produced.</p>
    <label class="small muted">YOUR WRITTEN ANSWER</label>
    <textarea id="written" placeholder="Type what you just said…"></textarea>
    <div class="row" style="margin-top:12px"><button class="primary" id="go">Submit &amp; evaluate</button></div>`;
  $("#go").onclick = async () => {
    const text = $("#written").value.trim();
    if (!text) return banner("Type your answer first.");
    $("#go").disabled = true; $("#go").textContent = "Evaluating…";
    try { await put(`/attempts/${a.id}/written`, { text }); await refresh(); await evaluate(a.id); }
    catch (e) { fail(e); $("#go").disabled = false; $("#go").textContent = "Submit & evaluate"; }
  };
}
async function evaluate(aid) {
  try { await post(`/attempts/${aid}/evaluate`); banner(null); } catch (e) { fail(e); }
  await refresh();
}
function stage4(el, q, a) { // written saved but evaluation missing (e.g. API failure) -> recovery
  el.innerHTML = `<h3>Evaluation pending</h3><p class="muted">Your answers are saved. The evaluation did not complete.</p>
    <button class="primary" id="ev">Evaluate now</button>`;
  $("#ev").onclick = () => { $("#ev").disabled = true; evaluate(a.id); };
}

// Feedback / retry ------------------------------------------------
function stage5(el, q, a) {
  const ev = a.evaluation, co = a.correction;
  const sc = ev.scores;
  const dim = [["Grammar", sc.grammar], ["Vocabulary", sc.vocabulary], ["Relevance", sc.relevance],
    ["Intelligibility*", sc.pronunciation], ["Fluency", sc.fluency]];
  const pc = ev.pass_conditions;
  const canRetry = !a.passed && q.status === "pending" && q.attempts.length < q.max_attempts;
  el.innerHTML = `
    <h3>${a.passed ? '<span class="pass">Passed ✓</span>' : '<span class="fail">Retry required</span>'} · overall ${ev.overall_score}</h3>
    <div class="grid">${dim.map(([n, v]) => `<div class="stat"><b>${v ?? "–"}</b>${n}</div>`).join("")}
      <div class="stat"><b>${ev.listening.score}%</b>Listening</div></div>
    <p class="small muted">*Intelligibility is an STT-confidence proxy, not a phoneme-level pronunciation check. Spoken ↔ written similarity: ${Math.round((a.spoken_written_similarity || 0) * 100)}%.</p>
    <details open><summary>Pass conditions</summary><ul class="small">${Object.entries(pc).map(([k, v]) => `<li>${v ? "✓" : "✗"} ${esc(k.replace(/_/g, " "))}</li>`).join("")}</ul></details>
    <h3>What you said</h3><div class="ver"><b>Spoken:</b> ${esc(a.transcript)}</div><div class="ver"><b>Written:</b> ${esc(a.written_text)}</div>
    ${ev.errors.length ? `<h3>Errors</h3>${ev.errors.map((e) => `<div class="err ${esc(e.severity)}"><span class="tag">${esc(e.severity)}</span><span class="tag">${esc(e.category)}</span>
      <del>${esc(e.original)}</del> → <ins>${esc(e.correction)}</ins><div class="small muted">${esc(e.explanation)}</div></div>`).join("")}` : "<p>No errors found.</p>"}
    <h3>Three versions</h3>
    <div class="ver"><b>A · Corrected:</b> ${esc(co.corrected_answer)}</div>
    <div class="ver"><b>B · Natural:</b> ${esc(co.natural_answer)}</div>
    <div class="ver"><b>C · Professional:</b> ${esc(co.professional_answer)}</div>
    <p class="small"><b>Learning point:</b> ${esc(co.learning_point)}</p>
    <div class="row" style="margin-top:12px">
      ${canRetry ? `<button class="primary" id="retry">Retry: rewrite &amp; record again</button>` : ""}
      ${!canRetry && !a.passed && q.status === "weak" ? `<span class="muted small">Maximum attempts reached. Marked as a weakness for later review.</span>` : ""}
      ${q.status !== "pending" ? `<button class="primary" id="next">${state.qIndex < state.session.questions.length - 1 ? "Next question" : "Finish lesson"}</button>` : ""}
    </div>`;
  $("#retry")?.addEventListener("click", async () => { try { await post(`/questions/${q.id}/retry`); await refresh(); } catch (e) { fail(e); } });
  $("#next")?.addEventListener("click", async () => {
    if (state.qIndex < state.session.questions.length - 1) { state.qIndex++; banner(null); renderRoom(); }
    else { try { renderReport(await post(`/sessions/${state.session.id}/finish`)); await loadSession(); } catch (e) { fail(e); } }
  });
}

function renderReport(r) {
  const el = $("#page-room");
  const v = (x) => (x ?? "–");
  el.innerHTML = `<div class="card"><h2>Session report</h2>
    <div class="grid">
      <div class="stat"><b>${r.passed}/${r.total_questions}</b>passed</div><div class="stat"><b>${r.weak}</b>weak (review later)</div>
      <div class="stat"><b>${v(r.avg_listening)}</b>listening</div><div class="stat"><b>${v(r.avg_grammar)}</b>grammar</div>
      <div class="stat"><b>${v(r.avg_vocabulary)}</b>vocabulary</div><div class="stat"><b>${v(r.avg_fluency)}</b>fluency</div>
      <div class="stat"><b>${v(r.avg_intelligibility_proxy)}</b>intelligibility*</div><div class="stat"><b>${v(r.avg_attempts)}</b>avg attempts</div></div>
    <h3>Repeated mistakes</h3>${r.repeated_mistakes.map((m) => `<span class="tag">${esc(m.category)} ×${m.n}</span>`).join("") || "<p class='muted'>None</p>"}
    <h3>New vocabulary</h3><ul>${r.new_vocabulary.map((t) => `<li><b>${esc(t.term)}</b> — ${esc(t.note)}</li>`).join("") || "<li class='muted'>None</li>"}</ul>
    <p class="small muted">${esc(r.note)}</p>
    <button class="primary" id="home">Back to dashboard</button></div>`;
  $("#home").onclick = () => { localStorage.removeItem("sessionId"); state.session = null; show("dashboard"); };
}

async function refresh() {
  const id = state.session.id;
  state.session = await api("/sessions/" + id);
  renderRoom();
}

// ------------------------------------------------------------ mistake notebook
async function renderMistakes() {
  const el = $("#page-mistakes");
  try {
    const { groups } = await api("/mistakes");
    el.innerHTML = `<div class="card"><h2>Mistake Notebook</h2>${groups.length ? `<table><tr><th>Mistake</th><th>Frequency</th><th>Status</th></tr>
      ${groups.map((g) => `<tr><td>${esc(g.category)}</td><td>${g.frequency}</td><td>${esc(g.status)}</td></tr>
      <tr><td colspan="3" class="small muted">${g.examples.map((x) => `<del>${esc(x.original)}</del> → <ins>${esc(x.correction)}</ins>`).join("<br>")}</td></tr>`).join("")}</table>`
      : "<p class='muted'>No mistakes recorded yet.</p>"}</div>`;
  } catch (e) { fail(e); }
}

(async function init() {
  try { state.status = await api("/status"); } catch (e) { fail(e); }
  await loadSession();
  show("dashboard");
})();
