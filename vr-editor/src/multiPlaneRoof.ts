/** Local concept roof: exact piecewise-planar upper envelope of intersecting hip wings.
 * Orthogonal closed footprints only. No structural design or source authority. */
import type {PlanPoint} from "./buildPlacement.ts";
import type {RoofOptions} from "./roofPresentation.ts";
type V=[number,number,number];
type P=PlanPoint;
type Side="west"|"east"|"north"|"south";
type Plane={id:string;x:number;z:number;h:number;pitch:number};
type Rect={x0:number;x1:number;z0:number;z1:number};
type Patch={plane:Plane;polygon:P[]};
export type MultiRoofFace={id:string;vertices:V[];pitch:number};
export type MultiRoofEdge={kind:"ridge"|"hip"|"valley"|"eave"|"junction";a:V;b:V;faces:string[];inward?:P};
export type MultiRoof={faces:MultiRoofFace[];edges:MultiRoofEdge[];areaM2:number;wingCount:number};
const E=1e-7;
const sides:Side[]=["west","east","north","south"];
const area=(p:P[])=>Math.abs(p.reduce((s,a,i)=>{const b=p[(i+1)%p.length];return s+a[0]*b[1]-a[1]*b[0];},0))/2;
const y=(p:Plane,q:P)=>p.x*q[0]+p.z*q[1]+p.h;
const equal=(a:P,b:P)=>Math.hypot(a[0]-b[0],a[1]-b[1])<E;
const inside=(p:P,ring:P[])=>{let b=false;for(let i=0,j=ring.length-1;i<ring.length;j=i++){const a=ring[i],c=ring[j];if((a[1]>p[1])!==(c[1]>p[1])&&p[0]<(c[0]-a[0])*(p[1]-a[1])/(c[1]-a[1])+a[0])b=!b;}return b;};
function clip(poly:P[],f:(p:P)=>number):P[]{
 const out:P[]=[];
 for(let i=0;i<poly.length;i++){const a=poly[i],b=poly[(i+1)%poly.length],da=f(a),db=f(b);if(da<=E)out.push(a);if((da< -E&&db> E)||(da> E&&db< -E)){const t=da/(da-db);out.push([a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t]);}}
 const clean=out.filter((p,i)=>i===0||!equal(p,out[i-1]));if(clean.length>1&&equal(clean[0],clean[clean.length-1]))clean.pop();return clean.length>=3&&area(clean)>E?clean:[];
}
function centre(p:P[]):P{return [p.reduce((s,v)=>s+v[0],0)/p.length,p.reduce((s,v)=>s+v[1],0)/p.length];}
const vertex=(p:Plane,q:P):V=>[q[0],y(p,q),q[1]];
function planes(r:Rect,index:number,height:number,pitch:number,options?:RoofOptions):Plane[]{
 return sides.map((side,i)=>{const id="roof@"+side+"~"+index,raw=options?.componentDimensions?.[id]?.facePitchDeg,deg=typeof raw==="number"&&raw>=5&&raw<=60?raw:pitch,m=Math.tan(deg*Math.PI/180);return {id,pitch:deg,x:i===0?m:i===1?-m:0,z:i===2?m:i===3?-m:0,h:height+(i===0?-m*r.x0:i===1?m*r.x1:i===2?-m*r.z0:m*r.z1)};});
}
export function buildMultiPlaneRoof(ring:P[],height:number,pitch:number,options?:RoofOptions):MultiRoof|null{
 if(ring.length<4||ring.length>48||ring.some((p,i)=>{const q=ring[(i+1)%ring.length];return Math.abs(p[0]-q[0])>E&&Math.abs(p[1]-q[1])>E;}))return null;
 const xs=[...new Set(ring.map(p=>p[0]))].sort((a,b)=>a-b),zs=[...new Set(ring.map(p=>p[1]))].sort((a,b)=>a-b);
 const nx=xs.length-1,nz=zs.length-1;if(nx*nz>100||nx<1||nz<1)return null;
 const mask=Array.from({length:nx},(_,i)=>Array.from({length:nz},(_,j)=>inside([(xs[i]+xs[i+1])/2,(zs[j]+zs[j+1])/2],ring)));
 const rects:Rect[]=[];
 // Maximal contained rectangles overlap in L/T/cross footprints, giving real valley intersections.
 for(let a=0;a<nx;a++)for(let b=a+1;b<=nx;b++)for(let c=0;c<nz;c++)for(let d=c+1;d<=nz;d++){
  let ok=true;for(let i=a;i<b&&ok;i++)for(let j=c;j<d;j++)if(!mask[i][j]){ok=false;break;}
  if(!ok)continue;
  if(a>0&&mask[a-1].slice(c,d).every(Boolean)||b<nx&&mask[b].slice(c,d).every(Boolean)||c>0&&mask.slice(a,b).every(row=>row[c-1])||d<nz&&mask.slice(a,b).every(row=>row[d]))continue;
  rects.push({x0:xs[a],x1:xs[b],z0:zs[c],z1:zs[d]});
 }
 if(!rects.length||rects.length>8)return null;
 const wings=rects.map((r,i)=>planes(r,i,height,pitch,options));
 const patches:Patch[]=[];
 for(let i=0;i<nx;i++)for(let j=0;j<nz;j++){
  if(!mask[i][j])continue;
  const cell:P[]=[[xs[i],zs[j]],[xs[i+1],zs[j]],[xs[i+1],zs[j+1]],[xs[i],zs[j+1]]];
  const m=centre(cell),active=wings.filter((_,k)=>{const r=rects[k];return m[0]>r.x0&&m[0]<r.x1&&m[1]>r.z0&&m[1]<r.z1;});
  if(!active.length)return null;
  // First partition by each wing's lowest plane; then partition by highest wing.
  let pieces:{polygon:P[];choices:Plane[]}[]=[{polygon:cell,choices:[]}];
  for(const wing of active){
   const next:typeof pieces=[];
   for(const piece of pieces)for(const p of wing){let poly=piece.polygon;for(const q of wing)if(q!==p)poly=clip(poly,v=>y(p,v)-y(q,v));if(poly.length)next.push({polygon:poly,choices:[...piece.choices,p]});}
   pieces=next;if(pieces.length>1200)return null;
  }
  for(const piece of pieces)for(const [k,p] of piece.choices.entries()){
   let poly=piece.polygon;
   for(const [l,q] of piece.choices.entries())if(q!==p){
    if(Math.abs(p.x-q.x)+Math.abs(p.z-q.z)+Math.abs(p.h-q.h)<E){if(l<k){poly=[];break;}continue;}
    poly=clip(poly,v=>y(q,v)-y(p,v));
   }
   if(poly.length)patches.push({plane:p,polygon:poly});
  }
  if(patches.length>2400)return null;
 }
 const covered=patches.reduce((n,p)=>n+area(p.polygon),0);
 if(Math.abs(covered-area(ring))>Math.max(E,area(ring)*1e-7))return null;
 const faces=new Map<string,MultiRoofFace>();let areaM2=0;
 for(const p of patches){let f=faces.get(p.plane.id);if(!f){f={id:p.plane.id,vertices:[],pitch:p.plane.pitch};faces.set(f.id,f);}
  for(let i=1;i+1<p.polygon.length;i++){const a=p.polygon[0],b=p.polygon[i],c=p.polygon[i+1];if(area([a,b,c])<E)continue;f.vertices.push(vertex(p.plane,a),vertex(p.plane,b),vertex(p.plane,c));}
  areaM2+=area(p.polygon)/Math.cos(p.plane.pitch*Math.PI/180);
 }
 // Split collinear patch edges at every intervening vertex, including T junctions.
 const all=patches.flatMap(p=>p.polygon);
 const uses=new Map<string,{a:P;b:P;plane:Plane;inside:P}[]>();
 const key=(p:P)=>p.map(v=>Math.round(v*1e6)).join(",");
 for(const p of patches)for(let i=0;i<p.polygon.length;i++){
  const a=p.polygon[i],b=p.polygon[(i+1)%p.polygon.length],dx=b[0]-a[0],dz=b[1]-a[1],l2=dx*dx+dz*dz;if(l2<E*E)continue;
  const ts=[0,1];for(const v of all){const t=((v[0]-a[0])*dx+(v[1]-a[1])*dz)/l2;if(t>E&&t<1-E&&Math.abs((v[0]-a[0])*dz-(v[1]-a[1])*dx)<E*Math.sqrt(l2))ts.push(t);}
  ts.sort((x,z)=>x-z);const unique=ts.filter((t,k)=>k===0||t-ts[k-1]>E);
  for(let k=0;k+1<unique.length;k++){const at=(t:number):P=>[a[0]+dx*t,a[1]+dz*t];let u=at(unique[k]),v=at(unique[k+1]);if(key(u)===key(v))continue;if(key(u)>key(v))[u,v]=[v,u];const id=key(u)+"/"+key(v),list=uses.get(id)??[];list.push({a:u,b:v,plane:p.plane,inside:centre(p.polygon)});uses.set(id,list);}
 }
 const edges:MultiRoofEdge[]=[];
 for(const list of uses.values()){
  const a=list[0];if(list.length>2)return null;
  const b=list[1],va=vertex(a.plane,a.a),vb=vertex(a.plane,a.b),dx=a.b[0]-a.a[0],dz=a.b[1]-a.a[1],l=Math.hypot(dx,dz);
  const normal=(r:typeof a):P=>{const sign=Math.sign(dx*(r.inside[1]-a.a[1])-dz*(r.inside[0]-a.a[0]));return [-dz/l*sign,dx/l*sign];};
  const n=normal(a);
  if(!b){edges.push({kind:"eave",a:va,b:vb,faces:[a.plane.id],inward:n});continue;}
  if(Math.abs(y(a.plane,a.a)-y(b.plane,a.a))>1e-5||Math.abs(y(a.plane,a.b)-y(b.plane,a.b))>1e-5)return null;
  if(Math.hypot(a.plane.x-b.plane.x,a.plane.z-b.plane.z)<E)continue;
  const m=normal(b),sa=a.plane.x*n[0]+a.plane.z*n[1],sb=b.plane.x*m[0]+b.plane.z*m[1];
  const kind=sa>E&&sb>E?"valley":sa< -E&&sb< -E?(Math.abs(va[1]-vb[1])<E?"ridge":"hip"):"junction";
  edges.push({kind,a:va,b:vb,faces:[a.plane.id,b.plane.id]});
 }
 return {faces:[...faces.values()],edges,areaM2,wingCount:rects.length};
}
