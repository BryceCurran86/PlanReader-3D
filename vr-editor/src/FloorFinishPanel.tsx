import {useState} from "react";
import type {BuildState,BuildAction,PlanPoint} from "./buildPlacement.ts";
import {newPlacementId} from "./buildPlacement.ts";
import {ITEM_CATALOGUE} from "./itemCatalogue.ts";
import {floorFinishTotals,validFloorFinishRegions} from "./floorFinishRegions.ts";
const materials=ITEM_CATALOGUE.filter(i=>i.group==="floors"&&i.visual.kind==="surface");
export function FloorFinishPanel({state,scope,level,blocked,onAction}:{state:BuildState;scope:string;level:string|null;blocked:boolean;onAction:(a:BuildAction)=>void}){
 const [points,setPoints]=useState<PlanPoint[]>([]),[itemId,setItemId]=useState(materials[0]?.id??""),[rate,setRate]=useState(0),[waste,setWaste]=useState(10),[editing,setEditing]=useState<string|null>(null);
 const walls=state.walls.filter(w=>w.levelId===level&&w.scopeKey===scope),existing=(state.floorFinishRegions??[]).filter(r=>r.levelId===level&&r.scopeKey===scope);
 if(!level||!walls.length)return null;
 const all=walls.flatMap(w=>[w.start,w.end]),x=Math.min(...all.map(p=>p[0]))-.5,z=Math.min(...all.map(p=>p[1]))-.5,width=Math.max(...all.map(p=>p[0]))-x+.5,depth=Math.max(...all.map(p=>p[1]))-z+.5;
 const region={id:editing??"floor-preview",scopeKey:scope,levelId:level,polygon:points,itemId,rateM2:rate,wastePct:waste};
 const valid=points.length>=3&&validFloorFinishRegions([...(state.floorFinishRegions??[]).filter(r=>r.id!==editing),region],state.walls,scope);
 const clear=()=>{setPoints([]);setEditing(null);};
 return <details className="footprint-tools"><summary>Custom floor coverings</summary>
 <p>Click each corner on the plan. Close the polygon with Apply finish. Adjacent regions may share edges but cannot overlap.</p>
 <svg viewBox={`${x} ${z} ${width} ${depth}`} style={{width:"100%",maxHeight:360,background:"#ece9e2",touchAction:"none"}} onClick={e=>{if(blocked||points.length>=128)return;const svg=e.currentTarget,ctm=svg.getScreenCTM();if(!ctm)return;const raw=new DOMPoint(e.clientX,e.clientY).matrixTransform(ctm.inverse());let px=Math.round(raw.x*100)/100,pz=Math.round(raw.y*100)/100;for(const ep of all){if(Math.hypot(ep[0]-raw.x,ep[1]-raw.y)<=0.18){px=ep[0];pz=ep[1];break;}}setPoints(old=>[...old,[px,pz]]);}}>
 {existing.map(r=><polygon key={r.id} points={r.polygon.map(p=>p.join(",")).join(" ")} fill="#b3a38a" stroke="#786347" strokeWidth={.025}/>)}
 {walls.map(w=><line key={w.proposalId} x1={w.start[0]} y1={w.start[1]} x2={w.end[0]} y2={w.end[1]} stroke="#30343a" strokeWidth={.08}/>)}
 <polygon points={points.map(p=>p.join(",")).join(" ")} fill={valid?"#68bf8780":"#d9a13b60"} stroke="#275b91" strokeWidth={.035}/>
 {points.map((p,i)=><circle key={i} cx={p[0]} cy={p[1]} r={.07} fill="#275b91"/>)}</svg>
 <label>Floor material <select value={itemId} onChange={e=>setItemId(e.target.value)}>{materials.map(m=><option key={m.id} value={m.id}>{m.label}</option>)}</select></label>
 <label>Rate ($/m²)<input type="number" min="0" max="10000" step="0.5" value={rate} onChange={e=>{const n=e.target.valueAsNumber;if(Number.isFinite(n)&&n>=0&&n<=10000)setRate(n);else if(e.target.value==="")setRate(0);}}/></label>
 <label>Waste (%)<input type="number" min="0" max="100" step="1" value={waste} onChange={e=>{const n=e.target.valueAsNumber;if(Number.isFinite(n)&&n>=0&&n<=100)setWaste(n);else if(e.target.value==="")setWaste(0);}}/></label>
 <button type="button" disabled={blocked||!points.length} onClick={()=>setPoints(p=>p.slice(0,-1))}>Undo point</button><button type="button" onClick={clear}>Clear points</button>
 <button type="button" disabled={blocked||!valid} onClick={()=>{onAction({kind:"floor-finish-region",region:{...region,id:editing??newPlacementId("floor")}});clear();}}>Apply finish</button>
 {points.length>=3&&<output>{valid?floorFinishTotals([region])[0].areaM2.toFixed(2)+" m²":"Invalid, overlapping or outside foundation"}</output>}
 {existing.map(r=>{const t=floorFinishTotals([r])[0];return <div key={r.id}>{materials.find(m=>m.id===r.itemId)?.label} · {t.areaM2.toFixed(2)} m² · ${t.cost.toFixed(2)} <button type="button" disabled={blocked} onClick={()=>{setEditing(r.id);setPoints(r.polygon);setItemId(r.itemId);setRate(r.rateM2);setWaste(r.wastePct);}}>Edit</button><button type="button" disabled={blocked} onClick={()=>onAction({kind:"remove-floor-finish-region",id:r.id})}>Remove</button></div>;})}
 </details>;
}
