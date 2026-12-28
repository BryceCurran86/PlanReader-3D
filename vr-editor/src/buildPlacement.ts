import {openingsClash} from "./openingOverlap.ts";
import {validFloorFinishRegions} from "./floorFinishRegions.ts";
import {ceilingProfileOffset,validCeilingFeatures} from "./ceilingFeatures.ts";
import type {CeilingFeature,CeilingProfile} from "./ceilingFeatures.ts";
import {validLocalDoorMechanisms} from "./localDoorMotion.ts";
import type { DoorHardwareFinish, DoorMechanism, WallAdditionOpening, WallAdditionSketch } from "./wallAdditionProtocol.ts";
import { exactDraftOpening, exactDraftWall } from "./vrDraftGeometry.ts";
import type { ExactWallField, OpeningField } from "./vrDraftGeometry.ts";
import { editConnectedOutline,outlineArea,localOutline,outlineBoundary } from "./localOutline.ts";
import {connectedWallEdit,looseWallEdit} from "./connectedWallEdit.ts";
import {carryCeilings,carryPolygons,moveWalls,stretchWall,squareUpWalls} from "./squareWallEdit.ts";
import type {SquareResult,WallEnd} from "./squareWallEdit.ts";
import type { OutlineEdit } from "./localOutline.ts";
import {isWallAssembly,wallAssembly} from "./wallProfiles.ts";
import type {WallAssembly} from "./wallProfiles.ts";
import {extractWallGraphTopology,syncAutoRoomCeilingsToWalls} from "./wallGraphTopology.ts";

export const BUILD_TOOLS = [
  { id: "wall", label: "Wall" },
  { id: "door", label: "Door" },
  { id: "frame", label: "Frame" },
  { id: "window", label: "Window" },
  { id: "ceiling", label: "Rectangular ceiling" },
  { id: "ceiling-polygon", label: "Point-by-point ceiling" },
  { id: "move", label: "Move" },
  { id: "stretch", label: "Stretch" },
  { id: "opening-move", label: "Slide opening" },
] as const;
export type BuildTool = typeof BUILD_TOOLS[number]["id"];
export type PlanPoint = [number, number];
export type BuildSizes = { wallHeightM: number; widthM: number; heightM: number; ceilingHeightM?: number; windowWidthM?: number; windowHeightM?: number; windowSillM?: number; wallAssembly?:WallAssembly };
export const STARTING_SIZES: BuildSizes = { wallHeightM: 2.4, widthM: 0.9, heightM: 2.1, ceilingHeightM: 2.4,
  windowWidthM: 1.2, windowHeightM: 1.05, windowSillM: 0.9 };
export const MAX_DRAFT_WALLS = 500;
export const MAX_POLYGON_VERTICES = 128;

export type PlacedWall = WallAdditionSketch & { openings: WallAdditionOpening[]; assembly?:WallAssembly; floorDropM?:number; groupId?:string; splitFrom?:string };
export type WallVisual = WallAdditionSketch & { openings?: WallAdditionOpening[]; assembly?:WallAssembly; floorDropM?:number; groupId?:string; splitFrom?:string };
/** A square edit: slide whole walls sideways, or pull one end in or out. */
export type SquareMove={kind:"move";ids:string[];delta:PlanPoint}|{kind:"stretch";id:string;end:WallEnd;distanceM:number;whole?:boolean};
export type CeilingDraft = {
  proposalId: string; scopeKey: string; levelId: string;
  start: PlanPoint; end: PlanPoint; heightM: number; floorDropM?:number; polygon?:PlanPoint[]; features?:CeilingFeature[]; profile?:CeilingProfile; junction?:"cove"|"square-set"|"shadowline"; previewFloorFinish?:import("./sourceRoomAppearance.ts").RoomFinishHint;
};
type DraftGeometry = { floorFinishRegions?:import("./floorFinishRegions.ts").FloorFinishRegion[]; walls: PlacedWall[]; ceilings: CeilingDraft[]; designStoreys?:import("./designStoreys.ts").DesignStorey[] };
type StartPoint = { levelId: string; point: PlanPoint };
export type BuildState = DraftGeometry & {
  tool: BuildTool | null;
  start: StartPoint | null;
  ceilingPoints?:{levelId:string;points:PlanPoint[]};
  history: DraftGeometry[];
  future?: DraftGeometry[];
};
export const EMPTY_BUILD: BuildState = { tool: null, start: null, walls: [], ceilings: [], history: [] };
export type BuildHit =
  | { kind: "wall" | "ceiling" | "ceiling-polygon"; levelId: string; point: PlanPoint; precisionSource?:boolean }
  | { kind: "opening"; levelId: string; proposalId: string; point: PlanPoint };
export type BuildAction =
  | {kind:"floor-finish-region";region:import("./floorFinishRegions.ts").FloorFinishRegion}
  | {kind:"remove-floor-finish-region";id:string}
  | { kind: "tool"; tool: BuildTool }
  | { kind: "done" | "undo" | "redo" }
  | { kind: "place"; hit: BuildHit; id: string }
  | { kind: "saved"; proposalId: string }
  | { kind: "adjust"; previous: PlacedWall; wall: PlacedWall; connected?: boolean; allowTJunctions?: boolean; square?: SquareMove }
  | { kind: "square-edit"; square: SquareMove }
  | { kind: "square-up"; proposalIds?: string[] }
  | { kind: "group-walls"; proposalIds: string[]; groupId: string | null }
  | { kind: "rotate-local-wall"; previous: PlacedWall; angleDeg:number; pivot:WallRotationPivot; relative?:boolean; connected?:boolean }
  | {kind:"reshape-ceiling";proposalId:string;polygon:PlanPoint[]}
  | { kind: "adjust-ceiling"; previous: CeilingDraft; ceiling: CeilingDraft }
  | { kind: "drag"; from: PlanPoint; to: PlanPoint; id: string; levelId: string;
      precisionSource?:boolean }
  | { kind: "set-wall-assembly"; proposalId:string; assembly:WallAssembly }
  | { kind: "edit-local-outline"; expected: string; edit: OutlineEdit }
  | { kind: "group-local-walls"; proposalIds: string[]; operation: "translate" | "rotate" | "delete" | "duplicate" | "height"; delta?: PlanPoint; copyIds?: string[]; heightMm?: number }
  | {kind:"split-local-wall";proposalId:string;newId:string;offsetM:number}
  | { kind: "delete-local-wall"; proposalId: string }
  | { kind: "duplicate-local-wall"; proposalId: string; id: string }
  | { kind: "exact-local-wall"; proposalId: string; field: ExactWallField; valueMm: number }
  | {kind:"set-opening-covering";proposalId:string;openingId:string;part:import("./wallAdditionProtocol.ts").OpeningFinishPart;material:import("./wallAdditionProtocol.ts").OpeningCovering}
  | {kind:"set-opening-trim";proposalId:string;openingId:string;part:"jamb-left"|"jamb-right"|"architrave-left"|"architrave-right";color:number}
  | {kind:"set-opening-finish";proposalId:string;openingId:string;frameColor?:number;glassFinish?:"clear"|"tinted"|"frosted"}
  | {kind:"group-door-resize";doors:{proposalId:string;openingId:string}[];field:"widthM"|"heightM";deltaMm:number}
  | {kind:"group-door-finish";doors:{proposalId:string;openingId:string}[];frameColor?:number;finish?:DoorHardwareFinish}
  | {kind:"set-door-hardware";proposalId:string;openingId:string;finish:DoorHardwareFinish}
  /** Hinge on the other jamb, or open to the other side of the wall. */
  | { kind: "flip-door"; proposalId:string; openingId:string; flip:"hinge"|"side" }
  | { kind: "set-door-mechanism"; proposalId:string; openingId:string; mechanism:DoorMechanism }
  | { kind: "exact-local-opening"; proposalId: string; openingId: string;
      field: OpeningField; valueMm: number }
  | { kind: "add-room-box"; walls: PlacedWall[] }
  | { kind: "sync-auto-ceilings" }
  | { kind: "batch-wall-height"; heightM: number }
  | {
      kind: "batch-room-properties";
      ceilingIds: string[];
      allRooms?: boolean;
      floorFinish?: import("./sourceRoomAppearance.ts").RoomFinishHint;
      ceilingHeightM?: number;
      junction?: "cove" | "square-set" | "shadowline";
      syncWallHeights?: boolean;
    };

const EPSILON = 0.000001;
const HOST_TOLERANCE_M = 0.22;
const snap = (value: number) => Math.round(value * 20) / 20;

export function newPlacementId(kind: string) {
  const id = Array.from(crypto.getRandomValues(new Uint8Array(16)),
    byte => byte.toString(16).padStart(2, "0")).join("");
  return kind + "-" + id;
}

export function planLength(start: PlanPoint, end: PlanPoint) {
  return Math.hypot(end[0] - start[0], end[1] - start[1]);
}

export function wallGrossFaceArea(wall: WallAdditionSketch) {
  return planLength(wall.start, wall.end) * (wall.heightM + (wall.endHeightM ?? wall.heightM)) / 2;
}

export function validWallLength(length: number) {
  return length >= 0.05 - EPSILON && length <= 200;
}

export function projectOnWall(wall: WallAdditionSketch, point: PlanPoint) {
  const length = planLength(wall.start, wall.end);
  const dx = (wall.end[0] - wall.start[0]) / length;
  const dz = (wall.end[1] - wall.start[1]) / length;
  const x = point[0] - wall.start[0], z = point[1] - wall.start[1];
  return { offset: x * dx + z * dz, distance: Math.abs(x * dz - z * dx), length };
}

