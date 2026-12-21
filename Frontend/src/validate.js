import { Plan2D } from './plan2d.js';

// Phase 2.2 — Building review.  Every door and every stair of the building is listed; the user opens them one by one,
// picks the type and presses SAVE.  Nothing is written until Save is pressed.  Only building_review.json is written (PUT /api/validation).
// Missing doors / stairs that the IFC extraction did not find can be added by hand ("+ Add missing ...", then click the plan).
const DOOR_TYPES = {
  normal: ['Regular door', 'باب عادي', '#5b7fa6', 'N', 'Any room door: room, room inside a room, or room onto the corridor'],
  escape_stair_door: ['Escape-stair door', 'باب سلم الهروب', '#d63a2f', 'E', 'The door that closes the escape stair on a floor — emergency exit priority 1'],
  escape_exit: ['Escape-stair street exit', 'باب خروج سلم الهروب على الشارع', '#8e1b14', 'X', 'Ground floor: the door at the foot of the escape stair that opens straight outside — priority 1'],
  main_entrance: ['Main entrance / exit', 'المدخل والمخرج الرئيسي', '#1d6fd8', 'M', 'Main entrance and exit of the building — priority 2 in an emergency'],
  ignore: ['Not a real door', 'مش باب (تجاهل)', '#9aa3ad', '×', 'Wrongly detected (gate, opening, frame ...)'],
};
const STAIR_TYPES = {
  regular: ['Regular stair', 'سلم عادي', '#1f9d55', 'S', 'Joins the floors and ends on the ground floor inside the building'],
  escape: ['Escape stair', 'سلم هروب', '#d63a2f', 'E', 'Closed by a door, joins the floors and ends directly on the street (its own exit door)'],
  ignore: ['Not a stair', 'مش سلم (تجاهل)', '#9aa3ad', '×', 'Entrance steps, ramp, landing ...'],
};
const PENDING = '#e0a100';
const $ = (id) => document.getElementById(id);
const esc = (t) => String(t ?? '').replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));

export class Validator {
  constructor({ ensurePlan, rooms, floorName, onShow3D }) {
    this.ensurePlan = ensurePlan; this.rooms = rooms; this.floorName = floorName; this.onShow3D = onShow3D;
    this.plan = new Plan2D($('valPlan'), $('valScale'), { onSelect: (h) => this.select(h && h.kind === 'pin' ? h.id : null) });
    this.floor = null; this.sel = null; this.filter = 'all'; this.kind = 'all'; this.loaded = false; this.add = null; this.pending = {};
    this.wire();
  }

  async load() {
    const r = await fetch('/api/validation'); if (!r.ok) throw new Error(`/api/validation → ${r.status}`);
    const d = await r.json(); this.floors = d.floors; this.conf = d.confirmed; this.policy = d.policy;
    this.conf.doors ||= {}; this.conf.stairs ||= {}; this.conf.manual ||= []; this.conf.floors ||= {};
    this.rawDoors = d.doors; this.rawStairs = d.stairs; this.build(); this.loaded = true;
  }

  // one flat list of reviewable items (IFC doors + IFC stair groups + hand-added ones)
  build() {
    const occ = this.floors.filter((f) => f.kind === 'occupied').map((f) => f.id), items = [];
    const sorted = [...this.rawDoors].sort((a, b) => occ.indexOf(a.floor) - occ.indexOf(b.floor) || Math.round(a.position[1] / 6) - Math.round(b.position[1] / 6) || a.position[0] - b.position[0]);
    const cnt = {}; for (const d of sorted) { const n = (cnt[d.floor] = (cnt[d.floor] || 0) + 1); items.push({ ...d, kind: 'door', label: `D${d.floor.slice(-1)}-${String(n).padStart(3, '0')}`, x: d.position[0], y: d.position[1], floors: [d.floor] }); }
    for (const s of this.rawStairs) items.push({ ...s, kind: 'stair', label: s.id, x: s.center[0], y: s.center[1], floor: (s.floors_touched || [])[0] || occ[0], floors: s.floors_touched?.length ? s.floors_touched : [occ[0]] });
    for (const m of this.conf.manual) items.push({ id: m.id, kind: m.kind, label: m.id, floor: m.floor, floors: [m.floor], x: m.position[0], y: m.position[1], manual: true, rooms: [], z_range: null, ifc_types: [] });
    this.items = items; this.map = new Map(items.map((i) => [i.id, i]));
  }

