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
 const planes:Plane[]=s.kind==="flat"?[{a:0,b:0,c:s.y}]:s.kind==="skillion"?[s.ridge==="x"?{a:0,b:k,c:s.y-k*z}:{a:k,b:0,c:s.y-k*x}]:[
  ...(s.kind==="hip"||s.ridge==="z"?[{a:k,b:0,c:s.y-k*x},{a:-k,b:0,c:s.y+k*(x+w)}]:[]),
  ...(s.kind==="hip"||s.ridge==="x"?[{a:0,b:k,c:s.y-k*z},{a:0,b:-k,c:s.y+k*(z+d)}]:[])
 ];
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
export type RoofJoin={kind:"valley"|"ridge"|"seam"|"fascia"|"bargeboard";a:V;b:V;owner:string};
export type RoofUnion={meshes:{id:string;vertices:V[]}[];joins:RoofJoin[];areaM2:number};
export function intersectRoofSections(sections:readonly RoofSection[]):RoofUnion|null{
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
 const key=(v:V)=>v.map(n=>Math.round(n*1e6)).join(",");
 for(const e of edges){
  const dx=e.b[0]-e.a[0],dz=e.b[1]-e.a[1],l=dx*dx+dz*dz,ts=[0,1];
  for(const other of edges)for(const p of [other.a,other.b]){const t=((p[0]-e.a[0])*dx+(p[1]-e.a[1])*dz)/l;if(t>E&&t<1-E&&Math.abs(cross(e.a,e.b,p))<E*Math.sqrt(l))ts.push(t);}
  ts.sort((a,b)=>a-b);
  for(let i=1;i<ts.length;i++){if(ts[i]-ts[i-1]<E)continue;const at=(t:number):V=>v3(e.f.plane,[e.a[0]+t*dx,e.a[1]+t*dz]);const a=at(ts[i-1]),b=at(ts[i]),k=[key(a),key(b)].sort().join("|");const list=bins.get(k)??[];list.push({f:e.f,a,b});bins.set(k,list);}
 }
 const joins:RoofJoin[]=[];
 for(const es of bins.values()){
  const e=es[0],owner=e.f.id;
  if(es.length===1){joins.push({kind:Math.abs(e.a[1]-e.b[1])<E?"fascia":"bargeboard",a:e.a,b:e.b,owner});continue;}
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
 const dx=b[0]-a[0],dz=b[2]-a[2],l=Math.hypot(dx,dz);if(l<E)return [];
 const w=.12,off=(p:V,s:number):V=>[p[0]-s*dz/l*w,p[1]+.02,p[2]+s*dx/l*w];
 const A=off(a,-1),B=off(b,-1),C=off(b,1),D=off(a,1);
 return [A,B,C,A,C,D];
}
