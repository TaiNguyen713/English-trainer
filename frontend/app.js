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
  if (res.status === 401 && body.detail?.code === "auth_required") { showLogin(); throw { code: "auth_required", message: "Please sign in." }; }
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
  if (page === "review") renderReview();
  if (page === "library") renderLibrary();
  if (page === "settings") renderSettings();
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
const TYPE_LABEL = { conversation: "Conversation", grammar: "Grammar", review: "Review" };
async function updateDueBadge() {
  try { const r = await api("/reviews/stats"); $("#dueBadge").innerHTML = r.due ? `<span class="badge">${r.due}</span>` : ""; } catch (e) { /* non-critical */ }
}
async function renderDashboard() {
  const el = $("#page-dashboard");
  let prog = {}, plan = null, week = null, mastery = { topics: [] }, rv = { due: 0, total: 0 };
  try { [prog, plan, week, mastery, rv] = await Promise.all([api("/progress"), api("/curriculum/today"), api("/curriculum/week"), api("/grammar/mastery"), api("/reviews/stats")]); }
  catch (e) { fail(e); }
  const s = state.session, ai = state.status?.ai;
  const todays = s && s.lesson_date === plan?.date ? s : null;
  const quota = plan?.quota ? Object.entries(plan.quota).map(([k, v]) => `${v} ${k}`).join(" + ") : "";
  el.innerHTML = `
    <div class="card"><h1>30 minutes today</h1>
      ${ai && !ai.llm ? `<div class="item no"><b>No API key yet.</b> Grammar exercises, reviews and keyword search work now. The listen → speak → evaluate loop needs an OpenAI key. <div class="row" style="margin-top:8px"><button class="primary" id="addKey">Add API key</button></div></div>` : ""}
      ${plan ? `<h3>${esc(plan.weekday)} · ${esc(plan.label)} <span class="tag">${esc(plan.level)}</span></h3>
        <p class="muted small">Day ${plan.cycle_day} of the 30-day cycle ${quota ? "· plan: " + esc(quota) : ""}${plan.grammar_title ? "· topic: " + esc(plan.grammar_title) + " (chosen from your mistakes and review schedule)" : ""}</p>
        <div class="week">${(week?.days || []).map((d) => `<div class="day ${d.is_today ? "today" : ""} ${d.completed ? "done" : ""}">${d.weekday}<br>${d.lesson_type === "grammar" ? "Gr" : d.lesson_type === "review" ? "Rev" : "Conv"}${d.completed ? " ✓" : ""}</div>`).join("")}</div>` : ""}
      <div class="row">
        ${todays && todays.status === "active" ? `<button class="primary" id="continue">Continue today’s lesson</button>`
          : todays ? `<span class="pass">Today’s lesson finished ✓</span>`
          : `<button class="primary" id="startToday">Start today’s lesson</button>
             <label class="small"><input type="checkbox" id="genToday" ${ai?.llm ? "" : "disabled"}> generate new scenario with AI</label>`}
        ${rv.due ? `<button class="secondary" id="goReview">Review ${rv.due} due card${rv.due > 1 ? "s" : ""}</button>` : ""}
      </div>
    </div>
    <div class="grid">
      <div class="stat"><b>${prog.practice_days ?? 0}</b>practice days</div>
      <div class="stat"><b>${prog.finished_sessions ?? 0}</b>lessons finished</div>
      <div class="stat"><b>${prog.avg_listening ?? "–"}</b>avg listening</div>
      <div class="stat"><b>${prog.avg_grammar ?? "–"}</b>avg grammar</div>
      <div class="stat"><b>${rv.learned}/${rv.total}</b>review cards learned</div>
      <div class="stat"><b>${week?.profile?.level ?? "–"}</b>adaptive level</div>
    </div>
    <div class="card" style="margin-top:16px"><h3>Grammar mastery by topic</h3>
      ${mastery.topics.map((t) => `<div class="row small" style="margin:6px 0"><span style="flex:1;min-width:180px">${esc(t.title)} <span class="muted">(${t.day === "tue" ? "Tue" : "Thu"})</span></span>
        <div class="meter" style="flex:1"><i style="width:${t.mastery ?? 0}%"></i></div><span class="muted" style="width:90px">${t.mastery == null ? "not started" : t.mastery + "%"}</span></div>`).join("")}
    </div>
    <details class="card"><summary>Free practice (outside the schedule)</summary>
      <div class="row" style="margin-top:10px"><select id="cat"><option value="technical">Technical meeting</option><option value="business">Business meeting</option><option value="daily">Daily conversation</option></select>
      <button class="secondary" id="start">Start free practice</button></div></details>
    <p class="muted small">${esc(prog.note || "")}</p>`;
  $("#continue")?.addEventListener("click", () => show("room"));
  $("#addKey")?.addEventListener("click", () => show("settings"));
  $("#goReview")?.addEventListener("click", () => show("review"));
  $("#startToday")?.addEventListener("click", async () => {
    try {
      const s = await post("/lessons/today", { generate: !!$("#genToday")?.checked });
      localStorage.setItem("sessionId", s.id); state.session = s; state.qIndex = 0; show("room");
    } catch (e) { fail(e); }
  });
  $("#start")?.addEventListener("click", async () => {
    try {
      const s = await post("/sessions", { category: $("#cat").value, generate: false });
      localStorage.setItem("sessionId", s.id); state.session = s; state.qIndex = 0; show("room");
    } catch (e) { fail(e); }
  });
  updateDueBadge();
}

