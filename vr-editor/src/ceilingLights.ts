/** Many ceiling lights at once: an even grid in a room, or a click for each one on the plan. One undo takes the whole lot back. */
import type {CeilingDraft,PlanPoint} from "./buildPlacement.ts";
import {ITEM_CATALOGUE,getCatalogueItem} from "./itemCatalogue.ts";
import type {CatalogueItem} from "./itemCatalogue.ts";
import {ceilingDraftHostId,placeItem} from "./itemPlacement.ts";
import type {ItemDraft,PlacedItem} from "./itemPlacement.ts";
import {roomFloorContains} from "./roomFloorRegions.ts";

/** The most fittings one house can hold, set by the save format. */
export const MOST_ITEMS=300;
/** Two fittings closer than this are on top of each other. */
const TOO_CLOSE=.15;
export const roomRing=(c:CeilingDraft):PlanPoint[]=>c.polygon?.length?c.polygon.map(p=>[...p] as PlanPoint):[c.start,[c.end[0],c.start[1]],c.end,[c.start[0],c.end[1]]];
export function roomBox(c:CeilingDraft){const r=roomRing(c),x=r.map(p=>p[0]),z=r.map(p=>p[1]);return {x0:Math.min(...x),x1:Math.max(...x),z0:Math.min(...z),z1:Math.max(...z)};}
/** Everything that fixes to a ceiling, lights first. */
export const CEILING_FITTINGS:readonly CatalogueItem[]=ITEM_CATALOGUE.filter(i=>i.visual.kind==="fixture"&&i.targets.includes("ceiling")).sort((a,b)=>Number(b.group==="lights")-Number(a.group==="lights"));

export type LightGrid={/** Across the page. */columns:number;/** Down the page. */rows:number;/** Metres from the walls to the first light; null spaces them evenly, with half a gap at each wall. */wallM:number|null};
function along(from:number,to:number,count:number,wallM:number|null):number[]{
 const size=to-from;
 if(count===1)return [from+size/2];
 if(wallM===null)return Array.from({length:count},(_,i)=>from+size*(i+.5)/count);
 const edge=Math.min(wallM,size/2);
 return Array.from({length:count},(_,i)=>from+edge+(size-2*edge)*i/(count-1));
}
/** A first guess to adjust: about one light to each 1.5 m, never fewer than one. */
export function startingGrid(c:CeilingDraft):LightGrid{const b=roomBox(c),n=(m:number)=>Math.max(1,Math.min(12,Math.round(m/1.5)));return {columns:n(b.x1-b.x0),rows:n(b.z1-b.z0),wallM:null};}
/** Where the lights go. In a room that is not a plain rectangle, the ones that would land outside it or against a wall are left out. */
export function gridPoints(c:CeilingDraft,grid:LightGrid):{points:PlanPoint[];leftOut:number}{
 const count=(n:number)=>Math.max(1,Math.min(20,Math.floor(n)||1)),b=roomBox(c),all:PlanPoint[]=[];
 for(const z of along(b.z0,b.z1,count(grid.rows),grid.wallM))for(const x of along(b.x0,b.x1,count(grid.columns),grid.wallM))all.push([x,z]);
 const points=all.filter(p=>fitsRoom(c,p));
 return {points,leftOut:all.length-points.length};
}
export function fitsRoom(c:CeilingDraft,[x,z]:PlanPoint,clear=.08){return [[0,0],[clear,0],[-clear,0],[0,clear],[0,-clear]].every(([dx,dz])=>roomFloorContains(c,x+dx,z+dz));}
export const roomAt=(rooms:readonly CeilingDraft[],p:PlanPoint)=>rooms.find(c=>fitsRoom(c,p));
/** Lines a click up with fittings already there, one way or both, when it is nearly in line. */
export function lineUp(p:PlanPoint,others:readonly PlanPoint[],reach=.12):{point:PlanPoint;x:boolean;z:boolean}{
 const near=(i:0|1)=>others.map(o=>o[i]).filter(v=>Math.abs(v-p[i])<=reach).sort((a,b)=>Math.abs(a-p[i])-Math.abs(b-p[i]))[0],x=near(0),z=near(1);
 return {point:[x??p[0],z??p[1]],x:x!==undefined,z:z!==undefined};
}
const spot=(i:PlacedItem):PlanPoint=>[i.point[0],i.point[2]];
export const isClear=(p:PlanPoint,others:readonly PlanPoint[])=>others.every(o=>Math.hypot(o[0]-p[0],o[1]-p[1])>=TOO_CLOSE);
export const onCeilings=(items:readonly PlacedItem[],rooms:readonly CeilingDraft[])=>{const hosts=new Set(rooms.map(c=>ceilingDraftHostId(c.proposalId)));return items.filter(i=>i.target==="ceiling"&&hosts.has(i.hostId)&&getCatalogueItem(i.itemId)?.visual.kind==="fixture");};

