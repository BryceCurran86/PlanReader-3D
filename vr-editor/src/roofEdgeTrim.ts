/** What is fixed to the edge of a roof, drawn with real thickness: fascia, bargeboard, capping, gutter and downpipes, and the lining under the eaves.
 * For looks only: no drainage, fixing or size is designed here. */
import type {PlacedWall} from "./buildPlacement.ts";
import {wallHeightAt} from "./buildPlacement.ts";
import type {RoofJoin} from "./roofSectionUnion.ts";
type V=[number,number,number];type P=[number,number];
type Shape={points:readonly P[];closed:boolean};
const same=(a:V,b:V)=>Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2])<1e-5;
/** Run one cross section along roof edges, mitred where edges meet and capped where they stop. Points are [out from the edge, up from it]. */
export function sweepEdges(runs:readonly RoofJoin[],shape:Shape,neighbours:readonly RoofJoin[]=runs):V[]{
 const out:V[]=[],quad=(a:V,b:V,c:V,d:V)=>out.push(a,b,c,a,c,d),{points,closed}=shape;
 const section=(run:RoofJoin,p:V,other?:RoofJoin):V[]=>{
  const [nx,nz]=run.outward!;
  return points.map(([w,h])=>{
   let x=w*nx,z=w*nz;
   if(other){const [mx,mz]=other.outward!,dot=nx*mx+nz*mz;if(1+dot>.15){const a=w/(1+dot);x=a*(nx+mx);z=a*(nz+mz);}}
   return [p[0]+x,p[1]+h,p[2]+z] as V;
  });
 };
 const cap=(r:V[])=>{for(let i=1;i+1<r.length;i++)out.push(r[0],r[i],r[i+1]);};
 for(const run of runs){
  if(!run.outward)continue;
  const before=neighbours.filter(r=>r!==run&&r.outward&&same(r.b,run.a)),after=neighbours.filter(r=>r!==run&&r.outward&&same(r.a,run.b));
  const a=section(run,run.a,before.length===1?before[0]:undefined),b=section(run,run.b,after.length===1?after[0]:undefined);
  for(let i=0;i<points.length-(closed?0:1);i++){const j=(i+1)%points.length;quad(a[i],b[i],b[j],a[j]);}
  if(before.length!==1)cap(a);if(after.length!==1)cap([...b].reverse());
 }
 return out;
}
const edges=(joins:readonly RoofJoin[])=>joins.filter(j=>j.outward&&(j.kind==="fascia"||j.kind==="bargeboard"));
/** A folded board 22 mm thick with a turned-in lower lip. */
export function roofBoardMeshes(joins:readonly RoofJoin[],kind:"fascia"|"bargeboard",depth:number):V[]{
 if(!(depth>0))return [];
 return sweepEdges(edges(joins).filter(j=>j.kind===kind),{closed:true,points:[[-.010,-.004],[.012,-.004],[.012,-depth],[-.028,-depth],[-.028,-depth+.010],[-.010,-depth+.010]]},edges(joins));
}
/** Folded capping over every roof edge that has no gutter: the sloping sides and the high side of a single slope. */
export function roofCappingMeshes(joins:readonly RoofJoin[]):V[]{
 const dry=edges(joins).filter(j=>!j.drains);
 return sweepEdges(dry,{closed:false,points:[[-.13,.022],[-.12,.034],[.020,.034],[.020,-.050],[.026,-.058]]});
}
/** An open quad gutter: back, sole, bulged front and rolled bead. */
export function roofGutterMeshes(joins:readonly RoofJoin[],width:number,depth:number):V[]{
 if(!Number.isFinite(width)||!Number.isFinite(depth)||width<=0||depth<=0)return [];
 const w=width,d=depth,back=Math.min(.015,w/4);
 return sweepEdges(joins.filter(j=>j.drains&&j.outward&&j.kind==="fascia"),{closed:false,points:[[back,-.008],[back,-d],[w*.80,-d],[w*.90,-d*.86],[w*.93,-d*.50],[w,-d*.34],[w,-d*.14],[w*.965,-d*.08],[w*.90,-d*.12],[w*.90,-d*.20]]});
}
/** Round or bent pipe along a path. `flat` is a level direction square to the path. */
export function pipeMesh(path:readonly V[],radius:number,flat:V):V[]{
 const out:V[]=[],unit=(v:V):V=>{const n=Math.hypot(...v)||1;return [v[0]/n,v[1]/n,v[2]/n];},to=(a:V,b:V)=>unit([b[0]-a[0],b[1]-a[1],b[2]-a[2]]);
 const rings=path.map((p,i)=>{
  const into=to(path[Math.max(0,i-1)],path[Math.max(1,i)]),from=to(path[Math.min(i,path.length-2)],path[Math.min(i+1,path.length-1)]),axis=unit([into[0]+from[0],into[1]+from[1],into[2]+from[2]]);
  const side:V=[flat[1]*axis[2]-flat[2]*axis[1],flat[2]*axis[0]-flat[0]*axis[2],flat[0]*axis[1]-flat[1]*axis[0]],miter=1/Math.max(.5,axis[0]*into[0]+axis[1]*into[1]+axis[2]*into[2]);
  return Array.from({length:12},(_,k)=>p.map((x,j)=>x+radius*(flat[j]*Math.cos(k*Math.PI/6)+side[j]*Math.sin(k*Math.PI/6)*miter)) as V);
 });
 for(let i=0;i+1<rings.length;i++)for(let k=0;k<12;k++){const j=(k+1)%12,[a,b,c,d]=[rings[i][k],rings[i][j],rings[i+1][j],rings[i+1][k]];out.push(a,b,c,a,c,d);}
 return out;
}
/** A downpipe near the end of each length of gutter, and at both ends of a long one, on the wall behind it and clear of its doors and windows.
 * A gutter with no wall behind it, as over a patio, gets none. */
