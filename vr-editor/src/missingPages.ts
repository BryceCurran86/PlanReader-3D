/** Plan pages made from the house in the editor, for plan sets that came without them.
 * A page is made only when every item on it is accounted for: what is not known stops the page, and what was never read from the plans has to be
 * confirmed first. A made page says so on its face and is never a source for the take-off. */
import {drawnScale,drawnSize,measure,region,say} from "./region.ts";
import {architecturalPlan} from "./architecturalPlan.ts";
import type {BuildState,PlacedWall,PlanPoint} from "./buildPlacement.ts";
import {openingFits,planLength} from "./buildPlacement.ts";
import type {ShellSettings} from "./connectedDraftShell.ts";
import {designLevelIds} from "./designStoreys.ts";
import type {IndependentSlab} from "./independentSlabs.ts";
import {slabArea,slabCorners} from "./independentSlabs.ts";
import {getCatalogueItem} from "./itemCatalogue.ts";
import type {PlacedItem} from "./itemPlacement.ts";
import type {TakeoffReference} from "./partReference.ts";
import {ITEM_LINES,own} from "./partReference.ts";
import {planFittings} from "./planFittings.ts";
import {SIDES,bestCut,ceilingRing,elevation,hasRoof,houseOf,roofGaps,section} from "./missingPageViews.ts";
import type {House,LineKind,View} from "./missingPageViews.ts";
import type {SceneManifest} from "./types.ts";
import {isExteriorBoundaryWall,wallAssembly} from "./wallProfiles.ts";

export type SourcePage={page:number;title:string;kinds:string[]};
/** Kept with the model when it is published from the take-off. */
export type PlanPagesNote={pages:SourcePage[]|null;sizesNotRead:Record<string,string>[];wallHeightRead:boolean;slabThicknessRead:boolean;roofRead:boolean;unhostedOpenings:number;servicesNotPlaced:number;fixturesOutsideHouse:number;doorsCoveredOver:number};
export type MissingPagesInput={scene:SceneManifest;build:BuildState;shell:ShellSettings;slabs:readonly IndependentSlab[];items:readonly PlacedItem[];reference:TakeoffReference|null;note:PlanPagesNote|null;name:string};

export const PAGE_KINDS=["floor","elevation","section","roof","slab","ceiling","electrical","openings","finishes"] as const;
export type PageKind=typeof PAGE_KINDS[number];
export const PAGE_TITLES:Record<PageKind,string>={floor:"Floor plan",elevation:"Elevations",section:"Sections",roof:"Roof plan",slab:"Slab plan",ceiling:"Ceiling plan",electrical:"Electrical plan",openings:"Door and window schedule",finishes:"Room and finishes schedule"};
/** These hold facts about the ground, the engineering or the approvals that no model of the house contains. */
export const NEVER_MADE=["Site plan and survey","Engineering: footings, reinforcement, framing and bracing","Drainage and stormwater","Energy report and specifications"];
const DRAWN_AS:Record<PageKind,string>={floor:"floor_plan",elevation:"elevation",section:"section",roof:"roof_plan",slab:"slab_plan",ceiling:"reflected_ceiling_plan",electrical:"electrical_plan",openings:"schedule",finishes:"schedule"};
const SCHEDULE_OF:Partial<Record<PageKind,RegExp>>={openings:/DOOR|WINDOW|GLAZ|OPENING|JOINERY/i,finishes:/FINISH|ROOM|COLOU?R|MATERIAL|FLOOR/i};

/** The plan set's own pages of one kind; null when the model was published before its pages were kept. */
export function pagesInTheSet(kind:PageKind,note:PlanPagesNote|null):SourcePage[]|null{
 if(!Array.isArray(note?.pages))return null;
 const named=SCHEDULE_OF[kind];
 return note!.pages.filter(p=>{
  if(!p.kinds.includes(DRAWN_AS[kind]))return kind==="finishes"&&p.kinds.includes("floor_finish_plan");
  // a sheet called only "Schedules" may hold either one, so it counts for both
  return !named||named.test(p.title)||!Object.values(SCHEDULE_OF).some(rx=>rx!.test(p.title));
 });
}

export type Check={id:string;text:string};
/** `stop`: the page cannot be drawn. `confirm`: something on it was not read from the plans and someone has to say it is right. */
export type Accounts={stop:string[];confirm:Check[]};
const roomName=(input:MissingPagesInput,n:number,id:string)=>input.reference?.storeys[n]?.rooms[own(id)]?.[0]??null;
const levelsOf=(input:MissingPagesInput)=>designLevelIds([...new Set(input.scene.objects.map(o=>o.levelId).filter((id):id is string=>!!id))],input.build);
const sourceLevels=(input:MissingPagesInput)=>[...new Set(input.scene.objects.map(o=>o.levelId).filter((id):id is string=>!!id))];
const plain=(id:string)=>id.replace(/^design-s\d+-/,"");
const storeyWords=(n:number,all:number)=>all>1?` on storey ${n+1}`:"";

/** Doors and windows numbered storey by storey, in the order the schedule lists them. */
export type NumberedOpening={tag:string;level:string;storey:number;wall:PlacedWall;o:PlacedWall["openings"][number];kind:string;rooms:string[]};
export function numberedOpenings(input:MissingPagesInput):NumberedOpening[]{
 const counts={D:0,W:0,O:0},out:NumberedOpening[]=[];
 levelsOf(input).forEach((level,storey)=>{
  const here=input.build.walls.filter(w=>w.levelId===level).flatMap(wall=>wall.openings.filter(o=>openingFits(wall,o)).map(o=>({wall,o}))).map(x=>{const l=planLength(x.wall.start,x.wall.end)||1,t=(x.o.offsetM+x.o.widthM/2)/l;return {...x,at:[x.wall.start[0]+t*(x.wall.end[0]-x.wall.start[0]),x.wall.start[1]+t*(x.wall.end[1]-x.wall.start[1])]};});
  for(const {wall,o} of here.sort((a,b)=>Math.round(a.at[1]*2)-Math.round(b.at[1]*2)||a.at[0]-b.at[0])){
   const k=o.openingKind==="window"?"W":o.openingKind==="door"?"D":"O",read=input.reference?.storeys[storey]?.openings[plain(o.openingId)];
   out.push({tag:k+String(++counts[k]).padStart(2,"0"),level,storey,wall,o,kind:read?.[0]??(o.openingKind==="door"?(o.doorMechanism&&o.doorMechanism!=="swing"?"sliding door":"door"):o.openingKind==="window"?"window":"open passage"),rooms:read?.[3]??[]});
  }
 });
 return out;
}

