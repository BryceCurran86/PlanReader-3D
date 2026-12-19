import type {PlanPoint,WallVisual} from "./buildPlacement.ts";
import {wallAssembly,profileDetails} from "./wallProfiles.ts";
type End="start"|"end";
type Pair={left:PlanPoint;right:PlanPoint};
export type WallCornerJoins={start?:Pair;end?:Pair};
const EPS=1e-6;
const cross=(a:PlanPoint,b:PlanPoint)=>a[0]*b[1]-a[1]*b[0];
const sub=(a:PlanPoint,b:PlanPoint):PlanPoint=>[a[0]-b[0],a[1]-b[1]];
const add=(a:PlanPoint,b:PlanPoint,s:number):PlanPoint=>[a[0]+b[0]*s,a[1]+b[1]*s];
const dot=(a:PlanPoint,b:PlanPoint)=>a[0]*b[0]+a[1]*b[1];
const length=(a:PlanPoint)=>Math.hypot(...a);
type Incident={w:WallVisual;end:End;p:PlanPoint;u:PlanPoint;n:PlanPoint;len:number;half:number};
function incident(w:WallVisual,end:End):Incident|null{
 const p=w[end],d=sub(w[end==="start"?"end":"start"],p),len=length(d);
 if(!Number.isFinite(len)||len<.05||!Number.isFinite(w.heightM)||w.heightM<=0)return null;
 const u:PlanPoint=[d[0]/len,d[1]/len];
 return {w,end,p,u,n:[-u[1],u[0]],len,half:wallAssembly(w.assembly).thicknessMm/2000};
}
function intersection(a:Incident,b:Incident,side:number):PlanPoint|null{
 const x=add(a.p,a.n,a.half*side),y=add(b.p,b.n,-b.half*side),den=cross(a.u,b.u);
 if(Math.abs(den)<.1)return null;
 const t=cross(sub(y,x),b.u)/den,point=add(x,a.u,t);
 const bound=3*Math.max(a.half,b.half);
 if(length(sub(point,a.p))>bound||length(sub(point,b.p))>bound)return null;
 return point;
}
function clear(i:Incident,points:Pair){
 const reach=Math.max(0,dot(sub(points.left,i.p),i.u),dot(sub(points.right,i.p),i.u));
 if(reach>i.len*.45)return false;
 return !(i.w.openings??[]).some(o=>{
  const near=i.end==="start"?o.offsetM:i.len-o.offsetM-o.widthM;
  return !Number.isFinite(near)||near<reach+EPS;
 });
}
function ordered(i:Incident,left:PlanPoint,right:PlanPoint):Pair{
 return i.end==="start"?{left,right}:{left:right,right:left};
}
/** Strict two-member corner only. Bounded imported render-only gap joins; no T/cross guessing, source
 * authority, or change to design centreline/length/quantity. Unequal heights,
 * near openings and acute/ambiguous junctions retain independent geometry. */
