/** The views a made plan page is drawn from: outside elevations with hidden lines left out, cuts through the house, and the roof from above.
 * Everything is in model metres. A view is drawn only from what stands in the editor; nothing is added to make it look finished. */
import {wallsPastRoof} from "./wallsPastRoof.ts";
import {drawnSize} from "./region.ts";
import type {BuildState,CeilingDraft,PlacedWall,PlanPoint} from "./buildPlacement.ts";
import {openingFits,planLength,wallHeightAt} from "./buildPlacement.ts";
import {wallAssembly,isExteriorBoundaryWall} from "./wallProfiles.ts";
import {localBuildingShell} from "./connectedDraftShell.ts";
import type {DraftShell,ShellSettings} from "./connectedDraftShell.ts";
import {DEFAULT_ROOF_OPTIONS,roofSkinAndGables} from "./roofPresentation.ts";
import {lowerRoofDeck} from "./roofEdgeTrim.ts";
import {localDesignElevations} from "./designStoreys.ts";
import {slabCorners} from "./independentSlabs.ts";
import type {IndependentSlab} from "./independentSlabs.ts";

export type V=[number,number,number];
export type LineKind="outline"|"opening"|"roof"|"ceiling"|"ground"|"cut"|"hidden";
export type ViewLine={a:PlanPoint;b:PlanPoint;kind:LineKind};
export type ViewText={at:PlanPoint;text:string;small?:boolean};
/** Across the page and up the page; y grows upwards. */
export type View={lines:ViewLine[];fills:PlanPoint[][];texts:ViewText[];bounds:[number,number,number,number]};
export type HouseLevel={id:string;y:number;walls:PlacedWall[];ceilings:CeilingDraft[];shell:DraftShell|null;roof:V[][];edges:{a:V;b:V;kind:string}[];/** Edges with no fascia, as where a low roof meets a wall. */ends:{a:V;b:V}[];floor:{a:V;b:V}[];/** The roof here is the plain low one the 3D view adds for looks: nothing about it was read or may be measured. */madeUp?:boolean};
export type House={levels:HouseLevel[];slabs:readonly IndependentSlab[];slabM:number;settings:ShellSettings};

const E=1e-6;
const minus=(a:V,b:V):V=>[a[0]-b[0],a[1]-b[1],a[2]-b[2]];
const cross=(a:V,b:V):V=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const lift=(v:readonly number[],y:number):V=>[v[0],v[1]+y,v[2]];

