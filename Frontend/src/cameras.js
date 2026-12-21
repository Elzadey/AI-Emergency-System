import * as THREE from 'three';
import { aimCamera, cameraFromRecord } from './framecapture.js';

// ---------------------------------------------------------------------------------------------------------------
// Surveillance wall.  One camera per room (placed in the corner furthest from the centre, near the ceiling, looking
// at the middle of the room) + the corridor cameras from cameras.json.  All tiles are drawn by the SAME WebGL renderer
// (viewport + scissor per tile), so 12-16 live feeds cost far less than 12-16 separate 3D views.
// ---------------------------------------------------------------------------------------------------------------
const CAM_H = 2.5, AIM_H = 0.9;
if (typeof document !== 'undefined' && !document.getElementById('aiChipCss')) {
  const st = document.createElement('style'); st.id = 'aiChipCss';
  st.textContent = `.camtile .ai-stack{position:absolute;left:8px;top:40px;z-index:2;display:flex;flex-direction:column;align-items:flex-start;gap:4px;pointer-events:none}
.camtile .ai-stack .ai-state{position:static}
.camtile .ai-chip{padding:4px 7px;border-radius:4px;background:#07131ddd;color:#9af0bf;font:700 10px/1.25 system-ui,sans-serif}
.camtile .ai-chip.on{background:#c8102e;color:#fff;animation:blink 1s infinite}
.camtile .ai-smoke-chip.on{background:#f2b705;color:#2b2200;animation:blink 1s infinite}`;
  document.head.append(st);
}

function pip(ring, x, y) {
  let c = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) c = !c;
  }
  return c;
}

export function roomCamera(r, elevation) {
  const ring = r.polygon, [cx, cy] = r.centroid;
  const inside = pip(ring, cx, cy) ? [cx, cy] : r.walk_point;
  let best = null, step = Math.max(1, Math.floor(ring.length / 60));
  for (let i = 0; i < ring.length; i += step) {
    const [vx, vy] = ring[i], dx = inside[0] - vx, dy = inside[1] - vy, d = Math.hypot(dx, dy); if (d < 1.5) continue;
    const k = Math.min(0.9 / d, 0.45), px = vx + dx * k, py = vy + dy * k; if (!pip(ring, px, py)) continue;
    let clear = true; for (let t = 1; t <= 8; t++) if (!pip(ring, px + ((inside[0] - px) * t) / 8, py + ((inside[1] - py) * t) / 8)) { clear = false; break; }
    if (clear && (!best || d > best.d)) best = { d, px, py };
  }
  const p = best ? [best.px, best.py] : [inside[0] - 0.01, inside[1]];
  return { id: `cam-${r.id}`, name: `CAM ${r.id.replace('room-', '')}`, label: r.name, kind: 'room', floor: r.floor, room: r.id, area: r.area_m2,
    pos: [p[0], p[1], elevation + CAM_H], target: [inside[0], inside[1], elevation + AIM_H], fov: r.area_m2 < 30 ? 80 : 70 };
}

export function buildCameras(rooms, corridor, floors) {
  const el = (id) => floors.find((f) => f.id === id)?.elevation ?? 0, out = [];
  for (const r of rooms) if (r.kind === 'room') out.push(roomCamera(r, el(r.floor)));
  for (const c of corridor || []) out.push({ id: c.id, name: `CAM ${c.name.replace('Corridor ', 'C')}`, label: c.name, kind: 'corridor', floor: c.floor, area: 0,
    pos: [c.position[0], c.position[1], el(c.floor) + CAM_H], target: [c.target[0], c.target[1], el(c.floor) + 1.3], fov: c.fov || 70 });
  return out;
}

export function shouldDrawCameraWall(dynamic, needs) { return !!dynamic || !!needs; }

