/** Planar half-edge wall graph topology solver for automatic concrete slab,
 * roof footprint, room floor & room ceiling extension when walls are built,
 * moved, stretched, or deleted.
 *
 * Pure local draft geometry only — never alters source/verified quantities.
 */
import type { CeilingDraft, PlacedWall, PlanPoint } from "./buildPlacement.ts";
import { newPlacementId } from "./buildPlacement.ts";
import { outlineArea } from "./localOutline.ts";

export type EnclosedRoomFace = {
  polygon: PlanPoint[];
  areaM2: number;
  centroid: PlanPoint;
  minX: number;
  maxX: number;
  minZ: number;
  maxZ: number;
};

export type WallGraphTopology = {
  outerLoop: PlanPoint[] | null;
  outerAreaM2: number;
  roomFaces: EnclosedRoomFace[];
};

const EPS = 1e-6;
const SNAP_TOL = 0.045; // 45 mm forgiving snap for hand-drawn wall junctions

const dist = (a: PlanPoint, b: PlanPoint) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const cross = (a: PlanPoint, b: PlanPoint, c: PlanPoint) =>
  (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);

function signedArea(pts: readonly PlanPoint[]): number {
  let twice = 0;
  for (let i = 0; i < pts.length; i++) {
    const a = pts[i];
    const b = pts[(i + 1) % pts.length];
    twice += a[0] * b[1] - a[1] * b[0];
  }
  return twice / 2;
}

function simplifyCollinear(pts: readonly PlanPoint[]): PlanPoint[] {
  if (pts.length < 3) return [...pts];
  const out: PlanPoint[] = [];
  const n = pts.length;
  for (let i = 0; i < n; i++) {
    const prev = pts[(i + n - 1) % n];
    const cur = pts[i];
    const next = pts[(i + 1) % n];
    const l1 = dist(prev, cur);
    const l2 = dist(cur, next);
    if (l1 < 1e-5 || l2 < 1e-5) continue;
    const sinTheta = Math.abs(cross(prev, cur, next)) / (l1 * l2);
    const dot = ((cur[0] - prev[0]) * (next[0] - cur[0]) + (cur[1] - prev[1]) * (next[1] - cur[1])) / (l1 * l2);
    if (sinTheta < 0.005 && dot > 0.99) continue;
    out.push([Math.round(cur[0] * 1000) / 1000, Math.round(cur[1] * 1000) / 1000]);
  }
  return out;
}

function withoutShortEdges(pts: readonly PlanPoint[]): PlanPoint[] {
  const out = [...pts];
  for (let i = 0; i < out.length && out.length > 3; ) {
    if (dist(out[i], out[(i + 1) % out.length]) < 0.052) {
      out.splice((i + 1) % out.length, 1);
      i = 0;
    } else i++;
  }
  return out;
}

function pointInPolygon(p: PlanPoint, poly: readonly PlanPoint[]): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const a = poly[j];
    const b = poly[i];
    if ((a[1] > p[1]) !== (b[1] > p[1]) && p[0] < ((b[0] - a[0]) * (p[1] - a[1])) / (b[1] - a[1]) + a[0]) {
      inside = !inside;
    }
  }
  return inside;
}

function polygonCentroid(poly: readonly PlanPoint[]): PlanPoint {
  let cx = 0;
  let cz = 0;
  let a2 = 0;
  for (let i = 0; i < poly.length; i++) {
    const p = poly[i];
    const q = poly[(i + 1) % poly.length];
    const f = p[0] * q[1] - q[0] * p[1];
    cx += (p[0] + q[0]) * f;
    cz += (p[1] + q[1]) * f;
    a2 += f;
  }
  if (Math.abs(a2) < 1e-8) {
    const n = Math.max(1, poly.length);
    return [poly.reduce((s, v) => s + v[0], 0) / n, poly.reduce((s, v) => s + v[1], 0) / n];
  }
  return [cx / (3 * a2), cz / (3 * a2)];
}

/** Node all wall segments at shared endpoints, T-junctions & crossings, peel
 * dangling dead-ends, and walk planar half-edges to recover both the outer
 * building envelope and all minimal enclosed interior room faces. */
const _TOPOLOGY_CACHE = new Map<string, WallGraphTopology>();
const _TOPOLOGY_CACHE_MAX = 64;