/** Where a mesh ends or folds; the joins between triangles of one flat face are not lines on a drawing. */
export function meshEdges(triangles:readonly V[][]):{a:V;b:V}[]{
 const key=(v:V)=>v.map(n=>Math.round(n*1000)).join(","),seen=new Map<string,{a:V;b:V;n:V[]}>();
 for(const t of triangles){
  const raw=cross(minus(t[1],t[0]),minus(t[2],t[0])),l=Math.hypot(...raw);if(l<E)continue;
  const n:V=[raw[0]/l,raw[1]/l,raw[2]/l];
  for(let i=0;i<3;i++){const a=t[i],b=t[(i+1)%3],k=[key(a),key(b)].sort().join("|"),old=seen.get(k);if(old)old.n.push(n);else seen.set(k,{a,b,n:[n]});}
 }
 return [...seen.values()].filter(e=>e.n.length===1||e.n.some(n=>Math.abs(n[0]*e.n[0][0]+n[1]*e.n[0][1]+n[2]*e.n[0][2])<.9995)).map(({a,b})=>({a,b}));
}
/** Where a flat sheet really stops. Faces cut into triangles share parts of edges, so an edge with sheet on both sides is not one. */
export function sheetEdges(triangles:readonly V[][]):{a:V;b:V}[]{
 const tops=triangles.filter(t=>Math.abs((t[1][0]-t[0][0])*(t[2][2]-t[0][2])-(t[2][0]-t[0][0])*(t[1][2]-t[0][2]))>1e-5);
 const on=(x:number,y:number,z:number)=>tops.some(([p,q,r])=>{
  const d=(q[0]-p[0])*(r[2]-p[2])-(r[0]-p[0])*(q[2]-p[2]),b=((x-p[0])*(r[2]-p[2])-(r[0]-p[0])*(z-p[2]))/d,c=((q[0]-p[0])*(z-p[2])-(x-p[0])*(q[2]-p[2]))/d;
  return b>=-1e-4&&c>=-1e-4&&b+c<=1.0001&&Math.abs(p[1]+b*(q[1]-p[1])+c*(r[1]-p[1])-y)<.02;});
 const out:{a:V;b:V}[]=[];
 for(const {a,b} of meshEdges(tops)){
  const l=Math.hypot(b[0]-a[0],b[2]-a[2]);if(l<.02)continue;
  const nx=(b[2]-a[2])/l*.015,nz=-(b[0]-a[0])/l*.015,n=Math.max(1,Math.ceil(l/.15)),p=(t:number):V=>[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t,a[2]+(b[2]-a[2])*t];let from:number|null=null;
  for(let i=0;i<=n;i++){const m=p((i+.5)/n),edge=i<n&&!(on(m[0]+nx,m[1],m[2]+nz)&&on(m[0]-nx,m[1],m[2]-nz));if(edge&&from===null)from=i;if(!edge&&from!==null){out.push({a:p(from/n),b:p(i/n)});from=null;}}
 }
 return out;
}
const threes=(v:readonly (readonly number[])[],y:number):V[][]=>{const out:V[][]=[];for(let i=0;i+2<v.length;i+=3)out.push([lift(v[i],y),lift(v[i+1],y),lift(v[i+2],y)]);return out;};

/** The upright pieces that close a roof down to the walls, as the 3D view draws them. */
function closing(shell:DraftShell|null):(readonly (readonly number[])[])[]{
 if(!shell)return [];
 // an outer wall the roof stops against stands up past it, as at a boundary
 const past=wallsPastRoof(shell.bearingWalls??[],shell.roofSections??[]),up=[...past.raised.map(g=>g.vertices),...(past.capping.length?[past.capping]:[])];
 if(shell.gableDrafts?.length)return [...shell.gableDrafts.map(g=>g.vertices),...up];
 const own=shell.surfaces.some(s=>s.kind==="roof"&&roofSkinAndGables(s.vertices).gables.length);
 return [...(own?[]:(shell.gableCandidates??[]).map(g=>g.vertices)),...(shell.gableInfill?.length?[shell.gableInfill]:[]),...up];
}
const floorTop=(shell?:DraftShell|null)=>(shell?.surfaces??[]).filter(s=>s.kind==="floor").flatMap(s=>s.vertices).filter((_,i,all)=>all.slice(i-i%3,i-i%3+3).every(v=>v[1]>0));

