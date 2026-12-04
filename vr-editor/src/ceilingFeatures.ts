import {ShapeUtils,Vector2} from "three";
import type {CeilingDraft,PlanPoint} from "./buildPlacement.ts";
import {roomFloorContains} from "./roomFloorRegions.ts";
export type CeilingFeature={id:string;u0:number;v0:number;u1:number;v1:number;offsetM:number;finish?:"plaster"|"timber"|"dark"|"white";led?:boolean};
type V=[number,number,number];
const eps=1e-7;
export function featureBounds(c:CeilingDraft,f:CeilingFeature){
 const x=Math.min(c.start[0],c.end[0]),z=Math.min(c.start[1],c.end[1]),w=Math.abs(c.end[0]-c.start[0]),d=Math.abs(c.end[1]-c.start[1]);
 return [x+w*f.u0,z+d*f.v0,x+w*f.u1,z+d*f.v1] as const;
}
function intersects(a:PlanPoint,b:PlanPoint,x0:number,z0:number,x1:number,z1:number){
 let lo=0,hi=1;
 for(const [p,q] of [[-(b[0]-a[0]),a[0]-x0],[b[0]-a[0],x1-a[0]],[-(b[1]-a[1]),a[1]-z0],[b[1]-a[1],z1-a[1]]]){
  if(Math.abs(p)<eps){if(q<0)return false;continue;}
  const t=q/p;if(p<0)lo=Math.max(lo,t);else hi=Math.min(hi,t);
  if(lo>hi)return false;
 }
 return true;
}
export function validCeilingFeatures(c:CeilingDraft):boolean{
 const fs=c.features;if(fs===undefined)return true;
 if(!Array.isArray(fs)||fs.length>8)return false;
 const ids=new Set<string>();
 for(const f of fs){
  if(!f||typeof f.id!=="string"||!f.id.length||f.id.length>100||ids.has(f.id)||![f.u0,f.u1,f.v0,f.v1,f.offsetM].every(Number.isFinite))return false;
  if(f.finish!==undefined&&!["plaster","timber","dark","white"].includes(f.finish)||f.led!==undefined&&typeof f.led!=="boolean")return false;
  ids.add(f.id);
  if(f.u0<0||f.v0<0||f.u1>1||f.v1>1||f.u0>=f.u1||f.v0>=f.v1||Math.abs(f.offsetM)<.05||Math.abs(f.offsetM)>3||c.heightM+f.offsetM<.1||c.heightM+f.offsetM>20)return false;
  const [x0,z0,x1,z1]=featureBounds(c,f);
  if(x1-x0<.1-eps||z1-z0<.1-eps)return false;
  if(c.polygon){
   if(![[x0,z0],[x1,z0],[x1,z1],[x0,z1]].every(([x,z])=>roomFloorContains(c,x,z)))return false;
   // Hole triangulation requires strict interior clearance on nonrectangular parents.
   if(c.polygon.some((p,i)=>intersects(p,c.polygon![(i+1)%c.polygon!.length],x0-eps,z0-eps,x1+eps,z1+eps)))return false;
  }
 }
 return fs.every((a,i)=>fs.slice(i+1).every(b=>a.u1<b.u0-eps||b.u1<a.u0-eps||a.v1<b.v0-eps||b.v1<a.v0-eps));
}
export function ceilingFeatureReturnArea(c:CeilingDraft){
 if(!validCeilingFeatures(c))return NaN;
 return (c.features??[]).reduce((sum,f)=>{
  const [x0,z0,x1,z1]=featureBounds(c,f);
  const edges=c.polygon?2*(x1-x0+z1-z0):
   (Number(f.v0>eps)+Number(f.v1<1-eps))*(x1-x0)+(Number(f.u0>eps)+Number(f.u1<1-eps))*(z1-z0);
  return sum+edges*Math.abs(f.offsetM);
 },0);
}
/** Single actual surface: base plane excludes feature footprints; steps have
 * horizontal faces and vertical returns. Parent footprint remains unchanged. */
