import * as THREE from "three";
import type {DoorHardwareFinish} from "./wallAdditionProtocol.ts";
/** Presentation-only PBR finish: polished chrome, brushed alloys and coated metal.
 * Uses the existing environment map, with no additional texture or render pass. */
export function hardwareMaterial(finish:DoorHardwareFinish="chrome"){
 const settings={
  chrome:{color:0xcdd5da,metalness:1,roughness:.16,anisotropy:0,clearcoat:0},
  "brushed-brass":{color:0xc5a36a,metalness:1,roughness:.32,anisotropy:.55,clearcoat:0},
  "brushed-nickel":{color:0xb6b3ac,metalness:1,roughness:.31,anisotropy:.6,clearcoat:0},
  "matte-black":{color:0x292c2e,metalness:0,roughness:.66,anisotropy:0,clearcoat:.12},
 }[finish];
 return new THREE.MeshPhysicalMaterial({...settings,envMapIntensity:1.15});
}