export function roofDownpipes(joins:readonly RoofJoin[],walls:readonly PlacedWall[],width:number,depth:number,diameter:number,foot:number|((x:number,z:number)=>number)=.05,lowerWalls:readonly PlacedWall[]=[]):V[]{
 const runs=joins.filter(j=>j.drains&&j.outward&&j.kind==="fascia"),radius=Math.min(diameter,width*.8)/2;if(!(radius>0))return [];
 const lengths:{a:V;b:V;n:P}[]=[],left=[...runs];
 while(left.length){
  const first=left.pop()!,run={a:first.a,b:first.b,n:first.outward!};
  for(let found=true;found;){found=false;for(let i=0;i<left.length;i++){const r=left[i];if(r.outward![0]*run.n[0]+r.outward![1]*run.n[1]<.9999)continue;
   if(same(r.a,run.b))run.b=r.b;else if(same(r.b,run.a))run.a=r.a;else continue;left.splice(i,1);found=true;break;}}
  lengths.push(run);
 }
 const out:V[]=[];
 for(const {a,b,n} of lengths){
  const l=Math.hypot(b[0]-a[0],b[2]-a[2]);if(l<1.5)continue;
  const ux=(b[0]-a[0])/l,uz=(b[2]-a[2])/l;
  const pipe=(t:number):boolean=>{
   const x=a[0]+ux*t,z=a[2]+uz*t;
   let best:{off:number;half:number}|null=null;
   const open=(w:PlacedWall,s:number)=>(w.openings??[]).some(o=>s>o.offsetM-radius-.09&&s<o.offsetM+o.widthM+radius+.09);
   const facing=(w:PlacedWall):{off:number;s:number;m:number}|null=>{
    const dx=w.end[0]-w.start[0],dz=w.end[1]-w.start[1],m=Math.hypot(dx,dz);if(m<.3||Math.abs(dx*n[0]+dz*n[1])/m>.03)return null;
    return {off:(x-w.start[0])*n[0]+(z-w.start[1])*n[1],s:((x-w.start[0])*dx+(z-w.start[1])*dz)/m,m};
   };
   for(const w of walls){
    const f=facing(w);if(!f)continue;const {off,s,m}=f;
    if(off<-.05||off>1.6||s<.12||s>m-.12||wallHeightAt(w,s)<a[1]-1)continue;
    if(open(w,s))continue;
    if(!best||off<best.off)best={off,half:(w.assembly?.thicknessMm??100)/2000};
   }
   if(!best)return false;
   // stand clear of a storey below that sits a little further out, and of its doors and windows
   let stand=best.half+radius+.018-best.off;
   for(const w of lowerWalls){const f=facing(w);if(!f||f.s<-.1||f.s>f.m+.1||f.off>best.off+.3||f.off<best.off-.6)continue;if(open(w,f.s))return false;stand=Math.max(stand,(w.assembly?.thicknessMm??100)/2000+radius+.018-f.off);}
   const out0=width*.5,footY=typeof foot==="number"?foot:foot(x+n[0]*stand,z+n[1]*stand),y=a[1]-depth,bend=Math.max(.14,Math.abs(out0-stand)*.7);
   const at=(d:number,h:number):V=>[x+n[0]*d,h,z+n[1]*d];if(y-.08-bend<footY+.4)return false;
   out.push(...pipeMesh([at(out0,y+.004),at(out0,y-.07),at(stand,y-.07-bend),at(stand,footY+.10),at(stand+.07,footY)],radius,[ux,0,uz]));
   // two straps hold it to the wall
   for(const h of [y-.25-bend,footY+.45]){const r=radius+.004,s=(u:number,d:number,v:number):V=>[x+ux*u+n[0]*(stand+d),h+v,z+uz*u+n[1]*(stand+d)];
    for(const [[u0,d0],[u1,d1]] of [[[-r-.03,-radius-.012],[-r,-radius-.012]],[[-r,-radius-.012],[-r,r]],[[-r,r],[r,r]],[[r,r],[r,-radius-.012]],[[r,-radius-.012],[r+.03,-radius-.012]]]){const q=[s(u0,d0,0),s(u1,d1,0),s(u1,d1,.025),s(u0,d0,.025)];out.push(q[0],q[1],q[2],q[0],q[2],q[3]);}}
   return true;
  };
  const near=(from:number,step:number)=>{for(let t=from;t>.2&&t<l-.2&&Math.abs(t-from)<l*.45;t+=step)if(pipe(t))return;};
  near(.75,.15);if(l>12)near(l-.75,-.15);
 }
 return out;
}
/** How high the highest of these sloping faces is at a spot, or null where none covers it. */
export function surfaceHeightAt(vertices:readonly V[],x:number,z:number):number|null{
 let high:number|null=null;
 for(let i=0;i+2<vertices.length;i+=3){
  const [a,b,c]=vertices.slice(i,i+3),d=(b[2]-c[2])*(a[0]-c[0])+(c[0]-b[0])*(a[2]-c[2]);if(Math.abs(d)<1e-9)continue;
  const u=((b[2]-c[2])*(x-c[0])+(c[0]-b[0])*(z-c[2]))/d,v=((c[2]-a[2])*(x-c[0])+(a[0]-c[0])*(z-c[2]))/d;
  if(u>=-1e-6&&v>=-1e-6&&u+v<=1+1e-6)high=Math.max(high??-Infinity,u*a[1]+v*b[1]+(1-u-v)*c[1]);
 }
 return high;
}
/** Give flat trim boards a thickness, so they read as boards from the side and underneath. */
export function thickenTrim(vertices:readonly V[],thickness=.02):V[]{
 const out:V[]=[],h=thickness/2;
 for(let i=0;i+5<vertices.length;i+=6){
  const [a,b,c,,,d]=vertices.slice(i,i+6),u=b.map((v,j)=>v-a[j]),w=d.map((v,j)=>v-a[j]),n:V=[u[1]*w[2]-u[2]*w[1],u[2]*w[0]-u[0]*w[2],u[0]*w[1]-u[1]*w[0]],l=Math.hypot(...n);
  if(l<1e-9){out.push(...vertices.slice(i,i+6));continue;}
  const f=(p:V,s:number)=>p.map((v,j)=>v+n[j]/l*h*s) as V,A=[a,b,c,d].map(p=>f(p,1)),B=[a,b,c,d].map(p=>f(p,-1)),quad=(p:V,q:V,r:V,s:V)=>out.push(p,q,r,p,r,s);
  quad(A[0],A[1],A[2],A[3]);quad(B[3],B[2],B[1],B[0]);for(let k=0;k<4;k++){const m=(k+1)%4;quad(B[k],B[m],A[m],A[k]);}
 }
 return out;
}
/** The part of a roof underside outside the house: lining belongs under eaves, porches and patios, never across the inside of the roof. */
export function outsideFloor(vertices:readonly V[],floor:readonly V[]):V[]{
 const E=1e-9,cross=(a:P,b:P,p:P)=>(b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]);
 const tiles:P[][]=[];for(let i=0;i+2<floor.length;i+=3){const t=floor.slice(i,i+3).map(v=>[v[0],v[2]] as P),f=cross(t[0],t[1],t[2]);if(Math.abs(f)>1e-7)tiles.push(f>0?t:[t[0],t[2],t[1]]);}
 const clip=(poly:V[],side:(p:P)=>number):V[]=>{const out:V[]=[];poly.forEach((a,i)=>{const b=poly[(i+1)%poly.length],x=side([a[0],a[2]]),y=side([b[0],b[2]]);if(x>=-E)out.push(a);if(x>E&&y< -E||x< -E&&y>E){const t=x/(x-y);out.push(a.map((v,j)=>v+(b[j]-v)*t) as V);}});return out.length>2?out:[];};
 const size=(p:V[])=>Math.abs(p.reduce((s,a,i)=>{const b=p[(i+1)%p.length];return s+a[0]*b[2]-b[0]*a[2];},0))/2;
 const result:V[]=[];
 for(let i=0;i+2<vertices.length;i+=3){
  let pieces:V[][]=[vertices.slice(i,i+3) as V[]];
  for(const t of tiles){
   pieces=pieces.flatMap(piece=>{
    const xs=piece.map(p=>p[0]),zs=piece.map(p=>p[2]);
    if(Math.max(...xs)<=Math.min(...t.map(p=>p[0]))||Math.min(...xs)>=Math.max(...t.map(p=>p[0]))||Math.max(...zs)<=Math.min(...t.map(p=>p[1]))||Math.min(...zs)>=Math.max(...t.map(p=>p[1])))return [piece];
    let inside=piece;const kept:V[][]=[];
    for(let k=0;k<3&&inside.length;k++){const a=t[k],b=t[(k+1)%3],off=clip(inside,p=>-cross(a,b,p));if(off.length&&size(off)>1e-6)kept.push(off);inside=clip(inside,p=>cross(a,b,p));}
    return inside.length&&size(inside)>1e-6?kept:[piece];
   });
   if(pieces.length>400)return [...vertices];
  }
  for(const p of pieces)for(let k=1;k+1<p.length;k++)result.push(p[0],p[k],p[k+1]);
 }
 return result;
}
/** A low flat roof over the part of a storey that the storey above does not cover, with its edges turned down to the wall tops. */
export function lowerRoofDeck(floor:readonly V[],above:readonly V[],wallTop:number,rise=.08):V[]{
 const open=outsideFloor(floor.map(v=>[v[0],wallTop+rise,v[2]] as V),above),out=[...open],key=(p:V)=>p.map(n=>Math.round(n*1e4)).join(",");
 const edges=new Map<string,[V,V,number]>();
 for(let i=0;i<open.length;i+=3)for(const [a,b] of [[open[i],open[i+1]],[open[i+1],open[i+2]],[open[i+2],open[i]]]){const k=[key(a),key(b)].sort().join("|"),e=edges.get(k);if(e)e[2]++;else edges.set(k,[a,b,1]);}
 const down=(p:V):V=>[p[0],wallTop-.005,p[2]];
 for(const [a,b,n] of edges.values())if(n===1)out.push(a,b,down(b),a,down(b),down(a));
 return out;
}
