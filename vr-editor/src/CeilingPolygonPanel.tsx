import {featureBounds,validCeilingFeatures} from "./ceilingFeatures";
import type {CeilingFeature,CeilingProfile} from "./ceilingFeatures";
import {useState} from "react";
import type {CeilingDraft,PlanPoint} from "./buildPlacement";
import {outlineArea} from "./localOutline";
export function CeilingPolygonPanel({ceiling,blocked,onEdit,onFeatures,onProfile}:{ceiling:CeilingDraft;blocked:boolean;onEdit:(points:PlanPoint[])=>void;onFeatures:(features:CeilingFeature[])=>void;onProfile:(profile:CeilingProfile|undefined)=>void}){
 const [selected,setSelected]=useState(0),[message,setMessage]=useState("");
 const x0=Math.min(ceiling.start[0],ceiling.end[0]),x1=Math.max(ceiling.start[0],ceiling.end[0]),z0=Math.min(ceiling.start[1],ceiling.end[1]),z1=Math.max(ceiling.start[1],ceiling.end[1]);
 const points:PlanPoint[]=ceiling.polygon??[[x0,z0],[x1,z0],[x1,z1],[x0,z1]];
 const [featureId,setFeatureId]=useState("");
 const features=ceiling.features??[],feature=features.find(f=>f.id===featureId);
 const w=x1-x0,d=z1-z0;
 function applyFeatures(next:CeilingFeature[]){
  if(blocked)return;
  if(!validCeilingFeatures({...ceiling,features:next})){setMessage("Feature must fit the ceiling, not overlap another feature, and have a valid height.");return;}
  setMessage("");onFeatures(next);
 }
 const i=Math.min(selected,points.length-1),p=points[i],q=points[(i+1)%points.length];
 const scale=Math.min(270/Math.max(.05,x1-x0),150/Math.max(.05,z1-z0));
 const xy=(v:PlanPoint)=>[15+(v[0]-x0)*scale,15+(v[1]-z0)*scale];
 function commit(next:PlanPoint[]){if(blocked)return;if(outlineArea(next)===null){setMessage("Invalid or intersecting ceiling outline.");return;}setMessage("");onEdit(next);}
 return <details className="footprint-tools"><summary>Ceiling outline · {ceiling.proposalId} · {outlineArea(points)?.toFixed(2)} m²</summary>
 <svg viewBox="0 0 300 180" width="300" style={{maxWidth:"100%"}} aria-label="Editable ceiling polygon">
 <polygon points={points.map(v=>xy(v).join(",")).join(" ")} fill="#79b7a733" stroke="#218d79" strokeWidth="2"/>
 {features.map(f=>{const [a,b,d,e]=featureBounds(ceiling,f),[x,y]=xy([a,b]);return <rect key={f.id} x={x} y={y} width={(d-a)*scale} height={(e-b)*scale} stroke="#ba7524" fill="#e9aa5b55" strokeWidth="2"/>;})}
 {points.map((v,j)=>{const [x,y]=xy(v);return <g key={j} onClick={()=>setSelected(j)}><circle cx={x} cy={y} r={j===i?7:5} fill={j===i?"#df9b26":"#218d79"}/><text x={x+8} y={y-3} fill="currentColor" fontSize="11">{j+1}</text></g>;})}
 </svg>
 <label>Vertex <select value={i} onChange={e=>setSelected(Number(e.target.value))}>{points.map((_,j)=><option key={j} value={j}>{j+1}</option>)}</select></label>
 <form key={JSON.stringify([i,p])} onSubmit={e=>{e.preventDefault();const data=new FormData(e.currentTarget),v:PlanPoint=[Number(data.get("x"))/1000,Number(data.get("z"))/1000];const op=(e.nativeEvent as SubmitEvent).submitter?.getAttribute("value");if(op==="insert")commit([...points.slice(0,i+1),v,...points.slice(i+1)]);else commit(points.map((old,j)=>j===i?v:old));}}>
 <label>X (mm)<input name="x" type="number" step="1" required defaultValue={Math.round(p[0]*1000)}/></label><label>Z (mm)<input name="z" type="number" step="1" required defaultValue={Math.round(p[1]*1000)}/></label>
 <button disabled={blocked} type="submit" value="move">Move vertex</button><button disabled={blocked||points.length>=128} type="submit" value="insert">Insert vertex</button>
 <button disabled={blocked||points.length>=128} type="button" onClick={()=>commit([...points.slice(0,i+1),[(p[0]+q[0])/2,(p[1]+q[1])/2],...points.slice(i+1)])}>Split edge</button>
 <button disabled={blocked||points.length<=3} type="button" onClick={()=>commit(points.filter((_,j)=>j!==i))}>Remove vertex</button>
 </form>
 <h4>Ceiling profile</h4>
 <form key={JSON.stringify(ceiling.profile??null)} onSubmit={e=>{e.preventDefault();if(blocked)return;const data=new FormData(e.currentTarget),kind=data.get("ceiling-profile");const profile=kind==="flat"?undefined:{kind:kind as CeilingProfile["kind"],axis:data.get("ceiling-axis") as CeilingProfile["axis"],riseM:Number(data.get("ceiling-rise"))/1000,...(kind==="raked"?{highSide:data.get("ceiling-high-side") as "min"|"max"}:{})};if(!validCeilingFeatures({...ceiling,profile})){setMessage("Invalid ceiling profile or feature height.");return;}setMessage("");onProfile(profile);}}>
  <label>Shape <select name="ceiling-profile" defaultValue={ceiling.profile?.kind??"flat"}><option value="flat">Flat</option><option value="raked">Raked / sloping</option><option value="vaulted">Vaulted / cathedral</option></select></label>
  <label>Rise axis <select name="ceiling-axis" defaultValue={ceiling.profile?.axis??"z"}><option value="x">X</option><option value="z">Z</option></select></label>
  <label>High side (raked only) <select name="ceiling-high-side" defaultValue={ceiling.profile?.highSide??"max"}><option value="max">Maximum X/Z side</option><option value="min">Minimum X/Z side</option></select></label>
  <label>Rise (mm)<input name="ceiling-rise" type="number" min="50" max="5000" step="10" required defaultValue={Math.round((ceiling.profile?.riseM??.6)*1000)}/></label>
  <button type="submit" disabled={blocked}>Apply ceiling profile</button>
 </form>
 <h4>Ceiling features · finishes, bulkheads and raised areas</h4>
 <form onSubmit={e=>{
  e.preventDefault();const data=new FormData(e.currentTarget),columns=Number(data.get("coffer-columns")),rows=Number(data.get("coffer-rows")),gap=Number(data.get("coffer-gap"))/1000,offset=Number(data.get("coffer-depth"))/1000;
  if(!Number.isInteger(columns)||!Number.isInteger(rows)||rows*columns+features.length>8||gap<.05||offset<.05||gap*(columns+1)>=w||gap*(rows+1)>=d){setMessage("Coffer grid does not fit this ceiling or exceeds eight features.");return;}
  const cellW=(w-gap*(columns+1))/columns,cellD=(d-gap*(rows+1))/rows;
  const newFeatures:CeilingFeature[]=Array.from({length:rows*columns},(_,j)=>{const x=gap+(j%columns)*(cellW+gap),z=gap+Math.floor(j/columns)*(cellD+gap);return {id:"coffer-"+crypto.randomUUID(),u0:x/w,u1:(x+cellW)/w,v0:z/d,v1:(z+cellD)/d,offsetM:offset,led:data.get("coffer-led")==="on"};});
  applyFeatures([...features,...newFeatures]);
 }}>
 <label>Coffer columns<input name="coffer-columns" type="number" min="1" max="4" required defaultValue="2"/></label>
 <label>Coffer rows<input name="coffer-rows" type="number" min="1" max="4" required defaultValue="2"/></label>
 <label>Beam gap (mm)<input name="coffer-gap" type="number" min="50" step="10" required defaultValue="200"/></label>
 <label>Recess rise (mm)<input name="coffer-depth" type="number" min="50" max="3000" step="10" required defaultValue="200"/></label>
 <label>LED in each coffer<input name="coffer-led" type="checkbox"/></label>
 <button type="submit" disabled={blocked||features.length>=8}>Install coffer grid</button>
 </form>
 <label>Feature <select value={featureId} onChange={e=>setFeatureId(e.target.value)}><option value="">New feature</option>{features.map((f,j)=><option key={f.id} value={f.id}>{f.offsetM===0?"Finish area":f.offsetM<0?"Dropped bulkhead":"Raised ceiling"} {j+1}</option>)}</select></label>
 <form key={JSON.stringify([featureId,feature,w,d])} onSubmit={e=>{
  e.preventDefault();const data=new FormData(e.currentTarget);
  const f:CeilingFeature={id:feature?.id??"feature-"+crypto.randomUUID(),u0:Number(data.get("left"))/1000/w,v0:Number(data.get("front"))/1000/d,u1:Number(data.get("right"))/1000/w,v1:Number(data.get("back"))/1000/d,offsetM:Number(data.get("offset"))/1000,finish:data.get("feature-finish") as CeilingFeature["finish"],led:data.get("feature-led")==="on"};
  applyFeatures(feature?features.map(old=>old.id===f.id?f:old):[...features,f]);
 }}>
 <p>Offsets are measured from the minimum X/Z of this ceiling. Use zero for a finish-only area, negative to drop a bulkhead, or positive to raise a feature ceiling. LED step lighting requires a nonzero offset.</p>
 <label>Left (mm)<input name="left" type="number" step="1" required defaultValue={Math.round((feature?.u0??.25)*w*1000)}/></label>
 <label>Front (mm)<input name="front" type="number" step="1" required defaultValue={Math.round((feature?.v0??.25)*d*1000)}/></label>
 <label>Right (mm)<input name="right" type="number" step="1" required defaultValue={Math.round((feature?.u1??.75)*w*1000)}/></label>
 <label>Back (mm)<input name="back" type="number" step="1" required defaultValue={Math.round((feature?.v1??.75)*d*1000)}/></label>
 <label>Height offset (mm)<input name="offset" type="number" min="-3000" max="3000" step="10" required defaultValue={Math.round((feature?.offsetM??0)*1000)}/></label>
 <label>Feature finish <select name="feature-finish" defaultValue={feature?.finish??"plaster"}><option value="plaster">Standard plaster</option><option value="white">Bright white</option><option value="dark">Dark paint</option><option value="timber">Timber appearance</option></select></label>
 <label>LED step lighting <input type="checkbox" name="feature-led" defaultChecked={feature?.led??false}/></label>
 <button type="submit" disabled={blocked||(!feature&&features.length>=8)}>{feature?"Update feature":"Install feature"}</button>
 {feature&&<button type="button" disabled={blocked} onClick={()=>{applyFeatures(features.filter(f=>f.id!==feature.id));setFeatureId("");}}>Remove feature</button>}
 </form><p role="status">{message||"Ceiling and room floor regions update from the same draft geometry."}</p></details>;
}
