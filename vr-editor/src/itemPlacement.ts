import {openingsApart} from "./openingOverlap.ts";
import {roomFloorHostId,roomFloorContains,roomFloorCentre,subdivideFloorRegions,roomFloorVertices} from "./roomFloorRegions.ts";
import {sameFixtureFamily} from "./contextFinishes.ts";
import {ceilingProfileOffset} from "./ceilingFeatures.ts";
import {localOutline,reconcilePreviewBoundary,outlineArea} from "./localOutline.ts";
import {profileDetails,isExteriorBoundaryWall,wallAssembly} from "./wallProfiles.ts";
import { catalogueGroupLabel, getCatalogueItem } from "./itemCatalogue.ts";
import type { CatalogueItem, ItemTarget, TimberVisual, ItemVisual } from "./itemCatalogue.ts";
import { openingFits, planLength, validWallLength } from "./buildPlacement.ts";
import { projectOnWall } from "./buildPlacement.ts";
import type { CeilingDraft, PlanPoint, WallVisual } from "./buildPlacement.ts";
import { roofEdgeFits, roofEdges } from "./roofComponents.ts";
import type { SceneManifest } from "./types.ts";

/** The editable review floor must agree with the bounded render shell.
 * Reconciliation never modifies the input walls or source measurements. */
export function previewFixtureOutline(walls:readonly import("./buildPlacement.ts").PlacedWall[]){
 const exact=localOutline(walls);if(exact)return exact;
 if(!walls.length||!walls.every(isExteriorBoundaryWall))return null;
 const repaired=reconcilePreviewBoundary(walls),ring=repaired&&localOutline(repaired);
 if(ring)return ring;
 // Outer walls read off a plan may still have a gap or a step that will not close. The fittings stay in the house all the same: use the line round all of it.
 if(!walls.every(w=>w.proposalId.startsWith("design-")))return null;
 const points=roundAll(walls.flatMap(w=>[w.start,w.end]));
 return points.length>2?{points,edges:[],areaM2:outlineArea(points)??0}:null;
}
function roundAll(all:readonly PlanPoint[]):PlanPoint[]{
 const p=[...all].sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
 const half=(list:readonly PlanPoint[])=>{const out:PlanPoint[]=[];
  for(const q of list){while(out.length>1){const a=out[out.length-2],b=out[out.length-1];if((b[0]-a[0])*(q[1]-a[1])-(b[1]-a[1])*(q[0]-a[0])>1e-9)break;out.pop();}out.push(q);}
  return out.slice(0,-1);};
 return [...half(p),...half([...p].reverse())];
}
export type Vector = [number, number, number];
export type OpeningSize = { widthM: number; heightM: number; door: boolean; window?: boolean };
export const SITE_HOST_ID = "site:draft-ground";
export type WallSection = {
  start: [number, number]; end: [number, number]; heightM: number;
  apertures: { from: number; to: number; bottom: number; top: number }[];
};
export type ItemHit = {
  hostId: string;
  target: ItemTarget;
  point: Vector;
  normal: Vector;
  side: 1 | -1;
  opening?: OpeningSize;
  roofEdgeKey?: string;
  anchor?: { kind: "wall"; offsetM: number } | { kind: "ceiling"; xFraction: number; zFraction: number };
};
export type CabinetOptions={widthM:number;heightM:number;depthM:number;front:"flat"|"shaker"|"fluted";handle:"bar"|"knob"|"none";frontColor:number;handleColor:number;topColor:number};
export type FixtureSize={widthM:number;heightM:number;depthM:number};
export function validFixtureSize(s:FixtureSize){return [s.widthM,s.heightM,s.depthM].every(v=>Number.isFinite(v)&&v>=.05&&v<=10);}
export type PlacedItem = ItemHit & { id: string; itemId: string; turn: number;cabinet?:CabinetOptions;fixtureSize?:FixtureSize;rotationDeg?:number };
export function cabinetOptions(entry:PlacedItem):CabinetOptions|null{
 const v=getCatalogueItem(entry.itemId)?.visual;if(v?.kind!=="fixture"||!["cabinet","vanity","bench"].includes(v.shape))return null;
 return entry.cabinet??{widthM:v.widthM,heightM:v.heightM,depthM:v.depthM,front:"flat",handle:"bar",frontColor:v.color,handleColor:0x2d3337,topColor:0xf0ece2};
}
export function validCabinetOptions(o:CabinetOptions){return !!o&&[o.widthM,o.heightM,o.depthM].every(Number.isFinite)&&o.widthM>=.25&&o.widthM<=3&&o.heightM>=.35&&o.heightM<=2.5&&o.depthM>=.25&&o.depthM<=1.2&&["flat","shaker","fluted"].includes(o.front)&&["bar","knob","none"].includes(o.handle)&&[o.frontColor,o.handleColor,o.topColor].every(c=>Number.isInteger(c)&&c>=0&&c<=0xffffff);}
export function editCabinet(draft:ItemDraft,sourceKey:string,id:string,patch:Partial<CabinetOptions>,walls:readonly WallVisual[]):{draft:ItemDraft;reason:string}{
 const reject=(reason:string)=>({draft,reason});const old=draft.items.find(p=>p.id===id);if(!old||draft.sourceKey!==sourceKey||!canEditFloorFixture(old))return reject("Select a local cabinet.");
 const prior=cabinetOptions(old);if(!prior)return reject("Select a cabinet, vanity or island.");
 const options={...prior,...patch};if(!validCabinetOptions(options))return reject("Cabinet dimensions or finishes outside design limits.");
 if(JSON.stringify(prior)===JSON.stringify(options))return reject("Cabinet unchanged.");
 if(draft.items.some(p=>p.hostId===worktopId(id))&&(options.widthM!==prior.widthM||options.heightM!==prior.heightM||options.depthM!==prior.depthM))return reject("Remove attached worktop fittings before resizing this cabinet.");
 const peers=walls.filter(w=>w.levelId===old.hostId.slice("draft-floor:".length)&&w.scopeKey===sourceKey);
 const exterior=peers.filter(isExteriorBoundaryWall);const ring=previewFixtureOutline((exterior.length?exterior:peers) as import("./buildPlacement.ts").PlacedWall[]);
 if(!ring)return reject("Close the local floor outline first.");
 const next={...old,cabinet:options},r=fixtureRect(next)!;
 for(const x of [r.left,r.right])for(const z of [r.front,r.back])if(!pointInsideLocalFloor([x,next.point[1],z],ring.points))return reject("Cabinet would extend beyond the floor.");
 if((options.widthM!==prior.widthM||options.depthM!==prior.depthM)&&(peers.some(w=>crossesRect(w,r))||draft.items.some(p=>{if(p.id===id||p.hostId!==old.hostId)return false;const q=fixtureRect(p);return !!q&&r.left<q.right-.001&&r.right>q.left+.001&&r.front<q.back-.001&&r.back>q.front+.001;})))return reject("Cabinet would cross a wall or fitting.");
 return {draft:checkpoint(draft,draft.items.map(p=>p===old?next:p)),reason:"Cabinet updated."};
}
export type ItemDraft = { sourceKey: string; items: PlacedItem[]; history: PlacedItem[][]; future?: PlacedItem[][] };
export const emptyItemDraft = (sourceKey: string): ItemDraft => ({ sourceKey, items: [], history: [] });

export const makeItemHostId = (target: string, id: string) => target + ":" + id;
export const ceilingDraftHostId = (proposalId: string) => makeItemHostId("draft-ceiling", proposalId);
export const openingHostId = (proposalId: string, openingId: string) =>
  "opening:" + JSON.stringify([proposalId, openingId]);

export function worktopId(fixtureId: string) {
  return "worktop:" + fixtureId;
}

export function makesWorktop(item: CatalogueItem) {
  return item.visual.kind === "fixture" && ["vanity", "cabinet", "bench"].includes(item.visual.shape)
    && item.visual.heightM < 1.3;
}

