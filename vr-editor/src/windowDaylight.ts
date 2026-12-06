import * as THREE from "three";
import type {WallVisual} from "./buildPlacement.ts";
import {openingFits,planLength} from "./buildPlacement.ts";
import {wallAssembly,profileDetails} from "./wallProfiles.ts";
import type {LightingMood,RenderQuality} from "./visualRealism.ts";
export const MAX_DAYLIGHT_BOUNCES=2;
type Bounce={key:string;position:THREE.Vector3;direction:THREE.Vector3;area:number;score:number;finish:"clear"|"tinted"|"frosted"};
/** Shadowless approximation of diffuse daylight from explicit local apertures. */
export function windowDaylightCandidates(walls:readonly WallVisual[],scope:string,level:string|null|undefined,eye:THREE.Vector3):Bounce[]{
 const result:Bounce[]=[];
 if(![eye.x,eye.y,eye.z].every(Number.isFinite))return result;
 for(const w of walls){
  if(w.scopeKey!==scope||level&&w.levelId!==level||profileDetails(w.assembly).role!=="external")continue;
  const length=planLength(w.start,w.end);
  if(!Number.isFinite(length)||length<.05)continue;
  const assembly=wallAssembly(w.assembly),dx=(w.end[0]-w.start[0])/length,dz=(w.end[1]-w.start[1])/length;
  const outside=assembly.exteriorSide==="left"?1:-1;
  const inward=new THREE.Vector3(dz*outside,-.30,-dx*outside).normalize();
  for(const o of w.openings??[]){
   if(o.openingKind!=="window"||!openingFits(w,o)||o.widthM<.3||o.heightM<.3)continue;
   const middle=o.offsetM+o.widthM/2,area=o.widthM*o.heightM;
   const position=new THREE.Vector3(w.start[0]+middle*dx,o.sillHeightM+o.heightM*.68,w.start[1]+middle*dz).addScaledVector(inward,assembly.thicknessMm/2000+.035);
   const distance=eye.distanceToSquared(position);
   if(!Number.isFinite(distance)||distance>144)continue;
   result.push({key:JSON.stringify([w.proposalId,o.openingId]),position,direction:inward.clone(),area,score:Math.min(area,5)/(1+distance*.16),finish:o.glassFinish==="frosted"?"frosted":o.glassFinish==="tinted"?"tinted":"clear"});
   // Maintain a bounded ordered top-k without sorting the complete list each time.
   const last=result.pop()!;
   const at=result.findIndex(other=>last.score>other.score||last.score===other.score&&last.key.localeCompare(other.key)<0);
   if(at<0)result.push(last);else result.splice(at,0,last);
   if(result.length>MAX_DAYLIGHT_BOUNCES)result.pop();
  }
 }
 return result;
}
export function createWindowDaylight(scene:THREE.Scene){
 const pool=Array.from({length:MAX_DAYLIGHT_BOUNCES},()=>{
  const light=new THREE.SpotLight(0xfff1de,0,5,Math.PI*.29,.92,2);
  light.name="Illustrative window daylight bounce";light.castShadow=false;light.visible=false;scene.add(light,light.target);return light;
 });
 function update(walls:readonly WallVisual[],scope:string,level:string|null|undefined,mood:LightingMood,quality:RenderQuality,eye:THREE.Vector3,enabled:boolean){
  const strength=mood==="daylight"?1:mood==="dusk"?.32:0;
  const candidates=enabled&&quality!=="performance"&&strength>0?windowDaylightCandidates(walls,scope,level,eye):[];
  pool.forEach((light,i)=>{
   const b=candidates[i];light.visible=!!b;
   if(!b){light.intensity=0;return;}
   const transmission=b.finish==="tinted"?.48:b.finish==="frosted"?.68:.85;
   light.position.copy(b.position);light.target.position.copy(b.position).addScaledVector(b.direction,3);light.target.updateMatrixWorld(true);
   light.color.setHex(mood==="dusk"?0xffc795:0xfff2dc);
   light.intensity=Math.min(105,22+Math.sqrt(b.area)*35)*transmission*strength;
   light.distance=Math.min(7,3.5+Math.sqrt(b.area));light.angle=b.finish==="frosted"?Math.PI*.36:Math.PI*.29;
  });
 }
 return {update,dispose(){for(const light of pool){scene.remove(light,light.target);light.dispose();}}};
}
