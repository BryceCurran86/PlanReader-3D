import * as THREE from "three";
import type {WallVisual} from "./buildPlacement.ts";
import {openingFits,planLength} from "./buildPlacement.ts";
import {isExteriorBoundaryWall,wallAssembly} from "./wallProfiles.ts";
import {isGlazedSlider} from "./openingFinishVisual.ts";
import type {FloorLightBounds} from "./floorContactLightmap.ts";
type Segment={x:number;z:number;dx:number;dz:number;length:number;wall:WallVisual;gaps:NonNullable<WallVisual["openings"]>;minX:number;maxX:number;minZ:number;maxZ:number};
const cross=(ax:number,az:number,bx:number,bz:number)=>ax*bz-az*bx;
/** Static, low-resolution window irradiance approximation. Geometry visibility
 * is baked into a single linear data map; no extra per-eye light or shadow pass.
 * This is not a path-traced or full global illumination bake. */
export function bakeFloorDaylight(walls:readonly WallVisual[],scope:string,level:string,bounds:FloorLightBounds,size=96,receiverY=0,vertical=false){
 const {minX,minZ,maxX,maxZ}=bounds,w=maxX-minX,d=maxZ-minZ;
 if(!Number.isFinite(receiverY)||receiverY<0||receiverY>8||![minX,minZ,maxX,maxZ].every(Number.isFinite)||w<=0||d<=0||w>200||d>200||!Number.isInteger(size)||size<16||size>128)return null;
 const segments:Segment[]=walls.filter(a=>a.scopeKey===scope&&a.levelId===level).map(wall=>({wall,x:wall.start[0],z:wall.start[1],dx:wall.end[0]-wall.start[0],dz:wall.end[1]-wall.start[1],length:planLength(wall.start,wall.end),gaps:(wall.openings??[]).filter(o=>openingFits(wall,o)),minX:Math.min(wall.start[0],wall.end[0]),maxX:Math.max(wall.start[0],wall.end[0]),minZ:Math.min(wall.start[1],wall.end[1]),maxZ:Math.max(wall.start[1],wall.end[1])})).filter(s=>Number.isFinite(s.length)&&s.length>.05);
 if(segments.length>256)return null;
 const apertures=segments.flatMap(s=>{
  if(!isExteriorBoundaryWall(s.wall))return [];
  const a=wallAssembly(s.wall.assembly),side=a.exteriorSide==="left"?1:-1,nx=s.dz/s.length*side,nz=-s.dx/s.length*side;
  return (s.wall.openings??[]).filter(o=>(o.openingKind==="window"||isGlazedSlider(s.wall,o))&&openingFits(s.wall,o)).map(o=>{
   const offset=o.offsetM+o.widthM/2;
   return {owner:s, x:s.x+s.dx*offset/s.length+nx*(a.thicknessMm/2000+.03),z:s.z+s.dz*offset/s.length+nz*(a.thicknessMm/2000+.03),y:o.sillHeightM+o.heightM*.5,nx,nz,area:o.widthM*o.heightM*(o.glassFinish==="tinted"?.45:o.glassFinish==="frosted"?.65:.85)};
  });
 }).sort((a,b)=>b.area-a.area).slice(0,32);
 const data=new Uint8Array(size*size*4);
 for(let j=0;j<size;j++)for(let i=0;i<size;i++){
  const x=minX+(i+.5)*w/size,z=minZ+(j+.5)*d/size;let irradiance=0;
  for(const a of apertures){
   const dx=x-a.x,dz=z-a.z,dy=receiverY-a.y,dist2=dx*dx+dz*dz+dy*dy+.04;
   if(dist2>64||dx*a.nx+dz*a.nz<=.015)continue;
   let blocked=false;
   for(const s of segments){
    if(s===a.owner||s.maxX<Math.min(x,a.x)||s.minX>Math.max(x,a.x)||s.maxZ<Math.min(z,a.z)||s.minZ>Math.max(z,a.z))continue;
    const den=cross(dx,dz,s.dx,s.dz);if(Math.abs(den)<1e-8)continue;
    const px=s.x-a.x,pz=s.z-a.z,t=cross(px,pz,s.dx,s.dz)/den,u=cross(px,pz,dx,dz)/den;
    if(t<=.001||t>=.999||u<0||u>1)continue;
    const h=a.y+dy*t,along=u*s.length;
    if(h>s.wall.heightM)continue;
    if(s.gaps.some(o=>along>=o.offsetM&&along<=o.offsetM+o.widthM&&h>=o.sillHeightM&&h<=o.sillHeightM+o.heightM))continue;
    blocked=true;break;
   }
   if(!blocked)irradiance+=Math.min(.45,a.area*(dx*a.nx+dz*a.nz)*(vertical?Math.max(.55,Math.abs(dy)):Math.abs(dy))/(dist2*dist2)*1.3);
  }
  const k=(j*size+i)*4,v=Math.round(255*Math.min(.65,irradiance));
  data[k]=v;data[k+1]=v;data[k+2]=v;data[k+3]=255;
 }
 const tex=new THREE.DataTexture(data,size,size,THREE.RGBAFormat);tex.name="Baked aperture daylight at "+receiverY+"m";tex.channel=1;tex.magFilter=THREE.LinearFilter;tex.minFilter=THREE.LinearFilter;tex.needsUpdate=true;return tex;
}
