/** Where the roof and the ceiling under it are at a spot, and the roomiest place to stand between them. */
import type {DraftShell} from "./connectedDraftShell.ts";
import {insideRing} from "./roofClosingWalls.ts";
import {ceilingFeatureVertices} from "./ceilingFeatures.ts";
type V=readonly [number,number,number];
function heightOn(vertices:readonly V[],x:number,z:number,highest:boolean):number|null{
 let best:number|null=null;
 for(let i=0;i+2<vertices.length;i+=3){
  const [a,b,c]=[vertices[i],vertices[i+1],vertices[i+2]],den=(b[2]-c[2])*(a[0]-c[0])+(c[0]-b[0])*(a[2]-c[2]);if(Math.abs(den)<1e-9)continue;
  const s=((b[2]-c[2])*(x-c[0])+(c[0]-b[0])*(z-c[2]))/den,t=((c[2]-a[2])*(x-c[0])+(a[0]-c[0])*(z-c[2]))/den;if(s<-1e-6||t<-1e-6||s+t>1+1e-6)continue;
  const y=s*a[1]+t*b[1]+(1-s-t)*c[1];if(best===null||(highest?y>best:y<best))best=y;
 }
 return best;
}
export function roofSpace(shell:DraftShell){
 const roof=[...(shell.roofUnion?.meshes.flatMap(m=>m.vertices)??[]),...shell.surfaces.filter(s=>s.kind==="roof").flatMap(s=>s.vertices)] as V[];
 const ceiling=(shell.explicitCeilings?.length?shell.explicitCeilings.flatMap(c=>ceilingFeatureVertices(c)):shell.surfaces.filter(s=>s.kind==="ceiling").flatMap(s=>s.vertices)) as V[];
 const floor=shell.surfaces.filter(s=>s.kind==="floor").flatMap(s=>s.vertices).filter((v,i,all)=>all.slice(i-i%3,i-i%3+3).every(q=>q[1]>0));
 const at=(x:number,z:number)=>{
  const top=heightOn(roof,x,z,false);if(top===null)return null;let inside=!floor.length;for(let i=0;i+2<floor.length&&!inside;i+=3)inside=insideRing([floor[i],floor[i+1],floor[i+2]].map(v=>[v[0],v[2]] as [number,number]),[x,z]);
  return inside?{top,bottom:heightOn(ceiling,x,z,true)??shell.heightM}:null;
 };
 /** The tallest spot under the roof, or null when there is no room to put your head. */
 const spot=():[number,number,number]|null=>{
  if(!roof.length)return null;const xs=roof.map(v=>v[0]),zs=roof.map(v=>v[2]),x0=Math.min(...xs),x1=Math.max(...xs),z0=Math.min(...zs),z1=Math.max(...zs),step=Math.max(.4,(x1-x0)/40,(z1-z0)/40);let best:[number,number,number]|null=null,room=.45;
  const cx=(x0+x1)/2,cz=(z0+z1)/2;
  for(let x=x0+step/2;x<x1;x+=step)for(let z=z0+step/2;z<z1;z+=step){const h=at(x,z);if(!h)continue;const gap=h.top-h.bottom-.002*Math.hypot(x-cx,z-cz);if(gap>room){room=gap;best=[x,h.bottom+Math.min(1.5,(h.top-h.bottom)*.55),z];}}
  return best;
 };
 /** Which way to face from there: down the longest clear run between roof and ceiling. */
 const outlook=(eye:readonly [number,number,number]):[number,number,number]=>{
  let far=0,best:[number,number]=[1,0];for(let k=0;k<16;k++){const a=k*Math.PI/8,d:[number,number]=[Math.cos(a),Math.sin(a)];let run=0;while(run<30){const h=at(eye[0]+d[0]*(run+.4),eye[2]+d[1]*(run+.4));if(!h||eye[1]>h.top||eye[1]<h.bottom)break;run+=.4;}if(run>far){far=run;best=d;}}
  return [eye[0]+best[0]*2,eye[1]-.05,eye[2]+best[1]*2];
 };
 return {at,spot,outlook};
}