export function nearWall({ offset, distance, length }: ReturnType<typeof projectOnWall>) {
  return offset >= -HOST_TOLERANCE_M && offset <= length + HOST_TOLERANCE_M &&
    distance <= HOST_TOLERANCE_M;
}

export function wallHeightAt(wall:WallAdditionSketch,offset:number){
 const len=planLength(wall.start,wall.end);
 return wall.heightM+((wall.endHeightM??wall.heightM)-wall.heightM)*Math.max(0,Math.min(1,offset/Math.max(len,1e-9)));
}
export function openingFits(wall: WallAdditionSketch, opening: WallAdditionOpening): boolean {
  const { offsetM, widthM, heightM, sillHeightM } = opening;
  return [offsetM, widthM, heightM, sillHeightM].every(Number.isFinite) &&
    offsetM >= 0 && widthM > 0 && heightM > 0 && sillHeightM >= 0 &&
    offsetM + widthM <= planLength(wall.start, wall.end) + EPSILON &&
    sillHeightM + heightM <= Math.min(wallHeightAt(wall,offsetM),wallHeightAt(wall,offsetM+widthM)) + EPSILON;
}

export function aimOpening(
  wall: PlacedWall, point: PlanPoint, tool: "door" | "frame" | "window", sizes: BuildSizes,
  openingId = "placement-preview",
) {
  const projection = projectOnWall(wall, point);
  if (!nearWall(projection)) return null;
  const { offset, length } = projection;
  const widthM = tool === "window" ? sizes.windowWidthM ?? STARTING_SIZES.windowWidthM! : sizes.widthM;
  const heightM = tool === "window" ? sizes.windowHeightM ?? STARTING_SIZES.windowHeightM! : sizes.heightM;
  const sillHeightM = tool === "window" ? sizes.windowSillM ?? STARTING_SIZES.windowSillM! : 0;
  const opening: WallAdditionOpening = {
    openingId,
    offsetM: Math.min(Math.max(snap(offset - widthM / 2), 0), length - widthM),
    widthM, heightM, sillHeightM, openingKind: tool === "frame" ? "passage" : tool,
  };
  if (!openingFits(wall, opening)) return { opening, error: "Opening is larger than this wall." };
  if (wall.openings.length >= 100) return { opening, error: "This draft has 100 openings." };
  if (wall.openings.some(other => openingsClash(other, opening, EPSILON))) return { opening, error: "That position overlaps another opening." };
  return { opening, error: null };
}

export function activeStart(state: BuildState, levelId: string | null) {
  return state.start && state.start.levelId === levelId ? state.start.point : null;
}

export function millimetrePoint(point: PlanPoint): PlanPoint | null {
  return point.every(v => Number.isFinite(v) && Math.abs(v) <= 10000)
    ? [Math.round(point[0]*1000)/1000,Math.round(point[1]*1000)/1000]
    : null;
}
export function snappedPoint(point: PlanPoint): PlanPoint | null {
  const bounded = millimetrePoint(point);
  return bounded ? [snap(bounded[0]),snap(bounded[1])] : null;
}

// Magnetic alignment is strictly for LOCAL draft wall placement. It does not
// alter source/verified geometry or override any source authority checks.
export type DraftWallSnap = { point: PlanPoint; kind: "corner" | "straight" | "grid" | "verified" | "wall-face";
  witness?: string };
export type WallAxis = "auto" | "free" | "horizontal" | "vertical";
export type WallSnapOptions = { magnetic?:boolean; magneticDistanceM?:number; preferredDraftId?:string|null; square?:boolean; wholeSide?:boolean; wallSegments?:readonly {start:PlanPoint;end:PlanPoint;objectId:string}[]; gridM?: 0.05 | 0.1 | 0.25; axis?: WallAxis;
  verifiedAnchors?: readonly {point: PlanPoint; objectId: string}[] };
export function snapDraftWallPoint(
  state: Pick<BuildState, "walls">,
  levelId: string,
  raw: PlanPoint,
  anchor: PlanPoint | null = null,
  options: WallSnapOptions = {},
): DraftWallSnap | null {
  if (!snappedPoint(raw)) return null;
  const step = options.gridM ?? 0.05;
  const radius=typeof options.magneticDistanceM==="number"&&Number.isFinite(options.magneticDistanceM)?Math.max(.025,Math.min(.35,options.magneticDistanceM)):.22;
  const scale=radius/.22;
  const gridRound = (value: number) => Math.round(Math.round(value / step) * step * 100) / 100;
  const grid: PlanPoint = [gridRound(raw[0]), gridRound(raw[1])];
  if(options.magnetic===false)return {point:anchor&&options.axis==="horizontal"?[grid[0],anchor[1]]:anchor&&options.axis==="vertical"?[anchor[0],grid[1]]:grid,kind:"grid"};
  let nearest: { point: PlanPoint; distance: number } | null = null;
  // Prefer exact junctions over ambiguous coordinate alignment.
  for (const wall of state.walls) {
    if (wall.levelId !== levelId) continue;
    for (const endpoint of [wall.start, wall.end]) {
      const distance = planLength(raw, endpoint);
      const axis = options.axis ?? "auto";
      const axisAligned = !anchor || axis === "auto" || axis === "free" ||
        (axis === "horizontal" && Math.abs(endpoint[1] - anchor[1]) <= 0.001) ||
        (axis === "vertical" && Math.abs(endpoint[0] - anchor[0]) <= 0.001);
      if (axisAligned && distance <= 0.20*scale && (!nearest || distance < nearest.distance)) {
        nearest = { point: endpoint, distance };
      }
    }
  }
  if (nearest) return { point: [...nearest.point], kind: "corner" };
  // Read-only, already verified source endpoints may GUIDE local preview placement.
  // They are never promoted into source geometry or pricing authority.
  const candidates = (options.verifiedAnchors ?? []).filter(candidate =>
    candidate.objectId && candidate.point.length === 2 &&
    candidate.point.every(v => Number.isFinite(v) && Math.abs(v) <= 10000) &&
    planLength(raw, candidate.point) <= 0.20*scale &&
    (!anchor || options.axis !== "horizontal" ||
      Math.abs(candidate.point[1] - anchor[1]) <= 0.001) &&
    (!anchor || options.axis !== "vertical" ||
      Math.abs(candidate.point[0] - anchor[0]) <= 0.001))
    .sort((a,b) => planLength(raw,a.point)-planLength(raw,b.point) ||
      a.objectId.localeCompare(b.objectId));
  const best = candidates[0];
  // Do not choose arbitrarily between two distinct source endpoints
  // when both are equidistant from the user's hand.
  const second = candidates.find(candidate =>
    !best || planLength(candidate.point,best.point) > 0.001);
  if (best && (!second ||
      planLength(raw,second.point) - planLength(raw,best.point) > 0.005)) {
    return { point: [...best.point], kind: "verified", witness: best.objectId };
  }
  // Snap to any point along a nearby wall, not just its endpoints.
  const segments=[...state.walls.filter(w=>w.levelId===levelId).map(w=>({start:w.start,end:w.end,objectId:w.proposalId})),...(options.wallSegments??[])];
  const along=segments.flatMap(s=>{
    const dx=s.end[0]-s.start[0],dz=s.end[1]-s.start[1],length2=dx*dx+dz*dz;
    if(length2<.0025)return [];
    const t=Math.max(0,Math.min(1,((raw[0]-s.start[0])*dx+(raw[1]-s.start[1])*dz)/length2));
    const p:PlanPoint=[s.start[0]+dx*t,s.start[1]+dz*t];
    if(anchor&&options.axis==="horizontal"&&Math.abs(p[1]-anchor[1])>.001)return [];
    if(anchor&&options.axis==="vertical"&&Math.abs(p[0]-anchor[0])>.001)return [];
    if(anchor&&planLength(anchor,p)<.05)return [];
    return [{point:p,distance:planLength(raw,p),id:s.objectId}];
  }).filter(s=>s.distance<=radius).sort((a,b)=>a.distance-b.distance||a.id.localeCompare(b.id));
  if(options.magnetic===true&&along.length){
    const point=millimetrePoint(along[0].point);
    if(point)return {point,kind:"wall-face"};
  }
  if (anchor && snappedPoint(anchor)) {
    const dx = raw[0] - anchor[0], dz = raw[1] - anchor[1];
    if (options.axis === "horizontal") return {
      point: [grid[0], anchor[1]], kind: "straight" };
    if (options.axis === "vertical") return {
      point: [anchor[0], grid[1]], kind: "straight" };
    if (options.axis === "free") return { point: grid, kind: "grid" };
    // Orthogonal guide holds when the pointer is close to horizontal/vertical,
    // but not at the origin where accidental zero-length walls are likely.
    if (Math.hypot(dx, dz) > 0.20) {
      if (Math.abs(dx) <= 0.15*scale && Math.abs(dx) <= Math.abs(dz)) {
        return { point: [anchor[0], grid[1]], kind: "straight" };
      }
      if (Math.abs(dz) <= 0.15*scale) {
        return { point: [grid[0], anchor[1]], kind: "straight" };
      }
    }
  }
  return { point: grid, kind: "grid" };
}

