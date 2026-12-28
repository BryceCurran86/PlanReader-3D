import {useEffect,useRef,useState} from "react";
import {KEY_GUIDE,TOOLBOXES} from "./desktopKeys";
import type {ToolboxId} from "./desktopKeys";
export function ToolboxBar({active,onOpen,onFind,onKeys,keysOpen}:{active:ToolboxId;onOpen:(id:ToolboxId)=>void;onFind:()=>void;onKeys:()=>void;keysOpen:boolean}){
 return <nav className="toolbox-bar" aria-label="Toolboxes">
  {TOOLBOXES.map(t=><button key={t.id} type="button" aria-pressed={active===t.id} title={t.hint+" · key "+t.key} onClick={()=>onOpen(t.id)}><kbd>{t.key}</kbd>{t.label}</button>)}
  <button type="button" className="toolbox-find" onClick={onFind} title="Find any option by name"><kbd>/</kbd>Find</button>
  <button type="button" aria-pressed={keysOpen} onClick={onKeys} title="What every key does"><kbd>?</kbd>Keys</button>
 </nav>;
}
export function KeyCard({onClose}:{onClose:()=>void}){
 return <section className="key-card" aria-label="What every key does"><header><strong>What every key does</strong><button type="button" onClick={onClose}>Close</button></header>
  <div>{[...KEY_GUIDE.slice(0,4),{title:"Toolboxes",keys:TOOLBOXES.map(t=>[t.key,t.label] as [string,string])},KEY_GUIDE[4]].map(g=><table key={g.title}><caption>{g.title}</caption><tbody>{g.keys.map(([k,v])=><tr key={k}><th><kbd>{k}</kbd></th><td>{v}</td></tr>)}</tbody></table>)}</div>
 </section>;
}
type Found={label:string;where:string;element:HTMLElement;group:string|null};
/** Reads the options that are really on the page, so nothing can be missing from it. */
function options():Found[]{
 const seen=new Set<string>(),out:Found[]=[];
 for(const element of document.querySelectorAll<HTMLElement>("[data-group] summary,[data-group] button,[data-group] label,[data-group] legend")){
  const own=element.cloneNode(true) as HTMLElement;own.querySelectorAll("input,select,textarea,kbd,option").forEach(n=>n.remove());
  const label=(own.textContent??"").replace(/\s+/g," ").trim();if(label.length<2||label.length>90)continue;
  const home=element.closest<HTMLElement>("[data-group]"),group=home?.dataset.group?.split(" ")[0]??null,heading=element.closest("details")?.querySelector("summary")?.textContent?.trim()??"";
  const where=[TOOLBOXES.find(t=>t.id===group)?.label??"",heading===label?"":heading].filter(Boolean).join(" · "),key=label+"|"+where;if(seen.has(key))continue;seen.add(key);out.push({label,where,element,group});
 }
 return out;
}
export function FindOption({onOpen,onClose}:{onOpen:(id:ToolboxId)=>void;onClose:()=>void}){
 const [all]=useState(options),[text,setText]=useState(""),[at,setAt]=useState(0),box=useRef<HTMLInputElement>(null);
 useEffect(()=>box.current?.focus(),[]);
 const words=text.toLowerCase().split(/\s+/).filter(Boolean),hits=words.length?all.filter(o=>words.every(w=>(o.label+" "+o.where).toLowerCase().includes(w))).sort((a,b)=>Number(b.label.toLowerCase().startsWith(words[0]))-Number(a.label.toLowerCase().startsWith(words[0]))||a.label.length-b.label.length).slice(0,12):[];
 const go=(o:Found)=>{
  if(o.group)onOpen(o.group as ToolboxId);onClose();
  setTimeout(()=>{for(let d=o.element.closest("details");d;d=d.parentElement?.closest("details")??null)d.open=true;o.element.scrollIntoView({block:"center",behavior:"smooth"});const f=o.element.matches("button,summary")?o.element:o.element.querySelector<HTMLElement>("input,select,button")??o.element;f.focus({preventScroll:true});o.element.classList.add("found-option");setTimeout(()=>o.element.classList.remove("found-option"),2200);},60);
 };
 return <section className="find-option" role="dialog" aria-label="Find an option"><input ref={box} type="search" placeholder="What do you want to do? Try roof pitch, slab, gate" value={text} onChange={e=>{setText(e.currentTarget.value);setAt(0);}} onKeyDown={e=>{
   if(e.key==="Escape"){e.preventDefault();onClose();}else if(e.key==="ArrowDown"){e.preventDefault();setAt(n=>Math.min(hits.length-1,n+1));}else if(e.key==="ArrowUp"){e.preventDefault();setAt(n=>Math.max(0,n-1));}else if(e.key==="Enter"&&hits[at]){e.preventDefault();go(hits[at]);}}}/>
  {words.length>0&&<ul>{hits.map((o,i)=><li key={o.label+o.where}><button type="button" aria-pressed={i===at} onClick={()=>go(o)}>{o.label}<small>{o.where}</small></button></li>)}{!hits.length&&<li>Nothing by that name.</li>}</ul>}
  <button type="button" onClick={onClose}>Close</button></section>;
}
