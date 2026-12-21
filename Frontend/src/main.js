import { api } from './api.js';
import * as THREE from 'three';
import { Viewer3D } from './viewer3d.js';
import { Plan2D } from './plan2d.js';
import { Tour } from './tour.js';
import { CameraWall } from './cameras.js';
import { Validator } from './validate.js';
import { buildVegetation } from './vegetation.js';
import { LiveSim, liveVisibleInView } from './livesim.js';
import { FireSmoke } from './firesmoke.js';
import { EvacUI } from './evacui.js';
import { cameraFromRecord, captureSceneFrame, frameTruth } from './framecapture.js';

const $ = (id) => document.getElementById(id);
document.addEventListener('DOMContentLoaded', () => { const g = document.getElementById('aiSafety'); if (g) g.style.display = 'none'; }); { const g = document.getElementById('aiSafety'); if (g) g.style.display = 'none'; }
const S = { view: '3d', floor: null, sel: null, b: null, elements: new Map(), rooms: new Map(), nav: null, plans: new Map(), mode3d: 'all', livePeople: [] };
let viewer, plan, mini, tour, wall, veg, validator, live, evac;
S.mini = { floor: null, mode: 'follow', token: 0 }; S.roomHere = null; S.fdsRun = null; let fdsPollTimer = null; let fireSmoke = null; const roomCache = new Map();

const overlay = (txt, pct) => { $('overlay').classList.remove('done'); $('overlayText').textContent = txt; if (pct != null) $('overlayBar').style.width = `${Math.round(pct * 100)}%`; };
const hideOverlay = () => $('overlay').classList.add('done');
const fail = (e) => { console.error(e); hideOverlay(); $('errorText').textContent = e.message || String(e); $('errorBox').hidden = false; };
const floorName = (id) => S.b.floors.find((f) => f.id === id)?.name || id || '—';
const occupied = () => S.b.floors.filter((f) => f.kind === 'occupied');

function row(k, v) { return `<div class="row"><span>${k}</span><span>${v ?? '—'}</span></div>`; }
function renderInfo() {
  if (S.view === 'val') return;
  const el = $('info'), s = S.sel;
  if (!s) { el.innerHTML = '<p class="hint">Click a room or element in the 2D plan or the 3D model.</p>'; return; }
  if (s.kind === 'room') {
    const r = S.rooms.get(s.id);
    const nb = S.nav.edges.filter((e) => e.from === r.id || e.to === r.id).map((e) => (e.from === r.id ? e.to : e.from));
    el.innerHTML = `<span class="tag">Room (derived)</span><h4>${r.name}</h4>` + row('ID', r.id) + row('Floor', floorName(r.floor)) + row('Area', `${r.area_m2} m²`) +
      row('Type', r.kind === 'open_space' ? 'Enclosed open space' : 'Room') + row('Doors', r.doors.length) + row('Connected to', [...new Set(nb)].map((x) => (x.startsWith('circulation') ? 'Circulation / open area' : x)).join(', ') || 'none detected') +
      row('Centre (x, y)', r.centroid.join(', ')) +
      `<p class="hint">The IFC contains no IfcSpace objects, so rooms are derived from the enclosed wall/door section of this floor.</p>
       <div class="actions"><button class="primary" id="a3d">Show in 3D</button><button id="aWalk">Walk here (first person)</button><button id="aFds">Start FDS fire here</button>${S.view === '3d' ? '<button id="a2d">Show in 2D</button>' : ''}</div>`;
    $('a3d').onclick = () => show3D(); $('aWalk').onclick = () => walkInRoom(r); if ($('a2d')) $('a2d').onclick = () => show2D();
    if ($('aFds')) $('aFds').onclick = startFDSReplay;
  } else {
    const e = S.elements.get(s.id); if (!e) { el.innerHTML = `<p class="hint">No metadata for ${s.id}</p>`; return; }
    const [fam, type] = (e.name || '').split(':'); const bb = e.bbox, size = [0, 1, 2].map((i) => (bb[1][i] - bb[0][i]).toFixed(2));
    const host = e.host_wall ? `${S.elements.get(e.host_wall)?.name || ''} (${e.host_wall})` : null;
    const rooms = (S.nav.doors.find((d) => d.id === e.id)?.rooms || []).join(', ');
    el.innerHTML = `<span class="tag">${e.ifc_type}</span><h4>${fam || e.ifc_type}</h4><div class="hint">${type || ''}</div>` +
      row('GlobalId', e.id) + row('Floor', floorName(e.floor)) + row('Spans floors', (e.floors_spanned || []).map(floorName).join(', ')) +
      (e.category ? row('Category', e.category.replace('_', ' / ')) : '') + (e.room && S.rooms.get(e.room) ? row('In room', S.rooms.get(e.room).name) : '') + row('Size (m)', size.join(' × ')) + row('Base / top Z (m)', `${bb[0][2].toFixed(2)} / ${bb[1][2].toFixed(2)}`) + row('Host wall', host) +
      (e.ifc_type === 'IfcDoor' ? row('Connects rooms', rooms || 'none detected') : '') + (S.roomHere ? row('Inside room', `${S.roomHere.name} · ${S.roomHere.area_m2} m²`) : '') +
      `<div class="actions"><button class="primary" id="a3d">Show in 3D</button>${S.view === '3d' ? '<button id="a2d">Show in 2D</button>' : ''}${S.roomHere ? '<button id="aRoom">Select its room</button>' : ''}</div>`;
    $('a3d').onclick = () => show3D(); if ($('a2d')) $('a2d').onclick = () => show2D();
    if ($('aRoom')) $('aRoom').onclick = () => select({ kind: 'room', id: S.roomHere.id }, '3d');
  }
}

async function ensurePlan(fid) {
  if (!S.plans.has(fid)) S.plans.set(fid, await api.plan(fid));
  return S.plans.get(fid);
}
async function loadFloorPlan(fid, keepSel = true) {
  S.floor = fid; renderFloorButtons(); overlay(`Loading ${floorName(fid)} plan…`);
  try {
    const p = await ensurePlan(fid), rooms = [...S.rooms.values()].filter((r) => r.floor === fid);
    plan.floor = fid; plan.setAgents(S.livePeople); plan.setFire(null);
    plan.setData(p.elements, rooms); plan.fit();
    $('planStats').textContent = `${p.elements.length} section elements · ${rooms.length} derived rooms · cut at +1.2 m`;
    if (keepSel && S.sel) plan.setSelection(S.sel.id);
  } catch (e) { fail(e); } finally { hideOverlay(); }
}

function select(sel, from) {
  S.sel = sel; renderInfo();
  const id = sel?.id;
  if (sel?.kind === 'element') { viewer.clearRoom(); viewer.highlight([id]); } else { viewer.highlight([]); if (!sel) viewer.clearRoom(); }
  plan.setSelection(id || null);
  if (sel?.kind === 'room') { if (from === '3d') { const r = S.rooms.get(id); viewer.showRoom(r, S.b.floors.find((f) => f.id === r.floor).elevation, false); } else viewer.clearRoom(); }
  if (from === '2d') S.roomHere = null;
}