export function openingFitMessage(item: CatalogueItem, opening: OpeningSize | undefined) {
  if (item.visual.kind === "opening-style") {
    if (item.visual.type === "door") return opening?.door ? null : "Choose a draft door opening.";
    return opening?.window ? null : "Choose a draft window opening.";
  }
  if (item.visual.kind !== "entry" && item.group !== "doors") return null;
  if (!opening?.door) return "Choose an opening placed with the Door tool.";
  if (item.visual.kind !== "entry") return null;
  const { minWidthM, minHeightM } = item.visual;
  if (!Number.isFinite(opening.widthM) || !Number.isFinite(opening.heightM) ||
      opening.widthM + 0.000001 < minWidthM || opening.heightM + 0.000001 < minHeightM) {
    return "This entry style needs at least " + Math.round(minWidthM * 1000) + " × " +
      Math.round(minHeightM * 1000) + " mm.";
  }
  return null;
}

export function timberFitsWall(spec: TimberVisual, point: Vector, turn: number, wall?: WallSection) {
  if (spec.mount === "post") return true;
  if (!wall) return false;
  const length = planLength(wall.start, wall.end);
  if (length < 0.000001) return false;
  const dx = (wall.end[0] - wall.start[0]) / length, dz = (wall.end[1] - wall.start[1]) / length;
  const x = point[0] - wall.start[0], z = point[2] - wall.start[1];
  const centre = x * dx + z * dz;
  const across = Math.abs(x * dz - z * dx);
  const vertical = turn % 2 === 0;
  const halfRun = (vertical ? spec.widthM : spec.lengthM) / 2;
  const halfHeight = (vertical ? spec.lengthM : spec.widthM) / 2;
  const left = centre - halfRun, right = centre + halfRun;
  const bottom = point[1] - halfHeight, top = point[1] + halfHeight;
  const margin = 0.000001;
  return across < 0.001 && left >= -margin && right <= length + margin &&
    bottom >= -margin && top <= wall.heightM + margin &&
    !wall.apertures.some(hole => left < hole.to - margin && right > hole.from + margin &&
      bottom < hole.top - margin && top > hole.bottom + margin);
}

/** Local rectangular fitting must fit the actual wall face, not merely its centre point. */
export function splashbackFitsWall(spec:Extract<ItemVisual,{kind:"fixture"}>,point:Vector,turn:number,wall?:WallSection){
 if(spec.shape!=="splashback"||!wall||!Number.isInteger(turn)||turn<0||turn>3)return false;
 const dimensions={kind:"timber",profile:"square",mount:"face",widthM:spec.widthM,lengthM:spec.heightM,depthM:spec.depthM,color:spec.color,grain:0} as const;
 return timberFitsWall(dimensions,point,turn,wall);
}

export function itemGuide(item: CatalogueItem) {
  if(item.visual.kind==="fixture"&&item.visual.shape==="splashback")return "Aim at the centre of an independent splashback on a local wall.";
  if (item.visual.kind === "entry") return "Aim at an opening placed with the Door tool.";
  if (item.visual.kind === "opening-style") return item.visual.type === "door"
    ? "Aim at a draft door opening." : "Aim at a draft window opening.";
  if (item.visual.kind === "roof-component") return "Aim near a matching edge of the source roof.";
  if (item.group === "flyovers") return "Aim at the outside face of the wall the patio will extend from.";
  if (item.visual.kind === "timber" && item.visual.mount === "face") return "Aim at the centre of the timber on a wall face.";
  const target = item.targets;
  if (target.includes("wall") && target.includes("ceiling")) return "Aim at a wall or ceiling.";
  switch (target[0]) {
    case "wall": return "Aim at a wall face.";
    case "floor": return "Aim at a floor.";
    case "ceiling": return "Aim at the underside of a ceiling.";
    case "roof": return "Aim at the top of a source-backed roof face.";
    case "opening": return "Aim at a door or frame you drafted.";
    case "site": return "Aim at the outdoor draft site plane.";
    case "worktop": return "Aim at a worktop. You can place a vanity or base cabinet first.";
  }
}

function surfaceSlot(placement: PlacedItem, item: CatalogueItem) {
  const visual = item.visual;
  if (visual.kind === "fixture" || visual.kind === "timber" || visual.kind === "design-assembly") return null;
  if (visual.kind === "opening-style") {
    if (visual.type === "door") return JSON.stringify([placement.hostId, "entry"]);
    const side = visual.type === "covering" ? placement.side : 1;
    return JSON.stringify([placement.hostId, visual.type, side]);
  }
  if (visual.kind === "entry") return JSON.stringify([placement.hostId, "entry"]);
  if (visual.kind === "roof-component") return JSON.stringify([placement.roofEdgeKey, visual.component]);
  const side = placement.target === "wall" || placement.target === "opening" ? placement.side : 1;
  return JSON.stringify([placement.hostId, side, visual.kind === "trim" ? "trim" : visual.slot]);
}

function checkpoint(draft: ItemDraft, items: PlacedItem[]) {
  return { ...draft, items, history: [...draft.history, draft.items].slice(-32), future: [] };
}

export function placeItem(
  draft: ItemDraft, sourceKey: string, id: string, itemId: string, hit: ItemHit, turn: number,
): ItemDraft {
  const item = getCatalogueItem(itemId);
  const vertices = [...hit.point, ...hit.normal];
  const magnitude = Math.hypot(...hit.normal);
  if (draft.sourceKey !== sourceKey || !item?.targets.includes(hit.target) ||
      !hit.hostId || !id || (hit.side !== 1 && hit.side !== -1) || !vertices.every(Number.isFinite) || magnitude < 0.99 || magnitude > 1.01 ||
      !Number.isInteger(turn) || turn < 0 || turn > 3 ||
      draft.items.some(entry => entry.id === id)) return draft;
  if (hit.target === "opening" && openingFitMessage(item, hit.opening)) return draft;
  if (hit.target === "worktop" && !draft.items.some(entry => {
    const parent = getCatalogueItem(entry.itemId);
    return worktopId(entry.id) === hit.hostId && parent && makesWorktop(parent);
  })) return draft;
  if (hit.target === "roof" && hit.normal[1] <= 0.001) return draft;
  if (item.visual.kind === "roof-component" && !hit.roofEdgeKey) return draft;
  const entry = { ...hit, id, itemId, turn };
  const slot = surfaceSlot(entry, item);
  let items = draft.items;
  if (slot) {
    items = items.filter(previous => {
      const old = getCatalogueItem(previous.itemId);
      return !old || surfaceSlot(previous, old) !== slot;
    });
    if (items.length < draft.items.length && draft.items.some(previous => !items.includes(previous) &&
      previous.itemId === itemId)) return draft;
  } else if (items.some(previous => previous.hostId === entry.hostId && previous.itemId === itemId &&
    previous.side === entry.side && previous.turn === entry.turn &&
    Math.hypot(...previous.point.map((p, index) => p - hit.point[index])) <= 0.01)) {
    return draft;
  }
  if (items.length >= 300) return draft;
  return checkpoint(draft, [...items, entry]);
}

/** Batch paint is all-or-nothing, with one undo entry and no intermediate
 * states. Both face identity and existing unrelated finishes are retained. */
export function applyWallPaintBatch(draft:ItemDraft,sourceKey:string,itemId:string,hits:readonly {id:string;hit:ItemHit}[],accept:(items:PlacedItem[],changedIds:string[])=>boolean):ItemDraft{
 const item=getCatalogueItem(itemId);
 if(draft.sourceKey!==sourceKey||item?.group!=="paint"||item.visual.kind!=="surface"||!hits.length)return draft;
 const seen=new Set<string>(),changedIds:string[]=[];
 let next=draft;
 for(const {id,hit} of hits){
  if(hit.target!=="wall"||!hit.hostId.startsWith("draft-wall:"))return draft;
  const slot=JSON.stringify([hit.hostId,hit.side]);
  if(seen.has(slot))return draft;
  seen.add(slot);
  const existing=next.items.find(p=>p.hostId===hit.hostId&&p.side===hit.side&&getCatalogueItem(p.itemId)?.group==="paint");
  if(existing?.itemId===itemId)continue;
  const applied=placeItem(next,sourceKey,id,itemId,hit,0);
  if(applied===next)return draft;
  next=applied;changedIds.push(id);
 }
 return changedIds.length&&accept(next.items,changedIds)?checkpoint(draft,next.items):draft;
}

