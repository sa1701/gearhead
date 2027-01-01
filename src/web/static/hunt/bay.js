/* The see-through Patrol and its engine bay, for the fault hunt page.
 *
 * The body is the same model as the showroom, drawn as a faint outline. The parts inside are
 * simple shapes laid out to be readable. They are not a survey of the real engine bay.
 * Car space: +z is the nose, +x the left side, y is up, and the car is 5 units long.
 */
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "three/addons/libs/meshopt_decoder.module.js";
import { DRACOLoader } from "three/addons/loaders/DRACOLoader.js";

const STEEL = new THREE.Color("#5a6675"), SUSPECT = new THREE.Color("#ffb02e"), PROVEN = new THREE.Color("#ff3b2b");
const FIXED = new THREE.Color("#3ddc84"), COLD = new THREE.Color("#2f8cff"), HOT = new THREE.Color("#ff4a1c");
const v = (...p) => new THREE.Vector3(...p);

/* Which shapes stand for which cause. Two causes can share a part. */
export const PART_OF = {
  fan_supply: "fuseWire", fan_relay: "relay", fan_signal: "signalWire", fan_motor_wire: "motorWire", fan_motor: "fan",
  leak: "lowerHose", cap: "cap", thermostat: "thermostat", radiator: "radiator", head_gasket: "gasket",
  sensor_drift: "sensor", sensor: "sensor", sensor_supply: "sensorSupply", sensor_ground: "sensorGround",
  charge_sensor: "chargeSensor", charge_supply: "chargeSupply", charge_ground: "chargeGround",
};
/* Where to look for each check. */
export const PLACE_OF = {
  fan_on_command: "fan", fan_relay_supply_v: "fuseWire", fan_motor_wire_continuity: "motorWire",
  fan_signal_wire_continuity: "signalWire", fan_relay_switches: "relay", fan_motor_runs_on_battery: "fan",
  cooling_pressure_hold_kpa: "lowerHose", cap_relief_kpa: "cap", thermostat_opening_c: "thermostat",
  both_hoses_hot: "upperHose", radiator_clear: "radiator", coolant_level_ok: "cap", combustion_gas_absent: "gasket",
  sensor_kohm_at_90c: "sensor", sensor_supply_v: "sensorSupply", sensor_ground_continuity: "sensorGround",
  charge_sensor_kohm_at_20c: "chargeSensor", charge_supply_v: "chargeSupply", charge_ground_continuity: "chargeGround",
};
/* Camera offset from the part, so each one is seen from a side where nothing hides it. */
const ANGLE = {
  fan: [1.25, 1.05, 1.3], radiator: [-0.7, 0.9, 2.1], cap: [0.5, 1.5, 1.5], relay: [1.6, 1.2, 1.2], fuseWire: [1.7, 1.3, 1.0],
  signalWire: [1.5, 1.9, 1.2], motorWire: [1.3, 1.5, 1.5], lowerHose: [1.9, 0.35, 1.2], upperHose: [1.4, 1.5, 1.3],
  thermostat: [1.5, 1.2, 1.2], gasket: [2.1, 0.7, 0.6], sensor: [1.1, 1.3, 1.3], sensorSupply: [1.0, 2.0, 0.9],
  sensorGround: [-0.9, 2.0, 1.1], chargeSensor: [-1.5, 1.4, 1.0], chargeSupply: [-1.5, 1.8, 0.7], chargeGround: [-1.7, 1.4, 1.1],
};

const metal = (color = STEEL) => new THREE.MeshStandardMaterial({ color, metalness: 0.25, roughness: 0.55, emissive: "#000000" });

