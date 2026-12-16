"use strict";

/* ---------- tiny helpers ---------- */
const $ = (id) => document.getElementById(id);
const api = async (path, body) => {
  const r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) {
    const detail = (await r.json().catch(() => ({}))).detail;
    throw new Error(typeof detail === "string" ? detail : r.statusText);
  }
  return r.json();
};

let SESSION_ID = null;

/* ---------- the 3D showroom (showroom.js) ---------- */
/* showroom.js loads as a module, after this file. Calls made before it is ready are
   replayed once it says so. */
const showroomQueue = [];
function showroom(method, ...args) {
  const sr = window.Showroom;
  if (sr && sr.views) sr[method](...args);
  else showroomQueue.push([method, args]);
}
window.addEventListener("showroom-ready", () => {
  for (const [method, args] of showroomQueue.splice(0)) window.Showroom[method](...args);
});

/* Which part of the car a sentence is about. First match wins, so order matters. */
const ZONES = [
  ["cooling", /overheat|coolant|radiator|temperature|thermostat|water pump|fan belt/i],
  ["driveline", /clutch|\bgears?\b|transmission|gearbox|\bdiff\b|differential|transfer case|4wd|driveshaft|\baxles?\b|\bcv\b/i],
  ["chassis", /brak|\babs\b|pedal|shudder|rotor|\bpads?\b|steering|suspension|clunk|tyre|tire|wheel bearing|shock/i],
  ["electrical", /battery|alternator|headlight|\blights?\b|fuse|starter|gauge|window|wiper|horn|dash|wiring|relay/i],
  ["engine", /engine|misfire|idle|crank|stall|smoke|\boil\b|injector|turbo|timing|fuel|glow plug|exhaust/i],
];
const ZONE_LABELS = { engine: "Engine", cooling: "Cooling", chassis: "Brakes and steering", driveline: "Driveline", electrical: "Electrics" };
function zoneOf(text) {
  const hit = ZONES.find(([, pattern]) => pattern.test(text || ""));
  return hit ? hit[0] : null;
}
let ZONE = null;
function setZone(zone, seconds) {
  if (!zone || zone === ZONE) return;
  ZONE = zone;
  $("zoneTag").textContent = ZONE_LABELS[zone] || "";
  showroom("focus", zone, seconds);
}

/* ---------- confidence meter: a thin numeral over a hairline bar ---------- */
function buildGauge(host) {
  host.innerHTML =
    '<div class="meter"><div class="meter-num"><span></span><small>%</small></div>' +
    '<div class="meter-label"></div><span class="meter-bar"><i></i></span></div>';
  const root = host.firstChild;
  return {
    root, num: root.querySelector(".meter-num span"), unit: root.querySelector("small"),
    lab: root.querySelector(".meter-label"), bar: root.querySelector(".meter-bar i"),
  };
}

function setGauge(g, value, label) {
  const v = Math.max(0, Math.min(100, value));
  g.root.classList.remove("scanning");
  g.num.textContent = Math.round(v);
  g.unit.hidden = false;
  g.lab.textContent = label || "";
  g.bar.style.width = v + "%";
}
function setScanning(g) {
  g.root.classList.add("scanning");
  g.num.textContent = "—";
  g.unit.hidden = true;
  g.lab.textContent = "Reading the manual";
  g.bar.style.width = "";
}
let gaugeMain, gaugeFix;

/* ---------- screen switching ---------- */
function show(id) {
  document.querySelectorAll(".screen").forEach((s) => s.classList.remove("active"));
  $(id).classList.add("active");
  document.body.dataset.screen = id.replace("screen-", "");
  showroom("setIdle", id === "screen-start");   // the car only turns on the start screen
  window.scrollTo(0, 0);
}

