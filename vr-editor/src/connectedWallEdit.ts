import {anyOpeningsClash} from "./openingOverlap.ts";
import type {PlacedWall,PlanPoint} from "./buildPlacement.ts";
import {localOutline,outlineBoundary} from "./localOutline.ts";

const EPS=1e-7;
const distance=(a:PlanPoint,b:PlanPoint)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const same=(a:PlanPoint,b:PlanPoint)=>distance(a,b)<=EPS;
const cross=(a:PlanPoint,b:PlanPoint,c:PlanPoint)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
const on=(a:PlanPoint,b:PlanPoint,p:PlanPoint)=>Math.abs(cross(a,b,p))<=EPS*Math.max(1,distance(a,b))&&
 p[0]>=Math.min(a[0],b[0])-EPS&&p[0]<=Math.max(a[0],b[0])+EPS&&p[1]>=Math.min(a[1],b[1])-EPS&&p[1]<=Math.max(a[1],b[1])+EPS;
const interior=(a:PlanPoint,b:PlanPoint,p:PlanPoint)=>on(a,b,p)&&!same(a,p)&&!same(b,p);
type Attachment={branch:"a"|"b";end:"start"|"end"};
// Exactly one endpoint-to-interior, non-collinear attachment; no overlap/crossing.
function attachment(a:PlacedWall,b:PlacedWall):Attachment|null{
 if(Math.abs(cross(a.start,a.end,b.start))<=EPS&&Math.abs(cross(a.start,a.end,b.end))<=EPS)return null;
 const hits:Attachment[]=[];
 for(const end of ["start","end"] as const){
  if(interior(b.start,b.end,a[end]))hits.push({branch:"a",end});
  if(interior(a.start,a.end,b[end]))hits.push({branch:"b",end});
 }
 return hits.length===1?hits[0]:null;
}
function sameAttachment(a:Attachment|null,b:Attachment|null){
 return a!==null&&b!==null&&a.branch===b.branch&&a.end===b.end;
}
function conflict(a:PlacedWall,b:PlacedWall){
 // Exact shared endpoints are permitted; overlapping runs, mid-wall junctions and crossings
 // need a separate split/join operation before a connected edit.
 if(interior(a.start,a.end,b.start)||interior(a.start,a.end,b.end)||
    interior(b.start,b.end,a.start)||interior(b.start,b.end,a.end))return true;
 if(same(a.start,b.start)&&same(a.end,b.end)||same(a.start,b.end)&&same(a.end,b.start))return true;
 const s=cross(a.start,a.end,b.start),t=cross(a.start,a.end,b.end),
       u=cross(b.start,b.end,a.start),v=cross(b.start,b.end,a.end);
 return (s>EPS&&t< -EPS||s< -EPS&&t>EPS)&&(u>EPS&&v< -EPS||u< -EPS&&v>EPS);
}
function reshape(w:PlacedWall,start:PlanPoint,end:PlanPoint):PlacedWall|null{
 const old=distance(w.start,w.end),length=distance(start,end);
 if(!Number.isFinite(length)||length<.05-EPS||length>200||old<.05-EPS)return null;
 if([...start,...end].some(v=>!Number.isFinite(v)||Math.abs(v)>10000))return null;
 // Keep apertures measured from the stationary end where possible. Do not scale
 // door/window dimensions or clamp the opening into an invented location.
 const fromEnd=!same(w.start,start)&&same(w.end,end);
 const openings=w.openings.map(o=>({...o,offsetM:fromEnd?length-(old-o.offsetM):o.offsetM}));
 if(openings.some(o=>o.offsetM< -EPS||o.offsetM+o.widthM>length+EPS||
   ![o.offsetM,o.widthM,o.heightM,o.sillHeightM].every(Number.isFinite)))return null;
 for(const o of openings)if(o.offsetM<0)o.offsetM=0;
 if(anyOpeningsClash(openings))return null;
 return {...w,start,end,openings};
}
const TOUCH_M=.16;
/** An edit of walls read off a plan, whose ends only nearly meet. Walls ending on the moved wall stretch or shorten to stay on it, along their
 * own line; one that cannot (a door would no longer fit) is left where it was. Only the moved wall itself can refuse. */
