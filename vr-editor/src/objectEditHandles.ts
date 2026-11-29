import * as THREE from "three";
import {createEditTag} from "./draftEditHandles.ts";
import {cabinetOptions} from "./itemPlacement.ts";
import type {PlacedItem} from "./itemPlacement.ts";
import type {IndependentSlab} from "./independentSlabs.ts";
import {getCatalogueItem} from "./itemCatalogue.ts";
import type {PlacedWall} from "./buildPlacement.ts";
import type {DraftShell,ShellSettings} from "./connectedDraftShell.ts";
import {DEFAULT_ROOF_OPTIONS} from "./roofPresentation.ts";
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
