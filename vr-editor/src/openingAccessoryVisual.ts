import * as THREE from "three";
import {openingAccessories} from "./openingAccessoryGeometry.ts";
import type {WallVisual} from "./buildPlacement.ts";
import type {WallAdditionOpening} from "./wallAdditionProtocol.ts";
import {planLength} from "./buildPlacement.ts";
import {hardwareMaterial} from "./hardwareMaterial.ts";
export function openingAccessoryVisual(wall:WallVisual,o:WallAdditionOpening):THREE.Mesh[]{
 const l=planLength(wall.start,wall.end),dx=(wall.end[0]-wall.start[0])/l,dz=(wall.end[1]-wall.start[1])/l;
 const rows=openingAccessories(wall,o),out:THREE.Mesh[]=[];
 for(const kind of new Set(rows.map(a=>a.kind))){for(const cylinder of [false,true]){const parts=rows.filter(a=>a.kind===kind&&!!a.cylinder===cylinder);if(!parts.length)continue;
 const mat=kind==="seal"?new THREE.MeshStandardMaterial({color:0x25292b,roughness:.96}):kind==="stop"?new THREE.MeshStandardMaterial({color:o.frameColor??0xe8e6df,roughness:.6}):hardwareMaterial(o.doorHardware);
 const mesh=new THREE.InstancedMesh(cylinder?new THREE.CylinderGeometry(.5,.5,1,16):new THREE.BoxGeometry(1,1,1),mat,parts.length),obj=new THREE.Object3D();obj.rotation.y=-Math.atan2(dz,dx);
 parts.forEach((a,i)=>{obj.position.set(wall.start[0]+dx*(o.offsetM+a.x)-dz*a.z,o.sillHeightM+a.y,wall.start[1]+dz*(o.offsetM+a.x)+dx*a.z);obj.scale.set(a.sx,a.sy,a.sz);obj.updateMatrix();mesh.setMatrixAt(i,obj.matrix);});mesh.instanceMatrix.needsUpdate=true;mesh.computeBoundingBox();mesh.computeBoundingSphere();mesh.name=kind==="stop"?"Door jamb stops":kind;mesh.userData.accessoryKind=kind;mesh.userData.openingComponent={openingId:o.openingId,part:kind==="stop"?"frame":kind==="seal"?"frame":"hardware"};mesh.userData.nominalOpeningFrame=true;mesh.receiveShadow=true;mesh.castShadow=kind!=="seal";out.push(mesh);}}
 return out;
}
