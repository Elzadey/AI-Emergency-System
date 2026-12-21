import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

// Landscaping: trees and shrubs are scattered on the model's own lawn slabs (IFC names containing "مساحات خضراء"),
// away from walls, with a minimum spacing, so the outside looks like a normal planted site.  Deterministic (seeded).
const GREEN = /مساحات خضراء/;
const mulberry = (a) => () => { a |= 0; a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };

function paint(geo, hex) {
  const c = new THREE.Color(hex), n = geo.attributes.position.count, a = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) { a[i * 3] = c.r; a[i * 3 + 1] = c.g; a[i * 3 + 2] = c.b; }
  geo.setAttribute('color', new THREE.BufferAttribute(a, 3)); return geo;
}
const part = (g, hex, x = 0, y = 0, z = 0, sx = 1, sy = 1, sz = 1) => { g = g.toNonIndexed(); g.scale(sx, sy, sz); g.translate(x, y, z); return paint(g, hex); };
const keepPos = (g) => { for (const k of Object.keys(g.attributes)) if (k !== 'position' && k !== 'normal' && k !== 'color') g.deleteAttribute(k); return g; };

function treeShapes() {
  const trunk = (h, r) => part(new THREE.CylinderGeometry(r * 0.7, r, h, 6), 0x7a5a3a, 0, h / 2, 0);
  const round = mergeGeometries([trunk(2.2, 0.16), part(new THREE.IcosahedronGeometry(1.7, 1), 0x5f9a4a, 0, 3.4, 0, 1, 0.85, 1), part(new THREE.IcosahedronGeometry(1.2, 1), 0x72ad58, 0.7, 4.2, 0.3)].map(keepPos));
  const cone = mergeGeometries([trunk(1.4, 0.14), part(new THREE.ConeGeometry(1.5, 3.2, 7), 0x3f7f4a, 0, 3.0, 0), part(new THREE.ConeGeometry(1.1, 2.4, 7), 0x4c8f55, 0, 4.4, 0)].map(keepPos));
  const palm = mergeGeometries([trunk(4.6, 0.17), ...[0, 1, 2, 3, 4, 5].map((i) => { const g = new THREE.ConeGeometry(0.28, 2.6, 4); g.rotateZ(Math.PI / 2.6); g.translate(1.1, 0, 0); g.rotateY((i * Math.PI) / 3); g.translate(0, 4.7, 0); return paint(g.toNonIndexed(), 0x5c9c45); })].map(keepPos));
  const shrub = mergeGeometries([part(new THREE.IcosahedronGeometry(0.75, 1), 0x6fa653, 0, 0.5, 0, 1, 0.7, 1), part(new THREE.IcosahedronGeometry(0.5, 1), 0x82b862, 0.5, 0.35, 0.2)].map(keepPos));
  return { round, cone, palm, shrub };
}

