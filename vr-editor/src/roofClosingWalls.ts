/** Walls between the top of the built walls and a roof traced from the roof plan: round the outside, and between a low roof and the one over it.
 * Worked out from the walls as they stand, so they follow when a wall is moved or its height changes. */
import type {GableDraft,RoofSection} from "./roofPresentation.ts";
import {intersectRoofSections} from "./roofSectionUnion.ts";
import {wallHeightAt,type PlacedWall} from "./buildPlacement.ts";
import {isExteriorBoundaryWall} from "./wallProfiles.ts";
type P=[number,number];type V=[number,number,number];
const STEP=.25;
export function sectionHeightAt(s:RoofSection,x:number,z:number):number{
 const k=Math.tan(s.pitch*Math.PI/180);
 if(s.kind==="flat")return s.y;
 return s.ridge==="x"?s.y+k*(s.high==="min"?s.z+s.depth-z:z-s.z):s.y+k*(s.high==="min"?s.x+s.width-x:x-s.x);
}
function edgeGap(a:P,b:P,p:P){const dx=b[0]-a[0],dz=b[1]-a[1],l=dx*dx+dz*dz,t=l?Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dz)/l)):0;return Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dz);}
export function insideRing(ring:readonly P[],p:P,reach=0):boolean{
 let inside=false;
 for(let i=0,j=ring.length-1;i<ring.length;j=i++){
  const a=ring[i],b=ring[j];if(reach&&edgeGap(a,b,p)<=reach)return true;
  if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0])inside=!inside;
 }
 return inside;
}
/** The traced roof with each eave out past its wall, wherever that wall now is. The slope stays; a roof made longer at the low side is lifted to stay on the wall. */
export function roofOverWalls(sections:readonly RoofSection[],walls:readonly PlacedWall[]):RoofSection[]{
 return sections.map(s=>{
  if(!s.outline||!s.follows?.length)return s;
  const before=outline(s),ring=before.map(p=>[...p] as P),n=ring.length;let moved=false;
  const turn=before.reduce((a,p,i)=>{const q=before[(i+1)%n];return a+p[0]*q[1]-q[0]*p[1];},0)>0?1:-1;
  const steps=new Map<number,P[]>();
  for(const [i,id,past] of s.follows){
   const pieces=walls.filter(w=>w.proposalId===id||w.splitFrom===id),w=pieces.find(w=>w.proposalId===id)??pieces[0],a=before[i],b=before[(i+1)%n],run=Math.hypot(b[0]-a[0],b[1]-a[1]);if(!w||run<.02)continue;
   const ux=(b[0]-a[0])/run,uz=(b[1]-a[1])/run,nx=uz*turn,nz=-ux*turn,l=Math.hypot(w.end[0]-w.start[0],w.end[1]-w.start[1]);
   if(l<.05||Math.abs((w.end[0]-w.start[0])*uz-(w.end[1]-w.start[1])*ux)/l>.05)continue;
   const out=(w:PlacedWall)=>past-((a[0]-w.start[0])*nx+(a[1]-w.start[1])*nz),t=(p:P)=>(p[0]-a[0])*ux+(p[1]-a[1])*uz;
   // a wall cut into pieces can stand at more than one line: the eave steps where they do
   const parts=pieces.filter(p=>{const m=Math.hypot(p.end[0]-p.start[0],p.end[1]-p.start[1]);return m>=.05&&Math.abs((p.end[0]-p.start[0])*uz-(p.end[1]-p.start[1])*ux)/m<=.05;}).map(p=>({d:out(p),lo:Math.min(t(p.start),t(p.end)),hi:Math.max(t(p.start),t(p.end))})).sort((p,q)=>p.lo-q.lo);
   if(parts.some(p=>Math.abs(p.d-parts[0].d)>.02)){
    const first=parts[0].d,last=parts[parts.length-1].d,extra:P[]=[];
    for(let k=1;k<parts.length;k++){const p=parts[k-1],q=parts[k];if(Math.abs(p.d-q.d)<=.02)continue;
     const at=Math.max(.01,Math.min(run-.01,(p.hi+q.lo)/2+(q.d>p.d?-1:1)*Math.max(0,past)));for(const d of [p.d,q.d])extra.push([a[0]+ux*at+nx*d,a[1]+uz*at+nz*d]);}
    ring[i]=[ring[i][0]+nx*first,ring[i][1]+nz*first];const e=(i+1)%n;ring[e]=[ring[e][0]+nx*last,ring[e][1]+nz*last];steps.set(i,extra);moved=true;continue;
   }
   const d=out(w);if(Math.abs(d)<.002)continue;
   for(const k of [i,(i+1)%n])ring[k]=[ring[k][0]+nx*d,ring[k][1]+nz*d];
   moved=true;
  }
  if(!moved)return s;
  if(steps.size)ring.splice(0,ring.length,...ring.flatMap((p,i)=>[p,...(steps.get(i)??[])]));
  const xs=ring.map(p=>p[0]),zs=ring.map(p=>p[1]),x=Math.min(...xs),z=Math.min(...zs),width=Math.max(...xs)-x,depth=Math.max(...zs)-z;
  if(width<.2||depth<.2)return s;
  const low:P=[s.high==="min"?x+width:x,s.high==="min"?z+depth:z],y=s.kind==="flat"?s.y:Math.max(s.y,sectionHeightAt(s,...low));
  const next={...s,x,z,width,depth,y,outline:ring.map(p=>[p[0]-x,p[1]-z] as P)};
  return intersectRoofSections([next])?next:s;
 });
}
const outline=(s:RoofSection):P[]=>(s.outline??[[0,0],[s.width,0],[s.width,s.depth],[0,s.depth]]).map(([x,z])=>[x+s.x,z+s.z]);
export function roofClosingWalls(walls:readonly PlacedWall[],sections:readonly RoofSection[],floor:readonly V[]):GableDraft[]{
 const roofs=sections.map(s=>({s,ring:outline(s),layer:s.layer??0})).sort((a,b)=>b.layer-a.layer),out:GableDraft[]=[];
 const over=(p:P)=>roofs.find(r=>insideRing(r.ring,p))??roofs.find(r=>insideRing(r.ring,p,.3));
 const indoors=(p:P)=>{for(let i=0;i+2<floor.length;i+=3)if(insideRing([floor[i],floor[i+1],floor[i+2]].map(v=>[v[0],v[2]] as P),p))return true;return false;};
 const run=(from:P,to:P,level:(p:P)=>{bottom:number;top:number;key:unknown}|null)=>{
  const length=Math.hypot(to[0]-from[0],to[1]-from[1]);if(length<.02)return;
  const at=(t:number):P=>[from[0]+(to[0]-from[0])*t,from[1]+(to[1]-from[1])*t],n=Math.max(1,Math.ceil(length/STEP)),vertices:V[]=[];
  const quad=(t0:number,t1:number,a:{bottom:number;top:number},b:{bottom:number;top:number})=>{
   if(Math.max(a.top-a.bottom,b.top-b.bottom)<.02||(t1-t0)*length<.002)return;
   const p=at(t0),q=at(t1),al:V=[p[0],Math.min(a.bottom,a.top),p[1]],ah:V=[p[0],a.top,p[1]],bl:V=[q[0],Math.min(b.bottom,b.top),q[1]],bh:V=[q[0],b.top,q[1]];
   if(bh[1]-bl[1]>1e-4)vertices.push(al,bl,bh);if(ah[1]-al[1]>1e-4)vertices.push(al,bh,ah);
  };
  const e=1e-6;let t0=e,a=level(at(t0));
  for(let i=1;i<=n;i++){
   const t1=i===n?1-e:i/n,b=level(at(t1));
   if(a?.key===b?.key){if(a&&b)quad(t0,t1,a,b);}
   else{ // the roof or the wall under it changes between these two points: find where
    let lo=t0,hi=t1,l=a,h=b;
    for(let k=0;k<12;k++){const m=(lo+hi)/2,v=level(at(m));if(v?.key===a?.key){lo=m;l=v;}else{hi=m;h=v;}}
    if(a&&l)quad(t0,lo,a,l);if(h&&b&&h.key===b.key)quad(hi,t1,h,b);
   }
   t0=t1;a=b;
  }
  if(vertices.length)out.push({id:"gable@north~"+(out.length+1),vertices});
 };
 for(const w of walls){
  if(!isExteriorBoundaryWall(w))continue;
  run(w.start,w.end,p=>{const r=over(p);return r?{bottom:wallHeightAt(w,Math.hypot(p[0]-w.start[0],p[1]-w.start[1])),top:sectionHeightAt(r.s,...p)-.02,key:r}:null;});
 }
 for(const low of roofs.filter(r=>r.layer===0))for(let i=0;i<low.ring.length;i++){
  const a=low.ring[i],b=low.ring[(i+1)%low.ring.length],l=Math.hypot(b[0]-a[0],b[1]-a[1]);if(l<.02)continue;
  const beside=walls.filter(w=>{const m=Math.hypot(w.end[0]-w.start[0],w.end[1]-w.start[1]);return m>.3&&Math.abs((w.end[0]-w.start[0])*(b[1]-a[1])-(w.end[1]-w.start[1])*(b[0]-a[0]))/(m*l)<.05;});
  const top=(w:PlacedWall,p:P)=>wallHeightAt(w,((p[0]-w.start[0])*(w.end[0]-w.start[0])+(p[1]-w.start[1])*(w.end[1]-w.start[1]))/Math.hypot(w.end[0]-w.start[0],w.end[1]-w.start[1]));
  run(a,b,p=>{
   const high=roofs.find(r=>r.layer>0&&insideRing(r.ring,p,.03));if(!high||!indoors(p))return null;
   const built=beside.filter(w=>edgeGap(w.start,w.end,p)<.25).sort((u,v)=>top(v,p)-top(u,p))[0];
   const under=sectionHeightAt(low.s,...p)-.02,wall=built?top(built,p):-1;
   return {bottom:Math.max(under,wall),top:sectionHeightAt(high.s,...p)-.02,key:wall>under?built:high};
  });
 }
 return out;
}
