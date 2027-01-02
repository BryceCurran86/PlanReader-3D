import {useState} from "react";
import type {BuildState,BuildAction,PlanPoint} from "./buildPlacement.ts";
import {newPlacementId} from "./buildPlacement.ts";
import {ITEM_CATALOGUE} from "./itemCatalogue.ts";
import {measure} from "./region.ts";
import {floorFinishTotals,houseBoundaryPolygon,snapPointInsideBoundary,validFloorFinishRegions} from "./floorFinishRegions.ts";
const materials=ITEM_CATALOGUE.filter(i=>i.group==="floors"&&i.visual.kind==="surface");
export function FloorFinishPanel({state,scope,level,blocked,onAction}:{state:BuildState;scope:string;level:string|null;blocked:boolean;onAction:(a:BuildAction)=>void}){
 const [points,setPoints]=useState<PlanPoint[]>([]),[itemId,setItemId]=useState(materials[0]?.id??""),[rate,setRate]=useState(0),[waste,setWaste]=useState(10),[editing,setEditing]=useState<string|null>(null);
 const walls=state.walls.filter(w=>w.levelId===level&&w.scopeKey===scope),existing=(state.floorFinishRegions??[]).filter(r=>r.levelId===level&&r.scopeKey===scope);
 const [per,unit]=measure(1,"m²");
 if(!level||!walls.length)return null;
 const otherRegions=existing.filter(r=>r.id!==editing);
 const boundary=houseBoundaryPolygon(state.walls,scope,level);
 const all=walls.flatMap(w=>[w.start,w.end]),x=Math.min(...all.map(p=>p[0]))-.5,z=Math.min(...all.map(p=>p[1]))-.5,width=Math.max(...all.map(p=>p[0]))-x+.5,depth=Math.max(...all.map(p=>p[1]))-z+.5;
 const region={id:editing??"floor-preview",scopeKey:scope,levelId:level,polygon:points,itemId,rateM2:rate,wastePct:waste};
 const valid=points.length>=3&&validFloorFinishRegions([...(state.floorFinishRegions??[]).filter(r=>r.id!==editing),region],state.walls,scope);
 const clear=()=>{setPoints([]);setEditing(null);};
 return <details className="footprint-tools"><summary>Custom floor coverings (2D marker snap)</summary>
 <p>Click corners on the 2D plan — markers automatically snap inside the house boundary so they never cross over. Close with Apply finish.</p>
 <svg viewBox={`${x} ${z} ${width} ${depth}`} style={{width:"100%",maxHeight:360,background:"#ece9e2",touchAction:"none",cursor:"crosshair"}} onClick={e=>{if(blocked||points.length>=128)return;const svg=e.currentTarget,ctm=svg.getScreenCTM();if(!ctm)return;const raw=new DOMPoint(e.clientX,e.clientY).matrixTransform(ctm.inverse());const snapped=snapPointInsideBoundary([raw.x,raw.y],state.walls,scope,level,otherRegions);if(points.some(v=>Math.hypot(v[0]-snapped[0],v[1]-snapped[1])<0.02))return;setPoints(old=>[...old,snapped]);}}>
 {boundary.length>=3&&<polygon points={boundary.map(p=>p.join(",")).join(" ")} fill="#ffffff66" stroke="#16a34a" strokeDasharray="0.18 0.12" strokeWidth={.03}/>}
 {existing.map(r=><polygon key={r.id} points={r.polygon.map(p=>p.join(",")).join(" ")} fill="#b3a38a" stroke="#786347" strokeWidth={.025}/>)}
 {walls.map(w=><line key={w.proposalId} x1={w.start[0]} y1={w.start[1]} x2={w.end[0]} y2={w.end[1]} stroke="#30343a" strokeWidth={.08}/>)}
 <polygon points={points.map(p=>p.join(",")).join(" ")} fill={valid?"#68bf8780":"#d9a13b60"} stroke="#275b91" strokeWidth={.035}/>
 {points.map((p,i)=><circle key={i} cx={p[0]} cy={p[1]} r={.09} fill="#275b91" stroke="#fff" strokeWidth={.02}/>)}</svg>
 <label>Floor material <select value={itemId} onChange={e=>setItemId(e.target.value)}>{materials.map(m=><option key={m.id} value={m.id}>{m.label}</option>)}</select></label>
 <label>{per===1?"Rate ($/m²)":`Rate ($/${unit})`}<input type="number" min="0" max="10000" step={per===1?"0.5":"0.05"} value={per===1?rate:Number((rate/per).toFixed(4))} onChange={e=>{const n=e.target.valueAsNumber*per;if(Number.isFinite(n)&&n>=0&&n<=10000)setRate(n);else if(e.target.value==="")setRate(0);}}/></label>
 <label>Waste (%)<input type="number" min="0" max="100" step="1" value={waste} onChange={e=>{const n=e.target.valueAsNumber;if(Number.isFinite(n)&&n>=0&&n<=100)setWaste(n);else if(e.target.value==="")setWaste(0);}}/></label>
 <div className="quick-preset-row">
  <button type="button" disabled={blocked||boundary.length<3} onClick={()=>setPoints(boundary)}>Whole floor</button>
  <button type="button" disabled={blocked||!points.length} onClick={()=>setPoints(old=>old.map(p=>snapPointInsideBoundary(p,state.walls,scope,level,otherRegions)))}>Snap inside</button>
  <button type="button" disabled={blocked||!points.length} onClick={()=>setPoints(p=>p.slice(0,-1))}>Undo point</button>
  <button type="button" onClick={clear}>Clear points</button>
  <button type="button" disabled={blocked||!valid} onClick={()=>{onAction({kind:"floor-finish-region",region:{...region,id:editing??newPlacementId("floor")}});clear();}}>Apply finish</button>
 </div>
 {points.length>=3&&<output>{valid?floorFinishTotals([region])[0].areaM2.toFixed(2)+" m² (ready to apply)":"Invalid, self-intersecting or overlapping another custom floor"}</output>}
 {existing.map(r=>{const t=floorFinishTotals([r])[0];return <div key={r.id}>{materials.find(m=>m.id===r.itemId)?.label} · {t.areaM2.toFixed(2)} m² · ${t.cost.toFixed(2)} <button type="button" disabled={blocked} onClick={()=>{setEditing(r.id);setPoints(r.polygon);setItemId(r.itemId);setRate(r.rateM2);setWaste(r.wastePct);}}>Edit</button><button type="button" disabled={blocked} onClick={()=>onAction({kind:"remove-floor-finish-region",id:r.id})}>Remove</button></div>;})}
 </details>;
}