/* ---------- chat ---------- */
function bubble(kind, html, who) {
  const b = document.createElement("div");
  b.className = "bubble " + kind;
  b.innerHTML = (who ? `<span class="who">${who}</span>` : "") + html;
  $("chatLog").appendChild(b);
  $("chatLog").scrollTop = $("chatLog").scrollHeight;
  return b;
}
function thinking() { return bubble("bot thinking", "Reading the manual", "GEARHEAD"); }

/* ---------- cluster readouts ---------- */
function setMinis(questions, sources) {
  if (questions !== null) $("miniQuestions").textContent = questions;
  if (sources !== null) $("miniSources").textContent = sources;
}

/* ---------- diagnosis formatting ---------- */
function esc(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
function inline(s) {
  return esc(s)
    .replace(/\[([^\]]*?p[\.\s]*\d+[^\]]*)\]/gi, '<span class="cite">$1</span>')
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
}
function formatFix(text) {
  const lines = text.split("\n");
  let html = "", list = null;
  const closeList = () => { if (list) { html += `</${list}>`; list = null; } };
  for (let raw of lines) {
    const line = raw.trim();
    if (!line) { closeList(); continue; }
    let m;
    if ((m = line.match(/^#{1,3}\s+(.*)/)) || /^\*\*[^*].*\*\*$/.test(line)) {
      closeList();
      html += `<h3>${inline(m ? m[1] : line.replace(/\*\*/g, ""))}</h3>`;
    } else if ((m = line.match(/^\d+[\.\)]\s+(.*)/))) {
      if (list !== "ol") { closeList(); html += "<ol>"; list = "ol"; }
      html += `<li>${inline(m[1])}</li>`;
    } else if ((m = line.match(/^[-*]\s+(.*)/))) {
      if (list !== "ul") { closeList(); html += "<ul>"; list = "ul"; }
      html += `<li>${inline(m[1])}</li>`;
    } else { closeList(); html += `<p>${inline(line)}</p>`; }
  }
  closeList();
  return html;
}

/* ---------- 3D part model ---------- */
/* When the diagnosis is about a part we can show in 3D (see viewer/parts.js), add a link
   to open it. Three.js and the part load only when the link is clicked. */
async function offerModel(text) {
  try {
    const { matchPart } = await import("/static/viewer/parts.js");
    const part = matchPart(text);
    if (!part || $("modelLink")) return;
    const btn = document.createElement("button");
    btn.type = "button"; btn.id = "modelLink"; btn.className = "pv-open";
    btn.textContent = "Open the interactive 3D model";
    btn.addEventListener("click", async () => {
      const m = await import("/static/viewer/open.js");
      m.openViewerModal(part.id);
    });
    $("fixBody").appendChild(btn);
  } catch (e) { /* the diagnosis works without the 3D model */ }
}

/* ---------- the fix screen ---------- */
async function showFix(step) {
  show("screen-fix");
  showroom("focus", "report", 2.2);
  const wo = String(Math.floor(1000 + Math.random() * 9000));
  const d = new Date();
  const local = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  $("woMeta").textContent = `Report ${wo}  ·  ${local}`;
  let body = step.text.replace(/⚠️[^\n]*/g, "").trim(); // safety line shown separately
  $("fixBody").innerHTML = formatFix(body);
  offerModel(body);
  $("sources").innerHTML = step.sources
    .map((s) => `<span class="chip">${esc(s.section)} · p.${esc(s.page)}</span>`).join("");
  setGauge(gaugeFix, step.confidence, "");
  $("diagram").innerHTML = '<div class="loading">rendering manual page…</div>';
  $("diagramCaption").textContent = "";
  try {
    const ill = await api("/api/illustrate", { session_id: SESSION_ID });
    $("diagram").innerHTML = ill.images.map((u) => `<img src="${esc(u)}" alt="manual diagram" />`).join("");
    $("diagramCaption").innerHTML = inline(ill.captions);
  } catch (e) {
    $("diagram").innerHTML = '<div class="loading">diagram unavailable</div>';
  }
}

/* ---------- handle a step from the engine ---------- */
function handleStep(step) {
  if (step.questions_asked !== undefined) setMinis(step.questions_asked, null);
  if (step.sections !== undefined) setMinis(null, step.sections);
  if (step.type === "question") {
    bubble("bot", inline(step.text), "GEARHEAD");
    setZone(zoneOf(step.text));   // the camera follows the part being asked about
    $("answerInput").disabled = false;
    $("answerInput").focus();
  } else {
    $("ledScan").classList.remove("blink");
    $("fixTitle").textContent = step.sources && step.sources.length ? "Diagnosis" : "Not in the manual";
    showFix(step);
  }
}

/* ---------- diagnosis from a recording (sound only) ---------- */
/* The server finds the clicks and gives a rule-based guess (src/sound). It is a heuristic,
   and the answer card says so. The audio file stays in this page: the 3D viewer plays it. */
const DEFAULT_ASK = "What's wrong with this car? Use only what you hear.";
let ATTACH = null;   // { name, blob, url, recording }

const mmss = (s) => `${Math.floor(Math.round(s) / 60)}:${String(Math.round(s) % 60).padStart(2, "0")}`;

function drawBars(canvas, peaks, head, color, playColor) {
  const dpr = window.devicePixelRatio || 1, w = canvas.clientWidth || canvas.width, h = canvas.clientHeight || canvas.height;
  if (canvas.width !== Math.round(w * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
  const c = canvas.getContext("2d");
  c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, w, h);
  const n = Math.min(peaks.length, Math.max(8, Math.floor(w / 4))), step = peaks.length / n;
  for (let i = 0; i < n; i++) {
    let m = 0;
    for (let j = Math.floor(i * step); j < Math.floor((i + 1) * step); j++) m = Math.max(m, peaks[j]);
    const bh = Math.max(2, m * h), x = (i / n) * w;
    c.fillStyle = head !== null && i / n <= head ? playColor : color;
    c.fillRect(x, (h - bh) / 2, Math.max(1.5, w / n - 2), bh);
  }
  if (head !== null) { c.fillStyle = playColor; c.fillRect(Math.min(w - 2, head * w), 0, 2, h); }
}

/* Any format the browser can decode becomes a 16 kHz mono WAV, which is all the server reads. */
async function toWav(file) {
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) throw new Error("This browser cannot convert the file. Attach a WAV recording.");
  const ctx = new AC();
  let decoded;
  try { decoded = await ctx.decodeAudioData(await file.arrayBuffer()); }
  catch (e) { throw new Error("That audio file could not be read. Try a WAV or MP3 recording."); }
  finally { ctx.close(); }
  if (decoded.duration > 120) throw new Error("The recording is longer than 120 seconds.");
  const off = new OfflineAudioContext(1, Math.max(1, Math.ceil(decoded.duration * 16000)), 16000);
  const src = off.createBufferSource(); src.buffer = decoded; src.connect(off.destination); src.start();
  const pcm = (await off.startRendering()).getChannelData(0);
  const buf = new ArrayBuffer(44 + pcm.length * 2), v = new DataView(buf);
  const str = (o, t) => { for (let i = 0; i < t.length; i++) v.setUint8(o + i, t.charCodeAt(i)); };
  str(0, "RIFF"); v.setUint32(4, 36 + pcm.length * 2, true); str(8, "WAVE"); str(12, "fmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, 16000, true); v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  str(36, "data"); v.setUint32(40, pcm.length * 2, true);
  for (let i = 0; i < pcm.length; i++) v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, pcm[i])) * 32767, true);
  return new Blob([buf], { type: "audio/wav" });
}