export function accountsFor(kind:PageKind,input:MissingPagesInput):Accounts{
 const stop:string[]=[],confirm:Check[]=[],{build,note,reference}=input,levels=levelsOf(input),all=levels.length;
 const ask=(id:string,text:string)=>{if(!confirm.some(c=>c.id===id))confirm.push({id,text});};
 if(!build.walls.length){stop.push("There are no walls in the house yet.");return {stop,confirm};}
 if(!reference?.storeys.length||!note)ask("published-before","This house was published before its take-off was kept with it, so nothing can be checked against the plans. Publish it again, or confirm you have checked it yourself.");
 const opens=["floor","elevation","section","openings"].includes(kind),upright=["elevation","section"].includes(kind);
 if(opens){
  const tags=new Map(numberedOpenings(input).map(q=>[q.storey+":"+plain(q.o.openingId),q.tag]));
  levels.forEach((level,n)=>{
   const here=new Map(build.walls.filter(w=>w.levelId===level).flatMap(w=>w.openings.map(o=>[plain(o.openingId),{o,fits:openingFits(w,o)}] as const)));
   const storey=reference?.storeys[n];
   for(const [id,[what,w,,rooms]] of Object.entries(storey?.openings??{})){
    if(here.has(id))continue;
    ask(`gone:${n}:${id}`,`The ${what}${w?` ${Math.round(w).toLocaleString("en-AU")} mm wide`:""}${rooms.length?` at ${rooms.join(" and ")}`:""}${storeyWords(n,all)} is in the take-off but not in the 3D house.`);
   }
   for(const [id,{fits}] of here)if(!fits)stop.push(`An opening (${id})${storeyWords(n,all)} does not fit in its wall. Move it or make it smaller.`);
   if(kind!=="floor")for(const [id,why] of Object.entries(note?.sizesNotRead[n]??{})){
    const o=here.get(id)?.o;if(!o)continue;
    const rooms=storey?.openings[id]?.[3]??[];
    ask(`size:${n}:${id}:${Math.round(o.widthM*1000)}x${Math.round(o.heightM*1000)}`,`${tags.get(n+":"+id)??"An opening"}, the ${storey?.openings[id]?.[0]??o.openingKind}${rooms.length?` at ${rooms.join(" and ")}`:""}${storeyWords(n,all)}: ${why}. It will be drawn ${Math.round(o.widthM*1000).toLocaleString("en-AU")} wide and ${Math.round(o.heightM*1000).toLocaleString("en-AU")} high.`);
   }
   if(kind==="floor")for(const [id,{o}] of here)if(o.openingKind==="door"&&(o.doorSwingUnverified||o.doorMotionUnverified))ask(`swing:${n}:${id}:${o.doorHingeEnd??""}${o.doorSwingSide??""}`,`Which way door ${tags.get(n+":"+id)??""}${storey?.openings[id]?.[3]?.length?" at "+storey.openings[id][3].join(" and "):""}${storeyWords(n,all)} opens was not read from the plans.`);
  });
  if(note?.unhostedOpenings)ask("unhosted:"+note.unhostedOpenings,`${note.unhostedOpenings} opening${note.unhostedOpenings>1?"s were":" was"} read from the plans but had no wall to go in.`);
  if(note?.doorsCoveredOver)ask("covered:"+note.doorsCoveredOver,`${note.doorsCoveredOver} door${note.doorsCoveredOver>1?"s are":" is"} covered over in the 3D house.`);
 }
 if((upright||kind==="ceiling"||kind==="openings")&&note&&!note.wallHeightRead&&kind!=="openings")ask("wall-height:"+Math.round(Math.max(...build.walls.map(w=>w.heightM))*1000),`The wall height was not read from the plans. The house stands at ${Math.round(Math.max(...build.walls.map(w=>w.heightM))*1000).toLocaleString("en-AU")} mm.`);
 if(upright||kind==="roof"){
  const house=houseOf(sourceLevels(input),build,input.shell,input.slabs);
  if(!hasRoof(house))stop.push("The house has no roof yet. Add one in the editor first.");
  const gaps=roofGaps(house);
  if(gaps.wallM>0&&gaps.openM/gaps.wallM>.1)stop.push(`The roof doesn't sit on the walls: about ${Math.round(gaps.openM)} m of the ${Math.round(gaps.wallM)} m of outside wall has a gap under it or no roof over it. Fix the roof, or close its gable ends, in the editor first.`);
  else if(hasRoof(house)&&(note?!note.roofRead:!input.shell.roofOptions?.sections?.length))ask("roof:"+input.shell.roof+Math.round(input.shell.pitchDeg*10),"The roof's shape and slope were not read from the plans.");
 }
 if((kind==="slab"||kind==="section")&&note&&!note.slabThicknessRead&&input.shell.slabEnabled!==false)ask("slab:"+input.shell.slabMm,`The slab thickness was not read from the plans. It will be drawn ${input.shell.slabMm} mm thick.`);
 if(kind==="slab"&&input.shell.slabEnabled===false&&!input.slabs.length)stop.push("The house has no slab.");
 if(["ceiling","finishes","section"].includes(kind)){
  if(!build.ceilings.length)stop.push("No rooms or ceilings are drawn in the house yet.");
  levels.forEach((level,n)=>{
   if(!build.ceilings.some(c=>c.levelId===level)&&build.ceilings.length&&build.walls.some(w=>w.levelId===level))stop.push(`Storey ${n+1} has no rooms or ceilings drawn.`);
   if(kind!=="finishes")return;
   for(const c of build.ceilings.filter(c=>c.levelId===level)){
    const name=roomName(input,n,c.proposalId);
    if(reference&&(!name||/no name on plan/i.test(name)))ask(`name:${n}:${c.proposalId}`,`A room${storeyWords(n,all)}${name?` read as ${name.replace(/\s*\(.*\)/,"")}`:""} has no printed name.`);
    if(!c.previewFloorFinish)ask(`finish:${n}:${c.proposalId}`,`${name??"A room"}${storeyWords(n,all)} has no floor finish on the plans. The schedule will say "Not stated".`);
   }
  });
 }
 if(kind==="electrical"){
  const placed=input.items.filter(i=>/^(lights|electrical)-/.test(i.itemId));
  if(!placed.length)stop.push("No lights or power points are in the 3D house.");
  else for(const [rx,words] of [[/^lights-/,"lights"],[/^electrical-(?!smoke|data|double-data|tv)/,"power points or switches"]] as const)if(!placed.some(i=>rx.test(i.itemId)))ask("none:"+words,`There are no ${words} in the 3D house.`);
  const wanted=new Map<string,{words:string;n:number}>();
  for(const s of reference?.storeys??[])for(const [key,[words,n]] of Object.entries(s.lines)){
   if(!key.startsWith("electrical."))continue;
   if(n===null){ask("count:"+key,`The take-off could not count this: ${words}.`);continue;}
   const old=wanted.get(key);wanted.set(key,{words,n:(old?.n??0)+n});
  }
  for(const [key,{words,n}] of wanted){
   const have=placed.filter(i=>ITEM_LINES.find(([rx])=>rx.test(i.itemId))?.[1].includes(key)).length;
   if(have!==n)ask(`points:${key}:${have}:${n}`,`${words}: the take-off has ${n} and the 3D house has ${have}.`);
  }
  if(note?.servicesNotPlaced)ask("services:"+note.servicesNotPlaced,`${note.servicesNotPlaced} electrical point${note.servicesNotPlaced>1?"s were":" was"} read from the plans but not placed in the house.`);
 }
 if(kind==="floor"&&note?.fixturesOutsideHouse)ask("fixtures:"+note.fixturesOutsideHouse,`${note.fixturesOutsideHouse} fitting${note.fixturesOutsideHouse>1?"s were":" was"} read outside the house and left out.`);
 return {stop,confirm};
}