export type FeatureMeshRange={feature:CeilingFeature;start:number;count:number};
export function ceilingFeatureVertices(c:CeilingDraft,ranges?:FeatureMeshRange[]):V[]{
 if(!validCeilingFeatures(c))throw Error("Invalid ceiling features");
 const fs=c.features??[],out:V[]=[];
 const x0=Math.min(c.start[0],c.end[0]),z0=Math.min(c.start[1],c.end[1]),x1=Math.max(c.start[0],c.end[0]),z1=Math.max(c.start[1],c.end[1]);
 const at=(p:PlanPoint,y:number):V=>[p[0],y,p[1]];
 const quad=(a:V,b:V,d:V,e:V)=>out.push(a,b,d,a,d,e);
 const rect=(a:number,b:number,d:number,e:number,y:number)=>quad([a,y,b],[d,y,b],[d,y,e],[a,y,e]);
 const boxes=fs.map(f=>({f,b:featureBounds(c,f)}));
 if(c.polygon){
  const holes=boxes.map(({b:[a,b,d,e]})=>[[a,b],[d,b],[d,e],[a,e]] as PlanPoint[]);
  const vectors=(p:PlanPoint[])=>p.map(v=>new Vector2(...v));
  const flat=[...c.polygon,...holes.flat()];
  for(const t of ShapeUtils.triangulateShape(vectors(c.polygon),holes.map(vectors)))out.push(...t.map(i=>at(flat[i],c.heightM)));
 }else{
  const xs=[...new Set([x0,x1,...boxes.flatMap(({b})=>[b[0],b[2]])])].sort((a,b)=>a-b);
  const zs=[...new Set([z0,z1,...boxes.flatMap(({b})=>[b[1],b[3]])])].sort((a,b)=>a-b);
  for(let i=0;i<xs.length-1;i++)for(let j=0;j<zs.length-1;j++){
   const x=(xs[i]+xs[i+1])/2,z=(zs[j]+zs[j+1])/2;
   if(!boxes.some(({b})=>x>b[0]&&x<b[2]&&z>b[1]&&z<b[3]))rect(xs[i],zs[j],xs[i+1],zs[j+1],c.heightM);
  }
 }
 for(const {f,b:[a,b,d,e]} of boxes){
  const start=out.length;
  const h=c.heightM,t=h+f.offsetM;rect(a,b,d,e,t);
  const corners:PlanPoint[]=[[a,b],[d,b],[d,e],[a,e]];
  const edges=[f.v0>eps,f.u1<1-eps,f.v1<1-eps,f.u0>eps];
  corners.forEach((p,i)=>{if(c.polygon||edges[i]){const q=corners[(i+1)%4];quad(at(p,h),at(q,h),at(q,t),at(p,t));}});
  ranges?.push({feature:f,start,count:out.length-start});
 }
 return out;
}

/** Lighting follows exposed step edges only; perimeter against a wall is
 * deliberately excluded. A thin emissive strip sits on the vertical return. */
export function featureLedSegments(c:CeilingDraft){
 const segments:{id:string;from:V;to:V}[]=[];
 for(const f of c.features??[]){
  if(!f.led)continue;
  const [a,b,d,e]=featureBounds(c,f),corners:PlanPoint[]=[[a,b],[d,b],[d,e],[a,e]];
  const edges=[f.v0>eps,f.u1<1-eps,f.v1<1-eps,f.u0>eps];
  const y=Math.min(c.heightM,c.heightM+f.offsetM)+.025;
  corners.forEach((p,i)=>{if(!c.polygon&&!edges[i])return;const q=corners[(i+1)%4];segments.push({id:f.id,from:[p[0],y,p[1]],to:[q[0],y,q[1]]});});
 }
 return segments;
}
export function featureLedLength(c:CeilingDraft){
 return featureLedSegments(c).reduce((n,s)=>n+Math.hypot(s.to[0]-s.from[0],s.to[2]-s.from[2]),0);
}
