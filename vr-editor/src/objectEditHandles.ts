import {grabRayMotion} from "./grabRayMotion.ts";
import {installSkylights} from "./skylightGeometry.ts";
import {featureBounds,ceilingProfileOffset,validCeilingFeatures,ceilingFeatureVertices} from "./ceilingFeatures.ts";
import type {FeatureMeshRange} from "./ceilingFeatures.ts";
import * as THREE from "three";
import {cabinetOptions} from "./itemPlacement.ts";
import type {PlacedItem} from "./itemPlacement.ts";
import type {IndependentSlab} from "./independentSlabs.ts";
import {getCatalogueItem} from "./itemCatalogue.ts";
import type {PlacedWall,CeilingDraft} from "./buildPlacement.ts";
import type {DraftShell,ShellSettings} from "./connectedDraftShell.ts";
import {validSlab} from "./independentSlabs.ts";
import {fixtureEdgeResize} from "./itemPlacement.ts";
import {createCatalogueFixture} from "./catalogueFixtures.ts";
import {roofPresentationParts,DEFAULT_ROOF_OPTIONS,validRoofOptions} from "./roofPresentation.ts";
import {exactDraftOpening} from "./vrDraftGeometry.ts";
export type ObjectTarget={kind:"ceiling-feature";ceiling:CeilingDraft;id:string}|{kind:"skylight";shell:DraftShell;settings:ShellSettings;id:string;ceilings:readonly CeilingDraft[]}|{kind:"roof";shell:DraftShell;settings:ShellSettings}|{kind:"item";entry:PlacedItem}|{kind:"slab";slab:IndependentSlab}|{kind:"opening";wall:PlacedWall;id:string};
export type Axis="MOVE"|"WIDTH"|"DEPTH"|"HEIGHT"|"ROTATE"|"THICKNESS"|"SILL"|"PITCH"|"OVERHANG"|"FASCIA"|"GUTTER WIDTH"|"GUTTER DEPTH";
type Tag={axis:Axis;point:THREE.Vector3;direction:THREE.Vector3;opposite?:boolean;overheadAxis?:THREE.Vector3};
export type ObjectGripMode="all"|"move"|"resize"|"rotate"|"vertical";
const verticalAxes=new Set<Axis>(["HEIGHT","SILL","THICKNESS","PITCH","FASCIA","GUTTER DEPTH"]);
const colors:Record<Axis,number>={MOVE:0x16ad83,WIDTH:0x3b82f6,DEPTH:0x3b82f6,HEIGHT:0x3b82f6,ROTATE:0xe58b29,THICKNESS:0x16ad83,SILL:0x16ad83,PITCH:0x16ad83,OVERHANG:0x3b82f6,FASCIA:0x16ad83,"GUTTER WIDTH":0x3b82f6,"GUTTER DEPTH":0x16ad83};
export function objectTags(target:ObjectTarget):Tag[]{
 const X=new THREE.Vector3(1,0,0),Y=new THREE.Vector3(0,1,0),Z=new THREE.Vector3(0,0,1);
 const tag=(axis:Axis,p:THREE.Vector3,d:THREE.Vector3)=>({axis,point:p,direction:d});
 if(target.kind==="skylight"){
  const s=target.settings.roofOptions?.skylights?.find(s=>s.id===target.id),f=target.shell.skylights?.fixtures.find(f=>f.id===target.id);
  if(!s||!f)return [];
  const y=Math.max(...f.glass.map(p=>p[1]))+.16,c=new THREE.Vector3(s.xM,y,s.zM);
  const edge=(axis:Axis,d:THREE.Vector3,half:number,opposite=false):Tag=>{const outward=d.clone().multiplyScalar(opposite?-1:1);return {...tag(axis,c.clone().addScaledVector(outward,half+.16),outward),opposite};};
  return [tag("MOVE",c,X),edge("WIDTH",X,s.widthM/2),edge("WIDTH",X,s.widthM/2,true),edge("DEPTH",Z,s.depthM/2),edge("DEPTH",Z,s.depthM/2,true)];
 }
 if(target.kind==="ceiling-feature"){
  const c=target.ceiling,f=c.features?.find(f=>f.id===target.id);if(!f)return [];
  const [a,b,d,e]=featureBounds(c,f),x=(a+d)/2,z=(b+e)/2;
  const point=(x:number,z:number,offset=.14)=>new THREE.Vector3(x,c.heightM+f.offsetM+ceilingProfileOffset(c,x,z)+offset,z);
  const edge=(axis:Axis,x:number,z:number,direction:THREE.Vector3,opposite=false):Tag=>({...tag(axis,point(x,z),direction),opposite});
  return [tag("MOVE",point(x,z),X),edge("WIDTH",d+.12,z,X),edge("WIDTH",a-.12,z,X.clone().negate(),true),edge("DEPTH",x,e+.12,Z),edge("DEPTH",x,b-.12,Z.clone().negate(),true),tag("HEIGHT",point(x,z,.55),Y)];
 }
 if(target.kind==="roof"){
  const vertices=target.shell.surfaces.find(s=>s.kind==="roof")?.vertices;if(!vertices?.length)return [];
  const box=new THREE.Box3().setFromPoints(vertices.map(v=>new THREE.Vector3(...v))),c=box.getCenter(new THREE.Vector3());
  const o=target.settings.roofOptions??DEFAULT_ROOF_OPTIONS;
  return [tag("PITCH",new THREE.Vector3(c.x,box.max.y+.35,c.z),Y),tag("OVERHANG",new THREE.Vector3(box.max.x+o.overhangM+.25,box.min.y,c.z),X),tag("FASCIA",new THREE.Vector3(box.min.x-o.overhangM-.25,box.min.y-.25,c.z),Y),tag("GUTTER WIDTH",new THREE.Vector3(c.x,box.min.y,box.max.z+o.overhangM+.5),Z),tag("GUTTER DEPTH",new THREE.Vector3(c.x,box.min.y-.5,box.min.z-o.overhangM),Y)];
 }
 if(target.kind==="opening"){
  const w=target.wall,o=w.openings.find(o=>o.openingId===target.id);if(!o)return [];
  const d=new THREE.Vector3(w.end[0]-w.start[0],0,w.end[1]-w.start[1]).normalize();
  const at=(offset:number,y:number)=>new THREE.Vector3(w.start[0],y,w.start[1]).addScaledVector(d,offset);
  return [tag("MOVE",at(o.offsetM+o.widthM/2,o.sillHeightM+o.heightM/2),d),tag("WIDTH",at(o.offsetM+o.widthM+.18,o.sillHeightM+o.heightM/2),d),{...tag("WIDTH",at(o.offsetM-.18,o.sillHeightM+o.heightM/2),d.clone().negate()),opposite:true},tag("HEIGHT",at(o.offsetM+o.widthM/2,o.sillHeightM+o.heightM+.2),Y),...(o.openingKind==="window"?[{...tag("HEIGHT",at(o.offsetM+o.widthM/2,o.sillHeightM-.2),Y.clone().negate()),opposite:true},tag("SILL",at(o.offsetM+o.widthM/2+.38,o.sillHeightM-.18),Y)]:[])];
 }
 if(target.kind==="slab"){
  const s=target.slab,c=new THREE.Vector3(s.x+s.widthM/2,s.topM+.22,s.z+s.depthM/2);
  const edge=(axis:Axis,d:THREE.Vector3,half:number,opposite=false):Tag=>{const outward=d.clone().multiplyScalar(opposite?-1:1);return {...tag(axis,c.clone().addScaledVector(outward,half),outward),opposite};};
  return [tag("MOVE",c,X),edge("WIDTH",X,s.widthM/2),edge("WIDTH",X,s.widthM/2,true),edge("DEPTH",Z,s.depthM/2),edge("DEPTH",Z,s.depthM/2,true),tag("THICKNESS",c.clone().addScaledVector(Y,.45),Y)];
 }
 const e=target.entry,v=getCatalogueItem(e.itemId)?.visual;if(v?.kind!=="fixture")return [];
 const options=cabinetOptions(e),s=options??e.fixtureSize??v;
 const x=X.clone().applyAxisAngle(Y,(e.rotationDeg??e.turn*90)*Math.PI/180),z=Z.clone().applyAxisAngle(Y,(e.rotationDeg??e.turn*90)*Math.PI/180);
 const c=new THREE.Vector3(...e.point);c.y+=s.heightM/2;
 const edge=(axis:Axis,direction:THREE.Vector3,distance:number,opposite=false):Tag=>{
  const outward=direction.clone().multiplyScalar(opposite?-1:1);
  return {...tag(axis,c.clone().addScaledVector(outward,distance),outward),opposite};
 };
 return [tag("MOVE",c,X),edge("WIDTH",x,s.widthM/2),edge("WIDTH",x,s.widthM/2,true),
  edge("HEIGHT",Y,s.heightM/2),
  edge("DEPTH",z,s.depthM/2),edge("DEPTH",z,s.depthM/2,true),tag("ROTATE",c.clone().addScaledVector(z,-s.depthM/2-.45),z)];
}
/** The same filtered handle set drives both drawing and picking. In plan
 * view, vertical controls are offset from the body and use planar motion. */
