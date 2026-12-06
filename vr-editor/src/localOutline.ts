/** Editable closed local wall rings only; never infer an authoritative source footprint. */
import {isExteriorBoundaryWall,wallAssembly} from "./wallProfiles.ts";
import { MAX_DRAFT_WALLS, MAX_POLYGON_VERTICES } from "./buildPlacement.ts";
import type { PlanPoint, PlacedWall } from "./buildPlacement.ts";
export type OutlineEdit =
 | {kind:"move-point";index:number;point:PlanPoint}
 | {kind:"move-edge";index:number;delta:PlanPoint}
 | {kind:"insert-point";index:number;point:PlanPoint;newId:string}
 | {kind:"remove-point";index:number};
type Edge={wall:PlacedWall;reversed:boolean};
export type LocalOutline={points:PlanPoint[];edges:Edge[];areaM2:number};
const EPS=1e-7;
const distance=(a:PlanPoint,b:PlanPoint)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const same=(a:PlanPoint,b:PlanPoint)=>distance(a,b)<=EPS;
const point=(p:PlanPoint):PlanPoint|null=>p.length===2&&p.every(v=>Number.isFinite(v)&&Math.abs(v)<=10000)?[Math.round(p[0]*1000)/1000,Math.round(p[1]*1000)/1000]:null;
const cross=(a:PlanPoint,b:PlanPoint,c:PlanPoint)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
function on(a:PlanPoint,b:PlanPoint,p:PlanPoint){return Math.abs(cross(a,b,p))<=EPS&&p[0]>=Math.min(a[0],b[0])-EPS&&p[0]<=Math.max(a[0],b[0])+EPS&&p[1]>=Math.min(a[1],b[1])-EPS&&p[1]<=Math.max(a[1],b[1])+EPS;}
function intersects(a:PlanPoint,b:PlanPoint,c:PlanPoint,d:PlanPoint){
 const s=cross(a,b,c),t=cross(a,b,d),u=cross(c,d,a),v=cross(c,d,b);
 return ((s>EPS&&t< -EPS||s< -EPS&&t>EPS)&&(u>EPS&&v< -EPS||u< -EPS&&v>EPS))||on(a,b,c)||on(a,b,d)||on(c,d,a)||on(c,d,b);
}
export function outlineArea(points:readonly PlanPoint[]):number|null{
 if(points.length<3||points.length>MAX_POLYGON_VERTICES||points.some(p=>!point(p)))return null;
 let twice=0;
 for(let i=0;i<points.length;i++){
  const a=points[i],b=points[(i+1)%points.length],c=points[(i+2)%points.length];
  const l=distance(a,b);if(l<.05-EPS||l>200)return null;
  // Adjacent collinear reversal overlaps; straight intermediate vertices are permitted.
  if(Math.abs(cross(a,b,c))<=EPS&&(a[0]-b[0])*(c[0]-b[0])+(a[1]-b[1])*(c[1]-b[1])>EPS)return null;
  twice+=a[0]*b[1]-a[1]*b[0];
  for(let j=i+2;j<points.length;j++){
   if(i===0&&j===points.length-1)continue;
   if(intersects(a,b,points[j],points[(j+1)%points.length]))return null;
  }
 }
 const area=Math.abs(twice)/2;
 return Number.isFinite(area)&&area>=.0025?area:null;
}
export function localOutline(walls:readonly PlacedWall[]):LocalOutline|null{
 if(walls.length<3||walls.length>MAX_DRAFT_WALLS||new Set(walls.map(w=>w.proposalId)).size!==walls.length)return null;
 const first=walls[0];
 if(walls.some(w=>w.levelId!==first.levelId||w.scopeKey!==first.scopeKey||!point(w.start)||!point(w.end)))return null;
 const edges:Edge[]=[{wall:first,reversed:false}],points:PlanPoint[]=[first.start];
 let end=first.end;const remaining=walls.slice(1);
 while(remaining.length){
  const matches=remaining.filter(w=>same(w.start,end)||same(w.end,end));
  if(matches.length!==1||same(end,points[0]))return null;
  const wall=matches[0];remaining.splice(remaining.indexOf(wall),1);
  const reversed=same(wall.end,end);points.push(end);edges.push({wall,reversed});
  end=reversed?wall.start:wall.end;
 }
 if(!same(end,points[0]))return null;
 const areaM2=outlineArea(points);return areaM2===null?null:{points,edges,areaM2};
}
function reshape(edge:Edge,a:PlanPoint,b:PlanPoint):PlacedWall|null{
 const w=edge.wall,start=edge.reversed?b:a,end=edge.reversed?a:b;
 const oldLength=distance(w.start,w.end),length=distance(start,end);
 if(length<.05-EPS||oldLength<.05-EPS)return null;
 const openings=w.openings.map(o=>{
  if(o.widthM>length+EPS)return null;
  const center=(o.offsetM+o.widthM/2)*length/oldLength;
  return {...o,offsetM:Math.max(0,Math.min(length-o.widthM,center-o.widthM/2))};
 });
 if(openings.some(o=>o===null))return null;
 const valid=openings.filter((o):o is NonNullable<typeof o>=>o!==null);
 const sorted=[...valid].sort((a,b)=>a.offsetM-b.offsetM);
 if(sorted.some((o,i)=>i>0&&o.offsetM<sorted[i-1].offsetM+sorted[i-1].widthM-EPS))return null;
 return {...w,start,end,openings:valid};
}
export function editLocalOutline(walls:readonly PlacedWall[],edit:OutlineEdit):PlacedWall[]|null{
 const ring=localOutline(walls);
 if(!ring||!Number.isInteger(edit.index)||edit.index<0||edit.index>=ring.points.length)return null;
 const points=ring.points.map(p=>[...p] as PlanPoint),edges=[...ring.edges],i=edit.index,n=points.length,j=(i+1)%n;
 if(edit.kind==="move-point"){
  const p=point(edit.point);if(!p)return null;points[i]=p;
 }else if(edit.kind==="move-edge"){
  const a=point([points[i][0]+edit.delta[0],points[i][1]+edit.delta[1]]);
  const b=point([points[j][0]+edit.delta[0],points[j][1]+edit.delta[1]]);
  if(!a||!b)return null;points[i]=a;points[j]=b;
 }else if(edit.kind==="insert-point"){
  if(n>=MAX_POLYGON_VERTICES||!edit.newId||walls.some(w=>w.proposalId===edit.newId))return null;
  const p=point(edit.point);if(!p)return null;
  const edge=edges[i],w=edge.wall;
  // Use the new corner's projection on the old run to assign each intact
  // aperture to a segment, then transport its centre along that segment.
  if(w.openings.length){
   const len=distance(w.start,w.end);
   const split=((p[0]-w.start[0])*(w.end[0]-w.start[0])+(p[1]-w.start[1])*(w.end[1]-w.start[1]))/len;
   if(split<=EPS||split>=len-EPS)return null;
   const joint:PlanPoint=[w.start[0]+(w.end[0]-w.start[0])*split/len,w.start[1]+(w.end[1]-w.start[1])*split/len];
   if(w.openings.some(o=>o.offsetM<split-EPS&&o.offsetM+o.widthM>split+EPS))return null;
   const left=w.openings.filter(o=>o.offsetM+o.widthM<=split+EPS);
   const right=w.openings.filter(o=>o.offsetM>=split-EPS).map(o=>({...o,offsetM:Math.max(0,o.offsetM-split)}));
   if(left.length+right.length!==w.openings.length)return null;
   const first={...w,end:joint,openings:left},second={...w,start:joint,openings:right};
   edges[i]={wall:edge.reversed?{...second,proposalId:w.proposalId}:first,reversed:edge.reversed};
   edges.splice(i+1,0,{wall:{...(edge.reversed?first:second),proposalId:edit.newId},reversed:edge.reversed});
  }else edges.splice(i+1,0,{wall:{...w,proposalId:edit.newId,openings:[]},reversed:edge.reversed});
  points.splice(i+1,0,p);
 }else{
  if(n<=3)return null;
  const prev=(i+n-1)%n;
  const first=edges[prev],second=edges[i],a=first.wall,b=second.wall;
  if(a.heightM!==b.heightM)return null;
  const physicalAssembly=(edge:Edge)=>{
   const assembly=wallAssembly(edge.wall.assembly);
   return {...assembly,exteriorSide:edge.reversed?(assembly.exteriorSide==="left"?"right":"left"):assembly.exteriorSide};
  };
  if(JSON.stringify(physicalAssembly(first))!==JSON.stringify(physicalAssembly(second)))return null;
  if(a.openings.length||b.openings.length){
   const start=points[prev],joint=points[i],end=points[j];
   const len=distance(start,end),firstLen=distance(start,joint),secondLen=distance(joint,end);
   const oldRun=firstLen+secondLen;
   if(len<.05||oldRun<.05)return null;
   const directed=(edge:Edge,shift:number)=>edge.wall.openings.map(o=>({...o,offsetM:shift+(edge.reversed?distance(edge.wall.start,edge.wall.end)-o.offsetM-o.widthM:o.offsetM)}));
   const openings=[...directed(first,0),...directed(second,firstLen)].map(o=>{
    const offsetM=(o.offsetM+o.widthM/2)*len/oldRun-o.widthM/2;
    return {...o,offsetM:first.reversed?len-offsetM-o.widthM:offsetM};
   });
   if(openings.some(o=>o.offsetM<-EPS||o.offsetM+o.widthM>len+EPS))return null;
   if(new Set(openings.map(o=>o.openingId)).size!==openings.length)return null;
   edges[prev]={...first,wall:{...a,start:first.reversed?end:start,end:first.reversed?start:end,openings}};
  }
  points.splice(i,1);edges.splice(i,1);
 }
 if(outlineArea(points)===null)return null;
 const result=edges.map((edge,k)=>reshape(edge,points[k],points[(k+1)%points.length]));
 if(result.some(w=>!w))return null;
 return result as PlacedWall[];
}

