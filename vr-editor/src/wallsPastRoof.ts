/** A roof drawn stopping against the inside of an outer wall, as at a brick wall on the boundary: that wall stands up past the roof edge.
 * Its top is covered over to the roof, and it is carried across where the roof is cut away for a courtyard. For looks only: never measured or priced. */
import type {PlacedWall} from "./buildPlacement.ts";
import type {GableDraft,RoofSection} from "./roofPresentation.ts";
import {wallHeightAt} from "./buildPlacement.ts";
import {insideRing,sectionHeightAt} from "./roofClosingWalls.ts";
import {isExteriorBoundaryWall,wallAssembly} from "./wallProfiles.ts";
type P=[number,number];type V=[number,number,number];
type Stop={t:number;s:RoofSection;gap:number};
const STEP=.25,REACH=.3,UP=.036,LIP=.06;
export function wallsPastRoof(walls:readonly PlacedWall[],sections:readonly RoofSection[]):{capping:V[];raised:GableDraft[]}{
 const capping:V[]=[],raised:GableDraft[]=[];
 const roofs=sections.filter(s=>s.outline).map(s=>({s,ring:s.outline!.map(([x,z])=>[x+s.x,z+s.z] as P)}));
 if(!roofs.length)return {capping,raised};
 const quad=(a:V,b:V,c:V,d:V)=>capping.push(a,b,c,a,c,d);
 for(const w of walls){
  const length=Math.hypot(w.end[0]-w.start[0],w.end[1]-w.start[1]);
  if(!isExteriorBoundaryWall(w)||length<.3)continue;
  const ux=(w.end[0]-w.start[0])/length,uz=(w.end[1]-w.start[1])/length,half=wallAssembly(w.assembly).thicknessMm/2000;
  const at=(t:number,off=0):P=>[w.start[0]+ux*t-uz*off,w.start[1]+uz*t+ux*off],roofAt=(p:P)=>roofs.find(r=>insideRing(r.ring,p));
  for(const side of [1,-1]){
   // how far inside the wall line the roof begins, or null where it runs over the wall or there is none near
   const stop=(t:number):Stop|null=>{
    if(roofAt(at(t)))return null;
    const hit=roofAt(at(t,side*REACH));if(!hit)return null;
    let lo=0,hi=REACH;for(let k=0;k<12;k++){const m=(lo+hi)/2;if(insideRing(hit.ring,at(t,side*m)))hi=m;else lo=m;}
    return hi>.03?{t,s:hit.s,gap:hi}:null;
   };
   const n=Math.max(1,Math.ceil(length/STEP)),runs:Stop[][]=[];let last:Stop|null=null,was=1e-4;
   const edge=(from:number,to:number)=>{const on=stop(from);let lo=from,hi=to;for(let k=0;k<12;k++){const m=(lo+hi)/2;if(!!stop(m)===!!on)lo=m;else hi=m;}return on?stop(lo)!:stop(hi)!;};
   for(let i=0;i<=n;i++){
    const t=Math.min(length-1e-4,Math.max(1e-4,i*length/n)),now=stop(t);
    if(now&&last&&now.s===last.s)runs[runs.length-1].push(now);
    else if(now)runs.push(i?[...(last?[]:[edge(was,t)]),now]:[now]);
    else if(last)runs[runs.length-1].push(edge(was,t));
    last=now;was=t;
   }
   const top=(s:RoofSection,p:P)=>sectionHeightAt(s,...p)-.02;
   const cover=(s:RoofSection,t0:number,t1:number,in0:number,in1:number,open:boolean)=>{
    const point=(t:number,off:number,down=0):V=>{const p=at(t,side*off);return [p[0],top(s,at(t))+UP-down,p[1]];},out=-half-.012;
    quad(point(t0,out),point(t1,out),point(t1,in1),point(t0,in0));
    quad(point(t0,out,LIP),point(t1,out,LIP),point(t1,out),point(t0,out));
    if(open)quad(point(t0,in0,LIP),point(t1,in1,LIP),point(t1,in1),point(t0,in0));
   };
   const built=runs.filter(r=>r.length>1&&r[r.length-1].t-r[0].t>.3);
   for(const run of built)for(let i=0;i+1<run.length;i++)cover(run[0].s,run[i].t,run[i+1].t,Math.max(half,run[i].gap+.02),Math.max(half,run[i+1].gap+.02),false);
   for(let i=0;i+1<built.length;i++){
    const a=built[i],b=built[i+1],s=a[0].s,t0=a[a.length-1].t,t1=b[0].t;
    if(s!==b[0].s||t1-t0<.02)continue;
    // only where the roof is cut away beside the wall, not where it runs on over it
    let clear=true;for(let t=t0+.02;t<t1-.01;t+=STEP)if(roofAt(at(t)))clear=false;
    if(!clear)continue;
    const p=at(t0),q=at(t1),low=(t:number)=>wallHeightAt(w,t),al:V=[p[0],low(t0),p[1]],ah:V=[p[0],top(s,p),p[1]],bl:V=[q[0],low(t1),q[1]],bh:V=[q[0],top(s,q),q[1]];
    if(ah[1]-al[1]<.02||bh[1]-bl[1]<.02)continue;
    raised.push({id:"gable@north~past"+(raised.length+1),vertices:[al,bl,bh,al,bh,ah]});
    cover(s,t0,t1,half+.012,half+.012,true);
   }
  }
 }
 return {capping,raised};
}
