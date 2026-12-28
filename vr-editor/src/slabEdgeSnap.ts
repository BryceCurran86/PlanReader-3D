import {ShapeUtils,Vector2} from "three";
import {validSlab,SLAB_KINDS,slabCorners} from "./independentSlabs.ts";
import type {IndependentSlab,SlabKind} from "./independentSlabs.ts";

/**
 * Local design aid: a dragged slab's moving edges snap flush to neighbouring slab edges on the same level.
 * Slabs stay separate objects (never merged), and a hysteresis band keeps a snap from toggling frame to frame.
 */
export const SLAB_SNAP_ENGAGE_M=.15;
export const SLAB_SNAP_RELEASE_M=.25;
/** Every slab kind adjoins its neighbours the same way. */
export const SNAPPING_SLAB_KINDS:readonly SlabKind[]=SLAB_KINDS;
type Edge="min"|"max";
export type AxisSnap={targetId:string;targetEdge:Edge;edge:Edge;line:number};
export type SlabSnapState={x:AxisSnap|null;z:AxisSnap|null};
export const NO_SLAB_SNAP:SlabSnapState={x:null,z:null};
type Box={id:string;min:[number,number];max:[number,number]};
const box=(s:IndependentSlab):Box=>({id:s.id,min:[s.x,s.z],max:[s.x+s.widthM,s.z+s.depthM]});
const round=(n:number)=>Math.round(n*1e6)/1e6;
const EPS=1e-6;

function overlapLength(aMin:number,aMax:number,bMin:number,bMax:number){return Math.min(aMax,bMax)-Math.max(aMin,bMin);}

type Ring=readonly [number,number][];
/** Do two outlines share any floor? Sides that only touch do not count. */
function shapesOverlap(a:Ring,b:Ring):boolean{
 const side=(p:readonly number[],q:readonly number[],r:readonly number[])=>(q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0]);
 const inside=(ring:Ring,p:readonly number[])=>{let hit=false;for(let i=0,j=ring.length-1;i<ring.length;j=i++){const s=ring[i],t=ring[j],l=Math.hypot(t[0]-s[0],t[1]-s[1]);if(l&&Math.abs(side(s,t,p))/l<1e-5&&(p[0]-s[0])*(p[0]-t[0])+(p[1]-s[1])*(p[1]-t[1])<=0)return false;if((s[1]>p[1])!==(t[1]>p[1])&&p[0]<(t[0]-s[0])*(p[1]-s[1])/(t[1]-s[1])+s[0])hit=!hit;}return hit;};
 for(let i=0;i<a.length;i++)for(let j=0;j<b.length;j++){
  const p=a[i],q=a[(i+1)%a.length],r=b[j],s=b[(j+1)%b.length],e=1e-6;
  if(side(p,q,r)*side(p,q,s)<-e*e&&side(r,s,p)*side(r,s,q)<-e*e)return true;
 }
 const triangles=(ring:Ring)=>ShapeUtils.triangulateShape(ring.map(p=>new Vector2(...p)),[]).map(t=>[0,1].map(k=>t.reduce((n,i)=>n+ring[i][k]/3,0)));
 return triangles(a).some(p=>inside(b,p))||triangles(b).some(p=>inside(a,p))||a.some(p=>inside(b,p))||b.some(p=>inside(a,p));
}
/** Positive-area plan intersection; abutting edges (zero width) are not an overlap. */
export function slabsOverlapInPlan(a:IndependentSlab,b:IndependentSlab){
 const p=box(a),q=box(b);
 if((a.outline||b.outline)&&!shapesOverlap(slabCorners(a),slabCorners(b)))return false;
 return overlapLength(p.min[0],p.max[0],q.min[0],q.max[0])>EPS&&overlapLength(p.min[1],p.max[1],q.min[1],q.max[1])>EPS;
}
/** Conflicting overlap: same level, positive plan area and intersecting concrete depth. Vertically separated slabs do not conflict. */
export function slabsOverlap(a:IndependentSlab,b:IndependentSlab){
 if(a.levelId!==b.levelId||!slabsOverlapInPlan(a,b))return false;
 const aBottom=a.topM-a.thicknessMm/1000,bBottom=b.topM-b.thicknessMm/1000;
 return Math.min(a.topM,b.topM)-Math.max(aBottom,bBottom)>EPS;
}
/** Overlaps an edit would add; overlaps already present before it (e.g. in older drafts) are not newly blamed on it. */
export function newSlabOverlaps(previous:IndependentSlab|null,next:IndependentSlab,slabs:readonly IndependentSlab[]):string[]{
 return slabs.filter(o=>o.id!==next.id&&validSlab(o)&&slabsOverlap(next,o)&&!(previous&&slabsOverlap(previous,o))).map(o=>o.id);
}