/** The house as it stands in the editor: each storey at its height, the roof on the ones with nothing built over them. */
export function houseOf(sourceLevels:readonly string[],build:Pick<BuildState,"walls"|"ceilings"|"designStoreys">,settings:ShellSettings,slabs:readonly IndependentSlab[]):House{
 const heights=localDesignElevations(sourceLevels,build);
 const levels=Object.entries(heights).sort((a,b)=>a[1]-b[1]).map(([id,y]):HouseLevel=>{
  const walls=build.walls.filter(w=>w.levelId===id),ceilings=build.ceilings.filter(c=>c.levelId===id);
  const covered=(build.designStoreys??[]).some(s=>s.above===id&&build.walls.some(w=>w.levelId===s.id));
  const own=(settings.roofOptions?.sections??[]).filter(s=>s.levelId===id);
  const shell=walls.length?localBuildingShell(walls,ceilings,covered?{...settings,roof:"off",roofOptions:own.length?{...settings.roofOptions!,sections:own}:undefined}:settings):null;
  const meshes=shell?.roofUnion?.meshes??[],plain=(shell?.surfaces??[]).filter(s=>s.kind==="roof");
  const roof=[...(meshes.length?meshes.flatMap(m=>threes(m.vertices,y)):plain.flatMap(s=>threes(s.vertices,y))),...closing(shell).flatMap(v=>threes(v,y))];
  const joins=(shell?.roofUnion?.joins??[]).filter(j=>j.kind!=="seam").map(j=>({a:lift(j.a,y),b:lift(j.b,y),kind:j.kind as string}));
  const edges=joins.length?[...joins,...meshEdges(closing(shell).flatMap(v=>threes(v,y))).map(e=>({...e,kind:"gable"}))]:meshEdges(roof).map(e=>({...e,kind:"edge"}));
  const floors=(shell?.surfaces??[]).filter(f=>f.kind==="floor").flatMap(f=>threes(f.vertices,y)),top=Math.max(...floors.flat().map(v=>v[1]));
  return {id,y,walls,ceilings,shell,roof,edges,ends:meshes.flatMap(m=>sheetEdges(threes(m.vertices,y))),floor:sheetEdges(floors.filter(t=>t.every(v=>v[1]>top-.4&&Math.abs(v[1]-t[0][1])<.002)))};
 });
 // a lower storey that sticks out from under the one above, and has no roof of its own, gets the low flat one the 3D view gives it
 if(settings.roof!=="off")for(const level of levels)if(level.shell&&!level.roof.length){
  const over=(build.designStoreys??[]).filter(s=>s.above===level.id).flatMap(s=>floorTop(levels.find(l=>l.id===s.id)?.shell));
  if(!over.length)continue;
  level.madeUp=true;level.roof=threes(lowerRoofDeck(floorTop(level.shell),over,level.shell.heightM),level.y);level.edges=meshEdges(level.roof).map(e=>({...e,kind:"edge"}));
 }
 return {levels,slabs,slabM:settings.slabEnabled===false?0:settings.slabMm/1000,settings};
}
export const hasRoof=(h:House)=>h.levels.some(l=>l.roof.length>0);

/** How much of the outside walls the roof over them leaves open: past the wall, or well above it with nothing closing the gap. */
export function roofGaps(house:House):{openM:number;wallM:number}{
 let openM=0,wallM=0;
 for(const level of house.levels){
  if(!level.roof.length||house.levels.some(o=>o.y>level.y+.5&&o.walls.length))continue;                 // a storey stands over this one: its roofs only cover what sticks out
  const flat=level.roof.filter(t=>Math.abs((t[1][0]-t[0][0])*(t[2][2]-t[0][2])-(t[2][0]-t[0][0])*(t[1][2]-t[0][2]))>1e-5),upright=level.roof.filter(t=>!flat.includes(t));
  for(const w of level.walls.filter(isExteriorBoundaryWall)){
   const l=planLength(w.start,w.end);if(l<.3)continue;
   for(let i=0;i<4;i++){
    const d=l*(i+.5)/4,x=w.start[0]+(w.end[0]-w.start[0])*d/l,z=w.start[1]+(w.end[1]-w.start[1])*d/l,top=level.y+wallHeightAt(w,d);wallM+=l/4;
    let over=Infinity;
    for(const [p,q,r] of flat)for(const [sx,sz] of [[0,0],[.1,0],[-.1,0],[0,.1],[0,-.1]]){
     const D=(q[0]-p[0])*(r[2]-p[2])-(r[0]-p[0])*(q[2]-p[2]),b=((x+sx-p[0])*(r[2]-p[2])-(r[0]-p[0])*(z+sz-p[2]))/D,c=((q[0]-p[0])*(z+sz-p[2])-(x+sx-p[0])*(q[2]-p[2]))/D;
     if(b>=-.001&&c>=-.001&&b+c<=1.001)over=Math.min(over,Math.max(0,p[1]+b*(q[1]-p[1])+c*(r[1]-p[1])-top));
    }
    if(over<=.6)continue;
    const closed=Number.isFinite(over)&&upright.some(t=>{const xs=t.map(v=>v[0]),zs=t.map(v=>v[2]);return x>Math.min(...xs)-.35&&x<Math.max(...xs)+.35&&z>Math.min(...zs)-.35&&z<Math.max(...zs)+.35;});
    if(!closed)openM+=l/4;
   }
  }
 }
 return {openM,wallM};
}

