// Automatic "Round": a virtual guard walks the pre-computed patrol route (Backend/data/building/round.json),
// outside around the buildings and inside every floor, stopping at exits / rooms to look at doors and announce
// where each one leads.  Everything is driven from data, nothing here knows about the building.
const WALK_SPEED = 1.4;            // m/s at 1x
const TAU = Math.PI * 2;
const AERIAL_FOV = 74;             // human view, a little wider than the default so small rooms do not feel cramped
const EYE = 1.65;                  // viewer3d adds this to the "feet" height we hand to setPose
const NO_STOPS = true;             // never stand still: captions still appear, the camera keeps moving
const angDiff = (a, b) => { let d = (b - a) % TAU; if (d > Math.PI) d -= TAU; if (d < -Math.PI) d += TAU; return d; };
const smooth = (t) => { t = Math.min(1, Math.max(0, t)); return t * t * (3 - 2 * t); };
// plan heading (hx, hy) -> three.js camera yaw (plan -> three: x, -y)
const yawOf = (hx, hy) => Math.atan2(-hx, hy);

export class Tour {
  constructor(viewer, { onCaption, onState, onFade, onEnd } = {}) {
    this.v = viewer; this.cb = { onCaption, onState, onFade, onEnd };
    this.data = null; this.queue = []; this.running = false; this.paused = false; this.mult = 1; this.phase = 'walk'; this.stateT = 0; this.frame = 0;
  }

  load(data) { this.data = data; return this; }
  get segments() { return this.data?.segments || []; }
  scopes() {
    const s = this.segments, o = [{ id: 'all', label: 'Full round (outside + all floors)' }];
    if (s.some((x) => x.kind === 'outdoor')) o.push({ id: 'outdoor', label: 'Outdoor only (perimeter & courtyards)' });
    for (const x of s) if (x.kind === 'indoor') o.push({ id: x.id, label: x.title.replace(/ — inside.*/, ' — inside only') });
    return o;
  }

