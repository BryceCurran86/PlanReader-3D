/** Two openings clash only when they share the same piece of wall: a high window may sit above a doorway. */
type Hole={offsetM:number;widthM:number;heightM:number;sillHeightM:number};
export function openingsClash(a:Hole,b:Hole,eps=1e-6):boolean{
 return Math.min(a.offsetM+a.widthM,b.offsetM+b.widthM)-Math.max(a.offsetM,b.offsetM)>eps&&
  Math.min(a.sillHeightM+a.heightM,b.sillHeightM+b.heightM)-Math.max(a.sillHeightM,b.sillHeightM)>eps;
}
export function anyOpeningsClash(openings:readonly Hole[],eps=1e-6):boolean{
 return openings.some((a,i)=>openings.slice(i+1).some(b=>openingsClash(a,b,eps)));
}
/** Openings in plan order without any that clash with one before it. */
export function openingsApart<T extends Hole>(openings:readonly T[],eps=1e-6):T[]{
 const out:T[]=[];
 for(const o of [...openings].sort((a,b)=>a.offsetM-b.offsetM))if(!out.some(q=>openingsClash(q,o,eps)))out.push(o);
 return out;
}
/** The solid parts of a wall left round its openings: strips between the openings' edges, each with the gaps under, between and over. */
export function solidStrips(openings:readonly Hole[],length:number):{from:number;to:number;bottom:number;top:number|null}[]{
 const edges=[...new Set([0,length,...openings.flatMap(o=>[o.offsetM,o.offsetM+o.widthM])])].filter(v=>v>=0&&v<=length).sort((a,b)=>a-b);
 const out:{from:number;to:number;bottom:number;top:number|null}[]=[];
 let from=0;
 for(const to of edges.slice(1)){
  if(to-from<1e-6)continue;
  const middle=(from+to)/2,holes=openings.filter(o=>o.offsetM<middle&&o.offsetM+o.widthM>middle).sort((a,b)=>a.sillHeightM-b.sillHeightM);
  let bottom=0;
  for(const o of holes){if(o.sillHeightM>bottom)out.push({from,to,bottom,top:o.sillHeightM});bottom=o.sillHeightM+o.heightM;}
  out.push({from,to,bottom,top:null});from=to;
 }
 return out;
}
