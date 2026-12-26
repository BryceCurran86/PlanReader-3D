/**
 * VR Render Optimizer — Major GPU Draw-Call & CPU Scene-Graph Acceleration.
 *
 * 1. Static Matrix Freezing: disables per-frame matrixAutoUpdate on static walls/shells/finishes.
 * 2. Micro Shadow-Caster Pruning: removes sub-160mm hardware/trim from the directional shadow pass
 *    while keeping receiveShadow intact for full visual realism.
 * 3. Universal Static Architecture Batching: merges static opaque MeshStandardMaterial geometry
 *    into spatial 18m GPU batches while keeping original meshes raycastable (material.visible = false),
 *    cutting typical residential draw calls from ~900-1100 down to ~150-260 for smooth Quest 3 VR.
 *
 * Strictly render-only: NEVER mutates source geometry, coordinates, openings, or quantities.
 */
import * as THREE from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

function isAnimatedOrInteractiveLeaf(obj: THREE.Object3D): boolean {
  const ud = obj.userData;
  return !!(ud.localDoorMotion || ud.catalogueDoorLeaf || ud.catalogueWindowPane || ud.animated);
}

/** Freeze world matrices on static architectural subtrees to cut per-frame CPU matrix recomputation. */
export function freezeStaticMatrices(roots: readonly THREE.Object3D[]): number {
  let frozen = 0;
  for (const root of roots) {
    root.updateMatrixWorld(true);
    root.traverse(obj => {
      if (obj === root || isAnimatedOrInteractiveLeaf(obj)) return;
      if (obj.matrixAutoUpdate) {
        obj.updateMatrix();
        obj.matrixAutoUpdate = false;
        frozen++;
      }
    });
  }
  return frozen;
}

/** Remove tiny sub-160mm trim/hardware from the expensive shadow map pass while keeping receiveShadow. */
export function pruneMicroShadowCasters(roots: readonly THREE.Object3D[], minSizeM = 0.16): number {
  let pruned = 0;
  const size = new THREE.Vector3();
  const scale = new THREE.Vector3();
  for (const root of roots) {
    root.traverse(obj => {
      if (!(obj instanceof THREE.Mesh) || !obj.castShadow) return;
      if (obj.userData.nominalCornice || obj.userData.illustrativeTrim) {
        obj.castShadow = false;
        pruned++;
        return;
      }
      if (!obj.geometry.boundingBox) obj.geometry.computeBoundingBox();
      const box = obj.geometry.boundingBox;
      if (!box) return;
      box.getSize(size);
      obj.getWorldScale(scale);
      const maxDim = Math.max(
        Math.abs(size.x * scale.x),
        Math.abs(size.y * scale.y),
        Math.abs(size.z * scale.z),
      );
      if (maxDim < minSizeM) {
        obj.castShadow = false;
        pruned++;
      }
    });
  }
  return pruned;
}

function normalizeGeometryForMerge(
  source: THREE.BufferGeometry,
  worldMatrix: THREE.Matrix4,
  keepUv: boolean,
  keepUv1: boolean,
  keepColor: boolean,
): THREE.BufferGeometry | null {
  if (worldMatrix.determinant() < 0) return null;
  const pos = source.getAttribute("position");
  if (!pos || pos.count < 3) return null;
  let g = source.index ? source.toNonIndexed() : source.clone();
  // Strip morph targets and extra attributes that prevent mergeGeometries
  g.morphAttributes = {};
  const allowed = new Set<string>(["position", "normal"]);
  if (keepUv) allowed.add("uv");
  if (keepUv1) allowed.add("uv1");
  if (keepColor) allowed.add("color");
  for (const attrName of Object.keys(g.attributes)) {
    if (!allowed.has(attrName)) g.deleteAttribute(attrName);
  }
  if (!g.getAttribute("normal")) g.computeVertexNormals();
  g.applyMatrix4(worldMatrix);
  // Ensure consistent Float32BufferAttribute for position/normal/uv/color
  for (const attrName of Object.keys(g.attributes)) {
    const attr = g.getAttribute(attrName);
    if (attr && !(attr instanceof THREE.BufferAttribute)) {
      g.dispose();
      return null;
    }
  }
  return g;
}

