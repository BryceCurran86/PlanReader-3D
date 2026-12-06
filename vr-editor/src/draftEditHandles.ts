import {ceilingProfileOffset} from "./ceilingFeatures.ts";
import type {CeilingEdge} from "./ceilingFeatures.ts";
import * as THREE from "three";
import type {DraftGesture} from "./buildScene.ts";
import {verticalHandleY} from "./buildScene.ts";
import {snappedPoint} from "./buildPlacement.ts";
import type {PlacedWall,CeilingDraft,PlanPoint} from "./buildPlacement.ts";
export type HandleShape={kind:"wall";object:PlacedWall}|{kind:"ceiling";object:CeilingDraft};
export type DraftGripMode="all"|"move"|"stretch"|"rotate"|"height"|"thickness"|"rake";
export type DraftHandle={position:[number,number,number];mode:"move"|"stretch";anchor:PlanPoint;stretchStart?:boolean;axis?:"height"|"rotate"|"width"|"depth"|"thickness"|"rake";ceilingEdge?:CeilingEdge;heightDirection?:-1;planDirection?:PlanPoint;overheadHeight?:boolean};
const RADIUS=.16;
const PICK_RADIUS=.30;
export function draftHandlePoints(shape:HandleShape,advanced=false,overhead=false):DraftHandle[]{
 const {start:a,end:b,heightM}=shape.object,y=advanced&&shape.kind==="wall"?heightM/2:heightM+.16;
 const centre:PlanPoint=[(a[0]+b[0])/2,(a[1]+b[1])/2];
 const at=(p:PlanPoint):[number,number,number]=>[p[0],y,p[1]];
 const move:DraftHandle={position:at(centre),mode:"move",anchor:centre};
 const height:DraftHandle={position:[centre[0],shape.kind==="wall"?heightM:y+.48,centre[1]],mode:"move",anchor:centre,axis:"height"};
 if(shape.kind==="wall"){
  if(Math.hypot(a[0]-b[0],a[1]-b[1])<.6)return advanced?[move,height]:[move];
  const len=Math.hypot(b[0]-a[0],b[1]-a[1]),normal:PlanPoint=[-(b[1]-a[1])/len,(b[0]-a[0])/len];
  const rotation:DraftHandle={position:at([centre[0]+normal[0]*.65,centre[1]+normal[1]*.65]),mode:"move",anchor:centre,axis:"rotate"};
  const width:DraftHandle={position:at([centre[0]+normal[0]*1.35,centre[1]+normal[1]*1.35]),mode:"move",anchor:centre,axis:"thickness",planDirection:normal};
  const overheadHeight:DraftHandle={...height,position:[centre[0]-normal[0]*.8,heightM+.16,centre[1]-normal[1]*.8],planDirection:[-normal[0],-normal[1]],overheadHeight:true};
  return [move,{position:at(a),mode:"stretch",anchor:b,stretchStart:true},
   {position:at(b),mode:"stretch",anchor:a,stretchStart:false},...(advanced?[overhead?overheadHeight:height,...(overhead?[]:[{...height,position:[centre[0],0,centre[1]] as [number,number,number],heightDirection:-1 as const}]),rotation,width]:[])];
 }
 const x0=Math.min(a[0],b[0]),x1=Math.max(a[0],b[0]),z0=Math.min(a[1],b[1]),z1=Math.max(a[1],b[1]);
 if(x1-x0<.6||z1-z0<.6)return advanced?[move,height]:[move];
 const corners:PlanPoint[]=[[x0,z0],[x1,z0],[x1,z1],[x0,z1]];
 return [move,...corners.map((p,i):DraftHandle=>({position:at(p),mode:"stretch",anchor:corners[(i+2)%4]})),...(advanced?[height,{position:at([x1,centre[1]]),mode:"stretch" as const,anchor:[x0,z0] as PlanPoint,axis:"width" as const},{position:at([x0,centre[1]]),mode:"stretch" as const,anchor:[x1,z0] as PlanPoint,axis:"width" as const},{position:at([centre[0],z1]),mode:"stretch" as const,anchor:[x0,z0] as PlanPoint,axis:"depth" as const},{position:at([centre[0],z0]),mode:"stretch" as const,anchor:[x0,z1] as PlanPoint,axis:"depth" as const}]:[])];
}
export function activeDraftHandles(shape:HandleShape,advanced=false,overhead=false,mode:DraftGripMode="all"):DraftHandle[]{
 if(mode==="rake"){
  if(shape.kind==="wall"){const w=shape.object;return [w.start,w.end].map((p,i):DraftHandle=>({position:[p[0],(i?w.endHeightM??w.heightM:w.heightM)+.16,p[1]],mode:"move",anchor:p,axis:"rake",stretchStart:i===0,overheadHeight:false}));}
  const c=shape.object,x0=Math.min(c.start[0],c.end[0]),x1=Math.max(c.start[0],c.end[0]),z0=Math.min(c.start[1],c.end[1]),z1=Math.max(c.start[1],c.end[1]);
  const cx=(x0+x1)/2,cz=(z0+z1)/2;
  const edge=(axis:"x"|"z",side:"min"|"max",p:PlanPoint,direction:PlanPoint):DraftHandle=>({mode:"move",axis:"rake",ceilingEdge:{axis,side},position:[p[0],c.heightM+ceilingProfileOffset(c,...p)+.16,p[1]],anchor:p,planDirection:direction,overheadHeight:overhead});
  return [edge("x","min",[x0,cz],[-1,0]),edge("x","max",[x1,cz],[1,0]),edge("z","min",[cx,z0],[0,-1]),edge("z","max",[cx,z1],[0,1])].filter(h=>!c.profile||c.profile.kind==="raked"&&h.ceilingEdge?.axis===c.profile.axis);
 }
 const all=draftHandlePoints(shape,advanced,overhead);
 return mode==="all"?all:all.filter(h=>mode==="move"?h.mode==="move"&&!h.axis:mode==="stretch"?h.mode==="stretch":h.axis===mode);
}
export function pickDraftEditHandle(shape:HandleShape,ray:THREE.Ray,advanced=false,overhead=false,mode:DraftGripMode="all",pickRadius=PICK_RADIUS):DraftGesture|null{
 const points=activeDraftHandles(shape,advanced,overhead,mode);
 // A vertical/near-vertical ray cannot reliably control height; do not let
 // the height grip occlude the coincident move grip in plan view.
 const hits=points.filter(h=>(h.axis!=="height"&&h.axis!=="rake")||h.overheadHeight||(!overhead&&Math.hypot(ray.direction.x,ray.direction.z)>.12)).map(h=>({h,p:new THREE.Vector3(...h.position)}))
  .filter(({p})=>p.clone().sub(ray.origin).dot(ray.direction)>=0&&ray.distanceSqToPoint(p)<=pickRadius*pickRadius)
  .sort((a,b)=>{const da=ray.distanceSqToPoint(a.p),db=ray.distanceSqToPoint(b.p);const exactA=da<=RADIUS*RADIUS,exactB=db<=RADIUS*RADIUS;if(exactA!==exactB)return exactA?-1:1;if(!exactA)return da-db;const entry=(p:THREE.Vector3)=>p.clone().sub(ray.origin).dot(ray.direction)-Math.sqrt(Math.max(0,RADIUS*RADIUS-ray.distanceSqToPoint(p)));return entry(a.p)-entry(b.p);});
 if(!hits.length)return null;
 const h=hits[0].h;
 const floor=ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0,1,0),advanced?-h.position[1]:0),new THREE.Vector3());
 const from=floor?snappedPoint([floor.x,floor.z]):snappedPoint([hits[0].p.x,hits[0].p.z]);
 if(!from)return null;
 const shared={mode:h.mode,from,anchor:h.anchor,levelId:shape.object.levelId,direct:true as const,stretchStart:h.stretchStart,...(advanced?{handleY:h.position[1],handleAxis:h.axis,ceilingEdge:h.ceilingEdge,heightDirection:h.heightDirection,handlePlanDirection:h.planDirection,overheadHeight:h.overheadHeight,handleOriginY:verticalHandleY(ray,h.anchor)??h.position[1],grabPoint:h.position,grabRayOrigin:ray.origin.toArray() as [number,number,number],grabRayDirection:ray.direction.toArray() as [number,number,number]}:{})};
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
 let previousMode:DraftGripMode="all";
 return {group,dispose(){group.clear();geometry.dispose();rotationGeometry.dispose();materials.forEach(m=>m.dispose());},update(shape:HandleShape|null,overhead=false,mode:DraftGripMode="all"){
  group.visible=shape!==null;
  if(!shape){previous=null;return;}
  if(previous?.object===shape.object&&previous.kind===shape.kind&&previousOverhead===overhead&&previousMode===mode)return;
  previous=shape;previousOverhead=overhead;previousMode=mode;
  const points=activeDraftHandles(shape,advanced,overhead,mode);
  meshes.forEach((m,i)=>{m.visible=!!points[i]&&!(overhead&&points[i].axis==="height"&&!points[i].overheadHeight);if(points[i]){const h=points[i];m.position.set(...h.position);m.geometry=h.axis==="rotate"?rotationGeometry:geometry;m.material=materials[h.axis==="height"||h.axis==="rake"?2:h.axis==="rotate"?3:h.mode==="move"&&!h.axis?0:1];}});
 }};
}
