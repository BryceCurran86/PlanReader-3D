import {Ray,Vector3} from "three";
export type GrabVector=[number,number,number];
/** Capture a finite depth once. Moving or turning the controller both move
 * the same point in world space; a nearly horizontal ray never jumps to a
 * distant ground intersection. */
export function grabRayDepth(ray:Ray,point:Vector3){
 const depth=point.clone().sub(ray.origin).dot(ray.direction);
 return Number.isFinite(depth)?Math.max(.05,Math.min(80,depth)):.05;
}
export function grabRayMotion(ray:Ray,origin:GrabVector,direction:GrabVector,point:GrabVector):Vector3|null{
 const start=new Ray(new Vector3(...origin),new Vector3(...direction).normalize());
 const depth=grabRayDepth(start,new Vector3(...point));
 const delta=ray.at(depth,new Vector3()).sub(start.at(depth,new Vector3()));
 return [delta.x,delta.y,delta.z].every(Number.isFinite)?delta:null;
}
