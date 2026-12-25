import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {
  createStaticArchitectureBatch,
  freezeStaticMatrices,
  pruneMicroShadowCasters,
} from "../src/vrRenderOptimizer.ts";

test("freezeStaticMatrices freezes static walls and preserves animated door leaves", () => {
  const root = new THREE.Group();
  const wall = new THREE.Mesh(new THREE.BoxGeometry(3, 2.5, 0.11), new THREE.MeshStandardMaterial());
  const door = new THREE.Mesh(new THREE.BoxGeometry(0.82, 2.04, 0.04), new THREE.MeshStandardMaterial());
  door.userData.localDoorMotion = true;
  root.add(wall, door);

  const count = freezeStaticMatrices([root]);
  assert.equal(count, 1);
  assert.equal(wall.matrixAutoUpdate, false);
  assert.equal(door.matrixAutoUpdate, true);
});

test("pruneMicroShadowCasters disables castShadow on sub-160mm hardware while preserving structural walls", () => {
  const root = new THREE.Group();
  const wall = new THREE.Mesh(new THREE.BoxGeometry(4, 2.5, 0.14), new THREE.MeshStandardMaterial());
  wall.castShadow = true;
  const handle = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.03, 0.05), new THREE.MeshStandardMaterial());
  handle.castShadow = true;
  handle.receiveShadow = true;
  root.add(wall, handle);

  const pruned = pruneMicroShadowCasters([root], 0.16);
  assert.equal(pruned, 1);
  assert.equal(wall.castShadow, true);
  assert.equal(handle.castShadow, false);
  assert.equal(handle.receiveShadow, true);
});

test("createStaticArchitectureBatch merges identical static wall meshes, skips selected/animated meshes, and restores on clear", () => {
  const scene = new THREE.Scene();
  const root = new THREE.Group();
  scene.add(root);

  const mats = [];
  for (let i = 0; i < 6; i++) {
    const m = new THREE.MeshStandardMaterial({ color: 0xf4f2ec, roughness: 0.85 });
    mats.push(m);
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(2, 2.5, 0.11), m);
    mesh.position.set(i * 2.2, 1.25, 0);
    mesh.userData.proposalId = `wall-${i}`;
    root.add(mesh);
  }
  const doorMat = new THREE.MeshStandardMaterial({ color: 0xf4f2ec, roughness: 0.85 });
  const door = new THREE.Mesh(new THREE.BoxGeometry(0.82, 2.04, 0.04), doorMat);
  door.userData.localDoorMotion = true;
  root.add(door);

  const batcher = createStaticArchitectureBatch(scene, 18);
  // Skip wall-0 (simulating selected wall) -> 5 walls merge into 1 batch (4 draw calls saved)
  batcher.refresh([root], ["v1"], true, new Set(["wall-0"]));
  assert.equal(batcher.batchCount(), 1);
  assert.equal(batcher.saved(), 4);
  assert.equal(mats[0].visible, true); // selected wall stays unbatched
  assert.equal(mats[1].visible, false); // batched wall hidden (still raycastable)
  assert.equal(doorMat.visible, true); // animated door stays unbatched

  // Clearing restores every original material's visibility cleanly
  batcher.clear();
  assert.equal(batcher.batchCount(), 0);
  assert.equal(mats[1].visible, true);
  batcher.dispose();
});