/** Restore the original surface choices for exactly one host face. This does
 * not remove fixtures, trim, or other finishes on the opposite wall face. */
export function restoreSurfaceFinishes(draft:ItemDraft,baseline:ItemDraft,hit:ItemHit,accept:(items:PlacedItem[],restoredIds:string[])=>boolean):ItemDraft{
 if(draft.sourceKey!==baseline.sourceKey)return draft;
 const matches=(p:PlacedItem)=>{
  if(p.hostId!==hit.hostId||p.target!==hit.target)return false;
  const item=getCatalogueItem(p.itemId);
  if(!item||item.visual.kind!=="surface")return false;
  return (hit.target!=="wall"&&hit.target!=="opening")||p.side===hit.side;
 };
 const originals=baseline.items.filter(matches);
 const current=draft.items.filter(matches);
 if(JSON.stringify(current)===JSON.stringify(originals))return draft;
 const items=[...draft.items.filter(p=>!matches(p)),...originals];
 if(new Set(items.map(p=>p.id)).size!==items.length||items.length>300||!accept(items,originals.map(p=>p.id)))return draft;
 return checkpoint(draft,items);
}

/** Replace only the selected placed fixture colourway, preserving position,
 * dimensions, identity and dependent worktop anchors. */
export function replaceItemFinish(draft:ItemDraft,sourceKey:string,id:string,itemId:string):ItemDraft{
 if(draft.sourceKey!==sourceKey)return draft;
 const entry=draft.items.find(i=>i.id===id),next=getCatalogueItem(itemId),old=entry&&getCatalogueItem(entry.itemId);
 if(!entry||!old||!next||entry.itemId===itemId||!next.targets.includes(entry.target))return draft;
 if(!sameFixtureFamily(old,next))return draft;
 return checkpoint(draft,draft.items.map(i=>i===entry?{...i,itemId}:i));
}
/** Rehost a split wall's finishes and attachments without changing opening IDs.
 * A continuous surface/trim is copied to both sections; point fixtures travel
 * to the section containing their original anchor. */
export function rehostSplitWallItems(draft:ItemDraft,wallId:string,newWallId:string,offsetM:number):ItemDraft|null{
 const left=makeItemHostId("draft-wall",wallId),right=makeItemHostId("draft-wall",newWallId);
 if(!Number.isFinite(offsetM)||offsetM<=0||!newWallId||newWallId===wallId)return null;
 const items:PlacedItem[]=[];
 for(const p of draft.items){
  if(p.hostId!==left){items.push(p);continue;}
  const item=getCatalogueItem(p.itemId);
  if(!item)return null;
  if(item.visual.kind==="surface"||item.visual.kind==="trim"){
   const anchor=p.anchor?.kind==="wall"?p.anchor:undefined;
   items.push({...p,...(anchor?{anchor:{kind:"wall",offsetM:Math.min(anchor.offsetM,offsetM/2)}}:{})});
   items.push({...p,id:p.id+"-split-"+newWallId,hostId:right,...(anchor?{anchor:{kind:"wall",offsetM:0}}:{})});continue;
  }
  if(p.anchor?.kind!=="wall")return null;
  if(p.anchor.offsetM>=offsetM)items.push({...p,hostId:right,anchor:{kind:"wall",offsetM:p.anchor.offsetM-offsetM}});
  else items.push(p);
 }
 if(items.length>250||new Set(items.map(p=>p.id)).size!==items.length)return null;
 return {...draft,items};
}
export function rehostSplitOpeningItems(draft:ItemDraft,wallId:string,newWallId:string,moved:readonly string[]):ItemDraft{
 const ids=new Map(moved.map(id=>[openingHostId(wallId,id),openingHostId(newWallId,id)]));
 return {...draft,items:draft.items.map(p=>ids.has(p.hostId)?{...p,hostId:ids.get(p.hostId)!}:p)};
}
export const localFloorHostId=(levelId:string)=>makeItemHostId("draft-floor",levelId);
function pointInsideLocalFloor(p:Vector,points:readonly [number,number][]){
 let inside=false;
 for(let i=0,j=points.length-1;i<points.length;j=i++){
  const a=points[i],b=points[j];
  if((a[1]>p[2])!==(b[1]>p[2])&&p[0]<(b[0]-a[0])*(p[2]-a[1])/(b[1]-a[1])+a[0])inside=!inside;
 }
 return inside&&Math.abs(p[1]-.002)<.03;
}

export function removeItem(draft: ItemDraft, id: string) {
  if (!draft.items.some(item => item.id === id)) return draft;
  return checkpoint(draft, draft.items.filter(item => item.id !== id && item.hostId !== worktopId(id)));
}

export function undoItem(draft: ItemDraft) {
  const items = draft.history.at(-1);
  return items ? { ...draft, items, history: draft.history.slice(0, -1),
    future: [...(draft.future ?? []), draft.items].slice(-32) } : draft;
}

export function redoItem(draft: ItemDraft) {
  const items = draft.future?.at(-1);
  return items ? { ...checkpoint(draft, items), future: draft.future!.slice(0, -1) } : draft;
}