function setView(v) {
  const was = S.view; if (v !== '3d' && tour?.running) tour.stop();
  if (was === 'cams' && v !== 'cams') { wall.leave(); viewer.setContainer($('view3d')); }
  S.view = v; $('tabVal').classList.toggle('active', v === 'val'); $('viewVal').hidden = v !== 'val'; $('panelVal').hidden = v !== 'val';
  $('tab3d').classList.toggle('active', v === '3d'); $('simBtn').classList.toggle('active', v === 'sim'); $('simBtn').setAttribute('aria-pressed', String(v === 'sim')); $('tab2d').classList.toggle('active', v === '2d'); $('tabCams').classList.toggle('active', v === 'cams'); $('tabJps').classList.toggle('active', v === 'jps');
  $('view3d').hidden = v !== '3d' && v !== 'sim'; $('view2d').hidden = v !== '2d'; $('viewCams').hidden = v !== 'cams'; $('viewJps').hidden = v !== 'jps';
  $('panel3d').hidden = v !== '3d' && v !== 'sim'; $('panel2d').hidden = v !== '2d'; $('panelCams').hidden = v !== 'cams'; $('panelJps').hidden = v !== 'jps';
  $('simHud').hidden = !live?.running;
  viewer.setActive(v === '3d' || v === 'sim'); live?.show(liveVisibleInView(v, live?.running)); if (v === '2d') plan.resize();
  document.body.classList.toggle('cams-live', v === 'cams' && !!live?.running);
  syncSimButton();
  if (v === 'val') { validator.enter(); return; }
  if (v === 'cams') { viewer.setContainer($('camHost')); renderCamFloors(); wall.enter(S.camFloor || occupied()[0].id); }
  renderInfo();
}
function showCams() { setView('cams'); }
function renderCamFloors() {
  const cur = S.camFloor || occupied()[0].id; S.camFloor = cur;
  $('camFloors').innerHTML = [...occupied(), ...(S.cams?.some((c) => c.floor === 'outdoor') ? [{ id: 'outdoor', name: 'Outdoor' }] : [])].map((f) => `<button data-f="${f.id}" class="${f.id === cur ? 'active' : ''}">${f.name}<small>${wall.count(f.id)} cameras · ${wall.count(f.id, 'corridor')} corridor</small></button>`).join('');
  document.querySelectorAll('#camFloors button').forEach((b) => (b.onclick = () => { S.camFloor = b.dataset.f; renderCamFloors(); wall.enter(S.camFloor); }));
}

