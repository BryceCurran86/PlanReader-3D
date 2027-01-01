import {localFraming,trussSpacingAuthority} from "./localFraming.ts";
import {nominalRoofTrusses} from "./nominalRoofTrusses.ts";
import {cutRoofFraming} from "./cutTrusses.ts";
import {ceilingFeatureVertices,featureBounds,ceilingProfileOffset} from "./ceilingFeatures.ts";
import * as THREE from "three";
import type {WallVisual,CeilingDraft} from "./buildPlacement.ts";
import {planLength} from "./buildPlacement.ts";
import type {DraftShell} from "./connectedDraftShell.ts";
import {auWallFramingVisual,type AuSheet,type AuWindClass} from "./auFramingVisual.ts";
import {galvanizedHardwareMaterial,structuralBracingPlyMaterial,structuralTimberMaterial} from "./photorealMaterials.ts";
import {freezeStaticMesh,sharedUnitBox,sharedUnitCylinder10} from "./renderPerformancePool.ts";

type Point=[number,number,number];
type Member={a:Point;b:Point;width:number;depth:number};
function memberMesh(members:Member[],color:number,kind:string,round=false,hardwareKind?:"rod"|"washer"|"strap"|"nail-plate"|"nut"){
 if(!members.length)return null;
 const mat=hardwareKind
  ? galvanizedHardwareMaterial(hardwareKind)
  : kind==="tie-down"
   ? galvanizedHardwareMaterial(round?"rod":"washer")
   : kind==="bracing"
    ? galvanizedHardwareMaterial("strap")
    : kind==="ceiling-frame"||kind==="roof-frame"
     ? structuralTimberMaterial(kind,false)
     : new THREE.MeshStandardMaterial({color,roughness:.85,metalness:0});
 const mesh=new THREE.InstancedMesh(round?sharedUnitCylinder10():sharedUnitBox(),mat,members.length);
 const a=new THREE.Vector3(),b=new THREE.Vector3(),up=new THREE.Vector3(0,1,0),dir=new THREE.Vector3(),obj=new THREE.Object3D();
 members.forEach((m,i)=>{
  a.set(...m.a);b.set(...m.b);dir.subVectors(b,a);
  obj.position.copy(a).addScaledVector(dir,.5);
  // Timber stands on its edge: the narrow face is level and the deep face is upright, whichever way the member runs.
  if(!round&&Math.hypot(dir.x,dir.z)>1e-4){
   const along=dir.clone().normalize(),side=new THREE.Vector3(-along.z,0,along.x).normalize();
   obj.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(side,along,new THREE.Vector3().crossVectors(side,along)));
  }else obj.quaternion.setFromUnitVectors(up,dir.clone().normalize());
  obj.scale.set(m.width,dir.length(),m.depth);obj.updateMatrix();mesh.setMatrixAt(i,obj.matrix);
 });
 mesh.instanceMatrix.needsUpdate=true;mesh.computeBoundingBox();mesh.computeBoundingSphere();
 mesh.castShadow=hardwareKind!=="nut";mesh.receiveShadow=true;
 mesh.userData.constructionAccessory=kind;mesh.visible=false;
 return freezeStaticMesh(mesh);
}
function bracingSheetMesh(sheets:AuSheet[]){
 if(!sheets.length)return null;
 const mesh=new THREE.InstancedMesh(sharedUnitBox(),structuralBracingPlyMaterial(),sheets.length);
 const x=new THREE.Vector3(),y=new THREE.Vector3(),z=new THREE.Vector3(),obj=new THREE.Object3D();
 const basis=new THREE.Matrix4();
 sheets.forEach((s,i)=>{
  x.set(...s.along);if(x.length()<1e-8)return;x.normalize();
  y.set(...s.up);if(y.length()<1e-8)return;y.normalize();
  z.crossVectors(x,y);if(z.length()<1e-8)return;z.normalize();
  y.crossVectors(z,x).normalize();
  basis.makeBasis(x,y,z);
  obj.position.set(s.origin[0]+s.along[0]/2+s.up[0]/2,s.origin[1]+s.along[1]/2+s.up[1]/2,s.origin[2]+s.along[2]/2+s.up[2]/2);
  obj.quaternion.setFromRotationMatrix(basis);
  obj.scale.set(s.width,s.height,s.thickness);
  obj.updateMatrix();
  mesh.setMatrixAt(i,obj.matrix);
 });
 mesh.instanceMatrix.needsUpdate=true;mesh.computeBoundingBox();mesh.computeBoundingSphere();
 mesh.castShadow=true;mesh.receiveShadow=true;
 mesh.userData.constructionAccessory="bracing";mesh.userData.auBracingSheets=true;mesh.visible=false;
 return freezeStaticMesh(mesh);
}
/** AS 1684-style wall bracing sheets / straps and continuous cyclone rods.
 * Follows exact free solid bays, openings, and wind class. Not a capacity schedule. */
