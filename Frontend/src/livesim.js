import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import * as SkeletonUtils from 'three/examples/jsm/utils/SkeletonUtils.js';

// Live JuPedSim layer. Use the character library shipped with the JuPedSim web image.
const $ = (id) => document.getElementById(id);
const AX = new THREE.Vector3(1, 0, 0);
const AY = new THREE.Vector3(0, 1, 0);
const AZ = new THREE.Vector3(0, 0, 1);
const qx = (a) => new THREE.Quaternion().setFromAxisAngle(AX, a);
const qy = (a) => new THREE.Quaternion().setFromAxisAngle(AY, a);
const qz = (a) => new THREE.Quaternion().setFromAxisAngle(AZ, a);
const angDiff = (a, b) => { let d = (b - a) % (2 * Math.PI); if (d > Math.PI) d -= 2 * Math.PI; if (d < -Math.PI) d += 2 * Math.PI; return d; };
const WALK_BONES = ['LeftUpLeg', 'LeftLeg', 'LeftFoot', 'LeftToeBase', 'RightUpLeg', 'RightLeg', 'RightFoot', 'RightToeBase', 'LeftArm', 'LeftForeArm', 'LeftHand', 'RightArm', 'RightForeArm', 'RightHand'];
const DEFAULT_CHARACTERS = ['Amara.glb', 'Anna.glb', 'Ben.glb', 'Clara.glb', 'Emma.glb', 'Frank.glb', 'Gary.glb', 'Helen.glb', 'Hiro.glb', 'Jun.glb', 'Kofi.glb', 'Lena.glb', 'Leo.glb', 'Lucia.glb', 'Malik.glb', 'Mei.glb', 'Nora.glb', 'Omar.glb', 'Priya.glb', 'Raj.glb', 'Rosa.glb', 'Ruth.glb', 'Sami.glb', 'Sofia.glb', 'Tom.glb', 'Walter.glb'];

export function liveVisibleInView(view, running) { return !!running && (view === '3d' || view === 'sim' || view === 'cams'); }
export function frameDeltaSeconds(now, last) { return Math.max(0, Math.min(0.1, (now - last) / 1000)); }


// ---------------------------------------------------------------------------------------------------------------
// Baked JuPedSim Web walking clips (Name.anim.json + Name.anim.bin). The .bin holds, for every frame and each of the
// 24 joints, a 3x4 SKINNING matrix (verified: pose world = S * bind world gives rigid bones). At load time we turn
// those into local bone rotations, then every person just plays idle / walk / fast on the real skeleton.
// ---------------------------------------------------------------------------------------------------------------
function buildClipSet(meta, buffer, template) {
  const [F, J] = meta.shape, data = new Float32Array(buffer);
  if (data.length !== F * J * 12) throw new Error('animation file has an unexpected size');
  template.updateMatrixWorld(true);
  const bones = {}; template.traverse((o) => { if (o.isBone) bones[o.name] = o; });
  const names = meta.joints; if (names.some((n) => !bones[n])) throw new Error('animation joints do not match the character skeleton');
  const Wb = names.map((n) => bones[n].matrixWorld.clone());
  const parentIdx = names.map((n) => names.indexOf(bones[n].parent?.name));
  const rootInv = bones[names[0]].parent.matrixWorld.clone().invert();
  const quats = new Float32Array(F * J * 4), hips = new Float32Array(F * 3);
  const S = new THREE.Matrix4(), L = new THREE.Matrix4(), pos = new THREE.Vector3(), q = new THREE.Quaternion(), sc = new THREE.Vector3();
  const Wp = names.map(() => new THREE.Matrix4()), Wi = names.map(() => new THREE.Matrix4());
  for (let f = 0; f < F; f++) {
    for (let j = 0; j < J; j++) {
      const o = (f * J + j) * 12;
      S.set(data[o], data[o + 1], data[o + 2], data[o + 3], data[o + 4], data[o + 5], data[o + 6], data[o + 7], data[o + 8], data[o + 9], data[o + 10], data[o + 11], 0, 0, 0, 1);
      Wp[j].multiplyMatrices(S, Wb[j]); Wi[j].copy(Wp[j]).invert();
    }
    for (let j = 0; j < J; j++) {
      L.multiplyMatrices(parentIdx[j] >= 0 ? Wi[parentIdx[j]] : rootInv, Wp[j]);
      L.decompose(pos, q, sc); q.toArray(quats, (f * J + j) * 4);
      if (j === 0) pos.toArray(hips, f * 3);
    }
  }
  return { names, J, quats, hips, clips: meta.clips };
}