export type PageState={kind:PageKind;title:string;onPlans:SourcePage[]|null;stop:string[];confirm:Check[];ready:boolean};
export function pageStates(input:MissingPagesInput,confirmed:ReadonlySet<string>):PageState[]{
 return PAGE_KINDS.map(kind=>{const a=accountsFor(kind,input);return {kind,title:PAGE_TITLES[kind],onPlans:pagesInTheSet(kind,input.note),...a,ready:!a.stop.length&&a.confirm.every(c=>confirmed.has(c.id))};});
}
/** Missing from the plan set, as far as its own titles say. */
export const isMissing=(s:PageState)=>s.onPlans!==null&&!s.onPlans.length;

// ---- paper -------------------------------------------------------------------------------------------------------------------------------------
let W=420,H=297;
const EDGE=10,FOOT=30,SCALES=[20,50,100,200,250,500,1000],SCALES_IN_FEET=[24,48,96,192,240,360,480,600,1200];
const esc=(s:string)=>s.replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]!));
const n2=(n:number)=>String(Math.round(n*100)/100);
const PEN:Record<LineKind,[number,string,string?]>={outline:[.35,"#111"],opening:[.18,"#111"],roof:[.3,"#111"],ceiling:[.25,"#111"],ground:[.6,"#111"],cut:[.5,"#111"],hidden:[.15,"#777","1.2 .8"]};
const write=(x:number,y:number,text:string,size=2.5,anchor="start",extra="")=>`<text x="${n2(x)}" y="${n2(y)}" font-size="${size}" text-anchor="${anchor}"${extra}>${esc(say(text))}</text>`;
const stroke=(a:PlanPoint,b:PlanPoint,w:number,color="#111",dash?:string)=>`<line x1="${n2(a[0])}" y1="${n2(a[1])}" x2="${n2(b[0])}" y2="${n2(b[1])}" stroke="${color}" stroke-width="${w}"${dash?` stroke-dasharray="${dash}"`:""}/>`;
type Box={x:number;y:number;w:number;h:number};
const scaleFor=(w:number,h:number,box:Box)=>(region().feet?SCALES_IN_FEET:SCALES).find(s=>w*1000/s<=box.w&&h*1000/s<=box.h)??Math.ceil(Math.max(w*1000/box.w,h*1000/box.h)/500)*500;
let fullPage:Box;
/** A3, or the 11 by 17 that printers stock where Letter is the office paper. */
function takePaper(){[W,H]=region().letterPaper?[431.8,279.4]:[420,297];fullPage={x:EDGE+4,y:EDGE+6,w:W-2*EDGE-8,h:H-2*EDGE-FOOT-18};}
takePaper();

/** Title under a drawing, with the scale it is at. */
const caption=(box:Box,title:string,scale:number)=>write(box.x+box.w/2,box.y+box.h+6,title,4,"middle",' font-weight="bold"')+write(box.x+box.w/2,box.y+box.h+10.5,`Scale ${drawnScale(scale)} at ${region().letterPaper?"11 x 17":"A3"}`,2.6,"middle");

function viewOn(view:View,box:Box,scale:number,title:string,marks:{y:number;text:string}[]=[]):string{
 const [x0,y0,x1,y1]=view.bounds,k=1000/scale,ox=box.x+(box.w-(x1-x0)*k)/2,oy=box.y+(box.h+(y1-y0)*k)/2,at=(p:PlanPoint):PlanPoint=>[ox+(p[0]-x0)*k,oy-(p[1]-y0)*k];
 let out=view.fills.map(f=>`<polygon points="${f.map(p=>at(p).map(n2).join(",")).join(" ")}" fill="#555" stroke="#111" stroke-width=".2"/>`).join("");
 for(const l of view.lines){const [w,c,d]=PEN[l.kind];out+=stroke(at(l.a),at(l.b),w,c,d);}
 for(const m of marks){const a=at([x0,m.y]),b=at([x1,m.y]);out+=stroke([a[0]-2,a[1]],[b[0]+2,b[1]],.13,"#777","4 1 1 1")+write(a[0]-3,a[1]+.8,m.text,2.2,"end");}
 const taken:PlanPoint[]=[];
 for(const t of view.texts){const p=at(t.at);if(t.small&&taken.some(q=>Math.abs(q[0]-p[0])<t.text.length*1.3+.8&&Math.abs(q[1]-p[1])<2.2))continue;taken.push(p);out+=write(p[0]+.5,p[1]+.8,t.text,t.small?2:2.3);}
 return out+caption(box,title,scale);
}

