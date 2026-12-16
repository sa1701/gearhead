/* The recording the viewer plays against: a waveform, the times of the detected clicks,
 * and (later) the audio itself.
 *
 * A recording is plain data, so a real one can be plugged in later (Phase B):
 *
 *   { duration: 10.72,          seconds
 *     peaks:    [0..1, ...],    one value per waveform bar
 *     clicks:   [0.41, 0.97],   seconds, sorted
 *     label:    "car_5.wav",    shown under the model
 *     audioUrl: "blob:...",     optional: the real audio, played instead of synthetic clicks
 *     synthetic: false }        true marks demo data
 *
 * Right now only the synthetic demo exists. It is made from a fixed seed, so it is the
 * same every time. Its clicks are played with the Web Audio API (ClickSynth below). A real
 * recording would swap ClickSynth for an audio element or buffer with the same
 * start(clicks, fromSeconds) / stop() shape.
 */

function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export const DEMO_DURATION = 10.72;
export const DEMO_CLICKS = 23;

export function makeDemoRecording(seed = 5) {
  const rand = mulberry32(seed);
  const duration = DEMO_DURATION;

  // 23 clicks. The gaps shorten then lengthen, like a wheel speeding up and slowing down.
  const gaps = [];
  for (let i = 0; i < DEMO_CLICKS; i++) {
    const phase = (i + 0.5) / DEMO_CLICKS;
    gaps.push((1 + 0.38 * Math.sin(Math.PI * phase)) ** -1 * (0.88 + 0.24 * rand()));
  }
  const usable = duration - 0.9;                 // leave a quiet start and end
  const total = gaps.reduce((a, b) => a + b, 0);
  let t = 0.38;
  const clicks = gaps.map((g) => { t += (g / total) * usable; return +t.toFixed(3); });
  clicks.unshift(0.38); clicks.pop();            // keep exactly 23

  // Waveform: a quiet bed of noise with a slow wobble, and a spike on each click.
  const BARS = 220, SUB = 12, peaks = [];
  const env = (time) => {
    let v = 0.1 + 0.05 * Math.sin(time * 2.1) + 0.03 * Math.sin(time * 7.3 + 1);
    for (const c of clicks) {
      const d = time - c;
      if (d >= 0 && d < 0.2) v += (0.62 + 0.0) * Math.exp(-d / 0.05);
    }
    return v;
  };
  for (let i = 0; i < BARS; i++) {
    let m = 0;
    for (let s = 0; s < SUB; s++) {
      const time = ((i + s / SUB) / BARS) * duration;
      m = Math.max(m, env(time) * (0.8 + 0.4 * rand()));
    }
    peaks.push(Math.min(1, m));
  }
  return { duration, peaks, clicks, label: "Demo recording (synthetic)", synthetic: true };
}

/* Plays a click for each detected event, scheduled on the audio clock.
   It needs a user gesture before it can make sound, so the context is made on first use. */
export class ClickSynth {
  constructor() { this.ctx = null; this.nodes = []; this.master = null; this.noise = null; }

  _ensure() {
    if (this.ctx) { if (this.ctx.state === "suspended") this.ctx.resume(); return true; }
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return false;
    this.ctx = new AC();
    this.master = this.ctx.createGain();
    this.master.gain.value = 0.55;
    this.master.connect(this.ctx.destination);
    const len = Math.floor(this.ctx.sampleRate * 0.06);
    this.noise = this.ctx.createBuffer(1, len, this.ctx.sampleRate);
    const data = this.noise.getChannelData(0), rand = mulberry32(99);
    for (let i = 0; i < len; i++) data[i] = rand() * 2 - 1;
    return true;
  }

  /* schedule every click at or after fromSeconds, "now" being fromSeconds */
  start(clicks, fromSeconds) {
    if (!this._ensure()) return;
    this.stop();
    const ctx = this.ctx, base = ctx.currentTime + 0.04;
    clicks.forEach((c, i) => {
      if (c < fromSeconds) return;
      const at = base + (c - fromSeconds), r = mulberry32(i * 7919 + 3);
      // a short band-passed noise tick: the "click"
      const src = ctx.createBufferSource(); src.buffer = this.noise;
      const bp = ctx.createBiquadFilter(); bp.type = "bandpass"; bp.frequency.value = 1500 + r() * 1800; bp.Q.value = 2.5;
      const g = ctx.createGain();
      g.gain.setValueAtTime(0.0001, at);
      g.gain.exponentialRampToValueAtTime(0.9, at + 0.002);
      g.gain.exponentialRampToValueAtTime(0.0001, at + 0.05);
      src.connect(bp); bp.connect(g); g.connect(this.master);
      src.start(at); src.stop(at + 0.06);
      // and a small low knock under it
      const osc = ctx.createOscillator(); osc.type = "sine";
      osc.frequency.setValueAtTime(170 + r() * 40, at);
      osc.frequency.exponentialRampToValueAtTime(60, at + 0.07);
      const og = ctx.createGain();
      og.gain.setValueAtTime(0.0001, at);
      og.gain.exponentialRampToValueAtTime(0.45, at + 0.003);
      og.gain.exponentialRampToValueAtTime(0.0001, at + 0.09);
      osc.connect(og); og.connect(this.master);
      osc.start(at); osc.stop(at + 0.1);
      this.nodes.push(src, osc);
    });
  }

  dispose() { this.stop(); try { this.ctx && this.ctx.close(); } catch (e) { /* ignore */ } this.ctx = null; }

  stop() {
    this.nodes.forEach((n) => { try { n.stop(); n.disconnect(); } catch (e) { /* already ended */ } });
    this.nodes = [];
  }
}

/* Plays the recording's own audio file. Same start(clicks, fromSeconds) / stop() shape as
   ClickSynth, so the viewer treats them alike; the clicks themselves are in the file. */
export class FileAudio {
  constructor(url) { this.el = new Audio(url); this.el.preload = "auto"; }
  start(_clicks, fromSeconds) {
    try { this.el.currentTime = fromSeconds; } catch (e) { /* not loaded yet */ }
    const p = this.el.play();
    if (p && p.catch) p.catch(() => {});
  }
  stop() { this.el.pause(); }
  dispose() { this.el.pause(); this.el.removeAttribute("src"); this.el.load(); }
}

export function makePlayer(rec) {
  return rec && rec.audioUrl ? new FileAudio(rec.audioUrl) : new ClickSynth();
}
