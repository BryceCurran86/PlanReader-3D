import {createElement,useRef,useState,type InputHTMLAttributes} from "react";
import {feetAndInches,readLength} from "./region";

type Props=InputHTMLAttributes<HTMLInputElement>&{lengthUnit:"mm"|"m"};
/** A size box in feet and inches. The box the editor reads is still there underneath, in millimetres or metres, so every rule about what fits is unchanged. */
export function LengthInput({lengthUnit,style,className,...own}:Props){
 const real=useRef<HTMLInputElement>(null),[typed,setTyped]=useState<string|null>(null),[wrong,setWrong]=useState(false);
 const each=lengthUnit==="mm"?1:1000,shown=()=>{const given=real.current?real.current.valueAsNumber:Number(own.value??own.defaultValue??NaN);return Number.isFinite(given)?feetAndInches(given*each):"";};
 const data=Object.fromEntries(Object.entries(own).filter(([k])=>k.startsWith("data-")||k==="disabled"||k==="aria-label"));
 const controlled=own.value!==undefined?(own.value===""?"":feetAndInches(Number(own.value)*each)):null;
 const commit=()=>{
  const box=real.current;if(!box||typed===null)return;
  const mm=typed.trim()===""?NaN:readLength(typed,lengthUnit==="mm"?"in":"ft");
  if(!Number.isFinite(mm)){setWrong(typed.trim()!=="");if(typed.trim()==="")setTyped(null);return;}
  setWrong(false);
  const exact=mm/each,value=String(Number(exact.toFixed(lengthUnit==="mm"?2:5)));
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value")!.set!.call(box,value);
  box.dispatchEvent(new Event("input",{bubbles:true}));box.dispatchEvent(new FocusEvent("focusout",{bubbles:true}));
  setTyped(null);
 };
 return createElement("span",{className:"length-input"},
  createElement("input",{...own,ref:real,type:"number",step:"any",tabIndex:-1,"aria-hidden":true,className:"length-input-metric"}),
  createElement("input",{...data,"data-axis":undefined,type:"text",inputMode:"text",autoComplete:"off",className,style,title:wrong?"That is not a size. Try 12'6\" or 150\"":"Type a size like 12'6\" or 6 1/2\"","aria-invalid":wrong||undefined,
   value:typed??controlled??shown(),onChange:e=>{setTyped(e.currentTarget.value);setWrong(false);},onBlur:commit,onKeyDown:e=>{if(e.key==="Enter")commit();if(e.key==="Escape"){setTyped(null);setWrong(false);}}}));
}
