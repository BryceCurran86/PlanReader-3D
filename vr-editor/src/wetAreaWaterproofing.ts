/**
 * PlanReader 3D VR Editor — AS 3740 Wet-Area Waterproofing & AS 2870 Slab Details (CS01, CS06, G09, G11).
 *
 * Generates stage-accurate wet-area waterproofing membranes (floor + 150 mm perimeter
 * upturn + 1800 mm shower splash-zone upturn + bond-breaker fillet) and concrete slab
 * damp-proof membrane perimeter lips & PVC plumbing riser stubs from actual room/fixture
 * coordinates without inventing geometry.
 */
import * as THREE from "three";
import type { CeilingDraft, PlanPoint } from "./buildPlacement.ts";
import type { PlacedItem } from "./itemPlacement.ts";
import { getCatalogueItem } from "./itemCatalogue.ts";
import {
  bondBreakerFilletMaterial,
  dampProofMembraneMaterial,
  pvcPlumbingStubMaterial,
  waterproofingMembraneMaterial,
} from "./photorealMaterials.ts";
import { freezeStaticMesh, sharedUnitBox, sharedUnitCylinder16 } from "./renderPerformancePool.ts";

const WET_ROOM_RE = /\b(bath|bathroom|ensuite|ens|wc|toilet|powder|laundry|ldy|shower|wet)\b/i;
const WET_FIXTURE_SHAPES = new Set(["toilet", "bath", "basin", "shower", "shower-recess", "shower-corner", "shower-screen", "vanity"]);
const SHOWER_SHAPES = new Set(["shower", "shower-recess", "shower-corner", "shower-screen"]);

export function roomPolygonPoints(room: Pick<CeilingDraft, "start" | "end" | "polygon">): PlanPoint[] {
  if (room.polygon && room.polygon.length >= 3) return room.polygon;
  const x0 = Math.min(room.start[0], room.end[0]);
  const x1 = Math.max(room.start[0], room.end[0]);
  const z0 = Math.min(room.start[1], room.end[1]);
  const z1 = Math.max(room.start[1], room.end[1]);
  return [[x0, z0], [x1, z0], [x1, z1], [x0, z1]];
}

export function pointInPolygon2D(px: number, pz: number, poly: readonly PlanPoint[]): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const xi = poly[i][0], zi = poly[i][1];
    const xj = poly[j][0], zj = poly[j][1];
    const intersect = (zi > pz) !== (zj > pz) && px < ((xj - xi) * (pz - zi)) / (zj - zi + 1e-12) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

export function isWetRoomCandidate(room: CeilingDraft, items: readonly PlacedItem[] = []): boolean {
  if (WET_ROOM_RE.test(room.proposalId)) return true;
  if (room.previewFloorFinish === "tile") {
    // Tiled room with any wet fixture or compact wet footprint (< 14 m2)
    const poly = roomPolygonPoints(room);
    for (const item of items) {
      const cat = getCatalogueItem(item.itemId);
      if (cat?.visual.kind === "fixture" && WET_FIXTURE_SHAPES.has(cat.visual.shape)) {
        if (pointInPolygon2D(item.point[0], item.point[2], poly)) return true;
      }
    }
  }
  const poly = roomPolygonPoints(room);
  for (const item of items) {
    const cat = getCatalogueItem(item.itemId);
    if (cat?.visual.kind === "fixture" && WET_FIXTURE_SHAPES.has(cat.visual.shape)) {
      if (pointInPolygon2D(item.point[0], item.point[2], poly)) return true;
    }
  }
  return false;
}

