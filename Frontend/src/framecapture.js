import * as THREE from 'three';

const LIGHTING = {
  day: { hemi: 1.4, sun: 2.3, fill: 0.25, exposure: 0.92, sky: 0xe4edf7, ground: 0xb0a58e },
  artificial: { hemi: 0.72, sun: 0.08, fill: 0.12, exposure: 0.9, sky: 0xffe6bd, ground: 0x493a29 },
  dark: { hemi: 0.13, sun: 0.04, fill: 0.02, exposure: 0.76, sky: 0x64728a, ground: 0x171a22 },
  night: { hemi: 0.42, sun: 0.02, fill: 0.18, exposure: 1.5, sky: 0x7c8490, ground: 0x45474a },
};
export const VISIBLE_RATIO_THRESHOLD = 0.18;
export const MIN_PROJECTED_HEIGHT_PX_960x540 = 24;

export function passesVisiblePersonThreshold(visibleRatio, projectedHeightPx, captureHeight = 540) {
  return Number(visibleRatio) >= VISIBLE_RATIO_THRESHOLD &&
    Number(projectedHeightPx) >= MIN_PROJECTED_HEIGHT_PX_960x540 * Number(captureHeight) / 540;
}

export function aimCamera(camera, record) {
  const [px, py, pz] = record.pos, [tx, ty, tz] = record.target;
  camera.position.set(px, pz, -py);
  const dx = tx - px, dz = -(ty - py), dy = tz - pz;
  camera.rotation.order = 'YXZ';
  camera.rotation.set(Math.atan2(dy, Math.hypot(dx, dz)), Math.atan2(-dx, -dz), 0, 'YXZ');
  camera.fov = Number(record.fov) || 70; camera.near = 0.1; camera.far = 90;
  camera.updateProjectionMatrix(); camera.updateMatrixWorld(true);
  return camera;
}

export function cameraFromRecord(record, width, height) {
  const camera = new THREE.PerspectiveCamera(Number(record.fov) || 70, width / height, 0.1, 90);
  return aimCamera(camera, record);
}

function projectedBox(box, camera, width, height) {
  const corners = [];
  for (const x of [box.min.x, box.max.x]) for (const y of [box.min.y, box.max.y]) for (const z of [box.min.z, box.max.z]) {
    const p = new THREE.Vector3(x, y, z).applyMatrix4(camera.matrixWorldInverse).applyMatrix4(camera.projectionMatrix);
    if (p.z >= -1 && p.z <= 1) corners.push(p);
  }
  if (!corners.length) return { bbox: [0, 0, 0, 0], area: 1, height: 0 };
  const x0 = Math.max(0, Math.min(width, Math.min(...corners.map((p) => (p.x + 1) * width / 2))));
  const x1 = Math.max(0, Math.min(width, Math.max(...corners.map((p) => (p.x + 1) * width / 2))));
  const y0 = Math.max(0, Math.min(height, Math.min(...corners.map((p) => (1 - p.y) * height / 2))));
  const y1 = Math.max(0, Math.min(height, Math.max(...corners.map((p) => (1 - p.y) * height / 2))));
  return { bbox: [Math.floor(x0), Math.floor(y0), Math.ceil(x1), Math.ceil(y1)],
    area: Math.max(1, (x1 - x0) * (y1 - y0)), height: Math.max(0, y1 - y0) };
}

function canvasBlob(canvas, quality) {
  return new Promise((resolve, reject) => canvas.toBlob((blob) => blob ? resolve(blob) : reject(new Error('JPEG encoding failed')), 'image/jpeg', quality));
}

async function blobBase64(blob) {
  const url = await new Promise((resolve, reject) => {
    const reader = new FileReader(); reader.onload = () => resolve(reader.result); reader.onerror = reject; reader.readAsDataURL(blob);
  });
  return String(url).slice(String(url).indexOf(',') + 1);
}

