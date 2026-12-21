import * as THREE from 'three';

// Plays Backend/data/building/simulation.json in the 3D view: every person is a figure with an index, walking the route JuPedSim computed
// (only on walkable floor: no walls), down the stairs, out of the exit and to the assembly point.
const $ = (id) => document.getElementById(id);
const C = { walking: new THREE.Color('#ff8a00'), stairs: new THREE.Color('#ffd400'), outside: new THREE.Color('#19b5ff'), done: new THREE.Color('#2ecc71'), pick: new THREE.Color('#ff2bd6') };

export class SimPlayer {
  constructor(viewer) {
    this.v = viewer; this.data = null; this.t = 0; this.playing = false; this.speed = 1; this.floorFilter = 'all'; this.sel = null; this.showIds = false; this.last = 0;
    this.group = new THREE.Group(); this.group.visible = false; viewer.scene.add(this.group);
  }

  async fetchData() { const r = await fetch('/api/simulation'); if (!r.ok) return false; this.load(await r.json()); return true; }
  async run(n) {
    const r = await fetch(`/api/simulation/run?agents=${n}`, { method: 'POST' });
    if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(e.detail || `run failed (${r.status})`); }
    return this.fetchData();
  }

  load(d) {
    this.clear(); this.data = d; this.n = d.people.length; this.idx = new Array(this.n).fill(0);
    const geo = new THREE.CapsuleGeometry(0.24, 1.05, 4, 10), mat = new THREE.MeshLambertMaterial({ color: 0xffffff });
    this.mesh = new THREE.InstancedMesh(geo, mat, this.n); this.mesh.frustumCulled = false; this.mesh.castShadow = true;
    this.mesh.setColorAt(0, C.walking); this.mesh.instanceColor.needsUpdate = true; this.group.add(this.mesh);
    this.labels = d.people.map((p) => { const cv = document.createElement('canvas'); cv.width = 96; cv.height = 40; const c = cv.getContext('2d');
      c.fillStyle = 'rgba(14,20,32,.85)'; c.beginPath(); c.roundRect(2, 2, 92, 36, 8); c.fill(); c.fillStyle = '#fff'; c.font = 'bold 24px system-ui'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText(String(p.n), 48, 21);
      const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(cv), depthTest: false, transparent: true })); sp.scale.set(1.5, 0.62, 1); sp.renderOrder = 12; sp.visible = false; this.group.add(sp); return sp; });
    // assembly points + exits
    for (const a of d.assembly_points) this.pin(a.center, a.name.replace('Assembly point', 'ASSEMBLY'), '#1f9d63', 0);
    for (const e of d.exits) this.pin(e.position, e.id + (e.priority === 1 ? ' · escape' : ' · main'), e.priority === 1 ? '#8e1b14' : '#1d6fd8', 0);
    this.group.visible = true; this.t = 0; this.apply(); this.ui();
  }
  pin(xy, text, color, z) {
    const cv = document.createElement('canvas'); cv.width = 320; cv.height = 72; const c = cv.getContext('2d'); c.fillStyle = color; c.beginPath(); c.roundRect(2, 2, 316, 54, 14); c.fill();
    c.fillStyle = '#fff'; c.font = 'bold 28px system-ui'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText(text, 160, 29);
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(cv), depthTest: false, transparent: true })); sp.scale.set(6, 1.35, 1); sp.position.set(xy[0], z + 4, -xy[1]); sp.renderOrder = 11; this.group.add(sp); (this.pins ||= []).push(sp);
  }
  clear() { for (const o of [...this.group.children]) { this.group.remove(o); o.geometry?.dispose?.(); o.material?.map?.dispose?.(); o.material?.dispose?.(); } this.pins = []; this.route = null; this.sel = null; }

  // position of person p at time t -> [x, y, z, state]
  at(p, t, i) {
    const a = p.path, last = a.length - 1;
    if (!last && !a.length) return [p.start[0], p.start[1], this.data.elevations[p.floor], 'walking'];
    if (t <= a[0][0]) return [a[0][1], a[0][2], a[0][3], 'walking'];
    if (t >= a[last][0]) return [a[last][1], a[last][2], a[last][3], p.t_assembly != null && t >= p.t_assembly ? 'done' : 'outside'];
    let k = this.idx[i]; if (a[k][0] > t) k = 0; while (a[k + 1][0] < t) k++; this.idx[i] = k;
    const u = (t - a[k][0]) / (a[k + 1][0] - a[k][0] || 1), z = a[k][3] + (a[k + 1][3] - a[k][3]) * u;
    const st = p.t_exit != null && t >= p.t_exit ? 'outside' : Math.abs(a[k + 1][3] - a[k][3]) > 0.01 ? 'stairs' : 'walking';
    return [a[k][1] + (a[k + 1][1] - a[k][1]) * u, a[k][2] + (a[k + 1][2] - a[k][2]) * u, z, st];
  }
  apply() {
    if (!this.data) return; const m = new THREE.Matrix4(), q = new THREE.Quaternion(), s = new THREE.Vector3(), pos = new THREE.Vector3(); let inside = 0, out = 0, assembled = 0;
    const el = this.data.elevations;
    this.data.people.forEach((p, i) => {
      const [x, y, z, st] = this.at(p, this.t, i); if (st === 'done') assembled++; else if (st === 'outside') out++; else inside++;
      const onFloor = this.floorFilter === 'all' || (st !== 'stairs' ? Math.abs(z - el[this.floorFilter]) < 0.2 || (st !== 'walking' && this.floorFilter === 'floor-1') : true);
      const big = this.sel === i; s.set(big ? 1.7 : 1, big ? 1.7 : 1, big ? 1.7 : 1);
      pos.set(x, z + 0.78 * s.y, -y); m.compose(pos, q, onFloor ? s : new THREE.Vector3(0, 0, 0)); this.mesh.setMatrixAt(i, m);
      this.mesh.setColorAt(i, big ? C.pick : C[st]);
      const L = this.labels[i]; L.visible = onFloor && (this.showIds || big); if (L.visible) L.position.set(x, z + 2.2, -y);
    });
    this.mesh.instanceMatrix.needsUpdate = true; this.mesh.instanceColor.needsUpdate = true; this.v.dirty = true;
    $('simClock').textContent = `${Math.floor(this.t / 60)}:${String(Math.floor(this.t % 60)).padStart(2, '0')} / ${Math.floor(this.data.duration_s / 60)}:${String(Math.floor(this.data.duration_s % 60)).padStart(2, '0')}`;
    $('simCount').innerHTML = `inside <b>${inside}</b> · outside <b>${out}</b> · at assembly <b>${assembled}</b>`; $('simSlider').value = this.t;
    if (this.sel != null) this.info();
  }
  loop = (now) => {
    if (!this.playing) return; requestAnimationFrame(this.loop);
    const dt = Math.min(0.1, (now - this.last) / 1000); this.last = now; this.t += dt * this.speed;
    if (this.t >= this.data.duration_s) { this.t = this.data.duration_s; this.playing = false; $('simPause').textContent = '▶'; }
    this.apply();
  };
  play() { if (!this.data) return; if (this.t >= this.data.duration_s) this.t = 0; this.playing = true; this.last = performance.now(); $('simPause').textContent = '⏸'; requestAnimationFrame(this.loop); }
  pause() { this.playing = false; $('simPause').textContent = '▶'; }

  select(n) {
    if (!this.data) return; const i = this.data.people.findIndex((p) => p.n === n); if (i < 0) { $('simInfo').textContent = `No person with index ${n} (1 – ${this.n}).`; return; }
    this.sel = i; if (this.route) { this.group.remove(this.route); this.route.geometry.dispose(); this.route = null; }
    const p = this.data.people[i], pts = p.path.map(([, x, y, z]) => new THREE.Vector3(x, z + 0.12, -y));
    if (pts.length > 1) { this.route = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: 0xff2bd6, depthTest: false })); this.route.renderOrder = 13; this.group.add(this.route); }
    this.info(); this.apply();
    try { const [x, y, z] = this.at(p, this.t, i); this.v.orbit.target.set(x, z, -y); this.v.dirty = true; } catch { /* viewer without orbit */ }
  }
  info() {
    const p = this.data.people[this.sel]; if (!p) return;
    const steps = p.log.filter((l) => l.target).map((l) => `${l.piece.startsWith('out') ? 'outside' : l.piece.split('-c')[0].replace('floor-', 'floor ')} → ${l.target} (${l.walk_m} m)`).join('<br>');
    $('simInfo').innerHTML = `<b>Person ${p.n}</b> (${p.id}) · speed ${p.speed} m/s<br>starts in <b>${p.room_name}</b>, ${p.floor.replace('floor-', 'floor ')}<br>planned route:<br>${steps}<br>${p.t_exit != null ? `left the building at <b>${p.t_exit} s</b> via ${p.exit}` : 'still inside'}${p.t_assembly != null ? ` · at assembly <b>${p.t_assembly} s</b>` : ''}`;
  }
  ui() {
    const d = this.data, r = d.result; $('simSlider').max = d.duration_s; $('simSlider').step = 0.5;
    $('simResult').innerHTML = `${r.agents} people · all out of the building by <b>${r.last_exit_s} s</b> · all at assembly by <b>${r.last_assembly_s} s</b> · exits used: ${Object.entries(r.by_exit).map(([k, v]) => `${k}: ${v}`).join(', ')}`;
  }
}