const _qa = new THREE.Quaternion(), _qb = new THREE.Quaternion(), _qc = new THREE.Quaternion(), _qd = new THREE.Quaternion();
function clipFrames(set, name, t) {
  const c = set.clips[name] || set.clips.idle, pos = (((t % c.duration) + c.duration) % c.duration) * c.fps, i = Math.floor(pos) % c.frames;
  return { f0: c.start + i, f1: c.start + ((i + 1) % c.frames), a: pos - Math.floor(pos) };
}
// pose the 24 bones: one clip, or a blend of two (w = weight of clip B)
function poseFromClips(set, boneList, nameA, tA, nameB, tB, w) {
  const A = clipFrames(set, nameA, tA), B = nameB ? clipFrames(set, nameB, tB) : null, J = set.J;
  for (let j = 0; j < J; j++) {
    _qa.fromArray(set.quats, (A.f0 * J + j) * 4); _qb.fromArray(set.quats, (A.f1 * J + j) * 4); _qa.slerp(_qb, A.a);
    if (B) { _qc.fromArray(set.quats, (B.f0 * J + j) * 4); _qd.fromArray(set.quats, (B.f1 * J + j) * 4); _qc.slerp(_qd, B.a); _qa.slerp(_qc, w); }
    boneList[j].quaternion.copy(_qa);
  }
  const h = boneList[0], hv = set.hips;
  const ax = hv[A.f0 * 3] + (hv[A.f1 * 3] - hv[A.f0 * 3]) * A.a, ay = hv[A.f0 * 3 + 1] + (hv[A.f1 * 3 + 1] - hv[A.f0 * 3 + 1]) * A.a, az = hv[A.f0 * 3 + 2] + (hv[A.f1 * 3 + 2] - hv[A.f0 * 3 + 2]) * A.a;
  if (!B) { h.position.set(ax, ay, az); return; }
  const bx = hv[B.f0 * 3] + (hv[B.f1 * 3] - hv[B.f0 * 3]) * B.a, by = hv[B.f0 * 3 + 1] + (hv[B.f1 * 3 + 1] - hv[B.f0 * 3 + 1]) * B.a, bz = hv[B.f0 * 3 + 2] + (hv[B.f1 * 3 + 2] - hv[B.f0 * 3 + 2]) * B.a;
  h.position.set(ax + (bx - ax) * w, ay + (by - ay) * w, az + (bz - az) * w);
}

// Walk cycle for a Mixamo-style skeleton. All swings are about the character's side axis (X); the character faces +Z.
export class Rig {
  constructor(root) {
    root.updateMatrixWorld(true); this.b = {}; root.traverse((o) => { if (o.isBone) this.b[o.name] = o; });
    const inv = root.getWorldQuaternion(new THREE.Quaternion()).invert(); this.rest = {}; this.restPosition = {};
    for (const [n, bone] of Object.entries(this.b)) {
      this.rest[n] = inv.clone().multiply(bone.getWorldQuaternion(new THREE.Quaternion()));
      this.restPosition[n] = bone.position.clone();
    }
    this.ok = WALK_BONES.every((n) => this.b[n]); this.root = root;
  }
  pose(phase, k) {
    if (!this.ok) return; const cur = {};
    const set = (name, rotations) => {
      const q = new THREE.Quaternion();
      for (const [axis, angle] of rotations) q.multiply((axis === 'y' ? qy(angle) : axis === 'z' ? qz(angle) : qx(angle)));
      q.multiply(this.rest[name]); cur[name] = q;
      const par = this.b[name].parent, pq = (par && (cur[par.name] || this.rest[par.name])) || new THREE.Quaternion();
      this.b[name].quaternion.copy(pq.clone().invert().multiply(q));
    };
    for (const [side, off, sign] of [['Left', 0, -1], ['Right', Math.PI, 1]]) {
      const ph = phase + off, stride = 0.29 * Math.sin(ph) * k;
      const knee = 0.38 * Math.max(0, Math.cos(ph)) * k;
      const foot = -0.12 * Math.sin(ph) * k - knee * 0.3;
      const armSwing = -0.22 * Math.sin(ph) * k;
      set(`${side}UpLeg`, [['x', stride]]);
      set(`${side}Leg`, [['x', stride + knee]]);
      set(`${side}Foot`, [['x', foot]]);
      set(`${side}ToeBase`, [['x', Math.max(0, -Math.cos(ph)) * 0.09 * k]]);
      set(`${side}Shoulder`, [['z', sign * 0.12 * k], ['x', armSwing * 0.2]]);
      set(`${side}Arm`, [['z', sign * 0.1 * k], ['x', armSwing]]);
      set(`${side}ForeArm`, [['x', 0.18 * k + armSwing * 0.18]]);
      set(`${side}Hand`, [['x', armSwing * 0.08]]);
    }
    const hips = this.b.Hips;
    // Walking is a small weight shift, not a jump. The old 1.4 m pelvis
    // excursion lifted the whole rig once per step and read as repeated hops.
    if (hips) hips.position.y = this.restPosition.Hips.y + 0.012 * (1 - Math.cos(phase * 2)) * k;
    if (this.b.Spine1) set('Spine1', [['y', Math.sin(phase) * 0.018 * k]]);
    if (this.b.Neck) set('Neck', [['x', Math.sin(phase * 2) * 0.012 * k]]);
  }
}