function applyCctvLook(data, width, height) {
  const px = data.data;
  for (let y = 0; y < height; y++) {
    const scan = y % 3 === 0 ? 0.78 : 1;
    for (let x = 0; x < width; x++) {
      const i = (y * width + x) * 4;
      const nx = (x / (width - 1)) * 2 - 1, ny = (y / (height - 1)) * 2 - 1;
      const vignette = Math.max(0.42, 1 - 0.22 * (nx * nx + ny * ny));
      const k = scan * vignette;
      px[i] *= k; px[i + 1] *= k; px[i + 2] *= k;
    }
  }
}

function applyNightIr(data) {
  const px = data.data;
  for (let i = 0; i < px.length; i += 4) {
    const luminance = 0.2126 * px[i] + 0.7152 * px[i + 1] + 0.0722 * px[i + 2];
    const noise = (((i / 4 * 1103515245 + 12345) >>> 16) & 7) - 3;
    const ir = Math.max(0, Math.min(255, Math.pow(Math.max(0, luminance) / 255, 0.72) * 248 + noise));
    px[i] = px[i + 1] = px[i + 2] = ir;
  }
}

export function frameTruth(scene, camera, people, width, height, ignoreRoots = []) {
  scene.updateMatrixWorld(true); camera.updateMatrixWorld(true);
  const ignored = (object) => ignoreRoots.some((root) => root && (root === object || root.getObjectById(object.id)));
  const frustum = new THREE.Frustum().setFromProjectionMatrix(
    new THREE.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse),
  );
  const origin = camera.getWorldPosition(new THREE.Vector3());
  const candidates = [];
  for (const person of people) {
    const fig = person.fig;
    if (!fig?.visible || !person.ready) continue;
    fig.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(fig);
    if (!box.isEmpty() && frustum.intersectsBox(box)) candidates.push({ person, fig, box });
  }
  if (!candidates.length) return [];

  // Pass 1 writes scene depth only. Pass 2 draws in-frustum people in unique
  // flat IDs against that depth buffer; no per-person ray/triangle queries.
  const personMeshSet = new Set();
  candidates.forEach(({ fig }) => fig.traverse((o) => { if (o.isMesh) personMeshSet.add(o); }));
  const meshState = [], visibilityState = [];
  scene.traverse((object) => {
    if (object.isMesh && object.material && !personMeshSet.has(object)) {
      const materials = Array.isArray(object.material) ? object.material : [object.material];
      if (materials.length) {
        meshState.push([object, object.visible, materials.map((m) => [m, m?.colorWrite, m?.depthWrite])]);
      }
    }
    if (ignored(object)) visibilityState.push([object, object.visible]);
  });
  const materialsByMesh = [];
  const renderer = scene.userData?.renderer;
  // The renderer is passed through the scene during capture (see below).
  const activeRenderer = renderer;
  const target = activeRenderer && new THREE.WebGLRenderTarget(width, height, {
    format: THREE.RGBAFormat, type: THREE.UnsignedByteType, depthBuffer: true, stencilBuffer: false,
  });
  if (!activeRenderer || !target) throw new Error('frame truth requires the active renderer');
  target.texture.colorSpace = THREE.NoColorSpace;
  const oldTarget = activeRenderer.getRenderTarget();
  const oldAutoClear = activeRenderer.autoClear;
  const oldClear = activeRenderer.getClearColor(new THREE.Color()).clone();
  const oldAlpha = activeRenderer.getClearAlpha();
  const oldViewport = activeRenderer.getViewport(new THREE.Vector4());
  const oldScissor = activeRenderer.getScissor(new THREE.Vector4());
  const oldScissorTest = activeRenderer.getScissorTest();
  const idMaterials = [];
  try {
    activeRenderer.setRenderTarget(target);
    activeRenderer.setViewport(0, 0, width, height);
    activeRenderer.setScissorTest(false);
    activeRenderer.autoClear = false;
    activeRenderer.setClearColor(0x000000, 1);
    activeRenderer.clear(true, true, true);
    for (const [mesh, wasVisible, states] of meshState) {
      if (wasVisible) mesh.visible = true;
      for (const [material] of states) if (material) {
        material.colorWrite = false;
        // Most IFC walls are styled at 95% opacity, which makes Three.js
        // disable depth writes by default. Keep those opaque-looking surfaces
        // in the ID pass depth buffer; low-opacity glass remains non-occluding.
        material.depthWrite = !(material.transparent && Number(material.opacity) < 0.9);
      }
    }
    for (const [object] of visibilityState) object.visible = false;
    for (const { fig } of candidates) fig.visible = false;
    activeRenderer.render(scene, camera);

    activeRenderer.clear(true, false, false);
    for (const [mesh, , states] of meshState) {
      mesh.visible = false;
      for (const [material, colorWrite] of states) if (material) material.colorWrite = colorWrite;
    }
    for (const [object, visible] of visibilityState) object.visible = visible;

    const byId = new Map();
    candidates.forEach(({ person, fig, box }, index) => {
      const id = index + 1, color = new THREE.Color().setRGB((id & 255) / 255, ((id >> 8) & 255) / 255, ((id >> 16) & 255) / 255);
      const replacement = new THREE.MeshBasicMaterial({ color, toneMapped: false, fog: false, side: THREE.DoubleSide,
        blending: THREE.NoBlending, depthTest: true, depthWrite: true });
      const meshes = [];
      fig.traverse((object) => {
        if (!object.isMesh) return;
        meshes.push([object, object.material]); object.material = Array.isArray(object.material)
          ? object.material.map(() => replacement) : replacement;
      });
      materialsByMesh.push(...meshes); idMaterials.push(replacement);
      byId.set(id, { person, box, count: 0, x0: width, y0: height, x1: -1, y1: -1 });
    });
    candidates.forEach(({ fig }) => { fig.visible = true; });
    activeRenderer.render(scene, camera);
    const pixels = new Uint8Array(width * height * 4);
    activeRenderer.readRenderTargetPixels(target, 0, 0, width, height, pixels);
    for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
      const at = (y * width + x) * 4;
      const id = pixels[at] | (pixels[at + 1] << 8) | (pixels[at + 2] << 16);
      const row = byId.get(id);
      if (!row) continue;
      const screenY = height - 1 - y;
      row.count++; row.x0 = Math.min(row.x0, x); row.y0 = Math.min(row.y0, screenY);
      row.x1 = Math.max(row.x1, x); row.y1 = Math.max(row.y1, screenY);
    }
    return [...byId.values()].map(({ person, box, count, x0, y0, x1, y1 }) => {
      const center = box.getCenter(new THREE.Vector3());
      const projected = projectedBox(box, camera, width, height);
      const visibleRatio = Math.max(0, Math.min(1, count / projected.area));
      const visible = passesVisiblePersonThreshold(visibleRatio, projected.height, height);
      return {
        person_id: person.personId || `sim:${person.runId}:${person.idx}`,
        bbox: visible && count ? [x0, y0, x1 + 1, y1 + 1] : [0, 0, 0, 0],
        projected_bbox: projected.bbox, in_frustum: true, visible_ratio: Number(visibleRatio.toFixed(4)),
        activity: person.activity || null, distance_m: Number(origin.distanceTo(center).toFixed(3)),
        occlusion_ratio: Number((1 - visibleRatio).toFixed(4)), visible,
      };
    });
  } finally {
    materialsByMesh.forEach(([mesh, material]) => { mesh.material = material; });
    idMaterials.forEach((material) => material.dispose());
    meshState.forEach(([mesh, visible, states]) => {
      mesh.visible = visible;
      states.forEach(([material, colorWrite, depthWrite]) => { if (material) { material.colorWrite = colorWrite; material.depthWrite = depthWrite; } });
    });
    visibilityState.forEach(([object, visible]) => { object.visible = visible; });
    candidates.forEach(({ fig }) => { fig.visible = true; });
    activeRenderer.setRenderTarget(oldTarget); activeRenderer.setViewport(oldViewport); activeRenderer.setScissor(oldScissor);
    activeRenderer.setScissorTest(oldScissorTest); activeRenderer.autoClear = oldAutoClear;
    activeRenderer.setClearColor(oldClear, oldAlpha); target.dispose();
  }
}