function bounds(lines:readonly ViewLine[],fills:readonly PlanPoint[][]=[]):[number,number,number,number]{
 const p=[...lines.flatMap(l=>[l.a,l.b]),...fills.flat()];
 if(!p.length)return [0,0,1,1];
 let x0=Infinity,y0=Infinity,x1=-Infinity,y1=-Infinity;for(const [x,y] of p){x0=Math.min(x0,x);y0=Math.min(y0,y);x1=Math.max(x1,x);y1=Math.max(y1,y);}
 return [x0,y0,x1,y1];
}

/** Which way the page looks: from the bottom, top, left or right of the floor plan. */
export type Side="bottom"|"top"|"left"|"right";
export const SIDES:readonly Side[]=["bottom","right","top","left"];
const LOOK:Record<Side,(v:V)=>[number,number,number]>={
 // across the page, up the page, and how near the viewer
 bottom:v=>[v[0],v[1],v[2]],top:v=>[-v[0],v[1],-v[2]],right:v=>[-v[2],v[1],v[0]],left:v=>[v[2],v[1],-v[0]],
};
const CELL=.02,NEARER=.045;

export function elevation(house:House,side:Side):View{
 const look=LOOK[side],faces:V[][]=[],drawn:{a:V;b:V;kind:LineKind;under?:boolean}[]=[];
 const quad=(p:V[])=>{faces.push([p[0],p[1],p[2]],[p[0],p[2],p[3]]);};
 const fascia=(house.settings.roofOptions??DEFAULT_ROOF_OPTIONS).fasciaM;
 for(const level of house.levels){
  const upright=new Map<string,{a:V;b:V;dirs:PlanPoint[]}>(),outside=level.walls.filter(isExteriorBoundaryWall),used=outside.length?outside:level.walls;
  for(const w of level.walls){
   const l=planLength(w.start,w.end);if(l<.02)continue;
   const u:PlanPoint=[(w.end[0]-w.start[0])/l,(w.end[1]-w.start[1])/l],half=wallAssembly(w.assembly).thicknessMm/2000;
   // the face seen is the one towards the viewer
   const n=look([-u[1],0,u[0]])[2]-look([0,0,0])[2],k=(n>=0?1:-1)*half,foot=level.y-(w.floorDropM??0);
   const at=(d:number,y:number,out=0):V=>[w.start[0]+u[0]*d-u[1]*(k+Math.sign(k)*out),foot+y,w.start[1]+u[1]*d+u[0]*(k+Math.sign(k)*out)];
   const h0=wallHeightAt(w,0),h1=wallHeightAt(w,l);
   quad([at(0,0),at(l,0),at(l,h1),at(0,h0)]);
   // an inside wall can stand up through a lower roof with windows in it, so its openings are drawn as well and hidden where something is in front
   if(used.includes(w)){
   drawn.push({a:at(0,0),b:at(l,0),kind:"outline"},{a:at(0,h0),b:at(l,h1),kind:"outline",under:true});
   for(const [d,h] of [[0,h0],[l,h1]] as const){const a=at(d,0),b=at(d,h),p=look(a),key=`${Math.round(p[0]*50)}:${Math.round(p[2]*20)}`,old=upright.get(key);if(old)old.dirs.push(u);else upright.set(key,{a,b,dirs:[u]});}
   }
   if(Math.abs(n)<.2)continue;                                                                       // a wall seen end on shows none of its openings
   for(const o of w.openings??[]){
    if(!openingFits(w,o)||o.openingKind==="passage"&&o.heightM<=0)continue;
    const a=o.offsetM,b=a+o.widthM,s=o.sillHeightM,t=s+o.heightM,ring=(i:number)=>[at(a+i,s+(s>.05||o.openingKind==="window"?i:0),.01),at(b-i,s+(s>.05||o.openingKind==="window"?i:0),.01),at(b-i,t-i,.01),at(a+i,t-i,.01)];
    for(const i of o.openingKind==="passage"?[0]:[0,.05]){const r=ring(i);for(let j=0;j<4;j++)drawn.push({a:r[j],b:r[(j+1)%4],kind:"opening"});}
    if(o.doorMechanism==="two-panel"||o.openingKind==="window"&&o.widthM>1.5){const m=(a+b)/2;drawn.push({a:at(m,s,.01),b:at(m,t,.01),kind:"opening"});}
   }
  }
  // one line where two walls meet at a corner, none where a straight wall carries on
  for(const e of upright.values())if(e.dirs.length<2||e.dirs.some(d=>Math.abs(d[0]*e.dirs[0][1]-d[1]*e.dirs[0][0])>.05))drawn.push({a:e.a,b:e.b,kind:"outline"});
  const options=house.settings.roofOptions;
  for(const post of (options?.posts??[]).filter(p=>p.levelId===level.id)){
   const h=post.widthM/2,c=([[-h,-h],[h,-h],[h,h],[-h,h]] as const).map(([x,z])=>[post.x+x,level.y,post.z+z] as V);
   for(let i=0;i<4;i++){const a=c[i],b=c[(i+1)%4];quad([a,b,lift(b,post.heightM),lift(a,post.heightM)]);drawn.push({a,b:lift(a,post.heightM),kind:"outline"});}
  }
  for(const beam of (options?.beams??[]).filter(b=>b.levelId===level.id)){
   const a=lift(beam.from,level.y+beam.depthM/2),b=lift(beam.to,level.y+beam.depthM/2),c=lift(b,-beam.depthM),d=lift(a,-beam.depthM);
   quad([a,b,c,d]);drawn.push({a,b,kind:"outline"},{a:d,b:c,kind:"outline"});
  }
  faces.push(...level.roof);
  for(const e of level.ends)drawn.push({...e,kind:"roof"});
  for(const e of level.edges){
   drawn.push({a:e.a,b:e.b,kind:"roof",under:e.kind==="gable"});
   if(e.kind!=="fascia"&&e.kind!=="bargeboard")continue;
   const a=lift(e.a,-fascia),b=lift(e.b,-fascia);quad([e.a,e.b,b,a]);
   drawn.push({a,b,kind:"roof"},{a:e.a,b:a,kind:"roof"},{a:e.b,b,kind:"roof"});
  }
 }
 const flat=faces.map(f=>f.map(look)),all=flat.flat();
 if(!all.length)return {lines:[],fills:[],texts:[],bounds:[0,0,1,1]};
 const x0=Math.min(...all.map(p=>p[0]))-.1,x1=Math.max(...all.map(p=>p[0]))+.1,y0=Math.min(...all.map(p=>p[1]))-.1,y1=Math.max(...all.map(p=>p[1]))+.1;
 const wide=Math.ceil((x1-x0)/CELL)+1,high=Math.ceil((y1-y0)/CELL)+1,near=new Float32Array(wide*high).fill(-Infinity);
 for(const [p,q,r] of flat){
  const area=(q[0]-p[0])*(r[1]-p[1])-(r[0]-p[0])*(q[1]-p[1]);if(Math.abs(area)<1e-7)continue;             // seen edge on: it hides nothing
  const i0=Math.max(0,Math.ceil((Math.min(p[0],q[0],r[0])-x0)/CELL)),i1=Math.min(wide-1,Math.floor((Math.max(p[0],q[0],r[0])-x0)/CELL));
  const j0=Math.max(0,Math.ceil((Math.min(p[1],q[1],r[1])-y0)/CELL)),j1=Math.min(high-1,Math.floor((Math.max(p[1],q[1],r[1])-y0)/CELL));
  for(let j=j0;j<=j1;j++)for(let i=i0;i<=i1;i++){
   const x=x0+i*CELL,y=y0+j*CELL,b=((x-p[0])*(r[1]-p[1])-(r[0]-p[0])*(y-p[1]))/area,c=((q[0]-p[0])*(y-p[1])-(x-p[0])*(q[1]-p[1]))/area;
   if(b<-1e-6||c<-1e-6||b+c>1+1e-6)continue;
   const d=p[2]+b*(q[2]-p[2])+c*(r[2]-p[2]),k=j*wide+i;if(d>near[k])near[k]=d;
  }
 }
 // a point is hidden only when everything round it is nearer: a line along the edge of a face is still seen
 const seen=(p:readonly number[])=>{const fi=(p[0]-x0)/CELL,fj=(p[1]-y0)/CELL;for(let j=Math.floor(fj-.5);j<=Math.ceil(fj+.5);j++)for(let i=Math.floor(fi-.5);i<=Math.ceil(fi+.5);i++){if(i<0||j<0||i>=wide||j>=high||near[j*wide+i]<=p[2]+NEARER)return true;}return false;};
 const lines:ViewLine[]=[];
 for(const e of drawn){
  const a=look(e.a),b=look(e.b),l=Math.hypot(b[0]-a[0],b[1]-a[1]);if(l<.01)continue;
  const n=Math.max(1,Math.ceil(l/.025)),p=(t:number)=>a.map((v,i)=>v+(b[i]-v)*t);let from:number|null=null;
  for(let i=0;i<=n;i++){
   // a wall that stops at the underside of the roof is looked at just below it, or it would show through the sheet it touches
   const q=p((i+.5)/n);if(e.under)q[1]-=.04;
   // and a door's foot is looked at just above the floor, or one on the far side shows under the near wall
   if(e.kind==="opening"&&house.levels.some(v=>Math.abs(v.y-q[1])<.03))q[1]+=.04;
   const shown=i<n&&seen(q);
   if(shown&&from===null)from=i;
   if(!shown&&from!==null){if((i-from)/n*l>Math.min(.15,l*.9)){const s=p(from/n),t=p(i/n);lines.push({a:[s[0],s[1]],b:[t[0],t[1]],kind:e.kind});}from=null;}
  }
 }
 const box=bounds(lines);
 lines.push({a:[box[0]-1,0],b:[box[2]+1,0],kind:"ground"});
 return {lines:tidy(lines),fills:[],texts:[],bounds:[box[0]-1,Math.min(box[1],0),box[2]+1,box[3]]};
}
/** The same line drawn twice, as where two walls share a corner, is kept once. */
function tidy(lines:readonly ViewLine[]):ViewLine[]{
 const seen=new Set<string>();
 return lines.filter(l=>{const k=[l.a,l.b].map(p=>p.map(v=>Math.round(v*200)).join(",")).sort().join("|");if(seen.has(k))return false;seen.add(k);return true;});
}