export class CameraWall {
  constructor(viewer, { host, grid, bar, onWalk, onOpen3d, onAI }) {
    this.v = viewer; this.host = host; this.grid = grid; this.bar = bar; this.onWalk = onWalk; this.onOpen3d = onOpen3d; this.onAI = onAI;
    this.all = []; this.floor = null; this.list = []; this.page = 0; this.cols = 4; this.rows = 3; this.fps = 4; this.liveFps = 12; this.liveActive = null; this.pan = false; this.needs = true; this.cycle = false;
    this.filter = 'all'; this.small = false; this.active = false; this.focus = null; this.simTime = null; this.off = { yaw: 0, pitch: 0 }; this.t0 = performance.now(); this.last = 0; this.tiles = [];
    this.visionEnabled = false; this.lastVision = 0; this.visionBusy = false; this.aiTarget = null;
    this.cam = new THREE.PerspectiveCamera(70, 1.6, 0.1, 90); this.cam.rotation.order = 'YXZ';
    this.grid.addEventListener('pointerdown', (e) => this.onDown(e));
    window.addEventListener('pointermove', (e) => this.onMove(e)); window.addEventListener('pointerup', () => (this.drag = null));
    setInterval(() => this.clock(), 1000);
  }
  setCameras(list) { this.all = list; }
  setVision(on) { this.visionEnabled = !!on; this.lastVision = 0; this.needs = true; for (const tile of this.tiles) { tile.aiState.textContent = on ? 'YOLO ready · focus a camera' : 'YOLO off'; tile.classList.remove('ai-fire'); } }
  setLightFilter(filter) { this.lightFilter = filter || 'none'; this.needs = true; }
  setScenarioFire(fire) { this.scenarioFire = fire || null; this.needs = true; }
  count(floorId, filter = this.filter) { return this.pool(floorId, filter).length; }
  pool(floorId, filter = this.filter) {
    return this.all.filter((c) => c.floor === floorId && (filter === 'all' || c.kind === filter) && (this.small || c.kind !== 'room' || c.area >= 6))
      .sort((a, b) => (a.kind === b.kind ? a.name.localeCompare(b.name, undefined, { numeric: true }) : a.kind === 'corridor' ? -1 : 1));
  }

  enter(floorId) {
    this.floor = floorId; this.focus = null; this.page = 0; this.refresh(); this.active = true; const v = this.v;
    v.renderer.clippingPlanes = []; v.setShadowsStatic(true);
    for (const o of [v.markers, v.routeMesh, v.roomGroup, v.camGroup]) if (o) o.visible = false;
    this.layout();
    cancelAnimationFrame(this.raf); this.raf = requestAnimationFrame(this.loop);
  }
  leave() {
    this.active = false; cancelAnimationFrame(this.raf); const v = this.v;
    v.renderer.setScissorTest(false); v.setShadowsStatic(false); v.applyClip();
    for (const o of [v.markers, v.routeMesh, v.roomGroup]) if (o) o.visible = true; if (v.camGroup) v.camGroup.visible = v.camMarkersOn !== false;
  }
  refresh() { this.list = this.pool(this.floor); this.pages = Math.max(1, Math.ceil(this.list.length / (this.cols * this.rows))); this.page = Math.min(this.page, this.pages - 1); this.layout(); }
  setLayout(c, r) { this.cols = c; this.rows = r; this.focus = null; this.refresh(); }
  go(d) { this.page = (this.page + d + this.pages) % this.pages; this.focus = null; this.layout(); }