// -------------------------------------------------------- spaced-repetition review
async function renderReview(host = $("#page-review"), onDone) {
  let data;
  try { data = await api("/reviews/due?limit=10"); } catch (e) { return fail(e); }
  const items = data.items; let i = 0;
  const draw = () => {
    if (i >= items.length) {
      host.innerHTML = `<div class="card"><h2>Review</h2><p>${items.length ? "All due cards done ✓" : "Nothing is due right now. Cards appear one day after you make a mistake or meet new vocabulary."}</p>
        ${data.total_due > items.length ? `<p class="muted small">${data.total_due - items.length} more are due.</p>` : ""}${onDone ? '<button class="primary" id="rdone">Continue</button>' : ""}</div>`;
      $("#rdone")?.addEventListener("click", onDone); updateDueBadge(); return;
    }
    const it = items[i];
    host.innerHTML = `<div class="card"><h2>Review <span class="muted small">${i + 1}/${items.length} · ${data.total_due} due</span></h2>
      <span class="tag">${it.kind === "mistake" ? "fix the mistake" : "vocabulary"}</span><p class="qtext">${esc(it.prompt)}</p><p class="muted small">${esc(it.instruction)}</p>
      <input type="text" id="ra" autocomplete="off" autocapitalize="off"><div id="rres"></div>
      <div class="row" style="margin-top:12px"><button class="primary" id="rcheck">Check</button></div></div>`;
    const input = $("#ra"); input.focus();
    const check = async () => {
      if (!input.value.trim()) return;
      try {
        const r = await post(`/reviews/${it.id}/answer`, { answer: input.value });
        input.disabled = true;
        $("#rres").innerHTML = `<div class="item ${r.correct ? "ok" : "no"}"><b>${r.correct ? "Correct ✓" : "Not quite"}</b>${r.correct ? "" : `<div>Expected: <ins>${esc(r.expected)}</ins></div>`}
          ${r.hint ? `<div class="small muted">${esc(r.hint)}</div>` : ""}<div class="small muted">Next review in ${r.next_due_in_days} day${r.next_due_in_days > 1 ? "s" : ""}.</div></div>`;
        const b = $("#rcheck"); b.textContent = i + 1 < items.length ? "Next card" : "Finish"; b.onclick = () => { i++; draw(); };
      } catch (e) { fail(e); }
    };
    $("#rcheck").onclick = check; input.onkeydown = (e) => e.key === "Enter" && ($("#rcheck").textContent === "Check" ? check() : $("#rcheck").click());
  };
  draw();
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
  if (s.lesson_type === "grammar" && s.stage !== "speaking") return renderGrammar(el, s);
  if (s.lesson_type === "review") return renderWeekly(el, s);
  const q = curQ(), a = curA(), step = taskStep(q, a);
  const names = ["1 · Listen & type", "2 · Speak", "3 · Type it", "Evaluate"];
  el.innerHTML = `
    <div class="card">
      <div class="row" style="justify-content:space-between"><div><h2>${esc(q.topic || s.scenario.topic)}</h2>
      <div class="muted small">${esc(q.role || s.scenario.role)} · ${esc(q.context || s.scenario.context)}</div>
      ${s.grounded_on?.length ? `<div class="muted small">Based on your books: ${s.grounded_on.map(esc).join("; ")}</div>` : ""}</div>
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
  // iOS Safari only allows play() inside the tap itself, so the <audio> element streams straight
  // from the server (no fetch-then-play) and play() is called synchronously in the click handler.
  let audio, usedFallback = false;
  const rate = () => parseFloat($("#speed").value);
  const fallback = async (why) => {
    if (usedFallback) return; usedFallback = true;
    const t = await api(`/questions/${q.id}/fallback-text`).catch(() => null);
    $("#audioNote").textContent = "High-quality voice unavailable (" + why + ").";
    if (t?.text && "speechSynthesis" in window) {
      const u = new SpeechSynthesisUtterance(t.text); u.lang = "en-US"; u.rate = rate(); speechSynthesis.speak(u);
      $("#audioNote").textContent = "Using the browser voice as a fallback — quality and accent vary.";
    }
    usedFallback = false;
  };
  $("#play").onclick = () => {
    if (!audio) {
      audio = new Audio(`/api/questions/${q.id}/audio`);
      audio.preload = "auto";
      audio.addEventListener("error", () => fallback(state.status?.ai?.reason || "could not load the audio"));
      audio.addEventListener("loadedmetadata", () => { audio.playbackRate = rate(); });
      audio.addEventListener("playing", () => { $("#audioNote").textContent = ""; });
    }
    audio.playbackRate = rate(); audio.currentTime = 0;
    const p = audio.play();
    if (p && p.catch) p.catch((e) => { if (e.name === "NotAllowedError") $("#audioNote").textContent = "Tap Play again to start the audio."; });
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
      ${q.status !== "pending" ? `<button class="primary" id="next">${state.qIndex < state.session.questions.length - 1 ? "Next question" : state.session.lesson_type === "grammar" ? "Continue to the test" : "Finish lesson"}</button>` : ""}
    </div>`;
  $("#retry")?.addEventListener("click", async () => { try { await post(`/questions/${q.id}/retry`); await refresh(); } catch (e) { fail(e); } });
  $("#next")?.addEventListener("click", async () => {
    if (state.qIndex < state.session.questions.length - 1) { state.qIndex++; banner(null); renderRoom(); }
    else if (state.session.lesson_type === "grammar") { try { await post(`/sessions/${state.session.id}/advance`); await refresh(); } catch (e) { fail(e); } }
    else { try { renderReport(await post(`/sessions/${state.session.id}/finish`)); await loadSession(); } catch (e) { fail(e); } }
  });
}