/** Build AS 3740 wet-area waterproofing group (floor membrane + 150 mm upturn + 1800 mm shower walls + bond-breaker). */
export function buildWetAreaWaterproofingVisual(
  rooms: readonly CeilingDraft[],
  items: readonly PlacedItem[],
  levelId: string | null,
  scopeKey: string,
): THREE.Group {
  const group = new THREE.Group();
  group.name = "AS 3740 wet-area waterproofing";
  group.userData.constructionAccessory = "waterproofing";
  group.visible = false;

  const floorVerts: number[] = [];
  const wallUpturnVerts: number[] = [];
  const filletSegments: { ax: number; az: number; bx: number; bz: number }[] = [];
  let wetRoomCount = 0;

  const showerItems = items.filter((item) => {
    const cat = getCatalogueItem(item.itemId);
    return cat?.visual.kind === "fixture" && SHOWER_SHAPES.has(cat.visual.shape);
  });

  for (const room of rooms) {
    if (room.scopeKey !== scopeKey || (levelId && room.levelId !== levelId)) continue;
    if (!isWetRoomCandidate(room, items)) continue;
    const poly = roomPolygonPoints(room);
    if (poly.length < 3) continue;
    const triangles = THREE.ShapeUtils.triangulateShape(poly.map((p) => new THREE.Vector2(p[0], p[1])), []);
    if (!triangles.length) continue;
    wetRoomCount++;

    // Continuous AS 3740 liquid membrane on wet-room floor
    const yFloor = 0.0055;
    for (const [a, b, c] of triangles) {
      floorVerts.push(poly[a][0], yFloor, poly[a][1], poly[b][0], yFloor, poly[b][1], poly[c][0], yFloor, poly[c][1]);
    }

    // Perimeter 150 mm upturn (1800 mm if edge borders a shower fixture) + bond-breaker fillet
    for (let i = 0; i < poly.length; i++) {
      const p0 = poly[i];
      const p1 = poly[(i + 1) % poly.length];
      const segLen = Math.hypot(p1[0] - p0[0], p1[1] - p0[1]);
      if (segLen < 0.05) continue;
      const mx = (p0[0] + p1[0]) / 2;
      const mz = (p0[1] + p1[1]) / 2;
      const nearShower = showerItems.some((s) => Math.hypot(s.point[0] - mx, s.point[2] - mz) <= 1.25);
      const upturnH = Math.min(room.heightM, nearShower ? 1.8 : 0.15);
      // Slight inward normal offset so upturn sits visibly inside wall lining plane
      const nx = -(p1[1] - p0[1]) / segLen;
      const nz = (p1[0] - p0[0]) / segLen;
      // Pick inward side using polygon containment test
      const sign = pointInPolygon2D(mx + nx * 0.02, mz + nz * 0.02, poly) ? 1 : -1;
      const ox = nx * sign * 0.008;
      const oz = nz * sign * 0.008;
      const ax = p0[0] + ox, az = p0[1] + oz;
      const bx = p1[0] + ox, bz = p1[1] + oz;
      wallUpturnVerts.push(
        ax, yFloor, az, bx, yFloor, bz, bx, upturnH, bz,
        ax, yFloor, az, bx, upturnH, bz, ax, upturnH, az,
      );
      filletSegments.push({ ax, az, bx, bz });
    }
  }

  const allMembrane = [...floorVerts, ...wallUpturnVerts];
  if (allMembrane.length) {
    const geo = new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute(allMembrane, 3));
    geo.computeVertexNormals();
    const mesh = new THREE.Mesh(geo, waterproofingMembraneMaterial());
    mesh.name = "AS 3740 waterproofing membrane";
    mesh.userData.constructionAccessory = "waterproofing";
    mesh.receiveShadow = true;
    mesh.castShadow = false;
    freezeStaticMesh(mesh);
    group.add(mesh);
  }

  if (filletSegments.length) {
    const fillets = new THREE.InstancedMesh(sharedUnitBox(), bondBreakerFilletMaterial(), filletSegments.length);
    const obj = new THREE.Object3D();
    filletSegments.forEach((seg, idx) => {
      const len = Math.hypot(seg.bx - seg.ax, seg.bz - seg.az);
      obj.position.set((seg.ax + seg.bx) / 2, 0.012, (seg.az + seg.bz) / 2);
      obj.rotation.set(0, -Math.atan2(seg.bz - seg.az, seg.bx - seg.ax), 0);
      obj.scale.set(len, 0.014, 0.014);
      obj.updateMatrix();
      fillets.setMatrixAt(idx, obj.matrix);
    });
    fillets.instanceMatrix.needsUpdate = true;
    fillets.name = "AS 3740 bond-breaker perimeter fillet";
    fillets.userData.constructionAccessory = "waterproofing";
    fillets.castShadow = false;
    fillets.receiveShadow = true;
    freezeStaticMesh(fillets);
    group.add(fillets);
  }

  group.userData.wetRoomCount = wetRoomCount;
  return group;
}

