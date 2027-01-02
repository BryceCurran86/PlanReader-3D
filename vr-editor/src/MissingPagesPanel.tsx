import {locale} from "./region";
import {useEffect,useMemo,useRef,useState} from "react";
import {NEVER_MADE,isMissing,makePages,pageStates,pagesDocument} from "./missingPages";
import type {MissingPagesInput,PageKind,PlanPagesNote} from "./missingPages";
import type {TakeoffReference} from "./partReference";

type Kept={reference:TakeoffReference|null;note:PlanPagesNote|null};
const readKept=(key:string):string[]=>{try{const v=JSON.parse(localStorage.getItem(key)??"[]");return Array.isArray(v)?v.filter(x=>typeof x==="string"):[];}catch{return [];}};

/** Which pages the plan set has, which it lacks, and the ones that can be made from the house as it stands in the editor. */
export function MissingPagesPanel({input,onClose}:{input:Omit<MissingPagesInput,"reference"|"note">;onClose:()=>void}){
 const workspace=input.scene.scope.workspaceId,store="planreader:page-checks:"+workspace+":"+input.scene.scope.sourceSha256;
 const [kept,setKept]=useState<Kept|null>(null),[failed,setFailed]=useState(false);
 const [confirmed,setConfirmed]=useState<ReadonlySet<string>>(()=>new Set(readKept(store)));
 const [picked,setPicked]=useState<ReadonlySet<PageKind>|null>(null),[said,setSaid]=useState(""),[html,setHtml]=useState<string|null>(null);
 const frame=useRef<HTMLIFrameElement>(null);
 useEffect(()=>{let here=true;
  fetch(`/api/editor/workspaces/${encodeURIComponent(workspace)}/manifest`,{headers:{Accept:"application/json"}}).then(r=>r.ok?r.json():null).then(body=>{
   if(!here)return;
   setKept({reference:Array.isArray(body?.takeoffReference?.storeys)?body.takeoffReference:null,note:body?.planPages&&typeof body.planPages==="object"&&Array.isArray(body.planPages.sizesNotRead)?body.planPages:null});
  }).catch(()=>{if(here){setFailed(true);setKept({reference:null,note:null});}});
  return()=>{here=false;};
 },[workspace]);
 const full=useMemo<MissingPagesInput|null>(()=>kept?{...input,...kept}:null,[input,kept]);
 const states=useMemo(()=>full?pageStates(full,confirmed):[],[full,confirmed]);
 const known=states.some(s=>s.onPlans!==null),chosen=picked??new Set(states.filter(isMissing).map(s=>s.kind));
 const agree=(ids:readonly string[],yes:boolean)=>{const next=new Set(confirmed);for(const id of ids){if(yes)next.add(id);else next.delete(id);}setConfirmed(next);setHtml(null);try{localStorage.setItem(store,JSON.stringify([...next]));}catch{/* kept for this visit only */}};
 const pick=(kind:PageKind,yes:boolean)=>{const next=new Set(chosen);if(yes)next.add(kind);else next.delete(kind);setPicked(next);setHtml(null);};
 const ready=states.filter(s=>chosen.has(s.kind)&&s.ready),waiting=states.filter(s=>chosen.has(s.kind)&&!s.ready);
 function make(){
  if(!full||!ready.length)return;
  try{
   const pages=makePages(ready.map(s=>s.kind),full,confirmed,new Date().toLocaleDateString(locale(),{day:"numeric",month:"long",year:"numeric"}));
   setHtml(pagesDocument(pages,input.name));setSaid(`${pages.length} page${pages.length===1?"":"s"} made.`);
  }catch(e){setSaid(e instanceof Error?e.message:"The pages could not be made.");}
 }
 function save(){
  if(!html)return;
  const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([html],{type:"text/html;charset=utf-8"}));a.download=`${workspace.replace(/[^a-z0-9-_]/gi,"_")}_made_pages.html`;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
 }
 return <div role="dialog" aria-modal="true" aria-label="Missing plan pages" onKeyDown={e=>{e.stopPropagation();if(e.key==="Escape")onClose();}} style={{position:"fixed",inset:0,zIndex:120,background:"#000a",display:"grid",placeItems:"center",padding:16}}>
  <div style={{background:"#0f1c25",color:"#edf4f7",border:"1px solid #2b3e4a",borderRadius:10,width:"min(1100px,100%)",maxHeight:"92vh",overflow:"auto",padding:18,font:"15px/1.45 Inter, system-ui, sans-serif"}}>
   <div style={{display:"flex",justifyContent:"space-between",gap:12,alignItems:"start"}}><h2 style={{margin:0,fontSize:20}}>Missing plan pages</h2><button type="button" autoFocus onClick={onClose}>Close</button></div>
   {!kept?<p role="status">Looking at the plan set…</p>:<>
    <p style={{margin:"6px 0 12px"}}>{failed?"The saved take-off could not be reached, so nothing here has been checked against the plans.":known?"Pages your plans don't have are ticked. A page can be made once everything on it is accounted for.":"This house was published before its list of plan pages was kept, so the app can't tell which are missing. Publish it again from the take-off, or tick the ones you want."}</p>
    {states.map(s=>{const open=s.confirm.filter(c=>!confirmed.has(c.id));return <div key={s.kind} style={{borderTop:"1px solid #2b3e4a",padding:"8px 0"}}>
     <label style={{display:"flex",flexWrap:"wrap",gap:"2px 10px",alignItems:"center",cursor:"pointer"}}><input type="checkbox" checked={chosen.has(s.kind)} onChange={e=>pick(s.kind,e.currentTarget.checked)}/>
      <strong style={{flex:"1 1 200px"}}>{s.title}</strong>
      <span style={{color:"#a9bdc6",flex:"1 1 170px"}}>{s.onPlans===null?"Not known":s.onPlans.length?"On the plans, page "+s.onPlans.map(p=>p.page).join(", "):"Missing from the plans"}</span>
      <span style={{flex:"1 1 130px",color:s.stop.length?"#ffb4a8":open.length?"#ffd58a":"#9fe3b4"}}>{s.stop.length?"Can't be made yet":open.length?`${open.length} thing${open.length>1?"s":""} to confirm`:"Ready to make"}</span></label>
     {chosen.has(s.kind)&&s.stop.map(t=><div key={t} style={{margin:"4px 0 0 30px",color:"#ffb4a8"}}>{t}</div>)}
     {chosen.has(s.kind)&&!s.stop.length&&s.confirm.length>0&&<details open={open.length>0&&open.length<=6} style={{margin:"4px 0 0 30px"}}><summary>{open.length?"Confirm what wasn't read from the plans":"Confirmed by you"}</summary>
      {s.confirm.length>1&&<button type="button" style={{margin:"6px 0"}} onClick={()=>agree(s.confirm.map(c=>c.id),open.length>0)}>{open.length?`I've checked all ${s.confirm.length}`:"Undo all"}</button>}
      {s.confirm.map(c=><label key={c.id} style={{display:"flex",gap:8,margin:"4px 0",cursor:"pointer"}}><input type="checkbox" checked={confirmed.has(c.id)} onChange={e=>agree([c.id],e.currentTarget.checked)}/><span>{c.text} <em style={{color:"#a9bdc6"}}>Tick if this is right.</em></span></label>)}
     </details>}
    </div>;})}
    <p style={{color:"#a9bdc6",borderTop:"1px solid #2b3e4a",paddingTop:8}}>Can't be made from a house model: {NEVER_MADE.join("; ").toLowerCase()}. Get these from whoever drew or engineered the job.</p>
    <div style={{display:"flex",gap:8,flexWrap:"wrap",alignItems:"center"}}>
     <button type="button" className="primary-tool" disabled={!ready.length} onClick={make}>{ready.length?`Make ${ready.length===1?ready[0].title.toLowerCase():ready.length+" kinds of page"}`:"Nothing ready to make"}</button>
     {html&&<><button type="button" onClick={()=>frame.current?.contentWindow?.print()}>Print or save as PDF</button><button type="button" onClick={save}>Download</button></>}
     <span role="status">{said}{waiting.length>0&&` ${waiting.length} ticked ${waiting.length>1?"pages are":"page is"} not ready.`}</span>
    </div>
    {html&&<iframe ref={frame} title="Made pages" srcDoc={html} style={{width:"100%",height:"60vh",marginTop:10,border:"1px solid #2b3e4a",background:"#ddd"}}/>}
   </>}
  </div>
 </div>;
}
