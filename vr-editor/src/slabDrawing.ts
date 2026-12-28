/** Corner-by-corner drawing on the ground: corners line up with the last ones, with the building and with other slabs. */
import type {PlanPoint} from "./buildPlacement.ts";
export type SlabPick={point:PlanPoint;closes:boolean};
export function slabPick(points:readonly PlanPoint[],raw:PlanPoint,guides:readonly PlanPoint[],free=false,grid=.05,near=.18):SlabPick|null{
 if(!raw.every(Number.isFinite))return null;
 const d=(a:PlanPoint,b:PlanPoint)=>Math.hypot(a[0]-b[0],a[1]-b[1]),mm=(n:number)=>Math.round(n*1000)/1000;
 if(points.length>=3&&d(raw,points[0])<=.3)return {point:points[0],closes:true};
 const at=guides.reduce<PlanPoint|null>((best,g)=>d(g,raw)<=near&&(!best||d(g,raw)<d(best,raw))?g:best,null);if(at)return {point:[mm(at[0]),mm(at[1])],closes:false};
 const p:PlanPoint=[mm(Math.round(raw[0]/grid)*grid),mm(Math.round(raw[1]/grid)*grid)],last=points[points.length-1],lines=[...points,...guides];
 for(const k of [0,1] as const){const g=lines.reduce<number|null>((best,q)=>Math.abs(q[k]-raw[k])<=near&&(best===null||Math.abs(q[k]-raw[k])<Math.abs(best-raw[k]))?q[k]:best,null);if(g!==null)p[k]=mm(g);}
 // near enough to square is square, unless Shift asks for an angle
 if(last&&!free){const dx=Math.abs(raw[0]-last[0]),dz=Math.abs(raw[1]-last[1]);if(dx<dz*.18)p[0]=last[0];else if(dz<dx*.18)p[1]=last[1];}
 return {point:p,closes:false};
}
