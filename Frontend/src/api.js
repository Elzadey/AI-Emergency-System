async function j(url) {
  let r; try { r = await fetch(url); } catch (e) { throw new Error(`Cannot reach the AEGIS backend (${url}). Is it running on port 8000?`); }
  if (!r.ok) { let d = ''; try { d = (await r.json()).detail; } catch {} throw new Error(`${url} → ${r.status} ${d || ''}`); }
  return r.json();
}
async function post(url, body) {
  let r; try { r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}) }); }
  catch (e) { throw new Error(`Cannot reach the AEGIS backend (${url}). Is it running on port 8000?`); }
  if (!r.ok) { let d = ''; try { d = (await r.json()).detail; } catch {} throw new Error(`${url} → ${r.status} ${d || ''}`); }
  return r.json();
}
export const api = {
  building: () => j('/api/building'), elements: () => j('/api/elements'), rooms: () => j('/api/rooms'),
  navigation: () => j('/api/navigation'), furniture: () => j('/api/furniture'), plan: (f) => j(`/api/plans/${f}`), round: () => j('/api/round'), cctv: () => j('/api/cctv'), cameras: () => j('/api/cameras'), colors: () => j('/api/colors'), modelUrl: '/api/model.glb',
  fdsRoom: (id) => j(`/api/fds/room/${encodeURIComponent(id)}`), fdsRun: (body) => post('/api/fds/run', body),
  fdsStatus: (id) => j(`/api/fds/run/${encodeURIComponent(id)}`), fdsStop: (id) => post(`/api/fds/run/${encodeURIComponent(id)}/stop`),
  fdsSmokeview: (id) => post(`/api/fds/run/${encodeURIComponent(id)}/smokeview`),
};