export function looseWallEdit(walls:readonly PlacedWall[],previous:PlacedWall,edited:PlacedWall):PlacedWall[]|null{
 if(!walls.includes(previous)||edited.proposalId!==previous.proposalId||edited.scopeKey!==previous.scopeKey||edited.levelId!==previous.levelId)return null;
 const length=distance(edited.start,edited.end),old=distance(previous.start,previous.end);
 if(!(length>=.05)||!(old>=.05)||[...edited.start,...edited.end].some(v=>!Number.isFinite(v)||Math.abs(v)>10000))return null;
 const ux=(previous.end[0]-previous.start[0])/old,uz=(previous.end[1]-previous.start[1])/old,ex=(edited.end[0]-edited.start[0])/length,ez=(edited.end[1]-edited.start[1])/length;
 const follow=(p:PlanPoint,other:PlanPoint):PlanPoint=>{
  const t=(p[0]-previous.start[0])*ux+(p[1]-previous.start[1])*uz,off=-(p[0]-previous.start[0])*uz+(p[1]-previous.start[1])*ux;
  if(t<-TOUCH_M||t>old+TOUCH_M||Math.abs(off)>TOUCH_M)return p;
  const run=distance(p,other),dx=(p[0]-other[0])/run,dz=(p[1]-other[1])/run,across=dx*ez-dz*ex;
  if(Math.abs(across)<.2){                                                  // in line with the moved wall: its end goes where that end went
   const end=t<old/2?["start",0] as const:["end",old] as const;
   return [p[0]+edited[end[0]][0]-previous[end[0]][0],p[1]+edited[end[0]][1]-previous[end[0]][1]];
  }
  // keep the same small gap or overlap it had, measured along its own line
  const reach=(s:PlanPoint,vx:number,vz:number)=>((s[0]-other[0])*vz-(s[1]-other[1])*vx)/(dx*vz-dz*vx);
  const was=Math.abs(dx*uz-dz*ux)<.2?run:reach(previous.start,ux,uz),now=reach(edited.start,ex,ez);
  const next=run+now-was;return next>.05?[other[0]+dx*next,other[1]+dz*next]:p;
 };
 return walls.map(w=>{
  if(w===previous)return edited;
  if(w.scopeKey!==previous.scopeKey||w.levelId!==previous.levelId||distance(w.start,w.end)<.05)return w;
  const start=follow(w.start,w.end),end=follow(w.end,w.start);
  if(same(start,w.start)&&same(end,w.end))return w;
  return reshape(w,start,end)??w;
 });
}
/** Propagate exact endpoint changes to adjoining walls in the same local level/scope.
 * This is atomic. Optional exact T attachments are preserved; ambiguous intersections fail closed. */
