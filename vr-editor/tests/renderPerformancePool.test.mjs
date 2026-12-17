import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {
  sharedUnitBox,
  sharedUnitCylinder10,
  sharedUnitCylinder16,
  sharedUnitRoundedBox,
  sharedStrikePlateGeometry,
  sharedUnitQuad,
  getPooledMaterial,
  getCachedDetailMaps,
  isSharedGeometry,
  isSharedMaterial,
  isSharedTexture,
  safeDisposeObjectTree,
  freezeStaticMesh,
  HoverRaycastThrottle,
  fastShellFingerprint,
  applyMicroDetailShadowPolicy,
  recommendedAnisotropy,
  RenderPerfTelemetry,
  poolStatistics,
} from "../src/renderPerformancePool.ts";
import { illustrativeTimberFrame } from "../src/buildScene.ts";
import { nominalWallConnections } from "../src/constructionFrameVisual.ts";
import { openingAccessoryVisual } from "../src/openingAccessoryVisual.ts";

test("P01 & P02: Shared unit geometries and pooled materials reuse identical GPU objects across walls and openings", () => {
  const before = poolStatistics().totalHits;
  assert.strictEqual(sharedUnitBox(), sharedUnitBox());
  assert.strictEqual(sharedUnitCylinder10(), sharedUnitCylinder10());
  assert.strictEqual(sharedUnitCylinder16(), sharedUnitCylinder16());
  assert.strictEqual(sharedUnitRoundedBox(), sharedUnitRoundedBox());
  assert.strictEqual(sharedStrikePlateGeometry(), sharedStrikePlateGeometry());
  assert.strictEqual(sharedUnitQuad(), sharedUnitQuad());
  assert.equal(isSharedGeometry(sharedUnitBox()), true);

  const m1 = getPooledMaterial("perf-test-key", () => new THREE.MeshStandardMaterial({ color: 0x334455 }));
  const m2 = getPooledMaterial("perf-test-key", () => new THREE.MeshStandardMaterial({ color: 0x999999 }));
  assert.strictEqual(m1, m2);
  assert.equal(isSharedMaterial(m1), true);
  assert.ok(poolStatistics().totalHits > before);
});

test("P03: safeDisposeObjectTree disposes unique meshes while strictly protecting shared geometry and material pools", () => {
  const group = new THREE.Group();
  let uniqueGeoDisposed = false;
  let uniqueMatDisposed = false;
  let sharedGeoDisposed = false;
  let sharedMatDisposed = false;

  const uniqueGeo = new THREE.BoxGeometry(0.5, 0.5, 0.5);
  const origUniqueGeoDispose = uniqueGeo.dispose.bind(uniqueGeo);
  uniqueGeo.dispose = () => { uniqueGeoDisposed = true; origUniqueGeoDispose(); };

  const uniqueMat = new THREE.MeshStandardMaterial({ color: 0x112233 });
  const origUniqueMatDispose = uniqueMat.dispose.bind(uniqueMat);
  uniqueMat.dispose = () => { uniqueMatDisposed = true; origUniqueMatDispose(); };

  const sharedGeo = sharedUnitBox();
  const origSharedGeoDispose = sharedGeo.dispose.bind(sharedGeo);
  sharedGeo.dispose = () => { sharedGeoDisposed = true; };

  const sharedMat = getPooledMaterial("safe-dispose-guard-mat", () => new THREE.MeshStandardMaterial({ color: 0x556677 }));
  const origSharedMatDispose = sharedMat.dispose.bind(sharedMat);
  sharedMat.dispose = () => { sharedMatDisposed = true; };

  group.add(new THREE.Mesh(uniqueGeo, uniqueMat));
  group.add(new THREE.Mesh(sharedGeo, sharedMat));

  try {
    safeDisposeObjectTree(group);
    assert.equal(uniqueGeoDisposed, true);
    assert.equal(uniqueMatDisposed, true);
    assert.equal(sharedGeoDisposed, false);
    assert.equal(sharedMatDisposed, false);
  } finally {
    sharedGeo.dispose = origSharedGeoDispose;
    sharedMat.dispose = origSharedMatDispose;
  }
});