export function currentItemPlacements(
  items: readonly PlacedItem[], manifest: SceneManifest, walls: WallVisual[], demo: boolean,
  ceilings: readonly CeilingDraft[] = [],
) {
  const hosts = new Map<string, ItemTarget>([[SITE_HOST_ID, "site"]]);
  const openingSizes = new Map<string, OpeningSize>();
  const ceilingByHost = new Map(ceilings.map(ceiling => [ceilingDraftHostId(ceiling.proposalId), ceiling]));
  for (const [hostId] of ceilingByHost) hosts.set(hostId, "ceiling");
  const edgeMap = items.some(item => item.roofEdgeKey) ? roofEdges(manifest.sourceSurfaces ?? []) : new Map();
  const wallSections = new Map<string, WallSection>();
  for (const row of manifest.objects) {
    const shape = row.geometry;
    if (row.objectType === "wall" && shape?.kind === "wallFace" && shape.heightM > 0 &&
        planLength(shape.start, shape.end) > 0.000001) {
      const id = makeItemHostId("wall", row.objectId);
      hosts.set(id, "wall");
      wallSections.set(id, { start: shape.start, end: shape.end, heightM: shape.heightM, apertures: [] });
    }
  }
  for (const surface of manifest.sourceSurfaces ?? []) {
    hosts.set(makeItemHostId(surface.kind, surface.surfaceId), surface.kind);
  }
  if (demo) for (const room of ["west", "east"]) {
    hosts.set(makeItemHostId("floor", "demo-" + room), "floor");
    hosts.set(makeItemHostId("ceiling", "demo-" + room), "ceiling");
  }
  const distinct = new Map(walls.map(wall => [wall.proposalId, wall]));
  for (const wall of distinct.values()) {
    if (!validWallLength(planLength(wall.start, wall.end)) || wall.heightM <= 0) continue;
    const wallId = makeItemHostId("draft-wall", wall.proposalId);
    const apertures: WallSection["apertures"] = [];
    hosts.set(wallId, "wall");
    wallSections.set(wallId, { start: wall.start, end: wall.end, heightM: wall.heightM, apertures });
    const sorted = openingsApart((wall.openings ?? []).filter(opening => openingFits(wall, opening)));
    for (const opening of sorted) {
      const end = opening.offsetM + opening.widthM;
      apertures.push({ from: opening.offsetM, to: end, bottom: opening.sillHeightM,
        top: opening.sillHeightM + opening.heightM });
      const id = openingHostId(wall.proposalId, opening.openingId);
      hosts.set(id, "opening");
      openingSizes.set(id, { widthM: opening.widthM, heightM: opening.heightM,
        door: opening.openingKind === "door", window: opening.openingKind === "window" });
    }
  }
  const localFloors=new Map<string,ReturnType<typeof localOutline>>();
  for(const levelId of new Set(walls.map(w=>w.levelId))){
    const peers=walls.filter(w=>w.levelId===levelId) as import("./buildPlacement.ts").PlacedWall[];
    const external=peers.filter(isExteriorBoundaryWall);
    const ring=previewFixtureOutline(external.length?external:peers);
    if(ring){const id=localFloorHostId(levelId);hosts.set(id,"floor");localFloors.set(id,ring);}
  }
  const roomFloors=new Map<string,CeilingDraft>();
  for(const c of [...ceilings,...subdivideFloorRegions(ceilings,walls)]){const ring=localFloors.get(localFloorHostId(c.levelId));if(ring){const id=roomFloorHostId(c.proposalId);hosts.set(id,"floor");roomFloors.set(id,c);}}
  const retained=items.flatMap(entry => {
    let placement = entry;
    // Saved drafts cannot bypass surface compatibility or source-host binding.
    if (hosts.get(entry.hostId) !== entry.target) return [];
    const localFloor=localFloors.get(entry.hostId);
    const item = getCatalogueItem(entry.itemId);
    if(localFloor&&!pointInsideLocalFloor(entry.point,localFloor.points))return [];
    const room=roomFloors.get(entry.hostId);
    if(room){
      if(!item||item.visual.kind!=="surface")return [];
      const ring=localFloors.get(localFloorHostId(room.levelId))!;
      // A room finish belongs to its stable region host, not a stale world
      // coordinate. Re-anchor only when the old sample no longer fits.
      if(!roomFloorContains(room,entry.point[0],entry.point[2])||!pointInsideLocalFloor([entry.point[0],.002,entry.point[2]],ring.points)){
        const centre=roomFloorCentre(room);
        if(!roomFloorContains(room,...centre)||!pointInsideLocalFloor([centre[0],.002,centre[1]],ring.points))return [];
        placement={...entry,point:[centre[0],.006,centre[1]]};
      }
    }
    if (!item || !item.targets.includes(entry.target) ||
        (entry.target === "opening" && openingFitMessage(item, openingSizes.get(entry.hostId)))) return [];
    if (entry.target === "roof" && (!Array.isArray(entry.normal) || entry.normal.length !== 3 ||
        !entry.normal.every(Number.isFinite) || entry.normal[1] <= 0.001)) return [];
    if (item.visual.kind === "roof-component") {
      const edges = edgeMap.get(entry.hostId.slice("roof:".length));
      const edge = edges?.find((candidate: import("./roofComponents.ts").RoofEdge) => candidate.key === entry.roofEdgeKey);
      if (!edge || !roofEdgeFits(item.visual, edge)) return [];
    }
    if (entry.anchor?.kind === "wall") {
      const section = wallSections.get(entry.hostId);
      const offset = entry.anchor.offsetM;
      if (!section || !Number.isFinite(offset)) return [];
      const projection = projectOnWall({ ...section, scopeKey: "", proposalId: "", levelId: "" },
        section.end);
      const height = entry.point[1];
      if (offset < 0 || offset > projection.length + 0.000001 || height > section.heightM ||
          section.apertures.some(opening => offset > opening.from && offset < opening.to &&
            height >= opening.bottom && height <= opening.top)) return [];
      const dx = (section.end[0] - section.start[0]) / projection.length;
      const dz = (section.end[1] - section.start[1]) / projection.length;
      placement = { ...entry, point: [section.start[0] + dx * offset, height, section.start[1] + dz * offset],
        normal: [dz * entry.side, 0, -dx * entry.side] };
    } else if (entry.anchor?.kind === "ceiling") {
      const ceiling = ceilingByHost.get(entry.hostId);
      const { xFraction, zFraction } = entry.anchor;
      if (!ceiling || ![xFraction, zFraction].every(n => Number.isFinite(n) && n >= 0 && n <= 1)) return [];
      const [start, end] = [ceiling.start, ceiling.end];
      placement = { ...entry, point: [
        Math.min(start[0], end[0]) + Math.abs(end[0] - start[0]) * xFraction,
        ceiling.heightM, Math.min(start[1], end[1]) + Math.abs(end[1] - start[1]) * zFraction,
      ] };
      if(ceiling.polygon&&!roomFloorContains(ceiling,placement.point[0],placement.point[2])){
        const centre=roomFloorCentre(ceiling);
        if(!roomFloorContains(ceiling,...centre))return [];
        placement={...placement,point:[centre[0],ceiling.heightM,centre[1]]};
      }
      // Under a sloping ceiling the fitting hangs where the ceiling is over it, not at its low edge.
      const [px,,pz]=placement.point;
      const over=(x:number,z:number)=>ceilingProfileOffset(ceiling,x,z);
      placement={...placement,point:[px,ceiling.heightM+over(px,pz),pz]};
      // Lights and grilles lie flat on the slope. A fan or pendant has a ball joint and still hangs straight down.
      const hangs=item?.visual.kind==="fixture"&&["ceiling-fan","pendant"].includes(item.visual.shape);
      if(ceiling.profile&&!hangs){
        const e=.02,dx=(over(px+e,pz)-over(px-e,pz))/(2*e),dz=(over(px,pz+e)-over(px,pz-e))/(2*e),l=Math.hypot(dx,1,dz);
        placement={...placement,normal:[dx/l,-1/l,dz/l]};
      }
    }
    if (item.visual.kind === "timber" && !timberFitsWall(item.visual, placement.point, entry.turn, wallSections.get(entry.hostId)))
      return [];
    if(item.visual.kind==="fixture"&&item.visual.shape==="splashback"&&(!entry.hostId.startsWith("draft-wall:")||!splashbackFitsWall(item.visual,placement.point,entry.turn,wallSections.get(entry.hostId))))return [];
    if (makesWorktop(item)) hosts.set(worktopId(entry.id), "worktop");
    return [placement];
  });
  // Render derived child finishes without mutating the saved catalogue. An
  // explicit child choice overrides inherited parent material on that child.
  const regions=subdivideFloorRegions(ceilings,walls);
  const childIds=new Set(regions.map(c=>roomFloorHostId(c.proposalId)));
  const inherited=retained.flatMap(entry=>{
    if(!entry.hostId.startsWith("draft-room-floor:")||childIds.has(entry.hostId))return [entry];
    return regions.filter(c=>roomFloorHostId(c.proposalId).startsWith(entry.hostId+"|")).filter(c=>!retained.some(p=>p.hostId===roomFloorHostId(c.proposalId))).map(c=>({...entry,hostId:roomFloorHostId(c.proposalId),point:[roomFloorCentre(c)[0],.006,roomFloorCentre(c)[1]] as Vector}));
  });
  return inherited;
}

export type ItemScheduleRow = {
  itemId: string; name: string; category: string; placements: number;
};

export function itemSchedule(items: readonly PlacedItem[]): ItemScheduleRow[] {
  const rows = new Map<string, ItemScheduleRow>();
  for (const placement of items) {
    const choice = getCatalogueItem(placement.itemId);
    if (!choice) continue;
    const row = rows.get(choice.id);
    if (row) row.placements++;
    else rows.set(choice.id, { itemId: choice.id, name: choice.label,
      category: catalogueGroupLabel(choice.group), placements: 1 });
  }
  return [...rows.values()].sort((a, b) => a.category.localeCompare(b.category) || a.name.localeCompare(b.name));
}

export function itemScheduleCsv(rows: ItemScheduleRow[]) {
  const quote = (value: string) => '"' + value.replaceAll('"', '""') + '"';
  return ["Category,Item,Selections", ...rows.map(row => [
    quote(row.category), quote(row.name), String(row.placements),
  ].join(","))].join("\r\n") + "\r\n";
}

