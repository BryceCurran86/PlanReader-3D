import {useMemo,useState} from "react";
import {buildingClashes,timberList} from "./buildingClashes";
import type {Clash,ClashInput} from "./buildingClashes";
export function useClashes(input:ClashInput,active:boolean):Clash[]{
 const {walls,ceilings,items,routes,shell,levelId}=input;
 return useMemo(()=>active?buildingClashes({walls,ceilings,items,routes,shell,levelId}):[],[active,walls,ceilings,items,routes,shell,levelId]);
}
export function ClashPanel({clashes,input,onShow}:{clashes:readonly Clash[];input:ClashInput;onShow:(c:Clash)=>void}){
 const [at,setAt]=useState<string|null>(null),{walls,ceilings,shell,levelId}=input,hard=clashes.filter(c=>c.level==="clash").length;
 const timbers=useMemo(()=>timberList({walls,ceilings,shell,levelId}),[walls,ceilings,shell,levelId]);
 return <>
  <section className="clash-panel" aria-label="What gets in the way"><h3>What gets in the way</h3>
   <p>{clashes.length?`${hard} to fix and ${clashes.length-hard} to check on this storey. The list updates as you build.`:"Nothing clashes on this storey."}</p>
   <ul>{clashes.map(c=><li key={c.id} data-level={c.level}><div><strong>{c.title}</strong><span>{c.detail}</span></div><button type="button" aria-pressed={at===c.id} onClick={()=>{setAt(c.id);onShow(c);}}>Show me</button></li>)}</ul></section>
  <details className="clash-panel"><summary>Timber list</summary><p>Every stick in the framing view, counted. Sizes are the drawn ones. Order from the engineer's and truss maker's drawings.</p>
   <table><thead><tr><th>Part</th><th>Size (mm)</th><th>Pieces</th><th>Metres</th></tr></thead><tbody>{timbers.map(t=><tr key={t.part+t.size}><td>{t.part}</td><td>{t.size}</td><td>{t.count}</td><td>{t.metres.toFixed(1)}</td></tr>)}</tbody></table></details>
 </>;
}