// ------------------------------------------------------------------ Grammar Day
const GSTAGES = [["review", "Review old mistakes"], ["lesson", "New topic"], ["exercises", "Guided exercises"], ["speaking", "Speaking"], ["test", "Test"]];
function renderGrammar(el, s) {
  const g = s.grammar, st = s.stage, idx = GSTAGES.findIndex((x) => x[0] === st);
  const head = `<div class="card"><h2>${esc(g.title)}</h2><div class="steps">${GSTAGES.map(([k, n], i) =>
    `<div class="step ${k === st ? "cur" : i < idx || st === "done" ? "done" : ""}">${n}</div>`).join("")}</div><div id="gbody"></div></div>`;
  el.innerHTML = head; const body = $("#gbody");
  const advance = async () => { try { await post(`/sessions/${s.id}/advance`); await refresh(); } catch (e) { fail(e); } };
  const nextBtn = (label = "Continue", disabled = false) => `<div class="row" style="margin-top:12px"><button class="primary" id="gnext" ${disabled ? "disabled" : ""}>${label}</button></div>`;
  if (st === "review") {
    const m = g.old_mistakes;
    body.innerHTML = `<h3>Warm-up: your recurring mistakes</h3>${m.top_categories.length ? m.top_categories.map((c) => `<span class="tag">${esc(c.category)} ×${c.n}</span>`).join("") : "<p class='muted'>No mistakes recorded yet — a clean slate.</p>"}
      ${m.recent.map((x) => `<div class="err"><del>${esc(x.original)}</del> → <ins>${esc(x.correction)}</ins><div class="small muted">${esc(x.explanation)}</div></div>`).join("")}${nextBtn()}`;
  } else if (st === "lesson") {
    body.innerHTML = `<h3>The rule</h3><ul class="rule">${g.rule.map((r) => `<li>${esc(r)}</li>`).join("")}</ul><h3>Examples</h3>${g.examples.map((e) => `<div class="ver">${esc(e)}</div>`).join("")}
      ${g.references?.length ? `<h3>From your books</h3><p class="muted small">Short excerpts for reference — open the book for the full explanation.</p>${g.references.map((r) => `<div class="ver"><div class="small muted">📖 ${esc(r.citation)}</div>${esc(r.snippet)}</div>`).join("")}` : ""}${nextBtn("Start exercises")}`;
  } else if (st === "exercises" || st === "test") {
    const phase = st === "exercises" ? "guided" : "test", items = g[phase];
    body.innerHTML = `<h3>${st === "exercises" ? "Guided exercises" : "Final test"}</h3><p class="muted small">Two tries per item; then the answer is shown.</p>` + items.map((it) => `
      <div class="item ${it.correct ? "ok" : it.revealed ? "no" : ""}" id="it${it.idx}"><div class="qtext" style="font-size:1.1rem">${esc(it.prompt)}</div>
      ${it.correct || it.revealed ? `<div class="small">${it.correct ? "✓ Correct" : "Answer"}: <ins>${esc(it.expected)}</ins></div><div class="small muted">${esc(it.explanation)}</div>`
        : `<input type="text" id="in${it.idx}" autocomplete="off" autocapitalize="off" placeholder="Your answer"><div class="row" style="margin-top:8px"><button class="secondary" data-i="${it.idx}">Check</button><span class="small muted" id="fb${it.idx}">${it.tries ? "Try again — attempt " + (it.tries + 1) + "/2" : ""}</span></div>`}</div>`).join("") +
      nextBtn(st === "exercises" ? "Continue to speaking" : "Finish test", !items.every((i) => i.correct || i.revealed));
    body.querySelectorAll("button[data-i]").forEach((b) => (b.onclick = async () => {
      const i = b.dataset.i, v = $("#in" + i).value.trim(); if (!v) return;
      try { const r = await post(`/sessions/${s.id}/grammar/${phase}/${i}/answer`, { answer: v }); if (!r.correct && !r.revealed) { $("#fb" + i).textContent = r.message; return; } await refresh(); }
      catch (e) { fail(e); }
    }));
  } else if (st === "done") {
    body.innerHTML = `<h3>All done ✓</h3><p class="muted">Finish to save your grammar mastery and schedule the next review.</p><div class="row"><button class="primary" id="gnext">Finish lesson</button></div>`;
    $("#gnext").onclick = async () => { try { renderReport(await post(`/sessions/${s.id}/finish`)); await loadSession(); } catch (e) { fail(e); } };
    return;
  }
  const nb = $("#gnext"); if (nb && st !== "done") nb.onclick = advance;
}

