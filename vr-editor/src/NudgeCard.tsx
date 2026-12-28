import type {CeilingDraft,PlacedWall} from "./buildPlacement";
import type {WallAdditionOpening} from "./wallAdditionProtocol";
import type {IndependentSlab} from "./independentSlabs";
import type {PlanMarker} from "./axisMarkers";
import {planLength} from "./buildPlacement";
import {wallAssembly} from "./wallProfiles";
export type NudgeDirection="left"|"right"|"forward"|"back"|"up"|"down";
export type NudgeTarget={kind:"wall";wall:PlacedWall}|{kind:"ceiling";ceiling:CeilingDraft}|{kind:"slab";slab:IndependentSlab}|{kind:"opening";wall:PlacedWall;opening:WallAdditionOpening}|{kind:"item";id:string};
const mm=(n:number)=>Math.round(n*1000).toLocaleString("en-AU");
/** The two ends, named by where they sit on the plan. */
export function wallEnds(wall:PlacedWall){
 const across=Math.abs(wall.end[0]-wall.start[0])>=Math.abs(wall.end[1]-wall.start[1]);
 return (["start","end"] as const).slice().sort((a,b)=>across?wall[a][0]-wall[b][0]:wall[a][1]-wall[b][1]).map((end,i)=>({end,name:across?["Left end","Right end"][i]:["Top end","Bottom end"][i]}));
}
type Props={target:NudgeTarget|null;stepMm:number;onStep:(mm:number)=>void;onNudge:(way:NudgeDirection)=>void;onStretch:(end:"start"|"end",longer:boolean)=>void;
 whole:boolean;joined:boolean;onWhole:(v:boolean)=>void;onJoined:(v:boolean)=>void;onGroup:()=>void;onSquare:()=>void;onDelete:()=>void;onFlip:(flip:"hinge"|"side")=>void;onMark:(m:PlanMarker|null)=>void;grouped:number};
export function NudgeCard({target,stepMm,onStep,onNudge,onStretch,whole,joined,onWhole,onJoined,onGroup,onSquare,onDelete,onFlip,onMark,grouped}:Props){
 const wall=target?.kind==="wall"?target.wall:null;
 const title=!target?"Nothing picked":target.kind==="wall"?`Wall · ${mm(planLength(target.wall.start,target.wall.end))} long · ${mm(target.wall.heightM)} high · ${wallAssembly(target.wall.assembly).thicknessMm} thick`:
  target.kind==="ceiling"?`Ceiling · ${mm(target.ceiling.heightM)} high`:target.kind==="slab"?`Slab · ${mm(target.slab.widthM)} × ${mm(target.slab.depthM)} · ${target.slab.thicknessMm} thick`:
  target.kind==="opening"?`${target.opening.openingKind==="window"?"Window":target.opening.openingKind==="door"?"Door":"Opening"} · ${mm(target.opening.widthM)} × ${mm(target.opening.heightM)}`:"Fitting";
 // call the ends by where they sit on the plan, not by the order they were drawn
 const ends=wall?wallEnds(wall):[];
 const pad=(way:NudgeDirection,sign:string,name:string)=><button type="button" className={"nudge-"+way} disabled={!target} aria-label={"Nudge "+name} title={`Nudge ${name} ${stepMm} mm`} onClick={()=>onNudge(way)}>{sign}</button>;
 const door=target?.kind==="opening"&&target.opening.openingKind==="door"&&(target.opening.doorMechanism??"swing")==="swing";
 return <section className="nudge-card" aria-label="Move what you picked" data-group="walls">
  <strong>{title}</strong>
  {!target&&<p>Click a wall, slab, door, window, ceiling or fitting. Then move it here, or with Ctrl and the arrow keys.</p>}
  <div className="nudge-row">
   <label>Nudge by (mm)<input type="number" min={1} max={20000} step={1} value={stepMm||""} onChange={e=>onStep(Math.max(0,Math.min(20000,Math.round(e.currentTarget.valueAsNumber)||0)))}/></label>
   {[10,50,100,500].map(v=><button key={v} type="button" aria-pressed={stepMm===v} onClick={()=>onStep(v)}>{v}</button>)}
  </div>
  <div className="nudge-row">
   <div className="nudge-pad" role="group" aria-label="Nudge direction">{pad("forward","↑","up")}{pad("left","←","left")}{pad("right","→","right")}{pad("back","↓","down")}</div>
   <div className="nudge-lift" role="group" aria-label="Height">{pad("up","Raise","higher")}{pad("down","Lower","lower")}</div>
   {ends.map(({end,name})=><div key={end} className="nudge-end" role="group" aria-label={name} onMouseEnter={()=>onMark({x:wall![end][0],y:wall![end][1],label:name})} onMouseLeave={()=>onMark(null)}>
     <span>{name}<small>X {wall![end][0].toFixed(3)} · Y {wall![end][1].toFixed(3)}</small></span>
     <button type="button" onClick={()=>onStretch(end,true)}>Longer</button><button type="button" onClick={()=>onStretch(end,false)}>Shorter</button></div>)}
  </div>
  {(!target||wall)&&<div className="nudge-row">
   <label><input type="checkbox" checked={whole} onChange={e=>onWhole(e.currentTarget.checked)}/> Move the whole side</label>
   <label><input type="checkbox" checked={joined} onChange={e=>onJoined(e.currentTarget.checked)}/> Keep walls joined</label>
  </div>}
  {door&&<div className="nudge-row">
   <button type="button" title="Key H" onClick={()=>onFlip("hinge")}>Hinge on the other side</button>
   <button type="button" title="Key K" onClick={()=>onFlip("side")}>Open the other way</button>
  </div>}
  <div className="nudge-row">
   {(!target||wall)&&<button type="button" disabled={!wall} onClick={onGroup}>{wall?.groupId?`Ungroup ${grouped} walls`:"Group whole side"}</button>}
   {(!target||wall)&&<button type="button" onClick={onSquare}>Square up walls</button>}
   <button type="button" disabled={!target||target.kind==="ceiling"} onClick={onDelete}>Delete</button>
  </div>
 </section>;
}
