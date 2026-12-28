/** Moving and stretching walls the way a builder expects: walls stay square. A wall slides across its own line; the walls that meet it get
 * longer or shorter along theirs; a wall in line with it stays where it is, joined by a new square return. Local design only. */
import type {CeilingDraft,PlacedWall,PlanPoint} from "./buildPlacement.ts";
import {anyOpeningsClash} from "./openingOverlap.ts";
import {outlineArea} from "./localOutline.ts";
import {wallAssembly,isExteriorBoundaryWall} from "./wallProfiles.ts";

export type WallEnd="start"|"end";
export type OpeningMove={from:string;to:string;openingId:string};
export type SquareEdit={
 walls:PlacedWall[];
 /** How far each wall was carried, for the rooms beside it. */
 carried:{wall:PlacedWall;delta:PlanPoint}[];
 /** Distance each wall's start slid along its own line; fittings measured from the start stay where they were. */
 startShift:Map<string,number>;
 openings:OpeningMove[];
 removed:string[];
 added:string[];
 delta:PlanPoint;
};
export type SquareResult={edit:SquareEdit;reason?:undefined}|{edit:null;reason:string};
const MIN=.05,CROSSED=.17,EPS=1e-6;
const sub=(a:PlanPoint,b:PlanPoint):PlanPoint=>[a[0]-b[0],a[1]-b[1]];
const add=(a:PlanPoint,b:PlanPoint,k=1):PlanPoint=>[a[0]+b[0]*k,a[1]+b[1]*k];
const dot=(a:PlanPoint,b:PlanPoint)=>a[0]*b[0]+a[1]*b[1];
const cross=(a:PlanPoint,b:PlanPoint)=>a[0]*b[1]-a[1]*b[0];
const dist=(a:PlanPoint,b:PlanPoint)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const tidy=(p:PlanPoint):PlanPoint=>[Math.round(p[0]*1e6)/1e6,Math.round(p[1]*1e6)/1e6];
export const wallRun=(w:Pick<PlacedWall,"start"|"end">)=>{const length=dist(w.start,w.end),u:PlanPoint=length?[(w.end[0]-w.start[0])/length,(w.end[1]-w.start[1])/length]:[1,0];return {length,u,m:[-u[1],u[0]] as PlanPoint};};
const half=(w:PlacedWall)=>wallAssembly(w.assembly).thicknessMm/2000;
/** Walls read off a plan stop at each other's faces, so ends count as joined within the walls' own thickness. */
const reach=(a:PlacedWall,b:PlacedWall)=>Math.min(.2,half(a)+half(b)+.02);
const peers=(a:PlacedWall,b:PlacedWall)=>a.levelId===b.levelId&&a.scopeKey===b.scopeKey;
function along(host:PlacedWall,p:PlanPoint){const {length,u,m}=wallRun(host),v=sub(p,host.start);return {t:dot(v,u),off:dot(v,m),length};}
function touches(host:PlacedWall,p:PlanPoint,tol:number){const {t,off,length}=along(host,p);return Math.abs(off)<=tol&&t>=-tol&&t<=length+tol;}
/** A plan can run a wall a little past the corner it belongs to. */
const overshoots=(w:PlacedWall,p:PlanPoint,n:PlacedWall)=>wallRun(n).length>.5&&[w.start,w.end].some(q=>dist(p,q)<=.25&&touches(n,q,reach(n,w)));
const parallel=(a:PlacedWall,b:PlacedWall)=>Math.abs(cross(wallRun(a).u,wallRun(b).u))<CROSSED;

