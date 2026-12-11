import {wallAssembly} from "./wallProfiles.ts";
import {openingFits,planLength} from "./buildPlacement.ts";
import {ShapeUtils,Vector2} from "three";
import type {CeilingDraft,WallVisual,PlanPoint} from "./buildPlacement.ts";
type Vertex=[number,number,number];
export type FloorRegion=CeilingDraft&{polygon?:PlanPoint[]};
export const roomFloorHostId=(id:string)=>"draft-room-floor:"+id;
const EPS=1e-7;
function polygon(c:FloorRegion):PlanPoint[]{const x0=Math.min(c.start[0],c.end[0]),x1=Math.max(c.start[0],c.end[0]),z0=Math.min(c.start[1],c.end[1]),z1=Math.max(c.start[1],c.end[1]);return c.polygon??[[x0,z0],[x1,z0],[x1,z1],[x0,z1]];}
const cross=(a:PlanPoint,b:PlanPoint,p:PlanPoint)=>(b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]);
function signedArea(p:readonly PlanPoint[]){return p.reduce((sum,a,i)=>{const b=p[(i+1)%p.length];return sum+a[0]*b[1]-a[1]*b[0];},0)/2;}
function clip(p:readonly PlanPoint[],a:PlanPoint,b:PlanPoint,side:number):PlanPoint[]{
 const out:PlanPoint[]=[];for(let i=0;i<p.length;i++){const x=p[i],y=p[(i+1)%p.length],u=cross(a,b,x)*side,v=cross(a,b,y)*side,ix=u>=-EPS,iy=v>=-EPS;if(ix)out.push(x);if(ix!==iy){const t=u/(u-v);out.push([x[0]+(y[0]-x[0])*t,x[1]+(y[1]-x[1])*t]);}}
 return out.filter((x,i)=>Math.hypot(x[0]-out[(i+out.length-1)%out.length][0],x[1]-out[(i+out.length-1)%out.length][1])>EPS);
}
function triangles(p:PlanPoint[]):PlanPoint[][]{
 return ShapeUtils.triangulateShape(p.map(v=>new Vector2(...v)),[]).map(t=>t.map(i=>p[i]));
}
export function roomFloorContains(c:FloorRegion,x:number,z:number){
 const p=polygon(c),q:PlanPoint=[x,z];let inside=false;
 for(let i=0,j=p.length-1;i<p.length;j=i++){const a=p[j],b=p[i];if(Math.abs(cross(a,b,q))<=EPS&&x>=Math.min(a[0],b[0])-EPS&&x<=Math.max(a[0],b[0])+EPS&&z>=Math.min(a[1],b[1])-EPS&&z<=Math.max(a[1],b[1])+EPS)return true;if((a[1]>z)!==(b[1]>z)&&x<(b[0]-a[0])*(z-a[1])/(b[1]-a[1])+a[0])inside=!inside;}
 return inside;
}
export function roomFloorCentre(c:FloorRegion):PlanPoint{
 const p=polygon(c),t=triangles(p).sort((a,b)=>Math.abs(signedArea(b))-Math.abs(signedArea(a)))[0]??p;return [t.reduce((s,v)=>s+v[0],0)/t.length,t.reduce((s,v)=>s+v[1],0)/t.length];
}
export function roomFloorVertices(top:readonly Vertex[],c:FloorRegion):Vertex[]{
 const out:Vertex[]=[];
 for(const boundary of triangles(polygon(c))){const side=Math.sign(signedArea(boundary));
 for(let i=0;i+2<top.length;i+=3){let p=top.slice(i,i+3).map(v=>[v[0],v[2]] as PlanPoint);for(let j=0;j<boundary.length&&p.length;j++)p=clip(p,boundary[j],boundary[(j+1)%boundary.length],side);
 for(let j=1;j+1<p.length;j++)if(Math.abs(cross(p[0],p[j],p[j+1]))>EPS)out.push(...[p[0],p[j],p[j+1]].map(v=>[v[0],.006,v[1]] as Vertex));}}
 return out;
}
/** Node finite segments at crossings and T junctions. Walk planar half-edges
 * to recover bounded faces. Refuse disconnected rings/holes or area loss. */
