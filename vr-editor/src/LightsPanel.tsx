import {useEffect,useMemo,useRef,useState} from "react";
import type {BuildState,CeilingDraft,PlanPoint} from "./buildPlacement";
import {newPlacementId,planLength} from "./buildPlacement";
import {CEILING_FITTINGS,changeLights,gridPoints,isClear,lineUp,onCeilings,planPictures,roomAt,roomBox,roomRing,startingGrid} from "./ceilingLights";
import type {LightGrid,NewLight,PlanPicture} from "./ceilingLights";
import {localDesignElevations} from "./designStoreys";
import {getCatalogueItem} from "./itemCatalogue";
import type {ItemDraft,PlacedItem} from "./itemPlacement";
import {wallAssembly} from "./wallProfiles";

type Props={workspaceId:string;sourceKey:string;sourceLevels:readonly string[];level:string;build:BuildState;draft:ItemDraft;/** Where the fittings really stand now. */placed:readonly PlacedItem[];onApply:(draft:ItemDraft,said:string)=>boolean;onClose:()=>void};
const START="lights-recessed-downlight-90-mm-white";

/** The plan from above, with the sheet picture behind it, for putting in many lights at once. Nothing changes in the house until "Add to the house". */
export function LightsPanel({workspaceId,sourceKey,sourceLevels,level,build,draft,placed,onApply,onClose}:Props){
 const levels=useMemo(()=>Object.entries(localDesignElevations(sourceLevels,build)).sort((a,b)=>a[1]-b[1]).map(([id])=>id).filter(id=>build.ceilings.some(c=>c.levelId===id)),[sourceLevels,build]);
 const [storey,setStorey]=useState(levels.includes(level)?level:levels[0]??""),[way,setWay]=useState<"grid"|"click">("grid");
 const [itemId,setItemId]=useState(CEILING_FITTINGS.some(i=>i.id===START)?START:CEILING_FITTINGS[0].id);
 const [roomId,setRoomId]=useState<string|null>(null),[grid,setGrid]=useState<LightGrid>({columns:2,rows:2,wallM:null});
 const [waiting,setWaiting]=useState<NewLight[]>([]),[going,setGoing]=useState<ReadonlySet<string>>(new Set()),[said,setSaid]=useState("");
 const [pictures,setPictures]=useState<PlanPicture[]>([]),[strength,setStrength]=useState(70),[hover,setHover]=useState<{point:PlanPoint;x:boolean;z:boolean}|null>(null),svg=useRef<SVGSVGElement>(null);
 useEffect(()=>{let here=true;fetch(`/api/editor/workspaces/${encodeURIComponent(workspaceId)}/manifest`,{headers:{Accept:"application/json"}}).then(r=>r.ok?r.json():null).then(b=>{if(here)setPictures(planPictures(b?.planPicture,workspaceId));}).catch(()=>{/* the drawn plan is enough */});return()=>{here=false;};},[workspaceId]);
 const rooms=build.ceilings.filter(c=>c.levelId===storey),walls=build.walls.filter(w=>w.levelId===storey),room=rooms.find(c=>c.proposalId===roomId)??null,picture=pictures.find(p=>p.levelId===storey);
 const there=onCeilings(placed,rooms),staying=there.filter(i=>!going.has(i.id)).map(i=>[i.point[0],i.point[2]] as PlanPoint),mine=waiting.map(w=>w.point);
 const preview=way==="grid"&&room?gridPoints(room,grid):null,fresh=(preview?.points??[]).filter(p=>isClear(p,[...staying,...mine]));
 const corners=[...walls.flatMap(w=>[w.start,w.end]),...rooms.flatMap(roomRing)],xs=corners.map(p=>p[0]),zs=corners.map(p=>p[1]);
 const box=corners.length?[Math.min(...xs)-.8,Math.min(...zs)-.8,Math.max(...xs)-Math.min(...xs)+1.6,Math.max(...zs)-Math.min(...zs)+1.6]:[0,0,10,10];
 const unsaved=waiting.length+going.size;
 const at=(e:{clientX:number;clientY:number}):PlanPoint|null=>{const m=svg.current?.getScreenCTM();if(!m)return null;const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(m.inverse());return [p.x,p.y];};
 const choose=(c:CeilingDraft)=>{setRoomId(c.proposalId);if(c.proposalId!==roomId)setGrid(startingGrid(c));setSaid("");};
 const near=(p:PlanPoint,q:PlanPoint)=>Math.hypot(p[0]-q[0],p[1]-q[1])<.16;
 function click(e:React.MouseEvent){
  const p=at(e);if(!p)return;setSaid("");
  const own=waiting.findIndex(w=>near(w.point,p));if(own>=0){setWaiting(waiting.filter((_,i)=>i!==own));return;}
  const old=there.find(i=>near([i.point[0],i.point[2]],p));if(old){const next=new Set(going);if(next.has(old.id))next.delete(old.id);else next.add(old.id);setGoing(next);return;}
  const over=roomAt(rooms,p)??rooms.find(c=>{const b=roomBox(c);return p[0]>b.x0&&p[0]<b.x1&&p[1]>b.z0&&p[1]<b.z1;});
  if(way==="grid"){if(over)choose(over);return;}
  const snapped=lineUp(p,[...staying,...mine].filter(o=>{const r=roomAt(rooms,o);return !!r&&r===roomAt(rooms,p);})).point,point=roomAt(rooms,snapped)?snapped:p;
  if(!roomAt(rooms,point)){setSaid("Click inside a room, clear of the walls.");return;}
  if(!isClear(point,[...staying,...mine])){setSaid("That is on top of another fitting.");return;}
  setWaiting([...waiting,{itemId,point}]);
 }
 function apply(){
  const result=changeLights(draft,sourceKey,build.ceilings,waiting,[...going],()=>newPlacementId("item"));
  const words=[result.added?`${result.added} added`:"",result.removed?`${result.removed} taken out`:""].filter(Boolean).join(", ")||"Nothing changed",why=[...new Set(result.refused)];
  const line=`${words}.${result.refused.length?` ${result.refused.length} could not go in: ${why.join("; ")}.`:""}`;
  if(!result.added&&!result.removed){setSaid(line);return;}
  if(onApply(result.draft,line)){setWaiting([]);setGoing(new Set());setSaid(line+" Undo takes them all back at once.");}else setSaid("The house would not take these. Nothing was changed.");
 }
 const number=(label:string,value:number,set:(n:number)=>void)=><label style={{display:"flex",justifyContent:"space-between",alignItems:"center",gap:8}}>{label}<span style={{display:"flex",gap:4}}><button type="button" aria-label={"Fewer "+label.toLowerCase()} onClick={()=>set(Math.max(1,value-1))}>−</button><input type="number" min={1} max={20} value={value} style={{width:58}} onChange={e=>{const n=e.currentTarget.valueAsNumber;if(n>=1&&n<=20)set(Math.floor(n));}}/><button type="button" aria-label={"More "+label.toLowerCase()} onClick={()=>set(Math.min(20,value+1))}>+</button></span></label>;
 const dot=(p:PlanPoint,key:string,fill:string,stroke:string,cross=false)=><g key={key} pointerEvents="none"><circle cx={p[0]} cy={p[1]} r={.11} fill={fill} stroke={stroke} strokeWidth={.03}/>{cross&&<path d={`M${p[0]-.14} ${p[1]-.14}l.28 .28m0-.28l-.28 .28`} stroke="#d11" strokeWidth={.05}/>}</g>;
 const gaps=preview&&room?(()=>{const x=[...new Set(preview.points.map(p=>+p[0].toFixed(4)))].sort((a,b)=>a-b),z=[...new Set(preview.points.map(p=>+p[1].toFixed(4)))].sort((a,b)=>a-b),mm=(n:number)=>Math.round(n*1000).toLocaleString("en-AU");return [x.length>1?mm(x[1]-x[0])+" mm across":"",z.length>1?mm(z[1]-z[0])+" mm down":""].filter(Boolean).join(", ");})():"";
 return <div role="dialog" aria-modal="true" aria-label="Lights on the plan" onKeyDown={e=>{e.stopPropagation();if(e.key==="Escape")onClose();}} style={{position:"fixed",inset:0,zIndex:120,background:"#0f1c25",color:"#edf4f7",display:"flex",flexWrap:"wrap",overflow:"auto",font:"15px/1.45 Inter, system-ui, sans-serif"}}>
  <div style={{flex:"0 1 300px",minWidth:260,padding:16,display:"grid",gap:12,alignContent:"start"}}>
   <div style={{display:"flex",justifyContent:"space-between",gap:8}}><h2 style={{margin:0,fontSize:20}}>Lights on the plan</h2><button type="button" autoFocus onClick={onClose}>Close</button></div>
   {levels.length>1&&<label>Storey <select value={storey} onChange={e=>{setStorey(e.currentTarget.value);setRoomId(null);setHover(null);}}>{levels.map((id,i)=><option key={id} value={id}>Storey {i+1}</option>)}</select></label>}
   <label style={{display:"grid",gap:4}}>What to put in<select value={itemId} onChange={e=>setItemId(e.currentTarget.value)} style={{width:"100%"}}>{CEILING_FITTINGS.map(i=><option key={i.id} value={i.id}>{i.label}</option>)}</select></label>
   <div role="group" aria-label="How to place them" style={{display:"flex",gap:6}}><button type="button" aria-pressed={way==="grid"} onClick={()=>{setWay("grid");setHover(null);}}>Fill a room</button><button type="button" aria-pressed={way==="click"} onClick={()=>setWay("click")}>Click each one</button></div>
   {way==="grid"?room?<div style={{display:"grid",gap:8}}>
     {number("Across",grid.columns,n=>setGrid({...grid,columns:n}))}{number("Down",grid.rows,n=>setGrid({...grid,rows:n}))}
     <label style={{display:"flex",gap:8}}><input type="checkbox" checked={grid.wallM===null} onChange={e=>setGrid({...grid,wallM:e.currentTarget.checked?null:.6})}/>Space them evenly</label>
     {grid.wallM!==null&&<label style={{display:"flex",justifyContent:"space-between"}}>From the walls (mm)<input type="number" min={100} max={3000} step={50} value={Math.round(grid.wallM*1000)} style={{width:84}} onChange={e=>{const n=e.currentTarget.valueAsNumber;if(n>=100&&n<=3000)setGrid({...grid,wallM:n/1000});}}/></label>}
     <span>{preview!.points.length} light{preview!.points.length===1?"":"s"}{gaps?", "+gaps:""}.{preview!.leftOut?` ${preview!.leftOut} left out because they fall outside the room.`:""}{fresh.length<preview!.points.length?` ${preview!.points.length-fresh.length} already there.`:""}</span>
     <button type="button" className="primary-tool" disabled={!fresh.length} onClick={()=>{setWaiting([...waiting,...fresh.map(point=>({itemId,point}))]);setRoomId(null);}}>Put these {fresh.length} in</button></div>
    :<span>Click a room to fill it.</span>
    :<span>Click in a room for each light. It lines up with others nearby. Click a light again to take it out.</span>}
   {picture?<label style={{display:"grid",gap:4}}>Plan picture<input type="range" min={0} max={100} value={strength} onChange={e=>setStrength(e.currentTarget.valueAsNumber)}/></label>:<span style={{color:"#a9bdc6"}}>No plan picture is kept with this house, so the plan is drawn from the model.</span>}
   <div style={{display:"flex",gap:8,flexWrap:"wrap"}}><button type="button" className="primary-tool" disabled={!unsaved} onClick={apply}>Add to the house</button><button type="button" disabled={!unsaved} onClick={()=>{setWaiting([]);setGoing(new Set());setSaid("");}}>Clear</button></div>
   <span role="status">{said||(unsaved?[waiting.length?`${waiting.length} to add`:"",going.size?`${going.size} to take out`:""].filter(Boolean).join(", ")+".":`${there.length} on this storey now.`)}</span>
  </div>
  <svg ref={svg} viewBox={box.join(" ")} preserveAspectRatio="xMidYMid meet" aria-label="Floor plan" onClick={click} onMouseLeave={()=>setHover(null)} onMouseMove={e=>{if(way!=="click")return;const p=at(e),r=p&&roomAt(rooms,p);setHover(p&&r?lineUp(p,[...staying,...mine].filter(o=>roomAt(rooms,o)===r)):null);}} style={{flex:"1 1 420px",minHeight:"60vh",height:"100vh",background:"#fff",cursor:way==="click"?"crosshair":"pointer"}}>
   {picture&&<image href={picture.url} x={picture.originX} y={picture.originZ} width={picture.widthPx*picture.metresPerPx} height={picture.heightPx*picture.metresPerPx} opacity={strength/100} preserveAspectRatio="none"/>}
   {rooms.map(c=><polygon key={c.proposalId} points={roomRing(c).map(p=>p.join(",")).join(" ")} fill={c.proposalId===roomId?"#2f8fe0":"#8aa"} fillOpacity={c.proposalId===roomId?.18:picture?.02:.1}/>)}
   {walls.map(w=>{const l=planLength(w.start,w.end);return l>.01&&<line key={w.proposalId} x1={w.start[0]} y1={w.start[1]} x2={w.end[0]} y2={w.end[1]} stroke="#234" strokeOpacity={picture?.35:.8} strokeWidth={wallAssembly(w.assembly).thicknessMm/1000}/>;})}
   {there.map(i=>dot([i.point[0],i.point[2]],i.id,getCatalogueItem(i.itemId)?.group==="lights"?"#ffd24a":"#cfd8dc","#333",going.has(i.id)))}
   {waiting.map((w,i)=>dot(w.point,"w"+i,"#39c46b","#0a5"))}
   {fresh.map((p,i)=>dot(p,"p"+i,"#2f8fe088","#1766ad"))}
   {hover&&<g pointerEvents="none" stroke="#e0417a" strokeWidth={.02}>{hover.x&&<line x1={hover.point[0]} x2={hover.point[0]} y1={box[1]} y2={box[1]+box[3]} strokeDasharray=".1 .1"/>}{hover.z&&<line y1={hover.point[1]} y2={hover.point[1]} x1={box[0]} x2={box[0]+box[2]} strokeDasharray=".1 .1"/>}<circle cx={hover.point[0]} cy={hover.point[1]} r={.11} fill="none"/></g>}
  </svg>
 </div>;
}
