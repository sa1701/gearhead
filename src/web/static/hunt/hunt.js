/* Plays one real run of the fault finder on the 3D car. Nothing here decides anything: every
   reading, every percentage and both temperature curves come from /api/car/diagnose. */
import { Bay, PART_OF, PLACE_OF } from "/static/hunt/bay.js";

const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => { const n = document.createElement(tag); if (text != null) n.textContent = text; if (cls) n.className = cls; return n; };
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
let bay = null;
try { bay = new Bay($("bay")); } catch (error) { console.warn("[hunt] no 3D on this machine", error); $("bay").hidden = true; }

/* --- time: every wait ends at once when the person skips --- */
let skipping = false, wake = null;
const wait = (ms) => skipping ? Promise.resolve() : new Promise((done) => {
  const t = setTimeout(done, ms);
  wake = () => { clearTimeout(t); done(); };
});
$("skip").addEventListener("click", () => { skipping = true; if (wake) wake(); });

if (bay) bay.ready.then(({ credit, url }) => { if (credit) { const a = el("a", credit); a.href = url; $("credit").append(a); } });

/* --- label on the part --- */
let tagged = null;
const tag = (part, text) => { tagged = part; $("tag").textContent = text || ""; $("tag").hidden = !(part && bay); };
if (bay) bay.onFrame = () => {
  if (!tagged) return;
  const { x, y } = bay.project(tagged), box = $("bay").getBoundingClientRect(), w = $("tag").offsetWidth;
  const left = Math.max(8, Math.min(innerWidth - w - 8, box.left + x + 18)), top = Math.max(box.top + 46, Math.min(box.bottom - 40, box.top + y - 44));
  $("tag").style.transform = `translate(${left}px, ${top}px)`;
};
const look = (part) => { if (bay) { bay.setActive(part); bay.view(part || "bay"); } };

/* --- suspects --- */
/* repaired: cause -> true once the road test proved it, false if the code came back */
function showOdds(odds, causes, repaired = {}) {
  if (bay) bay.setOdds(odds);
  const list = $("odds"), top = Object.entries(odds).sort((a, b) => b[1] - a[1])[0]?.[0];
  const names = { ...causes, unknown: "Something it does not know" };
  for (const [id, label] of Object.entries(names)) {
    let row = list.querySelector(`[data-id="${id}"]`);
    const p = odds[id] || 0;
    if (!row) {
      if (p < 0.02) continue;             // never a suspect for this code
      row = el("li"); row.dataset.id = id;
      row.append(el("span", label), el("b"), el("i"));
      list.append(row);
    }
    const tried = id in repaired, done = repaired[id] === true;
    row.querySelector("b").textContent = done ? "Repaired" : tried ? "Did not cure it" : p < 0.01 ? "under 1%" : `${Math.round(p * 100)}%`;
    row.style.setProperty("--p", done ? 1 : p);
    row.style.setProperty("--c", done ? "#5fdc97" : p > 0.5 ? "#ff5a48" : "#ffb02e");
    row.className = done || id === top ? "top" : p < 0.02 ? "out" : "";
  }
}

/* --- temperature chart --- */
const LOW = 40, HIGH = 140, X0 = 30, X1 = 592, Y0 = 8, Y1 = 128;
const px = (i) => X0 + (X1 - X0) * i / 39, py = (c) => Y1 - (Y1 - Y0) * (c - LOW) / (HIGH - LOW);
const svg = (name, attrs, text) => { const n = document.createElementNS("http://www.w3.org/2000/svg", name); for (const k in attrs) n.setAttribute(k, attrs[k]); if (text) n.textContent = text; return n; };
function clearChart() {
  const c = $("chart"); c.replaceChildren();
  for (const t of [60, 90, 120]) c.append(svg("line", { class: "grid", x1: X0, x2: X1, y1: py(t), y2: py(t) }), svg("text", { x: 0, y: py(t) + 4 }, `${t}°`));
  c.append(svg("line", { class: "limit", x1: X0, x2: X1, y1: py(110), y2: py(110) }));
  c.append(svg("text", { x: px(0), y: 146 }, "Driving"), svg("text", { x: px(20), y: 146 }, "Standing still, engine running"));
}
async function playDrive({ trace, fan }, which, sensorLies) {
  const line = svg("path", { class: which }), c = $("chart");
  if (which === "after") c.querySelectorAll(".after").forEach((n) => n.remove());
  c.append(line);
  let d = "", pen = false;
  for (let i = 0; i < trace.length; i++) {
    const t = trace[i];
    if (t == null) { pen = false; $("temp").textContent = "No signal"; }
    else { d += `${pen ? "L" : "M"}${px(i).toFixed(1)} ${py(t).toFixed(1)}`; pen = true; line.setAttribute("d", d); $("temp").textContent = `${t.toFixed(0)} °C`; }
    if (bay) { bay.setTemp(sensorLies || t == null ? 85 : t); bay.setFan(fan[i]); }     // a false reading does not make steam
    if (!still) await wait(75);
  }
  if (bay) bay.setFan(false);
  if (still) await wait(1500);
}

