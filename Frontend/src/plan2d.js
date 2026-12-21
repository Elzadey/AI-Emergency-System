// Interactive 2D floor plan renderer. Geometry = horizontal section of the IFC meshes (plans.json),
// room polygons = voids enclosed by that section (rooms.json). Same element GlobalIds as the 3D model.
const STYLE = {
  IfcPlate: ['#bfe0f4', null], IfcMember: ['#9aa3ad', null], IfcRailing: [null, '#7d8791'], IfcBuildingElementProxy: ['#c9ad7d', null],
  IfcStairFlight: ['#7cc79b', '#2e9e5b'], IfcRampFlight: ['#7cc79b', '#2e9e5b'], IfcCovering: ['#dddddd', null], IfcSlab: ['#d6d6d6', null],
  IfcWall: ['#2a2e35', null], IfcWallStandardCase: ['#2a2e35', null], IfcCurtainWall: ['#4a90c2', null], IfcColumn: ['#0d0f12', null],
  IfcWindow: ['#2f8fe0', null], IfcDoor: ['#c4562b', null],
};
const ORDER = ['IfcSlab', 'IfcCovering', 'IfcPlate', 'IfcMember', 'IfcRailing', 'IfcBuildingElementProxy', 'IfcStairFlight', 'IfcRampFlight',
  'IfcWall', 'IfcWallStandardCase', 'IfcCurtainWall', 'IfcColumn', 'IfcWindow', 'IfcDoor'];
const MINOR = new Set(['IfcRailing', 'IfcMember', 'IfcPlate']);
const HIT_PRIORITY = ['IfcDoor', 'IfcWindow', 'IfcStairFlight', 'IfcRampFlight', 'IfcColumn', 'IfcWall', 'IfcWallStandardCase', 'IfcCurtainWall'];
const EXIT_ROUTE_COLORS = ['#1876d2', '#e28724', '#25865c', '#b84b48', '#8054ad', '#258f9b', '#b05d82', '#777d32'];
const routeColor = (exitId) => { const n = Number(String(exitId || '').match(/\d+$/)?.[0] || 1); return EXIT_ROUTE_COLORS[(n - 1) % EXIT_ROUTE_COLORS.length]; };

function pip(ring, x, y) {
  let c = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) c = !c;
  }
  return c;
}
const inPoly = (rings, x, y) => pip(rings[0], x, y) && !rings.slice(1).some((h) => pip(h, x, y));

export class Plan2D {
  constructor(canvas, scaleBar, { onSelect, onAgentSelect, onWorldClick, mini = false }) {
    this.mini = mini; this.onWorldClick = onWorldClick; this.marker = null; this.pins = [];
    this.cv = canvas; this.ctx = canvas.getContext('2d'); this.scaleBar = scaleBar; this.onSelect = onSelect; this.onAgentSelect = onAgentSelect;
    this.v = { s: 5, tx: 0, ty: 0 }; this.els = []; this.rooms = []; this.sel = null; this.hover = null; this.opts = { rooms: true, minor: true };
    this.agents = []; this.evacuationRoutes = []; this.heatmap = false; this.floor = null; this.track = []; this.fire = null; this.evacOverlay = null;
    this.pending = false;
    new ResizeObserver(() => this.resize()).observe(canvas);
    if (mini) {
      canvas.style.cursor = 'crosshair';
      canvas.addEventListener('pointerup', (e) => { const r = canvas.getBoundingClientRect(); this.onWorldClick?.((e.clientX - r.left - this.v.tx) / this.v.s, -(e.clientY - r.top - this.v.ty) / this.v.s); });
      return;
    }
    canvas.addEventListener('wheel', (e) => {
      e.preventDefault(); const r = canvas.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top;
      const k = Math.exp(-e.deltaY * 0.0016), s = Math.min(Math.max(this.v.s * k, this.minS * 0.5), 600), f = s / this.v.s;
      this.v.tx = px - (px - this.v.tx) * f; this.v.ty = py - (py - this.v.ty) * f; this.v.s = s; this.draw();
    }, { passive: false });
    let drag = null;
    canvas.addEventListener('pointerdown', (e) => { drag = { x: e.clientX, y: e.clientY, tx: this.v.tx, ty: this.v.ty, moved: false }; canvas.setPointerCapture(e.pointerId); canvas.classList.add('drag'); });
    canvas.addEventListener('pointermove', (e) => {
      if (drag) {
        const dx = e.clientX - drag.x, dy = e.clientY - drag.y; if (Math.hypot(dx, dy) > 4) drag.moved = true;
        if (drag.moved) { this.v.tx = drag.tx + dx; this.v.ty = drag.ty + dy; this.draw(); }
      } else { const h = this.pick(e); if (h?.id !== this.hover?.id) { this.hover = h; canvas.style.cursor = h ? 'pointer' : 'grab'; this.draw(); } }
    });
    canvas.addEventListener('pointerup', (e) => {
      canvas.classList.remove('drag'); const was = drag; drag = null;
      if (was && !was.moved) this.onSelect?.(this.pick(e));
    });
  }

