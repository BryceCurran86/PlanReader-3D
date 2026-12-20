import {ShapeUtils,Vector2} from "three";
import type {RoofSection} from "./roofPresentation.ts";
type V=[number,number,number];
type P=[number,number];
type Plane={a:number;b:number;c:number};
type Face={id:string;poly:P[];plane:Plane};
const E=1e-7;
const cross=(a:P,b:P,c:P)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
const area=(p:P[])=>Math.abs(p.reduce((n,a,i)=>n+a[0]*p[(i+1)%p.length][1]-a[1]*p[(i+1)%p.length][0],0))/2;
const height=(p:Plane,v:P)=>p.a*v[0]+p.b*v[1]+p.c;
const v3=(p:Plane,v:P):V=>[v[0],height(p,v),v[1]];
function clip(poly:P[],fn:(p:P)=>number):P[]{
 const out:P[]=[];
 for(let i=0;i<poly.length;i++){
  const a=poly[i],b=poly[(i+1)%poly.length],x=fn(a),y=fn(b);
  if(x>=-E)out.push(a);
  if((x> E&&y< -E)||(x< -E&&y> E)){const t=x/(x-y);out.push([a[0]+t*(b[0]-a[0]),a[1]+t*(b[1]-a[1])]);}
 }
 return out.length>=3&&area(out)>E*E?out:[];
}
function faces(s:RoofSection):Face[]{
 const x=s.x,z=s.z,w=s.width,d=s.depth,k=Math.tan(s.pitch*Math.PI/180);
 const rect:P[]=[[x,z],[x+w,z],[x+w,z+d],[x,z+d]];
 const planes:Plane[]=s.kind==="flat"?[{a:0,b:0,c:s.y}]:s.kind==="skillion"?[s.ridge==="x"?(s.high==="min"?{a:0,b:-k,c:s.y+k*(z+d)}:{a:0,b:k,c:s.y-k*z}):(s.high==="min"?{a:-k,b:0,c:s.y+k*(x+w)}:{a:k,b:0,c:s.y-k*x})]:[
  ...(s.kind==="hip"||s.ridge==="z"?[{a:k,b:0,c:s.y-k*x},{a:-k,b:0,c:s.y+k*(x+w)}]:[]),
  ...(s.kind==="hip"||s.ridge==="x"?[{a:0,b:k,c:s.y-k*z},{a:0,b:-k,c:s.y+k*(z+d)}]:[])
 ];
 if(s.outline&&planes.length===1){
  const ring=s.outline.map(([u,v])=>new Vector2(x+u,z+v));
  return ShapeUtils.triangulateShape(ring,[]).map(t=>{
   const poly=t.map(i=>[ring[i].x,ring[i].y] as P);
   return {id:s.id,poly:cross(poly[0],poly[1],poly[2])<0?[poly[0],poly[2],poly[1]]:poly,plane:planes[0]};
  }).filter(f=>area(f.poly)>E);
 }
 return planes.flatMap(p=>{
  let poly=rect;for(const q of planes)if(q!==p)poly=clip(poly,v=>height(q,v)-height(p,v));
  return poly.length?[{id:s.id,poly,plane:p}]:[];
 });
}
function subtract(poly:P[],q:Face,p:Face):P[][]{
 // Partition outside the competitor footprint, then keep only where our
 // plane is higher. Equal coplanar overlaps belong to the stable lower ID.
 const diff=(v:P)=>height(q.plane,v)-height(p.plane,v);
 const same=Math.abs(q.plane.a-p.plane.a)<E&&Math.abs(q.plane.b-p.plane.b)<E&&Math.abs(q.plane.c-p.plane.c)<E;
 if(same&&p.id<q.id)return [poly];
 const apart=(a:P[],b:P[])=>a.some((v,i)=>{const w=a[(i+1)%a.length],t=1e-5*Math.hypot(w[0]-v[0],w[1]-v[1]);return b.every(o=>cross(v,w,o)<=t);});
 if(apart(q.poly,poly)||apart(poly,q.poly))return [poly];
 let inside=poly;const out:P[][]=[];
 const cuts=q.poly.map((a,i)=>(v:P)=>cross(a,q.poly[(i+1)%q.poly.length],v));
 if(!same)cuts.push(diff);
 for(const fn of cuts){
  if(!inside.length)break;
  if(inside.every(v=>fn(v)>=-E))continue;
  if(inside.every(v=>fn(v)<=E)){out.push(inside);inside=[];break;}
  const outside=clip(inside,v=>-fn(v));if(outside.length)out.push(outside);
  inside=clip(inside,fn);
 }
 return out;
}
export function rawSectionGeometry(s:RoofSection):V[]{
 return faces(s).flatMap(f=>triangulate(f));
}
function triangulate(f:Face):V[]{
 const out:V[]=[];for(let i=1;i+1<f.poly.length;i++)if(Math.abs(cross(f.poly[0],f.poly[i],f.poly[i+1]))>E*E)out.push(...[f.poly[0],f.poly[i],f.poly[i+1]].map(v=>v3(f.plane,v)));return out;
}
export function roofMeshArea(v:readonly V[]):number{
 let n=0;for(let i=0;i+2<v.length;i+=3){const [a,b,c]=v.slice(i,i+3),u=b.map((x,j)=>x-a[j]),w=c.map((x,j)=>x-a[j]);n+=Math.hypot(u[1]*w[2]-u[2]*w[1],u[2]*w[0]-u[0]*w[2],u[0]*w[1]-u[1]*w[0])/2;}return n;
}
export type RoofJoin={kind:"valley"|"ridge"|"seam"|"fascia"|"bargeboard"|"step";a:V;b:V;owner:string;lower?:[V,V];outward?:P;drains?:boolean};
export type RoofUnion={meshes:{id:string;vertices:V[]}[];joins:RoofJoin[];areaM2:number};
/** Roofs of different layers pass over one another, as a high roof does over the wall a lower one butts against. */
export function intersectRoofSections(sections:readonly RoofSection[]):RoofUnion|null{
 const layers=[...new Set(sections.map(s=>s.layer??0))];
 if(layers.length<2)return joinOneLayer(sections);
 const parts=layers.map(l=>joinOneLayer(sections.filter(s=>(s.layer??0)===l)));
 if(parts.some(p=>!p))return null;
 const all=parts as RoofUnion[],inner=(j:RoofJoin,own:number)=>{
  // an edge tucked in under the roof above has no fascia or gutter of its own
  if(j.kind!=="fascia"&&j.kind!=="bargeboard")return false;
  const at:P=[(j.a[0]+j.b[0])/2,(j.a[2]+j.b[2])/2],y=(j.a[1]+j.b[1])/2;
  return all.some((u,k)=>k!==own&&u.meshes.some(m=>{for(let i=0;i+2<m.vertices.length;i+=3){
   const [a,b,c]=m.vertices.slice(i,i+3),A:P=[a[0],a[2]],B:P=[b[0],b[2]],C:P=[c[0],c[2]],f=cross(A,B,C);
   const q=cross(A,B,at)/f,r=cross(B,C,at)/f,s=cross(C,A,at)/f;
   if(q>=-.001&&r>=-.001&&s>=-.001&&a[1]*r+b[1]*s+c[1]*q>y+.1)return true;}
   return false;}));
 };
 return {meshes:all.flatMap(u=>u.meshes),joins:all.flatMap((u,k)=>u.joins.filter(j=>!inner(j,k))),areaM2:all.reduce((n,u)=>n+u.areaM2,0)};
}
function joinOneLayer(sections:readonly RoofSection[]):RoofUnion|null{
 const source=sections.flatMap(faces),visible:Face[]=[];
 for(const p of source){
  let cells=[p.poly];
  for(const q of source){if(q.id===p.id)continue;cells=cells.flatMap(poly=>subtract(poly,q,p));if(cells.length>512)return null;}
  visible.push(...cells.map(poly=>({...p,poly})));if(visible.length>2048)return null;
 }
 const groups=new Map<string,V[]>();for(const f of visible){const v=groups.get(f.id)??[];v.push(...triangulate(f));groups.set(f.id,v);}
 const meshes=[...groups].map(([id,vertices])=>({id,vertices}));
 // Split edges at all collinear vertices. This removes artificial internal
 // triangulation/partition edges and supports unequal-length seam segments.
 const edges=visible.flatMap(f=>f.poly.map((a,i)=>({f,a,b:f.poly[(i+1)%f.poly.length]}))).filter(e=>Math.hypot(e.a[0]-e.b[0],e.a[1]-e.b[1])>E);
 if(edges.length>8192)return null;
 const bins=new Map<string,{f:Face;a:V;b:V}[]>();
 const planBins=new Map<string,{f:Face;a:V;b:V}[]>();
 const key=(v:V)=>v.map(n=>Math.round(n*1e6)).join(",");
 for(const e of edges){
  const dx=e.b[0]-e.a[0],dz=e.b[1]-e.a[1],l=dx*dx+dz*dz,ts=[0,1];
  for(const other of edges)for(const p of [other.a,other.b]){const t=((p[0]-e.a[0])*dx+(p[1]-e.a[1])*dz)/l;if(t>E&&t<1-E&&Math.abs(cross(e.a,e.b,p))<E*Math.sqrt(l))ts.push(t);}
  ts.sort((a,b)=>a-b);
  for(let i=1;i<ts.length;i++){if(ts[i]-ts[i-1]<E)continue;const at=(t:number):V=>v3(e.f.plane,[e.a[0]+t*dx,e.a[1]+t*dz]);const a=at(ts[i-1]),b=at(ts[i]),k=[key(a),key(b)].sort().join("|");const list=bins.get(k)??[];list.push({f:e.f,a,b});bins.set(k,list);const pk=[a,b].map(v=>[v[0],v[2]].map(n=>Math.round(n*1e6)).join(",")).sort().join("|");const pl=planBins.get(pk)??[];pl.push({f:e.f,a,b});planBins.set(pk,pl);}
 }
 const joins:RoofJoin[]=[];
 const stepped=new Set<string>();
 const edgeKey=(a:V,b:V)=>[key(a),key(b)].sort().join("|");
 for(const es of planBins.values()){
  if(es.length!==2)continue;
  const [p,q]=es;if(p.f.id===q.f.id)continue;
  const samePlan=(a:V,b:V)=>Math.hypot(a[0]-b[0],a[2]-b[2])<E;
  const qv=samePlan(p.a,q.a)?[q.a,q.b] as [V,V]:[q.b,q.a] as [V,V];
  const da=p.a[1]-qv[0][1],db=p.b[1]-qv[1][1];
  if(Math.max(Math.abs(da),Math.abs(db))<E)continue;
  if(Math.max(Math.abs(da),Math.abs(db))<.04){ // slopes traced off a plan meet to within a few centimetres
   const side=(v:typeof p)=>{const dx=v.b[0]-v.a[0],dz=v.b[2]-v.a[2],l=Math.hypot(dx,dz);return (-dz*v.f.plane.a+dx*v.f.plane.b)/l;},u=side(p),v=side(q);
   joins.push({kind:u>E&&v>E?"valley":u< -E&&v< -E?"ridge":"seam",a:p.a,b:p.b,owner:p.f.id});
   stepped.add(edgeKey(p.a,p.b));stepped.add(edgeKey(q.a,q.b));continue;
  }
  if(da*db< -E*E)continue;
  const high=da+db>0;
  joins.push({kind:"step",a:high?p.a:qv[0],b:high?p.b:qv[1],lower:high?qv:[p.a,p.b],owner:high?p.f.id:q.f.id});
  stepped.add(edgeKey(p.a,p.b));stepped.add(edgeKey(q.a,q.b));
 }
 for(const es of bins.values()){
  const e=es[0],owner=e.f.id;
  if(es.length===1){if(stepped.has(edgeKey(e.a,e.b)))continue;const dx=e.b[0]-e.a[0],dz=e.b[2]-e.a[2],l=Math.hypot(dx,dz),outward:P=[dz/l,-dx/l];const level=Math.abs(e.a[1]-e.b[1])<E;joins.push({kind:level?"fascia":"bargeboard",a:e.a,b:e.b,owner,outward,drains:level&&(e.f.plane.a*outward[0]+e.f.plane.b*outward[1]<=E)});continue;}
  const q=es.find(v=>Math.abs(v.f.plane.a-e.f.plane.a)>E||Math.abs(v.f.plane.b-e.f.plane.b)>E);
  if(!q)continue;
  // Convex polygons are CCW. The left normal points into each roof face.
  const slope=(v:typeof e)=>{const dx=v.b[0]-v.a[0],dz=v.b[2]-v.a[2],l=Math.hypot(dx,dz);return (-dz*v.f.plane.a+dx*v.f.plane.b)/l;};
  const u=slope(e),v=slope(q);
  joins.push({kind:u>E&&v>E?"valley":u< -E&&v< -E?"ridge":"seam",a:e.a,b:e.b,owner});
 }
 return {meshes,joins,areaM2:meshes.reduce((n,m)=>n+roofMeshArea(m.vertices),0)};
}
/** Nominal flashing and fascia directly follow the resolved seam endpoints.
 * No claimed drainage sizing or structural design. */