export function buildVegetation(viewer, { treeEvery = 85, shrubEvery = 30, maxTrees = 520, maxShrubs = 900, seed = 11 } = {}) {
  const rnd = mulberry(seed), tmp = new THREE.Vector3(), a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3(), n = new THREE.Vector3();
  // keep-out zones: bounding boxes of walls/columns/furniture (+ margin) in a coarse hash grid
  const CELL = 6, keep = new Map(), key = (i, j) => `${i},${j}`;
  for (const m of viewer.solidMeshes) {
    const bx = m.userData.box, mg = 2.2;
    for (let i = Math.floor((bx.min.x - mg) / CELL); i <= Math.floor((bx.max.x + mg) / CELL); i++)
      for (let j = Math.floor((bx.min.z - mg) / CELL); j <= Math.floor((bx.max.z + mg) / CELL); j++) { const k = key(i, j); if (!keep.has(k)) keep.set(k, []); keep.get(k).push([bx.min.x - mg, bx.min.z - mg, bx.max.x + mg, bx.max.z + mg, bx.min.y, bx.max.y]); }
  }
  const blocked = (x, y, z) => (keep.get(key(Math.floor(x / CELL), Math.floor(z / CELL))) || []).some((q) => x > q[0] && x < q[2] && z > q[1] && z < q[3] && q[4] < y + 2.5 && q[5] > y + 0.3);

  const lawns = [...viewer.meshById.values()].filter((m) => !m.userData.furn && viewer.meta.get(m.name)?.ifc_type === 'IfcSlab' && GREEN.test(viewer.meta.get(m.name)?.name || ''));
  const tris = []; let total = 0;
  for (const m of lawns) {
    const g = m.geometry, pos = g.attributes.position, idx = g.index;
    const cnt = idx ? idx.count / 3 : pos.count / 3;
    for (let t = 0; t < cnt; t++) {
      const i0 = idx ? idx.getX(t * 3) : t * 3, i1 = idx ? idx.getX(t * 3 + 1) : t * 3 + 1, i2 = idx ? idx.getX(t * 3 + 2) : t * 3 + 2;
      a.fromBufferAttribute(pos, i0).applyMatrix4(m.matrixWorld); b.fromBufferAttribute(pos, i1).applyMatrix4(m.matrixWorld); c.fromBufferAttribute(pos, i2).applyMatrix4(m.matrixWorld);
      n.crossVectors(tmp.subVectors(b, a), new THREE.Vector3().subVectors(c, a)); const area = n.length() / 2; if (area < 0.5 || n.y / (n.length() || 1) < 0.7) continue;
      tris.push([a.clone(), b.clone(), c.clone(), area]); total += area;
    }
  }
  const sample = (every, min, cap, exclude) => {
    const out = [], hash = new Map(), h = (x, z) => `${Math.floor(x / min)},${Math.floor(z / min)}`;
    const want = Math.min(cap, Math.floor(total / every)); let tries = 0;
    const cum = []; let acc = 0; for (const t of tris) { acc += t[3]; cum.push(acc); }
    while (out.length < want && tries < want * 25 && tris.length) {
      tries++; const r = rnd() * acc; let lo = 0, hi = cum.length - 1; while (lo < hi) { const mid = (lo + hi) >> 1; if (cum[mid] < r) lo = mid + 1; else hi = mid; }
      const [p, q, s] = tris[lo]; let u = rnd(), v = rnd(); if (u + v > 1) { u = 1 - u; v = 1 - v; }
      const x = p.x + (q.x - p.x) * u + (s.x - p.x) * v, y = p.y + (q.y - p.y) * u + (s.y - p.y) * v, z = p.z + (q.z - p.z) * u + (s.z - p.z) * v;
      if (blocked(x, y, z)) continue;
      const gi = Math.floor(x / min), gj = Math.floor(z / min); let ok = true;
      for (let i = gi - 1; i <= gi + 1 && ok; i++) for (let j = gj - 1; j <= gj + 1 && ok; j++) for (const o of hash.get(`${i},${j}`) || []) if (Math.hypot(o[0] - x, o[1] - z) < min) { ok = false; break; }
      if (exclude && exclude(x, z)) continue; if (!ok) continue;
      const k = h(x, z); if (!hash.has(k)) hash.set(k, []); hash.get(k).push([x, z]); out.push([x, y, z]);
    }
    return out;
  };
  const trees = sample(treeEvery, 6.5, maxTrees), shrubs = sample(shrubEvery, 2.6, maxShrubs, (x, z) => trees.some((t) => Math.hypot(t[0] - x, t[2] - z) < 2.2));

  const shapes = treeShapes(), group = new THREE.Group(), mat = new THREE.MeshLambertMaterial({ vertexColors: true });
  const kinds = { round: [], cone: [], palm: [] }; for (const t of trees) { const r = rnd(); kinds[r < 0.5 ? 'round' : r < 0.75 ? 'cone' : 'palm'].push(t); }
  const dummy = new THREE.Object3D();
  const inst = (geo, pts, s0, s1, shadow = true, rad = 1.8) => {
    if (!pts.length) return; const im = new THREE.InstancedMesh(geo, mat, pts.length);
    pts.forEach((p, i) => { dummy.position.set(p[0], p[1], p[2]); dummy.rotation.set(0, rnd() * 6.283, 0); const s = s0 + rnd() * (s1 - s0); dummy.scale.set(s, s * (0.9 + rnd() * 0.3), s); dummy.updateMatrix(); im.setMatrixAt(i, dummy.matrix); });
    im.castShadow = shadow; im.receiveShadow = false; im.frustumCulled = false; im.userData.noPick = true; group.add(im);
    im.userData.base = im.instanceMatrix.array.slice(); im.userData.pts = pts; im.userData.rad = rad;
  };
  inst(shapes.round, kinds.round, 0.9, 1.5, true, 2.0); inst(shapes.cone, kinds.cone, 0.85, 1.35, true, 1.6); inst(shapes.palm, kinds.palm, 0.9, 1.3, true, 1.5); inst(shapes.shrub, shrubs, 0.8, 1.5, false, 0.9);
  // clearPath(polylines | null, radius): hide every tree / shrub whose canopy comes within `radius` m of the given walking lines
  // (plan coords [x, y]); null puts them all back.  Used by the automatic round so the camera never walks through a tree.
  const clearPath = (lines, radius = 1.7) => {
    const hash = new Map(), K = 4, put = (x, z) => { const k = `${Math.floor(x / K)},${Math.floor(z / K)}`; if (!hash.has(k)) hash.set(k, []); hash.get(k).push([x, z]); };
    for (const line of lines || []) for (let i = 0; i < line.length - 1; i++) {
      const [ax, ay] = line[i], [bx, by] = line[i + 1], n = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay) / 0.8));
      for (let t = 0; t <= n; t++) put(ax + (bx - ax) * t / n, -(ay + (by - ay) * t / n));
    }
    for (const im of group.children) {
      if (!im.userData.base) continue;
      const arr = im.instanceMatrix.array; arr.set(im.userData.base);
      if (lines) im.userData.pts.forEach((p, idx) => {
        const R = radius + im.userData.rad, gi = Math.floor(p[0] / K), gj = Math.floor(p[2] / K), reach = Math.ceil(R / K);
        for (let i = gi - reach; i <= gi + reach; i++) for (let j = gj - reach; j <= gj + reach; j++)
          for (const q of hash.get(`${i},${j}`) || []) if (Math.hypot(q[0] - p[0], q[1] - p[2]) < R) { arr.fill(0, idx * 16, idx * 16 + 16); arr[idx * 16 + 15] = 1; return; }
      });
      im.instanceMatrix.needsUpdate = true;
    }
    viewer.dirty = true;
  };
  group.userData = { trees: trees.length, shrubs: shrubs.length, lawn_m2: Math.round(total), clearPath };
  viewer.scene.add(group); viewer.dirty = true;
  return group;
}
