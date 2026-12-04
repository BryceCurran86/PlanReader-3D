import type {FeatureMeshRange} from "./ceilingFeatures.ts";
import {ceilingFeatureVertices} from "./ceilingFeatures.ts";
import type {CeilingDraft} from "./buildPlacement.ts";
import type {DraftShell} from "./connectedDraftShell.ts";
type V=[number,number,number];
export type SkylightSpec={id:string;xM:number;zM:number;widthM:number;depthM:number;operable?:boolean;openDeg?:number};
export type SkylightGeometry={id:string;ceilingId?:string;glass:V[];shaft:V[];frame:V[];roofAreaM2:number;ceilingAreaM2:number;shaftAreaM2:number};
const EPS=1e-7;
export function validSkylights(value:unknown):value is SkylightSpec[]{
 if(!Array.isArray(value)||value.length>12)return false;
 const ids=new Set<string>();
 for(const s of value){
  if(!s||typeof s.id!=="string"||!s.id||s.id.length>100||ids.has(s.id)||![s.xM,s.zM,s.widthM,s.depthM].every(Number.isFinite)||Math.abs(s.xM)>10000||Math.abs(s.zM)>10000||s.widthM<.3||s.widthM>3||s.depthM<.3||s.depthM>3)return false;
  if(s.operable!==undefined&&typeof s.operable!=="boolean"||s.openDeg!==undefined&&(!Number.isFinite(s.openDeg)||s.openDeg<0||s.openDeg>45||(!s.operable&&s.openDeg!==0)))return false;
  ids.add(s.id);
 }
 return value.every((s,i)=>value.slice(i+1).every(t=>Math.abs(s.xM-t.xM)>(s.widthM+t.widthM)/2+.05||Math.abs(s.zM-t.zM)>(s.depthM+t.depthM)/2+.05));
}
const projected=(a:V,b:V,c:V)=>Math.abs((b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]))/2;
function area(v:V[]){let sum=0;for(let i=0;i+2<v.length;i+=3){const [a,b,c]=v.slice(i,i+3),u=b.map((n,j)=>n-a[j]),w=c.map((n,j)=>n-a[j]);sum+=Math.hypot(u[1]*w[2]-u[2]*w[1],u[2]*w[0]-u[0]*w[2],u[0]*w[1]-u[1]*w[0])/2;}return sum;}
function split(poly:V[],axis:0|2,bound:number,sign:number){
 const inside:V[]=[],outside:V[]=[];
 for(let i=0;i<poly.length;i++){
  const a=poly[i],b=poly[(i+1)%poly.length],da=(a[axis]-bound)*sign,db=(b[axis]-bound)*sign;
  (da>=0?inside:outside).push(a);
  if((da>=0)!==(db>=0)){
   const t=da/(da-db),p=a.map((n,j)=>n+(b[j]-n)*t) as V;
   inside.push(p);outside.push(p);
  }
 }
 return {inside,outside};
}
function fan(poly:V[]){const out:V[]=[];for(let i=1;i+1<poly.length;i++)if(projected(poly[0],poly[i],poly[i+1])>EPS)out.push(poly[0],poly[i],poly[i+1]);return out;}
function cut(vertices:V[],s:SkylightSpec){
 const keep:V[]=[],hole:V[]=[];
 const bounds:[0|2,number,number][]=[[0,s.xM-s.widthM/2,1],[0,s.xM+s.widthM/2,-1],[2,s.zM-s.depthM/2,1],[2,s.zM+s.depthM/2,-1]];
 for(let i=0;i+2<vertices.length;i+=3){
  let poly=vertices.slice(i,i+3);
  if(projected(poly[0],poly[1],poly[2])<=EPS){keep.push(...poly);continue;}
  for(const [axis,bound,sign] of bounds){const part=split(poly,axis,bound,sign);keep.push(...fan(part.outside));poly=part.inside;if(!poly.length)break;}
  hole.push(...fan(poly));
 }
 return {keep,hole};
}
function plane(v:V[]){
 if(v.length<3)return null;
 const [a,b,c]=v,u=b.map((n,j)=>n-a[j]),w=c.map((n,j)=>n-a[j]);
 const nx=u[1]*w[2]-u[2]*w[1],ny=u[2]*w[0]-u[0]*w[2],nz=u[0]*w[1]-u[1]*w[0];
 if(Math.abs(ny)<EPS)return null;
 const y=(x:number,z:number)=>a[1]-(nx*(x-a[0])+nz*(z-a[2]))/ny;
 return v.every(p=>Math.abs(y(p[0],p[2])-p[1])<1e-5)?y:null;
}
function quad(a:V,b:V,c:V,d:V):V[]{return [a,b,c,a,c,d];}
// Hinge along the higher roof edge (or the north edge on flat roofs).
// Rotate the glazing rigidly; preserve the flashing and shaft aperture.
export function operableGlazing(corners:[V,V,V,V],degrees:number):V[]{
 const [a,b,c,d]=corners;
 const edges=corners.map((p,i)=>({i,y:(p[1]+corners[(i+1)%4][1])/2})).sort((a,b)=>b.y-a.y||a.i-b.i);
 const i=edges[0].i,p=corners[i],q=corners[(i+1)%4];
 const u=q.map((n,j)=>n-p[j]),len=Math.hypot(...u);if(len<EPS||!degrees)return quad(a,b,c,d);
 const axis=u.map(n=>n/len),cross=(v:number[],w:number[])=>[v[1]*w[2]-v[2]*w[1],v[2]*w[0]-v[0]*w[2],v[0]*w[1]-v[1]*w[0]];
 const far=corners[(i+2)%4].map((n,j)=>n-p[j]);
 const theta=degrees*Math.PI/180*(cross(axis,far)[1]>=0?1:-1),cos=Math.cos(theta),sin=Math.sin(theta);
 const rotated=corners.map(v=>{
  const r=v.map((n,j)=>n-p[j]),k=cross(axis,r),dot=r.reduce((n,x,j)=>n+x*axis[j],0);
  return r.map((n,j)=>p[j]+n*cos+k[j]*sin+axis[j]*dot*(1-cos)) as V;
 }) as [V,V,V,V];
 return quad(...rotated);
}
/** All-or-nothing. Reject edge/ridge crossings, missing ceiling host and
 * noncoplanar roof intersections; never silently cut an unsupported shell. */
