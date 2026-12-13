import {useState} from "react";
import {ITEM_CATALOGUE,getCatalogueItem} from "./itemCatalogue.ts";
import {sameFixtureFamily} from "./contextFinishes.ts";
import {cabinetOptions} from "./itemPlacement.ts";
import type {PlacedItem} from "./itemPlacement.ts";
import type {PlacedWall,BuildAction} from "./buildPlacement.ts";
import type {ItemAction} from "./catalogueMenu.ts";
import type {DoorHardwareFinish} from "./wallAdditionProtocol.ts";

const FINISHES:readonly DoorHardwareFinish[]=["chrome","matte-black","brushed-brass","brushed-nickel"];
const GROUPS=new Set(["tapware","bathroom","cabinets","electrical","lights"]);
export function HardwareDesignPanel({items,walls,disabled,onItem,onBuild}:{
 items:readonly PlacedItem[];walls:readonly PlacedWall[];disabled:boolean;
 onItem:(action:ItemAction)=>void;onBuild:(action:BuildAction)=>void;
}){
 const [rates,setRates]=useState<Record<string,string>>({});
 const rows=items.flatMap(p=>{
  const item=getCatalogueItem(p.itemId);
  if(!item||item.visual.kind!=="fixture"||!GROUPS.has(item.group))return [];
  const cabinet=cabinetOptions(p);
  return [{p,item,cabinet,options:ITEM_CATALOGUE.filter(i=>i.targets.includes(p.target)&&sameFixtureFamily(item,i))}];
 });
 const doors=walls.flatMap(w=>w.openings.filter(o=>o.openingKind==="door").map(o=>({w,o})));
 const priceRows=[...rows.map(({p,item,cabinet})=>({key:JSON.stringify(["fixture",p.id,p.itemId,cabinet]),label:item.label})),...doors.map(({w,o})=>({key:JSON.stringify(["door",w.proposalId,o.openingId,o.doorHardware??"chrome"]),label:"Door hardware · "+o.openingId}))];
 const valid=(s:string|undefined)=>s!==undefined&&/^\d{1,7}(\.\d{1,2})?$/.test(s);
 const total=priceRows.reduce((sum,r)=>sum+(valid(rates[r.key])?Math.round(Number(rates[r.key])*100):0),0);
 const priced=priceRows.filter(r=>valid(rates[r.key])).length;
 return <details className="construction-pricing">
  <summary>Hardware selection &amp; individual design allowances</summary>
  <p>Changes use the existing design history and save/reopen workflow. Door hardware applies to the selected local storey.</p>
  {!rows.length&&!doors.length&&<p>Select a local storey or install a compatible fitting.</p>}
  {doors.map(({w,o})=><label key={JSON.stringify([w.proposalId,o.openingId])}>Door {o.openingId}
   <select disabled={disabled} value={o.doorHardware??"chrome"} onChange={e=>{const finish=e.currentTarget.value as DoorHardwareFinish;if(FINISHES.includes(finish))onBuild({kind:"group-door-finish",doors:[{proposalId:w.proposalId,openingId:o.openingId}],finish});}}>
    {FINISHES.map(f=><option key={f} value={f}>{f}</option>)}
   </select></label>)}
  {rows.map(({p,item,cabinet,options})=><fieldset key={p.id} disabled={disabled}><legend>{item.label}</legend>
   {options.length>1&&<label>Compatible fitting finish <select value={p.itemId} onChange={e=>onItem({kind:"apply-finish",hit:p,replaceId:p.id,itemId:e.currentTarget.value})}>{options.map(i=><option key={i.id} value={i.id}>{i.label}</option>)}</select></label>}
   {cabinet&&<><label>Cabinet handle <select value={cabinet.handle} onChange={e=>onItem({kind:"edit-cabinet",id:p.id,patch:{handle:e.currentTarget.value as "bar"|"knob"|"none"}})}><option value="bar">Bar pull</option><option value="knob">Knob</option><option value="none">Handleless</option></select></label>
   <label>Handle colour <input type="color" value={"#"+cabinet.handleColor.toString(16).padStart(6,"0")} onChange={e=>onItem({kind:"edit-cabinet",id:p.id,patch:{handleColor:parseInt(e.currentTarget.value.slice(1),16)}})} /></label></>}
  </fieldset>)}
  <h4>Itemised design allowances (AUD)</h4>
  <p>Enter one complete installed-component allowance per row. These are manual estimates, not verified company rates; excluded from commercial totals. A changed fitting needs a new allowance.</p>
  {priceRows.map(r=><label key={r.key}>{r.label}<input type="text" inputMode="decimal" value={rates[r.key]??""} placeholder="Unpriced" aria-invalid={!!rates[r.key]&&!valid(rates[r.key])} onChange={e=>{const value=e.currentTarget.value.slice(0,12);setRates(old=>({...old,[r.key]:value}));}} /></label>)}
  <p role="status">AUD {(total/100).toFixed(2)} · {priced}/{priceRows.length} priced · {priceRows.length-priced} unpriced. Allowances are session-only; use verified material pricing separately for authenticated company rates.</p>
 </details>;
}