async function postAudio(path, blob, name) {
  const r = await fetch(`${path}?filename=${encodeURIComponent(name)}`, { method: "POST", headers: { "Content-Type": "audio/wav" }, body: blob });
  if (!r.ok) {
    const detail = (await r.json().catch(() => ({}))).detail;
    throw new Error(typeof detail === "string" ? detail : r.statusText);
  }
  return r.json();
}

/* Audio elements of the chat cards on screen. Their blob URLs are revoked when the card goes. */
let CARDS = [];
function releaseCards(keepUrl) {
  for (const c of CARDS) {
    c.audio.pause();
    c.audio.removeAttribute("src");
    c.audio.load();
    if (c.url !== keepUrl) URL.revokeObjectURL(c.url);
  }
  CARDS = [];
}

function clearAttachment() {
  if (ATTACH && !ATTACH.inChat) URL.revokeObjectURL(ATTACH.url);   // a chat card still uses it otherwise
  ATTACH = null;
  $("audioChip").hidden = true;
  $("audioInput").value = "";
  $("problemInput").placeholder = "Describe the problem, or attach a recording";
}

async function attachAudio(file) {
  if (!file) return;
  $("startError").textContent = "";
  $("attachBtn").classList.add("busy");
  try {
    const isWav = /wav/i.test(file.type) || /\.wav$/i.test(file.name);
    if (isWav && file.size > 8 * 1024 * 1024) throw new Error("That file is too large (limit 8 MB).");
    const blob = isWav ? file : await toWav(file);
    const recording = await postAudio("/api/audio/analyze", blob, file.name);
    clearAttachment();
    const url = URL.createObjectURL(blob);
    ATTACH = { name: file.name, blob, url, recording };
    $("chipName").textContent = file.name;
    $("chipDur").textContent = mmss(recording.duration);
    $("audioChip").hidden = false;
    $("problemInput").placeholder = DEFAULT_ASK;
    drawBars($("chipWave"), recording.peaks, null, "rgba(255,255,255,.7)", "#ff6a10");
  } catch (e) {
    $("startError").textContent = e.message;
  } finally {
    $("attachBtn").classList.remove("busy");
  }
}

