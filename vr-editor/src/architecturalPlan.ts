import {drawnSize} from "./region.ts";
import {swingLeafSpan} from "./localDoorMotion.ts";
import {localDesignElevations} from "./designStoreys.ts";
import {slabCorners} from "./independentSlabs.ts";
import type {IndependentSlab} from "./independentSlabs.ts";
import type {SceneManifest} from "./types.ts";
import type {BuildState,CeilingDraft,PlacedWall,PlanPoint,WallVisual} from "./buildPlacement.ts";
import {openingFits,planLength} from "./buildPlacement.ts";
import {wallAssembly} from "./wallProfiles.ts";
import {wallCornerJoins} from "./wallCornerJoin.ts";
import type {DraftShell} from "./connectedDraftShell.ts";
import {projectPlan,projectWall} from "./footprintResize.ts";
import type {FootprintProjection} from "./footprintResize.ts";
import type {PlanFitting} from "./planFittings.ts";

type PlanEditTarget =
 | {kind:"wall"; object:PlacedWall}
 | {kind:"ceiling"; object:CeilingDraft}
 | {kind:"slab"; object:IndependentSlab}
 | {kind:"opening"; object:PlacedWall["openings"][number]};

export function planEditDimensions(target: PlanEditTarget): string {
 const mm = (value: number) => Math.round(value * 1000);
 switch (target.kind) {
  case "wall": {
   const {start,end,heightM} = target.object;
   return `Wall ${mm(planLength(start,end))} mm long · ${mm(heightM)} mm high`;
  }
  case "ceiling": {
   const {start,end,heightM} = target.object;
   return `Ceiling ${mm(Math.abs(end[0]-start[0]))} × ${mm(Math.abs(end[1]-start[1]))} mm · height ${mm(heightM)} mm`;
  }
  case "slab": {
   const {widthM,depthM,thicknessMm} = target.object;
   return `Slab ${mm(widthM)} × ${mm(depthM)} mm · ${thicknessMm} mm thick`;
  }
  case "opening": {
   const {widthM,heightM,offsetM,doorLeafWidthM} = target.object;
   return `Opening ${mm(doorLeafWidthM??widthM)} × ${mm(heightM)} mm · ${mm(offsetM)} mm from wall start`;
  }
 }
}

type PlanLine={a:PlanPoint;b:PlanPoint;kind:"wall"|"source"|"review"|"opening"|"window"|"door"|"dimension"|"floor"|"ceiling"|"fitting";weight:number};
type PlanText={at:PlanPoint;text:string};
export type PlanDrawing={lines:PlanLine[];labels:PlanText[];bounds:[number,number,number,number];level:string;unlocated:number};
type Move={objectId:string;dx:number;dz:number};
/** All geometry in model metres. Only editable draft walls have known physical thickness.
 * Source lines and positioned openings remain review evidence, never invented assemblies. */