  prep(seg) {
    if (seg._cum) return seg;
    const p = seg.points, cum = [0];
    for (let i = 1; i < p.length; i++) cum.push(cum[i - 1] + Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]));
    seg._cum = cum; seg._len = cum[cum.length - 1]; seg.events.sort((a, b) => a.s - b.s); return seg;
  }
  sample(seg, s) {                                  // -> [x, y, hx, hy]
    const p = seg.points, c = seg._cum; s = Math.min(Math.max(s, 0), seg._len);
    let lo = 0, hi = c.length - 1; while (lo < hi - 1) { const m = (lo + hi) >> 1; if (c[m] <= s) lo = m; else hi = m; }
    const L = c[hi] - c[lo] || 1, t = (s - c[lo]) / L;
    const z = p[lo].length > 2 ? p[lo][2] + (p[hi][2] - p[lo][2]) * t : undefined;     // stairs carry their own height
    return [p[lo][0] + (p[hi][0] - p[lo][0]) * t, p[lo][1] + (p[hi][1] - p[lo][1]) * t, z];
  }
  heading(seg, s) {                                 // smoothed tangent: look 2.5 m ahead
    const a = this.sample(seg, s), b = this.sample(seg, Math.min(seg._len, s + 2.5));
    let hx = b[0] - a[0], hy = b[1] - a[1]; if (Math.hypot(hx, hy) < 0.05) { const c = this.sample(seg, Math.max(0, s - 2.5)); hx = a[0] - c[0]; hy = a[1] - c[1]; }
    return [hx, hy];
  }

  start(scope = 'all') {
    if (!this.data) return false;
    const segs = this.segments.filter((x) => scope === 'all' || (scope === 'outdoor' ? x.kind === 'outdoor' : x.id === scope));
    if (!segs.length) return false;
    this.queue = segs.map((x) => this.prep(x)); this.qi = -1; this.totalLen = this.queue.reduce((a, x) => a + x._len, 0); this.doneLen = 0;
    this.running = true; this.paused = false; this.yaw = 0; this.feetY = 0; this.hold = 0; this.lookEv = null;
    const cam = this.v.camera; this.savedFov = cam.fov; cam.fov = AERIAL_FOV; this.cam = null; this.clipOn = false; cam.updateProjectionMatrix();
    this.v.beginAuto((dt) => this.update(dt));
    this.beginSegment(0, true); return true;
  }

  beginSegment(i, first = false) {
    this.qi = i; const seg = this.queue[i], prev = this.queue[i - 1];
    const [x, y] = seg.points[0], [px, py] = prev ? prev.points[prev.points.length - 1] : [1e9, 1e9];
    this.seg = seg; this.s = 0; this.evi = 0; this.hold = 0; this.lookEv = null;
    this.cb.onCaption?.(seg.title, 'segment');
    const jump = first || seg.cut || Math.hypot(x - px, y - py) > 3;
    if (jump && !first) { this.phase = 'fadeout'; this.stateT = 0; return; }
    this.place();
  }
  // First-person camera at human eye height (like a person walking), with a very small step bob.
  pose(x, y, fy, hyaw, pitch, dt = 0) {
    this.bobT = (this.bobT || 0) + dt * 1.9 * 2 * Math.PI;              // ~1.9 steps per second
    const bob = Math.sin(this.bobT) * 0.018, sway = Math.sin(this.bobT / 2) * 0.004;
    this.v.setPose(x, y, fy + bob, hyaw + sway, pitch);
  }
  place() {
    const seg = this.seg, [x, y] = seg.points[0], [hx, hy] = this.heading(seg, 0);
    const z0 = seg.points[0][2];
    this.feetY = (z0 ?? seg.elevation) + 0.02; if (z0 == null) { const g = this.v.groundHeight(x, y, this.feetY); if (g != null) this.feetY = g; }
    this.yaw = yawOf(hx, hy); this.cam = null; this.pose(x, y, this.feetY, this.yaw, -0.02, 0); this.phase = 'walk';
  }

  update(dt) {
    if (!this.running) return;
    this.frame++;
    if (this.phase === 'fadeout') { this.stateT += dt; this.cb.onFade?.(Math.min(1, this.stateT / 0.45)); if (this.stateT >= 0.55) { this.place(); this.phase = 'fadein'; this.stateT = 0; } return; }
    if (this.phase === 'fadein') { this.stateT += dt; this.cb.onFade?.(1 - Math.min(1, this.stateT / 0.45)); if (this.stateT >= 0.5) { this.phase = 'walk'; this.cb.onFade?.(0); } return; }
    const seg = this.seg;
    if (!this.paused) {
      if (this.hold > 0) this.hold -= dt * Math.min(this.mult, 2);
      else this.s += WALK_SPEED * this.mult * dt;
      // events
      while (this.evi < seg.events.length && seg.events[this.evi].s <= this.s) {
        const ev = seg.events[this.evi++]; this.cb.onCaption?.(ev.caption, ev.kind);
        if (ev.hold > 0 && !NO_STOPS) { this.hold = ev.hold; this.lookEv = ev; }
      }
      if (this.s >= seg._len) { this.doneLen += seg._len; if (this.qi + 1 < this.queue.length) this.beginSegment(this.qi + 1); else this.finish(); return; }
    }
    // heading: along the path, turning the head towards the door of a stop
    const [x, y, zs] = this.sample(seg, this.s), [hx, hy] = this.heading(seg, this.s);
    let target = yawOf(hx, hy), w = 0;
    for (const ev of seg.events) {
      if (NO_STOPS || !ev.look || !ev.radius) continue;
      const ds = Math.abs(ev.s - this.s); if (ds > ev.radius) continue;
      const ww = (this.hold > 0 && this.lookEv === ev) ? 1 : smooth(1 - ds / ev.radius) * 0.9;
      if (ww > w) { w = ww; const lh = yawOf(ev.look[0] - x, ev.look[1] - y); target = this.yaw + angDiff(this.yaw, target) * (1 - ww) + angDiff(this.yaw, lh) * ww; }
    }
    this.yaw += angDiff(this.yaw, target) * (1 - Math.exp(-4.5 * dt));
    if (zs != null) this.feetY += (zs + 0.02 - this.feetY) * Math.min(1, 10 * dt);          // on the stairs: follow the climb
    else if (this.frame % 2 === 0) { const g = this.v.groundHeight(x, y, this.feetY); if (g != null) this.feetY += (g - this.feetY) * Math.min(1, 12 * dt * 2); }
    this.pose(x, y, this.feetY, this.yaw, zs != null ? 0.1 : -0.02, dt);
    if (this.frame % 15 === 0) this.cb.onState?.(this.state());
  }

  state() {
    const seg = this.seg; if (!seg) return null;
    const done = this.doneLen + Math.min(this.s, seg._len), left = Math.max(0, this.totalLen - done);
    return { running: this.running, paused: this.paused, mult: this.mult, segment: this.qi + 1, segments: this.queue.length, title: seg.title, pct: done / this.totalLen, etaMin: left / (WALK_SPEED * this.mult) / 60 };
  }
  finish() { this.cb.onCaption?.('Round complete', 'segment'); this.stop(true); }
  stop(done = false) {
    if (!this.running) return; this.running = false; this.cb.onFade?.(0); this.v.endAuto();
    this.clipOn = false; this.cam = null;
    if (this.savedFov) { this.v.camera.fov = this.savedFov; this.v.camera.updateProjectionMatrix(); }
    this.cb.onEnd?.(done);
  }
  toggle() { this.paused = !this.paused; this.cb.onState?.(this.state()); return this.paused; }
  setSpeed(m) { this.mult = m; this.cb.onState?.(this.state()); }
  nextStop() {
    const seg = this.seg; if (!seg || this.phase !== 'walk') return;
    const e = seg.events.find((x) => x.s > this.s + 0.6 && x.kind !== 'door'); this.hold = 0;
    if (e) { this.s = Math.max(0, e.s - 0.25); this.evi = seg.events.findIndex((x) => x.s > this.s); if (this.evi < 0) this.evi = seg.events.length; }
    else if (this.qi + 1 < this.queue.length) { this.doneLen += seg._len; this.beginSegment(this.qi + 1); }
  }
  prevStop() {
    const seg = this.seg; if (!seg || this.phase !== 'walk') return; this.hold = 0;
    const list = seg.events.filter((x) => x.s < this.s - 2.5 && x.kind !== 'door'), e = list[list.length - 1];
    this.s = e ? Math.max(0, e.s - 0.25) : 0; this.evi = seg.events.findIndex((x) => x.s > this.s); if (this.evi < 0) this.evi = seg.events.length;
  }
  nextSegment() { if (this.running && this.qi + 1 < this.queue.length && this.phase === 'walk') { this.doneLen += this.seg._len; this.beginSegment(this.qi + 1); } }

  // exit pins + blue walking-route ribbon (outdoor)
  decorate(on) {
    if (!on) { this.v.clearMarkers(); this.v.clearRoute(); return; }
    const outs = this.segments.filter((x) => x.kind === 'outdoor'); if (!outs.length) return;
    this.v.setMarkers(outs.flatMap((o) => o.events.filter((e) => e.kind === 'exit' && e.look).map((e) => ({ x: e.look[0], y: e.look[1], z: o.elevation, text: `EXIT ${e.exit_no}` }))));
    const longest = outs.reduce((a, b) => (b.points.length > a.points.length ? b : a)); this.v.setRoute(longest.points, longest.elevation);
  }
}
