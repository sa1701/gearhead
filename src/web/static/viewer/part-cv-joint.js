/* GEARHEAD 3D part: the outer CV joint on the wheel end of a Nissan Patrol front axle.
 *
 * Built from code (lathes, extrusions, one custom bellows mesh). No model files.
 *
 * Axes: the axle runs along X. +X is the wheel side, -X goes in towards the diff.
 * Y is up. The steering pivot (the centre of the joint) is the origin of "steer".
 *
 * A part is plain data plus two functions, so more parts can follow:
 *   channels   numbers the viewer animates (explode, steer, boot, cutaway, ghost, glow, pulse)
 *   views      what each tab sets those numbers to, where the camera goes, the caption
 *   apply()    pushes the current numbers into the scene, once per frame
 *   anchor()   the 3D point the "replace this" label is pinned to
 */
import * as THREE from "three";

const ORANGE = 0xff6a10;
const DEG = Math.PI / 180;

/* ---------- small geometry helpers ---------- */

/* A lathe from [axial, radius] pairs, turned about the X axis. Sharp corners get a tiny
   chamfer so the normals stay crisp instead of smearing across the corner. */
function chamfered(pts, e = 0.012) {
  const out = [];
  pts.forEach((p, i) => {
    const a = pts[i - 1], b = pts[i + 1];
    if (!a || !b) { out.push(p); return; }
    const d1 = [p[0] - a[0], p[1] - a[1]], d2 = [b[0] - p[0], b[1] - p[1]];
    const l1 = Math.hypot(d1[0], d1[1]), l2 = Math.hypot(d2[0], d2[1]);
    if (!l1 || !l2) { out.push(p); return; }
    const cos = (d1[0] * d2[0] + d1[1] * d2[1]) / (l1 * l2);
    if (cos > 0.92) { out.push(p); return; }
    const k = Math.min(e, l1 / 2, l2 / 2);
    out.push([p[0] - d1[0] / l1 * k, p[1] - d1[1] / l1 * k], [p[0] + d2[0] / l2 * k, p[1] + d2[1] / l2 * k]);
  });
  return out;
}
function latheX(pts, segs = 72, chamfer = true) {
  const path = chamfer ? chamfered(pts) : pts;
  const g = new THREE.LatheGeometry(path.map(([u, r]) => new THREE.Vector2(Math.max(r, 0), u)), segs);
  g.rotateZ(-Math.PI / 2);   // lathe axis Y -> X
  return g;
}
function cylX(r1, r2, x0, x1, segs = 48) {
  const g = new THREE.CylinderGeometry(r2, r1, x1 - x0, segs, 1);
  g.rotateZ(-Math.PI / 2);
  g.translate((x0 + x1) / 2, 0, 0);
  return g;
}
function smoothCurve(pts, n = 56) {
  return new THREE.SplineCurve(pts.map(([u, r]) => new THREE.Vector2(u, r))).getPoints(n).map((p) => [p.x, p.y]);
}
function roundedRect(w, h, r) {
  const s = new THREE.Shape(), x = -w / 2, y = -h / 2;
  s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.quadraticCurveTo(x + w, y, x + w, y + r);
  s.lineTo(x + w, y + h - r); s.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  s.lineTo(x + r, y + h); s.quadraticCurveTo(x, y + h, x, y + h - r);
  s.lineTo(x, y + r); s.quadraticCurveTo(x, y, x + r, y);
  return s;
}
/* a softly bevelled slab: width w (x), height h (y), thickness d (z) */
function slab(w, h, d, r = 0.08) {
  const bevel = Math.min(0.025, d / 4);
  const g = new THREE.ExtrudeGeometry(roundedRect(w - bevel * 2, h - bevel * 2, r), {
    depth: d - bevel * 2, bevelEnabled: true, bevelSize: bevel, bevelThickness: bevel, bevelSegments: 2, curveSegments: 8,
  });
  g.translate(0, 0, -(d - bevel * 2) / 2);
  return g;
}
const smooth = (x) => { x = Math.min(1, Math.max(0, x)); return x * x * (3 - 2 * x); };

