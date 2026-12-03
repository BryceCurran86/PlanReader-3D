import type {PlacedItem,Vector} from "./itemPlacement.ts";
export type ServiceKind="electrical"|"water"|"drainage";
export type ServiceConnection={id:string;kind:ServiceKind;from:string;to:string;waypoints?:Vector[]};
export type ServiceRoute={id:string;kind:ServiceKind;points:Vector[];lengthM:number};
export type ServiceStudy={routes:ServiceRoute[];unresolved:string[];lengths:Record<ServiceKind,number|null>};
/** Explicit endpoint links only. Never infer circuit membership, water source,
 * drain outlet or compliant pipe fall from proximity. Review-only lengths. */
export function serviceRouteStudy(items:readonly PlacedItem[],connections:readonly ServiceConnection[]):ServiceStudy{
 const byId=new Map(items.map(p=>[p.id,p])),routes:ServiceRoute[]=[],unresolved:string[]=[];
 const lengths:ServiceStudy["lengths"]={electrical:null,water:null,drainage:null};
 const invalid=new Set<ServiceKind>(),seen=new Set<string>();
 const finite=(p:Vector)=>p.length===3&&p.every(v=>Number.isFinite(v)&&Math.abs(v)<=10000);
 for(const c of connections){
  const a=byId.get(c.from),b=byId.get(c.to);
  if(!a||!b||a===b||seen.has(c.id)||!c.id||!serviceEndpointKinds(a).includes(c.kind)||!serviceEndpointKinds(b).includes(c.kind)){unresolved.push(c.id);invalid.add(c.kind);continue;}
  seen.add(c.id);
  const points=[a.point,...(c.waypoints??[]),b.point];
  if(!points.every(finite)){unresolved.push(c.id);invalid.add(c.kind);continue;}
  const lengthM=points.slice(1).reduce((n,p,i)=>n+Math.hypot(p[0]-points[i][0],p[1]-points[i][1],p[2]-points[i][2]),0);
  if(lengthM<=0){unresolved.push(c.id);invalid.add(c.kind);continue;}
  routes.push({id:c.id,kind:c.kind,points,lengthM});
  lengths[c.kind]=(lengths[c.kind]??0)+lengthM;
 }
 for(const k of invalid)lengths[k]=null;
 return {routes,unresolved,lengths};
}

export function serviceEndpointKinds(item:Pick<PlacedItem,"itemId">):ServiceKind[]{
 const id=item.itemId;
 if(id.startsWith("electrical-rough-in-"))return ["electrical"];
 if(/^plumbing-rough-in-(cold-hot|supply)-/.test(id))return ["water"];
 if(/^plumbing-rough-in-(waste|floor-waste|vent)-/.test(id))return ["drainage"];
 return [];
}
/** Persist only bounded explicit links. Missing endpoints remain unresolved,
 * so undo/reopen may recover them without silently inventing new links. */
export function readServiceConnections(value:unknown):ServiceConnection[]{
 if(value===undefined)return [];
 if(!Array.isArray(value)||value.length>500)throw Error("Invalid service connection list");
 const seen=new Set<string>(),validId=(v:unknown):v is string=>typeof v==="string"&&v.length>0&&v.length<250;
 return value.map(raw=>{
  if(!raw||typeof raw!=="object"||!validId(raw.id)||seen.has(raw.id)||!validId(raw.from)||!validId(raw.to)||raw.from===raw.to||!["electrical","water","drainage"].includes(raw.kind))throw Error("Invalid service connection");
  if(raw.waypoints!==undefined&&(!Array.isArray(raw.waypoints)||raw.waypoints.length>100||raw.waypoints.some((p:unknown)=>!Array.isArray(p)||p.length!==3||p.some(v=>typeof v!=="number"||!Number.isFinite(v)||Math.abs(v)>10000))))throw Error("Invalid service waypoints");
  seen.add(raw.id);
  return {id:raw.id,kind:raw.kind,from:raw.from,to:raw.to,...(raw.waypoints?{waypoints:raw.waypoints.map((p:Vector)=>[...p] as Vector)}:{})};
 });
}
