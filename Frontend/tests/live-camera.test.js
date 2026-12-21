import test from 'node:test';
import assert from 'node:assert/strict';
import { frameDeltaSeconds, liveVisibleInView } from '../src/livesim.js';
import { shouldDrawCameraWall } from '../src/cameras.js';

test('live people stay enabled in the simulation and CCTV views only while running', () => {
  assert.equal(liveVisibleInView('sim', true), true);
  assert.equal(liveVisibleInView('cams', true), true);
  assert.equal(liveVisibleInView('3d', true), false);
  assert.equal(liveVisibleInView('cams', false), false);
});

test('camera wall redraws dynamic content but keeps static feeds dirty-driven', () => {
  assert.equal(shouldDrawCameraWall(true, false), true);
  assert.equal(shouldDrawCameraWall(false, true), true);
  assert.equal(shouldDrawCameraWall(false, false), false);
});

test('animation delta follows elapsed wall time with a bounded catch-up step', () => {
  assert.equal(frameDeltaSeconds(1250, 1200), 0.05);
  assert.equal(frameDeltaSeconds(1300, 1200), 0.1);
  assert.equal(frameDeltaSeconds(1190, 1200), 0);
});
