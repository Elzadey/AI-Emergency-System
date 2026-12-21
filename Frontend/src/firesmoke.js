// Renders FDS smoke + flame from hazard_frames.json inside the existing three.js scene.
// Scene axes: AEGIS (x, y, z) -> three (x, z, -y).   Replay speed: 1 s simulation = 1 s real.
import * as THREE from 'three';
import { parseHazard, collectPuffs, footprint, blockedCells } from './firelogic.js';

const VERT = `attribute vec3 iPos; attribute vec4 iCol; attribute float iSize; varying vec4 vCol; varying vec2 vUv;
void main(){ vCol=iCol; vUv=uv; vec4 mv=modelViewMatrix*vec4(iPos,1.0); mv.xy+=position.xy*iSize; gl_Position=projectionMatrix*mv; }`;
const FRAG = `varying vec4 vCol; varying vec2 vUv;
void main(){ float d=length(vUv-0.5)*2.0; float a=vCol.a*smoothstep(1.0,0.0,d); if(a<0.004) discard; gl_FragColor=vec4(vCol.rgb,a); }`;
const MAXP = 9000;

class Layer {
  constructor(scene, additive, order) {
    const base = new THREE.PlaneGeometry(1, 1), g = new THREE.InstancedBufferGeometry();
    g.index = base.index; g.setAttribute('position', base.attributes.position); g.setAttribute('uv', base.attributes.uv);
    this.pos = new THREE.InstancedBufferAttribute(new Float32Array(MAXP * 3), 3).setUsage(THREE.DynamicDrawUsage);
    this.col = new THREE.InstancedBufferAttribute(new Float32Array(MAXP * 4), 4).setUsage(THREE.DynamicDrawUsage);
    this.size = new THREE.InstancedBufferAttribute(new Float32Array(MAXP), 1).setUsage(THREE.DynamicDrawUsage);
    g.setAttribute('iPos', this.pos); g.setAttribute('iCol', this.col); g.setAttribute('iSize', this.size);
    const m = new THREE.ShaderMaterial({ vertexShader: VERT, fragmentShader: FRAG, transparent: true, depthWrite: false, depthTest: true, blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending });
    this.mesh = new THREE.Mesh(g, m); this.mesh.frustumCulled = false; this.mesh.renderOrder = order; this.mesh.userData.noPick = true; this.geom = g;
    this.mesh.raycast = () => {}; scene.add(this.mesh);
  }
  fill(flat, n) {   // flat: x,y,z(AEGIS),r,g,b,a,size
    const p = this.pos.array, c = this.col.array, s = this.size.array;
    for (let i = 0; i < n; i++) {
      const o = i * 8; p[i * 3] = flat[o]; p[i * 3 + 1] = flat[o + 2]; p[i * 3 + 2] = -flat[o + 1];
      c[i * 4] = flat[o + 3]; c[i * 4 + 1] = flat[o + 4]; c[i * 4 + 2] = flat[o + 5]; c[i * 4 + 3] = flat[o + 6]; s[i] = flat[o + 7];
    }
    this.geom.instanceCount = n; this.pos.needsUpdate = this.col.needsUpdate = this.size.needsUpdate = true;
  }
  dispose(scene) { scene.remove(this.mesh); this.geom.dispose(); this.mesh.material.dispose(); }
}

export class FireSmoke {
  constructor(scene, onChange) {
    this.scene = scene; this.onChange = onChange; this.H = null; this.playing = false; this.t = 0;
    this.out = { smoke: new Float32Array(MAXP * 8), flame: new Float32Array(MAXP * 8) };
    this.smoke = new Layer(scene, false, 5); this.flame = new Layer(scene, true, 6);
  }
  async load(room = null) {
    const r = await fetch(room ? `/api/fire/all?room=${encodeURIComponent(room)}` : '/api/fire/all');
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `No FDS results found (${r.status})`);
    this.H = parseHazard(await r.json()); return this.H.meta;
  }
  get duration() { return this.H ? this.H.times[this.H.nF - 1] : 0; }
  play() { this.t0 = performance.now(); this.playing = true; clearInterval(this.timer); this.timer = setInterval(() => this.tick(), 66); this.tick(); }
  tick() {
    if (!this.H) return;
    this.t = Math.min(this.duration, (performance.now() - this.t0) / 1000);
    const { ns, nf } = collectPuffs(this.H, this.t, this.out, this.t);
    this.ns = ns; this.nf = nf; this.smoke.fill(this.out.smoke, ns); this.flame.fill(this.out.flame, nf);
    this.onChange?.(this.t);
  }
  getPuffs() { return { smoke: this.out.smoke, ns: this.ns || 0, flame: this.out.flame, nf: this.nf || 0 }; }
  footprint() { return this.H ? footprint(this.H, this.t) : null; }
  blocked() { return this.H ? blockedCells(this.H, this.t) : []; }
  stop() { clearInterval(this.timer); this.playing = false; this.ns = this.nf = 0; this.smoke.fill(this.out.smoke, 0); this.flame.fill(this.out.flame, 0); this.onChange?.(null); }
}
