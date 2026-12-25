import type {PlanPoint,PlacedWall} from "./buildPlacement.ts";
import {outlineArea,localOutline} from "./localOutline.ts";
import {isExteriorBoundaryWall} from "./wallProfiles.ts";
import {roomFloorVertices} from "./roomFloorRegions.ts";
import {ShapeUtils,Vector2} from "three";
import {getCatalogueItem} from "./itemCatalogue.ts";
export type FloorFinishRegion={id:string;scopeKey:string;levelId:string;polygon:PlanPoint[];itemId:string;rateM2:number;wastePct:number};
type Vertex=[number,number,number];
export function regionTriangles(points:PlanPoint[]):Vertex[]{
 return ShapeUtils.triangulateShape(points.map(p=>new Vector2(...p)),[]).flatMap(t=>t.map(i=>[points[i][0],.002,points[i][1]] as Vertex));
}
export function triangleArea(v:readonly Vertex[]){
 let area=0;for(let i=0;i+2<v.length;i+=3){const [a,b,c]=v.slice(i,i+3);area+=Math.abs((b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]))/2;}return area;
}
export function finishVertices(top:readonly Vertex[],r:FloorFinishRegion){
 return roomFloorVertices(top,{proposalId:r.id,scopeKey:r.scopeKey,levelId:r.levelId,start:r.polygon[0],end:r.polygon[1],heightM:0,polygon:r.polygon});
}
export function validFloorFinishRegions(regions:readonly FloorFinishRegion[],walls:readonly PlacedWall[],scope?:string){
 if(regions.length>128||new Set(regions.map(r=>r.id)).size!==regions.length)return false;
 for(let i=0;i<regions.length;i++){
  const r=regions[i],item=getCatalogueItem(r.itemId);
  if(!r.id||r.id.length>128||typeof r.scopeKey!=="string"||typeof r.levelId!=="string"||scope!==undefined&&r.scopeKey!==scope||item?.group!=="floors"||item.visual.kind!=="surface"||!Array.isArray(r.polygon)||r.polygon.length<3||r.polygon.length>128||r.polygon.some(p=>!Array.isArray(p)||p.length!==2||p.some(n=>!Number.isFinite(n)||Math.abs(n)>10000))||!Number.isFinite(r.rateM2)||r.rateM2<0||r.rateM2>100000||!Number.isFinite(r.wastePct)||r.wastePct<0||r.wastePct>100)return false;
  const area=outlineArea(r.polygon);if(area===null||area<.0025)return false;
  const local=walls.filter(w=>w.scopeKey===r.scopeKey&&w.levelId===r.levelId),external=local.filter(isExteriorBoundaryWall),ring=localOutline(external.length?external:local);
  if(!ring||Math.abs(triangleArea(finishVertices(regionTriangles(ring.points),r))-area)>1e-6)return false;
  for(const prior of regions.slice(0,i))if(prior.scopeKey===r.scopeKey&&prior.levelId===r.levelId&&triangleArea(finishVertices(regionTriangles(prior.polygon),r))>1e-6)return false;
 }
 return true;
}
export function floorFinishTotals(regions:readonly FloorFinishRegion[]){
 return regions.map(r=>{const areaM2=outlineArea(r.polygon)??0,orderM2=areaM2*(1+r.wastePct/100);return {id:r.id,areaM2,orderM2,cost:orderM2*r.rateM2};});
}

function pointInRing(pt: PlanPoint, ring: readonly PlanPoint[]): boolean {
 let inside = false;
 for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
  const [xi, zi] = ring[i], [xj, zj] = ring[j];
  const intersect = (zi > pt[1]) !== (zj > pt[1]) &&
   pt[0] < ((xj - xi) * (pt[1] - zi)) / (zj - zi + 1e-12) + xi;
  if (intersect) inside = !inside;
 }
 return inside;
}

function closestPointOnSegment(pt: PlanPoint, a: PlanPoint, b: PlanPoint): { point: PlanPoint; dist: number; nx: number; nz: number } {
 const dx = b[0] - a[0], dz = b[1] - a[1], lenSq = dx * dx + dz * dz;
 const t = lenSq > 1e-12 ? Math.max(0, Math.min(1, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dz) / lenSq)) : 0;
 const cx = a[0] + dx * t, cz = a[1] + dz * t;
 const len = Math.hypot(dx, dz) || 1;
 return { point: [cx, cz], dist: Math.hypot(pt[0] - cx, pt[1] - cz), nx: -dz / len, nz: dx / len };
}

function ringCentroid(ring: readonly PlanPoint[]): PlanPoint {
 if (!ring.length) return [0, 0];
 let sx = 0, sz = 0;
 for (const p of ring) { sx += p[0]; sz += p[1]; }
 return [sx / ring.length, sz / ring.length];
}

function minDistToRing(pt: PlanPoint, ring: readonly PlanPoint[]): number {
 let best = closestPointOnSegment(pt, ring[ring.length - 1], ring[0]).dist;
 for (let i = 1; i < ring.length; i++) {
  const d = closestPointOnSegment(pt, ring[i - 1], ring[i]).dist;
  if (d < best) best = d;
 }
 return best;
}

