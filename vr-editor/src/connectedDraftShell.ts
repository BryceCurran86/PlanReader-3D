import {roofClosingWalls,roofOverWalls} from "./roofClosingWalls.ts";
import {intersectRoofSections} from "./roofSectionUnion.ts";
import type {RoofUnion} from "./roofSectionUnion.ts";
import {installSkylights} from "./skylightGeometry.ts";
import type {SkylightGeometry} from "./skylightGeometry.ts";
import {ShapeUtils,Vector2} from "three";
import {steppedSlab,wallsFromMainFloor} from "./steppedFloors.ts";
import {localOutline,reconcilePreviewBoundary} from "./localOutline.ts";
import {extractWallGraphTopology,wallsFromOuterLoop} from "./wallGraphTopology.ts";
import {isExteriorBoundaryWall} from "./wallProfiles.ts";
import type {PlacedWall,PlanPoint,CeilingDraft} from "./buildPlacement.ts";
import {roofFacePitch,gableComponents,gableArea,validGableDrafts} from "./roofPresentation.ts";
import type {RoofOptions,GableDraft,RoofSection} from "./roofPresentation.ts";
export type ShellSettings={roof:"off"|"flat"|"gable";pitchDeg:number;slabMm:number;ridgeDeg?:number;slabEnabled?:boolean;roofOptions?:RoofOptions};
export const DEFAULT_SHELL:ShellSettings={roof:"off",pitchDeg:22.5,slabMm:100};
type Vertex=[number,number,number];
export type ShellSurface={kind:"floor"|"ceiling"|"roof";vertices:Vertex[]};
export type DraftShell={roofUnion?:RoofUnion;roofSections?:RoofSection[];gableDrafts?:GableDraft[];gableCandidates?:GableDraft[];/** Closing pieces over walls set at an angle: drawn, but not offered as an editable gable. */gableInfill?:Vertex[];gableM2?:number;bearingWalls?:readonly PlacedWall[];explicitCeilings?:readonly CeilingDraft[];roofKind?:ShellSettings["roof"];skylights?:{roofVertices:Vertex[];ceilingVertices:Vertex[];fixtures:SkylightGeometry[];cutDrafts:Record<string,Vertex[]>;cutRanges:Record<string,import("./ceilingFeatures.ts").FeatureMeshRange[]>};skylightBlocked?:boolean;surfaces:ShellSurface[];floorM2:number;roofM2:number;slabM3:number;ceilingM2:number;heightM:number;levelId:string};
const EPS=1e-6;
/** Clip each source plan triangle independently at the ridge. This preserves
 * concave outlines without filling recesses or inventing hips/valleys. */
