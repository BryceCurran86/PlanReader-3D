import {validSiteBounds,validFence,DEFAULT_FENCE} from "./siteFence.ts";
import type {FenceSettings,SiteBounds,SitePoint} from "./siteFence.ts";
import {validSlab} from "./independentSlabs.ts";
import type {IndependentSlab} from "./independentSlabs.ts";

/**
 * Visual fence when the drawing supplies no property boundary: a timber fence a fixed offset outside the
 * building footprint and every independent slab, following their actual (irregular) combined outline and
 * re-forming as they are resized. A plan boundary always wins, and so does a boundary the user drew;
 * nothing here becomes survey or quantity evidence.
 */
export const FALLBACK_FENCE_OFFSET_M=3;
export const MIN_FALLBACK_OFFSET_M=.5,MAX_FALLBACK_OFFSET_M=50;
export const FALLBACK_TIMBER_FENCE:FenceSettings={style:"timber",heightM:1.8,color:"#9a7650"};
export type AutoFenceSettings={enabled:boolean;offsetM:number;fence:FenceSettings};
export const DEFAULT_AUTO_FENCE:AutoFenceSettings={enabled:true,offsetM:FALLBACK_FENCE_OFFSET_M,fence:FALLBACK_TIMBER_FENCE};
type Rect={minX:number;maxX:number;minZ:number;maxZ:number};
export type FenceSource="plan"|"user"|"fallback"|"none";
export type ResolvedSiteFence={bounds:SiteBounds|null;fence:FenceSettings;source:FenceSource};
export type SiteFenceInputs={
 /** Boundary currently held for this drawing: the plan's own boundary or one the user drew. */
 stored:SiteBounds|null;
 /** The drawing carries a property boundary; the fallback then never appears, even when it is hidden. */
 planBoundaryAvailable:boolean;
 /** Fence settings stored with a plan or user boundary. */
 fence:FenceSettings|null;
 footprint:Rect|null;
 slabs:readonly IndependentSlab[];
 auto:AutoFenceSettings;
};

export function validFallbackOffset(n:number){return Number.isFinite(n)&&n>=MIN_FALLBACK_OFFSET_M&&n<=MAX_FALLBACK_OFFSET_M;}
export function validAutoFence(a:unknown):a is AutoFenceSettings{
 if(!a||typeof a!=="object")return false;const x=a as AutoFenceSettings;
 return typeof x.enabled==="boolean"&&validFallbackOffset(x.offsetM)&&!!x.fence&&typeof x.fence==="object"&&validFence(x.fence);
}
export function readAutoFence(a:AutoFenceSettings):AutoFenceSettings{return {enabled:a.enabled,offsetM:a.offsetM,fence:{...a.fence,...(a.fence.gates?{gates:a.fence.gates.map(g=>({...g}))}:{})}};}

const r3=(n:number)=>Math.round(n*1000)/1000;
function area(p:readonly SitePoint[]){return p.reduce((s,a,i)=>{const b=p[(i+1)%p.length];return s+a[0]*b[1]-b[0]*a[1];},0)/2;}

/** Outer outline of the union of rectangles (rectilinear, exact). Null when the union is not one connected piece. */
export function rectUnionOutline(rects:readonly Rect[]):SitePoint[]|null{
 const xs=[...new Set(rects.flatMap(r=>[r.minX,r.maxX]))].sort((a,b)=>a-b),zs=[...new Set(rects.flatMap(r=>[r.minZ,r.maxZ]))].sort((a,b)=>a-b);
 const nx=xs.length-1,nz=zs.length-1;if(nx<1||nz<1||nx*nz>250000)return null;
 const filled=new Uint8Array(nx*nz);
 for(const r of rects){const i0=xs.indexOf(r.minX),i1=xs.indexOf(r.maxX),j0=zs.indexOf(r.minZ),j1=zs.indexOf(r.maxZ);for(let i=i0;i<i1;i++)for(let j=j0;j<j1;j++)filled[i*nz+j]=1;}
 const at=(i:number,j:number)=>i>=0&&j>=0&&i<nx&&j<nz&&filled[i*nz+j]===1;
 // Directed boundary edges with the filled cell on the left (counter-clockwise in x/z), keyed by start corner.
 const next=new Map<string,[number,number][]>();const key=(i:number,j:number)=>i+","+j;let count=0;
 const push=(a:[number,number],b:[number,number])=>{const k=key(...a);(next.get(k)??next.set(k,[]).get(k)!).push(b);count++;};
 for(let i=0;i<nx;i++)for(let j=0;j<nz;j++){if(!at(i,j))continue;
  if(!at(i,j-1))push([i,j],[i+1,j]);if(!at(i+1,j))push([i+1,j],[i+1,j+1]);if(!at(i,j+1))push([i+1,j+1],[i,j+1]);if(!at(i-1,j))push([i,j+1],[i,j]);}
 const loops:[number,number][][]=[];let used=0;
 for(const [start,targets] of next){
  while(targets.length){
   const s=start.split(",").map(Number) as [number,number],loop:[number,number][]=[s];let cur=targets.pop()!;used++;
   while(key(...cur)!==start){const t=next.get(key(...cur));if(!t?.length)return null;loop.push(cur);cur=t.pop()!;used++;}
   loops.push(loop);
  }
 }
 if(used!==count)return null;
 const outlines=loops.map(l=>l.map(([i,j])=>[xs[i],zs[j]] as SitePoint)).filter(l=>area(l)>0);
 if(outlines.length!==1)return null;
 // Drop collinear corners.
 const p=outlines[0];
 return p.filter((v,i)=>{const a=p[(i+p.length-1)%p.length],b=p[(i+1)%p.length];return Math.abs((v[0]-a[0])*(b[1]-v[1])-(v[1]-a[1])*(b[0]-v[0]))>1e-9;});
}

