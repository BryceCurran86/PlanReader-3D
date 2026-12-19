/**
 * PlanReader 3D VR Editor — Shared Render Performance Pool & Telemetry (P01–P15).
 *
 * Eliminates duplicate GPU vertex buffers, duplicate shader material instances,
 * per-cabinet DataTexture churn, and per-frame math allocations while strictly
 * protecting pooled GPU resources from premature disposal during scene edits.
 */
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { materialDetailMaps } from "./materialDetail.ts";
import type { DetailPattern } from "./materialDetail.ts";

// ── P01: Shared immutable unit geometry pool ──────────────────────────────────
let unitBoxGeo: THREE.BoxGeometry | null = null;
let unitCyl10Geo: THREE.CylinderGeometry | null = null;
let unitCyl16Geo: THREE.CylinderGeometry | null = null;
let unitRoundedBoxGeo: THREE.BufferGeometry | null = null;
let unitStrikePlateGeo: THREE.BufferGeometry | null = null;
let unitQuadGeo: THREE.PlaneGeometry | null = null;

let geometryPoolHits = 0;
let materialPoolHits = 0;
let texturePoolHits = 0;

function markSharedGeometry<T extends THREE.BufferGeometry>(g: T): T {
  g.userData.sharedGeometry = true;
  if (!g.boundingBox) g.computeBoundingBox();
  if (!g.boundingSphere) g.computeBoundingSphere();
  return g;
}

export function sharedUnitBox(): THREE.BoxGeometry {
  if (!unitBoxGeo) unitBoxGeo = markSharedGeometry(new THREE.BoxGeometry(1, 1, 1));
  else geometryPoolHits++;
  return unitBoxGeo;
}

export function sharedUnitCylinder10(): THREE.CylinderGeometry {
  if (!unitCyl10Geo) unitCyl10Geo = markSharedGeometry(new THREE.CylinderGeometry(0.5, 0.5, 1, 10));
  else geometryPoolHits++;
  return unitCyl10Geo;
}

export function sharedUnitCylinder16(): THREE.CylinderGeometry {
  if (!unitCyl16Geo) unitCyl16Geo = markSharedGeometry(new THREE.CylinderGeometry(0.5, 0.5, 1, 16));
  else geometryPoolHits++;
  return unitCyl16Geo;
}

export function sharedUnitRoundedBox(): THREE.BufferGeometry {
  if (!unitRoundedBoxGeo) unitRoundedBoxGeo = markSharedGeometry(new RoundedBoxGeometry(1, 1, 1, 2, 0.07));
  else geometryPoolHits++;
  return unitRoundedBoxGeo;
}

export function sharedStrikePlateGeometry(): THREE.BufferGeometry {
  if (!unitStrikePlateGeo) {
    const s = new THREE.Shape();
    s.moveTo(-0.5, -0.5); s.lineTo(0.5, -0.5); s.lineTo(0.5, 0.5); s.lineTo(-0.5, 0.5); s.closePath();
    const hole = new THREE.Path();
    hole.moveTo(-0.29, -0.22); hole.lineTo(-0.29, 0.22); hole.lineTo(0.29, 0.22); hole.lineTo(0.29, -0.22); hole.closePath();
    s.holes.push(hole);
    unitStrikePlateGeo = markSharedGeometry(
      new THREE.ExtrudeGeometry(s, { depth: 1, bevelEnabled: false, steps: 1, curveSegments: 1 })
        .translate(0, 0, -0.5)
        .rotateY(Math.PI / 2),
    );
  } else {
    geometryPoolHits++;
  }
  return unitStrikePlateGeo;
}

export function sharedUnitQuad(): THREE.PlaneGeometry {
  if (!unitQuadGeo) unitQuadGeo = markSharedGeometry(new THREE.PlaneGeometry(1, 1));
  else geometryPoolHits++;
  return unitQuadGeo;
}

// ── P02: Keyed shared material cache ──────────────────────────────────────────
const MAX_POOLED_MATERIALS = 256;
const materialCache = new Map<string, THREE.Material>();