export function architecturalPlan(scene:SceneManifest,build:Pick<BuildState,"walls">&Partial<Pick<BuildState,"ceilings">>,level:string,visible?:ReadonlySet<string>,projection:FootprintProjection|null=null,moves:readonly Move[]=[],extra:readonly WallVisual[]=[],shell:DraftShell|null=null,slabs:readonly IndependentSlab[]=[],showCeilings=false,fittings:readonly PlanFitting[]=[]):PlanDrawing{
 const lines:PlanLine[]=[],labels:PlanText[]=[];let unlocated=0;
 const moveMap=new Map(moves.map(m=>[m.objectId,m]));
 function line(a:PlanPoint,b:PlanPoint,kind:PlanLine["kind"],weight=1){
  if([...a,...b].every(Number.isFinite)&&planLength(a,b)>1e-7)lines.push({a,b,kind,weight});
 }
 for(const row of scene.objects){
  const g=row.geometry;
  if(row.objectType!=="wall"||!g||(level!=="all"&&row.levelId!==level)||(visible&&!visible.has(row.objectId)))continue;
  const move=moveMap.get(row.objectId),transform=(p:PlanPoint):PlanPoint=>{
   const q=projection?projectPlan(p,projection):p;
   return [q[0]+(move?.dx??0)*(projection?.scaleX??1),q[1]+(move?.dz??0)*(projection?.scaleZ??1)];
  };
  const a=transform(g.start),b=transform(g.end),length=planLength(g.start,g.end);
  if(length<1e-7)continue;
  line(a,b,row.renderState==="verified"?"source":"review",1);
  const positioned=row.openingReview?.positioned??[];
  unlocated+=Math.max(0,(row.openingReview?.recordCount??0)-positioned.length);
  for(const o of positioned){
   const point=(d:number):PlanPoint=>transform([g.start[0]+(g.end[0]-g.start[0])*d/length,g.start[1]+(g.end[1]-g.start[1])*d/length]);
   const p=point(o.offsetM),q=point(o.offsetM+o.widthM);
   line(p,q,o.kind==="window"?"window":"opening",2);
  }
 }
 // Only authenticated floor triangles: cancel shared triangulation edges, not
 // actual room/slab perimeter edges. Never reconstruct a floor from wall guesses.
 const rows=new Map(scene.objects.map(row=>[row.objectId,row]));
 for(const surface of scene.sourceSurfaces??[]){
  const row=rows.get(surface.objectId);
  if(surface.kind!=="floor"||surface.renderState!=="verified"||!row||(level!=="all"&&row.levelId!==level)||(visible&&!visible.has(row.objectId)))continue;
  const edges=new Map<string,{a:PlanPoint;b:PlanPoint;count:number}>();
  const key=(p:PlanPoint)=>p.map(x=>Math.round(x*1e7)).join(",");
  for(let i=0;i<surface.vertices.length;i+=3){
   const tri=surface.vertices.slice(i,i+3).map(v=>[v[0],v[2]] as PlanPoint);
   if(tri.length!==3)continue;
   for(let j=0;j<3;j++){
    const a=tri[j],b=tri[(j+1)%3],k=[key(a),key(b)].sort().join("|"),prev=edges.get(k);
    if(prev)prev.count++;else edges.set(k,{a,b,count:1});
   }
  }
  for(const e of edges.values())if(e.count===1)line(projection?projectPlan(e.a,projection):e.a,projection?projectPlan(e.b,projection):e.b,"floor",.75);
 }
 const unique=new Map<string,WallVisual>([...extra,...build.walls].map(w=>[w.proposalId,w]));
 const local=[...unique.values()].filter(w=>level==="all"||w.levelId===level).map(w=>projection?projectWall(w,projection):w);
 const joins=wallCornerJoins(local);
 const clearEdges=(build.ceilings??[]).flatMap(c=>{
  if((level!=="all"&&c.levelId!==level)||!c.polygon?.length)return [];
  const pts=c.polygon.map(p=>projection?projectPlan(p,projection):p);
  return pts.map((a,i)=>({a,b:pts[(i+1)%pts.length],levelId:c.levelId}));
 });
 const claimedClear=new Set<string>();
 if(shell&&(level==="all"||shell.levelId===level)){
  const edges=new Map<string,{a:PlanPoint;b:PlanPoint;count:number}>();
  for(const surface of shell.surfaces.filter(s=>s.kind==="floor"))for(let i=0;i<surface.vertices.length;i+=3){
   const tri=surface.vertices.slice(i,i+3);if(tri.length!==3||!tri.every(v=>Math.abs(v[1]-.002)<1e-6))continue;
   for(let j=0;j<3;j++){const a:PlanPoint=[tri[j][0],tri[j][2]],b:PlanPoint=[tri[(j+1)%3][0],tri[(j+1)%3][2]],k=[a.join(","),b.join(",")].sort().join("|");const old=edges.get(k);if(old)old.count++;else edges.set(k,{a,b,count:1});}
  }
  for(const e of edges.values())if(e.count===1)line(e.a,e.b,"floor",1.5);
 }
 for(const w of local){
  const length=planLength(w.start,w.end);
  if(!Number.isFinite(length)||length<.05)continue;
  const ux=(w.end[0]-w.start[0])/length,uz=(w.end[1]-w.start[1])/length,t=wallAssembly(w.assembly).thicknessMm/2000;
  const p=(x:number,z:number):PlanPoint=>[w.start[0]+ux*x-uz*z,w.start[1]+uz*x+ux*z];
  const openings=(w.openings??[]).filter(o=>openingFits(w,o)).sort((a,b)=>a.offsetM-b.offsetM);
  function solid(a:number,b:number){
   if(b-a<1e-7)return;
   const join=joins.get(w.proposalId),start=a<1e-7?join?.start:undefined,end=Math.abs(b-length)<1e-7?join?.end:undefined;
   const al=start?.left??p(a,t),ar=start?.right??p(a,-t),bl=end?.left??p(b,t),br=end?.right??p(b,-t);
   line(ar,br,"wall",2);line(al,bl,"wall",2);
   if(!start)line(ar,al,"wall");if(!end)line(br,bl,"wall");
  }
  let cursor=0;
  for(const o of openings){
   if(o.offsetM<cursor-1e-7)continue;
   solid(cursor,o.offsetM);cursor=o.offsetM+o.widthM;
   if(o.openingKind==="window"){
    line(p(o.offsetM,-t*.35),p(cursor,-t*.35),"window");line(p(o.offsetM,t*.35),p(cursor,t*.35),"window");
   }else if(o.openingKind==="door"){
    if(o.doorMechanism&&o.doorMechanism!=="swing"){line(p(o.offsetM,-t*.35),p(cursor,-t*.35),"door");line(p(o.offsetM,t*.35),p(cursor,t*.35),"door");continue;}
    if(o.doorSwingUnverified){line(p(o.offsetM,0),p(cursor,0),"opening");continue;}
    const sign=o.doorHingeEnd==="end"?-1:1,side=o.doorSwingSide==="left"?1:-1;
    const leafSpan=swingLeafSpan(o),leaf=leafSpan.width,hinge=leafSpan.offset+(sign===-1?leaf:0);
    line(p(hinge,0),p(hinge,side*leaf),"door");
    for(let i=0;i<12;i++){
     const a=i*Math.PI/24,b=(i+1)*Math.PI/24;
     line(p(hinge+sign*leaf*Math.cos(a),side*leaf*Math.sin(a)),p(hinge+sign*leaf*Math.cos(b),side*leaf*Math.sin(b)),"door");
    }
    if(o.doorLeafWidthM!==undefined)labels.push({at:p(o.offsetM+o.widthM/2,side*.14),text:drawnSize(o.doorLeafWidthM*1000)});
   }else line(p(o.offsetM,0),p(cursor,0),"opening");
  }
  solid(cursor,length);
  if(labels.length<120&&length>=.5){
   let clear=false;
   for(const e of clearEdges){
    if(e.levelId!==w.levelId)continue;
    const project=(q:PlanPoint)=>[(q[0]-w.start[0])*ux+(q[1]-w.start[1])*uz,-(q[0]-w.start[0])*uz+(q[1]-w.start[1])*ux];
    const a=project(e.a),b=project(e.b),span=Math.abs(b[0]-a[0]);
    if(span<.5||Math.abs(a[1]-b[1])>.018||Math.abs(Math.abs((a[1]+b[1])/2)-t)>.055||
       Math.min(a[0],b[0])<-.15||Math.max(a[0],b[0])>length+.15)continue;
    const key=[e.levelId,[e.a.join(","),e.b.join(",")].sort().join("|")].join(":");
    clear=true;if(claimedClear.has(key))continue;claimedClear.add(key);
    const side=Math.sign(a[1])||1,offset=(a[1]+b[1])/2+side*.17;
    line(p(a[0],offset),p(b[0],offset),"dimension");
    for(const x of [a[0],b[0]])line(p(x,offset-.06),p(x,offset+.06),"dimension");
    const mm=Math.round(span*1000),ten=Math.round(mm/10)*10;
    labels.push({at:p((a[0]+b[0])/2,offset+side*.10),text:drawnSize(Math.abs(mm-ten)<=2?ten:mm)+" clear"});
   }
   if(!clear){
    const offset=t+.24;
    line(p(0,offset),p(length,offset),"dimension");
    for(const x of [0,length])line(p(x,offset-.06),p(x,offset+.06),"dimension");
    labels.push({at:p(length/2,offset+.11),text:drawnSize(length*1000)});
   }
  }
 }
 for(const f of fittings)if(level==="all"||f.levelId===level)for(const [a,b] of f.lines)line(projection?projectPlan(a,projection):a,projection?projectPlan(b,projection):b,"fitting",.6);
 for(const slab of slabs){if(level!=="all"&&slab.levelId!==level)continue;const corners=slabCorners(slab);for(let i=0;i<corners.length;i++)line(corners[i],corners[(i+1)%corners.length],"floor",2);labels.push({at:[slab.x+slab.widthM/2,slab.z+slab.depthM/2],text:slab.kind+" slab"});}
 if(showCeilings)for(const ceiling of build.ceilings??[]){
  if(level!=="all"&&ceiling.levelId!==level)continue;
  const a=projection?projectPlan(ceiling.start,projection):ceiling.start,b=projection?projectPlan(ceiling.end,projection):ceiling.end;
  if(![...a,...b,ceiling.heightM].every(Number.isFinite)||ceiling.heightM<=0||Math.abs(a[0]-b[0])<1e-7||Math.abs(a[1]-b[1])<1e-7)continue;
  const corners:PlanPoint[]=[a,[b[0],a[1]],b,[a[0],b[1]]];
  for(let i=0;i<corners.length;i++)line(corners[i],corners[(i+1)%corners.length],"ceiling",1);
  if(labels.length<120)labels.push({at:[(a[0]+b[0])/2,(a[1]+b[1])/2],text:"Ceiling "+Math.round(ceiling.heightM*1000)+" mm"});
 }
 let minX=Infinity,minZ=Infinity,maxX=-Infinity,maxZ=-Infinity;
 for(const l of lines)for(const p of [l.a,l.b]){minX=Math.min(minX,p[0]);minZ=Math.min(minZ,p[1]);maxX=Math.max(maxX,p[0]);maxZ=Math.max(maxZ,p[1]);}
 if(!Number.isFinite(minX)){minX=0;minZ=0;maxX=1;maxZ=1;}
 return {lines,labels,bounds:[minX,minZ,maxX,maxZ],level,unlocated};
}
/** Same paper-style drawing on desktop and headset, with metric scale bar. */
export function paintArchitecturalPlan(ctx:CanvasRenderingContext2D,plan:PlanDrawing,width:number,height:number){
 ctx.clearRect(0,0,width,height);ctx.fillStyle="#faf9f5";ctx.fillRect(0,0,width,height);
 const pad=width*.08,top=height*.12,bottom=height*.15;
 const [x0,z0,x1,z1]=plan.bounds;
 const scale=Math.min((width-2*pad)/Math.max(x1-x0,.1),(height-top-bottom)/Math.max(z1-z0,.1));
 const ox=(width-(x1-x0)*scale)/2,oz=top+(height-top-bottom-(z1-z0)*scale)/2;
 const pos=(p:PlanPoint):PlanPoint=>[ox+(p[0]-x0)*scale,oz+(p[1]-z0)*scale];
 const colors={wall:"#25313a",source:"#505a64",review:"#99703f",opening:"#99703f",window:"#397b99",door:"#496272",dimension:"#78818a",floor:"#b1aaa0",ceiling:"#087f8c",fitting:"#7a6f8f"};
 ctx.lineCap="butt";
 for(const l of [...plan.lines.filter(l=>l.kind==="floor"||l.kind==="fitting"),...plan.lines.filter(l=>l.kind!=="floor"&&l.kind!=="fitting")]){
  const a=pos(l.a),b=pos(l.b);
  ctx.strokeStyle=colors[l.kind];ctx.lineWidth=Math.max(1,width/1000*l.weight*1.6);
  ctx.setLineDash(l.kind==="review"||l.kind==="opening"||l.kind==="ceiling"?[5,4]:[]);
  ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.stroke();
 }
 ctx.setLineDash([]);ctx.textAlign="center";const letter=Math.max(11,width*.0105);ctx.font=letter+"px sans-serif";ctx.fillStyle="#4c5560";
 // Two sizes on top of each other read as neither: the first one stands and the drawing still carries its line.
 const taken:number[][]=[];
 for(const l of plan.labels){
  const p=pos(l.at),half=(ctx.measureText?.(l.text)?.width??l.text.length*letter*.55)/2+2,b=[p[0]-half,p[1]-letter,p[0]+half,p[1]+letter*.25];
  if(taken.some(o=>b[0]<o[2]&&b[2]>o[0]&&b[1]<o[3]&&b[3]>o[1]))continue;
  taken.push(b);ctx.fillText(l.text,p[0],p[1]);
 }
 ctx.textAlign="left";ctx.fillStyle="#25313a";ctx.font="bold "+Math.round(width*.029)+"px sans-serif";
 ctx.fillText("ARCHITECTURAL PLAN · "+plan.level.toUpperCase(),pad,top*.5,width-2*pad);
 const available=(width*.28)/scale,bar=[.1,.2,.5,1,2,5,10,20,50,100].filter(x=>x<=available).pop()??available;
 const y=height-bottom*.8;ctx.fillRect(pad,y,bar*scale,4);
 ctx.font=Math.round(width*.016)+"px sans-serif";ctx.fillText(bar.toPrecision(2)+" m",pad,y-5);
 ctx.font=Math.round(width*.015)+"px sans-serif";ctx.fillText("Dark: draft walls  ·  Grey/ochre: source evidence  ·  Blue: openings  ·  Purple: fittings",pad,height-bottom*.35,width-2*pad);
 ctx.fillText("Draft dimensions in mm · Not a certified drawing"+(plan.unlocated?" · "+plan.unlocated+" unlocated openings":""),pad,height-bottom*.12,width-2*pad);
}