export function activeObjectTags(target:ObjectTarget,overhead=false,mode:ObjectGripMode="all"):Tag[]{
 const all=objectTags(target),base=all.find(t=>t.axis==="MOVE")?.point;
 const matches=(t:Tag)=>mode==="all"||mode==="move"&&t.axis==="MOVE"||mode==="rotate"&&t.axis==="ROTATE"||mode==="resize"&&!verticalAxes.has(t.axis)&&t.axis!=="MOVE"&&t.axis!=="ROTATE"||mode==="vertical"&&verticalAxes.has(t.axis);
 return all.filter(matches).flatMap((t,i)=>{
  if(!overhead||!verticalAxes.has(t.axis))return [t];
  if(mode!=="vertical")return [];
  const origin=base??t.point,axis=new THREE.Vector3(i%2?1:-1,0,0);
  return [{...t,point:new THREE.Vector3(origin.x+axis.x*(.7+Math.floor(i/2)*.65),Math.max(origin.y,t.point.y),origin.z+.65),overheadAxis:axis}];
 });
}
export function objectGripModes(target:ObjectTarget):ObjectGripMode[]{
 const all=objectTags(target);return (["move","resize","rotate","vertical"] as const).filter(mode=>activeObjectTags(target,false,mode).length>0);
}
export type ObjectDrag={target:ObjectTarget;tag:Tag;origin:THREE.Vector3;plane:THREE.Plane;hand?:THREE.Vector3;rayOrigin?:[number,number,number];rayDirection?:[number,number,number];slabSnap?:import("./slabEdgeSnap.ts").SlabSnapState};
export function beginObjectDrag(target:ObjectTarget,ray:THREE.Ray,hand?:THREE.Vector3,overhead=false,mode:ObjectGripMode="all"):ObjectDrag|null{
 const hit=activeObjectTags(target,overhead,mode).filter(t=>!verticalAxes.has(t.axis)||t.overheadAxis||(!overhead&&Math.hypot(ray.direction.x,ray.direction.z)>.12)).filter(t=>t.point.clone().sub(ray.origin).dot(ray.direction)>=0&&ray.distanceSqToPoint(t.point)<.34**2).sort((a,b)=>ray.distanceSqToPoint(a.point)-ray.distanceSqToPoint(b.point))[0];if(!hit)return null;
 const normal=verticalAxes.has(hit.axis)&&!hit.overheadAxis?new THREE.Vector3(ray.direction.x,0,ray.direction.z).normalize():new THREE.Vector3(0,1,0);
 if(normal.lengthSq()<.1)normal.set(0,0,1);
 const plane=new THREE.Plane().setFromNormalAndCoplanarPoint(normal,hit.point);
 return {target,tag:hit,plane,origin:ray.intersectPlane(plane,new THREE.Vector3())??hit.point.clone(),hand:hand?.clone(),rayOrigin:ray.origin.toArray() as [number,number,number],rayDirection:ray.direction.toArray() as [number,number,number]};
}
/** Slab edge lip that stretches the slab when grabbed from any viewpoint (outside margin, inside depth), metres. */
export const SLAB_LIP_OUTSIDE_M=.15,SLAB_LIP_INSIDE_M=.12;
/** A slab body can be grabbed anywhere on its visible face, not just at the centre diamond; its edge lip stretches that edge. */
export function beginSlabBodyDrag(target:Extract<ObjectTarget,{kind:"slab"}>,ray:THREE.Ray,hand?:THREE.Vector3):ObjectDrag|null{
 const s=target.slab,plane=new THREE.Plane(new THREE.Vector3(0,1,0),-s.topM);
 const origin=ray.intersectPlane(plane,new THREE.Vector3());
 if(!origin||origin.x<s.x-SLAB_LIP_OUTSIDE_M||origin.x>s.x+s.widthM+SLAB_LIP_OUTSIDE_M||origin.z<s.z-SLAB_LIP_OUTSIDE_M||origin.z>s.z+s.depthM+SLAB_LIP_OUTSIDE_M)return null;
 const rayParts={hand:hand?.clone(),rayOrigin:ray.origin.toArray() as [number,number,number],rayDirection:ray.direction.toArray() as [number,number,number]};
 const lips:[Axis,number,THREE.Vector3,boolean][]=[["WIDTH",s.x+s.widthM-origin.x,new THREE.Vector3(1,0,0),false],["WIDTH",origin.x-s.x,new THREE.Vector3(-1,0,0),true],["DEPTH",s.z+s.depthM-origin.z,new THREE.Vector3(0,0,1),false],["DEPTH",origin.z-s.z,new THREE.Vector3(0,0,-1),true]];
 const lip=lips.filter(([,inside])=>inside<=SLAB_LIP_INSIDE_M).sort((a,b)=>a[1]-b[1])[0];
 if(lip){const [axis,,direction,opposite]=lip;return {target,tag:{axis,point:origin.clone(),direction,opposite},origin,plane,...rayParts};}
 return {target,tag:{axis:"MOVE",point:origin.clone(),direction:new THREE.Vector3(1,0,0)},origin,plane,...rayParts};
}
/**
 * A horizontal drag plane seen from standing height is grazed by the ray, so tiny aim changes would throw the
 * hit far away. Beyond this multiple of the grab depth the fixed-depth ray motion is used, as bird's-eye does implicitly.
 */