// ---------- Round / patrol
const fmtEta = (m) => (m < 1 ? '< 1 min' : `~${Math.round(m)} min left`);
function startRound() {
  if (!tour.data) return;
  setView('3d'); document.body.classList.remove('clean');
  S.roomHere = null; select(null, '3d'); viewer.homeCamera(false);
  tour.decorate($('roundDeco').checked);
  if (!tour.start($('roundScope').value)) return;
  if ($('roundRec').checked) toggleRec(true);
}
function toggleRec(force) {
  const on = force ?? !viewer.rec;
  if (on) { if (!viewer.startRecording()) return alert('This browser cannot record the canvas (use Chrome / Edge).'); } else viewer.stopRecording();
  $('tRec').classList.toggle('on', !!viewer.rec); $('tRec').textContent = viewer.rec ? '■ Stop rec' : '● Record';
}
function syncSimButton(busy = false) {
  const b = $('simBtn'); if (!b) return;
  b.disabled = busy;
  b.textContent = live?.running ? (S.view === 'sim' ? 'Stop Simulation' : 'Show Simulation') : (busy ? 'Starting…' : 'Start Simulation');
  b.title = live?.running ? (S.view === 'sim' ? 'Stop the live JuPedSim simulation' : 'Show the live JuPedSim layer') : 'Start 30 people in the live JuPedSim layer';
}
async function openFDSDialog() {
  if (S.sel?.kind !== 'room' || S.sel.id !== 'room-1-010') {
    $('info').innerHTML = '<p class="hint">Select Room 1.010 in the 2D or 3D building view, then start its FDS simulation.</p>';
    return;
  }
  const dialog = $('fdsDialog'), list = $('fdsDoorStates'), auditLine = $('fdsAudit');
  $('fdsRunStatus').hidden = true; $('fdsSmokeview').hidden = true; $('fdsStart').disabled = true;
  auditLine.textContent = 'Checking room dimensions, IFC walls, slab, ceiling and door meshes…'; list.replaceChildren();
  dialog.showModal();
  try {
    const audit = await api.fdsRoom('room-1-010');
    if (!audit.ok) throw new Error('IFC geometry checks did not pass.');
    auditLine.textContent = `Geometry checks passed · Room 1.010 ${audit.rooms[0].width_m} × ${audit.rooms[0].depth_m} m · floor ${audit.checks.find((x) => x.check === 'floor_ceiling_elevations').floor_top_z_m.toFixed(2)} m · ceiling ${audit.checks.find((x) => x.check === 'floor_ceiling_elevations').ceiling_bottom_z_m.toFixed(2)} m · ${audit.ifc_door_count} doors require a state.`;
    for (const id of audit.door_ids) {
      const element = S.elements.get(id), label = document.createElement('label'), name = document.createElement('span'), select = document.createElement('select');
      label.className = 'fds-door-row'; name.textContent = `${element?.name || 'IFC door'} · ${id}`;
      select.dataset.doorId = id; select.required = true;
      for (const [value, title] of [['open', 'Open (default)'], ['closed', 'Closed']]) {
        const option = document.createElement('option'); option.value = value; option.textContent = title; select.append(option);
      }
      label.append(name, select); list.append(label);
    }
    $('fdsStart').disabled = false;
  } catch (error) { auditLine.textContent = `Geometry validation failed: ${error.message}`; }
}
function showFDSStatus(run) {
  const el = $('fdsRunStatus'); if (!el || !run) return;
  el.hidden = false;
  el.textContent = `FDS ${run.state} · run ${run.run_id} · ${run.geometry_triangle_count?.toLocaleString() || '—'} IFC triangles · files: ${(run.files || []).join(', ') || 'waiting for output'}`;
  const ready = (run.files || []).includes('aegis_room1010.smv');
  const files = $('fdsFiles'); files.replaceChildren();
  for (const name of run.files || []) {
    if (name === 'manifest.json' || name === 'manifest.json.tmp') continue;
    const link = document.createElement('a'); link.href = `/api/fds/run/${encodeURIComponent(run.run_id)}/files/${encodeURIComponent(name)}`;
    link.textContent = name; link.target = '_blank'; link.rel = 'noopener'; files.append(link);
  }
  $('fdsSmokeview').hidden = !ready;
  $('fireClear').hidden = !['running', 'prepared'].includes(run.state);
  $('fireToggle').textContent = ['running', 'prepared'].includes(run.state) ? 'FDS running…' : 'Start FDS fire';
  if (run.state === 'failed') {
    $('aiSafety').textContent = 'FDS RUN FAILED · See run log'; $('aiSafety').classList.add('alert');
    $('aiSummary').textContent = run.log_tail || 'Open the run details for FDS diagnostics.';
  } else if (run.state === 'completed') {
    $('aiSafety').textContent = 'FDS SIMULATION COMPLETE'; $('aiSafety').classList.add('alert');
    $('aiSummary').textContent = `Room 1.010 fire · actual IFC geometry · Smokeview output ${(run.files || []).filter((f) => f.endsWith('.sf') || f.endsWith('.s3d')).join(', ') || 'ready'}`;
  }
}
async function pollFDS(runId) {
  try {
    const run = await api.fdsStatus(runId); S.fdsRun = run; showFDSStatus(run);
    if (['running', 'prepared'].includes(run.state)) fdsPollTimer = setTimeout(() => pollFDS(runId), 2500);
    else if (fdsPollTimer) { clearTimeout(fdsPollTimer); fdsPollTimer = null; }
  } catch (error) { $('fdsRunStatus').textContent = `Could not read FDS status: ${error.message}`; }
}
async function startFDSRun() {
  const selects = [...document.querySelectorAll('#fdsDoorStates select')], doorStates = Object.fromEntries(selects.map((s) => [s.dataset.doorId, s.value]));
  if (selects.some((s) => !s.value)) { $('fdsAudit').textContent = 'Choose open or closed for every IFC door before running.'; return; }
  const start = $('fdsStart'); start.disabled = true; start.textContent = 'Validating and starting FDS…';
  try {
    const run = await api.fdsRun({ room_id: 'room-1-010', door_states: doorStates, duration_s: Number($('fdsDuration').value) || 60 });
    S.fdsRun = run; showFDSStatus(run);
    const room = S.rooms.get('room-1-010'), [x, y] = room.centroid;
    S.fire = { x, y, floor: room.floor, room: room.name, roomId: room.id, fdsRunId: run.run_id };
    wall?.setScenarioFire({ ...S.fire, elevation: S.b.floors.find((f) => f.id === room.floor)?.elevation || 0 });
    viewer.dirty = true; warnAlarm(); $('aiSafety').textContent = 'FDS CFD FIRE ACTIVE · ROOM 1.010'; $('aiSafety').classList.add('alert');
    $('aiSummary').textContent = `FDS ${run.state} · ${run.run_id} · Room 1.013 modeled as non-burning adjacent compartment.`;
    beginEvacuation({ x, y, floor: room.floor, event_id: `fds:${run.run_id}` });
    $('info').innerHTML = `<span class="tag">FDS fire simulation</span><h4>${room.name}</h4>` + row('Run', run.run_id) + row('State', run.state) + row('Adjacent compartment', 'Room 1.013 · non-burning') + '<p class="hint">FDS calculates fire, temperature and soot density from IFC meshes. Open the run details to launch Smokeview after outputs are ready.</p>';
    if (fdsPollTimer) clearTimeout(fdsPollTimer); fdsPollTimer = setTimeout(() => pollFDS(run.run_id), 2500);
  } catch (error) { $('fdsAudit').textContent = `Could not start FDS: ${error.message}`; }
  finally { start.disabled = false; start.textContent = 'Validate geometry & start FDS'; }
}
async function clearFDSRun() {
  if (!S.fdsRun) return;
  try { if (['running', 'prepared'].includes(S.fdsRun.state)) S.fdsRun = await api.fdsStop(S.fdsRun.run_id); }
  catch (error) { $('aiSummary').textContent = `Could not stop FDS: ${error.message}`; return; }
  if (fdsPollTimer) { clearTimeout(fdsPollTimer); fdsPollTimer = null; }
  S.fire = null; wall?.setScenarioFire(null); plan.setFire(null); viewer.dirty = true;
  $('fireClear').hidden = true; $('fireToggle').textContent = 'Start FDS fire';
  $('aiSafety').textContent = 'FDS run stopped'; $('aiSafety').classList.remove('alert');
  $('aiSummary').textContent = `Run ${S.fdsRun.run_id} files are retained for review.`;
}
// ---- Real FDS fire (replay of the FDS CFD results, 1 s simulation = 1 s real) ----
function fdsLabel(text) {
  let el = $('fdsLabel');
  if (!el) { el = document.createElement('div'); el.id = 'fdsLabel'; el.style.cssText = 'position:fixed;bottom:14px;left:50%;transform:translateX(-50%);z-index:60;background:rgba(20,24,32,.82);color:#ffd9b0;font:600 12px system-ui;padding:5px 12px;border-radius:14px;pointer-events:none;border:1px solid #e0602a'; document.body.append(el); }
  el.hidden = !text; if (text) el.textContent = text;
}
// ---- Automatic camera scan: the cameras near the fire are captured off-screen and sent to YOLO (works in every view) ----
function fireScanCameras() {
  if (!S.fire) return [];
  return (S.cams || []).filter((c) => c.floor === S.fire.floor && c.pos).map((c) => ({ c, d: Math.hypot(c.pos[0] - S.fire.x, c.pos[1] - S.fire.y) }))
    .filter((o) => o.d < 18 || o.c.room === S.fire.roomId).sort((a, b) => a.d - b.d).slice(0, 8).map((o) => o.c);
}
function startFireScan() {
  stopFireScan(); S.scanIdx = 0; S.scanBusy = false; S.scanStats = { frames: 0 };
  S.scanTimer = setInterval(async () => {
    if (S.scanBusy || !S.fire || S.evacuationSent) return;
    const cams = fireScanCameras(); if (!cams.length) return;
    const cam = cams[S.scanIdx++ % cams.length]; S.scanBusy = true;
    try {
      const out = await captureSceneFrame(viewer, cameraFromRecord(cam, 960, 540), { width: 960, height: 540, quality: 0.8 });
      const r = await fetch('/api/vision/detect', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ camera_id: cam.id, jpeg: out.jpeg }) });
      if (r.ok) { S.scanStats.frames++; onCameraAI(cam, await r.json()); }
      const hz = hazardForCamera(cam);
      if (hz && (hz.flame.length || hz.smoke.length >= 3)) { const avg = (l, top) => Math.min(99, Math.round(100 * l.reduce((a, p) => a + p[4], 0) / l.length / top));
        showFireBanner({ fire: hz.flame.length > 0 || undefined, smoke: hz.smoke.length >= 3 || undefined, fireConf: hz.flame.length ? avg(hz.flame, 0.85) : undefined, smokeConf: hz.smoke.length >= 3 ? avg(hz.smoke, 0.30) : undefined, cam: cam.name, room: S.fire?.room, source: 'camera view of FDS fire (YOLO model: no box)' }); }
    } catch (e) { console.warn('camera scan', e); }
    finally { S.scanBusy = false; }
  }, 1500);
}
function stopFireScan() { clearInterval(S.scanTimer); S.scanTimer = null; }
// ---- Fire / smoke warning cards (centre of the screen). Red = fire, yellow = smoke. They stay until the user closes them. ----
function ensureBannerStyle() {
  if ($('fireBannerCss')) return; const st = document.createElement('style'); st.id = 'fireBannerCss';
  st.textContent = `#hzWrap{position:fixed;inset:0;display:flex;align-items:center;justify-content:center;gap:34px;z-index:90;pointer-events:none;flex-wrap:wrap;font-family:system-ui,sans-serif}
.hz-card{pointer-events:auto;position:relative;width:min(380px,88vw);margin-top:44px;border-radius:22px;padding:56px 18px 18px;text-align:center;box-shadow:0 14px 44px rgba(0,0,0,.45);animation:hzPop .35s ease-out}
.hz-card.fire{background:#f2192e}.hz-card.smoke{background:#fdc10a}
.hz-icon{position:absolute;top:-44px;left:50%;transform:translateX(-50%);width:88px;height:88px;border-radius:50%;border:6px solid #fff;display:flex;align-items:center;justify-content:center;font:900 52px system-ui;color:#fff;box-shadow:0 6px 16px rgba(0,0,0,.3)}
.hz-card.fire .hz-icon{background:#ffb800}.hz-card.smoke .hz-icon{background:#e11d2e}
.hz-title{font:900 30px system-ui;margin:2px 0 12px}.hz-card.fire .hz-title{color:#fff}.hz-card.smoke .hz-title{color:#262a5c}
.hz-body{background:#f1f4fa;color:#263043;border-radius:14px;padding:14px 14px;font:600 14px/1.5 system-ui;text-align:left}
.hz-body b{display:block;font-size:16px;margin-bottom:4px;color:#111}
.hz-ok{margin-top:14px;border:0;border-radius:18px;padding:7px 34px;font:900 14px system-ui;cursor:pointer}.hz-card.fire .hz-ok{background:#ffb800;color:#7a1020}.hz-card.smoke .hz-ok{background:#e11d2e;color:#fff}
.hz-x{position:absolute;top:-12px;right:-12px;width:36px;height:36px;border-radius:50%;border:0;background:#262a5c;color:#fff;font:900 18px system-ui;cursor:pointer;box-shadow:0 4px 10px rgba(0,0,0,.4)}
@keyframes hzPop{from{transform:scale(.7);opacity:0}to{transform:scale(1);opacity:1}}`;
  document.head.append(st);
}
function showFireBanner(info) {
  if (!S.bannerInfo && !info.source) return;
  S.bannerDismissed ||= { fire: false, smoke: false };
  S.bannerInfo = { ...(S.bannerInfo || {}), ...Object.fromEntries(Object.entries(info).filter(([, v]) => v !== undefined)) };
  const b = S.bannerInfo, wantFire = !!b.fire || (!b.fire && !b.smoke), wantSmoke = !!b.smoke;
  ensureBannerStyle();
  let wrap = $('hzWrap'); if (!wrap) { wrap = document.createElement('div'); wrap.id = 'hzWrap'; document.body.append(wrap); }
  const card = (kind, on, title, conf) => {
    let el = wrap.querySelector(`.hz-card.${kind}`);
    if (!on || S.bannerDismissed[kind]) { el?.remove(); return; }
    if (!el) {
      el = document.createElement('div'); el.className = `hz-card ${kind}`;
      el.innerHTML = '<button class="hz-x" aria-label="Close">✕</button><div class="hz-icon">!</div><div class="hz-title">Warning!</div><div class="hz-body"></div><button class="hz-ok">OK</button>';
      const close = () => { S.bannerDismissed[kind] = true; el.remove(); };
      el.querySelector('.hz-x').onclick = close; el.querySelector('.hz-ok').onclick = close;
      wrap.append(el);
    }
    el.querySelector('.hz-body').innerHTML = `<b>${title} at ${b.room || 'Room'}</b>Camera: ${b.cam || '—'}${conf != null ? ` · confidence ${conf}%` : ''}<br>Seen by: ${b.source}${b.note ? `<br>${b.note}` : ''}`;
  };
  card('fire', wantFire, 'Fire notification', b.fireConf);
  card('smoke', wantSmoke, 'Smoke notification', b.smokeConf);
}
function hideFireBanner() { S.bannerInfo = null; S.bannerDismissed = { fire: false, smoke: false }; $('hzWrap')?.remove(); $('fireBanner')?.remove(); }
function inPoly(x, y, ring) { let c = false; for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) { const [xi, yi] = ring[i], [xj, yj] = ring[j]; if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c; } return c; }
function hazardForCamera(cam) {
  if (!fireSmoke || !S.fire || cam.floor !== S.fire.floor) return null;
  const ring = S.rooms.get(cam.room)?.polygon; if (!ring) return null;
  const p = fireSmoke.getPuffs(), pick = (arr, n, minA) => { const out = []; for (let i = 0; i < n; i++) { const o = i * 8; if (arr[o + 6] >= minA && inPoly(arr[o], arr[o + 1], ring)) out.push([arr[o], arr[o + 1], arr[o + 2], arr[o + 7], arr[o + 6]]); } return out; };
  return { smoke: pick(p.smoke, p.ns, 0.10), flame: pick(p.flame, p.nf, 0.35) };
}
async function startFDSReplay() {
  try {
    if (!fireSmoke) {
      let last2d = 0, lastBlockedAt = 0;
      fireSmoke = new FireSmoke(viewer.scene, (t) => {
        viewer.dirty = true; if (wall) wall.needs = true;
        fdsLabel(t == null ? '' : `FDS simulation, ${S.fire?.room || 'Room'} · t = ${t.toFixed(0)} s`);
        if (Number.isFinite(t) && false && fireSmoke?.H && performance.now() - (S.lastHazardPush || 0) >= 950) {
          S.lastHazardPush = performance.now();
          const meta = fireSmoke.H.meta, hazardFloor = S.rooms.get(meta.fire_room)?.floor || 'floor-1';
          const blocked = fireSmoke.blocked(), signature = blocked.map((p) => `${p[0].toFixed(2)},${p[1].toFixed(2)}`).join(';');
          if (signature !== S.lastHazardSignature) {
            S.lastHazardSignature = signature; S.hazardVersion = (S.hazardVersion || 0) + 1;
            fetch('/api/sim/hazards', { method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ floor: hazardFloor, blocked_cells: blocked, version: S.hazardVersion, t }) }).catch((e) => console.warn('FDS route hazard update', e));
          }
        }
        const now = performance.now(); if (S.view === '2d' && now - last2d > 250) { last2d = now; plan.hazard = fireSmoke.footprint(); plan.draw(); }
        if (plan && now - lastBlockedAt > 250) { lastBlockedAt = now; plan.blockedCells = fireSmoke.blocked(); plan.draw(); }
      });
      const render = plan.render.bind(plan);
      plan.render = function () {
        render();
        const h = this.hazard; if (!h || !(this.floor == null || this.floor === 'floor-1')) return;
        const c = this.ctx, d = this.dpr || 1, s = this.v.s, tx = this.v.tx, ty = this.v.ty, w = h.cell * s;
        c.save(); c.setTransform(d, 0, 0, d, 0, 0);
        for (const [x, y, a, fl] of h.cells) {
          c.fillStyle = fl ? 'rgba(255,120,20,.75)' : `rgba(70,70,78,${Math.min(0.55, 0.12 + a * 0.5)})`;
          c.fillRect(x * s + tx - w / 2, -y * s + ty - w / 2, w + 0.5, w + 0.5);
        }
        c.restore();
      };
    }
    $('fireToggle').disabled = true; $('fireToggle').textContent = 'Loading FDS results…';
    const avail = await (await fetch('/api/fire/rooms')).json();
    if (!avail.length) throw new Error('no FDS results yet');
    const chosen = S.sel?.kind === 'room' ? avail.find((a) => a.room_id === S.sel.id) : null;
    const pick = chosen || avail[Math.floor(Math.random() * avail.length)];
    const note = S.sel?.kind === 'room' && !chosen ? ` (no FDS run for the selected room; FDS rooms: ${avail.map((a) => a.name).join(', ')})` : '';
    const meta = await fireSmoke.load(pick.room_id);
    const room = S.rooms.get(pick.room_id), [fx, fy] = meta.fire_xy || room.centroid;
    S.fire = { x: fx, y: fy, floor: room.floor, room: room.name, roomId: room.id, source: 'fds' };
    S.evacuationSent = false; S.fireAlarmed = false; S.fireCameraHits = new Map(); S.fireSources = new Map(); hideFireBanner();
    clearTimeout(S.fireFallback); fetch('/api/evac/warmup').catch(() => {});
    fetch('/api/region_state/reset', { method: 'POST' }).catch(() => {});
    if (wall) { wall.hazardFor = hazardForCamera; wall.fireActive = true; wall.needs = true; }
    const ai = $('aiToggle'); if (ai && ai.getAttribute('aria-pressed') !== 'true') { ai.setAttribute('aria-pressed', 'true'); ai.classList.add('active'); ai.textContent = 'YOLO: On'; wall?.setVision(true); }
    fireSmoke.play(); plan.setFire(null); viewer.dirty = true; startFireScan();
    $('fireClear').hidden = false; $('fireToggle').textContent = 'Restart FDS fire'; $('fireToggle').disabled = false;
    $('aiSafety').textContent = 'FDS fire running · waiting for camera AI detection'; $('aiSafety').classList.remove('alert');
    $('aiSummary').textContent = `FDS CFD results (${meta.note || 'FDS 6.11.2'}) · ${room.name} fire started${note} · nobody is evacuated until a camera detects fire or smoke.`;
    // Fallback only if YOLO sees nothing: clearly labelled, never silent.
    S.fireFallback = setTimeout(() => {
      if (S.evacuationSent || !S.fire) return;
      $('aiSafety').textContent = 'FALLBACK · camera AI saw no fire/smoke box in 25 s'; $('aiSafety').classList.add('alert'); warnAlarm();
      showFireBanner({ source: 'FALLBACK timer (YOLO model saw nothing in 25 s)', note: 'evacuation started' });
      beginEvacuation({ x: S.fire.x, y: S.fire.y, floor: S.fire.floor, event_id: `fallback:${S.fire.roomId}:${Date.now()}` });
    }, 25000);
  } catch (error) { $('aiSummary').textContent = `Could not load FDS results: ${error.message}`; $('fireToggle').disabled = false; $('fireToggle').textContent = 'Start FDS fire'; }
}
function stopFDSReplay() {
  clearTimeout(S.fireFallback); stopFireScan(); fireSmoke?.stop(); if (wall) wall.fireActive = false; if (plan) { plan.hazard = null; plan.draw(); }
  S.fire = null; if (plan) plan.blockedCells = []; viewer.dirty = true; if (wall) wall.needs = true;
  $('fireClear').hidden = true; $('fireToggle').textContent = 'Start FDS fire'; hideFireBanner();
  $('aiSafety').textContent = 'FDS fire stopped'; $('aiSafety').classList.remove('alert');
}
async function openFDSResults() {
  try { await api.fdsSmokeview(S.fdsRun.run_id); $('fdsRunStatus').textContent += ' · Smokeview launched on this PC'; }
  catch (error) { $('fdsRunStatus').textContent = `Smokeview could not open: ${error.message}`; }
}
function warnAlarm() {
  if (S.warningPlaying) return; S.warningPlaying = true;
  try {
    const Audio = window.AudioContext || window.webkitAudioContext; if (!Audio) return;
    const ctx = new Audio(); ctx.resume?.();
    for (let i = 0; i < 3; i++) {
      const osc = ctx.createOscillator(), gain = ctx.createGain(); osc.type = 'sawtooth'; osc.frequency.value = 880;
      gain.gain.setValueAtTime(0.0001, ctx.currentTime + i * 0.48); gain.gain.exponentialRampToValueAtTime(0.16, ctx.currentTime + i * 0.48 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + i * 0.48 + 0.22); osc.connect(gain); gain.connect(ctx.destination);
      osc.start(ctx.currentTime + i * 0.48); osc.stop(ctx.currentTime + i * 0.48 + 0.24);
    }
    setTimeout(() => { ctx.close(); S.warningPlaying = false; }, 1800);
  } catch { S.warningPlaying = false; }
}
async function beginEvacuation(event) {
  // Detection no longer moves anybody by itself: it records the fire and enables the "Run Evacuation" button.
  if (S.evacuationSent) return;
  S.evacuationSent = true; S.fireDetect = { event_id: event.event_id, x: event.x, y: event.y, floor: event.floor };
  evac?.onFireDetected();
  $('aiSummary').textContent = 'Fire detected · press "Run Evacuation" to plan one route per person.';
}
function fireLocationForCamera(camera) {
  const room = camera.room && S.rooms.get(camera.room), point = room?.walk_point || room?.centroid || camera.target;
  if (point) return { x: Number(point[0]), y: Number(point[1]), floor: camera.floor, location_source: 'camera-room representative point' };
  return S.fire && S.fire.floor === camera.floor ? { x: S.fire.x, y: S.fire.y, floor: S.fire.floor, location_source: 'scenario fire point' } : null;
}
function onCameraAI(camera, result) {
  const people = (result.detections || []).filter((d) => d.label === 'person').length;
  const modelHazard = !!(result.fire || result.smoke), scenarioHazard = false;   // only the camera AI (YOLO) may raise the alarm
  const hazard = modelHazard || scenarioHazard;
  $('aiSafety').textContent = modelHazard
    ? `WARNING · YOLO ${result.fire ? 'FIRE' : ''}${result.fire && result.smoke ? ' + ' : ''}${result.smoke ? 'SMOKE' : ''} DETECTED`
    : scenarioHazard ? `WARNING · FDS FIRE EVENT · ${S.fire.room}` : 'NO FIRE OR SMOKE DETECTED';
  $('aiSafety').classList.toggle('alert', hazard);
  const modelSummary = `YOLO boxes: ${result.detections?.length || 0} · ${result.fire ? 'fire detected' : 'no fire box'} · ${result.smoke ? 'smoke detected' : 'no smoke box'}`;
  $('aiSummary').textContent = `${camera.name} · ${people} people · ${scenarioHazard ? `scenario fire: ${S.fire.room} · ` : ''}${modelSummary}`;
  if (hazard) {
    S.fireCameraHits ||= new Map(); const hits = (S.fireCameraHits.get(camera.id) || 0) + 1; S.fireCameraHits.set(camera.id, hits);
    if (modelHazard) {
      const cf = (label) => Math.round(100 * Math.max(0, ...(result.detections || []).filter((d) => d.label === label).map((d) => d.confidence || 0)));
      showFireBanner({ fire: !!result.fire || undefined, smoke: !!result.smoke || undefined, fireConf: result.fire ? cf('fire') : undefined, smokeConf: result.smoke ? cf('smoke') : undefined, cam: camera.name, room: S.fire?.room, source: 'YOLO model' });
    }
    if (!S.fireAlarmed) { S.fireAlarmed = true; warnAlarm(); }
    S.fireSources ||= new Map(); const source = S.fireSources.get(camera.id) || { active: false, clear: 0 };
    source.clear = 0;
    const isNewSource = !source.active; source.active = true; S.fireSources.set(camera.id, source);
    if (modelHazard && isNewSource) {
      const point = fireLocationForCamera(camera);
      if (point) beginEvacuation({ ...point, replan: S.evacuationSent, event_id: `yolo:${camera.id}:${Date.now()}` });
      else $('aiSummary').textContent += ' · camera location could not be mapped to building coordinates';
    }
  } else {
    if (S.fireCameraHits) S.fireCameraHits.set(camera.id, 0);
    const source = S.fireSources?.get(camera.id);
    if (source && ++source.clear >= 3) S.fireSources.delete(camera.id);
  }
}
async function stopLive() {
  if (!live) return;
  await live.stop(); evac?.reset();
  viewer.setEvacuationRoutes([]);
  plan?.setEvacuationRoutes([]);
  if (S.view === 'sim') setView('3d');
  document.body.classList.toggle('cams-live', S.view === 'cams' && !!live?.running);
  if (S.view === 'cams' && wall) { wall.needs = true; }
  syncSimButton();
}
function wireLive() {
  live = new LiveSim(viewer, { floorElevations: Object.fromEntries(S.b.floors.map((f) => [f.id, f.elevation])), onSelect: (p) => {
    if (p.cleared) { evac?.onSelectEvent(p); return; }
    const plan1 = evac?.run?.plans.get(p.idx);
    $('info').innerHTML = `<span class="tag">Live person · ${p.selected ? 'highlighted' : 'highlight removed'}</span><h4>${p.name || `Person ${p.idx + 1}`}</h4>` +
      row('Floor', floorName(p.floor)) + row('Character', p.character || '—') + row('Initial room', p.roomName || p.room || '—') +
      row('Status', p.activity === 'safe' ? 'At safe assembly' : (p.activity === 'evacuating' ? 'Evacuating' : (p.state === 0 ? 'Walking' : 'Standing'))) +
      row('Position (x, y)', `${Number(p.x).toFixed(2)}, ${Number(p.y).toFixed(2)}`) + row('Speed', `${Number(p.speed || 0).toFixed(2)} m/s`) +
      (plan1 ? row('Exit', `${plan1.exit_id || 'no route'} → ${plan1.assembly || '—'}`) + row('Route length', `${plan1.length_m} m`) + row('Smoke risk', plan1.risk) : '') +
      row('Simulation time', `${Number(p.t).toFixed(1)} s`);
    evac?.onSelectEvent(p);
  }, onUpdate: (people) => {
    S.livePeople = people; if (S.view === '2d') plan?.setAgents(people);
  } });
  evac = new EvacUI({ S, getLive: () => live, viewer, getPlan: () => plan, getFireT: () => fireSmoke?.t,
    floorElev: Object.fromEntries(S.b.floors.map((f) => [f.id, f.elevation])) });
  if (wall) { wall.simTime = () => live?.running ? live.t : null; wall.clock(); }
  $('simBtn').onclick = async () => {
    if (live.running && S.view === 'sim') { await stopLive(); return; }
    if (live.running) { setView('sim'); return; }
    syncSimButton(true); live.setStatus('Starting the JuPedSim 2.0.0 engine…'); $('simHud').hidden = false;
    try {
      const speed = Number($('simSpeed').value) || 1.0;
      const count = Math.max(50, Math.min(300, Number.parseInt($('agentCount').value, 10) || 100)); $('agentCount').value = String(count);
      const r = await live.start(count, speed);
      S.evacuationSent = false; S.fireAlarmed = false; S.fireCameraHits = new Map(); S.fireSources = new Map(); evac?.reset(); fetch('/api/evac/warmup').catch(() => {});
      viewer.setEvacuationRoutes([]);
      plan?.setEvacuationRoutes([]);
      const ai = $('aiToggle');
      if (ai.getAttribute('aria-pressed') !== 'true') { ai.setAttribute('aria-pressed', 'true'); ai.classList.add('active'); ai.textContent = 'YOLO: On'; wall?.setVision(true); }
      live.setStatus(`${r.agents} people · ${r.engine} · ${speed.toFixed(1)}× · ${r.topology?.scenario_links_used || 0} assumed connectors`); setView('sim');
      if (S.pendingEvacuation) { const event = S.pendingEvacuation; S.pendingEvacuation = null; await beginEvacuation(event); }
    }
    catch (e) { live.setStatus(`Could not start: ${e.message}`); $('simHud').hidden = true; }
    finally { syncSimButton(); }
  };
  $('simStop').onclick = stopLive;
  fetch('/api/sim/status').then((r) => r.json()).then((s) => {
    if (s.running) { live.running = true; live.runId = s.run_id; live.setStatus(`Simulation already running · run #${s.run_id}`); live.show(liveVisibleInView(S.view, true)); }
    syncSimButton();
  }).catch(() => {});
}
function wireTour() {
  const cap = $('tourCap'); let capT = 0;
  tour = new Tour(viewer, {
    onCaption: (txt, kind) => { if (kind === 'door' && performance.now() - capT < 1800) return; cap.textContent = txt; if (kind !== 'door') capT = performance.now(); },
    onState: (st) => { if (!st) return; $('tourTitle').textContent = `${st.segment}/${st.segments} · ${st.title}`; $('tourEta').textContent = `${Math.round(st.pct * 100)}% · ${fmtEta(st.etaMin)}`; $('tourBar').style.width = `${st.pct * 100}%`; $('tPause').textContent = st.paused ? '▶ Resume' : '⏸ Pause'; },
    onFade: (o) => ($('fade').style.opacity = o),
    onEnd: () => { if (viewer.rec) toggleRec(false); },
  });
  $('roundBtn').onclick = startRound; $('tStop').onclick = () => tour.stop(); $('tPause').onclick = () => tour.toggle();
  $('tNext').onclick = () => tour.nextStop(); $('tPrev').onclick = () => tour.prevStop(); $('tSeg').onclick = () => tour.nextSegment();
  $('tSpeed').onchange = (e) => tour.setSpeed(+e.target.value); $('tRec').onclick = () => toggleRec();
  $('tClean').onclick = () => document.body.classList.toggle('clean'); $('tFull').onclick = () => (document.fullscreenElement ? document.exitFullscreen() : $('stage').requestFullscreen?.());
  $('roundDeco').onchange = (e) => tour.decorate(e.target.checked);
  window.addEventListener('keydown', (e) => {
    if (!tour.running || e.target.tagName === 'SELECT') return;
    if (e.code === 'Space') { e.preventDefault(); tour.toggle(); } else if (e.code === 'KeyN') tour.nextStop(); else if (e.code === 'KeyP') tour.prevStop();
    else if (e.code === 'KeyH') document.body.classList.toggle('clean'); else if (e.code === 'Escape' && !document.fullscreenElement) tour.stop();
  });
}
async function show2D() {
  setView('2d'); const s = S.sel;
  const fl = s ? (s.kind === 'room' ? S.rooms.get(s.id)?.floor : S.elements.get(s.id)?.floor) : null;
  const target = fl && occupied().some((f) => f.id === fl) ? fl : S.floor || occupied()[0].id;
  await loadFloorPlan(target); if (s) plan.focusOn(s.id);
}
function show3D() {
  setView('3d'); const s = S.sel; if (!s) return;
  if (s.kind === 'room') {
    const r = S.rooms.get(s.id), fl = S.b.floors.find((f) => f.id === r.floor);
    setMode3d(r.floor, false); viewer.highlight([]); viewer.showRoom(r, fl.elevation);
  } else {
    const e = S.elements.get(s.id); viewer.clearRoom();
    const fl = S.b.floors.find((f) => f.id === e.floor); if (fl && S.mode3d !== 'all' && e.bbox[0][2] > fl.elevation + 2.9) setMode3d('all', false);
    viewer.highlight([s.id]); viewer.flyToElement(s.id);
  }
}
function setMode3d(mode, fly = true) {
  S.mode3d = mode; viewer.setFloorMode(mode === 'all' ? null : mode, $('isolate').checked);
  const r = document.querySelector(`input[name=f3d][value="${mode}"]`); if (r) r.checked = true;
}
function walkInRoom(r) {
  setView('3d'); const fl = S.b.floors.find((f) => f.id === r.floor);
  viewer.clearRoom(); S.mini.mode = 'follow'; $('miniMode').textContent = 'Overview';
  const doors = S.nav.doors.filter((d) => r.doors.includes(d.id));
  const [px, py] = r.walk_point; let face = null, best = 1e9;
  for (const d of doors) { const dd = Math.hypot(d.position[0] - px, d.position[1] - py); if (dd > 0.8 && dd < best) { best = dd; face = [d.position[0] - px, d.position[1] - py]; } }
  viewer.walkAt(px, py, fl.elevation, face);
}