export function connectedWallEdit(walls:readonly PlacedWall[],previous:PlacedWall,edited:PlacedWall,allowT=false):PlacedWall[]|null{
 if(!walls.includes(previous)||edited.proposalId!==previous.proposalId||edited.scopeKey!==previous.scopeKey||edited.levelId!==previous.levelId)return null;
 const peers=walls.filter(w=>w.scopeKey===previous.scopeKey&&w.levelId===previous.levelId);
 const oldRing=localOutline(outlineBoundary(peers));
 const map=(p:PlanPoint):PlanPoint=>{
  if(same(p,previous.start))return edited.start;
  if(same(p,previous.end))return edited.end;
  if(allowT&&interior(previous.start,previous.end,p)){
   const dx=previous.end[0]-previous.start[0],dz=previous.end[1]-previous.start[1];
   const ex=edited.end[0]-edited.start[0],ez=edited.end[1]-edited.start[1];
   const parallel=Math.abs(dx*ez-dz*ex)<=EPS*Math.max(1,Math.hypot(dx,dz)*Math.hypot(ex,ez));
   const t=parallel?Math.max(0,Math.min(1,((p[0]-edited.start[0])*ex+(p[1]-edited.start[1])*ez)/(ex*ex+ez*ez))):((p[0]-previous.start[0])*dx+(p[1]-previous.start[1])*dz)/(dx*dx+dz*dz);
   return [edited.start[0]+t*(edited.end[0]-edited.start[0]),edited.start[1]+t*(edited.end[1]-edited.start[1])];
  }
  return p;
 };
 // Propagate moved corner coordinates through perpendicular hosts, including
 // endpoint-to-interior contacts on walls that were not directly grabbed.
 const mapped=new Map<PlacedWall,PlacedWall>();
 for(const w of peers){
  if(w===previous){mapped.set(w,edited);continue;}
  const start=map(w.start),end=map(w.end);
  const n=same(start,w.start)&&same(end,w.end)?w:reshape(w,start,end);
  if(!n)return null;mapped.set(w,n);
 }
 if(allowT){
  const contacts=peers.flatMap(branch=>peers.flatMap(host=>branch===host?[]:
   (["start","end"] as const).filter(end=>interior(host.start,host.end,branch[end])&&attachment(branch,host)?.branch==="a").map(end=>({branch,host,end}))));
  for(let pass=0;pass<=peers.length;pass++){
   let dirty=false;
   for(const {branch,host,end} of contacts){
    const b=mapped.get(branch)!,h=mapped.get(host)!;
    if(on(h.start,h.end,b[end]))continue;
    // A deliberately dragged branch endpoint moves its host in parallel;
    // otherwise project the dependent branch onto its changed host.
    if(branch===previous){
     // Only a deliberate one-end extension may push the attached host.
     if(same(previous.start,edited.start)===same(previous.end,edited.end)||distance(edited.start,edited.end)<=distance(previous.start,previous.end)+EPS)return null;
     const dx=h.end[0]-h.start[0],dz=h.end[1]-h.start[1],l=dx*dx+dz*dz;
     if(l<EPS)return null;
     const t=((b[end][0]-h.start[0])*dx+(b[end][1]-h.start[1])*dz)/l;
     const shift:PlanPoint=[b[end][0]-h.start[0]-t*dx,b[end][1]-h.start[1]-t*dz];
     if(distance(shift,[0,0])<=EPS)return null;
     const old=h, start:PlanPoint=[h.start[0]+shift[0],h.start[1]+shift[1]],finish:PlanPoint=[h.end[0]+shift[0],h.end[1]+shift[1]];
     for(const w of peers){
      if(w===previous)continue;
      const q=mapped.get(w)!;
      const move=(p:PlanPoint):PlanPoint=>same(p,old.start)?start:same(p,old.end)?finish:p;
      const a=move(q.start),z=move(q.end);
      if(same(a,q.start)&&same(z,q.end))continue;
      const n=reshape(w,a,z);if(!n)return null;mapped.set(w,n);
     }
    }else{
     const dx=h.end[0]-h.start[0],dz=h.end[1]-h.start[1],l=dx*dx+dz*dz;
     if(l<EPS)return null;
     const t=((b[end][0]-h.start[0])*dx+(b[end][1]-h.start[1])*dz)/l;
     if(t< -EPS||t>1+EPS)return null;
     const point:PlanPoint=[h.start[0]+t*dx,h.start[1]+t*dz];
     const n=reshape(branch,end==="start"?point:b.start,end==="end"?point:b.end);
     if(!n)return null;mapped.set(branch,n);
    }
    dirty=true;
   }
   if(!dirty)break;
   if(pass===peers.length)return null;
  }
 }
 const changed=new Set<PlacedWall>();
 const next:PlacedWall[]=[];
 for(const w of walls){
  if(w===previous){changed.add(w);next.push(edited);continue;}
  if(!peers.includes(w)){next.push(w);continue;}
  const replacement=mapped.get(w)!; if(replacement===w){next.push(w);continue;}
  if(!replacement)return null;
  changed.add(w);next.push(replacement);
 }
 for(let i=0;i<walls.length;i++)for(let j=i+1;j<walls.length;j++){
  if(!peers.includes(walls[i])||!peers.includes(walls[j])||
     !changed.has(walls[i])&&!changed.has(walls[j]))continue;
  // Admit an exact new endpoint-to-interior attachment only in T mode;
  // reject detached existing contacts, crossing, overlap and switched hosts.
  const before=conflict(walls[i],walls[j]),after=conflict(next[i],next[j]);
  if(before||after){
   if(!allowT||!after)return null;
   const prior=attachment(walls[i],walls[j]),contact=attachment(next[i],next[j]);
   if(!contact||(before&&!sameAttachment(prior,contact)))return null;
   if(!before){
    const host=contact.branch==="a"?next[j]:next[i];
    const branch=contact.branch==="a"?next[i]:next[j];
    const offset=distance(host.start,branch[contact.end]);
    if(host.openings.some(o=>offset>=o.offsetM-.001&&offset<=o.offsetM+o.widthM+.001))return null;
   }
  }
 }
 if(oldRing&&!localOutline(outlineBoundary(next.filter(w=>w.scopeKey===previous.scopeKey&&w.levelId===previous.levelId))))return null;
 return next;
}