  resize() {
    const dpr = window.devicePixelRatio || 1, r = this.cv.getBoundingClientRect(); if (!r.width) return;
    this.cv.width = Math.round(r.width * dpr); this.cv.height = Math.round(r.height * dpr); this.dpr = dpr; this.draw();
  }

  setData(elements, rooms) {
    const mk = (polys) => { const p = new Path2D(); for (const rings of polys) for (const r of rings) { r.forEach(([x, y], i) => (i ? p.lineTo(x, y) : p.moveTo(x, y))); p.closePath(); } return p; };
    const bb = (polys) => { let a = 1e9, b = 1e9, c = -1e9, d = -1e9; for (const rings of polys) for (const [x, y] of rings[0]) { a = Math.min(a, x); b = Math.min(b, y); c = Math.max(c, x); d = Math.max(d, y); } return [a, b, c, d]; };
    this.els = elements.map((e) => ({ id: e.id, type: e.type, name: e.name, polys: e.polys, path: mk(e.polys), box: bb(e.polys) }))
      .sort((a, b) => ORDER.indexOf(a.type) - ORDER.indexOf(b.type));
    this.rooms = rooms.map((r) => ({ ...r, kindOf: 'room', polys: [[r.polygon]], path: mk([[r.polygon]]), box: bb([[r.polygon]]) }));
    this.sel = null; this.hover = null; this.fit(false);
  }
  setOptions(o) { Object.assign(this.opts, o); this.draw(); }
  setAgents(agents) { this.agents = agents || []; this.draw(); }
  setEvacuationRoutes(routes, selectedIdx = null, exits = []) { this.evacuationRoutes = routes || []; this.routeExits = exits || []; this.selectedEvacuationIdx = selectedIdx == null ? null : Number(selectedIdx); this.draw(); }
  setHeatmap(on) { this.heatmap = !!on; this.draw(); }
  setTrack(track) { this.track = track || []; this.draw(); }
  setEvacOverlay(o, redraw = true) { this.evacOverlay = o || null; if (redraw) this.draw(); }
  setFire(fire) { this.fire = fire; this.draw(); }
  setSelection(id) { this.sel = id; this.draw(); }
  setPins(pins) { this.pins = pins; this.draw(); }
  panTo(x, y, s) { const r = this.cv.getBoundingClientRect(); if (s) this.v.s = Math.max(this.minS, s); this.v.tx = r.width / 2 - x * this.v.s; this.v.ty = r.height / 2 + y * this.v.s; this.draw(); }
  setMarker(x, y, yaw) { this.marker = [x, y, yaw]; this.draw(); }
  follow(x, y, yaw, s = 9) {
    const r = this.cv.getBoundingClientRect(); this.marker = [x, y, yaw];
    this.v = { s, tx: r.width / 2 - x * s, ty: r.height / 2 + y * s }; this.draw();
  }

  fit(redraw = true) {
    const core = this.els.filter((e) => ['IfcWall', 'IfcWallStandardCase', 'IfcDoor', 'IfcColumn'].includes(e.type));
    const src = core.length ? core : this.els; if (!src.length) return;
    const q = (a, p) => a.slice().sort((x, y) => x - y)[Math.floor((a.length - 1) * p)];
    const x0 = q(src.map((e) => e.box[0]), 0.005), y0 = q(src.map((e) => e.box[1]), 0.005), x1 = q(src.map((e) => e.box[2]), 0.995), y1 = q(src.map((e) => e.box[3]), 0.995);
    this.bounds = [x0, y0, x1, y1]; const r = this.cv.getBoundingClientRect(), m = 40;
    const s = Math.min((r.width - 2 * m) / (x1 - x0), (r.height - 2 * m) / (y1 - y0)); this.minS = s;
    this.v = { s, tx: m + (r.width - 2 * m - (x1 - x0) * s) / 2 - x0 * s, ty: m + (r.height - 2 * m - (y1 - y0) * s) / 2 + y1 * s };
    if (redraw) this.draw();
  }
  focusOn(id) {
    const t = this.rooms.find((r) => r.id === id) || this.els.find((e) => e.id === id); if (!t) return false;
    const r = this.cv.getBoundingClientRect(), cx = (t.box[0] + t.box[2]) / 2, cy = (t.box[1] + t.box[3]) / 2;
    const w = Math.max(t.box[2] - t.box[0], 1), h = Math.max(t.box[3] - t.box[1], 1);
    const s = Math.min(Math.max(Math.min(r.width / (w * 2.2), r.height / (h * 2.2)), this.minS), 120);
    this.v = { s, tx: r.width / 2 - cx * s, ty: r.height / 2 + cy * s }; this.sel = id; this.draw(); return true;
  }

