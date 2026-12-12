import * as THREE from "three";
import type {WallVisual} from "./buildPlacement.ts";
import {contactLightDimensions} from "./architecturalRenderDetail.ts";
import {wallAssembly} from "./wallProfiles.ts";
export type FloorLightBounds={minX:number;minZ:number;maxX:number;maxZ:number};
export type FloorLightmap={texture:THREE.DataTexture;bounds:FloorLightBounds};
const RES=512;
/** Bake soft wall-contact occlusion once per structural edit. Only real
 * solid wall intervals cast contact shading: floor-height openings stay clear.
 * One 512? grayscale RGBA texture shared across all floor material batches.
 * This is a cheap diffuse-light approximation, not ray-traced GI. */
export function bakeFloorContactLight(walls:readonly WallVisual[],scope:string,level:string,bounds:FloorLightBounds,size?:number):FloorLightmap|null{
 const {minX,minZ,maxX,maxZ}=bounds,w=maxX-minX,h=maxZ-minZ;
 if(![minX,minZ,maxX,maxZ].every(Number.isFinite)||w<=0||h<=0||w>200||h>200||size!==undefined&&(!Number.isInteger(size)||size<32||size>RES))return null;
 const [nx,nz]=size===undefined?contactLightDimensions(w,h):[size,size];
 const data=new Uint8Array(nx*nz*4);data.fill(255);
 const sx=w/nx,sz=h/nz;
 for(const wall of walls){
  if(wall.scopeKey!==scope||wall.levelId!==level)continue;
  const [x,z]=wall.start,dx=wall.end[0]-x,dz=wall.end[1]-z,len=Math.hypot(dx,dz);
  if(!Number.isFinite(len)||len<.05)continue;
  const ux=dx/len,uz=dz/len,half=wallAssembly(wall.assembly).thicknessMm/2000,spread=.32;
  const gaps=(wall.openings??[]).filter(o=>o.sillHeightM<.05&&o.offsetM>=0&&o.widthM>0&&o.offsetM+o.widthM<=len+.001).map(o=>[o.offsetM,o.offsetM+o.widthM]).sort((a,b)=>a[0]-b[0]);
  const solids:number[][]=[];let cursor=0;for(const [a,b] of gaps){if(a>cursor)solids.push([cursor,a]);cursor=Math.max(cursor,b);}if(cursor<len)solids.push([cursor,len]);
  for(const [a,b] of solids){
   const x0=x+ux*a,z0=z+uz*a,x1=x+ux*b,z1=z+uz*b,margin=half+spread;
   const loX=Math.max(0,Math.floor((Math.min(x0,x1)-margin-minX)/sx)),hiX=Math.min(nx-1,Math.ceil((Math.max(x0,x1)+margin-minX)/sx));
   const loZ=Math.max(0,Math.floor((Math.min(z0,z1)-margin-minZ)/sz)),hiZ=Math.min(nz-1,Math.ceil((Math.max(z0,z1)+margin-minZ)/sz));
   for(let j=loZ;j<=hiZ;j++)for(let i=loX;i<=hiX;i++){
    const qx=minX+(i+.5)*sx-x,qz=minZ+(j+.5)*sz-z,t=Math.max(a,Math.min(b,qx*ux+qz*uz));
    const dist=Math.max(0,Math.hypot(qx-ux*t,qz-uz*t)-half);
    if(dist>=spread)continue;
    const f=1-dist/spread,shade=Math.round(255*(1-.48*f*f*(3-2*f))),k=(j*nx+i)*4;
    if(shade<data[k])data[k]=data[k+1]=data[k+2]=shade;
   }
  }
 }
 const texture=new THREE.DataTexture(data,nx,nz,THREE.RGBAFormat);texture.name="Baked architectural floor contact light";texture.channel=1;texture.magFilter=THREE.LinearFilter;texture.minFilter=THREE.LinearFilter;texture.needsUpdate=true;
 return {texture,bounds};
}
export function attachFloorContactLight(g:THREE.BufferGeometry,m:THREE.MeshStandardMaterial,light:FloorLightmap){
 const p=g.getAttribute("position"),uv=new Float32Array(p.count*2),b=light.bounds;
 for(let i=0;i<p.count;i++){uv[2*i]=(p.getX(i)-b.minX)/(b.maxX-b.minX);uv[2*i+1]=(p.getZ(i)-b.minZ)/(b.maxZ-b.minZ);}
 g.setAttribute("uv1",new THREE.BufferAttribute(uv,2));m.aoMap=light.texture;m.aoMapIntensity=.92;
}