function clipAtRidge(poly:PlanPoint[],coordinate:(p:PlanPoint)=>number,ridge:number,lower:boolean):PlanPoint[]{
 const result:PlanPoint[]=[];
 const inside=(p:PlanPoint)=>lower?coordinate(p)<=ridge:coordinate(p)>=ridge;
 for(let i=0;i<poly.length;i++){
  const a=poly[i],b=poly[(i+1)%poly.length],inA=inside(a),inB=inside(b);
  if(inA)result.push(a);
  if(inA!==inB){const x=coordinate(a),y=coordinate(b),t=(ridge-x)/(y-x);result.push([a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t]);}
 }
 return result;
}
function projectedTriangleArea(a:PlanPoint,b:PlanPoint,c:PlanPoint){
 return Math.abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))/2;
}
export function connectedDraftShell(walls:readonly PlacedWall[],settings:ShellSettings):DraftShell|null{
 if(!["off","flat","gable"].includes(settings.roof)||(settings.roof==="off"&&!settings.slabEnabled&&!settings.roofOptions?.gables?.length&&!settings.roofOptions?.sections?.some(s=>s.levelId===walls[0]?.levelId))||!Number.isFinite(settings.pitchDeg)||settings.pitchDeg<5||settings.pitchDeg>60||!Number.isFinite(settings.slabMm)||settings.slabMm<50||settings.slabMm>600)return null;
 const ring=localOutline(walls);
 if(!ring)return null;
 // Preserve footprint and concrete slab through independent wall-height edits.
 // The schematic roof bears at the highest perimeter datum; closure infill below is provisional.
 if(walls.some(w=>!Number.isFinite(w.heightM)||w.heightM<.1||w.heightM>20))return null;
 const height=Math.max(...walls.map(w=>Math.max(w.heightM,w.endHeightM??w.heightM)));
 const pts=ring.points;
 if(settings.ridgeDeg!==undefined&&(!Number.isFinite(settings.ridgeDeg)||settings.ridgeDeg<0||settings.ridgeDeg>360))return null;
 const indices=ShapeUtils.triangulateShape(pts.map(p=>new Vector2(...p)),[]);
 if(indices.length!==pts.length-2)return null;
 const at=(p:PlanPoint,y:number):Vertex=>[p[0],y,p[1]];
 const plane=(y:number)=>indices.flatMap(t=>t.map(i=>at(pts[i],y)));
 const quad=(a:Vertex,b:Vertex,c:Vertex,d:Vertex):Vertex[]=>[a,b,c,a,c,d];
 const floor=plane(.002),bottom=-settings.slabMm/1000;
 floor.push(...plane(bottom));
 for(let i=0;i<pts.length;i++){
  const a=pts[i],b=pts[(i+1)%pts.length];
  floor.push(...quad(at(a,.002),at(b,.002),at(b,bottom),at(a,bottom)));
 }
 const ceiling=plane(height-.012);
 const gableVertices:Vertex[]=[];
 if(!validGableDrafts(settings.roofOptions?.gables))return null;
 let roof:Vertex[],roofM2=settings.roof==="off"?0:ring.areaM2;
 if(settings.roof==="off"){roof=[];}
 else if(settings.roof==="flat"){roof=plane(height+.08);}
 else{
  // Auto ridge follows the longest perimeter edge. An explicit plan bearing
  // fixes the ridge direction across further connected footprint changes.
  let angle=settings.ridgeDeg===undefined?0:settings.ridgeDeg*Math.PI/180;
  if(settings.ridgeDeg===undefined){
   let longest=-1;
   for(let i=0;i<pts.length;i++){
    const a=pts[i],b=pts[(i+1)%pts.length],length=Math.hypot(b[0]-a[0],b[1]-a[1]);
    if(length>longest+EPS){longest=length;angle=Math.atan2(b[1]-a[1],b[0]-a[0]);}
   }
  }
  const nx=-Math.sin(angle),nz=Math.cos(angle),coordinate=(p:PlanPoint)=>p[0]*nx+p[1]*nz;
  const distances=pts.map(coordinate),min=Math.min(...distances),max=Math.max(...distances);
  const side=Math.abs(nx)>=Math.abs(nz)?(nx>0?"west":"east"):(nz>0?"north":"south");
  const opposite={west:"east",east:"west",north:"south",south:"north"}[side];
  const lowerPitch=roofFacePitch(settings.roofOptions,"roof@"+side,settings.pitchDeg),upperPitch=roofFacePitch(settings.roofOptions,"roof@"+opposite,settings.pitchDeg);
  const lowerSlope=Math.tan(lowerPitch*Math.PI/180),upperSlope=Math.tan(upperPitch*Math.PI/180);
  const ridge=min+(max-min)*upperSlope/(lowerSlope+upperSlope);
  const top=(p:PlanPoint):Vertex=>at(p,height+Math.max(0,Math.min((coordinate(p)-min)*lowerSlope,(max-coordinate(p))*upperSlope)));
  roof=[];let covered=0;roofM2=0;
  for(const t of indices){
   const tri=t.map(i=>pts[i]);
   for(const lower of [true,false]){
    const poly=clipAtRidge(tri,coordinate,ridge,lower);
    for(let i=1;i+1<poly.length;i++){
     const area=projectedTriangleArea(poly[0],poly[i],poly[i+1]);
     if(area<=1e-10)continue;
     covered+=area;roofM2+=area/Math.cos((lower?lowerPitch:upperPitch)*Math.PI/180);roof.push(top(poly[0]),top(poly[i]),top(poly[i+1]));
    }
   }
  }
  if(Math.abs(covered-ring.areaM2)>Math.max(1e-6,ring.areaM2*1e-8))return null;
  // Vertical infill above the nominal bearing datum closes the roof shell.
  // These closures are not roof covering area or construction specifications.
  for(let i=0;i<pts.length;i++){
   const a=pts[i],b=pts[(i+1)%pts.length],x=coordinate(a),y=coordinate(b);
   const chain=[a];
   if((x<ridge&&y>ridge)||(x>ridge&&y<ridge)){
    const t=(ridge-x)/(y-x);chain.push([a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t]);
   }
   chain.push(b);
   for(let j=0;j+1<chain.length;j++){
    const p=chain[j],q=chain[j+1],tp=top(p),tq=top(q);
    if(tp[1]>height+EPS)gableVertices.push(at(p,height),tp,tq);
    if(tq[1]>height+EPS)gableVertices.push(at(p,height),tq,at(q,height));
   }
  }

 }
 const slab=settings.slabEnabled??settings.roof!=="off";
 const surfaces:ShellSurface[]=[];
 if(slab)surfaces.push({kind:"floor",vertices:floor});
 if(settings.roof!=="off")surfaces.push({kind:"ceiling",vertices:ceiling},{kind:"roof",vertices:roof});
 const roofSections=roofOverWalls((settings.roofOptions?.sections??[]).filter(s=>s.levelId===walls[0].levelId),walls);
 // Independent sections are an alternative to the generated full-footprint roof.
 if(settings.roof!=="off"&&roofSections.length)return null;
 const gableDrafts=(settings.roofOptions?.gables??[]).filter(g=>!g.connection||roofSections.some(s=>s.id===g.connection!.sectionId));
 const roofUnion=intersectRoofSections(roofSections);if(!roofUnion)return null;
 roofM2+=roofUnion.areaM2;
 return {roofUnion,roofSections,gableDrafts,gableCandidates:gableComponents(gableVertices).filter(g=>validGableDrafts([g])),gableInfill:gableComponents(gableVertices).filter(g=>!validGableDrafts([g])).flatMap(g=>g.vertices),gableM2:gableDrafts.reduce((n,g)=>n+gableArea(g),0),bearingWalls:[...walls],roofKind:settings.roof,surfaces,floorM2:slab?ring.areaM2:0,roofM2,slabM3:slab?ring.areaM2*settings.slabMm/1000:0,ceilingM2:settings.roof==="off"?0:ring.areaM2,heightM:height,levelId:walls[0].levelId};
}

