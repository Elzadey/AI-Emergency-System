// Pure logic (no three.js): turns FDS hazard_frames.json into smoke / flame puffs.
// Thresholds (documented, also used by the route planner):
//   smoke   : visibility < 29 m  (clear air = 30 m)
//   flame   : gas temperature > 300 C
//   BLOCKED for evacuation: visibility < 10 m  OR  temperature > 80 C  OR soot > 0.5 mg/m3 (see isBlocked)
// Provisional operational settings only; obtain approval from the building fire-safety authority.
export const THRESH = { smokeVisM: 29, flameC: 300, blockVisM: 10, blockTempC: 80, blockSootMgM3: 0.5 };

export function parseHazard(json) {
  const meta = json.meta, frames = json.frames, nx = meta.nx, ny = meta.ny, N = nx * ny, nH = meta.heights_m.length, nF = frames.length;
  const temp = new Float32Array(nF * nH * N).fill(20), soot = new Float32Array(nF * nH * N), vis = new Float32Array(nF * nH * N).fill(30);
  const times = frames.map((f) => f.t);
  frames.forEach((fr, f) => fr.h.forEach((e, h) => {
    const base = (f * nH + h) * N;
    for (const [i, v] of e.temp || []) temp[base + i] = v;
    for (const [i, v] of e.soot || []) soot[base + i] = v;
    for (const [i, v] of e.vis || []) vis[base + i] = v;
  }));
  return { meta, nx, ny, N, nH, nF, times, temp, soot, vis, x0: meta.origin[0], y0: meta.origin[1], cell: meta.cell_m, heights: meta.heights_m };
}

export function locate(H, t) {
  const last = H.nF - 1;
  if (t <= H.times[0]) return { f0: 0, f1: 0, k: 0 };
  if (t >= H.times[last]) return { f0: last, f1: last, k: 0 };
  let f = 0; while (f < last - 1 && H.times[f + 1] <= t) f++;
  return { f0: f, f1: f + 1, k: (t - H.times[f]) / (H.times[f + 1] - H.times[f]) };
}

function field(H, arr, loc, h, i) {
  const a = arr[(loc.f0 * H.nH + h) * H.N + i];
  if (!loc.k) return a;
  return a + (arr[(loc.f1 * H.nH + h) * H.N + i] - a) * loc.k;
}
export const smokeAmount = (vis) => Math.max(0, Math.min(1, (30 - vis) / 30));   // 0 clear .. 1 black

// Fills out.smoke / out.flame (flat Float32Arrays: x,y,z,r,g,b,a,size). Returns counts.
export function collectPuffs(H, t, out, flicker = 0) {
  const loc = locate(H, t); let ns = 0, nf = 0;
  const maxS = out.smoke.length / 8, maxF = out.flame.length / 8;
  for (let h = 0; h < H.nH; h++) {
    const z = H.heights[h];
    for (let i = 0; i < H.N; i++) {
      const vis = field(H, H.vis, loc, h, i), T = field(H, H.temp, loc, h, i);
      const a = smokeAmount(vis);
      const cx = H.x0 + ((i % H.nx) + 0.5) * H.cell, cy = H.y0 + (Math.floor(i / H.nx) + 0.5) * H.cell;
      if (vis < THRESH.smokeVisM && ns < maxS) {
        const o = ns++ * 8, g = 0.62 - 0.42 * a;
        out.smoke.set([cx, cy, z, g, g, g * 1.03, Math.min(0.30, a * 0.4 + 0.03), 1.1], o);
      }
      if (T > THRESH.flameC && nf < maxF) {
        const f = Math.min(1, (T - THRESH.flameC) / 500), o = nf++ * 8, j = 0.8 + 0.4 * Math.abs(Math.sin(i * 12.9898 + flicker * 7.3));
        out.flame.set([cx, cy + 0, z + 0.1 * Math.sin(flicker * 9 + i), 1, 0.30 + 0.6 * f, 0.04 + 0.45 * f, Math.min(0.85, 0.35 + 0.6 * f), (0.55 + 0.3 * f) * j], o);
      }
    }
  }
  return { ns, nf, loc };
}

// 2D footprint: strongest smoke / flame over the three heights, per cell.
export function footprint(H, t) {
  const loc = locate(H, t), cells = [];
  for (let i = 0; i < H.N; i++) {
    let a = 0, fl = 0;
    for (let h = 0; h < H.nH; h++) { a = Math.max(a, smokeAmount(field(H, H.vis, loc, h, i))); fl = Math.max(fl, field(H, H.temp, loc, h, i) > THRESH.flameC ? 1 : 0); }
    if (a > 0.03 || fl) cells.push([H.x0 + ((i % H.nx) + 0.5) * H.cell, H.y0 + (Math.floor(i / H.nx) + 0.5) * H.cell, a, fl]);
  }
  return { t, cell: H.cell, cells };
}

// Cells the route planner must avoid (at sim time t, head-height layer 1.5 m and 0.5 m).
export function blockedCells(H, t) {
  const loc = locate(H, t), out = [];
  for (let i = 0; i < H.N; i++) for (const h of [0, 1]) {
    const sootRaw = field(H, H.soot, loc, h, i), sootMgM3 = String(H.meta.units?.soot || '').includes('kg/m3') ? sootRaw * 1e6 : sootRaw;
    if (field(H, H.vis, loc, h, i) < THRESH.blockVisM || field(H, H.temp, loc, h, i) > THRESH.blockTempC || sootMgM3 > THRESH.blockSootMgM3) { out.push([H.x0 + ((i % H.nx) + 0.5) * H.cell, H.y0 + (Math.floor(i / H.nx) + 0.5) * H.cell]); break; }
  }
  return out;
}