/** A plan seen from above, drawn from lines in model metres. */
type Flat={lines:{a:PlanPoint;b:PlanPoint;w:number;color?:string;dash?:string}[];texts:{at:PlanPoint;text:string;size?:number;bold?:boolean;clear?:boolean;turn?:boolean;/** The room it has to fit, in metres. */within?:[number,number]}[]};
function flatOn(flat:Flat,box:Box,title:string,also:(at:(p:PlanPoint)=>PlanPoint,k:number)=>string=()=>""):string{
 const p=flat.lines.flatMap(l=>[l.a,l.b]);if(!p.length)return "";
 const x0=Math.min(...p.map(q=>q[0])),x1=Math.max(...p.map(q=>q[0])),z0=Math.min(...p.map(q=>q[1])),z1=Math.max(...p.map(q=>q[1])),scale=scaleFor(x1-x0,z1-z0,box),k=1000/scale;
 const ox=box.x+(box.w-(x1-x0)*k)/2,oz=box.y+(box.h-(z1-z0)*k)/2,at=(q:PlanPoint):PlanPoint=>[ox+(q[0]-x0)*k,oz+(q[1]-z0)*k];
 let out=flat.lines.map(l=>stroke(at(l.a),at(l.b),l.w,l.color,l.dash)).join("");
 const taken:number[][]=[];
 for(const t of flat.texts){
  const q=at(t.at),wide=(size:number)=>t.text.length*size*.62;let s=t.size??2.1,turn=!!t.turn;
  if(t.within){const [rw,rh]=[t.within[0]*k-.8,t.within[1]*k-.8];turn=wide(s)>rw&&rh>rw;s=Math.max(1.3,Math.min(s,s*(turn?rh:rw)/wide(s)));}
  const half=wide(s)/2,b=turn?[q[0]-s*.8,q[1]-half,q[0]+s*.3,q[1]+half]:[q[0]-half,q[1]-s*.8,q[0]+half,q[1]+s*.3];
  // room names and numbers always show; a dimension that would land on another one is left off and can be read at the next
  if(!t.bold&&taken.some(o=>b[0]<o[2]&&b[2]>o[0]&&b[1]<o[3]&&b[3]>o[1]))continue;
  taken.push(b);
  out+=(t.clear?`<rect x="${n2(b[0]-.4)}" y="${n2(b[1]-.3)}" width="${n2(b[2]-b[0]+.8)}" height="${n2(b[3]-b[1]+.6)}" fill="#fff"/>`:"")+write(q[0],q[1],t.text,n2(s) as unknown as number,"middle",(t.bold?' font-weight="bold"':"")+(turn?` transform="rotate(-90 ${n2(q[0])} ${n2(q[1])})"`:""));
 }
 return out+also(at,k)+caption(box,title,scale);
}

/** Somewhere well inside a room to write its name. */
function middleOf(ring:readonly PlanPoint[],avoid:readonly PlanPoint[]=[]):PlanPoint{
 const inside=(p:PlanPoint)=>{let hit=false;for(let i=0,j=ring.length-1;i<ring.length;j=i++){const a=ring[i],b=ring[j];if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0])hit=!hit;}return hit;};
 const xs=ring.map(p=>p[0]),zs=ring.map(p=>p[1]),x0=Math.min(...xs),x1=Math.max(...xs),z0=Math.min(...zs),z1=Math.max(...zs);
 let best:PlanPoint=[(x0+x1)/2,(z0+z1)/2],most=-1;
 for(let i=1;i<20;i++)for(let j=1;j<20;j++){
  const p:PlanPoint=[x0+(x1-x0)*i/20,z0+(z1-z0)*j/20];if(!inside(p))continue;
  const room=Math.min(...avoid.map(q=>Math.hypot((p[0]-q[0])*.6,p[1]-q[1])),...ring.map((a,n)=>{const b=ring[(n+1)%ring.length],dx=b[0]-a[0],dz=b[1]-a[1],t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dz)/(dx*dx+dz*dz||1)));return Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dz);}));
  if(room>most){most=room;best=p;}
 }
 return best;
}
const sizeOf=(r:readonly PlanPoint[]):[number,number]=>[Math.max(...r.map(p=>p[0]))-Math.min(...r.map(p=>p[0])),Math.max(...r.map(p=>p[1]))-Math.min(...r.map(p=>p[1]))];
const ringArea=(r:readonly PlanPoint[])=>Math.abs(r.reduce((n,a,i)=>{const b=r[(i+1)%r.length];return n+a[0]*b[1]-b[0]*a[1];},0))/2;
const dimension=(a:PlanPoint,b:PlanPoint,out:PlanPoint,off:number):Flat=>{const p:PlanPoint=[a[0]+out[0]*off,a[1]+out[1]*off],q:PlanPoint=[b[0]+out[0]*off,b[1]+out[1]*off],t=.12;
 return {lines:[{a:p,b:q,w:.13},...[p,q].map(e=>({a:[e[0]-out[0]*t,e[1]-out[1]*t] as PlanPoint,b:[e[0]+out[0]*t,e[1]+out[1]*t] as PlanPoint,w:.13}))],texts:[{at:[(p[0]+q[0])/2+out[0]*.12,(p[1]+q[1])/2+out[1]*.12],text:drawnSize(planLength(a,b)*1000),clear:true,turn:Math.abs(b[1]-a[1])>Math.abs(b[0]-a[0])}]};};
function overall(points:readonly PlanPoint[],off:number):Flat{
 if(!points.length)return {lines:[],texts:[]};
 const x0=Math.min(...points.map(p=>p[0])),x1=Math.max(...points.map(p=>p[0])),z0=Math.min(...points.map(p=>p[1])),z1=Math.max(...points.map(p=>p[1]));
 const a=dimension([x0,z1],[x1,z1],[0,1],off),b=dimension([x0,z0],[x0,z1],[-1,0],off);
 return {lines:[...a.lines,...b.lines],texts:[...a.texts,...b.texts]};
}
const outsideOf=(walls:readonly PlacedWall[])=>{const o=walls.filter(isExteriorBoundaryWall);return o.length?o:walls;};
function wallFaces(walls:readonly PlacedWall[],w=.13,dash?:string):Flat["lines"]{
 return architecturalPlan({objects:[]} as unknown as SceneManifest,{walls:walls.map(x=>({...x,openings:[]}))},"all").lines.filter(l=>l.kind==="wall").map(l=>({a:l.a,b:l.b,w,color:"#555",dash}));
}

