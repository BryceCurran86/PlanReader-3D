import * as THREE from "three";
import type {DraftGesture} from "./buildScene.ts";
import {verticalHandleY} from "./buildScene.ts";
import {snappedPoint} from "./buildPlacement.ts";
import type {PlacedWall,CeilingDraft,PlanPoint} from "./buildPlacement.ts";
export type HandleShape={kind:"wall";object:PlacedWall}|{kind:"ceiling";object:CeilingDraft};
export type DraftHandle={position:[number,number,number];mode:"move"|"stretch";anchor:PlanPoint;stretchStart?:boolean;axis?:"height"|"rotate"|"width"|"depth";heightDirection?:-1};
const RADIUS=.13;
export function draftHandlePoints(shape:HandleShape,advanced=false):DraftHandle[]{
 const {start:a,end:b,heightM}=shape.object,y=advanced&&shape.kind==="wall"?heightM/2:heightM+.16;
 const centre:PlanPoint=[(a[0]+b[0])/2,(a[1]+b[1])/2];
 const at=(p:PlanPoint):[number,number,number]=>[p[0],y,p[1]];
 const move:DraftHandle={position:at(centre),mode:"move",anchor:centre};
 const height:DraftHandle={position:[centre[0],shape.kind==="wall"?heightM:y+.48,centre[1]],mode:"move",anchor:centre,axis:"height"};
 if(shape.kind==="wall"){
  if(Math.hypot(a[0]-b[0],a[1]-b[1])<.6)return advanced?[move,height]:[move];
  const len=Math.hypot(b[0]-a[0],b[1]-a[1]);
  const rotation:DraftHandle={position:at([centre[0]-(b[1]-a[1])/len*.65,centre[1]+(b[0]-a[0])/len*.65]),mode:"move",anchor:centre,axis:"rotate"};
  return [move,{position:at(a),mode:"stretch",anchor:b,stretchStart:true},
   {position:at(b),mode:"stretch",anchor:a,stretchStart:false},...(advanced?[height,{...height,position:[centre[0],0,centre[1]] as [number,number,number],heightDirection:-1 as const},rotation]:[])];
 }
 const x0=Math.min(a[0],b[0]),x1=Math.max(a[0],b[0]),z0=Math.min(a[1],b[1]),z1=Math.max(a[1],b[1]);
 if(x1-x0<.6||z1-z0<.6)return advanced?[move,height]:[move];
 const corners:PlanPoint[]=[[x0,z0],[x1,z0],[x1,z1],[x0,z1]];
 return [move,...corners.map((p,i):DraftHandle=>({position:at(p),mode:"stretch",anchor:corners[(i+2)%4]})),...(advanced?[height,{position:at([x1,centre[1]]),mode:"stretch" as const,anchor:[x0,z0] as PlanPoint,axis:"width" as const},{position:at([x0,centre[1]]),mode:"stretch" as const,anchor:[x1,z0] as PlanPoint,axis:"width" as const},{position:at([centre[0],z1]),mode:"stretch" as const,anchor:[x0,z0] as PlanPoint,axis:"depth" as const},{position:at([centre[0],z0]),mode:"stretch" as const,anchor:[x0,z1] as PlanPoint,axis:"depth" as const}]:[])];
}
export function pickDraftEditHandle(shape:HandleShape,ray:THREE.Ray,advanced=false,overhead=false):DraftGesture|null{
 const points=draftHandlePoints(shape,advanced);
 // A vertical/near-vertical ray cannot reliably control height; do not let
 // the height grip occlude the coincident move grip in plan view.
 // Keep the visible diamonds compact; advanced desktop/XR grips have a
 // larger invisible hit envelope. Actual hits beat near misses, so a nearby
 // move grip cannot steal an explicitly aimed-at resize grip.
 const pickRadius=advanced?.22:RADIUS;
 const hits=points.filter(h=>h.axis!=="height"||(!overhead&&Math.hypot(ray.direction.x,ray.direction.z)>.12)).map(h=>{
  const p=new THREE.Vector3(...h.position);
  return {h,p,along:p.clone().sub(ray.origin).dot(ray.direction),distance:ray.distanceSqToPoint(p)};
 }).filter(v=>v.along>=0&&v.distance<=pickRadius*pickRadius)
  .sort((a,b)=>{
   const exactA=a.distance<=RADIUS*RADIUS,exactB=b.distance<=RADIUS*RADIUS;
   if(exactA!==exactB)return exactA?-1:1;
   if(!exactA)return a.distance-b.distance||a.along-b.along;
   const entry=(v:typeof a)=>v.along-Math.sqrt(Math.max(0,RADIUS*RADIUS-v.distance));
   return entry(a)-entry(b);
  });
 if(!hits.length)return null;
 const h=hits[0].h;
 const floor=ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0,1,0),advanced?-h.position[1]:0),new THREE.Vector3());
 const from=floor?snappedPoint([floor.x,floor.z]):snappedPoint([hits[0].p.x,hits[0].p.z]);
 if(!from)return null;
 const shared={mode:h.mode,from,anchor:h.anchor,levelId:shape.object.levelId,direct:true as const,stretchStart:h.stretchStart,...(advanced?{handleY:h.position[1],handleAxis:h.axis,heightDirection:h.heightDirection,handleOriginY:verticalHandleY(ray,h.anchor)??h.position[1]}:{})};
 return shape.kind==="wall"?{...shared,kind:"wall",previous:shape.object}:{...shared,kind:"ceiling",previous:shape.object};
}
/** Reusable, camera-facing tags. Canvas textures allocated once per label, not per frame. */
export function createEditTag(label:string,color:number){
 const canvas=document.createElement("canvas");canvas.width=512;canvas.height=160;
 const ctx=canvas.getContext("2d");
 if(ctx){ctx.fillStyle="#16232f";ctx.fillRect(0,0,512,160);ctx.strokeStyle="#"+color.toString(16).padStart(6,"0");ctx.lineWidth=12;ctx.strokeRect(6,6,500,148);ctx.fillStyle="#fff";ctx.font="bold 72px sans-serif";ctx.textAlign="center";ctx.textBaseline="middle";ctx.fillText(label,256,80,480);}
 const map=new THREE.CanvasTexture(canvas);map.colorSpace=THREE.SRGBColorSpace;
 const material=new THREE.SpriteMaterial({map,depthTest:false,depthWrite:false});
 const sprite=new THREE.Sprite(material);sprite.scale.set(.64,.2,1);sprite.renderOrder=22;
 return {sprite,dispose(){map.dispose();material.dispose();}};
}
export function createDraftEditHandles(advanced=false){
 const group=new THREE.Group();group.name="DraftEditHandles";group.visible=false;
 const geometry=new THREE.OctahedronGeometry(RADIUS,0);
 const rotationGeometry=new THREE.TorusGeometry(RADIUS*.72,RADIUS*.18,8,32);rotationGeometry.rotateX(Math.PI/2);
 const materials=[0x16ad83,0x3b82f6,0x3b82f6,0xe58b29].map(color=>new THREE.MeshBasicMaterial({color,depthTest:false,depthWrite:false}));
 const meshes=Array.from({length:advanced?10:5},(_,i)=>{
  const mesh=new THREE.Mesh<THREE.BufferGeometry,THREE.MeshBasicMaterial>(geometry,materials[i===0?0:1]);
  mesh.renderOrder=20;mesh.visible=false;group.add(mesh);return mesh;
 });
 let previous:HandleShape|null=null;
 let previousOverhead=false;
 return {group,dispose(){group.clear();geometry.dispose();rotationGeometry.dispose();materials.forEach(m=>m.dispose());},update(shape:HandleShape|null,overhead=false){
  group.visible=shape!==null;
  if(!shape){previous=null;return;}
  if(previous?.object===shape.object&&previous.kind===shape.kind&&previousOverhead===overhead)return;
  previous=shape;previousOverhead=overhead;
  const points=draftHandlePoints(shape,advanced);
  meshes.forEach((m,i)=>{m.visible=!!points[i]&&!(overhead&&points[i].axis==="height");if(points[i]){const h=points[i];m.position.set(...h.position);m.geometry=h.axis==="rotate"?rotationGeometry:geometry;m.material=materials[h.axis==="height"?2:h.axis==="rotate"?3:h.mode==="move"?0:1];}});
 }};
}
