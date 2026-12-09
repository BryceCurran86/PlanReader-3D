import * as THREE from "three";
import type {CeilingDraft,WallVisual} from "./buildPlacement.ts";
import {roomFloorCentre,roomFloorContains} from "./roomFloorRegions.ts";
import {openingFits,planLength} from "./buildPlacement.ts";
import {isExteriorBoundaryWall} from "./wallProfiles.ts";
import {isGlazedSlider} from "./openingFinishVisual.ts";
/** AG57 placement adapted to actual browser x/y/z coordinates and concave
 * room interiors. This is a compact analytic reflection environment, NOT
 * a rendered cubemap, parallax correction or full global illumination. */
export function roomReflectionCentre(room:CeilingDraft):THREE.Vector3|null{
 if(!Number.isFinite(room.heightM)||room.heightM<1||room.heightM>8)return null;
 const [x,z]=roomFloorCentre(room);if(![x,z].every(Number.isFinite)||!roomFloorContains(room,x,z))return null;
 return new THREE.Vector3(x,room.heightM*.55,z);
}
const cross=(a:number,b:number,c:number,d:number)=>a*d-b*c;
export function bakeRoomReflection(room:CeilingDraft,walls:readonly WallVisual[],width=128,height=64){
 const p=roomReflectionCentre(room);
 if(!p||!Number.isInteger(width)||width<32||width>128||!Number.isInteger(height)||height<16||height>64)return null;
 const segments=walls.filter(w=>w.scopeKey===room.scopeKey&&w.levelId===room.levelId).map(w=>({w,dx:w.end[0]-w.start[0],dz:w.end[1]-w.start[1],len:planLength(w.start,w.end),gaps:(w.openings??[]).filter(o=>openingFits(w,o))})).filter(s=>s.len>.05);
 if(!segments.length||segments.length>256)return null;
 const data=new Float32Array(width*height*4);
 for(let y=0;y<height;y++){
  const e=Math.PI*((y+.5)/height-.5),dy=Math.sin(e),h=Math.cos(e);
  for(let x=0;x<width;x++){
   // Three equirectangular UV: atan(z,x) / 2pi + 0.5.
   const a=((x+.5)/width-.5)*2*Math.PI,dx=Math.cos(a)*h,dz=Math.sin(a)*h;
   let limit=dy>.0001?(room.heightM-p.y)/dy:dy<-.0001?-p.y/dy:Infinity;
   let rgb=dy>=0?[.32,.33,.34]:[.16,.15,.14];
   // Actual first wall/ceiling/floor intersection. No invented window
   // reflections through opaque internal partitions or foreign view scopes.
   for(const s of segments){
    const den=cross(dx,dz,s.dx,s.dz);if(Math.abs(den)<1e-8)continue;
    const qx=s.w.start[0]-p.x,qz=s.w.start[1]-p.z,t=cross(qx,qz,s.dx,s.dz)/den,u=cross(qx,qz,dx,dz)/den;
    if(t<=.01||t>=limit||u<0||u>1)continue;
    const yy=p.y+dy*t;if(yy<0||yy>s.w.heightM)continue;
    limit=t;
    const o=s.gaps.find(o=>u*s.len>=o.offsetM&&u*s.len<=o.offsetM+o.widthM&&yy>=o.sillHeightM&&yy<=o.sillHeightM+o.heightM);
    const glazing=o&&isExteriorBoundaryWall(s.w)&&(o.openingKind==="window"||isGlazedSlider(s.w,o));
    if(glazing){const v=o.glassFinish==="tinted"?1.7:o.glassFinish==="frosted"?2.4:4.2;rgb=[v*.86,v*.94,v];}
    else rgb=o?[.17,.18,.19]:[.30,.30,.29];
   }
   const i=(y*width+x)*4;data[i]=rgb[0];data[i+1]=rgb[1];data[i+2]=rgb[2];data[i+3]=1;
  }
 }
 const tex=new THREE.DataTexture(data,width,height,THREE.RGBAFormat,THREE.FloatType);
 tex.name="Room-specific analytic reflection";tex.mapping=THREE.EquirectangularReflectionMapping;tex.colorSpace=THREE.LinearSRGBColorSpace;tex.minFilter=THREE.LinearFilter;tex.magFilter=THREE.LinearFilter;tex.needsUpdate=true;return tex;
}
export function createRoomReflectionLighting(){
 const textures=new Map<string,THREE.DataTexture>();
 const applied=new Map<THREE.MeshStandardMaterial,{map:THREE.Texture|null;intensity:number}>();
 let previous:readonly unknown[]=[];
 function reset(){
  for(const [m,v] of applied){m.envMap=v.map;m.envMapIntensity=v.intensity;m.needsUpdate=true;}
  applied.clear();for(const t of textures.values())t.dispose();textures.clear();previous=[];
 }
 function update(rooms:readonly CeilingDraft[],walls:readonly WallVisual[],roots:readonly THREE.Object3D[],scope:string,level:string|null,enabled:boolean,revision:number){
  const key=[rooms,walls,scope,level,enabled,revision];if(key.every((x,i)=>x===previous[i]))return;
  reset();previous=key;if(!enabled||!level)return;
  const local=rooms.filter(r=>r.scopeKey===scope&&r.levelId===level),point=new THREE.Vector3();
  for(const root of roots){
   if(root.userData.photographicFurniture)continue;
   // The root of a wall-mounted fitting lies at its finished wall face.
   root.getWorldPosition(point);
   const matches=local.filter(r=>roomFloorContains(r,point.x,point.z));if(matches.length!==1)continue;
   const r=matches[0],mats=new Set<THREE.MeshStandardMaterial>();
   root.traverse(o=>{if(o instanceof THREE.Mesh&&!o.userData.sharedFurnitureAsset)for(const m of Array.isArray(o.material)?o.material:[o.material])if(m instanceof THREE.MeshStandardMaterial&&!m.transparent&&!m.envMap&&(m.metalness>=.25||m.roughness<=.30))mats.add(m);});
   if(!mats.size)continue;
   let map=textures.get(r.proposalId);
   if(!map){if(textures.size>=8)continue;map=bakeRoomReflection(r,walls)??undefined;if(!map)continue;textures.set(r.proposalId,map);}
   for(const m of mats){if(applied.has(m))continue;applied.set(m,{map:m.envMap,intensity:m.envMapIntensity});m.envMap=map;m.envMapIntensity=.8;m.needsUpdate=true;}
  }
 }
 return {update,reset,counts:()=>({rooms:textures.size,materials:applied.size})};
}
