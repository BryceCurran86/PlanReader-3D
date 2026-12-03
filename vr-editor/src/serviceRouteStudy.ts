import type {PlacedItem,Vector} from "./itemPlacement.ts";
export type ServiceKind="electrical"|"water"|"drainage";
export type ServiceSpec={circuitId?:string;cableMm2?:number;pipeDiameterMm?:number;minimumFallPct?:number};
export type ServiceConnection={spec?:ServiceSpec;id:string;kind:ServiceKind;from:string;to:string;waypoints?:Vector[]};
export type ServiceObstacle={min:Vector;max:Vector;ownerId?:string};
import {getCatalogueItem} from "./itemCatalogue.ts";
/** Conservative exclusion volumes from actual local floor fixture sizes. */
export function fixtureServiceObstacles(items:readonly PlacedItem[]):ServiceObstacle[]{
 return items.flatMap(p=>{
  if(p.target!=="floor"||serviceEndpointKinds(p).length)return [];
  const v=getCatalogueItem(p.itemId)?.visual;if(v?.kind!=="fixture")return [];
  const {widthM,heightM,depthM}=p.cabinet??p.fixtureSize??v;
  if(![widthM,heightM,depthM,...p.point].every(Number.isFinite)||Math.min(widthM,heightM,depthM)<=0)return [];
  const theta=(p.rotationDeg??p.turn*90)*Math.PI/180;
  const xHalf=(Math.abs(Math.cos(theta))*widthM+Math.abs(Math.sin(theta))*depthM)/2;
  const zHalf=(Math.abs(Math.sin(theta))*widthM+Math.abs(Math.cos(theta))*depthM)/2;
  const [x,y,z]=p.point;
  return [{ownerId:p.id,min:[x-xHalf,y,z-zHalf],max:[x+xHalf,y+heightM,z+zHalf]} as ServiceObstacle];
 });
}
export type ServiceRoute={spec?:ServiceSpec;fallPct?:number;id:string;kind:ServiceKind;points:Vector[];lengthM:number};
export type ServiceStudy={routes:ServiceRoute[];unresolved:string[];lengths:Record<ServiceKind,number|null>};
/** Explicit endpoint links only. Never infer circuit membership, water source,
 * drain outlet or compliant pipe fall from proximity. Review-only lengths. */
export function serviceRouteStudy(items:readonly PlacedItem[],connections:readonly ServiceConnection[],obstacles:readonly ServiceObstacle[]=[]):ServiceStudy{
 const byId=new Map(items.map(p=>[p.id,p])),routes:ServiceRoute[]=[],unresolved:string[]=[];
 const lengths:ServiceStudy["lengths"]={electrical:null,water:null,drainage:null};
 const invalid=new Set<ServiceKind>(),seen=new Set<string>();
 const finite=(p:Vector)=>p.length===3&&p.every(v=>Number.isFinite(v)&&Math.abs(v)<=10000);
 for(const c of connections){
  const a=byId.get(c.from),b=byId.get(c.to);
  if(!a||!b||a===b||seen.has(c.id)||!c.id||!serviceEndpointKinds(a).includes(c.kind)||!serviceEndpointKinds(b).includes(c.kind)){unresolved.push(c.id);invalid.add(c.kind);continue;}
  seen.add(c.id);
  let points=[a.point,...(c.waypoints??[]),b.point];
  if(!points.every(finite)){unresolved.push(c.id);invalid.add(c.kind);continue;}
  const exclusions=obstacles.filter(o=>o.ownerId!==a.id&&o.ownerId!==b.id);
  if(exclusions.length){
   const routed:Vector[]=[points[0]];
   let failed=false;
   for(let i=1;i<points.length;i++){
    const leg=avoidServiceObstacles(points[i-1],points[i],exclusions,c.kind==="drainage");
    if(!leg){failed=true;break;}routed.push(...leg.slice(1));
   }
   if(failed){unresolved.push(c.id);invalid.add(c.kind);continue;}points=routed;
  }
  if(c.spec&&!validServiceSpec(c.kind,c.spec)){unresolved.push(c.id);invalid.add(c.kind);continue;}
  const fall=drainageFall(points);
  if(c.kind==="drainage"&&(fall===null||fall<(c.spec?.minimumFallPct??0)-1e-8)){unresolved.push(c.id);invalid.add(c.kind);continue;}
  const lengthM=points.slice(1).reduce((n,p,i)=>n+Math.hypot(p[0]-points[i][0],p[1]-points[i][1],p[2]-points[i][2]),0);
  if(lengthM<=0){unresolved.push(c.id);invalid.add(c.kind);continue;}
  routes.push({id:c.id,kind:c.kind,points,lengthM,...(c.spec?{spec:{...c.spec}}:{}),...(c.kind==="drainage"&&fall!==null?{fallPct:fall}:{})});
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
  if(raw.spec!==undefined&&!validServiceSpec(raw.kind,raw.spec))throw Error("Invalid service specification");
  seen.add(raw.id);
  return {...(raw.spec?{spec:{...raw.spec}}:{}),id:raw.id,kind:raw.kind,from:raw.from,to:raw.to,...(raw.waypoints?{waypoints:raw.waypoints.map((p:Vector)=>[...p] as Vector)}:{})};
 });
}