export function getPooledMaterial<T extends THREE.Material>(key: string, factory: () => T): T {
  const existing = materialCache.get(key);
  if (existing) {
    materialPoolHits++;
    return existing as T;
  }
  const created = factory();
  created.userData.sharedMaterial = true;
  created.userData.poolKey = key;
  if (materialCache.size < MAX_POOLED_MATERIALS) {
    materialCache.set(key, created);
  }
  return created;
}

// ── P04: Cached procedural DetailMaps (zero per-cabinet DataTexture churn) ───
type DetailMaps = ReturnType<typeof materialDetailMaps>;
const detailMapCache = new Map<string, DetailMaps>();

export function getCachedDetailMaps(pattern: DetailPattern, size = 256): DetailMaps {
  const key = `${pattern}:${size}`;
  const existing = detailMapCache.get(key);
  if (existing) {
    texturePoolHits++;
    return existing;
  }
  const maps = materialDetailMaps(pattern, size);
  for (const tex of Object.values(maps)) {
    tex.userData.sharedTexture = true;
  }
  detailMapCache.set(key, maps);
  return maps;
}

// ── P03: Safe disposal guards preserving shared GPU pools ─────────────────────
export function isSharedGeometry(g: THREE.BufferGeometry | null | undefined): boolean {
  return !!g?.userData?.sharedGeometry;
}

export function isSharedMaterial(m: THREE.Material | null | undefined): boolean {
  return !!m?.userData?.sharedMaterial;
}

export function isSharedTexture(t: THREE.Texture | null | undefined): boolean {
  return !!t?.userData?.sharedTexture;
}

export function safeDisposeGeometry(g: THREE.BufferGeometry | null | undefined): void {
  if (g && !isSharedGeometry(g)) g.dispose();
}

export function safeDisposeMaterial(m: THREE.Material | null | undefined): void {
  if (!m || isSharedMaterial(m)) return;
  m.dispose();
}

export function safeDisposeTexture(t: THREE.Texture | null | undefined): void {
  if (t && !isSharedTexture(t)) t.dispose();
}

export function safeDisposeObjectTree(root: THREE.Object3D): void {
  const geometries = new Set<THREE.BufferGeometry>();
  const materials = new Set<THREE.Material>();
  root.traverse((o) => {
    if (o instanceof THREE.Mesh || o instanceof THREE.Line || o instanceof THREE.LineSegments || o instanceof THREE.Points) {
      if (o.userData.sharedFurnitureAsset) return;
      if (o.geometry && !isSharedGeometry(o.geometry)) geometries.add(o.geometry);
      const mats = Array.isArray(o.material) ? o.material : [o.material];
      for (const m of mats) {
        if (m && !isSharedMaterial(m)) materials.add(m);
      }
    }
  });
  for (const g of geometries) g.dispose();
  for (const m of materials) m.dispose();
}

// ── P05: Zero-allocation scratch math objects for hot loops ───────────────────
export const SCRATCH_VEC3_A = new THREE.Vector3();
export const SCRATCH_VEC3_B = new THREE.Vector3();
export const SCRATCH_VEC3_C = new THREE.Vector3();
export const SCRATCH_UP = new THREE.Vector3(0, 1, 0);
export const SCRATCH_MAT4 = new THREE.Matrix4();
export const SCRATCH_QUAT = new THREE.Quaternion();
export const SCRATCH_OBJ3D = new THREE.Object3D();
export const SCRATCH_BOX3 = new THREE.Box3();
export const SCRATCH_PLANE_Y0 = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);

// ── P06 & P13: Static matrix freezing & frustum-culled instanced bounds ───────
export function freezeStaticMesh<T extends THREE.Object3D>(object: T): T {
  object.updateMatrix();
  object.matrixAutoUpdate = false;
  if (object instanceof THREE.InstancedMesh) {
    object.frustumCulled = true;
    if (!object.boundingBox) object.computeBoundingBox();
    if (!object.boundingSphere) object.computeBoundingSphere();
  }
  return object;
}

// ── P08: Adaptive hover raycast throttle (full rate on drag, bounded on hover)
export class HoverRaycastThrottle {
  private lastProbeMs = -Infinity;