export function buildGuide(state: BuildState, levelId: string | null) {
  if (!levelId) return "Choose a source level on the desktop to start building.";
  if (!state.tool) return "Choose Wall or Ceiling, then drag across the plan or pick two points.";
  if (state.tool === "opening-move") return "Point near a local door/window opening, hold trigger and slide it along its host wall.";
  if (state.tool === "move") return "Drag a draft wall or ceiling to move it.";
  if (state.tool === "stretch") return "Drag a wall end or ceiling corner to resize it.";
  if(state.tool==="ceiling-polygon")return `Ceiling outline · ${state.ceilingPoints?.levelId===levelId?state.ceilingPoints.points.length:0} corners. Trigger each corner; return to first to close.`;
  if (state.tool === "ceiling") return activeStart(state, levelId)
    ? "Pick the opposite corner of the ceiling." : "Drag a ceiling rectangle or pick two opposite corners.";
  if (state.tool === "wall") {
    if (state.walls.length >= MAX_DRAFT_WALLS) return "Save a draft or undo a wall to add more.";
    return activeStart(state, levelId) ? "Pick the end of the wall." : "Drag from the wall start or pick two points.";
  }
  if (!state.walls.some(wall => wall.levelId === levelId)) return "Draw a wall first.";
  return state.tool === "door" ? "Point at a draft wall to place a door." :
    state.tool === "window" ? "Point at a draft wall to place a window opening." :
    "Point at a draft wall to place an open frame.";
}

const validHeight = (height: number) => Number.isFinite(height) && height > 0 && height <= 20;

export function validCeiling(start: PlanPoint, end: PlanPoint) {
  const spans = [Math.abs(end[0] - start[0]), Math.abs(end[1] - start[1])];
  return spans.every(span => span >= 0.05 - EPSILON && span <= 200);
}

export function draftShape<T extends CeilingDraft>(
  shape: T, mode: "move" | "stretch", from: PlanPoint, to: PlanPoint, anchor: PlanPoint,
): T | null {
  let start:PlanPoint|null,end:PlanPoint|null;
  if (mode === "stretch") {
    start=anchor;end=snappedPoint(to);
  } else {
    const delta=snappedPoint([to[0]-from[0],to[1]-from[1]]);
    if(!delta)return null;
    // Preserve existing exact geometry; snap the displacement, not each vertex.
    start=millimetrePoint([shape.start[0]+delta[0],shape.start[1]+delta[1]]);
    end=millimetrePoint([shape.end[0]+delta[0],shape.end[1]+delta[1]]);
  }
  if(!start||!end)return null;
  if(!shape.polygon)return {...shape,start,end};
  const oldMin:PlanPoint=[Math.min(shape.start[0],shape.end[0]),Math.min(shape.start[1],shape.end[1])];
  const oldMax:PlanPoint=[Math.max(shape.start[0],shape.end[0]),Math.max(shape.start[1],shape.end[1])];
  const min:PlanPoint=[Math.min(start[0],end[0]),Math.min(start[1],end[1])];
  const max:PlanPoint=[Math.max(start[0],end[0]),Math.max(start[1],end[1])];
  if(!validCeiling(oldMin,oldMax)||!validCeiling(min,max))return null;
  const polygon:PlanPoint[]=[];
  for(const point of shape.polygon){
    const mapped=millimetrePoint([min[0]+(point[0]-oldMin[0])*(max[0]-min[0])/(oldMax[0]-oldMin[0]),min[1]+(point[1]-oldMin[1])*(max[1]-min[1])/(oldMax[1]-oldMin[1])]);
    if(!mapped)return null;
    polygon.push(mapped);
  }
  return outlineArea(polygon)===null?null:{...shape,start:min,end:max,polygon};
}

/** Match only walls wholly on a straight boundary of the selected ceiling.
 * Shared boundary conflicts or incompatible openings reject the transaction. */
export function alignWallToRakedCeiling(wall:PlacedWall,ceiling:CeilingDraft):PlacedWall|null{
 if(wall.scopeKey!==ceiling.scopeKey||wall.levelId!==ceiling.levelId||ceiling.profile?.kind!=="raked")return null;
 const x0=Math.min(ceiling.start[0],ceiling.end[0]),x1=Math.max(ceiling.start[0],ceiling.end[0]),z0=Math.min(ceiling.start[1],ceiling.end[1]),z1=Math.max(ceiling.start[1],ceiling.end[1]);
 const polygon:PlanPoint[]=ceiling.polygon??[[x0,z0],[x1,z0],[x1,z1],[x0,z1]];
 const on=(p:PlanPoint,a:PlanPoint,b:PlanPoint)=>{const dx=b[0]-a[0],dz=b[1]-a[1],l=Math.hypot(dx,dz);if(l<1e-7)return false;const t=((p[0]-a[0])*dx+(p[1]-a[1])*dz)/(l*l);return t>=-1e-6&&t<=1+1e-6&&Math.abs((p[0]-a[0])*dz-(p[1]-a[1])*dx)/l<.001;};
 if(!polygon.some((a,i)=>on(wall.start,a,polygon[(i+1)%polygon.length])&&on(wall.end,a,polygon[(i+1)%polygon.length])))return null;
 return {...wall,heightM:ceiling.heightM+ceilingProfileOffset(ceiling,...wall.start),endHeightM:ceiling.heightM+ceilingProfileOffset(ceiling,...wall.end)};
}
export function validEditedWall(wall: PlacedWall) {
  return validWallLength(planLength(wall.start, wall.end)) && validHeight(wall.heightM) && validHeight(wall.endHeightM??wall.heightM) &&
    wall.openings.every(opening => openingFits(wall, opening)) && validLocalDoorMechanisms(wall);
}

/** Ceiling corners that lie along a wall move as far as the wall does. A ceiling that would fold over itself is left as it was. */
export function ceilingsBesideMovedWall(ceilings:CeilingDraft[],previous:PlacedWall,wall:PlacedWall):CeilingDraft[]{
 const old=planLength(previous.start,previous.end),length=planLength(wall.start,wall.end);if(!(old>.05)||!(length>.05))return ceilings;
 const ux=(previous.end[0]-previous.start[0])/old,uz=(previous.end[1]-previous.start[1])/old,ex=(wall.end[0]-wall.start[0])/length,ez=(wall.end[1]-wall.start[1])/length;
 const reach=wallAssembly(previous.assembly).thicknessMm/2000+.09;let moved=false;
 const next=ceilings.map(c=>{
  if(c.scopeKey!==previous.scopeKey||c.levelId!==previous.levelId||!c.polygon)return c;
  const polygon=c.polygon.map(p=>{
   const t=(p[0]-previous.start[0])*ux+(p[1]-previous.start[1])*uz,off=-(p[0]-previous.start[0])*uz+(p[1]-previous.start[1])*ux;
   if(t<-reach||t>old+reach||Math.abs(off)>reach)return p;
   // only across the wall: sliding or stretching it along its own line changes no room beside it
   const s=(p[0]-wall.start[0])*ex+(p[1]-wall.start[1])*ez,now=-(p[0]-wall.start[0])*ez+(p[1]-wall.start[1])*ex,d=off-now;
   if(s<-reach-Math.abs(d)||s>length+reach+Math.abs(d)||Math.abs(d)<1e-6)return p;
   return [Math.round((p[0]-ez*d)*1e4)/1e4,Math.round((p[1]+ex*d)*1e4)/1e4] as PlanPoint;
  });
  if(polygon.every((p,i)=>p===c.polygon![i])||outlineArea(polygon)===null)return c;
  moved=true;const xs=polygon.map(p=>p[0]),zs=polygon.map(p=>p[1]);
  return {...c,polygon,start:[Math.min(...xs),Math.min(...zs)] as PlanPoint,end:[Math.max(...xs),Math.max(...zs)] as PlanPoint};
 });
 return moved?next:ceilings;
}
export const squareResult=(walls:readonly PlacedWall[],square:SquareMove):SquareResult=>square.kind==="move"
  ?moveWalls(walls,square.ids,square.delta):stretchWall(walls,square.id,square.end,square.distanceM,square.whole);
/** The walls after one of them is edited with its junctions kept. Drawn walls that meet exactly follow exactly; walls read off a plan,
 * which only nearly meet, are carried along as far as their own doors and windows allow. */
export function joinedWallEdit(state:BuildState,previous:PlacedWall,wall:PlacedWall,allowT=false):PlacedWall[]|null{
 const fits=(walls:PlacedWall[]|null)=>walls&&walls.every(w=>state.walls.includes(w)||validEditedWall(w))?walls:null;
 const exact=fits(connectedWallEdit(state.walls,previous,wall,allowT));
 if(exact&&followCeilingOutline(state.ceilings,state.walls,exact,true)!==null)return exact;
 if(!previous.proposalId.startsWith("design-"))return null;                  // walls drawn here meet exactly, so a refusal is a real clash
 const loose=looseWallEdit(state.walls,previous,wall);
 return loose&&fits(loose.map((w,i)=>w===state.walls[i]||w===wall||validEditedWall(w)?w:state.walls[i]));
}
// Reversible draft-only edits: callers must dispatch an "adjust" action with
// the original object reference, which is checked against the current scope.
export function translatedDraftWall(wall: PlacedWall, dx: number, dz: number): PlacedWall | null {
  const start = snappedPoint([wall.start[0] + dx, wall.start[1] + dz]);
  const end = snappedPoint([wall.end[0] + dx, wall.end[1] + dz]);
  if (!start || !end) return null;
  const edited = { ...wall, start, end };
  return validEditedWall(edited) ? edited : null;
}