// ---------- orientation helpers (first person)
const floorAtZ = (z) => { const fl = occupied(); let f = fl[0]; for (const x of fl) if (x.elevation <= z + 0.6) f = x; return f; };
function pip(ring, x, y) { let c = false; for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) { const [xi, yi] = ring[i], [xj, yj] = ring[j]; if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) c = !c; } return c; }
function roomAt(x, y, fid) {
  if (!roomCache.has(fid)) roomCache.set(fid, [...S.rooms.values()].filter((r) => r.floor === fid).map((r) => { const xs = r.polygon.map((p) => p[0]), ys = r.polygon.map((p) => p[1]); return { r, b: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)] }; }));
  let best = null;
  for (const { r, b } of roomCache.get(fid)) if (x >= b[0] && x <= b[2] && y >= b[1] && y <= b[3] && pip(r.polygon, x, y) && (!best || r.area_m2 < best.area_m2)) best = r;
  return best;
}
async function setMiniFloor(fid) {
  if (S.mini.floor === fid) return; S.mini.floor = fid; const tok = ++S.mini.token; renderMiniTabs();
  const p = await ensurePlan(fid); if (tok !== S.mini.token) return;
  mini.setOptions({ minor: false, rooms: true }); mini.setData(p.elements, [...S.rooms.values()].filter((r) => r.floor === fid)); S.mini.ready = fid;
}
function renderMiniTabs() {
  $('miniTabs').innerHTML = [...occupied()].map((f) => `<button data-f="${f.id}" class="${S.mini.floor === f.id ? 'active' : ''}">${f.name}</button>`).join('');
  document.querySelectorAll('#miniTabs button').forEach((b) => (b.onclick = async () => { S.mini.mode = 'overview'; $('miniMode').textContent = 'Follow me'; await setMiniFloor(b.dataset.f); mini.fit(); }));
}
const ARROWS = ['⬆ ahead', '↗ ahead-right', '➡ right', '↘ behind-right', '⬇ behind', '↙ behind-left', '⬅ left', '↖ ahead-left'];
function onWalkTick(t) {
  const fl = floorAtZ(t.feetY), yaw = Math.atan2(-t.dz, t.dx);
  if (S.mini.mode === 'follow') {
    if (S.mini.floor !== fl.id) setMiniFloor(fl.id);
    if (S.mini.ready === fl.id) mini.follow(t.x, t.y, yaw, 9);
  } else if (S.mini.floor === fl.id) mini.setMarker(t.x, t.y, yaw); else mini.marker = null;
  const room = roomAt(t.x, t.y, fl.id);
  let door = null, dist = 1e9;
  for (const d of S.nav.doors) { if (d.floor !== fl.id) continue; const dd = Math.hypot(d.position[0] - t.x, d.position[1] - t.y); if (dd < dist) { dist = dd; door = d; } }
  let dirTxt = '';
  if (door && dist < 40) { let rel = Math.atan2(door.position[1] - t.y, door.position[0] - t.x) - yaw; rel = Math.atan2(Math.sin(rel), Math.cos(rel)); dirTxt = ARROWS[((Math.round(-rel / (Math.PI / 4)) % 8) + 8) % 8]; }
  $('here').innerHTML = `<b>${fl.name}</b> · ${room ? `${room.name} <span>(${room.area_m2} m²)</span>` : '<span>corridor / open area</span>'}` + (door && dist < 40 ? ` · <span>nearest door ${dist.toFixed(1)} m ${dirTxt}</span>` : '');
}
function pick3d(id, pt) {
  if (!id) { S.roomHere = null; select(null, '3d'); return; }
  const e = S.elements.get(id); S.roomHere = pt ? roomAt(pt.x, -pt.z, floorAtZ(pt.y).id) : null;
  if (S.roomHere && e && ['IfcSlab', 'IfcCovering'].includes(e.ifc_type)) select({ kind: 'room', id: S.roomHere.id }, '3d');
  else select({ kind: 'element', id }, '3d');
}
function defaultSpawn() {
  const rs = [...S.rooms.values()].filter((r) => r.floor === occupied()[0].id && r.kind === 'room' && r.doors.length && r.area_m2 > 25 && r.area_m2 < 120);
  rs.sort((a, b) => b.doors.length - a.doors.length || b.area_m2 - a.area_m2); return rs[0] || [...S.rooms.values()][0];
}