export function nominalWallConnections(wall:WallVisual,windClass:AuWindClass="N2"){
 const group=new THREE.Group();
 const visual=auWallFramingVisual(wall,windClass);
 group.userData.auFraming={freeBays:visual.freeBays,certified:false,sheets:visual.sheets.length,rods:visual.rods.length,windClass:visual.windClass,bracingCapacityKn:visual.bracingCapacityKn};
 const sheets=bracingSheetMesh(visual.sheets);
 const straps=memberMesh(visual.straps,0x7a8790,"bracing",false,"strap");
 const rods=memberMesh(visual.rods,0x8a9094,"tie-down",true,"rod");
 const washers=memberMesh(visual.washers,0x9aa0a4,"tie-down",false,"washer");
 const nuts=memberMesh(visual.hexNuts,0x8e989e,"tie-down",true,"nut");
 if(sheets)group.add(sheets);if(straps)group.add(straps);if(rods)group.add(rods);if(washers)group.add(washers);if(nuts)group.add(nuts);
 return group;
}
/** Perimeter backing follows the actual polygon and sloped ceiling. */
export function ceilingPerimeterMembers(c:Pick<CeilingDraft,"start"|"end"|"heightM"|"polygon"|"profile">):Member[]{
 const x0=Math.min(c.start[0],c.end[0]),x1=Math.max(c.start[0],c.end[0]),z0=Math.min(c.start[1],c.end[1]),z1=Math.max(c.start[1],c.end[1]);
 const points=c.polygon??[[x0,z0],[x1,z0],[x1,z1],[x0,z1]];
 const axis=c.profile?.axis==="x"?0:1,ridge=(c.start[axis]+c.end[axis])/2;
 const result:Member[]=[];
 const at=(p:number[]):Point=>[p[0],c.heightM+ceilingProfileOffset(c as CeilingDraft,p[0],p[1])+.07,p[1]];
 for(let i=0;i<points.length;i++){
  const p=points[i],q=points[(i+1)%points.length],chain=[p];
  if(c.profile?.kind==="vaulted"&&(p[axis]-ridge)*(q[axis]-ridge)<0){const t=(ridge-p[axis])/(q[axis]-p[axis]);chain.push([p[0]+(q[0]-p[0])*t,p[1]+(q[1]-p[1])*t]);}
  chain.push(q);for(let j=0;j+1<chain.length;j++)if(Math.hypot(chain[j][0]-chain[j+1][0],chain[j][1]-chain[j+1][1])>.025)result.push({a:at(chain[j]),b:at(chain[j+1]),width:.045,depth:.09});
 }
 return result;
}
/** Visual-only joists/battens for an explicit rectangular ceiling draft. */
export function nominalCeilingFraming(ceiling:Pick<CeilingDraft,"start"|"end"|"heightM"|"polygon">){
 const x0=Math.min(ceiling.start[0],ceiling.end[0]),x1=Math.max(ceiling.start[0],ceiling.end[0]);
 const z0=Math.min(ceiling.start[1],ceiling.end[1]),z1=Math.max(ceiling.start[1],ceiling.end[1]),h=ceiling.heightM;
 if(![x0,x1,z0,z1,h].every(Number.isFinite)||x1-x0<.1||z1-z0<.1||x1-x0>20||z1-z0>20||h<.1||h>20)return null;
 if(ceiling.polygon){
  const points=ceiling.polygon;
  const triangles=THREE.ShapeUtils.triangulateShape(points.map(p=>new THREE.Vector2(...p)),[]);
  const vertices=triangles.flatMap(t=>t.map(i=>[points[i][0],h,points[i][1]] as Point));
  return memberMesh([...clippedSurfaceMembers(vertices,x1-x0<=z1-z0?[1,0]:[0,1],localFraming().joist,.07),...ceilingPerimeterMembers(ceiling)],0xc99c65,"ceiling-frame");
 }
 const alongX=x1-x0<=z1-z0,span=alongX?z1-z0:x1-x0,rows=Math.ceil(span/.6);
 const members:Member[]=[];
 for(let i=0;i<=rows;i++){
  const offset=Math.min(span-.0225,Math.max(.0225,i*span/rows));
  members.push({a:alongX?[x0,h+.07,z0+offset]:[x0+offset,h+.07,z0],b:alongX?[x1,h+.07,z0+offset]:[x0+offset,h+.07,z1],width:.045,depth:.14});
 }
 return memberMesh([...members,...ceilingPerimeterMembers(ceiling)],0xc99c65,"ceiling-frame");
}
/** Visual-only battens and step-edge rails/studs follow the actual
 * ceiling geometry. No member spans an aperture or unsupported recess. */
