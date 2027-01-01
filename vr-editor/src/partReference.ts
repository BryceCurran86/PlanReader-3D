/** What a tapped part of the model is called in the take-off, and the plan page it was read from.
 * The part is found from the place that was touched, so it works however the model is batched for drawing. */
import type {PlacedItem} from "./itemPlacement.ts";
import type {CeilingDraft,WallVisual} from "./buildPlacement.ts";
import {getCatalogueItem} from "./itemCatalogue.ts";

export type TakeoffLine=[item:string,quantity:number|null,unit:string,status:string];
export type StoreyReference={page:number;rooms:Record<string,[string,number]>;openings:Record<string,[string,number|null,number|null,string[]]>;lines:Record<string,TakeoffLine>;assumedWallHeightMm?:number};
export type TakeoffReference={storeys:StoreyReference[]};
export type TouchedModel={walls:readonly WallVisual[];ceilings:readonly CeilingDraft[];items:readonly PlacedItem[];levels:readonly string[];elevations:Readonly<Record<string,number>>;level:string|null};
export type PartAnswer={name:string;detail:string;page:number|null;storey:string;lines:TakeoffLine[]};

export const ITEM_LINES:readonly [RegExp,readonly string[]][]=[
 [/^lights-(recessed-downlight|adjustable|flush)/,["electrical.downlight_led"]],
 [/^lights-ceiling-fan/,["electrical.ceiling_fan"]],[/^lights-ceiling-exhaust/,["electrical.exhaust_fan"]],
 [/^lights-/,["electrical.other_light"]],[/^electrical-smoke/,["electrical.smoke_alarm"]],
 [/^electrical-(data|double-data|tv)/,["electrical.data_tv_nbn"]],[/^electrical-.*switch/,["electrical.switch_control"]],
 [/^electrical-/,["electrical.gpo_power_point"]],
 [/toilet/,["plumbing.wc_toilet","roll_holders"]],[/bath-\d/,["fixture.bath_tub"]],[/shower/,["fixture.shower","shower_screens","membrane.shower"]],
 [/^cabinets-.*vanity/,["cabinetry_run.vanity","cabinetry.bathroom_vanity"]],[/^cabinets-kitchen-island/,["cabinetry_run.island","benchtop"]],
 [/^cabinets-/,["cabinetry_run","cabinetry","benchtop"]],[/kitchen-sink/,["fixture.kitchen_sink"]],[/basin/,["fixture.vanity_basin"]],
];
const DOOR_LINES:Record<string,string>={garage:"garage_door",cavity:"cavity_slider",swing:"hinged_door"};
export const own=(id:string)=>id.replace(/^design-s\d+-/,"design-");

function inside(ring:readonly (readonly number[])[],x:number,z:number){
 let hit=false;
 for(let i=0,j=ring.length-1;i<ring.length;j=i++){
  const [xi,zi]=ring[i],[xj,zj]=ring[j];
  if((zi>z)!==(zj>z)&&x<(xj-xi)*(z-zi)/(zj-zi)+xi)hit=!hit;
 }
 return hit;
}

