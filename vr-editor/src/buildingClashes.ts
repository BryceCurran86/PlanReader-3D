/** Finds what gets in the way of what before it is built, from the same timbers, pipes and fittings the 3D view draws.
 * A guide for the builder: it works from the drawn sizes and does not check strength. */
import type {CeilingDraft,PlacedWall,PlanPoint} from "./buildPlacement.ts";
import {planLength,wallHeightAt} from "./buildPlacement.ts";
import type {DraftShell} from "./connectedDraftShell.ts";
import {wallTimbers} from "./buildScene.ts";
import {featureCeilingMembers,shellTimbers} from "./constructionFrameVisual.ts";
import type {PlacedItem,Vector} from "./itemPlacement.ts";
import {getCatalogueItem} from "./itemCatalogue.ts";
import type {ServiceRoute} from "./serviceRouteStudy.ts";
import {localDoorMotion,swingLeafSpan} from "./localDoorMotion.ts";
import {wallAssembly,profileDetails} from "./wallProfiles.ts";
import {wallRun} from "./squareWallEdit.ts";
export type Clash={id:string;level:"clash"|"check";title:string;detail:string;at:Vector};
type Timber={a:Vector;b:Vector;width:number;depth:number;name:string};
const mm=(n:number)=>Math.round(n*1000)+" mm";
const flat=(a:readonly number[],b:readonly number[])=>Math.hypot(a[0]-b[0],a[a.length-1]-b[b.length-1]);
/** Closest points of two straight pieces. */
function nearest(p1:Vector,q1:Vector,p2:Vector,q2:Vector){
 const d1=[0,1,2].map(i=>q1[i]-p1[i]),d2=[0,1,2].map(i=>q2[i]-p2[i]),r=[0,1,2].map(i=>p1[i]-p2[i]),dot=(a:number[],b:number[])=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2],c01=(n:number)=>Math.max(0,Math.min(1,n));
 const a=dot(d1,d1),e=dot(d2,d2),f=dot(d2,r);let s=0,t=0;
 if(a<1e-9&&e<1e-9){}else if(a<1e-9)t=c01(f/e);else{const c=dot(d1,r);if(e<1e-9)s=c01(-c/a);else{const b=dot(d1,d2),den=a*e-b*b;s=den>1e-9?c01((b*f-c*e)/den):0;t=(b*s+f)/e;if(t<0){t=0;s=c01(-c/a);}else if(t>1){t=1;s=c01((b-c)/a);}}}
 const p=[0,1,2].map(i=>p1[i]+d1[i]*s) as unknown as Vector,q=[0,1,2].map(i=>p2[i]+d2[i]*t) as unknown as Vector;return {gap:Math.hypot(p[0]-q[0],p[1]-q[1],p[2]-q[2]),at:p};
}
type Box={id:string;name:string;min:Vector;max:Vector;corners:PlanPoint[]};
function fittingBox(p:PlacedItem):Box|null{
 const item=getCatalogueItem(p.itemId),v=item?.visual;if(!item||v?.kind!=="fixture"||p.target!=="floor")return null;
 const {widthM:w,heightM:h,depthM:d}=p.cabinet??p.fixtureSize??v,a=(p.rotationDeg??p.turn*90)*Math.PI/180,c=Math.cos(a),s=Math.sin(a);if(![w,h,d].every(n=>n>0))return null;
 const corners=([[-w/2,-d/2],[w/2,-d/2],[w/2,d/2],[-w/2,d/2]] as PlanPoint[]).map(([x,z])=>[p.point[0]+x*c+z*s,p.point[2]-x*s+z*c] as PlanPoint),xs=corners.map(q=>q[0]),zs=corners.map(q=>q[1]);
 return {id:p.id,name:item.label.split(" · ")[0],min:[Math.min(...xs),p.point[1],Math.min(...zs)],max:[Math.max(...xs),p.point[1]+h,Math.max(...zs)],corners};
}
/** How far two boxes on the floor push into each other, whichever way they are turned. */
function overlap(a:readonly PlanPoint[],b:readonly PlanPoint[]):number{
 let least=Infinity;for(const ring of [a,b])for(let i=0;i<ring.length;i++){
  const p=ring[i],q=ring[(i+1)%ring.length],l=Math.hypot(q[0]-p[0],q[1]-p[1]);if(l<1e-6)continue;const n=[-(q[1]-p[1])/l,(q[0]-p[0])/l],on=(r:readonly PlanPoint[])=>{const v=r.map(k=>k[0]*n[0]+k[1]*n[1]);return [Math.min(...v),Math.max(...v)];};
  const [a0,a1]=on(a),[b0,b1]=on(b);least=Math.min(least,Math.min(a1,b1)-Math.max(a0,b0));if(least<=0)return 0;
 }return least;
}
const beamName=(t:{a:Vector;b:Vector})=>Math.abs(t.b[1]-t.a[1])<.02?"bottom chord":flat(t.a,t.b)<.02?"upright":"sloping member";
export type ClashInput={walls:readonly PlacedWall[];ceilings:readonly CeilingDraft[];items:readonly PlacedItem[];routes:readonly ServiceRoute[];shell:DraftShell|null;levelId:string|null};
export function buildingClashes({walls:all,ceilings,items,routes,shell,levelId}:ClashInput):Clash[]{
 const walls=all.filter(w=>w.levelId===levelId),own=ceilings.filter(c=>c.levelId===levelId),out:Clash[]=[],seen=new Set<string>();
 const add=(c:Clash)=>{if(!seen.has(c.id)&&out.length<200){seen.add(c.id);out.push(c);}};
 const on=(w:PlacedWall,t:number,y:number):Vector=>{const {u}=wallRun(w);return [w.start[0]+u[0]*t,y,w.start[1]+u[1]*t];};
 const studs=walls.map(w=>({w,timbers:wallTimbers(w)}));
 const roof:Timber[]=shell?shellTimbers(shell).map(m=>({...m,name:"truss "+beamName(m)})):[];
 const battens:Timber[]=own.flatMap(c=>featureCeilingMembers(c).map(m=>({...m,name:"ceiling batten"})));
 const framed=(w:PlacedWall)=>profileDetails(w.assembly).core!=="masonry";
 // doors and windows against the walls around them
 for(const w of walls){
  const {length,u}=wallRun(w),name=(o:PlacedWall["openings"][number])=>o.openingKind==="window"?"window":o.openingKind==="door"?"door":"opening";
  for(const o of w.openings){
   const mid=on(w,o.offsetM+o.widthM/2,o.sillHeightM+o.heightM/2),n=name(o);
   for(const x of walls){if(x===w)continue;
    for(const p of [x.start,x.end]){const v=[p[0]-w.start[0],p[1]-w.start[1]],t=v[0]*u[0]+v[1]*u[1],off=Math.abs(-v[0]*u[1]+v[1]*u[0]),half=wallAssembly(x.assembly).thicknessMm/2000;
     const across=Math.abs(wallRun(x).u[0]*u[1]-wallRun(x).u[1]*u[0]);if(off>half+.12||across<.5||t<-.3||t>length+.3)continue;
     const gap=Math.max(o.offsetM-t,t-o.offsetM-o.widthM)-half;
     if(gap<-.02)add({id:"land"+o.openingId,level:gap<-.06?"clash":"check",title:`A wall runs into ${n==="opening"?"an":"a"} ${n}`,detail:`It covers ${mm(Math.min(-gap,2*half))} of the ${n}. Move the wall or the ${n}.`,at:mid});
     else if(framed(w)&&gap<.075)add({id:["tight",o.openingId,t<o.offsetM+o.widthM/2].join(),level:"check",title:`Tight corner beside ${n==="opening"?"an":"a"} ${n}`,detail:`Only ${mm(Math.max(0,gap))} between the ${n} and the next wall. The studs each side and the architrave need about 80 mm.`,at:mid});}}
   const top=Math.min(wallHeightAt(w,o.offsetM),wallHeightAt(w,o.offsetM+o.widthM))-o.sillHeightM-o.heightM,need=.09+Math.max(.09,o.widthM/12);
   if(framed(w)&&o.widthM>.6&&top<need)add({id:"lintel"+o.openingId,level:top<.09?"clash":"check",title:`Little room for a lintel over ${n==="opening"?"an":"a"} ${n}`,detail:`There is ${mm(Math.max(0,top))} above this ${mm(o.widthM)} wide ${n}. The top plates take 90 mm and a lintel about ${mm(need-.09)}.`,at:mid});
  }
 }
 // door leaves and cupboards
 const boxes=items.map(fittingBox).filter((b):b is Box=>!!b);
 for(const w of walls)for(const o of w.openings){
  const swing=o.openingKind==="door"&&(o.doorMechanism??"swing")==="swing"?localDoorMotion(w,o,wallAssembly(w.assembly).thicknessMm/2000):null;
  if(o.openingKind==="door"){
   const m=wallRun(w).m,half=wallAssembly(w.assembly).thicknessMm/2000,a=on(w,o.offsetM+.05,0),b=on(w,o.offsetM+o.widthM-.05,0),reach=half+.35;
   const way:PlanPoint[]=[[a[0]-m[0]*reach,a[2]-m[1]*reach],[b[0]-m[0]*reach,b[2]-m[1]*reach],[b[0]+m[0]*reach,b[2]+m[1]*reach],[a[0]+m[0]*reach,a[2]+m[1]*reach]];
   for(const f of boxes){const by=f.min[1]<1.9&&f.max[1]>.15?overlap(way,f.corners):0;if(by>.08)add({id:["way",o.openingId,f.id].join(),level:"clash",title:`${f.name} blocks a doorway`,detail:`It stands ${mm(by)} into the way through. Move it along the wall.`,at:[(f.min[0]+f.max[0])/2,1,(f.min[2]+f.max[2])/2]});}
  }
  if(!swing)continue;
  const leaf=swingLeafSpan(o).width,{u}=wallRun(w),shut=(o.doorHingeEnd==="end"?-1:1),dir=[u[0]*shut,u[1]*shut],q=swing.angle;
  const ring:PlanPoint[]=[[swing.pivot[0],swing.pivot[2]]];for(let i=0;i<=6;i++){const r=-q*i/6,c=Math.cos(r),s=Math.sin(r);ring.push([swing.pivot[0]+leaf*(dir[0]*c-dir[1]*s),swing.pivot[2]+leaf*(dir[0]*s+dir[1]*c)]);}
  for(const f of boxes){const by=f.min[1]<o.heightM&&f.max[1]>.05?overlap(ring,f.corners):0;if(by>.05)add({id:["swing",o.openingId,f.id].join(),level:"clash",title:`A door hits the ${f.name.toLowerCase()}`,detail:`The door cannot open all the way. They overlap by ${mm(by)}. Move it, turn the door round, or use a slider.`,at:[(f.min[0]+f.max[0])/2,1,(f.min[2]+f.max[2])/2]});}
 }
 // fittings against windows and each other
 for(const f of boxes)for(const w of walls)for(const o of w.openings){
  if(o.openingKind!=="window"||f.max[1]<=o.sillHeightM+.03)continue;const m=wallRun(w).m,half=wallAssembly(w.assembly).thicknessMm/2000+.25,a=on(w,o.offsetM,0),b=on(w,o.offsetM+o.widthM,0);
  const by=overlap([[a[0]-m[0]*half,a[2]-m[1]*half],[b[0]-m[0]*half,b[2]-m[1]*half],[b[0]+m[0]*half,b[2]+m[1]*half],[a[0]+m[0]*half,a[2]+m[1]*half]],f.corners);
  if(by>.1)add({id:["sill",o.openingId,f.id].join(),level:"check",title:`${f.name} stands in front of a window`,detail:`It is ${mm(f.max[1]-o.sillHeightM)} higher than the sill.`,at:[(f.min[0]+f.max[0])/2,f.max[1],(f.min[2]+f.max[2])/2]});
 }
 for(let i=0;i<boxes.length;i++)for(let j=i+1;j<boxes.length;j++){const a=boxes[i],b=boxes[j];if(Math.min(a.max[1],b.max[1])-Math.max(a.min[1],b.min[1])<.05)continue;const by=overlap(a.corners,b.corners);if(by>.06)add({id:["two",a.id,b.id].join(),level:"clash",title:`${a.name} and ${b.name.toLowerCase()} overlap`,detail:`They take up the same ${mm(by)}.`,at:[(Math.max(a.min[0],b.min[0])+Math.min(a.max[0],b.max[0]))/2,Math.min(a.max[1],b.max[1]),(Math.max(a.min[2],b.min[2])+Math.min(a.max[2],b.max[2]))/2]});}
 // things let into ceilings and walls against the timber behind them
 for(const p of items){
  const item=getCatalogueItem(p.itemId),v=item?.visual;if(!item||v?.kind!=="fixture")continue;const name=item.label.split(" · ")[0],size=p.fixtureSize??v;
  if(p.target==="ceiling"&&/downlight|exhaust|vent|duct|grille|cassette|recess|speaker|access/i.test(item.label+item.id)){
   const r=Math.min(size.widthM,size.depthM)/2,hit=[...battens,...roof.filter(t=>t.name.endsWith("bottom chord"))].map(t=>({t,...nearest([p.point[0],p.point[1]+.02,p.point[2]],[p.point[0],p.point[1]+.12,p.point[2]],t.a,t.b)})).filter(h=>h.gap<r+h.t.width/2-.005&&Math.min(h.t.a[1],h.t.b[1])-h.t.depth/2<p.point[1]+.12).sort((a,b)=>a.gap-b.gap)[0];
   if(hit)add({id:"up"+p.id,level:"clash",title:`${name} lands on a ${hit.t.name}`,detail:`Shift it at least ${mm(Math.ceil((r+hit.t.width/2-hit.gap)*200)/200+.005)} so the hole misses the timber.`,at:p.point});
  }
  if(p.target==="wall"&&/rough-in|power|switch|outlet|niche|mixer|recess|cistern|cabinet|meter/i.test(item.label+item.id)){
   const s=studs.find(s=>p.hostId==="draft-wall:"+s.w.proposalId);if(!s||!framed(s.w))continue;const {u}=wallRun(s.w),t=(p.point[0]-s.w.start[0])*u[0]+(p.point[2]-s.w.start[1])*u[1],half=Math.min(size.widthM,.6)/2;
   const hit=s.timbers.find(k=>k.role!=="nogging"&&k.x0<t+half-.004&&k.x1>t-half+.004&&k.y0<p.point[1]&&k.y1>p.point[1]);
   if(hit&&/rough-in|niche|recess|mixer|cistern/i.test(item.label+item.id))add({id:"in"+p.id,level:"check",title:`${name} sits on a stud`,detail:`Slide it ${mm(Math.min(Math.abs(t+half-hit.x0),Math.abs(hit.x1-t+half))+.005)} along the wall to clear the timber.`,at:p.point});
  }
 }
 // pipes and cables against trusses and studs
 for(const route of routes){const r=(route.spec?.pipeDiameterMm??(route.kind==="drainage"?100:route.kind==="water"?20:12))/2000;
  for(let i=1;i<route.points.length;i++){const a=route.points[i-1],b=route.points[i];
   for(const t of roof){const h=nearest(a,b,t.a,t.b);if(h.gap<r+Math.min(t.width,t.depth)/2)add({id:["run",route.id,i,Math.round(h.at[0]*5),Math.round(h.at[2]*5)].join(),level:"clash",title:`${route.kind==="drainage"?"Drain":route.kind==="water"?"Water pipe":"Cable"} meets a ${t.name}`,detail:"Trusses must not be cut or drilled. Run it over the bottom chord, between the members.",at:h.at});}
   if(route.kind==="drainage")for(const {w} of studs){if(!framed(w))continue;const x=wallAssembly(w.assembly),A=on(w,0,a[1]),B=on(w,planLength(w.start,w.end),a[1]);const h=nearest(a,b,A,B);if(h.gap<.05&&r*2>profileDetails(x).frameMm/1000*.45)add({id:["thin",route.id,w.proposalId].join(),level:"check",title:"Drain is wide for the wall it goes into",detail:`A ${mm(r*2)} pipe in a ${profileDetails(x).frameMm} mm frame takes out too much of the studs and plates. Use a thicker wall or a duct.`,at:h.at});}
  }}
 // light shafts and roof timbers
 for(const f of shell?.skylights?.fixtures??[]){const xs=f.shaft.map(v=>v[0]),zs=f.shaft.map(v=>v[2]),x0=Math.min(...xs),x1=Math.max(...xs),z0=Math.min(...zs),z1=Math.max(...zs),y=Math.min(...f.shaft.map(v=>v[1]));
  const hit=roof.find(t=>{for(let k=0;k<=20;k++){const x=t.a[0]+(t.b[0]-t.a[0])*k/20,z=t.a[2]+(t.b[2]-t.a[2])*k/20,h=t.a[1]+(t.b[1]-t.a[1])*k/20;if(x>x0+.02&&x<x1-.02&&z>z0+.02&&z<z1-.02&&h>y)return true;}return false;});
  if(hit)add({id:"sky"+f.id,level:"clash",title:"A truss crosses a skylight shaft",detail:"Move the skylight between two trusses, or have the trusses made to go round it.",at:[(x0+x1)/2,y+.4,(z0+z1)/2]});}
 return out.sort((a,b)=>Number(b.level==="clash")-Number(a.level==="clash")||a.title.localeCompare(b.title));
}
export type TimberLine={part:string;size:string;count:number;metres:number};
const PART:Record<string,string>={stud:"Studs",king:"Studs beside openings",jack:"Jamb studs",trimmer:"Jamb studs",jamb:"Jamb studs",cripple:"Short studs over and under openings",lintel:"Lintels",header:"Lintels",sill:"Sill trimmers",nogging:"Noggings","top-plate":"Top plates","bottom-plate":"Bottom plates","end-backing":"Corner and junction studs"};
/** Every stick drawn, counted. Sizes are the drawn ones, for review against the engineer's or truss maker's. */
export function timberList({walls,ceilings,shell,levelId}:Pick<ClashInput,"walls"|"ceilings"|"shell"|"levelId">):TimberLine[]{
 const lines=new Map<string,TimberLine>(),put=(part:string,size:string,length:number)=>{const k=part+size,l=lines.get(k)??{part,size,count:0,metres:0};l.count++;l.metres+=length;lines.set(k,l);};
 for(const w of walls){if(w.levelId!==levelId)continue;const d=profileDetails(w.assembly).frameMm;for(const m of wallTimbers(w)){const a=m.x1-m.x0,b=m.y1-m.y0;const deep=Math.min(a,b)*1000;put(PART[m.role]??m.role,`${d} × ${deep<=46?45:[90,140,190,240,290].find(s=>deep<=s+1)??Math.round(deep)}`,Math.max(a,b));}}
 for(const c of ceilings)if(c.levelId===levelId)for(const m of featureCeilingMembers(c))put("Ceiling battens and trimmers",`${Math.round(m.depth*1000)} × ${Math.round(m.width*1000)}`,Math.hypot(m.b[0]-m.a[0],m.b[1]-m.a[1],m.b[2]-m.a[2]));
 if(shell)for(const m of shellTimbers(shell))put("Truss members",`${Math.round(m.depth*1000)} × ${Math.round(m.width*1000)}`,Math.hypot(m.b[0]-m.a[0],m.b[1]-m.a[1],m.b[2]-m.a[2]));
 return [...lines.values()].sort((a,b)=>b.metres-a.metres);
}