export function featureCeilingMembers(ceiling:CeilingDraft,cutVertices?:Point[]){
 const vertices=cutVertices??ceilingFeatureVertices(ceiling);
 const dx=Math.abs(ceiling.end[0]-ceiling.start[0]),dz=Math.abs(ceiling.end[1]-ceiling.start[1]);
 const members=[...clippedSurfaceMembers(vertices,dx<=dz?[1,0]:[0,1],localFraming().joist,.07),...ceilingPerimeterMembers(ceiling)];
 for(const f of ceiling.features??[]){
  const [x0,z0,x1,z1]=featureBounds(ceiling,f),corners:[[number,number],[number,number],[number,number],[number,number]]=[[x0,z0],[x1,z0],[x1,z1],[x0,z1]];
  const edges=[f.v0>1e-7,f.u1<1-1e-7,f.v1<1-1e-7,f.u0>1e-7];
  for(let i=0;i<4;i++){
   if(!ceiling.polygon&&!edges[i])continue;
   const p=corners[i],q=corners[(i+1)%4],len=Math.hypot(q[0]-p[0],q[1]-p[1]),n=Math.ceil(len/.6);
   const axis=ceiling.profile?.axis==="x"?0:1,ridge=(ceiling.start[axis]+ceiling.end[axis])/2;
   const fractions=Array.from({length:n+1},(_,j)=>j/n);
   if(ceiling.profile?.kind==="vaulted"&&(p[axis]-ridge)*(q[axis]-ridge)<0)fractions.push((ridge-p[axis])/(q[axis]-p[axis]));
   const unique=[...new Set(fractions)].sort((a,b)=>a-b);
   const at=(t:number,offset:number):Point=>{const x=p[0]+(q[0]-p[0])*t,z=p[1]+(q[1]-p[1])*t;return [x,ceiling.heightM+ceilingProfileOffset(ceiling,x,z)+offset,z];};
   for(let j=0;j<unique.length;j++){
    const t=unique[j];members.push({a:at(t,0),b:at(t,f.offsetM),width:.045,depth:.07});
    if(j+1<unique.length)for(const offset of [0,f.offsetM])members.push({a:at(t,offset),b:at(unique[j+1],offset),width:.045,depth:.07});
   }
  }
 }
 return members;
}
export function nominalFeatureCeilingFraming(ceiling:CeilingDraft,cutVertices?:Point[]){
 return memberMesh(featureCeilingMembers(ceiling,cutVertices),0xc99c65,"ceiling-frame");
}
/** Nominal parallel members clipped to explicit draft surface triangles.
 * Vertical roof closures are excluded. Never bridge a recess or imply a designed truss. */