/** Local-design fixture editing only; no modification of source-owned geometry. */
export type FixtureEdge="WIDTH"|"DEPTH"|"HEIGHT";
/** Side grips move one edge, not both. Height is always anchored to its floor. */
export function fixtureEdgeResize(entry:PlacedItem,axis:FixtureEdge,opposite:boolean,amount:number):PlacedItem|null{
 const v=getCatalogueItem(entry.itemId)?.visual;if(v?.kind!=="fixture"||!["WIDTH","DEPTH","HEIGHT"].includes(axis)||!Number.isFinite(amount)||axis==="HEIGHT"&&opposite)return null;
 const c=cabinetOptions(entry),s=c??entry.fixtureSize??{widthM:v.widthM,heightM:v.heightM,depthM:v.depthM};
 const key=axis==="WIDTH"?"widthM":axis==="DEPTH"?"depthM":"heightM",round=(n:number)=>Math.round(n*1000)/1000;
 const size={...s,[key]:round(s[key]+amount)};
 if(c?!validCabinetOptions({...c,...size}):!validFixtureSize(size))return null;
 const angle=(entry.rotationDeg??entry.turn*90)*Math.PI/180;
 if(!Number.isFinite(angle)||!entry.point.every(Number.isFinite))return null;
 const change=(size[key]-s[key])*(opposite?-1:1)/2;
 const dx=axis==="WIDTH"?Math.cos(angle)*change:axis==="DEPTH"?Math.sin(angle)*change:0;
 const dz=axis==="WIDTH"?-Math.sin(angle)*change:axis==="DEPTH"?Math.cos(angle)*change:0;
 const point:Vector=[entry.point[0]+dx,entry.point[1],entry.point[2]+dz];
 return {...entry,point,...(c?{cabinet:{...c,...size}}:{fixtureSize:size})};
}
export function resizeLocalFixtureEdge(draft:ItemDraft,sourceKey:string,previous:PlacedItem,axis:FixtureEdge,opposite:boolean,amount:number,walls:readonly WallVisual[]):{draft:ItemDraft;reason:string}{
 const reject=(reason:string)=>({draft,reason});
 const old=draft.items.find(p=>p.id===previous.id);
 if(draft.sourceKey!==sourceKey||!old||!canEditFloorFixture(old)||JSON.stringify(old)!==JSON.stringify(previous))return reject("Fitting changed during the grab; select it again.");
 if(draft.items.some(p=>p.hostId===worktopId(old.id)))return reject("Remove attached worktop fittings before resizing.");
 const next=fixtureEdgeResize(old,axis,opposite,amount);
 if(!next)return reject("Fitting dimensions outside design limits.");
 if(Math.abs(amount)<.0005||JSON.stringify(next)===JSON.stringify(old))return reject("Fitting unchanged.");
 const {peers,ring}=localFixtureFloor(old,sourceKey,walls);
 if(!ring)return reject("Close the local floor outline first.");
 const clearance=floorFixtureClearance(draft,next,peers,ring.points,old.id);
 if(clearance)return reject(clearance);
 return {draft:checkpoint(draft,draft.items.map(p=>p===old?next:p)),reason:"Fitting edge resized; opposite edge retained."};
}
export type FixtureEdit="rotate"|"left"|"right"|"forward"|"back"|"duplicate"|"move-to"|"transform";
export function canEditFloorFixture(entry:PlacedItem){
 return entry.target==="floor"&&entry.hostId.startsWith("draft-floor:")&&getCatalogueItem(entry.itemId)?.visual.kind==="fixture";
}
type FixtureRect={left:number;right:number;front:number;back:number};
function fixtureRect(entry:PlacedItem):FixtureRect|null{
 const v=getCatalogueItem(entry.itemId)?.visual;if(v?.kind!=="fixture")return null;
 const size=entry.cabinet??entry.fixtureSize??v;
 const a=(entry.rotationDeg??entry.turn*90)*Math.PI/180,c=Math.abs(Math.cos(a)),s=Math.abs(Math.sin(a));
 const w=(c*size.widthM+s*size.depthM)/2,d=(s*size.widthM+c*size.depthM)/2;
 return {left:entry.point[0]-w,right:entry.point[0]+w,front:entry.point[2]-d,back:entry.point[2]+d};
}
function crossesRect(wall:WallVisual,r:FixtureRect){
 // Liang-Barsky clipping of the wall centreline against the fixture envelope.
 // A 5 mm margin rejects even near-contact; not a certified clearance check.
 const p=wall.start,q=wall.end,dx=q[0]-p[0],dz=q[1]-p[1];let lo=0,hi=1;
 for(const [a,b] of [[-dx,p[0]-r.left+.005],[dx,r.right-p[0]+.005],[-dz,p[1]-r.front+.005],[dz,r.back-p[1]+.005]]){
  if(Math.abs(a)<1e-10){if(b<0)return false;continue;}
  const t=b/a;if(a<0)lo=Math.max(lo,t);else hi=Math.min(hi,t);if(lo>hi)return false;
 }
 return true;
}
function localFixtureFloor(entry:PlacedItem,sourceKey:string,walls:readonly WallVisual[]){
 const level=entry.hostId.slice("draft-floor:".length),peers=walls.filter(w=>w.levelId===level&&w.scopeKey===sourceKey);
 const external=peers.filter(isExteriorBoundaryWall);
 const ring=previewFixtureOutline((external.length?external:peers) as import("./buildPlacement.ts").PlacedWall[]);
 return {peers,ring};
}

/** Source-review wall fixture anchor. Check the entire mount against the
 * wall's height and openings, and face the declared room rather than guessing
 * which side of a partition is the wet area. */
export function placeRoomReviewWallFixture(draft:ItemDraft,sourceKey:string,id:string,itemId:string,wall:WallVisual,room:CeilingDraft,offsetM:number,heightM:number,side:1|-1):ItemDraft{
 const item=getCatalogueItem(itemId),v=item?.visual;
 const len=planLength(wall.start,wall.end);
 if(v?.kind!=="fixture"||!item?.targets.includes("wall")||room.scopeKey!==sourceKey||wall.scopeKey!==sourceKey||wall.levelId!==room.levelId||![offsetM,heightM,len].every(Number.isFinite)||len<.05||(side!==1&&side!==-1))return draft;
 const half=v.widthM/2,bottom=heightM-v.heightM/2,top=heightM+v.heightM/2;
 if(offsetM-half<.005||offsetM+half>len-.005||bottom<0||top>wall.heightM)return draft;
 if((wall.openings??[]).some(o=>openingFits(wall,o)&&offsetM+half>o.offsetM&&offsetM-half<o.offsetM+o.widthM&&top>o.sillHeightM&&bottom<o.sillHeightM+o.heightM))return draft;
 const ux=(wall.end[0]-wall.start[0])/len,uz=(wall.end[1]-wall.start[1])/len,x=wall.start[0]+ux*offsetM,z=wall.start[1]+uz*offsetM;
 const nx=uz*side,nz=-ux*side,step=wallAssembly(wall.assembly).thicknessMm/2000+.03;
 if(!roomFloorContains(room,x+nx*step,z+nz*step))return draft;
 return placeItem(draft,sourceKey,id,itemId,{target:"wall",hostId:makeItemHostId("draft-wall",wall.proposalId),point:[x,heightM,z],normal:[nx,0,nz],side,anchor:{kind:"wall",offsetM}},0);
}

/** Room-bound presentation insertion. No source quantities are issued.
 * Validate the complete footprint, real wall faces and floor-height door
 * clearance; a generic whole-house floor is insufficient for auto furnishing. */