export function installSkylights(shell:DraftShell,specs:SkylightSpec[],drafts:readonly CeilingDraft[]=[]){
 if(!validSkylights(specs))return null;
 const roof=shell.surfaces.find(s=>s.kind==="roof"),ceiling=shell.surfaces.find(s=>s.kind==="ceiling");
 if(!roof||(!ceiling&&!drafts.length)||ceiling&&drafts.length)return null;
 let roofVertices=roof.vertices,ceilingVertices=ceiling?.vertices??[];
 const draftHosts=new Map(drafts.map(d=>{const ranges:FeatureMeshRange[]=[];return [d.proposalId,{vertices:ceilingFeatureVertices(d,ranges),ranges}] as const;}));
 const cutDrafts:Record<string,V[]>=Object.create(null),cutRanges:Record<string,FeatureMeshRange[]>=Object.create(null);
 const fixtures:SkylightGeometry[]=[];
 for(const s of specs){
  const padded={...s,widthM:s.widthM+.1,depthM:s.depthM+.1};
  const r=cut(roofVertices,s);
  const covered=(v:V[])=>{let n=0;for(let i=0;i<v.length;i+=3)n+=projected(v[i],v[i+1],v[i+2]);return n;};
  const full=(v:V[],a:number)=>Math.abs(covered(v)-a)<1e-5;
  // A custom ceiling opening must have one unambiguous plane under its
  // entire footprint and clearance band. Overlapping ceilings abstain.
  const hits=[...draftHosts].filter(([,v])=>covered(cut(v.vertices,padded).hole)>EPS);
  if(drafts.length&&hits.length!==1)return null;
  const host=hits[0],hostVertices=host?.[1].vertices??ceilingVertices;
  const c=cut(hostVertices,s),ceilingClearance=cut(hostVertices,padded).hole;
  const roofClearance=cut(roofVertices,padded).hole;
  const ry=plane(r.hole),cy=plane(c.hole);
  if(!ry||!cy||!full(r.hole,s.widthM*s.depthM)||!full(c.hole,s.widthM*s.depthM)||!full(roofClearance,padded.widthM*padded.depthM)||!full(ceilingClearance,padded.widthM*padded.depthM)||!plane(roofClearance)||!plane(ceilingClearance))return null;
  const corners=[[s.xM-s.widthM/2,s.zM-s.depthM/2],[s.xM+s.widthM/2,s.zM-s.depthM/2],[s.xM+s.widthM/2,s.zM+s.depthM/2],[s.xM-s.widthM/2,s.zM+s.depthM/2]];
  const top=corners.map(([x,z])=>[x,ry(x,z),z] as V),bottom=corners.map(([x,z])=>[x,cy(x,z),z] as V);
  if(top.some((v,i)=>v[1]-bottom[i][1]<.04))return null;
  const shaft:V[]=[],frame:V[]=[];
  for(let i=0;i<4;i++){
   const j=(i+1)%4;shaft.push(...quad(bottom[i],bottom[j],top[j],top[i]));
   const outer=(p:V):V=>{const x=p[0]+Math.sign(p[0]-s.xM)*.04,z=p[2]+Math.sign(p[2]-s.zM)*.04;return [x,ry(x,z)+.025,z];};
   const inner=(p:V):V=>[p[0],p[1]+.025,p[2]];
   frame.push(...quad(inner(top[i]),inner(top[j]),outer(top[j]),outer(top[i])));
  }
  fixtures.push({id:s.id,...(host?{ceilingId:host[0]}:{}),glass:operableGlazing(top as [V,V,V,V],s.operable?s.openDeg??0:0),shaft,frame,roofAreaM2:area(r.hole),ceilingAreaM2:area(c.hole),shaftAreaM2:area(shaft)});
  roofVertices=r.keep;
  if(host){
   const [id,source]=host,ranges:FeatureMeshRange[]=[],vertices=cut(source.vertices.slice(0,source.ranges[0]?.start??source.vertices.length),s).keep;
   for(const range of source.ranges){
    const start=vertices.length,part=cut(source.vertices.slice(range.start,range.start+range.count),s).keep;
    vertices.push(...part);ranges.push({feature:range.feature,start,count:part.length});
   }
   draftHosts.set(id,{vertices,ranges});cutDrafts[id]=vertices;cutRanges[id]=ranges;
  }else ceilingVertices=c.keep;
 }
 return {roofVertices,ceilingVertices,fixtures,cutDrafts,cutRanges};
}