// Large spatial arrow actions are relative to the user's current Quest view,
// then constrained to the nearest plan axis for construction-friendly nudges.
export function viewRelativeNudge(
  direction: "left" | "right" | "forward" | "back",
  facing: PlanPoint, stepM: number,
): PlanPoint | null {
  if (!Number.isFinite(stepM) || stepM <= 0 ||
      !facing.every(Number.isFinite) || Math.hypot(...facing) < 0.001) return null;
  const forward: PlanPoint = Math.abs(facing[0]) > Math.abs(facing[1])
    ? [Math.sign(facing[0]), 0] : [0, Math.sign(facing[1])];
  const right: PlanPoint = [-forward[1], forward[0]];
  const delta = direction === "forward" ? forward :
    direction === "back" ? [-forward[0], -forward[1]] :
    direction === "right" ? right : [-right[0], -right[1]];
  return [delta[0] * stepM, delta[1] * stepM];
}

export type WallRotationPivot="start"|"centre"|"end";
export function wallAngleDegrees(wall: Pick<PlacedWall,"start"|"end">):number{
  const angle=Math.atan2(wall.end[1]-wall.start[1],wall.end[0]-wall.start[0])*180/Math.PI;
  return (angle+360)%360;
}
/** Rotate in plan around a fixed pivot; never grid-snap the endpoints,
 * which would change physical length or shrink a full-width opening. */
export function rotateDraftWallTo(wall:PlacedWall,angleDeg:number,pivot:WallRotationPivot="centre"):PlacedWall|null{
  if(!Number.isFinite(angleDeg)||Math.abs(angleDeg)>3600||!["start","centre","end"].includes(pivot))return null;
  const length=planLength(wall.start,wall.end);
  if(!validWallLength(length))return null;
  const ratio=pivot==="start"?0:pivot==="end"?1:.5;
  const anchor:PlanPoint=[wall.start[0]+(wall.end[0]-wall.start[0])*ratio,wall.start[1]+(wall.end[1]-wall.start[1])*ratio];
  const radians=((angleDeg%360)+360)%360*Math.PI/180;
  const cardinal=(n:number)=>Math.abs(n)<1e-14?0:Math.abs(Math.abs(n)-1)<1e-14?Math.sign(n):n;
  const dx=cardinal(Math.cos(radians))*length,dz=cardinal(Math.sin(radians))*length;
  const start:PlanPoint=ratio===0?[...wall.start]:[anchor[0]-dx*ratio,anchor[1]-dz*ratio];
  const end:PlanPoint=ratio===1?[...wall.end]:[anchor[0]+dx*(1-ratio),anchor[1]+dz*(1-ratio)];
  if(![...start,...end].every(v=>Number.isFinite(v)&&Math.abs(v)<=10000))return null;
  const next={...wall,start,end};
  if(!validEditedWall(next)||Math.abs(planLength(start,end)-length)>1e-7)return null;
  return next;
}
export function rotatedDraftWall(wall: PlacedWall): PlacedWall | null {
  return rotateDraftWallTo(wall,wallAngleDegrees(wall)+90,"centre");
}

function sameShape(a: CeilingDraft, b: CeilingDraft) {
  return a.start[0] === b.start[0] && a.start[1] === b.start[1] &&
    a.end[0] === b.end[0] && a.end[1] === b.end[1] && a.heightM === b.heightM && JSON.stringify(a.features??[])===JSON.stringify(b.features??[])&&JSON.stringify(a.profile??null)===JSON.stringify(b.profile??null);
}

function checkpoint(state: BuildState, geometry: DraftGeometry): BuildState {
  if(geometry.ceilings.some(c=>!validCeilingFeatures(c))||!validFloorFinishRegions(geometry.floorFinishRegions??state.floorFinishRegions??[],geometry.walls))return state;
  return { ...state, ...geometry, start: null,
    history: [...state.history, { walls: state.walls, ceilings: state.ceilings, designStoreys:state.designStoreys??[],floorFinishRegions:state.floorFinishRegions??[] }].slice(-50), future: [] };
}

/** Follow a directly translated axis-aligned wall edge only for same-scope
 * rectangular ceilings whose entire edge was hosted on that wall. No guessed
 * ceiling ownership, arbitrary polygon reshape or source quantities. */
export function followDraftCeilingEdges(ceilings:CeilingDraft[],before:PlacedWall,after:PlacedWall):CeilingDraft[]|null{
 const eps=1e-7;
 const axis=Math.abs(before.start[0]-before.end[0])<=eps?0:
   Math.abs(before.start[1]-before.end[1])<=eps?1:null;
 if(axis===null)return ceilings;
 const span=axis===0?1:0,old=before.start[axis],next=after.start[axis];
 if(Math.abs(after.end[axis]-next)>eps||Math.abs(next-old)<=eps||
   Math.abs(after.start[span]-before.start[span])>eps||Math.abs(after.end[span]-before.end[span])>eps)return ceilings;
 const lo=Math.min(before.start[span],before.end[span]),hi=Math.max(before.start[span],before.end[span]);
 const result:CeilingDraft[]=[];
 let changed=false;
 for(const c of ceilings){
  if(c.scopeKey!==before.scopeKey||c.levelId!==before.levelId||
   Math.min(c.start[span],c.end[span])<lo-eps||Math.max(c.start[span],c.end[span])>hi+eps){
   result.push(c);continue;
  }
  const isStart=Math.abs(c.start[axis]-old)<=eps,isEnd=Math.abs(c.end[axis]-old)<=eps;
  if(isStart===isEnd){result.push(c);continue;}
  const start:PlanPoint=[...c.start],end:PlanPoint=[...c.end];
  if(isStart)start[axis]=next;else end[axis]=next;
  if((c.end[axis]-c.start[axis])*(end[axis]-start[axis])<=0||!validCeiling(start,end))return null;
  result.push({...c,start,end});changed=true;
 }
 return changed?result:ceilings;
}

/** Move points attached to changed wall segments using the original segment
 * fraction. Unattached vertices stay fixed; ambiguous junctions reject. */
export function followCeilingOutline(ceilings:CeilingDraft[],before:readonly PlacedWall[],after:readonly PlacedWall[],preserveRectangle=false):CeilingDraft[]|null{
 const eps=1e-6,same=(a:PlanPoint,b:PlanPoint)=>planLength(a,b)<=eps;
 const fraction=(p:PlanPoint,a:PlanPoint,b:PlanPoint)=>{
  const dx=b[0]-a[0],dz=b[1]-a[1],l=dx*dx+dz*dz;
  if(l<eps*eps)return null;
  const t=((p[0]-a[0])*dx+(p[1]-a[1])*dz)/l;
  return t>=-eps&&t<=1+eps&&Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dz)<=eps?t:null;
 };
 const result:CeilingDraft[]=[];
 let anyChanged=false;
 for(const c of ceilings){
  const x0=Math.min(c.start[0],c.end[0]),x1=Math.max(c.start[0],c.end[0]),z0=Math.min(c.start[1],c.end[1]),z1=Math.max(c.start[1],c.end[1]);
  const original=c.polygon??[[x0,z0],[x1,z0],[x1,z1],[x0,z1]] as PlanPoint[];
  const hosts=before.filter(w=>w.scopeKey===c.scopeKey&&w.levelId===c.levelId).flatMap(w=>{
   const next=after.find(q=>q.proposalId===w.proposalId&&q.scopeKey===w.scopeKey&&q.levelId===w.levelId);
   return next?[{w,next}]:[];
  });
  if(!hosts.some(({w,next})=>!same(w.start,next.start)||!same(w.end,next.end))){result.push(c);continue;}
  const vertices:PlanPoint[]=[];
  // Include hosted wall junctions along the ceiling edge, so split perimeter
  // segments can introduce a real corner without losing the adjoining room.
  for(let i=0;i<original.length;i++){
   const p=original[i],q=original[(i+1)%original.length];
   vertices.push(p);
   const extra=hosts.flatMap(({w})=>[w.start,w.end]).map(v=>({v,t:fraction(v,p,q)})).filter(e=>e.t!==null&&e.t>eps&&e.t<1-eps).sort((a,b)=>a.t!-b.t!);
   for(const {v} of extra)if(!same(vertices[vertices.length-1],v))vertices.push(v);
  }
  let changed=false;
  const polygon:PlanPoint[]=[];
  for(const p of vertices){
   const attached=hosts.flatMap(({w,next})=>{
    const t=fraction(p,w.start,w.end);if(t===null)return [];
    const endpoint=t<=eps?next.start:t>=1-eps?next.end:null;
    // Preserve the physical location along a lengthened straight wall rather
    // than shifting stationary partition junctions by a proportional factor.
    const dx=next.end[0]-next.start[0],dz=next.end[1]-next.start[1],l=dx*dx+dz*dz;
    const parallel=Math.abs((w.end[0]-w.start[0])*dz-(w.end[1]-w.start[1])*dx)<=eps;
    const translated=parallel&&l>eps?Math.max(0,Math.min(1,((p[0]-next.start[0])*dx+(p[1]-next.start[1])*dz)/l)):t;
    return [{next,endpoint,point:[next.start[0]+translated*dx,next.start[1]+translated*dz] as PlanPoint}];
   });
   const endpoints=attached.flatMap(a=>a.endpoint?[a.endpoint]:[]);
   const q=endpoints[0]??attached[0]?.point??p;
   if(endpoints.some(v=>!same(v,q))||attached.some(({next})=>fraction(q,next.start,next.end)===null))return null;
   if(!same(q,p))changed=true;
   polygon.push([...q]);
  }
  if(!changed){result.push(c);continue;}
  const clean=polygon.filter((p,i)=>fraction(p,polygon[(i+polygon.length-1)%polygon.length],polygon[(i+1)%polygon.length])===null);
  if(outlineArea(clean)===null)return null;
  const start:PlanPoint=[Math.min(...clean.map(p=>p[0])),Math.min(...clean.map(p=>p[1]))],end:PlanPoint=[Math.max(...clean.map(p=>p[0])),Math.max(...clean.map(p=>p[1]))];
  const rect=clean.length===4&&clean.every(p=>(Math.abs(p[0]-start[0])<=eps||Math.abs(p[0]-end[0])<=eps)&&(Math.abs(p[1]-start[1])<=eps||Math.abs(p[1]-end[1])<=eps));
  const next={...c,start,end,polygon:preserveRectangle&&!c.polygon&&rect?undefined:clean};
  if(!validCeiling(start,end)||!validCeilingFeatures(next))return null;
  result.push(next);anyChanged=true;
 }
 return anyChanged?result:ceilings;
}
/** A wall ID is not a stable ceiling attachment when the perimeter is split or joined.
 * Preserve the original ceiling on a collinear edit. A changed footprint may
 * reshape an exactly matching full-perimeter ceiling, but never guess a partial
 * room ceiling's new boundary. */
