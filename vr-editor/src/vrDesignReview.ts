import {resolveSiteFence,DEFAULT_AUTO_FENCE} from "./siteFenceFallback.ts";
import {footprintBounds} from "./footprintResize.ts";
import {starterBounds} from "./starterHouse.ts";
import type {SceneManifest} from "./types.ts";
import type {BuildState} from "./buildPlacement.ts";
import {sourceWallDimensions} from "./sourceDimensions.ts";
import {wallAssembly} from "./wallProfiles.ts";
import {localOutline,outlineArea} from "./localOutline.ts";
import {currentItemPlacements} from "./itemPlacement.ts";
import {fixtureServiceObstacles,serviceRouteStudy} from "./serviceRouteStudy.ts";
import type {ServiceConnection} from "./serviceRouteStudy.ts";
import {pricedDesignGeometry} from "./vrAssemblyStudy.ts";
import {scopeKey} from "./reviewDraft.ts";
import {saveVrReview,restoreVrReview} from "./vrDraftSave.ts";
import type {ItemDraft} from "./itemPlacement.ts";
import type {ShellSettings} from "./connectedDraftShell.ts";
import type {IndependentSlab} from "./independentSlabs.ts";
import type {SavedSite} from "./vrDraftSave.ts";
export function sceneCoverage(scene:SceneManifest){
 const walls=scene.objects.filter(o=>o.objectType==="wall");
 const faces=walls.filter(o=>o.geometry?.kind==="wallFace");
 const verified=faces.filter(o=>sourceWallDimensions(o)!==null);
 const surfaces=(kind:string)=>(scene.sourceSurfaces??[]).filter(s=>s.kind===kind).length;
 return {wallRecords:walls.length,wallFaces:faces.length,verifiedWalls:verified.length,guideLines:walls.filter(o=>o.geometry?.kind==="wallLine").length,
  missingWalls:walls.filter(o=>!o.geometry).length,floors:surfaces("floor"),ceilings:surfaces("ceiling"),roofs:surfaces("roof"),
  openingGeometry:"review only",openingRecords:walls.reduce((n,w)=>n+(w.openingReview?.recordCount??0),0),positionedOpenings:walls.reduce((n,w)=>n+(w.openingReview?.positioned.length??0),0),wallAssemblies:"not supplied"};
}
export type DimensionEntry={key:string;label:string;position:[number,number,number];kind:"wall"|"ceiling"|"floor";source:boolean};
export function reviewDimensions(scene:SceneManifest,build:Pick<BuildState,"walls"|"ceilings">,level:string,visible:ReadonlySet<string>):DimensionEntry[]{
 const entries:DimensionEntry[]=[];
 for(const row of scene.objects){
  if(!visible.has(row.objectId)||(level!=="all"&&row.levelId!==level))continue;
  const d=sourceWallDimensions(row),g=row.geometry;
  if(!d||g?.kind!=="wallFace")continue;
  entries.push({key:"source:"+row.objectId,label:d.label,position:[(g.start[0]+g.end[0])/2,g.heightM+.12,(g.start[1]+g.end[1])/2],kind:"wall",source:true});
 }
 for(const w of build.walls){
  if(level!=="all"&&w.levelId!==level)continue;
  const l=Math.hypot(w.end[0]-w.start[0],w.end[1]-w.start[1]);
  entries.push({key:"wall:"+w.proposalId,label:`${Math.round(l*1000)} × ${Math.round(w.heightM*1000)} × ${wallAssembly(w.assembly).thicknessMm} mm · DRAFT`,position:[(w.start[0]+w.end[0])/2,w.heightM+.12,(w.start[1]+w.end[1])/2],kind:"wall",source:false});
 }
 for(const c of build.ceilings){
  if(level!=="all"&&c.levelId!==level)continue;
  const w=Math.abs(c.end[0]-c.start[0]),d=Math.abs(c.end[1]-c.start[1]);
  const area=c.polygon?outlineArea(c.polygon):w*d;
  if(area===null||!Number.isFinite(area)||area<=0)continue;
  entries.push({key:"ceiling:"+c.proposalId,label:`${area.toFixed(2)} m² · H ${Math.round(c.heightM*1000)} mm · DRAFT`,position:[(c.start[0]+c.end[0])/2,c.heightM-.14,(c.start[1]+c.end[1])/2],kind:"ceiling",source:false});
 }
 // A single explicitly closed local ring is a review area, not an inferred room boundary.
 const walls=build.walls.filter(w=>level==="all"||w.levelId===level);
 const outline=localOutline(walls);
 if(outline){
  const xs=outline.points.map(p=>p[0]),zs=outline.points.map(p=>p[1]);
  entries.push({key:"local-ring",label:`${outline.areaM2.toFixed(2)} m² · DRAFT OUTLINE`,position:[(Math.min(...xs)+Math.max(...xs))/2,.18,(Math.min(...zs)+Math.max(...zs))/2],kind:"floor",source:false});
 }
 return entries;
}
export type DesignAlternative={id:string;name:string;payload:string;walls:number;ceilings:number;items:number;slabs:number};
type AlternativeDesign={site?:SavedSite;slabs?:readonly IndependentSlab[];shell?:ShellSettings;services?:readonly ServiceConnection[]};

export function captureAlternative(
 scene:SceneManifest,build:BuildState,items:ItemDraft|null,name:string,id:string,design:AlternativeDesign={},
):DesignAlternative{
 const clean=name.trim();
 if(!clean||clean.length>64||!id)throw Error("Enter an alternative name (1–64 characters).");
 // Use existing exact-source schema and validate before accepting.
 const payload=saveVrReview(scene,{...build,tool:null,start:null,history:[],future:[]},
  items?{...items,history:[],future:[]}:null,design.site,design.slabs,design.shell,design.services);
 if(new TextEncoder().encode(payload).length>3*1024*1024)throw Error("Alternative exceeds local draft limit.");
 const restored=restoreVrReview(scene,JSON.parse(payload));
 return {id,name:clean,payload,walls:restored.build.walls.length,ceilings:restored.build.ceilings.length,
  items:restored.itemDraft.items.length,slabs:restored.slabs.length};
}
export function restoreAlternative(scene:SceneManifest,alternative:DesignAlternative){
 return restoreVrReview(scene,JSON.parse(alternative.payload));
}

/** Price the captured geometry and its own explicit service endpoints, not the live design. */
export function pricedAlternativeGeometry(scene:SceneManifest,alternative:DesignAlternative,buildLevel:string|null,level:string,demo=false){
 const draft=restoreAlternative(scene,alternative);
 const geometry={...pricedDesignGeometry(draft.build,scopeKey(scene),buildLevel,level,draft.slabs,draft.shell),siteFence:resolveSiteFence({stored:draft.site?.bounds??null,planBoundaryAvailable:scene.siteBoundary!==undefined,fence:draft.site?.fence??null,footprint:scene.scope.workspaceId==="starter-house-local"?starterBounds(draft.build.walls):footprintBounds(scene,demo),slabs:draft.slabs,auto:draft.site?.autoFence??DEFAULT_AUTO_FENCE})};
 if(!draft.services.length)return geometry;
 const placements=currentItemPlacements(draft.itemDraft.items,scene,draft.build.walls,demo,draft.build.ceilings);
 return {...geometry,serviceLengths:serviceRouteStudy(placements,draft.services,fixtureServiceObstacles(placements)).lengths};
}
