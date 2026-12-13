import * as THREE from "three";
import {openingAccessories} from "./openingAccessoryGeometry.ts";
import type {WallVisual} from "./buildPlacement.ts";
import type {WallAdditionOpening} from "./wallAdditionProtocol.ts";
import {planLength} from "./buildPlacement.ts";
import {hardwareMaterial} from "./hardwareMaterial.ts";
import {wallAssembly,isExteriorBoundaryWall} from "./wallProfiles.ts";
/** Unit strike plate with a genuine open latch aperture, not a dark decal.
 * Local X is thickness; Y is height; Z is width. Instance dimensions unchanged. */
function strikePlateGeometry():THREE.BufferGeometry{
 const s=new THREE.Shape();
 s.moveTo(-.5,-.5);s.lineTo(.5,-.5);s.lineTo(.5,.5);s.lineTo(-.5,.5);s.closePath();
 const hole=new THREE.Path();hole.moveTo(-.29,-.22);hole.lineTo(-.29,.22);hole.lineTo(.29,.22);hole.lineTo(.29,-.22);hole.closePath();s.holes.push(hole);
 return new THREE.ExtrudeGeometry(s,{depth:1,bevelEnabled:false,steps:1,curveSegments:1}).translate(0,0,-.5).rotateY(Math.PI/2);
}
export function openingAccessoryVisual(wall:WallVisual,o:WallAdditionOpening):THREE.Mesh[]{
 const l=planLength(wall.start,wall.end),dx=(wall.end[0]-wall.start[0])/l,dz=(wall.end[1]-wall.start[1])/l;
 const rows=openingAccessories(wall,o),out:THREE.Mesh[]=[];
 for(const kind of new Set(rows.map(a=>a.kind))){for(const cylinder of [false,true]){const parts=rows.filter(a=>a.kind===kind&&!!a.cylinder===cylinder);if(!parts.length)continue;
 const mat=kind==="seal"?new THREE.MeshStandardMaterial({color:0x25292b,roughness:.96}):kind==="stop"?new THREE.MeshStandardMaterial({color:o.frameColor??0xe8e6df,roughness:.6}):hardwareMaterial(o.doorHardware);
 const mesh=new THREE.InstancedMesh(cylinder?new THREE.CylinderGeometry(.5,.5,1,16):kind==="strike"?strikePlateGeometry():new THREE.BoxGeometry(1,1,1),mat,parts.length),obj=new THREE.Object3D();obj.rotation.y=-Math.atan2(dz,dx);
 parts.forEach((a,i)=>{obj.position.set(wall.start[0]+dx*(o.offsetM+a.x)-dz*a.z,o.sillHeightM+a.y,wall.start[1]+dz*(o.offsetM+a.x)+dx*a.z);obj.scale.set(a.sx,a.sy,a.sz);obj.updateMatrix();mesh.setMatrixAt(i,obj.matrix);});mesh.instanceMatrix.needsUpdate=true;mesh.computeBoundingBox();mesh.computeBoundingSphere();mesh.name=kind==="stop"?"Door jamb stops":kind;mesh.userData.accessoryKind=kind;mesh.userData.openingComponent={openingId:o.openingId,part:kind==="stop"?"frame":kind==="seal"?"frame":"hardware"};mesh.userData.nominalOpeningFrame=true;mesh.receiveShadow=true;mesh.castShadow=kind!=="seal";out.push(mesh);}}
 // Nominal external sill drainage slots: visual only, not quantity authority.
 if(o.openingKind==="window"&&o.widthM>=.45&&o.heightM>=.3&&isExteriorBoundaryWall(wall)){
  const depth=wallAssembly(wall.assembly).thicknessMm/1000;
  const side=wallAssembly(wall.assembly).exteriorSide==="left"?1:-1;
  const slots=new THREE.InstancedMesh(new THREE.BoxGeometry(.025,.004,.003),new THREE.MeshStandardMaterial({color:0x24292b,roughness:.85}),2);
  const obj=new THREE.Object3D();obj.rotation.y=-Math.atan2(dz,dx);
  for(const [i,f] of [.25,.75].entries()){
   const x=o.offsetM+o.widthM*f,z=side*(depth/2+.041);
   obj.position.set(wall.start[0]+dx*x-dz*z,o.sillHeightM+.012,wall.start[1]+dz*x+dx*z);
   obj.updateMatrix();slots.setMatrixAt(i,obj.matrix);
  }
  slots.instanceMatrix.needsUpdate=true;slots.computeBoundingBox();slots.computeBoundingSphere();
  slots.name="Nominal sill drainage slots";slots.userData.nominalOpeningFrame=true;
  slots.userData.openingComponent={openingId:o.openingId,part:"frame"};out.push(slots);
 }
 // Add the external sill drip lip only to a known external wall.
 if(o.openingKind==="window"&&o.widthM>=.45&&o.heightM>=.3&&isExteriorBoundaryWall(wall)){
  const a=wallAssembly(wall.assembly),side=a.exteriorSide==="left"?1:-1;
  const x=o.offsetM+o.widthM/2,z=side*(a.thicknessMm/2000+.035);
  const lip=new THREE.Mesh(new THREE.BoxGeometry(o.widthM-.012,.006,.009),new THREE.MeshStandardMaterial({color:o.frameColor??0x4a5357,metalness:.52,roughness:.42}));
  lip.position.set(wall.start[0]+dx*x-dz*z,o.sillHeightM+.002,wall.start[1]+dz*x+dx*z);
  lip.rotation.y=-Math.atan2(dz,dx);lip.name="External sill drip lip";
  lip.userData.nominalOpeningFrame=true;lip.userData.openingComponent={openingId:o.openingId,part:"frame"};out.push(lip);
 }
 return out;
}