type Sheet={title:string;body:string;notes:string[]};
const INK:Record<string,[number,string?,string?]>={wall:[.35],opening:[.18,"#111","1 .7"],window:[.2],door:[.18],dimension:[.1,"#555"],floor:[.13,"#888"],fitting:[.13,"#555"],ceiling:[.13,"#888","1 .7"],source:[.13,"#888"],review:[.13,"#888","1 .7"]};

function floorSheets(input:MissingPagesInput,house:House):Sheet[]{
 const numbered=numberedOpenings(input),fittings=planFittings(input.items),cuts=[["x",bestCut(house,"x")],["z",bestCut(house,"z")]] as const;
 return house.levels.filter(l=>l.walls.length).map(level=>{
  const n=levelsOf(input).indexOf(level.id),plan=architecturalPlan({objects:[]} as unknown as SceneManifest,input.build,level.id,undefined,null,[],[],null,input.slabs,false,fittings),all=level.walls.flatMap(w=>[w.start,w.end]),size=overall(all,1.3);
  const flat:Flat={lines:[...plan.lines.map(l=>({a:l.a,b:l.b,w:INK[l.kind][0],color:INK[l.kind][1],dash:INK[l.kind][2]})),...size.lines],texts:[]};
  const tags=new Map<string,Flat["texts"][number]>();
  for(const q of numbered.filter(q=>q.level===level.id&&q.tag[0]!=="O")){const l=planLength(q.wall.start,q.wall.end),t=(q.o.offsetM+q.o.widthM/2)/l,ux=(q.wall.end[0]-q.wall.start[0])/l,uz=(q.wall.end[1]-q.wall.start[1])/l;const at:PlanPoint=[q.wall.start[0]+ux*t*l-uz*.38,q.wall.start[1]+uz*t*l+ux*.38],spot=at.map(v=>Math.round(v*5)).join(","),old=tags.get(spot);
   // one window over another shares its place on the plan
   if(old)old.text+="/"+q.tag;else tags.set(spot,{at,text:q.tag,size:1.9,bold:true});}
  flat.texts.push(...tags.values());
  for(const c of level.ceilings){const at=middleOf(ceilingRing(c),[...tags.values()].map(t=>t.at)),name=roomName(input,n,c.proposalId);if(name)flat.texts.push({at,text:name.replace(/\s*\(no name on plan\)/i,""),size:2.4,bold:true,clear:true,within:sizeOf(ceilingRing(c))});}
  const sizes=plan.labels.filter(l=>/^\d+( clear)?$/.test(l.text)),clear=sizes.filter(l=>l.text.endsWith("clear")),across=plan.lines.filter(l=>l.kind==="dimension");
  flat.texts.push(...size.texts,...(clear.length?clear:sizes).map(l=>{const near=across.map(d=>({d,far:Math.hypot((d.a[0]+d.b[0])/2-l.at[0],(d.a[1]+d.b[1])/2-l.at[1])})).filter(x=>planLength(x.d.a,x.d.b)>.3).sort((a,b)=>a.far-b.far)[0]?.d;return {at:l.at,text:l.text.replace(" clear",""),size:1.8,clear:true,turn:!!near&&Math.abs(near.b[1]-near.a[1])>Math.abs(near.b[0]-near.a[0])};}));
  const xs=all.map(p=>p[0]),zs=all.map(p=>p[1]),x0=Math.min(...xs)-.9,x1=Math.max(...xs)+.9,z0=Math.min(...zs)-.9,z1=Math.max(...zs)+.9;
  if(level===house.levels[0])for(const [axis,cut] of cuts){const a:PlanPoint=axis==="x"?[x0,cut]:[cut,z0],b:PlanPoint=axis==="x"?[x1,cut]:[cut,z1],u:PlanPoint=axis==="x"?[.6,0]:[0,.6],name=axis==="x"?"A":"B";flat.lines.push({a,b:[a[0]+u[0],a[1]+u[1]],w:.5},{a:b,b:[b[0]-u[0],b[1]-u[1]],w:.5});for(const e of [a,b])flat.texts.push({at:[e[0]+(axis==="z"?.3:0),e[1]-(axis==="x"?.15:0)],text:name,size:3,bold:true});}
  return {title:house.levels.length>1?`Floor plan, storey ${n+1}`:"Floor plan",body:flatOn(flat,fullPage,house.levels.length>1?`Floor plan, storey ${n+1}`:"Floor plan"),notes:[clear.length?"Sizes inside rooms are between the wall faces. The two overall sizes are to the lines the outside walls are drawn on. Millimetres.":"Sizes are to the lines the walls are drawn on, in millimetres.","Door and window numbers match the schedule made from this house. A and B mark the sections."]};
 });
}
const SIDE_NAMES={bottom:"from the bottom of the floor plan",top:"from the top of the floor plan",left:"from the left of the floor plan",right:"from the right of the floor plan"} as const;
function elevationSheets(house:House):Sheet[]{
 const views=SIDES.map(side=>({side,view:elevation(house,side)})),half:Box[]=[0,1].map(i=>({x:fullPage.x+24,y:fullPage.y+i*(fullPage.h/2+4),w:fullPage.w-24,h:fullPage.h/2-14}));
 const scale=Math.max(...views.map(v=>scaleFor(v.view.bounds[2]-v.view.bounds[0],v.view.bounds[3]-v.view.bounds[1],half[0])));
 const top=(v:View)=>Math.max(...v.lines.map(l=>Math.max(l.a[1],l.b[1])));
 return [0,2].map(i=>({title:`Elevations ${i/2+1} of 2`,notes:["Each view is named by the side of the floor plan it is seen from.","Cladding, gutters and downpipes are not named. Heights are above the lowest floor.",...(house.levels.some(l=>l.madeUp&&l.roof.length)?["The low flat roof over a storey that sticks out was not read from the plans."]:[])],
  body:views.slice(i,i+2).map((v,j)=>viewOn(v.view,half[j],scale,`Elevation ${i+j+1}, ${SIDE_NAMES[v.side]}`,[...house.levels.map((l,n)=>({y:l.y,text:n?`Floor ${n+1}  +${drawnSize(l.y*1000)}`:"Floor  0"})),...house.levels.slice(-1).map(l=>({y:l.y+Math.min(...outsideOf(l.walls).map(w=>Math.min(w.heightM,w.endHeightM??w.heightM))),text:"Lowest wall top  +"+drawnSize((l.y+Math.min(...outsideOf(l.walls).map(w=>Math.min(w.heightM,w.endHeightM??w.heightM))))*1000)})),{y:top(v.view),text:"Highest point  +"+drawnSize(top(v.view)*1000)}])).join("")}));
}
function sectionSheets(house:House):Sheet[]{
 const half:Box[]=[0,1].map(i=>({x:fullPage.x,y:fullPage.y+i*(fullPage.h/2+4),w:fullPage.w,h:fullPage.h/2-14})),views=(["x","z"] as const).map(a=>section(house,a,bestCut(house,a)));
 const scale=Math.max(...views.map(v=>scaleFor(v.bounds[2]-v.bounds[0],v.bounds[3]-v.bounds[1],half[0])));
 return [{title:"Sections",body:views.map((v,i)=>viewOn(v,half[i],scale,`Section ${i?"B":"A"}`)).join(""),notes:["Heights are from the floor to the ceiling lining, in millimetres.","Framing, footings and insulation are not shown: they come from the engineer and the specification."]}];
}
function roofSheets(house:House):Sheet[]{
 const lower=house.levels.some(l=>l.madeUp&&l.roof.length)?["The low roof over a storey that sticks out was not read from the plans, so it is not shown or measured here."]:[];
 return house.levels.filter(l=>l.roof.length&&!l.madeUp).map(level=>{
  const flat:Flat={lines:[...wallFaces(outsideOf(level.walls),.13,"1.5 1"),...level.edges.filter(e=>e.kind!=="gable").map(e=>({a:[e.a[0],e.a[2]] as PlanPoint,b:[e.b[0],e.b[2]] as PlanPoint,w:e.kind==="fascia"||e.kind==="bargeboard"?.35:.25}))],texts:[]};
  // one arrow on each flat face of the roof, pointing down it
  const faces=new Map<string,{area:number;x:number;z:number;down:PlanPoint;pitch:number}>();
  for(const [a,b,c] of level.roof){
   const u=b.map((v,i)=>v-a[i]),w=c.map((v,i)=>v-a[i]);let n=[u[1]*w[2]-u[2]*w[1],u[2]*w[0]-u[0]*w[2],u[0]*w[1]-u[1]*w[0]];const l=Math.hypot(...n);if(l<1e-6)continue;
   n=n.map(v=>v/l*(n[1]<0?-1:1));if(n[1]<.17)continue;
   const d=a[0]*n[0]+a[1]*n[1]+a[2]*n[2],key=[n[0]*50,n[2]*50,d*4].map(Math.round).join(","),area=l/2*n[1],old=faces.get(key)??{area:0,x:0,z:0,down:[n[0],n[2]] as PlanPoint,pitch:Math.acos(Math.min(1,n[1]))*180/Math.PI};
   old.x+=area*(a[0]+b[0]+c[0])/3;old.z+=area*(a[2]+b[2]+c[2])/3;old.area+=area;faces.set(key,old);
  }
  for(const f of faces.values()){
   if(f.area<1.5)continue;
   const p:PlanPoint=[f.x/f.area,f.z/f.area],l=Math.hypot(...f.down);
   if(f.pitch>.5&&l>.005){const u:PlanPoint=[f.down[0]/l,f.down[1]/l],q:PlanPoint=[p[0]+u[0]*1.1,p[1]+u[1]*1.1];flat.lines.push({a:p,b:q,w:.25},{a:q,b:[q[0]-u[0]*.25-u[1]*.12,q[1]-u[1]*.25+u[0]*.12],w:.25},{a:q,b:[q[0]-u[0]*.25+u[1]*.12,q[1]-u[1]*.25-u[0]*.12],w:.25});}
   flat.texts.push({at:[p[0],p[1]-.25],text:f.pitch<=.5?"Flat":`${Math.round(f.pitch*10)/10}° fall`,size:2.6,bold:true,clear:true});
  }
  const size=overall(level.edges.flatMap(e=>[[e.a[0],e.a[2]],[e.b[0],e.b[2]]] as PlanPoint[]),.9);flat.lines.push(...size.lines);flat.texts.push(...size.texts);
  const title=house.levels.filter(l=>l.roof.length&&!l.madeUp).length>1||house.levels.length>1?`Roof plan, over storey ${house.levels.indexOf(level)+1}`:"Roof plan",area=level.shell?.roofM2??0;
  return {title,body:flatOn(flat,fullPage,title),notes:["Broken lines are the outside walls below. Arrows point down the fall.",...(area?[`Roof area on the slope: ${area.toFixed(1)} m².`]:[]),"Sheeting, battens, trusses and drainage are not shown.",...lower]};
 });
}
function slabSheets(input:MissingPagesInput,house:House):Sheet[]{
 const ground=house.levels[0],flat:Flat={lines:[],texts:[]},edge=input.shell.slabEnabled===false?[]:outsideOf(ground.walls);
 for(const w of edge){const l=planLength(w.start,w.end);if(l<.05)continue;const s=wallAssembly(w.assembly).exteriorSide==="left"?-1:1,h=wallAssembly(w.assembly).thicknessMm/2000,n:PlanPoint=[(w.end[1]-w.start[1])/l*s*h,-(w.end[0]-w.start[0])/l*s*h];
  if(!ground.floor.length)flat.lines.push({a:[w.start[0]+n[0],w.start[1]+n[1]],b:[w.end[0]+n[0],w.end[1]+n[1]],w:.5});const k=Math.sign(s),d=l>=.5?dimension(w.start,w.end,[(w.end[1]-w.start[1])/l*k,-(w.end[0]-w.start[0])/l*k],.5):null;if(d){flat.lines.push(...d.lines);flat.texts.push(...d.texts);}}
 if(edge.length)flat.lines.push(...ground.floor.map(e=>({a:[e.a[0],e.a[2]] as PlanPoint,b:[e.b[0],e.b[2]] as PlanPoint,w:.5})));
 flat.lines.push(...wallFaces(ground.walls.filter(w=>!edge.includes(w)),.1,"1 1"));
 for(const s of input.slabs.filter(s=>s.levelId===ground.id)){const c=slabCorners(s);c.forEach((a,i)=>flat.lines.push({a,b:c[(i+1)%c.length],w:.35}));flat.texts.push({at:middleOf(c),text:`${s.kind[0].toUpperCase()+s.kind.slice(1)} ${s.thicknessMm} mm, ${slabArea(s).toFixed(1)} m²`,size:2,bold:true,clear:true,within:sizeOf(c)});}
 if(edge.length){const ring=ground.ceilings.map(c=>({c,a:ringArea(ceilingRing(c))})).sort((a,b)=>b.a-a.a)[0];if(ring)flat.texts.push({at:middleOf(ceilingRing(ring.c)),text:`House slab ${input.shell.slabMm} mm${ground.shell?`, ${ground.shell.floorM2.toFixed(1)} m²`:""}`,size:2.8,bold:true,clear:true});}
 for(const c of ground.ceilings.filter(c=>c.floorDropM)){const r=ceilingRing(c);r.forEach((a,i)=>flat.lines.push({a,b:r[(i+1)%r.length],w:.2,dash:"2 1"}));flat.texts.push({at:middleOf(r),text:`Step down ${Math.round(c.floorDropM!*1000)}`,size:2.1,bold:true,clear:true});}
 const size=overall(edge.flatMap(w=>[w.start,w.end]),1.7);flat.lines.push(...size.lines);flat.texts.push(...size.texts);
 return [{title:"Slab plan",body:flatOn(flat,fullPage,"Slab plan"),notes:["Set-out only. Footings, thickenings, reinforcement and joints must come from the engineer.","Dimensions are to the lines the walls are drawn on, in millimetres.",...new Set(input.slabs.filter(s=>s.levelId===ground.id).map(s=>`${s.kind[0].toUpperCase()+s.kind.slice(1)} slab top: ${Math.abs(s.topM)<.0005?"level with":`${Math.round(Math.abs(s.topM)*1000)} mm ${s.topM<0?"below":"above"}`} the house floor.`))]}];
}
function itemSheets(input:MissingPagesInput,house:House,kind:"ceiling"|"electrical"):Sheet[]{
 const wanted=(i:PlacedItem)=>kind==="electrical"?/^(lights|electrical)-/.test(i.itemId):i.target==="ceiling";
 return house.levels.filter(l=>l.walls.length).flatMap(level=>{
  const n=levelsOf(input).indexOf(level.id),hosts=new Set(["draft-floor:"+level.id,...level.walls.map(w=>"draft-wall:"+w.proposalId),...level.ceilings.map(c=>"draft-ceiling:"+c.proposalId)]),here=input.items.filter(i=>wanted(i)&&hosts.has(i.hostId));
  if(kind==="electrical"&&!here.length)return [];
  const flat:Flat={lines:wallFaces(level.walls,.25),texts:[]};
  for(const c of level.ceilings){
   const at=middleOf(ceilingRing(c),here.map(i=>[i.point[0],i.point[2]] as PlanPoint)),name=(roomName(input,n,c.proposalId)??"").replace(/\s*\(no name on plan\)/i,""),h=Math.round(c.heightM*1000),rise=Math.round((c.profile?.riseM??0)*1000);
   const room=sizeOf(ceilingRing(c)),tall=Math.min(...room)<1.15;
   if(tall&&name)flat.texts.push({at,text:kind==="ceiling"?`${name} ${h}${rise?` to ${h+rise}`:""}`:name,size:2.1,bold:true,clear:true,within:room});
   else{
   if(name)flat.texts.push({at:[at[0],at[1]-(kind==="ceiling"?.1:0)],text:name,size:2.3,bold:true,clear:true,within:room});
   if(kind==="ceiling")flat.texts.push({at:[at[0],at[1]+.42],text:rise?`${drawnSize(h)} to ${drawnSize(h+rise)} raked`:drawnSize(h),size:2.1,bold:true,clear:true,within:room});
   }
  }
  const sorts=[...new Set(here.map(i=>i.itemId))].sort(),key=(id:string)=>String.fromCharCode(65+sorts.indexOf(id)%26)+(sorts.indexOf(id)>=26?"2":"");
  const marks=(at:(p:PlanPoint)=>PlanPoint)=>here.map(i=>{const [x,y]=at([i.point[0],i.point[2]]);return `<circle cx="${n2(x)}" cy="${n2(y)}" r="1.5" fill="#fff" stroke="#111" stroke-width=".25"/>`+write(x,y+.75,key(i.itemId),2,"middle");}).join("");
  const title=PAGE_TITLES[kind]+(house.levels.length>1?`, storey ${n+1}`:"");
  return [{title,body:flatOn(flat,{...fullPage,w:fullPage.w-(sorts.length?74:0)},title,marks)+(sorts.length?write(W-EDGE-74,EDGE+12,"Key",3.5,"start",' font-weight="bold"')+sorts.map((id,j)=>write(W-EDGE-74,EDGE+18+j*4.5,`${key(id)}   ${(getCatalogueItem(id)?.label??id).slice(0,40)}   (${here.filter(i=>i.itemId===id).length})`,2.2)).join(""):""),
   notes:kind==="ceiling"?["Heights are from the floor to the ceiling lining, in millimetres."]:["Positions are where the points stand in the 3D house. Circuits and switching are not shown."]}];
 });
}
/** A table over as many sheets as it needs. */
function table(title:string,heads:[string,number][],rows:string[][],notes:string[]):Sheet[]{
 const line=5.6,fit=Math.floor((fullPage.h-6)/line)-1,parts=Math.max(1,Math.ceil(rows.length/fit)),cut=(s:string,w:number)=>s.length*1.35>w-2?s.slice(0,Math.max(1,Math.floor((w-2)/1.35)-1))+"…":s;
 return Array.from({length:parts},(_,p)=>{
  let out="",y=fullPage.y+8;const width=heads.reduce((n,h)=>n+h[1],0);
  const row=(cells:string[],bold:boolean)=>{let x=fullPage.x;cells.forEach((c,i)=>{out+=write(x+1,y,cut(c,heads[i][1]),2.5,"start",bold?' font-weight="bold"':"");x+=heads[i][1];});out+=stroke([fullPage.x,y+1.7],[fullPage.x+width,y+1.7],bold?.35:.1);y+=line;};
  row(heads.map(h=>h[0]),true);rows.slice(p*fit,(p+1)*fit).forEach(r=>row(r,false));
  return {title:parts>1?`${title} ${p+1} of ${parts}`:title,body:out,notes};
 });
}
const mm=(v:number)=>region().feet?drawnSize(v*1000):Math.round(v*1000).toLocaleString("en-AU");
function openingSheets(input:MissingPagesInput):Sheet[]{
 const all=levelsOf(input).length,rows=numberedOpenings(input).map(q=>[q.tag,q.kind[0].toUpperCase()+q.kind.slice(1),...(all>1?[String(q.storey+1)]:[]),mm(q.o.widthM),mm(q.o.heightM),q.o.openingKind==="window"?mm(q.o.sillHeightM):"",q.o.glassFinish?q.o.glassFinish[0].toUpperCase()+q.o.glassFinish.slice(1):"",isExteriorBoundaryWall(q.wall)?"Outside":"Inside",q.rooms.map(r=>r.replace(/\s*\(no name on plan\)/i,"")).join(" / ")]);
 return table(PAGE_TITLES.openings,[["No.",18],["Type",50],...(all>1?[["Storey",18] as [string,number]]:[]),["Width mm",26],["Height mm",26],["Sill mm",24],["Glass",28],["Wall",24],["Rooms",150]],rows.sort((a,b)=>"DWO".indexOf(a[0][0])-"DWO".indexOf(b[0][0])||a[0].localeCompare(b[0])),["Sizes are the openings in the 3D house. Check them on site before ordering."]);
}
function finishSheets(input:MissingPagesInput):Sheet[]{
 const levels=levelsOf(input),all=levels.length,tiled=(s:string)=>s[0].toUpperCase()+s.slice(1);
 const rows=levels.flatMap((level,n)=>input.build.ceilings.filter(c=>c.levelId===level).map(c=>{const rise=c.profile?.riseM??0;return [(roomName(input,n,c.proposalId)??"Room").replace(/\s*\(no name on plan\)/i,""),...(all>1?[String(n+1)]:[]),measure(ringArea(ceilingRing(c)),"m²")[0].toFixed(1),c.previewFloorFinish?tiled(String(c.previewFloorFinish)):"Not stated",rise?`${mm(c.heightM)} to ${mm(c.heightM+rise)}`:mm(c.heightM),rise?"Raked":"Flat",c.junction==="square-set"?"Square set":c.junction==="shadowline"?"Shadowline":c.junction==="cove"?"Cornice":"Not stated"];}));
 return table(PAGE_TITLES.finishes,[["Room",110],...(all>1?[["Storey",20] as [string,number]]:[]),["Floor m²",28],["Floor finish",50],["Ceiling mm",50],["Ceiling",35],["Ceiling edge",45]],rows,["Areas are inside the rooms as they stand in the 3D house."]);
}