/* the attachment card in the chat: play button, name and length, waveform with a playhead */
function attachmentCard(att) {
  const el = document.createElement("div");
  el.className = "att-card";
  el.innerHTML = '<button type="button" class="att-play" aria-label="Play the recording"></button>' +
    '<div class="att-body"><span class="att-name"></span><canvas class="att-wave" aria-hidden="true"></canvas></div>';
  el.querySelector(".att-name").textContent = `${att.name} · ${mmss(att.recording.duration)}`;
  const audio = new Audio(att.url);
  att.inChat = true;
  CARDS.push({ audio, url: att.url });
  const btn = el.querySelector(".att-play"), cv = el.querySelector(".att-wave");
  const rest = () => drawBars(cv, att.recording.peaks, null, "rgba(255,255,255,.75)", "#ff6a10");
  const paint = () => drawBars(cv, att.recording.peaks, audio.duration ? audio.currentTime / audio.duration : 0, "rgba(255,255,255,.75)", "#ff6a10");
  const loop = () => { paint(); if (!audio.paused) requestAnimationFrame(loop); };
  btn.addEventListener("click", () => { if (audio.paused) audio.play().catch(() => {}); else audio.pause(); });
  audio.addEventListener("play", () => { btn.classList.add("on"); loop(); });
  audio.addEventListener("pause", paint);
  audio.addEventListener("ended", () => { audio.currentTime = 0; btn.classList.remove("on"); rest(); });
  requestAnimationFrame(rest);
  return el;
}

function listeningBubble() {
  return bubble("bot listening", '<span class="listen-dots" aria-hidden="true"><i></i><i></i><i></i></span><span class="listen-text">Listening…</span>', "GEARHEAD");
}