function buildParts(root) {
  const parts = {};
  const add = (name, geo, at, rotate) => {
    const mesh = new THREE.Mesh(geo, metal(STEEL.clone()));
    mesh.position.set(...at);
    if (rotate) mesh.rotation.set(...rotate);
    if (!parts[name]) { parts[name] = new THREE.Group(); parts[name].name = name; root.add(parts[name]); }
    parts[name].add(mesh);
    return mesh;
  };
  const tube = (name, points, radius) =>
    add(name, new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points.map((p) => v(...p))), 48, radius, 10), [0, 0, 0]);
  const box = (w, h, d) => new THREE.BoxGeometry(w, h, d);
  const rod = (r, h, n = 28) => new THREE.CylinderGeometry(r, r, h, n);
  const along = [Math.PI / 2, 0, 0];

  // engine: block, head and cover, with the gasket between them
  add("block", box(0.4, 0.34, 0.8), [0, 0.7, 1.2]);
  add("block", box(0.3, 0.14, 0.7), [0, 0.47, 1.18]);
  add("gasket", box(0.44, 0.022, 0.84), [0, 0.885, 1.2]);
  add("head", box(0.38, 0.11, 0.8), [0, 0.955, 1.2]);
  add("head", box(0.26, 0.06, 0.74), [0, 1.04, 1.2]);
  for (let i = 0; i < 6; i++) add("head", rod(0.022, 0.05), [0.1, 1.085, 0.9 + i * 0.12]);
  add("pump", rod(0.09, 0.09), [0, 0.74, 1.645], along);
  add("pump", rod(0.12, 0.025), [0, 0.74, 1.7], along);

  // radiator with fins, cap on top, fan behind it
  add("radiator", box(0.98, 0.5, 0.05), [0, 0.84, 2.08]);
  for (let i = 0; i < 24; i++) add("radiator", box(0.012, 0.46, 0.075), [-0.45 + i * 0.039, 0.84, 2.08]);
  add("radiator", box(1.0, 0.06, 0.09), [0, 1.11, 2.08]);
  add("radiator", box(1.0, 0.06, 0.09), [0, 0.57, 2.08]);
  parts.radiator.traverse((m) => { if (m.isMesh) Object.assign(m.material, { transparent: true, opacity: 0.3, depthWrite: false }); });   // so the fan shows through
  add("cap", rod(0.05, 0.045), [-0.22, 1.165, 2.08]);
  add("cap", box(0.13, 0.018, 0.03), [-0.22, 1.192, 2.08]);
  const blades = new THREE.Group();
  blades.position.set(0, 0.84, 1.93);
  const bladeMat = metal(STEEL.clone());
  for (let i = 0; i < 7; i++) {
    const blade = new THREE.Mesh(box(0.075, 0.19, 0.012), bladeMat);
    const arm = new THREE.Group();
    blade.position.y = 0.125; blade.rotation.y = 0.55;
    arm.rotation.z = (i / 7) * Math.PI * 2;
    arm.add(blade); blades.add(arm);
  }
  add("fan", rod(0.055, 0.08), [0, 0.84, 1.92], along);
  add("fan", new THREE.TorusGeometry(0.245, 0.014, 10, 60), [0, 0.84, 1.95]);
  parts.fan.add(blades);

  // coolant path
  add("thermostat", new THREE.SphereGeometry(0.065, 24, 16), [0, 0.98, 1.66]);
  add("thermostat", rod(0.045, 0.08), [0, 0.98, 1.7], along);
  tube("upperHose", [[0, 0.98, 1.73], [0.14, 1.05, 1.82], [0.34, 1.1, 1.95], [0.38, 1.1, 2.06]], 0.036);
  tube("lowerHose", [[0.38, 0.58, 2.05], [0.34, 0.54, 1.92], [0.16, 0.6, 1.8], [0.03, 0.72, 1.71]], 0.036);
  add("sensor", rod(0.02, 0.085), [0.13, 1.02, 1.62]);
  add("sensor", box(0.05, 0.035, 0.05), [0.13, 1.08, 1.62]);

  // charge air: cooler above the engine, pipe and its sensor
  add("intercooler", box(0.34, 0.09, 0.42), [-0.34, 1.02, 1.2]);
  tube("intercooler", [[-0.34, 1.02, 1.42], [-0.36, 1.03, 1.56], [-0.26, 1.0, 1.62], [-0.16, 0.97, 1.55]], 0.042);
  add("chargeSensor", rod(0.019, 0.085), [-0.35, 1.11, 1.55]);
  add("chargeSensor", box(0.05, 0.035, 0.05), [-0.35, 1.16, 1.55]);

  // electrics: battery, relay box, engine computer behind the dash, and the wires between them
  add("battery", box(0.2, 0.2, 0.28), [0.62, 0.88, 1.35]);
  add("relay", box(0.13, 0.1, 0.17), [0.62, 1.0, 1.78]);
  add("relay", box(0.05, 0.05, 0.05), [0.6, 1.07, 1.76]);
  add("computer", box(0.3, 0.06, 0.22), [-0.5, 0.86, 0.3]);
  tube("fuseWire", [[0.62, 1.0, 1.42], [0.7, 1.1, 1.52], [0.7, 1.1, 1.64], [0.64, 1.04, 1.72]], 0.013);
  tube("motorWire", [[0.56, 0.98, 1.82], [0.42, 0.98, 1.9], [0.2, 0.9, 1.88], [0.06, 0.85, 1.88]], 0.013);
  tube("signalWire", [[-0.42, 0.9, 0.36], [-0.1, 1.16, 0.7], [0.38, 1.18, 1.1], [0.52, 1.14, 1.6], [0.58, 1.05, 1.72]], 0.011);
  tube("sensorSupply", [[-0.44, 0.9, 0.38], [-0.06, 1.13, 0.75], [0.16, 1.14, 1.2], [0.15, 1.13, 1.55], [0.14, 1.1, 1.62]], 0.01);
  tube("sensorGround", [[-0.48, 0.9, 0.38], [-0.14, 1.12, 0.75], [0.02, 1.12, 1.2], [0.08, 1.12, 1.55], [0.12, 1.1, 1.62]], 0.01);
  tube("chargeSupply", [[-0.52, 0.9, 0.38], [-0.56, 1.08, 0.8], [-0.44, 1.16, 1.2], [-0.36, 1.18, 1.53]], 0.01);
  tube("chargeGround", [[-0.56, 0.9, 0.38], [-0.66, 1.04, 0.8], [-0.56, 1.13, 1.25], [-0.37, 1.16, 1.55]], 0.01);
  return { parts, blades };
}

