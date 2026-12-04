import {ShapeUtils,Vector2} from "three";
import type {CeilingDraft,PlanPoint} from "./buildPlacement.ts";
import {roomFloorContains} from "./roomFloorRegions.ts";
export type CeilingFeature={id:string;u0:number;v0:number;u1:number;v1:number;offsetM:number;finish?:"plaster"|"timber"|"dark"|"white";led?:boolean};
export type CeilingProfile={kind:"raked"|"vaulted";axis:"x"|"z";riseM:number;highSide?:"min"|"max"};
export type CeilingEdge={axis:"x"|"z";side:"min"|"max"};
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
 const profile=c.profile;
 if(profile!==undefined&&(!profile||!["raked","vaulted"].includes(profile.kind)||!["x","z"].includes(profile.axis)||profile.highSide!==undefined&&(profile.kind!=="raked"||!["min","max"].includes(profile.highSide))||!Number.isFinite(profile.riseM)||profile.riseM<.05||profile.riseM>5||c.heightM+profile.riseM>20))return false;
 const fs=c.features;if(fs===undefined)return true;
 if(!Array.isArray(fs)||fs.length>8)return false;
 const ids=new Set<string>();
 for(const f of fs){
  if(!f||typeof f.id!=="string"||!f.id.length||f.id.length>100||ids.has(f.id)||![f.u0,f.u1,f.v0,f.v1,f.offsetM].every(Number.isFinite))return false;
  if(f.finish!==undefined&&!["plaster","timber","dark","white"].includes(f.finish)||f.led!==undefined&&typeof f.led!=="boolean")return false;
  ids.add(f.id);
  if(f.u0<0||f.v0<0||f.u1>1||f.v1>1||f.u0>=f.u1||f.v0>=f.v1||(f.offsetM===0?(!f.finish||f.led===true):Math.abs(f.offsetM)<.05)||Math.abs(f.offsetM)>3||c.heightM+f.offsetM<.1||c.heightM+f.offsetM+(c.profile?.riseM??0)>20)return false;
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
function flatFeatureVertices(c:CeilingDraft,ranges?:FeatureMeshRange[]):V[]{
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
  corners.forEach((p,i)=>{if(f.offsetM!==0&&(c.polygon||edges[i])){const q=corners[(i+1)%4];quad(at(p,h),at(q,h),at(q,t),at(p,t));}});
  ranges?.push({feature:f,start,count:out.length-start});
 }
 return out;
}

export function ceilingProfileOffset(c:CeilingDraft,x:number,z:number){
 const p=c.profile;if(!p)return 0;
 const axis=p.axis==="x"?0:1,a=Math.min(c.start[axis],c.end[axis]),b=Math.max(c.start[axis],c.end[axis]);
 const t=Math.max(0,Math.min(1,((axis===0?x:z)-a)/(b-a)));
 return p.riseM*(p.kind==="raked"?(p.highSide==="min"?1-t:t):1-Math.abs(2*t-1));
}
/** Adjust only the chosen side of a flat/raked ceiling, fixing the opposite
 * edge at its existing elevation. Switching slope axes requires flattening
 * first; never silently distort a vaulted ceiling. */
export function rakeCeilingEdge(c:CeilingDraft,edge:CeilingEdge,deltaM:number):CeilingDraft|null{
 if(!Number.isFinite(deltaM)||!["x","z"].includes(edge.axis)||!["min","max"].includes(edge.side)||c.profile&&(c.profile.kind!=="raked"||c.profile.axis!==edge.axis))return null;
 const high=c.profile?.highSide??"max",rise=c.profile?.riseM??0;
 const current=c.heightM+(high===edge.side?rise:0),fixed=c.heightM+(high===edge.side?0:rise);
 const changed=Math.round((current+deltaM)*1000)/1000;
 if(changed<.1||changed>20)return null;
 const heightM=Math.min(changed,fixed),riseM=Math.round(Math.abs(changed-fixed)*1000)/1000;
 const profile:CeilingProfile|undefined=riseM<.05?undefined:{kind:"raked",axis:edge.axis,riseM,highSide:changed>=fixed?edge.side:edge.side==="min"?"max":"min"};
 // Near-flat edits snap to the unchanged edge; the opposite side never drifts.
 const next={...c,heightM:profile?heightM:fixed,profile};
 return validCeilingFeatures(next)?next:null;
}
function clipProfile(poly:V[],axis:0|2,ridge:number,sign:number){
 const out:V[]=[];
 for(let i=0;i<poly.length;i++){
  const a=poly[i],b=poly[(i+1)%poly.length],u=(a[axis]-ridge)*sign,v=(b[axis]-ridge)*sign;
  if(u>=0)out.push(a);
  if((u>=0)!==(v>=0)){const t=u/(u-v);out.push(a.map((n,j)=>n+(b[j]-n)*t) as V);}
 }
 return out;
}
function triangleArea(a:V,b:V,c:V){
 const u=b.map((n,j)=>n-a[j]),v=c.map((n,j)=>n-a[j]);
 return Math.hypot(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])/2;
}
/** Split vault triangles at the ridge before lifting them, avoiding a
 * diagonal chord across the vault. Preserve material ownership ranges. */
