/** Fittings hung on walls stay where they are in the building when a square edit slides a wall's start or hands an opening to the next wall. */
import type {ItemDraft,PlacedItem} from "./itemPlacement.ts";
import {makeItemHostId,rehostSplitOpeningItems} from "./itemPlacement.ts";
import {getCatalogueItem} from "./itemCatalogue.ts";
import type {SquareEdit} from "./squareWallEdit.ts";
import {wallRun} from "./squareWallEdit.ts";
import type {PlacedWall} from "./buildPlacement.ts";
const wallHost=(id:string)=>makeItemHostId("draft-wall",id);
export function carryWallItems(draft:ItemDraft,before:readonly PlacedWall[],edit:SquareEdit):ItemDraft{
 let next=draft;
 for(const o of edit.openings)next=rehostSplitOpeningItems(next,o.from,o.to,[o.openingId]);
 const gone=new Set(edit.removed.map(wallHost)),after=new Map(edit.walls.map(w=>[w.proposalId,w]));
 const items:PlacedItem[]=[];let changed=next!==draft;
 for(const p of next.items){
  // a plain return that has closed up takes its own paint and boards with it
  if(gone.has(p.hostId)){changed=true;continue;}
  const old=p.anchor?.kind==="wall"?before.find(w=>wallHost(w.proposalId)===p.hostId):undefined;
  if(!old||p.anchor?.kind!=="wall"){items.push(p);continue;}
  const wall=after.get(old.proposalId)!,length=wallRun(wall).length,kind=getCatalogueItem(p.itemId)?.visual.kind,spread=kind==="surface"||kind==="trim";
  const at=p.anchor.offsetM-(edit.startShift.get(old.proposalId)??0);
  if(at>=0&&at<=length){if(at===p.anchor.offsetM)items.push(p);else{changed=true;items.push({...p,anchor:{...p.anchor,offsetM:at}});}continue;}
  if(!spread){
   // it stood on the part that now belongs to the wall across the join
   const u=wallRun(old).u,point=[old.start[0]+u[0]*p.anchor.offsetM,old.start[1]+u[1]*p.anchor.offsetM];
   const to=edit.walls.find(w=>{if(w===wall||w.levelId!==old.levelId||w.scopeKey!==old.scopeKey)return false;const r=wallRun(w),x=point[0]-w.start[0],z=point[1]-w.start[1],t=x*r.u[0]+z*r.u[1];return t>=0&&t<=r.length&&Math.abs(x*r.m[0]+z*r.m[1])<.05&&r.u[0]*u[0]+r.u[1]*u[1]>.99;});
   if(to){const r=wallRun(to);changed=true;items.push({...p,hostId:wallHost(to.proposalId),anchor:{...p.anchor,offsetM:(point[0]-to.start[0])*r.u[0]+(point[1]-to.start[1])*r.u[1]}});continue;}
  }
  changed=true;items.push({...p,anchor:{...p.anchor,offsetM:Math.max(0,Math.min(length,at))}});
 }
 // the new return is finished like the wall it grew from
 for(const id of edit.added){
  const from=before.find(w=>id.startsWith(w.proposalId.replace(/~return-\d+$/,"").slice(0,120)+"~return-"));if(!from)continue;
  for(const p of draft.items)if(p.hostId===wallHost(from.proposalId)&&getCatalogueItem(p.itemId)?.visual.kind==="surface"&&items.length<300){
   changed=true;items.push({...p,id:p.id+"-"+id.slice(id.lastIndexOf("~")+1)+"-"+items.length,hostId:wallHost(id),...(p.anchor?.kind==="wall"?{anchor:{...p.anchor,offsetM:0}}:{})});
  }
 }
 return changed?{...next,items}:draft;
}