  // build the DOM overlay (labels, REC dot, timestamp) for the visible page
  layout() {
    const g = this.grid; g.innerHTML = ''; this.tiles = [];
    const per = this.cols * this.rows, vis = this.focus ? [this.focus] : this.list.slice(this.page * per, this.page * per + per);
    g.style.gridTemplateColumns = `repeat(${this.focus ? 1 : this.cols},1fr)`; g.style.gridTemplateRows = `repeat(${this.focus ? 1 : this.rows},1fr)`;
    vis.forEach((c, i) => {
      const d = document.createElement('div'); d.className = 'camtile' + (this.focus ? ' focus' : ''); d.dataset.i = i;
      d.innerHTML = `<canvas class="yolo-overlay" width="320" height="180"></canvas><div class="ai-stack"><div class="ai-state">${this.visionEnabled ? 'YOLO ready · focus a camera' : 'YOLO off'}</div><div class="ai-chip ai-fire-chip">fire detection: false</div><div class="ai-chip ai-smoke-chip">smoke detection: false</div></div><div class="camtl"><b>${c.name}</b><span>${c.label}${c.kind === 'room' ? ` · ${c.area.toFixed(0)} m²` : ''}</span></div><div class="camtr"><i></i>LIVE</div><div class="cambl"></div>` +
        (this.focus ? `<div class="cambr"><button data-a="back">⮌ Back to wall</button>${c.room ? '<button data-a="walk">Walk here</button>' : ''}<button data-a="3d">Show in 3D</button></div>` : '');
      d.cam = c; d.aiCanvas = d.querySelector('.yolo-overlay'); d.aiState = d.querySelector('.ai-state'); d.aiFire = d.querySelector('.ai-fire-chip'); d.aiSmoke = d.querySelector('.ai-smoke-chip');
      d.phase = (c.name.length * 7.3 + i * 2.1) % 6.28; g.appendChild(d); this.tiles.push(d);
    });
    this.needs = true; this.clock(); this.bar.pageInfo.textContent = this.focus ? this.focus.name : `Page ${this.page + 1} / ${this.pages} · ${this.list.length} cameras`;
  }
  clock() {
    const wall = new Date().toLocaleTimeString([], { hour12: false });
    const time = Number(this.simTime?.()); const sim = Number.isFinite(time) ? `SIM ${time.toFixed(1)}s` : 'SIM —';
    for (const d of this.tiles) { const e = d.querySelector('.cambl'); if (e) e.textContent = `${sim} · ${wall}`; }
  }

  onDown(e) {
    const b = e.target.closest('button'), tile = e.target.closest('.camtile');
    if (b) { const a = b.dataset.a; if (a === 'back') { this.focus = null; this.layout(); } else if (a === 'walk') this.onWalk?.(this.focus); else if (a === '3d') this.onOpen3d?.(this.focus); return; }
    if (!tile) return;
    if (!this.focus) { this.focus = tile.cam; this.layout(); }
  }
  onMove(e) { if (!this.drag) return; this.off.yaw = this.drag.o.yaw + (e.clientX - this.drag.x) * 0.004; this.off.pitch = Math.max(-0.9, Math.min(0.6, this.drag.o.pitch - (e.clientY - this.drag.y) * 0.003)); }

  aim(c, tile, t) {
    return aimCamera(this.cam, c);
  }

