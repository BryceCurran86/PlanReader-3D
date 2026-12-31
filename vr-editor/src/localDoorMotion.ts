import type {WallAdditionOpening,WallAdditionSketch,DoorMechanism} from "./wallAdditionProtocol.ts";
type Wall=WallAdditionSketch & {openings?:readonly WallAdditionOpening[]};
type Vec=[number,number,number];
const EPS=1e-6;
export const DOOR_MECHANISMS=["swing","sliding","two-panel","garage","cavity","barn","stacker","wide-stacker"] as const;
/** Doors of leaves on tracks side by side, which slide past each other inside their own opening: how many leaves, and the least width. */
const LEAVES:Partial<Record<DoorMechanism,{count:number;leastM:number}>>={"two-panel":{count:2,leastM:1.2},stacker:{count:3,leastM:1.5},"wide-stacker":{count:4,leastM:2.0}};
export const slidingLeafCount=(kind:DoorMechanism|undefined):number=>LEAVES[kind??"swing"]?.count??0;
/** A slider was once saved as one leaf as wide as its opening. With no wall beside it to slide along it can only be a pair of leaves. */
export const isPairSavedAsOneLeaf=(o:{doorMechanism?:DoorMechanism;doorMotionUnverified?:boolean;widthM:number})=>
 o.doorMechanism==="sliding"&&o.doorMotionUnverified===true&&o.widthM>=LEAVES["two-panel"]!.leastM;
export function nextDoorMechanism(value:DoorMechanism|undefined):DoorMechanism{
 return DOOR_MECHANISMS[(DOOR_MECHANISMS.indexOf(value??"swing")+1)%DOOR_MECHANISMS.length];
}
export function swingLeafSpan(o:WallAdditionOpening){
 const width=o.doorLeafWidthM??o.widthM;
 return {offset:o.offsetM+(o.widthM-width)/2,width};
}
export type LocalDoorMotion={kind:DoorMechanism;axis:Vec;pivot:Vec;angle:number;translation:Vec};
/** Draft visual kinematics only. Sliding needs a clear full-width adjacent
 * track on its host. Garage is a nominal one-piece overhead panel, not a
 * structural or mechanical installation specification. */
export function localDoorMotion(wall:Wall,opening:WallAdditionOpening,halfThickness:number):LocalDoorMotion|null{
 if(opening.openingKind!=="door")return null;
 const kind=opening.doorMechanism??"swing";
 if(opening.doorMotionUnverified)return null;
 if(!DOOR_MECHANISMS.includes(kind)||![opening.offsetM,opening.widthM,opening.heightM,opening.sillHeightM,halfThickness].every(Number.isFinite)||halfThickness<0)return null;
 const dx=wall.end[0]-wall.start[0],dz=wall.end[1]-wall.start[1],length=Math.hypot(dx,dz);
 const a=opening.offsetM,w=opening.widthM,h=opening.heightM,y=opening.sillHeightM;
 if(!Number.isFinite(length)||length<.05||a<0||w<=0||h<=0||y<0||a+w>length+EPS||y+h>wall.heightM+EPS)return null;
 const ux=dx/length,uz=dz/length;
 const pivot:Vec=[wall.start[0]+ux*a,y,wall.start[1]+uz*a];
 if(kind==="swing"){
  if(opening.doorSwingUnverified)return null;
  const end=opening.doorHingeEnd==="end",side=opening.doorSwingSide??"right";
  const leaf=swingLeafSpan(opening),distance=leaf.offset-a+(end?leaf.width:0);
  return {kind,axis:[0,1,0],pivot:[pivot[0]+ux*distance,y,pivot[2]+uz*distance],
   angle:(side==="right"?1:-1)*(end?-1:1)*Math.PI/2,translation:[0,0,0]};
 }
 if(kind==="garage"){
  if(y>.01)return null;
  return {kind,axis:[ux,0,uz],pivot:[pivot[0],y+h,pivot[2]],angle:Math.PI/2,translation:[0,0,0]};
 }
 if(LEAVES[kind]){if(w<LEAVES[kind]!.leastM)return null;return {kind,axis:[0,1,0],pivot,angle:0,translation:[0,0,0]};}
 const free=(lo:number,hi:number)=>lo>=-EPS&&hi<=length+EPS&&!(wall.openings??[]).some(o=>o.openingId!==opening.openingId&&
  o.offsetM<hi-EPS&&o.offsetM+o.widthM>lo+EPS&&o.sillHeightM<y+h-EPS&&o.sillHeightM+o.heightM>y+EPS);
 const travel=free(a+w,a+2*w)?w:free(a-w,a)?-w:0;
 if(!travel)return null;
 const side=kind==="cavity"?0:halfThickness+(kind==="barn"?.055:.025);
 return {kind,axis:[0,1,0],pivot,angle:0,translation:[ux*travel-uz*side,0,uz*travel+ux*side]};
}
export function stackerPanels(wall:Wall,opening:WallAdditionOpening){
 const motion=localDoorMotion(wall,opening,0);if(!motion||!slidingLeafCount(motion.kind))return [];
 const count=slidingLeafCount(motion.kind),w=opening.widthM/count,l=Math.hypot(wall.end[0]-wall.start[0],wall.end[1]-wall.start[1]),ux=(wall.end[0]-wall.start[0])/l,uz=(wall.end[1]-wall.start[1])/l;
 return Array.from({length:count},(_,i)=>{const travel=(count-1-i)*w;const track=(i-(count-1)/2)*.045;return {offsetM:opening.offsetM+i*w,widthM:w,track,translation:[ux*travel,0,uz*travel] as Vec};});
}
export function validLocalDoorMechanisms(wall:Wall):boolean{
 return (wall.openings??[]).every(o=>{
  if(o.doorMotionUnverified!==undefined&&
   (typeof o.doorMotionUnverified!=="boolean"||o.openingKind!=="door"||
    (o.doorMechanism!=="sliding"&&o.doorMechanism!=="cavity")))return false;
  return o.doorMechanism===undefined||
   (o.openingKind==="door"&&(o.doorMotionUnverified===true||
    o.doorMechanism==="swing"&&o.doorSwingUnverified===true||localDoorMotion(wall,o,0)!==null));
 });
}
