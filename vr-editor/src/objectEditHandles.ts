import * as THREE from "three";
import {createEditTag} from "./draftEditHandles.ts";
import {cabinetOptions} from "./itemPlacement.ts";
import type {PlacedItem} from "./itemPlacement.ts";
import type {IndependentSlab} from "./independentSlabs.ts";
import {getCatalogueItem} from "./itemCatalogue.ts";
import type {PlacedWall} from "./buildPlacement.ts";
import type {DraftShell,ShellSettings} from "./connectedDraftShell.ts";
import {validSlab} from "./independentSlabs.ts";
import {validFixtureSize,validCabinetOptions} from "./itemPlacement.ts";
import {DEFAULT_ROOF_OPTIONS,validRoofOptions} from "./roofPresentation.ts";
import {exactDraftOpening} from "./vrDraftGeometry.ts";
export type ObjectTarget={kind:"roof";shell:DraftShell;settings:ShellSettings}|{kind:"item";entry:PlacedItem}|{kind:"slab";slab:IndependentSlab}|{kind:"opening";wall:PlacedWall;id:string};
type Axis="MOVE"|"WIDTH"|"DEPTH"|"HEIGHT"|"ROTATE"|"THICKNESS"|"SILL"|"PITCH"|"OVERHANG"|"FASCIA"|"GUTTER WIDTH"|"GUTTER DEPTH";
type Tag={axis:Axis;point:THREE.Vector3;direction:THREE.Vector3};
const colors:Record<Axis,number>={MOVE:0xe58b29,WIDTH:0x3b82f6,DEPTH:0x3b82f6,HEIGHT:0x16ad83,ROTATE:0x9363c5,THICKNESS:0x16ad83,SILL:0x16ad83,PITCH:0x16ad83,OVERHANG:0x3b82f6,FASCIA:0x16ad83,"GUTTER WIDTH":0x3b82f6,"GUTTER DEPTH":0x16ad83};
export function objectTags(target:ObjectTarget):Tag[]{
 const X=new THREE.Vector3(1,0,0),Y=new THREE.Vector3(0,1,0),Z=new THREE.Vector3(0,0,1);
 const tag=(axis:Axis,p:THREE.Vector3,d:THREE.Vector3)=>({axis,point:p,direction:d});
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
  return [tag("MOVE",at(o.offsetM+o.widthM/2,o.sillHeightM+o.heightM/2),d),tag("WIDTH",at(o.offsetM+o.widthM+.18,o.sillHeightM+o.heightM/2),d),tag("HEIGHT",at(o.offsetM+o.widthM/2,o.sillHeightM+o.heightM+.2),Y),...(o.openingKind==="window"?[tag("SILL",at(o.offsetM+o.widthM/2,o.sillHeightM-.18),Y)]:[])];
 }
 if(target.kind==="slab"){
  const s=target.slab,c=new THREE.Vector3(s.x+s.widthM/2,s.topM+.22,s.z+s.depthM/2);
  return [tag("MOVE",c,X),tag("WIDTH",c.clone().addScaledVector(X,s.widthM/2+.2),X),tag("DEPTH",c.clone().addScaledVector(Z,s.depthM/2+.2),Z),tag("THICKNESS",c.clone().addScaledVector(Y,.45),Y)];
 }
 const e=target.entry,v=getCatalogueItem(e.itemId)?.visual;if(v?.kind!=="fixture")return [];
 const options=cabinetOptions(e),s=options??e.fixtureSize??v;
 const x=X.clone().applyAxisAngle(Y,(e.rotationDeg??e.turn*90)*Math.PI/180),z=Z.clone().applyAxisAngle(Y,(e.rotationDeg??e.turn*90)*Math.PI/180);
 const c=new THREE.Vector3(...e.point);c.y+=s.heightM+.2;
 return [tag("MOVE",c,X),tag("ROTATE",c.clone().addScaledVector(x,-s.widthM/2-.35),x),...([tag("WIDTH",c.clone().addScaledVector(x,s.widthM/2+.2),x),tag("DEPTH",c.clone().addScaledVector(z,s.depthM/2+.2),z),tag("HEIGHT",c.clone().addScaledVector(Y,.45),Y)])];
}
export type ObjectDrag={target:ObjectTarget;tag:Tag;origin:THREE.Vector3;plane:THREE.Plane;hand?:THREE.Vector3};
export function beginObjectDrag(target:ObjectTarget,ray:THREE.Ray,hand?:THREE.Vector3):ObjectDrag|null{
 const hit=objectTags(target).filter(t=>t.point.clone().sub(ray.origin).dot(ray.direction)>=0&&ray.distanceSqToPoint(t.point)<.26**2).sort((a,b)=>ray.distanceSqToPoint(a.point)-ray.distanceSqToPoint(b.point))[0];if(!hit)return null;
 const normal=hit.axis==="HEIGHT"||hit.axis==="SILL"||hit.axis==="THICKNESS"||hit.axis==="PITCH"||hit.axis==="FASCIA"||hit.axis==="GUTTER DEPTH"?new THREE.Vector3(ray.direction.x,0,ray.direction.z).normalize():new THREE.Vector3(0,1,0);
 if(normal.lengthSq()<.1)normal.set(0,0,1);
 const plane=new THREE.Plane().setFromNormalAndCoplanarPoint(normal,hit.point);
 return {target,tag:hit,plane,origin:ray.intersectPlane(plane,new THREE.Vector3())??hit.point.clone(),hand:hand?.clone()};
}
export function objectDelta(d:ObjectDrag,ray:THREE.Ray,hand?:THREE.Vector3){
 return hand&&d.hand?hand.clone().sub(d.hand):ray.intersectPlane(d.plane,new THREE.Vector3())?.sub(d.origin)??null;
}
export function openingHandleEdit(d:ObjectDrag,delta:THREE.Vector3){
 if(d.target.kind!=="opening")return null;const {wall,id}=d.target,o=wall.openings.find(o=>o.openingId===id);if(!o)return null;
 const field=d.tag.axis==="MOVE"?"offset":d.tag.axis==="WIDTH"?"width":d.tag.axis==="HEIGHT"?"height":"sill";
 const base=field==="offset"?o.offsetM:field==="width"?o.widthM:field==="height"?o.heightM:o.sillHeightM;
 return exactDraftOpening(wall,id,field,Math.round((base+delta.dot(d.tag.direction))*1000));
}
export function createObjectEditHandles(scene:THREE.Scene){
 const root=new THREE.Group();scene.add(root);const tags=Object.keys(colors).map(axis=>({axis:axis as Axis,...createEditTag(axis,colors[axis as Axis])}));
 for(const t of tags){root.add(t.sprite);t.sprite.visible=false;}
 return {update(target:ObjectTarget|null){const points=target?objectTags(target):[];for(const t of tags){const p=points.find(p=>p.axis===t.axis);t.sprite.visible=!!p;if(p)t.sprite.position.copy(p.point);}},dispose(){scene.remove(root);tags.forEach(t=>t.dispose());}};
}