/** What a level line across the plan meets, in order along it. */
function crossings(ring:readonly PlanPoint[],along:0|1,cut:number):number[]{
 const c=1-along,out:number[]=[];
 ring.forEach((a,i)=>{const b=ring[(i+1)%ring.length];if((a[c]<=cut)!==(b[c]<=cut))out.push(a[along]+(b[along]-a[along])*(cut-a[c])/(b[c]-a[c]));});
 return out.sort((a,b)=>a-b);
}
export const ceilingRing=(c:CeilingDraft):PlanPoint[]=>c.polygon?.length?c.polygon:[c.start,[c.end[0],c.start[1]],c.end,[c.start[0],c.end[1]]];
export function ceilingHeightAt(c:CeilingDraft,p:PlanPoint):number{
 const s=c.profile;if(!s)return c.heightM;
 const i=s.axis==="x"?0:1,ring=ceilingRing(c),lo=Math.min(...ring.map(q=>q[i])),hi=Math.max(...ring.map(q=>q[i])),t=hi>lo?(p[i]-lo)/(hi-lo):0;
 return c.heightM+s.riseM*(s.kind==="vaulted"?1-Math.abs(2*t-1):s.highSide==="min"?1-t:t);
}

/** A cut straight through the house. `along` is the plan direction that runs across the page. */
export function section(house:House,along:"x"|"z",cut:number):View{
 const i=along==="x"?0 as const:1 as const,c=1-i,lines:ViewLine[]=[],fills:PlanPoint[][]=[],texts:ViewText[]=[];
 const box=(x0:number,x1:number,y0:number,y1:number)=>{if(x1-x0>.005&&y1-y0>.005)fills.push([[x0,y0],[x1,y0],[x1,y1],[x0,y1]]);};
 const line=(a:PlanPoint,b:PlanPoint,kind:LineKind)=>{if(Math.hypot(b[0]-a[0],b[1]-a[1])>.005)lines.push({a,b,kind});};
 for(const level of house.levels){
  for(const w of level.walls){
   const a=w.start[c],b=w.end[c],l=planLength(w.start,w.end);if(l<.02||(a<=cut)===(b<=cut))continue;
   const t=(cut-a)/(b-a),x=w.start[i]+t*(w.end[i]-w.start[i]),off=t*l,wide=wallAssembly(w.assembly).thicknessMm/1000*l/Math.abs(b-a);if(wide>1.2)continue;
   const foot=level.y-(w.floorDropM??0),top=foot+wallHeightAt(w,off),o=(w.openings??[]).find(q=>openingFits(w,q)&&off>=q.offsetM&&off<=q.offsetM+q.widthM);
   if(!o)box(x-wide/2,x+wide/2,foot,top);
   else{
    box(x-wide/2,x+wide/2,foot,foot+o.sillHeightM);box(x-wide/2,x+wide/2,foot+o.sillHeightM+o.heightM,top);
    for(const s of [-1,1])line([x+s*wide/2,foot+o.sillHeightM],[x+s*wide/2,foot+o.sillHeightM+o.heightM],"opening");
   }
  }
  for(const ceiling of level.ceilings){
   const ring=ceilingRing(ceiling),met=crossings(ring,i,cut);
   for(let k=0;k+1<met.length;k+=2){
    const [x0,x1]=[met[k],met[k+1]],p=(x:number):PlanPoint=>i===0?[x,cut]:[cut,x],foot=level.y-(ceiling.floorDropM??0);
    if(x1-x0<.2)continue;
    const m=x0+(x1-x0)*.5,at=(x:number)=>ceilingHeightAt(ceiling,p(x)),steps=ceiling.profile?.kind==="vaulted"?24:1,hs=Array.from({length:steps+1},(_,n)=>at(x0+(x1-x0)*n/steps));
    hs.slice(1).forEach((h,n)=>line([x0+(x1-x0)*n/steps,foot+hs[n]],[x0+(x1-x0)*(n+1)/steps,foot+h],"ceiling"));
    const low=Math.min(...hs),high=Math.max(...hs);
    line([m,foot],[m,foot+at(m)],"hidden");texts.push({at:[m+.08,foot+at(m)/2],text:high-low<.005?drawnSize(low*1000):`${drawnSize(low*1000)} to ${drawnSize(high*1000)}`,small:true});
   }
  }
  for(const t of level.roof){
   const hit:PlanPoint[]=[];
   for(let k=0;k<3;k++){const a=t[k],b=t[(k+1)%3],ca=c===0?a[0]:a[2],cb=c===0?b[0]:b[2];if((ca<=cut)===(cb<=cut))continue;const s=(cut-ca)/(cb-ca),q=(v:V)=>i===0?v[0]:v[2];hit.push([q(a)+s*(q(b)-q(a)),a[1]+s*(b[1]-a[1])]);}
   if(hit.length===2)line(hit[0],hit[1],"roof");
  }
  const floors=(level.shell?.surfaces??[]).filter(s=>s.kind==="floor").flatMap(s=>threes(s.vertices,level.y));
  const spans:{x0:number;x1:number;y:number}[]=[];
  for(const t of floors){
   if(Math.max(...t.map(v=>v[1]))-Math.min(...t.map(v=>v[1]))>.002||t[0][1]<level.y-.6)continue;
   const met=crossings(t.map(v=>[v[0],v[2]] as PlanPoint),i,cut);if(met.length===2)spans.push({x0:met[0],x1:met[1],y:t[0][1]});
  }
  const thick=level===house.levels[0]?house.slabM:Math.min(...(house.levels.length>1?[.3]:[house.slabM]));
  if(thick>0){
   const tops=spans.filter(s=>s.y>level.y-.5&&!spans.some(o=>o!==s&&o.y>s.y+.02&&o.x0<=s.x0+.01&&o.x1>=s.x1-.01)).sort((a,b)=>a.x0-b.x0);
   const run:typeof spans=[];for(const s of tops){const last=run[run.length-1];if(last&&Math.abs(last.y-s.y)<.003&&s.x0<=last.x1+.02)last.x1=Math.max(last.x1,s.x1);else run.push({...s});}
   for(const s of run)box(s.x0,s.x1,s.y-thick,s.y);
  }
  texts.push({at:[Infinity,level.y],text:level===house.levels[0]?"Floor 0":`Floor +${drawnSize(level.y*1000)}`});
 }
 for(const s of house.slabs){const y=(house.levels.find(l=>l.id===s.levelId)?.y??0)+s.topM,met=crossings(slabCorners(s),i,cut);for(let k=0;k+1<met.length;k+=2)box(met[k],met[k+1],y-s.thicknessMm/1000,y);}
 const b=bounds(lines,fills);
 for(const t of texts)if(!Number.isFinite(t.at[0]))t.at=[b[2]+.9,t.at[1]];
 lines.push({a:[b[0]-.8,Math.min(0,-house.slabM/2)],b:[b[0],Math.min(0,-house.slabM/2)],kind:"ground"},{a:[b[2],Math.min(0,-house.slabM/2)],b:[b[2]+.8,Math.min(0,-house.slabM/2)],kind:"ground"});
 return {lines:tidy(lines),fills,texts,bounds:[b[0]-.8,b[1],b[2]+1.9,b[3]]};
}

/** The cut that passes through the most ceiling, kept clear of walls that run along it. */
export function bestCut(house:House,along:"x"|"z"):number{
 const i=along==="x"?0 as const:1 as const,c=1-i,ground=house.levels[0];if(!ground)return 0;
 const all=ground.ceilings.flatMap(ceilingRing).map(p=>p[c]),ends=all.length?all:ground.walls.flatMap(w=>[w.start[c],w.end[c]]);
 const lo=Math.min(...ends),hi=Math.max(...ends);let best=(lo+hi)/2,most=-Infinity;
 for(let k=1;k<40;k++){
  const at=lo+(hi-lo)*k/40,length=ground.ceilings.reduce((n,r)=>{const m=crossings(ceilingRing(r),i,at);for(let q=0;q+1<m.length;q+=2)n+=m[q+1]-m[q];return n;},0);
  const beside=ground.walls.some(w=>Math.abs(w.start[c]-w.end[c])<.05&&Math.abs(w.start[c]-at)<.2&&planLength(w.start,w.end)>.4);
  const score=length*(beside?.5:1)-Math.abs(k-20)*.02;if(score>most){most=score;best=at;}
 }
 return Math.round(best*1000)/1000;
}
