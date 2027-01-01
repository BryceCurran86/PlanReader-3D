/** How much of the house was read off its drawings. PlanReader works it out and writes it beside the scene. */
export type Share={plan:number;you:number;standard:number;missing:number};
export type PlanShare=Share&{parts:(Share&{part:string})[]};
const pct=(n:unknown):number|null=>typeof n==="number"&&Number.isFinite(n)&&n>=0&&n<=100?Math.round(n):null;
function shares(o:Record<string,unknown>,plan:string,you:string):Share|null{
 const [p,y,s,m]=[o[plan],o[you],o.standard,o.missing].map(pct);
 return p==null||y==null||s==null||m==null?null:{plan:p,you:y,standard:s,missing:m};
}
/** Null for houses published before it was worked out, and for anything that does not read as percentages. */
export function planShare(raw:unknown):PlanShare|null{
 if(!raw||typeof raw!=="object")return null;
 const whole=shares(raw as Record<string,unknown>,"percent","from_you");if(!whole)return null;
 const given=(raw as {parts?:unknown}).parts,parts=(Array.isArray(given)?given:[]).slice(0,20).flatMap(p=>{
  const own=p&&typeof p==="object"?shares(p as Record<string,unknown>,"plan","you"):null,part=(p as {part?:unknown}|null)?.part;
  return own&&typeof part==="string"&&part?[{...own,part:part.slice(0,60)}]:[];});
 return {...whole,parts};
}
/** "60% from the plan, 40% standard sizes" */
export function inWords(s:Share):string{
 return ([[s.plan,"from the plan"],[s.you,"from your answers"],[s.standard,"standard sizes"],[s.missing,"not known yet"]] as const).filter(([n])=>n>0).map(([n,w])=>`${n}% ${w}`).join(", ")||"not known yet";
}