export const SHALLOW_PLANE_REACH=3;
export function adjustedObjectDelta(delta:THREE.Vector3,gain=1,gridM=0,axis?:THREE.Vector3){
 const factor=Number.isFinite(gain)?Math.max(.25,Math.min(5,gain)):1;
 const v=delta.clone().multiplyScalar(factor);
 if(axis){
  const amount=v.dot(axis);
  return axis.clone().multiplyScalar(Number.isFinite(gridM)&&gridM>0&&gridM<=.25?Math.round(amount/gridM)*gridM:amount);
 }
 if(Number.isFinite(gridM)&&gridM>0&&gridM<=.25){
  const snap=(n:number)=>Math.round(n/gridM)*gridM;
  v.set(snap(v.x),snap(v.y),snap(v.z));
 }
 return v;
}
export function objectDelta(d:ObjectDrag,ray:THREE.Ray,hand?:THREE.Vector3,gain=1,gridM=0){
 const hit=ray.intersectPlane(d.plane,new THREE.Vector3());
 const grabDepth=d.rayOrigin?d.tag.point.distanceTo(new THREE.Vector3(...d.rayOrigin)):Infinity;
 const grazing=hit&&Math.abs(d.plane.normal.y)>.9&&hit.distanceTo(ray.origin)>SHALLOW_PLANE_REACH*Math.max(grabDepth,.5);
 const stable=d.rayOrigin&&d.rayDirection?grabRayMotion(ray,d.rayOrigin,d.rayDirection,d.tag.point.toArray() as [number,number,number]):null;
 const projected=hit&&!(grazing&&stable)?hit.sub(d.origin):null;
 const physical=hand&&d.hand?hand.clone().sub(d.hand):null;
 const raw=physical?(stable&&stable.lengthSq()>1e-6?stable:physical):projected??stable;
 if(!raw||![raw.x,raw.y,raw.z].every(Number.isFinite))return null;
 if(d.tag.overheadAxis){const amount=raw.dot(d.tag.overheadAxis);return adjustedObjectDelta(d.tag.direction.clone().multiplyScalar(amount),gain,gridM,d.tag.direction);}
 const planar=d.tag.axis==="ROTATE"||d.tag.axis==="MOVE"&&d.target.kind!=="opening";
 if(planar)raw.y=0;
 const axis=planar?undefined:d.tag.direction;
 return adjustedObjectDelta(raw,gain,d.tag.axis==="ROTATE"?0:gridM,axis);
}
export function openingHandleEdit(d:ObjectDrag,delta:THREE.Vector3){
 if(d.target.kind!=="opening")return null;const {wall,id}=d.target,o=wall.openings.find(o=>o.openingId===id);if(!o)return null;
 if(!["MOVE","WIDTH","HEIGHT","SILL"].includes(d.tag.axis)||d.tag.axis==="SILL"&&o.openingKind!=="window")return null;
 const field=d.tag.axis==="MOVE"?"offset":d.tag.axis==="WIDTH"?"width":d.tag.axis==="HEIGHT"?"height":"sill";
 const base=field==="offset"?o.offsetM:field==="width"?o.widthM:field==="height"?o.heightM:o.sillHeightM;
 const amount=delta.dot(d.tag.direction);
 if(field==="height"&&d.tag.opposite){
  if(o.openingKind!=="window")return null;
  const height=Math.round((o.heightM+amount)*1000),sill=Math.round((o.sillHeightM-amount)*1000);
  const first=amount<0?exactDraftOpening(wall,id,"height",height):exactDraftOpening(wall,id,"sill",sill);
  return first?exactDraftOpening(first,id,amount<0?"sill":"height",amount<0?sill:height):null;
 }
 if(field==="width"&&d.tag.opposite){
  // Shrink first when moving inward, otherwise shift first; both intermediate
  // states remain inside the final or original interval. Publish only final wall.
  const width=Math.round((o.widthM+amount)*1000),offset=Math.round((o.offsetM-amount)*1000);
  const first=amount<0?exactDraftOpening(wall,id,"width",width):exactDraftOpening(wall,id,"offset",offset);
  return first?exactDraftOpening(first,id,amount<0?"offset":"width",amount<0?offset:width):null;
 }
 return exactDraftOpening(wall,id,field,Math.round((base+amount)*1000));
}
export function createObjectEditHandles(scene:THREE.Scene){
 const root=new THREE.Group();root.name="ObjectEditHandles";scene.add(root);
 const diamond=new THREE.OctahedronGeometry(.17,0);
 const ring=new THREE.TorusGeometry(.15,.035,8,32);ring.rotateX(Math.PI/2);
 const slots=(Object.keys(colors) as Axis[]).map(axis=>({axis,opposite:false}));
 slots.push({axis:"WIDTH",opposite:true},{axis:"HEIGHT",opposite:true},{axis:"DEPTH",opposite:true});
 const tags=slots.map(({axis,opposite})=>{
  const material=new THREE.MeshBasicMaterial({color:colors[axis],depthTest:false,depthWrite:false});
  const mesh=new THREE.Mesh(axis==="ROTATE"?ring:diamond,material);
  mesh.name="Edit "+axis;mesh.renderOrder=22;mesh.visible=false;root.add(mesh);return {axis,opposite,mesh,material};
 });
 return {update(target:ObjectTarget|null,overhead=false,mode:ObjectGripMode="all"){const points=target?activeObjectTags(target,overhead,mode):[];for(const t of tags){const p=points.find(p=>p.axis===t.axis&&!!p.opposite===t.opposite);t.mesh.visible=!!p;if(p)t.mesh.position.copy(p.point);}},dispose(){scene.remove(root);diamond.dispose();ring.dispose();tags.forEach(t=>t.material.dispose());root.clear();}};
}