/* --- one step at a time --- */
const shown = (s) => typeof s.reading === "boolean" ? (s.reading ? "Yes" : "No") : s.reading > 9000 ? "Open circuit" : `${s.reading}`;
function showCheck(s) {
  const box = $("now"), yesNo = typeof s.reading === "boolean";
  const value = el("p", shown(s), `value ${s.ok ? "good" : "bad"}`);
  if (!yesNo && s.reading <= 9000) value.append(" ", el("small", s.unit));
  box.replaceChildren(el("h3", s.text), value);
  if (!yesNo && s.low != null) {
    const pad = (s.high - s.low) * 1.5, lo = Math.max(0, s.low - pad), hi = s.high + pad, at = (x) => `${Math.max(0, Math.min(100, (x - lo) / (hi - lo) * 100))}%`;
    const band = el("div", null, "band"), zone = el("span"), needle = el("em");
    zone.style.left = at(s.low); zone.style.width = `${(s.high - s.low) / (hi - lo) * 100}%`; needle.style.left = "0%";
    band.append(zone, needle);
    const limits = el("div", null, "limits"); limits.append(el("span", `Manual: ${s.low} to ${s.high} ${s.unit}`));
    box.append(band, limits);
    requestAnimationFrame(() => requestAnimationFrame(() => { needle.style.left = at(s.reading); }));
  }
  box.append(el("p", s.ok ? "Good" : "Bad", `call ${s.ok ? "good" : "bad"}`), el("p", `Engine control manual, PDF page ${s.page}. Takes about ${s.minutes} minutes.`, "from"));
  if (s.warning) box.append(el("p", s.warning, "warn"));
}
const say = (title, text) => $("now").replaceChildren(el("h3", title), el("p", text || "", "from"));
function logLine(s) {
  const text = s.step === "check" ? `${s.text}: ${shown(s)}${typeof s.reading === "boolean" || s.reading > 9000 ? "" : " " + s.unit}, ${s.ok ? "good" : "bad"}`
    : s.step === "fix" ? `Repair: ${s.text}. ${s.confirmed ? "The fault is gone." : "A fault is still there."}` : s.text;
  $("steps").append(el("li", text));
}

async function play(run) {
  const repaired = {}, badSensor = run.hidden_id.startsWith("sensor_"); let minutes = 0, checks = 0, odds = {};
  const clock = () => { $("clock").textContent = `${checks} ${checks === 1 ? "check" : "checks"}, about ${minutes} minutes of work so far`; };
  $("odds").replaceChildren(); $("steps").replaceChildren(); clearChart(); clock();
  if (bay) bay.view("bay", 1.6);
  $("driveTitle").textContent = "Road test before any repair";
  say("Driving the car first", "Ten minutes of driving, then ten minutes standing with the engine running.");
  await playDrive(run.first_drive, "before", badSensor);
  let quick = 0;
  for (const s of run.log) {
    if (s.step !== "fix") logLine(s);        // a repair is logged once the drive has judged it
    if (s.odds) odds = s.odds;
    if (s.step === "codes") {
      say(s.text, s.odds ? "Every cause of this code starts out equally likely." : "");
      if (s.odds) showOdds(s.odds, run.causes);
      else $("odds").append(el("li", "No code, so nothing to suspect."));
      await wait(2200);
    } else if (s.step === "check") {
      const part = PLACE_OF[s.id], pace = Math.max(0.45, 1 - quick++ * 0.06);       // long hunts speed up
      look(part); tag(part, s.text); say(s.text, "Checking this now.");
      await wait(900 * pace);
      minutes += s.minutes; checks++;
      showCheck(s); clock(); showOdds(odds, run.causes, repaired);
      if (bay && s.id === "fan_on_command") bay.setFan(s.ok);
      await wait(1900 * pace + (s.ok ? 0 : 900));
      if (bay) bay.setFan(false);
    } else if (s.step === "fix") {
      const part = PART_OF[s.cause];
      look(part); tag(part, run.causes[s.cause]);
      say(s.text, `${s.because}. It was ${Math.round(s.belief * 100)}% likely, and its own check failed.`);
      await wait(2400);
      tag(null); look(null);
      $("driveTitle").textContent = "Same drive after the repair";
      say("Driving it again", "A repair only counts if the code stays away.");
      await playDrive(s, "after", badSensor && !s.confirmed);
      logLine(s);
      repaired[s.cause] = s.confirmed;
      if (bay && s.confirmed) bay.markFixed(part);          // green only once the drive proves it
      showOdds(odds, run.causes, repaired);
      if (!s.confirmed) say("The code came back", "Either this part was not the cause, or something else is wrong too.");
      await wait(1400);
    } else { tag(null); look(null); say(s.text); if (s.odds) showOdds(odds, run.causes, repaired); await wait(1800); }
  }
  tag(null);
  if (bay) { bay.setActive(null); bay.view("hero", 2); }
}

