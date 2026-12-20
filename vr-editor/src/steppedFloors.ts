import type {CeilingDraft,PlacedWall,PlanPoint} from "./buildPlacement.ts";
import {regionTriangles} from "./floorFinishRegions.ts";
import {roomFloorContains,roomFloorVertices} from "./roomFloorRegions.ts";
import {wallAssembly} from "./wallProfiles.ts";
type Vertex=[number,number,number];
/** A room's floor can stand below the main floor, and the walls round it then start from that lower floor. */
export const MAX_FLOOR_DROP_M=1.5;
export const validFloorDrop=(v:unknown):v is number=>typeof v==="number"&&Number.isFinite(v)&&v>=0&&v<=MAX_FLOOR_DROP_M;
/** Walls measured from the main floor, which is what the roof and the outline of the house are set out from. */
export function wallsFromMainFloor<T extends {heightM:number;endHeightM?:number;floorDropM?:number}>(walls:readonly T[]):T[]{
 return walls.map(w=>w.floorDropM?{...w,heightM:w.heightM-w.floorDropM,...(w.endHeightM!==undefined?{endHeightM:w.endHeightM-w.floorDropM}:{})}:w);
}
function under(w:PlacedWall):PlanPoint[]{
 const len=Math.hypot(w.end[0]-w.start[0],w.end[1]-w.start[1])||1,half=wallAssembly(w.assembly).thicknessMm/2000;
 const dx=(w.end[0]-w.start[0])/len*half,dz=(w.end[1]-w.start[1])/len*half;
 return [[w.start[0]-dx+dz,w.start[1]-dz-dx],[w.end[0]+dx+dz,w.end[1]+dz-dx],[w.end[0]+dx-dz,w.end[1]+dz+dx],[w.start[0]-dx-dz,w.start[1]-dz+dx]];
}
const cross=(a:PlanPoint,b:PlanPoint,p:PlanPoint)=>(b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]);
const area=(p:readonly PlanPoint[])=>p.reduce((s,a,i)=>{const b=p[(i+1)%p.length];return s+a[0]*b[1]-a[1]*b[0];},0)/2;
function clip(p:readonly PlanPoint[],a:PlanPoint,b:PlanPoint,side:number):PlanPoint[]{
 const out:PlanPoint[]=[];
 for(let i=0;i<p.length;i++){const x=p[i],y=p[(i+1)%p.length],u=cross(a,b,x)*side,v=cross(a,b,y)*side;
  if(u>=0)out.push(x);if((u>=0)!==(v>=0)){const t=u/(u-v);out.push([x[0]+(y[0]-x[0])*t,x[1]+(y[1]-x[1])*t]);}}
 return out;
}
/** What is left of some flat triangles with a convex piece taken out of them. */
function without(pieces:PlanPoint[][],hole:PlanPoint[]):PlanPoint[][]{
 const side=Math.sign(area(hole))||1;
 return pieces.flatMap(piece=>{
  let rest=piece;const outside:PlanPoint[][]=[];
  for(let i=0;i<hole.length&&rest.length>=3;i++){
   const a=hole[i],b=hole[(i+1)%hole.length],cut=clip(rest,a,b,-side);
   if(cut.length>=3&&Math.abs(area(cut))>1e-7)outside.push(cut);rest=clip(rest,a,b,side);
  }
  return rest.length>=3&&Math.abs(area(rest))>1e-7?outside:[piece];
 });
}
/** The slab with each lower floor set down into it: its own floor and underside, and the step up to the main floor round it. */
export function steppedSlab(floor:readonly Vertex[],walls:readonly PlacedWall[],rooms:readonly CeilingDraft[]):Vertex[]{
 const low=rooms.filter(c=>c.floorDropM&&c.polygon);if(!low.length)return [...floor];
 const drop=walls.filter(w=>w.floorDropM),bottom=Math.min(...floor.map(v=>v[1]));
 const holes:{triangle:PlanPoint[];dropM:number}[]=[];
 const take=(polygon:PlanPoint[],dropM:number)=>{const t=regionTriangles(polygon);for(let i=0;i+2<t.length;i+=3)holes.push({triangle:t.slice(i,i+3).map(v=>[v[0],v[2]] as PlanPoint),dropM});};
 for(const c of low)take(c.polygon!,c.floorDropM!);
 for(const w of drop)take(under(w),w.floorDropM!);
 const out:Vertex[]=[],edges=new Set<string>(),lowest=lowestFloorDrop(low);
 const flat=(p:PlanPoint[],y:number)=>{for(let j=1;j+1<p.length;j++)out.push(...[p[0],p[j],p[j+1]].map(v=>[v[0],y,v[1]] as Vertex));};
 for(let i=0;i+2<floor.length;i+=3){
  const t=floor.slice(i,i+3),y=t[0][1];
  if(t.some(v=>Math.abs(v[1]-y)>1e-9)){
   // the edge of the slab: down to the ground as the base of the house, or down to the lower floor where the wall over it is
   const ends=[...new Map(t.map(v=>[v[0].toFixed(6)+","+v[2].toFixed(6),[v[0],v[2]] as PlanPoint])).values()];
   if(ends.length!==2)continue;
   const name=ends.map(p=>p.map(v=>v.toFixed(5)).join()).sort().join(";");if(edges.has(name))continue;edges.add(name);
   const [a,b]=ends,n=Math.max(1,Math.ceil(Math.hypot(b[0]-a[0],b[1]-a[1])/.1)),at=(k:number):PlanPoint=>[a[0]+(b[0]-a[0])*k/n,a[1]+(b[1]-a[1])*k/n];
   const dropOf=(k:number)=>{const p=at(k+.5),w=drop.find(w=>roomFloorContains({start:w.start,end:w.end,polygon:under(w)} as CeilingDraft,p[0],p[1]));return w?.floorDropM??0;};
   for(let k=0,from=0,here=dropOf(0);k<n;k++){
    const next=k+1<n?dropOf(k+1):-1;if(next===here)continue;
    const p=at(from),q=at(k+1),hi=.002-here,lo=bottom-lowest;
    out.push([p[0],hi,p[1]],[q[0],hi,q[1]],[q[0],lo,q[1]],[p[0],hi,p[1]],[q[0],lo,q[1]],[p[0],lo,p[1]]);from=k+1;here=next;
   }
   continue;
  }
  let pieces=[t.map(v=>[v[0],v[2]] as PlanPoint)];
  for(const h of holes)pieces=without(pieces,h.triangle);
  for(const p of pieces)flat(p,y);
 }
 for(const h of holes){flat(h.triangle,.002-h.dropM);flat(h.triangle,bottom-h.dropM);}
 for(const c of low){                                        // no step where the wall there goes down with the floor
  const ring=c.polygon!,y=.002-c.floorDropM!,spin=Math.sign(area(ring))||1;
  for(let i=0;i<ring.length;i++){
   const a=ring[i],b=ring[(i+1)%ring.length],len=Math.hypot(b[0]-a[0],b[1]-a[1]),n=Math.max(1,Math.ceil(len/.1));
   const at=(t:number):PlanPoint=>[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t];
   const nx=(b[1]-a[1])/(len||1)*spin,nz=-(b[0]-a[0])/(len||1)*spin;
   const open=(t:number)=>{const p=at(t);return [.06,.15].some(r=>{const q:PlanPoint=[p[0]+nx*r,p[1]+nz*r];
    return drop.some(w=>roomFloorContains({start:w.start,end:w.end,polygon:under(w)} as CeilingDraft,q[0],q[1]))||low.some(o=>o!==c&&o.floorDropM!>=c.floorDropM!&&roomFloorContains(o,q[0],q[1]));});};
   let from=-1;
   for(let k=0;k<=n;k++){
    const step=k<n&&!open((k+.5)/n);
    if(step&&from<0)from=k;
    if(!step&&from>=0){const p=at(from/n),q=at(k/n);out.push([p[0],.002,p[1]],[q[0],.002,q[1]],[q[0],y,q[1]],[p[0],.002,p[1]],[q[0],y,q[1]],[p[0],y,p[1]]);from=-1;}
   }
  }
 }
 return out;
}
/** How far the lowest floor of the house is below its main one: the ground round the house is set out from there. */
export function lowestFloorDrop(rooms:readonly CeilingDraft[]):number{return Math.max(0,...rooms.map(c=>c.floorDropM??0));}
/** A room's own floor area at its own height. */
export function roomFloorAtItsHeight(top:readonly Vertex[],c:CeilingDraft):Vertex[]{
 return c.floorDropM&&c.polygon?roomFloorVertices(regionTriangles(c.polygon),c):roomFloorVertices(top,c);
}