/** Local design only: an explicitly marked exterior ring takes precedence.
 * Internal partitions cannot be used to fill a missing exterior edge. Explicit
 * ceiling drafts replace the generated full-area ceiling, not the roof/slab. */
export function localBuildingShell(drawnWalls:readonly PlacedWall[],ceilings:readonly CeilingDraft[],settings:ShellSettings):DraftShell|null{
 const walls=wallsFromMainFloor(drawnWalls);
 if(!walls.length)return null;
 const {scopeKey,levelId}=walls[0];
 if([...walls,...ceilings].some(o=>o.scopeKey!==scopeKey||o.levelId!==levelId))return null;
 const exterior=walls.filter(w=>isExteriorBoundaryWall(w));
 const boundary=exterior.length?exterior:walls;
 const exact=localOutline(boundary);
 let reconciled=exact?boundary:exterior.length?reconcilePreviewBoundary(boundary):null;
 if(!reconciled&&boundary.length>=3){
  const topo=extractWallGraphTopology(boundary,levelId,scopeKey);
  if(topo.outerLoop&&topo.outerLoop.length>=3){
   reconciled=wallsFromOuterLoop(topo.outerLoop,boundary);
  }
 }
 const made=reconciled?connectedDraftShell(reconciled,settings):null;
 if(!made)return null;
 const traced=made.roofSections?.some(s=>s.outline)?roofClosingWalls(walls,made.roofSections,made.surfaces.filter(s=>s.kind==="floor").flatMap(s=>s.vertices).filter((v,i,all)=>all.slice(i-i%3,i-i%3+3).every(q=>q[1]>0))):null;
 const closed=traced?{...made,gableDrafts:traced,gableM2:traced.reduce((n,g)=>n+gableArea(g),0)}:made;
 const shell=ceilings.some(c=>c.floorDropM)?{...closed,surfaces:closed.surfaces.map(s=>s.kind==="floor"?{...s,vertices:steppedSlab(s.vertices,drawnWalls,ceilings)}:s)}:closed;
 const base=ceilings.length?{...shell,explicitCeilings:[...ceilings],ceilingM2:0,surfaces:shell.surfaces.filter(s=>s.kind!=="ceiling")}:shell;
 const specs=settings.roofOptions?.skylights;
 if(!specs?.length)return base;
 const skylights=installSkylights(base,specs,ceilings);
 if(!skylights)return {...base,skylightBlocked:true};
 return {...base,skylights,roofM2:base.roofM2-skylights.fixtures.reduce((n,f)=>n+f.roofAreaM2,0),ceilingM2:base.ceilingM2+(ceilings.length?0:skylights.fixtures.reduce((n,f)=>n-f.ceilingAreaM2+f.shaftAreaM2,0))};
}

/** Existing skylight layouts may not disappear when the host changes.
 * A deliberately deleted skylight is allowed; a retained one must still
 * have a cut roof and ceiling with the same fixture identity. */
export function skylightLayoutFits(walls:readonly PlacedWall[],ceilings:readonly CeilingDraft[],settings:ShellSettings,levelId:string|null,scope:string):boolean{
 const specs=settings.roofOptions?.skylights??[];
 if(!specs.length)return true;
 if(!levelId)return false;
 const shell=localBuildingShell(walls.filter(w=>w.levelId===levelId&&w.scopeKey===scope),ceilings.filter(c=>c.levelId===levelId&&c.scopeKey===scope),settings);
 return !!shell&&!shell.skylightBlocked&&specs.every(s=>shell.skylights?.fixtures.some(f=>f.id===s.id));
}