function axisSnap(axis:0|1,original:IndependentSlab,candidate:IndependentSlab,others:readonly Box[],previous:AxisSnap|null):AxisSnap|null{
 const o=box(original),c=box(candidate),cross=axis===0?1:0;
 const moving:Edge[]=(["min","max"] as const).filter(e=>Math.abs(c[e][axis]-o[e][axis])>EPS);
 if(!moving.length)return null;
 // Only neighbours alongside the slab on the cross axis can share an edge line.
 const near=others.filter(b=>overlapLength(c.min[cross],c.max[cross],b.min[cross],b.max[cross])>-SLAB_SNAP_RELEASE_M);
 if(previous&&moving.includes(previous.edge)){
  const target=near.find(b=>b.id===previous.targetId);
  if(target){const line=target[previous.targetEdge][axis];if(Math.abs(c[previous.edge][axis]-line)<SLAB_SNAP_RELEASE_M)return {...previous,line};}
 }
 let best:AxisSnap|null=null,bestDistance=SLAB_SNAP_ENGAGE_M;
 for(const b of near)for(const edge of moving)for(const targetEdge of ["min","max"] as const){
  const line=b[targetEdge][axis],d=Math.abs(c[edge][axis]-line);
  if(d<bestDistance-EPS||(d<bestDistance+EPS&&best&&b.id<best.targetId)){best={targetId:b.id,targetEdge,edge,line};bestDistance=d;}
 }
 return best;
}

function applyAxis(axis:0|1,original:IndependentSlab,candidate:IndependentSlab,snap:AxisSnap):IndependentSlab{
 const pos=axis===0?"x":"z",size=axis===0?"widthM":"depthM";
 const o=box(original),c=box(candidate);
 const translating=Math.abs(c.min[axis]-o.min[axis])>EPS&&Math.abs(c.max[axis]-o.max[axis])>EPS;
 if(translating){const shift=snap.line-c[snap.edge][axis];return {...candidate,[pos]:round(candidate[pos]+shift)};}
 // Stretching: only the dragged edge moves to the line, the opposite edge stays put.
 if(snap.edge==="max")return {...candidate,[size]:round(snap.line-c.min[axis])};
 return {...candidate,[pos]:round(snap.line),[size]:round(c.max[axis]-snap.line)};
}

/**
 * Snap a dragged slab's moving edges to neighbouring slab edges. `original` is the slab before the drag,
 * `candidate` the raw dragged geometry, `previous` the snap from the last frame of the same drag.
 */
export function snapSlabEdges(original:IndependentSlab,candidate:IndependentSlab,slabs:readonly IndependentSlab[],previous:SlabSnapState=NO_SLAB_SNAP):{slab:IndependentSlab;snap:SlabSnapState;overlaps:string[]}{
 const others=slabs.filter(s=>s.id!==original.id&&s.levelId===original.levelId&&validSlab(s));
 const overlaps=(s:IndependentSlab)=>others.filter(o=>slabsOverlap(s,o)).map(o=>o.id);
 if(!SNAPPING_SLAB_KINDS.includes(original.kind)||!validSlab(candidate))return {slab:candidate,snap:NO_SLAB_SNAP,overlaps:overlaps(candidate)};
 const boxes=others.map(box);
 const x=axisSnap(0,original,candidate,boxes,previous.x);
 let next=x?applyAxis(0,original,candidate,x):candidate;
 const z=axisSnap(1,original,next,boxes,previous.z);
 if(z)next=applyAxis(1,original,next,z);
 if(!validSlab(next))return {slab:candidate,snap:NO_SLAB_SNAP,overlaps:overlaps(candidate)};
 return {slab:next,snap:{x,z},overlaps:overlaps(next)};
}

export type SlabDragCandidate={slab:IndependentSlab;snap:SlabSnapState;valid:boolean;overlaps:string[];snapped:boolean};
/**
 * The single rule used by both the live drag preview and the committed edit: snap, then reject any new conflicting
 * overlap. Passing the previous frame's snap keeps preview and commit identical.
 */
export function slabDragCandidate(original:IndependentSlab,candidate:IndependentSlab,slabs:readonly IndependentSlab[],previous:SlabSnapState=NO_SLAB_SNAP):SlabDragCandidate{
 const r=snapSlabEdges(original,candidate,slabs,previous);
 const overlaps=newSlabOverlaps(original,r.slab,slabs);
 return {slab:r.slab,snap:r.snap,overlaps,valid:validSlab(r.slab)&&!overlaps.length,snapped:!!(r.snap.x||r.snap.z)};
}