function connectedFaces(c:FloorRegion,walls:readonly WallVisual[]):FloorRegion[]{
 const boundary=polygon(c),segments:{a:PlanPoint;b:PlanPoint;id:string;ts:number[]}[]=boundary.map((a,i)=>({a,b:boundary[(i+1)%boundary.length],id:"boundary:"+i,ts:[0,1]}));
 for(const w of walls){if(w.scopeKey!==c.scopeKey||w.levelId!==c.levelId)continue;if(Math.hypot(w.end[0]-w.start[0],w.end[1]-w.start[1])<.05)continue;segments.push({a:w.start,b:w.end,id:w.proposalId,ts:[0,1]});}
 if(segments.length>300)return [c];
 const project=(p:PlanPoint,s:typeof segments[number])=>{const dx=s.b[0]-s.a[0],dz=s.b[1]-s.a[1];return ((p[0]-s.a[0])*dx+(p[1]-s.a[1])*dz)/(dx*dx+dz*dz);};
 const add=(s:typeof segments[number],t:number)=>{if(t>=-EPS&&t<=1+EPS)s.ts.push(Math.max(0,Math.min(1,t)));};
 for(let i=0;i<segments.length;i++)for(let j=i+1;j<segments.length;j++){const s=segments[i],t=segments[j],dx=s.b[0]-s.a[0],dz=s.b[1]-s.a[1],ex=t.b[0]-t.a[0],ez=t.b[1]-t.a[1],det=dx*ez-dz*ex,ax=t.a[0]-s.a[0],az=t.a[1]-s.a[1];
 if(Math.abs(det)>EPS){const u=(ax*ez-az*ex)/det,v=(ax*dz-az*dx)/det;if(u>=-EPS&&u<=1+EPS&&v>=-EPS&&v<=1+EPS){add(s,u);add(t,v);}}
 else if(Math.abs(cross(s.a,s.b,t.a))<EPS){add(s,project(t.a,s));add(s,project(t.b,s));add(t,project(s.a,t));add(t,project(s.b,t));}}
 const nodes=new Map<string,PlanPoint>(),adj=new Map<string,Set<string>>(),edgeIds=new Map<string,Set<string>>();
 const key=(p:PlanPoint)=>p.map(v=>Math.round(v*1e6)).join(",");
 const ek=(a:string,b:string)=>[a,b].sort().join(";");
 for(const s of segments){const ts=[...new Set(s.ts.map(t=>Math.round(t*1e9)/1e9))].sort((a,b)=>a-b);for(let i=1;i<ts.length;i++){const at=(t:number):PlanPoint=>[s.a[0]+(s.b[0]-s.a[0])*t,s.a[1]+(s.b[1]-s.a[1])*t];const a=at(ts[i-1]),b=at(ts[i]);if(!roomFloorContains(c,(a[0]+b[0])/2,(a[1]+b[1])/2))continue;const u=key(a),v=key(b);if(u===v)continue;nodes.set(u,a);nodes.set(v,b);if(!adj.has(u))adj.set(u,new Set());if(!adj.has(v))adj.set(v,new Set());adj.get(u)!.add(v);adj.get(v)!.add(u);const ids=edgeIds.get(ek(u,v))??new Set();ids.add(s.id);edgeIds.set(ek(u,v),ids);}}
 // Peel dead ends: no wall is fabricated across an unclosed opening.
 const pending=[...adj.keys()].filter(k=>adj.get(k)!.size<2);while(pending.length){const u=pending.pop()!,neighbors=adj.get(u);if(!neighbors||neighbors.size>=2)continue;for(const v of neighbors){adj.get(v)!.delete(u);if(adj.get(v)!.size<2)pending.push(v);}adj.delete(u);}
 const root=key(boundary[0]),seen=new Set<string>(),queue=[root];while(queue.length){const u=queue.pop()!;if(seen.has(u)||!adj.has(u))continue;seen.add(u);queue.push(...adj.get(u)!);}if(seen.size!==adj.size)return [c];
 const order=new Map([...adj].map(([u,ns])=>{const p=nodes.get(u)!;return [u,[...ns].sort((a,b)=>Math.atan2(nodes.get(a)![1]-p[1],nodes.get(a)![0]-p[0])-Math.atan2(nodes.get(b)![1]-p[1],nodes.get(b)![0]-p[0]))] as const;}));
 const visited=new Set<string>(),faces:{p:PlanPoint[];ids:string[]}[]=[];
 for(const [u,ns] of order)for(const v of ns){if(visited.has(u+">"+v))continue;let a=u,b=v;const ring:string[]=[],ids=new Set<string>();let closed=false;for(let i=0;i<edgeIds.size*2+2;i++){const directed=a+">"+b;if(visited.has(directed)){closed=a===u&&b===v;break;}visited.add(directed);ring.push(a);for(const id of edgeIds.get(ek(a,b))??[])ids.add(id);const next=order.get(b)!;const k=next.indexOf(a);a=b;b=next[(k+next.length-1)%next.length];}if(!closed)return [c];const p=ring.map(k=>nodes.get(k)!);if(signedArea(p)>.0025){if(new Set(ring).size!==ring.length)return [c];faces.push({p,ids:[...ids].sort()});}}
 if(faces.length<=1||faces.length>256||Math.abs(faces.reduce((n,f)=>n+signedArea(f.p),0)-Math.abs(signedArea(boundary)))>1e-5)return [c];
 return faces.sort((a,b)=>a.ids.join("|").localeCompare(b.ids.join("|"))||roomFloorCentre({...c,polygon:a.p})[0]-roomFloorCentre({...c,polygon:b.p})[0]||roomFloorCentre({...c,polygon:a.p})[1]-roomFloorCentre({...c,polygon:b.p})[1]).map((f,i)=>({...c,proposalId:c.proposalId+"|network|"+i,start:[Math.min(...f.p.map(v=>v[0])),Math.min(...f.p.map(v=>v[1]))],end:[Math.max(...f.p.map(v=>v[0])),Math.max(...f.p.map(v=>v[1]))],polygon:f.p}));
}
/** Split only when a real finite partition spans a complete convex region.
 * Supports diagonal walls; dangling partial partitions do not close rooms. */
