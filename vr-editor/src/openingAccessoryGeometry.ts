/** Shared nominal accessory geometry and exposed-stock allowances. */
import {openingFits} from "./buildPlacement.ts";
import {slidingLeafCount} from "./localDoorMotion.ts";
import type {WallVisual} from "./buildPlacement.ts";
import type {WallAdditionOpening} from "./wallAdditionProtocol.ts";
import {wallAssembly,isExteriorBoundaryWall} from "./wallProfiles.ts";
export type AccessoryKind="stop"|"track"|"seal"|"bead"|"mullion"|"threshold"|"flashing"|"strike"|"hinge"|"floor-stop"|"weather-sweep";
export type Accessory={kind:AccessoryKind;x:number;y:number;z:number;sx:number;sy:number;sz:number;contact:"x"|"y"|"z"|"none";cylinder?:boolean};
export function openingAccessories(wall:WallVisual,o:WallAdditionOpening):Accessory[]{
 if(!openingFits(wall,o)||o.openingKind==="passage")return [];
 const w=o.widthM,h=o.heightM,d=wallAssembly(wall.assembly).thicknessMm/1000,t=Math.min(o.openingKind==="window"?.045:.035,w/8,h/8),out:Accessory[]=[];
 const add=(kind:AccessoryKind,x:number,y:number,z:number,sx:number,sy:number,sz:number,contact:Accessory["contact"],cylinder=false)=>{if([sx,sy,sz].every(v=>v>0&&Number.isFinite(v)))out.push({kind,x,y,z,sx,sy,sz,contact,cylinder});};
 if(o.openingKind==="window"&&w>=.3&&h>=.3){
  const g=.008,span=w-2*t-2*g;
  for(const x of [t+g/2,w-t-g/2])add("seal",x,h/2,0,g,h-2*t,.014,"x");
  for(const y of [t+g/2,h-t-g/2])add("seal",w/2,y,0,span,g,.014,"y");
  for(const z of [-.016,.016]){for(const x of [t+.004,w-t-.004])add("bead",x,h/2,z,.008,h-2*t,.008,"x");for(const y of [t+.004,h-t-.004])add("bead",w/2,y,z,span,.008,.008,"y");}
  if(w>=1.25)add("mullion",w/2,h/2,0,.032,h-2*t,.045,"none");
  if(isExteriorBoundaryWall(wall)){const sign=wallAssembly(wall.assembly).exteriorSide==="left"?1:-1;add("threshold",w/2,.012,sign*(d/2+.018),w,.018,.045,"z");add("flashing",w/2,h-.008,sign*(d/2+.018),w,.016,.042,"z");}
 }else if(o.openingKind==="door"&&w>=.4&&h>=1.2&&o.doorMechanism!=="garage"){
  const mechanism=o.doorMechanism??"swing",span=w-2*t;
  if(mechanism==="swing"){
   const sd=Math.min(.018,d*.18),z=Math.min(.029,d*.31),sw=.011;
   for(const x of [t+sw/2,w-t-sw/2])add("stop",x,(h-t)/2,z,sw,h-t,sd,"x");
   add("stop",w/2,h-t-sw/2,z,span-2*sw,sw,sd,"y");
   const handed=(x:number)=>o.doorHingeEnd==="end"?w-x:x;
   for(const y of [.18,h*.5,h-.18]){add("hinge",handed(t-.004),y,-.024,.014,.075,.014,"none",true);add("hinge",handed(t-.017),y,-.018,.024,.075,.003,"z");}
   add("strike",handed(w-t),Math.min(1.02,h*.6),.012,.004,.065,.025,"x");
   // G05: Floor-mounted architectural door stop & exterior weather sweep (unified in both measurement and rendering)
   const swingSide=o.doorSwingSide==="left"?1:-1;
   add("floor-stop",handed(.14),.020,swingSide*(d/2+.065),.024,.040,.024,"y",true);
   if(isExteriorBoundaryWall(wall))add("weather-sweep",w/2,.007,0,span,.014,.012,"y");
  }else if(["sliding","cavity","barn","two-panel","stacker","wide-stacker"].includes(mechanism)){
   const count=slidingLeafCount(mechanism)||1;
   for(let i=0;i<count;i++){const z=(i-(count-1)/2)*Math.min(.045,d/count);add("track",w/2,h-t-.009,z,span,.018,.014,"y");if(mechanism!=="barn")add("track",w/2,.006,z,span,.012,.014,"y");}
  }
  if(isExteriorBoundaryWall(wall))add("threshold",w/2,.006,0,span,.012,Math.min(d,.12),"y");
 }
 return out;
}
export function accessorySurface(a:Accessory){const {sx:x,sy:y,sz:z}=a;if(a.cylinder)return Math.PI*x*y+Math.PI*x*x/2;return 2*(x*y+y*z+x*z)-(a.contact==="x"?y*z:a.contact==="y"?x*z:a.contact==="z"?x*y:0);}
export function accessoryQuantities(wall:WallVisual,o:WallAdditionOpening){const totals=new Map<AccessoryKind,{kind:AccessoryKind;areaM2:number;count:number;paintable:boolean}>();for(const a of openingAccessories(wall,o)){const row=totals.get(a.kind)??{kind:a.kind,areaM2:0,count:0,paintable:a.kind==="stop"};row.areaM2+=accessorySurface(a);row.count++;totals.set(a.kind,row);}return [...totals.values()];}