/** Every wall in one straight run with this one, through its joins. */
export function wallSide(walls:readonly PlacedWall[],id:string):string[]{
 const first=walls.find(w=>w.proposalId===id);if(!first)return [];
 const side=[first],line=first;
 for(let i=0;i<side.length;i++)for(const w of walls){
  if(side.includes(w)||!peers(w,line)||Math.abs(cross(wallRun(w).u,wallRun(line).u))>.05||isExteriorBoundaryWall(w)!==isExteriorBoundaryWall(line))continue;
  const tol=reach(w,side[i]);
  if([w.start,w.end].some(p=>[side[i].start,side[i].end].some(q=>dist(p,q)<=tol))&&Math.abs(along(line,[(w.start[0]+w.end[0])/2,(w.start[1]+w.end[1])/2]).off)<=tol)side.push(w);
 }
 return side.map(w=>w.proposalId);
}
/** What one drag takes with it: the wall's saved group, else its whole side when asked for, else just that piece. */
export function wallsToMove(walls:readonly PlacedWall[],id:string,whole=false):string[]{
 const wall=walls.find(w=>w.proposalId===id);if(!wall)return [];
 const group=wall.groupId?walls.filter(w=>w.groupId===wall.groupId&&peers(w,wall)).map(w=>w.proposalId):[id];
 return whole?[...new Set(group.flatMap(g=>wallSide(walls,g)))]:group;
}
function joinedTo(walls:readonly PlacedWall[],group:ReadonlySet<PlacedWall>){
 return walls.some(n=>!group.has(n)&&[...group].some(w=>peers(n,w)&&([n.start,n.end].some(p=>touches(w,p,reach(n,w)))||[w.start,w.end].some(p=>touches(n,p,reach(n,w))))));
}
/** A wall joined to others only moves square to itself. A loose wall moves freely. */
export function squareDelta(walls:readonly PlacedWall[],ids:readonly string[],delta:PlanPoint):PlanPoint{
 const group=walls.filter(w=>ids.includes(w.proposalId));if(!group.length||group.some(w=>!parallel(w,group[0])))return delta;
 if(!joinedTo(walls,new Set(group)))return delta;
 const {m}=wallRun(group.reduce((a,b)=>wallRun(a).length>=wallRun(b).length?a:b));return [m[0]*dot(delta,m),m[1]*dot(delta,m)];
}
/** Pull a move onto the line of another wall when it comes close, so pieces finish flush instead of a few millimetres out. */
export function flushDelta(walls:readonly PlacedWall[],ids:readonly string[],delta:PlanPoint,radius=.12):PlanPoint{
 const wall=walls.filter(w=>ids.includes(w.proposalId)).sort((a,b)=>wallRun(b).length-wallRun(a).length)[0];if(!wall||!(radius>0))return delta;
 const {m}=wallRun(wall),d=dot(delta,m);let best=d,gap=radius;
 for(const w of walls){
  if(ids.includes(w.proposalId)||!peers(w,wall)||Math.abs(cross(wallRun(w).u,wallRun(wall).u))>.02)continue;
  const line=dot(sub(w.start,wall.start),m)/2+dot(sub(w.end,wall.start),m)/2-dot(sub(wall.end,wall.start),m)/2;
  if(Math.abs(line)<.002)continue;
  if(Math.abs(line-d)<gap){gap=Math.abs(line-d);best=line;}
 }
 return best===d?delta:add(delta,m,best-d);
}
const crossesWall=(a:PlacedWall,b:PlacedWall)=>{
 const A=wallRun(a),B=wallRun(b),den=cross(A.u,B.u);if(Math.abs(den)<CROSSED)return false;
 const v=sub(b.start,a.start),t=cross(v,B.u)/den,s=cross(v,A.u)/den,tol=reach(a,b);
 return t>tol&&t<A.length-tol&&s>tol&&s<B.length-tol;
};
const liesOn=(a:PlacedWall,b:PlacedWall)=>{
 if(Math.abs(cross(wallRun(a).u,wallRun(b).u))>.05)return false;
 const p=along(a,b.start),q=along(a,b.end);if(Math.abs(p.off+q.off)/2>.04)return false;
 return Math.min(Math.max(p.t,q.t),p.length)-Math.max(Math.min(p.t,q.t),0)>reach(a,b);
};
function clash(before:readonly PlacedWall[],after:readonly PlacedWall[]):string|null{
 const old=new Map(before.map(w=>[w.proposalId,w])),changed=after.filter(w=>old.get(w.proposalId)!==w);
 for(const a of changed)for(const b of after){
  if(a===b||!peers(a,b))continue;const p=old.get(a.proposalId),q=old.get(b.proposalId);
  if(crossesWall(a,b)&&!(p&&q&&crossesWall(p,q)))return "Another wall is in the way.";
  if(liesOn(a,b)&&!(p&&q&&liesOn(p,q)))return "That would sit on top of another wall.";
 }
 return null;
}
type Mutable={w:PlacedWall;start:PlanPoint;end:PlanPoint;rigid:PlanPoint;openings:PlacedWall["openings"]};
/** Finish an edit: openings stay where they are in the building, one passed by a sliding join goes to the wall on the other side of it. */
function settle(before:readonly PlacedWall[],moved:Map<string,Mutable>,extra:PlacedWall[],carried:SquareEdit["carried"],delta:PlanPoint):SquareResult{
 const openings:OpeningMove[]=[],startShift=new Map<string,number>(),removed:string[]=[],out=new Map<string,PlacedWall>();
 const state=[...moved.values()].map(s=>{
  const old=wallRun(s.w),shift=dot(sub(s.start,add(s.w.start,s.rigid)),old.u);if(Math.abs(shift)>EPS)startShift.set(s.w.proposalId,shift);
  return {...s,old,length:dot(sub(s.end,s.start),old.u),shift,kept:[] as PlacedWall["openings"]};
 });
 for(const s of state)for(const o of s.w.openings){
  const from=o.offsetM-s.shift;
  if(from>=-EPS&&from+o.widthM<=s.length+EPS){s.kept.push({...o,offsetM:Math.max(0,from)});continue;}
  const centre=add(add(s.w.start,s.rigid),s.old.u,o.offsetM+o.widthM/2);
  const next=state.find(n=>n!==s&&n.length>MIN&&isExteriorBoundaryWall(n.w)===isExteriorBoundaryWall(s.w)&&Math.abs(cross(n.old.u,s.old.u))<.05&&(()=>{const t=dot(sub(centre,n.start),n.old.u),off=Math.abs(cross(n.old.u,sub(centre,n.start)));return off<=reach(n.w,s.w)&&t>=o.widthM/2-EPS&&t<=n.length-o.widthM/2+EPS;})());
  if(!next)return {edit:null,reason:o.openingKind==="window"?"A window is in the way.":"A door or opening is in the way."};
  const t=dot(sub(centre,next.start),next.old.u);next.kept.push({...o,offsetM:Math.max(0,t-o.widthM/2)});
  openings.push({from:s.w.proposalId,to:next.w.proposalId,openingId:o.openingId});
 }
 for(const s of state){
  const start=tidy(s.start),end=tidy(s.end),length=dist(start,end);
  if(s.w.heightM&&s.kept.length&&(anyOpeningsClash(s.kept)||s.length<=0))return {edit:null,reason:"A door or window is in the way."};
  if(length<MIN-EPS){
   if(s.kept.length||s.w.openings.length||length>.012)return {edit:null,reason:"That leaves a wall too short to build."};
   removed.push(s.w.proposalId);continue;
  }
  if(length>200||[...start,...end].some(v=>!Number.isFinite(v)||Math.abs(v)>10000))return {edit:null,reason:"That is outside the drawing area."};
  // the side of a return that faces outdoors swaps by itself when it is pushed through to the other direction
  out.set(s.w.proposalId,{...s.w,start,end,openings:s.kept.sort((a,b)=>a.offsetM-b.offsetM)});
 }
 const gone=new Set(removed),walls=[...before.filter(w=>!gone.has(w.proposalId)).map(w=>out.get(w.proposalId)??w),...extra];
 const problem=clash(before,walls);if(problem)return {edit:null,reason:problem};
 return {edit:{walls,carried,startShift,openings,removed,added:extra.map(w=>w.proposalId),delta}};
}
function newId(walls:readonly PlacedWall[],extra:readonly PlacedWall[],base:string){
 const root=base.replace(/~return-\d+$/,"").slice(0,120);
 for(let i=1;;i++){const id=root+"~return-"+i;if(!walls.some(w=>w.proposalId===id)&&!extra.some(w=>w.proposalId===id))return id;}
}
export function moveWalls(walls:readonly PlacedWall[],ids:readonly string[],wanted:PlanPoint):SquareResult{
 const group=new Set(walls.filter(w=>ids.includes(w.proposalId)));
 if(!group.size||group.size!==new Set(ids).size)return {edit:null,reason:"That wall is no longer there."};
 if(!wanted.every(Number.isFinite))return {edit:null,reason:"Enter a distance."};
 const d=squareDelta(walls,ids,wanted);if(Math.hypot(...d)<5e-4)return {edit:null,reason:"This wall only moves square to itself."};
 const moved=new Map<string,Mutable>(),extra:PlacedWall[]=[];
 const edit=(w:PlacedWall)=>{let s=moved.get(w.proposalId);if(!s){s={w,start:w.start,end:w.end,rigid:[0,0],openings:w.openings};moved.set(w.proposalId,s);}return s;};
 for(const w of group){const s=edit(w);s.start=add(w.start,d);s.end=add(w.end,d);s.rigid=d;}
 const others=walls.filter(w=>!group.has(w)&&[...group].some(g=>peers(g,w)));
 // walls in line with a moved one stay put: list them at each of its ends
 const inLine=(w:PlacedWall,end:WallEnd)=>others.filter(n=>peers(n,w)&&parallel(n,w)&&[n.start,n.end].some(p=>dist(p,w[end])<=reach(n,w)));
 const across=(w:PlacedWall)=>dot(d,wallRun(w).m);
 // 1. walls that meet a moved one reach out to it, or draw back, along their own line
 for(const n of others)for(const end of ["start","end"] as const){
  const p=n[end],hosts=[...group].filter(w=>peers(w,n)&&!parallel(w,n)&&(touches(w,p,reach(n,w))||overshoots(w,p,n))).sort((a,b)=>Math.abs(along(a,p).off)-Math.abs(along(b,p).off));
  const w=hosts[0];if(!w)continue;
  // a partition never pulls an outside corner apart
  if(!isExteriorBoundaryWall(w)&&isExteriorBoundaryWall(n)&&others.some(o=>o!==n&&peers(o,n)&&isExteriorBoundaryWall(o)&&!parallel(o,n)&&(touches(o,p,reach(o,n))||overshoots(o,p,n))))continue;
  const m=wallRun(w).m,u=wallRun(n).u,step=dot(d,m)/dot(u,m);if(Math.abs(step)<EPS)continue;
  const shortens=end==="end"?step<0:step>0;
  const corner=(["start","end"] as const).find(e=>dist(w[e],p)<=reach(n,w)*1.5);
  if(corner&&inLine(w,corner).length){
   // a wall of the same sort is the return already and the moved wall slides along it; a partition only gives way to a new outside return
   const partition=isExteriorBoundaryWall(w)&&!isExteriorBoundaryWall(n);if(shortens!==partition)continue;
  }
  const s=edit(n);s[end]=add(n[end],u,step);
  const far=wallRun(n).length+(end==="end"?step:-step);
  if(far<-.012){
   // pushed right through a plain return: it now runs the other way. Anything else is in the way.
   const free=!n.openings.length&&!others.some(o=>o!==n&&peers(o,n)&&!parallel(o,w)&&[o.start,o.end].some(q=>dist(q,n[end==="end"?"start":"end"])<=reach(o,n)));
   if(!free)return {edit:null,reason:"The next wall is in the way."};
  }
 }
 // 2. an angled wall keeps its angle: the moved wall's end runs along to meet it
 for(const w of group)for(const end of ["start","end"] as const){
  const u=wallRun(w).u,p=w[end];
  for(const n of others){
   if(!peers(n,w)||parallel(n,w)||!touches(n,p,reach(n,w))&&![n.start,n.end].some(q=>dist(q,p)<=reach(n,w)))continue;
   const nm=wallRun(n).m,s=-dot(d,nm)/dot(u,nm);
   if(Math.abs(s)>EPS){const e=edit(w);e[end]=add(add(w[end],d),u,s);}
   break;
  }
 }
 // 3. where an in-line wall stayed behind, a square return joins the two
 for(const w of group)for(const end of ["start","end"] as const){
  if(Math.abs(across(w))<EPS)continue;const left=inLine(w,end);if(!left.length)continue;
  const q=w[end],to=moved.get(w.proposalId)![end];
  const now=others.filter(n=>peers(n,w)&&!parallel(n,w)).map(n=>{const s=moved.get(n.proposalId);return s?{...n,start:s.start,end:s.end}:n;});
  const cover=now.filter(n=>dist(n.start,n.end)>=MIN&&touches(n,q,reach(n,w))&&(isExteriorBoundaryWall(n)||!isExteriorBoundaryWall(w)));
  if(cover.some(n=>touches(n,to,reach(n,w))))continue;
  // a short stub pointing the right way is lengthened by starting the return at its tip
  const stub=cover.find(n=>dot(sub(dist(n.start,q)>dist(n.end,q)?n.start:n.end,q),d)>0),from=stub?(dist(stub.start,q)>dist(stub.end,q)?stub.start:stub.end):q;
  if(dist(from,to)<MIN)continue;
  if(stub&&!stub.openings.length&&!others.some(o=>o.proposalId!==stub.proposalId&&peers(o,w)&&[o.start,o.end].some(p=>dist(p,from)<=reach(o,w)))){
   const s=edit(walls.find(x=>x.proposalId===stub.proposalId)!);s[dist(stub.start,q)>dist(stub.end,q)?"start":"end"]=to;continue;
  }
  const a=wallAssembly(w.assembly),run=wallRun(w),out:PlanPoint=end==="end"?run.u:[-run.u[0],-run.u[1]];
  // outdoors is on the wall's outer face: left of start→end is (dz,-dx)
  const outer:PlanPoint=a.exteriorSide==="left"?[-run.m[0],-run.m[1]]:run.m;
  const face=dot(d,outer)>0?out:[-out[0],-out[1]] as PlanPoint,r=wallRun({start:from,end:to});
  const heightM=end==="end"?w.endHeightM??w.heightM:w.heightM;
  const {endHeightM:_e,groupId:_g,...plain}=w;
  extra.push({...plain,proposalId:newId(walls,extra,w.proposalId),start:tidy(from),end:tidy(to),heightM,openings:[],
   ...(w.assembly?{assembly:{...a,exteriorSide:dot(face,[-r.m[0],-r.m[1]])>0?"left":"right"}}:{})});
 }
 return settle(walls,moved,extra,[...group].map(wall=>({wall,delta:d})),d);
}
/** The walls a pull on this end carries along. */
export function stretchCarries(walls:readonly PlacedWall[],id:string,end:WallEnd,whole=false):string[]{
 const wall=walls.find(w=>w.proposalId===id);if(!wall)return [];
 const joined=walls.filter(n=>n!==wall&&peers(n,wall)&&!parallel(n,wall)&&touches(n,wall[end],reach(n,wall)));
 return [...new Set(joined.flatMap(n=>wallsToMove(walls,n.proposalId,whole)))].filter(n=>n!==id);
}
/** Pull one end of a wall in or out along its own line. Whatever it is joined to at that end goes with it. */
export function stretchWall(walls:readonly PlacedWall[],id:string,end:WallEnd,distance:number,whole=false):SquareResult{
 const wall=walls.find(w=>w.proposalId===id);if(!wall)return {edit:null,reason:"That wall is no longer there."};
 if(!Number.isFinite(distance)||Math.abs(distance)<5e-4)return {edit:null,reason:"Enter a distance."};
 const {u,length}=wallRun(wall),out:PlanPoint=end==="end"?u:[-u[0],-u[1]],d:PlanPoint=[out[0]*distance,out[1]*distance],q=wall[end];
 if(length+distance<MIN)return {edit:null,reason:"That leaves a wall too short to build."};
 const near=walls.filter(n=>n!==wall&&peers(n,wall));
 const joined=stretchCarries(walls,id,end,whole);
 if(joined.length)return moveWalls(walls,joined,d);
 const moved=new Map<string,Mutable>();
 const put=(w:PlacedWall,e:WallEnd)=>{const s:Mutable={w,start:w.start,end:w.end,rigid:[0,0],openings:w.openings};s[e]=add(w[e],d);moved.set(w.proposalId,s);};
 put(wall,end);
 for(const n of near)if(parallel(n,wall))for(const e of ["start","end"] as const)if(dist(n[e],q)<=reach(n,wall)){put(n,e);if(wallRun(n).length-distance<MIN)return {edit:null,reason:"The next wall is in the way."};}
 return settle(walls,moved,[],[],d);
}
/** The furthest part of a move that can be built, in 10 mm steps, with what stopped it. */
export function furthest(run:(k:number)=>SquareResult,distance:number):{result:SquareResult;stopped?:string}{
 const full=run(1);if(full.edit)return {result:full};
 let lo=0,hi=Math.floor(Math.abs(distance)*100),best:SquareResult|null=null;const total=Math.abs(distance)*100;
 while(lo<hi){const mid=Math.ceil((lo+hi)/2),r=run(mid/total);if(r.edit){lo=mid;best=r;}else hi=mid-1;}
 return best?{result:best,stopped:full.reason}:{result:full};
}