// ------------------------------------------------------------------ Weekly review
function renderWeekly(el, s) {
  const w = s.weekly;
  el.innerHTML = `<div class="card"><h2>Weekly review</h2><div class="grid">
    <div class="stat"><b>${w.sessions_finished}</b>lessons finished</div><div class="stat"><b>${w.questions_passed}</b>questions passed</div>
    <div class="stat"><b>${w.questions_weak}</b>weak (retry later)</div><div class="stat"><b>${w.cards_due}</b>cards due</div></div>
    <h3>Mistake trend</h3>${w.mistake_trend.length ? `<table><tr><th>Category</th><th>This week</th><th>Last week</th></tr>${w.mistake_trend.map((t) => `<tr><td>${esc(t.category)}</td><td>${t.this_week}</td><td>${t.last_week}</td></tr>`).join("")}</table>` : "<p class='muted'>No mistakes logged.</p>"}
    <div id="wcards" style="margin-top:12px"></div><div class="row" style="margin-top:12px"><button class="primary" id="wfinish">Finish weekly review</button></div></div>`;
  renderReview($("#wcards"));
  $("#wfinish").onclick = async () => { try { renderReport(await post(`/sessions/${s.id}/finish`)); await loadSession(); } catch (e) { fail(e); } };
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


// ---------------------------------------------------------------- Knowledge Library
let libTimer;
const STATUS_TXT = { ready: "ready", pending: "processing…", needs_ocr: "needs OCR", failed: "failed" };
async function renderLibrary() {
  clearTimeout(libTimer);
  const el = $("#page-library");
  let data, vocab = { terms: [] };
  try { [data, vocab] = await Promise.all([api("/library/documents"), api("/vocabulary")]); } catch (e) { return fail(e); }
  const busy = data.documents.some((d) => d.status === "pending");
  const bk = (d) => `<span class="tag">local: ${esc(d.local_status)}${d.embedded ? " + vectors" : ""}</span><span class="tag" title="${esc(d.openai_note || "")}">OpenAI: ${esc(d.openai_status)}</span>`;
  el.innerHTML = `
    <div class="card"><h2>Knowledge Library</h2>
      <p class="muted small">Add your own books (PDF, DOCX, TXT). They are indexed locally (keyword + semantic) and, when an API key is set, in an OpenAI vector store. Lessons use short cited excerpts only. Make sure you have the right to use each file. Provider: <b>${esc(data.provider)}</b>${data.openai_available ? "" : " · OpenAI unavailable (no key) — local search only"}.</p>
      <form id="up" class="row"><input type="file" id="file" accept=".pdf,.docx,.txt,.md" required>
        <select id="ucat"><option>grammar</option><option>vocabulary</option><option>general</option><option>business</option><option>technical</option><option>other</option></select>
        <select id="ulvl"><option value="">any level</option><option>B1</option><option>B2</option><option>C1</option></select>
        <input type="text" id="utitle" placeholder="Title (optional)" style="max-width:240px"><button class="primary" id="ubtn">Upload &amp; index</button></form>
      <p class="muted small">Or drop files in <code>${esc(data.inbox)}</code> and <button class="secondary" id="scan" style="min-height:36px;padding:4px 12px">scan folder</button></p></div>
    <div class="card"><h3>Documents (${data.documents.length})</h3>${data.documents.length ? data.documents.map((d) => `
      <div class="item ${d.status === "ready" ? "ok" : d.status === "pending" ? "" : "no"}"><b>${esc(d.title)}</b> <span class="tag">${esc(d.category)}</span>${d.level ? `<span class="tag">${esc(d.level)}</span>` : ""}
        <span class="tag">${STATUS_TXT[d.status] || d.status}</span>
        <div class="small muted">${d.pages} pages · ${d.chunk_count} passages · ${bk(d)}</div>
        ${d.error ? `<div class="small fail">${esc(d.error)}</div>` : ""}${(d.quality?.warnings || []).filter((w) => w !== d.error).map((w) => `<div class="small" style="color:var(--warn)">⚠ ${esc(w)}</div>`).join("")}
        ${d.openai_note ? `<div class="small muted">${esc(d.openai_note)}</div>` : ""}
        <div class="row" style="margin-top:6px"><button class="secondary" data-act="reindex" data-id="${d.id}" style="min-height:36px;padding:4px 12px">Re-index</button>
        <button class="secondary" data-act="del" data-id="${d.id}" style="min-height:36px;padding:4px 12px">Delete</button></div></div>`).join("") : "<p class='muted'>No books yet. Add your first PDF above.</p>"}</div>
    <div class="card"><h3>Search your books</h3><div class="row"><input type="text" id="sq" placeholder="e.g. present perfect for experience" style="flex:1;min-width:200px">
      <select id="smode"><option value="auto">auto</option><option value="hybrid">hybrid (local + OpenAI)</option><option value="local">local only</option><option value="openai">OpenAI only</option></select>
      <button class="primary" id="sgo">Search</button></div><div id="sres"></div></div>
    <div class="card"><h3>My vocabulary (${vocab.terms.length})</h3>${vocab.terms.length ? `<table>${vocab.terms.map((t) => `<tr><td><b>${esc(t.term)}</b></td><td class="muted">${esc(t.note)}</td><td class="small muted">${t.first_seen}</td></tr>`).join("")}</table>` : "<p class='muted'>Terms from your lessons will collect here.</p>"}</div>`;
  $("#up").onsubmit = async (ev) => {
    ev.preventDefault(); const f = $("#file").files[0]; if (!f) return;
    const fd = new FormData(); fd.append("file", f); fd.append("category", $("#ucat").value); fd.append("level", $("#ulvl").value); fd.append("title", $("#utitle").value);
    $("#ubtn").disabled = true; $("#ubtn").textContent = "Uploading…";
    try { const r = await api("/library/documents", { method: "POST", body: fd }); banner(r.duplicate ? "That file is already in the library." : "Uploaded — indexing in the background.", "info"); }
    catch (e) { fail(e); }
    renderLibrary();
  };
  $("#scan").onclick = async () => { try { const r = await post(`/library/scan?category=${$("#ucat").value}`); banner(r.files_found.length ? `Indexing ${r.files_found.length} file(s) from the inbox…` : "The inbox folder is empty.", "info"); setTimeout(renderLibrary, 800); } catch (e) { fail(e); } };
  el.querySelectorAll("button[data-act]").forEach((b) => (b.onclick = async () => {
    try {
      if (b.dataset.act === "del") { if (!confirm("Delete this book and its index?")) return; await api(`/library/documents/${b.dataset.id}`, { method: "DELETE" }); }
      else await post(`/library/documents/${b.dataset.id}/reindex`);
      renderLibrary();
    } catch (e) { fail(e); }
  }));
  const search = async () => {
    const q = $("#sq").value.trim(); if (q.length < 2) return;
    try {
      const r = await api(`/library/search?q=${encodeURIComponent(q)}&mode=${$("#smode").value}`);
      $("#sres").innerHTML = (r.notes.length ? r.notes.map((n) => `<p class="small muted">ℹ ${esc(n)}</p>`).join("") : "") +
        (r.results.length ? r.results.map((x) => `<div class="ver"><div class="small muted">📖 ${esc(x.citation)} ${(x.backends || [x.backend]).map((b) => `<span class="tag">${esc(b)}</span>`).join("")}</div>${esc(x.snippet)}</div>`).join("") : "<p class='muted'>No matching passages.</p>");
    } catch (e) { fail(e); }
  };
  $("#sgo").onclick = search; $("#sq").onkeydown = (e) => e.key === "Enter" && search();
  if (busy) libTimer = setTimeout(() => !$("#page-library").hidden && renderLibrary(), 3000);
}


// ------------------------------------------------------------------ Settings
async function renderSettings() {
  const el = $("#page-settings");
  let d;
  try { d = await api("/settings"); } catch (e) { return fail(e); }
  el.innerHTML = `<div class="card"><h2>OpenAI API key</h2>
    <p>${d.key_set ? `Key saved: <b>${esc(d.key_hint)}</b> <span class="pass">✓</span>` : `<span class="fail">No key saved.</span> Speech, evaluation and AI features are off.`}</p>
    <p class="muted small">${esc(d.storage)} It is written only to <code>${esc(d.env_file)}</code> on this computer, is not part of the code, and is never uploaded to Git.
    Create a key at platform.openai.com → API keys. Usage is billed to your OpenAI account.</p>
    <form id="kf" class="row"><input type="password" id="kin" autocomplete="off" placeholder="sk-…" style="flex:1;min-width:220px">
      <button class="primary" id="ksave">${d.key_set ? "Replace key" : "Save key"}</button>
      ${d.key_set ? `<button type="button" class="secondary" id="kdel">Remove key</button>` : ""}</form><div id="kmsg" class="small" style="margin-top:8px"></div></div>`;
  $("#kf").onsubmit = async (ev) => {
    ev.preventDefault(); const v = $("#kin").value.trim(); if (!v) return;
    $("#ksave").disabled = true; $("#kmsg").textContent = "Checking the key with OpenAI…";
    try {
      const r = await api("/settings/key", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: v }) });
      $("#kin").value = ""; state.status = await api("/status");
      banner(r.verified ? "Key saved and verified. AI features are on." : "Key saved, but it could not be verified: " + r.warning, "info");
      renderSettings();
    } catch (e) { $("#kmsg").innerHTML = `<span class="fail">${esc(e.message)}</span>`; $("#ksave").disabled = false; }
  };
  $("#kdel")?.addEventListener("click", async () => {
    if (!confirm("Remove the saved key from this computer?")) return;
    try { await api("/settings/key", { method: "DELETE" }); state.status = await api("/status"); renderSettings(); } catch (e) { fail(e); }
  });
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

function showLogin() {
  const el = $("#login");
  el.hidden = false;
  el.innerHTML = `<form id="lf"><h2>English Daily</h2><p class="muted small">Enter your password to continue.</p>
    <input type="password" id="pw" autocomplete="current-password" placeholder="Password" style="width:100%;font:inherit;font-size:1.05rem;padding:12px;border-radius:10px;border:1px solid var(--line);background:var(--bg);color:var(--ink)">
    <p id="lerr" class="fail small"></p><button class="primary" style="width:100%">Sign in</button></form>`;
  $("#pw").focus();
  $("#lf").onsubmit = async (ev) => {
    ev.preventDefault();
    try { await post("/auth/login", { password: $("#pw").value }); el.hidden = true; init(); }
    catch (e) { $("#lerr").textContent = e.message || "Sign-in failed."; }
  };
}
async function init() {
  try {
    const me = await api("/auth/me");
    if (me.auth_required && !me.authenticated) return showLogin();
  } catch (e) { return fail(e); }
  try { state.status = await api("/status"); } catch (e) { return fail(e); }
  await loadSession();
  show("dashboard");
}
init();