const HILITE_COLORS = [0xff45ad, 0x2fb8ff, 0xffb02e, 0x8c70ff, 0x1fd18a, 0xff5a3c, 0x00c2c7, 0xc6d62a, 0xe05cff, 0x7a8cff, 0xff8fb1, 0x66d94e];
export class LiveSim {
  constructor(viewer, { onSelect = () => {}, onUpdate = () => {}, floorElevations = {} } = {}) {
    this.v = viewer; this.group = new THREE.Group(); this.group.visible = false; viewer.scene.add(this.group);
    this.densityGroup = new THREE.Group(); this.densityGroup.visible = false; this.densityGroup.userData.captureIgnore = true; viewer.scene.add(this.densityGroup);
    this.heatmapOn = false; this.heatGeometry = new THREE.PlaneGeometry(3.2, 3.2);
    const cv = document.createElement('canvas'); cv.width = cv.height = 128;
    const ctx = cv.getContext('2d'), gradient = ctx.createRadialGradient(64, 64, 2, 64, 64, 64);
    gradient.addColorStop(0, 'rgba(255,35,20,.58)'); gradient.addColorStop(.32, 'rgba(255,190,0,.38)');
    gradient.addColorStop(.68, 'rgba(80,230,45,.25)'); gradient.addColorStop(1, 'rgba(0,180,255,0)');
    ctx.fillStyle = gradient; ctx.fillRect(0, 0, 128, 128);
    const texture = new THREE.CanvasTexture(cv); texture.colorSpace = THREE.SRGBColorSpace;
    this.heatMaterial = new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending });
    this.onSelect = onSelect; this.onUpdate = onUpdate; this.floorElevations = floorElevations; this.lastUiUpdate = 0;
    this.people = new Map(); this.active = false; this.running = false; this.es = null; this.templates = new Map(); this.templatePromises = new Map(); this.clipSets = new Map(); this.clipPromises = new Map(); this.clipWarned = false;
    this.characterFiles = DEFAULT_CHARACTERS;
    this.loader = new GLTFLoader(); this.lastFrameAt = 0; this.t = 0; this.run = null; this.runId = null;
    this.speedFactor = 1; this.speedWindowAt = null; this.speedWindowT = null; this.fps = 0; this.fpsAt = 0; this.fpsFrames = 0;
    this.shadowAutoUpdate = null;
    this.loopStarted = false; this.selectedIdx = null; this.selected = new Map(); this.colorRings = new Map(); this.replayRun = null; this.replayLoop = true;
  }

  async start(n = 30, speed = 0.7) {
    this.replayRun = null; this.replayLoop = true;
    const rp = new URLSearchParams(location.search).get('replay');
    if (rp) { this.running = true; this.runId = Number(rp); this.connect(); return { run_id: Number(rp), agents: 0, engine: 'replay', topology: {} }; }
    const r = await fetch(`/api/sim/start?agents=${n}&speed=${encodeURIComponent(speed)}`, { method: 'POST' });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `start failed (${r.status})`);
    const info = await r.json(); this.running = true; this.runId = info.run_id; this.connect(); return info;
  }
  async stop() {
    await fetch('/api/sim/stop', { method: 'POST' }).catch((e) => this.setStatus(`Stop request failed: ${e.message}`));
    {
      this.replayRun = null; this.replayLoop = true; this.running = false; this.disconnect(); this.group.visible = false; this.clear(); this.run = null; this.t = 0;
      $('simHud').hidden = true;
      if (!$('simStatus')?.textContent.startsWith('Stop request failed:')) this.setStatus('Stopped'); this.updateMetrics();
    }
  }
  setStatus(t) { const e = $('simStatus'); if (e) e.textContent = t; }
  updateMetrics() {
    const e = $('simMetrics'); if (!e) return;
    const t = Math.max(0, this.t), clock = `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`;
    e.textContent = `t ${clock} · ${this.speedFactor.toFixed(2)}× · ${this.fps || 0} FPS`;
  }

  connect() {
    if (this.es) return; const rp = this.replayRun ?? new URLSearchParams(location.search).get('replay');
    this.es = new EventSource(rp ? `/api/sim/replay_stream?run_id=${encodeURIComponent(rp)}${this.replayLoop ? '' : '&loop=0'}` : '/api/sim/stream');
    this.es.addEventListener('hello', (e) => this.onHello(JSON.parse(e.data)));
    this.es.onmessage = (e) => this.onFrame(JSON.parse(e.data));
    this.es.onerror = () => this.setStatus('Stream interrupted; reconnecting…');
  }
  disconnect() { this.es?.close(); this.es = null; }
  // play a stored run (for example the evacuation run) instead of the live stream; highlights are kept
  playReplay(runId, { loop = true } = {}) {
    this.disconnect(); this.replayRun = Number(runId); this.replayLoop = loop; this.running = true; this.runId = Number(runId); this.connect();
  }
  restartReplay() { if (this.replayRun != null) this.playReplay(this.replayRun, { loop: this.replayLoop }); }
  show(on) {
    this.active = on; this.group.visible = on && this.running;
    this.densityGroup.visible = this.heatmapOn && on && this.running;
    $('simHud').hidden = !this.running;
    if (this.running) {
      // The backend run and its event stream outlive view changes. Only the 3D
      // group is hidden when the user is looking at a 2D/validation screen.
      this.connect();
      if (!this.loopStarted) { this.loopStarted = true; requestAnimationFrame(this.loop); }
      this.last = performance.now(); this.fpsAt = this.last; this.fpsFrames = 0;
      if (on && this.shadowAutoUpdate == null) { this.shadowAutoUpdate = this.v.renderer.shadowMap.autoUpdate; this.v.renderer.shadowMap.autoUpdate = false; }
      if (!on && this.shadowAutoUpdate != null) { this.v.renderer.shadowMap.autoUpdate = this.shadowAutoUpdate; this.shadowAutoUpdate = null; }
    } else {
      this.disconnect();
      if (this.shadowAutoUpdate != null) { this.v.renderer.shadowMap.autoUpdate = this.shadowAutoUpdate; this.shadowAutoUpdate = null; }
    }
  }

  clear() {
    this.clearSelection(true);
    this.people.clear(); for (const o of [...this.group.children]) this.group.remove(o);
    for (const o of [...this.densityGroup.children]) this.densityGroup.remove(o);
  }
  makeHeatMesh() {
    const mesh = new THREE.Mesh(this.heatGeometry, this.heatMaterial); mesh.rotation.x = -Math.PI / 2; mesh.userData.noPick = true; mesh.renderOrder = 1;
    this.densityGroup.add(mesh); return mesh;
  }
  setHeatmap(on) { this.heatmapOn = !!on; this.densityGroup.visible = this.heatmapOn && this.active && this.running; this.v.dirty = true; }
  async onHello(h) {
    await this.loadCharacterFiles();
    const keepSel = new Map(this.selected); this.colorRings.clear();
    this.clear(); this.run = h; this.runId = h.run_id; this.running = true; this.t = 0;
    this.speedFactor = Number(h.speed_factor) > 0 ? Number(h.speed_factor) : 1; this.speedWindowAt = this.speedWindowT = null;
    this.setStatus(`${h.people.length} people · JuPedSim ${h.engine} · run #${h.run_id}`);
    for (const q of h.people) {
      const p = { idx: q.idx, personId: `sim:${h.run_id}:${q.idx}`, name: q.name || `Person ${q.idx + 1}`, room: q.room, roomName: q.room_name, character: q.character,
        floor: q.floor, z: q.z, x: q.x, y: q.y, sx: q.x, sy: q.y, tx: q.x, ty: q.y,
        character: this.safeCharacter(q.character) || this.characterFiles[q.idx % this.characterFiles.length],
        yaw: 0, syaw: 0, tyaw: 0, state: 0, activity: 'idle', phase: Math.random() * 6.28,
        k: 0, fig: new THREE.Group(), rig: null, speed: 0, ready: false, sampleAt: performance.now(), sampleMs: 100 };
      p.fig.userData.livePerson = p;
      p.heatMesh = this.makeHeatMesh();
      p.fig.visible = false; this.group.add(p.fig); this.people.set(q.idx, p); this.build(p);
    }
    for (const [i, col] of keepSel) if (this.people.has(i)) this.addSelection(i, col);
    this.apply(0, performance.now()); this.onUpdate([...this.people.values()]); this.updateMetrics();
  }

  async loadReplayFrame(snapshot) {
    if (!snapshot || !Number.isFinite(Number(snapshot.t)) || !Array.isArray(snapshot.people)) throw new Error('invalid replay snapshot');
    await this.loadCharacterFiles();
    const now = performance.now(), nextIds = new Set(snapshot.people.map((p) => p.person_id));
    if (this.runId !== snapshot.run_id || this.people.size !== nextIds.size || [...this.people.values()].some((p) => !nextIds.has(p.personId))) {
      this.clear(); this.runId = snapshot.run_id; this.people = new Map();
      const builds = [];
      for (const q of snapshot.people) {
        const idx = Number.isInteger(q.idx) ? q.idx : Number(q.person_id.split(':').at(-1));
        const p = { idx, personId: q.person_id, runId: snapshot.run_id, floor: q.floor, z: Number(q.z) || 0,
          character: this.safeCharacter(q.character) || this.characterFiles[idx % this.characterFiles.length],
          x: q.x, y: q.y, sx: q.x, sy: q.y, tx: q.x, ty: q.y,
          yaw: q.heading || 0, syaw: q.heading || 0, tyaw: q.heading || 0,
          state: q.state === 'walking' ? 0 : 1, activity: q.activity || 'idle', phase: (idx * 2.399 + snapshot.t) % 6.28,
          k: (q.activity === 'walk' || q.activity === 'evacuating') ? 1 : 0, fig: new THREE.Group(), rig: null, speed: Number(q.speed) || 0,
          ready: false, sampleAt: now, sampleMs: 100, replay: true };
        p.fig.userData.livePerson = p;
        p.heatMesh = this.makeHeatMesh();
        p.fig.visible = true; this.group.add(p.fig); this.people.set(idx, p); builds.push(this.build(p));
      }
    this.group.visible = this.active; this.running = true;
      await Promise.all(builds);
      if ([...this.people.values()].some((p) => !p.ready)) throw new Error('one or more human models failed to load for replay');
    }
    this.group.visible = true; this.active = true; this.running = true; this.t = Number(snapshot.t);
    for (const q of snapshot.people) {
      const p = this.people.get(Number.isInteger(q.idx) ? q.idx : Number(q.person_id.split(':').at(-1)));
      if (!p) continue;
      p.personId = q.person_id; p.x = p.sx = p.tx = Number(q.x); p.y = p.sy = p.ty = Number(q.y);
      p.yaw = p.syaw = p.tyaw = Number(q.heading) || 0; p.z = Number(q.z) || 0;
      p.speed = Number(q.speed) || 0; p.activity = q.activity || 'idle'; p.state = q.state === 'walking' ? 0 : 1;
      p.k = (p.activity === 'walk' || p.activity === 'evacuating') ? 1 : 0; p.phase = (p.idx * 2.399 + this.t * 2 * Math.PI * (1.15 + Math.max(0, p.speed - 0.55) * 0.55)) % 6.28;
      p.sampleAt = now; p.sampleMs = 100;
      p.fig.visible = p.ready;
      if (p.heatMesh) p.heatMesh.visible = this.heatmapOn;
    }
    this.apply(0, now); this.updateMetrics();
  }
  safeCharacter(file) {
    return typeof file === 'string' && /^[A-Za-z0-9_-]+\.glb$/i.test(file) ? file : null;
  }
  async loadCharacterFiles() {
    if (this.charactersLoaded) return;
    this.charactersLoaded = true;
    try {
      const response = await fetch('/api/characters');
      if (response.ok) {
        const result = await response.json();
        const files = (result.files || []).map((file) => this.safeCharacter(file)).filter(Boolean);
        if (files.length) this.characterFiles = files;
      }
    } catch (error) { console.warn('Using bundled character list:', error); }
  }
  async characterTemplate(file) {
    const character = this.safeCharacter(file) || 'Emma.glb';
    if (this.templates.has(character)) return this.templates.get(character);
    if (!this.templatePromises.has(character)) {
      this.templatePromises.set(character, this.loader.loadAsync(`/agents3d/${encodeURIComponent(character)}`).then((g) => {
        this.templates.set(character, g.scene); return g.scene;
      }).catch((error) => {
        this.templatePromises.delete(character);
        if (character !== 'Emma.glb') return this.characterTemplate('Emma.glb');
        throw error;
      }));
    }
    return this.templatePromises.get(character);
  }
  async characterClips(file, template) {
    const character = this.safeCharacter(file) || 'Emma.glb';
    if (this.clipSets.has(character)) return this.clipSets.get(character);
    if (!this.clipPromises.has(character)) {
      const base = encodeURIComponent(character.replace(/\.glb$/i, ''));
      this.clipPromises.set(character, Promise.all([
        fetch(`/agents3d/${base}.anim.json`).then((r) => { if (!r.ok) throw new Error(`anim.json ${r.status}`); return r.json(); }),
        fetch(`/agents3d/${base}.anim.bin`).then((r) => { if (!r.ok) throw new Error(`anim.bin ${r.status}`); return r.arrayBuffer(); }),
      ]).then(([meta, buf]) => { const set = buildClipSet(meta, buf, template); this.clipSets.set(character, set); return set; })
        .catch((error) => {
          if (!this.clipWarned) { this.clipWarned = true; console.warn('Baked walking clips unavailable, using the simple procedural walk:', error); }
          this.clipSets.set(character, null); return null;
        }));
    }
    return this.clipPromises.get(character);
  }
  async build(p) {
    try {
      const template = await this.characterTemplate(p.character);
      const node = SkeletonUtils.clone(template);
      node.traverse((o) => { if (o.isMesh) { o.castShadow = false; o.frustumCulled = true; } });
      node.updateMatrixWorld(true);
      const bounds = new THREE.Box3().setFromObject(node), height = bounds.max.y - bounds.min.y;
      if (height > 0.2) {
        const targetHeight = 1.64 + ((p.idx * 13) % 7) * 0.025, scale = targetHeight / height;
        node.scale.multiplyScalar(scale); node.position.y -= bounds.min.y * scale;
      }
      p.rig = new Rig(node); p.scale = 1;
      const clips = await this.characterClips(p.character, template);
      if (clips) {
        const byName = {}; node.traverse((o) => { if (o.isBone) byName[o.name] = o; });
        if (clips.names.every((n) => byName[n])) { p.clips = clips; p.boneList = clips.names.map((n) => byName[n]); }
        p.idleT = (p.idx * 0.77) % 3; p.walkT = (p.idx * 0.37) % 1;
      }
      p.fig.add(node); p.ready = true; p.fig.visible = this.group.visible;
    } catch (e) {
      console.error(`${p.character || 'Human model'} failed to load.`, e);
      this.setStatus(`Could not load ${p.character || 'human model'}: ${e.message}`);
    }
  }

  pickPerson(ndc, camera) {
    if (!this.active || !this.running || !this.group.visible) return false;
    this.v.raycaster.setFromCamera(ndc, camera);
    const hit = this.v.raycaster.intersectObjects([...this.people.values()].map((p) => p.fig), true)[0];
    if (!hit) return false;
    let node = hit.object;
    while (node && !node.userData.livePerson) node = node.parent;
    const p = node?.userData.livePerson;
    if (!p) return false;
    this.toggleSelect(p.idx);
    return true;
  }
  selectByIndex(idx) {
    const p = this.people.get(Number(idx)); if (!p) return false;
    this.toggleSelect(p.idx); return true;
  }
  // multi-select: click adds a person to the highlighted set, click again removes
  toggleSelect(idx) {
    idx = Number(idx); const p = this.people.get(idx); if (!p) return;
    if (this.selected.has(idx)) this.removeSelection(idx); else this.addSelection(idx);
    this.onSelect({ ...p, t: this.t, selected: this.selected.has(idx), color: this.selected.get(idx) ?? null });
  }
  selectPerson(idx) { if (idx == null) this.clearSelection(); else this.addSelection(idx); }
  _nextColor() {
    const used = new Set(this.selected.values());
    return HILITE_COLORS.find((c) => !used.has(c)) ?? HILITE_COLORS[this.selected.size % HILITE_COLORS.length];
  }
  _disposeSel(p) {
    const group = p?.selectionGroup; if (!p || !group) return;
    p.fig.remove(group); group.traverse((o) => { o.geometry?.dispose?.();
      if (o.material?.map) o.material.map.dispose();
      if (Array.isArray(o.material)) o.material.forEach((m) => m.dispose()); else o.material?.dispose?.(); });
    p.selectionGroup = null;
    if (p.trailLine) { this.group.remove(p.trailLine); p.trailLine.geometry.dispose(); p.trailLine.material.dispose(); p.trailLine = null; }
  }
  // full route walked so far, drawn behind a selected person in their highlight colour
  _updateTrail(p) {
    const col = p && this.selected.get(p.idx); if (col == null) return;
    const pts = [...(p.trail || []), p.x, p.z + 0.08, -p.y]; if (pts.length < 6) return;
    if (!p.trailLine) {
      p.trailLine = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: col, transparent: true, opacity: 0.95, depthTest: false }));
      p.trailLine.renderOrder = 9; p.trailLine.frustumCulled = false; p.trailLine.userData.noPick = true; p.trailLine.raycast = () => {}; this.group.add(p.trailLine);
    }
    p.trailLine.geometry.dispose(); p.trailLine.geometry = new THREE.BufferGeometry();
    p.trailLine.geometry.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3)); this.v.dirty = true;
  }
  removeSelection(idx) {
    idx = Number(idx); this._disposeSel(this.people.get(idx)); this.selected.delete(idx);
    this.selectedIdx = this.selected.size ? [...this.selected.keys()].pop() : null; this.v.dirty = true;
  }
  clearSelection(silent = false) {
    for (const idx of [...this.selected.keys()]) { this._disposeSel(this.people.get(idx)); }
    this.selected.clear(); this.selectedIdx = null; this.v.dirty = true;
    if (!silent) this.onSelect({ cleared: true });
  }
  addSelection(idx, forcedColor = null) {
    idx = Number(idx); const p = this.people.get(idx); if (!p) return;
    if (this.selected.has(idx)) return;
    const color = forcedColor ?? this._nextColor();
    this.selected.set(idx, color); this.selectedIdx = idx;
    const group = new THREE.Group(); group.userData.noPick = true;
    const R = 0.46, H = 1.35, mat = (o) => new THREE.MeshBasicMaterial({ color, transparent: true, depthWrite: false, side: THREE.DoubleSide, ...o });
    // thick floor ring with a black outline
    const outline = new THREE.Mesh(new THREE.TorusGeometry(0.5, 0.095, 8, 48), new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: 0.9, depthWrite: false }));
    outline.rotation.x = -Math.PI / 2; outline.position.y = 0.03; outline.userData.noPick = true; outline.raycast = () => {}; group.add(outline);
    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.5, 0.06, 8, 48), mat({ opacity: 0.97 }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 0.045; ring.userData.noPick = true; ring.raycast = () => {}; group.add(ring);
    // translucent capsule: open cylinder + dome on top, smooth (no meridian lines)
    const body = new THREE.Mesh(new THREE.CylinderGeometry(R, R, H, 40, 1, true), mat({ opacity: 0.2 }));
    body.position.y = 0.04 + H / 2;
    const dome = new THREE.Mesh(new THREE.SphereGeometry(R, 40, 16, 0, Math.PI * 2, 0, Math.PI / 2), mat({ opacity: 0.2 }));
    dome.position.y = 0.04 + H;
    const rim = new THREE.Mesh(new THREE.TorusGeometry(R, 0.014, 6, 48), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.85, depthWrite: false }));
    rim.rotation.x = -Math.PI / 2; rim.position.y = 0.04 + H;
    for (const m of [body, dome, rim]) { m.renderOrder = 2; m.userData.noPick = true; m.raycast = () => {}; group.add(m); }
    const label = document.createElement('canvas'); label.width = 256; label.height = 72;
    const ctx = label.getContext('2d'); ctx.fillStyle = `#${color.toString(16).padStart(6, '0')}`;
    ctx.beginPath(); ctx.roundRect(8, 8, 240, 56, 24); ctx.fill(); ctx.fillStyle = '#10121b';
    ctx.font = 'bold 38px system-ui,sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(p.name || `P${p.idx + 1}`, 128, 37);
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(label), transparent: true, depthTest: true, depthWrite: false }));
    sprite.position.y = 2.42; sprite.scale.set(0.85, 0.24, 1); sprite.userData.noPick = true; group.add(sprite);
    p.fig.add(group); p.selectionGroup = group; this._updateTrail(p); this.v.dirty = true;
  }
  // coloured disc under every person: map idx -> 0xRRGGBB, or null to remove all discs ("Agent color: none")
  setAgentColors(map) {
    for (const p of this.people.values()) {
      const col = map?.get(p.idx);
      if (col == null) { if (p.colorRing) { p.fig.remove(p.colorRing); p.colorRing.geometry.dispose(); p.colorRing.material.dispose(); p.colorRing = null; } continue; }
      if (!p.colorRing) {
        p.colorRing = new THREE.Mesh(new THREE.RingGeometry(0.26, 0.42, 28), new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: 0.95, side: THREE.DoubleSide, depthWrite: false }));
        p.colorRing.rotation.x = -Math.PI / 2; p.colorRing.position.y = 0.05; p.colorRing.userData.noPick = true; p.fig.add(p.colorRing);
      } else p.colorRing.material.color.setHex(col);
    }
    this.v.dirty = true;
  }
  setTrack(track) {
    if (this.trackLine) { this.group.remove(this.trackLine); this.trackLine.geometry.dispose(); this.trackLine.material.dispose(); this.trackLine = null; }
    if (!Array.isArray(track) || track.length < 2) return;
    const points = track.map((p) => new THREE.Vector3(Number(p.x), (this.floorElevations[p.floor] || 0) + 0.1, -Number(p.y)));
    this.trackLine = new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({ color: 0xe52fbd, depthTest: false }));
    this.trackLine.renderOrder = 10; this.group.add(this.trackLine);
  }

  onFrame(f) {
    const now = performance.now(), dt = this.lastFrameAt ? now - this.lastFrameAt : 100;
    if (this.speedWindowAt == null) {
      this.speedWindowAt = now; this.speedWindowT = f.t;
    } else if (now - this.speedWindowAt >= 1000) {
      const measured = (f.t - this.speedWindowT) * 1000 / (now - this.speedWindowAt);
      this.speedFactor = Math.max(0, Math.min(3, measured));
    }
    this.t = f.t;
    for (const row of f.p) {
      const [idx, x, y, yaw, state, activity, , speed] = row, p = this.people.get(idx); if (!p) continue;
      const floor = row[8], z = Number(row[9]);
      p.sx = p.x; p.sy = p.y; p.sz = p.z; p.syaw = p.yaw; p.tx = x; p.ty = y; p.tz = Number.isFinite(z) ? z : p.z; p.tyaw = yaw;
      if (floor) p.floor = floor;
      const tr = p.trail || (p.trail = []), nz = (Number.isFinite(z) ? z : p.z || 0) + 0.08, nx = Number(x), ny = -Number(y), L = tr.length;
      if (!L || Math.hypot(nx - tr[L - 3], ny - tr[L - 1]) > 0.2) { tr.push(nx, nz, ny); if (tr.length > 36000) tr.splice(0, 6000); }
      p.sampleAt = now; p.sampleMs = Math.max(60, Math.min(250, dt)); p.state = state; p.activity = activity || (state === 0 ? 'walk' : 'idle');
      p.speed = Number.isFinite(speed) ? speed : p.speed;
    }
    this.lastFrameAt = now; this.updateMetrics();
  }

  apply(dt, now) {
    for (const p of this.people.values()) {
      const alpha = Math.max(0, Math.min(1, (now - p.sampleAt) / p.sampleMs));
      p.x = p.sx + (p.tx - p.sx) * alpha; p.y = p.sy + (p.ty - p.sy) * alpha;
      p.z = (p.sz ?? p.z) + ((p.tz ?? p.z) - (p.sz ?? p.z)) * alpha;
      p.yaw = p.syaw + angDiff(p.syaw, p.tyaw) * alpha;
      const walking = (p.activity === 'walk' || p.activity === 'evacuating') && p.state === 0, kt = walking ? 1 : 0;
      p.k += (kt - p.k) * (dt > 0 ? 1 - Math.exp(-8 * dt) : 1);
      if (p.k > 0.03) {
        // Advance the gait by actual simulated distance. This keeps foot
        // cadence matched to JuPedSim's desired speed and the current
        // simulation-to-wall-clock rate instead of running a fast fixed loop.
        const metresPerCycle = 1.15;
        p.phase += dt * this.speedFactor * Math.max(0, p.speed) * 2 * Math.PI / metresPerCycle;
      }
      if (p.clips && p.boneList) {
        // real-time playback, independent of the simulation speed (a slow simulation must not freeze the legs)
        const rate = Math.max(0.6, Math.min(1.7, (p.speed || 1.2) / 1.25)), step = Math.min(dt, 0.1);
        p.idleT += step;
        if (p.k > 0.02) p.walkT += step * rate;
        const gait = (p.speed || 0) > 1.55 ? 'fast' : 'walk';
        if (p.k <= 0.02) poseFromClips(p.clips, p.boneList, 'idle', p.idleT);
        else if (p.k >= 0.98) poseFromClips(p.clips, p.boneList, gait, p.walkT);
        else poseFromClips(p.clips, p.boneList, 'idle', p.idleT, gait, p.walkT, p.k);
      } else p.rig?.pose(p.phase, p.k);
      if (p.selectionGroup) p.selectionGroup.scale.setScalar(1 + 0.025 * Math.sin(now * 0.004));
      p.fig.position.set(p.x, p.z, -p.y); p.fig.rotation.y = Math.atan2(Math.cos(p.yaw), -Math.sin(p.yaw)); const s = p.scale || 1; p.fig.scale.set(s, s, s);
      p.fig.visible = this.active && this.running && p.ready;
      if (p.heatMesh) { p.heatMesh.position.set(p.x, p.z + 0.035, -p.y); p.heatMesh.visible = this.heatmapOn && this.active && this.running; }
    }
    this.v.dirty = true;
  }
  loop = (now) => {
    if (!this.running) { this.loopStarted = false; return; }
    requestAnimationFrame(this.loop);
    const dt = frameDeltaSeconds(now, this.last); this.last = now; this.apply(dt, now);
    if (now - this.lastUiUpdate >= 200) { this.lastUiUpdate = now; this.onUpdate([...this.people.values()]); for (const i of this.selected.keys()) this._updateTrail(this.people.get(i)); }
    if (!this.fpsAt) this.fpsAt = now;
    this.fpsFrames++;
    if (now - this.fpsAt >= 1000) { this.fps = Math.round(this.fpsFrames * 1000 / (now - this.fpsAt)); this.fpsFrames = 0; this.fpsAt = now; this.updateMetrics(); }
  }
}