export type MadePage={kind:PageKind;title:string;svg:string};
/** The pages asked for. Any that are not accounted for are refused, whatever the caller thinks. */
export function makePages(kinds:readonly PageKind[],input:MissingPagesInput,confirmed:ReadonlySet<string>,day:string):MadePage[]{
 takePaper();
 const house=houseOf(sourceLevels(input),input.build,input.shell,input.slabs),made:{kind:PageKind;sheet:Sheet;checked:number}[]=[];
 for(const state of pageStates(input,confirmed)){
  if(!kinds.includes(state.kind))continue;
  if(!state.ready)throw new Error(`${state.title} is not ready: ${state.stop[0]??state.confirm.find(c=>!confirmed.has(c.id))?.text}`);
  const k=state.kind,sheets=k==="floor"?floorSheets(input,house):k==="elevation"?elevationSheets(house):k==="section"?sectionSheets(house):k==="roof"?roofSheets(house):k==="slab"?slabSheets(input,house):k==="openings"?openingSheets(input):k==="finishes"?finishSheets(input):itemSheets(input,house,k);
  made.push(...sheets.map(sheet=>({kind:k,sheet,checked:state.confirm.length})));
 }
 return made.map(({kind,sheet,checked},i)=>{
  const y=H-EDGE-FOOT,notes=[...sheet.notes,...(checked?[`${checked} item${checked>1?"s":""} on this page ${checked>1?"were":"was"} not read from the plans and ${checked>1?"were":"was"} confirmed by the user.`]:[])];
  return {kind,title:sheet.title,svg:`<svg xmlns="http://www.w3.org/2000/svg" width="${W}mm" height="${H}mm" viewBox="0 0 ${W} ${H}" font-family="Arial, Helvetica, sans-serif" fill="#111"><rect width="${W}" height="${H}" fill="#fff"/><rect x="${EDGE}" y="${EDGE}" width="${W-2*EDGE}" height="${H-2*EDGE}" fill="none" stroke="#111" stroke-width=".5"/>${sheet.body}${stroke([EDGE,y],[W-EDGE,y],.5)}${stroke([W-EDGE-130,y],[W-EDGE-130,H-EDGE],.35)}${notes.map((t,j)=>write(EDGE+4,y+6+j*4.4,t,2.6)).join("")}${write(EDGE+4,H-EDGE-3,"MADE FROM THE 3D HOUSE. Not one of the original plans, not certified, and not for construction until checked.",2.9,"start",' font-weight="bold"')}${write(W-EDGE-126,y+8,sheet.title,5,"start",' font-weight="bold"')}${write(W-EDGE-126,y+15,input.name.slice(0,60),3.4)}${write(W-EDGE-126,y+21,`Made ${day}`,2.8)}${write(W-EDGE-4,y+21,`Page M${i+1} of ${made.length}`,3.2,"end",' font-weight="bold"')}</svg>`};
 });
}
export function pagesDocument(pages:readonly MadePage[],name:string):string{
 return `<!doctype html><html lang="${region().locale}"><head><meta charset="utf-8"><title>${esc(name)}: pages made from the 3D house</title><style>@page{size:${region().letterPaper?"11in 17in":"A3"} landscape;margin:0}body{margin:0;background:#ddd}svg{display:block;background:#fff}@media screen{svg{width:min(100%,1400px);height:auto;margin:12px auto;box-shadow:0 1px 6px #0006}}@media print{body{background:#fff}svg{width:${W}mm;height:${H-.5}mm;break-after:page;break-inside:avoid}svg:last-child{break-after:auto}}</style></head><body>${pages.map(p=>p.svg).join("")}</body></html>`;
}