function soundAnswer(d) {
  const why = (d.reasons || []).map((r) => `<li>${esc(r)}</li>`).join("");
  const alts = (d.alternatives || []).length
    ? `<p class="sa-alt">Also fits: ${d.alternatives.map((a) => esc(a.verdict)).join(", ")}</p>` : "";
  const el = document.createElement("div");
  el.className = "sound-answer" + (d.sure ? "" : " unsure");
  el.innerHTML =
    `<p class="sa-label">${esc(d.headline)}</p>` +
    `<p class="sa-verdict">${esc(d.verdict)}</p>` +
    (d.sure ? `<p class="sa-conf">Confidence: ${d.confidence}%, ${esc(d.basis)}</p>`
            : `<p class="sa-conf">No part named, ${esc(d.basis)}</p>`) +
    (d.explanation ? `<p class="sa-explain">${esc(d.explanation)}</p>` : "") +
    `<ul class="sa-why">${why}</ul>${alts}` +
    `<p class="sa-note"><strong>Heuristic.</strong> ${esc(d.caveat)} The score is a rule of thumb out of 80, not a probability.</p>`;
  return el;
}

async function startSoundDiagnosis() {
  const att = ATTACH, btn = $("diagnoseBtn");
  const typed = $("problemInput").value.trim();
  const message = !typed || $("problemInput").dataset.example ? DEFAULT_ASK : typed;
  btn.classList.add("busy");
  $("startError").textContent = "";
  show("screen-interview");
  releaseCards(att.url);
  $("chatLog").innerHTML = "";
  $("answerInput").disabled = true;
  setMinis("—", "—");
  $("ledScan").classList.add("blink");
  SESSION_ID = null; ZONE = null;
  setScanning(gaugeMain);
  const u = bubble("user", esc(message));
  u.appendChild(attachmentCard(att));
  const t = listeningBubble();
  const back = (label, fn) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "text-btn"; b.textContent = label;
    b.addEventListener("click", fn);
    return b;
  };
  try {
    const [res] = await Promise.all([postAudio("/api/audio/diagnose", att.blob, att.name), new Promise((r) => setTimeout(r, 1400))]);
    t.remove();
    const d = res.diagnosis;
    $("ledScan").classList.remove("blink");
    setGauge(gaugeMain, d.sure ? d.confidence : 0, d.sure ? "from sound only" : "not sure");
    const b = bubble("bot answer", "", "GEARHEAD");
    b.appendChild(soundAnswer(d));
    const part = d.part_id && (await import("/static/viewer/parts.js")).partById(d.part_id);
    if (part) {
      setZone("driveline", 2.2);
      const open = document.createElement("button");
      open.type = "button"; open.className = "pv-open"; open.textContent = "Open the interactive 3D model";
      open.addEventListener("click", async () => {
        const m = await import("/static/viewer/open.js");
        m.openViewerModal(part.id, { recording: { ...res.recording, audioUrl: att.url } });
      });
      b.appendChild(open);
    }
    b.appendChild(back("New diagnosis", reset));
    $("chatLog").scrollTop = $("chatLog").scrollHeight;
  } catch (e) {
    t.remove();
    $("ledScan").classList.remove("blink");
    setGauge(gaugeMain, 0, "");
    const b = bubble("bot", "I could not use that recording: " + esc(e.message), "GEARHEAD");
    b.appendChild(back("Back", () => { show("screen-start"); showroom("focus", "hero"); }));
  } finally {
    btn.classList.remove("busy");
  }
}

/* ---------- events ---------- */
async function startDiagnosis() {
  if (ATTACH) return startSoundDiagnosis();
  const problem = $("problemInput").value.trim();
  const code = $("codeInput").value.trim().toUpperCase();
  if (!problem && !code) { $("problemInput").focus(); return; }
  const full = code ? `OBD fault code ${code}. ${problem}` : problem;

  const btn = $("diagnoseBtn");
  btn.classList.add("busy");
  $("startError").textContent = "";
  const startZone = zoneOf(full) || document.querySelector(".zone.active")?.dataset.zone || "engine";
  try {
    // Kick the request off, run the cluster self-test sweep while it's in flight.
    const pending = api("/api/start", { problem: full, car: $("carSelect").value });
    show("screen-interview");
    $("answerInput").disabled = true; // no session yet — enabled when the first question lands
    releaseCards();
    $("chatLog").innerHTML = "";
    setMinis(0, "—");
    $("ledScan").classList.add("blink");
    bubble("user", esc(full));
    ZONE = null;
    setZone(startZone, 2.2);
    const t = thinking();
    setScanning(gaugeMain);
    const step = await pending;
    t.remove();
    SESSION_ID = step.session_id;
    handleStep(step);
  } catch (e) {
    show("screen-start");
    showroom("focus", "hero");
    $("startError").textContent = "Couldn't start: " + e.message;
  } finally {
    btn.classList.remove("busy");
  }
}

