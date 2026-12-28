import {wallAssembly} from "./wallProfiles.ts";
import {planLength,projectOnWall,updateBuild,validWallLength} from "./buildPlacement.ts";
import type {BuildState,BuildSizes,PlacedWall} from "./buildPlacement.ts";
import {rehostSplitWallItems,rehostSplitOpeningItems} from "./itemPlacement.ts";
import type {ItemDraft} from "./itemPlacement.ts";
/** Only physical non-collinear contacts on the same local design level qualify.
 * Do not split through an opening or extrapolate near misses. */
export function junctionOffsets(wall:PlacedWall,walls:readonly PlacedWall[]):number[]{
 const length=planLength(wall.start,wall.end),dx=wall.end[0]-wall.start[0],dz=wall.end[1]-wall.start[1];
 if(!validWallLength(length))return [];
 const offsets:number[]=[];
 for(const peer of walls){
  if(peer===wall||peer.scopeKey!==wall.scopeKey||peer.levelId!==wall.levelId)continue;
  const px=peer.end[0]-peer.start[0],pz=peer.end[1]-peer.start[1],den=dx*pz-dz*px;
  if(Math.abs(den)<1e-8)continue;
  const ax=peer.start[0]-wall.start[0],az=peer.start[1]-wall.start[1];
  const t=(ax*pz-az*px)/den,u=(ax*dz-az*dx)/den;
  const offset=t*length;
  // A wall read off a plan stops at the face of the one it meets, so its own line is followed the last few centimetres.
  const read=wall.proposalId.startsWith("design-")||peer.proposalId.startsWith("design-"),span=Math.hypot(px,pz),near=read?Math.min(.2,(wallAssembly(wall.assembly).thicknessMm+wallAssembly(peer.assembly).thicknessMm)/2000+.02):0;
  if(u*span< -near-1e-7||(u-1)*span>near+1e-7)continue;
  if(read&&(offset<near+.05||offset>length-near-.05||Math.abs(den)<.17*length*span))continue;
  if(!validWallLength(offset)||!validWallLength(length-offset))continue;
  if(wall.openings.some(o=>offset>=o.offsetM-.001&&offset<=o.offsetM+o.widthM+.001))continue;
  // Use only intersections representable on the editor millimetre grid.
  const point:[number,number]=[Math.round((wall.start[0]+t*dx)*1000)/1000,Math.round((wall.start[1]+t*dz)*1000)/1000];
  if(projectOnWall(wall,point).distance>(read?.001:.000001))continue;
  if(!offsets.some(o=>Math.abs(o-offset)<.001))offsets.push(offset);
 }
 return offsets.sort((a,b)=>b-a);
}
export function subdivideLocalJunctions(state:BuildState,items:ItemDraft,scope:string,level:string,sizes:BuildSizes,id:()=>string){
 let build=state,draft=items,count=0,blocked=0;
 for(const wall of state.walls.filter(w=>w.scopeKey===scope&&w.levelId===level)){
  for(const offset of junctionOffsets(wall,state.walls)){
   const newId=id(),next=updateBuild(build,{kind:"split-local-wall",proposalId:wall.proposalId,newId,offsetM:offset},scope,level,sizes);
   if(next===build){blocked++;continue;}
   const left=next.walls.find(w=>w.proposalId===wall.proposalId)!,right=next.walls.find(w=>w.proposalId===newId)!;
   const split=rehostSplitWallItems(draft,wall.proposalId,newId,planLength(left.start,left.end));
   if(!split){blocked++;continue;}
   draft=rehostSplitOpeningItems(split,wall.proposalId,newId,right.openings.map(o=>o.openingId));build=next;count++;
  }
 }
 if(!count)return {build:state,items,count,blocked};
 // One undo checkpoint for the entire batch, not one per physical section.
 return {build:{...build,history:[...state.history,{walls:state.walls,ceilings:state.ceilings}].slice(-50),future:[]},items:draft,count,blocked};
}
