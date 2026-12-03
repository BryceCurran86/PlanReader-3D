import {useState} from "react";
import type {CeilingDraft,PlanPoint} from "./buildPlacement";
import {outlineArea} from "./localOutline";
export function CeilingPolygonPanel({ceiling,blocked,onEdit}:{ceiling:CeilingDraft;blocked:boolean;onEdit:(points:PlanPoint[])=>void}){
 const [selected,setSelected]=useState(0),[message,setMessage]=useState("");
 const x0=Math.min(ceiling.start[0],ceiling.end[0]),x1=Math.max(ceiling.start[0],ceiling.end[0]),z0=Math.min(ceiling.start[1],ceiling.end[1]),z1=Math.max(ceiling.start[1],ceiling.end[1]);
 const points:PlanPoint[]=ceiling.polygon??[[x0,z0],[x1,z0],[x1,z1],[x0,z1]];
 const i=Math.min(selected,points.length-1),p=points[i],q=points[(i+1)%points.length];
 const scale=Math.min(270/Math.max(.05,x1-x0),150/Math.max(.05,z1-z0));
 const xy=(v:PlanPoint)=>[15+(v[0]-x0)*scale,15+(v[1]-z0)*scale];
 function commit(next:PlanPoint[]){if(blocked)return;if(outlineArea(next)===null){setMessage("Invalid or intersecting ceiling outline.");return;}setMessage("");onEdit(next);}
 return <details className="footprint-tools"><summary>Ceiling outline · {ceiling.proposalId} · {outlineArea(points)?.toFixed(2)} m²</summary>
 <svg viewBox="0 0 300 180" width="300" style={{maxWidth:"100%"}} aria-label="Editable ceiling polygon">
 <polygon points={points.map(v=>xy(v).join(",")).join(" ")} fill="#79b7a733" stroke="#218d79" strokeWidth="2"/>
 {points.map((v,j)=>{const [x,y]=xy(v);return <g key={j} onClick={()=>setSelected(j)}><circle cx={x} cy={y} r={j===i?7:5} fill={j===i?"#df9b26":"#218d79"}/><text x={x+8} y={y-3} fill="currentColor" fontSize="11">{j+1}</text></g>;})}
 </svg>
 <label>Vertex <select value={i} onChange={e=>setSelected(Number(e.target.value))}>{points.map((_,j)=><option key={j} value={j}>{j+1}</option>)}</select></label>
 <form key={JSON.stringify([i,p])} onSubmit={e=>{e.preventDefault();const data=new FormData(e.currentTarget),v:PlanPoint=[Number(data.get("x"))/1000,Number(data.get("z"))/1000];const op=(e.nativeEvent as SubmitEvent).submitter?.getAttribute("value");if(op==="insert")commit([...points.slice(0,i+1),v,...points.slice(i+1)]);else commit(points.map((old,j)=>j===i?v:old));}}>
 <label>X (mm)<input name="x" type="number" step="1" required defaultValue={Math.round(p[0]*1000)}/></label><label>Z (mm)<input name="z" type="number" step="1" required defaultValue={Math.round(p[1]*1000)}/></label>
 <button disabled={blocked} type="submit" value="move">Move vertex</button><button disabled={blocked||points.length>=25} type="submit" value="insert">Insert vertex</button>
 <button disabled={blocked||points.length>=25} type="button" onClick={()=>commit([...points.slice(0,i+1),[(p[0]+q[0])/2,(p[1]+q[1])/2],...points.slice(i+1)])}>Split edge</button>
 <button disabled={blocked||points.length<=3} type="button" onClick={()=>commit(points.filter((_,j)=>j!==i))}>Remove vertex</button>
 </form><p role="status">{message||"Ceiling and room floor regions update from the same draft geometry."}</p></details>;
}