function renderFloorButtons() {
  const fl = occupied();
  $('floors3d').innerHTML = `<label><input type="radio" name="f3d" value="all" ${S.mode3d === 'all' ? 'checked' : ''}> All floors</label>` +
    [...fl].reverse().map((f) => `<label><input type="radio" name="f3d" value="${f.id}" ${S.mode3d === f.id ? 'checked' : ''}> ${f.name} <span class="hint">(+${f.elevation.toFixed(1)} m)</span></label>`).join('');
  document.querySelectorAll('input[name=f3d]').forEach((i) => (i.onchange = () => setMode3d(i.value)));
  $('floors2d').innerHTML = fl.map((f) => `<button data-f="${f.id}" class="${S.floor === f.id ? 'active' : ''}">${f.name}<small>IFC level ${f.ifc_storey} · elevation +${f.elevation.toFixed(1)} m</small></button>`).join('');
  document.querySelectorAll('#floors2d button').forEach((b) => (b.onclick = () => loadFloorPlan(b.dataset.f)));
}

function wire() {
  $('globalControls').onclick = (e) => {
    if (e.target.closest('#fireToggle')) { startFDSReplay(); return; }
    if (e.target.closest('#fireClear')) { stopFDSReplay(); return; }
    if (e.target.closest('#densityToggle')) {
      const b = $('densityToggle'), on = b.getAttribute('aria-pressed') !== 'true';
      b.setAttribute('aria-pressed', String(on)); b.classList.toggle('active', on); plan.setHeatmap(on); live?.setHeatmap(on); return;
    }
    if (e.target.closest('#aiToggle')) {
      const b = $('aiToggle'), on = b.getAttribute('aria-pressed') !== 'true'; b.setAttribute('aria-pressed', String(on));
      b.classList.toggle('active', on); b.textContent = on ? 'YOLO: On' : 'YOLO: Off'; wall?.setVision(on);
      if (on) { $('aiSafety').textContent = 'YOLO ready · open a live camera'; $('aiSafety').classList.remove('alert'); }
      else { $('aiSafety').textContent = 'AI detection paused'; $('aiSafety').classList.remove('alert'); }
      return;
    }
    const mode = e.target.closest('[data-light]')?.dataset.light; if (!mode) return;
    const filters = { day: 'none', artificial: 'sepia(.13) brightness(1.06) contrast(1.04)', night: 'grayscale(1) brightness(.78) contrast(1.18)' };
    viewer.renderer.domElement.style.filter = filters[mode];
    wall?.setLightFilter(filters[mode]);
    $('stage').classList.toggle('lighting-night', mode === 'night');
    document.querySelectorAll('#globalControls [data-light]').forEach((b) => b.classList.toggle('active', b.dataset.light === mode));
  };
  $('tab3d').onclick = () => show3D(); $('tab2d').onclick = () => show2D();
  $('fdsStart').onclick = startFDSRun; $('fdsSmokeview').onclick = openFDSResults;
  $('fdsClose').onclick = () => $('fdsDialog').close();
  $('isolate').onchange = () => setMode3d(S.mode3d); $('homeBtn').onclick = () => viewer.homeCamera();
  $('zoomIn3d').onclick = () => viewer.zoomBy(0.65); $('zoomOut3d').onclick = () => viewer.zoomBy(1 / 0.65);
  $('walkBtn').onclick = () => walkInRoom(defaultSpawn());
  $('exitWalk').onclick = () => viewer.exitWalk();
  $('fitBtn').onclick = () => plan.fit();
  $('showFurn').onchange = (e) => viewer.setFurnitureVisible(e.target.checked);
  $('miniMode').onclick = () => { S.mini.mode = S.mini.mode === 'follow' ? 'overview' : 'follow'; $('miniMode').textContent = S.mini.mode === 'follow' ? 'Overview' : 'Follow me'; if (S.mini.mode === 'overview') mini.fit(); };
  $('showRooms').onchange = (e) => plan.setOptions({ rooms: e.target.checked });
  $('showMinor').onchange = (e) => plan.setOptions({ minor: e.target.checked });
  $('retryBtn').onclick = () => location.reload();
  $('tabCams').onclick = showCams; $('tabJps').onclick = () => setView('jps'); $('tabVal').onclick = () => setView('val');
  $('jpsDownload').onclick = () => { window.location.assign('/api/jupedsim/building.ifc'); };
  $('showVeg').onchange = (e) => { if (veg) { veg.visible = e.target.checked; viewer.dirty = true; } };
  $('camFilter').onclick = (e) => { const f = e.target.dataset?.f; if (!f) return; wall.filter = f; document.querySelectorAll('#camFilter button').forEach((b) => b.classList.toggle('active', b === e.target)); wall.page = 0; wall.refresh(); renderCamFloors(); };
  $('camSmall').onchange = (e) => { wall.small = e.target.checked; wall.refresh(); renderCamFloors(); };
  $('showCams').onchange = (e) => viewer.setCameraMarkersVisible(e.target.checked); $('camCycle').onchange = (e) => (wall.cycle = e.target.checked);
  $('camLayout').onchange = (e) => { const [c, r] = e.target.value.split('x').map(Number); wall.setLayout(c, r); };
  $('camPrev').onclick = () => wall.go(-1); $('camNext').onclick = () => wall.go(1);
}

