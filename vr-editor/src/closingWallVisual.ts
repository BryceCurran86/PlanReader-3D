/** The walls between the built walls and the roof, finished like the wall below them and as thick as it. Presentation only. */
import * as THREE from "three";
import type {GableDraft} from "./roofPresentation.ts";
import type {PlacedWall} from "./buildPlacement.ts";
import {isExteriorBoundaryWall,profileDetails,wallAssembly} from "./wallProfiles.ts";

import type {WallTextureLibrary} from "./wallTextures.ts";
type V=[number,number,number];
export function closingWallGeometry(vertices:readonly V[],walls:readonly PlacedWall[],repeat:readonly number[]=[1,1]){
 const [a,b]=vertices.reduce((best,p)=>{for(const q of vertices){const d=Math.hypot(q[0]-p[0],q[2]-p[2]);if(d>best[2])return [p,q,d] as [V,V,number];}return best;},[vertices[0],vertices[0],0] as [V,V,number]);
 const length=Math.hypot(b[0]-a[0],b[2]-a[2])||1,dx=(b[0]-a[0])/length,dz=(b[2]-a[2])/length,mx=(a[0]+b[0])/2,mz=(a[2]+b[2])/2;
 let host:PlacedWall|null=null,nearest=.4;
 for(const w of walls){
  const l=Math.hypot(w.end[0]-w.start[0],w.end[1]-w.start[1]);if(l<.05)continue;
  const ux=(w.end[0]-w.start[0])/l,uz=(w.end[1]-w.start[1])/l,t=(mx-w.start[0])*ux+(mz-w.start[1])*uz;
  if(Math.abs(ux*dz-uz*dx)>.06||t<-.1||t>l+.1)continue;
  const d=Math.abs(-(mx-w.start[0])*uz+(mz-w.start[1])*ux);if(d<nearest){nearest=d;host=w;}
 }
 const half=(host?wallAssembly(host.assembly).thicknessMm:140)/2000-.001,ox=host?host.start[0]:a[0],oz=host?host.start[1]:a[2];
 const ux=host?(host.end[0]-host.start[0])/Math.hypot(host.end[0]-host.start[0],host.end[1]-host.start[1]):dx,uz=host?(host.end[1]-host.start[1])/Math.hypot(host.end[0]-host.start[0],host.end[1]-host.start[1]):dz;
 const position:number[]=[],uv:number[]=[];
 for(const side of [1,-1])for(let i=0;i+2<vertices.length;i+=3){
  const t=side===1?[0,1,2]:[0,2,1];
  for(const j of t){const p=vertices[i+j];position.push(p[0]-dz*half*side,p[1],p[2]+dx*half*side);uv.push(((p[0]-ox)*ux+(p[2]-oz)*uz)/repeat[0],p[1]/repeat[1]);}
 }
 const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(position,3)).setAttribute("uv",new THREE.Float32BufferAttribute(uv,2));
 g.computeVertexNormals();return g;
}
export function closingWallMesh(component:GableDraft,walls:readonly PlacedWall[],textures:WallTextureLibrary|undefined,color?:number){
 const outside=walls.find(w=>isExteriorBoundaryWall(w))??walls[0],assembly=wallAssembly(outside?.assembly),texture=color===undefined?textures?.get(assembly.profile):undefined;
 const m=new THREE.Mesh(closingWallGeometry(component.vertices as V[],walls,texture?.repeat??[1,1]),new THREE.MeshStandardMaterial({color:color??profileDetails(assembly).outerColor,roughness:texture?1:.85,side:THREE.DoubleSide,
  map:texture?.texture??null,normalMap:texture?.normalMap??null,roughnessMap:texture?.roughnessMap??null,normalScale:new THREE.Vector2(1.05,1.05),envMapIntensity:1.15}));
 m.userData.surfaceKind="roof";m.castShadow=true;m.receiveShadow=true;return m;
}