export function placeRoomReviewFixture(draft:ItemDraft,sourceKey:string,id:string,itemId:string,hit:ItemHit,turn:number,walls:readonly WallVisual[],room:CeilingDraft,options?:{size?:FixtureSize;cabinet?:CabinetOptions;doorClearance?:number}):ItemDraft{
 if(hit.target!=="floor"||room.scopeKey!==sourceKey||hit.hostId!=="draft-floor:"+room.levelId||getCatalogueItem(itemId)?.visual.kind!=="fixture")return draft;
 if(options?.doorClearance!==undefined&&!Number.isFinite(options.doorClearance))return draft;
 const next=placeItem(draft,sourceKey,id,itemId,hit,turn);if(next===draft)return draft;
 const entry=next.items.find(i=>i.id===id)!;
 if(options?.size){if(cabinetOptions(entry)||!validFixtureSize(options.size))return draft;entry.fixtureSize={...options.size};}
 if(options?.cabinet){if(!cabinetOptions(entry)||!validCabinetOptions(options.cabinet))return draft;entry.cabinet={...options.cabinet};}
 const {peers,ring}=localFixtureFloor(entry,sourceKey,walls),r=fixtureRect(entry);
 if(!ring||!r||floorFixtureClearance(draft,entry,peers,ring.points,null))return draft;
 // Sample entire rectangle, including edge midpoints. Room polygons are
 // source-review regions, not inferred room types or commercial authority.
 for(const x of [r.left,(r.left+r.right)/2,r.right])for(const z of [r.front,(r.front+r.back)/2,r.back])if(!roomFloorContains(room,x,z))return draft;
 const a:Vector=[r.left,0,r.front],b:Vector=[r.right,0,r.front],c:Vector=[r.right,0,r.back],d:Vector=[r.left,0,r.back];
 const clipped=roomFloorVertices([a,b,c,a,c,d],room);
 let insideArea=0;for(let i=0;i+2<clipped.length;i+=3){const [p,q,t]=clipped.slice(i,i+3);insideArea+=Math.abs((q[0]-p[0])*(t[2]-p[2])-(q[2]-p[2])*(t[0]-p[0]))/2;}
 if(Math.abs(insideArea-(r.right-r.left)*(r.back-r.front))>1e-5)return draft;
 for(const w of peers){
  const half=wallAssembly(w.assembly).thicknessMm/2000;
  if(crossesRect(w,{left:r.left-half+.012,right:r.right+half-.012,front:r.front-half+.012,back:r.back+half-.012}))return draft;
  const len=planLength(w.start,w.end);if(len<.05)continue;
  const ux=(w.end[0]-w.start[0])/len,uz=(w.end[1]-w.start[1])/len;
  for(const o of w.openings??[]){
   if(!openingFits(w,o)||o.sillHeightM>.05||o.openingKind==="window")continue;
   const depth=Math.max(.15,Math.min(1.2,options?.doorClearance??.45));
   const a=w.start[0]+ux*o.offsetM,b=w.start[1]+uz*o.offsetM,c=a+ux*o.widthM,e=b+uz*o.widthM;
   // Restrict the path to the aperture plus the local access depth; do
   // not block windows, overhead openings or unrelated room space.
   const marginX=Math.abs(uz)*depth,marginZ=Math.abs(ux)*depth;
   if(r.left<Math.max(a,c)+marginX-.005&&r.right>Math.min(a,c)-marginX+.005&&r.front<Math.max(b,e)+marginZ-.005&&r.back>Math.min(b,e)-marginZ+.005)return draft;
   if(o.openingKind==="door"&&o.doorMechanism==="swing"&&!o.doorSwingUnverified&&o.doorHingeEnd&&o.doorSwingSide){
    const leaf=o.doorLeafWidthM??o.widthM,offset=o.offsetM+(o.widthM-leaf)/2+(o.doorHingeEnd==="end"?leaf:0);
    const hx=w.start[0]+ux*offset,hz=w.start[1]+uz*offset,dir=o.doorHingeEnd==="end"?-1:1,side=o.doorSwingSide==="left"?1:-1;
    const xx=[hx,hx+ux*leaf*dir,hx-uz*leaf*side],zz=[hz,hz+uz*leaf*dir,hz+ux*leaf*side];
    // Axis-aligned conservative sweep envelope of the verified leaf; this
    // prevents a proposed furniture placement inside the 90-degree swing.
    if(r.left<Math.max(...xx)-.005&&r.right>Math.min(...xx)+.005&&r.front<Math.max(...zz)-.005&&r.back>Math.min(...zz)+.005)return draft;
   }
  }
 }
 return next;
}

export function placeReviewFloorFixture(draft:ItemDraft,sourceKey:string,id:string,itemId:string,hit:ItemHit,turn:number,walls:readonly WallVisual[]):ItemDraft{
 if(hit.target!=="floor"||!hit.hostId.startsWith("draft-floor:")||getCatalogueItem(itemId)?.visual.kind!=="fixture")return draft;
 const next=placeItem(draft,sourceKey,id,itemId,hit,turn);
 if(next===draft)return draft;
 const entry=next.items.find(i=>i.id===id)!;
 const {peers,ring}=localFixtureFloor(entry,sourceKey,walls);
 if(!ring||floorFixtureClearance(draft,entry,peers,ring.points,null))return draft;
 return next;
}
function floorFixtureClearance(draft:ItemDraft,next:PlacedItem,peers:readonly WallVisual[],
 floor:PlanPoint[],ignoreId:string|null):string|null{
 const r=fixtureRect(next);
 if(!r)return "Fitting dimensions unavailable.";
 for(const x of [r.left,r.right])for(const z of [r.front,r.back])if(!pointInsideLocalFloor([x,next.point[1],z],floor))return "Fitting would extend outside the local floor.";
 if(peers.some(w=>crossesRect(w,r)))return "Fitting would cross a wall.";
 for(const entry of draft.items){
  if(entry.id===ignoreId||entry.hostId!==next.hostId)continue;
  const other=fixtureRect(entry);
  if(other&&r.left<other.right-.001&&r.right>other.left+.001&&r.front<other.back-.001&&r.back>other.front+.001)return "Fitting would overlap another floor-mounted fitting.";
 }
 return null;
}

export function originalLocalFixture(draft:ItemDraft,baseline:ItemDraft,id:string):PlacedItem|null{
 if(draft.sourceKey!==baseline.sourceKey)return null;
 const current=draft.items.find(item=>item.id===id),original=baseline.items.find(item=>item.id===id);
 return current&&original&&current!==original&&current.hostId===original.hostId&&
   canEditFloorFixture(current)&&canEditFloorFixture(original)&&
   JSON.stringify(current)!==JSON.stringify(original)?original:null;
}

export function restoreLocalFloorFixture(
 draft:ItemDraft,baseline:ItemDraft,id:string,walls:readonly WallVisual[],
):{draft:ItemDraft;reason:string}{
 const original=originalLocalFixture(draft,baseline,id);
 if(!original)return {draft,reason:"No original fitting is available for this selection."};
 const {peers,ring}=localFixtureFloor(original,draft.sourceKey,walls);
 if(!ring)return {draft,reason:"Close the local floor outline first."};
 const clearance=floorFixtureClearance(draft,original,peers,ring.points,id);
 if(clearance)return {draft,reason:clearance};
 return {draft:checkpoint(draft,draft.items.map(item=>item.id===id?original:item)),
  reason:"Original fitting restored. Undo brings back your edit."};
}

export function editLocalFloorFixture(draft:ItemDraft,sourceKey:string,id:string,action:FixtureEdit,walls:readonly WallVisual[],newId?:string,move?:{from:Vector;to:[number,number]},transform?:{size?:FixtureSize;rotationDeg?:number}):{draft:ItemDraft;reason:string}{
 const reject=(reason:string)=>({draft,reason});
 const old=draft.items.find(p=>p.id===id);
 if(draft.sourceKey!==sourceKey||!old||!canEditFloorFixture(old))return reject("Select a floor-mounted fitting on an editable local floor.");
 if(!["rotate","left","right","forward","back","duplicate","move-to","transform"].includes(action))return reject("Unknown fitting edit.");
 const {peers,ring}=localFixtureFloor(old,sourceKey,walls);
 if(!ring)return reject("Close the local floor outline first.");
 const rect=fixtureRect(old);if(!rect)return reject("Fitting dimensions unavailable.");
 const duplicate=action==="duplicate";
 if(duplicate&&(!newId||draft.items.length>=300||draft.items.some(p=>p.id===newId)))return reject("Cannot add another fitting.");
 if(duplicate&&draft.items.some(p=>p.hostId===worktopId(id)))return reject("Copy fittings with attached worktop items individually.");
 const next:PlacedItem={...old,id:duplicate?newId!:old.id,point:[...old.point]};
 if(action==="move-to"){
  if(!move||!move.to.every(n=>Number.isFinite(n)&&Math.abs(n)<=10000)||move.from.some((n,i)=>Math.abs(n-old.point[i])>1e-6))return reject("Fitting changed during the grab; select it again.");
  next.point[0]=move.to[0];next.point[2]=move.to[1];
  if(Math.hypot(next.point[0]-old.point[0],next.point[2]-old.point[2])<.025)return reject("Hold trigger and move the fitting to a new position.");
 }else if(action==="transform"){
  if(!transform||(!transform.size&&transform.rotationDeg===undefined)||transform.size&&!validFixtureSize(transform.size)||transform.rotationDeg!==undefined&&!Number.isFinite(transform.rotationDeg))return reject("Invalid fitting transform.");
  if(transform.size&&(cabinetOptions(old)||draft.items.some(p=>p.hostId===worktopId(id))))return reject("Use cabinet dimensions or remove attached fittings first.");
  if(transform.rotationDeg!==undefined&&draft.items.some(p=>p.hostId===worktopId(id)))return reject("Remove attached worktop fittings before free rotation.");
  if(transform.size)next.fixtureSize=transform.size;
  if(transform.rotationDeg!==undefined)next.rotationDeg=((transform.rotationDeg%360)+360)%360;
 }else if(action==="rotate"){next.turn=(old.turn+1)%4;if(old.rotationDeg!==undefined)next.rotationDeg=(old.rotationDeg+90)%360;}
 else if(action==="left")next.point[0]-=.1;
 else if(action==="right")next.point[0]+=.1;
 else if(action==="forward")next.point[2]-=.1;
 else if(action==="back")next.point[2]+=.1;
 else next.point[0]+=rect.right-rect.left+.15;
 next.point=[Math.round(next.point[0]*1000)/1000,next.point[1],Math.round(next.point[2]*1000)/1000];
 const clearance=floorFixtureClearance(draft,next,peers,ring.points,duplicate?null:id);
 if(clearance)return reject(clearance);
 // Keep the original position in the list so worktop children remain bound
 // to their parent and continue to inherit the parent's transform.
 return {draft:checkpoint(draft,duplicate?[...draft.items,next]:draft.items.map(p=>p.id===id?next:p)),reason:action==="transform"?"Fitting dimensions or angle updated.":duplicate?"Fitting duplicated.":action==="rotate"?"Fitting rotated 90°.":action==="move-to"?"Fitting moved.":"Fitting moved 100 mm."};
}