/* --- the owner's words and the summary, both from the local AI --- */
async function post(url, body) {
  const reply = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!reply.ok) throw new Error(`${url} answered ${reply.status}`);
  return reply.json();
}
async function hear(complaint) {          // the symptoms to look at first, or null when this page cannot help
  if (!complaint) return [];
  $("heard").textContent = "Reading what the owner said.";
  const h = await post("/api/car/hear", { complaint });
  if (!h.about_cooling) {
    $("heard").textContent = "That does not sound like a cooling problem. This page can only listen for engine overheating and the coolant temperature sensor.";
    return null;
  }
  $("heard").textContent = !h.understood ? "The local AI is off, so the checks run in the usual order."
    : h.symptoms.length ? `Heard: ${h.symptoms.map((s) => s.label.toLowerCase()).join(", ")}. This changes what is checked first. It does not count as proof.`
    : "Nothing specific to go on, so the checks run in the usual order.";
  await wait(1800);
  return h.symptoms.map((s) => s.id);
}
async function explain(request) {
  const note = el("p", "Writing a short summary.");
  $("verdict").append(note);
  const text = await post("/api/car/explain", request).then((r) => r.explanation, () => null);
  if (!text) return note.remove();
  note.textContent = text;
  note.after(el("p", "Summary written by the local AI from the steps above."));
}
function verdict(r, complaint) {
  const title = { fixed: "Fixed, and confirmed by driving it again", no_fault: complaint ? "No code came back, so the problem did not show itself" : "No fault found", not_sure: "Not sure, so no more repairs" }[r.status];
  const heading = el("h2", title); heading.tabIndex = -1;
  $("verdict").replaceChildren(heading, el("p", `The hidden fault was: ${r.hidden_fault}.`),
    el("p", `${r.checks_run.length} checks, about ${r.minutes} minutes of work (rough estimate).`));
  $("verdict").hidden = false;
  $("now").replaceChildren(); $("clock").textContent = "";
  heading.focus({ preventScroll: true });           // so a screen reader says the result
}

fetch("/api/car/faults").then((r) => r.json()).then((all) => all.forEach((f) => $("fault").add(new Option(f.name, f.id))));
$("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  skipping = false; $("go").disabled = true; $("verdict").hidden = true; $("heard").textContent = "";
  try {
    const complaint = $("complaint").value.trim(), symptoms = await hear(complaint);
    if (!symptoms) return;
    const request = { fault: $("fault").value, symptoms };
    const run = await post("/api/car/diagnose", request);
    document.body.dataset.stage = "run";
    $("skip").hidden = false; $("again").hidden = true; scrollTo(0, 0);
    if (bay) { bay.reset(); bay.setLift(0.1); }
    await play(run);
    verdict(run, complaint);
    $("skip").hidden = true; $("again").hidden = false;
    if (run.status === "fixed") explain({ ...request, seed: run.seed });
  } catch (error) {
    console.warn("[hunt]", error);
    document.body.dataset.stage = "start";
    $("heard").textContent = "Could not reach GEARHEAD. Check that the app is running, then try again.";
  } finally { $("go").disabled = false; }
});
$("again").addEventListener("click", () => { document.body.dataset.stage = "start"; $("heard").textContent = ""; if (bay) { bay.reset(); bay.setLift(0); bay.view("hero", 1.4); } $("fault").focus(); });
