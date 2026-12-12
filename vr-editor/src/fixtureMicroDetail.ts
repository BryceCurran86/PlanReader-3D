import * as THREE from "three";
import type {RenderQuality} from "./visualRealism.ts";
/** Only opt-in microdetail is eligible. Whole meshes such as door pulls,
 * furniture bodies, tiles and glass are never removed. At high quality no
 * LOD is applied. Hysteresis avoids flicker as the user walks. */
export function microDetailVisible(width:number,distance:number,quality:RenderQuality,wasVisible:boolean){
 if(!Number.isFinite(width)||width<=0||!Number.isFinite(distance)||distance<0||quality==="high")return true;
 const threshold=quality==="balanced"?.00045:.0008;
 return distance===0||width/distance>=threshold*(wasVisible?.85:1.15);
}
export function updateFixtureMicroDetail(roots:readonly THREE.Object3D[],eye:THREE.Vector3,quality:RenderQuality){
 const p=new THREE.Vector3();
 for(const root of roots){
  if(root.userData.photographicFurniture)continue;
  for(const child of root.children){
   const width=child.userData.microDetailWidthM;
   if(typeof width!=="number")continue;
   root.getWorldPosition(p);
   child.visible=microDetailVisible(width,p.distanceTo(eye),quality,child.visible);
  }
 }
}