export function ceilingFeatureVertices(c:CeilingDraft,ranges?:FeatureMeshRange[]):V[]{
 const sourceRanges:FeatureMeshRange[]=[],raw=flatFeatureVertices(c,sourceRanges);
 if(!c.profile){ranges?.push(...sourceRanges);return raw;}
 const axis=c.profile.axis==="x"?0:2,planAxis=axis===0?0:1;
 const ridge=(c.start[planAxis]+c.end[planAxis])/2,out:V[]=[];
 const lift=(p:V):V=>[p[0],p[1]+ceilingProfileOffset(c,p[0],p[2]),p[2]];
 function append(start:number,count:number){
  for(let i=start;i<start+count;i+=3){
   const tri=raw.slice(i,i+3);
   const sides=c.profile!.kind==="vaulted"&&tri.some(p=>p[axis]<ridge-eps)&&tri.some(p=>p[axis]>ridge+eps)?[clipProfile(tri,axis,ridge,1),clipProfile(tri,axis,ridge,-1)]:[tri];
   for(const poly of sides)for(let j=1;j+1<poly.length;j++){
    const [a,b,d]=[lift(poly[0]),lift(poly[j]),lift(poly[j+1])];
    if(triangleArea(a,b,d)>eps)out.push(a,b,d);
   }
  }
 }
 append(0,sourceRanges[0]?.start??raw.length);
 for(const r of sourceRanges){const start=out.length;append(r.start,r.count);ranges?.push({feature:r.feature,start,count:out.length-start});}
 return out;
}
/** Surface finish area follows the actual stepped or sloped triangles.
 * The timber appearance selection is a separate finish allowance, not proof
 * of an installed timber lining product. */
export function ceilingFinishAreas(c:CeilingDraft,vertices?:V[],ranges?:FeatureMeshRange[]){
 const ownership:FeatureMeshRange[]=ranges??[],mesh=vertices??ceilingFeatureVertices(c,ownership);
 let timber=0,painted=0;
 for(let i=0;i<mesh.length;i+=3){
  const area=triangleArea(mesh[i],mesh[i+1],mesh[i+2]),owner=ownership.find(r=>i>=r.start&&i<r.start+r.count);
  if(owner?.feature.finish==="timber")timber+=area;else painted+=area;
 }
 return {timber,painted};
}
export function ceilingSurfaceArea(c:CeilingDraft){
 const vertices=ceilingFeatureVertices(c);
 let sum=0;for(let i=0;i<vertices.length;i+=3)sum+=triangleArea(vertices[i],vertices[i+1],vertices[i+2]);
 return sum;
}
/** Partition the actual mesh area by finish region, including rakes and returns.
 * Base and feature areas are mutually exclusive; these are design quantities. */
export function ceilingFinishAreas(c:CeilingDraft){
 const ranges:FeatureMeshRange[]=[],vertices=ceilingFeatureVertices(c,ranges);
 const area=(start:number,count:number)=>{
  let sum=0;
  for(let i=start;i<start+count;i+=3)sum+=triangleArea(vertices[i],vertices[i+1],vertices[i+2]);
  return sum;
 };
 return {baseAreaM2:area(0,ranges[0]?.start??vertices.length),
  features:ranges.map(r=>({id:r.feature.id,finish:r.feature.finish??"plaster",areaM2:area(r.start,r.count)}))};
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
  corners.forEach((p,i)=>{if(!c.polygon&&!edges[i])return;const q=corners[(i+1)%4];const lift=(v:PlanPoint):V=>[v[0],y+ceilingProfileOffset(c,v[0],v[1]),v[1]];const axis=c.profile?.axis==="x"?0:1,ridge=(c.start[axis]+c.end[axis])/2;if(c.profile?.kind==="vaulted"&&(p[axis]-ridge)*(q[axis]-ridge)<0){const t=(ridge-p[axis])/(q[axis]-p[axis]),mid:PlanPoint=[p[0]+(q[0]-p[0])*t,p[1]+(q[1]-p[1])*t];segments.push({id:f.id,from:lift(p),to:lift(mid)},{id:f.id,from:lift(mid),to:lift(q)});}else segments.push({id:f.id,from:lift(p),to:lift(q)});});
 }
 return segments;
}
export function featureLedLength(c:CeilingDraft){
 return featureLedSegments(c).reduce((n,s)=>n+Math.hypot(s.to[0]-s.from[0],s.to[1]-s.from[1],s.to[2]-s.from[2]),0);
}

/** Place a real feature in a free interior cell; never cross a concave edge
 * or overlap an existing feature. The selected feature can then be resized. */
export function placeCeilingFeature(c:CeilingDraft,id:string,offsetM:number):CeilingDraft|null{
 for(const size of [.5,.35,.25,.2,.15])for(const [u,v] of [[.5,.5],[.25,.25],[.75,.25],[.25,.75],[.75,.75],[.125,.125],[.875,.125],[.125,.875],[.875,.875],[.125,.5],[.875,.5],[.5,.125],[.5,.875]]){
  const f:CeilingFeature={id,u0:u-size/2,v0:v-size/2,u1:u+size/2,v1:v+size/2,offsetM,finish:"plaster"};
  const next={...c,features:[...(c.features??[]),f]};
  if(validCeilingFeatures(next))return next;
 }
 return null;
}
export function editCeilingFeatureFinish(c:CeilingDraft,id:string,edit:Pick<CeilingFeature,"finish">|Pick<CeilingFeature,"led">):CeilingDraft|null{
 if(!c.features?.some(f=>f.id===id))return null;
 const next={...c,features:c.features.map(f=>f.id===id?{...f,...edit}:f)};
 return validCeilingFeatures(next)?next:null;
}