/** Live orthographic design elevations and section cuts. No imported datum is guessed. */
export function architecturalVerticalDrawing(scene:SceneManifest,build:BuildState,axis:"x"|"z",cut:number|null=null):PlanDrawing{
 const sources=[...new Set(scene.objects.map(o=>o.levelId).filter((id):id is string=>!!id))];
 const elevations=localDesignElevations(sources,build),along=axis==="x"?0:1,cross=1-along;
 const lines:PlanLine[]=[],labels:PlanText[]=[];let unlocated=0;
 const line=(a:PlanPoint,b:PlanPoint,kind:PlanLine["kind"],weight=1)=>{if([...a,...b].every(Number.isFinite)&&planLength(a,b)>1e-7)lines.push({a,b,kind,weight});};
 const rect=(x:number,y:number,w:number,h:number,kind:PlanLine["kind"])=>{const p:PlanPoint[]=[[x,-y],[x+w,-y],[x+w,-y-h],[x,-y-h]];for(let i=0;i<4;i++)line(p[i],p[(i+1)%4],kind,2);};
 for(const w of build.walls){
  const y=elevations[w.levelId];if(!Number.isFinite(y)){unlocated++;continue;}
  if(cut!==null){const a=w.start[cross],b=w.end[cross];if(cut<Math.min(a,b)||cut>Math.max(a,b)||Math.abs(b-a)<1e-9)continue;
   const t=(cut-a)/(b-a),x=w.start[along]+t*(w.end[along]-w.start[along]),length=planLength(w.start,w.end),offset=t*length;
   const opening=w.openings.find(o=>openingFits(w,o)&&offset>=o.offsetM&&offset<=o.offsetM+o.widthM);
   const thickness=wallAssembly(w.assembly).thicknessMm/1000*length/Math.abs(b-a);
   if(opening){rect(x-thickness/2,y,thickness,opening.sillHeightM,"wall");rect(x-thickness/2,y+opening.sillHeightM+opening.heightM,thickness,w.heightM-opening.sillHeightM-opening.heightM,"wall");}
   else rect(x-thickness/2,y,thickness,w.heightM,"wall");
  }else{
   const a=w.start[along],b=w.end[along],length=planLength(w.start,w.end);if(length<1e-7||Math.abs(b-a)<1e-7)continue;
   rect(Math.min(a,b),y,Math.abs(b-a),w.heightM,"wall");
   for(const o of w.openings){if(!openingFits(w,o))continue;const x=a+(b-a)*o.offsetM/length,x2=a+(b-a)*(o.offsetM+o.widthM)/length;rect(Math.min(x,x2),y+o.sillHeightM,Math.abs(x2-x),o.heightM,o.openingKind==="window"?"window":"door");}
  }
 }
 for(const c of build.ceilings){
  const y=elevations[c.levelId];if(!Number.isFinite(y))continue;
  const p=c.polygon??[c.start,[c.end[0],c.start[1]],c.end,[c.start[0],c.end[1]]] as PlanPoint[];
  if(cut!==null){const hits:number[]=[];for(let i=0;i<p.length;i++){const a=p[i],b=p[(i+1)%p.length];if((a[cross]<=cut&&b[cross]>cut)||(b[cross]<=cut&&a[cross]>cut))hits.push(a[along]+(b[along]-a[along])*(cut-a[cross])/(b[cross]-a[cross]));}hits.sort((a,b)=>a-b);for(let i=0;i+1<hits.length;i+=2)line([hits[i],-y-c.heightM],[hits[i+1],-y-c.heightM],"ceiling",2);}
  else line([Math.min(...p.map(v=>v[along])),-y-c.heightM],[Math.max(...p.map(v=>v[along])),-y-c.heightM],"ceiling",2);
 }
 const points=lines.flatMap(l=>[l.a,l.b]);const bounds:[number,number,number,number]=points.length?[Math.min(...points.map(p=>p[0])),Math.min(...points.map(p=>p[1])),Math.max(...points.map(p=>p[0])),Math.max(...points.map(p=>p[1]))]:[0,-1,1,0];
 for(const [i,[id,y]] of Object.entries(elevations).entries())labels.push({at:[bounds[0],-y-.08],text:(i===0?"Base":"Storey "+i)+" · "+Math.round(y*1000)+" mm"});
 return {lines,labels,bounds,level:cut===null?"Design elevation "+axis.toUpperCase():"Design section "+axis.toUpperCase()+" at "+cut.toFixed(2)+" m",unlocated};
}
