/** Australian residential framing visuals for the VR editor (AS 1684 / AS 4440 cues).
 *
 * Geometry follows the draft wall/roof extents and openings exactly. Member sizes,
 * spacing, bracing capacity and wind class are VR layout cues only — never certified
 * design, FIRM takeoff or a substitute for the structural schedule.
 */
import type {WallVisual} from "./buildPlacement.ts";
import {planLength,openingFits} from "./buildPlacement.ts";
import {wallAssembly,profileDetails} from "./wallProfiles.ts";
import {NOMINAL_TIMBER} from "./constructionDetailLayout.ts";

export type AuMember={a:[number,number,number];b:[number,number,number];width:number;depth:number};
export type AuSheet={
 origin:[number,number,number];
 along:[number,number,number];
 up:[number,number,number];
 width:number;
 height:number;
 thickness:number;
};
export type AuWallFramingVisual={
 sheets:AuSheet[];
 straps:AuMember[];
 rods:AuMember[];
 washers:AuMember[];
 freeBays:number;
 certified:false;
};
const EPS=1e-6;
const STUD=NOMINAL_TIMBER.memberWidth;
/** Visual sheet-brace bay: typical AS 1684 plywood panel length band (m). */
const SHEET_MIN=1.2;
const SHEET_PREF=2.4;
/** Rods sit near ends / opening jambs (~100 mm practice cue). */
const ROD_INSET=.1;

type Interval={lo:number;hi:number};
function freeIntervals(length:number,holes:{offsetM:number;widthM:number}[]):Interval[]{
 const cuts=holes.map(h=>({lo:h.offsetM,hi:h.offsetM+h.widthM})).filter(h=>h.hi>h.lo)
  .sort((a,b)=>a.lo-b.lo);
 const out:Interval[]=[];
 let cursor=0;
 for(const h of cuts){
  if(h.lo>cursor+EPS)out.push({lo:cursor,hi:Math.min(length,h.lo)});
  cursor=Math.max(cursor,h.hi);
 }
 if(cursor<length-EPS)out.push({lo:cursor,hi:length});
 return out.filter(i=>i.hi-i.lo>.05);
}