async function sendAnswer() {
  const txt = $("answerInput").value.trim();
  if (!txt || !SESSION_ID || $("answerInput").disabled) return;
  bubble("user", esc(txt));
  $("answerInput").value = "";
  $("answerInput").disabled = true;
  const t = thinking();
  try {
    const step = await api("/api/answer", { session_id: SESSION_ID, answer: txt });
    t.remove();
    handleStep(step);
  } catch (e) {
    t.remove();
    bubble("bot", "Something went wrong: " + esc(e.message), "GEARHEAD");
    $("answerInput").disabled = false;
  }
}

function reset() {
  SESSION_ID = null;
  clearAttachment();
  releaseCards();
  $("problemInput").value = "";
  $("codeInput").value = "";
  setGauge(gaugeMain, 0, "");
  ZONE = null;
  $("zoneTag").textContent = "";
  document.querySelectorAll(".zone.active").forEach((z) => z.classList.remove("active"));
  show("screen-start");
  showroom("focus", "hero", 2);
}

/* ---------- the car on the stage ---------- */
let CAR_INFO = {};
function selectCar(id) {
  const info = CAR_INFO[id] || {};
  const name = $("carSelect").selectedOptions[0]?.textContent || id;
  $("carMake").textContent = info.make || name.split(" ")[0];
  $("carModel").textContent = info.model_name || name.split(" ")[1] || "car";
  $("carCode").textContent = info.code || "";
  showroom("loadCar", id);
  // paint swatches for this car
  const paints = info.paints || [];
  $("paintRow").innerHTML = paints.map((p) => {
    const chosen = p.colour === info.paint;
    return `<button class="paint${chosen ? " active" : ""}" data-colour="${esc(p.colour)}" style="background:${esc(p.colour)}" title="${esc(p.name)}" aria-label="${esc(p.name)} paint" aria-pressed="${chosen}"></button>`;
  }).join("");
}

/* ---------- picture quality ---------- */
/* Full quality is the default. Light mode is the person's choice and is remembered.
   The 3D scene reads the choice when it starts, so changing it reloads the page. */
function quality() {
  try { return localStorage.getItem("gearhead-quality") === "lite" ? "lite" : "full"; } catch (e) { return "full"; }
}
function setQuality(value) {
  try { localStorage.setItem("gearhead-quality", value); } catch (e) { return; }
  location.reload();
}
function initQuality() {
  const lite = quality() === "lite";
  $("qualityBtn").textContent = lite ? "Light mode" : "Full quality";
  $("qualityBtn").setAttribute("aria-label", lite
    ? "Picture quality: light mode. Switch to full quality (reloads the page)"
    : "Picture quality: full. Switch to light mode, which is faster but less sharp (reloads the page)");
  $("qualityBtn").addEventListener("click", () => setQuality(quality() === "lite" ? "full" : "lite"));
  window.addEventListener("showroom-slow", () => {
    const software = document.body.dataset.slow === "software";
    $("slowNote").innerHTML = (software
      ? "This browser is drawing 3D without the graphics card, so it is slow. Turn on graphics acceleration in the browser settings, or"
      : "The 3D view is running slowly on this machine. You can")
      + '<button type="button" id="slowLite">switch to light mode</button>';
    $("slowLite").addEventListener("click", () => setQuality("lite"));
  });
}