/** Geometry-only preview, never changes the saved design. Host collision
 * and retention checks still run on release in the existing edit reducers. */
export function objectPreview(d:ObjectDrag,delta:THREE.Vector3):{target:ObjectTarget;valid:boolean;label:string}{
 const o=d.target,axis=d.tag.axis,amount=delta.dot(d.tag.direction),mm=(v:number)=>Math.round(v*1000),round=(v:number)=>mm(v)/1000;
 if(o.kind==="opening"){
  const wall=openingHandleEdit(d,delta);
  const opening=wall?.openings.find(x=>x.openingId===o.id);
  return {target:wall?{...o,wall}:o,valid:!!wall,label:opening?axis+" "+mm(axis==="MOVE"?opening.offsetM:axis==="WIDTH"?opening.widthM:axis==="HEIGHT"?opening.heightM:opening.sillHeightM)+" mm":"Outside opening limits"};
 }
 if(o.kind==="slab"){
  const s=o.slab,next=axis==="MOVE"?{...s,x:round(s.x+delta.x),z:round(s.z+delta.z)}:axis==="WIDTH"?{...s,widthM:round(s.widthM+amount)}:axis==="DEPTH"?{...s,depthM:round(s.depthM+amount)}:{...s,thicknessMm:Math.round(s.thicknessMm+amount*1000)};
  return {target:{...o,slab:next},valid:validSlab(next),label:axis+" "+(axis==="MOVE"?mm(Math.hypot(delta.x,delta.z)):axis==="WIDTH"?mm(next.widthM):axis==="DEPTH"?mm(next.depthM):next.thicknessMm)+" mm"};
 }
 if(o.kind==="roof"){
  const current=o.settings,options=current.roofOptions??DEFAULT_ROOF_OPTIONS;
  if(axis==="PITCH"){const pitchDeg=Math.max(5,Math.min(60,current.pitchDeg+amount*20));return {target:{...o,settings:{...current,pitchDeg}},valid:current.roof==="gable",label:"PITCH "+pitchDeg.toFixed(1)+"°"};}
  const key=axis==="OVERHANG"?"overhangM":axis==="FASCIA"?"fasciaM":axis==="GUTTER WIDTH"?"gutterWidthM":"gutterDepthM";
  const next={...options,[key]:round(options[key]+amount*(axis==="FASCIA"||axis==="GUTTER DEPTH"?-1:1))};
  return {target:{...o,settings:{...current,roofOptions:next}},valid:validRoofOptions(next),label:axis+" "+mm(next[key])+" mm"};
 }
 const e=o.entry,c=cabinetOptions(e),v=getCatalogueItem(e.itemId)?.visual;
 if(v?.kind!=="fixture")return {target:o,valid:false,label:"Unsupported fitting"};
 if(axis==="MOVE")return {target:{...o,entry:{...e,point:[e.point[0]+delta.x,e.point[1],e.point[2]+delta.z]}},valid:true,label:"MOVE "+mm(Math.hypot(delta.x,delta.z))+" mm"};
 if(axis==="ROTATE"){
  const x=d.tag.point.x-e.point[0],z=d.tag.point.z-e.point[2],angle=Math.atan2(z+delta.z,x+delta.x)-Math.atan2(z,x);
  const rotationDeg=(e.rotationDeg??e.turn*90)-angle*180/Math.PI;
  return {target:{...o,entry:{...e,rotationDeg}},valid:Number.isFinite(rotationDeg),label:"ROTATE "+((rotationDeg%360+360)%360).toFixed(1)+"°"};
 }
 const size=c??e.fixtureSize??{widthM:v.widthM,heightM:v.heightM,depthM:v.depthM};
 const key=axis==="WIDTH"?"widthM":axis==="DEPTH"?"depthM":"heightM";
 if(c){const cabinet={...c,[key]:round(c[key]+amount)};return {target:{...o,entry:{...e,cabinet}},valid:validCabinetOptions(cabinet),label:axis+" "+mm(cabinet[key])+" mm"};}
 const fixtureSize={...size,[key]:round(size[key]+amount)};
 return {target:{...o,entry:{...e,fixtureSize}},valid:validFixtureSize(fixtureSize),label:axis+" "+mm(fixtureSize[key])+" mm"};
}
/** Reusable wireframe envelope. No scene/model mutations and no per-frame mesh allocation. */
export function createObjectDragPreview(scene:THREE.Scene){
 const geometry=new THREE.EdgesGeometry(new THREE.BoxGeometry(1,1,1));
 const material=new THREE.LineBasicMaterial({color:0x35e5d2,depthTest:false,transparent:true,opacity:.9});
 const outline=new THREE.LineSegments(geometry,material);outline.visible=false;outline.renderOrder=21;scene.add(outline);
 return {update(o:ObjectTarget|null,valid=true){
  outline.visible=false;if(!o)return;
  let x=0,y=0,z=0,w=0,h=0,d=0,rotation=0;
  if(o.kind==="item"){const e=o.entry,v=getCatalogueItem(e.itemId)?.visual;if(v?.kind!=="fixture")return;const s=cabinetOptions(e)??e.fixtureSize??v;w=s.widthM;h=s.heightM;d=s.depthM;[x,y,z]=e.point;y+=h/2;rotation=(e.rotationDeg??e.turn*90)*Math.PI/180;}
  else if(o.kind==="slab"){const s=o.slab;w=s.widthM;h=s.thicknessMm/1000;d=s.depthM;x=s.x+w/2;y=s.topM-h/2;z=s.z+d/2;}
  else if(o.kind==="opening"){const a=o.wall.openings.find(v=>v.openingId===o.id);if(!a)return;const dx=o.wall.end[0]-o.wall.start[0],dz=o.wall.end[1]-o.wall.start[1],len=Math.hypot(dx,dz);if(!len)return;w=a.widthM;h=a.heightM;d=.08;x=o.wall.start[0]+dx/len*(a.offsetM+w/2);z=o.wall.start[1]+dz/len*(a.offsetM+w/2);y=a.sillHeightM+h/2;rotation=-Math.atan2(dz,dx);}
  else{const vertices=o.shell.surfaces.find(s=>s.kind==="roof")?.vertices;if(!vertices?.length)return;const box=new THREE.Box3().setFromPoints(vertices.map(p=>new THREE.Vector3(...p))),center=box.getCenter(new THREE.Vector3()),size=box.getSize(new THREE.Vector3()),overhang=o.settings.roofOptions?.overhangM??DEFAULT_ROOF_OPTIONS.overhangM;[x,y,z]=center.toArray();w=size.x+2*overhang;d=size.z+2*overhang;h=Math.max(.05,size.y);}
  if(![x,y,z,w,h,d,rotation].every(Number.isFinite))return;
  outline.position.set(x,y,z);outline.scale.set(Math.max(.01,w),Math.max(.01,h),Math.max(.01,d));outline.rotation.y=rotation;material.color.setHex(valid?0x35e5d2:0xff6559);outline.visible=true;
 },dispose(){scene.remove(outline);geometry.dispose();material.dispose();}};
}