export function clippedSurfaceMembers(vertices:readonly Point[],direction:[number,number],spacing=.6,verticalOffset=0):Member[]{
 if(vertices.length<3||vertices.length%3!==0||vertices.length>6000||!Number.isFinite(spacing)||spacing<.2||spacing>1||!Number.isFinite(verticalOffset))return [];
 const d=Math.hypot(...direction);if(!Number.isFinite(d)||d<1e-7)return [];
 const ux=direction[0]/d,uz=direction[1]/d;
 const along=(p:Point)=>p[0]*ux+p[2]*uz,across=(p:Point)=>-p[0]*uz+p[2]*ux;
 const triangles:Point[][]=[];
 for(let i=0;i<vertices.length;i+=3){
  const [a,b,c]=vertices.slice(i,i+3);
  if(![...a,...b,...c].every(Number.isFinite))return [];
  if(Math.abs((b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]))>1e-8)triangles.push([a,b,c]);
 }
 if(!triangles.length)return [];
 const points=triangles.flat(),min=Math.min(...points.map(across)),max=Math.max(...points.map(across));
 if(max-min<.05||max-min>100||Math.max(...points.map(along))-Math.min(...points.map(along))>100)return [];
 const count=Math.ceil((max-min)/spacing),result:Member[]=[];
 for(let i=0;i<=count;i++){
  const cross=min+Math.min(max-min-.015,Math.max(.015,i*(max-min)/count));
  const sections:{lo:number;hi:number;y0:number;y1:number}[]=[];
  for(const tri of triangles){
   const hits:Point[]=[];
   for(let j=0;j<3;j++){
    const a=tri[j],b=tri[(j+1)%3],da=across(a)-cross,db=across(b)-cross;
    if(Math.abs(da)<1e-8)hits.push(a);
    if(da*db< -1e-16){const t=da/(da-db);hits.push([a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t,a[2]+(b[2]-a[2])*t]);}
   }
   hits.sort((a,b)=>along(a)-along(b));
   if(hits.length<2)continue;
   const a=hits[0],b=hits[hits.length-1],lo=along(a),hi=along(b);
   if(hi-lo>1e-6)sections.push({lo,hi,y0:a[1],y1:b[1]});
  }
  sections.sort((a,b)=>a.lo-b.lo);
  const joined:typeof sections=[];
  for(const s of sections){
   const prev=joined[joined.length-1];
   if(prev&&Math.abs(prev.hi-s.lo)<1e-6&&Math.abs(prev.y1-s.y0)<1e-6&&Math.abs((prev.y1-prev.y0)/(prev.hi-prev.lo)-(s.y1-s.y0)/(s.hi-s.lo))<1e-6){prev.hi=s.hi;prev.y1=s.y1;}
   else if(!prev||s.hi>prev.hi+1e-6)joined.push({...s});
  }
  const point=(a:number,y:number):Point=>[a*ux-cross*uz,y+verticalOffset,a*uz+cross*ux];
  for(const s of joined)if(s.hi-s.lo>.025)result.push({a:point(s.lo,s.y0),b:point(s.hi,s.y1),width:.045,depth:.14});
 }
 return result;
}
/** Aperture trimming is nominal visual framing only. Member sizing,
 * load transfer and roof waterproofing require project-specific engineering. */