function _wallTopologyFingerprint(scoped: readonly PlacedWall[], levelId: string, scopeKey: string): string {
  const parts = scoped.map(w => `${Math.round(w.start[0] * 1000)},${Math.round(w.start[1] * 1000)}:${Math.round(w.end[0] * 1000)},${Math.round(w.end[1] * 1000)}`);
  return `${scopeKey}|${levelId}|${parts.join(";")}`;
}

export function extractWallGraphTopology(
  walls: readonly PlacedWall[],
  levelId: string,
  scopeKey: string,
): WallGraphTopology {
  const scoped = walls.filter(
    w => w.levelId === levelId && w.scopeKey === scopeKey && dist(w.start, w.end) >= 0.05,
  );
  if (scoped.length < 3 || scoped.length > 450) {
    return { outerLoop: null, outerAreaM2: 0, roomFaces: [] };
  }
  const fp = _wallTopologyFingerprint(scoped, levelId, scopeKey);
  const cached = _TOPOLOGY_CACHE.get(fp);
  if (cached) return cached;

  // 1. Cluster nearby endpoints within SNAP_TOL so slight hand-drawn gaps close cleanly
  const rawPts: PlanPoint[] = [];
  for (const w of scoped) {
    rawPts.push(w.start, w.end);
  }
  const clusters: PlanPoint[] = [];
  const snapPt = (p: PlanPoint): PlanPoint => {
    for (const c of clusters) {
      if (dist(p, c) <= SNAP_TOL) return c;
    }
    const clean: PlanPoint = [Math.round(p[0] * 1000) / 1000, Math.round(p[1] * 1000) / 1000];
    clusters.push(clean);
    return clean;
  };

  type Seg = { a: PlanPoint; b: PlanPoint; ts: number[] };
  const segments: Seg[] = [];
  for (const w of scoped) {
    const a = snapPt(w.start);
    const b = snapPt(w.end);
    if (dist(a, b) >= 0.05) {
      segments.push({ a, b, ts: [0, 1] });
    }
  }

  // 2. Node segments at every T-junction, overlap, and crossing
  const projectT = (p: PlanPoint, s: Seg): { t: number; d: number } => {
    const dx = s.b[0] - s.a[0];
    const dz = s.b[1] - s.a[1];
    const l2 = dx * dx + dz * dz;
    if (l2 < 1e-10) return { t: 0, d: dist(p, s.a) };
    const t = ((p[0] - s.a[0]) * dx + (p[1] - s.a[1]) * dz) / l2;
    const px = s.a[0] + dx * t;
    const pz = s.a[1] + dz * t;
    return { t, d: Math.hypot(p[0] - px, p[1] - pz) };
  };

  for (let i = 0; i < segments.length; i++) {
    const s = segments[i];
    for (let j = i + 1; j < segments.length; j++) {
      const t = segments[j];
      // Check endpoint-to-interior T-junctions first (within SNAP_TOL)
      for (const ep of [t.a, t.b]) {
        const pr = projectT(ep, s);
        if (pr.d <= SNAP_TOL && pr.t > 0.001 && pr.t < 0.999) s.ts.push(pr.t);
      }
      for (const ep of [s.a, s.b]) {
        const pr = projectT(ep, t);
        if (pr.d <= SNAP_TOL && pr.t > 0.001 && pr.t < 0.999) t.ts.push(pr.t);
      }
      // Proper segment-segment crossing
      const dx = s.b[0] - s.a[0];
      const dz = s.b[1] - s.a[1];
      const ex = t.b[0] - t.a[0];
      const ez = t.b[1] - t.a[1];
      const det = dx * ez - dz * ex;
      if (Math.abs(det) > EPS) {
        const ax = t.a[0] - s.a[0];
        const az = t.a[1] - s.a[1];
        const u = (ax * ez - az * ex) / det;
        const v = (ax * dz - az * dx) / det;
        if (u > 0.001 && u < 0.999 && v > 0.001 && v < 0.999) {
          s.ts.push(u);
          t.ts.push(v);
        }
      }
    }
  }

  // 3. Build planar vertex + undirected adjacency graph (clustering intersection nodes within 20 mm)
  const nodes: PlanPoint[] = [];
  const adj = new Map<number, Set<number>>();
  const findOrAddNode = (p: PlanPoint): number => {
    for (let i = 0; i < nodes.length; i++) {
      if (dist(nodes[i], p) <= 0.025) return i;
    }
    const idx = nodes.length;
    nodes.push([Math.round(p[0] * 1000) / 1000, Math.round(p[1] * 1000) / 1000]);
    adj.set(idx, new Set());
    return idx;
  };

  for (const s of segments) {
    const ts = [...new Set(s.ts.map(v => Math.round(v * 1e6) / 1e6))].sort((a, b) => a - b);
    for (let k = 1; k < ts.length; k++) {
      const t0 = ts[k - 1];
      const t1 = ts[k];
      if (t1 - t0 < 1e-4) continue;
      const p0: PlanPoint = [s.a[0] + (s.b[0] - s.a[0]) * t0, s.a[1] + (s.b[1] - s.a[1]) * t0];
      const p1: PlanPoint = [s.a[0] + (s.b[0] - s.a[0]) * t1, s.a[1] + (s.b[1] - s.a[1]) * t1];
      if (dist(p0, p1) < 0.03) continue;
      const u = findOrAddNode(p0);
      const v = findOrAddNode(p1);
      if (u === v) continue;
      adj.get(u)!.add(v);
      adj.get(v)!.add(u);
    }
  }

  // 4. Peel dangling dead-end walls (degree < 2) so partial walls never break closed shells
  const queue: number[] = [];
  for (const [u, ns] of adj) {
    if (ns.size < 2) queue.push(u);
  }
  while (queue.length) {
    const u = queue.pop()!;
    const ns = adj.get(u);
    if (!ns || ns.size >= 2) continue;
    for (const v of ns) {
      const vn = adj.get(v);
      if (vn) {
        vn.delete(u);
        if (vn.size < 2) queue.push(v);
      }
    }
    adj.delete(u);
  }

  if (adj.size < 3) {
    return { outerLoop: null, outerAreaM2: 0, roomFaces: [] };
  }

  // 5. Sort outgoing half-edges counter-clockwise by polar angle around each vertex
  const order = new Map<number, number[]>();
  for (const [u, ns] of adj) {
    const pu = nodes[u];
    const sorted = [...ns].sort((a, b) => {
      const pa = nodes[a];
      const pb = nodes[b];
      return Math.atan2(pa[1] - pu[1], pa[0] - pu[0]) - Math.atan2(pb[1] - pu[1], pb[0] - pu[0]);
    });
    order.set(u, sorted);
  }

  // 6. Walk all minimal planar half-edge cycles.
  // In standard planar DCEL: turning immediately clockwise (index k - 1 in CCW order)
  // around each vertex traces:
  //   - Positive signed area (> 0): bounded interior room faces!
  //   - Negative signed area (< 0): unbounded outer face(s) — the largest |area| is the outer building perimeter!
  const visited = new Set<string>();
  const interiorFaces: EnclosedRoomFace[] = [];
  let bestOuter: { pts: PlanPoint[]; areaM2: number } | null = null;

  const maxSteps = Math.max(20, adj.size * 6);
  for (const [u, ns] of order) {
    for (const v of ns) {
      const startKey = `${u}>${v}`;
      if (visited.has(startKey)) continue;
      let a = u;
      let b = v;
      const ringIds: number[] = [];
      let closed = false;
      for (let step = 0; step < maxSteps; step++) {
        const key = `${a}>${b}`;
        if (visited.has(key)) {
          closed = a === u && b === v;
          break;
        }
        visited.add(key);
        ringIds.push(a);
        const nextList = order.get(b);
        if (!nextList || nextList.length === 0) break;
        const idx = nextList.indexOf(a);
        if (idx < 0) break;
        const nextNode = nextList[(idx + nextList.length - 1) % nextList.length];
        a = b;
        b = nextNode;
      }
      if (!closed || ringIds.length < 3) continue;
      // A room with a smaller room joined to it by one wall or one corner passes that vertex twice: take the
      // walk apart into simple loops, the largest being the room itself and the others standing inside it.
      const loops: PlanPoint[][] = [];
      const trail: number[] = [];
      for (const id of [...ringIds, ringIds[0]]) {
        const seen = trail.indexOf(id);
        if (seen >= 0) {
          const loop = trail.splice(seen);
          if (loop.length >= 3) loops.push(loop.map(k => nodes[k]));
        }
        trail.push(id);
      }
      if (!loops.length) continue;
      const loopAreas = loops.map(signedArea);
      const main = loopAreas.reduce((m, v, k) => (Math.abs(v) > Math.abs(loopAreas[m]) ? k : m), 0);
      const rawPoly = loops[main];
      const sa = loopAreas[main];
      const insideM2 = loopAreas.reduce((sum, v) => (v * sa < 0 ? sum + Math.abs(v) : sum), 0);
      const absArea = Math.abs(sa);
      if (!Number.isFinite(absArea) || absArea < 0.15) continue;

      if (sa < 0) {
        // Unbounded outer boundary (reverse to CCW so outlineArea + shell normals match starterHouse!)
        const ccw = simplifyCollinear([...rawPoly].reverse());
        const validA = outlineArea(ccw);
        if (validA !== null && (!bestOuter || validA > bestOuter.areaM2)) {
          bestOuter = { pts: ccw, areaM2: validA };
        }
      } else {
        // Two walls meeting a few centimetres out of line leave an edge too short to be an outline: close it up.
        const clean = simplifyCollinear(withoutShortEdges(simplifyCollinear(rawPoly)));
        const validA = outlineArea(clean);
        if (validA !== null && validA >= 0.15) {
          const xs = clean.map(p => p[0]);
          const zs = clean.map(p => p[1]);
          interiorFaces.push({
            polygon: clean,
            areaM2: validA - insideM2 >= 0.15 ? validA - insideM2 : validA,
            centroid: polygonCentroid(clean),
            minX: Math.min(...xs),
            maxX: Math.max(...xs),
            minZ: Math.min(...zs),
            maxZ: Math.max(...zs),
          });
        }
      }
    }
  }

  // Deterministic ordering of room faces by centroid (Z then X)
  interiorFaces.sort((a, b) => a.centroid[1] - b.centroid[1] || a.centroid[0] - b.centroid[0]);

  const result: WallGraphTopology = {
    outerLoop: bestOuter?.pts ?? null,
    outerAreaM2: bestOuter?.areaM2 ?? 0,
    roomFaces: interiorFaces,
  };
  if (_TOPOLOGY_CACHE.size >= _TOPOLOGY_CACHE_MAX) {
    const oldest = _TOPOLOGY_CACHE.keys().next().value;
    if (oldest !== undefined) _TOPOLOGY_CACHE.delete(oldest);
  }
  _TOPOLOGY_CACHE.set(fp, result);
  return result;
}

