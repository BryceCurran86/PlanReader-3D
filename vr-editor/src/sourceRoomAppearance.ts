import * as THREE from "three";
import {attachFloorContactLight,type FloorLightmap} from "./floorContactLightmap.ts";
import type {CeilingDraft,WallVisual} from "./buildPlacement.ts";
import {regionTriangles} from "./floorFinishRegions.ts";
import {roomFloorVertices,clipImportedFinishAtWalls} from "./roomFloorRegions.ts";
import {physicalUV,type MaterialDetailLibrary} from "./materialDetail.ts";
export const ROOM_FINISH_HINTS=["vinyl","timber","tile","concrete","carpet"] as const;
export type RoomFinishHint=typeof ROOM_FINISH_HINTS[number];
export function isRoomFinishHint(value:unknown):value is RoomFinishHint{
 return typeof value==="string"&&(ROOM_FINISH_HINTS as readonly string[]).includes(value);
}
type Vertex=[number,number,number];
const specs={
 vinyl:{pattern:"plank",repeat:[.64,2.4],color:0xd5bf9f,roughness:.44,normal:.58,clearcoat:.22,clearcoatRoughness:.32,envMapIntensity:1.15},
 timber:{pattern:"plank",repeat:[.64,2.4],color:0xc99f72,roughness:.38,normal:.65,clearcoat:.30,clearcoatRoughness:.28,envMapIntensity:1.2},
 tile:{pattern:"tile",repeat:[.6,.6],color:0xe6e2da,roughness:.24,normal:.65,clearcoat:.55,clearcoatRoughness:.14,envMapIntensity:1.45},
 concrete:{pattern:"concrete",repeat:[1.2,1.2],color:0xa4a29b,roughness:.48,normal:.28,clearcoat:.25,clearcoatRoughness:.34,envMapIntensity:1.15},
 carpet:{pattern:"woven",repeat:[.25,.25],color:0x9b9288,roughness:.96,normal:.70,clearcoat:0,clearcoatRoughness:.9,envMapIntensity:.85},
} as const;
/** Visual-only surfaces from existing room polygons, clipped to an existing slab.
 * No additional measurement entities, no cost lines, no guessed finish for unlabeled rooms.
 * Batch by material, not by room or board. */
export function sourceRoomFinishBatches(rooms:readonly CeilingDraft[],top:readonly Vertex[],level:string,scope:string,excluded:ReadonlySet<string>=new Set(),walls:readonly WallVisual[]=[]){
 const batches=new Map<RoomFinishHint,Vertex[]>();
 if(!top.length)return batches;
 for(const c of rooms){
  if(c.scopeKey!==scope||c.levelId!==level||excluded.has(c.proposalId)||!c.polygon||!isRoomFinishHint(c.previewFloorFinish))continue;
  const v=clipImportedFinishAtWalls(roomFloorVertices(top,c),c,walls);if(!v.length)continue;
  const list=batches.get(c.previewFloorFinish)??[];
  list.push(...v.map(p=>[p[0],.007,p[2]] as Vertex));batches.set(c.previewFloorFinish,list);
 }
 return batches;
}
export function previewSlabTop(x:number,z:number,w:number,d:number):Vertex[]{
 if(![x,z,w,d].every(Number.isFinite)||w<=0||d<=0)return [];
 return regionTriangles([[x,z],[x+w,z],[x+w,z+d],[x,z+d]]);
}
export function renderSourceRoomFinishes(batches:Map<RoomFinishHint,Vertex[]>,details:MaterialDetailLibrary,light?:FloorLightmap|null){
 const group=new THREE.Group();group.name="Source room finish presentation";
 for(const [hint,vertices] of batches){
  const s=specs[hint],maps=details.get(s.pattern);
  const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(vertices.flat(),3));
  g.computeVertexNormals();physicalUV(g,s.repeat[0],s.repeat[1]);
  const m=new THREE.MeshPhysicalMaterial({color:s.color,map:maps.map,normalMap:maps.normalMap,roughnessMap:maps.roughnessMap,roughness:s.roughness,clearcoat:s.clearcoat,clearcoatRoughness:s.clearcoatRoughness,envMapIntensity:s.envMapIntensity,side:THREE.DoubleSide,polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1});
  m.normalScale.set(s.normal,s.normal);if(light)attachFloorContactLight(g,m,light);
  const mesh=new THREE.Mesh(g,m);mesh.name="Illustrative "+hint+" finish";mesh.receiveShadow=true;mesh.userData.surfaceKind="floor";mesh.userData.previewOnly=true;group.add(mesh);
 }
 return group;
}