export type NewLight={itemId:string;point:PlanPoint};
/** Adds and takes away in one step. Anything that cannot go in is counted and named, never dropped quietly. */
export function changeLights(draft:ItemDraft,sourceKey:string,rooms:readonly CeilingDraft[],add:readonly NewLight[],remove:readonly string[],newId:()=>string):{draft:ItemDraft;added:number;removed:number;refused:string[]}{
 const gone=new Set(remove),kept=draft.items.filter(i=>!gone.has(i.id)),refused:string[]=[];let next:ItemDraft={...draft,items:kept},added=0;
 const taken=onCeilings(kept,rooms).map(spot);
 for(const {itemId,point} of add){
  const room=roomAt(rooms,point);
  if(next.items.length>=MOST_ITEMS){refused.push(`the house already has ${MOST_ITEMS} fittings`);continue;}
  if(!room){refused.push("one is outside the rooms or against a wall");continue;}
  if(!isClear(point,taken)){refused.push("one is on top of another fitting");continue;}
  const width=Math.abs(room.end[0]-room.start[0]),depth=Math.abs(room.end[1]-room.start[1]),x0=Math.min(room.start[0],room.end[0]),z0=Math.min(room.start[1],room.end[1]);
  const after=placeItem(next,sourceKey,newId(),itemId,{hostId:ceilingDraftHostId(room.proposalId),target:"ceiling",point:[point[0],room.heightM,point[1]],normal:[0,-1,0],side:1,anchor:{kind:"ceiling",xFraction:(point[0]-x0)/width,zFraction:(point[1]-z0)/depth}},0);
  if(after===next){refused.push("one could not be fixed there");continue;}
  next=after;taken.push(point);added++;
 }
 const removed=draft.items.length-kept.length;
 if(!added&&!removed)return {draft,added,removed,refused};
 return {draft:{...draft,items:next.items,history:[...draft.history,draft.items].slice(-32),future:[]},added,removed,refused};
}

export type PlanPicture={levelId:string;page:number;widthPx:number;heightPx:number;metresPerPx:number;originX:number;originZ:number;url:string};
/** The sheet pictures kept with a published house. Anything incomplete, or served from anywhere else, is not used. */
export function planPictures(raw:unknown,workspaceId:string):PlanPicture[]{
 const rows=(raw as {storeys?:unknown}|null)?.storeys,home=`/api/editor/workspaces/${encodeURIComponent(workspaceId)}/`;if(!Array.isArray(rows))return [];
 return rows.filter((r):r is PlanPicture=>!!r&&typeof r==="object"&&typeof r.levelId==="string"&&typeof r.url==="string"&&r.url.startsWith(home)&&!r.url.includes("..")&&
  [r.widthPx,r.heightPx,r.metresPerPx].every(n=>Number.isFinite(n)&&n>0)&&[r.originX,r.originZ].every(n=>Number.isFinite(n)));
}
