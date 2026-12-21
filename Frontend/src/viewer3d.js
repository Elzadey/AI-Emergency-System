import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { PointerLockControls } from 'three/examples/jsm/controls/PointerLockControls.js';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

// Plan coords (x, y) + elevation z  ->  three.js (x, z, -y)   (same mapping used by the GLB export)
export const toThree = (x, y, z = 0) => new THREE.Vector3(x, z, -y);
const EXIT_ROUTE_COLORS = ['#1876d2', '#e28724', '#25865c', '#b84b48', '#8054ad', '#258f9b', '#b05d82', '#777d32'];
const routeColor = (exitId) => { const n = Number(String(exitId || '').match(/\d+$/)?.[0] || 1); return EXIT_ROUTE_COLORS[(n - 1) % EXIT_ROUTE_COLORS.length]; };

const GROUND = new Set(['IfcSlab', 'IfcStairFlight', 'IfcRampFlight']);
const SOLID = new Set(['IfcWall', 'IfcWallStandardCase', 'IfcColumn', 'IfcWindow', 'IfcPlate', 'IfcCurtainWall']);
const NOPICK = new Set(['IfcPlate', 'IfcMember', 'IfcCovering']);
// Colours chosen from the IFC's own element names (Arabic names for lawn / soil / paving / parking / paths / water ...)
const WALLS = ['IfcWall', 'IfcWallStandardCase'];
const STYLES = [
  [['IfcSlab'], /مساحات خضراء/, 0x7d9c4f, 1], [['IfcSlab'], /تربة/, 0xb59a6c, 1], [['IfcSlab'], /رصيف/, 0xdcc9a0, 1],
  [['IfcSlab'], /باركينج/, 0x8f9298, 1], [['IfcSlab'], /مسارات/, 0xd3bf94, 1], [['IfcSlab'], /مياه/, 0x74a9c7, 0.3],
  [['IfcSlab'], /الارض/, 0xd9caa4, 1], [['IfcSlab'], /Stair|Landing/, 0xe9e2d3, 0.9], [['IfcSlab'], /./, 0xe9dab0, 0.95],
  [WALLS, /Foundation/, 0xa9a8a2, 1], [WALLS, /التشكيل/, 0xe3d7bd, 0.95], [WALLS, /./, 0xe8e3d6, 0.95],
  [['IfcColumn'], /./, 0xe6e1d4, 0.9], [['IfcCovering'], /./, 0xeeeae0, 1], [['IfcRailing'], /Chain/, 0x4a4f55, 0.6], [['IfcRailing'], /Handrail/, 0x555a60, 0.5],
];
// Light "SketchUp" look of the reference images: every colour is lifted so nothing renders dark.
export const lift = (hex, minL = 0.32) => {
  const c = new THREE.Color(hex), h = {}; c.getHSL(h);
  if (h.l < minL) c.setHSL(h.h, Math.min(h.s, 0.42), minL + h.l * 0.12);
  return c.getHex();
};
// [colour, roughness, opacity] fallback for element types that have no named style above
const GLASS = [0x4f95d0, 0.1, 0.42];   // windows / glazing / greenhouses are always blue glass
const TYPE_DEFAULT = {
  IfcStairFlight: [0xddd5c4, 0.9, 1], IfcRampFlight: [0xd6cebb, 0.9, 1], IfcDoor: [0x9a6b3f, 0.7, 1], IfcWindow: GLASS,
  IfcPlate: GLASS, IfcCurtainWall: GLASS, IfcMember: [0x8b9097, 0.7, 1], IfcRailing: [0x6b7078, 0.7, 1],
  IfcBuildingElementProxy: [0xd8cfbf, 0.9, 1], IfcRoof: [0xe9dab0, 0.95, 1],
};
const RADIUS = 0.32, EYE = 1.65, STEP = 0.55;

