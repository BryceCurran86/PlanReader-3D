import * as THREE from "three";
import {RoundedBoxGeometry} from "three/addons/geometries/RoundedBoxGeometry.js";
import type {WallVisual} from "./buildPlacement.ts";
import {openingFits,planLength} from "./buildPlacement.ts";
import type {WallAdditionOpening} from "./wallAdditionProtocol.ts";
import {wallAssembly,isExteriorBoundaryWall} from "./wallProfiles.ts";
/** Presentation-only frame within the existing aperture. No change to
 * clearances, source geometry, walkability or construction certification. */
export function openingFrameVisual(wall:WallVisual,o:WallAdditionOpening):THREE.InstancedMesh|null{
 if(!openingFits(wall,o)||o.openingKind==="passage")return null;
 const l=planLength(wall.start,wall.end),w=o.widthM,h=o.heightM;
 if(l<.05||w<.25||h<.25)return null;
 const t=Math.min(o.openingKind==="window"?.045:.035,w/8,h/8);
 // Span the nominal assembly, including thick external masonry, rather than leaving a floating jamb.
 const depth=wallAssembly(wall.assembly).thicknessMm/1000;
 const boxes=[[t/2,h/2,t,h],[w-t/2,h/2,t,h],[w/2,h-t/2,w-2*t,t]];
 if(o.openingKind==="window")boxes.push([w/2,t/2,w-2*t,t]);
 const dx=(wall.end[0]-wall.start[0])/l,dz=(wall.end[1]-wall.start[1])/l;
 const frame=new THREE.InstancedMesh(new THREE.BoxGeometry(1,1,1),new THREE.MeshStandardMaterial({color:o.frameColor??(o.openingKind==="window"?0x4b5558:0xe8e6df),roughness:o.openingKind==="window"?.38:.58,metalness:o.openingKind==="window"?.45:0}),boxes.length);
 const obj=new THREE.Object3D();obj.rotation.y=-Math.atan2(dz,dx);
 for(const [i,[x,y,sx,sy]] of boxes.entries()){
  obj.position.set(wall.start[0]+dx*(o.offsetM+x),o.sillHeightM+y,wall.start[1]+dz*(o.offsetM+x));
  obj.scale.set(sx,sy,depth);obj.updateMatrix();frame.setMatrixAt(i,obj.matrix);
 }
 frame.instanceMatrix.needsUpdate=true;frame.computeBoundingBox();frame.computeBoundingSphere();
 frame.userData.openingComponent={openingId:o.openingId,part:"frame"};frame.userData.nominalOpeningFrame=true;frame.castShadow=true;frame.receiveShadow=true;return frame;
}
export function nominalDoorSlab(wall:WallVisual,o:WallAdditionOpening):THREE.Mesh|null{
 if(o.openingKind!=="door"||!openingFits(wall,o)||o.widthM<.25||o.heightM<.25)return null;
 const l=planLength(wall.start,wall.end),dx=(wall.end[0]-wall.start[0])/l,dz=(wall.end[1]-wall.start[1])/l;
 const mesh=new THREE.Mesh(new RoundedBoxGeometry(o.widthM-.014,o.heightM-.014,.038,2,.0025),new THREE.MeshStandardMaterial({color:0xb68b60,roughness:.72}));
 mesh.position.set(wall.start[0]+dx*(o.offsetM+o.widthM/2),o.sillHeightM+o.heightM/2,wall.start[1]+dz*(o.offsetM+o.widthM/2));
 mesh.rotation.y=-Math.atan2(dz,dx);mesh.userData.nominalDoorSlab=true;return mesh;
}

/** Recessed glazing perimeter, sash rails and sill, using just two instanced
 * draws per window. No extra clear opening or source dimensions are asserted. */
