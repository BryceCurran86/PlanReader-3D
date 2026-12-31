import {anyOpeningsClash} from "./openingOverlap.ts";
import {isRoomFinishHint} from "./sourceRoomAppearance.ts";
import {validFloorFinishRegions} from "./floorFinishRegions.ts";
import type {FloorFinishRegion} from "./floorFinishRegions.ts";
import {readDesignStoreys} from "./designStoreys.ts";
import {validCeilingFeatures} from "./ceilingFeatures.ts";
import {outlineArea} from "./localOutline.ts";
import {readServiceConnections} from "./serviceRouteStudy.ts";
import type {ServiceConnection} from "./serviceRouteStudy.ts";
import type {ShellSettings} from "./connectedDraftShell.ts";
import {validRoofOptions} from "./roofPresentation.ts";
import {validCabinetOptions,cabinetOptions,validFixtureSize,canEditFloorFixture} from "./itemPlacement.ts";
import type {CabinetOptions,FixtureSize} from "./itemPlacement.ts";
/**
 * Explicit, opt-in, local browser export/reopen of VR review drafts.
 * This file does not contain original source documents or commercial prices.
 * It never submits a draft to an authenticated publication endpoint.
 */
import { openingFits, validEditedWall, validCeiling, MAX_DRAFT_WALLS, MAX_POLYGON_VERTICES, EMPTY_BUILD } from "./buildPlacement.ts";
import type { BuildState, PlacedWall, CeilingDraft } from "./buildPlacement.ts";
import type { ItemDraft, PlacedItem } from "./itemPlacement.ts";
import { emptyItemDraft } from "./itemPlacement.ts";
import { getCatalogueItem } from "./itemCatalogue.ts";
import { scopeKey } from "./reviewDraft.ts";
import type { SceneManifest } from "./types.ts";
import {isWallAssembly} from "./wallProfiles.ts";
import {validFloorDrop} from "./steppedFloors.ts";
import {readSlabs} from "./independentSlabs.ts";
import type {IndependentSlab} from "./independentSlabs.ts";
import {validSiteBounds,validFence,importSiteBoundary} from "./siteFence.ts";
import type {FenceSettings,SiteBounds} from "./siteFence.ts";
import {validAutoFence,readAutoFence} from "./siteFenceFallback.ts";
import type {AutoFenceSettings} from "./siteFenceFallback.ts";
import {isPairSavedAsOneLeaf} from "./localDoorMotion.ts";

const record=(v:unknown):v is Record<string,unknown> =>
  typeof v==="object" && v!==null && !Array.isArray(v);
const string=(v:unknown):v is string => typeof v==="string" && v.length>0 && v.length<250;
const finite=(v:unknown):v is number => typeof v==="number" && Number.isFinite(v) && Math.abs(v)<=10000;
const vector=(v:unknown,n:number) => Array.isArray(v) && v.length===n && v.every(finite);
const identity=(s:SceneManifest)=>({ ...s.scope });
const scopeKeys=["workspaceId","projectId","documentId","revisionId","snapshotId",
  "sourceSha256","modelRevision"] as const;