function skylightTrimMembers(shell:DraftShell,roof:boolean):Member[]{
 const out:Member[]=[];
 for(const f of shell.skylights?.fixtures??[]){
  if(!roof&&f.ceilingId)continue;
  for(let i=0;i<4;i++){
   const q=f.shaft.slice(i*6,i*6+6),a=roof?q[5]:q[0],b=roof?q[2]:q[1];
   if(!a||!b)continue;
   const x=(a[0]+b[0])/2,z=(a[2]+b[2])/2;
   const center=f.shaft.filter((_,j)=>j%6===0).reduce((p,v)=>[p[0]+v[0]/4,p[1]+v[1]/4,p[2]+v[2]/4] as Point,[0,0,0] as Point);
   const dx=x-center[0],dz=z-center[2],length=Math.hypot(dx,dz);
   if(length<.01)continue;
   const shift=(p:Point):Point=>[p[0]+dx/length*.035,p[1]+(roof?-.07:.07),p[2]+dz/length*.035];
   out.push({a:shift(a),b:shift(b),width:.045,depth:.14});
  }
 }
 return out;
}
export function cutCeilingMembers(vertices:Point[],fixtures:NonNullable<DraftShell["skylights"]>["fixtures"],ceiling:CeilingDraft){
 if(!vertices.length)return [];
 const xs=vertices.map(v=>v[0]),zs=vertices.map(v=>v[2]);
 const direction:[number,number]=Math.max(...xs)-Math.min(...xs)<=Math.max(...zs)-Math.min(...zs)?[1,0]:[0,1];
 const trim=fixtures.filter(f=>f.ceilingId===ceiling.proposalId).flatMap(f=>Array.from({length:4},(_,i)=>{
  const q=f.shaft.slice(i*6,i*6+6),a=q[0],b=q[1];
  return {a:[a[0],a[1]+.07,a[2]] as Point,b:[b[0],b[1]+.07,b[2]] as Point,width:.045,depth:.14};
 }));
 return [...(ceiling.profile||ceiling.features?.length?featureCeilingMembers(ceiling,vertices):[...clippedSurfaceMembers(vertices,direction,localFraming().joist,.07),...ceilingPerimeterMembers(ceiling)]),...trim];
}
export function nominalCutCeilingFraming(vertices:Point[],fixtures:NonNullable<DraftShell["skylights"]>["fixtures"],ceiling:CeilingDraft){
 return memberMesh(cutCeilingMembers(vertices,fixtures,ceiling),0xc99c65,"ceiling-frame");
}
export function ceilingFramingMetres(shell:DraftShell){
 const length=(m:Member)=>Math.hypot(m.b[0]-m.a[0],m.b[1]-m.a[1],m.b[2]-m.a[2]);
 if(shell.explicitCeilings?.length)return shell.explicitCeilings.reduce((sum,c)=>{
  const cut=shell.skylights?.cutDrafts[c.proposalId];
  return sum+(cut?cutCeilingMembers(cut,shell.skylights!.fixtures,c):featureCeilingMembers(c)).reduce((n,m)=>n+length(m),0);
 },0);
 const vertices=shell.skylights?.ceilingVertices??shell.surfaces.find(s=>s.kind==="ceiling")?.vertices??[];
 if(!vertices.length)return 0;
 const x=vertices.map(p=>p[0]),z=vertices.map(p=>p[2]),direction:[number,number]=Math.max(...x)-Math.min(...x)<=Math.max(...z)-Math.min(...z)?[1,0]:[0,1];
 return clippedSurfaceMembers(vertices,direction,localFraming().joist,.07).reduce((n,m)=>n+length(m),0)+(shell.bearingWalls??[]).reduce((n,w)=>n+planLength(w.start,w.end),0)+skylightTrimMembers(shell,false).reduce((n,m)=>n+length(m),0);
}
/** Quantities from exactly the conceptual truss and rod preview, not a
 * supplier's engineered schedule. Blocked stations remain unquantified. */