export function windowDetailVisual(wall:WallVisual,o:WallAdditionOpening):THREE.InstancedMesh[]{
 if(o.openingKind!=="window"||!openingFits(wall,o)||o.widthM<.3||o.heightM<.3)return [];
 const l=planLength(wall.start,wall.end),dx=(wall.end[0]-wall.start[0])/l,dz=(wall.end[1]-wall.start[1])/l;
 const w=o.widthM,h=o.heightM,depth=wallAssembly(wall.assembly).thicknessMm/1000;
 const t=Math.min(.045,w/8,h/8),g=.008;
 type Strip=[number,number,number,number,number,number];
 const seals:Strip[]=[[t+g/2,h/2,g,h-2*t,.014,0],[w-t-g/2,h/2,g,h-2*t,.014,0],[w/2,t+g/2,w-2*t-2*g,g,.014,0],[w/2,h-t-g/2,w-2*t-2*g,g,.014,0]];
 const aluminium:Strip[]=[[w/2,t*.45,w-2*t,t*.35,depth+.018,0],[w/2,h-t*.45,w-2*t,t*.25,depth*.66,0]];
 // Wide openings get a slim centre sash mullion. This is illustrative
 // joinery, not a verified window type or a change to the host aperture.
 if(w>=1.25){aluminium.push([w/2,h/2,.032,h-2*t,.045,0]);}
 // Recessed inner sash beads and twin bottom tracks within the frame.
 for(const z of [-.016,.016]){aluminium.push([w/2,t+.007,w-2*t,.009,.008,z]);}
 const a=wallAssembly(wall.assembly),external=isExteriorBoundaryWall(wall),outside=a.exteriorSide==="left"?1:-1;
 if(external){
  const outer=outside*(depth/2+.018);
  aluminium.push([w/2,.012,w,.018,.045,outer]); // projecting drip sill
  aluminium.push([w/2,h-.008,w,.016,.042,outer]); // head flashing
  aluminium.push([w/2,.005,w-.012,.006,.012,outer+outside*.018]); // drip lip
 }
 const obj=new THREE.Object3D();obj.rotation.y=-Math.atan2(dz,dx);
 function batch(rows:Strip[],color:number,metalness:number,roughness:number,name:string){
  const mesh=new THREE.InstancedMesh(new THREE.BoxGeometry(1,1,1),new THREE.MeshStandardMaterial({color,metalness,roughness}),rows.length);
  rows.forEach(([x,y,sx,sy,sz,offset],i)=>{obj.position.set(wall.start[0]+dx*(o.offsetM+x)-dz*offset,o.sillHeightM+y,wall.start[1]+dz*(o.offsetM+x)+dx*offset);obj.scale.set(sx,sy,sz);obj.updateMatrix();mesh.setMatrixAt(i,obj.matrix);});
  mesh.instanceMatrix.needsUpdate=true;mesh.computeBoundingBox();mesh.computeBoundingSphere();mesh.name=name;mesh.userData.openingComponent={openingId:o.openingId,part:"frame"};mesh.userData.nominalOpeningFrame=true;mesh.receiveShadow=true;return mesh;
 }
 return [batch(seals,0x252a2b,0,.93,"Window glazing seals"),batch(aluminium,o.frameColor??0x4a5357,.52,.38,"Window sash and sill")];
}

/** Independently selectable face finishes. Dimensions are illustrative only. */
export function openingTrimVisual(wall:WallVisual,o:WallAdditionOpening):THREE.InstancedMesh[]{
 if(!openingFits(wall,o)||o.openingKind==="passage")return [];
 const l=planLength(wall.start,wall.end),w=o.widthM,h=o.heightM;
 if(l<.05||w<.25||h<.25)return [];
 const dx=(wall.end[0]-wall.start[0])/l,dz=(wall.end[1]-wall.start[1])/l;
 const depth=wallAssembly(wall.assembly).thicknessMm/1000,t=Math.min(.035,w/8,h/8),a=.045;
 const result:THREE.InstancedMesh[]=[];
 for(const side of ["left","right"] as const)for(const kind of ["jamb","architrave"] as const){
  const part=`${kind}-${side}` as keyof NonNullable<WallAdditionOpening["trimColors"]>;
  const sign=side==="left"?1:-1,offset=sign*(depth/2+(kind==="jamb"?.002:.009));
  const boxes=kind==="jamb"?[[t/2,h/2,t,h],[w-t/2,h/2,t,h],[w/2,h-t/2,w-2*t,t]]:[[-a/2,h/2,a,h],[w+a/2,h/2,a,h],[w/2,h+a/2,w+2*a,a]];
  if(o.openingKind==="window")boxes.push([w/2,kind==="jamb"?t/2:-a/2,kind==="jamb"?w-2*t:w+2*a,kind==="jamb"?t:a]);
  const mesh=new THREE.InstancedMesh(new THREE.BoxGeometry(1,1,1),new THREE.MeshStandardMaterial({color:o.trimColors?.[part]??o.frameColor??0xe8e6df,roughness:.58}),boxes.length);
  const obj=new THREE.Object3D();obj.rotation.y=-Math.atan2(dz,dx);
  boxes.forEach(([x,y,sx,sy],i)=>{obj.position.set(wall.start[0]+dx*(o.offsetM+x)-dz*offset,o.sillHeightM+y,wall.start[1]+dz*(o.offsetM+x)+dx*offset);obj.scale.set(sx,sy,kind==="jamb"?.004:.016);obj.updateMatrix();mesh.setMatrixAt(i,obj.matrix);});
  mesh.instanceMatrix.needsUpdate=true;mesh.computeBoundingBox();mesh.computeBoundingSphere();mesh.userData.openingComponent={openingId:o.openingId,part};mesh.userData.nominalOpeningFrame=true;mesh.receiveShadow=true;mesh.name=part;result.push(mesh);
 }
 return result;
}