function followCeilingTopology(ceilings:CeilingDraft[],before:readonly PlacedWall[],after:readonly PlacedWall[]):CeilingDraft[]|null{
 const oldRing=localOutline(outlineBoundary(before)),newRing=localOutline(outlineBoundary(after));
 if(!oldRing||!newRing)return null;
 const equal=(a:PlanPoint,b:PlanPoint)=>Math.hypot(a[0]-b[0],a[1]-b[1])<=1e-7;
 const simplify=(points:readonly PlanPoint[])=>points.filter((p,i)=>{
  const a=points[(i+points.length-1)%points.length],b=points[(i+1)%points.length];
  const dx=b[0]-a[0],dz=b[1]-a[1],len=Math.hypot(dx,dz);
  if(len<=1e-7)return true;
  const t=((p[0]-a[0])*dx+(p[1]-a[1])*dz)/(len*len);
  return t<=0||t>=1||Math.abs((p[0]-a[0])*dz-(p[1]-a[1])*dx)/len>1e-7;
 });
 const sameRing=(a:readonly PlanPoint[],b:readonly PlanPoint[])=>{
  const x=simplify(a),y=simplify(b),n=x.length;
  return n>=3&&n===y.length&&y.some((p,k)=>equal(x[0],p)&&
    ([1,-1].some(dir=>x.every((q,i)=>equal(q,y[(k+dir*i+n)%n])))));
 };
 if(sameRing(oldRing.points,newRing.points))return ceilings;
 const result:CeilingDraft[]=[];
 for(const c of ceilings){
  if(c.scopeKey!==before[0].scopeKey||c.levelId!==before[0].levelId){result.push(c);continue;}
  const x0=Math.min(c.start[0],c.end[0]),x1=Math.max(c.start[0],c.end[0]),z0=Math.min(c.start[1],c.end[1]),z1=Math.max(c.start[1],c.end[1]);
  const original=c.polygon??[[x0,z0],[x1,z0],[x1,z1],[x0,z1]] as PlanPoint[];
  if(!sameRing(original,oldRing.points))return null;
  const polygon=newRing.points.map(p=>[...p] as PlanPoint);
  if(outlineArea(polygon)===null)return null;
  result.push({...c,polygon,start:[Math.min(...polygon.map(p=>p[0])),Math.min(...polygon.map(p=>p[1]))],end:[Math.max(...polygon.map(p=>p[0])),Math.max(...polygon.map(p=>p[1]))]});
 }
 return result;
}
export function updateBuild(
  state: BuildState, action: BuildAction, scopeKey: string,
  levelId: string | null, sizes: BuildSizes,
): BuildState {
  if (action.kind === "tool") return { ...state, tool: action.tool, start: null, ceilingPoints:undefined };
  if (action.kind === "done") return { ...state, tool: null, start: null, ceilingPoints:undefined };
  if (action.kind === "undo") {
    if(state.tool==="ceiling-polygon"&&state.ceilingPoints?.points.length)return {...state,ceilingPoints:{...state.ceilingPoints,points:state.ceilingPoints.points.slice(0,-1)}};
    if (activeStart(state, levelId)) return { ...state, start: null };
    const previous = state.history.at(-1);
    const current = { walls: state.walls, ceilings: state.ceilings, designStoreys:state.designStoreys??[],floorFinishRegions:state.floorFinishRegions??[] };
    return previous ? { ...state, ...previous, designStoreys:previous.designStoreys??[],floorFinishRegions:previous.floorFinishRegions??[], history: state.history.slice(0, -1),
      future: [...(state.future ?? []), current].slice(-50) } : state;
  }
  if (action.kind === "redo") {
    const next = state.future?.at(-1);
    if (!next) return state;
    return { ...checkpoint(state, {...next,floorFinishRegions:next.floorFinishRegions??[]}), future: state.future!.slice(0, -1) };
  }
  if(action.kind==="floor-finish-region"){
    const r=action.region;if(!levelId||r.levelId!==levelId||r.scopeKey!==scopeKey)return state;
    const regions=[...(state.floorFinishRegions??[]).filter(p=>p.id!==r.id),r];
    if(!validFloorFinishRegions(regions,state.walls,scopeKey))return state;
    return checkpoint(state,{walls:state.walls,ceilings:state.ceilings,floorFinishRegions:regions});
  }
  if(action.kind==="remove-floor-finish-region"){
    const regions=state.floorFinishRegions??[],next=regions.filter(r=>!(r.id===action.id&&r.scopeKey===scopeKey&&r.levelId===levelId));
    return next.length===regions.length?state:checkpoint(state,{walls:state.walls,ceilings:state.ceilings,floorFinishRegions:next});
  }
  if(action.kind==="split-local-wall"){
    const w=state.walls.find(w=>w.proposalId===action.proposalId&&w.scopeKey===scopeKey&&w.levelId===levelId);
    if(!w||!action.newId||state.walls.some(x=>x.proposalId===action.newId)||state.walls.length>=MAX_DRAFT_WALLS)return state;
    const length=planLength(w.start,w.end),offset=action.offsetM;
    if(!Number.isFinite(offset)||!validWallLength(offset)||!validWallLength(length-offset)||w.openings.some(o=>o.offsetM<offset+1e-6&&o.offsetM+o.widthM>offset-1e-6))return state;
    const mid=millimetrePoint([w.start[0]+(w.end[0]-w.start[0])*offset/length,w.start[1]+(w.end[1]-w.start[1])*offset/length]);
    if(!mid)return state;
    const actual=planLength(w.start,mid);
    const first={...w,end:mid,...(w.endHeightM!==undefined?{endHeightM:wallHeightAt(w,actual)}:{}),openings:w.openings.filter(o=>o.offsetM<offset)};
    const second={...w,splitFrom:w.splitFrom??w.proposalId,proposalId:action.newId,start:mid,...(w.endHeightM!==undefined?{heightM:wallHeightAt(w,actual)}:{}),openings:w.openings.filter(o=>o.offsetM>=offset).map(o=>({...o,offsetM:o.offsetM-actual}))};
    if(!validEditedWall(first)||!validEditedWall(second))return state;
    return checkpoint(state,{walls:state.walls.flatMap(x=>x===w?[first,second]:[x]),ceilings:state.ceilings});
  }
  if(action.kind==="rotate-local-wall"){
    const wall=action.previous;
    if(!levelId||wall.scopeKey!==scopeKey||wall.levelId!==levelId||!state.walls.includes(wall))return state;
    const next=rotateDraftWallTo(wall,action.angleDeg+(action.relative?wallAngleDegrees(wall):0),action.pivot);
    if(!next||Math.hypot(next.start[0]-wall.start[0],next.start[1]-wall.start[1])<1e-8&&Math.hypot(next.end[0]-wall.end[0],next.end[1]-wall.end[1])<1e-8)return state;
    const walls=action.connected?joinedWallEdit(state,wall,next):state.walls.map(w=>w===wall?next:w);
    if(!walls||walls.some(w=>!state.walls.includes(w)&&!validEditedWall(w)))return state;
    const ceilings=action.connected?followCeilingOutline(state.ceilings,state.walls,walls,true)??state.ceilings:state.ceilings;
    return checkpoint(state,{walls,ceilings});
  }
  if(action.kind==="square-edit"||action.kind==="adjust"&&action.square){
    const square=action.square!,edit=levelId?squareResult(state.walls,square).edit:null;
    if(!edit)return state;
    const before=new Map(state.walls.map(w=>[w.proposalId,w])),touched=edit.walls.filter(w=>before.get(w.proposalId)!==w);
    if(edit.walls.length>MAX_DRAFT_WALLS||[...touched,...edit.carried.map(c=>c.wall)].some(w=>w.levelId!==levelId||w.scopeKey!==scopeKey)||touched.some(w=>!validEditedWall(w)))return state;
    const ceilings=carryCeilings(state.ceilings,edit,c=>validCeiling(c.start,c.end)&&validCeilingFeatures(c));
    const regions=state.floorFinishRegions??[],carried=regions.map(r=>{const polygon=r.levelId===levelId&&r.scopeKey===scopeKey?carryPolygons(r.polygon,edit):null;return polygon?{...r,polygon}:r;});
    const floorFinishRegions=validFloorFinishRegions(carried,edit.walls)?carried:regions;
    return checkpoint(state,{walls:edit.walls,ceilings,floorFinishRegions});
  }
  if(action.kind==="square-up"){
    const next=levelId?squareUpWalls(state.walls,levelId,scopeKey,action.proposalIds):null;
    if(!next||next.walls.some(w=>!state.walls.includes(w)&&!validEditedWall(w)))return state;
    let ceilings=state.ceilings;for(const w of next.walls){const old=state.walls.find(o=>o.proposalId===w.proposalId);if(old&&old!==w)ceilings=ceilingsBesideMovedWall(ceilings,old,w);}
    return checkpoint(state,{walls:next.walls,ceilings});
  }
  if(action.kind==="group-walls"){
    const ids=new Set(action.proposalIds);
    if(!ids.size||state.walls.filter(w=>ids.has(w.proposalId)&&w.scopeKey===scopeKey&&w.levelId===levelId).length!==ids.size)return state;
    return checkpoint(state,{ceilings:state.ceilings,walls:state.walls.map(w=>{if(!ids.has(w.proposalId))return w;const {groupId:_,...plain}=w;return action.groupId?{...plain,groupId:action.groupId}:plain;})});
  }
  if (action.kind === "adjust") {
    const { previous, wall } = action;
    if (!levelId || previous.levelId !== levelId || previous.scopeKey !== scopeKey ||
        wall.scopeKey !== scopeKey || wall.proposalId !== previous.proposalId ||
        wall.levelId !== previous.levelId || !state.walls.includes(previous) ||
        !validEditedWall(wall)) return state;
    const walls = action.connected
      ? joinedWallEdit(state,previous,wall,action.allowTJunctions)
      : state.walls.map(item => item === previous ? wall : item);
    if (!walls || walls.some(w => !state.walls.includes(w)&&!validEditedWall(w))) return state;
    let ceilings=action.connected?followCeilingOutline(state.ceilings,state.walls,walls,true)??state.ceilings:state.ceilings;
    // If walls moved/extended and strict 1e-6 vertex matching didn't update existing ceilings
    // (or a new room loop formed), auto-sync room ceilings & floors to the live wall graph!
    const movedGeometry = previous.start[0] !== wall.start[0] || previous.start[1] !== wall.start[1] || previous.end[0] !== wall.end[0] || previous.end[1] !== wall.end[1];
    const read=state.ceilings.some(c=>c.scopeKey===scopeKey&&c.levelId===levelId&&c.proposalId.startsWith("design-"));
    // Ceilings read off a plan stop at the wall faces, so their edges follow the wall instead of being made again from the wall lines.
    if(movedGeometry&&ceilings===state.ceilings&&read)ceilings=ceilingsBesideMovedWall(state.ceilings,previous,wall);
    else if (movedGeometry && ceilings === state.ceilings && state.ceilings.some(c => c.scopeKey === scopeKey && c.levelId === levelId)) {
      ceilings = syncAutoRoomCeilingsToWalls(walls, state.ceilings, scopeKey, levelId, sizes.ceilingHeightM ?? sizes.wallHeightM, { createMissingRooms: false });
    }
    return checkpoint(state, { walls, ceilings });
  }
  if(action.kind==="reshape-ceiling"){
    const old=state.ceilings.find(c=>c.proposalId===action.proposalId&&c.scopeKey===scopeKey&&c.levelId===levelId);
    if(!old||outlineArea(action.polygon)===null)return state;
    const polygon=action.polygon.map(p=>[...p] as PlanPoint);
    const next={...old,polygon,start:[Math.min(...polygon.map(p=>p[0])),Math.min(...polygon.map(p=>p[1]))] as PlanPoint,end:[Math.max(...polygon.map(p=>p[0])),Math.max(...polygon.map(p=>p[1]))] as PlanPoint};
    return checkpoint(state,{walls:state.walls,ceilings:state.ceilings.map(c=>c===old?next:c)});
  }
  if (action.kind === "adjust-ceiling") {
    const { previous, ceiling } = action;
    if (levelId !== previous.levelId || ceiling.scopeKey !== scopeKey ||
        ceiling.proposalId !== previous.proposalId || ceiling.levelId !== previous.levelId ||
        !state.ceilings.includes(previous) || sameShape(previous, ceiling) ||
        !validCeiling(ceiling.start, ceiling.end) || !validHeight(ceiling.heightM) ||
        (ceiling.polygon!==undefined && outlineArea(ceiling.polygon)===null)) return state;
    const walls=ceiling.profile?.kind==="raked"?state.walls.map(w=>alignWallToRakedCeiling(w,ceiling)??w):state.walls;
    if(walls.some(w=>!validEditedWall(w)))return state;
    return checkpoint(state, { walls,
      ceilings: state.ceilings.map(item => item === previous ? ceiling : item) });
  }
  if(action.kind==="group-door-resize"){
    const keys=new Set(action.doors.map(d=>JSON.stringify([d.proposalId,d.openingId])));
    if(!keys.size||keys.size!==action.doors.length||keys.size>100||!["widthM","heightM"].includes(action.field)||!Number.isFinite(action.deltaMm)||Math.abs(action.deltaMm)>500||action.deltaMm===0)return state;
    let found=0;
    const walls=state.walls.map(w=>{
      if(w.scopeKey!==scopeKey||w.levelId!==levelId)return w;
      const openings=w.openings.map(o=>{
        if(o.openingKind!=="door"||!keys.has(JSON.stringify([w.proposalId,o.openingId])))return o;
        found++;
        const value=Math.round((o[action.field]+action.deltaMm/1000)*1000)/1000;
        return {...o,[action.field]:value,...(action.field==="widthM"?{offsetM:Math.round((o.offsetM+(o.widthM-value)/2)*1000)/1000}:{})};
      });
      return openings.some((o,i)=>o!==w.openings[i])?{...w,openings}:w;
    });
    if(found!==keys.size||walls.some((w,i)=>w!==state.walls[i]&&!validEditedWall(w)))return state;
    return checkpoint(state,{walls,ceilings:state.ceilings});
  }
  if(action.kind==="group-door-finish"){
    const keys=new Set(action.doors.map(d=>JSON.stringify([d.proposalId,d.openingId])));
    if(!keys.size||keys.size!==action.doors.length||keys.size>100)return state;
    if(action.frameColor!==undefined&&(!Number.isInteger(action.frameColor)||action.frameColor<0||action.frameColor>0xffffff))return state;
    if(action.finish!==undefined&&!["chrome","matte-black","brushed-brass","brushed-nickel"].includes(action.finish))return state;
    if(action.frameColor===undefined&&action.finish===undefined)return state;
    let found=0,changed=false;
    const walls=state.walls.map(w=>{
      if(w.scopeKey!==scopeKey||w.levelId!==levelId)return w;
      const openings=w.openings.map(o=>{
        if(o.openingKind!=="door"||!keys.has(JSON.stringify([w.proposalId,o.openingId])))return o;
        found++;
        if((action.frameColor===undefined||o.frameColor===action.frameColor)&&(action.finish===undefined||o.doorHardware===action.finish))return o;
        changed=true;return {...o,...(action.frameColor!==undefined?{frameColor:action.frameColor}:{}),...(action.finish!==undefined?{doorHardware:action.finish}:{})};
      });
      return openings.some((o,i)=>o!==w.openings[i])?{...w,openings}:w;
    });
    return found===keys.size&&changed?checkpoint(state,{walls,ceilings:state.ceilings}):state;
  }
  if(action.kind==="set-opening-covering"){
    if(!["frame","jamb-left","jamb-right","architrave-left","architrave-right"].includes(action.part)||!["painted-timber","clear-timber","powder-coated-aluminium","brushed-metal"].includes(action.material))return state;
    const wall=state.walls.find(w=>w.proposalId===action.proposalId&&w.scopeKey===scopeKey&&w.levelId===levelId);
    const opening=wall?.openings.find(o=>o.openingId===action.openingId);
    if(!wall||!opening||opening.openingKind==="passage"||opening.coverings?.[action.part]===action.material)return state;
    const next={...wall,openings:wall.openings.map(o=>o===opening?{...o,coverings:{...o.coverings,[action.part]:action.material}}:o)};
    return checkpoint(state,{walls:state.walls.map(w=>w===wall?next:w),ceilings:state.ceilings});
  }
  if(action.kind==="set-opening-trim"){
    if(!["jamb-left","jamb-right","architrave-left","architrave-right"].includes(action.part)||!Number.isInteger(action.color)||action.color<0||action.color>0xffffff)return state;
    const wall=state.walls.find(w=>w.proposalId===action.proposalId&&w.scopeKey===scopeKey&&w.levelId===levelId);
    const opening=wall?.openings.find(o=>o.openingId===action.openingId);
    if(!wall||!opening||opening.openingKind==="passage"||opening.trimColors?.[action.part]===action.color)return state;
    const next={...wall,openings:wall.openings.map(o=>o===opening?{...o,trimColors:{...o.trimColors,[action.part]:action.color}}:o)};
    return checkpoint(state,{walls:state.walls.map(w=>w===wall?next:w),ceilings:state.ceilings});
  }
  if(action.kind==="set-opening-finish"){
    const wall=state.walls.find(w=>w.proposalId===action.proposalId&&w.scopeKey===scopeKey&&w.levelId===levelId);
    const opening=wall?.openings.find(o=>o.openingId===action.openingId);
    if(!wall||!opening||opening.openingKind==="passage")return state;
    const {frameColor,glassFinish}=action;
    if(frameColor!==undefined&&(!Number.isInteger(frameColor)||frameColor<0||frameColor>0xffffff))return state;
    if(glassFinish!==undefined&&(opening.openingKind!=="window"||!["clear","tinted","frosted"].includes(glassFinish)))return state;
    if((frameColor===undefined||frameColor===opening.frameColor)&&(glassFinish===undefined||glassFinish===opening.glassFinish))return state;
    const next={...wall,openings:wall.openings.map(o=>o===opening?{...o,...(frameColor!==undefined?{frameColor}:{}),...(glassFinish!==undefined?{glassFinish}:{})}:o)};
    return checkpoint(state,{walls:state.walls.map(w=>w===wall?next:w),ceilings:state.ceilings});
  }
  if(action.kind==="set-door-hardware"){
    const wall=state.walls.find(w=>w.proposalId===action.proposalId&&w.scopeKey===scopeKey&&w.levelId===levelId);
    const opening=wall?.openings.find(o=>o.openingId===action.openingId);
    if(!wall||!opening||opening.openingKind!=="door"||!["chrome","matte-black","brushed-brass","brushed-nickel"].includes(action.finish)||opening.doorHardware===action.finish)return state;
    const next={...wall,openings:wall.openings.map(o=>o===opening?{...o,doorHardware:action.finish}:o)};
    return checkpoint(state,{walls:state.walls.map(w=>w===wall?next:w),ceilings:state.ceilings});
  }
  if(action.kind==="flip-door"){
    const wall=state.walls.find(w=>w.proposalId===action.proposalId&&w.scopeKey===scopeKey&&w.levelId===levelId),opening=wall?.openings.find(o=>o.openingId===action.openingId);
    if(!wall||opening?.openingKind!=="door"||(opening.doorMechanism??"swing")!=="swing")return state;
    // the builder has now said which way it goes, so it is no longer a guess
    const {doorSwingUnverified:_s,doorMotionUnverified:_m,...plain}=opening,hinge=opening.doorHingeEnd??"start",side=opening.doorSwingSide??"right";
    const flipped={...plain,doorMechanism:"swing" as const,doorHingeEnd:action.flip==="hinge"?hinge==="start"?"end" as const:"start" as const:hinge,doorSwingSide:action.flip==="side"?side==="right"?"left" as const:"right" as const:side};
    const next={...wall,openings:wall.openings.map(o=>o===opening?flipped:o)};
    return validEditedWall(next)?checkpoint(state,{walls:state.walls.map(w=>w===wall?next:w),ceilings:state.ceilings}):state;
  }
  if(action.kind==="set-door-mechanism"){
    const wall=state.walls.find(w=>w.proposalId===action.proposalId&&w.scopeKey===scopeKey&&w.levelId===levelId);
    const opening=wall?.openings.find(o=>o.openingId===action.openingId);
    if(!wall||!opening||opening.openingKind!=="door"||((opening.doorMechanism??"swing")===action.mechanism&&!opening.doorSwingUnverified&&!opening.doorMotionUnverified))return state;
    const next={...wall,openings:wall.openings.map(o=>o===opening?{...o,doorMechanism:action.mechanism,doorSwingUnverified:undefined,doorMotionUnverified:undefined,doorHingeEnd:undefined,doorSwingSide:undefined}:o)};
    if(!validEditedWall(next))return state;
    return checkpoint(state,{walls:state.walls.map(w=>w===wall?next:w),ceilings:state.ceilings});
  }
  if (action.kind === "exact-local-wall" || action.kind === "exact-local-opening") {
    const previous = state.walls.find(wall => wall.proposalId === action.proposalId &&
      wall.scopeKey === scopeKey && wall.levelId === levelId);
    if (!previous) return state;
    const next = action.kind === "exact-local-wall"
      ? exactDraftWall(previous, action.field, action.valueMm)
      : exactDraftOpening(previous, action.openingId, action.field, action.valueMm);
    if (!next || JSON.stringify(next) === JSON.stringify(previous)) return state;
    const nextWalls = state.walls.map(wall => wall === previous ? next : wall);
    let nextCeilings = state.ceilings;
    if (action.kind === "exact-local-wall" && levelId && state.ceilings.some(c => c.scopeKey === scopeKey && c.levelId === levelId)) {
      const followed = followCeilingOutline(state.ceilings, state.walls, nextWalls, true);
      nextCeilings = followed && followed !== state.ceilings
        ? followed
        : syncAutoRoomCeilingsToWalls(nextWalls, state.ceilings, scopeKey, levelId, sizes.ceilingHeightM ?? sizes.wallHeightM);
    }
    return checkpoint(state, { walls: nextWalls, ceilings: nextCeilings });
  }
  if (action.kind === "add-room-box") {
    if (!levelId || !action.walls.length || state.walls.length + action.walls.length > MAX_DRAFT_WALLS) return state;
    const validNew = action.walls.filter(w => w.scopeKey === scopeKey && w.levelId === levelId && validEditedWall(w));
    if (!validNew.length) return state;
    const nextWalls = [...state.walls, ...validNew];
    const nextCeilings = syncAutoRoomCeilingsToWalls(
      nextWalls,
      state.ceilings,
      scopeKey,
      levelId,
      sizes.ceilingHeightM ?? sizes.wallHeightM,
    );
    return checkpoint(state, { walls: nextWalls, ceilings: nextCeilings });
  }
  if (action.kind === "batch-wall-height") {
    if (!levelId || !Number.isFinite(action.heightM) || action.heightM < 2.0 || action.heightM > 6.0) return state;
    const targetH = Math.round(action.heightM * 1000) / 1000;
    const nextWalls = state.walls.map(w => {
      if (w.scopeKey !== scopeKey || w.levelId !== levelId) return w;
      const minNeeded = w.openings.reduce((acc, o) => Math.max(acc, o.sillHeightM + o.heightM + 0.05), 2.0);
      const safeH = Math.max(targetH, Math.round(minNeeded * 1000) / 1000);
      return { ...w, heightM: safeH, ...(w.endHeightM !== undefined ? { endHeightM: safeH } : {}) };
    });
    const nextCeilings = state.ceilings.map(c =>
      c.scopeKey === scopeKey && c.levelId === levelId ? { ...c, heightM: targetH } : c,
    );
    return checkpoint(state, { walls: nextWalls, ceilings: nextCeilings });
  }
  if (action.kind === "batch-room-properties") {
    if (!levelId) return state;
    const idSet = new Set(action.ceilingIds);
    const matchesRoom = (c: CeilingDraft) =>
      c.scopeKey === scopeKey && c.levelId === levelId && (action.allRooms || idSet.has(c.proposalId));
    const targeted = state.ceilings.filter(matchesRoom);
    if (!targeted.length) return state;
    const targetH =
      action.ceilingHeightM !== undefined && Number.isFinite(action.ceilingHeightM) && action.ceilingHeightM >= 2.0 && action.ceilingHeightM <= 6.0
        ? Math.round(action.ceilingHeightM * 1000) / 1000
        : undefined;
    const nextCeilings = state.ceilings.map(c => {
      if (!matchesRoom(c)) return c;
      return {
        ...c,
        ...(action.floorFinish !== undefined ? { previewFloorFinish: action.floorFinish } : {}),
        ...(targetH !== undefined ? { heightM: targetH } : {}),
        ...(action.junction !== undefined ? { junction: action.junction } : {}),
      };
    });
    let nextWalls = state.walls;
    if (targetH !== undefined && action.syncWallHeights) {
      const roomBoxes = targeted.map(c => {
        const pts = c.polygon && c.polygon.length >= 3 ? c.polygon : [c.start, c.end];
        return {
          minX: Math.min(...pts.map(p => p[0])) - 0.35,
          maxX: Math.max(...pts.map(p => p[0])) + 0.35,
          minZ: Math.min(...pts.map(p => p[1])) - 0.35,
          maxZ: Math.max(...pts.map(p => p[1])) + 0.35,
        };
      });
      nextWalls = state.walls.map(w => {
        if (w.scopeKey !== scopeKey || w.levelId !== levelId) return w;
        const midX = (w.start[0] + w.end[0]) / 2;
        const midZ = (w.start[1] + w.end[1]) / 2;
        const touchesRoom =
          action.allRooms ||
          roomBoxes.some(b => midX >= b.minX && midX <= b.maxX && midZ >= b.minZ && midZ <= b.maxZ);
        if (!touchesRoom) return w;
        const minNeeded = w.openings.reduce((acc, o) => Math.max(acc, o.sillHeightM + o.heightM + 0.05), 2.0);
        const safeH = Math.max(targetH, Math.round(minNeeded * 1000) / 1000);
        return { ...w, heightM: safeH, ...(w.endHeightM !== undefined ? { endHeightM: safeH } : {}) };
      });
    }
    return checkpoint(state, { walls: nextWalls, ceilings: nextCeilings });
  }
  if (action.kind === "sync-auto-ceilings") {
    if (!levelId) return state;
    const nextCeilings = syncAutoRoomCeilingsToWalls(
      state.walls,
      state.ceilings,
      scopeKey,
      levelId,
      sizes.ceilingHeightM ?? sizes.wallHeightM,
    );
    if (JSON.stringify(nextCeilings) === JSON.stringify(state.ceilings)) return state;
    return checkpoint(state, { walls: state.walls, ceilings: nextCeilings });
  }
  if(action.kind==="set-wall-assembly"){
    const wall=state.walls.find(w=>w.proposalId===action.proposalId&&w.scopeKey===scopeKey&&w.levelId===levelId);
    if(!wall||!isWallAssembly(action.assembly))return state;
    return checkpoint(state,{walls:state.walls.map(w=>w===wall?{...w,assembly:{...action.assembly}}:w),ceilings:state.ceilings});
  }
  if(action.kind==="edit-local-outline"){
    if(!levelId)return state;
    const walls=state.walls.filter(w=>w.levelId===levelId&&w.scopeKey===scopeKey);
    if(JSON.stringify(walls)!==action.expected)return state;
    const next=editConnectedOutline(walls,action.edit);
    if(!next||state.walls.length-walls.length+next.length>MAX_DRAFT_WALLS||next.some(w=>!validEditedWall(w)))return state;
    const other=state.walls.filter(w=>!walls.includes(w));
    if(next.some(w=>other.some(o=>o.proposalId===w.proposalId)))return state;
    const topology=action.edit.kind==="insert-point"||action.edit.kind==="remove-point";
    const ceilings=topology?followCeilingTopology(state.ceilings,walls,next):followCeilingOutline(state.ceilings,walls,next);
    if(!ceilings)return state;
    if(JSON.stringify(next)===JSON.stringify(walls)&&JSON.stringify(ceilings)===JSON.stringify(state.ceilings))return state;
    return checkpoint(state,{walls:[...other,...next],ceilings});
  }
  if(action.kind==="group-local-walls"){
    const ids=new Set(action.proposalIds);
    if(!levelId||ids.size===0||ids.size!==action.proposalIds.length||ids.size>MAX_DRAFT_WALLS)return state;
    const selected=state.walls.filter(w=>ids.has(w.proposalId)&&w.levelId===levelId&&w.scopeKey===scopeKey);
    if(selected.length!==ids.size)return state;
    if(action.operation==="delete")return checkpoint(state,{walls:state.walls.filter(w=>!ids.has(w.proposalId)),ceilings:state.ceilings});
    if(action.operation==="duplicate"){
      const copyIds=action.copyIds??[];
      if(copyIds.length!==selected.length||state.walls.length+selected.length>MAX_DRAFT_WALLS||
        new Set(copyIds).size!==copyIds.length||copyIds.some(id=>!id||state.walls.some(w=>w.proposalId===id)))return state;
      const copies=selected.map((w,i)=>{
        const shifted=translatedDraftWall(w,.5,0),id=copyIds[i];
        return shifted?{...shifted,proposalId:id,openings:shifted.openings.map((o,j)=>({...o,openingId:id+"-opening-"+j}))}:null;
      });
      if(copies.some(w=>!w))return state;
      return checkpoint(state,{walls:[...state.walls,...copies as PlacedWall[]],ceilings:state.ceilings});
    }
    const points=selected.flatMap(w=>[w.start,w.end]);
    const cx=(Math.min(...points.map(p=>p[0]))+Math.max(...points.map(p=>p[0])))/2;
    const cz=(Math.min(...points.map(p=>p[1]))+Math.max(...points.map(p=>p[1])))/2;
    const rotate=(p:PlanPoint)=>millimetrePoint([cx-(p[1]-cz),cz+(p[0]-cx)]);
    const changed=selected.map(w=>{
      if(action.operation==="translate"&&action.delta){
        const start=millimetrePoint([w.start[0]+action.delta[0],w.start[1]+action.delta[1]]);
        const end=millimetrePoint([w.end[0]+action.delta[0],w.end[1]+action.delta[1]]);
        return start&&end?{...w,start,end}:null;
      }
      if(action.operation==="height"&&action.heightMm!==undefined)return exactDraftWall(w,"height",action.heightMm);
      if(action.operation==="rotate"){
        const start=rotate(w.start),end=rotate(w.end);
        return start&&end?{...w,start,end}:null;
      }
      return null;
    });
    if(changed.some(w=>!w||!validEditedWall(w)))return state;
    const byId=new Map((changed as PlacedWall[]).map(w=>[w.proposalId,w]));
    return checkpoint(state,{walls:state.walls.map(w=>byId.get(w.proposalId)??w),ceilings:state.ceilings});
  }
  if (action.kind === "delete-local-wall") {
    const wall = state.walls.find(item => item.proposalId === action.proposalId &&
      item.scopeKey === scopeKey && item.levelId === levelId);
    if (!wall) return state;
    return checkpoint(state, { walls: state.walls.filter(item => item !== wall),
      ceilings: state.ceilings });
  }
  if (action.kind === "duplicate-local-wall") {
    const wall = state.walls.find(item => item.proposalId === action.proposalId &&
      item.scopeKey === scopeKey && item.levelId === levelId);
    if (!wall || state.walls.length >= MAX_DRAFT_WALLS || !action.id ||
      state.walls.some(item => item.proposalId === action.id)) return state;
    const shifted = translatedDraftWall(wall, 0.5, 0);
    if (!shifted) return state;
    const copy: PlacedWall = { ...shifted, proposalId: action.id,
      openings: shifted.openings.map((opening, index) => ({
        ...opening, openingId: action.id + "-opening-" + index,
      })) };
    return checkpoint(state, { walls: [...state.walls, copy], ceilings: state.ceilings });
  }
  if (action.kind === "saved") {
    const keep = (wall: PlacedWall) => wall.proposalId !== action.proposalId;
    return { ...state, walls: state.walls.filter(keep), start: null,
      history: state.history.map(snapshot => ({ ...snapshot, walls: snapshot.walls.filter(keep) })),
      future: state.future?.map(snapshot => ({ ...snapshot, walls: snapshot.walls.filter(keep) })) };
  }
  if (!levelId || !state.tool) return state;
  const tool = state.tool;
  if(tool==="ceiling-polygon"&&action.kind==="place"&&action.hit.kind==="ceiling-polygon"){
    if(action.hit.levelId!==levelId||state.ceilings.length>=MAX_DRAFT_WALLS)return state;
    const point=snappedPoint(action.hit.point);if(!point)return state;
    const points=state.ceilingPoints?.levelId===levelId?state.ceilingPoints.points:[];
    if(points.length>=3&&planLength(point,points[0])<=.22){
      if(outlineArea(points)===null||!validHeight(sizes.ceilingHeightM??sizes.wallHeightM)||!action.id||state.ceilings.some(c=>c.proposalId===action.id))return state;
      const start:PlanPoint=[Math.min(...points.map(p=>p[0])),Math.min(...points.map(p=>p[1]))],end:PlanPoint=[Math.max(...points.map(p=>p[0])),Math.max(...points.map(p=>p[1]))];
      if(!validCeiling(start,end))return state;
      return checkpoint({...state,ceilingPoints:undefined},{walls:state.walls,ceilings:[...state.ceilings,{proposalId:action.id,scopeKey,levelId,start,end,heightM:sizes.ceilingHeightM??sizes.wallHeightM,polygon:points.map(p=>[...p] as PlanPoint)}]});
    }
    if(points.length>=25||points.some(p=>planLength(p,point)<.05))return state;
    return {...state,ceilingPoints:{levelId,points:[...points,point]}};
  }
  if (action.kind === "drag" || (action.kind === "place" && action.hit.kind !== "opening")) {
    if (tool !== "wall" && tool !== "ceiling") return state;
    const hitLevel = action.kind === "drag" ? action.levelId : action.hit.levelId;
    if (hitLevel !== levelId || (action.kind === "place" && action.hit.kind !== tool)) return state;
    const precisionSource=action.kind==="drag" ? action.precisionSource===true :
      ("precisionSource" in action.hit && action.hit.precisionSource===true);
    const roundPoint=precisionSource ? millimetrePoint : snappedPoint;
    const point = roundPoint(action.kind === "drag" ? action.to : action.hit.point);
    const start = action.kind === "drag" ? roundPoint(action.from) : activeStart(state, levelId);
    if (!point || (action.kind === "drag" && !start)) return state;
    if (!start) return { ...state, start: { levelId, point } };
    const heightM = tool === "wall" ? sizes.wallHeightM : sizes.ceilingHeightM ?? STARTING_SIZES.wallHeightM;
    if (!validHeight(heightM)) return state;
    const shape = { scopeKey, proposalId: action.id, levelId, start, end: point, heightM };
    if (tool === "wall" && state.walls.length < MAX_DRAFT_WALLS && validWallLength(planLength(start, point))) {
      const nextWalls = [...state.walls, { ...shape, openings: [], ...(sizes.wallAssembly?{assembly:wallAssembly(sizes.wallAssembly)}:{}) }];
      // Auto-extend/create room ceilings & floors when a newly drawn wall closes a new room loop
      const prevFaces = extractWallGraphTopology(state.walls, levelId, scopeKey).roomFaces.length;
      const nextTopo = extractWallGraphTopology(nextWalls, levelId, scopeKey);
      const nextCeilings = nextTopo.roomFaces.length > prevFaces && state.ceilings.some(c => c.scopeKey === scopeKey && c.levelId === levelId)
        ? syncAutoRoomCeilingsToWalls(nextWalls, state.ceilings, scopeKey, levelId, sizes.ceilingHeightM ?? sizes.wallHeightM)
        : state.ceilings;
      return checkpoint(state, { ceilings: nextCeilings, walls: nextWalls });
    }
    if (tool === "ceiling" && state.ceilings.length < MAX_DRAFT_WALLS && validCeiling(start, point)) {
      return checkpoint(state, { walls: state.walls, ceilings: [...state.ceilings, shape] });
    }
    return state;
  }
  if (action.kind !== "place" || action.hit.kind !== "opening" ||
      action.hit.levelId !== levelId || (tool !== "door" && tool !== "frame" && tool !== "window")) return state;
  const { hit, id } = action;
  const wall = state.walls.find(item =>
    item.proposalId === hit.proposalId && item.levelId === levelId && item.scopeKey === scopeKey);
  const result = wall && aimOpening(wall, hit.point, tool, sizes, id);
  if (!wall || !result || result.error) return state;
  const updated = { ...wall, openings: [...wall.openings, result.opening] };
  return checkpoint(state, { walls: state.walls.map(item => item === wall ? updated : item),
    ceilings: state.ceilings });
}