/** Carry the edge of a room, floor or roof outline that runs beside moved walls. Only the part beside them moves; square steps are left at each side. */
export function carryOutline(points:readonly PlanPoint[],wall:PlacedWall,delta:PlanPoint):PlanPoint[]|null{
 const {length,u,m}=wallRun(wall),across=dot(delta,m);if(Math.abs(across)<EPS)return null;
 const near=half(wall)+.09,n=points.length,turn=points.reduce((a,p,i)=>a+cross(p,points[(i+1)%n]),0)>0?1:-1;
 const at=(p:PlanPoint)=>({t:dot(sub(p,wall.start),u),off:dot(sub(p,wall.start),m)});
 const beside=(a:PlanPoint,b:PlanPoint)=>{const e=wallRun({start:a,end:b});return e.length>.02&&Math.abs(cross(e.u,u))<.05;};
 const out:PlanPoint[]=[];let changed=false;
 const ends=points.map((a,i)=>{
  const b=points[(i+1)%n];if(!beside(a,b))return null;
  const p=at(a),q=at(b);if(Math.abs(p.off)>near||Math.abs(q.off)>near)return null;
  const lo=Math.max(0,Math.min(p.t,q.t)),hi=Math.min(length,Math.max(p.t,q.t));if(hi-lo<Math.min(.1,length*.5))return null;
  // inside of the room is to the left (turn>0) of a→b; growing away from it leaves room for the return wall's own thickness
  const e=wallRun({start:a,end:b}).u,outward:PlanPoint=turn>0?[e[1],-e[0]]:[-e[1],e[0]],inset=Math.min(near,Math.abs(p.off+q.off)/2)*(dot(delta,outward)>0?-1:1);
  const forward=q.t>p.t,snap=near+.02;
  const first=forward?0-inset:length+inset,last=forward?length+inset:0-inset;
  const wholeStart=forward?p.t>=-snap:p.t<=length+snap,wholeEnd=forward?q.t<=length+snap:q.t>=-snap;
  const point=(t:number):PlanPoint=>{const k=(t-p.t)/(q.t-p.t);return [a[0]+(b[0]-a[0])*k,a[1]+(b[1]-a[1])*k];};
  return {from:wholeStart?null:point(first),to:wholeEnd?null:point(last)};
 });
 /** Where a whole corner goes: along the edge beside it when that edge crosses the wall, else straight across with a step. */
 const slide=(p:PlanPoint,other:PlanPoint):PlanPoint|null=>{const e=wallRun({start:p,end:other}).u,c=dot(e,m);return Math.abs(c)<CROSSED?null:add(p,e,across/c);};
 const step:PlanPoint=[m[0]*across,m[1]*across];
 for(let i=0;i<n;i++){
  const p=points[i],prev=(i+n-1)%n,came=ends[prev],goes=ends[i];
  const arrives=!!came&&!came.to,leaves=!!goes&&!goes.from;
  if(arrives&&leaves)out.push(add(p,step));
  else if(leaves){const s=slide(p,points[prev]);if(s)out.push(s);else out.push(p,add(p,step));}
  else if(arrives){const s=slide(p,points[(i+1)%n]);if(s)out.push(s);else out.push(add(p,step),p);}
  else out.push(p);
  if(goes){changed=true;if(goes.from)out.push(goes.from,add(goes.from,step));if(goes.to)out.push(add(goes.to,step),goes.to);}
 }
 return changed?cleanOutline(out):null;
}
export function cleanOutline(points:readonly PlanPoint[]):PlanPoint[]{
 let ring=points.map(p=>[Math.round(p[0]*1e4)/1e4,Math.round(p[1]*1e4)/1e4] as PlanPoint);
 for(let again=true;again&&ring.length>3;){
  again=false;
  for(let i=0;i<ring.length&&ring.length>3;i++){
   const a=ring[(i+ring.length-1)%ring.length],p=ring[i],b=ring[(i+1)%ring.length],l=dist(a,b);
   if(dist(a,p)<.002||(l>.001?Math.abs(cross(sub(p,a),sub(b,a)))/l<.001:true)){ring=ring.filter((_,k)=>k!==i);again=true;break;}
  }
 }
 return ring;
}
/** Adjoining moved pieces act as one length, so no step is left between them. */
export function carriedRuns(carried:SquareEdit["carried"]):SquareEdit["carried"]{
 const runs:SquareEdit["carried"]=[];
 for(const c of carried){
  const same=runs.find(r=>peers(r.wall,c.wall)&&Math.abs(cross(wallRun(r.wall).u,wallRun(c.wall).u))<.05&&[c.wall.start,c.wall.end].some(p=>[r.wall.start,r.wall.end].some(q=>dist(p,q)<=reach(r.wall,c.wall))));
  if(!same){runs.push({...c});continue;}
  const ts=[same.wall.start,same.wall.end,c.wall.start,c.wall.end].map(p=>({p,t:along(same.wall,p).t})).sort((a,b)=>a.t-b.t);
  same.wall={...same.wall,start:ts[0].p,end:ts[3].p};
 }
 return runs.length<carried.length?carriedRuns(runs):runs;
}
export function carryPolygons(points:readonly PlanPoint[],edit:SquareEdit):PlanPoint[]|null{
 let ring=points.map(p=>[...p] as PlanPoint),changed=false;
 for(const c of carriedRuns(edit.carried)){const next=carryOutline(ring,c.wall,c.delta);if(next&&outlineArea(next)!==null){ring=next;changed=true;}}
 return changed?ring:null;
}
export function carryCeilings(ceilings:CeilingDraft[],edit:SquareEdit,valid:(c:CeilingDraft)=>boolean):CeilingDraft[]{
 let any=false;
 const next=ceilings.map(c=>{
  const own=edit.carried.filter(k=>k.wall.scopeKey===c.scopeKey&&k.wall.levelId===c.levelId);if(!own.length)return c;
  const x0=Math.min(c.start[0],c.end[0]),x1=Math.max(c.start[0],c.end[0]),z0=Math.min(c.start[1],c.end[1]),z1=Math.max(c.start[1],c.end[1]);
  const ring=carryPolygons(c.polygon??[[x0,z0],[x1,z0],[x1,z1],[x0,z1]],{...edit,carried:own});if(!ring)return c;
  const xs=ring.map(p=>p[0]),zs=ring.map(p=>p[1]),start:PlanPoint=[Math.min(...xs),Math.min(...zs)],end:PlanPoint=[Math.max(...xs),Math.max(...zs)];
  const rect=!c.polygon&&ring.length===4&&ring.every(p=>(p[0]===start[0]||p[0]===end[0])&&(p[1]===start[1]||p[1]===end[1]));
  const {polygon:_,...plain}=c,made:CeilingDraft={...plain,start,end,...(rect?{}:{polygon:ring})};
  if(!valid(made))return c;any=true;return made;
 });
 return any?next:ceilings;
}