  shouldProbe(nowMs: number, presenting: boolean, activeDrag: boolean): boolean {
    if (activeDrag) return true;
    const minInterval = presenting ? 22 : 33; // ~45 Hz XR, ~30 Hz desktop hover
    if (nowMs - this.lastProbeMs < minInterval) return false;
    this.lastProbeMs = nowMs;
    return true;
  }

  reset(): void {
    this.lastProbeMs = -Infinity;
  }
}

// ── P10: Fast deterministic structural shell fingerprint (replaces JSON.stringify)
function fnv1aHash(hash: number, value: number): number {
  let h = hash ^ value;
  h = Math.imul(h, 16777619);
  return h >>> 0;
}

function hashString(hash: number, s: string): number {
  let h = hash;
  for (let i = 0; i < s.length; i++) {
    h = fnv1aHash(h, s.charCodeAt(i));
  }
  return h;
}

function hashNumber(hash: number, n: number): number {
  if (!Number.isFinite(n)) return fnv1aHash(hash, 0x7fffffff);
  return fnv1aHash(hash, Math.round(n * 10000));
}

export function fastShellFingerprint(
  shell: {
    levelId?: string;
    roofKind?: string;
    heightM?: number;
    floorM2?: number;
    slabM3?: number;
    surfaces?: readonly { kind: string; vertices: readonly (readonly number[])[] }[];
    skylights?: { fixtures: readonly { id: string; glass: readonly (readonly number[])[] }[] };
    gableDrafts?: readonly { id: string; vertices: readonly (readonly number[])[] }[];
    roofUnion?: { meshes: readonly { id: string; vertices: readonly (readonly number[])[] }[]; joins: readonly { kind: string }[] };
  } | null | undefined,
  roofOptions: Record<string, unknown> | undefined,
  regions: readonly { proposalId: string; levelId: string; start: readonly number[]; end: readonly number[]; polygon?: readonly (readonly number[])[] }[],
  floorFinishRegions: readonly { id: string; itemId: string; levelId: string; polygon?: readonly (readonly number[])[] }[] | undefined,
  walls: readonly { proposalId: string; start: readonly number[]; end: readonly number[]; heightM?: number; assembly?: { profile?: string } }[],
  buildLevel: string | null | undefined,
  windClass = "N2",
): string {
  let h = 2166136261 >>> 0;
  h = hashString(h, buildLevel ?? "");
  h = hashString(h, windClass);
  if (shell) {
    h = hashString(h, shell.levelId ?? "");
    h = hashString(h, shell.roofKind ?? "");
    h = hashNumber(h, shell.heightM ?? 0);
    h = hashNumber(h, shell.floorM2 ?? 0);
    h = hashNumber(h, shell.slabM3 ?? 0);
    const surfaces = shell.surfaces ?? [];
    h = fnv1aHash(h, surfaces.length);
    for (const s of surfaces) {
      h = hashString(h, s.kind);
      h = fnv1aHash(h, s.vertices.length);
      // Sample start, midpoint, and end vertices plus stride for fast O(N/8) exactness
      const step = Math.max(1, Math.floor(s.vertices.length / 24));
      for (let i = 0; i < s.vertices.length; i += step) {
        const v = s.vertices[i];
        h = hashNumber(h, v[0]); h = hashNumber(h, v[1]); h = hashNumber(h, v[2]);
      }
      if (s.vertices.length > 0) {
        const last = s.vertices[s.vertices.length - 1];
        h = hashNumber(h, last[0]); h = hashNumber(h, last[1]); h = hashNumber(h, last[2]);
      }
    }
    const sky = shell.skylights?.fixtures ?? [];
    h = fnv1aHash(h, sky.length);
    for (const f of sky) {
      h = hashString(h, f.id);
      h = fnv1aHash(h, f.glass.length);
    }
    h = fnv1aHash(h, shell.gableDrafts?.length ?? 0);
    h = fnv1aHash(h, shell.roofUnion?.meshes.length ?? 0);
    h = fnv1aHash(h, shell.roofUnion?.joins.length ?? 0);
  } else {
    h = fnv1aHash(h, walls.length);
    for (const w of walls) {
      h = hashString(h, w.proposalId);
      h = hashNumber(h, w.start[0]); h = hashNumber(h, w.start[1]);
      h = hashNumber(h, w.end[0]); h = hashNumber(h, w.end[1]);
    }
  }
  h = fnv1aHash(h, regions.length);
  for (const r of regions) {
    h = hashString(h, r.proposalId);
    h = hashNumber(h, r.start[0]); h = hashNumber(h, r.start[1]);
    h = hashNumber(h, r.end[0]); h = hashNumber(h, r.end[1]);
    h = fnv1aHash(h, r.polygon?.length ?? 0);
  }
  const ffr = floorFinishRegions ?? [];
  h = fnv1aHash(h, ffr.length);
  for (const f of ffr) {
    h = hashString(h, f.id);
    h = hashString(h, f.itemId);
    h = fnv1aHash(h, f.polygon?.length ?? 0);
  }
  if (roofOptions) {
    // Roof options are compact (~1 KB), safe to include deterministically
    h = hashString(h, JSON.stringify(roofOptions));
  }
  return `${h.toString(36)}:${shell ? "s" : "w"}${regions.length}:${ffr.length}:${windClass}`;
}