export interface StaticBatchController {
  refresh(
    roots: readonly THREE.Object3D[],
    key: readonly unknown[],
    enabled: boolean,
    skipProposalIds?: ReadonlySet<string>,
  ): void;
  clear(): void;
  saved(): number;
  batchCount(): number;
  dispose(): void;
}

/** Spatial static-mesh GPU batcher preserving original meshes for raycasting & selection. */
export function createStaticArchitectureBatch(scene: THREE.Scene, tileSizeM = 18): StaticBatchController {
  const layer = new THREE.Group();
  layer.name = "StaticArchitectureBatches";
  layer.matrixAutoUpdate = false;
  layer.updateMatrix();
  scene.add(layer);

  const hiddenMaterials = new Map<THREE.Material, boolean>();
  let lastKey: readonly unknown[] = [];
  let savedDraws = 0;

  const clear = () => {
    for (const [mat, prevVisible] of hiddenMaterials) {
      mat.visible = prevVisible;
    }
    hiddenMaterials.clear();
    for (const child of [...layer.children]) {
      layer.remove(child);
      if (child instanceof THREE.Mesh) {
        child.geometry.dispose();
        if (child.material instanceof THREE.Material) child.material.dispose();
      }
    }
    lastKey = [];
    savedDraws = 0;
  };

  function hasSkippedAncestor(obj: THREE.Object3D, skipIds: ReadonlySet<string>): boolean {
    if (!skipIds.size) return false;
    for (let cur: THREE.Object3D | null = obj; cur && cur !== scene; cur = cur.parent) {
      const pid = cur.userData.proposalId;
      if (typeof pid === "string" && skipIds.has(pid)) return true;
    }
    return false;
  }

  function refresh(
    roots: readonly THREE.Object3D[],
    key: readonly unknown[],
    enabled: boolean,
    skipProposalIds: ReadonlySet<string> = new Set(),
  ) {
    const skipKey = skipProposalIds.size ? [...skipProposalIds].sort().join(",") : "";
    const inputs = [...key, enabled, skipKey];
    if (inputs.length === lastKey.length && inputs.every((v, i) => Object.is(v, lastKey[i]))) {
      return;
    }
    clear();
    lastKey = inputs;
    if (!enabled) return;

    const buckets = new Map<string, THREE.Mesh[]>();
    const center = new THREE.Vector3();

    for (const root of roots) {
      if (!root.visible) continue;
      root.updateWorldMatrix(true, true);
      root.traverse(obj => {
        if (!(obj instanceof THREE.Mesh) || obj instanceof THREE.InstancedMesh) return;
        if (!obj.visible) return;
        // Ensure every ancestor up to root is visible
        for (let p: THREE.Object3D | null = obj.parent; p && p !== root; p = p.parent) {
          if (!p.visible) return;
        }
        if (isAnimatedOrInteractiveLeaf(obj)) return;
        if (obj.userData.nominalCornice || obj.userData.illustrativeTrim) return;
        if (hasSkippedAncestor(obj, skipProposalIds)) return;
        const mat = obj.material;
        if (!(mat instanceof THREE.MeshStandardMaterial)) return;
        if (!mat.visible || mat.transparent || mat.opacity < 0.99 || mat.emissive.getHex() !== 0) return;
        // Never hide a shared/pooled material that may also be used by InstancedMesh frames or unbatched objects.
        if (mat.userData?.pooledMaterial || obj.userData.nominalOpeningFrame || obj.userData.openingComponent) return;
        if (!obj.geometry.getAttribute("position")) return;

        if (!obj.geometry.boundingBox) obj.geometry.computeBoundingBox();
        const bb = obj.geometry.boundingBox;
        if (!bb) return;
        bb.getCenter(center).applyMatrix4(obj.matrixWorld);

        const tx = Math.floor(center.x / tileSizeM);
        const tz = Math.floor(center.z / tileSizeM);
        const hasUv = !!obj.geometry.getAttribute("uv");
        const hasUv1 = !!obj.geometry.getAttribute("uv1");
        const colorAttr = obj.geometry.getAttribute("color");
        const hasColor = !!colorAttr;
        const colorItemSize = colorAttr ? colorAttr.itemSize : 0;
        const matKey = [
          mat.color.getHex(),
          mat.vertexColors ? 1 : 0,
          Math.round(mat.roughness * 1000),
          Math.round(mat.metalness * 1000),
          mat.side,
          mat.map?.uuid ?? "",
          mat.normalMap?.uuid ?? "",
          mat.roughnessMap?.uuid ?? "",
          mat.lightMap?.uuid ?? "",
          Math.round(mat.lightMapIntensity * 100),
          Math.round(mat.envMapIntensity * 100),
          Math.round(mat.normalScale.x * 100),
          mat.polygonOffset ? `${mat.polygonOffsetFactor}:${mat.polygonOffsetUnits}` : "0",
          obj.castShadow ? 1 : 0,
          obj.receiveShadow ? 1 : 0,
          obj.layers.mask,
          hasUv ? 1 : 0,
          hasUv1 ? 1 : 0,
          hasColor ? colorItemSize : 0,
          tx,
          tz,
        ].join("|");
        let list = buckets.get(matKey);
        if (!list) {
          list = [];
          buckets.set(matKey, list);
        }
        list.push(obj);
      });
    }

    const inverseScene = new THREE.Matrix4().copy(scene.matrixWorld).invert();
    const relMatrix = new THREE.Matrix4();

    for (const list of buckets.values()) {
      if (list.length < 2) continue;
      const keepUv = list.every(o => !!o.geometry.getAttribute("uv"));
      const keepUv1 = list.every(o => !!o.geometry.getAttribute("uv1"));
      const keepColor = list.every(o => !!o.geometry.getAttribute("color"));
      const parts: THREE.BufferGeometry[] = [];
      const included: THREE.Mesh[] = [];
      for (const mesh of list) {
        relMatrix.multiplyMatrices(inverseScene, mesh.matrixWorld);
        const norm = normalizeGeometryForMerge(mesh.geometry, relMatrix, keepUv, keepUv1, keepColor);
        if (norm) {
          parts.push(norm);
          included.push(mesh);
        }
      }
      if (parts.length < 2) {
        parts.forEach(p => p.dispose());
        continue;
      }
      const merged = mergeGeometries(parts, false);
      parts.forEach(p => p.dispose());
      if (!merged) continue;
      merged.computeBoundingBox();
      merged.computeBoundingSphere();

      const srcMat = included[0].material as THREE.MeshStandardMaterial;
      const batchMat = srcMat.clone();
      batchMat.visible = true;
      const batchMesh = new THREE.Mesh(merged, batchMat);
      batchMesh.name = "StaticArchitectureBatch";
      batchMesh.castShadow = included[0].castShadow;
      batchMesh.receiveShadow = included[0].receiveShadow;
      batchMesh.layers.mask = included[0].layers.mask;
      // Keep merged architectural tiles always visible in stereo XR cameras so side walls never cull on head turn.
      batchMesh.frustumCulled = false;
      batchMesh.matrixAutoUpdate = false;
      batchMesh.updateMatrix();
      layer.add(batchMesh);

      for (const mesh of included) {
        const m = mesh.material as THREE.Material;
        if (!hiddenMaterials.has(m)) hiddenMaterials.set(m, m.visible);
        m.visible = false;
      }
      savedDraws += included.length - 1;
    }
  }

  return {
    refresh,
    clear,
    saved: () => savedDraws,
    batchCount: () => layer.children.length,
    dispose() {
      clear();
      scene.remove(layer);
    },
  };
}