export function subdivideFloorRegions(ceilings:readonly CeilingDraft[],walls:readonly WallVisual[]):FloorRegion[]{
 let regions:FloorRegion[]=[...ceilings];
 for(const wall of [...walls].sort((a,b)=>a.proposalId.localeCompare(b.proposalId))){
  let a=wall.start,b=wall.end;if(a[0]>b[0]+EPS||Math.abs(a[0]-b[0])<=EPS&&a[1]>b[1])[a,b]=[b,a];
  const dx=b[0]-a[0],dz=b[1]-a[1],len=Math.hypot(dx,dz);if(len<.05)continue;
  regions=regions.flatMap(c=>{
   if(c.scopeKey!==wall.scopeKey||c.levelId!==wall.levelId)return [c];
   const p=polygon(c),lo=clip(p,a,b,-1),hi=clip(p,a,b,1);
   if(Math.abs(signedArea(lo))<.0025||Math.abs(signedArea(hi))<.0025)return [c];
   const cut=[...lo,...hi].filter(v=>Math.abs(cross(a,b,v))/len<.0001);
   if(cut.length<2||cut.some(v=>{const t=((v[0]-a[0])*dx+(v[1]-a[1])*dz)/len;return t<-.001||t>len+.001;}))return [c];
   // Preserve the existing low-x / low-z suffix convention for axis-aligned walls.
   const pair=Math.abs(dx)<.001?[hi,lo]:[lo,hi];
   if(Math.abs(dz)<.001)pair.reverse();
   const ordered=pair.sort((u,v)=>{const axis=Math.abs(dx)<Math.abs(dz)?0:1;return u.reduce((s,p)=>s+p[axis],0)/u.length-v.reduce((s,p)=>s+p[axis],0)/v.length;});
   return ordered.map((q,i)=>({...c,proposalId:c.proposalId+"|"+wall.proposalId+"|"+i,start:[Math.min(...q.map(v=>v[0])),Math.min(...q.map(v=>v[1]))] as PlanPoint,end:[Math.max(...q.map(v=>v[0])),Math.max(...q.map(v=>v[1]))] as PlanPoint,polygon:q}));
  });
  if(regions.length>256)return [...ceilings];
 }
 return regions.flatMap(c=>connectedFaces(c,walls));
}