export function wallCornerJoins(walls:readonly WallVisual[]):Map<string,WallCornerJoins>{
 const result=new Map<string,WallCornerJoins>(),groups=new Map<string,Incident[]>();
 for(const w of walls)for(const end of ["start","end"] as const){
  const i=incident(w,end);if(!i)continue;
  const k=JSON.stringify([w.scopeKey,w.levelId]),g=groups.get(k)??[];g.push(i);groups.set(k,g);
 }
 for(const group of groups.values()){
  // Reconcile small imported endpoint gaps for display only. Exact junctions
  // keep their strict two-member rule; nearby peers must be mutually unique.
  const tolerance=.12;
  const imported=(w:WallVisual)=>!!w.assembly?.sourceRole;
  const buckets=new Map<string,number[]>();
  const cell=(p:PlanPoint)=>[Math.floor(p[0]/tolerance),Math.floor(p[1]/tolerance)] as const;
  for(let j=0;j<group.length;j++){
   const [x,y]=cell(group[j].p),key=x+":"+y;
   const ids=buckets.get(key)??[];ids.push(j);buckets.set(key,ids);
  }
  const nearest=group.map((a,index)=>{
   const [x,y]=cell(a.p),peers:{b:Incident;j:number;d:number}[]=[];
   for(let dx=-1;dx<=1;dx++)for(let dy=-1;dy<=1;dy++){
    for(const j of buckets.get((x+dx)+":"+(y+dy))??[]){
     if(j===index)continue;
     const b=group[j],d=length(sub(a.p,b.p));
     if(d<=EPS||(a.w!==b.w&&imported(a.w)&&imported(b.w)&&d<=tolerance))peers.push({b,j,d});
    }
   }
   // Never resolve a T junction by picking the closest of several peers.
   return peers.length===1?peers[0]:null;
  });
  // A split continuous imported wall can have perpendicular branches at
  // its seam. Do not discard a uniquely aligned continuation merely because
  // three endpoints are nearby. Opposed direction, equal profile/height and
  // physical alignment are mandatory; competing continuations abstain.
  const throughSeams:{a:Incident;b:Incident;mid:PlanPoint}[]=[];
  const continuations=group.map((a,index)=>{
   if(!imported(a.w))return [];
   const [x,y]=cell(a.p),matches:number[]=[];
   for(let dx=-1;dx<=1;dx++)for(let dy=-1;dy<=1;dy++)for(const j of buckets.get((x+dx)+":"+(y+dy))??[]){
    if(j===index)continue;
    const b=group[j],delta=sub(b.p,a.p),gap=-dot(delta,a.u);
    if(a.w===b.w||!imported(b.w)||a.w.assembly?.sourceRole!==b.w.assembly?.sourceRole||
      Math.abs(a.w.heightM-b.w.heightM)>EPS||Math.abs(a.half-b.half)>.001||
      profileDetails(a.w.assembly).role!==profileDetails(b.w.assembly).role||
      dot(a.u,b.u)>-.9999||gap<=EPS||gap>.08||Math.abs(dot(delta,a.n))>.002)continue;
    if([a,b].some(i=>(i.w.openings??[]).some(o=>(i.end==="start"?o.offsetM:i.len-o.offsetM-o.widthM)<.02)))continue;
    matches.push(j);
   }
   return matches;
  });
  for(let index=0;index<group.length;index++){
   const a=group[index],matches=continuations[index],j=matches[0];
   if(matches.length!==1||j<=index||continuations[j].length!==1||continuations[j][0]!==index)continue;
   const b=group[j],delta=sub(b.p,a.p),mid=add(a.p,delta,.5),l=add(mid,a.n,a.half),rr=add(mid,a.n,-a.half);
   // A third endpoint already on/inside the through-wall body is ambiguous
   // (it could be a true multiway junction). Only permit clearly separated,
   // approximately perpendicular branches on a real host face.
   const nearby=group.filter((c,k)=>k!==index&&k!==j&&c.w!==a.w&&c.w!==b.w&&
      Math.min(length(sub(c.p,a.p)),length(sub(c.p,b.p)))<=tolerance);
   if(nearby.some(c=>!imported(c.w)||Math.abs(dot(c.u,a.u))>.12||
      Math.abs(dot(sub(c.p,mid),a.n))<=a.half+EPS))continue;
   throughSeams.push({a,b,mid});
   for(const [i,p] of [[a,ordered(a,l,rr)],[b,ordered(b,rr,l)]] as const){
    const row=result.get(i.w.proposalId)??{};row[i.end]=p;result.set(i.w.proposalId,row);
   }
  }
  for(let index=0;index<group.length;index++){
   const a=group[index],peer=nearest[index];
   if(!peer||peer.j<index||nearest[peer.j]?.j!==index)continue;
   const b=peer.b;
   if(result.get(a.w.proposalId)?.[a.end]||result.get(b.w.proposalId)?.[b.end])continue;
   if(a.w.proposalId===b.w.proposalId||Math.abs(a.w.heightM-b.w.heightM)>EPS||profileDetails(a.w.assembly).role!==profileDetails(b.w.assembly).role)continue;
   const l=intersection(a,b,1),rr=intersection(a,b,-1);
   if(!l||!rr)continue;
   const pa=ordered(a,l,rr),pb=ordered(b,rr,l);
   // Reject inverted exterior design faces (same handedness when looking away
   // from the junction). A valid perimeter has opposite outward-facing sides.
   if(profileDetails(a.w.assembly).role==="external"){
    const side=(i:Incident)=>(wallAssembly(i.w.assembly).exteriorSide==="left"?1:-1)*(i.end==="start"?1:-1);
    if(side(a)===side(b))continue;
   }
   if(!clear(a,pa)||!clear(b,pb))continue;
   for(const [i,p] of [[a,pa],[b,pb]] as const){
    const row=result.get(i.w.proposalId)??{};row[i.end]=p;result.set(i.w.proposalId,row);
   }
  }
  for(const a of group){
   const prior=result.get(a.w.proposalId);
   if(prior?.[a.end]||!imported(a.w))continue;
   const candidates:Pair[]=[];
   for(const b of group){
    if(b.end!=="start"||a.w===b.w||!imported(b.w)||Math.abs(dot(a.u,b.u))>.12||b.w.heightM+EPS<a.w.heightM)continue;
    const rel=sub(a.p,b.p),along=dot(rel,b.u),across=dot(rel,b.n);
    if(along<a.half+.005||along>b.len-a.half-.005||Math.abs(across)<=b.half+EPS)continue;
    const side=Math.sign(across),den=dot(a.u,b.n);
    if(Math.abs(den)<.98)continue;
    const ray=(side*b.half-across)/den;
    if(ray>=-EPS||ray<-.12)continue;
    const points=[1,-1].map(sign=>{
     const q=add(a.p,a.n,sign*a.half);
     const t=(side*b.half-dot(sub(q,b.p),b.n))/den;
     return add(q,a.u,t);
    });
    const t=points.map(q=>dot(sub(q,b.p),b.u));
    if(Math.min(...t)<0||Math.max(...t)>b.len)continue;
    if((b.w.openings??[]).some(o=>o.offsetM<Math.max(...t)+.01&&o.offsetM+o.widthM>Math.min(...t)-.01))continue;
    if((a.w.openings??[]).some(o=>a.end==="start"?o.offsetM<.02:a.len-o.offsetM-o.widthM<.02))continue;
    candidates.push(ordered(a,points[0],points[1]));
   }
   // A T branch landing across a verified continuation seam has one host
   // face spanning both source wall segments. It cannot be matched to either
   // segment independently because its footprint crosses their endpoints.
   for(const seam of throughSeams){
    const {a:host,b:other,mid}=seam;
    if(a.w===host.w||a.w===other.w||Math.min(host.w.heightM,other.w.heightM)+EPS<a.w.heightM||
       Math.abs(dot(a.u,host.u))>.12)continue;
    const across=dot(sub(a.p,mid),host.n),den=dot(a.u,host.n);
    if(Math.abs(across)<=host.half+EPS||Math.abs(den)<.98)continue;
    const plane=Math.sign(across)*host.half,reach=(plane-across)/den;
    if(reach>=-EPS||reach<-.12)continue;
    const points=[1,-1].map(sign=>{
     const q=add(a.p,a.n,sign*a.half);
     return add(q,a.u,(plane-dot(sub(q,mid),host.n))/den);
    });
    const along=points.map(q=>dot(sub(q,mid),host.u)),lo=Math.min(...along),hi=Math.max(...along);
    // Must genuinely cross the seam, never compete with an ordinary host.
    if(lo>=-EPS||hi<=EPS)continue;
    const extents=[host,other].map(i=>dot(sub(add(i.p,i.u,i.len),mid),host.u));
    if(lo<Math.min(...extents)||hi>Math.max(...extents))continue;
    if([host,other].some(i=>{
     const axis=i.end==="start"?i.u:[-i.u[0],-i.u[1]] as PlanPoint;
     const offsets=points.map(q=>dot(sub(q,i.w.start),axis));
     return (i.w.openings??[]).some(o=>o.offsetM<Math.max(...offsets)+.01&&o.offsetM+o.widthM>Math.min(...offsets)-.01);
    }))continue;
    if((a.w.openings??[]).some(o=>(a.end==="start"?o.offsetM:a.len-o.offsetM-o.widthM)<.02))continue;
    candidates.push(ordered(a,points[0],points[1]));
   }
   if(candidates.length===1){const row=result.get(a.w.proposalId)??{};row[a.end]=candidates[0];result.set(a.w.proposalId,row);}
  }
 }
 return result;
}