/** Keep unchanged fittings where they fit; relocate only invalid floor fittings.
 * Search bounded nearby positions inside the updated floor, checking the whole
 * fixture envelope and already retained fittings. Never delete a placement. */
export function relocateFloorFixtures(draft:ItemDraft,walls:readonly WallVisual[],levelId?:string,before?:readonly WallVisual[]):ItemDraft|null{
 let items=[...draft.items],changed=false;
 const read=walls.some(w=>w.proposalId.startsWith("design-"));
 // A fitting read off a plan may already touch a wall or its neighbour; only what this edit disturbs is moved.
 const asDrawn=(p:PlacedItem)=>{if(!read||!before)return false;const was=localFixtureFloor(p,draft.sourceKey,before);return !was.ring||!!floorFixtureClearance(draft,p,was.peers,was.ring.points,p.id);};
 const editable=items.filter(p=>canEditFloorFixture(p)&&(!levelId||p.hostId===localFloorHostId(levelId)));
 const pending=editable.filter(p=>{const {peers,ring}=localFixtureFloor(p,draft.sourceKey,walls);return !ring||!!floorFixtureClearance({...draft,items},p,peers,ring.points,p.id);}).filter(p=>!asDrawn(p));
 const pendingIds=new Set(pending.map(p=>p.id));
 // Vacate all invalid positions before relocation, keeping unaffected items fixed.
 items=items.filter(p=>!pendingIds.has(p.id));
 for(const original of pending){
  const {peers,ring}=localFixtureFloor(original,draft.sourceKey,walls);
  if(!ring)return null;
  const working={...draft,items};
  if(!floorFixtureClearance(working,original,peers,ring.points,original.id)){items.push(original);continue;}
  const x0=Math.min(...ring.points.map(p=>p[0])),x1=Math.max(...ring.points.map(p=>p[0])),z0=Math.min(...ring.points.map(p=>p[1])),z1=Math.max(...ring.points.map(p=>p[1]));
  const candidates:PlanPoint[]=[];
  const step=Math.max(.1,(x1-x0)/40,(z1-z0)/40);
  for(let x=x0+step/2;x<x1;x+=step)for(let z=z0+step/2;z<z1;z+=step)candidates.push([x,z]);
  candidates.sort((a,b)=>Math.hypot(a[0]-original.point[0],a[1]-original.point[2])-Math.hypot(b[0]-original.point[0],b[1]-original.point[2]));
  let found:PlacedItem|undefined;
  for(const [x,z] of candidates){
   const next:PlacedItem={...original,point:[Math.round(x*1000)/1000,original.point[1],Math.round(z*1000)/1000]};
   if(!floorFixtureClearance(working,next,peers,ring.points,original.id)){found=next;break;}
  }
  if(!found){if(read){items.push(original);continue;}return null;}
  items.push(found);changed=true;
 }
 const byId=new Map(items.map(p=>[p.id,p]));
 return changed?{...draft,items:draft.items.map(p=>byId.get(p.id)??p)}:draft;
}

/** Reconcile explicit room finishes after topology changes. Preserve existing
 * host IDs when possible; otherwise use the old region and its sample point.
 * Reject ambiguous merges of different finishes rather than discard a choice. */
export function retainRoomFinishes(draft:ItemDraft,beforeCeilings:readonly CeilingDraft[],beforeWalls:readonly WallVisual[],afterCeilings:readonly CeilingDraft[],afterWalls:readonly WallVisual[]):ItemDraft|null{
 const old=subdivideFloorRegions(beforeCeilings,beforeWalls),next=subdivideFloorRegions(afterCeilings,afterWalls);
 const oldById=new Map([...beforeCeilings,...old].map(c=>[roomFloorHostId(c.proposalId),c]));
 const nextById=new Map(next.map(c=>[roomFloorHostId(c.proposalId),c]));
 const occupied=new Map<string,string>();
 const items:PlacedItem[]=[];
 let changed=false;
 for(const p of draft.items){
  if(p.hostId.startsWith("draft-floor:")&&getCatalogueItem(p.itemId)?.visual.kind==="surface"){
   const levelId=p.hostId.slice("draft-floor:".length);
   const ringFor=(walls:readonly WallVisual[])=>{const local=walls.filter(w=>w.levelId===levelId&&w.scopeKey===draft.sourceKey);const exterior=local.filter(isExteriorBoundaryWall);return previewFixtureOutline((exterior.length?exterior:local) as import("./buildPlacement.ts").PlacedWall[]);};
   const prev=ringFor(beforeWalls),next=ringFor(afterWalls);
   if(!prev||!pointInsideLocalFloor(p.point,prev.points)){items.push(p);continue;}
   if(!next)return null;
   if(pointInsideLocalFloor(p.point,next.points)){items.push(p);continue;}
   const centre=roomFloorCentre({proposalId:"floor",scopeKey:draft.sourceKey,levelId,heightM:0,start:next.points[0],end:next.points[1],polygon:next.points});
   if(!pointInsideLocalFloor([centre[0],.002,centre[1]],next.points))return null;
   items.push({...p,point:[centre[0],.002,centre[1]]});changed=true;continue;
  }
  if(!p.hostId.startsWith("draft-room-floor:")){items.push(p);continue;}
  const material=getCatalogueItem(p.itemId);
  if(material?.visual.kind!=="surface")return null;
  const source=oldById.get(p.hostId);
  if(!source)return null;
  let candidates=next.filter(c=>c.scopeKey===source.scopeKey&&c.levelId===source.levelId&&
   (c.proposalId===source.proposalId||c.proposalId.startsWith(source.proposalId+"|")));
  if(!candidates.length){
   const root=beforeCeilings.find(c=>source.proposalId===c.proposalId||source.proposalId.startsWith(c.proposalId+"|"));
   candidates=next.filter(c=>root&&(c.proposalId===root.proposalId||c.proposalId.startsWith(root.proposalId+"|"))&&roomFloorContains(c,p.point[0],p.point[2]));
  }
  if(!candidates.length)return null;
  candidates.sort((a,b)=>Number(roomFloorContains(b,p.point[0],p.point[2]))-Number(roomFloorContains(a,p.point[0],p.point[2]))||a.proposalId.localeCompare(b.proposalId));
  // A parent finish continues to inherit into all descendants. Explicit child
  // overrides remain authoritative; unrelated conflicting merges are refused.
  const exact=nextById.get(p.hostId);
  const target=exact??candidates[0],host=roomFloorHostId(target.proposalId);
  if(occupied.has(host)&&occupied.get(host)!==p.itemId)return null;
  occupied.set(host,p.itemId);
  if(candidates.length>1&&!exact&&candidates.every(c=>c.proposalId.startsWith(source.proposalId+"|"))){
   items.push(p);continue;
  }
  if(host===p.hostId){items.push(p);continue;}
  const centre=roomFloorCentre(target);
  items.push({...p,hostId:host,point:[centre[0],.006,centre[1]]});changed=true;
 }
 return changed?{...draft,items}:draft;
}

