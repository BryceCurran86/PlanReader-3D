import type {DraftShell} from "./connectedDraftShell.ts";
import {profileDetails} from "./wallProfiles.ts";
import {planLength} from "./buildPlacement.ts";
import {ceilingFeatureVertices} from "./ceilingFeatures.ts";
type P=[number,number,number];
export type PreviewMember={a:P;b:P;width:number;depth:number};
export type TrussPreview={members:PreviewMember[];rods:PreviewMember[];plates:PreviewMember[];stations:number;blocked:number;reason?:string};
const EPS=1e-5;
const empty=(reason:string):TrussPreview=>({members:[],rods:[],plates:[],stations:0,blocked:0,reason});
/** Conceptual visual only: no engineering sizing, wind rating or construction schedule.
 * Only rectangular gable roofs with two real exterior bearing lines are supported.
 * No truss is cut around a skylight or through a raised ceiling. */
export function nominalRoofTrusses(shell:DraftShell):TrussPreview{
 const walls=shell.bearingWalls,roof=shell.surfaces.find(s=>s.kind==="roof");
 if(shell.roofKind!=="gable"||!walls||walls.length<4||!roof)return empty("No supported gable bearing geometry");
 const triangles:P[][]=[];
 for(let i=0;i<roof.vertices.length;i+=3){const t=roof.vertices.slice(i,i+3);if(t.length===3&&Math.abs((t[1][0]-t[0][0])*(t[2][2]-t[0][2])-(t[1][2]-t[0][2])*(t[2][0]-t[0][0]))>EPS)triangles.push(t);}
 const peak=Math.max(...triangles.flat().map(p=>p[1]));
 if(!Number.isFinite(peak)||peak-shell.heightM<.15)return empty("Insufficient roof rise");
 const peakPoints=triangles.flat().filter(p=>Math.abs(p[1]-peak)<EPS);
 const a=peakPoints[0],b=peakPoints.reduce((best,p)=>Math.hypot(p[0]-a[0],p[2]-a[2])>Math.hypot(best[0]-a[0],best[2]-a[2])?p:best,a);
 const length=Math.hypot(b[0]-a[0],b[2]-a[2]);if(length<.2)return empty("No continuous ridge");
 const rx=(b[0]-a[0])/length,rz=(b[2]-a[2])/length,nx=-rz,nz=rx;
 const u=(p:P)=>p[0]*rx+p[2]*rz,v=(p:P)=>p[0]*nx+p[2]*nz;
 const all=triangles.flat(),u0=Math.min(...all.map(u)),u1=Math.max(...all.map(u)),v0=Math.min(...all.map(v)),v1=Math.max(...all.map(v)),vr=v(a),h=shell.heightM;
 if(u1-u0<.3||v1-v0<.3||u1-u0>50||v1-v0>20||vr-v0<.1||v1-vr<.1)return empty("Unsupported span");
 const area=triangles.reduce((sum,t)=>sum+Math.abs((t[1][0]-t[0][0])*(t[2][2]-t[0][2])-(t[1][2]-t[0][2])*(t[2][0]-t[0][0]))/2,0);
 if(Math.abs(area-(u1-u0)*(v1-v0))>EPS*Math.max(1,area))return empty("Nonrectangular roof needs engineered truss layout");
 if(shell.explicitCeilings?.some(c=>ceilingFeatureVertices(c).some(p=>p[1]>h-.012+EPS)))return empty("Raised ceiling needs a compatible engineered truss");
 const at=(u:number,v:number,y:number):P=>[u*rx+v*nx,y,u*rz+v*nz];
 const result:TrussPreview={members:[],rods:[],plates:[],stations:0,blocked:0};
 const count=Math.ceil((u1-u0)/.6);
 const member=(a:P,b:P)=>{if(Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2])>EPS)result.members.push({a,b,width:.045,depth:.09});};
 const bearing=(p:P)=>{
  for(const w of walls){
   const l=planLength(w.start,w.end),dx=(w.end[0]-w.start[0])/l,dz=(w.end[1]-w.start[1])/l;
   if(Math.abs(dx*nx+dz*nz)>EPS)continue;
   const x=p[0]-w.start[0],z=p[2]-w.start[1],t=x*dx+z*dz;
   if(Math.abs(x*dz-z*dx)>EPS||t<-.001||t>l+.001)continue;
   return {w,t,l};
  }
  return null;
 };
 const holes=(shell.skylights?.fixtures??[]).map(f=>{const p=f.shaft;return {lo:Math.min(...p.map(u)),hi:Math.max(...p.map(u))};});
 for(let i=0;i<=count;i++){
  const s=u0+Math.min(u1-u0-.045,Math.max(.045,i*(u1-u0)/count));
  const left=at(s,v0,h),right=at(s,v1,h),ridge=at(s,vr,peak-.045);
  const L=bearing(left),R=bearing(right);
  if(!L||!R||holes.some(p=>s>=p.lo-.05&&s<=p.hi+.05)){result.blocked++;continue;}
  result.stations++;
  const bottom=at(s,vr,h),quarterL=at(s,(v0+vr)/2,(h+ridge[1])/2),quarterR=at(s,(v1+vr)/2,(h+ridge[1])/2);
  member(left,quarterL);member(quarterL,ridge);member(ridge,quarterR);member(quarterR,right);
  member(left,bottom);member(bottom,right);member(bottom,ridge);member(bottom,quarterL);member(bottom,quarterR);
  if(shell.floorM2<=0||shell.slabM3<=0)continue;
  for(const [p,hit] of [[left,L],[right,R]] as const){
   const {w,t,l}=hit;
   if(profileDetails(w.assembly).core!=="timber"||t<.04||t>l-.04||w.openings.some(o=>t>=o.offsetM-.035&&t<=o.offsetM+o.widthM+.035))continue;
   const bottomY=-Math.min(.04,shell.slabM3/shell.floorM2/2);
   result.rods.push({a:[p[0],bottomY,p[2]],b:[p[0],h+.035,p[2]],width:.012,depth:.012});
   for(const y of [.015,h+.035])result.plates.push({a:[p[0],y-.006,p[2]],b:[p[0],y+.006,p[2]],width:.055,depth:.055});
  }
 }
 return result;
}
