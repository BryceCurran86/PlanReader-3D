/** Roof framing cut from the modelled roof itself, so every member lies between a wall and a roof or ceiling that is really there.
 * For looks only: not an engineered layout, member size or tie-down design. */
import {localFraming} from "./localFraming.ts";
import {ShapeUtils,Vector2} from "three";
import type {DraftShell} from "./connectedDraftShell.ts";
import {localOutline} from "./localOutline.ts";
import {ceilingFeatureVertices} from "./ceilingFeatures.ts";
type V=[number,number,number];
export type CutMember={a:V;b:V;width:number;depth:number};
export type CutFraming={trusses:CutMember[];plates:CutMember[];stations:number;spacingM:number};
type Run={lo:number;hi:number;y0:number;y1:number};
const EPS=1e-6,ROOF_M=.06,PANEL_M=1.5,SHALLOW_M=.35;

/** The way most of the roof falls: trusses stand along it. */
function fallDirection(triangles:readonly V[][]):[number,number]|null{
 let xx=0,xz=0,zz=0;
 for(const [a,b,c] of triangles){
  const ux=b[0]-a[0],uy=b[1]-a[1],uz=b[2]-a[2],vx=c[0]-a[0],vy=c[1]-a[1],vz=c[2]-a[2];
  const nx=uy*vz-uz*vy,ny=uz*vx-ux*vz,nz=ux*vy-uy*vx,l=Math.hypot(nx,ny,nz);
  if(l<EPS||Math.abs(ny)<EPS)continue;
  const gx=-nx/ny,gz=-nz/ny;xx+=l*gx*gx;xz+=l*gx*gz;zz+=l*gz*gz;
 }
 if(xx+zz<EPS)return null;
 const angle=.5*Math.atan2(2*xz,xx-zz);return [Math.cos(angle),Math.sin(angle)];
}
function cut(triangles:readonly V[][],ux:number,uz:number,station:number):Run[]{
 const along=(p:V)=>p[0]*ux+p[2]*uz,across=(p:V)=>-p[0]*uz+p[2]*ux,runs:Run[]=[];
 for(const t of triangles){
  const hits:V[]=[];
  for(let i=0;i<3;i++){
   const a=t[i],b=t[(i+1)%3],da=across(a)-station,db=across(b)-station;
   if(da*db<0){const k=da/(da-db);hits.push([a[0]+(b[0]-a[0])*k,a[1]+(b[1]-a[1])*k,a[2]+(b[2]-a[2])*k]);}
  }
  if(hits.length!==2)continue;
  hits.sort((a,b)=>along(a)-along(b));
  if(along(hits[1])-along(hits[0])>1e-4)runs.push({lo:along(hits[0]),hi:along(hits[1]),y0:hits[0][1],y1:hits[1][1]});
 }
 return runs.sort((a,b)=>a.lo-b.lo);
}
const atRun=(r:Run,t:number)=>r.y0+(r.y1-r.y0)*Math.max(0,Math.min(1,(t-r.lo)/(r.hi-r.lo)));
/** Join pieces of one roof surface end to end, with the straight ones merged. */
function chains(runs:readonly Run[]):Run[][]{
 const out:Run[][]=[];
 for(const r of runs){
  const chain=out.find(c=>{const q=c[c.length-1];return Math.abs(q.hi-r.lo)<.03&&Math.abs(q.y1-r.y0)<.03;});
  if(!chain){out.push([{...r}]);continue;}
  const q=chain[chain.length-1];
  if(Math.abs((q.y1-q.y0)/(q.hi-q.lo)-(r.y1-r.y0)/(r.hi-r.lo))<1e-3){q.hi=r.hi;q.y1=r.y1;}else chain.push({...r});
 }
 return out.filter(c=>c[c.length-1].hi-c[0].lo>.3);
}
export function cutRoofFraming(shell:DraftShell,spacingM=localFraming().truss):CutFraming{
 const none:CutFraming={trusses:[],plates:[],stations:0,spacingM};
 const groups=shell.roofUnion?.meshes.length?shell.roofUnion.meshes.map(m=>({layer:shell.roofSections?.find(s=>s.id===m.id)?.layer??0,vertices:m.vertices as V[]}))
  :[{layer:0,vertices:(shell.surfaces.find(s=>s.kind==="roof")?.vertices??[]) as V[]}];
 const split=(v:readonly V[])=>Array.from({length:Math.floor(v.length/3)},(_,i)=>v.slice(i*3,i*3+3) as V[]).filter(([a,b,c])=>Math.abs((b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]))>1e-6);
 const layers=[...new Set(groups.map(g=>g.layer))].sort((a,b)=>a-b).map(l=>groups.filter(g=>g.layer===l).flatMap(g=>split(g.vertices)));
 const roof=layers.flat();if(!roof.length||roof.length>4000)return none;
 const direction=fallDirection(roof);if(!direction)return none;
 const [ux,uz]=direction,across=(p:V)=>-p[0]*uz+p[2]*ux;
 const ring=localOutline(shell.bearingWalls??[]);if(!ring)return none;
 const floor=ShapeUtils.triangulateShape(ring.points.map(p=>new Vector2(...p)),[]).map(t=>t.map(i=>[ring.points[i][0],0,ring.points[i][1]] as V));
 const plate=Math.min(...(shell.bearingWalls??[]).flatMap(w=>[w.heightM,w.endHeightM??w.heightM]));
 const ceilings=(shell.explicitCeilings??[]).flatMap(c=>split(ceilingFeatureVertices(c) as V[]));
 const us=roof.flat().map(across),u0=Math.min(...us),u1=Math.max(...us),count=Math.max(1,Math.ceil((u1-u0)/spacingM));
 if(u1-u0>80)return none;
 const at=(t:number,u:number,y:number):V=>[t*ux-u*uz,y,t*uz+u*ux];
 const trusses:CutMember[]=[],plates:CutMember[]=[];let stations=0;
 // one box per joint, just wider than the timber, shows as a pressed plate on both faces
 const plate2=(u:number,t:number,y:number,slope:number)=>{const k=.065/Math.hypot(1,slope);plates.push({a:at(t-k,u,y-k*slope),b:at(t+k,u,y+k*slope),width:.040,depth:.075});};
 const member=(u:number,t0:number,y0:number,t1:number,y1:number,depth=.09)=>{if(Math.hypot(t1-t0,y1-y0)>.05)trusses.push({a:at(t0,u,y0),b:at(t1,u,y1),width:.035,depth});};
 for(let i=0;i<=count;i++){
  const u=u0+Math.min(u1-u0-.03,Math.max(.03,i*(u1-u0)/count))+1e-5;
  const inside=cut(floor,ux,uz,u).reduce((m:{lo:number;hi:number}[],r)=>{const q=m[m.length-1];if(q&&r.lo<=q.hi+.02)q.hi=Math.max(q.hi,r.hi);else m.push({lo:r.lo,hi:r.hi});return m;},[]);
  const lining=cut(ceilings,ux,uz,u),profiles=layers.map(l=>chains(cut(l,ux,uz,u)));
  let stood=false;
  profiles.forEach((chain,l)=>chain.forEach(roofline=>{
   const from=roofline[0].lo,to=roofline[roofline.length-1].hi;
   const top=(t:number)=>atRun(roofline.find(r=>t<=r.hi+1e-6)??roofline[roofline.length-1],t)-ROOF_M;
   for(const r of roofline)member(u,r.lo,r.y0-ROOF_M,r.hi,r.y1-ROOF_M);                 // the top chord runs out over the eaves
   // where this roof passes over another one it stands on the high wall between them, not on the far wall
   const over=profiles.flatMap((c,k)=>k===l?[]:c.map(q=>({lo:q[0].lo,hi:q[q.length-1].hi,y:(t:number)=>atRun(q.find(r=>t<=r.hi+1e-6)??q[q.length-1],t)-ROOF_M})));
   for(const span of inside){
    let a=Math.max(span.lo,from),b=Math.min(span.hi,to);
    for(const q of over){const lo=Math.max(q.lo,a),hi=Math.min(q.hi,b);if(hi-lo<.02||q.y((lo+hi)/2)>top((lo+hi)/2))continue;if(hi>b-.05)b=lo;else if(lo<a+.05)a=hi;}
    if(b-a<.5)continue;
    const under=(t:number)=>{const here=lining.filter(r=>t>=r.lo-1e-4&&t<=r.hi+1e-4).map(r=>atRun(r,t));return Math.min(top(t),(here.length?Math.max(...here):plate)+.06);};
    const marks=[a,b,...roofline.flatMap(r=>[r.lo,r.hi]),...lining.flatMap(r=>[r.lo,r.hi])].filter(t=>t>=a-EPS&&t<=b+EPS).sort((p,q)=>p-q).filter((t,n,m)=>!n||t-m[n-1]>.12);
    if(b-marks[marks.length-1]>EPS)marks[marks.length-1]=b;
    const nodes:number[]=[];
    marks.forEach((t,n)=>{nodes.push(t);const next=marks[n+1];if(next===undefined)return;const parts=Math.max(1,Math.round((next-t)/PANEL_M));for(let k=1;k<parts;k++)nodes.push(t+(next-t)*k/parts);});
    nodes.forEach((t,n)=>{
     const next=nodes[n+1];if(next===undefined)return;
     const e=1e-3,b0=under(t+e),b1=under(next-e),g0=top(t)-b0,g1=top(next)-b1;
     if(Math.max(g0,g1)<.12)return;                                                     // a raked ceiling is fixed straight to the rafters
     member(u,t,b0,next,b1);stood=true;
     if(g0>.16){const lean=(b1-b0)/(next-t),rise=(top(next-e)-top(t+e))/(next-t-2*e);plate2(u,t+(n?0:.07),b0+(n?0:.07)*lean,lean);if(n)plate2(u,t,top(t),rise);}
     if(n===nodes.length-2&&g1>.16)plate2(u,next-.07,b1,(b1-b0)/(next-t));
     if(n&&top(t)-b0>.1)member(u,t,Math.min(b0,under(t-e)),t,top(t),.07);
     if(Math.max(g0,g1)>SHALLOW_M){if(n%2?g0>g1*.4:g1<g0*.4)member(u,t,top(t),next,b1,.07);else member(u,t,b0,next,top(next),.07);}
    });
   }
  }));
  if(stood)stations++;
 }
 return {trusses,plates,stations,spacingM};
}
