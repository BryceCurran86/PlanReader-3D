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

test("createStaticArchitectureBatch preserves vertexColors color attribute so painted walls never turn black", () => {
  const scene = new THREE.Scene();
  const root = new THREE.Group();
  scene.add(root);

  for (let i = 0; i < 3; i++) {
    const geo = new THREE.BoxGeometry(2, 2.5, 0.11);
    const count = geo.getAttribute("position").count;
    const colors = new Float32Array(count * 3);
    for (let j = 0; j < count; j++) {
      colors[j * 3] = 0.95;
      colors[j * 3 + 1] = 0.93;
      colors[j * 3 + 2] = 0.88;
    }
    geo.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    const mat = new THREE.MeshStandardMaterial({ color: 0xffffff, vertexColors: true, roughness: 0.85 });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(i * 3, 1.25, 0);
    root.add(mesh);
  }

  const batcher = createStaticArchitectureBatch(scene, 18);
  batcher.refresh([root], ["vc1"], true);
  assert.equal(batcher.batchCount(), 1);
  assert.equal(batcher.saved(), 2);

  const batchGroup = scene.children.find(c => c.name === "StaticArchitectureBatches");
  const batchMesh = batchGroup.children[0];
  const mergedColor = batchMesh.geometry.getAttribute("color");
  assert.ok(mergedColor, "merged geometry must retain vertex color attribute");
  assert.ok(mergedColor.getX(0) > 0.9, "vertex color R must remain bright, not black");
  assert.equal(batchMesh.material.vertexColors, true);
  assert.equal(batchMesh.frustumCulled, false, "merged architectural batches must not frustum-cull in stereo XR");
  batcher.dispose();
});

test("createStaticArchitectureBatch never batches or hides InstancedMesh window frames or opening components", () => {
  const scene = new THREE.Scene();
  const root = new THREE.Group();
  scene.add(root);

  const frameMat = new THREE.MeshStandardMaterial({ color: 0x31373c, roughness: 0.3, metalness: 0.58 });
  const win1 = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), frameMat, 4);
  win1.userData.nominalOpeningFrame = true;
  const win2 = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), frameMat, 4);
  win2.userData.nominalOpeningFrame = true;
  root.add(win1, win2);

  const batcher = createStaticArchitectureBatch(scene, 18);
  batcher.refresh([root], ["win1"], true);
  assert.equal(batcher.batchCount(), 0);
  assert.equal(batcher.saved(), 0);
  assert.equal(frameMat.visible, true, "window frame InstancedMesh material must remain visible");
  batcher.dispose();
});