  async enter() {
    if (!this.loaded) { try { await this.load(); } catch (e) { $('valSummary').textContent = `Error: ${e.message}`; return; } }
    this.floor ||= this.floors.find((f) => f.kind === 'occupied').id; this.plan.resize(); await this.showFloor(this.floor); this.renderAll();
  }
  async showFloor(fid) {
    this.floor = fid; const p = await this.ensurePlan(fid);
    this.plan.setOptions({ rooms: true, minor: false }); this.plan.setData(p.elements, [...this.rooms.values()].filter((r) => r.floor === fid)); this.plan.resize(); this.plan.fit(); this.pins();
  }

  saved(id) { const i = this.map.get(id); return i?.kind === 'door' ? this.conf.doors[id] : this.conf.stairs[id]; }
  types(i) { return i.kind === 'door' ? DOOR_TYPES : STAIR_TYPES; }
  shown(i) { return this.pending[i.id]?.type || this.saved(i.id)?.type || null; }     // type shown on the pin
  onFloor() { return this.items.filter((i) => i.floors.includes(this.floor) && (this.kind === 'all' || i.kind === this.kind) && !(this.filter === 'todo' && this.saved(i.id))); }

  pins() {
    this.plan.setPins(this.onFloor().map((i) => { const t = this.shown(i), T = t && this.types(i)[t], unsaved = this.pending[i.id] && this.pending[i.id].type !== this.saved(i.id)?.type;
      return { id: i.id, x: i.x, y: i.y, color: unsaved ? PENDING : T ? T[2] : '#f0c24b', text: T ? T[3] : i.kind === 'stair' ? 'S' : '?', selected: i.id === this.sel }; }));
  }

  select(id, pan = false) {
    this.sel = id; if (id && !this.pending[id]) { const s = this.saved(id); if (s) this.pending[id] = JSON.parse(JSON.stringify(s)); }
    this.pins(); this.renderCard(); this.renderList();
    if (pan && id) { const i = this.map.get(id); if (i) this.plan.panTo(i.x, i.y, 14); }
  }