function pushPointInsideRing(pt: PlanPoint, ring: readonly PlanPoint[], insetM: number): PlanPoint {
 if (ring.length < 3) return pt;
 let best = closestPointOnSegment(pt, ring[ring.length - 1], ring[0]);
 for (let i = 1; i < ring.length; i++) {
  const c = closestPointOnSegment(pt, ring[i - 1], ring[i]);
  if (c.dist < best.dist) best = c;
 }
 const insideNow = pointInRing(pt, ring);
 if (insideNow && best.dist >= insetM) return pt;
 // Try perpendiculars from the nearest boundary edge, requiring strict interior clearance (>= half inset).
 for (const scale of [insetM, insetM * 0.5, 0.004]) {
  for (const sign of [1, -1]) {
   const cand: PlanPoint = [
    Math.round((best.point[0] + best.nx * sign * scale) * 1000) / 1000,
    Math.round((best.point[1] + best.nz * sign * scale) * 1000) / 1000,
   ];
   if (pointInRing(cand, ring) && minDistToRing(cand, ring) >= scale * 0.5) return cand;
  }
 }
 // Corner fallback: nudge diagonally inward toward ring centroid (clears both adjacent edges at 90° corners).
 const c = ringCentroid(ring);
 const vx = c[0] - best.point[0], vz = c[1] - best.point[1], vlen = Math.hypot(vx, vz) || 1;
 for (const scale of [insetM * 1.5, insetM * 2.5, 0.05]) {
  const cand: PlanPoint = [
   Math.round((best.point[0] + (vx / vlen) * scale) * 1000) / 1000,
   Math.round((best.point[1] + (vz / vlen) * scale) * 1000) / 1000,
  ];
  if (pointInRing(cand, ring) && minDistToRing(cand, ring) >= 0.003) return cand;
 }
 return best.point;
}

/** Return the inset house interior boundary ring for 2D floor-marker snapping & whole-floor fill. */
export function houseBoundaryPolygon(
 walls: readonly PlacedWall[],
 scopeKey: string,
 levelId: string,
 insetM = 0.015,
): PlanPoint[] {
 const local = walls.filter(w => w.scopeKey === scopeKey && w.levelId === levelId);
 const external = local.filter(isExteriorBoundaryWall);
 const ring = localOutline(external.length ? external : local);
 if (!ring || ring.points.length < 3) return [];
 return ring.points.map(p => pushPointInsideRing(p, ring.points, insetM));
}

/** Snap a clicked 2D/3D floor marker to nearby wall corners/edges and guarantee it stays strictly inside the boundary (and outside existing floor regions). */
export function snapPointInsideBoundary(
 rawPoint: PlanPoint,
 walls: readonly PlacedWall[],
 scopeKey: string,
 levelId: string,
 existingRegions: readonly FloorFinishRegion[] = [],
 insetM = 0.015,
): PlanPoint {
 const local = walls.filter(w => w.scopeKey === scopeKey && w.levelId === levelId);
 const external = local.filter(isExteriorBoundaryWall);
 const ring = localOutline(external.length ? external : local);
 let snapped: PlanPoint = [Math.round(rawPoint[0] * 1000) / 1000, Math.round(rawPoint[1] * 1000) / 1000];

 // 1. Snap to nearest wall endpoint within 240mm
 let bestCornerDist = 0.24;
 for (const w of local) {
  for (const ep of [w.start, w.end]) {
   const d = Math.hypot(ep[0] - rawPoint[0], ep[1] - rawPoint[1]);
   if (d < bestCornerDist) {
    bestCornerDist = d;
    snapped = [ep[0], ep[1]];
   }
  }
 }
 // 2. Otherwise snap to nearest wall line within 150mm
 if (bestCornerDist >= 0.24) {
  let bestWallDist = 0.15;
  for (const w of local) {
   const c = closestPointOnSegment(rawPoint, w.start, w.end);
   if (c.dist < bestWallDist) {
    bestWallDist = c.dist;
    snapped = [Math.round(c.point[0] * 1000) / 1000, Math.round(c.point[1] * 1000) / 1000];
   }
  }
 }

 // 3. Clamp/nudge strictly inside exterior boundary ring so markers never cross over
 if (ring && ring.points.length >= 3) {
  snapped = pushPointInsideRing(snapped, ring.points, insetM);
 }

 // 4. If point landed strictly inside an already-placed floor region, snap it cleanly to that region's outer edge
 for (const reg of existingRegions) {
  if (reg.scopeKey !== scopeKey || reg.levelId !== levelId || reg.polygon.length < 3) continue;
  if (!pointInRing(snapped, reg.polygon)) continue;
  let best = closestPointOnSegment(snapped, reg.polygon[reg.polygon.length - 1], reg.polygon[0]);
  for (let i = 1; i < reg.polygon.length; i++) {
   const c = closestPointOnSegment(snapped, reg.polygon[i - 1], reg.polygon[i]);
   if (c.dist < best.dist) best = c;
  }
  for (const sign of [1, -1]) {
   const cand: PlanPoint = [
    Math.round((best.point[0] + best.nx * sign * 0.006) * 1000) / 1000,
    Math.round((best.point[1] + best.nz * sign * 0.006) * 1000) / 1000,
   ];
   if (!pointInRing(cand, reg.polygon) && (!ring || pointInRing(cand, ring.points))) {
    snapped = cand;
    break;
   }
  }
 }

 return snapped;
}