/* ---------- the rubber boot: a bellows swept along a bezier ---------- */
const BOOT_RINGS = 90, BOOT_AROUND = 40;
class Boot {
  constructor({ rBig, rSmall, ribs, material }) {
    this.rBig = rBig; this.rSmall = rSmall; this.ribs = ribs;
    const n = (BOOT_RINGS + 1) * (BOOT_AROUND + 1);
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
    geo.setAttribute("normal", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
    const index = [];
    for (let i = 0; i < BOOT_RINGS; i++) for (let j = 0; j < BOOT_AROUND; j++) {
      const a = i * (BOOT_AROUND + 1) + j, b = a + BOOT_AROUND + 1;
      index.push(a, b, a + 1, b, b + 1, a + 1);
    }
    geo.setIndex(index);
    this.mesh = new THREE.Mesh(geo, material);
    this.mesh.frustumCulled = false;
    const clampMat = new THREE.MeshStandardMaterial({ color: 0xaab0b8, metalness: 1, roughness: 0.3 });
    this.clampMat = clampMat;
    this.clamps = [0, 1].map(() => {
      const m = new THREE.Mesh(new THREE.TorusGeometry(1, 0.05, 10, 48), clampMat);
      m.castShadow = true;
      return m;
    });
    this.group = new THREE.Group();
    this.group.add(this.mesh, ...this.clamps);
    this._key = "";
  }
  radiusAt(u) {
    const base = this.rSmall + (this.rBig - this.rSmall) * Math.pow(1 - smooth(u), 1.35);
    const wave = Math.pow(Math.abs(Math.sin(Math.PI * this.ribs * u)), 0.62);
    const w = smooth(u / 0.1) * smooth((1 - u) / 0.1);          // plain collars at both ends
    return base * (1 - w * 0.15 * (1 - wave));
  }
  /* A and B are the two ends. dA and dB are the direction of travel at each end. */
  update(A, dA, B, dB) {
    const key = [A.x, A.z, dA.x, dA.z, B.x, B.z].map((v) => v.toFixed(4)).join();
    if (key === this._key) return;
    this._key = key;
    const k = A.distanceTo(B) / 3;
    const curve = new THREE.CubicBezierCurve3(
      A.clone(), A.clone().addScaledVector(dA, k), B.clone().addScaledVector(dB, -k), B.clone());
    const pos = this.mesh.geometry.attributes.position;
    const T = new THREE.Vector3(), N = new THREE.Vector3();
    for (let i = 0; i <= BOOT_RINGS; i++) {
      const u = i / BOOT_RINGS, c = curve.getPoint(u);
      curve.getTangent(u, T);
      N.set(T.z, 0, -T.x).normalize();           // the bend stays in the XZ plane, so Y is the other axis
      const r = this.radiusAt(u);
      for (let j = 0; j <= BOOT_AROUND; j++) {
        const a = (j / BOOT_AROUND) * Math.PI * 2, cy = Math.cos(a) * r, sn = Math.sin(a) * r;
        pos.setXYZ(i * (BOOT_AROUND + 1) + j, c.x + N.x * sn, c.y + cy, c.z + N.z * sn);
      }
    }
    pos.needsUpdate = true;
    this.mesh.geometry.computeVertexNormals();
    [[0, A, dA, this.rBig], [1, B, dB, this.rSmall]].forEach(([i, p, d, r]) => {
      const m = this.clamps[i];
      m.position.copy(p).addScaledVector(d, i === 0 ? 0.02 : -0.02);
      m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), d);
      m.scale.setScalar(r * 1.04);
    });
  }
  setOpacity(o) {
    const m = this.mesh.material;
    m.opacity = o; m.transparent = o < 0.999;
    this.group.visible = o > 0.01;
  }
}

/* ---------- the part ---------- */

