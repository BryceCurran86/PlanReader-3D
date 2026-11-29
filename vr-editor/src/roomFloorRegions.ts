import type {CeilingDraft,WallVisual} from "./buildPlacement.ts";
type Vertex=[number,number,number];
export const roomFloorHostId=(id:string)=>"draft-room-floor:"+id;
export function roomFloorContains(c:CeilingDraft,x:number,z:number){
 return x>=Math.min(c.start[0],c.end[0])&&x<=Math.max(c.start[0],c.end[0])&&z>=Math.min(c.start[1],c.end[1])&&z<=Math.max(c.start[1],c.end[1]);
}
/** Explicit local room/ceiling regions, clipped to actual slab triangles.
 * This is design geometry, not inferred source room or measurement authority. */
export function roomFloorVertices(top:readonly Vertex[],c:CeilingDraft):Vertex[]{
 const out:Vertex[]=[];
 const limits:[0|2,number,boolean][]=[[0,Math.min(c.start[0],c.end[0]),true],[0,Math.max(c.start[0],c.end[0]),false],[2,Math.min(c.start[1],c.end[1]),true],[2,Math.max(c.start[1],c.end[1]),false]];
 for(let i=0;i+2<top.length;i+=3){
  let poly=top.slice(i,i+3).map(v=>[v[0],.006,v[2]] as Vertex);
  for(const [axis,bound,lower] of limits){
   const next:Vertex[]=[];
   const inside=(p:Vertex)=>lower?p[axis]>=bound:p[axis]<=bound;
   for(let j=0;j<poly.length;j++){
    const a=poly[j],b=poly[(j+1)%poly.length],ia=inside(a),ib=inside(b);
    if(ia)next.push(a);
    if(ia!==ib){const t=(bound-a[axis])/(b[axis]-a[axis]);next.push([a[0]+t*(b[0]-a[0]),.006,a[2]+t*(b[2]-a[2])]);}
   }
   poly=next;
  }
  for(let j=1;j+1<poly.length;j++){
   const [a,b,d]=[poly[0],poly[j],poly[j+1]];
   if(Math.abs((b[0]-a[0])*(d[2]-a[2])-(b[2]-a[2])*(d[0]-a[0]))>1e-9)out.push(a,b,d);
  }
 }
 return out;
}

/** Split explicit rectangular design regions only where a continuous wall
 * spans the entire region. Partial walls never invent a closed room.
 * Stable wall IDs and side suffixes survive partition movement. */
export function subdivideFloorRegions(ceilings:readonly CeilingDraft[],walls:readonly WallVisual[]):CeilingDraft[]{
 let regions=[...ceilings];
 const ordered=[...walls].sort((a,b)=>a.proposalId.localeCompare(b.proposalId));
 for(const wall of ordered){
  const [a,b]=[wall.start,wall.end],eps=.001;
  const vertical=Math.abs(a[0]-b[0])<eps,horizontal=Math.abs(a[1]-b[1])<eps;
  if(!vertical&&!horizontal)continue;
  regions=regions.flatMap(c=>{
   if(c.levelId!==wall.levelId||c.scopeKey!==wall.scopeKey)return [c];
   const x0=Math.min(c.start[0],c.end[0]),x1=Math.max(c.start[0],c.end[0]),z0=Math.min(c.start[1],c.end[1]),z1=Math.max(c.start[1],c.end[1]);
   const x=(a[0]+b[0])/2,z=(a[1]+b[1])/2;
   const split=vertical&&x>x0+.05&&x<x1-.05&&Math.min(a[1],b[1])<=z0+eps&&Math.max(a[1],b[1])>=z1-eps?"x":horizontal&&z>z0+.05&&z<z1-.05&&Math.min(a[0],b[0])<=x0+eps&&Math.max(a[0],b[0])>=x1-eps?"z":null;
   if(!split)return [c];
   const id=c.proposalId+"|"+wall.proposalId;
   return [{...c,proposalId:id+"|0",start:[x0,z0],end:split==="x"?[x,z1]:[x1,z]},{...c,proposalId:id+"|1",start:split==="x"?[x,z0]:[x0,z],end:[x1,z1]}] as CeilingDraft[];
  });
  if(regions.length>256)return [...ceilings];
 }
 return regions;
}