export type FixtureGroupEdit={kind:"move";dx:number;dz:number}|{kind:"rotate";degrees:number}|{kind:"resize";field:keyof FixtureSize;delta:number};
/** Evaluate all proposed transforms together before committing one undo entry.
 * Reject if even one fitting loses its local host or collides. */
export function editFixtureGroup(draft:ItemDraft,sourceKey:string,ids:readonly string[],edit:FixtureGroupEdit,walls:readonly WallVisual[]):{draft:ItemDraft;reason:string}{
 const reject=(reason:string)=>({draft,reason});
 const unique=new Set(ids);
 if(draft.sourceKey!==sourceKey||!ids.length||ids.length>100||unique.size!==ids.length)return reject("Invalid fitting group.");
 const selected=draft.items.filter(p=>unique.has(p.id));
 if(selected.length!==ids.length||selected.some(p=>!canEditFloorFixture(p)||p.hostId!==selected[0].hostId))return reject("Select editable fittings on one local floor.");
 const replacements=new Map<string,PlacedItem>();
 for(const p of selected){
  const next:PlacedItem={...p,point:[...p.point]};
  const attached=draft.items.some(item=>item.hostId===worktopId(p.id));
  if(edit.kind==="move"){
   if(![edit.dx,edit.dz].every(n=>Number.isFinite(n)&&Math.abs(n)<=2))return reject("Invalid group movement.");
   next.point=[Math.round((p.point[0]+edit.dx)*1000)/1000,p.point[1],Math.round((p.point[2]+edit.dz)*1000)/1000];
  }else if(edit.kind==="rotate"){
   if(!Number.isFinite(edit.degrees)||attached)return reject("Group rotation unavailable for attached worktop items.");
   next.rotationDeg=((p.rotationDeg??p.turn*90)+edit.degrees+3600)%360;
  }else{
   if(!["widthM","heightM","depthM"].includes(edit.field)||!Number.isFinite(edit.delta)||attached)return reject("Invalid group resize or attached worktop items.");
   const cabinet=cabinetOptions(p),v=getCatalogueItem(p.itemId)?.visual;
   if(v?.kind!=="fixture")return reject("Fitting dimensions unavailable.");
   const old=cabinet??p.fixtureSize??{widthM:v.widthM,heightM:v.heightM,depthM:v.depthM};
   const size={...old,[edit.field]:Math.round((old[edit.field]+edit.delta)*1000)/1000};
   if(cabinet){const options={...cabinet,...size};if(!validCabinetOptions(options))return reject("Cabinet dimension outside design limits.");next.cabinet=options;}
   else{if(!validFixtureSize(size))return reject("Fitting dimension outside design limits.");next.fixtureSize=size;}
  }
  replacements.set(p.id,next);
 }
 const items=draft.items.map(p=>replacements.get(p.id)??p),candidate={...draft,items};
 for(const next of replacements.values()){
  const {peers,ring}=localFixtureFloor(next,sourceKey,walls);
  if(!ring)return reject("Close the local floor outline first.");
  const reason=floorFixtureClearance(candidate,next,peers,ring.points,next.id);
  if(reason)return reject("Group edit rejected: "+reason);
 }
 return {draft:checkpoint(draft,items),reason:ids.length+" fittings updated · one undo."};
}

/** Rehost catalogue items for exact straight perimeter topology changes.
 * Geometry changes which cannot preserve a unique physical host fail closed.
 * The caller journals geometry and catalogue together. */
export function rehostOutlineItems(draft:ItemDraft,before:readonly WallVisual[],after:readonly WallVisual[]):ItemDraft|null{
 const oldById=new Map(before.map(w=>[w.proposalId,w]));
 const newById=new Map(after.map(w=>[w.proposalId,w]));
 const added=after.filter(w=>!oldById.has(w.proposalId));
 const removed=before.filter(w=>!newById.has(w.proposalId));
 if(!added.length&&!removed.length)return draft;
 const eps=1e-6;
 const contains=(w:WallVisual,p:PlanPoint)=>{
  const q=projectOnWall(w,p);
  return q.distance<=eps&&q.offset>=-eps&&q.offset<=q.length+eps;
 };
 const sameScope=(a:WallVisual,b:WallVisual)=>a.scopeKey===b.scopeKey&&a.levelId===b.levelId;
 const collinear=(a:WallVisual,b:WallVisual)=>{
  const dx=a.end[0]-a.start[0],dz=a.end[1]-a.start[1],len=planLength(a.start,a.end);
  return len>eps&&[b.start,b.end].every(p=>Math.abs((p[0]-a.start[0])*dz-(p[1]-a.start[1])*dx)/len<=eps);
 };
 const items:PlacedItem[]=[];
 for(const p of draft.items){
  const old=before.find(w=>p.hostId===makeItemHostId("draft-wall",w.proposalId));
  const aperture=before.flatMap(w=>(w.openings??[]).map(o=>({w,o}))).find(x=>p.hostId===openingHostId(x.w.proposalId,x.o.openingId));
  if(aperture){
   const hosts=after.filter(w=>sameScope(w,aperture.w)&&w.openings?.some(o=>o.openingId===aperture.o.openingId));
   if(hosts.length!==1)return null;
   const hostId=openingHostId(hosts[0].proposalId,aperture.o.openingId);
   items.push(hostId===p.hostId?p:{...p,hostId});continue;
  }
  if(!old){items.push(p);continue;}
  const retained=newById.get(old.proposalId);
  const candidates=after.filter(w=>sameScope(old,w)&&collinear(old,w)&&
   (contains(old,w.start)&&contains(old,w.end)||contains(w,old.start)&&contains(w,old.end)));
  const split=added.some(w=>candidates.includes(w)),joined=removed.some(w=>sameScope(w,old)&&retained&&collinear(w,retained)&&contains(retained,w.start)&&contains(retained,w.end));
  if(retained&&!split&&!joined){items.push(p);continue;}
  if(!candidates.length||!p.anchor||p.anchor.kind!=="wall")return null;
  const visual=getCatalogueItem(p.itemId)?.visual;if(!visual)return null;
  const len=planLength(old.start,old.end),t=p.anchor.offsetM/len;
  const world:PlanPoint=[old.start[0]+t*(old.end[0]-old.start[0]),old.start[1]+t*(old.end[1]-old.start[1])];
  const continuous=visual.kind==="surface"||visual.kind==="trim";
  const hosts=continuous?candidates:candidates.filter(w=>contains(w,world));
  if(!hosts.length||!continuous&&hosts.length!==1)return null;
  for(let i=0;i<hosts.length;i++){
   const host=hosts[i],q=projectOnWall(host,world);
   const reverse=(old.end[0]-old.start[0])*(host.end[0]-host.start[0])+(old.end[1]-old.start[1])*(host.end[1]-host.start[1])<0;
   const offsetM=continuous?Math.max(0,Math.min(q.length,q.offset)):q.offset;
   items.push({...p,id:i===0?p.id:p.id+"-outline-"+host.proposalId,hostId:makeItemHostId("draft-wall",host.proposalId),side:reverse?(p.side===1?-1:1):p.side,anchor:{kind:"wall",offsetM}});
  }
 }
 if(items.length>250||new Set(items.map(p=>p.id)).size!==items.length)return null;
 // Joining independently finished sections may erase a distinct finish. Reject
 // conflicting finishes rather than silently choosing one.
 const continuous=items.filter(p=>{const v=getCatalogueItem(p.itemId)?.visual;return v?.kind==="surface"||v?.kind==="trim";});
 for(let i=0;i<continuous.length;i++)for(let j=i+1;j<continuous.length;j++){
  const a=continuous[i],b=continuous[j];
  if(a.hostId!==b.hostId||a.side!==b.side)continue;
  const av=getCatalogueItem(a.itemId),bv=getCatalogueItem(b.itemId);
  if(av?.group===bv?.group&&a.itemId!==b.itemId)return null;
 }
 return {...draft,items};
}