  // ---- Save / Clear (Save is explicit; after saving we move to the next item still to review)
  async persist() {
    const body = { doors: this.conf.doors, stairs: this.conf.stairs, manual: this.conf.manual, floors: this.conf.floors };
    $('valSaved').textContent = 'Saving…'; $('valSaved').className = 'saved';
    try {
      const r = await fetch('/api/validation', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      if (!r.ok) throw new Error(`${r.status} ${(await r.json().catch(() => ({}))).detail || ''}`);
      $('valSaved').textContent = `Saved ✓ ${new Date().toLocaleTimeString()}`; $('valSaved').className = 'saved ok'; return true;
    } catch (e) { $('valSaved').textContent = `NOT saved: ${e.message}`; $('valSaved').className = 'saved bad'; return false; }
  }
  async save() {
    const id = this.sel, i = this.map.get(id), p = this.pending[id]; if (!i || !p?.type) return;
    const set = i.kind === 'door' ? this.conf.doors : this.conf.stairs;
    const entry = i.kind === 'door' ? { type: p.type, note: p.note || '' } : { type: p.type, connects_floors: p.type === 'ignore' ? [] : (p.connects_floors?.length ? p.connects_floors : i.floors), note: p.note || '' };
    const before = set[id];
    set[id] = entry;
    if (!(await this.persist())) { if (before) set[id] = before; else delete set[id]; return; }
    delete this.pending[id]; this.pins(); this.renderAll(); await this.next(id);
  }
  async clear() {
    const id = this.sel, i = this.map.get(id); if (!i) return; const set = i.kind === 'door' ? this.conf.doors : this.conf.stairs, old = set[id];
    delete set[id]; delete this.pending[id]; if (!(await this.persist()) && old) set[id] = old; this.pins(); this.renderAll(); this.renderCard();
  }
  next(from) {
    const todo = (i) => !this.saved(i.id) && (this.kind === 'all' || i.kind === this.kind), list = this.items.filter(todo);
    const at = this.items.findIndex((i) => i.id === from), t = this.items.slice(at + 1).find(todo) || list[0];
    if (!t) { this.select(null); return Promise.resolve(); }
    return this.showFloor(t.floors.includes(this.floor) ? this.floor : t.floors[0]).then(() => { this.select(t.id, true); this.renderAll(); });
  }

  async bulkNormal() {
    const todo = this.items.filter((i) => i.kind === 'door' && i.floor === this.floor && !this.saved(i.id)); if (!todo.length) return;
    if (!confirm(`Mark the ${todo.length} doors of ${this.floorName(this.floor)} that you have NOT reviewed yet as "Regular door"?\n(You can still change any of them afterwards.)`)) return;
    for (const i of todo) this.conf.doors[i.id] = { type: 'normal', note: 'bulk' };
    await this.persist(); this.pins(); this.renderAll();
  }

  // ---- add a missing door / stair by clicking on the plan
  startAdd(kind) {
    this.add = this.add === kind ? null : kind; $('valAddDoor').classList.toggle('primary', this.add === 'door'); $('valAddStair').classList.toggle('primary', this.add === 'stair');
    $('valAddHint').textContent = this.add ? `Click on the plan where the missing ${this.add} is (Esc to cancel).` : ''; $('valPlan').style.cursor = this.add ? 'crosshair' : '';
  }
  async addAt(x, y) {
    const kind = this.add, n = this.conf.manual.filter((m) => m.kind === kind).length + 1, id = `MAN-${kind === 'door' ? 'D' : 'S'}-${String(n).padStart(3, '0')}`;
    this.conf.manual.push({ id, kind, floor: this.floor, position: [+x.toFixed(2), +y.toFixed(2)] }); this.startAdd(kind);
    if (!(await this.persist())) { this.conf.manual.pop(); return; }
    this.build(); this.pins(); this.renderAll(); this.select(id);
  }
  async removeManual() {
    const id = this.sel; this.conf.manual = this.conf.manual.filter((m) => m.id !== id); delete this.conf.doors[id]; delete this.conf.stairs[id]; delete this.pending[id];
    await this.persist(); this.build(); this.sel = null; this.pins(); this.renderAll(); this.renderCard();
  }

  wire() {
    const cv = $('valPlan'); let down = null;
    cv.addEventListener('pointerdown', (e) => (down = { x: e.clientX, y: e.clientY }));
    cv.addEventListener('pointerup', (e) => {
      if (!this.add || !down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 5) return;
      const r = cv.getBoundingClientRect(), v = this.plan.v; this.addAt((e.clientX - r.left - v.tx) / v.s, -(e.clientY - r.top - v.ty) / v.s);
    });
    window.addEventListener('keydown', (e) => {
      if ($('viewVal').hidden || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
      if (e.key === 'Escape' && this.add) this.startAdd(this.add);
      const i = this.map?.get(this.sel); if (!i) return;
      if (e.key === 'Enter') { e.preventDefault(); this.save(); return; }
      const k = Object.keys(this.types(i))[+e.key - 1]; if (k) this.choose(k);
    });
    $('valAddDoor').onclick = () => this.startAdd('door'); $('valAddStair').onclick = () => this.startAdd('stair'); $('valBulk').onclick = () => this.bulkNormal();
    $('valKind').onchange = (e) => { this.kind = e.target.value; this.pins(); this.renderList(); };
    $('valTodo').onchange = (e) => { this.filter = e.target.checked ? 'todo' : 'all'; this.pins(); this.renderList(); };
  }

  choose(type) { const id = this.sel; if (!id) return; this.pending[id] = { ...(this.pending[id] || {}), type }; this.pins(); this.renderCard(); }

  // ---- panels
  renderAll() {
    const d = this.items.filter((i) => i.kind === 'door'), s = this.items.filter((i) => i.kind === 'stair');
    const dd = d.filter((i) => this.saved(i.id)).length, ss = s.filter((i) => this.saved(i.id)).length, cnt = (t) => d.filter((i) => this.saved(i.id)?.type === t).length;
    const sc = (t) => s.filter((i) => this.saved(i.id)?.type === t).length, fl = this.floors.filter((f) => this.conf.floors[f.id]?.confirmed).length;
    $('valSummary').innerHTML = `<b>Doors</b> saved ${dd} / ${d.length}<br>&nbsp;&nbsp;regular ${cnt('normal')} · main ${cnt('main_entrance')} · escape-stair ${cnt('escape_stair_door')} · escape street exit ${cnt('escape_exit')}<br>` +
      `<b>Stairs</b> saved ${ss} / ${s.length}<br>&nbsp;&nbsp;regular ${sc('regular')} · escape ${sc('escape')}<br><b>Floors</b> confirmed ${fl} / ${this.floors.length}`;
    $('valFloors').innerHTML = this.floors.filter((f) => f.kind === 'occupied').map((f) => `<button data-f="${f.id}" class="${f.id === this.floor ? 'active' : ''}">${f.name}<small>${this.items.filter((i) => i.floors.includes(f.id) && !this.saved(i.id)).length} still to review</small></button>`).join('');
    $('valFloors').querySelectorAll('button').forEach((b) => (b.onclick = () => this.showFloor(b.dataset.f).then(() => this.renderAll())));
    $('valFloorCheck').innerHTML = this.floors.map((f) => `<label class="check"><input type="checkbox" data-f="${f.id}" ${this.conf.floors[f.id]?.confirmed ? 'checked' : ''}/> ${f.name} · +${f.elevation.toFixed(1)} m · ${f.kind === 'occupied' ? 'real floor' : 'roof / technical'}</label>`).join('');
    $('valFloorCheck').querySelectorAll('input').forEach((i) => (i.onchange = () => { this.conf.floors[i.dataset.f] = { confirmed: i.checked }; this.renderAll(); this.persist(); }));
    this.renderList(); this.renderCard();
  }
  renderList() {
    const list = this.onFloor();
    $('valList').innerHTML = list.map((i) => { const t = this.saved(i.id)?.type, T = t && this.types(i)[t], rm = (i.rooms || []).map((r) => this.rooms.get(r)?.name).filter(Boolean).join(' ⇄ ');
      return `<button data-id="${i.id}" class="${i.id === this.sel ? 'active' : ''}"><span class="dot" style="background:${T ? T[2] : '#f0c24b'}"></span>${i.label}${i.manual ? ' (added)' : ''}<small>${T ? `${T[0]} · ${T[1]}` : 'to review'}${rm ? ` · ${esc(rm)}` : ''}</small></button>`; }).join('') || '<p class="hint">Nothing to show on this floor with these filters.</p>';
    $('valList').querySelectorAll('button').forEach((b) => (b.onclick = () => this.select(b.dataset.id, true)));
    const act = $('valList').querySelector('button.active'); if (act) act.scrollIntoView({ block: 'nearest' });
  }
  renderCard() {
    const el = $('info'), i = this.map?.get(this.sel);
    if (!i) { el.innerHTML = '<p class="hint">Click a pin on the plan (or an item in the list) to review it. Pick its type, then press <b>Save</b>. Nothing is stored until you press Save.</p>'; return; }
    const row = (k, v) => `<div class="row"><span>${k}</span><span>${v ?? '—'}</span></div>`, T = this.types(i), p = this.pending[i.id] || {}, sv = this.saved(i.id), cur = p.type;
    const names = (i.rooms || []).map((r) => this.rooms.get(r)?.name).filter(Boolean);
    let head;
    if (i.kind === 'door') head = `<span class="tag">Door</span><h4>${i.label}</h4>` + row('Floor', this.floorName(i.floor)) + row('Between', i.manual ? 'added by you' : names.length === 2 ? `${esc(names[0])} ⇄ ${esc(names[1])}` : names.length === 1 ? `${esc(names[0])} ⇄ corridor / outside` : '—') +
      row('Opens to outside', i.manual ? '—' : i.touches_open_space ? '<b>yes</b>' : 'no') + row('Width', i.width_m ? `${i.width_m} m` : '—') + row('IFC name', esc(i.name)) + row('Position (x, y)', `${i.x}, ${i.y}`) + (i.manual ? '' : row('GlobalId', i.id));
    else head = `<span class="tag">Stair</span><h4>${i.label}</h4>` + row('Detected floors', (i.floors || []).map((f) => this.floorName(f)).join(' ↔ ')) + row('Detected to connect', (i.connects_floors || []).map((f) => this.floorName(f)).join(' ↔ ') || 'none') + row('Height range', i.z_range ? `${i.z_range[0]} → ${i.z_range[1]} m` : '—') + row('IFC types', esc((i.ifc_types || []).join(', '))) + row('Position (x, y)', `${i.x}, ${i.y}`);
    const fl = i.kind === 'stair' && cur && cur !== 'ignore' ? '<div class="hint" style="margin-top:8px">Floors this stair connects:</div>' + this.floors.filter((f) => f.kind === 'occupied').map((f) => `<label class="check"><input type="checkbox" data-sf="${f.id}" ${(p.connects_floors ?? sv?.connects_floors ?? i.floors).includes(f.id) ? 'checked' : ''}/> ${f.name}</label>`).join('') : '';
    el.innerHTML = head + row('Saved as', sv ? `<b>${T[sv.type][0]}</b> · ${T[sv.type][1]}` : '<b style="color:#e0a100">not reviewed</b>') +
      '<div class="actions">' + Object.entries(T).map(([k, v], n) => `<button data-t="${k}" class="typebtn ${cur === k ? 'sel' : ''}" style="--c:${v[2]}"><b>${n + 1}. ${v[0]}</b><span>${v[1]}</span><small>${v[4]}</small></button>`).join('') + '</div>' + fl +
      `<div class="actions"><button class="primary" id="vSave" ${cur ? '' : 'disabled'}>💾 Save</button>` +
      `${sv ? '<button id="vClear">Clear this review</button>' : ''}${i.kind === 'door' && !i.manual ? '<button id="v3d">Show this door in 3D</button>' : ''}${i.manual ? '<button id="vDel" class="danger">Delete this added item</button>' : ''}</div>` +
      `<p class="hint">Keys: 1–${Object.keys(T).length} choose type · Enter = Save</p>`;
    el.querySelectorAll('[data-t]').forEach((b) => (b.onclick = () => this.choose(b.dataset.t)));
    el.querySelectorAll('[data-sf]').forEach((c) => (c.onchange = () => { const cu = this.pending[i.id] || {}, set = new Set(cu.connects_floors ?? sv?.connects_floors ?? i.floors); c.checked ? set.add(c.dataset.sf) : set.delete(c.dataset.sf); this.pending[i.id] = { ...cu, connects_floors: [...set] }; }));
    $('vSave').onclick = () => this.save(); if ($('vClear')) $('vClear').onclick = () => this.clear(); if ($('v3d')) $('v3d').onclick = () => this.onShow3D(i.id); if ($('vDel')) $('vDel').onclick = () => this.removeManual();
  }
}
