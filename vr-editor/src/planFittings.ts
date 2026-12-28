import {getCatalogueItem} from "./itemCatalogue.ts";
import type {PlacedItem} from "./itemPlacement.ts";
import type {PlanPoint} from "./buildPlacement.ts";

export type PlanFitting={levelId:string;lines:[PlanPoint,PlanPoint][]};
const FLOOR="draft-floor:",WORKTOP="worktop:";
const ring=(points:PlanPoint[]):[PlanPoint,PlanPoint][]=>points.map((p,i)=>[p,points[(i+1)%points.length]]);
const rect=(x0:number,z0:number,x1:number,z1:number)=>ring([[x0,z0],[x1,z0],[x1,z1],[x0,z1]]);
const oval=(x:number,z:number,rx:number,rz:number,n=16)=>ring(Array.from({length:n},(_,i):PlanPoint=>[x+rx*Math.cos(i*2*Math.PI/n),z+rz*Math.sin(i*2*Math.PI/n)]));

/** How a fitting is drawn from above, about its own middle: its back is at -z. */
function symbol(shape:string,itemId:string,w:number,d:number):[PlanPoint,PlanPoint][]{
 const outline=rect(-w/2,-d/2,w/2,d/2);
 if(shape==="toilet")return [...rect(-w/2,-d/2,w/2,-d/2+d*.28),...oval(0,d*.14,w*.45,d*.35)];
 if(shape==="bath")return [...outline,...oval(0,0,w/2-.07,d/2-.07,24)];
 if(/cooktop/.test(shape+itemId)){const r=Math.min(w,d)*.17;return [...outline,...[-1,1].flatMap(x=>[-1,1].flatMap(z=>oval(x*w*.24,z*d*.24,r,r,12)))];}
 if(/double-bowl/.test(itemId))return [...outline,...rect(-w/2+.04,-d/2+.05,-.02,d/2-.05),...rect(.02,-d/2+.05,w/2-.04,d/2-.05)];
 if(/sink|basin|tub/.test(shape+itemId))return [...outline,...rect(-w/2+.05,-d/2+.05,w/2-.05,d/2-.05)];
 return outline;
}

/** The kitchens, bathrooms and laundries standing on the editable floors, as plan lines in model metres. */
export function planFittings(items:readonly PlacedItem[]):PlanFitting[]{
 const at=new Map(items.map(i=>[WORKTOP+i.id,i])),out:PlanFitting[]=[];
 for(const item of items){
  const visual=getCatalogueItem(item.itemId)?.visual;if(visual?.kind!=="fixture")continue;
  const bench=item.target==="worktop"?at.get(item.hostId):undefined,floor=bench??item;
  if(floor.target!=="floor"||!floor.hostId.startsWith(FLOOR))continue;
  const size=item.cabinet??item.fixtureSize??visual,turned=(i:PlacedItem)=>(i.rotationDeg??i.turn*90)*Math.PI/180;
  const place=(p:PlanPoint,i:PlacedItem):PlanPoint=>{const a=turned(i);return [i.point[0]+p[0]*Math.cos(a)+p[1]*Math.sin(a),i.point[2]-p[0]*Math.sin(a)+p[1]*Math.cos(a)];};
  const world=(p:PlanPoint)=>bench?place(place(p,item),bench):place(p,item);
  out.push({levelId:floor.hostId.slice(FLOOR.length),lines:symbol(visual.shape,item.itemId,size.widthM,size.depthM).map(([a,b])=>[world(a),world(b)])});
 }
 return out;
}

let shown:readonly PlacedItem[]=[],drawn:PlanFitting[]=[];
/** The scene view hands over what it is showing; the plan panel takes its place on screen and draws the same fittings. */
export function showPlanItems(items:readonly PlacedItem[]){if(items!==shown){shown=items;drawn=planFittings(items);}}
export const currentPlanFittings=():readonly PlanFitting[]=>drawn;