export function structuralPreviewMetrics(shell:DraftShell){
 const t=nominalRoofTrusses(shell),length=(m:Member)=>Math.hypot(m.b[0]-m.a[0],m.b[1]-m.a[1],m.b[2]-m.a[2]);
 const roof=shell.surfaces.find(s=>s.kind==="roof"),ceiling=shell.surfaces.find(s=>s.kind==="ceiling");
 const roofVertices=shell.skylights?.roofVertices??roof?.vertices??[],ceilingVertices=shell.skylights?.ceilingVertices??ceiling?.vertices??[];
 const reference=roofVertices.length?roofVertices:ceilingVertices;
 const x=reference.map(p=>p[0]),z=reference.map(p=>p[2]);
 let direction:[number,number]=Math.max(...x)-Math.min(...x)<=Math.max(...z)-Math.min(...z)?[1,0]:[0,1];
 for(let i=0;i<roofVertices.length;i+=3){
  const [a,b,c]=roofVertices.slice(i,i+3),ux=b[0]-a[0],uy=b[1]-a[1],uz=b[2]-a[2],vx=c[0]-a[0],vy=c[1]-a[1],vz=c[2]-a[2],ny=uz*vx-ux*vz,nx=uy*vz-uz*vy,nz=ux*vy-uy*vx;
  if(Math.abs(ny)>1e-8&&Math.hypot(nx,nz)>1e-8){direction=[nx,nz];break;}
 }
 const roofBattenM=clippedSurfaceMembers(roofVertices,[-direction[1],direction[0]],.6,-.025).reduce((n,m)=>n+length(m),0);
 return {trusses:t.stations,scissorTrusses:t.scissorStations??0,blockedStations:t.blocked,trussTimberM:t.members.reduce((n,m)=>n+length(m),0),rodM:t.rods.reduce((n,m)=>n+length(m),0),rods:t.rods.length,plates:t.plates.length,roofBattenM,roofTrimM:skylightTrimMembers(shell,true).reduce((n,m)=>n+length(m),0),supportedGable:shell.roofKind==="gable"&&!t.reason&&!t.blocked&&t.stations>0};
}
/** The way one roof triangle falls, or null when it is level or upright. */
function faceFall([a,b,c]:Point[]):[number,number]|null{
 const ux=b[0]-a[0],uy=b[1]-a[1],uz=b[2]-a[2],vx=c[0]-a[0],vy=c[1]-a[1],vz=c[2]-a[2],ny=uz*vx-ux*vz,nx=uy*vz-uz*vy,nz=ux*vy-uy*vx,l=Math.hypot(nx,nz);
 return Math.abs(ny)>1e-8&&l>1e-8?[nx/l*Math.sign(ny),nz/l*Math.sign(ny)]:null;
}
/** The roof timbers the 3D view draws, for lists and clash checks. */
export function shellTimbers(shell:DraftShell):Member[]{
 const simple=shell.roofUnion?.meshes.length?null:nominalRoofTrusses(shell);
 if(simple&&simple.stations&&!simple.blocked)return simple.members;
 const cut=cutRoofFraming(shell);return cut.stations?cut.trusses:simple?.members??[];
}
export function nominalShellFraming(shell:DraftShell){
 const group=new THREE.Group(),ceiling=shell.surfaces.find(s=>s.kind==="ceiling"),roof=shell.surfaces.find(s=>s.kind==="roof");
 const simple=shell.roofUnion?.meshes.length?null:nominalRoofTrusses(shell);
 if(!simple||!simple.stations||simple.blocked){                                        // anything but one plain gable is cut from the roof as it stands
  const cut=cutRoofFraming(shell);
  if(cut.stations){
   group.userData.trussPreview={stations:cut.stations,scissorStations:0,blocked:0,blockedClearance:0,blockedAperture:0,certified:false,spacingAuthority:trussSpacingAuthority(),speedBrace:0,nailPlates:cut.plates.length};
   const faces=shell.roofUnion?.meshes.length?shell.roofUnion.meshes.map(m=>m.vertices):[roof?.vertices??[]];
   const battens=faces.flatMap(v=>{const byFall=new Map<string,Point[]>();for(let i=0;i+2<v.length;i+=3){const f=faceFall(v.slice(i,i+3) as Point[]);if(!f)continue;const k=f.map(n=>n.toFixed(2)).join();byFall.set(k,[...(byFall.get(k)??[]),...v.slice(i,i+3) as Point[]]);}
    return [...byFall.entries()].flatMap(([k,t])=>{const [x,z]=k.split(",").map(Number);return clippedSurfaceMembers(t,[-z,x],.9,-.022).map(m=>({...m,width:.04,depth:.035}));});});
   for(const mesh of [memberMesh(cut.trusses,0xc99c65,"roof-frame"),memberMesh(battens,0xc99c65,"roof-frame"),memberMesh(cut.plates,0xa8adb0,"roof-frame",false,"nail-plate")])if(mesh)group.add(mesh);
   return group;
  }
 }
 if(!roof?.vertices.length)return group;
 const ceilingVertices=shell.skylights?.ceilingVertices??ceiling?.vertices??[],roofVertices=shell.skylights?.roofVertices??roof.vertices;
 const reference=ceilingVertices.length?ceilingVertices:roofVertices;
 const xs=reference.map(p=>p[0]),zs=reference.map(p=>p[2]);
 const xSpan=Math.max(...xs)-Math.min(...xs),zSpan=Math.max(...zs)-Math.min(...zs);
 const direction:[number,number]=xSpan<=zSpan?[1,0]:[0,1];
 let roofDirection=direction;
 for(let i=0;i<roofVertices.length;i+=3){
  const [a,b,c]=roofVertices.slice(i,i+3);
  const ux=b[0]-a[0],uy=b[1]-a[1],uz=b[2]-a[2],vx=c[0]-a[0],vy=c[1]-a[1],vz=c[2]-a[2];
  const ny=uz*vx-ux*vz,nx=uy*vz-uz*vy,nz=ux*vy-uy*vx;
  if(Math.abs(ny)>1e-8&&Math.hypot(nx,nz)>1e-8){roofDirection=[nx,nz];break;}
 }
 const truss=nominalRoofTrusses(shell);
 group.userData.trussPreview={stations:truss.stations,scissorStations:truss.scissorStations??0,blocked:truss.blocked,blockedClearance:truss.blockedClearance??0,blockedAperture:truss.blockedAperture??0,reason:truss.reason,certified:false};
 const frame=memberMesh([...clippedSurfaceMembers(ceilingVertices,direction,localFraming().joist,.07),...(ceilingVertices.length?(shell.bearingWalls??[]).map(w=>({a:[w.start[0],shell.heightM+.058,w.start[1]] as Point,b:[w.end[0],shell.heightM+.058,w.end[1]] as Point,width:.045,depth:.09})):[]),...skylightTrimMembers(shell,false)],0xc99c65,"ceiling-frame");
 const rafters=memberMesh([...(truss.stations||truss.blocked?truss.members:clippedSurfaceMembers(roofVertices,roofDirection,localFraming().joist,-.07)),...clippedSurfaceMembers(roofVertices,[-roofDirection[1],roofDirection[0]],.6,-.025).map(m=>({...m,width:.045,depth:.045})),...skylightTrimMembers(shell,true)],0xc99c65,"roof-frame");
 if(frame)group.add(frame);if(rafters)group.add(rafters);
 const rods=memberMesh(truss.rods,0x8a9094,"tie-down",true,"rod"),plates=memberMesh(truss.plates,0x9aa0a4,"tie-down",false,"washer");
 const speed=memberMesh(truss.speedBrace??[],0x6e7a84,"bracing",false,"strap");
 const nails=memberMesh(truss.nailPlates??[],0xa8adb0,"roof-frame",false,"nail-plate");
 if(rods)group.add(rods);if(plates)group.add(plates);if(speed)group.add(speed);if(nails)group.add(nails);
 group.userData.trussPreview.spacingAuthority=truss.spacingAuthority??"illustrative";
 group.userData.trussPreview.speedBrace=truss.speedBrace?.length??0;
 group.userData.trussPreview.nailPlates=truss.nailPlates?.length??0;
 return group;
}
