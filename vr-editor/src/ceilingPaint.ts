import * as THREE from "three";
import type {LightingMood} from "./visualRealism.ts";
/** Flat white ceiling paint with a small neutral diffuse-bounce approximation.
 * The fill is a presentation-only substitute for indirect room illumination,
 * not a self-luminous finish or a new physical light source. */
export function whiteCeilingPaint(){
 const material=new THREE.MeshStandardMaterial({color:0xffffff,side:THREE.DoubleSide,roughness:.92,metalness:0});
 material.userData.whiteCeilingPaint=true;
 updateCeilingPaintLight(material,"daylight",false);
 return material;
}
export function updateCeilingPaintLight(material:THREE.MeshStandardMaterial,mood:LightingMood,selected:boolean){
 if(selected){material.emissive.setHex(0x16ad83);material.emissiveIntensity=.65;return;}
 if(!material.userData.whiteCeilingPaint){material.emissive.setHex(0);material.emissiveIntensity=0;return;}
 material.emissive.setHex(0xffffff);
 material.emissiveIntensity=mood==="daylight"?.19:mood==="studio"?.12:mood==="dusk"?.055:.008;
}