/** Synthesize temporary exterior PlacedWall segments along an outer loop so
 * connectedDraftShell can generate concrete slab + roof seamlessly even when
 * the live wall network has T-junctions, extensions, or multi-room partitions. */
export function wallsFromOuterLoop(
  outerLoop: readonly PlanPoint[],
  sourceWalls: readonly PlacedWall[],
): PlacedWall[] {
  if (outerLoop.length < 3 || !sourceWalls.length) return [];
  const ref = sourceWalls[0];
  const maxHeight = Math.max(...sourceWalls.map(w => Math.max(w.heightM, w.endHeightM ?? w.heightM)));
  return outerLoop.map((a, i) => {
    const b = outerLoop[(i + 1) % outerLoop.length];
    return {
      proposalId: `auto-shell-edge-${i}`,
      scopeKey: ref.scopeKey,
      levelId: ref.levelId,
      start: [a[0], a[1]],
      end: [b[0], b[1]],
      heightM: maxHeight,
      openings: [],
      assembly: { profile: "external-timber", thicknessMm: 140, exteriorSide: "right", sourceRole: "exterior" },
    };
  });
}

function bboxOverlapRatio(
  a: { minX: number; maxX: number; minZ: number; maxZ: number },
  b: { minX: number; maxX: number; minZ: number; maxZ: number },
): number {
  const ox = Math.max(0, Math.min(a.maxX, b.maxX) - Math.max(a.minX, b.minX));
  const oz = Math.max(0, Math.min(a.maxZ, b.maxZ) - Math.max(a.minZ, b.minZ));
  const inter = ox * oz;
  const minA = Math.min((a.maxX - a.minX) * (a.maxZ - a.minZ), (b.maxX - b.minX) * (b.maxZ - b.minZ));
  return minA > 1e-6 ? inter / minA : 0;
}

