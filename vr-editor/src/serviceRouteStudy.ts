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
  if(!a||!b||a===b||seen.has(c.id)||!c.id){unresolved.push(c.id);invalid.add(c.kind);continue;}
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