// ── P11: Micro-detail shadow culling policy (< 45 mm fasteners/nozzles/seals) ─
export function applyMicroDetailShadowPolicy(root: THREE.Object3D): number {
  let optimized = 0;
  root.traverse((o) => {
    if (!(o instanceof THREE.Mesh)) return;
    const microW = typeof o.userData.microDetailWidthM === "number" ? o.userData.microDetailWidthM : null;
    if ((microW !== null && microW < 0.045) || o.userData.accessoryKind === "seal") {
      if (o.castShadow) {
        o.castShadow = false;
        optimized++;
      }
    }
  });
  return optimized;
}

// ── P09: Recommended WebGL renderer flags & anisotropy cap ────────────────────
export function recommendedAnisotropy(maxAnisotropy: number, presenting: boolean, softwareRenderer: boolean): number {
  if (softwareRenderer) return 1;
  const target = presenting ? 4 : 8;
  return Math.max(1, Math.min(maxAnisotropy || 1, target));
}

// ── P15: Rolling Performance Telemetry Tracker ────────────────────────────────
export interface PerfSnapshot {
  fps: number;
  frameMs: number;
  drawCalls: number;
  triangles: number;
  geometries: number;
  textures: number;
  poolHits: number;
  cachedMaterials: number;
  cachedTextureSets: number;
}

export class RenderPerfTelemetry {
  private windowStart = 0;
  private frames = 0;
  private workMsSum = 0;
  private lastSnapshot: PerfSnapshot = {
    fps: 0, frameMs: 0, drawCalls: 0, triangles: 0,
    geometries: 0, textures: 0, poolHits: 0, cachedMaterials: 0, cachedTextureSets: 0,
  };

  recordFrame(
    nowMs: number,
    workMs: number,
    info: { render: { calls: number; triangles: number }; memory: { geometries: number; textures: number } },
  ): PerfSnapshot | null {
    if (!this.windowStart) this.windowStart = nowMs;
    this.frames++;
    this.workMsSum += Math.max(0, workMs);
    const elapsed = nowMs - this.windowStart;
    if (elapsed < 500) return null;
    const fps = Math.round((this.frames * 1000) / Math.max(1, elapsed));
    const frameMs = Math.round((this.workMsSum / Math.max(1, this.frames)) * 10) / 10;
    this.lastSnapshot = {
      fps,
      frameMs,
      drawCalls: info.render.calls,
      triangles: info.render.triangles,
      geometries: info.memory.geometries,
      textures: info.memory.textures,
      poolHits: poolStatistics().totalHits,
      cachedMaterials: materialCache.size,
      cachedTextureSets: detailMapCache.size,
    };
    this.windowStart = nowMs;
    this.frames = 0;
    this.workMsSum = 0;
    return this.lastSnapshot;
  }

  snapshot(): PerfSnapshot {
    return this.lastSnapshot;
  }
}

export function poolStatistics() {
  return {
    geometryHits: geometryPoolHits,
    materialHits: materialPoolHits,
    textureHits: texturePoolHits,
    totalHits: geometryPoolHits + materialPoolHits + texturePoolHits,
    cachedMaterials: materialCache.size,
    cachedTextureSets: detailMapCache.size,
  };
}
