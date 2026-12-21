// Evacuation run UI: "Run Evacuation" button, per-person routes, multi-highlight list and the Visualization panel.
// Routes come from the backend (/api/evac/run -> engine A* + FDS smoke), people are replayed from the stored run.
import * as THREE from 'three';

const EXIT_COLORS = [0x1876d2, 0xe28724, 0x25865c, 0xb84b48, 0x8054ad, 0x258f9b, 0xb05d82, 0x777d32];
const hex = (n) => `#${n.toString(16).padStart(6, '0')}`;
const exitColor = (id) => EXIT_COLORS[((Number(String(id || '').match(/\d+$/)?.[0] || 1)) - 1) % EXIT_COLORS.length];
const speedColor = (v) => { const f = Math.max(0, Math.min(1, (v - 1.1) / 0.5)); return (Math.round(40 + 215 * f) << 16) | (Math.round(150 - 90 * f) << 8) | Math.round(255 - 215 * f); };
const MAXPTS = 96;

const CSS = `
#evacPanel{position:fixed;right:12px;top:76px;z-index:40;width:300px;max-height:calc(100vh - 110px);overflow:auto;background:rgba(255,255,255,.96);color:#1c2430;
 border:1px solid #cfd6df;border-radius:12px;box-shadow:0 6px 24px rgba(0,0,0,.18);font:12.5px/1.4 system-ui,sans-serif;padding:10px 12px}
#evacPanel[hidden]{display:none}
#evacPanel h4{margin:0 0 4px;font-size:13px;display:flex;justify-content:space-between;align-items:center}
#evacPanel .st{font-weight:600;margin:2px 0 6px}
#evacPanel .sec{border-top:1px solid #e3e8ee;margin-top:8px;padding-top:6px}
#evacPanel label{display:flex;justify-content:space-between;align-items:center;gap:8px;margin:3px 0}
#evacPanel select,#evacPanel button{font:inherit;padding:3px 6px;border-radius:6px;border:1px solid #b9c2cf;background:#fff;color:#1c2430;cursor:pointer}
#evacPanel button.pri{background:#d9342b;color:#fff;border-color:#d9342b}
#evacPanel .row{display:flex;gap:6px;flex-wrap:wrap;margin-top:4px}
#evacPanel .hl{display:grid;grid-template-columns:12px 1fr auto;gap:6px;align-items:center;margin:3px 0}
#evacPanel .dot{width:12px;height:12px;border-radius:50%}
#evacPanel .hint{color:#667;font-size:11.5px}
#evacBtn.pulse{animation:evp 1.1s infinite;background:#d9342b!important;color:#fff!important}
@keyframes evp{50%{box-shadow:0 0 0 6px rgba(217,52,43,.35)}}
@media (prefers-color-scheme:dark){#evacPanel{background:rgba(28,34,44,.96);color:#e8edf3;border-color:#44505f}#evacPanel select,#evacPanel button{background:#2a3340;color:#e8edf3;border-color:#556}#evacPanel .sec{border-color:#3a4552}#evacPanel .hint{color:#9aa7b6}}
`;

export class EvacUI {
  constructor({ S, getLive, viewer, getPlan, getFireT, floorElev = {}, say = () => {} }) {
    Object.assign(this, { S, getLive, viewer, getPlan, getFireT, floorElev, say });
    this.run = null;            // { runId, plans: Map, exits, assembly, stats }
    this.prog = new Map();      // idx -> route segment index already passed
    this.opts = { color: 'none', paths: 'highlighted', markers: true };
    this.lines = new Map();     // idx -> THREE.Line
    this.group = new THREE.Group(); this.group.name = 'evacRoutes'; viewer.scene.add(this.group);
    this.markers = new THREE.Group(); this.markers.name = 'evacMarkers'; viewer.scene.add(this.markers);
    this.elev = floorElev['floor-1'] || 0;
    const style = document.createElement('style'); style.textContent = CSS; document.head.appendChild(style);
    this.buildUI();
    this.timer = setInterval(() => this.tick(), 250);
    this.installPicker();
  }

