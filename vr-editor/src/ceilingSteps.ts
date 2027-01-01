/** The upright linings that close a step between two ceilings where no wall stands between them, as at an open hall off a raked room.
 * Worked out from the ceilings and walls as they stand. For looks only: no quantity or finish is claimed. */
import type {CeilingDraft,PlanPoint,WallVisual} from "./buildPlacement.ts";
import {wallHeightAt} from "./buildPlacement.ts";
import {ceilingProfileOffset} from "./ceilingFeatures.ts";
import {roomFloorContains} from "./roomFloorRegions.ts";
type V=[number,number,number];
const STEP_M=.05,REACH_M=.24,LEVEL_M=.015;
const ring=(c:CeilingDraft):PlanPoint[]=>c.polygon??[[c.start[0],c.start[1]],[c.end[0],c.start[1]],[c.end[0],c.end[1]],[c.start[0],c.end[1]]];
const heightAt=(c:CeilingDraft,x:number,z:number)=>c.heightM+ceilingProfileOffset(c,x,z);
/** How high the wall along this spot goes, or null when there is none between the two rooms. */
function wallTop(walls:readonly WallVisual[],a:PlanPoint,b:PlanPoint):number|null{
 let top:number|null=null;const mid:PlanPoint=[(a[0]+b[0])/2,(a[1]+b[1])/2],gap=Math.hypot(b[0]-a[0],b[1]-a[1])/2;
 for(const w of walls){
  const dx=w.end[0]-w.start[0],dz=w.end[1]-w.start[1],l=Math.hypot(dx,dz);if(l<.05)continue;
  const t=((mid[0]-w.start[0])*dx+(mid[1]-w.start[1])*dz)/l,off=Math.abs((mid[0]-w.start[0])*dz-(mid[1]-w.start[1])*dx)/l;
  if(t<-.01||t>l+.01||off>gap+.04)continue;
  top=Math.max(top??0,wallHeightAt(w,t));
 }
 return top;
}
export function ceilingStepLinings(ceilings:readonly CeilingDraft[],walls:readonly WallVisual[]):V[]{
 const out:V[]=[],quad=(a:V,b:V,c:V,d:V)=>out.push(a,b,c,a,c,d);
 ceilings.forEach((low,li)=>{
  const points=ring(low),n=points.length;if(n<3)return;
  const turn=points.reduce((s,p,i)=>{const q=points[(i+1)%n];return s+p[0]*q[1]-q[0]*p[1];},0)>0?1:-1;
  for(let i=0;i<n;i++){
   const p=points[i],q=points[(i+1)%n],l=Math.hypot(q[0]-p[0],q[1]-p[1]);if(l<STEP_M)continue;
   const ux=(q[0]-p[0])/l,uz=(q[1]-p[1])/l,nx=uz*turn,nz=-ux*turn,count=Math.ceil(l/STEP_M);
   type Cell={high:CeilingDraft;gap:number;wall:boolean}|null;
   const cell=(t:number):Cell=>{
    const x=p[0]+ux*t,z=p[1]+uz*t,own=heightAt(low,x,z);
    for(let d=.005;d<=REACH_M;d+=.01){
     const hx=x+nx*d,hz=z+nz*d,hi=ceilings.findIndex(c=>c!==low&&c.levelId===low.levelId&&roomFloorContains(c,hx,hz));if(hi<0)continue;
     const high=ceilings[hi],rise=heightAt(high,hx,hz)-own;
     if(Math.abs(rise)<=LEVEL_M?hi<li||d<.011:rise<0)return null;      // the lower ceiling, or the first of two level ones, draws it
     const wall=wallTop(walls,[x,z],[hx,hz]);
     if(wall!==null&&wall>=own+rise-.06)return null;                     // a wall already closes it
     return {high,gap:Math.round((d-.005)*100)/100,wall:wall!==null};
    }
    return null;
   };
   let from=0,held=cell(l/count/2);
   const close=(to:number)=>{
    if(!held||to-from<.08)return;
    const {high,gap}=held,cuts=Math.max(1,Math.ceil((to-from)/.5));
    for(let k=0;k<cuts;k++){
     const s=from+(to-from)*k/cuts,e=from+(to-from)*(k+1)/cuts,at=(t:number,d:number,y:number):V=>[p[0]+ux*t+nx*d,y,p[1]+uz*t+nz*d];
     const g=gap+.006,lowAt=(t:number)=>heightAt(low,p[0]+ux*t,p[1]+uz*t),highAt=(t:number)=>Math.max(lowAt(t),heightAt(high,p[0]+ux*t+nx*g,p[1]+uz*t+nz*g));
     quad(at(s,g,lowAt(s)),at(e,g,lowAt(e)),at(e,g,highAt(e)),at(s,g,highAt(s)));
     if(!held.wall)quad(at(s,-.002,lowAt(s)),at(e,-.002,lowAt(e)),at(e,g,lowAt(e)),at(s,g,lowAt(s)));   // the underside, across the gap between the rooms
    }
   };
   for(let k=1;k<count;k++){
    const next=cell(l*(k+.5)/count);
    if(next?.high===held?.high&&next?.gap===held?.gap&&next?.wall===held?.wall)continue;
    close(l*k/count);from=l*k/count;held=next;
   }
   close(l);
  }
 });
 return out;
}