  pick(e) {
    const r0 = this.cv.getBoundingClientRect(), sx = e.clientX - r0.left, sy = e.clientY - r0.top;
    const agent = this.agents.find((p) => (this.floor == null || p.floor === this.floor) && Math.hypot(p.x * this.v.s + this.v.tx - sx, -p.y * this.v.s + this.v.ty - sy) <= 12);
    if (agent) return { kind: 'agent', id: agent.idx, idx: agent.idx };
    for (let i = this.pins.length - 1; i >= 0; i--) { const p = this.pins[i]; if (Math.hypot(p.x * this.v.s + this.v.tx - sx, -p.y * this.v.s + this.v.ty - sy) <= 13) return { kind: 'pin', id: p.id }; }
    const r = this.cv.getBoundingClientRect(), x = (e.clientX - r.left - this.v.tx) / this.v.s, y = -(e.clientY - r.top - this.v.ty) / this.v.s;
    const tol = 3 / this.v.s, hits = [];
    for (const el of this.els) {
      if (!this.opts.minor && MINOR.has(el.type)) continue; if (el.type === 'IfcSlab' || el.type === 'IfcCovering') continue;
      const b = el.box; if (x < b[0] - tol || x > b[2] + tol || y < b[1] - tol || y > b[3] + tol) continue;
      if ([[x, y], [x + tol, y], [x - tol, y], [x, y + tol], [x, y - tol]].some(([a, b]) => el.polys.some((p) => inPoly(p, a, b))))
        hits.push(el);
    }
    hits.sort((a, b) => HIT_PRIORITY.indexOf(a.type) - HIT_PRIORITY.indexOf(b.type));
    const el = hits.find((h) => HIT_PRIORITY.includes(h.type)) || hits[0];
    if (el) return { kind: 'element', id: el.id, type: el.type };
    if (this.opts.rooms) { const rm = this.rooms.find((q) => x >= q.box[0] && x <= q.box[2] && y >= q.box[1] && y <= q.box[3] && inPoly(q.polys[0], x, y)); if (rm) return { kind: 'room', id: rm.id }; }
    return null;
  }