/* Only the edges of the body show: bright where the surface turns away from the camera. */
function ghostMaterial() {
  return new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
    uniforms: { strength: { value: 0.3 }, tint: { value: new THREE.Color("#9fb8d8") } },
    vertexShader: `varying vec3 n; varying vec3 e;
      void main(){ vec4 p = modelViewMatrix * vec4(position,1.); n = normalize(normalMatrix*normal); e = normalize(-p.xyz); gl_Position = projectionMatrix*p; }`,
    fragmentShader: `varying vec3 n; varying vec3 e; uniform float strength; uniform vec3 tint;
      void main(){ float rim = pow(1. - abs(dot(normalize(n), normalize(e))), 2.6); gl_FragColor = vec4(tint, rim*strength + .008); }`,
  });
}

async function loadGhost(material) {
  const car = (await (await fetch("/static/cars/cars.json")).json())["nissan-patrol-y61"];
  const loader = new GLTFLoader();
  loader.setMeshoptDecoder(MeshoptDecoder);
  loader.setDRACOLoader(new DRACOLoader().setDecoderPath("/static/vendor/three/addons/libs/draco/gltf/"));
  const full = () => loader.loadAsync(`/static/cars/${car.model}`);
  const source = (await (car.model_lite ? loader.loadAsync(`/static/cars/${car.model_lite}`).catch(full) : full())).scene;
  source.rotation.set(...(car.upright || [0, 0, 0]).map(THREE.MathUtils.degToRad));
  source.traverse((o) => { if (o.isMesh) o.material = material; });
  const body = new THREE.Group();
  body.add(source);
  let size = new THREE.Box3().setFromObject(body).getSize(v());
  if (size.x > size.z) body.rotation.y = Math.PI / 2;
  body.rotation.y += THREE.MathUtils.degToRad(car.heading || 0);
  size = new THREE.Box3().setFromObject(body).getSize(v());
  body.scale.setScalar(5 / size.z);
  const box = new THREE.Box3().setFromObject(body), mid = box.getCenter(v());
  body.position.set(-mid.x, -box.min.y, -mid.z);
  return { body, credit: car.credit, url: car.credit_url };
}

/* The model file is not in the public repo, so draw plain boxes when it is missing. */
function plainGhost(material) {
  const body = new THREE.Group();
  const add = (w, h, d, y, z) => { const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d, 4, 4, 8), material); m.position.set(0, y, z); body.add(m); };
  add(1.9, 0.7, 4.9, 0.85, 0); add(1.75, 0.7, 2.9, 1.55, -0.6);
  for (const x of [-0.85, 0.85]) for (const z of [1.5, -1.45]) {
    const wheel = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.42, 0.26, 32), material);
    wheel.rotation.z = Math.PI / 2; wheel.position.set(x, 0.42, z); body.add(wheel);
  }
  return { body };
}

