import * as THREE from "three";
import {openingAccessories} from "./openingAccessoryGeometry.ts";
import type {WallVisual} from "./buildPlacement.ts";
import type {WallAdditionOpening} from "./wallAdditionProtocol.ts";
import {planLength} from "./buildPlacement.ts";
import {hardwareMaterial} from "./hardwareMaterial.ts";
import {wallAssembly,isExteriorBoundaryWall} from "./wallProfiles.ts";
import {freezeStaticMesh,getPooledMaterial,sharedStrikePlateGeometry,sharedUnitBox,sharedUnitCylinder16} from "./renderPerformancePool.ts";

export function openingAccessoryVisual(wall:WallVisual,o:WallAdditionOpening):THREE.Mesh[]{
 const l=planLength(wall.start,wall.end),dx=(wall.end[0]-wall.start[0])/l,dz=(wall.end[1]-wall.start[1])/l;
 const rows=openingAccessories(wall,o),out:THREE.Mesh[]=[];
 const hardwareKey=o.doorHardware??"chrome";
 const frameHex=o.frameColor??0xe8e6df;
 for(const kind of new Set(rows.map(a=>a.kind))){for(const cylinder of [false,true]){const parts=rows.filter(a=>a.kind===kind&&!!a.cylinder===cylinder);if(!parts.length)continue;
 const mat=kind==="seal"||kind==="weather-sweep"
  ? getPooledMaterial("opening-seal",()=>new THREE.MeshStandardMaterial({color:0x25292b,roughness:.96}))
  : kind==="stop"
   ? getPooledMaterial(`opening-stop:${frameHex}`,()=>new THREE.MeshStandardMaterial({color:frameHex,roughness:.6}))
   : getPooledMaterial(`opening-hw:${hardwareKey}`,()=>hardwareMaterial(o.doorHardware));
 const geo=cylinder?sharedUnitCylinder16():kind==="strike"?sharedStrikePlateGeometry():sharedUnitBox();
 const mesh=new THREE.InstancedMesh(geo,mat,parts.length),obj=new THREE.Object3D();obj.rotation.y=-Math.atan2(dz,dx);
 parts.forEach((a,i)=>{obj.position.set(wall.start[0]+dx*(o.offsetM+a.x)-dz*a.z,o.sillHeightM+a.y,wall.start[1]+dz*(o.offsetM+a.x)+dx*a.z);obj.scale.set(a.sx,a.sy,a.sz);obj.updateMatrix();mesh.setMatrixAt(i,obj.matrix);});mesh.instanceMatrix.needsUpdate=true;mesh.computeBoundingBox();mesh.computeBoundingSphere();
 mesh.name=kind==="stop"?"Door jamb stops":kind==="floor-stop"?"Floor door stop":kind==="weather-sweep"?"Exterior door weather sweep":kind;
 mesh.userData.accessoryKind=kind;
 if(kind==="floor-stop")mesh.userData.microDetailWidthM=.024;
 mesh.userData.openingComponent={openingId:o.openingId,part:kind==="stop"||kind==="seal"||kind==="weather-sweep"?"frame":"hardware"};
 mesh.userData.nominalOpeningFrame=true;mesh.receiveShadow=true;mesh.castShadow=kind!=="seal"&&kind!=="weather-sweep"&&kind!=="floor-stop";freezeStaticMesh(mesh);out.push(mesh);}}
 // Nominal external sill drainage slots: visual only, not quantity authority.
 if(o.openingKind==="window"&&o.widthM>=.45&&o.heightM>=.3&&isExteriorBoundaryWall(wall)){
  const depth=wallAssembly(wall.assembly).thicknessMm/1000;
  const side=wallAssembly(wall.assembly).exteriorSide==="left"?1:-1;
  const slots=new THREE.InstancedMesh(sharedUnitBox(),getPooledMaterial("sill-slot",()=>new THREE.MeshStandardMaterial({color:0x24292b,roughness:.85})),2);
  const obj=new THREE.Object3D();obj.rotation.y=-Math.atan2(dz,dx);
  for(const [i,f] of [.25,.75].entries()){
   const x=o.offsetM+o.widthM*f,z=side*(depth/2+.041);
   obj.position.set(wall.start[0]+dx*x-dz*z,o.sillHeightM+.012,wall.start[1]+dz*x+dx*z);
   obj.scale.set(.025,.004,.003);
   obj.updateMatrix();slots.setMatrixAt(i,obj.matrix);
  }
  slots.instanceMatrix.needsUpdate=true;slots.computeBoundingBox();slots.computeBoundingSphere();
  slots.name="Nominal sill drainage slots";slots.userData.nominalOpeningFrame=true;slots.userData.microDetailWidthM=.004;slots.castShadow=false;
  slots.userData.openingComponent={openingId:o.openingId,part:"frame"};freezeStaticMesh(slots);out.push(slots);
 }
 // Add the external sill drip lip only to a known external wall.
 if(o.openingKind==="window"&&o.widthM>=.45&&o.heightM>=.3&&isExteriorBoundaryWall(wall)){
  const a=wallAssembly(wall.assembly),side=a.exteriorSide==="left"?1:-1;
  const x=o.offsetM+o.widthM/2,z=side*(a.thicknessMm/2000+.035);
  const lipColor=o.frameColor??0x4a5357;
  const lip=new THREE.InstancedMesh(sharedUnitBox(),getPooledMaterial(`sill-lip:${lipColor}`,()=>new THREE.MeshStandardMaterial({color:lipColor,metalness:.52,roughness:.42})),1);
  const obj=new THREE.Object3D();obj.rotation.y=-Math.atan2(dz,dx);
  obj.position.set(wall.start[0]+dx*x-dz*z,o.sillHeightM+.002,wall.start[1]+dz*x+dx*z);
  obj.scale.set(o.widthM-.012,.006,.009);obj.updateMatrix();lip.setMatrixAt(0,obj.matrix);
  lip.instanceMatrix.needsUpdate=true;lip.name="External sill drip lip";
  lip.userData.nominalOpeningFrame=true;lip.userData.openingComponent={openingId:o.openingId,part:"frame"};
  lip.castShadow=false;lip.receiveShadow=true;freezeStaticMesh(lip);out.push(lip);
 }
 return out;
}