  draw() { if (this.pending) return; this.pending = true; requestAnimationFrame(() => { this.pending = false; this.render(); }); }
  render() {
    const c = this.ctx, d = this.dpr || 1, { s, tx, ty } = this.v, W = this.cv.width / d, H = this.cv.height / d;
    c.setTransform(1, 0, 0, 1, 0, 0); c.fillStyle = '#f4f6f8'; c.fillRect(0, 0, this.cv.width, this.cv.height);
    c.setTransform(d * s, 0, 0, -d * s, d * tx, d * ty);
    const vx0 = -tx / s, vx1 = (W - tx) / s, vy1 = ty / s, vy0 = (ty - H) / s, px = 1 / s;
    const vis = (b) => !(b[2] < vx0 || b[0] > vx1 || b[3] < vy0 || b[1] > vy1);
    if (this.opts.rooms) {
      for (const r of this.rooms) {
        if (!vis(r.box)) continue;
        c.fillStyle = r.id === this.sel ? '#ffcf4d' : r.id === this.hover?.id ? '#cfe8fb' : r.kind === 'open_space' ? '#e4efe0' : '#eaf0f6'; c.fill(r.path, 'evenodd');
      }
    }
    if (this.heatmap) {
      for (const p of this.agents) {
        if (this.floor != null && p.floor !== this.floor) continue;
        const x = p.x * s, y = p.y * s, radius = 26 / s;
        const g = c.createRadialGradient(x, y, 0, x, y, radius);
        g.addColorStop(0, 'rgba(255,35,20,.56)'); g.addColorStop(.42, 'rgba(255,196,0,.34)'); g.addColorStop(1, 'rgba(20,210,255,0)');
        c.fillStyle = g; c.beginPath(); c.arc(x, y, radius, 0, Math.PI * 2); c.fill();
      }
    }
    for (const e of this.els) {
      if (!vis(e.box)) continue; if (!this.opts.minor && MINOR.has(e.type)) continue;
      const [fill, stroke] = STYLE[e.type] || ['#c05ad0', null];
      if (fill) { c.fillStyle = fill; c.fill(e.path, 'evenodd'); }
      if (stroke) { c.strokeStyle = stroke; c.lineWidth = Math.max(px, 1 * px); c.stroke(e.path); }
      if (e.id === this.sel || e.id === this.hover?.id) {
        c.lineWidth = (e.id === this.sel ? 3 : 1.5) * px; c.strokeStyle = e.id === this.sel ? '#ff5a00' : '#19b5ff'; c.stroke(e.path);
        if (e.id === this.sel) { c.fillStyle = '#ff5a0066'; c.fill(e.path, 'evenodd'); }
      }
    }
    if (this.opts.rooms) {
      for (const r of this.rooms) {
        if (r.id === this.sel) { c.lineWidth = 3 * px; c.strokeStyle = '#ff5a00'; c.stroke(r.path); }
        else if (r.id === this.hover?.id) { c.lineWidth = 1.5 * px; c.strokeStyle = '#19b5ff'; c.stroke(r.path); }
      }
    }
    for (const p of this.agents) {
      if (this.floor != null && p.floor !== this.floor) continue;
      const X = p.x * s + tx, Y = -p.y * s + ty; if (X < -14 || Y < -14 || X > W + 14 || Y > H + 14) continue;
      c.beginPath(); c.arc(X, Y, 4.5, 0, Math.PI * 2); c.fillStyle = p.activity === 'walk' ? '#167de0' : '#e58a1f'; c.fill();
      c.lineWidth = 1.5; c.strokeStyle = '#fff'; c.stroke();
    }
    const legendExits = new Set((this.routeExits || []).map((e) => e.id)), exitMarkers = new Set(); let hasNoRoute = false;
    for (const route of this.evacuationRoutes) {
      legendExits.add(route.exit_id);
      if (route.status === 'no_route' || route.route_status === 'no_route') {
        hasNoRoute = true;
        const p = route.current_position || route.waypoints?.[0];
        if (p) { const x = p[0] ?? p.x, y = p[1] ?? p.y;
          c.beginPath(); c.arc(x, y, 5 / s, 0, Math.PI * 2); c.fillStyle = '#ff8b24'; c.fill(); c.strokeStyle = '#713600'; c.lineWidth = 1 / s; c.stroke(); }
        continue;
      }
      if (['arrived', 'completed'].includes(route.status) || route.route_status === 'completed') continue;
      const selected = Number(route.idx) === this.selectedEvacuationIdx;
      c.strokeStyle = routeColor(route.exit_id); c.globalAlpha = selected ? 0.98 : (this.selectedEvacuationIdx == null ? 0.48 : 0.14);
      c.lineWidth = Math.max((selected ? 4 : 1.6) * px, (selected ? 3 : 1.2) / s);
      c.lineCap = 'round'; c.lineJoin = 'round'; c.setLineDash([]);
      let run = [];
      const strokeRun = () => {
        if (run.length > 1) { c.beginPath(); run.forEach((p, i) => { if (i) c.lineTo(p.x, p.y); else c.moveTo(p.x, p.y); }); c.stroke(); }
        run = [];
      };
      for (const point of route.waypoints || []) {
        if (this.floor != null && point.floor !== this.floor) { strokeRun(); continue; }
        if (run.length && run[run.length - 1].floor !== point.floor) strokeRun();
        run.push(point);
      }
      strokeRun(); c.globalAlpha = 1;
      if (selected && route.waypoints?.length) {
        const start = route.waypoints[0]; c.font = `bold ${10 / s}px system-ui`; c.textAlign = 'left'; c.textBaseline = 'bottom';
        c.lineWidth = 2 / s; c.strokeStyle = 'rgba(255,255,255,.95)'; c.strokeText(`P${route.idx}`, start.x + 0.12, start.y + 0.18);
        c.fillStyle = routeColor(route.exit_id); c.fillText(`P${route.idx}`, start.x + 0.12, start.y + 0.18);
      }
      const destination = [...(route.waypoints || [])].reverse().find((p) => this.floor == null || p.floor === this.floor);
      if (destination && route.exit_id && !(this.routeExits || []).some((e) => e.id === route.exit_id) && !exitMarkers.has(route.exit_id)) {
        exitMarkers.add(route.exit_id);
        c.beginPath(); c.arc(destination.x, destination.y, 4 / s, 0, Math.PI * 2); c.fillStyle = routeColor(route.exit_id); c.fill();
        c.font = `bold ${10 / s}px system-ui`; c.textAlign = 'left'; c.lineWidth = 3 / s;
        c.strokeStyle = 'rgba(255,255,255,.9)'; c.strokeText(route.exit_id, destination.x + 5 / s, destination.y - 4 / s);
        c.fillStyle = routeColor(route.exit_id); c.fillText(route.exit_id, destination.x + 5 / s, destination.y - 4 / s);
      }
    }
    for (const exit of this.routeExits || []) {
      c.beginPath(); c.arc(exit.x, exit.y, 5 / s, 0, Math.PI * 2); c.fillStyle = routeColor(exit.id); c.fill();
      c.lineWidth = 1.5 / s; c.strokeStyle = '#fff'; c.stroke();
      c.font = `bold ${10 / s}px system-ui`; c.textAlign = 'left'; c.textBaseline = 'bottom';
      c.lineWidth = 2 / s; c.strokeStyle = 'rgba(255,255,255,.95)'; c.strokeText(exit.id, exit.x + 0.14, exit.y + 0.18);
      c.fillStyle = routeColor(exit.id); c.fillText(exit.id, exit.x + 0.14, exit.y + 0.18);
    }
    if (this.blockedCells?.length && (this.floor == null || this.floor === 'floor-1')) {
      c.fillStyle = 'rgba(60,60,68,.20)'; const half = 0.25;
      for (const [x, y] of this.blockedCells) c.fillRect(x - half, y - half, half * 2, half * 2);
    }
    c.globalAlpha = 1; c.setTransform(d, 0, 0, d, 0, 0);
    const legend = [...legendExits].filter(Boolean).sort();
    if (legend.length || hasNoRoute) {
      c.font = '10px system-ui'; c.textAlign = 'left'; c.textBaseline = 'middle';
      let x = 10, y = 16;
      for (const exit of legend) {
        const w = c.measureText(exit).width + 22;
        c.fillStyle = 'rgba(255,255,255,.88)'; c.fillRect(x - 4, y - 9, w, 18);
        c.fillStyle = routeColor(exit); c.beginPath(); c.arc(x + 2, y, 3, 0, Math.PI * 2); c.fill();
        c.fillStyle = '#26313d'; c.fillText(exit, x + 9, y); x += w + 4;
        if (x > W - 70) { x = 10; y += 20; }
      }
      if (hasNoRoute) {
        c.fillStyle = 'rgba(255,255,255,.88)'; c.fillRect(x - 4, y - 9, 84, 18);
        c.fillStyle = '#ff8b24'; c.beginPath(); c.arc(x + 2, y, 3, 0, Math.PI * 2); c.fill();
        c.fillStyle = '#26313d'; c.fillText('no safe route', x + 9, y);
      }
    }
    c.setTransform(d * s, 0, 0, -d * s, d * tx, d * ty);
    if (this.fire && (this.floor == null || this.fire.floor === this.floor)) {
      const X = this.fire.x * s + tx, Y = -this.fire.y * s + ty;
      c.beginPath(); c.arc(X, Y, 12, 0, Math.PI * 2); c.fillStyle = '#e33b24'; c.fill();
      c.lineWidth = 3; c.strokeStyle = '#ffd34e'; c.stroke(); c.fillStyle = '#fff'; c.font = 'bold 13px system-ui'; c.textAlign = 'center'; c.fillText('!', X, Y + 5);
    }
    const track = this.track.filter((p) => this.floor == null || p.floor === this.floor);
    if (track.length > 1) {
      c.beginPath(); track.forEach((p, i) => { const X = p.x * s + tx, Y = -p.y * s + ty; if (i) c.lineTo(X, Y); else c.moveTo(X, Y); });
      c.strokeStyle = '#e52fbd'; c.lineWidth = 3; c.setLineDash([7, 4]); c.stroke(); c.setLineDash([]);
    }
    const ov = this.evacOverlay;   // evacuation run: highlighted routes, exits, assembly points, highlighted people
    if (ov && (this.floor == null || this.floor === 'floor-1')) {
      for (const r of ov.routes || []) {
        if (!r.pts || r.pts.length < 2) continue;
        c.beginPath(); r.pts.forEach((p, i) => { if (i) c.lineTo(p.x, p.y); else c.moveTo(p.x, p.y); });
        c.strokeStyle = r.color; c.globalAlpha = r.thin ? 0.3 : 0.95; c.lineWidth = (r.thin ? 1 : 3) / s; c.setLineDash(r.thin ? [] : [8 / s, 4 / s]); c.stroke(); c.setLineDash([]); c.globalAlpha = 1;
      }
      for (const a of ov.assembly || []) {
        c.beginPath(); c.arc(a.x, a.y, a.radius, 0, Math.PI * 2); c.fillStyle = 'rgba(31,168,106,.15)'; c.fill(); c.lineWidth = 2 / s; c.strokeStyle = '#17855a'; c.stroke();
      }
      for (const e of ov.exits || []) {
        c.beginPath(); c.arc(e.x, e.y, 5 / s, 0, Math.PI * 2); c.fillStyle = e.color; c.fill(); c.lineWidth = 1.5 / s; c.strokeStyle = '#fff'; c.stroke();
      }
      for (const m of ov.marks || []) {
        c.beginPath(); c.arc(m.x, m.y, 8 / s, 0, Math.PI * 2); c.lineWidth = 3 / s; c.strokeStyle = m.color; c.stroke();
      }
    }
    c.setTransform(d, 0, 0, d, 0, 0); c.font = '11px system-ui'; c.textAlign = 'center'; c.fillStyle = '#334';
    if (ov && (this.floor == null || this.floor === 'floor-1')) {
      c.font = 'bold 11px system-ui'; c.textAlign = 'left'; c.textBaseline = 'bottom';
      const put = (txt, x, y, col) => { const X = x * s + tx + 7, Y = -y * s + ty - 6; c.lineWidth = 3; c.strokeStyle = 'rgba(255,255,255,.95)'; c.strokeText(txt, X, Y); c.fillStyle = col; c.fillText(txt, X, Y); };
      for (const e of ov.exits || []) put(e.id, e.x, e.y, e.color);
      for (const a of ov.assembly || []) put(`${a.id} assembly`, a.x, a.y, '#17855a');
      for (const m of ov.marks || []) put(m.label, m.x, m.y, m.color);
      c.textBaseline = 'alphabetic'; c.textAlign = 'center';
    }
    if (this.opts.rooms) {
      for (const r of this.rooms) {
        const w = (r.box[2] - r.box[0]) * s, h = (r.box[3] - r.box[1]) * s; if (w < 70 || h < 30 || !vis(r.box)) continue;
        const X = r.centroid[0] * s + tx, Y = -r.centroid[1] * s + ty; c.fillText(r.name, X, Y); c.fillStyle = '#667'; c.fillText(`${r.area_m2.toFixed(1)} m²`, X, Y + 13); c.fillStyle = '#334';
      }
    }
    for (const p of this.pins) {
      const X = p.x * s + tx, Y = -p.y * s + ty; if (X < -20 || Y < -20 || X > W + 20 || Y > H + 20) continue;
      c.beginPath(); c.arc(X, Y, p.selected ? 13 : 10.5, 0, 7); c.fillStyle = p.color; c.fill(); c.lineWidth = p.selected ? 4 : 2; c.strokeStyle = p.selected ? '#ff6a2b' : '#ffffff'; c.stroke();
      c.fillStyle = '#fff'; c.font = 'bold 10px system-ui'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText(p.text, X, Y + 0.5); c.textBaseline = 'alphabetic';
    }
    if (this.marker) {
      const [mx, my, yaw] = this.marker, X = mx * s + tx, Y = -my * s + ty, a = -yaw;
      c.fillStyle = 'rgba(255,106,43,0.35)'; c.strokeStyle = '#ff6a2b'; c.lineWidth = 1.5;
      c.beginPath(); c.moveTo(X, Y); c.arc(X, Y, 44, a - 0.55, a + 0.55); c.closePath(); c.fill(); c.stroke();
      c.fillStyle = '#ff6a2b'; c.strokeStyle = '#fff'; c.lineWidth = 2; c.beginPath(); c.arc(X, Y, 6, 0, 7); c.fill(); c.stroke();
    }
    if (!this.scaleBar) return;
    const nice = [0.5, 1, 2, 5, 10, 20, 50, 100].find((n) => n * s >= 60) || 100;
    this.scaleBar.style.width = `${nice * s}px`; this.scaleBar.textContent = `${nice} m`;
  }
}
