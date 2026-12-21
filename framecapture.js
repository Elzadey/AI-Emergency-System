import * as THREE from 'three';

const LIGHTING = {
  day: { hemi: 1.4, sun: 2.3, fill: 0.25, exposure: 0.92, sky: 0xe4edf7, ground: 0xb0a58e },
  artificial: { hemi: 0.72, sun: 0.08, fill: 0.12, exposure: 0.9, sky: 0xffe6bd, ground: 0x493a29 },
  dark: { hemi: 0.13, sun: 0.04, fill: 0.02, exposure: 0.76, sky: 0x64728a, ground: 0x171a22 },
};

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

export function frameTruth(scene, camera, people, width, height, ignoreRoots = []) {
  scene.updateMatrixWorld(true); camera.updateMatrixWorld(true);
  const ignored = (object) => ignoreRoots.some((root) => root && (root === object || root.getObjectById(object.id)));
  const occluders = [];
  const active = (object) => { for (let p = object; p; p = p.parent) if (!p.visible) return false; return true; };
  scene.traverse((object) => { if (object.isMesh && !ignored(object) && active(object) && object.material && !object.material.transparent) occluders.push(object); });
  const raycaster = new THREE.Raycaster(), origin = camera.getWorldPosition(new THREE.Vector3());
  const rows = [];
  for (const person of people) {
    const fig = person.fig;
    if (!fig?.visible || !person.ready) continue;
    fig.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(fig);
    if (box.isEmpty()) continue;
    const corners = [];
    for (const x of [box.min.x, box.max.x]) for (const y of [box.min.y, box.max.y]) for (const z of [box.min.z, box.max.z]) {
      const p = new THREE.Vector3(x, y, z).applyMatrix4(camera.matrixWorldInverse).applyMatrix4(camera.projectionMatrix);
      if (p.z >= -1 && p.z <= 1) corners.push(p);
    }
    if (!corners.length) continue;
    const x0 = Math.max(0, Math.min(...corners.map((p) => (p.x + 1) * width / 2)));
    const x1 = Math.min(width, Math.max(...corners.map((p) => (p.x + 1) * width / 2)));
    const y0 = Math.max(0, Math.min(...corners.map((p) => (1 - p.y) * height / 2)));
    const y1 = Math.min(height, Math.max(...corners.map((p) => (1 - p.y) * height / 2)));
    if (x1 - x0 < 1 || y1 - y0 < 1) continue;

    const cx = (box.min.x + box.max.x) / 2, cz = (box.min.z + box.max.z) / 2;
    const h = box.max.y - box.min.y;
    const samples = [
      new THREE.Vector3(cx, box.min.y + h * 0.30, cz),
      new THREE.Vector3(cx, box.min.y + h * 0.52, cz),
      new THREE.Vector3(cx, box.min.y + h * 0.76, cz),
      new THREE.Vector3(box.min.x + (box.max.x - box.min.x) * 0.25, box.min.y + h * 0.52, cz),
      new THREE.Vector3(box.min.x + (box.max.x - box.min.x) * 0.75, box.min.y + h * 0.52, cz),
    ];
    const ownMeshes = new Set(); fig.traverse((o) => { if (o.isMesh) ownMeshes.add(o); });
    let visibleRays = 0;
    for (const sample of samples) {
      const direction = sample.clone().sub(origin), distance = direction.length();
      if (distance <= 0) continue;
      raycaster.set(origin, direction.normalize()); raycaster.near = 0.02; raycaster.far = distance + 0.02;
      const hit = raycaster.intersectObjects(occluders, false)[0];
      if (hit && ownMeshes.has(hit.object)) visibleRays++;
    }
    const center = new THREE.Vector3(cx, box.min.y + h * 0.5, cz);
    rows.push({
      person_id: person.personId || `sim:${person.runId}:${person.idx}`,
      bbox: [Math.round(x0), Math.round(y0), Math.round(x1), Math.round(y1)],
      activity: person.activity || null, distance_m: Number(origin.distanceTo(center).toFixed(3)),
      occlusion_ratio: Number((1 - visibleRays / samples.length).toFixed(3)), visible: visibleRays > 0,
    });
  }
  return rows;
}

export async function captureSceneFrame(viewer, camera, options = {}) {
  const width = Number(options.width) || 960, height = Number(options.height) || 540;
  const quality = Math.max(0.1, Math.min(1, Number(options.quality) || 0.86));
  const look = options.look === 'cctv';
  const lighting = LIGHTING[options.lighting] ? options.lighting : 'day';
  const renderer = viewer.renderer, target = new THREE.WebGLRenderTarget(width, height, {
    format: THREE.RGBAFormat, type: THREE.UnsignedByteType, depthBuffer: true, stencilBuffer: false,
  });
  target.texture.colorSpace = THREE.SRGBColorSpace;
  const previous = {
    target: renderer.getRenderTarget(), viewport: renderer.getViewport(new THREE.Vector4()),
    scissor: renderer.getScissor(new THREE.Vector4()), scissorTest: renderer.getScissorTest(),
    hemi: viewer.hemi.intensity, sun: viewer.sun?.intensity, fill: viewer.fillLight?.intensity,
    exposure: renderer.toneMappingExposure, sky: viewer.hemi.color.clone(), ground: viewer.hemi.groundColor.clone(),
  };
  const hidden = [viewer.markers, viewer.routeMesh, viewer.roomGroup, viewer.camGroup].filter(Boolean).map((o) => [o, o.visible]);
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
    const context = canvas.getContext('2d', { willReadFrequently: look });
    context.putImageData(new ImageData(flipped, width, height), 0, 0);
    if (look) { const image = context.getImageData(0, 0, width, height); applyCctvLook(image, width, height); context.putImageData(image, 0, 0); }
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