/** Geometry-only preview, never changes the saved design. Host collision
 * and retention checks still run on release in the existing edit reducers. */
export function objectPreview(d:ObjectDrag,delta:THREE.Vector3):{target:ObjectTarget;valid:boolean;label:string}{
 const o=d.target,axis=d.tag.axis,amount=delta.dot(d.tag.direction),mm=(v:number)=>Math.round(v*1000),round=(v:number)=>mm(v)/1000;
 if(![delta.x,delta.y,delta.z,amount].every(Number.isFinite))return {target:o,valid:false,label:"Invalid movement"};
 if(o.kind==="opening"){
  const wall=openingHandleEdit(d,delta);
  const opening=wall?.openings.find(x=>x.openingId===o.id);
  return {target:wall?{...o,wall}:o,valid:!!wall,label:opening?axis+" "+mm(axis==="MOVE"?opening.offsetM:axis==="WIDTH"?opening.widthM:axis==="HEIGHT"?opening.heightM:opening.sillHeightM)+" mm":"Outside opening limits"};
 }
 if(o.kind==="slab"){
  const s=o.slab,next=axis==="MOVE"?{...s,x:round(s.x+delta.x),z:round(s.z+delta.z)}:axis==="WIDTH"?{...s,widthM:round(s.widthM+amount),x:d.tag.opposite?round(s.x+s.widthM-round(s.widthM+amount)):s.x}:axis==="DEPTH"?{...s,depthM:round(s.depthM+amount),z:d.tag.opposite?round(s.z+s.depthM-round(s.depthM+amount)):s.z}:{...s,thicknessMm:Math.round(s.thicknessMm+amount*1000)};
  return {target:{...o,slab:next},valid:validSlab(next),label:axis+" "+(axis==="MOVE"?mm(Math.hypot(delta.x,delta.z)):axis==="WIDTH"?mm(next.widthM):axis==="DEPTH"?mm(next.depthM):next.thicknessMm)+" mm"};
 }
 if(o.kind==="skylight"){
  const current=o.settings,options=current.roofOptions??DEFAULT_ROOF_OPTIONS,spec=options.skylights?.find(s=>s.id===o.id);
  if(!spec||!["MOVE","WIDTH","DEPTH"].includes(axis))return {target:o,valid:false,label:"Unsupported skylight grip"};
  const changed={...spec};
  if(axis==="MOVE"){changed.xM=round(spec.xM+delta.x);changed.zM=round(spec.zM+delta.z);}
  else if(axis==="WIDTH"){changed.widthM=round(spec.widthM+amount);changed.xM=round(spec.xM+(d.tag.opposite?-1:1)*(changed.widthM-spec.widthM)/2);}
  else if(axis==="DEPTH"){changed.depthM=round(spec.depthM+amount);changed.zM=round(spec.zM+(d.tag.opposite?-1:1)*(changed.depthM-spec.depthM)/2);}
  const skylights=(options.skylights??[]).map(s=>s.id===o.id?changed:s);
  const next={...options,skylights},geometry=validRoofOptions(next)?installSkylights(o.shell,skylights,o.ceilings):null;
  const label=geometry?axis+" "+mm(axis==="WIDTH"?changed.widthM:axis==="DEPTH"?changed.depthM:Math.hypot(delta.x,delta.z))+" mm":"Skylight crosses roof or ceiling boundary";
  return {target:geometry?{...o,shell:{...o.shell,skylights:geometry},settings:{...current,roofOptions:next}}:o,valid:!!geometry,label};
 }
 if(o.kind==="ceiling-feature"){
  const c=o.ceiling,f=c.features?.find(f=>f.id===o.id),w=Math.abs(c.end[0]-c.start[0]),dpth=Math.abs(c.end[1]-c.start[1]);
  if(!f||!w||!dpth||!["MOVE","WIDTH","DEPTH","HEIGHT"].includes(axis))return {target:o,valid:false,label:"Unsupported ceiling feature grip"};
  const n={...f};
  if(axis==="MOVE"){n.u0+=delta.x/w;n.u1+=delta.x/w;n.v0+=delta.z/dpth;n.v1+=delta.z/dpth;}
  else if(axis==="WIDTH"){if(d.tag.opposite)n.u0-=amount/w;else n.u1+=amount/w;}
  else if(axis==="DEPTH"){if(d.tag.opposite)n.v0-=amount/dpth;else n.v1+=amount/dpth;}
  else n.offsetM=round(n.offsetM+amount);
  for(const key of ["u0","u1","v0","v1"] as const)n[key]=Math.round(n[key]*1e8)/1e8;
  const ceiling={...c,features:c.features!.map(f=>f.id===o.id?n:f)},valid=validCeilingFeatures(ceiling);
  const label=valid?axis+" "+mm(axis==="WIDTH"?(n.u1-n.u0)*w:axis==="DEPTH"?(n.v1-n.v0)*dpth:axis==="HEIGHT"?n.offsetM:Math.hypot(delta.x,delta.z))+" mm":"Feature exceeds ceiling or overlaps another region";
  return {target:valid?{...o,ceiling}:o,valid,label};
 }
 if(o.kind==="roof"){
  const current=o.settings,options=current.roofOptions??DEFAULT_ROOF_OPTIONS;
  if(axis==="PITCH"){const pitchDeg=Math.max(5,Math.min(60,current.pitchDeg+amount*20));const ratio=Math.tan(pitchDeg*Math.PI/180)/Math.tan(current.pitchDeg*Math.PI/180);
 const shell={...o.shell,surfaces:o.shell.surfaces.map(s=>s.kind!=="roof"?s:{...s,vertices:s.vertices.map(p=>[p[0],o.shell.heightM+(p[1]-o.shell.heightM)*ratio,p[2]] as [number,number,number])})};
 return {target:{...o,shell,settings:{...current,pitchDeg}},valid:current.roof==="gable",label:"PITCH "+pitchDeg.toFixed(1)+"°"};}
  const key=axis==="OVERHANG"?"overhangM":axis==="FASCIA"?"fasciaM":axis==="GUTTER WIDTH"?"gutterWidthM":"gutterDepthM";
  const next={...options,[key]:round(options[key]+amount*(axis==="FASCIA"||axis==="GUTTER DEPTH"?-1:1))};
  return {target:{...o,settings:{...current,roofOptions:next}},valid:validRoofOptions(next),label:axis+" "+mm(next[key])+" mm"};
 }
 const e=o.entry,v=getCatalogueItem(e.itemId)?.visual;
 if(v?.kind!=="fixture")return {target:o,valid:false,label:"Unsupported fitting"};
 if(axis==="MOVE")return {target:{...o,entry:{...e,point:[e.point[0]+delta.x,e.point[1],e.point[2]+delta.z]}},valid:true,label:"MOVE "+mm(Math.hypot(delta.x,delta.z))+" mm"};
 if(axis==="ROTATE"){
  const x=d.tag.point.x-e.point[0],z=d.tag.point.z-e.point[2];
  if(Math.hypot(x,z)<.02||Math.hypot(x+delta.x,z+delta.z)<.02)return {target:o,valid:false,label:"Move away from rotation centre"};
  const angle=Math.atan2(z+delta.z,x+delta.x)-Math.atan2(z,x);
  const rotationDeg=(((e.rotationDeg??e.turn*90)-angle*180/Math.PI)%360+360)%360;
  return {target:{...o,entry:{...e,rotationDeg}},valid:Number.isFinite(rotationDeg),label:"ROTATE "+((rotationDeg%360+360)%360).toFixed(1)+"°"};
 }
 if(axis!=="WIDTH"&&axis!=="DEPTH"&&axis!=="HEIGHT")return {target:o,valid:false,label:"Unsupported fitting grip"};
 const entry=fixtureEdgeResize(e,axis,!!d.tag.opposite,amount);
 if(!entry)return {target:o,valid:false,label:"Outside fitting limits"};
 const size=cabinetOptions(entry)??entry.fixtureSize!;
 const key=axis==="WIDTH"?"widthM":axis==="DEPTH"?"depthM":"heightM";
 return {target:{...o,entry},valid:true,label:axis+" "+mm(size[key])+" mm"};
}
/** Reusable wireframe envelope. No scene/model mutations and no per-frame mesh allocation. */
export function createObjectDragPreview(scene:THREE.Scene){
 const cube=new THREE.BoxGeometry(1,1,1),geometry=new THREE.EdgesGeometry(cube);
 const solidMaterial=new THREE.MeshStandardMaterial({color:0xa8c7c8,transparent:true,opacity:.55,depthWrite:false,roughness:.65});
 const solid=new THREE.Mesh(cube,solidMaterial);solid.visible=false;scene.add(solid);
 const models=new THREE.Group();scene.add(models);let modelKey="",model:THREE.Group|null=null;let baseSize:[number,number,number]=[1,1,1];
 function clearModel(){if(!model)return;models.remove(model);const gs=new Set<THREE.BufferGeometry>(),ms=new Set<THREE.Material>();model.traverse(n=>{if(n instanceof THREE.Mesh){gs.add(n.geometry);for(const m of Array.isArray(n.material)?n.material:[n.material])ms.add(m);}});gs.forEach(g=>g.dispose());ms.forEach(m=>m.dispose());model=null;modelKey="";}
 const roofGeometry=new THREE.BufferGeometry(),roofMaterial=new THREE.MeshStandardMaterial({color:0x687783,side:THREE.DoubleSide,transparent:true,opacity:.65,depthWrite:false});const roofMesh=new THREE.Mesh(roofGeometry,roofMaterial);roofMesh.visible=false;scene.add(roofMesh);let roofKey="";
 const material=new THREE.LineBasicMaterial({color:0x35e5d2,depthTest:false,transparent:true,opacity:.9});
 const outline=new THREE.LineSegments(geometry,material);outline.visible=false;outline.renderOrder=21;scene.add(outline);
 return {update(o:ObjectTarget|null,valid=true,dragging=false){
  outline.visible=false;solid.visible=false;roofMesh.visible=false;models.visible=false;if(!o){clearModel();return;}
  let x=0,y=0,z=0,w=0,h=0,d=0,rotation=0;
  if(o.kind==="item"){const e=o.entry,v=getCatalogueItem(e.itemId)?.visual;if(v?.kind!=="fixture")return;const s=cabinetOptions(e)??e.fixtureSize??v;w=s.widthM;h=s.heightM;d=s.depthM;[x,y,z]=e.point;y+=h/2;rotation=(e.rotationDeg??e.turn*90)*Math.PI/180;}
  else if(o.kind==="slab"){const s=o.slab;w=s.widthM;h=s.thicknessMm/1000;d=s.depthM;x=s.x+w/2;y=s.topM-h/2;z=s.z+d/2;}
  else if(o.kind==="opening"){const a=o.wall.openings.find(v=>v.openingId===o.id);if(!a)return;const dx=o.wall.end[0]-o.wall.start[0],dz=o.wall.end[1]-o.wall.start[1],len=Math.hypot(dx,dz);if(!len)return;w=a.widthM;h=a.heightM;d=.08;x=o.wall.start[0]+dx/len*(a.offsetM+w/2);z=o.wall.start[1]+dz/len*(a.offsetM+w/2);y=a.sillHeightM+h/2;rotation=-Math.atan2(dz,dx);}
  else if(o.kind==="skylight"){const s=o.settings.roofOptions?.skylights?.find(s=>s.id===o.id),f=o.shell.skylights?.fixtures.find(f=>f.id===o.id);if(!s||!f)return;const box=new THREE.Box3().setFromPoints([...f.glass,...f.shaft].map(v=>new THREE.Vector3(...v))),centre=box.getCenter(new THREE.Vector3());[x,y,z]=centre.toArray();w=s.widthM;d=s.depthM;h=Math.max(.05,box.max.y-box.min.y);}
  else if(o.kind==="ceiling-feature"){const c=o.ceiling,f=c.features?.find(f=>f.id===o.id);if(!f)return;const [a,b,endX,endZ]=featureBounds(c,f);x=(a+endX)/2;z=(b+endZ)/2;w=endX-a;d=endZ-b;const ranges:FeatureMeshRange[]=[],vs=ceilingFeatureVertices(c,ranges),r=ranges.find(r=>r.feature.id===f.id);if(!r)return;const box=new THREE.Box3().setFromPoints(vs.slice(r.start,r.start+r.count).map(p=>new THREE.Vector3(...p)));y=(box.min.y+box.max.y)/2;h=Math.max(.05,box.max.y-box.min.y);}
  else{const vertices=o.shell.surfaces.find(s=>s.kind==="roof")?.vertices;if(!vertices?.length)return;const box=new THREE.Box3().setFromPoints(vertices.map(p=>new THREE.Vector3(...p))),center=box.getCenter(new THREE.Vector3()),size=box.getSize(new THREE.Vector3()),overhang=o.settings.roofOptions?.overhangM??DEFAULT_ROOF_OPTIONS.overhangM;[x,y,z]=center.toArray();w=size.x+2*overhang;d=size.z+2*overhang;h=Math.max(.05,size.y);}
  if(![x,y,z,w,h,d,rotation].every(Number.isFinite))return;
  outline.position.set(x,y,z);outline.scale.set(Math.max(.01,w),Math.max(.01,h),Math.max(.01,d));outline.rotation.y=rotation;material.color.setHex(valid?0x35e5d2:0xff6559);outline.visible=true;
  if(!dragging||!valid)return;
  if(o.kind==="item"){
   const e=o.entry,v=getCatalogueItem(e.itemId)?.visual;if(v?.kind!=="fixture")return;
   const key=e.id+"|"+e.itemId;
   if(key!==modelKey){clearModel();const c=cabinetOptions(e);const size=c??e.fixtureSize??v;
    model=createCatalogueFixture({...v,...size},"floor",c??undefined).group;
    baseSize=[size.widthM,size.heightM,size.depthM];modelKey=key;models.add(model);
    model.traverse(n=>{if(n instanceof THREE.Mesh){for(const m of Array.isArray(n.material)?n.material:[n.material]){m.transparent=true;m.opacity=.65;m.depthWrite=false;}}});
   }
   if(model){model.position.set(x,y-h/2,z);model.rotation.y=rotation;model.scale.set(w/baseSize[0],h/baseSize[1],d/baseSize[2]);models.visible=true;}
  }else if(o.kind==="opening"){
   const a=o.wall.openings.find(v=>v.openingId===o.id);if(!a)return;
   const key="opening|"+o.id+"|"+a.openingKind+"|"+String(a.frameColor);
   if(key!==modelKey){
    clearModel();model=new THREE.Group();modelKey=key;models.add(model);
    const frame=new THREE.MeshStandardMaterial({color:a.frameColor??0xe4e2dc,roughness:.48,transparent:true,opacity:.8,depthWrite:false});
    const glass=new THREE.MeshStandardMaterial({color:0x9cc5d5,roughness:.12,metalness:.08,transparent:true,opacity:.35,depthWrite:false});
    const leaf=new THREE.MeshStandardMaterial({color:0xe6e0d5,roughness:.6,transparent:true,opacity:.75,depthWrite:false});
    const hardware=new THREE.MeshStandardMaterial({color:0x6c747a,metalness:.75,roughness:.25});
    const unit=new THREE.BoxGeometry(1,1,1);
    const box=(sx:number,sy:number,sz:number,px:number,py:number,pz:number,m:THREE.Material)=>{const part=new THREE.Mesh(unit,m);part.scale.set(sx,sy,sz);part.position.set(px,py,pz);model!.add(part);};
    // Unit-size frame/leaf; scaling follows the proposed opening dimensions.
    const t=.045;
    for(const side of [-1,1])box(t,1,.95,side*(.5-t/2),0,0,frame);
    box(1-2*t,t,.95,0,.5-t/2,0,frame);
    if(a.openingKind==="window"){box(1-2*t,t,.95,0,-.5+t/2,0,frame);box(1-2*t,1-2*t,.12,0,0,0,glass);box(t,1-2*t,.65,0,0,0,frame);box(.12,.025,.85,.06,-.2,0,hardware);}
    else if(a.openingKind==="door"){box(1-2*t,1-t,.48,0,-t/2,0,leaf);for(const side of [-1,1])box(.11,.018,.35,.34,-.015,side*.38,hardware);}
   }
   if(model){model.position.set(x,y,z);model.rotation.y=rotation;model.scale.set(w,h,d);models.visible=true;}
  }else if(o.kind==="skylight"){
   const f=o.shell.skylights?.fixtures.find(f=>f.id===o.id);if(!f)return;
   const vs=[...f.frame,...f.glass,...f.shaft],key=JSON.stringify(vs);
   if(key!==roofKey){roofKey=key;roofGeometry.setAttribute("position",new THREE.Float32BufferAttribute(vs.flat(),3));roofGeometry.computeVertexNormals();roofGeometry.computeBoundingSphere();}
   roofMesh.visible=vs.length>0;
  }else if(o.kind==="ceiling-feature"){
   const ranges:FeatureMeshRange[]=[],vertices=ceilingFeatureVertices(o.ceiling,ranges),r=ranges.find(r=>r.feature.id===o.id);if(!r)return;
   const vs=vertices.slice(r.start,r.start+r.count),key=JSON.stringify(vs);
   if(key!==roofKey){roofKey=key;roofGeometry.setAttribute("position",new THREE.Float32BufferAttribute(vs.flat(),3));roofGeometry.computeVertexNormals();roofGeometry.computeBoundingSphere();}
   roofMesh.visible=vs.length>0;
  }else if(o.kind==="roof"){
   const vs=[...(o.shell.surfaces.find(s=>s.kind==="roof")?.vertices??[]),...roofPresentationParts(o.shell,o.settings.roofOptions??DEFAULT_ROOF_OPTIONS).flatMap(p=>p.vertices)];
   const key=JSON.stringify(vs);if(key!==roofKey){roofKey=key;roofGeometry.setAttribute("position",new THREE.Float32BufferAttribute(vs.flat(),3));roofGeometry.computeVertexNormals();roofGeometry.computeBoundingSphere();}
   roofMesh.visible=vs.length>0;
  }else{solid.position.copy(outline.position);solid.rotation.copy(outline.rotation);solid.scale.copy(outline.scale);solidMaterial.color.setHex(o.kind==="slab"?0xb5b2a9:0x9ab9c7);solid.visible=true;}
 },dispose(){clearModel();scene.remove(outline,solid,models,roofMesh);geometry.dispose();cube.dispose();material.dispose();solidMaterial.dispose();roofGeometry.dispose();roofMaterial.dispose();}};
}
