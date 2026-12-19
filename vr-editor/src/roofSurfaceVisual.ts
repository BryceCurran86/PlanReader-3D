import * as THREE from "three";
import {corrugatedRoofGeometry,roofProfileUV} from "./corrugatedRoofGeometry.ts";
import type {MaterialDetailLibrary} from "./materialDetail.ts";
import type {RoofMaterial} from "./roofPresentation.ts";
/** Shared rendering-only roof treatment: bounded relief or full-coverage
 * physical normal shading. Both use the same world-registered pitch. */
export function roofSurfaceVisual(vertices:readonly (readonly number[])[],details:MaterialDetailLibrary,finish?:{material:RoofMaterial;color:number},allowRelief=true,connectedRelief?:THREE.BufferGeometry){
 const tiled=finish?.material==="tile",metal=!finish||finish.material==="steel"||finish.material==="aluminium";
 const profiled=metal?(connectedRelief??(allowRelief?corrugatedRoofGeometry(vertices):null)):null;
 const geometry=profiled??new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(vertices.flat(),3));
 if(!profiled){geometry.computeVertexNormals();roofProfileUV(geometry,tiled?.30:.076,tiled?.33:1.4);}
 const maps=details.get(tiled?"roof-tile":"roof");
 const material=metal
  ? new THREE.MeshPhysicalMaterial({color:finish?.color??0x474f56,side:THREE.DoubleSide,roughness:.36,metalness:.36,clearcoat:.34,clearcoatRoughness:.32,envMapIntensity:1.4})
  : new THREE.MeshStandardMaterial({color:finish?.color??0x687783,side:THREE.DoubleSide,roughness:tiled?.88:.82,metalness:0,envMapIntensity:1.05});
 if(tiled||metal){
  material.map=maps.map;material.normalMap=maps.normalMap;material.roughnessMap=maps.roughnessMap;
  material.normalScale.setScalar(profiled?.16:1);
  material.userData.essentialRoofProfile=true;
 }
 return {geometry,material,relief:!!profiled};
}