function readWall(value:unknown,key:string,levels:ReadonlySet<string>):PlacedWall {
  if(!record(value) || value.scopeKey!==key || !string(value.proposalId) ||
    !string(value.levelId) || !levels.has(value.levelId as string) ||
    !vector(value.start,2) || !vector(value.end,2) || !finite(value.heightM) ||
    !Array.isArray(value.openings) || value.openings.length>100) throw Error("Invalid draft wall");
  const wall=value as unknown as PlacedWall;
  if(wall.assembly!==undefined&&!isWallAssembly(wall.assembly))throw Error("Invalid wall assembly");
  if(!validEditedWall(wall)||wall.floorDropM!==undefined&&(!validFloorDrop(wall.floorDropM)||wall.heightM-wall.floorDropM<.1))throw Error("Invalid draft wall geometry");
  const ids=new Set<string>();
  for(const opening of wall.openings){
    if(!record(opening)||!string(opening.openingId)||ids.has(opening.openingId)||
      !["door","window","passage"].includes(String(opening.openingKind))||
      !openingFits(wall,opening)||(opening.doorHardware!==undefined&&(opening.openingKind!=="door"||!["chrome","matte-black","brushed-brass","brushed-nickel"].includes(opening.doorHardware))))throw Error("Invalid draft opening");
    if(opening.coverings!==undefined&&(!record(opening.coverings)||opening.openingKind==="passage"||Object.entries(opening.coverings).some(([k,v])=>!["frame","jamb-left","jamb-right","architrave-left","architrave-right"].includes(k)||!["painted-timber","clear-timber","powder-coated-aluminium","brushed-metal"].includes(String(v)))))throw Error("Invalid opening coverings");
    if(opening.trimColors!==undefined&&(!record(opening.trimColors)||opening.openingKind==="passage"||Object.entries(opening.trimColors).some(([k,v])=>!["jamb-left","jamb-right","architrave-left","architrave-right"].includes(k)||typeof v!=="number"||!Number.isInteger(v)||v<0||v>0xffffff)))throw Error("Invalid opening trim colours");
    if(opening.frameColor!==undefined&&(!Number.isInteger(opening.frameColor)||opening.frameColor<0||opening.frameColor>0xffffff||opening.openingKind==="passage"))throw Error("Invalid frame colour");
    if(opening.glassFinish!==undefined&&(opening.openingKind!=="window"||!["clear","tinted","frosted"].includes(opening.glassFinish)))throw Error("Invalid glazing finish");
    if(opening.doorHingeEnd!==undefined&&!["start","end"].includes(opening.doorHingeEnd))throw Error("Invalid door hinge");
    if(opening.doorSwingSide!==undefined&&!["left","right"].includes(opening.doorSwingSide))throw Error("Invalid swing side");
    if(opening.doorSwingUnverified!==undefined&&typeof opening.doorSwingUnverified!=="boolean")throw Error("Invalid swing evidence");
    if(opening.doorMotionUnverified!==undefined&&typeof opening.doorMotionUnverified!=="boolean")throw Error("Invalid door motion evidence");
    if(opening.widthUnverified!==undefined&&typeof opening.widthUnverified!=="boolean")throw Error("Invalid opening width evidence");
    if(opening.heightUnverified!==undefined&&typeof opening.heightUnverified!=="boolean")throw Error("Invalid opening height evidence");
    if(opening.sillUnverified!==undefined&&typeof opening.sillUnverified!=="boolean")throw Error("Invalid opening sill evidence");
    if(opening.doorLeafWidthM!==undefined&&(!Number.isFinite(opening.doorLeafWidthM)||opening.doorLeafWidthM<=0||opening.doorLeafWidthM>opening.widthM+.001))throw Error("Invalid door leaf width");
    if(opening.openingKind!=="door"&&(opening.doorHingeEnd!==undefined||opening.doorSwingSide!==undefined||opening.doorSwingUnverified!==undefined||opening.doorMotionUnverified!==undefined||opening.doorLeafWidthM!==undefined))throw Error("Door-only evidence");
    ids.add(opening.openingId);
  }
  if(anyOpeningsClash(wall.openings))throw Error("Overlapping draft openings");
  return {scopeKey:key,proposalId:wall.proposalId,levelId:wall.levelId,
    start:[...wall.start],end:[...wall.end],heightM:wall.heightM,...(wall.endHeightM!==undefined?{endHeightM:wall.endHeightM}:{}),...(wall.floorDropM?{floorDropM:wall.floorDropM}:{}),...(typeof wall.groupId==="string"&&wall.groupId.length<200?{groupId:wall.groupId}:{}),...(typeof wall.splitFrom==="string"&&wall.splitFrom.length<200?{splitFrom:wall.splitFrom}:{}),
    ...(wall.assembly?{assembly:{...wall.assembly}}:{}),
    openings:wall.openings.map(x=>isPairSavedAsOneLeaf(x)?{...x,doorMechanism:"two-panel" as const,doorMotionUnverified:undefined}:x).map(x=>({openingId:x.openingId,openingKind:x.openingKind,
      offsetM:x.offsetM,widthM:x.widthM,heightM:x.heightM,sillHeightM:x.sillHeightM,...(x.widthUnverified!==undefined?{widthUnverified:x.widthUnverified}:{}),...(x.heightUnverified!==undefined?{heightUnverified:x.heightUnverified}:{}),...(x.sillUnverified!==undefined?{sillUnverified:x.sillUnverified}:{}),
      ...(x.doorMechanism!==undefined?{doorMechanism:x.doorMechanism}:{}),...(x.doorHingeEnd!==undefined?{doorHingeEnd:x.doorHingeEnd}:{}),...(x.doorSwingSide!==undefined?{doorSwingSide:x.doorSwingSide}:{}),...(x.doorSwingUnverified!==undefined?{doorSwingUnverified:x.doorSwingUnverified}:{}),...(x.doorMotionUnverified!==undefined?{doorMotionUnverified:x.doorMotionUnverified}:{}),...(x.doorLeafWidthM!==undefined?{doorLeafWidthM:x.doorLeafWidthM}:{}),...(x.doorHardware!==undefined?{doorHardware:x.doorHardware}:{}),...(x.frameColor!==undefined?{frameColor:x.frameColor}:{}),...(x.coverings!==undefined?{coverings:{...x.coverings}}:{}),...(x.trimColors!==undefined?{trimColors:{...x.trimColors}}:{}),...(x.glassFinish!==undefined?{glassFinish:x.glassFinish}:{})}))};
}
function readCeiling(value:unknown,key:string,levels:ReadonlySet<string>):CeilingDraft {
  if(!record(value)||value.scopeKey!==key||!string(value.proposalId)||
    !string(value.levelId)||!levels.has(value.levelId as string)||
    !vector(value.start,2)||!vector(value.end,2)||!finite(value.heightM))
    throw Error("Invalid draft ceiling");
  const ceiling=value as unknown as CeilingDraft;
  if(ceiling.heightM<=0||ceiling.heightM>20||!validCeiling(ceiling.start,ceiling.end))
    throw Error("Invalid ceiling dimensions");
  if(ceiling.polygon!==undefined&&(!Array.isArray(ceiling.polygon)||ceiling.polygon.length>MAX_POLYGON_VERTICES||ceiling.polygon.some(p=>!vector(p,2))||outlineArea(ceiling.polygon)===null))throw Error("Invalid ceiling polygon");
  if(ceiling.previewFloorFinish!==undefined&&!isRoomFinishHint(ceiling.previewFloorFinish))throw Error("Invalid room finish preview");
 if(ceiling.junction!==undefined&&!["cove","square-set","shadowline"].includes(String(ceiling.junction)))throw Error("Invalid ceiling junction");
  if(!validCeilingFeatures(ceiling))throw Error("Invalid ceiling features");
  if(ceiling.floorDropM!==undefined&&!validFloorDrop(ceiling.floorDropM))throw Error("Invalid floor step");
  return {scopeKey:key,proposalId:ceiling.proposalId,levelId:ceiling.levelId,
    start:[...ceiling.start],end:[...ceiling.end],heightM:ceiling.heightM,...(ceiling.floorDropM?{floorDropM:ceiling.floorDropM}:{}),...(ceiling.junction?{junction:ceiling.junction as "cove"|"square-set"|"shadowline"}:{}),...(ceiling.previewFloorFinish?{previewFloorFinish:ceiling.previewFloorFinish}:{}),...(ceiling.profile?{profile:{kind:ceiling.profile.kind,axis:ceiling.profile.axis,riseM:ceiling.profile.riseM,...(ceiling.profile.highSide?{highSide:ceiling.profile.highSide}:{})}}:{}),...(ceiling.polygon?{polygon:ceiling.polygon.map(p=>[...p] as [number,number])}:{}),...(ceiling.features?{features:ceiling.features.map(f=>({id:f.id,u0:f.u0,v0:f.v0,u1:f.u1,v1:f.v1,offsetM:f.offsetM,...(f.finish!==undefined?{finish:f.finish}:{}),...(f.led!==undefined?{led:f.led}:{})}))}:{})};
}
function readGeometry(raw:unknown,key:string,levels:ReadonlySet<string>){
  if(!record(raw)||!Array.isArray(raw.walls)||!Array.isArray(raw.ceilings)||
    raw.walls.length>MAX_DRAFT_WALLS||raw.ceilings.length>MAX_DRAFT_WALLS)
    throw Error("Draft exceeds safe geometry limits");
  const designStoreys=readDesignStoreys(raw.designStoreys,[...levels]);
  const allowed=new Set([...levels,...designStoreys.map(s=>s.id)]);
  const walls=raw.walls.map(value=>readWall(value,key,allowed));
  const ceilings=raw.ceilings.map(value=>readCeiling(value,key,allowed));
  const ids=[...walls.map(x=>x.proposalId),...ceilings.map(x=>x.proposalId)];
  if(new Set(ids).size!==ids.length)throw Error("Duplicate draft IDs");
  const rawRegions=raw.floorFinishRegions??[];
  if(!Array.isArray(rawRegions)||rawRegions.some(r=>!record(r)||!string(r.id)||r.scopeKey!==key||!string(r.levelId)||!allowed.has(r.levelId)||!string(r.itemId)||!Array.isArray(r.polygon)))throw Error("Invalid flooring regions");
  const floorFinishRegions=rawRegions as FloorFinishRegion[];
  if(!validFloorFinishRegions(floorFinishRegions,walls,key))throw Error("Invalid flooring geometry");
  return {walls,ceilings,designStoreys,floorFinishRegions};
}
function readItems(value:unknown,key:string,leftOut?:string[]):PlacedItem[] {
  if(!Array.isArray(value)||value.length>1000)throw Error("Too many saved draft items");
  const ids=new Set<string>();
  if(!leftOut)return value.map(x=>readItem(x,ids));
  const kept:PlacedItem[]=[],refused=new Set<string>();
  for(const x of value){
    try{kept.push(readItem(x,ids));}
    catch{const id=record(x)&&string(x.id)?x.id as string:"unnamed item";leftOut.push(id);if(!ids.has(id))refused.add("worktop:"+id);}
  }
  return kept.filter(x=>{if(!refused.has(x.hostId))return true;leftOut.push(x.id);return false;});
}
function readItem(x:unknown,ids:Set<string>):PlacedItem {
    if(!record(x)||!string(x.id)||ids.has(x.id)||!string(x.itemId)||
      !string(x.hostId)||!getCatalogueItem(x.itemId as string)?.targets.includes(x.target as never)||
      !vector(x.point,3)||!vector(x.normal,3)||![1,-1].includes(x.side as number)||
      Math.abs(Math.hypot(...(x.normal as number[]))-1)>0.01||
      !Number.isInteger(x.turn)||Number(x.turn)<0||Number(x.turn)>3)
      throw Error("Invalid saved catalogue item");
    const anchor=x.anchor;
    if(anchor!==undefined && (!record(anchor) ||
      (anchor.kind==="wall" ? !finite(anchor.offsetM) :
       anchor.kind==="ceiling" ? ![anchor.xFraction,anchor.zFraction].every(
          value=>typeof value==="number" && Number.isFinite(value) && value>=0 && value<=1) : true)))
      throw Error("Invalid saved attachment coordinates");
    const opening=x.opening;
    if(opening!==undefined && (!record(opening)||
      !finite(opening.widthM)||!finite(opening.heightM)||
      opening.widthM<=0||opening.heightM<=0||typeof opening.door!=="boolean"||
      (opening.window!==undefined&&typeof opening.window!=="boolean")))
      throw Error("Invalid saved opening witness");
    if(x.roofEdgeKey!==undefined&&!string(x.roofEdgeKey))
      throw Error("Invalid saved roof edge");
    if(x.fixtureSize!==undefined&&(!record(x.fixtureSize)||!validFixtureSize(x.fixtureSize as unknown as FixtureSize)||!canEditFloorFixture(x as unknown as PlacedItem)||!!cabinetOptions(x as unknown as PlacedItem)))throw Error("Invalid fixture dimensions");
    if(x.rotationDeg!==undefined&&(typeof x.rotationDeg!=="number"||!Number.isFinite(x.rotationDeg)||x.rotationDeg<0||x.rotationDeg>=360||!canEditFloorFixture(x as unknown as PlacedItem)))throw Error("Invalid fixture angle");
    if(x.cabinet!==undefined&&(!record(x.cabinet)||!validCabinetOptions(x.cabinet as unknown as CabinetOptions)||!cabinetOptions(x as unknown as PlacedItem)))throw Error("Invalid cabinet options");
    ids.add(x.id as string);
    return {id:x.id,itemId:x.itemId,hostId:x.hostId,target:x.target,
      point:[...(x.point as number[])],normal:[...(x.normal as number[])],side:x.side,
      turn:x.turn, ...(anchor?{anchor:{...anchor}}:{}),
      ...(opening?{opening:{...opening}}:{}),
      ...(x.roofEdgeKey?{roofEdgeKey:x.roofEdgeKey}:{}),...(x.cabinet?{cabinet:{...(x.cabinet as CabinetOptions)}}:{}),...(x.fixtureSize?{fixtureSize:{...(x.fixtureSize as FixtureSize)}}:{}),...(x.rotationDeg!==undefined?{rotationDeg:x.rotationDeg}:{})} as PlacedItem;
}
export type SavedSite={bounds:SiteBounds|null;fence:FenceSettings;autoFence?:AutoFenceSettings};
export type RestoredVrDraft = {build:BuildState;itemDraft:ItemDraft;site?:SavedSite;slabs:IndependentSlab[];shell?:ShellSettings;services:ServiceConnection[]};
function readSite(raw:unknown,expectedSha:string):SavedSite|undefined{
 if(raw===undefined)return undefined;
 if(!record(raw)||!(raw.bounds===null||record(raw.bounds)&&validSiteBounds(raw.bounds as SiteBounds))||!record(raw.fence)||!validFence(raw.fence as FenceSettings)||raw.autoFence!==undefined&&!validAutoFence(raw.autoFence))throw Error("Invalid local property settings");
 const b=raw.bounds as SiteBounds|null,f=raw.fence as FenceSettings;
 return {bounds:b?(b.evidence?importSiteBoundary({...b.evidence,verticesXZ:b.verticesXZ},expectedSha):{minX:b.minX,maxX:b.maxX,minZ:b.minZ,maxZ:b.maxZ,...(b.verticesXZ?{verticesXZ:b.verticesXZ.map(v=>[v[0],v[1]] as [number,number])}:{})}):null,fence:{style:f.style,heightM:f.heightM,color:f.color,...(f.gates?{gates:f.gates.map(g=>({...g}))}:{})},...(raw.autoFence!==undefined?{autoFence:readAutoFence(raw.autoFence as AutoFenceSettings)}:{})};
}
function readShell(raw:unknown):ShellSettings|undefined{
 if(raw===undefined)return undefined;
 if(!record(raw)||!["off","flat","gable"].includes(String(raw.roof))||!finite(raw.pitchDeg)||raw.pitchDeg<5||raw.pitchDeg>60||!finite(raw.slabMm)||raw.slabMm<50||raw.slabMm>600||raw.ridgeDeg!==undefined&&(!finite(raw.ridgeDeg)||raw.ridgeDeg<0||raw.ridgeDeg>360)||raw.slabEnabled!==undefined&&typeof raw.slabEnabled!=="boolean")throw Error("Invalid shell settings");
 const o=raw.roofOptions;
 if(o!==undefined&&(!record(o)||!record(o.materials)||!validRoofOptions(o as unknown as NonNullable<ShellSettings["roofOptions"]>)))throw Error("Invalid roof options");
 const settings=raw as ShellSettings;
 return {roof:settings.roof,pitchDeg:settings.pitchDeg,slabMm:settings.slabMm,...(settings.ridgeDeg!==undefined?{ridgeDeg:settings.ridgeDeg}:{}),...(settings.slabEnabled!==undefined?{slabEnabled:settings.slabEnabled}:{}),...(settings.roofOptions?{roofOptions:JSON.parse(JSON.stringify(settings.roofOptions))}: {})};
}
export function saveVrReview(scene:SceneManifest,build:BuildState,items:ItemDraft|null,site?:SavedSite,slabs:readonly IndependentSlab[]=[],shell?:ShellSettings,services:readonly ServiceConnection[]=[]):string {
  const key=scopeKey(scene);
  return JSON.stringify({format:"planreader-local-vr-review",schema:1,
    previewOnly:true,commercialPublicationAllowed:false,source:identity(scene),
    sourceKey:key,exportedAt:new Date().toISOString(),
    geometry:{walls:build.walls,ceilings:build.ceilings,designStoreys:build.designStoreys??[],floorFinishRegions:build.floorFinishRegions??[]},services:readServiceConnections(services),
    ...(site?{site:readSite(site,scene.scope.sourceSha256)}:{}),slabs:readSlabs(slabs),...(shell?{shell:readShell(shell)}:{}),
    history:build.history.slice(-50),future:(build.future??[]).slice(-50),
    catalogue:items?.sourceKey===key ? {
      items:items.items,history:items.history.slice(-50),future:(items.future??[]).slice(-50)
    } : {items:[],history:[],future:[]}},null,2);
}
/** With `leftOut`, an item the editor cannot read is named there and left out, so one bad fitting never costs the building. */
export function restoreVrReview(scene:SceneManifest,data:unknown,leftOut?:string[]):RestoredVrDraft {
  if(!record(data)||data.format!=="planreader-local-vr-review"||data.schema!==1||
    data.previewOnly!==true||data.commercialPublicationAllowed!==false||
    data.sourceKey!==scopeKey(scene)||!record(data.source))
    throw Error("Draft file belongs to a different source revision or is not a review-only file");
  const savedScope=data.source;
  if(scopeKeys.some(field=>savedScope[field]!==scene.scope[field]))
    throw Error("Draft source identity does not match the current revision");
  const levels=new Set(scene.objects.map(x=>x.levelId).filter((x):x is string=>!!x));
  const geometry=readGeometry(data.geometry,scopeKey(scene),levels);
  const history=(data.history??[]),future=(data.future??[]);
  if(!Array.isArray(history)||!Array.isArray(future)||history.length>50||future.length>50)
    throw Error("Invalid draft history");
  const past=history.map(x=>readGeometry(x,scopeKey(scene),levels));
  const ahead=future.map(x=>readGeometry(x,scopeKey(scene),levels));
  const catalogue=data.catalogue;
  if(!record(catalogue)||!Array.isArray(catalogue.history)||
    !Array.isArray(catalogue.future)||catalogue.history.length>50||catalogue.future.length>50)
    throw Error("Invalid item draft history");
  const items=readItems(catalogue.items,scopeKey(scene),leftOut);
  const itemHistory=catalogue.history.map(x=>readItems(x,scopeKey(scene)));
  const itemFuture=catalogue.future.map(x=>readItems(x,scopeKey(scene)));
  return {services:readServiceConnections(data.services),slabs:readSlabs(data.slabs,new Set([...levels,...geometry.designStoreys.map(s=>s.id)])),...(data.shell!==undefined?{shell:readShell(data.shell)}:{}),...(data.site!==undefined?{site:readSite(data.site,scene.scope.sourceSha256)}:{}),build:{...EMPTY_BUILD,...geometry,history:past,future:ahead,tool:null,start:null},
    itemDraft:{...emptyItemDraft(scopeKey(scene)),items,history:itemHistory,future:itemFuture}};
}