export function roofJoinTrim(join:RoofJoin,fasciaDepth:number):V[]{
 const {a,b,kind}=join;
 if(kind==="fascia"||kind==="bargeboard"){const c:V=[b[0],b[1]-fasciaDepth,b[2]],d:V=[a[0],a[1]-fasciaDepth,a[2]];return [a,b,c,a,c,d];}
 if(kind==="seam")return [];
 if(kind==="step"&&join.lower){const [c,d]=join.lower;return [a,b,d,a,d,c];}
 const dx=b[0]-a[0],dz=b[2]-a[2],l=Math.hypot(dx,dz);if(l<E)return [];
 const w=.12,off=(p:V,s:number):V=>[p[0]-s*dz/l*w,p[1]+.02,p[2]+s*dx/l*w];
 const A=off(a,-1),B=off(b,-1),C=off(b,1),D=off(a,1);
 return [A,B,C,A,C,D];
}

/** Open trough profiles with shared mitered corner cross sections.
 * Only actual draining perimeter edges participate; no hydraulic design. */
export function roofGutterMeshes(joins:readonly RoofJoin[],width:number,depth:number):V[]{
 if(!Number.isFinite(width)||!Number.isFinite(depth)||width<=0||depth<=0)return [];
 const runs=joins.filter(j=>j.drains&&j.outward&&j.kind==="fascia"),out:V[]=[];
 const same=(a:V,b:V)=>Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2])<1e-6;
 const profile=[[.015,0],[width,0],[width,-depth],[.015,-depth]];
 const ring=(run:RoofJoin,p:V,other?:RoofJoin):V[]=>{
  const [nx,nz]=run.outward!;
  return profile.map(([w,h])=>{
   let x=w*nx,z=w*nz;
   if(other){const [mx,mz]=other.outward!,dot=nx*mx+nz*mz,den=1-dot*dot;
    if(den>1e-8){const a=w*(1-dot)/den;x=a*(nx+mx);z=a*(nz+mz);if(Math.hypot(x,z)>4*w){x=w*nx;z=w*nz;}}
   }
   return [p[0]+x,p[1]+h,p[2]+z] as V;
  });
 };
 const quad=(a:V,b:V,c:V,d:V)=>out.push(a,b,c,a,c,d);
 for(const run of runs){
  const before=runs.filter(r=>r!==run&&same(r.b,run.a)),after=runs.filter(r=>r!==run&&same(r.a,run.b));
  const a=ring(run,run.a,before.length===1?before[0]:undefined),b=ring(run,run.b,after.length===1?after[0]:undefined);
  for(const [i,j] of [[0,3],[3,2],[2,1]])quad(a[i],b[i],b[j],a[j]);
  if(before.length!==1)quad(a[0],a[1],a[2],a[3]);
  if(after.length!==1)quad(b[3],b[2],b[1],b[0]);
 }
 return out;
}