/** Convex hull, counter-clockwise; used when the pieces are too far apart to share one fence line. */
export function convexHull(points:readonly SitePoint[]):SitePoint[]{
 const p=[...points].sort((a,b)=>a[0]-b[0]||a[1]-b[1]),cross=(o:SitePoint,a:SitePoint,b:SitePoint)=>(a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0]);
 const lower:SitePoint[]=[],upper:SitePoint[]=[];
 for(const v of p){while(lower.length>=2&&cross(lower[lower.length-2],lower[lower.length-1],v)<=0)lower.pop();lower.push(v);}
 for(const v of [...p].reverse()){while(upper.length>=2&&cross(upper[upper.length-2],upper[upper.length-1],v)<=0)upper.pop();upper.push(v);}
 return [...lower.slice(0,-1),...upper.slice(0,-1)];
}
/** Outward mitred offset of a convex counter-clockwise polygon whose corners are at least right angles. */
function offsetConvex(p:readonly SitePoint[],d:number):SitePoint[]{
 const lines=p.map((a,i)=>{const b=p[(i+1)%p.length],l=Math.hypot(b[0]-a[0],b[1]-a[1]),n:SitePoint=[(b[1]-a[1])/l,-(b[0]-a[0])/l];return {a:[a[0]+n[0]*d,a[1]+n[1]*d] as SitePoint,dir:[(b[0]-a[0])/l,(b[1]-a[1])/l] as SitePoint};});
 return lines.map((L,i)=>{const P=lines[(i+lines.length-1)%lines.length],den=P.dir[0]*L.dir[1]-P.dir[1]*L.dir[0];if(Math.abs(den)<1e-12)return L.a;const t=((L.a[0]-P.a[0])*L.dir[1]-(L.a[1]-P.a[1])*L.dir[0])/den;return [P.a[0]+P.dir[0]*t,P.a[1]+P.dir[1]*t] as SitePoint;});
}

function withVertices(v:SitePoint[]):SiteBounds|null{
 const p=v.map(([x,z])=>[r3(x),r3(z)] as SitePoint);
 const b:SiteBounds={minX:Math.min(...p.map(q=>q[0])),maxX:Math.max(...p.map(q=>q[0])),minZ:Math.min(...p.map(q=>q[1])),maxZ:Math.max(...p.map(q=>q[1])),verticesXZ:p};
 return validSiteBounds(b)?b:null;
}

/**
 * Fence line a fixed offset outside the footprint and all valid slabs. Each piece is grown by the offset and the
 * outline of their union is used, so L-shaped and stepped layouts get a matching stepped fence. Pieces too far
 * apart to join fall back to the offset convex hull so nothing is left outside the fence.
 */
export function fallbackSiteBounds(footprint:Rect|null,slabs:readonly IndependentSlab[],offsetM=FALLBACK_FENCE_OFFSET_M):SiteBounds|null{
 if(!validFallbackOffset(offsetM))return null;
 const rects:Rect[]=[];
 if(footprint&&[footprint.minX,footprint.maxX,footprint.minZ,footprint.maxZ].every(Number.isFinite)&&footprint.maxX>footprint.minX&&footprint.maxZ>footprint.minZ)rects.push(footprint);
 for(const s of slabs)if(validSlab(s))rects.push({minX:s.x,maxX:s.x+s.widthM,minZ:s.z,maxZ:s.z+s.depthM});
 if(!rects.length)return null;
 const grown=rects.map(q=>({minX:r3(q.minX-offsetM),maxX:r3(q.maxX+offsetM),minZ:r3(q.minZ-offsetM),maxZ:r3(q.maxZ+offsetM)}));
 const outline=rectUnionOutline(grown);
 const exact=outline&&outline.length<=100?withVertices(outline):null;
 if(exact)return exact;
 const hull=convexHull(rects.flatMap(q=>[[q.minX,q.minZ],[q.maxX,q.minZ],[q.maxX,q.maxZ],[q.minX,q.maxZ]] as SitePoint[]));
 return hull.length>=3?withVertices(offsetConvex(hull,offsetM)):null;
}

export function resolveSiteFence(i:SiteFenceInputs):ResolvedSiteFence{
 const chosen=i.fence&&validFence(i.fence)?i.fence:null;
 if(i.stored&&validSiteBounds(i.stored))return {bounds:i.stored,fence:chosen??DEFAULT_FENCE,source:i.stored.evidence?"plan":"user"};
 if(i.planBoundaryAvailable||!i.auto.enabled)return {bounds:null,fence:chosen??DEFAULT_FENCE,source:"none"};
 const bounds=fallbackSiteBounds(i.footprint,i.slabs,i.auto.offsetM);
 return bounds?{bounds,fence:validFence(i.auto.fence)?i.auto.fence:FALLBACK_TIMBER_FENCE,source:"fallback"}:{bounds:null,fence:chosen??DEFAULT_FENCE,source:"none"};
}