/* ---------- init ---------- */
(async function init() {
  initQuality();
  gaugeMain = buildGauge($("gauge"));
  gaugeFix = buildGauge($("gaugeFix"));
  setGauge(gaugeMain, 0, "");
  setGauge(gaugeFix, 0, "");

  try {
    const cars = await (await fetch("/api/cars")).json();
    $("carSelect").innerHTML = cars.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("");
  } catch (e) { /* ignore */ }
  try { CAR_INFO = await (await fetch("/static/cars/cars.json", { cache: "no-store" })).json(); } catch (e) { /* stand-in car */ }
  selectCar($("carSelect").value || "nissan-patrol-y61");
  $("carSelect").addEventListener("change", (e) => selectCar(e.target.value));

  // engine badge: which brain is under the hood (local Ollama vs Claude API)
  try {
    const st = await (await fetch("/api/status")).json();
    $("engineText").innerHTML = st.local
      ? `<span class="hot">${esc(st.model)}</span> · runs on this machine`
      : `<span class="hot">${esc(st.model)}</span>`;
  } catch (e) { $("engineText").textContent = "Ready"; }

  // zone buttons: the camera flies to that part of the car, and an example symptom is filled in
  $("zoneRow").addEventListener("click", (e) => {
    const z = e.target.closest(".zone");
    if (!z) return;
    const wasActive = z.classList.contains("active");
    document.querySelectorAll(".zone").forEach((o) => { o.classList.remove("active"); o.setAttribute("aria-pressed", "false"); });
    if (wasActive) { showroom("focus", "hero"); return; }
    z.classList.add("active");
    z.setAttribute("aria-pressed", "true");
    showroom("focus", z.dataset.zone);
    if (!$("problemInput").value.trim() || $("problemInput").dataset.example) {
      $("problemInput").value = z.dataset.fill;
      $("problemInput").dataset.example = "1";
    }
  });
  $("problemInput").addEventListener("input", () => { delete $("problemInput").dataset.example; });

  $("paintRow").addEventListener("click", (e) => {
    const swatch = e.target.closest(".paint");
    if (!swatch) return;
    document.querySelectorAll(".paint").forEach((o) => { o.classList.remove("active"); o.setAttribute("aria-pressed", "false"); });
    swatch.classList.add("active");
    swatch.setAttribute("aria-pressed", "true");
    showroom("setPaint", swatch.dataset.colour);
  });

  // click a manual page to open it full-screen; click anywhere / Esc to close
  $("diagram").addEventListener("click", (e) => {
    if (e.target.tagName === "IMG") {
      $("lbImg").src = e.target.src;
      $("lightbox").classList.add("open");
    }
  });
  $("lightbox").addEventListener("click", () => $("lightbox").classList.remove("open"));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("lightbox").classList.remove("open"); });

  $("attachBtn").addEventListener("click", () => $("audioInput").click());
  $("audioInput").addEventListener("change", (e) => attachAudio(e.target.files[0]));
  $("chipRemove").addEventListener("click", clearAttachment);
  $("diagnoseBtn").addEventListener("click", startDiagnosis);
  $("answerBtn").addEventListener("click", sendAnswer);
  $("answerInput").addEventListener("keydown", (e) => { if (e.key === "Enter") sendAnswer(); });
  // Enter starts; Shift+Enter makes a new line. The box grows with the text.
  $("problemInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); startDiagnosis(); }
  });
  const grow = () => { const box = $("problemInput"); box.style.height = "auto"; box.style.height = box.scrollHeight + "px"; };
  $("problemInput").addEventListener("input", grow);
  $("zoneRow").addEventListener("click", () => setTimeout(grow, 0));
  $("resetBtn").addEventListener("click", reset);

  // /?part=cv-joint opens the 3D viewer straight away (handy for demos)
  const partParam = new URLSearchParams(location.search).get("part");
  if (partParam) import("/static/viewer/open.js").then((m) => m.openViewerModal(partParam)).catch(() => {});
})();