export function buildCvJoint() {
  const group = new THREE.Group();
  group.name = "cv-joint";
  const clip = new THREE.Plane(new THREE.Vector3(0, 0, -1), 6);
  const ghostMats = [];                                   // faded out in "Joint only"
  const ghost = (m) => { ghostMats.push(m); return m; };

  /* materials */
  const matOrange = new THREE.MeshPhysicalMaterial({
    color: ORANGE, metalness: 0.3, roughness: 0.36, clearcoat: 0.6, clearcoatRoughness: 0.25,
    emissive: 0xff4d00, emissiveIntensity: 0, side: THREE.DoubleSide, clippingPlanes: [clip], clipShadows: true,
  });
  const matOrangeInner = new THREE.MeshPhysicalMaterial({
    color: 0xc24a08, metalness: 0.5, roughness: 0.5,
    emissive: 0xff4d00, emissiveIntensity: 0, side: THREE.DoubleSide, clippingPlanes: [clip], clipShadows: true,
  });
  const matSteel = new THREE.MeshStandardMaterial({ color: 0xc9ced4, metalness: 1, roughness: 0.28 });
  const matSteelDark = new THREE.MeshStandardMaterial({ color: 0x8a9098, metalness: 1, roughness: 0.4, flatShading: true });
  const matChrome = new THREE.MeshStandardMaterial({ color: 0xf0f2f4, metalness: 1, roughness: 0.1 });
  const matBrass = new THREE.MeshStandardMaterial({ color: 0xc8a24e, metalness: 0.9, roughness: 0.32, side: THREE.DoubleSide });
  const matKnuckle = ghost(new THREE.MeshStandardMaterial({ color: 0x6f86a6, metalness: 0.55, roughness: 0.42, side: THREE.DoubleSide }));
  const matCaliper = ghost(new THREE.MeshPhysicalMaterial({ color: 0x3f6fb8, metalness: 0.5, roughness: 0.3, clearcoat: 0.8, clearcoatRoughness: 0.2 }));
  const matDisc = ghost(new THREE.MeshStandardMaterial({ color: 0xa3a8af, metalness: 0.95, roughness: 0.4, side: THREE.DoubleSide }));
  const matFlange = ghost(new THREE.MeshStandardMaterial({ color: 0x7d838b, metalness: 0.95, roughness: 0.38 }));
  const matDark = ghost(new THREE.MeshStandardMaterial({ color: 0x1c1e22, metalness: 0.2, roughness: 0.7 }));
  const matRubber = new THREE.MeshStandardMaterial({ color: 0x1d2025, metalness: 0.05, roughness: 0.62, envMapIntensity: 0.55, side: THREE.DoubleSide });
  const matTripod = new THREE.MeshStandardMaterial({ color: 0x4d535c, metalness: 0.85, roughness: 0.45 });

  const mesh = (geo, mat, parent, pos) => {
    const m = new THREE.Mesh(geo, mat);
    if (pos) m.position.set(...pos);
    parent.add(m);
    return m;
  };

  /* ===== joint: steer pivot at the origin; steerGroup turns about Y ===== */
  const jointRoot = new THREE.Group();
  const steerGroup = new THREE.Group();
  jointRoot.add(steerGroup);

  /* housing (orange): outer shell, inner shell, lip, boot groove */
  const housingSpin = new THREE.Group();
  steerGroup.add(housingSpin);
  const outerPts = [[-0.56, 0.47], ...smoothCurve([[-0.56, 0.47], [-0.5, 0.52], [-0.3, 0.555], [-0.05, 0.55], [0.15, 0.49], [0.28, 0.36], [0.36, 0.22], [0.44, 0.17]]).slice(1)];
  const innerPts = smoothCurve([[-0.56, 0.45], [-0.45, 0.47], [-0.2, 0.495], [0, 0.485], [0.14, 0.42], [0.22, 0.3], [0.26, 0.0]]);
  mesh(latheX(outerPts, 72, false), matOrange, housingSpin);
  mesh(latheX(innerPts, 72, false), matOrangeInner, housingSpin);
  mesh(latheX([[-0.56, 0.45], [-0.56, 0.47]], 72, false), matOrange, housingSpin);
  // six raised ball-track ribs along the bell, so the spin reads
  for (let i = 0; i < 6; i++) {
    const a = (i / 6) * Math.PI * 2;
    const rib = mesh(new THREE.CapsuleGeometry(0.035, 0.42, 4, 10), matOrange, housingSpin);
    rib.rotation.z = Math.PI / 2;
    rib.position.set(-0.08, Math.cos(a) * 0.535, Math.sin(a) * 0.535);
    rib.rotation.x = a;
  }
  // splined stub through the hub, and the bolt-on stub end
  mesh(cylX(0.17, 0.17, 0.3, 1.58, 28), matSteelDark, housingSpin);
  mesh(cylX(0.2, 0.2, 0.34, 0.5, 40), matSteel, housingSpin);

  /* ball cage, six balls, in their own group (it turns half the steering angle) */
  const cageGroup = new THREE.Group();
  const cageSpin = new THREE.Group();
  steerGroup.add(cageGroup); cageGroup.add(cageSpin);
  const ballGeo = new THREE.SphereGeometry(0.1, 28, 20);
  for (let i = 0; i < 6; i++) {
    const a = (i / 6) * Math.PI * 2 + Math.PI / 6;
    mesh(ballGeo, matChrome, cageSpin, [0, Math.cos(a) * 0.36, Math.sin(a) * 0.36]);
    // a bar of the cage between this ball and the next: a strip of a sphere about the X axis
    const seg = new THREE.SphereGeometry(0.405, 14, 8, a + 0.34, Math.PI / 3 - 0.68, Math.PI / 2 - 0.4, 0.8);
    seg.rotateZ(-Math.PI / 2);
    mesh(seg, matBrass, cageSpin);
  }

  /* glow ring, shock ring (click pulses) */
  const glowMat = new THREE.MeshBasicMaterial({ color: 0xff7a1a, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false });
  const haloMat = glowMat.clone(); haloMat.opacity = 0;
  const shockMat = glowMat.clone();
  const ringGeo = (tube) => new THREE.TorusGeometry(0.66, tube, 14, 112).rotateY(Math.PI / 2);
  const glowRing = mesh(ringGeo(0.028), glowMat, steerGroup, [-0.14, 0, 0]);
  const haloRing = mesh(ringGeo(0.1), haloMat, steerGroup, [-0.14, 0, 0]);
  const shockRing = mesh(ringGeo(0.05), shockMat, steerGroup, [-0.14, 0, 0]);
  [glowRing, haloRing, shockRing].forEach((m) => { m.renderOrder = 5; m.castShadow = false; });

  /* ===== hub: rides along the stub, steers with the joint ===== */
  const hubGroup = new THREE.Group();
  steerGroup.add(hubGroup);

  // knuckle (static): hollow carrier and two arms
  mesh(latheX([[0.4, 0.2], [0.4, 0.52], [1.1, 0.52], [1.1, 0.2]], 64), matKnuckle, hubGroup);
  for (const s of [1, -1]) {
    mesh(slab(0.62, 0.78, 0.34, 0.14), matKnuckle, hubGroup, [0.69, s * 0.78, 0]);
    const ball = mesh(new THREE.CylinderGeometry(0.13, 0.13, 0.5, 24), matDark, hubGroup, [0.69, s * 1.2, 0]);
    ball.rotation.x = Math.PI / 2;
  }
  // steering arm
  mesh(slab(0.9, 0.2, 0.2, 0.06), matKnuckle, hubGroup, [0.7, -0.15, -0.62]);

  // caliper (static), straddling the top of the disc
  mesh(slab(0.14, 0.62, 0.9, 0.06), matCaliper, hubGroup, [1.09, 1.02, 0]);
  mesh(slab(0.14, 0.62, 0.9, 0.06), matCaliper, hubGroup, [1.47, 1.02, 0]);
  mesh(slab(0.52, 0.2, 0.9, 0.06), matCaliper, hubGroup, [1.28, 1.3, 0]);
  const nipple = mesh(new THREE.CylinderGeometry(0.035, 0.05, 0.14, 16), matSteel, hubGroup, [1.28, 1.47, 0.18]);
  nipple.castShadow = true;

  // disc, flange, studs (spin)
  const hubSpin = new THREE.Group();
  hubGroup.add(hubSpin);
  const discPts = [[1.52, 0.2], [1.52, 0.62], [1.4, 0.64], [1.38, 0.76], [1.38, 1.15], [1.18, 1.15], [1.18, 0.76], [1.3, 0.57], [1.44, 0.57], [1.44, 0.2]];
  mesh(latheX(discPts, 96), matDisc, hubSpin);
  const holeMat = matDark;
  const holeGeo = new THREE.CircleGeometry(0.05, 20);
  const holes = new THREE.InstancedMesh(holeGeo, holeMat, 36);
  const tmp = new THREE.Object3D();
  for (let i = 0; i < 36; i++) {
    const face = i < 18 ? 1.381 : 1.179, a = ((i % 18) / 18) * Math.PI * 2;
    tmp.position.set(face, Math.cos(a) * 0.95, Math.sin(a) * 0.95);
    tmp.rotation.set(0, face > 1.3 ? Math.PI / 2 : -Math.PI / 2, 0);
    tmp.updateMatrix(); holes.setMatrixAt(i, tmp.matrix);
  }
  hubSpin.add(holes);
  for (const [r0, r1] of [[0.82, 0.835], [0.99, 1.0], [1.07, 1.09]]) {
    const ringG = new THREE.RingGeometry(r0, r1, 96).rotateY(Math.PI / 2).translate(1.3815, 0, 0);
    mesh(ringG, new THREE.MeshBasicMaterial({ color: 0x2a2d31, transparent: true, opacity: 0.35 }), hubSpin);
  }
  mesh(cylX(0.5, 0.5, 1.52, 1.66, 48), matFlange, hubSpin);
  mesh(cylX(0.3, 0.3, 1.66, 1.78, 6), matSteel, hubSpin);
  for (let i = 0; i < 5; i++) {
    const a = (i / 5) * Math.PI * 2;
    mesh(cylX(0.045, 0.045, 1.5, 1.92, 12), matChrome, hubSpin, [0, Math.cos(a) * 0.38, Math.sin(a) * 0.38]);
    mesh(cylX(0.075, 0.075, 1.86, 1.94, 6), matSteel, hubSpin, [0, Math.cos(a) * 0.38, Math.sin(a) * 0.38]);
  }

  /* ===== shaft: bar with balance weight, race on the tip ===== */
  const shaftRoot = new THREE.Group();
  const shaftSpin = new THREE.Group();
  shaftRoot.add(shaftSpin);
  mesh(cylX(0.115, 0.115, -3.9, -0.15, 8), matSteelDark, shaftSpin);
  mesh(cylX(0.14, 0.14, -4.1, -3.8, 20), matSteel, shaftSpin);
  mesh(new THREE.SphereGeometry(0.27, 40, 28), matSteel, shaftSpin, [0, 0, 0]);       // inner race
  mesh(cylX(0.15, 0.15, -1.78, -1.7, 24), matSteel, shaftSpin);
  mesh(cylX(0.15, 0.15, -2.3, -2.22, 24), matSteel, shaftSpin);
  mesh(slab(0.26, 0.08, 0.18, 0.02), matSteel, shaftSpin, [-2.0, 0.15, 0]);

  /* ===== inner joint: tripod housing on the diff side ===== */
  const innerRoot = new THREE.Group();
  const innerSpin = new THREE.Group();
  innerRoot.add(innerSpin);
  mesh(latheX([[-4.75, 0.0], [-4.75, 0.56], [-4.62, 0.56], [-4.6, 0.44], [-4.5, 0.47], [-3.95, 0.5], [-3.85, 0.45], [-3.85, 0.0]], 64), matTripod, innerSpin);
  for (let i = 0; i < 3; i++) {
    const a = (i / 3) * Math.PI * 2;
    const lobe = mesh(new THREE.CapsuleGeometry(0.1, 0.5, 4, 12), matTripod, innerSpin);
    lobe.rotation.z = Math.PI / 2;
    lobe.position.set(-4.2, Math.cos(a) * 0.47, Math.sin(a) * 0.47);
    lobe.rotation.x = a;
  }
  for (let i = 0; i < 6; i++) {
    const a = (i / 6) * Math.PI * 2;
    mesh(cylX(0.05, 0.05, -4.84, -4.74, 6), matSteel, innerSpin, [0, Math.cos(a) * 0.44, Math.sin(a) * 0.44]);
  }

  /* ===== boots ===== */
  const bootOuter = new Boot({ rBig: 0.57, rSmall: 0.15, ribs: 9, material: matRubber });
  const bootInner = new Boot({ rBig: 0.53, rSmall: 0.15, ribs: 9, material: matRubber.clone() });
  bootInner.clampMat = bootOuter.clampMat;
  const bootGroup = new THREE.Group();
  bootGroup.add(bootOuter.group, bootInner.group);

  group.add(jointRoot, shaftRoot, innerRoot, bootGroup);

  /* soft contact shadow on the card: a ground that only shows shadows */
  const groundY = -1.5;
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(40, 20), new THREE.ShadowMaterial({ opacity: 0.16 }));
  ground.rotation.x = -Math.PI / 2; ground.position.set(-1.5, groundY, 0); ground.receiveShadow = true;
  group.add(ground);

  group.traverse((o) => { if (o.isMesh && o !== ground && !o.material.isShadowMaterial && o.material !== glowMat && o.material !== haloMat && o.material !== shockMat) { o.castShadow = true; } });
  group.traverse((o) => { if (o.isMesh && o !== ground) o.receiveShadow = o.material !== glowMat; });
  [glowRing, haloRing, shockRing].forEach((m) => { m.castShadow = false; m.receiveShadow = false; });

  /* ---------- per-frame ---------- */
  const A = new THREE.Vector3(), B = new THREE.Vector3(), dA = new THREE.Vector3(), dB = new THREE.Vector3(), tmpV = new THREE.Vector3();
  const pivotW = new THREE.Vector3(), nrm = new THREE.Vector3();
  const ghostFix = (o) => { const on = o > 0.002; ghostMats.forEach((m) => { m.opacity = 1 - 0.9 * o; m.transparent = on; m.depthWrite = o < 0.5; }); };

  function apply(s, ctx) {
    const x = s.explode;
    const eHub = smooth(x / 0.75), eJoint = smooth(x / 0.9), eShaft = smooth((x - 0.1) / 0.9), eInner = smooth((x - 0.22) / 0.78);
    jointRoot.position.x = 1.0 * eJoint;
    hubGroup.position.x = 1.75 * eHub;
    shaftRoot.position.x = -1.25 * eShaft;
    innerRoot.position.x = -2.55 * eInner;

    const rad = s.steer * DEG;
    steerGroup.rotation.y = -rad;
    cageGroup.rotation.y = rad / 2;
    const spin = ctx.spin;
    housingSpin.rotation.x = spin; hubSpin.rotation.x = spin; cageSpin.rotation.x = spin;
    shaftSpin.rotation.x = spin; innerSpin.rotation.x = spin;

    group.updateMatrixWorld(true);

    // boots follow the moving ends
    steerGroup.localToWorld(A.set(-0.46, 0, 0));
    steerGroup.localToWorld(pivotW.set(0, 0, 0));
    dA.copy(A).sub(pivotW).normalize();
    B.set(shaftRoot.position.x - 1.4, 0, 0); dB.set(-1, 0, 0);
    bootOuter.update(A, dA, B, dB);
    A.set(innerRoot.position.x - 3.95, 0, 0); dA.set(1, 0, 0);
    B.set(shaftRoot.position.x - 3.0, 0, 0); dB.set(1, 0, 0);
    bootInner.update(A, dA, B, dB);
    bootOuter.setOpacity(s.boot); bootInner.setOpacity(s.boot);
    bootGroup.visible = s.boot > 0.01;

    ghostFix(s.ghost);

    // cutaway plane through the housing axis; sweeps in from the camera side
    nrm.set(0, 0, -1).applyQuaternion(steerGroup.quaternion).normalize();
    clip.normal.copy(nrm);
    clip.constant = -nrm.dot(pivotW) + (1 - s.cutaway) * 4;

    // glow and pulses
    const beat = ctx.reduced ? 0.7 : 0.55 + 0.45 * Math.sin(ctx.time * 3.4);
    glowMat.opacity = s.glow * beat * 0.85;
    haloMat.opacity = s.glow * beat * 0.22;
    const hs = ctx.reduced ? 1 : 1 + 0.05 * Math.sin(ctx.time * 3.4);
    haloRing.scale.set(1, hs, hs); glowRing.scale.set(1, hs * 0.99, hs * 0.99);
    shockMat.opacity = s.pulse * 0.9;
    const sc = ctx.reduced ? 1 : 1 + (1 - s.pulse) * 0.7;
    shockRing.scale.set(1, sc, sc);
    shockRing.visible = s.pulse > 0.01;
    const flash = s.pulse * 1.15 + s.glow * beat * 0.12;
    matOrange.emissiveIntensity = flash; matOrangeInner.emissiveIntensity = flash;
  }

  const anchorLocal = new THREE.Vector3(-0.12, 0.56, 0);
  function anchor(out) { return steerGroup.localToWorld(out.copy(anchorLocal)); }

  /* ---------- views: what each tab does ---------- */
  const RESET = { explode: 0, steer: 0, boot: 1, cutaway: 0, ghost: 0, glow: 0 };
  const cam = (target, theta, phi, radius) => ({ target, theta, phi, radius });

  const views = {
    auto: {
      label: "Auto",
      caption: "The hub steers while the shaft keeps turning. The flexible boot covers the joint at the wheel end.",
      state: { ...RESET },
      camera: cam([-1.35, 0, 0], 0.5, 1.3, 13.2),
      sway: true,
      // a loop: [seconds into the loop, state to ease to, seconds the move takes]
      loop: 17,
      cues: [
        [0.6, { steer: 27 }, 2.6],
        [5.0, { steer: 0 }, 2.4],
        [7.4, { explode: 1 }, 2.6],
        [11.4, { explode: 0 }, 2.6],
      ],
    },
    separated: {
      label: "Separated",
      caption: "Pulled apart along the axle: hub, outer joint, shaft and inner joint. The orange outer joint is the part that clicks.",
      state: { ...RESET, explode: 1 },
      camera: cam([-1.45, 0, 0], 0.32, 1.32, 16.5),
    },
    assembled: {
      label: "Assembled",
      caption: "Fitted together. The hub turns to steer while the shaft spins, so the joint at the wheel end has to bend and turn at once.",
      state: { ...RESET, steer: 27 },
      camera: cam([-1.2, 0, 0], 0.5, 1.3, 11.5),
    },
    joint: {
      label: "Joint only",
      caption: "Cutaway of the outer joint: six balls run in tracks between the inner race and the housing, held by the cage. Worn tracks click when the joint turns under load.",
      state: { ...RESET, boot: 0, ghost: 1, cutaway: 1, glow: 1, steer: 14 },
      camera: cam([-0.1, 0, 0.05], -0.5, 1.12, 4.5),
    },
  };

  return {
    id: "cv-joint",
    title: "Outer CV joint",
    subtitle: "Nissan Patrol Y61 · wheel end of the front axle",
    group, views, order: ["auto", "separated", "assembled", "joint"],
    defaultView: "auto",
    channels: { ...RESET, pulse: 0 },
    maxSteer: 27,
    apply, anchor,
    callout: "replace this",
    dispose() {
      group.traverse((o) => {
        if (o.geometry) o.geometry.dispose();
        if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => m.dispose());
      });
    },
  };
}
