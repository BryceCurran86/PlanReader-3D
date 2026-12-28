/** Turning on the spot, the way a head does: the eye never moves, only where it looks. */
export type Vec3=readonly [number,number,number];
const LOOK_LIMIT=85*Math.PI/180;
export function turnHead(direction:Vec3,yaw:number,pitch:number):[number,number,number]{
 const flat=Math.hypot(direction[0],direction[2]),up=Math.atan2(direction[1],flat),heading=Math.atan2(direction[0],-direction[2]);
 const h=(flat<1e-6?0:heading)+yaw,p=Math.max(-LOOK_LIMIT,Math.min(LOOK_LIMIT,up+pitch));
 return [Math.sin(h)*Math.cos(p),Math.sin(p),-Math.cos(h)*Math.cos(p)];
}
/** Turn speeds in radians a second for the arrow keys. */
export const TURN_SPEED=1.5,LOOK_SPEED=1.05;