/** Remove portions of illustrative finish polygons covered by actual wall
 * bodies. Keep every floor-height opening clear. Work only on triangles and
 * only in the room scope; bounded local subtraction leaves source untouched. */
export function clipImportedFinishAtWalls(vertices:readonly Vertex[],room:FloorRegion,walls:readonly WallVisual[]):Vertex[]{
 if(!vertices.length||!room.polygon)return [...vertices];
 const xs=room.polygon.map(p=>p[0]),zs=room.polygon.map(p=>p[1]);
 const bounds=[Math.min(...xs),Math.min(...zs),Math.max(...xs),Math.max(...zs)];
 const strips:PlanPoint[][]=[];
 for(const w of walls){
  if(w.scopeKey!==room.scopeKey||w.levelId!==room.levelId||!w.assembly?.sourceRole)continue;
  const len=planLength(w.start,w.end);if(!Number.isFinite(len)||len<.05)continue;
  const half=wallAssembly(w.assembly).thicknessMm/2000-.001;
  if(Math.max(w.start[0],w.end[0])+half<bounds[0]||Math.min(w.start[0],w.end[0])-half>bounds[2]||Math.max(w.start[1],w.end[1])+half<bounds[1]||Math.min(w.start[1],w.end[1])-half>bounds[3])continue;
  const dx=(w.end[0]-w.start[0])/len,dz=(w.end[1]-w.start[1])/len;
  const at=(t:number,side:number):PlanPoint=>[w.start[0]+dx*t-dz*half*side,w.start[1]+dz*t+dx*half*side];
  const holes=(w.openings??[]).filter(o=>openingFits(w,o)&&o.sillHeightM<.05).sort((a,b)=>a.offsetM-b.offsetM);
  let cursor=0;
  const add=(a:number,b:number)=>{if(b-a>EPS)strips.push([at(a,-1),at(b,-1),at(b,1),at(a,1)]);};
  for(const o of holes){add(cursor,o.offsetM);cursor=Math.max(cursor,o.offsetM+o.widthM);}add(cursor,len);
 }
 if(!strips.length)return [...vertices];
 let pieces:PlanPoint[][]=[];
 for(let i=0;i+2<vertices.length;i+=3)pieces.push(vertices.slice(i,i+3).map(v=>[v[0],v[2]]));
 for(const strip of strips){
  const side=Math.sign(signedArea(strip));
  const next:PlanPoint[][]=[];
  for(const poly of pieces){
   let remainder=poly;const outside:PlanPoint[][]=[];
   for(let i=0;i<strip.length&&remainder.length>=3;i++){
    const a=strip[i],b=strip[(i+1)%strip.length],out=clip(remainder,a,b,-side);
    if(Math.abs(signedArea(out))>EPS)outside.push(out);
    remainder=clip(remainder,a,b,side);
   }
   // No intersection: retain the original rather than fragmenting it.
   if(Math.abs(signedArea(remainder))<=EPS)next.push(poly);else next.push(...outside);
  }
  if(next.length>4096)return [...vertices];
  pieces=next;
 }
 const out:Vertex[]=[];
 for(const p of pieces)for(let j=1;j+1<p.length;j++)if(Math.abs(cross(p[0],p[j],p[j+1]))>EPS)out.push(...[p[0],p[j],p[j+1]].map(v=>[v[0],.006,v[1]] as Vertex));
 return out;
}
