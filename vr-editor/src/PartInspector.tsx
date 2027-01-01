import {useEffect,useState} from "react";
import {answerFor,type PartAnswer,type TakeoffReference,type TouchedModel} from "./partReference";

export const PART_TOUCHED="planreader:part-touched";

/** "What is this?": tap a part of the model to see its take-off lines and the plan page it came from. */
export function PartInspector(){
 const [on,setOn]=useState(false),[answer,setAnswer]=useState<PartAnswer|null|undefined>(undefined),[said,setSaid]=useState("");
 useEffect(()=>{document.documentElement.dataset.askPart=on?"on":"off";if(!on){setAnswer(undefined);setSaid("");}},[on]);
 useEffect(()=>{
  if(!on)return;
  let kept:{id:string;reference:TakeoffReference|null}|null=null;
  const touched=async(event:Event)=>{
   const {point,model,workspaceId}=(event as CustomEvent<{point:[number,number,number]|null;model:TouchedModel;workspaceId:string}>).detail;
   if(!point){setAnswer(null);setSaid("Nothing there. Tap a wall, door, window, floor, ceiling or fitting.");return;}
   if(kept?.id!==workspaceId){
    try{
     const response=await fetch(`/api/editor/workspaces/${encodeURIComponent(workspaceId)}/manifest`,{headers:{Accept:"application/json"}});
     const body=response.ok?await response.json():null;
     kept={id:workspaceId,reference:Array.isArray(body?.takeoffReference?.storeys)?body.takeoffReference:null};
    }catch{kept=null;setAnswer(null);setSaid("The take-off could not be reached. Check that the app is running.");return;}
   }
   if(!kept.reference?.storeys.length){setAnswer(null);setSaid("This model was published before take-off lines were kept with it. Publish it again from the take-off to see them.");return;}
   const found=answerFor(point,model,kept.reference);
   setAnswer(found);setSaid(found?"":"That part has no take-off line.");
  };
  window.addEventListener(PART_TOUCHED,touched);
  return()=>window.removeEventListener(PART_TOUCHED,touched);
 },[on]);
 return <div className="part-inspector" style={{position:"fixed",left:12,bottom:12,zIndex:40,maxWidth:360,font:"14px/1.4 Inter, system-ui, sans-serif"}}>
  {on&&<div role="status" style={{background:"#0f1c25",color:"#edf4f7",border:"1px solid #2b3e4a",borderRadius:8,padding:"10px 12px",marginBottom:8,maxHeight:"50vh",overflow:"auto"}}>
   {answer?<>
    <strong style={{fontSize:16}}>{answer.name}</strong>
    {answer.detail&&<div>{answer.detail}</div>}
    <div style={{color:"#a9bdc6"}}>{[answer.storey,answer.page?"Plan page "+answer.page+" of the PDF":""].filter(Boolean).join(". ")}</div>
    {answer.lines.length>0&&<table style={{marginTop:6,borderCollapse:"collapse",width:"100%"}}><tbody>{answer.lines.map(([item,quantity,unit,status])=>
     <tr key={item}><td style={{padding:"3px 8px 3px 0"}}>{item}</td><td style={{padding:"3px 0",textAlign:"right",whiteSpace:"nowrap"}}>{quantity==null?"Needs review":quantity.toLocaleString("en-AU",{maximumFractionDigits:1})+" "+unit}{quantity!=null&&status!=="Measured"?" ("+status.toLowerCase()+")":""}</td></tr>)}</tbody></table>}
    {answer.lines.length>0&&<div style={{color:"#a9bdc6",marginTop:4}}>Totals are for the whole storey.</div>}
   </>:said||"Tap any part of the model."}
  </div>}
  <button type="button" aria-pressed={on} onClick={()=>setOn(v=>!v)}>{on?"Close part details":"What is this part?"}</button>
 </div>;
}