/** Explicit exterior assemblies define the editable perimeter. Do not infer
 * a boundary through internal partitions or silently substitute an open ring. */
export function outlineBoundary(walls:readonly PlacedWall[]):PlacedWall[]{
 const exterior=walls.filter(w=>isExteriorBoundaryWall(w));
 return exterior.length?exterior:[...walls];
}
export function editConnectedOutline(walls:readonly PlacedWall[],edit:OutlineEdit):PlacedWall[]|null{
 const boundary=outlineBoundary(walls),ring=localOutline(boundary);
 if(!ring||walls.some(w=>w.scopeKey!==boundary[0].scopeKey||w.levelId!==boundary[0].levelId))return null;
 const next=editLocalOutline(boundary,edit);
 if(!next)return null;
 const partitions=walls.filter(w=>!boundary.includes(w));
 if(!partitions.length)return next;
 // For topology changes, retain the existing partition endpoints only if
 // their exact boundary attachment survives. A new corner may not cut across
 // a partition or strand a junction. No inferred rehosting.
 if(edit.kind==="insert-point"||edit.kind==="remove-point"){
  const attached=(p:PlanPoint,edges:readonly PlacedWall[])=>edges.some(w=>on(w.start,w.end,p));
  for(const w of partitions){
   for(const p of [w.start,w.end])if(attached(p,boundary)!==attached(p,next))return null;
   for(const e of next){
    if(!intersects(w.start,w.end,e.start,e.end))continue;
    const collinear=Math.abs(cross(e.start,e.end,w.start))<=EPS&&Math.abs(cross(e.start,e.end,w.end))<=EPS;
    if(collinear||(!on(e.start,e.end,w.start)&&!on(e.start,e.end,w.end)))return null;
   }
  }
  // A concave cut must not leave a freestanding partition outside the ring.
  const polygon=localOutline(next);
  if(!polygon)return null;
  const inside=(p:PlanPoint)=>{
   if(attached(p,next))return true;
   let hit=false;
   for(let i=0,j=polygon.points.length-1;i<polygon.points.length;j=i++){
    const a=polygon.points[i],b=polygon.points[j];
    if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0])hit=!hit;
   }
   return hit;
  };
  if(partitions.some(w=>!inside(w.start)||!inside(w.end)||!inside([(w.start[0]+w.end[0])/2,(w.start[1]+w.end[1])/2])))return null;
  return [...next,...partitions];
 }
 const byId=new Map(next.map(w=>[w.proposalId,w]));
 const map=(p:PlanPoint):PlanPoint|null=>{
  const candidates:PlanPoint[]=[];
  for(const w of boundary){
   if(!on(w.start,w.end,p))continue;
   const n=byId.get(w.proposalId)!;
   const dx=w.end[0]-w.start[0],dz=w.end[1]-w.start[1];
   const t=((p[0]-w.start[0])*dx+(p[1]-w.start[1])*dz)/(dx*dx+dz*dz);
   candidates.push([n.start[0]+t*(n.end[0]-n.start[0]),n.start[1]+t*(n.end[1]-n.start[1])]);
  }
  if(!candidates.length)return p;
  return candidates.every(q=>same(q,candidates[0]))?candidates[0]:null;
 };
 const updated=new Map<string,PlacedWall>(next.map(w=>[w.proposalId,w]));
 for(const w of partitions){
  const a=map(w.start),b=map(w.end);
  if(!a||!b)return null;
  if(same(a,w.start)&&same(b,w.end)){updated.set(w.proposalId,w);continue;}
  const replacement=reshape({wall:w,reversed:false},a,b);
  if(!replacement)return null;
  updated.set(w.proposalId,replacement);
 }
 // Preserve exact old junctions, forbid new intersections and collinear overlap.
 const relation=(a:PlacedWall,b:PlacedWall)=>{
  const ends=[on(b.start,b.end,a.start),on(b.start,b.end,a.end),on(a.start,a.end,b.start),on(a.start,a.end,b.end)];
  const collinear=Math.abs(cross(a.start,a.end,b.start))<=EPS&&Math.abs(cross(a.start,a.end,b.end))<=EPS;
  const overlap=collinear&&ends.filter(Boolean).length>2;
  return {ends,overlap,hit:intersects(a.start,a.end,b.start,b.end)};
 };
 for(let i=0;i<walls.length;i++)for(let j=i+1;j<walls.length;j++){
  const a=walls[i],b=walls[j],na=updated.get(a.proposalId)!,nb=updated.get(b.proposalId)!;
  if(na===a&&nb===b)continue;
  const old=relation(a,b),fresh=relation(na,nb);
  if(fresh.overlap||old.hit!==fresh.hit||old.ends.some((v,k)=>v!==fresh.ends[k]))return null;
  if(fresh.hit&&!fresh.ends.some(Boolean))return null;
 }
 return walls.map(w=>updated.get(w.proposalId)!);
}

/** Preview shell only: mutually nearest unambiguous endpoint pairs within 120 mm.
 * Do not alter the actual wall geometry, hosted openings or commercial source. */
export function reconcilePreviewBoundary(walls:readonly PlacedWall[]):PlacedWall[]|null{
 if(walls.length<3||walls.length>MAX_POLYGON_VERTICES)return null;
 const ends=walls.flatMap((w,i)=>[{i,k:"start" as const,p:w.start},{i,k:"end" as const,p:w.end}]);
 const matches=ends.map((a,i)=>ends.map((b,j)=>({j,d:distance(a.p,b.p),other:b.i!==a.i})).filter(b=>b.other&&b.d<=.12+EPS).sort((a,b)=>a.d-b.d));
 const result=walls.map(w=>({...w}));
 for(let i=0;i<ends.length;i++){
  const a=ends[i],m=matches[i];
  if(!m.length||(m.length>1&&m[1].d-m[0].d<.005))return null;
  const j=m[0].j,b=ends[j];
  if(matches[j][0]?.j!==i)return null;
  const joint:PlanPoint=[(a.p[0]+b.p[0])/2,(a.p[1]+b.p[1])/2];
  result[a.i][a.k]=joint;
 }
 return localOutline(result)?result:null;
}
