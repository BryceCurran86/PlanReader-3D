import {validSlab} from "./independentSlabs";
import type {IndependentSlab} from "./independentSlabs";
import {useEffect,useMemo,useRef,useState} from "react";
import type {PointerEvent} from "react";
import {architecturalPlan,architecturalVerticalDrawing,paintArchitecturalPlan,planEditDimensions} from "./architecturalPlan";
import {flushDelta,wallsToMove} from "./squareWallEdit";
import {currentPlanFittings} from "./planFittings";
import {millimetrePoint,validEditedWall,validCeiling,newPlacementId} from "./buildPlacement";
import type {BuildAction,BuildState,PlanPoint,PlacedWall,CeilingDraft} from "./buildPlacement";
type Inputs=Parameters<typeof architecturalPlan>;
type Props={scene:Inputs[0];build:BuildState;level:Inputs[2];visible:Inputs[3];projection:Inputs[4];moves:Inputs[5];extra:Inputs[6];shell?:Inputs[7];slabs?:Inputs[8];draftSelection?:string|null;onSlabEdit?:(previous:IndependentSlab,next:IndependentSlab)=>void;onEdit?:(action:BuildAction)=>void;onSelect?:(id:string|null)=>void;blocked?:boolean};
type Target={kind:"wall";object:PlacedWall}|{kind:"ceiling";object:CeilingDraft};
type Transform={scale:number;ox:number;oz:number;x0:number;z0:number};
function transform(bounds:InputsBounds):Transform{
 const [x0,z0,x1,z1]=bounds,scale=Math.min(1176/Math.max(x1-x0,.1),730/Math.max(z1-z0,.1));
 return {scale,ox:(1400-(x1-x0)*scale)/2,oz:120+(730-(z1-z0)*scale)/2,x0,z0};
}
type InputsBounds=ReturnType<typeof architecturalPlan>["bounds"];
function modelPoint(e:PointerEvent<HTMLCanvasElement>,t:Transform):PlanPoint{
 const r=e.currentTarget.getBoundingClientRect();
 return [t.x0+((e.clientX-r.left)*1400/r.width-t.ox)/t.scale,t.z0+((e.clientY-r.top)*1000/r.height-t.oz)/t.scale];
}
function distance(p:PlanPoint,a:PlanPoint,b:PlanPoint){
 const dx=b[0]-a[0],dz=b[1]-a[1],d=dx*dx+dz*dz;
 const f=d?Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dz)/d)):0;
 return Math.hypot(p[0]-a[0]-dx*f,p[1]-a[1]-dz*f);
}
export function ArchitecturalPlan({scene,build,level,visible,projection,moves,extra,shell,slabs,draftSelection,onSlabEdit,onEdit,onSelect,blocked}:Props){
 const canvas=useRef<HTMLCanvasElement>(null);
 const [kind,setKind]=useState<"wall"|"ceiling"|"slab"|"opening">(
  ()=>build.ceilings.some(c=>c.proposalId===draftSelection)?"ceiling":"wall",
 );
 const [drawingMode,setDrawingMode]=useState<"plan"|"elevation-x"|"elevation-z"|"section-x"|"section-z">("plan");
 const [sectionCut,setSectionCut]=useState(0);
 const drawing=useMemo(()=>drawingMode!=="plan"?architecturalVerticalDrawing(scene,build,drawingMode.endsWith("x")?"x":"z",drawingMode.startsWith("section")?sectionCut:null):architecturalPlan(scene,build,level,visible,projection,moves,extra,shell,slabs,kind==="ceiling",currentPlanFittings()),[scene,build.walls,build.ceilings,level,visible,projection,moves,extra,shell,slabs,kind,drawingMode,sectionCut,build.designStoreys]);
 const t=useMemo(()=>transform(drawing.bounds),[drawing]);
 const [edit,setEdit]=useState<"move"|"stretch"|"split">("move");
 const [split,setSplit]=useState<{wall:PlacedWall;offsetM:number}|null>(null);
 const [connected,setConnected]=useState(true);
 const [selectedSlabId,setSelectedSlabId]=useState<string|null>(null);
 const [preview,setPreview]=useState<Target|null>(null);
 const [hint,setHint]=useState("");
 const openingDrag=useRef<{id:number;wall:PlacedWall;openingId:string;start:PlanPoint;t:Transform}|null>(null);
 const [openingSelection,setOpeningSelection]=useState<{wallId:string;openingId:string}|null>(null);
 const drag=useRef<{id:number;target:Target;start:PlanPoint;t:Transform;first:boolean}|null>(null);
 const slabDrag=useRef<{id:number;slab:IndependentSlab;start:PlanPoint;t:Transform;left:boolean;front:boolean}|null>(null);
 const [slabPreview,setSlabPreview]=useState<IndependentSlab|null>(null);
 const enabled=drawingMode==="plan"&&!!onEdit&&!projection&&!blocked;
 const inLevel=(o:{levelId:string})=>level==="all"||o.levelId===level;
 const selectedWall=build.walls.find(w=>w.proposalId===draftSelection&&inLevel(w));
 const selectedCeiling=build.ceilings.find(c=>c.proposalId===draftSelection&&inLevel(c));
 const shownSlab=kind==="slab"?(slabPreview??slabs?.find(s=>s.id===selectedSlabId&&inLevel(s))):undefined;
 const openingWall=kind==="opening"&&openingSelection?.wallId===draftSelection
  ? (preview?.kind==="wall"?preview.object:selectedWall) : undefined;
 const shownOpening=openingWall?.openings.find(o=>o.openingId===openingSelection?.openingId);
 const shownWall=kind==="wall"?(preview?.kind==="wall"?preview.object:selectedWall):undefined;
 const shownCeiling=kind==="ceiling"?(preview?.kind==="ceiling"?preview.object:selectedCeiling):undefined;
 const shownDraft=shownWall??shownCeiling;
 const dimensions=shownWall?planEditDimensions({kind:"wall",object:shownWall}):
  shownCeiling?planEditDimensions({kind:"ceiling",object:shownCeiling}):
  shownSlab?planEditDimensions({kind:"slab",object:shownSlab}):
  shownOpening?planEditDimensions({kind:"opening",object:shownOpening}):null;
 useEffect(()=>{
  const ctx=canvas.current?.getContext("2d");if(!ctx)return;
  const ratio=Math.max(1,Math.min(3,typeof window!=="undefined"?window.devicePixelRatio||1:1));
  const node=canvas.current!;const w=Math.round(1400*ratio),h=Math.round(1000*ratio);if(node.width!==w||node.height!==h){node.width=w;node.height=h;}ctx.setTransform(w/1400,0,0,h/1000,0,0);
  paintArchitecturalPlan(ctx,drawing,1400,1000);
  if(drawingMode!=="plan")return;
  if(kind==="slab"){const s=shownSlab;if(s){ctx.strokeStyle="#087f8c";ctx.lineWidth=5;ctx.setLineDash([8,5]);ctx.strokeRect(t.ox+(s.x-t.x0)*t.scale,t.oz+(s.z-t.z0)*t.scale,s.widthM*t.scale,s.depthM*t.scale);ctx.setLineDash([]);}return;}
  if(kind==="opening"){const wall=openingWall,o=shownOpening;if(wall&&o){const dx=wall.end[0]-wall.start[0],dz=wall.end[1]-wall.start[1],len=Math.hypot(dx,dz);const at=(m:number)=>[t.ox+(wall.start[0]+dx*m/len-t.x0)*t.scale,t.oz+(wall.start[1]+dz*m/len-t.z0)*t.scale] as PlanPoint;ctx.strokeStyle="#087f8c";ctx.lineWidth=8;ctx.beginPath();ctx.moveTo(...at(o.offsetM));ctx.lineTo(...at(o.offsetM+o.widthM));ctx.stroke();}return;}
  const chosen=shownDraft;
  if(!chosen)return;
  const pos=(p:PlanPoint):PlanPoint=>[t.ox+(p[0]-t.x0)*t.scale,t.oz+(p[1]-t.z0)*t.scale];
  const a=pos(chosen.start),b=pos(chosen.end);
  ctx.strokeStyle="#087f8c";ctx.lineWidth=5;ctx.setLineDash([8,5]);ctx.beginPath();
  if(kind==="ceiling")ctx.rect(a[0],a[1],b[0]-a[0],b[1]-a[1]);else{ctx.moveTo(...a);ctx.lineTo(...b);}
  ctx.stroke();ctx.setLineDash([]);ctx.fillStyle="#087f8c";for(const p of [a,b]){ctx.beginPath();ctx.arc(p[0],p[1],7,0,Math.PI*2);ctx.fill();}
 },[drawing,t,kind,shownDraft,shownSlab,openingWall,shownOpening,drawingMode]);
 function down(e:PointerEvent<HTMLCanvasElement>){
  if(!enabled||e.button!==0||!e.isPrimary)return;
  const p=modelPoint(e,t),r=e.currentTarget.getBoundingClientRect(),tol=Math.max(.08,18*1400/r.width/t.scale);
  if(kind==="slab"){const s=[...(slabs??[])].reverse().find(s=>(level==="all"||s.levelId===level)&&p[0]>=s.x-tol&&p[0]<=s.x+s.widthM+tol&&p[1]>=s.z-tol&&p[1]<=s.z+s.depthM+tol);setSelectedSlabId(s?.id??null);if(s&&onSlabEdit){slabDrag.current={id:e.pointerId,slab:s,start:p,t,left:p[0]<s.x+s.widthM/2,front:p[1]<s.z+s.depthM/2};e.currentTarget.setPointerCapture(e.pointerId);}return;}
  if(kind==="opening"){
   const hits=build.walls.filter(inLevel).flatMap(w=>{const dx=w.end[0]-w.start[0],dz=w.end[1]-w.start[1],len=Math.hypot(dx,dz);if(!len)return [];const at=(m:number):PlanPoint=>[w.start[0]+dx*m/len,w.start[1]+dz*m/len];return w.openings.map(o=>({wall:w,opening:o,d:distance(p,at(o.offsetM),at(o.offsetM+o.widthM))}));}).filter(h=>h.d<=tol).sort((a,b)=>a.d-b.d);
   const hit=hits[0];setOpeningSelection(hit?{wallId:hit.wall.proposalId,openingId:hit.opening.openingId}:null);onSelect?.(hit?.wall.proposalId??null);
   if(hit){openingDrag.current={id:e.pointerId,wall:hit.wall,openingId:hit.opening.openingId,start:p,t};e.currentTarget.setPointerCapture(e.pointerId);setHint("Drag the selected opening along its wall.");}return;
  }
  let target:Target|undefined;
  if(kind==="wall"){
   const hit=build.walls.filter(inLevel).map(o=>({o,d:distance(p,o.start,o.end)})).filter(x=>x.d<=tol).sort((a,b)=>a.d-b.d)[0];
   if(hit)target={kind:"wall",object:hit.o};
  }else{
   const hit=build.ceilings.filter(inLevel).filter(o=>p[0]>=Math.min(o.start[0],o.end[0])-tol&&p[0]<=Math.max(o.start[0],o.end[0])+tol&&p[1]>=Math.min(o.start[1],o.end[1])-tol&&p[1]<=Math.max(o.start[1],o.end[1])+tol)[0];
   if(hit)target={kind:"ceiling",object:hit};
  }
  onSelect?.(target?.object.proposalId??null);
  setSplit(null);
  if(!target){setHint("No editable draft here. Grey source walls are read-only; select a dark draft wall or use Top 3D to create one.");return;}
  if(edit==="split"&&target.kind==="wall"){const w=target.object,dx=w.end[0]-w.start[0],dz=w.end[1]-w.start[1],len=Math.hypot(dx,dz);const offset=Math.round(((p[0]-w.start[0])*dx+(p[1]-w.start[1])*dz)/len*1000)/1000;setSplit({wall:w,offsetM:offset});setHint("Confirm split at "+Math.round(offset*1000)+" mm from the wall start.");return;}
  const o=target.object,first=Math.hypot(p[0]-o.start[0],p[1]-o.start[1])<Math.hypot(p[0]-o.end[0],p[1]-o.end[1]);
  drag.current={id:e.pointerId,target,start:p,t,first};e.currentTarget.setPointerCapture(e.pointerId);setHint("Drag to move or stretch; release to apply.");
 }
 function candidate(e:PointerEvent<HTMLCanvasElement>):Target|null{
  const d=drag.current;if(!d||d.id!==e.pointerId)return null;
  const p=modelPoint(e,d.t),dx=p[0]-d.start[0],dz=p[1]-d.start[1],o=d.target.object;
  if(Math.hypot(dx,dz)<.001)return null;
  const shift=(v:PlanPoint)=>millimetrePoint([v[0]+dx,v[1]+dz]);
  const start=edit==="move"||d.first?shift(o.start):o.start,end=edit==="move"||!d.first?shift(o.end):o.end;
  if(!start||!end)return null;
  if(d.target.kind==="wall"){const object={...d.target.object,start,end};return validEditedWall(object)?{kind:"wall",object}:null;}
  const object={...d.target.object,start,end};return validCeiling(start,end)?{kind:"ceiling",object}:null;
 }
 function openingCandidate(e:PointerEvent<HTMLCanvasElement>):PlacedWall|null{
  const d=openingDrag.current;if(!d||d.id!==e.pointerId)return null;
  const p=modelPoint(e,d.t),w=d.wall,dx=w.end[0]-w.start[0],dz=w.end[1]-w.start[1],len=Math.hypot(dx,dz);
  const delta=Math.round(((p[0]-d.start[0])*dx+(p[1]-d.start[1])*dz)/len*1000)/1000;
  if(Math.abs(delta)<.001)return null;
  const next={...w,openings:w.openings.map(o=>o.openingId!==d.openingId?o:edit==="move"?{...o,offsetM:o.offsetM+delta}:{...o,widthM:o.widthM+delta})};
  return validEditedWall(next)?next:null;
 }
 function slabCandidate(e:PointerEvent<HTMLCanvasElement>){const d=slabDrag.current;if(!d||d.id!==e.pointerId)return null;const p=modelPoint(e,d.t),dx=Math.round((p[0]-d.start[0])*1000)/1000,dz=Math.round((p[1]-d.start[1])*1000)/1000,s=d.slab;const next=edit==="move"?{...s,x:s.x+dx,z:s.z+dz}:{...s,x:s.x+(d.left?dx:0),z:s.z+(d.front?dz:0),widthM:s.widthM+(d.left?-dx:dx),depthM:s.depthM+(d.front?-dz:dz)};return validSlab(next)?next:null;}
 function up(e:PointerEvent<HTMLCanvasElement>){
  const opening=openingDrag.current;
  if(opening?.id===e.pointerId){
   const next=openingCandidate(e);
   openingDrag.current=null;
   setPreview(null);
   if(e.currentTarget.hasPointerCapture(e.pointerId))e.currentTarget.releasePointerCapture(e.pointerId);
   if(enabled&&next){
    onEdit?.({kind:"adjust",previous:opening.wall,wall:next});
    setHint("Opening edit submitted to shared model.");
   }
   return;
  }
  const slab=slabDrag.current;
  if(slab?.id===e.pointerId){
   const next=slabCandidate(e);
   slabDrag.current=null;
   setSlabPreview(null);
   if(e.currentTarget.hasPointerCapture(e.pointerId))e.currentTarget.releasePointerCapture(e.pointerId);
   if(enabled&&next)onSlabEdit?.(slab.slab,next);
   return;
  }
  const d=drag.current;if(!d||d.id!==e.pointerId)return;
  const next=candidate(e);drag.current=null;setPreview(null);
  if(e.currentTarget.hasPointerCapture(e.pointerId))e.currentTarget.releasePointerCapture(e.pointerId);
  if(!enabled)return;
  if(!next){setHint("Selected. Drag farther to move, or disable connected junctions for an independent wall.");return;}
  if(next.kind==="wall"&&d.target.kind==="wall"&&connected){
   // the same square rules as the 3D view: neighbours stretch and in-line walls stay put
   const was=d.target.object,now=next.object,length=Math.hypot(was.end[0]-was.start[0],was.end[1]-was.start[1]),u:PlanPoint=[(was.end[0]-was.start[0])/length,(was.end[1]-was.start[1])/length],end=d.first?"start" as const:"end" as const,by:PlanPoint=[now[end][0]-was[end][0],now[end][1]-was[end][1]];
   onEdit?.({kind:"square-edit",square:edit==="move"?{kind:"move",ids:wallsToMove(build.walls,was.proposalId),delta:flushDelta(build.walls,[was.proposalId],by)}:{kind:"stretch",id:was.proposalId,end,distanceM:(d.first?-1:1)*(by[0]*u[0]+by[1]*u[1])}});
  }
  else if(next.kind==="wall"&&d.target.kind==="wall")onEdit?.({kind:"adjust",previous:d.target.object,wall:next.object,...(connected?{connected:true,allowTJunctions:true}:{})});
  if(next.kind==="ceiling"&&d.target.kind==="ceiling")onEdit?.({kind:"adjust-ceiling",previous:d.target.object,ceiling:next.object});
  setHint("Edit submitted to shared building model. Check the geometry and feedback.");
 }
 function cancel(){openingDrag.current=null;drag.current=null;setPreview(null);slabDrag.current=null;setSlabPreview(null);}
 function download(){const node=canvas.current;if(!node)return;node.toBlob(blob=>{if(!blob)return;const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download="planreader-plan-preview.png";a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);});}
 return <section aria-label="Architectural plan preview"><p>Editable local draft plan · original source remains read-only. Changes use the same building model as 3D.</p>
 <label>Drawing <select value={drawingMode} onChange={e=>{cancel();setDrawingMode(e.currentTarget.value as typeof drawingMode);}}><option value="plan">Floor plan</option><option value="elevation-x">X elevation</option><option value="elevation-z">Z elevation</option><option value="section-x">X section</option><option value="section-z">Z section</option></select></label>
 {drawingMode.startsWith("section")&&<label>Section cut coordinate (m)<input type="number" step=".1" value={sectionCut} onChange={e=>{if(Number.isFinite(e.currentTarget.valueAsNumber))setSectionCut(e.currentTarget.valueAsNumber);}}/></label>}
 {drawingMode!=="plan"&&<p>Live design projection · schematic wall and ceiling geometry; edit in floor plan or 3D. Not a certified construction drawing.</p>}
 <fieldset disabled={drawingMode!=="plan"}><label>Object <select value={kind} onChange={e=>{
  const next=e.currentTarget.value as typeof kind;
  cancel();setSelectedSlabId(null);setOpeningSelection(null);setSplit(null);setKind(next);
  if(next!=="wall"&&edit==="split")setEdit("move");
 }}><option value="wall">Walls</option><option value="opening">Doors and windows</option><option value="ceiling">Ceilings</option><option value="slab">Concrete slabs</option></select></label>
 <label>Action <select value={edit} onChange={e=>{cancel();setSplit(null);setEdit(e.currentTarget.value as typeof edit);}}><option value="move">Move</option><option value="stretch">Stretch nearest end</option>{kind==="wall"&&<option value="split">Split wall at clicked point</option>}</select></label>
 <label><input type="checkbox" checked={connected} onChange={e=>setConnected(e.currentTarget.checked)}/> Keep wall junctions connected</label>
 {kind==="wall"&&edit==="split"&&<button type="button" disabled={!enabled||!split||split.wall!==selectedWall} onClick={()=>{
  if(split&&split.wall===selectedWall){
   onEdit?.({kind:"split-local-wall",proposalId:split.wall.proposalId,newId:newPlacementId("wall"),offsetM:split.offsetM});
   setSplit(null);
  }
 }}>Confirm split</button>}
 </fieldset><button type="button" onClick={download}>Save drawing preview PNG</button>
 {dimensions&&<output aria-label="Plan selection measurements" aria-live="off" data-preview={!!(preview||slabPreview)}>
  {preview||slabPreview?"Preview · ":""}{dimensions}
 </output>}
 <p role="status">{drawingMode!=="plan"?"Drawing updates from the editable model.":enabled?hint||"Choose a wall or ceiling, then drag it on the plan.": "Finish the active footprint or placement tool before editing the plan."}</p>
 <canvas ref={canvas} width={1400} height={1000} style={{width:"100%",height:"auto",display:"block",touchAction:"none",cursor:enabled?"crosshair":"default"}} aria-label="2D architectural plan drawing" onPointerDown={down} onPointerMove={e=>{if(openingDrag.current){const w=openingCandidate(e);setPreview(w?{kind:"wall",object:w}:null);}if(drag.current)setPreview(candidate(e));if(slabDrag.current)setSlabPreview(slabCandidate(e));}} onPointerUp={up} onPointerCancel={cancel} onLostPointerCapture={cancel}/></section>;
}