export class Bay {
  constructor(canvas) {
    this.still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    this.canvas = canvas;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color("#07080b");
    this.camera = new THREE.PerspectiveCamera(32, 1, 0.05, 60);
    this.scene.add(new THREE.HemisphereLight("#a9c2ea", "#14161c", 1.2));
    const key = new THREE.DirectionalLight("#fff1e0", 2.2); key.position.set(3, 5, 4);
    const rim = new THREE.DirectionalLight("#7fb0ff", 0.9); rim.position.set(-4, 3, -3);
    this.scene.add(key, rim);
    const grid = new THREE.GridHelper(16, 32, "#2a3140", "#161a22");
    grid.material.transparent = true; grid.material.opacity = 0.55;
    this.scene.add(grid);

    this.ghost = ghostMaterial();
    const { parts, blades } = buildParts(this.scene);
    this.parts = parts; this.blades = blades;
    this.odds = {}; this.fixed = new Set(); this.active = null;
    this.temp = 40; this.fanSpeed = 0; this.fanTarget = 0; this.flow = 0; this.steam = 0;
    this.centre = {};
    for (const [name, group] of Object.entries(parts)) this.centre[name] = new THREE.Box3().setFromObject(group).getCenter(v());
    this._coolant(); this._steam();
    this.look = v(0, 0.8, 0); this.camera.position.set(6.4, 2.3, 7.2);
    this.lift = 0;
    this.ready = loadGhost(this.ghost).catch(() => plainGhost(this.ghost)).then((car) => { this.scene.add(car.body); return car; });
    new ResizeObserver(() => this._resize()).observe(canvas);
    this._resize();
    this.view("hero", 0);
    this.last = performance.now();
    requestAnimationFrame((t) => this._frame(t));
  }