/** Straighten walls that are nearly square to the building and close the small gaps at their joins. */
export function squareUpWalls(walls:readonly PlacedWall[],level:string,scope:string,ids?:readonly string[]):{walls:PlacedWall[];squared:number;furthestM:number}|null{
 const own=walls.filter(w=>w.levelId===level&&w.scopeKey===scope&&wallRun(w).length>=MIN);if(!own.length)return null;
 // the building's own direction: the length-weighted average, folded into one quarter turn
 let c=0,s=0;for(const w of own){const {u,length}=wallRun(w),a=4*Math.atan2(u[1],u[0]);c+=length*Math.cos(a);s+=length*Math.sin(a);}
 let turn=Math.atan2(s,c)/4;if(Math.abs(turn)<.6*Math.PI/180)turn=0;
 const ex:PlanPoint=[Math.cos(turn),Math.sin(turn)],ez:PlanPoint=[-ex[1],ex[0]];
 const chosen=(w:PlacedWall)=>!ids||ids.includes(w.proposalId);
 const kind=(w:PlacedWall):0|1|null=>{ // 0: runs along ex, 1: runs along ez
  const {u,length}=wallRun(w),x=Math.abs(dot(u,ex)),z=Math.abs(dot(u,ez)),off=Math.min(x,z);
  return off<Math.sin(5*Math.PI/180)||off*length<=.11&&off<.36?x>z?0:1:null;
 };
 // ends that meet share one point; each wall ties the points on it to one line
 const nodes:{p:PlanPoint;ends:{w:PlacedWall;end:WallEnd}[]}[]=[];
 for(const w of own)for(const end of ["start","end"] as const){
  const n=nodes.find(n=>n.ends.some(e=>e.w!==w&&dist(e.w[e.end],w[end])<=Math.min(.12,reach(e.w,w))));
  if(n)n.ends.push({w,end});else nodes.push({p:w[end],ends:[{w,end}]});
 }
 const parent=nodes.flatMap((_,i)=>[2*i,2*i+1]);const root=(i:number):number=>parent[i]===i?i:(parent[i]=root(parent[i]));
 const nodeOf=(w:PlacedWall,end:WallEnd)=>nodes.findIndex(n=>n.ends.some(e=>e.w===w&&e.end===end));
 const lines=own.filter(w=>kind(w)!==null&&chosen(w));
 for(const w of lines){const k=kind(w)!;const a=nodeOf(w,"start"),b=nodeOf(w,"end");parent[root(2*a+(k?0:1))]=root(2*b+(k?0:1));}
 for(const w of lines)for(const n of nodes){ // an end that stops against the middle of this wall
  if(n.ends.some(e=>e.w===w))continue;const k=kind(w)!;
  if(n.ends.some(e=>{if(parallel(e.w,w))return false;const {t,off,length}=along(w,e.w[e.end]);return Math.abs(off)<=reach(e.w,w)&&t>0&&t<length;}))parent[root(2*nodes.indexOf(n)+(k?0:1))]=root(2*nodeOf(w,"start")+(k?0:1));
 }
 const sum=new Map<number,{v:number;n:number}>();
 nodes.forEach((n,i)=>{for(const e of n.ends)for(const k of [0,1] as const){
  const r=root(2*i+k),weight=.001+(kind(e.w)===(k?0:1)?wallRun(e.w).length:0),v=dot(e.w[e.end],k?ez:ex),t=sum.get(r)??{v:0,n:0};t.v+=v*weight;t.n+=weight;sum.set(r,t);
 }});
 const at=(i:number):PlanPoint=>{const x=sum.get(root(2*i))!,z=sum.get(root(2*i+1))!,a=x.v/x.n,b=z.v/z.n;const p=add([ex[0]*a,ex[1]*a],ez,b);return [Math.round(p[0]*1000)/1000,Math.round(p[1]*1000)/1000];};
 let squared=0,furthestM=0;const next:PlacedWall[]=[];
 for(const w of walls){
  if(!own.includes(w)){next.push(w);continue;}
  const start=at(nodeOf(w,"start")),end=at(nodeOf(w,"end")),length=dist(start,end),old=wallRun(w).length;
  const move=Math.max(dist(start,w.start),dist(end,w.end));if(move<5e-4){next.push(w);continue;}
  if(length<MIN){if(w.openings.length)return null;squared++;continue;}
  if(dot(sub(end,start),sub(w.end,w.start))<=0)return null;
  const shift=dot(sub(start,w.start),wallRun(w).u);
  const openings=w.openings.map(o=>({...o,offsetM:Math.max(0,Math.min(length-o.widthM,o.offsetM-shift))}));
  if(openings.some(o=>o.offsetM<0||o.widthM>length+EPS)||anyOpeningsClash(openings)||old<MIN)return null;
  furthestM=Math.max(furthestM,move);squared++;next.push({...w,start,end,openings:openings.map(o=>({...o,offsetM:Math.max(0,o.offsetM)}))});
 }
 return squared&&!clash(walls,next)?{walls:next,squared,furthestM}:null;
}