  // Alt + click on the ground in the 3D view shows its plan coordinates (used to place the round's start gate: build_round.py --gate x,y)
  installPicker() {
    const dom = this.viewer.renderer?.domElement; if (!dom) return;
    const ray = new THREE.Raycaster(), toast = document.createElement('div');
    toast.style.cssText = 'position:fixed;left:50%;bottom:60px;transform:translateX(-50%);z-index:70;background:#111a;color:#fff;padding:8px 14px;border-radius:10px;font:600 14px system-ui;display:none;direction:ltr';
    document.body.appendChild(toast);
    dom.addEventListener('click', (e) => {
      if (!e.altKey) return;
      const r = dom.getBoundingClientRect();
      ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), this.viewer.camera);
      const hit = ray.intersectObjects([...(this.viewer.groundMeshes || []), ...(this.viewer.solidMeshes || [])], false)[0];
      if (!hit) { toast.textContent = 'No ground under the cursor'; } else { toast.textContent = `x = ${hit.point.x.toFixed(1)}, y = ${(-hit.point.z).toFixed(1)}    →   --gate ${hit.point.x.toFixed(1)},${(-hit.point.z).toFixed(1)}`; }
      toast.style.display = 'block'; clearTimeout(this.toastT); this.toastT = setTimeout(() => { toast.style.display = 'none'; }, 12000);
    });
  }

  buildUI() {
    const ref = document.getElementById('fireClear') || document.getElementById('fireToggle');
    const btn = document.createElement('button'); btn.type = 'button'; btn.id = 'evacBtn'; btn.textContent = 'Run Evacuation';
    btn.className = document.getElementById('fireToggle')?.className || '';
    btn.title = 'Plan one route per person (floor 1, avoiding FDS smoke) and watch everybody walk to the outdoor assembly points';
    ref?.insertAdjacentElement('afterend', btn); this.btn = btn; btn.onclick = () => this.runEvacuation();
    const p = document.createElement('div'); p.id = 'evacPanel'; p.hidden = true;
    p.innerHTML = `<h4><span>Evacuation</span><button id="evacHide" title="Hide">×</button></h4>
      <div class="st" id="evacStatus">—</div><div class="hint" id="evacSub"></div>
      <div class="row"><button id="evacRestart" hidden>Restart evacuation</button></div>
      <div class="sec"><b>Highlighted people</b> <span class="hint">(click people in 3D or 2D)</span>
        <div id="evacHl" class="hint">none</div>
        <div class="row"><button id="evacClear">Clear highlights</button></div></div>
      <div class="sec"><b>Visualization</b>
        <label>Agent color <select id="evacColor"><option value="none">none</option><option value="exit">by exit</option><option value="speed">by speed</option></select></label>
        <label>Show paths <select id="evacPaths"><option value="highlighted">highlighted only</option><option value="all">all (thin)</option><option value="none">none</option></select></label>
        <label><span>Show exits &amp; assembly points</span><input type="checkbox" id="evacMarkers" checked></label></div>`;
    document.body.appendChild(p); this.panel = p;
    const $ = (id) => p.querySelector(`#${id}`);
    $('evacHide').onclick = () => { p.hidden = true; };
    $('evacClear').onclick = () => { this.getLive()?.clearSelection(); };
    $('evacRestart').onclick = () => { this.prog.clear(); this.getLive()?.restartReplay(); };
    $('evacColor').onchange = (e) => { this.opts.color = e.target.value; this.applyAgentColors(); };
    $('evacPaths').onchange = (e) => { this.opts.paths = e.target.value; this.tick(); };
    $('evacMarkers').onchange = (e) => { this.opts.markers = e.target.checked; this.markers.visible = e.target.checked; this.pushOverlay2D(); this.viewer.dirty = true; };
  }

  setStatus(t, sub = '') { this.panel.hidden = false; this.panel.querySelector('#evacStatus').textContent = t; this.panel.querySelector('#evacSub').textContent = sub; }
  onFireDetected() { this.btn.classList.add('pulse'); this.setStatus('Fire detected', 'Press "Run Evacuation" to plan one route per person.'); }

  async runEvacuation() {
    const live = this.getLive(), S = this.S;
    if (!live?.running) { this.setStatus('Start the simulation first', 'Press "Start Simulation", then start the FDS fire.'); return; }
    if (!S.fire) { this.setStatus('No fire yet', 'Press "Start FDS fire", then "Run Evacuation".'); return; }
    this.btn.disabled = true; this.btn.classList.remove('pulse');
    const people = [...live.people.values()].map((p) => ({ idx: p.idx, x: p.x, y: p.y, floor: p.floor, z: p.z || 0 }));
    const fireT = Number(this.getFireT?.() ?? 0) || 0;
    this.setStatus(`Planning routes for ${people.filter((p) => p.floor === 'floor-1').length} people…`, 'Engine A* + FDS smoke · the first run can take ~20 s while the floor grid is built.');
    const t0 = performance.now();
    try {
      const body = { source_run_id: live.runId, people, fire_elapsed_s: fireT + 2.0, room: S.fire.roomId,
        fire: { room: S.fire.room, roomId: S.fire.roomId, x: S.fire.x, y: S.fire.y, floor: S.fire.floor, detected_by: S.fireDetect?.event_id || 'manual', pressed_at_fire_t: fireT } };
      const res = await fetch('/api/evac/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `request failed (${res.status})`);
      const planRes = await fetch(`/api/evac/plan?run_id=${data.run_id}`); const planJson = await planRes.json();
      const plans = new Map((planJson.plans || []).map((p) => [p.idx, p]));
      this.run = { runId: data.run_id, plans, exits: data.exits || [], assembly: data.assembly || [], stats: data.stats || {} };
      this.prog.clear(); this.buildMarkers();
      fetch('/api/sim/stop', { method: 'POST' }).catch(() => {});
      live.playReplay(data.run_id, { loop: false });
      const st = this.run.stats;
      this.setStatus('Evacuation running', `${st.routed}/${st.on_floor_1} routes planned in ${((performance.now() - t0) / 1000).toFixed(1)} s · ${st.no_route} with no route`);
      this.panel.querySelector('#evacRestart').hidden = false;
      this.applyAgentColors();
      console.info('AEGIS evacuation stats', st);
    } catch (e) { this.setStatus('Evacuation could not start', e.message); }
    finally { this.btn.disabled = false; }
  }

  reset() {
    this.run = null; this.prog.clear(); this.clearLines(); this.clearMarkers(); this.getPlan()?.setEvacOverlay(null);
    this.getLive()?.setAgentColors(null); this.panel.hidden = true; this.btn.classList.remove('pulse');
  }

  // ---- markers: exits and assembly points
  clearMarkers() { for (const c of [...this.markers.children]) { this.markers.remove(c); c.traverse?.((o) => { o.geometry?.dispose?.(); o.material?.map?.dispose?.(); o.material?.dispose?.(); }); } }
  label(text, color, w = 2.3) {
    const cv = document.createElement('canvas'); cv.width = 256; cv.height = 64; const c = cv.getContext('2d');
    c.fillStyle = color; c.beginPath(); c.roundRect(4, 4, 248, 56, 14); c.fill();
    c.fillStyle = '#fff'; c.font = 'bold 30px system-ui,sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText(text, 128, 33);
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(cv), transparent: true, depthTest: false }));
    sp.scale.set(w, w / 4, 1); sp.renderOrder = 20; return sp;
  }
  buildMarkers() {
    this.clearMarkers(); if (!this.run) return;
    for (const e of this.run.exits) {
      const col = exitColor(e.id), m = new THREE.Mesh(new THREE.CylinderGeometry(0.3, 0.3, 2.6, 16), new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: 0.85 }));
      m.position.set(e.x, this.elev + 1.3, -e.y); this.markers.add(m);
      const l = this.label(e.id, hex(col)); l.position.set(e.x, this.elev + 3.3, -e.y); this.markers.add(l);
    }
    for (const a of this.run.assembly) {
      const ring = new THREE.Mesh(new THREE.RingGeometry(a.radius - 0.18, a.radius, 48), new THREE.MeshBasicMaterial({ color: 0x1fa86a, transparent: true, opacity: 0.9, side: THREE.DoubleSide, depthWrite: false }));
      ring.rotation.x = -Math.PI / 2; ring.position.set(a.x, this.elev + 0.06, -a.y); this.markers.add(ring);
      const disc = new THREE.Mesh(new THREE.CircleGeometry(a.radius - 0.18, 48), new THREE.MeshBasicMaterial({ color: 0x1fa86a, transparent: true, opacity: 0.14, side: THREE.DoubleSide, depthWrite: false }));
      disc.rotation.x = -Math.PI / 2; disc.position.set(a.x, this.elev + 0.05, -a.y); this.markers.add(disc);
      const l = this.label(`${a.id} assembly`, '#17855a', 3.0); l.position.set(a.x, this.elev + 2.2, -a.y); this.markers.add(l);
    }
    this.markers.visible = this.opts.markers; this.viewer.dirty = true;
  }

  // ---- agent colours
  applyAgentColors() {
    const live = this.getLive(); if (!live) return;
    if (this.opts.color === 'none' || !this.run) { live.setAgentColors(null); return; }
    const m = new Map();
    for (const [idx, p] of this.run.plans) {
      if (!p.exit_id) continue;
      m.set(idx, this.opts.color === 'exit' ? exitColor(p.exit_id) : speedColor(p.speed));
    }
    live.setAgentColors(m);
  }

  // ---- routes: remaining part only, from the person's CURRENT position
  remaining(idx, person) {
    const plan = this.run?.plans.get(idx); if (!plan || !plan.waypoints?.length) return null;
    const w = plan.waypoints; let k = this.prog.get(idx) || 0, best = Infinity, bk = k;
    for (let i = k; i < Math.min(w.length - 1, k + 10); i++) {
      const ax = w[i].x, ay = w[i].y, bx = w[i + 1].x, by = w[i + 1].y, dx = bx - ax, dy = by - ay, L = dx * dx + dy * dy || 1e-9;
      const f = Math.max(0, Math.min(1, ((person.x - ax) * dx + (person.y - ay) * dy) / L)), d = Math.hypot(person.x - (ax + f * dx), person.y - (ay + f * dy));
      if (d < best - 1e-6) { best = d; bk = i; }
    }
    this.prog.set(idx, bk);
    const out = [{ x: person.x, y: person.y }];
    for (let i = bk + 1; i < w.length; i++) out.push(w[i]);
    return out.length > 1 ? out : null;
  }
  clearLines() { for (const l of this.lines.values()) { this.group.remove(l); l.geometry.dispose(); l.material.dispose(); } this.lines.clear(); }
  line(idx, color, thin) {
    let l = this.lines.get(idx);
    if (!l) {
      const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(MAXPTS * 3), 3)); g.setDrawRange(0, 0);
      l = new THREE.Line(g, new THREE.LineBasicMaterial({ color, transparent: true, opacity: thin ? 0.35 : 1, depthTest: false })); l.renderOrder = 12; l.frustumCulled = false;
      this.group.add(l); this.lines.set(idx, l);
    }
    l.material.color.setHex(color); l.material.opacity = thin ? 0.3 : 1; return l;
  }
  setLine(l, pts) {
    const a = l.geometry.attributes.position, n = Math.min(pts.length, MAXPTS);
    for (let i = 0; i < n; i++) a.setXYZ(i, pts[i].x, this.elev + 0.14, -pts[i].y);
    a.needsUpdate = true; l.geometry.setDrawRange(0, n);
  }

  pushOverlay2D(routes = [], marks = []) {
    const plan = this.getPlan(); if (!plan) return;
    plan.setEvacOverlay(this.run ? { routes, marks, exits: this.opts.markers ? this.run.exits.map((e) => ({ ...e, color: hex(exitColor(e.id)) })) : [], assembly: this.opts.markers ? this.run.assembly : [] } : null,
      this.S.view === '2d');
  }

  tick() {
    const live = this.getLive(); if (!live?.running) return;
    const sel = live.selected, people = live.people;
    // highlighted list + summary
    const hl = this.panel.querySelector('#evacHl');
    if (!sel.size) hl.textContent = 'none';
    else hl.innerHTML = [...sel].map(([idx, col]) => {
      const p = people.get(idx), plan = this.run?.plans.get(idx), rem = p && this.run ? this.remaining(idx, p) : null;
      let left = 0; if (rem) for (let i = 0; i < rem.length - 1; i++) left += Math.hypot(rem[i + 1].x - rem[i].x, rem[i + 1].y - rem[i].y);
      const status = !p ? '' : p.activity === 'safe' ? 'at assembly' : p.activity === 'evacuating' ? (p.state === 0 ? 'walking' : 'waiting at door') : (plan && !plan.exit_id ? 'no route' : 'idle');
      const info = plan?.exit_id ? `${plan.exit_id} → ${plan.assembly} · ${p?.activity === 'safe' ? 'done' : left.toFixed(0) + ' m left'} · ${status}` : status || 'no plan yet';
      return `<div class="hl"><span class="dot" style="background:${hex(col)}"></span><span><b>${p?.name || 'P' + (idx + 1)}</b><br><span class="hint">${info}</span></span><span class="hint">${plan ? plan.risk : ''}</span></div>`;
    }).join('');
    if (!this.run) { this.clearLines(); this.pushOverlay2D(); return; }
    // HUD
    const arrived = [...people.values()].filter((p) => p.activity === 'safe').length, total = [...this.run.plans.values()].filter((p) => p.exit_id).length;
    const t = live.t || 0;
    this.panel.querySelector('#evacStatus').textContent = arrived >= total && total ? `Everyone is at the assembly points (${arrived}/${total}) · ${t.toFixed(0)} s` : `Evacuation · ${arrived}/${total} at safe point · t = ${t.toFixed(0)} s`;
    // routes (3D lines + 2D overlay): remaining part only
    const want = new Set(), routes2d = [];
    const mode = this.opts.paths;
    const ids = mode === 'all' ? [...people.keys()] : mode === 'highlighted' ? [...sel.keys()] : [];
    for (const idx of ids) {
      const p = people.get(idx), plan = this.run.plans.get(idx); if (!p || !plan?.exit_id) continue;
      const pts = p.activity === 'safe' ? [{ x: p.x, y: p.y }, { x: p.x + 0.01, y: p.y }] : this.remaining(idx, p); if (!pts) continue;
      const thin = mode === 'all' && !sel.has(idx), color = sel.get(idx) ?? exitColor(plan.exit_id);
      this.setLine(this.line(idx, color, thin), pts); want.add(idx);
      if (!thin && plan.waypoints?.length > 1) {      // whole planned route, faint: shows where the person already walked
        const wk = `w${idx}`, wl = this.line(wk, color, true); this.setLine(wl, [{ x: plan.waypoints[0].x, y: plan.waypoints[0].y }, ...plan.waypoints.slice(1)]); want.add(wk);
        routes2d.push({ idx: wk, color: hex(color), thin: true, pts: plan.waypoints.slice(0, MAXPTS) });
      }
      routes2d.push({ idx, color: hex(color), thin, pts: pts.slice(0, MAXPTS) });
    }
    for (const [idx, l] of this.lines) if (!want.has(idx)) { this.group.remove(l); l.geometry.dispose(); l.material.dispose(); this.lines.delete(idx); }
    const marks = [...sel].map(([idx, col]) => { const p = people.get(idx); return p ? { x: p.x, y: p.y, label: p.name || `P${idx + 1}`, color: hex(col) } : null; }).filter(Boolean);
    this.pushOverlay2D(routes2d, marks);
    this.viewer.dirty = true;
  }

  onSelectEvent(p) { if (this.run) this.applyAgentColors(); this.tick(); }
}