  _coolant() {
    const loop = [[0, 0.75, 1.62], [0.1, 0.74, 1.3], [0.08, 0.78, 0.95], [-0.05, 0.95, 0.95], [0, 0.97, 1.3], [0, 0.98, 1.66], [0.14, 1.05, 1.82],
      [0.36, 1.1, 2.02], [0.3, 0.98, 2.08], [-0.3, 0.9, 2.08], [0.3, 0.78, 2.08], [-0.2, 0.68, 2.08], [0.37, 0.58, 2.05], [0.3, 0.55, 1.9], [0.12, 0.63, 1.78]];
    this.loop = new THREE.CatmullRomCurve3(loop.map((p) => v(...p)), true);
    this.count = 260;
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(this.count * 3), 3));
    this.drops = new THREE.Points(geo, new THREE.PointsMaterial({ size: 0.026, map: dot(), transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending }));
    this.drops.renderOrder = 5;
    this.drops.frustumCulled = false;
    this.along = 0;
    this.scene.add(this.drops);
  }

  _steam() {
    this.puffs = Array.from({ length: 26 }, (_, i) => {
      const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: dot(), transparent: true, opacity: 0, depthWrite: false, color: "#dfe6ee" }));
      s.userData = { age: i / 26, x: Math.sin(i * 7.3) * 0.4, z: Math.cos(i * 3.1) * 0.18 };
      this.scene.add(s);
      return s;
    });
  }

  /* --- what the page tells it --- */
  setTemp(c) { this.temp = c ?? 60; this.flow = Math.min(1, Math.max(0.12, (this.temp - 70) / 20)); this.steam = Math.max(0, Math.min(1, (this.temp - 108) / 14)); }
  setFan(on) { this.fanTarget = on ? 1 : 0; }
  setOdds(odds) { this.odds = odds; }
  setActive(part) { this.active = part; }
  markFixed(part) { this.fixed.add(part); }
  setLift(share) { this.lift = share; this._resize(); }
  reset() { this.odds = {}; this.fixed.clear(); this.active = null; this.setTemp(40); this.setFan(false); }

  /* A point on the canvas, in page pixels, for the label that hangs off a part. */
  project(part) {
    const p = this.centre[part].clone().project(this.camera);
    return { x: (p.x + 1) / 2 * this.canvas.clientWidth, y: (1 - p.y) / 2 * this.canvas.clientHeight };
  }

  view(part, seconds = 1.1) {
    const from = { pos: this.camera.position.clone(), look: this.look.clone() };
    let pos, look;
    if (part === "hero") { look = v(0, 0.75, 0.3); pos = v(4.9, 2.1, 7.4); }
    else if (part === "bay") { look = v(0, 0.8, 1.45); pos = v(2.9, 2.6, 5.9); }
    else { look = this.centre[part].clone().lerp(v(0, 0.85, 1.6), 0.25); pos = look.clone().add(v(...ANGLE[part]).multiplyScalar(1.45)); }
    if (this.camera.aspect < 1) pos.sub(look).multiplyScalar(1.5).add(look);
    if (this.still || !seconds) { this.camera.position.copy(pos); this.look.copy(look); this.tween = null; return; }
    this.tween = { from, to: { pos, look }, start: performance.now(), ms: seconds * 1000 };
  }

  _resize() {
    const w = this.canvas.clientWidth, h = this.canvas.clientHeight;
    if (!w || !h) return;
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 1.25));
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    if (w > 900) this.camera.setViewOffset(w, h, 0, h * this.lift, w, h);     // clear of the chart
    else this.camera.clearViewOffset();
    this.camera.updateProjectionMatrix();
  }

  _paint(now) {
    const pulse = this.still ? 0.8 : 0.65 + 0.35 * Math.sin(now / 260);
    const score = {};
    for (const [cause, p] of Object.entries(this.odds)) if (PART_OF[cause]) score[PART_OF[cause]] = Math.max(score[PART_OF[cause]] || 0, p);
    const heat = Math.max(0, Math.min(1, (this.temp - 80) / 45));
    for (const [name, group] of Object.entries(this.parts)) {
      const p = score[name] || 0;
      const colour = new THREE.Color(0, 0, 0), base = STEEL.clone();
      if (this.fixed.has(name)) { colour.copy(FIXED).multiplyScalar(0.55 + 0.3 * pulse); base.lerp(FIXED, 0.5); }
      else if (p > 0.02) { colour.copy(SUSPECT).lerp(PROVEN, Math.max(0, (p - 0.5) * 2)).multiplyScalar(Math.min(1, 0.12 + p * 1.1) * (p > 0.5 ? 0.6 + pulse * 0.6 : 1)); base.lerp(SUSPECT, p * 0.5); }
      else if (["block", "head", "upperHose"].includes(name)) colour.copy(HOT).multiplyScalar(heat * 0.16);
      if (name === this.active && !this.fixed.has(name)) colour.add(new THREE.Color("#8fb7ff").multiplyScalar(0.28 * pulse));
      group.traverse((m) => { if (m.isMesh) { m.material.emissive.lerp(colour, 0.14); m.material.color.lerp(base, 0.14); } });
    }
  }

  _frame(now) {
    requestAnimationFrame((t) => this._frame(t));
    if (document.hidden) { this.last = now; return; }
    if (now - this.last < 1000 / 32) return;          // enough for this scene, and easy on a laptop
    const dt = Math.min(0.1, (now - this.last) / 1000);
    this.last = now;
    if (this.tween) {
      const t = Math.min(1, (now - this.tween.start) / this.tween.ms), k = 1 - Math.pow(1 - t, 4);
      this.camera.position.lerpVectors(this.tween.from.pos, this.tween.to.pos, k);
      this.look.lerpVectors(this.tween.from.look, this.tween.to.look, k);
      if (t >= 1) this.tween = null;
    }
    this.camera.lookAt(this.look);
    this.fanSpeed += (this.fanTarget - this.fanSpeed) * Math.min(1, dt * 2.2);
    if (!this.still) this.blades.rotation.z -= this.fanSpeed * dt * 17;
    this._paint(now);

    this.along = (this.along + (this.still ? 0 : dt * 0.1 * this.flow)) % 1;
    const pos = this.drops.geometry.attributes.position, p = v();
    for (let i = 0; i < this.count; i++) {
      this.loop.getPoint((this.along + i / this.count) % 1, p);
      pos.setXYZ(i, p.x + Math.sin(i * 12.9) * 0.016, p.y + Math.sin(i * 7.1) * 0.016, p.z + Math.cos(i * 4.3) * 0.012);
    }
    pos.needsUpdate = true;
    this.drops.material.color.copy(COLD).lerp(HOT, Math.max(0, Math.min(1, (this.temp - 55) / 55)));
    this.drops.material.opacity = 0.35 + 0.45 * this.flow;

    for (const s of this.puffs) {
      const u = s.userData;
      if (!this.still) u.age = (u.age + dt * 0.42) % 1;
      s.position.set(u.x * (1 + u.age), 1.16 + u.age * 1.1, 2.0 + u.z);
      s.scale.setScalar(0.12 + u.age * 0.62);
      s.material.opacity = this.steam * 0.2 * Math.sin(u.age * Math.PI);
    }
    this.renderer.render(this.scene, this.camera);
    if (this.onFrame) this.onFrame();
  }
}

let dotTexture;
function dot() {
  if (dotTexture) return dotTexture;
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const g = c.getContext("2d"), grad = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grad.addColorStop(0, "rgba(255,255,255,1)"); grad.addColorStop(0.45, "rgba(255,255,255,.45)"); grad.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = grad; g.fillRect(0, 0, 64, 64);
  return (dotTexture = new THREE.CanvasTexture(c));
}