export class Viewer3D {
  constructor(container, { onPick, onPickPerson, onWalkChange, onWalkTick }) {
    this.container = container; this.onPick = onPick; this.onPickPerson = onPickPerson; this.onWalkChange = onWalkChange; this.onWalkTick = onWalkTick; this.lastTick = 0;
    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    container.appendChild(this.renderer.domElement);
    this.scene = new THREE.Scene();
    this.evacuationRouteGroup = new THREE.Group(); this.evacuationRouteGroup.userData.captureIgnore = false; this.scene.add(this.evacuationRouteGroup);
    this.scene.background = new THREE.Color(0xdcecf8);
    this.renderer.shadowMap.enabled = true; this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.camera = new THREE.PerspectiveCamera(50, 1, 0.05, 5000);
    this.renderer.toneMapping = THREE.NeutralToneMapping; this.renderer.toneMappingExposure = 0.92;   // keeps colours, never burns to white
    this.hemi = new THREE.HemisphereLight(0xe4edf7, 0xb0a58e, 1.4); this.scene.add(this.hemi);    // balanced ambient: shaded areas stay readable, nothing blows out
    this.camLight = new THREE.PointLight(0xfff3df, 0, 18, 2); this.scene.add(this.camLight);       // soft "headlamp" while walking indoors
    this.sun = new THREE.DirectionalLight(0xfff0d6, 2.3); this.sun.position.set(-90, 150, 80); this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(4096, 4096); this.sun.shadow.bias = -0.0004; this.sun.shadow.normalBias = 0.4;
    Object.assign(this.sun.shadow.camera, { left: -170, right: 170, top: 170, bottom: -170, near: 10, far: 500 }); this.scene.add(this.sun);
    this.fillLight = new THREE.DirectionalLight(0xdfe9ff, 0.25); this.fillLight.position.set(-90, 60, -70); this.scene.add(this.fillLight);
    const gnd = new THREE.Mesh(new THREE.PlaneGeometry(1200, 1200),
      new THREE.MeshStandardMaterial({ color: 0xd9c9a0, roughness: 1, polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 2 }));
    gnd.rotation.x = -Math.PI / 2; gnd.position.y = -1.0; gnd.userData.noPick = true; this.scene.add(gnd);

    this.orbit = new OrbitControls(this.camera, this.renderer.domElement);
    this.orbit.enableDamping = true; this.orbit.dampingFactor = 0.08; this.orbit.zoomToCursor = true;
    this.orbit.zoomSpeed = 1.35; this.orbit.minDistance = 0.12; this.orbit.maxDistance = 2500; this.orbit.maxPolarAngle = Math.PI * 0.495;
    this.orbit.addEventListener('change', () => (this.dirty = true));
    this.fp = new PointerLockControls(this.camera, this.renderer.domElement);
    this.fp.addEventListener('lock', () => this.onWalkChange?.('locked'));
    this.fp.addEventListener('unlock', () => this.onWalkChange?.(this.walking ? 'unlocked' : 'off'));

    this.raycaster = new THREE.Raycaster();
    this.meshById = new Map(); this.meta = new Map(); this.floors = [];
    this.pickMeshes = []; this.groundMeshes = []; this.solidMeshes = [];
    this.highlighted = []; this.roomGroup = new THREE.Group(); this.scene.add(this.roomGroup);
    this.hiMat = new THREE.MeshStandardMaterial({ color: 0xff6a2b, emissive: 0xff4a00, emissiveIntensity: 0.7, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
    this.keys = new Set(); this.vy = 0; this.feet = new THREE.Vector3();
    this.near = { t: 0, solid: [], ground: [], pos: new THREE.Vector3(1e9, 0, 0) };
    this.clock = new THREE.Clock(); this.active = true; this.dirty = true; this.walking = false; this.anim = null;
    this.planes = { lo: new THREE.Plane(new THREE.Vector3(0, 1, 0), 1e4), hi: new THREE.Plane(new THREE.Vector3(0, -1, 0), 1e4) };
    this.range = null;

    this.ro = new ResizeObserver(() => this.resize()); this.ro.observe(container); this.resize();
    this.bindInput(); this.loop();
  }

  resize() {
    const w = this.container.clientWidth, h = this.container.clientHeight; if (!w || !h) return;
    this.renderer.setSize(w, h, false); this.camera.aspect = w / h; this.camera.updateProjectionMatrix(); this.dirty = true;
  }
  // move the canvas into another element (used by the multi-camera wall)
  setContainer(el) { this.ro.disconnect(); this.container = el; el.appendChild(this.renderer.domElement); this.ro.observe(el); this.resize(); }
  setShadowsStatic(on) { this.renderer.shadowMap.autoUpdate = !on; if (on) this.renderer.shadowMap.needsUpdate = true; }
  setActive(a) { this.active = a; if (a) { this.resize(); this.dirty = true; } else if (this.walking) this.exitWalk(); }

  setMeta(elements, floors) {
    this.meta = new Map(elements.map((e) => [e.id, e])); this.floors = floors;
    const core = elements.filter((e) => ['IfcWall', 'IfcWallStandardCase', 'IfcDoor', 'IfcColumn', 'IfcWindow'].includes(e.ifc_type));
    const q = (arr, p) => arr.slice().sort((a, b) => a - b)[Math.floor((arr.length - 1) * p)];
    const xs = core.map((e) => e.center[0]), ys = core.map((e) => e.center[1]);
    const x0 = q(xs, 0.01) - 4, x1 = q(xs, 0.99) + 4, y0 = q(ys, 0.01) - 4, y1 = q(ys, 0.99) + 4;
    this.core = new THREE.Box3(toThree(x0, y1, -1), toThree(x1, y0, 12));
  }

  async load(url, onProgress) {
    const gltf = await new GLTFLoader().loadAsync(url, (e) => e.lengthComputable && onProgress?.(e.loaded / e.total));
    const root = gltf.scene; this.scene.add(root); root.updateMatrixWorld(true);
    root.traverse((o) => {
      if (!o.isMesh) return;
      o.userData.id = o.name; o.matrixAutoUpdate = false;
      o.userData.box = new THREE.Box3().setFromObject(o);
      this.meshById.set(o.name, o);
      const t = this.meta.get(o.name)?.ifc_type;
      o.userData.type = t;
      if (!NOPICK.has(t) && t !== 'IfcMember') this.pickMeshes.push(o);
      if (GROUND.has(t)) this.groundMeshes.push(o);
      if (SOLID.has(t)) this.solidMeshes.push(o);
    });
    this.batch([...this.meshById.values()]); this.homeCamera(false); this.dirty = true;
    return this.meshById.size;
  }

  // Performance: render ~one merged mesh per material (instead of 4,500 draw calls). The original per-element
  // meshes stay in the scene (invisible) and are used for picking, collision, ground and highlighting.
  batch(meshes) {
    const groups = new Map(), made = [], styled = new Map();
    for (const m of meshes) {
      let st = this.styleOf(m.name);
      if (!st) { const om = m.material, c = om.color ? om.color.getHex() : 0xdddddd; st = [lift(c, 0.32), 0.85, om.opacity < 1 ? om.opacity : 1]; }
      const op = st[2] ?? 1, k = `${st[0]}|${st[1]}|${op}`;
      if (!styled.has(k)) styled.set(k, new THREE.MeshStandardMaterial({ color: st[0], roughness: st[1], metalness: 0, side: THREE.DoubleSide, transparent: op < 1, opacity: op, depthWrite: op >= 1 }));
      m.userData.styleMat = styled.get(k); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(m);
    }
    for (const list of groups.values()) {
      const geos = list.map((m) => {
        const g = m.geometry.clone(); g.applyMatrix4(m.matrixWorld);
        for (const k of Object.keys(g.attributes)) if (k !== 'position' && k !== 'normal') g.deleteAttribute(k);
        if (!g.attributes.normal) g.computeVertexNormals();
        if (!g.index) g.setIndex(Array.from({ length: g.attributes.position.count }, (_, i) => i));
        return g;
      });
      const merged = mergeGeometries(geos, false);
      if (!merged) continue;                       // fall back to per-element rendering for this material
      const mesh = new THREE.Mesh(merged, list[0].userData.styleMat); mesh.frustumCulled = false; mesh.userData.noPick = true;
      mesh.castShadow = !(mesh.material.transparent); mesh.receiveShadow = true;
      mesh.renderOrder = mesh.material.transparent ? 2 : 0; this.scene.add(mesh); made.push(mesh);
      for (const m of list) m.visible = false;
    }
    return made;
  }

  // Real IFC furniture (furniture.glb). Optional: returns 0 if the file was not generated.
  async loadFurniture(url, items) {
    let gltf; try { gltf = await new GLTFLoader().loadAsync(url); } catch { return 0; }
    this.scene.add(gltf.scene); gltf.scene.updateMatrixWorld(true); const list = [];
    gltf.scene.traverse((o) => {
      if (!o.isMesh) return; o.userData.id = o.name; o.userData.furn = true; o.userData.type = 'IfcFurnishingElement';
      o.matrixAutoUpdate = false; o.userData.box = new THREE.Box3().setFromObject(o); this.meshById.set(o.name, o);
      this.pickMeshes.push(o); this.solidMeshes.push(o); list.push(o);
    });
    this.furnMerged = this.batch(list); this.showFurniture = true; this.dirty = true; return list.length;
  }
  setFurnitureVisible(v) { this.showFurniture = v; for (const m of this.furnMerged || []) m.visible = v; this.near.t = 0; this.dirty = true; }

  // Physical CCTV cameras as small fixed mounts (body + coloured pin). Blue = room, amber = corridor, green = outdoor.
  setCameraMarkers(cams) {
    if (this.camGroup) this.scene.remove(this.camGroup);
    const g = new THREE.Group(), body = new THREE.BoxGeometry(0.34, 0.24, 0.5), pin = new THREE.SphereGeometry(0.3, 12, 8);
    const bm = new THREE.MeshStandardMaterial({ color: 0x20242b, roughness: 0.5 });
    const pm = { room: new THREE.MeshBasicMaterial({ color: 0x1d6fd8 }), corridor: new THREE.MeshBasicMaterial({ color: 0xf2a900 }), outdoor: new THREE.MeshBasicMaterial({ color: 0x19b56a }) };
    for (const c of cams) {
      const b = new THREE.Mesh(body, bm); b.position.set(c.pos[0], c.pos[2], -c.pos[1]); b.lookAt(c.target[0], c.target[2], -c.target[1]);
      const p = new THREE.Mesh(pin, pm[c.kind] || pm.room); p.position.copy(b.position); p.position.y += 0.55; b.userData.cam = c; g.add(b, p);
    }
    this.camGroup = g; this.camMarkersOn = true; this.scene.add(g); this.dirty = true;
  }
  setCameraMarkersVisible(v) { this.camMarkersOn = v; if (this.camGroup) this.camGroup.visible = v; this.dirty = true; }
  focusCamera(c) {
    if (this.camHelper) { this.scene.remove(this.camHelper); this.camHelper = null; }
    const cam = new THREE.PerspectiveCamera(c.fov, 16 / 9, 0.3, 9); cam.position.set(c.pos[0], c.pos[2], -c.pos[1]); cam.lookAt(c.target[0], c.target[2], -c.target[1]); cam.updateMatrixWorld(true);
    this.camHelper = new THREE.CameraHelper(cam); this.scene.add(this.camHelper); this.setCameraMarkersVisible(true);
    const d = new THREE.Vector3(); cam.getWorldDirection(d);
    this.flyTo(cam.position.clone().addScaledVector(d, -11).add(new THREE.Vector3(0, 6, 0)), cam.position.clone().addScaledVector(d, 4), 1.1);
  }

  setColors(map) { this.ifcColors = map || {}; }
  styleOf(id) {
    const e = this.meta.get(id); if (!e) return null;
    if (['IfcWindow', 'IfcPlate', 'IfcCurtainWall'].includes(e.ifc_type)) return GLASS;
    for (const [types, re, c, r] of STYLES) if (types.includes(e.ifc_type) && re.test(e.name || '')) return [c, r, 1];
    const ic = this.ifcColors?.[id];                       // real colour from the IFC, lifted so it is never dark
    if (ic) { const col = new THREE.Color().setRGB(ic[0], ic[1], ic[2], THREE.SRGBColorSpace), d = TYPE_DEFAULT[e.ifc_type];
      return [lift(col.getHex(), 0.32), 0.75, ic[3] < 0.95 ? Math.max(ic[3], 0.25) : (d?.[2] ?? 1)]; }
    return TYPE_DEFAULT[e.ifc_type] || null;
  }

  homeCamera(animate = true) {
    const c = this.core.getCenter(new THREE.Vector3()), s = this.core.getSize(new THREE.Vector3());
    const d = Math.max(s.x, s.z) * 0.85;
    this.flyTo(c.clone().add(new THREE.Vector3(d * 0.55, d * 0.7, d * 0.75)), new THREE.Vector3(c.x, 2, c.z), animate ? 0.9 : 0);
  }

  zoomBy(factor) {
    if (this.walking || !Number.isFinite(factor) || factor <= 0) return;
    const offset = this.camera.position.clone().sub(this.orbit.target);
    const distance = THREE.MathUtils.clamp(offset.length() * factor, this.orbit.minDistance, this.orbit.maxDistance);
    if (offset.lengthSq() < 1e-8) offset.set(1, 1, 1);
    offset.setLength(distance);
    this.camera.position.copy(this.orbit.target).add(offset);
    this.orbit.update(); this.dirty = true;
  }

  flyTo(pos, target, dur = 0.9) {
    if (this.walking) this.exitWalk();
    if (!dur) { this.camera.position.copy(pos); this.orbit.target.copy(target); this.orbit.update(); this.dirty = true; return; }
    this.anim = { t: 0, dur, p0: this.camera.position.clone(), t0: this.orbit.target.clone(), p1: pos, t1: target };
  }
  flyToBox(box, pitch = 0.9) {
    const c = box.getCenter(new THREE.Vector3()), s = box.getSize(new THREE.Vector3());
    const d = Math.max(Math.max(s.x, s.z) * 1.3, s.y * 2, 6) + 4;
    this.flyTo(c.clone().add(new THREE.Vector3(d * 0.5, d * pitch, d * 0.6)), c);
  }

  // ---- floors / sections
  setFloorMode(floorId, isolate) {
    const fl = this.floors.find((f) => f.id === floorId);
    if (!fl) { this.range = null; this.renderer.clippingPlanes = []; this.dirty = true; return; }
    const lo = isolate ? fl.elevation - (fl.index === 1 ? 1.1 : 0.3) : -50, hi = fl.elevation + 2.95;
    this.range = { lo, hi }; this.applyClip(); this.dirty = true;
  }
  applyClip() {
    if (!this.range || this.walking) { this.renderer.clippingPlanes = []; return; }
    this.planes.lo.constant = -this.range.lo; this.planes.hi.constant = this.range.hi;
    this.renderer.clippingPlanes = [this.planes.lo, this.planes.hi];
  }
  inRange(y) { return !this.range || this.walking || (y >= this.range.lo && y <= this.range.hi); }

  // ---- selection / highlight
  highlight(ids) {
    for (const m of this.highlighted) { m.material = m.userData.orig; m.visible = false; }
    this.highlighted = [];
    for (const id of ids || []) {
      const m = this.meshById.get(id); if (!m) continue;
      m.userData.orig = m.material; m.material = this.hiMat; m.visible = true; this.highlighted.push(m);
    }
    this.dirty = true;
  }
  flyToElement(id) {
    const m = this.meshById.get(id); if (!m) return false;
    this.flyToBox(m.userData.box.clone().expandByScalar(0.5)); return true;
  }
  showRoom(room, elevation, fly = true) {
    this.clearRoom();
    const pts = room.polygon.map(([x, y]) => new THREE.Vector2(x, y));
    const geo = new THREE.ShapeGeometry(new THREE.Shape(pts)); geo.rotateX(-Math.PI / 2);   // (x,y,0) -> (x,0,-y)
    const patch = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: 0x19b5ff, transparent: true, opacity: 0.55, side: THREE.DoubleSide, depthWrite: false }));
    patch.position.y = elevation + 0.08; patch.renderOrder = 5;
    const line = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(room.polygon.map(([x, y]) => toThree(x, y, elevation + 0.1))),
      new THREE.LineBasicMaterial({ color: 0xff6a2b }));
    const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.15, 3, 8), new THREE.MeshBasicMaterial({ color: 0xff6a2b }));
    beam.position.copy(toThree(room.centroid[0], room.centroid[1], elevation + 1.5));
    this.roomGroup.add(patch, line, beam); this.dirty = true;
    if (fly) { const box = new THREE.Box3().setFromObject(patch); box.max.y += 2.5; this.flyToBox(box, 1.6); }
  }
  clearRoom() { this.roomGroup.clear(); this.dirty = true; }

  // ---- picking
  bindInput() {
    const el = this.renderer.domElement; let down = null;
    el.addEventListener('pointerdown', (e) => { down = { x: e.clientX, y: e.clientY, t: performance.now() }; });
    el.addEventListener('pointerup', (e) => {
      if (this.walking) { if (!this.fp.isLocked) this.fp.lock(); return; }
      if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 5 || performance.now() - down.t > 500) return;
      const r = el.getBoundingClientRect();
      const ndc = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      this.raycaster.far = Infinity; this.raycaster.setFromCamera(ndc, this.camera);
      if (this.onPickPerson?.(ndc, this.camera)) return;
      const hits = this.raycaster.intersectObjects(this.pickMeshes.filter((m) => !m.userData.furn || this.showFurniture !== false), false);
      const hit = hits.find((h) => this.inRange(h.point.y));
      this.onPick?.(hit ? hit.object.userData.id : null, hit ? hit.point : null);
    });
    window.addEventListener('keydown', (e) => { if (this.walking) this.keys.add(e.code); });
    window.addEventListener('keyup', (e) => this.keys.delete(e.code));
  }

  // ---- automatic walk (used by the Round / patrol tour)
  beginAuto(onFrame) {
    this.keys.clear(); if (this.fp.isLocked) this.fp.unlock();
    this.anim = null; this.walking = true; this.auto = onFrame; this.orbit.enabled = false; this.applyClip();
    this.camera.near = 0.05; this.camera.updateProjectionMatrix(); this.camera.rotation.order = 'YXZ'; this.camLight.intensity = 0;
    this.near.t = 0; this.onWalkChange?.('auto'); this.dirty = true;
  }
  endAuto() { if (this.auto) { this.auto = null; this.exitWalk(); } }
  setPose(x, y, feetY, yaw, pitch = 0) {
    this.feet.set(x, feetY, -y); this.camera.position.set(x, feetY + EYE, -y); this.camera.rotation.set(pitch, yaw, 0, 'YXZ'); this.dirty = true;
  }
  groundHeight(x, y, hint) {
    const top = hint + 0.9, b = (m) => m.userData.box;
    const cand = this.groundMeshes.filter((m) => x >= b(m).min.x && x <= b(m).max.x && -y >= b(m).min.z && -y <= b(m).max.z && b(m).min.y <= top);
    if (!cand.length) return null;
    this.raycaster.set(new THREE.Vector3(x, top, -y), new THREE.Vector3(0, -1, 0)); this.raycaster.far = 3.5;
    const hit = this.raycaster.intersectObjects(cand, false).find((h) => h.face.normal.clone().transformDirection(h.object.matrixWorld).y > 0.3);
    this.raycaster.far = Infinity; return hit ? hit.point.y : null;
  }

  // ---- markers (exit pins) and the walking-route ribbon
  clearMarkers() { if (this.markers) { this.scene.remove(this.markers); this.markers = null; } this.dirty = true; }
  setMarkers(list) {
    this.clearMarkers(); const g = new THREE.Group();
    for (const m of list) {
      const cv = document.createElement('canvas'); cv.width = 256; cv.height = 72; const c = cv.getContext('2d');
      c.fillStyle = m.color || '#1f9d63'; c.beginPath(); c.roundRect(2, 2, 252, 52, 14); c.fill();
      c.fillStyle = '#fff'; c.font = 'bold 30px system-ui,sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText(m.text, 128, 29);
      c.beginPath(); c.moveTo(112, 54); c.lineTo(128, 70); c.lineTo(144, 54); c.fill();
      const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(cv), depthTest: false, transparent: true }));
      sp.scale.set(4.2, 1.18, 1); sp.position.copy(toThree(m.x, m.y, m.z + 3.4)); sp.renderOrder = 10; g.add(sp);
    }
    this.markers = g; this.scene.add(g); this.dirty = true;
  }
  clearRoute() { if (this.routeMesh) { this.scene.remove(this.routeMesh); this.routeMesh.geometry.dispose(); this.routeMesh = null; } this.dirty = true; }
  setEvacuationRoutes(routes = [], selected = [], exits = [], assembly = null, options = {}) {
    this.selectedEvacuationIds = new Set((selected || []).map(Number));
    this.evacOptions = { paths: 'highlighted', markers: true, ...options };
    for (const child of [...this.evacuationRouteGroup.children]) {
      child.geometry?.dispose();
      if (child.material?.map) child.material.map.dispose();
      child.material?.dispose();
    }
    this.evacuationRouteGroup.clear();
    const exitMarkers = new Set(), legendExits = new Set(exits.map((e) => e.id)); let hasNoRoute = false;
    const addExitMarker = (exit, point) => {
      if (exitMarkers.has(exit)) return;
      exitMarkers.add(exit);
      const color = new THREE.Color(routeColor(exit));
      const marker = new THREE.Mesh(new THREE.SphereGeometry(0.22, 12, 10), new THREE.MeshBasicMaterial({ color }));
      marker.position.copy(toThree(point.x, point.y, Number(point.z || 0) + 0.32)); this.evacuationRouteGroup.add(marker);
      const canvas = document.createElement('canvas'); canvas.width = 240; canvas.height = 64;
      const ctx = canvas.getContext('2d'); ctx.fillStyle = routeColor(exit); ctx.beginPath(); ctx.roundRect(2, 2, 236, 58, 12); ctx.fill();
      ctx.fillStyle = '#fff'; ctx.font = 'bold 25px system-ui,sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(exit || 'Exit', 120, 31);
      const label = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(canvas), transparent: true, depthTest: false }));
      label.scale.set(2, 0.54, 1); label.position.copy(toThree(point.x, point.y, Number(point.z || 0) + 1.1)); label.renderOrder = 11;
      this.evacuationRouteGroup.add(label);
    };
    if (this.evacOptions.markers) for (const exit of exits) addExitMarker(exit.id, exit);
    if (this.evacOptions.markers && assembly) addExitMarker(assembly.id || 'ASSEMBLY', assembly);
    for (const route of routes) {
      const color = new THREE.Color(routeColor(route.exit_id));
      legendExits.add(route.exit_id);
      if (route.status === 'no_route' || route.route_status === 'no_route') {
        hasNoRoute = true;
        const p = route.current_position || route.waypoints?.[0];
        if (p) {
          const dot = new THREE.Mesh(new THREE.SphereGeometry(0.2, 10, 8), new THREE.MeshBasicMaterial({ color: 0xff8b24, transparent: true, opacity: 0.78 }));
          dot.position.copy(toThree(p[0] ?? p.x, p[1] ?? p.y, Number(p.z || 0) + 0.3));
          dot.userData.personId = route.person_id; this.evacuationRouteGroup.add(dot);
        }
        continue;
      }
      if (this.evacOptions.paths !== 'all' && !this.selectedEvacuationIds.has(Number(route.idx))) continue;
      if (['arrived', 'completed'].includes(route.status) || ['completed'].includes(route.route_status)) continue;
      const points = route.waypoints || [];
      if (points.length < 2) continue;
      const selected = this.selectedEvacuationIds.has(Number(route.idx));
      const positions = [], indices = [], half = selected ? 0.055 : 0.025;
      for (let i = 0; i < points.length - 1; i++) {
        const a = toThree(points[i].x, points[i].y, Number(points[i].z) + 0.16);
        const b = toThree(points[i + 1].x, points[i + 1].y, Number(points[i + 1].z) + 0.16);
        const dx = b.x - a.x, dz = b.z - a.z, length = Math.hypot(dx, dz) || 1, ox = -dz / length * half, oz = dx / length * half;
        const base = positions.length / 3;
        positions.push(a.x + ox, a.y, a.z + oz, a.x - ox, a.y, a.z - oz,
                       b.x + ox, b.y, b.z + oz, b.x - ox, b.y, b.z - oz);
        indices.push(base, base + 1, base + 2, base + 1, base + 3, base + 2);
      }
      const geometry = new THREE.BufferGeometry(); geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3)); geometry.setIndex(indices);
      const line = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ color: route.person_color || color, transparent: true,
        opacity: selected ? 0.96 : (this.selectedEvacuationIds.size ? 0.12 : 0.48), depthTest: true, side: THREE.DoubleSide }));
      line.userData.personId = route.person_id; line.userData.exitId = route.exit_id; this.evacuationRouteGroup.add(line);
      if (!exitMarkers.has(route.exit_id)) {
        addExitMarker(route.exit_id, points[points.length - 1]);
      }
      if (selected) {
        const first = points[0], canvas = document.createElement('canvas'); canvas.width = 180; canvas.height = 54;
        const ctx = canvas.getContext('2d'); ctx.fillStyle = routeColor(route.exit_id); ctx.beginPath(); ctx.roundRect(2, 2, 176, 50, 12); ctx.fill();
        ctx.fillStyle = '#fff'; ctx.font = 'bold 24px system-ui,sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(`P${route.idx} → ${route.exit_id}`, 90, 27);
        const badge = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(canvas), transparent: true, depthTest: false }));
        badge.scale.set(1.5, 0.45, 1); badge.position.copy(toThree(first.x, first.y, Number(first.z) + 1.0)); badge.renderOrder = 12;
        this.evacuationRouteGroup.add(badge);
      }
    }
    if (!this.routeLegend) {
      this.routeLegend = document.createElement('div'); this.routeLegend.className = 'route-legend';
      Object.assign(this.routeLegend.style, { position: 'absolute', right: '12px', top: '12px', zIndex: '12',
        display: 'flex', gap: '6px', padding: '6px 8px', borderRadius: '6px', background: 'rgba(255,255,255,.88)',
        color: '#20252d', font: '11px system-ui,sans-serif', pointerEvents: 'none' });
      this.container.appendChild(this.routeLegend);
    }
    this.routeLegend.replaceChildren();
    for (const exit of [...legendExits].filter(Boolean).sort()) {
      const item = document.createElement('span'); item.style.whiteSpace = 'nowrap';
      const swatch = document.createElement('b'); Object.assign(swatch.style, { display: 'inline-block', width: '8px', height: '8px',
        borderRadius: '50%', background: routeColor(exit), marginRight: '4px' });
      item.append(swatch, document.createTextNode(exit)); this.routeLegend.appendChild(item);
    }
    if (hasNoRoute) {
      const item = document.createElement('span'); item.style.whiteSpace = 'nowrap';
      const swatch = document.createElement('b'); Object.assign(swatch.style, { display: 'inline-block', width: '8px', height: '8px',
        borderRadius: '50%', background: '#ff8b24', marginRight: '4px' });
      item.append(swatch, document.createTextNode('no safe route')); this.routeLegend.appendChild(item);
    }
    this.routeLegend.hidden = !routes.length;
    this.dirty = true;
  }
  setRoute(points, hint = 0, width = 0.9) {
    this.clearRoute(); if (!points || points.length < 2) return;
    const pos = [], idx = []; let lastY = hint;
    const dense = []; for (let i = 0; i < points.length - 1; i++) {
      const [ax, ay] = points[i], [bx, by] = points[i + 1], n = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay) / 2.5));
      for (let k = 0; k < n; k++) dense.push([ax + ((bx - ax) * k) / n, ay + ((by - ay) * k) / n]);
    } dense.push(points[points.length - 1]);
    dense.forEach(([x, y], i) => {
      const [nx, ny] = dense[Math.min(i + 1, dense.length - 1)], [px, py] = dense[Math.max(i - 1, 0)];
      let dx = nx - px, dy = ny - py; const L = Math.hypot(dx, dy) || 1; dx /= L; dy /= L;
      const gy = this.groundHeight(x, y, lastY); if (gy != null) lastY = gy;
      const l = toThree(x - dy * width / 2, y + dx * width / 2, lastY + 0.07), r = toThree(x + dy * width / 2, y - dx * width / 2, lastY + 0.07);
      pos.push(l.x, l.y, l.z, r.x, r.y, r.z); if (i) { const a = (i - 1) * 2; idx.push(a, a + 1, a + 2, a + 1, a + 3, a + 2); }
    });
    const geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); geo.setIndex(idx);
    this.routeMesh = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: 0x19b5ff, transparent: true, opacity: 0.75, side: THREE.DoubleSide, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -3 }));
    this.routeMesh.renderOrder = 4; this.scene.add(this.routeMesh); this.dirty = true;
  }

  // ---- screen recording of the 3D canvas (WebM download)
  startRecording() {
    if (this.rec || !window.MediaRecorder) return false;
    const stream = this.renderer.domElement.captureStream(30);
    const mime = ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'].find((m) => MediaRecorder.isTypeSupported(m));
    const mr = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 12e6 }), chunks = [];
    mr.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    mr.onstop = () => {
      const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(chunks, { type: 'video/webm' }));
      a.download = `AEGIS_round_${new Date().toISOString().slice(0, 16).replace(/[:T]/g, '-')}.webm`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    };
    mr.start(1000); this.rec = mr; return true;
  }
  stopRecording() { if (this.rec) { this.rec.stop(); this.rec = null; return true; } return false; }

  // ---- first person
  walkAt(x, y, elevation, faceDir) {
    const keepLook = this.walking; this.anim = null; this.walking = true; this.orbit.enabled = false; this.applyClip();
    this.camera.near = 0.05; this.camera.updateProjectionMatrix(); this.camLight.intensity = 0;
    this.feet.copy(toThree(x, y, elevation + 0.02)); this.vy = 0; this.near.t = 0; this.near.pos.set(1e9, 0, 0);
    this.camera.position.set(this.feet.x, this.feet.y + EYE, this.feet.z);
    if (!keepLook) {
      this.camera.rotation.order = 'YXZ'; this.camera.rotation.set(0, 0, 0);
      if (faceDir) this.camera.lookAt(this.camera.position.clone().add(new THREE.Vector3(faceDir[0], 0, -faceDir[1])));
    }
    this.onWalkChange?.('unlocked'); this.dirty = true;
  }
  exitWalk() {
    if (!this.walking) return;
    this.walking = false; this.auto = null; this.camLight.intensity = 0; if (this.fp.isLocked) this.fp.unlock();
    const dir = new THREE.Vector3(); this.camera.getWorldDirection(dir);
    const tgt = this.camera.position.clone().addScaledVector(dir, 8);
    const pos = this.camera.position.clone(); pos.y += 3;
    this.camera.near = 0.3; this.camera.updateProjectionMatrix(); this.orbit.enabled = true;
    this.camera.position.copy(pos); this.orbit.target.copy(tgt); this.orbit.update();
    this.applyClip(); this.onWalkChange?.('off'); this.dirty = true;
  }
  refreshNear() {
    const p = this.feet; if (p.distanceTo(this.near.pos) < 1.0 && performance.now() - this.near.t < 1000) return;
    const inBox = (m) => { const b = m.userData.box; return p.x > b.min.x - 3 && p.x < b.max.x + 3 && p.z > b.min.z - 3 && p.z < b.max.z + 3 && b.max.y > p.y - 1 && b.min.y < p.y + 3; };
    this.near.solid = this.solidMeshes.filter((m) => (!m.userData.furn || this.showFurniture !== false) && inBox(m));
    this.near.ground = this.groundMeshes.filter((m) => { const b = m.userData.box; return p.x > b.min.x && p.x < b.max.x && p.z > b.min.z && p.z < b.max.z; });
    this.near.t = performance.now(); this.near.pos.copy(p);
  }
  stepWalk(dt) {
    const k = this.keys, f = (k.has('KeyW') || k.has('ArrowUp') ? 1 : 0) - (k.has('KeyS') || k.has('ArrowDown') ? 1 : 0);
    const r = (k.has('KeyD') || k.has('ArrowRight') ? 1 : 0) - (k.has('KeyA') || k.has('ArrowLeft') ? 1 : 0);
    this.refreshNear();
    if (f || r) {
      const fw = new THREE.Vector3(); this.camera.getWorldDirection(fw); fw.y = 0; fw.normalize();
      const rt = new THREE.Vector3().crossVectors(fw, new THREE.Vector3(0, 1, 0));
      const mv = fw.multiplyScalar(f).add(rt.multiplyScalar(r)).normalize().multiplyScalar((k.has('ShiftLeft') ? 6 : 2.4) * dt);
      for (let it = 0; it < 2; it++) {
        const len = mv.length(); if (len < 1e-6) break; const dir = mv.clone().normalize();
        let worst = null;
        for (const h of [0.3, 0.9, 1.5]) {
          this.raycaster.set(new THREE.Vector3(this.feet.x, this.feet.y + h, this.feet.z), dir);
          this.raycaster.far = RADIUS + len;
          const hit = this.raycaster.intersectObjects(this.near.solid, false)[0];
          if (hit && (!worst || hit.distance < worst.distance)) worst = hit;
        }
        if (!worst) break;
        const n = worst.face.normal.clone().transformDirection(worst.object.matrixWorld); n.y = 0;
        if (n.lengthSq() < 1e-6) { mv.set(0, 0, 0); break; } n.normalize(); if (n.dot(dir) > 0) n.negate();
        mv.addScaledVector(n, -mv.dot(n)); mv.addScaledVector(n, Math.max(0, RADIUS + len - worst.distance) * 0.5);
      }
      this.feet.x += mv.x; this.feet.z += mv.z;
    }
    this.raycaster.far = STEP + 2.0;
    this.raycaster.set(new THREE.Vector3(this.feet.x, this.feet.y + STEP, this.feet.z), new THREE.Vector3(0, -1, 0));
    const g = this.raycaster.intersectObjects(this.near.ground, false).find((h) => h.face.normal.clone().transformDirection(h.object.matrixWorld).y > 0.3);
    if (g && g.point.y >= this.feet.y - 0.001) { this.feet.y += (g.point.y - this.feet.y) * Math.min(1, 14 * dt); this.vy = 0; }
    else { this.vy -= 9.8 * dt; this.feet.y += this.vy * dt; if (g && this.feet.y <= g.point.y) { this.feet.y = g.point.y; this.vy = 0; } }
    if (this.feet.y < -6) { this.feet.y = 0.1; this.vy = 0; }
    this.camera.position.set(this.feet.x, this.feet.y + EYE, this.feet.z); this.dirty = true;
  }

  loop = () => {
    requestAnimationFrame(this.loop);
    if (!this.active) return;
    const dt = Math.min(this.clock.getDelta(), 0.05);
    if (this.anim) {
      const a = this.anim; a.t += dt; const k = Math.min(1, a.t / a.dur), e = k * k * (3 - 2 * k);
      this.camera.position.lerpVectors(a.p0, a.p1, e); this.orbit.target.lerpVectors(a.t0, a.t1, e);
      if (k >= 1) this.anim = null; this.dirty = true;
    }
    if (this.walking) {
      if (this.auto) { this.auto(dt); this.dirty = true; } else if (this.fp.isLocked) this.stepWalk(dt);
      this.camLight.position.copy(this.camera.position);
      const now = performance.now();
      if (now - this.lastTick > 90) { this.lastTick = now; const d = new THREE.Vector3(); this.camera.getWorldDirection(d); this.onWalkTick?.({ x: this.feet.x, y: -this.feet.z, feetY: this.feet.y, dx: d.x, dz: d.z }); }
    }
    else if (this.orbit.update()) this.dirty = true;
    if (this.dirty) { this.dirty = false; this.renderer.render(this.scene, this.camera); }
  };
}
