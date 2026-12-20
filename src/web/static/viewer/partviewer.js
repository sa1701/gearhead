/* GEARHEAD interactive 3D part viewer.
 *
 * createPartViewer(container, part, { recording, view })
 *   part       what buildXxx() in a part module returns (see part-cv-joint.js)
 *   recording  { duration, peaks, clicks, label } (see recording.js); the demo one by default
 *
 * Everything that moves is a number in `state` (explode, steer, boot, cutaway, ...). A view
 * eases those numbers to new values; the part turns them into geometry each frame. Each
 * number has one tween, so starting a new one from the current value interrupts the old one
 * with no jump. With prefers-reduced-motion every transition is instant.
 */
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { makeDemoRecording, makePlayer } from "./recording.js";

const MOTION_QUERY = window.matchMedia("(prefers-reduced-motion: reduce)");
const reduced = () => MOTION_QUERY.matches;

const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const easeOut = (t) => 1 - Math.pow(1 - t, 3);
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const wrapPi = (d) => ((((d + Math.PI) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI)) - Math.PI;

/* ---------- tweens: one per key, a new one replaces the old from where it is now ---------- */
class Tweens {
  constructor() { this.list = new Map(); }
  run(key, dur, step, { ease = easeInOut, delay = 0 } = {}) {
    if (dur <= 0 && delay <= 0) { this.list.delete(key); step(1); return; }
    this.list.set(key, { t: -delay, dur: Math.max(dur, 0.0001), step, ease });
  }
  cancel(key) { this.list.delete(key); }
  has(key) { return this.list.has(key); }
  get active() { return this.list.size > 0; }
  update(dt) {
    for (const [key, tw] of [...this.list]) {
      tw.t += dt;
      if (tw.t < 0) continue;
      const p = Math.min(1, tw.t / tw.dur);
      tw.step(tw.ease(p));
      if (p >= 1 && this.list.get(key) === tw) this.list.delete(key);
    }
  }
}

const ICON = {
  restart: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12a8 8 0 1 0 2.6-5.9M4 4v5h5"/></svg>',
  play: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l11-6.5z" fill="currentColor" stroke="none"/></svg>',
  pause: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 5h3.6v14H7zM13.4 5H17v14h-3.6z" fill="currentColor" stroke="none"/></svg>',
  arc: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 19.5h17M3.5 19.5A17 17 0 0 1 14 4.2"/><path d="M3.5 19.5 14 4.2" stroke-dasharray="1.5 2.6"/></svg>',
  minus: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 12h12"/></svg>',
  plus: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 12h12M12 6v12"/></svg>',
};

let viewerSeq = 0;

const glRatio = () => Math.min(window.devicePixelRatio || 1, 1.75);

export function createPartViewer(container, part, options = {}) {
  const uid = `pv${++viewerSeq}`;
  const ac = new AbortController();
  const sig = { signal: ac.signal };
  const recording = options.recording || makeDemoRecording();
  const root = document.createElement("div");
  root.className = "pv";
  root.tabIndex = 0;
  root.setAttribute("role", "group");
  root.setAttribute("aria-label", `Interactive 3D model: ${part.title}`);
  root.innerHTML = `
    <div class="pv-card">
      <div class="pv-stage" role="tabpanel" id="${uid}-panel">
        <canvas class="pv-canvas" aria-label="3D model of the ${part.title}"></canvas>
        <svg class="pv-leader" aria-hidden="true"><line x1="0" y1="0" x2="0" y2="0"/></svg>
        <div class="pv-ring" aria-hidden="true"><i></i></div>
        <div class="pv-pill">${part.callout || "replace this"}</div>
        <div class="pv-tabs" role="tablist" aria-label="View"></div>
        <div class="pv-tools">
          <button type="button" class="pv-btn pv-boot" aria-pressed="true">Show boot</button>
          <button type="button" class="pv-btn pv-reset">Reset view</button>
          <span class="pv-steer" aria-live="off">${ICON.arc}<span>Steering <b>0</b>&deg;</span></span>
        </div>
        <div class="pv-zoom">
          <button type="button" class="pv-icon pv-zoom-out" aria-label="Zoom out">${ICON.minus}</button>
          <button type="button" class="pv-icon pv-zoom-in" aria-label="Zoom in">${ICON.plus}</button>
        </div>
        <p class="pv-hint">Drag or use arrow keys to rotate. Use + and &minus; to zoom.</p>
        <p class="pv-fallback" hidden>This browser could not start 3D graphics, so the model cannot be shown.</p>
      </div>
      <div class="pv-captions" aria-live="polite">
        <p class="pv-cap"></p>
        <p class="pv-cap2">Each orange pulse marks a detected click.</p>
      </div>
      <div class="pv-timeline">
        <div class="pv-controls">
          <button type="button" class="pv-btn pv-icon-btn pv-restart" aria-label="Restart from the beginning">${ICON.restart}</button>
          <button type="button" class="pv-btn pv-play"><span class="pv-play-ico"></span><span class="pv-play-txt">Play</span></button>
          <button type="button" class="pv-btn pv-sound" aria-pressed="false">Sound off</button>
        </div>
        <canvas class="pv-wave" tabindex="0" role="slider" aria-label="Recording position. Click, or use arrow keys, to jump to a time." aria-orientation="horizontal" aria-valuemin="0" aria-valuenow="0"></canvas>
        <div class="pv-readout" aria-live="off"></div>
      </div>
    </div>
    <p class="pv-foot"></p>`;
  container.appendChild(root);
  const $ = (sel) => root.querySelector(sel);

  const stage = $(".pv-stage"), glCanvas = $(".pv-canvas"), waveCanvas = $(".pv-wave");

  /* ---------- renderer, scene, lights ---------- */
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas: glCanvas, antialias: true, alpha: true, powerPreference: "default" });
  } catch (e) {
    console.error("GEARHEAD viewer: WebGL could not start:", e && e.message);
    $(".pv-fallback").hidden = false;
    root.classList.add("pv-nogl");
  }
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(30, 1.6, 0.1, 120);
  let controls = null, pmrem = null, roomEnv = null, envTarget = null;
  if (renderer) {
    renderer.setClearColor(0x000000, 0);
    renderer.setPixelRatio(glRatio());
    renderer.toneMapping = THREE.NeutralToneMapping;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.localClippingEnabled = true;

    pmrem = new THREE.PMREMGenerator(renderer);
    roomEnv = new RoomEnvironment();
    envTarget = pmrem.fromScene(roomEnv, 0.04);
    scene.environment = envTarget.texture;
    scene.environmentIntensity = 0.95;
    pmrem.dispose();

    scene.add(new THREE.HemisphereLight(0xffffff, 0xdde3ea, 0.55));
    const key = new THREE.DirectionalLight(0xfff6ec, 2.1);
    key.position.set(3.5, 8, 6.5);
    key.target.position.set(-1.5, 0, 0);
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    Object.assign(key.shadow.camera, { left: -11, right: 11, top: 7, bottom: -7, near: 1, far: 28 });
    key.shadow.bias = -0.0004; key.shadow.normalBias = 0.025;
    scene.add(key, key.target);
    const fill = new THREE.DirectionalLight(0xdce8ff, 0.7);
    fill.position.set(-6, 3, -4);
    scene.add(fill);

    scene.add(part.group);

    controls = new OrbitControls(camera, glCanvas);
    controls.enableDamping = true; controls.dampingFactor = 0.09;
    controls.enablePan = false;
    controls.minDistance = 1.6; controls.maxDistance = 30;
    controls.minPolarAngle = 0.2; controls.maxPolarAngle = 1.95;
    controls.rotateSpeed = 0.8;
  }

  /* ---------- state ---------- */
  const state = { ...part.channels };
  const tweens = new Tweens();
  let view = null, viewName = null;
  let spin = 0, spinSpeed = 0, time = 0;
  let dragging = false, userUntil = 0;
  let autoClock = 0, autoDone = new Set();
  let dirty = true, destroyed = false, raf = 0, lastFrame = 0, lastRender = 0;
  let bootWanted = 1;
  const keys = new Set();

  /* playback */
  let synth = makePlayer(recording);
  let rec = recording, head = 0, playing = false, soundOn = false, tickFlash = -1, tickFlashAt = 0;
  let waveDirty = true;

  /* ---------- camera ---------- */
  const sph = new THREE.Spherical(), tmpOff = new THREE.Vector3();
  const aspectFit = () => Math.max(1, 1.55 / Math.max(camera.aspect, 0.2));
  let lastFit = aspectFit(), flightTo = null;
  function currentPose() {
    tmpOff.copy(camera.position).sub(controls.target);
    sph.setFromVector3(tmpOff);
    return { target: controls.target.toArray(), theta: sph.theta, phi: sph.phi, radius: sph.radius };
  }
  function setPose(p) {
    sph.set(p.radius, p.phi, p.theta);
    tmpOff.setFromSpherical(sph);
    controls.target.set(...p.target);
    camera.position.copy(controls.target).add(tmpOff);
    camera.lookAt(controls.target);
    dirty = true;
  }
  function flyTo(to, dur = 1.5, ease = easeInOut) {
    if (!controls) return;
    const from = currentPose();
    flightTo = to;
    const dTheta = wrapPi(to.theta - from.theta);
    tweens.run("cam", reduced() ? 0 : dur, (p) => {
      setPose({
        target: from.target.map((v, i) => v + (to.target[i] - v) * p),
        theta: from.theta + dTheta * p,
        phi: from.phi + (to.phi - from.phi) * p,
        radius: Math.exp(Math.log(from.radius) + (Math.log(to.radius) - Math.log(from.radius)) * p),
      });
    }, { ease });
  }
  const viewPose = (v) => ({ ...v.camera, radius: v.camera.radius * aspectFit() });
  function zoomBy(factor) {
    if (!controls) return;
    // mid-flight, zoom the place the camera is heading to, not where it happens to be now
    const pose = tweens.has("cam") && flightTo ? flightTo : currentPose();
    flyTo({ ...pose, radius: clamp(pose.radius * factor, controls.minDistance, controls.maxDistance) }, 0.45, easeOut);
  }

  /* ---------- views ---------- */
  const DUR = { explode: 1.9, steer: 1.7, boot: 0.7, cutaway: 1.6, ghost: 1.1, glow: 1.0 };
  function animate(name, to, dur = DUR[name] || 1, delay = 0) {
    const from = state[name];
    if (from === to) { tweens.cancel(name); return; }
    tweens.run(name, reduced() ? 0 : dur, (p) => { state[name] = from + (to - from) * p; dirty = true; }, { delay: reduced() ? 0 : delay });
  }

  function setView(name, opts = {}) {
    const next = part.views[name];
    if (!next) return;
    const changed = name !== viewName;
    viewName = name; view = next;
    root.querySelectorAll(".pv-tab").forEach((b) => {
      const on = b.dataset.view === name;
      b.setAttribute("aria-selected", on ? "true" : "false");
      b.tabIndex = on ? 0 : -1;
    });
    stage.setAttribute("aria-labelledby", `${uid}-tab-${name}`);
    // channels
    const target = { ...next.state };
    for (const [k, v] of Object.entries(target)) {
      // the cutaway waits for the camera to arrive; closing it happens straight away
      animate(k, v, DUR[k], k === "cutaway" && v > 0 ? 0.7 : 0);
    }
    bootWanted = target.boot ?? state.boot;
    syncBootButton();
    if (!opts.keepCamera) { flyTo(viewPose(next), name === "joint" ? 2.0 : 1.6); }
    // auto: restart the loop; anything else: stop it
    autoClock = 0; autoDone = new Set();
    if (changed || opts.reset) setCaption(next.caption);
    dirty = true; waveDirty = true;
  }

  function runCues(dt) {
    if (!view || !view.cues || reduced()) return;
    const prev = autoClock;
    autoClock += dt;
    view.cues.forEach((cue, i) => {
      const [at, to, dur] = cue;
      if (!autoDone.has(i) && autoClock >= at) {
        autoDone.add(i);
        for (const [k, v] of Object.entries(to)) animate(k, v, dur);
      }
    });
    if (autoClock >= view.loop) { autoClock -= view.loop; autoDone = new Set(); }
    void prev;
  }

  /* ---------- captions ---------- */
  const capEl = $(".pv-cap");
  let capTimer = 0;
  function setCaption(text) {
    clearTimeout(capTimer);
    if (reduced() || !capEl.textContent) { capEl.textContent = text; capEl.classList.remove("out"); return; }
    capEl.classList.add("out");
    capTimer = setTimeout(() => { capEl.textContent = text; capEl.classList.remove("out"); }, 140);
  }

  /* ---------- tabs and buttons ---------- */
  const tabsEl = $(".pv-tabs");
  part.order.forEach((id) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "pv-tab"; b.dataset.view = id; b.setAttribute("role", "tab");
    b.id = `${uid}-tab-${id}`; b.setAttribute("aria-controls", `${uid}-panel`);
    b.textContent = part.views[id].label;
    b.addEventListener("click", () => setView(id), sig);
    tabsEl.appendChild(b);
  });
  // roving tabindex: arrows, Home and End move between tabs and select as they go
  tabsEl.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const tabs = [...tabsEl.querySelectorAll(".pv-tab")];
    const i = tabs.indexOf(document.activeElement);
    if (i < 0) return;
    let n = -1;
    if (e.key === "ArrowRight") n = (i + 1) % tabs.length;
    else if (e.key === "ArrowLeft") n = (i - 1 + tabs.length) % tabs.length;
    else if (e.key === "Home") n = 0;
    else if (e.key === "End") n = tabs.length - 1;
    if (n < 0) return;
    e.preventDefault();
    tabs[n].focus();
    setView(tabs[n].dataset.view);
  }, sig);

  const bootBtn = $(".pv-boot");
  function syncBootButton() { bootBtn.setAttribute("aria-pressed", bootWanted > 0.5 ? "true" : "false"); }
  bootBtn.addEventListener("click", () => {
    bootWanted = bootWanted > 0.5 ? 0 : 1;
    animate("boot", bootWanted);
    syncBootButton();
  }, sig);
  $(".pv-reset").addEventListener("click", () => setView(viewName, { reset: true }), sig);
  $(".pv-zoom-in").addEventListener("click", () => zoomBy(0.78), sig);
  $(".pv-zoom-out").addEventListener("click", () => zoomBy(1 / 0.78), sig);

  /* ---------- keyboard ---------- */
  const ROT = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
  // camera keys only act when the model itself has focus, not a tab, button or the waveform
  root.addEventListener("keydown", (e) => {
    if (e.target !== root && e.target !== glCanvas) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (ROT[e.key]) { keys.add(e.key); e.preventDefault(); return; }
    if (e.key === "+" || e.key === "=" || e.key === "Add") { zoomBy(0.78); e.preventDefault(); }
    else if (e.key === "-" || e.key === "_" || e.key === "Subtract") { zoomBy(1 / 0.78); e.preventDefault(); }
  }, sig);
  root.addEventListener("keyup", (e) => { keys.delete(e.key); }, sig);
  root.addEventListener("focusout", () => keys.clear(), sig);
  glCanvas.addEventListener("pointerdown", () => root.focus({ preventScroll: true }), sig);
  if (controls) {
    controls.addEventListener("start", () => { dragging = true; tweens.cancel("cam"); flightTo = null; });
    controls.addEventListener("end", () => { dragging = false; userUntil = time + 3; });
    controls.addEventListener("change", () => { dirty = true; });
  }

  let scrubbing = false;

  /* ---------- playback and sound ---------- */
  const playBtn = $(".pv-play"), soundBtn = $(".pv-sound"), readout = $(".pv-readout");
  function syncPlayButton() {
    $(".pv-play-ico").innerHTML = playing ? ICON.pause : ICON.play;
    $(".pv-play-txt").textContent = playing ? "Pause" : "Play";
    playBtn.setAttribute("aria-pressed", playing ? "true" : "false");
  }
  function syncSoundButton() {
    soundBtn.textContent = soundOn ? "Sound on" : "Sound off";
    soundBtn.setAttribute("aria-pressed", soundOn ? "true" : "false");
  }
  function updateReadout() {
    readout.textContent = `${head.toFixed(3)} / ${rec.duration.toFixed(3)} s · Clicks ${rec.clicks.length}`;
    waveCanvas.setAttribute("aria-valuemax", rec.duration.toFixed(3));
    waveCanvas.setAttribute("aria-valuenow", head.toFixed(3));
    waveCanvas.setAttribute("aria-valuetext", `${head.toFixed(2)} of ${rec.duration.toFixed(2)} seconds`);
  }
  function play() {
    if (head >= rec.duration - 0.001) head = 0;
    playing = true;
    if (soundOn) synth.start(rec.clicks, head);
    syncPlayButton();
  }
  function pause() { playing = false; synth.stop(); syncPlayButton(); }
  function seek(t) {
    head = clamp(t, 0, rec.duration);
    if (playing && soundOn) synth.start(rec.clicks, head);
    updateReadout(); waveDirty = true; dirty = true;
  }
  playBtn.addEventListener("click", () => (playing ? pause() : play()), sig);
  $(".pv-restart").addEventListener("click", () => seek(0), sig);
  soundBtn.addEventListener("click", () => {
    soundOn = !soundOn;
    syncSoundButton();
    if (soundOn && playing) synth.start(rec.clicks, head);
    if (!soundOn) synth.stop();
  }, sig);

  function fireClick(index) {
    state.pulse = 1; tickFlash = index; tickFlashAt = time; dirty = true; waveDirty = true;
  }

  /* waveform: drag to scrub */
  const timeAt = (ev) => {
    const r = waveCanvas.getBoundingClientRect();
    return clamp((ev.clientX - r.left) / r.width, 0, 1) * rec.duration;
  };
  waveCanvas.addEventListener("pointerdown", (ev) => {
    scrubbing = true; waveCanvas.setPointerCapture(ev.pointerId);
    head = timeAt(ev); updateReadout(); waveDirty = true; dirty = true;
  }, sig);
  waveCanvas.addEventListener("pointermove", (ev) => {
    if (!scrubbing) return;
    head = timeAt(ev); updateReadout(); waveDirty = true; dirty = true;
  }, sig);
  const endScrub = () => {
    if (!scrubbing) return;
    scrubbing = false;
    if (playing && soundOn) synth.start(rec.clicks, head);
  };
  waveCanvas.addEventListener("pointerup", endScrub, sig);
  waveCanvas.addEventListener("pointercancel", endScrub, sig);
  waveCanvas.addEventListener("lostpointercapture", endScrub, sig);
  waveCanvas.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    let t = null;
    if (e.key === "ArrowLeft" || e.key === "ArrowDown") t = head - 0.25;
    else if (e.key === "ArrowRight" || e.key === "ArrowUp") t = head + 0.25;
    else if (e.key === "Home") t = 0;
    else if (e.key === "End") t = rec.duration;
    if (t === null) return;
    e.preventDefault();
    seek(t);
  }, sig);

  function drawWave() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = waveCanvas.clientWidth, h = waveCanvas.clientHeight;
    if (!w || !h) return;
    if (waveCanvas.width !== Math.round(w * dpr) || waveCanvas.height !== Math.round(h * dpr)) {
      waveCanvas.width = Math.round(w * dpr); waveCanvas.height = Math.round(h * dpr);
    }
    const g = waveCanvas.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    const tickH = 10, barsH = h - tickH - 6, mid = barsH / 2 + 2;
    const step = 5, bw = 3, n = Math.max(1, Math.floor(w / step));
    const px = (head / rec.duration) * w;
    for (let i = 0; i < n; i++) {
      const a = Math.floor((i / n) * rec.peaks.length), b = Math.max(a + 1, Math.floor(((i + 1) / n) * rec.peaks.length));
      let m = 0;
      for (let k = a; k < b; k++) m = Math.max(m, rec.peaks[k]);
      const bh = Math.max(2, m * barsH * 0.94), x = i * step;
      g.fillStyle = x + bw / 2 <= px ? "#2f6bdc" : "#aebfe3";
      g.beginPath(); g.roundRect(x, mid - bh / 2, bw, bh, 1.5); g.fill();
    }
    // click ticks under the bars
    rec.clicks.forEach((c, i) => {
      const x = (c / rec.duration) * w, passed = c <= head;
      const flash = i === tickFlash && time - tickFlashAt < 0.3;
      g.fillStyle = flash ? "#ff4d00" : passed ? "#ff7a1a" : "#ffc7a0";
      const th = flash ? tickH + 3 : tickH;
      g.fillRect(x - 1, h - th, 2, th);
    });
    // playhead
    g.fillStyle = "#e5352b";
    g.fillRect(px - 1, 0, 2, h - 2);
    g.beginPath(); g.moveTo(px - 5, 0); g.lineTo(px + 5, 0); g.lineTo(px, 6); g.closePath(); g.fill();
  }

  /* ---------- the "replace this" label, kept on the part ---------- */
  const pill = $(".pv-pill"), ring = $(".pv-ring"), leader = $(".pv-leader"), line = leader.firstElementChild;
  const proj = new THREE.Vector3();
  function placeCallout() {
    const w = stage.clientWidth, h = stage.clientHeight;
    if (!w || !h || !controls) return;
    part.anchor(proj);
    proj.project(camera);
    const x = (proj.x * 0.5 + 0.5) * w, y = (-proj.y * 0.5 + 0.5) * h;
    ring.style.transform = `translate(${x}px, ${y}px)`;
    ring.style.setProperty("--p", state.pulse.toFixed(3));
    const pw = pill.offsetWidth || 96, ph = pill.offsetHeight || 28;
    const small = w < 520;
    let cx = x - (small ? 40 : 120), cy = y - (small ? 56 : 80);
    cx = clamp(cx, pw / 2 + 10, w - pw / 2 - 10);
    cy = clamp(cy, 62 + ph / 2, h - ph / 2 - 10);
    pill.style.transform = `translate(${cx - pw / 2}px, ${cy - ph / 2}px)`;
    const dx = x - cx, dy = y - cy, len = Math.hypot(dx, dy) || 1;
    const stop = 11;   // end just outside the ring
    line.setAttribute("x1", cx); line.setAttribute("y1", cy);
    line.setAttribute("x2", x - (dx / len) * stop); line.setAttribute("y2", y - (dy / len) * stop);
    const visible = proj.z < 1;
    pill.style.opacity = ring.style.opacity = leader.style.opacity = visible ? "" : "0";
  }

  /* ---------- sizing ---------- */
  function resize() {
    const w = stage.clientWidth, h = stage.clientHeight;
    if (!w || !h) return;
    camera.aspect = w / h; camera.updateProjectionMatrix();
    if (renderer) renderer.setSize(w, h, false);
    // keep the part framed when the shape of the stage changes (narrow screens crop it otherwise)
    const fit = aspectFit();
    if (controls && fit !== lastFit) {
      const ratio = fit / lastFit;
      const lim = (r) => clamp(r * ratio, controls.minDistance, controls.maxDistance);
      if (tweens.has("cam") && flightTo) flyTo({ ...flightTo, radius: lim(flightTo.radius) }, 0.3, easeOut);
      else { const p = currentPose(); setPose({ ...p, radius: lim(p.radius) }); }
    }
    lastFit = fit;
    leader.setAttribute("viewBox", `0 0 ${w} ${h}`);
    dirty = true; waveDirty = true;
  }
  const ro = new ResizeObserver(resize);
  ro.observe(stage); ro.observe(waveCanvas);

  /* the pixel ratio changes when the window moves to another screen or the browser zoom changes */
  let dprQuery = null;
  function watchPixelRatio() {
    if (dprQuery) dprQuery.removeEventListener("change", onPixelRatio);
    dprQuery = window.matchMedia(`(resolution: ${window.devicePixelRatio || 1}dppx)`);
    dprQuery.addEventListener("change", onPixelRatio);
  }
  function onPixelRatio() {
    if (destroyed) return;
    if (renderer) renderer.setPixelRatio(glRatio());
    watchPixelRatio();
    resize(); dirty = true; waveDirty = true;
  }
  watchPixelRatio();

  /* ---------- the loop ---------- */
  let lastSteer = -999;
  function frame(now) {
    if (destroyed) return;
    raf = requestAnimationFrame(frame);
    if (document.hidden) { lastFrame = now; return; }
    const dt = Math.min(0.05, Math.max(0, (now - lastFrame) / 1000));
    lastFrame = now;
    tick(dt, now, true);
  }

  /* one step of the animation, dt seconds long. advance() uses it to step time by hand. */
  function tick(dt, now, draw) {
    time += dt;
    const motion = !reduced();

    tweens.update(dt);
    runCues(dt);

    // click events
    if (playing && !scrubbing) {
      const prev = head;
      head = Math.min(rec.duration, head + dt);
      rec.clicks.forEach((c, i) => { if (c > prev && c <= head) fireClick(i); });
      if (head >= rec.duration) pause();
      updateReadout(); waveDirty = true;
    }
    if (state.pulse > 0) { state.pulse = state.pulse < 0.01 ? 0 : state.pulse * Math.exp(-dt * (motion ? 6.5 : 14)); dirty = true; }

    // shaft spin follows what is happening: fast while the clip plays, slow otherwise
    const goal = !motion ? 0 : playing ? 9 : viewName === "auto" ? 3.4 : 1.4;
    spinSpeed += (goal - spinSpeed) * (1 - Math.exp(-dt * 2.5));
    if (Math.abs(spinSpeed) < 0.005) spinSpeed = 0;
    spin += spinSpeed * dt;

    // camera: arrow keys, and the slow sway in Auto
    let moving = false;
    if (controls) {
      if (keys.size && !tweens.has("cam")) {
        let dTheta = 0, dPhi = 0;
        keys.forEach((k) => { dTheta += ROT[k][0]; dPhi += ROT[k][1]; });
        const p = currentPose();
        setPose({ ...p, theta: p.theta - dTheta * dt * 1.5, phi: clamp(p.phi + dPhi * dt * 1.2, controls.minPolarAngle, controls.maxPolarAngle) });
        moving = true;
      }
      if (viewName === "auto" && motion && !dragging && time > userUntil && !tweens.has("cam")) {
        const A = 0.7, W = 0.2;
        const p = currentPose();
        setPose({ ...p, theta: p.theta + A * W * Math.cos(W * time) * dt });
        moving = true;
      }
      if (controls.update()) moving = true;
    }

    const hot = tweens.active || playing || state.pulse > 0 || moving || dragging || dirty;
    const idleSpin = spinSpeed > 0;
    if (draw && renderer && (hot || (idleSpin && now - lastRender > 32))) {
      part.apply(state, { spin, time, reduced: !motion });
      renderer.render(scene, camera);
      lastRender = now; dirty = false;
      placeCallout();
      const s = Math.round(state.steer);
      if (s !== lastSteer) { lastSteer = s; $(".pv-steer b").textContent = s; }
    }
    if (waveDirty || (tickFlash >= 0 && time - tickFlashAt < 0.35)) { drawWave(); waveDirty = false; }
  }

  /* ---------- public ---------- */
  function setRecording(next) {
    pause(); synth.dispose(); synth = makePlayer(next); rec = next; head = 0; updateReadout(); waveDirty = true;
    $(".pv-foot").textContent = footText();
  }
  const footText = () => `Built in your browser from code, synced to the clicks in the recording (${rec.label || "recording"}).` +
    (rec.synthetic ? " The clicks here are synthetic demo data, not a real car." : "");

  function destroy() {
    destroyed = true;
    cancelAnimationFrame(raf);
    synth.dispose();
    ro.disconnect(); clearTimeout(capTimer);
    if (dprQuery) dprQuery.removeEventListener("change", onPixelRatio);
    ac.abort();
    if (controls) controls.dispose();
    part.dispose && part.dispose();
    // anything left in the scene (the part has already freed its own), then the environment map
    scene.traverse((o) => {
      if (o.geometry) o.geometry.dispose();
      if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => m.dispose());
      if (o.shadow && o.shadow.map) o.shadow.map.dispose();
    });
    if (envTarget) envTarget.dispose();
    if (roomEnv) roomEnv.dispose();
    if (pmrem) pmrem.dispose();
    scene.environment = null;
    scene.clear();
    if (renderer) { renderer.renderLists.dispose(); renderer.dispose(); renderer.forceContextLoss(); }
    root.remove();
  }

  // go
  $(".pv-foot").textContent = footText();
  syncPlayButton(); syncSoundButton(); updateReadout();
  resize();
  // an unknown ?view= falls back to the part's default view
  const startView = Object.hasOwn(part.views, options.view) ? options.view : part.defaultView;
  if (controls) setPose(viewPose(part.views[startView]));
  setView(startView, { keepCamera: true });
  setCaption(view.caption);
  // snap to the first view's state without animating from the part's defaults
  tweens.list.clear();
  Object.assign(state, view.state);
  bootWanted = state.boot; syncBootButton();
  raf = requestAnimationFrame((t) => { lastFrame = t; frame(t); });

  /* step the animation forward by hand, for tests and screenshots on slow machines */
  function advance(seconds) {
    const n = Math.max(1, Math.round(seconds * 30));
    for (let i = 0; i < n; i++) tick(1 / 30, performance.now() + 1e6, i === n - 1);
  }

  const api = {
    advance,
    root, state, part, setView, play, pause, seek, setRecording, destroy, zoomBy,
    get view() { return viewName; },
    get head() { return head; },
    get playing() { return playing; },
    get recording() { return rec; },
    setSound(on) { soundOn = !!on; syncSoundButton(); if (!soundOn) synth.stop(); else if (playing) synth.start(rec.clicks, head); },
    focus() { root.focus({ preventScroll: true }); },
  };
  return api;
}