/** Synchronize room ceilings & floor finishes on a level to match the live
 * enclosed wall loops whenever walls are added, moved, stretched, or deleted.
 *
 * - Preserves existing room ceiling IDs, heights, raked/vaulted profiles,
 *   features (bulkheads/coffers) & previewFloorFinish via spatial overlap.
 * - Automatically extends/reshapes matched room ceilings to hug moved walls.
 * - Automatically creates ceilings for newly enclosed rooms (e.g. building
 *   from scratch or adding an extension wing).
 */
export function syncAutoRoomCeilingsToWalls(
  nextWalls: readonly PlacedWall[],
  existingCeilings: readonly CeilingDraft[],
  scopeKey: string,
  levelId: string,
  defaultHeightM: number,
  options?: { createMissingRooms?: boolean },
): CeilingDraft[] {
  const createMissingRooms = options?.createMissingRooms ?? true;
  const topo = extractWallGraphTopology(nextWalls, levelId, scopeKey);
  if (!topo.roomFaces.length) return [...existingCeilings];

  const otherCeilings = existingCeilings.filter(c => c.scopeKey !== scopeKey || c.levelId !== levelId);
  const levelCeilings = existingCeilings.filter(c => c.scopeKey === scopeKey && c.levelId === levelId);

  const usedExisting = new Set<string>();
  const synced: CeilingDraft[] = [];

  for (const face of topo.roomFaces) {
    // Find best matching existing ceiling on this level by centroid containment + bbox overlap
    let bestMatch: CeilingDraft | null = null;
    let bestScore = -1;
    for (const c of levelCeilings) {
      if (usedExisting.has(c.proposalId)) continue;
      const cMinX = Math.min(c.start[0], c.end[0]);
      const cMaxX = Math.max(c.start[0], c.end[0]);
      const cMinZ = Math.min(c.start[1], c.end[1]);
      const cMaxZ = Math.max(c.start[1], c.end[1]);
      const cPoly: PlanPoint[] = c.polygon ?? [
        [cMinX, cMinZ],
        [cMaxX, cMinZ],
        [cMaxX, cMaxZ],
        [cMinX, cMaxZ],
      ];
      const ov = bboxOverlapRatio(face, { minX: cMinX, maxX: cMaxX, minZ: cMinZ, maxZ: cMaxZ });
      const cCenter = polygonCentroid(cPoly);
      const contains = pointInPolygon(cCenter, face.polygon) || pointInPolygon(face.centroid, cPoly);
      const score = (contains ? 2.0 : 0.0) + ov;
      if (score > 0.35 && score > bestScore) {
        bestScore = score;
        bestMatch = c;
      }
    }

    const start: PlanPoint = [face.minX, face.minZ];
    const end: PlanPoint = [face.maxX, face.maxZ];
    const isRect =
      face.polygon.length === 4 &&
      face.polygon.every(
        p =>
          (Math.abs(p[0] - face.minX) <= 0.01 || Math.abs(p[0] - face.maxX) <= 0.01) &&
          (Math.abs(p[1] - face.minZ) <= 0.01 || Math.abs(p[1] - face.maxZ) <= 0.01),
      );

    if (bestMatch) {
      usedExisting.add(bestMatch.proposalId);
      synced.push({
        ...bestMatch,
        start,
        end,
        polygon: isRect && !bestMatch.polygon ? undefined : face.polygon,
      });
    } else if (createMissingRooms) {
      // Newly closed room (built from scratch or extension wing!) -> auto-generate ceiling + floor!
      synced.push({
        proposalId: newPlacementId("auto-room-ceiling"),
        scopeKey,
        levelId,
        start,
        end,
        heightM: Math.max(2.0, Math.min(6.0, defaultHeightM)),
        ...(isRect ? {} : { polygon: face.polygon }),
      });
    }
  }

  // Keep any standalone manually placed ceiling that sits completely outside the outer loop
  for (const c of levelCeilings) {
    if (usedExisting.has(c.proposalId)) continue;
    const cCenter: PlanPoint = [(c.start[0] + c.end[0]) / 2, (c.start[1] + c.end[1]) / 2];
    if (topo.outerLoop && !pointInPolygon(cCenter, topo.outerLoop)) {
      synced.push(c);
    }
  }

  return [...otherCeilings, ...synced];
}
