import {createElement,isValidElement,type ReactNode} from "react";
import {LengthInput} from "../LengthInput";
import {region,say} from "../region";

const SAID=["title","placeholder","aria-label","alt","label"] as const;
const IN_A_UNIT=/\((mm|m|metres)\)/;
const primitive=(x:unknown):x is string|number=>typeof x==="string"||typeof x==="number";

/** Every element on the page is made here, so its words and its size boxes follow the country from one place. */
export function inLocalWords(type:unknown,props:Record<string,unknown>|null):Record<string,unknown>|null{
 if(region().code==="AU"||typeof type!=="string"||!props||type==="textarea"||type==="style"||type==="script")return props;
 const out:Record<string,unknown>={...props};
 for(const name of SAID)if(typeof out[name]==="string")out[name]=say(out[name] as string);
 if(!("children" in out))return out;
 const given=Array.isArray(out.children)?out.children as ReactNode[]:[out.children as ReactNode];
 const unit=type==="label"&&region().feet?given.filter(primitive).join("").match(IN_A_UNIT)?.[1]:undefined;
 const made:ReactNode[]=given.map((child,i)=>{
  if(primitive(child)){
   // a number and its unit arrive as two children: say them together, in the first one's place
   if(i>0&&primitive(given[i-1]))return "";
   let text="";for(let j=i;j<given.length&&primitive(given[j]);j++)text+=String(given[j]);
   return say(unit?text.replace(IN_A_UNIT,"(ft-in)"):text);
  }
  if(type==="label"&&region().feet&&isValidElement<Record<string,unknown>>(child)&&child.type==="input"&&child.props.type==="number"){
   const own=unit??child.props["data-unit"];
   if(own==="mm"||own==="m"||own==="metres")return createElement(LengthInput,{...child.props,key:child.key,lengthUnit:own==="mm"?"mm":"m"});
  }
  return child;
 });
 out.children=Array.isArray(props.children)?made:made[0];
 return out;
}