  // YOLO now analyses the EXACT pixels shown in the focused tile: we copy the tile's region out of the
  // main canvas right after it was drawn (same JS task), so boxes line up with the people on screen.
  inferFocused(tile) {
    if (this.visionBusy || !this.visionEnabled || !(this.liveActive?.() || this.fireActive) || !tile || !this.focus) return;
    this.visionBusy = true; this.lastVision = performance.now(); tile.aiState.textContent = 'Loading YOLO / analyzing…';
    try {
      const cv = this.v.renderer.domElement, rc = cv.getBoundingClientRect(), b = tile.getBoundingClientRect();
      if (!rc.width || !rc.height || b.width < 8 || b.height < 8) throw new Error('camera tile has no size');
      const kx = cv.width / rc.width, ky = cv.height / rc.height;
      const sx = (b.left - rc.left) * kx, sy = (b.top - rc.top) * ky, sw = b.width * kx, sh = b.height * ky;
      const width = 640, height = Math.max(64, Math.round(width * sh / sw));
      const filtered = document.createElement('canvas'); filtered.width = width; filtered.height = height;
      const ctx = filtered.getContext('2d'); ctx.filter = this.lightFilter || 'none';
      ctx.drawImage(cv, sx, sy, sw, sh, 0, 0, width, height);
      const jpeg = filtered.toDataURL('image/jpeg', 0.78).split(',')[1];
      fetch('/api/vision/detect', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ camera_id: tile.cam.id, jpeg }) })
        .then(async (response) => { if (!response.ok) throw new Error((await response.json()).detail || `YOLO error ${response.status}`); return response.json(); })
        .then((result) => { if (this.focus?.id === tile.cam.id) this.showDetections(tile, result); })
        .catch((error) => { if (this.focus?.id === tile.cam.id) tile.aiState.textContent = `YOLO unavailable · ${error.message}`; })
        .finally(() => { this.visionBusy = false; this.needs = true; });
    } catch (error) {
      this.visionBusy = false; tile.aiState.textContent = `Camera capture failed · ${error.message}`;
    }
  }

  showDetections(tile, result) {
    const ctx = tile.aiCanvas.getContext('2d'), width = Number(result.width) || 320, height = Number(result.height) || 180;
    tile.aiCanvas.width = width; tile.aiCanvas.height = height; ctx.clearRect(0, 0, width, height);
    const detections = result.detections || [], people = detections.filter((d) => d.label === 'person').length;
    const modelAlarm = !!(result.fire || result.smoke);
    const eventFire = this.scenarioFire && tile.cam.floor === this.scenarioFire.floor && tile.cam.room === this.scenarioFire.roomId;
    const alarm = modelAlarm || !!eventFire; tile.classList.toggle('ai-fire', alarm);
    tile.aiState.textContent = modelAlarm
      ? `⚠ YOLO ${result.fire ? 'FIRE' : ''}${result.fire && result.smoke ? ' + ' : ''}${result.smoke ? 'SMOKE' : ''} · ${people} people`
      : eventFire ? `⚠ DETECTION · FIRE EVENT · ${people} people · YOLO has no fire box`
        : `${people} people · monitoring`;
    ctx.lineWidth = 2; ctx.font = 'bold 11px system-ui,sans-serif';
    for (const d of detections) {
      const [x1, y1, x2, y2] = d.box, hazard = d.label === 'fire' || d.label === 'smoke';
      ctx.strokeStyle = hazard ? '#ff2828' : '#31f27c'; ctx.fillStyle = ctx.strokeStyle;
      ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
      const label = `${d.label} ${Math.round(d.confidence * 100)}%`;
      ctx.fillRect(x1, Math.max(0, y1 - 15), ctx.measureText(label).width + 8, 15);
      ctx.fillStyle = '#07121b'; ctx.fillText(label, x1 + 4, Math.max(11, y1 - 4));
    }
    const hz = this.hazardFor?.(tile.cam); let fp = null, sp = null;   // FDS smoke/flame cells of this camera's room, projected into the camera image
    if (hz) {
      const cam3 = cameraFromRecord(tile.cam, width, height), seen = new Set(detections.map((d) => d.label)), right = new THREE.Vector3().setFromMatrixColumn(cam3.matrixWorld, 0);
      const box = (list, label, color, top, minPts) => {
        if (seen.has(label) || list.length < minPts) return null;
        let x1 = 1e9, y1 = 1e9, x2 = -1e9, y2 = -1e9, used = 0, sum = 0;
        for (const [x, y, z, size, a] of list) {
          const p3 = new THREE.Vector3(x, z, -y), p = p3.clone().project(cam3); if (p.z < -1 || p.z > 1) continue;
          const q = p3.clone().addScaledVector(right, size / 2).project(cam3), r = Math.abs(q.x - p.x) * width / 2, px = (p.x + 1) * width / 2, py = (1 - p.y) * height / 2;
          x1 = Math.min(x1, px - r); y1 = Math.min(y1, py - r); x2 = Math.max(x2, px + r); y2 = Math.max(y2, py + r); used++; sum += a;
        }
        if (used < minPts) return null;
        x1 = Math.max(0, x1); y1 = Math.max(0, y1); x2 = Math.min(width, x2); y2 = Math.min(height, y2); if (x2 - x1 < 6 || y2 - y1 < 6) return null;
        ctx.strokeStyle = ctx.fillStyle = color; ctx.lineWidth = 2; ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
        const pct = Math.min(99, Math.round(100 * (sum / used) / top)), text = `${label} ${pct}% · FDS`, fs = Math.max(9, Math.round(width / 90)), oldFont = ctx.font;
        ctx.font = `bold ${fs}px system-ui,sans-serif`; const ty = y1 < fs + 6 ? y1 : y1 - fs - 4;
        ctx.fillRect(x1, ty, ctx.measureText(text).width + 8, fs + 4); ctx.fillStyle = '#07121b'; ctx.fillText(text, x1 + 4, ty + fs); ctx.font = oldFont; return pct;
      };
      fp = box(hz.flame, 'fire', '#ff9a1f', 0.85, 1); sp = box(hz.smoke, 'smoke', '#d8dde6', 0.30, 3);
    }
    const yc = (label) => Math.round(100 * Math.max(0, ...detections.filter((d) => d.label === label).map((d) => d.confidence || 0)));
    const chip = (el, name, yoloOn, yoloPct, fdsPct) => {
      const on = !!yoloOn || fdsPct != null, pct = yoloOn ? yoloPct : fdsPct;
      el.textContent = `${name} detection: ${on ? `TRUE · ${pct}% (${yoloOn ? 'YOLO' : 'FDS'})` : 'FALSE'}`; el.classList.toggle('on', on);
    };
    if (tile.aiFire) { chip(tile.aiFire, 'fire', result.fire, yc('fire'), fp); chip(tile.aiSmoke, 'smoke', result.smoke, yc('smoke'), sp); }
    if (eventFire) {
      const floorZ = Number(this.scenarioFire.elevation) || 0, corners = [];
      for (const x of [this.scenarioFire.x - 0.35, this.scenarioFire.x + 0.35])
        for (const y of [this.scenarioFire.y - 0.35, this.scenarioFire.y + 0.35])
          for (const z of [floorZ + 0.05, floorZ + 1.4]) {
            const point = new THREE.Vector3(x, z, -y).project(this.cam);
            if (point.z >= -1 && point.z <= 1) corners.push([(point.x + 1) * width / 2, (1 - point.y) * height / 2]);
          }
      if (corners.length) {
        const x = Math.max(0, Math.min(...corners.map((p) => p[0]))), y = Math.max(0, Math.min(...corners.map((p) => p[1])));
        const w = Math.min(width - x, Math.max(...corners.map((p) => p[0])) - x), h = Math.min(height - y, Math.max(...corners.map((p) => p[1])) - y);
        if (w > 2 && h > 2) {
          ctx.strokeStyle = '#ff2020'; ctx.lineWidth = 3; ctx.strokeRect(x, y, w, h);
          const label = 'FIRE DETECTION · SIMULATED SOURCE'; ctx.fillStyle = '#ff2020'; ctx.fillRect(x, Math.max(0, y - 17), ctx.measureText(label).width + 8, 17);
          ctx.fillStyle = '#fff'; ctx.fillText(label, x + 4, Math.max(12, y - 4));
        }
      }
    }
    clearTimeout(tile.aiTimer); tile.aiTimer = setTimeout(() => ctx.clearRect(0, 0, width, height), 2600);  // never leave old boxes on screen
    this.onAI?.(tile.cam, result);
  }

  loop = (now) => {
    if (!this.active) return; this.raf = requestAnimationFrame(this.loop);
    const dynamic = !!(this.liveActive?.() || this.fireActive);
    const fps = dynamic ? this.liveFps : (this.focus ? Math.max(this.fps, 10) : this.fps);
    if (now - this.last < 1000 / fps) return; this.last = now;
    if (this.cycle && !this.focus && now - (this.cyc || 0) > 8000) { this.cyc = now; if (this.pages > 1) this.go(1); }
    const r = this.v.renderer, cv = r.domElement, rc = cv.getBoundingClientRect(), t = (now - this.t0) / 1000;
    if (!rc.width) return; const sz = `${rc.width}x${rc.height}`; if (sz !== this.sz) { this.sz = sz; this.needs = true; }
    if (!shouldDrawCameraWall(dynamic, this.needs)) return; this.needs = false; r.setScissorTest(true);
    r.setViewport(0, 0, rc.width, rc.height); r.setScissor(0, 0, rc.width, rc.height); r.setClearColor(0x10151f, 1); r.clear(); r.setClearColor(0x000000, 0);
    for (const tile of this.tiles) {
      const b = tile.getBoundingClientRect(), x = b.left - rc.left, y = rc.height - (b.bottom - rc.top), w = b.width, h = b.height; if (w < 4 || h < 4) continue;
      r.setViewport(x, y, w, h); r.setScissor(x, y, w, h); this.cam.aspect = w / h; this.aim(tile.cam, tile, t).updateProjectionMatrix();
      r.render(this.v.scene, this.cam);
      if (this.focus && this.visionEnabled && dynamic && now - this.lastVision >= 1200) this.inferFocused(tile);
    }
    r.setScissorTest(false);
  };
}
