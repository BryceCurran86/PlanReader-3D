import * as THREE from "three";
import {attachFloorContactLight,type FloorLightmap} from "./floorContactLightmap.ts";
import type {CeilingDraft,WallVisual} from "./buildPlacement.ts";
import {regionTriangles} from "./floorFinishRegions.ts";
import {clipImportedFinishAtWalls,roomFloorContains} from "./roomFloorRegions.ts";
import {roomFloorAtItsHeight} from "./steppedFloors.ts";
import {wallAssembly} from "./wallProfiles.ts";
import {openingFits} from "./buildPlacement.ts";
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
  const v=clipImportedFinishAtWalls(roomFloorAtItsHeight(top,c),c,walls);if(!v.length)continue;
  const list=batches.get(c.previewFloorFinish)??[];
  list.push(...v.map(p=>[p[0],.007-(c.floorDropM??0),p[2]] as Vertex));batches.set(c.previewFloorFinish,list);
 }
 const under=doorwayFinishes(rooms,level,scope,excluded,walls);
 for(const d of under)if(batches.has(d.finish))batches.get(d.finish)!.push(...d.vertices);else batches.set(d.finish,[...d.vertices]);
 return batches;
}
/** The floor through every doorway: each room's finish runs in under the wall and the two meet at its middle, below the closed door. */
export function doorwayFinishes(rooms:readonly CeilingDraft[],level:string,scope:string,excluded:ReadonlySet<string>,walls:readonly WallVisual[]){
 const out:{finish:RoomFinishHint;vertices:Vertex[];meets:RoomFinishHint|null;middle:[[number,number],[number,number]]}[]=[];
 const here=rooms.filter(c=>c.scopeKey===scope&&c.levelId===level&&c.polygon&&!excluded.has(c.proposalId)&&isRoomFinishHint(c.previewFloorFinish));
 for(const w of walls){
  if(w.scopeKey!==scope||w.levelId!==level||!w.assembly)continue;
  const len=Math.hypot(w.end[0]-w.start[0],w.end[1]-w.start[1]);if(!(len>.05))continue;
  const dx=(w.end[0]-w.start[0])/len,dz=(w.end[1]-w.start[1])/len,half=wallAssembly(w.assembly).thicknessMm/2000;
  for(const o of w.openings??[]){
   if(o.sillHeightM>=.05||!openingFits(w,o))continue;
   const at=(t:number,s:number):[number,number]=>[w.start[0]+dx*t-dz*s,w.start[1]+dz*t+dx*s],mid=o.offsetM+o.widthM/2;
   const room=(side:number)=>{for(const reach of [.08,.2,.4]){const p=at(mid,side*(half+reach)),c=here.find(c=>roomFloorContains(c,p[0],p[1]));if(c)return c.previewFloorFinish as RoomFinishHint;}return null;};
   const left=room(-1),right=room(1);if(!left&&!right)continue;
   const strip=(from:number,to:number,finish:RoomFinishHint,meets:RoomFinishHint|null)=>{
    const [a,b,c,d]=[at(o.offsetM,from),at(o.offsetM+o.widthM,from),at(o.offsetM+o.widthM,to),at(o.offsetM,to)].map(p=>[p[0],.007-(w.floorDropM??0),p[1]] as Vertex);
    out.push({finish,vertices:[a,c,b,a,d,c],meets,middle:[at(o.offsetM,0),at(o.offsetM+o.widthM,0)]});
   };
   const lap=.09;
   if(left&&right&&left!==right){strip(-half-lap,0,left,right);strip(0,half+lap,right,left);}
   else strip(left?-half-lap:-half,right?half+lap:half,(left??right)!,null);
  }
 }
 return out;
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
