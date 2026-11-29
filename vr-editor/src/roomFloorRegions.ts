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
export function roomFloorContains(c:FloorRegion,x:number,z:number){const p=polygon(c),side=Math.sign(signedArea(p));return p.every((a,i)=>cross(a,p[(i+1)%p.length],[x,z])*side>=-EPS);}
export function roomFloorCentre(c:FloorRegion):PlanPoint{const p=polygon(c);return [p.reduce((s,v)=>s+v[0],0)/p.length,p.reduce((s,v)=>s+v[1],0)/p.length];}
/** Convex design polygons clipped against actual slab triangles. */
export function roomFloorVertices(top:readonly Vertex[],c:FloorRegion):Vertex[]{
 const out:Vertex[]=[],boundary=polygon(c),side=Math.sign(signedArea(boundary));
 for(let i=0;i+2<top.length;i+=3){let p=top.slice(i,i+3).map(v=>[v[0],v[2]] as PlanPoint);for(let j=0;j<boundary.length&&p.length;j++)p=clip(p,boundary[j],boundary[(j+1)%boundary.length],side);
 for(let j=1;j+1<p.length;j++)if(Math.abs(cross(p[0],p[j],p[j+1]))>EPS)out.push(...[p[0],p[j],p[j+1]].map(v=>[v[0],.006,v[1]] as Vertex));}
 return out;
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
 return regions;
}