async function boot() {
  const cross = document.createElement('div'); cross.id = 'crosshair'; cross.hidden = true; $('stage').appendChild(cross);
  plan = new Plan2D($('plan'), $('scaleBar'), { onSelect: (h) => h?.kind === 'agent' ? live?.selectByIndex(h.idx) : select(h, '2d') });
  viewer = new Viewer3D($('view3d'), {
    onPick: (id, pt) => pick3d(id, pt), onPickPerson: (ndc, camera) => live?.pickPerson(ndc, camera), onWalkTick,
    onWalkChange: (st) => { const walking = st !== 'off'; $('walkHud').hidden = !walking || st === 'auto'; $('tourHud').hidden = st !== 'auto'; if (st === 'off') document.body.classList.remove('clean'); $('mini').hidden = !walking; $('lockHint').hidden = st !== 'unlocked'; cross.hidden = st !== 'locked'; },
  });
  mini = new Plan2D($('miniCv'), null, { mini: true, onWorldClick: (x, y) => { const f = S.mini.floor; if (!f) return; viewer.walkAt(x, y, S.b.floors.find((q) => q.id === f).elevation); S.mini.mode = 'follow'; $('miniMode').textContent = 'Overview'; } });
  validator = new Validator({ ensurePlan, rooms: S.rooms, floorName, onShow3D: (door) => { setView('3d'); setMode3d('all'); select({ kind: 'element', id: door }, '3d'); viewer.highlight([door]); viewer.flyToElement(door); } });
  wire();
  try {
    overlay('Loading building data…', 0.05);
    const [b, els, rooms, nav] = await Promise.all([api.building(), api.elements(), api.rooms(), api.navigation()]);
    S.b = b; S.nav = nav; els.forEach((e) => S.elements.set(e.id, e)); rooms.forEach((r) => S.rooms.set(r.id, r));
    S.floor = occupied()[0].id;
    $('buildingBadge').innerHTML = `<b>${b.name}</b> · ${occupied().length} floors · ${els.length.toLocaleString()} IFC elements · ${rooms.length} derived rooms`;
    renderFloorButtons(); viewer.setMeta(els, b.floors);
    try { viewer.setColors(await api.colors()); } catch (e) { console.warn('colors.json not available (optional)', e); }
    overlay('Loading 3D model…', 0.1);
    const n = await viewer.load(api.modelUrl, (p) => overlay(`Loading 3D model… ${Math.round(p * 100)}%`, 0.1 + p * 0.9));
    console.log(`AEGIS: ${n} meshes loaded`);
    try {
      const fi = await api.furniture();
      if (fi.length) { const k = await viewer.loadFurniture('/api/furniture.glb'); if (k) { fi.forEach((x) => S.elements.set(x.id, x)); $('furnRow').hidden = false; $('buildingBadge').innerHTML += ` · ${k} furniture items`; } }
    } catch (e) { console.warn('furniture not loaded', e); }
    try { veg = buildVegetation(viewer); $('buildingBadge').innerHTML += ` · ${veg.userData.trees} trees / ${veg.userData.shrubs} shrubs`; } catch (e) { console.warn('landscaping skipped', e); }
    wall = new CameraWall(viewer, { host: $('camHost'), grid: $('camGrid'), bar: { pageInfo: $('camPage') }, onAI: onCameraAI,
      onWalk: (c) => { const r = S.rooms.get(c.room); if (r) { setView('3d'); walkInRoom(r); } },
      onOpen3d: (c) => { setView('3d'); setMode3d('all'); if (c.room) select({ kind: 'room', id: c.room }, '3d'); viewer.focusCamera(c); } });
    wall.liveActive = () => !!live?.active && !!live?.running;
    let cams = []; try { cams = (await api.cctv()).cameras || []; } catch {}
    S.cams = cams; wall.setCameras(cams); viewer.setCameraMarkers(cams); $('buildingBadge').innerHTML += ` · ${cams.length} CCTV cameras`;
    wireTour(); wireLive();
    try {
      tour.load(await api.round()); const sel = $('roundScope'); sel.innerHTML = tour.scopes().map((o) => `<option value="${o.id}">${o.label}</option>`).join('');
      sel.disabled = false; $('roundBtn').disabled = false; $('roundNote').textContent = `Route length ${(tour.data.total_m / 1000).toFixed(1)} km ≈ ${Math.round(tour.data.total_m / 1.4 / 60)} min at 1×. Space = pause, N / P = next / previous stop, Esc = stop.`;
    } catch (e) { $('roundNote').textContent = 'Round route not generated yet: run  python Backend/tools/build_round.py'; }
    hideOverlay();
  } catch (e) { fail(e); }
  window.AEGIS = { S, viewer, plan, get tour() { return tour; }, get wall() { return wall; }, get live() { return live; },
    get validator() { return validator; },
    async captureFrame(cameraId, snapshot, options = {}) {
      if (!wall || !live) throw new Error('building scene is not ready for capture');
      const camera = S.cams.find((item) => item.id === cameraId);
      if (!camera) throw new Error(`unknown reviewed camera: ${cameraId}`);
      await live.loadReplayFrame(snapshot);
      const width = Number(options.width) || 960, height = Number(options.height) || 540;
      const viewpoint = cameraFromRecord(camera, width, height);
      const output = await captureSceneFrame(viewer, viewpoint, options);
      const truth = options.include_truth === false ? null : frameTruth(viewer.scene, viewpoint, [...live.people.values()], width, height,
        [viewer.markers, viewer.routeMesh, viewer.roomGroup, viewer.camGroup, live.densityGroup]);
      return { ...output, run_id: snapshot.run_id, camera_id: cameraId, t: snapshot.t,
        visible_person_ids: truth ? truth.filter((person) => person.visible).map((person) => person.person_id) : null, truth };
    } };
}
boot();