/** Build AS 2870 slab-stage detail cues: perimeter damp-proof membrane lip + PVC plumbing riser stubs. */
export function buildSlabStageDetailVisual(
  bounds: { minX: number; maxX: number; minZ: number; maxZ: number } | null,
  items: readonly PlacedItem[],
  slabThicknessM = 0.1,
): THREE.Group {
  const group = new THREE.Group();
  group.name = "AS 2870 slab DPM and plumbing stubs";
  group.userData.constructionAccessory = "slab-detail";
  group.visible = false;

  if (bounds && Number.isFinite(bounds.minX) && bounds.maxX > bounds.minX && bounds.maxZ > bounds.minZ) {
    const w = bounds.maxX - bounds.minX;
    const d = bounds.maxZ - bounds.minZ;
    const cx = (bounds.minX + bounds.maxX) / 2;
    const cz = (bounds.minZ + bounds.maxZ) / 2;
    const dpmY = -Math.max(0.08, slabThicknessM) - 0.004;
    const lip = 0.14;
    // Four perimeter black polythene DPM apron strips projecting cleanly beyond slab edge
    const apron = new THREE.InstancedMesh(sharedUnitBox(), dampProofMembraneMaterial(), 4);
    const obj = new THREE.Object3D();
    const strips: [number, number, number, number][] = [
      [cx, bounds.minZ - lip / 2, w + lip * 2, lip],
      [cx, bounds.maxZ + lip / 2, w + lip * 2, lip],
      [bounds.minX - lip / 2, cz, lip, d],
      [bounds.maxX + lip / 2, cz, lip, d],
    ];
    strips.forEach(([x, z, sx, sz], i) => {
      obj.position.set(x, dpmY, z);
      obj.rotation.set(0, 0, 0);
      obj.scale.set(sx, 0.004, sz);
      obj.updateMatrix();
      apron.setMatrixAt(i, obj.matrix);
    });
    apron.instanceMatrix.needsUpdate = true;
    apron.name = "Slab damp-proof polythene membrane";
    apron.userData.constructionAccessory = "slab-detail";
    apron.castShadow = false;
    apron.receiveShadow = true;
    freezeStaticMesh(apron);
    group.add(apron);
  }

  // PVC plumbing riser stubs protruding from the concrete slab beneath wet fixtures
  const stubs: { x: number; z: number; dia: number; h: number }[] = [];
  for (const item of items) {
    const cat = getCatalogueItem(item.itemId);
    if (!cat || cat.visual.kind !== "fixture") continue;
    const shape = cat.visual.shape;
    if (shape === "toilet") stubs.push({ x: item.point[0], z: item.point[2], dia: 0.11, h: 0.32 });
    else if (shape === "basin" || shape === "vanity" || shape === "bath" || SHOWER_SHAPES.has(shape)) {
      stubs.push({ x: item.point[0], z: item.point[2], dia: 0.056, h: 0.28 });
    }
  }
  if (stubs.length) {
    const risers = new THREE.InstancedMesh(sharedUnitCylinder16(), pvcPlumbingStubMaterial(), stubs.length);
    const obj = new THREE.Object3D();
    stubs.forEach((s, i) => {
      obj.position.set(s.x, s.h / 2, s.z);
      obj.rotation.set(0, 0, 0);
      obj.scale.set(s.dia, s.h, s.dia);
      obj.updateMatrix();
      risers.setMatrixAt(i, obj.matrix);
    });
    risers.instanceMatrix.needsUpdate = true;
    risers.name = "Slab PVC plumbing riser stubs";
    risers.userData.constructionAccessory = "slab-detail";
    risers.castShadow = true;
    risers.receiveShadow = true;
    freezeStaticMesh(risers);
    group.add(risers);
  }

  group.userData.stubCount = stubs.length;
  return group;
}