export async function captureSceneFrame(viewer, camera, options = {}) {
  const width = Number(options.width) || 960, height = Number(options.height) || 540;
  const quality = Math.max(0.1, Math.min(1, Number(options.quality) || 0.86));
  const look = options.look === 'cctv';
  const lighting = LIGHTING[options.lighting] ? options.lighting : 'day';
  const renderer = viewer.renderer, target = new THREE.WebGLRenderTarget(width, height, {
    format: THREE.RGBAFormat, type: THREE.UnsignedByteType, depthBuffer: true, stencilBuffer: false,
  });
  viewer.scene.userData.renderer = renderer;
  target.texture.colorSpace = THREE.SRGBColorSpace;
  const previous = {
    target: renderer.getRenderTarget(), viewport: renderer.getViewport(new THREE.Vector4()),
    scissor: renderer.getScissor(new THREE.Vector4()), scissorTest: renderer.getScissorTest(),
    hemi: viewer.hemi.intensity, sun: viewer.sun?.intensity, fill: viewer.fillLight?.intensity,
    exposure: renderer.toneMappingExposure, sky: viewer.hemi.color.clone(), ground: viewer.hemi.groundColor.clone(),
  };
  const hidden = [...[viewer.markers, viewer.routeMesh, viewer.roomGroup, viewer.camGroup],
    ...viewer.scene.children.filter((o) => o.userData?.captureIgnore)].filter(Boolean).map((o) => [o, o.visible]);
  const mode = LIGHTING[lighting], start = performance.now();
  try {
    viewer.hemi.intensity = mode.hemi;
    if (viewer.sun) viewer.sun.intensity = mode.sun;
    if (viewer.fillLight) viewer.fillLight.intensity = mode.fill;
    viewer.hemi.color.setHex(mode.sky); viewer.hemi.groundColor.setHex(mode.ground);
    renderer.toneMappingExposure = mode.exposure;
    hidden.forEach(([o]) => { o.visible = false; });
    viewer.scene.updateMatrixWorld(true); camera.updateMatrixWorld(true);
    renderer.setRenderTarget(target); renderer.setViewport(0, 0, width, height); renderer.setScissorTest(false);
    renderer.setClearColor(0x10151f, 1); renderer.clear(true, true, true); renderer.render(viewer.scene, camera);
    const rgba = new Uint8Array(width * height * 4); renderer.readRenderTargetPixels(target, 0, 0, width, height, rgba);
    const renderMs = performance.now() - start, encodeStart = performance.now();
    const flipped = new Uint8ClampedArray(rgba.length);
    const stride = width * 4;
    for (let y = 0; y < height; y++) flipped.set(rgba.subarray(y * stride, (y + 1) * stride), (height - 1 - y) * stride);
    const canvas = document.createElement('canvas'); canvas.width = width; canvas.height = height;
    const context = canvas.getContext('2d', { willReadFrequently: look || lighting === 'night' });
    context.putImageData(new ImageData(flipped, width, height), 0, 0);
    if (look) { const image = context.getImageData(0, 0, width, height); applyCctvLook(image, width, height); context.putImageData(image, 0, 0); }
    if (lighting === 'night') { const image = context.getImageData(0, 0, width, height); applyNightIr(image); context.putImageData(image, 0, 0); }
    const blob = await canvasBlob(canvas, quality);
    return { jpeg: await blobBase64(blob), render_ms: renderMs,
      encode_ms: performance.now() - encodeStart, bytes: blob.size, width, height, lighting,
      render_mode: look ? 'cctv-look' : 'clean' };
  } finally {
    renderer.setRenderTarget(previous.target); renderer.setViewport(previous.viewport); renderer.setScissor(previous.scissor);
    renderer.setScissorTest(previous.scissorTest);
    viewer.hemi.intensity = previous.hemi;
    if (viewer.sun) viewer.sun.intensity = previous.sun;
    if (viewer.fillLight) viewer.fillLight.intensity = previous.fill;
    renderer.toneMappingExposure = previous.exposure;
    viewer.hemi.color.copy(previous.sky); viewer.hemi.groundColor.copy(previous.ground);
    hidden.forEach(([o, visible]) => { o.visible = visible; });
    target.dispose(); viewer.dirty = true;
  }
}