/** User-entered design assumptions only. No automatic engineering sizing. */
export function validServiceSpec(kind:ServiceKind,spec:unknown):spec is ServiceSpec{
 if(!spec||typeof spec!=="object"||Array.isArray(spec))return false;
 const s=spec as ServiceSpec;
 const num=(n:unknown,min:number,max:number)=>typeof n==="number"&&Number.isFinite(n)&&n>=min&&n<=max;
 if(Object.keys(s).some(k=>!["circuitId","cableMm2","pipeDiameterMm","minimumFallPct"].includes(k)))return false;
 return (s.circuitId===undefined||kind==="electrical"&&typeof s.circuitId==="string"&&s.circuitId.trim().length>0&&s.circuitId.length<=80)
 &&(s.cableMm2===undefined||kind==="electrical"&&num(s.cableMm2,.5,400))
 &&(s.pipeDiameterMm===undefined||kind!=="electrical"&&num(s.pipeDiameterMm,10,600))
 &&(s.minimumFallPct===undefined||kind==="drainage"&&num(s.minimumFallPct,0,100));
}
/** Minimum observed horizontal segment fall; rising vertical segments fail. */
export function drainageFall(points:readonly Vector[]):number|null{
 let min=Infinity;
 for(let i=1;i<points.length;i++){
  const a=points[i-1],b=points[i],horizontal=Math.hypot(b[0]-a[0],b[2]-a[2]),drop=a[1]-b[1];
  if(drop< -1e-8)return null;
  if(horizontal>1e-8)min=Math.min(min,100*drop/horizontal);
 }
 return Number.isFinite(min)?min:null;
}
/** Conservative slab-intersection test for explicit forbidden volumes. */
export function serviceSegmentBlocked(a:Vector,b:Vector,obstacles:readonly ServiceObstacle[]):boolean{
 return obstacles.some(o=>{
  let lo=0,hi=1;
  for(let i=0;i<3;i++){
   if(!Number.isFinite(o.min[i])||!Number.isFinite(o.max[i])||o.min[i]>o.max[i])return true;
   const d=b[i]-a[i];
   if(Math.abs(d)<1e-9){if(a[i]<o.min[i]||a[i]>o.max[i])return false;continue;}
   const x=(o.min[i]-a[i])/d,y=(o.max[i]-a[i])/d;
   lo=Math.max(lo,Math.min(x,y));hi=Math.min(hi,Math.max(x,y));if(lo>hi)return false;
  }
  return true;
 });
}
/** Bounded candidate detours around explicitly supplied exclusion boxes.
 * Never treats ordinary walls as forbidden unless the caller specifies them.
 * Drainage detours interpolate elevation monotonically by plan length. */
export function avoidServiceObstacles(a:Vector,b:Vector,obstacles:readonly ServiceObstacle[],drainage=false):Vector[]|null{
 if(!serviceSegmentBlocked(a,b,obstacles))return [a,b];
 if(obstacles.length>64)return null;
 const candidates:Vector[][]=[];
 const pad=.05;
 for(const o of obstacles){
  for(const x of [o.min[0]-pad,o.max[0]+pad])candidates.push([a,[x,a[1],a[2]],[x,b[1],b[2]],b]);
  for(const z of [o.min[2]-pad,o.max[2]+pad])candidates.push([a,[a[0],a[1],z],[b[0],b[1],z],b]);
  if(!drainage)for(const y of [o.min[1]-pad,o.max[1]+pad])candidates.push([a,[a[0],y,a[2]],[b[0],y,b[2]],b]);
 }
 let best:Vector[]|null=null,bestLength=Infinity;
 for(let p of candidates){
  if(drainage){
   const lengths=p.slice(1).map((v,i)=>Math.hypot(v[0]-p[i][0],v[2]-p[i][2])),total=lengths.reduce((x,y)=>x+y,0);
   if(total<1e-9||b[1]>a[1])continue;
   let distance=0;p=p.map((v,i)=>{if(i)distance+=lengths[i-1];return [v[0],a[1]+(b[1]-a[1])*distance/total,v[2]] as Vector;});
  }
  if(p.slice(1).some((v,i)=>serviceSegmentBlocked(p[i],v,obstacles)))continue;
  const length=p.slice(1).reduce((n,v,i)=>n+Math.hypot(v[0]-p[i][0],v[1]-p[i][1],v[2]-p[i][2]),0);
  if(length<bestLength){best=p;bestLength=length;}
 }
 return best;
}

/** Select from a project-specific, explicitly approved capacity table.
 * No assumed installation method, current capacity, hydraulic capacity or
 * regulatory compliance. The designer must supply already derated limits. */
export type ApprovedSize={size:number;capacity:number;maxLengthM:number};
export function selectApprovedServiceSize(demand:number,lengthM:number,table:readonly ApprovedSize[]):number|null{
 if(!Number.isFinite(demand)||demand<=0||!Number.isFinite(lengthM)||lengthM<=0||!Array.isArray(table)||table.length===0||table.length>100)return null;
 if(table.some(r=>!r||![r.size,r.capacity,r.maxLengthM].every(n=>Number.isFinite(n)&&n>0)))return null;
 const eligible=table.filter(r=>r.capacity>=demand&&r.maxLengthM>=lengthM).sort((a,b)=>a.size-b.size);
 return eligible[0]?.size??null;
}
export type ApprovedServiceSizing={demand:number;table:ApprovedSize[]};
export function sizeServiceConnection(connection:ServiceConnection,route:ServiceRoute,input:ApprovedServiceSizing):ServiceConnection|null{
 if(connection.id!==route.id||connection.kind!==route.kind)return null;
 const size=selectApprovedServiceSize(input.demand,route.lengthM,input.table);
 if(size===null)return null;
 const spec:ServiceSpec={...connection.spec,...(connection.kind==="electrical"?{cableMm2:size}:{pipeDiameterMm:size})};
 if(connection.kind==="drainage"&&(spec.minimumFallPct===undefined||route.fallPct===undefined||route.fallPct<spec.minimumFallPct))return null;
 return validServiceSpec(connection.kind,spec)?{...connection,spec}:null;
}