export function answerFor(point:readonly [number,number,number],model:TouchedModel,reference:TakeoffReference):PartAnswer|null{
 const [x,y,z]=point;
 // the storey is the highest one whose floor is under the touch, or the one being shown
 const level=model.level??[...model.levels].reverse().find(id=>(model.elevations[id]??0)<=y+.12)??model.levels[0];
 if(!level)return null;
 const number=Math.max(0,model.levels.indexOf(level)),storey=reference.storeys[number];
 if(!storey)return null;
 const up=y-(model.level?0:model.elevations[level]??0);
 const lines=(...keys:string[])=>[...new Set(keys)].flatMap(k=>storey.lines[k]?[storey.lines[k]]:[]);
 const say=(name:string,detail:string,...keys:string[]):PartAnswer=>({name,detail,page:storey.page,storey:reference.storeys.length>1?"Storey "+(number+1):"",lines:lines(...keys)});

 const walls=model.walls.filter(w=>w.levelId===level),wallIds=new Set(walls.map(w=>"draft-wall:"+w.proposalId));
 const ceilings=model.ceilings.filter(c=>c.levelId===level),ceilingIds=new Set(ceilings.map(c=>"draft-ceiling:"+c.proposalId));
 const room=ceilings.find(c=>c.polygon&&inside(c.polygon,x,z)),named=room?storey.rooms[own(room.proposalId)]:undefined;
 const where=named?"In "+named[0]:"";

 let near:{item:PlacedItem;off:number}|null=null;
 const itemsById=new Map(model.items.map(i=>[i.id,i]));
 const onLevel=(i:PlacedItem):boolean=>i.hostId==="draft-floor:"+level||wallIds.has(i.hostId)||ceilingIds.has(i.hostId)||(i.hostId.startsWith("worktop:")&&!!itemsById.get(i.hostId.slice(8))&&itemsById.get(i.hostId.slice(8))!.id!==i.id&&onLevel(itemsById.get(i.hostId.slice(8))!));
 for(const item of model.items){
  if(!onLevel(item))continue;
  const visual=getCatalogueItem(item.itemId)?.visual;
  if(visual?.kind!=="fixture")continue;
  const size=item.fixtureSize??item.cabinet??visual,turned=item.turn%2===1;
  const w=(turned?size.depthM:size.widthM)/2+.05,d=(turned?size.widthM:size.depthM)/2+.05;
  const dx=Math.abs(x-item.point[0]),dz=Math.abs(z-item.point[2]);
  const small=item.target==="wall"||item.target==="ceiling";
  const high=item.target==="ceiling"?Math.abs(up-item.point[1])<=size.heightM+.08:item.target==="wall"?Math.abs(up-item.point[1])<=size.heightM/2+.05:up>=item.point[1]+.02&&up<=item.point[1]+size.heightM+.08;
  const reach=Math.max(size.widthM,size.depthM)/2+.06;
  if(!high||(small?Math.hypot(dx,dz)>reach:dx>w||dz>d))continue;
  const off=Math.hypot(dx,dz);
  if(!near||off<near.off)near={item,off};
 }
 if(near){
  const name=getCatalogueItem(near.item.itemId)?.label??"Fitting";
  return say(name,where,...(ITEM_LINES.find(([rx])=>rx.test(near!.item.itemId))?.[1]??[]));
 }

 let wall:{w:WallVisual;off:number;along:number}|null=null;
 for(const w of walls){
  const dx=w.end[0]-w.start[0],dz=w.end[1]-w.start[1],long=Math.hypot(dx,dz);if(long<.02)continue;
  const along=((x-w.start[0])*dx+(z-w.start[1])*dz)/long,off=Math.abs((x-w.start[0])*dz-(z-w.start[1])*dx)/long;
  if(along<-.15||along>long+.15||off>.22||up>w.heightM+.05)continue;
  if(!wall||off<wall.off)wall={w,off,along};
 }
 const topOfRoom=room?.heightM??Math.max(0,...walls.map(w=>w.heightM));
 if(wall&&up>.03){
  const o=(wall.w.openings??[]).find(o=>wall!.along>=o.offsetM-.06&&wall!.along<=o.offsetM+o.widthM+.06&&up>=o.sillHeightM-.06&&up<=o.sillHeightM+o.heightM+.06);
  if(o){
   const read=storey.openings[o.openingId],size=Math.round(o.widthM*1000).toLocaleString("en-AU")+" wide x "+Math.round(o.heightM*1000).toLocaleString("en-AU")+" high"+(o.openingKind==="window"?", sill at "+Math.round(o.sillHeightM*1000).toLocaleString("en-AU"):"");
   const kind=read?.[0]??(o.openingKind==="door"?DOOR_LINES[o.doorMechanism??"swing"]?.replace("_"," ")??"sliding door":o.openingKind),key="openings."+kind.replaceAll(" ","_");
   const label=kind.charAt(0).toUpperCase()+kind.slice(1);
   return say(label,[size,read?.[3]?.length?(read[3].length>1?"Between ":"In ")+read[3].join(" and "):""].filter(Boolean).join(". "),storey.lines[key]?key:"openings",...(o.openingKind==="window"?["glass","sills","reveals"]:o.openingKind==="door"?["architrave","hinges","handle_sets"]:["architrave"]));
  }
  const outside=(wall.w.assembly as {sourceRole?:string}|undefined)?.sourceRole==="exterior",long=Math.hypot(wall.w.end[0]-wall.w.start[0],wall.w.end[1]-wall.w.start[1]);
  const detail=long.toFixed(2)+" m long, "+wall.w.heightM.toFixed(2)+" m high"+(storey.assumedWallHeightMm&&Math.abs(wall.w.heightM*1000-storey.assumedWallHeightMm)<1?" (assumed: the plan prints no wall height)":"")+(where?". "+where:"");
  return outside?say("Outside wall",detail,"outer_wall","outer_run","frame.outer","insulation.wall","inner_wall"):say("Inside wall",detail,"inner_wall","inner_wall.painted","inner_wall.tiled","frame.inner","skirting","plates");
 }
 if(up>topOfRoom+.1)return say("Roof","","roof","ridge","fascia","gutter","soffit","insulation.roof");
 if(named){
  const size=named[1].toFixed(1)+" m²";
  return up>topOfRoom/2?say(named[0]+" ceiling",size,"ceiling","cornice","insulation.ceiling"):say(named[0]+" floor",size,...Object.keys(storey.lines).filter(k=>k==="floor"||k.startsWith("floor.")),"slab","skirting");
 }
 return up<=.05?say("Slab or ground outside the rooms","","slab","slab_edge"):null;
}