test("P04: getCachedDetailMaps returns cached shared DataTextures with zero duplicate allocations", () => {
  const a = getCachedDetailMaps("stone", 128);
  const b = getCachedDetailMaps("stone", 128);
  assert.strictEqual(a, b);
  assert.strictEqual(a.normalMap, b.normalMap);
  assert.equal(isSharedTexture(a.normalMap), true);
  assert.equal(isSharedTexture(a.roughnessMap), true);
});

test("P06 & P13: Static instanced framing, bracing, and opening accessories are matrix-frozen and frustum-culled", () => {
  const wall = {
    proposalId: "w-static", scopeKey: "s", levelId: "ground",
    start: [0, 0], end: [6, 0], heightM: 2.7,
    assembly: { profile: "external-timber", thicknessMm: 140, exteriorSide: "left" },
    openings: [{ openingId: "d1", openingKind: "door", offsetM: 2, widthM: 0.92, heightM: 2.1, sillHeightM: 0 }],
  };
  const frame = illustrativeTimberFrame(wall);
  for (const child of frame.children) {
    assert.equal(child.matrixAutoUpdate, false);
    assert.equal(child.frustumCulled, true);
    assert.ok(child.boundingSphere !== null);
  }
  const conn = nominalWallConnections(wall);
  for (const child of conn.children) {
    assert.equal(child.matrixAutoUpdate, false);
    assert.equal(child.frustumCulled, true);
  }
  const acc = openingAccessoryVisual(wall, wall.openings[0]);
  assert.ok(acc.length > 0);
  for (const m of acc) assert.equal(m.matrixAutoUpdate, false);

  const standalone = freezeStaticMesh(new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1)));
  assert.equal(standalone.matrixAutoUpdate, false);
});

test("P08, P09, P10, P11, P15: Hover throttle, anisotropy cap, fast shell fingerprint, micro shadow policy & telemetry", () => {
  // P08
  const throttle = new HoverRaycastThrottle();
  assert.equal(throttle.shouldProbe(100, false, false), true);
  assert.equal(throttle.shouldProbe(110, false, false), false); // < 33ms desktop hover
  assert.equal(throttle.shouldProbe(110, false, true), true);   // active drag always runs
  assert.equal(throttle.shouldProbe(140, false, false), true);  // >= 33ms allowed

  // P09
  assert.equal(recommendedAnisotropy(16, false, true), 1);
  assert.equal(recommendedAnisotropy(16, true, false), 4);
  assert.equal(recommendedAnisotropy(16, false, false), 8);

  // P10
  const shell = {
    levelId: "ground", roofKind: "gable", heightM: 2.7, floorM2: 120, slabM3: 12,
    surfaces: [{ kind: "floor", vertices: [[0, 0, 0], [10, 0, 0], [10, 0, 12]] }],
  };
  const fp1 = fastShellFingerprint(shell, { pitchDeg: 22 }, [], [], [], "ground", "N2");
  const fp2 = fastShellFingerprint(shell, { pitchDeg: 22 }, [], [], [], "ground", "N2");
  const fp3 = fastShellFingerprint(shell, { pitchDeg: 25 }, [], [], [], "ground", "N2");
  const fp4 = fastShellFingerprint(shell, { pitchDeg: 22 }, [], [], [], "ground", "C2");
  assert.equal(fp1, fp2);
  assert.notEqual(fp1, fp3);
  assert.notEqual(fp1, fp4);

  // P11
  const g = new THREE.Group();
  const micro = new THREE.Mesh(new THREE.BoxGeometry(0.01, 0.01, 0.01));
  micro.castShadow = true;
  micro.userData.microDetailWidthM = 0.01;
  const macro = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1));
  macro.castShadow = true;
  g.add(micro, macro);
  const changed = applyMicroDetailShadowPolicy(g);
  assert.equal(changed, 1);
  assert.equal(micro.castShadow, false);
  assert.equal(macro.castShadow, true);

  // P15
  const telemetry = new RenderPerfTelemetry();
  assert.equal(telemetry.recordFrame(100, 4.2, { render: { calls: 42, triangles: 12500 }, memory: { geometries: 30, textures: 12 } }), null);
  const snap = telemetry.recordFrame(650, 5.8, { render: { calls: 42, triangles: 12500 }, memory: { geometries: 30, textures: 12 } });
  assert.ok(snap !== null);
  assert.equal(snap.drawCalls, 42);
  assert.equal(snap.triangles, 12500);
  assert.ok(snap.fps > 0 && snap.frameMs > 0);
});