/** Exact wall-plane AU framing accessories from openings and free solid bays. */
export function auWallFramingVisual(wall:WallVisual):AuWallFramingVisual{
 const empty:AuWallFramingVisual={sheets:[],straps:[],rods:[],washers:[],freeBays:0,certified:false};
 const length=planLength(wall.start,wall.end),h=wall.heightM;
 const assembly=wallAssembly(wall.assembly),p=profileDetails(assembly);
 if(p.core!=="timber"||!Number.isFinite(length)||length<.3||length>200||!Number.isFinite(h)||h<.4||h>20)return empty;
 const holes=(wall.openings??[]).filter(o=>openingFits(wall,o));
 const dx=(wall.end[0]-wall.start[0])/length,dz=(wall.end[1]-wall.start[1])/length;
 const depth=Math.min(p.frameMm,assembly.thicknessMm)/2000;
 const point=(x:number,y:number,z:number):[number,number,number]=>[wall.start[0]+dx*x-dz*z,y,wall.start[1]+dz*x+dx*z];
 const free=freeIntervals(length,holes);
 const sheets:AuSheet[]=[],straps:AuMember[]=[],rods:AuMember[]=[],washers:AuMember[]=[];

 for(const bay of free){
  const bayLen=bay.hi-bay.lo;
  if(bayLen>=SHEET_MIN){
   const panel=Math.min(SHEET_PREF,bayLen-2*STUD);
   if(panel>=SHEET_MIN-EPS){
    const x0=bay.lo+(bayLen-panel)/2,y0=STUD,y1=h-2*STUD;
    if(y1-y0>.5){
     const origin=point(x0,y0,depth+.012);
     const alongEnd=point(x0+panel,y0,depth+.012);
     const upEnd=point(x0,y1,depth+.012);
     sheets.push({
      origin,
      along:[alongEnd[0]-origin[0],alongEnd[1]-origin[1],alongEnd[2]-origin[2]],
      up:[upEnd[0]-origin[0],upEnd[1]-origin[1],upEnd[2]-origin[2]],
      width:panel,
      height:y1-y0,
      thickness:.007,
     });
    }
   }
  }else if(bayLen>=.9){
   const x0=bay.lo+STUD,x1=bay.hi-STUD,y0=STUD+.05,y1=h-2*STUD-.05;
   if(x1-x0>.4&&y1-y0>.4){
    straps.push({a:point(x0,y0,depth+.02),b:point(x1,y1,depth+.02),width:.03,depth:.006});
    straps.push({a:point(x1,y0,depth+.028),b:point(x0,y1,depth+.028),width:.03,depth:.006});
   }
  }
 }

 const rodXs=new Set<number>();
 for(const bay of free){
  if(bay.hi-bay.lo<ROD_INSET*2+STUD)continue;
  rodXs.add(bay.lo+ROD_INSET);
  rodXs.add(bay.hi-ROD_INSET);
 }
 for(const o of holes){
  const left=o.offsetM-ROD_INSET,right=o.offsetM+o.widthM+ROD_INSET;
  if(left>ROD_INSET)rodXs.add(left);
  if(right<length-ROD_INSET)rodXs.add(right);
 }
 const bottomY=-.02,topY=h+STUD*.6;
 for(const x of [...rodXs].sort((a,b)=>a-b)){
  if(x<ROD_INSET*.5||x>length-ROD_INSET*.5)continue;
  if(holes.some(o=>x>=o.offsetM-EPS&&x<=o.offsetM+o.widthM+EPS))continue;
  rods.push({a:point(x,bottomY,depth+.015),b:point(x,topY,depth+.015),width:.012,depth:.012});
  for(const y of [.012,h-STUD*.5]){
   washers.push({a:point(x,y-.004,depth+.015),b:point(x,y+.004,depth+.015),width:.055,depth:.055});
  }
 }

 return {sheets,straps,rods,washers,freeBays:free.length,certified:false};
}

/** AS 4440-style SpeedBrace: zigzag both roof planes, crossing every truss station, wrap to plate. */
export function auSpeedBraceMembers(
 stations:number[],
 at:(u:number,v:number,y:number)=>[number,number,number],
 v0:number,vr:number,v1:number,
 yEave:number,yRidge:number,
 h:number,
):AuMember[]{
 if(stations.length<2)return [];
 const out:AuMember[]=[];
 const thin=.004,strap=.018;
 for(const side of [v0,v1] as const){
  for(let i=0;i+1<stations.length;i++){
   const uA=stations[i],uB=stations[i+1];
   const forward=i%2===0;
   const yLow=yEave+(yRidge-yEave)*.1,yHigh=yRidge-(yRidge-yEave)*.1;
   const midV=side+(vr-side)*.15;
   const a=at(uA,midV,forward?yLow:yHigh),b=at(uB,midV,forward?yHigh:yLow);
   out.push({a,b,width:strap,depth:thin});
  }
  const uFirst=stations[0],uLast=stations[stations.length-1];
  for(const u of [uFirst,uLast]){
   const roof=at(u,side,yEave+.02);
   const plate: [number,number,number]=[roof[0],h+.02,roof[2]];
   const under: [number,number,number]=[roof[0],h-STUD*.3,roof[2]];
   out.push({a:roof,b:plate,width:strap,depth:thin});
   out.push({a:plate,b:under,width:strap*.9,depth:thin});
  }
 }
 return out;
}

/** Small nail-plate discs at truss joints for visual exactness (not capacity). */
export function auTrussNailPlates(joints:[number,number,number][]):AuMember[]{
 const seen=new Set<string>(),out:AuMember[]=[];
 for(const p of joints){
  const key=`${p[0].toFixed(3)},${p[1].toFixed(3)},${p[2].toFixed(3)}`;
  if(seen.has(key))continue;seen.add(key);
  out.push({a:[p[0],p[1]-.004,p[2]],b:[p[0],p[1]+.004,p[2]],width:.07,depth:.07});
 }
 return out;
}
